"""Real-time WebSocket handler for one-to-one voice interviews.

Manages the per-connection session lifecycle:
start_session -> tts_playback_finished -> binary audio / video_frame / text
-> Whisper STT + Librosa DSP + MediaPipe Vision -> Ollama -> Piper TTS -> final report.
"""

import asyncio
import base64
from collections import Counter
from dataclasses import dataclass, field
import json
import traceback
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.engine.conversational_runner import ConversationalInterviewRunner, InterviewTurnOutput
from app.engine.state_machine import (
    DifficultyLevel,
    InterviewMode,
    InterviewState,
    InvalidStateTransitionError,
)
from app.services.llm_interviewer import (
    OllamaInterviewClient,
    OllamaServiceError,
    build_fallback_hiring_and_communication,
)
from app.services.stt_service import STTResult, WhisperSTTService
from app.services.tts_service import PiperTTSService
from app.services.vision_analyzer import SessionVisionTracker, VisionEngagementAnalyzer

router = APIRouter()

MAX_AUDIO_BYTES = 15 * 1024 * 1024  # 15 MB per single spoken answer safety cap


@dataclass
class SpeechDeliveryRecord:
    """Stores per-turn speech & Librosa audio stats for the final report."""

    wpm: float
    total_filler_words: int
    filler_word_counts: Dict[str, int]
    pause_count: int = 0
    longest_pause_sec: float = 0.0
    speech_ratio_pct: float = 0.0
    pitch_std_hz: float = 0.0
    clarity_label: str = ""


@dataclass
class ActiveWSContext:
    """Holds mutable state for a single WebSocket interview connection."""

    runner: Optional[ConversationalInterviewRunner] = None
    audio_buffer: bytearray = field(default_factory=bytearray)
    speech_records: List[SpeechDeliveryRecord] = field(default_factory=list)
    vision_tracker: SessionVisionTracker = field(default_factory=SessionVisionTracker)


def build_speech_summary(records: List[SpeechDeliveryRecord]) -> Dict[str, Any]:
    """Aggregate transparent speech delivery & Librosa metrics across spoken turns."""
    if not records:
        return {
            "spoken_turns": 0,
            "average_wpm": 0.0,
            "total_filler_words": 0,
            "filler_breakdown": {},
            "total_pauses": 0,
            "avg_speech_ratio_pct": 0.0,
            "avg_pitch_std_hz": 0.0,
            "clarity_summary": "No spoken turns",
        }

    avg_wpm = round(sum(r.wpm for r in records) / len(records), 1)
    breakdown: Dict[str, int] = {}
    for rec in records:
        for word, count in rec.filler_word_counts.items():
            breakdown[word] = breakdown.get(word, 0) + count

    labels = [r.clarity_label for r in records if r.clarity_label]
    clarity_summary = Counter(labels).most_common(1)[0][0] if labels else "Measured"

    return {
        "spoken_turns": len(records),
        "average_wpm": avg_wpm,
        "total_filler_words": sum(r.total_filler_words for r in records),
        "filler_breakdown": breakdown,
        "total_pauses": sum(r.pause_count for r in records),
        "avg_speech_ratio_pct": round(
            sum(r.speech_ratio_pct for r in records) / len(records), 1
        ),
        "avg_pitch_std_hz": round(
            sum(r.pitch_std_hz for r in records) / len(records), 1
        ),
        "clarity_summary": clarity_summary,
    }


def _attach_session_summaries(
    base_summary: Dict[str, Any], ctx: ActiveWSContext
) -> Dict[str, Any]:
    report = dict(base_summary)
    report["speech_summary"] = build_speech_summary(ctx.speech_records)
    report["vision_summary"] = ctx.vision_tracker.build_summary()
    return report


async def _finalize_report_payload(
    ctx: ActiveWSContext, base_summary: Dict[str, Any]
) -> Dict[str, Any]:
    """Attach speech/vision summaries and, in Real Mode, hiring + communication critique."""
    report = _attach_session_summaries(base_summary, ctx)
    runner = ctx.runner
    if (
        runner is not None
        and runner.state_machine.mode == InterviewMode.REAL
        and int(report.get("total_turns", 0) or 0) > 0
    ):
        fallback = build_fallback_hiring_and_communication(
            job_role=runner.state_machine.job_role,
            summary_metrics=report,
            speech_summary=report["speech_summary"],
            vision_summary=report["vision_summary"],
        )
        try:
            verdict_bundle = await runner.llm.generate_hiring_and_communication_report(
                job_role=runner.state_machine.job_role,
                summary_metrics=report,
                speech_summary=report["speech_summary"],
                vision_summary=report["vision_summary"],
            )
            if (
                isinstance(verdict_bundle, dict)
                and isinstance(verdict_bundle.get("hiring_verdict"), dict)
                and isinstance(verdict_bundle.get("communication_analysis"), dict)
            ):
                report["hiring_verdict"] = verdict_bundle["hiring_verdict"]
                report["communication_analysis"] = verdict_bundle["communication_analysis"]
            else:
                report["hiring_verdict"] = fallback["hiring_verdict"]
                report["communication_analysis"] = fallback["communication_analysis"]
        except Exception:
            report["hiring_verdict"] = fallback["hiring_verdict"]
            report["communication_analysis"] = fallback["communication_analysis"]
    return report


