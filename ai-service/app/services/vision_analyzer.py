"""Computer vision visual engagement & sitting posture analyzer using OpenCV + MediaPipe.

Processes sampled webcam frames on CPU (0 MB VRAM) to measure face presence %,
head orientation (yaw/pitch), and upright sitting posture/framing without fake emotions.
"""

import base64
from dataclasses import dataclass
import math
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

DEFAULT_LANDMARKER_PATH = (
    Path(__file__).resolve().parents[2] / "models" / "vision" / "face_landmarker.task"
)

# 3D canonical face model points (mm) in OpenCV camera coords (+X right, +Y down, +Z away from camera)
FACE_3D_MODEL_POINTS = np.array(
    [
        [0.0, 0.0, 0.0],          # 1: Nose tip (closest to camera)
        [0.0, 63.6, 12.5],        # 152: Chin (below nose +Y, deeper +Z)
        [-43.3, -32.7, 26.0],     # 33: Left eye outer corner (-X, above nose -Y, +Z)
        [43.3, -32.7, 26.0],      # 263: Right eye outer corner (+X, above nose -Y, +Z)
        [-28.9, 28.9, 24.1],      # 61: Left mouth corner
        [28.9, 28.9, 24.1],       # 291: Right mouth corner
    ],
    dtype=np.float64,
)
LANDMARK_INDICES = (1, 152, 33, 263, 61, 291)


@dataclass
class FrameEngagementResult:
    """Visual attention and sitting posture geometry for one sampled webcam frame."""

    face_detected: bool
    looking_at_screen: bool
    yaw_deg: Optional[float]
    pitch_deg: Optional[float]
    engine_used: str
    roll_deg: Optional[float] = None
    face_center_x: Optional[float] = None
    face_center_y: Optional[float] = None
    face_width_ratio: Optional[float] = None
    posture_upright: bool = False


