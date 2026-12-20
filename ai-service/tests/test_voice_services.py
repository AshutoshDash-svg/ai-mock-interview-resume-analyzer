"""Unit tests for TTS text sanitizer and STT speech metric helpers."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import wave

import numpy as np

from app.services.stt_service import (
    WhisperSTTService,
    calculate_wpm,
    extract_filler_words,
    is_cuda_runtime_error,
    load_audio_16khz_mono,
)
from app.services.tts_service import PiperTTSService, clean_text_for_speech


class TestTTSService(unittest.TestCase):
    """Tests markdown cleanup and Piper wrapper behavior without model files."""

    def test_clean_text_for_speech_strips_markdown_and_formats_big_o(self) -> None:
        raw = "**Great start!** Arrays give `O(1)` lookup:\n- Continuous memory\n- Direct indexing"
        cleaned = clean_text_for_speech(raw)
        self.assertEqual(
            cleaned,
            "Great start! Arrays give order of 1 lookup: Continuous memory Direct indexing",
        )

    def test_synthesize_rejects_empty_text(self) -> None:
        service = PiperTTSService(model_path="dummy.onnx")
        with self.assertRaises(ValueError):
            service.synthesize_to_wav_bytes("   ***   ")

    def test_synthesize_calls_piper_voice_and_returns_wav_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            model_file = Path(tmp_dir) / "test.onnx"
            config_file = Path(tmp_dir) / "test.onnx.json"
            model_file.write_bytes(b"fake-onnx")
            config_file.write_text("{}", encoding="utf-8")

            mock_voice = MagicMock()

            def fake_synthesize(
                text: str, wav_file: object, syn_config: object = None
            ) -> None:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)
                wav_file.setframerate(22050)
                wav_file.writeframes(b"\x00\x00" * 100)

            mock_voice.synthesize_wav.side_effect = fake_synthesize

            with patch("app.services.tts_service.PiperVoice.load", return_value=mock_voice):
                service = PiperTTSService(model_path=model_file)
                wav_bytes = service.synthesize_to_wav_bytes("Hello **candidate**!")

            self.assertTrue(wav_bytes.startswith(b"RIFF"))
            mock_voice.synthesize_wav.assert_called_once()
            passed_text = mock_voice.synthesize_wav.call_args.args[0]
            self.assertEqual(passed_text, "Hello candidate!")


class TestSTTServiceHelpers(unittest.TestCase):
    """Tests filler detection, WPM math, direct WAV loading, and error guards."""

    def test_extract_filler_words_uses_word_boundaries(self) -> None:
        transcript = "Um, I like built a likely umbrella tracker, actually like twice."
        counts = extract_filler_words(transcript)
        self.assertEqual(counts, {"um": 1, "like": 2, "actually": 1})

    def test_calculate_wpm(self) -> None:
        self.assertEqual(calculate_wpm(60, 30.0), 120.0)
        self.assertEqual(calculate_wpm(0, 10.0), 0.0)
        self.assertEqual(calculate_wpm(10, 0.0), 0.0)

    def test_load_audio_16khz_mono_reads_native_wav_without_ffmpeg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            wav_path = Path(tmp_dir) / "native_16k.wav"
            samples = np.array([0, 16384, -16384], dtype=np.int16)
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                wf.writeframes(samples.tobytes())

            with patch("app.services.stt_service.convert_to_16khz_wav") as mock_ffmpeg:
                arr = load_audio_16khz_mono(wav_path)
                mock_ffmpeg.assert_not_called()

            self.assertEqual(arr.dtype, np.float32)
            self.assertEqual(len(arr), 3)
            self.assertAlmostEqual(float(arr[1]), 0.5, places=4)

    def test_is_cuda_runtime_error_distinguishes_real_bugs(self) -> None:
        self.assertTrue(
            is_cuda_runtime_error(RuntimeError("Library cublas64_12.dll is not found"))
        )
        self.assertFalse(
            is_cuda_runtime_error(TypeError("open() got unexpected keyword argument"))
        )

    def test_transcribe_missing_file_raises(self) -> None:
        stt = WhisperSTTService(model_size="base.en", device="cpu")
        with self.assertRaises(FileNotFoundError):
            stt.transcribe_file("does_not_exist_123.wav")


if __name__ == "__main__":
    unittest.main()
