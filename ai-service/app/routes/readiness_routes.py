"""FastAPI route for pre-interview posture, framing, and lighting readiness checks."""

import asyncio
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.services.readiness_analyzer import evaluate_base64_readiness
from app.services.vision_analyzer import VisionEngagementAnalyzer

router = APIRouter(prefix="/ai", tags=["Interview Readiness"])


class ReadinessRequest(BaseModel):
    image_base64: str


@router.post("/check-readiness")
async def check_readiness(
    request: Request, payload: ReadinessRequest
) -> Dict[str, Any]:
    """Evaluate one webcam lobby snapshot for lighting, posture, and framing."""
    vision_analyzer: VisionEngagementAnalyzer = request.app.state.vision_analyzer
    try:
        return await asyncio.to_thread(
            evaluate_base64_readiness, payload.image_base64, vision_analyzer
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
