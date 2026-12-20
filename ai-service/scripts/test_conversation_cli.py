r"""Interactive CLI conversational mock interview using live Ollama (+ optional Piper TTS).

Usage (from ai-service/):
  .\.venv\Scripts\python.exe scripts/test_conversation_cli.py
  .\.venv\Scripts\python.exe scripts/test_conversation_cli.py --mode real --speak
"""

import argparse
import asyncio
import json
from pathlib import Path
import sys
import time

from dotenv import load_dotenv

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

load_dotenv(AI_SERVICE_ROOT / ".env")

from app.engine.conversational_runner import ConversationalInterviewRunner
from app.engine.state_machine import DifficultyLevel, InterviewMode
from app.services.llm_interviewer import OllamaInterviewClient, OllamaServiceError
from app.services.tts_service import PiperTTSService


def speak_aloud(tts: PiperTTSService, text: str) -> None:
    """Play Piper TTS audio synchronously via Windows built-in winsound."""
    import winsound

    wav_bytes = tts.synthesize_to_wav_bytes(text)
    winsound.PlaySound(wav_bytes, winsound.SND_MEMORY)


async def run_cli_interview(mode: InterviewMode, speak: bool, max_questions: int) -> None:
    llm = OllamaInterviewClient()
    print(f"Checking Ollama at {llm.base_url} (model: {llm.model})...")
    try:
        installed = await llm.health_check()
    except OllamaServiceError as exc:
        print(f"ERROR: {exc}")
        return

    print(f"Ollama online! Installed models: {installed}")
    tts = PiperTTSService() if speak else None

    runner = ConversationalInterviewRunner(
        session_id="cli-demo-001",
        job_role="Python Backend Developer",
        mode=mode,
        initial_difficulty=DifficultyLevel.MEDIUM,
        max_core_questions=max_questions,
        max_follow_ups_per_topic=1,
        resume_summary="Skills: Python, FastAPI, MongoDB, React, Data Structures.",
        llm_client=llm,
    )

    t0 = time.perf_counter()
    turn = await runner.start()
    print(f"\n[AI ({turn.difficulty.value}) | {(time.perf_counter()-t0):.2f}s]: {turn.spoken_text}")
    if tts:
        speak_aloud(tts, turn.spoken_text)

    while not turn.is_completed:
        runner.mark_ai_finished_speaking()
        answer = input("\n[You]: ").strip()
        if answer.lower() in {"exit", "quit"}:
            print("Ending session early.")
            break

        t1 = time.perf_counter()
        turn = await runner.submit_answer(answer)
        elapsed = time.perf_counter() - t1

        if turn.visible_feedback:
            print("\n--- Practice Mode Immediate Feedback ---")
            print(f"Score   : {turn.visible_feedback['overall_score']} / 10")
            if turn.visible_feedback["incorrect_statements"]:
                print(f"Mistakes: {turn.visible_feedback['incorrect_statements']}")
            if turn.visible_feedback["missing_concepts"]:
                print(f"Missing : {turn.visible_feedback['missing_concepts']}")
            print("----------------------------------------")

        tag = "Follow-Up" if turn.is_follow_up else "AI"
        q_progress = f"Core Q {runner.state_machine.core_questions_asked}/{runner.state_machine.max_core_questions}"
        print(f"\n[{tag} | {q_progress} | {turn.difficulty.value} | {elapsed:.2f}s]: {turn.spoken_text}")
        if tts:
            speak_aloud(tts, turn.spoken_text)

    if turn.final_summary:
        print("\n=== FINAL INTERVIEW REPORT ===")
        print(json.dumps(turn.final_summary, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Test live Ollama conversational interview.")
    parser.add_argument("--mode", choices=["practice", "real"], default="practice")
    parser.add_argument("--speak", action="store_true", help="Speak AI responses via Piper TTS.")
    parser.add_argument("--questions", type=int, default=2, help="Number of core questions.")
    args = parser.parse_args()

    asyncio.run(
        run_cli_interview(
            mode=InterviewMode(args.mode),
            speak=args.speak,
            max_questions=args.questions,
        )
    )


if __name__ == "__main__":
    main()
