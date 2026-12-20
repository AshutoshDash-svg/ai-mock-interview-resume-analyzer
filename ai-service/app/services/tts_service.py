"""Local Text-to-Speech (TTS) service powered by Piper ONNX models.

Runs entirely on CPU so GPU VRAM remains dedicated to Whisper STT and Ollama LLM.
"""

import io
import os
import re
import wave
from pathlib import Path
from typing import Optional

from piper_tts import PiperVoice, SynthesisConfig

DEFAULT_VOICE_DIR = Path(__file__).resolve().parents[2] / "models" / "voices"


def clean_text_for_speech(text: str) -> str:
    """Strip markdown syntax and code formatting so Piper speaks naturally."""
    if not text:
        return ""

    # Replace inline code/fences with their inner plain text
    cleaned = re.sub(r"```[\w]*\n?", " ", text)
    cleaned = cleaned.replace("```", " ")
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)

    # Remove bold/italic/heading markers while keeping the words
    cleaned = re.sub(r"(\*\*|__|\*|_)", "", cleaned)
    cleaned = re.sub(r"^\s*#{1,6}\s+", "", cleaned, flags=re.MULTILINE)

    # Convert bullet list prefixes into natural pauses
    cleaned = re.sub(r"^\s*[-*+]\s+", "", cleaned, flags=re.MULTILINE)

    # Normalize O(1) / O(n) notation slightly so speech sounds natural
    cleaned = cleaned.replace("O(1)", "order of 1")
    cleaned = cleaned.replace("O(n)", "order of n")
    cleaned = cleaned.replace("O(log n)", "order of log n")

    # Collapse excess whitespace/newlines into single spaces
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


class PiperTTSService:
    """Synthesizes clean WAV audio bytes from text using a local Piper voice."""

    def __init__(
        self,
        model_path: Optional[str | Path] = None,
        length_scale: float = 1.0,
    ) -> None:
        env_model = os.getenv("PIPER_VOICE_MODEL", "en_US-lessac-medium.onnx")
        resolved = Path(model_path) if model_path else Path(env_model)
        if not resolved.is_absolute():
            resolved = DEFAULT_VOICE_DIR / resolved

        self.model_path = resolved
        self.config_path = Path(f"{resolved}.json")
        self.syn_config = SynthesisConfig(length_scale=length_scale)
        self._voice: Optional[PiperVoice] = None

    def _load_voice(self) -> PiperVoice:
        """Lazy-load the ONNX model on first synthesis call."""
        if self._voice is not None:
            return self._voice

        if not self.model_path.exists():
            raise FileNotFoundError(
                f"Piper voice model not found at '{self.model_path}'. "
                "Download it first with: python -m piper_tts.download_voices "
                "--download-dir models/voices en_US-lessac-medium"
            )
        if not self.config_path.exists():
            raise FileNotFoundError(
                f"Piper voice config not found at '{self.config_path}'."
            )

        self._voice = PiperVoice.load(
            model_path=self.model_path,
            config_path=self.config_path,
            use_cuda=False,  # Keep 0 MB VRAM footprint for GPU services
        )
        return self._voice

    def synthesize_to_wav_bytes(self, text: str) -> bytes:
        """Convert spoken text into complete WAV audio bytes in memory."""
        spoken_text = clean_text_for_speech(text)
        if not spoken_text:
            raise ValueError("Cannot synthesize empty text.")

        voice = self._load_voice()
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            voice.synthesize_wav(
                spoken_text,
                wav_file,
                syn_config=self.syn_config,
            )
        return buffer.getvalue()

    def synthesize_to_file(self, text: str, output_path: str | Path) -> Path:
        """Synthesize text directly to a WAV file on disk."""
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        wav_bytes = self.synthesize_to_wav_bytes(text)
        target.write_bytes(wav_bytes)
        return target