async def _send_state(
    websocket: WebSocket,
    state: InterviewState,
    runner: Optional[ConversationalInterviewRunner] = None,
) -> None:
    payload: Dict[str, Any] = {"type": "state_change", "state": state.value}
    if runner is not None:
        sm = runner.state_machine
        payload["elapsed_seconds"] = sm.elapsed_seconds
        payload["core_question_number"] = sm.core_questions_asked
        payload["max_core_questions"] = sm.max_core_questions
        payload["remaining_questions"] = sm.remaining_questions
    await websocket.send_json(payload)


async def _send_error(websocket: WebSocket, message: str) -> None:
    await websocket.send_json({"type": "error", "message": message})


async def _synthesize_audio_b64(tts: PiperTTSService, text: str) -> str:
    """Run CPU-bound Piper TTS in a worker thread without blocking the event loop."""
    if not text.strip():
        return ""
    wav_bytes = await asyncio.to_thread(tts.synthesize_to_wav_bytes, text)
    return base64.b64encode(wav_bytes).decode("ascii")


async def _emit_ai_turn(
    websocket: WebSocket,
    tts: PiperTTSService,
    turn: InterviewTurnOutput,
    ctx: ActiveWSContext,
) -> None:
    """Send immediate feedback (Practice only), synthesized AI voice turn, and report."""
    if turn.visible_feedback:
        await websocket.send_json(
            {
                "type": "turn_feedback",
                "mode": "practice",
                "evaluation": turn.visible_feedback,
            }
        )

    audio_b64 = await _synthesize_audio_b64(tts, turn.spoken_text)
    await _send_state(websocket, turn.state, ctx.runner)
    await websocket.send_json(
        {
            "type": "ai_turn",
            "text": turn.spoken_text,
            "next_question": turn.next_question,
            "is_follow_up": turn.is_follow_up,
            "difficulty": turn.difficulty.value,
            "is_completed": turn.is_completed,
            "audio_base64": audio_b64,
            "audio_mime": "audio/wav",
        }
    )

    if turn.is_completed and turn.final_summary is not None:
        report = await _finalize_report_payload(ctx, turn.final_summary)
        await websocket.send_json({"type": "final_report", "report": report})


async def _handle_start_session(
    websocket: WebSocket,
    session_id: str,
    payload: Dict[str, Any],
    ctx: ActiveWSContext,
    llm: OllamaInterviewClient,
    tts: PiperTTSService,
) -> None:
    mode_raw = str(payload.get("mode", "practice")).lower()
    diff_raw = str(payload.get("difficulty", "medium")).lower()

    try:
        mode = InterviewMode(mode_raw)
        difficulty = DifficultyLevel(diff_raw)
    except ValueError as exc:
        await _send_error(websocket, f"Invalid mode or difficulty: {exc}")
        return

    max_questions = max(1, min(10, int(payload.get("max_questions", 5))))
    max_follow_ups = max(0, min(3, int(payload.get("max_follow_ups", 2))))

    ctx.audio_buffer.clear()
    ctx.speech_records.clear()
    ctx.vision_tracker = SessionVisionTracker()
    ctx.runner = ConversationalInterviewRunner(
        session_id=session_id,
        job_role=str(payload.get("job_role", "Software Engineer")),
        mode=mode,
        initial_difficulty=difficulty,
        max_core_questions=max_questions,
        max_follow_ups_per_topic=max_follow_ups,
        resume_summary=str(payload.get("resume_summary", "")),
        llm_client=llm,
    )

    turn = await ctx.runner.start()
    await _emit_ai_turn(websocket, tts, turn, ctx)


async def _process_transcript_turn(
    websocket: WebSocket,
    transcript: str,
    ctx: ActiveWSContext,
    tts: PiperTTSService,
) -> None:
    if ctx.runner is None:
        await _send_error(websocket, "Session not started. Send start_session first.")
        return

    turn = await ctx.runner.submit_answer(transcript)
    await _emit_ai_turn(websocket, tts, turn, ctx)


