"""Benchmark local faster-whisper transcription latency, RAM footprint, and keyword recall.

Usage (from ai-service/):
  .\\.venv\\Scripts\\python.exe scripts\\benchmark_whisper.py --models base.en
  .\\.venv\\Scripts\\python.exe scripts\\benchmark_whisper.py --models base.en small.en
"""

import argparse
import gc
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from typing import Dict, List

import psutil

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from app.services.stt_service import WhisperSTTService  # noqa: E402
from app.services.tts_service import PiperTTSService  # noqa: E402

SAMPLE_REFERENCE_TEXT = (
    "Hello! In my BTech project, I built a FastAPI and MongoDB backend using "
    "PyMuPDF for ATS scoring, JWT authentication, and React WebSockets."
)
TECHNICAL_KEYWORDS = (
    "btech",
    "fastapi",
    "mongodb",
    "pymupdf",
    "ats",
    "jwt",
    "react",
    "websockets",
)
RESUME_INITIAL_PROMPT = (
    "BTech, FastAPI, MongoDB, PyMuPDF, ATS, JWT authentication, React WebSockets"
)


def _normalize_tokens(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def _keyword_recall(transcript: str, keywords: tuple[str, ...]) -> Dict[str, object]:
    joined = "".join(_normalize_tokens(transcript))
    words = set(_normalize_tokens(transcript))
    matched = [kw for kw in keywords if kw in words or kw in joined]
    return {
        "matched": len(matched),
        "total": len(keywords),
        "pct": round((len(matched) / max(1, len(keywords))) * 100.0, 1),
        "missing": [kw for kw in keywords if kw not in matched],
    }


def benchmark_model(
    model_size: str,
    audio_path: Path,
    device: str,
    cpu_threads: int,
) -> None:
    proc = psutil.Process(os.getpid())
    rss_before_mb = proc.memory_info().rss / (1024 * 1024)

    stt = WhisperSTTService(
        model_size=model_size,
        device=device,
        cpu_threads=cpu_threads,
    )
    try:
        t0 = time.perf_counter()
        stt._load_model()
        load_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        rss_after_mb = proc.memory_info().rss / (1024 * 1024)
        ram_delta_mb = round(max(0.0, rss_after_mb - rss_before_mb), 1)

        t1 = time.perf_counter()
        no_prompt_res = stt.transcribe_file(audio_path, initial_prompt=None)
        no_prompt_ms = round((time.perf_counter() - t1) * 1000.0, 1)

        t2 = time.perf_counter()
        prompt_res = stt.transcribe_file(audio_path, initial_prompt=RESUME_INITIAL_PROMPT)
        prompt_ms = round((time.perf_counter() - t2) * 1000.0, 1)

        recall_plain = _keyword_recall(no_prompt_res.text, TECHNICAL_KEYWORDS)
        recall_hint = _keyword_recall(prompt_res.text, TECHNICAL_KEYWORDS)

        print(f"\n=== Model: {stt.model_size} (device={stt.active_device}, threads={cpu_threads}) ===")
        print(f"Model load time : {load_ms} ms | Process RSS delta: +{ram_delta_mb} MB")
        print(f"No prompt ({no_prompt_ms} ms) | Tech recall: {recall_plain['matched']}/{recall_plain['total']} ({recall_plain['pct']}%)")
        print(f"  Transcript    : {no_prompt_res.text}")
        if recall_plain["missing"]:
            print(f"  Missed terms  : {recall_plain['missing']}")
        print(f"With prompt ({prompt_ms} ms) | Tech recall: {recall_hint['matched']}/{recall_hint['total']} ({recall_hint['pct']}%)")
        print(f"  Transcript    : {prompt_res.text}")
        if recall_hint["missing"]:
            print(f"  Missed terms  : {recall_hint['missing']}")
    finally:
        stt.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark faster-whisper models locally.")
    parser.add_argument(
        "--models",
        nargs="+",
        default=["base.en"],
        help="Whisper model sizes to benchmark (e.g., base.en small.en)",
    )
    parser.add_argument("--device", default="cpu", choices=["cpu", "cuda"])
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--audio", type=Path, default=None, help="Optional WAV/WebM audio path")
    args = parser.parse_args()

    temp_wav: Path | None = None
    try:
        if args.audio is not None:
            target_audio = args.audio
        else:
            fd, tmp_name = tempfile.mkstemp(suffix=".wav")
            os.close(fd)
            temp_wav = Path(tmp_name)
            tts = PiperTTSService()
            tts.synthesize_to_file(SAMPLE_REFERENCE_TEXT, temp_wav)
            del tts
            gc.collect()
            target_audio = temp_wav
            print(f"Synthesized benchmark sample via Piper TTS: {target_audio}")
            print(f"Reference text: {SAMPLE_REFERENCE_TEXT}")

        for model_size in args.models:
            try:
                benchmark_model(model_size, target_audio, args.device, args.threads)
            except MemoryError as exc:
                print(
                    f"\n[Skipped {model_size}] Insufficient free RAM/virtual memory in this process ({exc}).\n"
                    "Tip: Stop background Python/browser processes or run directly in Windows PowerShell."
                )
    finally:
        if temp_wav and temp_wav.exists():
            temp_wav.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