def estimate_head_pose_degrees(
    landmarks: Any, image_width: int, image_height: int
) -> Tuple[float, float]:
    """Compute head yaw and pitch angles (degrees) via OpenCV solvePnP."""
    image_points = np.array(
        [
            [landmarks[idx].x * image_width, landmarks[idx].y * image_height]
            for idx in LANDMARK_INDICES
        ],
        dtype=np.float64,
    )

    focal_length = float(image_width)
    center = (image_width / 2.0, image_height / 2.0)
    camera_matrix = np.array(
        [
            [focal_length, 0.0, center[0]],
            [0.0, focal_length, center[1]],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    dist_coeffs = np.zeros((4, 1), dtype=np.float64)

    ok, rot_vec, _ = cv2.solvePnP(
        FACE_3D_MODEL_POINTS,
        image_points,
        camera_matrix,
        dist_coeffs,
        flags=cv2.SOLVEPNP_ITERATIVE,
    )
    if not ok:
        return 0.0, 0.0

    rot_mat, _ = cv2.Rodrigues(rot_vec)
    sy = math.sqrt(rot_mat[0, 0] ** 2 + rot_mat[1, 0] ** 2)
    if sy > 1e-6:
        pitch = math.degrees(math.atan2(rot_mat[2, 1], rot_mat[2, 2]))
        yaw = math.degrees(math.atan2(-rot_mat[2, 0], sy))
    else:
        pitch = math.degrees(math.atan2(-rot_mat[1, 2], rot_mat[1, 1]))
        yaw = math.degrees(math.atan2(-rot_mat[2, 0], sy))

    return round(yaw, 1), round(pitch, 1)


def compute_landmark_framing(
    landmarks: Any, image_width: int, image_height: int
) -> Tuple[float, float, float, float]:
    """Return (center_x, center_y, width_ratio, roll_deg) from eye and face landmarks."""
    xs = [float(lm.x) for lm in landmarks]
    ys = [float(lm.y) for lm in landmarks]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)

    center_x = round((min_x + max_x) / 2.0, 3)
    center_y = round((min_y + max_y) / 2.0, 3)
    width_ratio = round(max(0.0, max_x - min_x), 3)

    # Eye line angle measures head roll tilt (leaning sideways)
    dx = (landmarks[263].x - landmarks[33].x) * image_width
    dy = (landmarks[263].y - landmarks[33].y) * image_height
    roll_deg = round(math.degrees(math.atan2(dy, dx)), 1) if abs(dx) > 1e-3 else 0.0

    return center_x, center_y, width_ratio, roll_deg


def is_upright_posture(
    center_x: float, center_y: float, width_ratio: float, roll_deg: float
) -> bool:
    """Check whether the candidate is seated upright, centered, and at natural distance."""
    return (
        0.25 <= center_x <= 0.75
        and 0.18 <= center_y <= 0.65
        and 0.10 <= width_ratio <= 0.45
        and abs(roll_deg) <= 12.0
    )


def decode_base64_image(image_base64: str) -> Optional[np.ndarray]:
    """Decode a data-URI or raw base64 JPEG/PNG string into a BGR OpenCV image."""
    if not image_base64:
        return None
    raw = image_base64.split(",", 1)[-1].strip()
    try:
        img_bytes = base64.b64decode(raw)
    except Exception:
        return None
    arr = np.frombuffer(img_bytes, dtype=np.uint8)
    if arr.size == 0:
        return None
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


class VisionEngagementAnalyzer:
    """Evaluates face presence, head orientation, and upright posture on CPU."""

    def __init__(self, model_path: Optional[str | Path] = None) -> None:
        env_model = os.getenv("FACE_LANDMARKER_MODEL", "")
        self.model_path = Path(model_path or env_model or DEFAULT_LANDMARKER_PATH)
        self._landmarker: Optional[Any] = None
        self._haar: Optional[cv2.CascadeClassifier] = None
        self._engine_mode: Optional[str] = None

    def _init_engine(self) -> str:
        if self._engine_mode is not None:
            return self._engine_mode

        if self.model_path.exists():
            from mediapipe.tasks.python import BaseOptions, vision

            options = vision.FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(self.model_path)),
                num_faces=1,
                min_face_detection_confidence=0.5,
                min_face_presence_confidence=0.5,
            )
            self._landmarker = vision.FaceLandmarker.create_from_options(options)
            self._engine_mode = "mediapipe"
            return self._engine_mode

        haar_path = os.path.join(
            cv2.data.haarcascades, "haarcascade_frontalface_default.xml"
        )
        self._haar = cv2.CascadeClassifier(haar_path)
        self._engine_mode = "opencv_haar_fallback"
        return self._engine_mode

    def analyze_bgr_frame(self, bgr_image: np.ndarray) -> FrameEngagementResult:
        """Analyze one BGR image frame for face presence, attention, and posture."""
        if bgr_image is None or bgr_image.size == 0:
            return FrameEngagementResult(False, False, None, None, "none")

        mode = self._init_engine()
        height, width = bgr_image.shape[:2]

        if mode == "mediapipe" and self._landmarker is not None:
            import mediapipe as mp

            rgb = cv2.cvtColor(bgr_image, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            result = self._landmarker.detect(mp_image)
            if not result.face_landmarks:
                return FrameEngagementResult(False, False, None, None, "mediapipe")

            landmarks = result.face_landmarks[0]
            yaw, pitch = estimate_head_pose_degrees(landmarks, width, height)
            cx, cy, w_ratio, roll = compute_landmark_framing(landmarks, width, height)
            looking = abs(yaw) <= 25.0 and abs(pitch) <= 20.0
            upright = is_upright_posture(cx, cy, w_ratio, roll)
            return FrameEngagementResult(
                face_detected=True,
                looking_at_screen=looking,
                yaw_deg=yaw,
                pitch_deg=pitch,
                engine_used="mediapipe",
                roll_deg=roll,
                face_center_x=cx,
                face_center_y=cy,
                face_width_ratio=w_ratio,
                posture_upright=upright,
            )

        gray = cv2.cvtColor(bgr_image, cv2.COLOR_BGR2GRAY)
        faces = self._haar.detectMultiScale(
            gray, scaleFactor=1.15, minNeighbors=4, minSize=(48, 48)
        )
        if len(faces) == 0:
            return FrameEngagementResult(False, False, None, None, "opencv_haar_fallback")

        x, y, w, h = faces[0]
        cx = round((x + w / 2.0) / max(1.0, float(width)), 3)
        cy = round((y + h / 2.0) / max(1.0, float(height)), 3)
        w_ratio = round(w / max(1.0, float(width)), 3)
        looking = 0.25 <= cx <= 0.75
        upright = is_upright_posture(cx, cy, w_ratio, 0.0)
        return FrameEngagementResult(
            face_detected=True,
            looking_at_screen=looking,
            yaw_deg=0.0,
            pitch_deg=0.0,
            engine_used="opencv_haar_fallback",
            roll_deg=0.0,
            face_center_x=cx,
            face_center_y=cy,
            face_width_ratio=w_ratio,
            posture_upright=upright,
        )

    def analyze_base64_frame(self, image_base64: str) -> Optional[FrameEngagementResult]:
        """Decode base64 frame and analyze; returns None if payload is unreadable."""
        bgr = decode_base64_image(image_base64)
        if bgr is None:
            return None
        return self.analyze_bgr_frame(bgr)


class SessionVisionTracker:
    """Aggregates sampled webcam frames across an entire interview session."""

    def __init__(self) -> None:
        self.frames_analyzed: int = 0
        self.face_present_frames: int = 0
        self.screen_attention_frames: int = 0
        self.posture_upright_frames: int = 0
        self.abs_yaws: List[float] = []
        self.engine_used: str = "none"

    def record(self, frame_result: Optional[FrameEngagementResult]) -> None:
        if frame_result is None:
            return
        self.frames_analyzed += 1
        if frame_result.engine_used != "none":
            self.engine_used = frame_result.engine_used
        if frame_result.face_detected:
            self.face_present_frames += 1
        if frame_result.looking_at_screen:
            self.screen_attention_frames += 1
        if frame_result.posture_upright:
            self.posture_upright_frames += 1
        if frame_result.yaw_deg is not None:
            self.abs_yaws.append(abs(frame_result.yaw_deg))

    def build_summary(self) -> Dict[str, object]:
        """Return honest visual engagement & posture percentages."""
        if self.frames_analyzed == 0:
            return {
                "frames_analyzed": 0,
                "face_presence_pct": 0.0,
                "screen_attention_pct": 0.0,
                "posture_upright_pct": 0.0,
                "avg_head_turn_deg": 0.0,
                "engine_used": self.engine_used,
            }

        return {
            "frames_analyzed": self.frames_analyzed,
            "face_presence_pct": round(
                (self.face_present_frames / self.frames_analyzed) * 100.0, 1
            ),
            "screen_attention_pct": round(
                (self.screen_attention_frames / self.frames_analyzed) * 100.0, 1
            ),
            "posture_upright_pct": round(
                (self.posture_upright_frames / self.frames_analyzed) * 100.0, 1
            ),
            "avg_head_turn_deg": (
                round(sum(self.abs_yaws) / len(self.abs_yaws), 1)
                if self.abs_yaws
                else 0.0
            ),
            "engine_used": self.engine_used,
        }
