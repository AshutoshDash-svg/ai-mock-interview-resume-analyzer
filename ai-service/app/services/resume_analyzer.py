"""NLP Resume PDF Parser and Transparent ATS Compatibility Scorer.

Uses PyMuPDF for layout-aware PDF text extraction, token-boundary regexes for
technical skill extraction, and all-MiniLM-L6-v2 embeddings on CPU (0 MB VRAM)
for semantic alignment with Job Descriptions.
"""

from dataclasses import dataclass
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pymupdf

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

# Canonical skill label -> regex patterns (supports C++, C#, Node.js, etc.)
SKILL_CATALOG: Dict[str, Tuple[str, ...]] = {
    "Python": (r"python",),
    "Java": (r"java(?!script)",),
    "C++": (r"c\+\+",),
    "C": (r"c",),
    "C#": (r"c#",),
    "JavaScript": (r"javascript", r"js"),
    "TypeScript": (r"typescript", r"ts"),
    "React": (r"react(?:\.js|js)?",),
    "Next.js": (r"next(?:\.js|js)",),
    "Node.js": (r"node(?:\.js|js)?",),
    "Express.js": (r"express(?:\.js|js)?",),
    "FastAPI": (r"fastapi",),
    "Django": (r"django",),
    "Flask": (r"flask",),
    "HTML": (r"html5?",),
    "CSS": (r"css3?",),
    "Tailwind CSS": (r"tailwind(?:\s*css)?",),
    "MongoDB": (r"mongodb", r"mongoose"),
    "PostgreSQL": (r"postgresql", r"postgres"),
    "MySQL": (r"mysql",),
    "SQL": (r"sql",),
    "Redis": (r"redis",),
    "REST API": (r"rest(?:ful)?\s*apis?",),
    "GraphQL": (r"graphql",),
    "Docker": (r"docker",),
    "Kubernetes": (r"kubernetes", r"k8s"),
    "AWS": (r"aws", r"amazon web services"),
    "Git": (r"git", r"github"),
    "Linux": (r"linux",),
    "CI/CD": (r"ci\s*/\s*cd",),
    "Machine Learning": (r"machine learning", r"ml", r"aiml"),
    "Deep Learning": (r"deep learning", r"dl"),
    "NLP": (r"nlp", r"natural language processing"),
    "PyTorch": (r"pytorch",),
    "TensorFlow": (r"tensorflow",),
    "Scikit-Learn": (r"scikit-learn", r"sklearn"),
    "OpenCV": (r"opencv",),
    "MediaPipe": (r"mediapipe",),
    "Pandas": (r"pandas",),
    "NumPy": (r"numpy",),
    "Hugging Face": (r"hugging\s*face", r"transformers"),
    "LangChain": (r"langchain",),
    "Data Structures": (r"data structures?", r"dsa"),
    "Algorithms": (r"algorithms?", r"dsa"),
    "System Design": (r"system design",),
    "JWT": (r"jwt", r"json web tokens?"),
    "WebSockets": (r"websockets?",),
    "Testing": (r"unit\s*test(?:ing|s)?", r"pytest", r"jest"),
}

COMPILED_SKILL_PATTERNS: Dict[str, List[re.Pattern[str]]] = {
    skill: [
        # Allow sentence-ending periods (e.g. 'React.') while blocking 'foo.js' -> 'js' or 'C++' -> 'C'
        re.compile(
            rf"(?<![A-Za-z0-9_.]){pat}(?![A-Za-z0-9_+#]|\.[A-Za-z0-9_])",
            re.IGNORECASE,
        )
        for pat in patterns
    ]
    for skill, patterns in SKILL_CATALOG.items()
}

ROLE_DEFAULT_SKILLS: Dict[str, List[str]] = {
    "python": ["Python", "FastAPI", "REST API", "SQL", "MongoDB", "Git", "Docker", "Testing"],
    "backend": ["Node.js", "Express.js", "Python", "REST API", "MongoDB", "SQL", "JWT", "Git"],
    "full stack": ["JavaScript", "React", "Node.js", "Express.js", "MongoDB", "REST API", "HTML", "CSS", "Git"],
    "mern": ["JavaScript", "React", "Node.js", "Express.js", "MongoDB", "REST API", "Tailwind CSS", "Git"],
    "ml": ["Python", "Machine Learning", "PyTorch", "Scikit-Learn", "Pandas", "NumPy", "NLP", "Git"],
    "ai": ["Python", "Machine Learning", "Deep Learning", "NLP", "PyTorch", "Hugging Face", "FastAPI", "Git"],
    "software": ["Data Structures", "Algorithms", "Python", "JavaScript", "SQL", "REST API", "Git", "Testing"],
}

