"""Local Speech-to-Text (STT) service powered by faster-whisper.

Decodes audio cleanly into 16 kHz mono float32 NumPy waveforms via wave/FFmpeg
(avoiding PyAV metadata_errors issues), supports GPU CUDA with targeted CPU
int8 fallback, and calculates transparent WPM and filler-word counts.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import gc
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Dict, List, Optional, Tuple
import wave

from faster_whisper import WhisperModel
import numpy as np

from app.services.audio_analyzer import AudioDeliveryMetrics, analyze_audio_waveform

TARGET_SAMPLE_RATE = 16000

FILLER_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("um", re.compile(r"\bum+\b", re.IGNORECASE)),
    ("uh", re.compile(r"\buh+\b", re.IGNORECASE)),
    ("er", re.compile(r"\ber+\b", re.IGNORECASE)),
    ("like", re.compile(r"\blike\b", re.IGNORECASE)),
    ("basically", re.compile(r"\bbasically\b", re.IGNORECASE)),
    ("actually", re.compile(r"\bactually\b", re.IGNORECASE)),
    ("literally", re.compile(r"\bliterally\b", re.IGNORECASE)),
    ("you know", re.compile(r"\byou\s+know\b", re.IGNORECASE)),
    ("sort of", re.compile(r"\bsort\s+of\b", re.IGNORECASE)),
    ("kind of", re.compile(r"\bkind\s+of\b", re.IGNORECASE)),
)


def extract_filler_words(transcript: str) -> Dict[str, int]:
    """Count occurrences of common filler words using word-boundary matches."""
    counts: Dict[str, int] = {}
    if not transcript:
        return counts

    for label, pattern in FILLER_PATTERNS:
        matches = pattern.findall(transcript)
        if matches:
            counts[label] = len(matches)
    return counts


def calculate_wpm(word_count: int, duration_seconds: float) -> float:
    """Compute transparent words-per-minute speaking rate."""
    if word_count <= 0 or duration_seconds <= 0.0:
        return 0.0
    return round((word_count / duration_seconds) * 60.0, 1)


@dataclass
class TranscriptSegment:
    """One timed speech segment returned by Whisper."""

    start_sec: float
    end_sec: float
    text: str


@dataclass
class STTResult:
    """Structured transcription and speech delivery metrics."""

    text: str
    duration_seconds: float
    word_count: int
    estimated_wpm: float
    filler_word_counts: Dict[str, int]
    total_filler_words: int
    language: str
    device_used: str
    segments: List[TranscriptSegment] = field(default_factory=list)
    audio_metrics: Optional[AudioDeliveryMetrics] = None


def find_ffmpeg_executable() -> str:
    """Locate ffmpeg from env override, PATH, or standard WinGet install folder."""
    env_path = os.getenv("FFMPEG_PATH")
    if env_path and Path(env_path).exists():
        return env_path

    which_path = shutil.which("ffmpeg")
    if which_path:
        return which_path

    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        winget_root = Path(local_app_data) / "Microsoft" / "WinGet" / "Packages"
        if winget_root.exists():
            matches = list(winget_root.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe"))
            if matches:
                return str(matches[0])

    raise FileNotFoundError(
        "FFmpeg executable not found on PATH. Install FFmpeg or set FFMPEG_PATH."
    )


def convert_to_16khz_wav(input_path: Path, output_path: Path) -> Path:
    """Normalize any audio (.webm/.ogg/.mp3/22kHz WAV) to 16 kHz mono PCM WAV."""
    ffmpeg_bin = find_ffmpeg_executable()
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(input_path),
        "-ar",
        str(TARGET_SAMPLE_RATE),
        "-ac",
        "1",
        "-c:a",
        "pcm_s16le",
        str(output_path),
    ]
    completed = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"FFmpeg audio conversion failed: {completed.stderr.strip()}"
        )
    return output_path


def _read_pcm16_mono_wav(wav_path: Path) -> Optional[np.ndarray]:
    """Read a WAV file directly if already 16 kHz mono 16-bit PCM; else return None."""
    try:
        with wave.open(str(wav_path), "rb") as wf:
            if (
                wf.getframerate() != TARGET_SAMPLE_RATE
                or wf.getnchannels() != 1
                or wf.getsampwidth() != 2
            ):
                return None
            frames = wf.readframes(wf.getnframes())
    except wave.Error:
        return None

    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def load_audio_16khz_mono(audio_path: Path) -> np.ndarray:
    """Load any supported audio file as a normalized 16 kHz mono float32 array."""
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: '{audio_path}'")

    if audio_path.suffix.lower() == ".wav":
        direct_audio = _read_pcm16_mono_wav(audio_path)
        if direct_audio is not None:
            return direct_audio

    fd, tmp_name = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    temp_wav = Path(tmp_name)
    try:
        convert_to_16khz_wav(audio_path, temp_wav)
        converted = _read_pcm16_mono_wav(temp_wav)
        if converted is None:
            raise RuntimeError("Converted WAV file is not 16 kHz mono 16-bit PCM.")
        return converted
    finally:
        if temp_wav.exists():
            temp_wav.unlink()


def is_cuda_runtime_error(exc: Exception) -> bool:
    """Identify CUDA/cuBLAS/cuDNN failures without hiding unrelated code bugs."""
    msg = str(exc).lower()
    cuda_markers = ("cuda", "cublas", "cudnn", "ctranslate2", "out of memory", "gpu")
    return any(marker in msg for marker in cuda_markers)


class WhisperSTTService:
    """Transcribes student audio answers locally with faster-whisper."""

    def __init__(
        self,
        model_size: Optional[str] = None,
        device: Optional[str] = None,
        compute_type: Optional[str] = None,
        cpu_threads: Optional[int] = None,
        beam_size: int = 2,
        local_files_only: bool = False,
    ) -> None:
        self.model_size = model_size or os.getenv("WHISPER_MODEL_SIZE", "base.en")
        self.requested_device = device or os.getenv("WHISPER_DEVICE", "cuda")
        self.compute_type = compute_type or (
            "float16" if self.requested_device == "cuda" else "int8"
        )
        # Limiting CPU threads avoids CTranslate2 OpenMP virtual memory bloat on Windows
        self.cpu_threads = cpu_threads or int(os.getenv("WHISPER_CPU_THREADS", "1"))
        self.beam_size = beam_size
        self.local_files_only = local_files_only
        self.active_device: str = self.requested_device
        self._model: Optional[WhisperModel] = None
        # Dedicated single-thread executor keeps CTranslate2 OpenMP buffers on one OS thread
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whisper")

    def _switch_to_cpu_model(self, reason: Exception) -> WhisperModel:
        """Load CPU int8 model when CUDA libraries or VRAM are unavailable."""
        print(
            f"[WhisperSTTService] CUDA unavailable ({reason}). "
            "Falling back cleanly to CPU int8."
        )
        self._model = WhisperModel(
            self.model_size,
            device="cpu",
            compute_type="int8",
            cpu_threads=self.cpu_threads,
            local_files_only=self.local_files_only,
        )
        self.active_device = "cpu"
        return self._model

    def _load_model(self) -> WhisperModel:
        """Lazy-load WhisperModel and fall back cleanly to CPU if CUDA init fails."""
        if self._model is not None:
            return self._model

        try:
            self._model = WhisperModel(
                self.model_size,
                device=self.requested_device,
                compute_type=self.compute_type,
                cpu_threads=self.cpu_threads,
                local_files_only=self.local_files_only,
            )
            self.active_device = self.requested_device
            return self._model
        except MemoryError as mem_err:
            if self.model_size == "tiny.en":
                raise
            print(
                f"[WhisperSTTService] Low RAM loading '{self.model_size}'. "
                "Attempting fallback to lighter 'tiny.en' on CPU int8."
            )
            previous_size = self.model_size
            try:
                self._model = WhisperModel(
                    "tiny.en",
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=1,
                    local_files_only=self.local_files_only,
                )
                self.model_size = "tiny.en"
                self.active_device = "cpu"
                return self._model
            except Exception as fallback_exc:
                raise MemoryError(
                    f"Low RAM prevented loading Whisper '{previous_size}', and fallback to "
                    f"'tiny.en' was unavailable ({fallback_exc})."
                ) from mem_err
        except Exception as exc:
            if self.requested_device != "cuda" or not is_cuda_runtime_error(exc):
                raise
            return self._switch_to_cpu_model(exc)

    def _run_transcription(
        self, audio_waveform: np.ndarray, initial_prompt: Optional[str]
    ) -> Tuple[List[TranscriptSegment], float, str]:
        """Execute faster-whisper transcription on a 16 kHz mono float32 array."""
        model = self._load_model()
        try:
            raw_segments, info = model.transcribe(
                audio_waveform,
                language="en",
                beam_size=self.beam_size,
                vad_filter=False,  # Keep short fillers/pauses visible
                initial_prompt=initial_prompt,
            )
            segments = [
                TranscriptSegment(
                    start_sec=round(seg.start, 2),
                    end_sec=round(seg.end, 2),
                    text=seg.text.strip(),
                )
                for seg in raw_segments
                if seg.text.strip()
            ]
            return segments, float(info.duration), str(info.language)
        except Exception as exc:
            if self.active_device != "cuda" or not is_cuda_runtime_error(exc):
                raise
            self._switch_to_cpu_model(exc)
            return self._run_transcription(audio_waveform, initial_prompt)

    def transcribe_file(
        self,
        audio_path: str | Path,
        initial_prompt: Optional[str] = None,
    ) -> STTResult:
        """Transcribe an audio file (.wav, .webm, .mp3, etc.) and return metrics."""
        source = Path(audio_path)
        audio_waveform = load_audio_16khz_mono(source)
        audio_metrics: Optional[AudioDeliveryMetrics] = None
        try:
            segments, duration_sec, language = self._run_transcription(
                audio_waveform, initial_prompt
            )
            audio_metrics = analyze_audio_waveform(
                audio_waveform, sample_rate=TARGET_SAMPLE_RATE
            )
        finally:
            del audio_waveform
            gc.collect()

        full_text = " ".join(seg.text for seg in segments).strip()
        word_count = len(full_text.split()) if full_text else 0
        fillers = extract_filler_words(full_text)

        return STTResult(
            text=full_text,
            duration_seconds=round(duration_sec, 2),
            word_count=word_count,
            estimated_wpm=calculate_wpm(word_count, duration_sec),
            filler_word_counts=fillers,
            total_filler_words=sum(fillers.values()),
            language=language,
            device_used=self.active_device,
            segments=segments,
            audio_metrics=audio_metrics,
        )

    def transcribe_bytes(
        self,
        audio_bytes: bytes,
        file_extension: str = ".webm",
        initial_prompt: Optional[str] = None,
    ) -> STTResult:
        """Transcribe in-memory audio bytes received over WebSocket."""
        if not audio_bytes:
            raise ValueError("Received empty audio buffer.")

        suffix = file_extension if file_extension.startswith(".") else f".{file_extension}"
        fd, tmp_name = tempfile.mkstemp(suffix=suffix)
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            tmp_path.write_bytes(audio_bytes)
            return self.transcribe_file(tmp_path, initial_prompt=initial_prompt)
        finally:
            if tmp_path.exists():
                tmp_path.unlink()

    async def warmup_async(self) -> None:
        """Preload model on the pinned Whisper thread so turns stay consistent."""
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(self._executor, self._load_model)

    async def transcribe_bytes_async(
        self,
        audio_bytes: bytes,
        file_extension: str = ".webm",
        initial_prompt: Optional[str] = None,
    ) -> STTResult:
        """Run transcription on the pinned single-thread executor without blocking asyncio."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            self._executor,
            self.transcribe_bytes,
            audio_bytes,
            file_extension,
            initial_prompt,
        )

    def close(self) -> None:
        """Release the worker thread pool cleanly at shutdown."""
        self._executor.shutdown(wait=False)
