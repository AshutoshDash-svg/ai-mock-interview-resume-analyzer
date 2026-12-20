"""Automated tests for Librosa audio delivery metrics and OpenCV/MediaPipe engagement."""

import base64
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

import cv2
import numpy as np

from app.services.audio_analyzer import analyze_audio_waveform
from app.services.vision_analyzer import (
    FrameEngagementResult,
    SessionVisionTracker,
    VisionEngagementAnalyzer,
    estimate_head_pose_degrees,
)


class TestAudioAnalyzer(unittest.TestCase):
    """Verifies pause detection, speaking ratio, and quiet-audio handling."""

    def test_detects_hesitation_pause_between_speech_segments(self) -> None:
        sr = 16000
        t = np.linspace(0, 1.0, sr, endpoint=False, dtype=np.float32)
        tone = 0.25 * np.sin(2.0 * np.pi * 180.0 * t).astype(np.float32)
        silence = np.zeros(int(1.2 * sr), dtype=np.float32)  # 1.2s pause >= 0.8s

        waveform = np.concatenate([tone, silence, tone])
        metrics = analyze_audio_waveform(waveform, sample_rate=sr)

        self.assertAlmostEqual(metrics.total_duration_sec, 3.2, places=1)
        self.assertEqual(metrics.pause_count, 1)
        self.assertGreaterEqual(metrics.longest_pause_sec, 1.0)
        self.assertGreater(metrics.speech_ratio_pct, 50.0)
        self.assertLess(metrics.speech_ratio_pct, 75.0)

    def test_silent_waveform_reports_low_volume(self) -> None:
        waveform = np.zeros(16000, dtype=np.float32)
        metrics = analyze_audio_waveform(waveform, sample_rate=16000)
        self.assertEqual(metrics.pause_count, 0)
        self.assertEqual(metrics.clarity_label, "Low Volume / Quiet")


class TestVisionEngagement(unittest.TestCase):
    """Verifies frame decoding, 3D pose angle computation, and session tracking."""

    def test_blank_frame_reports_no_face(self) -> None:
        analyzer = VisionEngagementAnalyzer(model_path="missing_model.task")
        blank = np.zeros((240, 320, 3), dtype=np.uint8)
        ok, jpg = cv2.imencode(".jpg", blank)
        self.assertTrue(ok)
        b64 = base64.b64encode(jpg.tobytes()).decode("ascii")

        result = analyzer.analyze_base64_frame(f"data:image/jpeg;base64,{b64}")
        self.assertIsNotNone(result)
        self.assertFalse(result.face_detected)
        self.assertFalse(result.looking_at_screen)

    def test_estimate_head_pose_degrees_with_frontal_landmarks(self) -> None:
        # Build 478 landmarks aligned proportionally with FACE_3D_MODEL_POINTS
        landmarks = [SimpleNamespace(x=0.5, y=0.5) for _ in range(478)]
        landmarks[1] = SimpleNamespace(x=0.50, y=0.50)    # Nose tip
        landmarks[152] = SimpleNamespace(x=0.50, y=0.67)  # Chin
        landmarks[33] = SimpleNamespace(x=0.41, y=0.41)   # Left eye outer
        landmarks[263] = SimpleNamespace(x=0.59, y=0.41)  # Right eye outer
        landmarks[61] = SimpleNamespace(x=0.44, y=0.58)   # Left mouth
        landmarks[291] = SimpleNamespace(x=0.56, y=0.58)  # Right mouth

        yaw, pitch = estimate_head_pose_degrees(landmarks, 640, 480)
        self.assertLess(abs(yaw), 15.0)
        self.assertLess(abs(pitch), 15.0)

        # Turn head sharply to the side -> yaw angle should exceed threshold
        landmarks[1] = SimpleNamespace(x=0.33, y=0.50)
        turned_yaw, _ = estimate_head_pose_degrees(landmarks, 640, 480)
        self.assertGreater(abs(turned_yaw), 25.0)

    def test_mediapipe_branch_with_mocked_landmarker(self) -> None:
        landmarks = [SimpleNamespace(x=0.5, y=0.5) for _ in range(478)]
        landmarks[1] = SimpleNamespace(x=0.50, y=0.50)
        landmarks[152] = SimpleNamespace(x=0.50, y=0.68)
        landmarks[33] = SimpleNamespace(x=0.40, y=0.42)
        landmarks[263] = SimpleNamespace(x=0.60, y=0.42)
        landmarks[61] = SimpleNamespace(x=0.43, y=0.60)
        landmarks[291] = SimpleNamespace(x=0.57, y=0.60)

        analyzer = VisionEngagementAnalyzer()
        analyzer._engine_mode = "mediapipe"
        analyzer._landmarker = MagicMock()
        analyzer._landmarker.detect.return_value = SimpleNamespace(
            face_landmarks=[landmarks]
        )

        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        res = analyzer.analyze_bgr_frame(frame)
        self.assertTrue(res.face_detected)
        self.assertTrue(res.looking_at_screen)
        self.assertEqual(res.engine_used, "mediapipe")

    def test_session_vision_tracker_aggregates_percentages(self) -> None:
        tracker = SessionVisionTracker()
        tracker.record(FrameEngagementResult(True, True, 4.0, 2.0, "mediapipe"))
        tracker.record(FrameEngagementResult(True, False, 32.0, 5.0, "mediapipe"))
        tracker.record(FrameEngagementResult(False, False, None, None, "mediapipe"))
        tracker.record(FrameEngagementResult(True, True, 6.0, 1.0, "mediapipe"))

        summary = tracker.build_summary()
        self.assertEqual(summary["frames_analyzed"], 4)
        self.assertEqual(summary["face_presence_pct"], 75.0)
        self.assertEqual(summary["screen_attention_pct"], 50.0)
        self.assertEqual(summary["engine_used"], "mediapipe")


if __name__ == "__main__":
    unittest.main()