SECTION_HEADERS: Dict[str, Tuple[str, ...]] = {
    "education": (
        "education",
        "educational qualifications",
        "educational qualification",
        "academic qualifications",
        "academic qualification",
        "academic background",
        "academics",
        "education details",
    ),
    "skills": (
        "skills",
        "technical skills",
        "tech stack",
        "technologies",
        "core competencies",
        "skills summary",
    ),
    "projects": (
        "projects",
        "personal projects",
        "academic projects",
        "key projects",
        "major projects",
        "mini projects",
        "project work",
    ),
    "experience": (
        "experience",
        "work experience",
        "internships",
        "internship",
        "employment",
        "industrial training",
    ),
}

# Non-target headings that end the previous bucket so sections don't bleed together
STOP_SECTION_HEADERS: Tuple[str, ...] = (
    "career objective",
    "objective",
    "summary",
    "professional summary",
    "training certifications",
    "certifications",
    "certificates",
    "achievements",
    "awards",
    "extracurricular activities",
    "hobbies",
    "personal details",
    "declaration",
    "references",
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{3,5}\)?[\s-]?)?\d{3,5}[\s-]?\d{4}")
METRIC_RE = re.compile(
    r"(?<![A-Za-z0-9_.])\d+(?:\.\d+)?(?:\s*(?:%|x|ms|s|sec|seconds|k|m|users|requests|accuracy|projects)(?![A-Za-z0-9_])|\+(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)


def extract_pdf_text(pdf_bytes: bytes) -> str:
    """Extract layout-ordered text from PDF bytes; reject empty/scanned PDFs."""
    if not pdf_bytes:
        raise ValueError("Uploaded PDF file is empty.")

    try:
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
            pages = [page.get_text("text", sort=True) for page in doc]
    except Exception as exc:
        raise ValueError(f"Could not read PDF file: {exc}") from exc

    full_text = "\n".join(p.strip() for p in pages if p and p.strip()).strip()
    if len(full_text) < 40:
        raise ValueError(
            "No selectable text found in this PDF. If it is a scanned image PDF, "
            "please export a text-based PDF from Word, Google Docs, or LaTeX."
        )
    return full_text


def extract_skills(text: str) -> List[str]:
    """Extract canonical technical skills from resume or job description text."""
    if not text:
        return []
    found: List[str] = []
    for skill, patterns in COMPILED_SKILL_PATTERNS.items():
        if any(pattern.search(text) for pattern in patterns):
            found.append(skill)
    return found


def _match_section_header(line: str) -> Optional[str]:
    """Detect whether a short line starts a resume section (or 'STOP' to close one)."""
    cleaned = re.sub(r"[:\-–_|•/]+", " ", line).strip()
    cleaned = re.sub(r"\s+", " ", cleaned).lower()
    if not cleaned or len(cleaned.split()) > 5:
        return None
    for section, aliases in SECTION_HEADERS.items():
        if cleaned in aliases:
            return section
    if cleaned in STOP_SECTION_HEADERS:
        return "STOP"
    return None


def parse_resume_sections(text: str) -> Dict[str, Any]:
    """Extract contact info, skills, education, projects, experience, and impact metrics."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    buckets: Dict[str, List[str]] = {
        "education": [],
        "skills": [],
        "projects": [],
        "experience": [],
    }
    current_section: Optional[str] = None

    for line in lines:
        header = _match_section_header(line)
        if header == "STOP":
            current_section = None
            continue
        if header:
            current_section = header
            continue
        if current_section is not None:
            buckets[current_section].append(line)

    emails = EMAIL_RE.findall(text)
    phones = PHONE_RE.findall(text)
    skills = extract_skills(text)
    metrics_matches = METRIC_RE.findall(text)

    return {
        "contact": {
            "email": emails[0] if emails else "",
            "phone": phones[0].strip() if phones else "",
            "hasLinkedIn": "linkedin.com" in text.lower(),
            "hasGitHub": "github.com" in text.lower(),
        },
        "skills": skills,
        "education": buckets["education"][:8],
        "projects": buckets["projects"][:12],
        "experience": buckets["experience"][:12],
        "quantifiableMetricsCount": len(metrics_matches),
    }


def extract_target_skills(job_role: str, job_description: str) -> List[str]:
    """Determine target skills from Job Description, falling back to role defaults."""
    jd_skills = extract_skills(job_description)
    if len(jd_skills) >= 3:
        return jd_skills

    role_lower = job_role.lower()
    fallback: List[str] = list(jd_skills)
    for keyword, defaults in ROLE_DEFAULT_SKILLS.items():
        if keyword in role_lower:
            for item in defaults:
                if item not in fallback:
                    fallback.append(item)

    if not fallback:
        fallback = list(ROLE_DEFAULT_SKILLS["software"])
    return fallback


def chunk_text_for_embeddings(text: str, max_words: int = 160) -> List[str]:
    """Split long resumes into ~160-word chunks within MiniLM's 256-token window."""
    words = text.split()
    if not words:
        return []
    return [
        " ".join(words[i : i + max_words])
        for i in range(0, len(words), max_words)
    ]


def cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    """Compute cosine similarity safely even if norms are zero."""
    norm_a = float(np.linalg.norm(vec_a))
    norm_b = float(np.linalg.norm(vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return float(np.dot(vec_a, vec_b) / (norm_a * norm_b))


@dataclass
class ATSResult:
    """Transparent breakdown of resume parsing and ATS compatibility score."""

    raw_text: str
    parsed_data: Dict[str, Any]
    overall_score: float
    breakdown: Dict[str, float]
    target_skills: List[str]
    matched_skills: List[str]
    missing_skills: List[str]
    suggestions: List[str]
    interview_resume_summary: str


class ResumeAnalyzerService:
    """Analyzes PDF resumes using PyMuPDF, rule-based NLP, and SentenceTransformers."""

    def __init__(self, model_name: Optional[str] = None) -> None:
        self.model_name = model_name or os.getenv(
            "EMBEDDING_MODEL_NAME", "sentence-transformers/all-MiniLM-L6-v2"
        )
        self._embedder: Optional["SentenceTransformer"] = None

    def _load_embedder(self) -> "SentenceTransformer":
        """Lazy-import and load embeddings on CPU only when resume analysis runs."""
        if self._embedder is None:
            from sentence_transformers import SentenceTransformer

            self._embedder = SentenceTransformer(self.model_name, device="cpu")
        return self._embedder

    def _compute_semantic_similarity(self, resume_text: str, target_text: str) -> float:
        """Compute semantic alignment [0, 1] across resume chunks vs role/JD text."""
        chunks = chunk_text_for_embeddings(resume_text)
        if not chunks or not target_text.strip():
            return 0.0

        embedder = self._load_embedder()
        vectors = embedder.encode([target_text, *chunks], convert_to_numpy=True)
        target_vec = np.asarray(vectors[0], dtype=np.float32)
        chunk_vecs = [np.asarray(v, dtype=np.float32) for v in vectors[1:]]

        sims = sorted(
            (max(0.0, cosine_similarity(target_vec, cv)) for cv in chunk_vecs),
            reverse=True,
        )
        # Blend top matching sections (70%) and overall document (30%) so longer resumes aren't penalized
        top_avg = sum(sims[:2]) / min(2, len(sims))
        all_avg = sum(sims) / len(sims)
        return max(0.0, min(1.0, 0.7 * top_avg + 0.3 * all_avg))

    @staticmethod
    def _compute_completeness_score(parsed: Dict[str, Any]) -> Tuple[float, Dict[str, float]]:
        """Score structure and measurable impact deterministically (0–25 points)."""
        contact = parsed["contact"]
        has_contact = 5.0 if (contact["email"] or contact["phone"]) else 0.0
        has_education = 5.0 if len(parsed["education"]) > 0 else 0.0
        has_skills = 5.0 if len(parsed["skills"]) >= 4 else (2.5 if parsed["skills"] else 0.0)
        has_projects_or_exp = (
            5.0 if (len(parsed["projects"]) > 0 or len(parsed["experience"]) > 0) else 0.0
        )
        metrics_count = parsed["quantifiableMetricsCount"]
        has_metrics = 5.0 if metrics_count >= 2 else (2.5 if metrics_count == 1 else 0.0)

        details = {
            "contact": has_contact,
            "education": has_education,
            "skills": has_skills,
            "projectsOrExperience": has_projects_or_exp,
            "quantifiableImpact": has_metrics,
        }
        return round(sum(details.values()), 2), details

    @staticmethod
    def _build_suggestions(
        parsed: Dict[str, Any],
        missing_skills: Sequence[str],
        completeness_details: Dict[str, float],
        semantic_sim: float,
    ) -> List[str]:
        """Generate specific, actionable resume improvements."""
        tips: List[str] = []
        if missing_skills:
            top_missing = ", ".join(missing_skills[:6])
            tips.append(
                f"Add or highlight experience with missing target skills: {top_missing}."
            )
        if completeness_details["quantifiableImpact"] < 5.0:
            tips.append(
                "Add measurable numbers to your project/internship bullets (e.g., 'reduced API latency by 35%' or 'handled 500+ requests/min')."
            )
        if completeness_details["projectsOrExperience"] == 0.0:
            tips.append(
                "Include a clear 'Projects' or 'Experience' heading with 2–3 technical bullet points each."
            )
        if completeness_details["education"] == 0.0:
            tips.append(
                "Add a clearly labeled 'Education' section with your degree, institution, and graduation year."
            )
        if not parsed["contact"]["hasGitHub"] and not parsed["contact"]["hasLinkedIn"]:
            tips.append(
                "Include clickable GitHub and LinkedIn links near your contact header."
            )
        if semantic_sim < 0.45:
            tips.append(
                "Tailor your project descriptions using terminology closely aligned with the target Job Description."
            )
        if not tips:
            tips.append(
                "Strong ATS alignment! Next, practice explaining your listed projects deeply in the Voice Interview Studio."
            )
        return tips

    @staticmethod
    def _build_interview_summary(job_role: str, parsed: Dict[str, Any]) -> str:
        """Create a compact summary string to seed tailored voice interview questions."""
        skills_str = ", ".join(parsed["skills"][:12]) or "General fundamentals"
        project_lines = "; ".join(parsed["projects"][:3])
        exp_lines = "; ".join(parsed["experience"][:2])
        parts = [f"Target Role: {job_role}", f"Skills: {skills_str}"]
        if project_lines:
            parts.append(f"Projects: {project_lines[:280]}")
        if exp_lines:
            parts.append(f"Experience: {exp_lines[:220]}")
        return " | ".join(parts)

    def analyze_pdf(
        self,
        pdf_bytes: bytes,
        job_role: str,
        job_description: str = "",
    ) -> ATSResult:
        """Extract PDF text, parse resume structure, and compute transparent ATS score."""
        raw_text = extract_pdf_text(pdf_bytes)
        parsed = parse_resume_sections(raw_text)

        target_skills = extract_target_skills(job_role, job_description)
        resume_skill_set = set(parsed["skills"])
        matched_skills = [s for s in target_skills if s in resume_skill_set]
        missing_skills = [s for s in target_skills if s not in resume_skill_set]

        skill_match_score = round(
            (len(matched_skills) / max(1, len(target_skills))) * 40.0, 2
        )

        target_text = (
            f"{job_role}\n{job_description}".strip()
            if job_description.strip()
            else f"{job_role} requiring {', '.join(target_skills)}"
        )
        semantic_sim = self._compute_semantic_similarity(raw_text, target_text)
        semantic_score = round(semantic_sim * 35.0, 2)

        completeness_score, completeness_details = self._compute_completeness_score(parsed)
        overall_score = round(
            min(100.0, skill_match_score + semantic_score + completeness_score), 1
        )

        suggestions = self._build_suggestions(
            parsed, missing_skills, completeness_details, semantic_sim
        )
        interview_summary = self._build_interview_summary(job_role, parsed)

        return ATSResult(
            raw_text=raw_text,
            parsed_data=parsed,
            overall_score=overall_score,
            breakdown={
                "skillMatchScore": skill_match_score,
                "semanticSimilarityScore": semantic_score,
                "completenessScore": completeness_score,
                "cosineSimilarityRaw": round(semantic_sim, 3),
            },
            target_skills=target_skills,
            matched_skills=matched_skills,
            missing_skills=missing_skills,
            suggestions=suggestions,
            interview_resume_summary=interview_summary,
        )
