r"""Interactive end-to-end smoke test for Piper TTS + faster-whisper STT.

Usage (from ai-service/):
  .\.venv\Scripts\python.exe scripts/test_voice_pipeline.py
  .\.venv\Scripts\python.exe scripts/test_voice_pipeline.py path/to/your_voice.wav
"""

from pathlib import Path
import sys
import time

from dotenv import load_dotenv

# Allow running directly as a script from ai-service/
AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

load_dotenv(AI_SERVICE_ROOT / ".env")

from app.services.stt_service import WhisperSTTService
from app.services.tts_service import PiperTTSService


def main() -> None:
    sample_question = (
        "Hello! Welcome to your mock interview. "
        "What is the difference between an Array and a Linked List?"
    )

    print("=== 1. Testing Piper TTS (CPU) ===")
    tts = PiperTTSService()
    t0 = time.perf_counter()
    output_wav = AI_SERVICE_ROOT / "temp_audio" / "sample_question.wav"
    tts.synthesize_to_file(sample_question, output_wav)
    tts_ms = (time.perf_counter() - t0) * 1000
    print(f"Generated WAV: {output_wav} ({tts_ms:.0f} ms)")

    target_audio = Path(sys.argv[1]) if len(sys.argv) > 1 else output_wav
    print(f"\n=== 2. Testing faster-whisper STT on: {target_audio.name} ===")
    stt = WhisperSTTService()

    # Separate model load from warm transcription to mirror real interview latency
    t_load = time.perf_counter()
    stt._load_model()
    load_ms = (time.perf_counter() - t_load) * 1000

    t1 = time.perf_counter()
    result = stt.transcribe_file(
        target_audio,
        initial_prompt="Array, Linked List, Python, FastAPI, MongoDB",
    )
    stt_ms = (time.perf_counter() - t1) * 1000

    print(f"Device used   : {result.device_used}")
    print(f"Model load    : {load_ms:.0f} ms (once at server startup)")
    print(f"Transcribe    : {stt_ms:.0f} ms (per spoken answer)")
    print(f"Audio duration: {result.duration_seconds} s")
    print(f"Word count    : {result.word_count} | WPM: {result.estimated_wpm}")
    print(f"Fillers found : {result.filler_word_counts}")
    print(f"Transcript    : {result.text}")


if __name__ == "__main__":
    main()
