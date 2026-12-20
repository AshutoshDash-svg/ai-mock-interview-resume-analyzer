"""Automated tests for PDF text extraction, NLP parsing, and ATS scoring."""

import io
import unittest
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import numpy as np
import pymupdf

from app.main import create_app
from app.services.resume_analyzer import (
    ResumeAnalyzerService,
    extract_pdf_text,
    extract_skills,
    parse_resume_sections,
)


def _create_sample_resume_pdf(lines: list[str]) -> bytes:
    """Build a valid multi-line PDF in memory using PyMuPDF."""
    doc = pymupdf.open()
    page = doc.new_page()
    y = 60
    for line in lines:
        page.insert_text((50, y), line, fontsize=11)
        y += 18
    return doc.tobytes()


class TestResumeParserAndATS(unittest.TestCase):
    """Verifies PDF parsing, skill boundary matching, and transparent ATS scoring."""

    def test_extract_skills_handles_special_tokens_like_cpp_and_nodejs(self) -> None:
        text = "Built services with C++, Node.js, FastAPI, MongoDB, and React."
        skills = extract_skills(text)
        self.assertIn("C++", skills)
        self.assertIn("Node.js", skills)
        self.assertIn("FastAPI", skills)
        self.assertIn("MongoDB", skills)
        self.assertIn("React", skills)
        # Ensure C++ does not falsely trigger unrelated C#
        self.assertNotIn("C#", skills)

    def test_extract_pdf_text_rejects_empty_scanned_pdf(self) -> None:
        doc = pymupdf.open()
        doc.new_page()  # Blank page with zero selectable text
        with self.assertRaises(ValueError):
            extract_pdf_text(doc.tobytes())

    def test_indian_btech_headers_prevent_section_bleed(self) -> None:
        text = (
            "Career Objective\n"
            "Seeking a software role.\n"
            "Educational Qualifications\n"
            "B. Tech (CSE) GIET University 2024-28\n"
            "Training / Certifications\n"
            "AWS Cloud Practitioner\n"
            "Academic Projects\n"
            "Smart Attendance Tracker using Python and OpenCV\n"
        )
        parsed = parse_resume_sections(text)
        self.assertEqual(parsed["education"], ["B. Tech (CSE) GIET University 2024-28"])
        self.assertEqual(parsed["projects"], ["Smart Attendance Tracker using Python and OpenCV"])

    def test_parse_sections_and_transparent_ats_score(self) -> None:
        pdf_bytes = _create_sample_resume_pdf(
            [
                "Aarav Sharma",
                "aarav.sharma@example.com | +91 9876543210 | github.com/aarav",
                "EDUCATION",
                "BTech Computer Science (AI & ML), 2027",
                "SKILLS",
                "Python, FastAPI, MongoDB, Docker, REST API, Git",
                "PROJECTS",
                "AI Mock Interview - Reduced Whisper latency by 40% for 200+ test runs.",
                "Backend Task Tracker - Built REST API serving 1500+ requests.",
            ]
        )

        parsed = parse_resume_sections(extract_pdf_text(pdf_bytes))
        self.assertEqual(parsed["contact"]["email"], "aarav.sharma@example.com")
        self.assertTrue(parsed["contact"]["hasGitHub"])
        self.assertGreaterEqual(len(parsed["education"]), 1)
        self.assertGreaterEqual(len(parsed["projects"]), 1)
        self.assertGreaterEqual(parsed["quantifiableMetricsCount"], 2)

        # Mock embedding vectors so unit test runs offline deterministically
        mock_embedder = MagicMock()
        mock_embedder.encode.side_effect = lambda texts, convert_to_numpy=True: np.array(
            [[1.0, 0.0, 0.0] for _ in texts], dtype=np.float32
        )
        analyzer = ResumeAnalyzerService()
        analyzer._embedder = mock_embedder

        result = analyzer.analyze_pdf(
            pdf_bytes,
            job_role="Python Backend Developer",
            job_description="Looking for Python, FastAPI, MongoDB, Docker, Kubernetes experience.",
        )

        self.assertIn("Python", result.matched_skills)
        self.assertIn("FastAPI", result.matched_skills)
        self.assertIn("Kubernetes", result.missing_skills)
        # 4/5 skills matched = 32.0 pts, cosine 1.0 = 35.0 pts, completeness = 25.0 pts -> 92.0
        self.assertAlmostEqual(result.breakdown["skillMatchScore"], 32.0)
        self.assertAlmostEqual(result.breakdown["semanticSimilarityScore"], 35.0)
        self.assertAlmostEqual(result.breakdown["completenessScore"], 25.0)
        self.assertAlmostEqual(result.overall_score, 92.0)
        self.assertTrue(any("Kubernetes" in tip for tip in result.suggestions))

    def test_fastapi_analyze_resume_endpoint(self) -> None:
        app = create_app()
        app.state.stt_service = MagicMock()
        mock_embedder = MagicMock()
        mock_embedder.encode.side_effect = lambda texts, convert_to_numpy=True: np.array(
            [[0.8, 0.6, 0.0] for _ in texts], dtype=np.float32
        )
        analyzer = ResumeAnalyzerService()
        analyzer._embedder = mock_embedder
        app.state.resume_analyzer = analyzer

        pdf_bytes = _create_sample_resume_pdf(
            [
                "Priya Verma | priya@example.com",
                "EDUCATION",
                "BTech CS 2026",
                "SKILLS",
                "Python, React, Node.js, MongoDB",
                "PROJECTS",
                "Built MERN dashboard improving load speed by 30% for 500+ users.",
            ]
        )

        with TestClient(app) as client:
            resp = client.post(
                "/ai/analyze-resume",
                files={"file": ("priya_resume.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
                data={"job_role": "MERN Stack Developer", "job_description": "React, Node.js, MongoDB"},
            )

        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["fileName"], "priya_resume.pdf")
        self.assertGreater(body["overallScore"], 70)
        self.assertIn("React", body["matchedSkills"])
        self.assertIn("interviewResumeSummary", body)


if __name__ == "__main__":
    unittest.main()