async def _handle_audio_bytes(
    websocket: WebSocket,
    audio_bytes: bytes,
    audio_format: str,
    ctx: ActiveWSContext,
    stt: WhisperSTTService,
    tts: PiperTTSService,
) -> None:
    if ctx.runner is None:
        await _send_error(websocket, "Session not started. Send start_session first.")
        return

    if not audio_bytes:
        await _send_error(websocket, "No audio data received for this answer.")
        return

    if ctx.runner.state_machine.state not in {
        InterviewState.WAITING_FOR_USER,
        InterviewState.USER_SPEAKING,
    }:
        await _send_error(
            websocket,
            f"Cannot submit audio while in state {ctx.runner.state_machine.state.value}.",
        )
        return

    await _send_state(websocket, InterviewState.PROCESSING_TURN, ctx.runner)

    hint = f"{ctx.runner.state_machine.job_role}, {ctx.runner.resume_summary}".strip(", ")
    stt_result: STTResult = await stt.transcribe_bytes_async(
        audio_bytes,
        f".{audio_format.lstrip('.')}",
        hint,
    )

    if not stt_result.text.strip():
        await websocket.send_json(
            {
                "type": "no_speech_detected",
                "message": "I didn't catch clear speech. Please try answering again.",
            }
        )
        await _send_state(websocket, ctx.runner.state_machine.state, ctx.runner)
        return

    am = stt_result.audio_metrics
    ctx.speech_records.append(
        SpeechDeliveryRecord(
            wpm=stt_result.estimated_wpm,
            total_filler_words=stt_result.total_filler_words,
            filler_word_counts=stt_result.filler_word_counts,
            pause_count=am.pause_count if am else 0,
            longest_pause_sec=am.longest_pause_sec if am else 0.0,
            speech_ratio_pct=am.speech_ratio_pct if am else 0.0,
            pitch_std_hz=am.pitch_std_hz if am else 0.0,
            clarity_label=am.clarity_label if am else "",
        )
    )
    await websocket.send_json(
        {
            "type": "transcript",
            "text": stt_result.text,
            "duration_seconds": stt_result.duration_seconds,
            "word_count": stt_result.word_count,
            "estimated_wpm": stt_result.estimated_wpm,
            "filler_word_counts": stt_result.filler_word_counts,
            "total_filler_words": stt_result.total_filler_words,
            "audio_metrics": am.to_dict() if am else None,
        }
    )

    await _process_transcript_turn(websocket, stt_result.text, ctx, tts)


async def _handle_video_frame(
    websocket: WebSocket,
    image_base64: str,
    ctx: ActiveWSContext,
    vision_analyzer: Optional[VisionEngagementAnalyzer],
) -> None:
    if vision_analyzer is None or not image_base64:
        return
    frame_res = await asyncio.to_thread(vision_analyzer.analyze_base64_frame, image_base64)
    if frame_res is None:
        return
    ctx.vision_tracker.record(frame_res)
    await websocket.send_json(
        {
            "type": "vision_status",
            "face_detected": frame_res.face_detected,
            "looking_at_screen": frame_res.looking_at_screen,
            "posture_upright": frame_res.posture_upright,
            "yaw_deg": frame_res.yaw_deg,
            "pitch_deg": frame_res.pitch_deg,
        }
    )


