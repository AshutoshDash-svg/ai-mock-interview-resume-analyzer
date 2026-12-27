"""Automated FastAPI HTTP and WebSocket tests using Starlette TestClient."""

import base64
import unittest
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient

from app.engine.state_machine import TurnEvaluation
from app.main import create_app
from app.services.audio_analyzer import AudioDeliveryMetrics
from app.services.llm_interviewer import OllamaInterviewClient
from app.services.stt_service import STTResult, WhisperSTTService
from app.services.tts_service import PiperTTSService
from app.services.vision_analyzer import FrameEngagementResult, VisionEngagementAnalyzer


def _build_test_app(needs_follow_up: bool = False) -> object:
    """Create FastAPI app with mocked AI services for fast deterministic testing."""
    app = create_app()

    mock_tts = MagicMock(spec=PiperTTSService)
    mock_tts.model_path = MagicMock()
    mock_tts.model_path.name = "en_US-lessac-medium.onnx"
    mock_tts.synthesize_to_wav_bytes.return_value = b"RIFFfakewavbytes"

    mock_stt = MagicMock(spec=WhisperSTTService)
    mock_stt.model_size = "base.en"
    mock_stt.requested_device = "cpu"
    mock_stt.transcribe_bytes_async = AsyncMock(
        return_value=STTResult(
            text="Um arrays use contiguous memory, like unlike linked lists.",
            duration_seconds=3.0,
            word_count=9,
            estimated_wpm=180.0,
            filler_word_counts={"um": 1, "like": 1},
            total_filler_words=2,
            language="en",
            device_used="cpu",
            audio_metrics=AudioDeliveryMetrics(
                total_duration_sec=3.0,
                active_speech_sec=2.4,
                speech_ratio_pct=80.0,
                pause_count=1,
                longest_pause_sec=0.9,
                mean_rms_db=-18.0,
                pitch_std_hz=22.5,
                clarity_label="Clear & Expressive",
            ),
        )
    )

    mock_llm = AsyncMock(spec=OllamaInterviewClient)
    mock_llm.model = "qwen2.5:3b"
    mock_llm.health_check.return_value = ["qwen2.5:3b"]
    mock_llm.generate_opening_question.return_value = {
        "greeting": "Welcome to your interview.",
        "question": "What is the difference between an Array and a Linked List?",
        "topic": "Data Structures",
    }
    mock_llm.evaluate_answer.return_value = TurnEvaluation(
        technical_correctness=7.0,
        conceptual_understanding=6.5,
        relevance=9.0,
        completeness=6.0,
        communication_quality=7.0,
        missing_concepts=["Direct O(1) indexing"],
        ideal_explanation="Arrays allow O(1) direct index lookup.",
        needs_follow_up=needs_follow_up,
    )
    mock_llm.generate_interviewer_reply.return_value = {
        "spoken_reply": "Thank you for sharing that.",
        "next_question": "",
    }
    mock_llm.generate_hiring_and_communication_report.return_value = {
        "hiring_verdict": {
            "decision": "Hired",
            "overall_score": 7.1,
            "summary": "Solid backend fundamentals and clear communication.",
            "decision_reasons": ["Explained contiguous vs node-based memory clearly."],
            "weak_areas": ["Direct O(1) indexing edge case"],
            "improvement_plan": ["Review random access time complexity."],
        },
        "communication_analysis": {
            "talking_style": "Fast-paced delivery with mild fillers",
            "tone_and_professionalism": "Confident and professional.",
            "clarity_and_structure": "Clear direct explanation.",
            "delivery_feedback": "180 WPM with 2 fillers across 1 turn.",
            "style_improvements": ["Slow slightly toward 120-160 WPM."],
        },
    }

    mock_vision = MagicMock(spec=VisionEngagementAnalyzer)
    mock_vision.analyze_base64_frame.return_value = FrameEngagementResult(
        face_detected=True,
        looking_at_screen=True,
        yaw_deg=4.2,
        pitch_deg=1.5,
        engine_used="mediapipe",
    )

    app.state.tts_service = mock_tts
    app.state.stt_service = mock_stt
    app.state.llm_client = mock_llm
    app.state.vision_analyzer = mock_vision
    return app


