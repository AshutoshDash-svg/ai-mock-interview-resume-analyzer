"""Tests for pre-interview lighting, posture, framing, and /ai/check-readiness."""

import base64
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

import cv2
from fastapi.testclient import TestClient
import numpy as np

from app.main import create_app
from app.services.readiness_analyzer import evaluate_bgr_readiness
from app.services.vision_analyzer import FrameEngagementResult, VisionEngagementAnalyzer


def _encode_jpg_b64(bgr: np.ndarray) -> str:
    ok, jpg = cv2.imencode(".jpg", bgr)
    assert ok
    return base64.b64encode(jpg.tobytes()).decode("ascii")


class TestReadinessAnalyzer(unittest.TestCase):
    """Verifies lighting, posture, framing, and FastAPI endpoint behavior."""

    def test_dark_frame_without_face_returns_actionable_tips(self) -> None:
        analyzer = VisionEngagementAnalyzer(model_path="missing.task")
        dark = np.full((240, 320, 3), 20, dtype=np.uint8)
        res = evaluate_bgr_readiness(dark, analyzer)

        self.assertFalse(res["isReady"])
        self.assertFalse(res["checks"]["lightingOk"])
        self.assertFalse(res["checks"]["faceDetected"])
        self.assertTrue(any("dark" in t.lower() for t in res["tips"]))

    def test_good_lit_centered_upright_frame_passes_readiness(self) -> None:
        mock_vision = MagicMock(spec=VisionEngagementAnalyzer)
        mock_vision.analyze_bgr_frame.return_value = FrameEngagementResult(
            face_detected=True,
            looking_at_screen=True,
            yaw_deg=3.0,
            pitch_deg=1.0,
            engine_used="mediapipe",
            roll_deg=2.5,
            face_center_x=0.50,
            face_center_y=0.40,
            face_width_ratio=0.22,
            posture_upright=True,
        )
        bright_room = np.full((240, 320, 3), 130, dtype=np.uint8)
        res = evaluate_bgr_readiness(bright_room, mock_vision)

        self.assertTrue(res["isReady"])
        self.assertTrue(res["checks"]["lightingOk"])
        self.assertTrue(res["checks"]["postureUpright"])
        self.assertTrue(res["checks"]["distanceOk"])

    def test_tilted_head_and_too_close_fails_posture_and_distance(self) -> None:
        mock_vision = MagicMock(spec=VisionEngagementAnalyzer)
        mock_vision.analyze_bgr_frame.return_value = FrameEngagementResult(
            face_detected=True,
            looking_at_screen=True,
            yaw_deg=4.0,
            pitch_deg=2.0,
            engine_used="mediapipe",
            roll_deg=22.0,         # Leaning sideways > 12 deg
            face_center_x=0.50,
            face_center_y=0.42,
            face_width_ratio=0.60, # Too close > 0.45
            posture_upright=False,
        )
        bright_room = np.full((240, 320, 3), 130, dtype=np.uint8)
        res = evaluate_bgr_readiness(bright_room, mock_vision)

        self.assertFalse(res["isReady"])
        self.assertFalse(res["checks"]["postureUpright"])
        self.assertFalse(res["checks"]["distanceOk"])

    def test_fastapi_check_readiness_endpoint(self) -> None:
        app = create_app()
        app.state.stt_service = MagicMock()
        mock_vision = MagicMock(spec=VisionEngagementAnalyzer)
        mock_vision.analyze_bgr_frame.return_value = FrameEngagementResult(
            face_detected=True,
            looking_at_screen=True,
            yaw_deg=0.0,
            pitch_deg=0.0,
            engine_used="mediapipe",
            roll_deg=0.0,
            face_center_x=0.5,
            face_center_y=0.4,
            face_width_ratio=0.2,
            posture_upright=True,
        )
        app.state.vision_analyzer = mock_vision

        frame_b64 = _encode_jpg_b64(np.full((240, 320, 3), 125, dtype=np.uint8))
        with TestClient(app) as client:
            resp = client.post("/ai/check-readiness", json={"image_base64": frame_b64})

        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["isReady"])


if __name__ == "__main__":
    unittest.main()
