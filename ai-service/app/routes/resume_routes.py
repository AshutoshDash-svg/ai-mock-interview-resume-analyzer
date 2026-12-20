"""FastAPI endpoint for PDF resume extraction and transparent ATS scoring."""

import asyncio
from typing import Any, Dict

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from app.services.resume_analyzer import ATSResult, ResumeAnalyzerService

router = APIRouter(prefix="/ai", tags=["Resume Analyzer"])

MAX_PDF_BYTES = 5 * 1024 * 1024  # 5 MB limit


@router.post("/analyze-resume")
async def analyze_resume(
    request: Request,
    file: UploadFile = File(...),
    job_role: str = Form("Software Engineer"),
    job_description: str = Form(""),
) -> Dict[str, Any]:
    """Extract text and score a PDF resume against a role or Job Description."""
    filename = file.filename or "resume.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    pdf_bytes = await file.read()
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise HTTPException(status_code=400, detail="PDF exceeds 5 MB size limit.")
    if not pdf_bytes.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="Uploaded file is not a valid PDF.")

    analyzer: ResumeAnalyzerService = request.app.state.resume_analyzer
    try:
        result: ATSResult = await asyncio.to_thread(
            analyzer.analyze_pdf,
            pdf_bytes,
            job_role.strip() or "Software Engineer",
            job_description.strip(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {
        "fileName": filename,
        "jobRole": job_role.strip() or "Software Engineer",
        "overallScore": result.overall_score,
        "breakdown": result.breakdown,
        "parsedData": result.parsed_data,
        "targetSkills": result.target_skills,
        "matchedSkills": result.matched_skills,
        "missingSkills": result.missing_skills,
        "suggestions": result.suggestions,
        "interviewResumeSummary": result.interview_resume_summary,
        "rawTextPreview": result.raw_text[:1500],
    }
