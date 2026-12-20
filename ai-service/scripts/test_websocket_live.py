r"""Live WebSocket client test against a running FastAPI Uvicorn server.

Start the server in Terminal 1:
  .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

Then run this client in Terminal 2:
  .\.venv\Scripts\python.exe scripts/test_websocket_live.py --mode practice --speak
"""

import argparse
import asyncio
import base64
import json
from pathlib import Path
import sys

from dotenv import load_dotenv
import websockets

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

load_dotenv(AI_SERVICE_ROOT / ".env")

from app.services.tts_service import PiperTTSService


def play_wav_b64(audio_b64: str) -> None:
    """Play WAV audio returned by the server over WebSocket on Windows."""
    import winsound

    if not audio_b64:
        return
    winsound.PlaySound(base64.b64decode(audio_b64), winsound.SND_MEMORY)


async def run_live_ws_test(mode: str, speak: bool, use_voice_answer: bool) -> None:
    uri = "ws://127.0.0.1:8000/ws/interview/live-demo-001"
    print(f"Connecting to {uri}...")

    # Optional synthetic spoken answer via Piper so we test binary STT->LLM->TTS end-to-end
    tts_helper = PiperTTSService() if use_voice_answer else None

    async with websockets.connect(uri, max_size=20 * 1024 * 1024) as ws:
        await ws.send(
            json.dumps(
                {
                    "type": "start_session",
                    "mode": mode,
                    "job_role": "Python Backend Developer",
                    "difficulty": "medium",
                    "max_questions": 2,
                    "max_follow_ups": 1,
                    "resume_summary": "Python, FastAPI, MongoDB, Data Structures",
                }
            )
        )

        while True:
            event = json.loads(await ws.recv())
            etype = event["type"]

            if etype == "state_change":
                print(f"[State] -> {event['state']}")
                if event["state"] == "WAITING_FOR_USER":
                    answer = ""
                    while not answer:
                        answer = await asyncio.to_thread(
                            input, "\n[Your answer] (type text, or 'quit'): "
                        )
                        answer = answer.strip()
                    if answer.lower() in {"quit", "exit"}:
                        await ws.send(json.dumps({"type": "end_session"}))
                        continue

                    if use_voice_answer and tts_helper is not None:
                        wav_bytes = await asyncio.to_thread(
                            tts_helper.synthesize_to_wav_bytes, answer
                        )
                        await ws.send(wav_bytes)
                        await ws.send(json.dumps({"type": "submit_audio", "format": "wav"}))
                    else:
                        await ws.send(json.dumps({"type": "submit_text", "text": answer}))
            elif etype == "turn_feedback":
                print(f"[Practice Feedback] {json.dumps(event['evaluation'])}")
            elif etype == "transcript":
                print(
                    f"[Whisper Transcript | {event['estimated_wpm']} WPM | "
                    f"Fillers: {event['filler_word_counts']}]: {event['text']}"
                )
            elif etype == "ai_turn":
                print(f"\n[AI ({event['difficulty']})]: {event['text']}")
                if speak:
                    await asyncio.to_thread(
                        play_wav_b64, event.get("audio_base64", "")
                    )

                if not event["is_completed"]:
                    await ws.send(json.dumps({"type": "tts_playback_finished"}))
            elif etype == "final_report":
                print("\n=== WEBSOCKET FINAL REPORT ===")
                print(json.dumps(event["report"], indent=2))
                break
            elif etype == "error":
                print(f"[Server Error] {event['message']}")
            elif etype == "no_speech_detected":
                print(f"[Retry] {event['message']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Test live FastAPI WebSocket interview.")
    parser.add_argument("--mode", choices=["practice", "real"], default="practice")
    parser.add_argument("--speak", action="store_true", help="Play AI WAV audio via speakers.")
    parser.add_argument(
        "--voice-loop",
        action="store_true",
        help="Send your answer as binary WAV audio so Whisper STT runs over WebSocket too.",
    )
    args = parser.parse_args()
    asyncio.run(run_live_ws_test(args.mode, args.speak, args.voice_loop))


if __name__ == "__main__":
    main()