async def _handle_json_message(
    websocket: WebSocket,
    session_id: str,
    payload: Dict[str, Any],
    ctx: ActiveWSContext,
    stt: WhisperSTTService,
    tts: PiperTTSService,
    llm: OllamaInterviewClient,
    vision_analyzer: Optional[VisionEngagementAnalyzer],
) -> bool:
    """Dispatch one JSON client event; returns False if the session should close."""
    msg_type = str(payload.get("type", "")).strip()

    if msg_type == "start_session":
        await _handle_start_session(websocket, session_id, payload, ctx, llm, tts)
    elif msg_type == "tts_playback_finished":
        if ctx.runner is None:
            await _send_error(websocket, "Session not started.")
        else:
            state = ctx.runner.mark_ai_finished_speaking()
            await _send_state(websocket, state, ctx.runner)
    elif msg_type == "user_started_speaking":
        if ctx.runner is None:
            await _send_error(websocket, "Session not started.")
        else:
            ctx.audio_buffer.clear()
            state = ctx.runner.mark_user_started_speaking()
            await _send_state(websocket, state, ctx.runner)
    elif msg_type == "pause_session":
        if ctx.runner is None:
            await _send_error(websocket, "Session not started.")
        else:
            ctx.audio_buffer.clear()
            state = ctx.runner.state_machine.pause_interview()
            await _send_state(websocket, state, ctx.runner)
    elif msg_type == "resume_session":
        if ctx.runner is None:
            await _send_error(websocket, "Session not started.")
        else:
            state = ctx.runner.state_machine.resume_interview()
            await _send_state(websocket, state, ctx.runner)
    elif msg_type == "video_frame":
        await _handle_video_frame(
            websocket, str(payload.get("image_base64", "")), ctx, vision_analyzer
        )
    elif msg_type == "submit_audio":
        audio_bytes = bytes(ctx.audio_buffer)
        ctx.audio_buffer.clear()
        audio_format = str(payload.get("format", "webm"))
        await _handle_audio_bytes(websocket, audio_bytes, audio_format, ctx, stt, tts)
    elif msg_type == "submit_audio_base64":
        raw_b64 = str(payload.get("audio_base64", ""))
        audio_format = str(payload.get("format", "wav"))
        try:
            audio_bytes = base64.b64decode(raw_b64)
        except Exception:
            await _send_error(websocket, "Invalid base64 audio payload.")
            return True
        await _handle_audio_bytes(websocket, audio_bytes, audio_format, ctx, stt, tts)
    elif msg_type == "submit_text":
        if ctx.runner is None:
            await _send_error(websocket, "Session not started. Send start_session first.")
            return True
        if ctx.runner.state_machine.state not in {
            InterviewState.WAITING_FOR_USER,
            InterviewState.USER_SPEAKING,
        }:
            await _send_error(
                websocket,
                f"Cannot submit answer while in state {ctx.runner.state_machine.state.value}.",
            )
            return True
        text = str(payload.get("text", "")).strip()
        if not text:
            await _send_error(websocket, "Text answer cannot be empty.")
        else:
            await _send_state(websocket, InterviewState.PROCESSING_TURN, ctx.runner)
            await _process_transcript_turn(websocket, text, ctx, tts)
    elif msg_type == "end_session":
        if ctx.runner is not None:
            state = ctx.runner.state_machine.force_end_interview()
            await _send_state(websocket, state, ctx.runner)
            report = await _finalize_report_payload(
                ctx, ctx.runner.state_machine.build_summary_metrics()
            )
            await websocket.send_json({"type": "final_report", "report": report})
        return False
    else:
        await _send_error(websocket, f"Unsupported message type: '{msg_type}'")

    return True


@router.websocket("/ws/interview/{session_id}")
async def interview_websocket(websocket: WebSocket, session_id: str) -> None:
    """Real-time bidirectional voice interview endpoint."""
    await websocket.accept()
    ctx = ActiveWSContext()

    stt: WhisperSTTService = websocket.app.state.stt_service
    tts: PiperTTSService = websocket.app.state.tts_service
    llm: OllamaInterviewClient = websocket.app.state.llm_client
    vision_analyzer: Optional[VisionEngagementAnalyzer] = getattr(
        websocket.app.state, "vision_analyzer", None
    )

    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break

            if message.get("bytes") is not None:
                if ctx.runner is None or ctx.runner.state_machine.state not in {
                    InterviewState.WAITING_FOR_USER,
                    InterviewState.USER_SPEAKING,
                }:
                    continue
                chunk = message["bytes"]
                if len(ctx.audio_buffer) + len(chunk) > MAX_AUDIO_BYTES:
                    ctx.audio_buffer.clear()
                    await _send_error(
                        websocket,
                        "Audio recording exceeded 15 MB limit. Please answer more concisely.",
                    )
                    continue
                ctx.audio_buffer.extend(chunk)
                continue

            raw_text = message.get("text")
            if raw_text is None:
                continue

            try:
                payload = json.loads(raw_text)
                if not isinstance(payload, dict):
                    await _send_error(websocket, "JSON message must be an object.")
                    continue
            except Exception:
                await _send_error(websocket, "Invalid JSON frame received.")
                continue

            try:
                keep_open = await _handle_json_message(
                    websocket, session_id, payload, ctx, stt, tts, llm, vision_analyzer
                )
                if not keep_open:
                    await websocket.close()
                    break
            except (
                InvalidStateTransitionError,
                OllamaServiceError,
                ValueError,
                FileNotFoundError,
            ) as exc:
                await _send_error(websocket, str(exc))
                if ctx.runner is not None:
                    recovered = ctx.runner.state_machine.recover_from_processing_error()
                    await _send_state(websocket, recovered, ctx.runner)
            except Exception as exc:
                traceback.print_exc()
                await _send_error(
                    websocket,
                    f"Server processing error ({type(exc).__name__}): {exc}",
                )
                if ctx.runner is not None:
                    recovered = ctx.runner.state_machine.recover_from_processing_error()
                    await _send_state(websocket, recovered, ctx.runner)

    except WebSocketDisconnect:
        pass