class TestWebSocketInterviewServer(unittest.TestCase):
    """Covers /health and Practice, Real, and silence-retry WebSocket flows."""

    def test_health_endpoint(self) -> None:
        app = _build_test_app()
        with TestClient(app) as client:
            resp = client.get("/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["ollama_status"], "online")

    def test_practice_mode_binary_audio_websocket_flow(self) -> None:
        app = _build_test_app(needs_follow_up=False)
        with TestClient(app) as client:
            with client.websocket_connect("/ws/interview/ws-test-1") as ws:
                ws.send_json(
                    {
                        "type": "start_session",
                        "mode": "practice",
                        "job_role": "Backend Developer",
                        "difficulty": "medium",
                        "max_questions": 1,
                    }
                )
                state_msg = ws.receive_json()
                self.assertEqual(state_msg["state"], "AI_ASKING")

                ai_turn = ws.receive_json()
                self.assertEqual(ai_turn["type"], "ai_turn")
                self.assertEqual(
                    base64.b64decode(ai_turn["audio_base64"]), b"RIFFfakewavbytes"
                )

                ws.send_json({"type": "tts_playback_finished"})
                self.assertEqual(ws.receive_json()["state"], "WAITING_FOR_USER")

                ws.send_json({"type": "video_frame", "image_base64": "ZmFrZS1qcGVn"})
                vision_evt = ws.receive_json()
                self.assertEqual(vision_evt["type"], "vision_status")
                self.assertTrue(vision_evt["looking_at_screen"])
                self.assertIn("posture_upright", vision_evt)

                ws.send_json({"type": "user_started_speaking"})
                self.assertEqual(ws.receive_json()["state"], "USER_SPEAKING")

                ws.send_bytes(b"fake-webm-audio-bytes")
                ws.send_json({"type": "submit_audio", "format": "webm"})

                self.assertEqual(ws.receive_json()["state"], "PROCESSING_TURN")
                transcript = ws.receive_json()
                self.assertEqual(transcript["type"], "transcript")
                self.assertEqual(transcript["total_filler_words"], 2)
                self.assertEqual(transcript["audio_metrics"]["pause_count"], 1)

                feedback = ws.receive_json()
                self.assertEqual(feedback["type"], "turn_feedback")
                self.assertEqual(feedback["mode"], "practice")

                closing_turn = ws.receive_json()  # state_change COMPLETED
                self.assertEqual(closing_turn["state"], "COMPLETED")
                final_ai = ws.receive_json()
                self.assertTrue(final_ai["is_completed"])

                report = ws.receive_json()
                self.assertEqual(report["type"], "final_report")
                self.assertEqual(report["report"]["speech_summary"]["average_wpm"], 180.0)
                self.assertEqual(report["report"]["speech_summary"]["total_filler_words"], 2)
                self.assertEqual(report["report"]["speech_summary"]["total_pauses"], 1)
                self.assertEqual(report["report"]["vision_summary"]["face_presence_pct"], 100.0)
                self.assertEqual(report["report"]["vision_summary"]["screen_attention_pct"], 100.0)

    def test_real_mode_never_emits_turn_feedback_mid_interview(self) -> None:
        app = _build_test_app(needs_follow_up=False)
        with TestClient(app) as client:
            with client.websocket_connect("/ws/interview/ws-real-1") as ws:
                ws.send_json(
                    {
                        "type": "start_session",
                        "mode": "real",
                        "job_role": "Backend Developer",
                        "max_questions": 1,
                    }
                )
                ws.receive_json()  # state_change
                ws.receive_json()  # ai_turn

                ws.send_json({"type": "tts_playback_finished"})
                ws.receive_json()  # WAITING_FOR_USER

                ws.send_bytes(b"fake-audio")
                ws.send_json({"type": "submit_audio", "format": "wav"})

                received_types = []
                final_report_msg = None
                while True:
                    event = ws.receive_json()
                    received_types.append(event["type"])
                    if event["type"] == "final_report":
                        final_report_msg = event["report"]
                        break

                self.assertNotIn("turn_feedback", received_types)
                self.assertIn("transcript", received_types)
                self.assertIn("final_report", received_types)
                self.assertIsNotNone(final_report_msg)
                self.assertEqual(final_report_msg["hiring_verdict"]["decision"], "Hired")
                self.assertIn("talking_style", final_report_msg["communication_analysis"])
                self.assertEqual(len(final_report_msg["question_reviews"]), 1)

    def test_empty_speech_recovers_to_waiting_for_user(self) -> None:
        app = _build_test_app()
        app.state.stt_service.transcribe_bytes_async.return_value = STTResult(
            text="",
            duration_seconds=1.2,
            word_count=0,
            estimated_wpm=0.0,
            filler_word_counts={},
            total_filler_words=0,
            language="en",
            device_used="cpu",
        )
        with TestClient(app) as client:
            with client.websocket_connect("/ws/interview/ws-silence-1") as ws:
                ws.send_json({"type": "start_session", "mode": "practice", "max_questions": 1})
                ws.receive_json()
                ws.receive_json()
                ws.send_json({"type": "tts_playback_finished"})
                ws.receive_json()

                ws.send_bytes(b"silence")
                ws.send_json({"type": "submit_audio", "format": "webm"})
                self.assertEqual(ws.receive_json()["state"], "PROCESSING_TURN")
                warn = ws.receive_json()
                self.assertEqual(warn["type"], "no_speech_detected")
                recovered = ws.receive_json()
                self.assertEqual(recovered["state"], "WAITING_FOR_USER")

    def test_unexpected_runtime_error_sends_error_and_recovers_state(self) -> None:
        app = _build_test_app()
        app.state.stt_service.transcribe_bytes_async.side_effect = RuntimeError("FFmpeg crashed")
        with TestClient(app) as client:
            with client.websocket_connect("/ws/interview/ws-err-1") as ws:
                ws.send_json({"type": "start_session", "mode": "practice", "max_questions": 1})
                ws.receive_json()
                ws.receive_json()
                ws.send_json({"type": "tts_playback_finished"})
                ws.receive_json()

                ws.send_bytes(b"bad-audio")
                ws.send_json({"type": "submit_audio", "format": "webm"})
                self.assertEqual(ws.receive_json()["state"], "PROCESSING_TURN")
                err = ws.receive_json()
                self.assertEqual(err["type"], "error")
                self.assertIn("FFmpeg crashed", err["message"])
                recovered = ws.receive_json()
                self.assertEqual(recovered["state"], "WAITING_FOR_USER")

    def test_ollama_error_during_submit_text_unlocks_waiting_for_user(self) -> None:
        from app.services.llm_interviewer import OllamaServiceError

        app = _build_test_app()
        app.state.llm_client.evaluate_answer.side_effect = OllamaServiceError("Ollama offline")
        with TestClient(app) as client:
            with client.websocket_connect("/ws/interview/ws-text-err-1") as ws:
                ws.send_json({"type": "start_session", "mode": "practice", "max_questions": 2})
                ws.receive_json()  # AI_ASKING
                ws.receive_json()  # ai_turn
                ws.send_json({"type": "tts_playback_finished"})
                self.assertEqual(ws.receive_json()["state"], "WAITING_FOR_USER")

                ws.send_json({"type": "submit_text", "text": "Here is my answer."})
                self.assertEqual(ws.receive_json()["state"], "PROCESSING_TURN")
                err = ws.receive_json()
                self.assertEqual(err["type"], "error")
                self.assertIn("Ollama offline", err["message"])
                recovered = ws.receive_json()
                self.assertEqual(recovered["state"], "WAITING_FOR_USER")

    def test_pause_and_resume_websocket_blocks_answers_while_paused(self) -> None:
        app = _build_test_app()
        with TestClient(app) as client:
            with client.websocket_connect("/ws/interview/ws-pause-1") as ws:
                ws.send_json({"type": "start_session", "mode": "real", "max_questions": 2})
                state1 = ws.receive_json()
                self.assertEqual(state1["state"], "AI_ASKING")
                self.assertEqual(state1["remaining_questions"], 1)
                ws.receive_json()  # ai_turn

                ws.send_json({"type": "tts_playback_finished"})
                self.assertEqual(ws.receive_json()["state"], "WAITING_FOR_USER")

                ws.send_json({"type": "pause_session"})
                paused_evt = ws.receive_json()
                self.assertEqual(paused_evt["state"], "PAUSED")

                ws.send_json({"type": "submit_text", "text": "Answer during pause"})
                err = ws.receive_json()
                self.assertEqual(err["type"], "error")
                self.assertIn("PAUSED", err["message"])

                ws.send_json({"type": "resume_session"})
                resumed_evt = ws.receive_json()
                self.assertEqual(resumed_evt["state"], "WAITING_FOR_USER")


if __name__ == "__main__":
    unittest.main()
