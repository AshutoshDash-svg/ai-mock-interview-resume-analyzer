"""FastAPI entry point for the AI/ML & Real-Time Voice Interview Service."""

from contextlib import asynccontextmanager
import os
from pathlib import Path
from typing import AsyncIterator, Dict, List

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes.readiness_routes import router as readiness_router
from app.routes.resume_routes import router as resume_router
from app.services.llm_interviewer import OllamaInterviewClient, OllamaServiceError
from app.services.resume_analyzer import ResumeAnalyzerService
from app.services.stt_service import WhisperSTTService
from app.services.tts_service import PiperTTSService
from app.services.vision_analyzer import VisionEngagementAnalyzer
from app.ws.interview_ws import router as interview_ws_router

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(AI_SERVICE_ROOT / ".env")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialize shared AI service instances once at startup."""
    created_stt = False
    if not hasattr(app.state, "stt_service"):
        app.state.stt_service = WhisperSTTService()
        created_stt = True
    if not hasattr(app.state, "tts_service"):
        app.state.tts_service = PiperTTSService()
    if not hasattr(app.state, "llm_client"):
        app.state.llm_client = OllamaInterviewClient()
    if not hasattr(app.state, "resume_analyzer"):
        app.state.resume_analyzer = ResumeAnalyzerService()
    if not hasattr(app.state, "vision_analyzer"):
        app.state.vision_analyzer = VisionEngagementAnalyzer()

    if created_stt:
        print(
            f"[AI Service] Preloading Whisper ({app.state.stt_service.model_size}, "
            f"threads={app.state.stt_service.cpu_threads})..."
        )
        try:
            await app.state.stt_service.warmup_async()
            print("[AI Service] Whisper STT ready.")
        except MemoryError:
            print(
                "[AI Service] WARNING: Low Windows virtual memory prevented Whisper preload. "
                "Close heavy browser tabs or free RAM before voice answers."
            )
    try:
        yield
    finally:
        if created_stt:
            app.state.stt_service.close()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(
        title="AI Mock Interview & Resume Analyzer - AI Service",
        version="0.1.0",
        lifespan=lifespan,
    )

    allowed_origins = os.getenv(
        "ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in allowed_origins if origin.strip()],
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(resume_router)
    application.include_router(readiness_router)
    application.include_router(interview_ws_router)

    @application.get("/health")
    async def health_check() -> Dict[str, object]:
        llm: OllamaInterviewClient = application.state.llm_client
        ollama_status = "online"
        installed_models: List[str] = []
        try:
            installed_models = await llm.health_check()
        except OllamaServiceError:
            ollama_status = "offline"

        return {
            "status": "ok",
            "whisper_model": application.state.stt_service.model_size,
            "whisper_device": application.state.stt_service.requested_device,
            "piper_voice": application.state.tts_service.model_path.name,
            "ollama_status": ollama_status,
            "ollama_model": llm.model,
            "installed_models": installed_models,
        }

    return application


app = create_app()
