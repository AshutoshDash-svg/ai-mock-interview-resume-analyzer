"""Pre-interview visual readiness & sitting posture checker (Option A).

Evaluates room lighting, camera framing/distance, head tilt, and seated presence
using OpenCV + MediaPipe so candidates settle in cleanly before Real Mode starts.
"""

from typing import Any, Dict, List

import cv2
import numpy as np

from app.services.vision_analyzer import (
    FrameEngagementResult,
    VisionEngagementAnalyzer,
    decode_base64_image,
)

MIN_BRIGHTNESS = 55.0
MAX_BRIGHTNESS = 220.0


def evaluate_bgr_readiness(
    bgr_image: np.ndarray, vision_analyzer: VisionEngagementAnalyzer
) -> Dict[str, Any]:
    """Check lighting, face presence, distance, centering, and upright posture."""
    if bgr_image is None or bgr_image.size == 0:
        raise ValueError("Empty webcam frame received.")

    gray = cv2.cvtColor(bgr_image, cv2.COLOR_BGR2GRAY)
    brightness = round(float(np.mean(gray)), 1)
    sharpness = round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 1)

    lighting_ok = MIN_BRIGHTNESS <= brightness <= MAX_BRIGHTNESS
    if brightness < MIN_BRIGHTNESS:
        lighting_tip = "Room looks dark — turn on a front light or face a window."
    elif brightness > MAX_BRIGHTNESS:
        lighting_tip = "Strong glare/overexposure detected — soften direct light behind you."
    else:
        lighting_tip = "Lighting looks clear and balanced."

    face_res: FrameEngagementResult = vision_analyzer.analyze_bgr_frame(bgr_image)

    centered_ok = bool(
        face_res.face_detected
        and face_res.face_center_x is not None
        and face_res.face_center_y is not None
        and 0.25 <= face_res.face_center_x <= 0.75
        and 0.18 <= face_res.face_center_y <= 0.65
    )

    distance_ok = bool(
        face_res.face_detected
        and face_res.face_width_ratio is not None
        and 0.10 <= face_res.face_width_ratio <= 0.45
    )

    posture_ok = bool(
        face_res.face_detected
        and face_res.roll_deg is not None
        and abs(face_res.roll_deg) <= 12.0
    )

    tips: List[str] = []
    if not lighting_ok:
        tips.append(lighting_tip)

    if not face_res.face_detected:
        tips.append("Step into the webcam frame and sit facing the camera.")
    else:
        if not centered_ok:
            tips.append("Adjust camera or chair so your face sits upright in the upper-center frame.")
        if not distance_ok:
            if (face_res.face_width_ratio or 0.0) < 0.10:
                tips.append("Sit slightly closer to your laptop camera.")
            else:
                tips.append("Sit slightly further back so your head and shoulders are visible.")
        if not posture_ok:
            tips.append("Keep your head straight and shoulders level (avoid leaning sideways).")
        if not face_res.looking_at_screen:
            tips.append("Look directly toward the camera/screen as you greet the interviewer.")

    if sharpness < 15.0 and face_res.face_detected:
        tips.append("Camera feed looks slightly soft/blurry — wipe lens if needed.")

    is_ready = bool(
        lighting_ok
        and face_res.face_detected
        and centered_ok
        and distance_ok
        and posture_ok
    )
    summary = (
        "Posture, framing, and lighting look interview-ready!"
        if is_ready
        else tips[0]
    )

    return {
        "isReady": is_ready,
        "summary": summary,
        "tips": tips,
        "checks": {
            "lightingOk": lighting_ok,
            "faceDetected": face_res.face_detected,
            "centeredOk": centered_ok,
            "distanceOk": distance_ok,
            "postureUpright": posture_ok,
            "lookingAtCamera": face_res.looking_at_screen,
        },
        "metrics": {
            "brightness": brightness,
            "sharpness": sharpness,
            "yawDeg": face_res.yaw_deg,
            "pitchDeg": face_res.pitch_deg,
            "rollDeg": face_res.roll_deg,
            "faceWidthRatio": face_res.face_width_ratio,
            "engineUsed": face_res.engine_used,
        },
    }


def evaluate_base64_readiness(
    image_base64: str, vision_analyzer: VisionEngagementAnalyzer
) -> Dict[str, Any]:
    """Decode base64 webcam snapshot and evaluate pre-interview readiness."""
    bgr = decode_base64_image(image_base64)
    if bgr is None:
        raise ValueError("Invalid or unreadable webcam image payload.")
    return evaluate_bgr_readiness(bgr, vision_analyzer)
