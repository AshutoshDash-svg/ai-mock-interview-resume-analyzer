r"""Download the lightweight MediaPipe FaceLandmarker model (~3.7 MB).

Usage (from ai-service/):
  .\.venv\Scripts\python.exe scripts/download_vision_model.py
"""

from pathlib import Path
import httpx

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "face_landmarker/face_landmarker/float16/1/face_landmarker.task"
)
TARGET_PATH = (
    Path(__file__).resolve().parents[1] / "models" / "vision" / "face_landmarker.task"
)


def main() -> None:
    TARGET_PATH.parent.mkdir(parents=True, exist_ok=True)
    if TARGET_PATH.exists():
        print(f"Already downloaded: {TARGET_PATH} ({TARGET_PATH.stat().st_size} bytes)")
        return

    print(f"Downloading FaceLandmarker (~3.7 MB) to {TARGET_PATH}...")
    with httpx.Client(timeout=60.0, follow_redirects=True) as client:
        resp = client.get(MODEL_URL)
        resp.raise_for_status()
        TARGET_PATH.write_bytes(resp.content)
    print(f"Downloaded successfully ({len(resp.content)} bytes).")


if __name__ == "__main__":
    main()
