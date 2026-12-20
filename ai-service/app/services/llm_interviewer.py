"""Local LLM client for conversational interviewing via Ollama.

Handles opening question generation, structured rubric answer evaluation,
and mode-isolated spoken interviewer replies (Practice vs Real Interview).
"""

import json
import os
import re
from typing import Any, Dict, List, Optional

import httpx

from app.engine.state_machine import (
    DifficultyLevel,
    InterviewMode,
    NextAction,
    TurnDecision,
    TurnEvaluation,
)


class OllamaServiceError(RuntimeError):
    """Raised when Ollama is unreachable, times out, or returns invalid output."""


def parse_json_object(raw_content: str) -> Dict[str, Any]:
    """Extract and parse a JSON object even if wrapped in markdown code fences."""
    text = (raw_content or "").strip()
    if not text:
        raise OllamaServiceError("Ollama returned an empty response.")

    # Strip ```json ... ``` wrappers if a small model emits them despite JSON mode
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise OllamaServiceError(f"Could not find JSON object in: {text[:200]}")
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise OllamaServiceError(f"Invalid JSON from Ollama: {exc}") from exc

    if not isinstance(parsed, dict):
        raise OllamaServiceError("Expected a JSON object from Ollama.")
    return parsed


def _to_float(value: Any, default: float = 5.0) -> float:
    """Safely convert numeric or string LLM outputs into floats."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_str_list(value: Any) -> List[str]:
    """Normalize an LLM JSON field into a clean list of non-empty strings."""
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _format_history_block(recent_history: List[Dict[str, str]]) -> str:
    """Format recent turns into a compact transcript for LLM context."""
    if not recent_history:
        return "None (this is the start of the interview)."
    lines = []
    for entry in recent_history:
        speaker = "Interviewer" if entry.get("role") == "interviewer" else "Candidate"
        lines.append(f"{speaker}: {entry.get('content', '').strip()}")
    return "\n".join(lines)


def normalize_spoken_and_question(
    spoken_reply: str,
    next_question: str,
    next_action: NextAction,
) -> Dict[str, str]:
    """Ensure spoken_reply has no stray questions and next_question has at most one."""
    reply = (spoken_reply or "").strip()
    question = (next_question or "").strip()

    reply_sentences = [
        s.strip() for s in re.split(r"(?<=[.!?])\s+", reply) if s.strip()
    ]
    non_question_sentences = [s for s in reply_sentences if not s.endswith("?")]

    if next_action == NextAction.END_INTERVIEW:
        closing = " ".join(non_question_sentences).strip()
        return {
            "spoken_reply": closing
            or "Thank you for your time today. Your performance report is ready.",
            "next_question": "",
        }

    # Split remaining sentence boundaries to keep at most one crisp question
    stray_questions = [s for s in reply_sentences if s.endswith("?")]

    if not question and stray_questions:
        question = stray_questions[0]

    # Keep only statements in spoken_reply so the AI never stacks multiple questions
    clean_reply = " ".join(non_question_sentences).strip() or "Thank you for sharing that."

    # If the small LLM bundled multiple questions into next_question, keep only the first
    if question:
        q_parts = [p.strip() for p in re.split(r"(?<=[?])\s+", question) if p.strip()]
        first_q = next((p for p in q_parts if p.endswith("?")), q_parts[0])
        question = first_q
    else:
        question = "Could you explain a core technical challenge you solved recently?"

    return {"spoken_reply": clean_reply, "next_question": question}


REAL_MODE_TRANSITIONS: tuple[str, ...] = (
    "Thank you for walking me through that.",
    "Appreciate that explanation.",
    "Alright, that gives me helpful context.",
    "I see the approach you took there.",
    "Thanks for sharing your reasoning.",
    "Fair enough, let us keep moving forward.",
)

VALID_HIRING_DECISIONS: tuple[str, ...] = (
    "Strong Hire",
    "Hired",
    "Borderline - Needs Improvement",
    "Not Hired",
)


def build_real_mode_topic_guidance(
    core_question_number: int,
    max_core_questions: int,
    resume_summary: str,
) -> str:
    """Plan progressive Real Interview stages across resume, fundamentals, and HR."""
    total = max(1, int(max_core_questions))
    q_num = max(1, int(core_question_number))
    has_resume = bool((resume_summary or "").strip())

    # Reserve the final core round for HR / behavioral evaluation when >= 2 core questions exist
    if total >= 2 and q_num >= total:
        return (
            f"INTERVIEW STAGE (Round {q_num}/{total} - HR & Behavioral STAR Round): "
            "Ask ONE realistic behavioral/situational question (for example: resolving a team "
            "disagreement, debugging a tough issue under tight deadline pressure, handling critical "
            "feedback, or taking ownership after a mistake). Ask the candidate to share a concrete "
            "situation, their actions, and the outcome."
        )

    if q_num == 1:
        if has_resume:
            return (
                f"INTERVIEW STAGE (Round 1/{total} - Resume Project & Core Experience Deep-Dive): "
                f"Using the candidate's resume highlights ({resume_summary}), ask ONE engaging opening "
                "question about a specific project they built, architectural choice, or core skill "
                "listed on their resume."
            )
        return (
            f"INTERVIEW STAGE (Round 1/{total} - Role Experience Opening): "
            "Ask ONE engaging opening question asking the candidate to walk through a significant "
            "technical project or system they designed relevant to the target role."
        )

    return (
        f"INTERVIEW STAGE (Round {q_num}/{total} - Rotating Technical & CS Fundamentals): "
        "Switch to a DIFFERENT technical area than earlier questions (pick another skill from "
        f"their resume [{resume_summary or 'core engineering'}] OR explore databases, APIs, "
        "data structures/algorithms, concurrency, or ML/system design trade-offs)."
    )


def _normalize_hiring_decision(raw_decision: str) -> str:
    """Map free-form LLM text into one of the four canonical hiring verdict labels."""
    text = (raw_decision or "").strip().lower()
    if "strong" in text and "hire" in text:
        return "Strong Hire"
    if "not" in text or "no hire" in text or "reject" in text:
        return "Not Hired"
    if "borderline" in text or "improve" in text or "hold" in text:
        return "Borderline - Needs Improvement"
    if "hire" in text:
        return "Hired"
    return ""


def resolve_hiring_decision(
    raw_decision: str,
    average_scores: Dict[str, Any],
    total_turns: int,
) -> str:
    """Combine LLM judgement with transparent score cutoffs to prevent false hires."""
    if total_turns <= 0:
        return "Not Hired"

    overall = _to_float(average_scores.get("overall"), 0.0)
    tech = _to_float(average_scores.get("technical_correctness"), overall)

    if overall >= 8.2 and tech >= 7.8:
        baseline = "Strong Hire"
    elif overall >= 6.5 and tech >= 6.0:
        baseline = "Hired"
    elif overall >= 4.8 and tech >= 4.2:
        baseline = "Borderline - Needs Improvement"
    else:
        baseline = "Not Hired"

    candidate = _normalize_hiring_decision(raw_decision) or baseline

    if overall < 4.5 or tech < 4.0:
        return "Not Hired"
    if overall < 6.2 or tech < 5.5:
        return "Not Hired" if candidate == "Not Hired" else "Borderline - Needs Improvement"
    if overall < 8.0 and candidate == "Strong Hire":
        return "Hired"
    if overall >= 8.2 and tech >= 7.8 and candidate in ("Not Hired", "Borderline - Needs Improvement"):
        return "Hired"
    return candidate


def _build_measured_delivery_signals(
    average_scores: Dict[str, Any],
    speech_summary: Dict[str, Any],
    vision_summary: Dict[str, Any],
) -> Dict[str, Any]:
    """Derive factual talking-style & visual engagement observations from raw metrics."""
    spoken_turns = int(speech_summary.get("spoken_turns", 0) or 0)
    wpm = _to_float(speech_summary.get("average_wpm"), 0.0)
    fillers = int(speech_summary.get("total_filler_words", 0) or 0)
    pauses = int(speech_summary.get("total_pauses", 0) or 0)
    pitch_std = _to_float(speech_summary.get("avg_pitch_std_hz"), 0.0)
    clarity_label = str(speech_summary.get("clarity_summary") or "").strip()

    frames = int(vision_summary.get("frames_analyzed", 0) or 0)
    attention_pct = _to_float(vision_summary.get("screen_attention_pct"), 0.0)
    posture_pct = _to_float(vision_summary.get("posture_upright_pct"), 0.0)
    comm_score = _to_float(average_scores.get("communication_quality"), 0.0)
    completeness = _to_float(average_scores.get("completeness"), 0.0)

    style_improvements: List[str] = []
    if spoken_turns == 0:
        talking_style = "Written / non-voice session (audio delivery telemetry not captured)"
        delivery_parts = ["No spoken audio turns were recorded, so voice pace and fillers were not measured."]
    else:
        if wpm < 105:
            pace_desc = f"Deliberate / slow pace ({wpm:.0f} WPM)"
            style_improvements.append(
                f"Pick up speaking pace slightly toward 120-160 WPM (currently {wpm:.0f} WPM) to sound more assured."
            )
        elif wpm > 170:
            pace_desc = f"Fast-paced delivery ({wpm:.0f} WPM)"
            style_improvements.append(
                f"Slow down slightly toward 120-160 WPM (currently {wpm:.0f} WPM) so key technical points land clearly."
            )
        else:
            pace_desc = f"Balanced conversational pace ({wpm:.0f} WPM)"

        expressiveness = (
            "expressive vocal intonation"
            if pitch_std >= 18.0
            else "fairly steady/flat tone (add slight vocal emphasis on key terms)"
        )
        talking_style = f"{pace_desc} with {expressiveness}"
        delivery_parts = [
            f"Measured pace averaged {wpm:.0f} WPM across {spoken_turns} spoken turn(s), "
            f"with {fillers} filler word(s) and {pauses} long pause(s)."
        ]
        if clarity_label:
            delivery_parts.append(f"Audio clarity profile: {clarity_label}.")
        if fillers >= max(3, spoken_turns * 2):
            style_improvements.append(
                f"Replace filler words ({fillers} detected, e.g. 'um'/'like') with a brief silent breath before speaking."
            )
        if pauses >= max(3, spoken_turns * 2):
            style_improvements.append(
                "Outline 2-3 bullet points mentally for 2 seconds before answering to cut mid-sentence hesitations."
            )
        if pitch_std > 0 and pitch_std < 12.0:
            style_improvements.append(
                "Vary vocal emphasis slightly when contrasting trade-offs or results."
            )

    if frames > 0:
        delivery_parts.append(
            f"Camera telemetry across {frames} frame(s): {attention_pct:.0f}% screen eye-contact "
            f"and {posture_pct:.0f}% upright centered posture."
        )
        if attention_pct < 70.0:
            style_improvements.append(
                f"Keep your gaze centered toward the camera/screen while explaining (measured {attention_pct:.0f}% eye attention)."
            )
        if posture_pct < 70.0:
            style_improvements.append(
                f"Maintain upright centered framing throughout the call (measured {posture_pct:.0f}% upright posture)."
            )

    if completeness < 6.5:
        style_improvements.append(
            "Use a structured pattern (Definition -> Concrete Example/Architecture -> Trade-offs or STAR outcome) so answers feel complete."
        )
    if not style_improvements:
        style_improvements.append(
            "Keep backing concise answers with concrete project numbers, latency metrics, or real trade-offs."
        )

    if comm_score >= 7.5 and (frames == 0 or attention_pct >= 75.0):
        tone = "Confident, composed, and professional interviewer rapport."
    elif comm_score >= 5.5:
        tone = "Polite and generally understandable, with room for tighter phrasing."
    else:
        tone = "Hesitant or fragmented; prioritize calmer, direct explanations."

    structure = (
        "Well-structured and directly addresses the questions."
        if completeness >= 7.0
        else "Partially structured — tends to skip deeper trade-offs or concrete examples."
    )

    return {
        "talking_style": talking_style,
        "tone_and_professionalism": tone,
        "clarity_and_structure": structure,
        "delivery_feedback": " ".join(delivery_parts),
        "style_improvements": style_improvements[:4],
    }


def build_fallback_hiring_and_communication(
    job_role: str,
    summary_metrics: Dict[str, Any],
    speech_summary: Dict[str, Any],
    vision_summary: Dict[str, Any],
) -> Dict[str, Any]:
    """Deterministic fallback verdict & communication report if LLM call is skipped or fails."""
    total_turns = int(summary_metrics.get("total_turns", 0) or 0)
    avg_scores = summary_metrics.get("average_scores") or {}
    overall = _to_float(avg_scores.get("overall"), 0.0)
    tech = _to_float(avg_scores.get("technical_correctness"), 0.0)
    conceptual = _to_float(avg_scores.get("conceptual_understanding"), 0.0)
    completeness = _to_float(avg_scores.get("completeness"), 0.0)
    comm = _to_float(avg_scores.get("communication_quality"), 0.0)
    mistakes = list(summary_metrics.get("mistakes_to_review") or [])
    missing = list(summary_metrics.get("missing_concepts_to_study") or [])

    decision = resolve_hiring_decision("", avg_scores, total_turns)
    comm_block = _build_measured_delivery_signals(avg_scores, speech_summary, vision_summary)

    weak_areas: List[str] = []
    if tech < 6.5:
        weak_areas.append(f"Technical accuracy ({tech:.1f}/10)")
    if conceptual < 6.5:
        weak_areas.append(f"Conceptual depth ({conceptual:.1f}/10)")
    if completeness < 6.5:
        weak_areas.append(f"Answer completeness & edge cases ({completeness:.1f}/10)")
    if comm < 6.5:
        weak_areas.append(f"Communication structure ({comm:.1f}/10)")
    if int(speech_summary.get("total_filler_words", 0) or 0) >= 5:
        weak_areas.append("Frequent spoken filler words")
    if (
        int(vision_summary.get("frames_analyzed", 0) or 0) > 0
        and _to_float(vision_summary.get("screen_attention_pct"), 100.0) < 70.0
    ):
        weak_areas.append("Consistent eye contact / camera presence")

    reasons: List[str] = []
    if total_turns == 0:
        reasons.append("No completed interview answers were recorded to evaluate role readiness.")
    else:
        reasons.append(
            f"Achieved {overall:.2f}/10 weighted overall score across {total_turns} turn(s) "
            f"(Technical: {tech:.1f}/10, Conceptual: {conceptual:.1f}/10)."
        )
        if mistakes:
            reasons.append(
                f"Flagged technical inaccuracy needing correction: {mistakes[0]}"
            )
        if missing:
            reasons.append(
                f"Missed expected depth on key concept(s): {', '.join(missing[:2])}."
            )
        elif decision in ("Strong Hire", "Hired"):
            reasons.append(
                "Demonstrated reliable problem understanding and clear communication under interview conditions."
            )

    improvement_plan: List[str] = []
    if missing:
        improvement_plan.append(
            f"Revise and practice explaining these missed concepts aloud: {', '.join(missing[:3])}."
        )
    if mistakes:
        improvement_plan.append(
            f"Review core facts around: {mistakes[0]}."
        )
    improvement_plan.extend(comm_block["style_improvements"][:2])
    if len(improvement_plan) < 3:
        improvement_plan.append(
            f"Run another {job_role} Real Interview focusing on trade-offs and concise STAR examples."
        )

    summary_map = {
        "Strong Hire": f"Strong candidate for {job_role}. Answered with high technical accuracy and composed delivery.",
        "Hired": f"Recommended for hire as {job_role}. Solid core fundamentals and effective communication, with minor polish areas.",
        "Borderline - Needs Improvement": (
            f"Borderline performance for {job_role} ({overall:.2f}/10). Core potential is visible, "
            "but technical gaps or incomplete answers prevent a clear hire recommendation right now."
        ),
        "Not Hired": (
            f"Not recommended for hire at this stage ({overall:.2f}/10). Key technical concepts or "
            "clear structured explanations fell below the target bar."
        ),
    }

    return {
        "hiring_verdict": {
            "decision": decision,
            "overall_score": round(overall, 2),
            "summary": summary_map[decision],
            "decision_reasons": reasons[:4],
            "weak_areas": weak_areas or ["Maintain consistency under deeper follow-ups"],
            "improvement_plan": improvement_plan[:4],
        },
        "communication_analysis": comm_block,
    }


class OllamaInterviewClient:
    """Async REST client communicating with a local Ollama server."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout_seconds: float = 45.0,
    ) -> None:
        self.base_url = (
            base_url or os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
        ).rstrip("/")
        self.model = model or os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
        self.timeout_seconds = timeout_seconds
        env_gpu = os.getenv("OLLAMA_NUM_GPU")
        self._forced_num_gpu: Optional[int] = int(env_gpu) if env_gpu else None

    @staticmethod
    def _is_vram_oom_response(response: httpx.Response) -> bool:
        """Detect Ollama CUDA out-of-memory errors that can recover via num_gpu fallback."""
        if response.status_code < 500:
            return False
        body = (response.text or "").lower()
        return any(
            marker in body
            for marker in ("out of memory", "cudamalloc", "cuda0 buffer", "allocate cuda")
        )

    async def _post_ollama_chat(
        self, payload: Dict[str, Any], timeout: float
    ) -> httpx.Response:
        url = f"{self.base_url}/api/chat"
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                return await client.post(url, json=payload)
        except httpx.ConnectError as exc:
            raise OllamaServiceError(
                f"Cannot connect to Ollama at {self.base_url}. "
                "Start Ollama first (or run 'ollama serve')."
            ) from exc
        except httpx.HTTPError as exc:
            raise OllamaServiceError(f"Ollama HTTP error: {exc}") from exc

    async def _chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.3,
        max_tokens: int = 350,
    ) -> Dict[str, Any]:
        """Send a structured JSON chat request with automatic VRAM OOM fallback."""
        gpu_ladder = (
            [self._forced_num_gpu]
            if self._forced_num_gpu is not None
            else [None, 16, 0]
        )

        last_error = ""
        for idx, num_gpu in enumerate(gpu_ladder):
            options: Dict[str, Any] = {
                "temperature": temperature,
                "num_predict": max_tokens,
                "num_ctx": 2048,
            }
            if num_gpu is not None:
                options["num_gpu"] = num_gpu

            payload = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
                "format": "json",
                "options": options,
            }

            req_timeout = max(self.timeout_seconds, 90.0) if num_gpu == 0 else self.timeout_seconds
            response = await self._post_ollama_chat(payload, req_timeout)

            if response.is_success:
                if num_gpu is not None and self._forced_num_gpu != num_gpu:
                    self._forced_num_gpu = num_gpu
                    print(
                        f"[OllamaInterviewClient] Switched to num_gpu={num_gpu} "
                        "to fit available laptop memory."
                    )
                data = response.json()
                raw_content = data.get("message", {}).get("content", "")
                return parse_json_object(raw_content)

            last_error = response.text[:300]
            if self._is_vram_oom_response(response) and idx < len(gpu_ladder) - 1:
                next_gpu = gpu_ladder[idx + 1]
                print(
                    f"[OllamaInterviewClient] GPU VRAM full ({response.status_code}). "
                    f"Retrying with num_gpu={next_gpu}..."
                )
                continue

            raise OllamaServiceError(
                f"Ollama HTTP {response.status_code}: {last_error or response.reason_phrase}"
            )

        raise OllamaServiceError(f"Ollama failed after VRAM fallback: {last_error}")

    async def health_check(self) -> List[str]:
        """Verify Ollama is reachable and return installed model names."""
        url = f"{self.base_url}/api/tags"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(url)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise OllamaServiceError(f"Ollama health check failed: {exc}") from exc

        models = response.json().get("models", [])
        return [m.get("name", "") for m in models if m.get("name")]

    async def generate_opening_question(
        self,
        job_role: str,
        difficulty: DifficultyLevel,
        mode: InterviewMode,
        resume_summary: str = "",
        max_core_questions: int = 5,
    ) -> Dict[str, str]:
        """Create a warm greeting and first technical/role-appropriate question."""
        system_prompt = (
            "You are a senior technical interviewer conducting a one-to-one voice interview. "
            "Respond ONLY with valid JSON. Keep spoken text natural, concise, and free of "
            "markdown symbols or bullet points because it will be read aloud by Text-to-Speech."
        )
        resume_note = (
            f"Candidate resume highlights: {resume_summary}\n"
            if resume_summary.strip()
            else "No resume provided; ask a core foundational question for the role.\n"
        )
        stage_note = ""
        greeting_schema = '"greeting": "1 short natural welcome sentence without any question", '
        if mode == InterviewMode.REAL:
            stage_note = (
                build_real_mode_topic_guidance(1, max_core_questions, resume_summary)
                + "\n"
            )
            greeting_schema = (
                '"greeting": "1 warm, human interviewer welcome greeting the candidate '
                'as the interview begins without asking any question yet", '
            )

        user_prompt = (
            f"Target role: {job_role}\n"
            f"Difficulty: {difficulty.value}\n"
            f"Mode: {mode.value}\n"
            f"{resume_note}"
            f"{stage_note}"
            "Return JSON with exactly these keys:\n"
            f"{{{greeting_schema}"
            '"question": "1 clear single interview question", '
            '"topic": "2-4 word topic name"}'
        )
        data = await self._chat_json(system_prompt, user_prompt, temperature=0.5, max_tokens=180)
        greeting = str(data.get("greeting", "")).strip() or (
            f"Welcome to your {job_role} mock interview."
        )
        question = str(data.get("question", "")).strip() or (
            "Can you walk me through a core project or technical concept you are confident in?"
        )
        topic = str(data.get("topic", "")).strip() or "Core Fundamentals"
        return {"greeting": greeting, "question": question, "topic": topic}

    async def evaluate_answer(
        self,
        job_role: str,
        difficulty: DifficultyLevel,
        question_text: str,
        student_transcript: str,
        recent_history: List[Dict[str, str]],
    ) -> TurnEvaluation:
        """Score a candidate's spoken answer strictly against the question asked."""
        system_prompt = (
            "You are a strict, fair technical evaluator. Grade ONLY against what the "
            "specific question asked. Do NOT invent unrelated technologies (e.g., do not "
            "expect SQLAlchemy for a MongoDB question). Respond ONLY with valid JSON."
        )
        user_prompt = (
            f"Role: {job_role} | Difficulty: {difficulty.value}\n"
            f"Recent context:\n{_format_history_block(recent_history)}\n\n"
            f"Question asked: {question_text}\n"
            f"Candidate spoken answer: {student_transcript}\n\n"
            "Rules:\n"
            "- incorrect_statements: ONLY list factually wrong technical claims made by the candidate. "
            "If the candidate says 'I don't know' or gives a brief incomplete answer without false claims, return [].\n"
            "- If the answer is only an intro phrase or vague buzzwords with no concrete technical steps "
            "(for example 'My approach involves the following steps:' without listing steps), score "
            "technical_correctness, conceptual_understanding, and completeness <= 3.\n"
            "- missing_concepts: list at most 2-3 core concepts directly expected for THIS question.\n"
            "- needs_follow_up: true ONLY if probing a partial answer makes sense; set false if they said 'I don't know' or gave a complete answer.\n\n"
            "Return JSON with exactly these keys:\n"
            "{\n"
            '  "technical_correctness": <number 0-10>,\n'
            '  "conceptual_understanding": <number 0-10>,\n'
            '  "relevance": <number 0-10>,\n'
            '  "completeness": <number 0-10>,\n'
            '  "communication_quality": <number 0-10>,\n'
            '  "incorrect_statements": [],\n'
            '  "missing_concepts": [],\n'
            '  "ideal_explanation": "1-2 concise sentences giving the ideal complete answer",\n'
            '  "needs_follow_up": <true or false>,\n'
            '  "follow_up_reason": "specific gap to ask about next, if needs_follow_up is true"\n'
            "}"
        )
        data = await self._chat_json(system_prompt, user_prompt, temperature=0.2, max_tokens=360)

        return TurnEvaluation(
            technical_correctness=_to_float(data.get("technical_correctness"), 5.0),
            conceptual_understanding=_to_float(data.get("conceptual_understanding"), 5.0),
            relevance=_to_float(data.get("relevance"), 5.0),
            completeness=_to_float(data.get("completeness"), 5.0),
            communication_quality=_to_float(data.get("communication_quality"), 5.0),
            incorrect_statements=_to_str_list(data.get("incorrect_statements")),
            missing_concepts=_to_str_list(data.get("missing_concepts")),
            ideal_explanation=str(data.get("ideal_explanation", "")).strip(),
            needs_follow_up=bool(data.get("needs_follow_up", False)),
            follow_up_reason=str(data.get("follow_up_reason", "")).strip(),
        )

    async def generate_interviewer_reply(
        self,
        decision: TurnDecision,
        job_role: str,
        resume_summary: str,
        recent_history: List[Dict[str, str]],
        asked_questions: List[str],
        upcoming_core_question: Optional[int] = None,
        max_core_questions: int = 5,
    ) -> Dict[str, str]:
        """Generate one clean spoken acknowledgement/coaching + at most one question."""
        policy = decision.response_policy
        turn = decision.turn_record

        system_prompt = (
            "You are a natural human interviewer speaking aloud via TTS. "
            "Always address the candidate in SECOND PERSON ('you', 'your') — NEVER say "
            "'I would' as if you are answering the question yourself. "
            "Respond ONLY with valid JSON. Never use markdown or bullet points. "
            "CRITICAL: Put ONLY statements (no questions!) in spoken_reply, and put "
            "AT MOST ONE single concise question in next_question."
        )

        # Architectural privacy boundary: Real Mode never receives mistakes/ideal answers
        if policy.mode == InterviewMode.PRACTICE:
            parts = []
            if policy.reveal_mistakes:
                parts.append(f"Corrections: {turn.evaluation.incorrect_statements}")
            if policy.reveal_missing_concepts:
                parts.append(f"Missing concepts: {turn.evaluation.missing_concepts}")
            if policy.reveal_ideal_explanation and turn.evaluation.ideal_explanation:
                parts.append(f"Ideal takeaway to teach simply: {turn.evaluation.ideal_explanation}")

            if parts:
                feedback_context = (
                    "PRACTICE MODE COACHING:\n"
                    + "\n".join(parts)
                    + "\nIn spoken_reply (2 sentences max), acknowledge what was good (if any) "
                    "and clearly teach the missing concept or correction like a friendly mentor.\n"
                )
            else:
                feedback_context = (
                    "PRACTICE MODE COACHING: The answer was strong. Praise briefly in 1 sentence.\n"
                )
        else:
            sample_a = REAL_MODE_TRANSITIONS[turn.turn_index % len(REAL_MODE_TRANSITIONS)]
            sample_b = REAL_MODE_TRANSITIONS[
                (turn.turn_index + 2) % len(REAL_MODE_TRANSITIONS)
            ]
            feedback_context = (
                "REAL INTERVIEW MODE STRICT RULE: Do NOT say if the answer was right or wrong, "
                "do NOT evaluate or coach mid-round, and do NOT reveal any missing concepts or ideal answers. "
                "In spoken_reply, give ONE short, natural human acknowledgement/transition "
                f"(never repeat the same cliché twice; varied style e.g. '{sample_a}' or '{sample_b}').\n"
            )

        if decision.next_action == NextAction.END_INTERVIEW:
            action_instruction = (
                "Conclude politely in spoken_reply, mention the detailed report is ready, "
                'and set next_question to "".'
            )
        elif decision.next_action == NextAction.FOLLOW_UP:
            reason = turn.evaluation.follow_up_reason or "clarify the missing concept"
            action_instruction = (
                f"Put ONE focused {decision.next_difficulty.value}-level follow-up question "
                f"in next_question (focus: {reason}). Do not repeat previous questions."
            )
        else:
            avoid = " | ".join(asked_questions[-6:])
            if policy.mode == InterviewMode.REAL:
                target_q = (
                    upcoming_core_question
                    if upcoming_core_question is not None
                    else (turn.core_question_number + 1)
                )
                stage_guidance = build_real_mode_topic_guidance(
                    target_q, max_core_questions, resume_summary
                )
                action_instruction = (
                    f"{stage_guidance}\n"
                    f"Put ONE fresh {decision.next_difficulty.value}-level single question for "
                    f"{job_role} in next_question. Do NOT repeat or rephrase these: [{avoid}]."
                )
            else:
                action_instruction = (
                    f"Switch to a DIFFERENT topic and put ONE fresh {decision.next_difficulty.value}-level "
                    f"question for {job_role} (resume: {resume_summary or 'core role skills'}) in next_question. "
                    f"Do NOT repeat or rephrase these: [{avoid}]."
                )

        user_prompt = (
            f"Mode: {policy.mode.value} | Next action: {decision.next_action.value}\n"
            f"Last question: {turn.question_text}\n"
            f"Candidate answer: {turn.user_transcript}\n"
            f"Recent conversation:\n{_format_history_block(recent_history)}\n\n"
            f"{feedback_context}"
            f"Instruction: {action_instruction}\n\n"
            "Return JSON with exactly these two keys:\n"
            '{"spoken_reply": "1-2 short statement sentences ONLY (NO question marks)", '
            '"next_question": "exactly ONE clear question (or empty string if ending)"}'
        )

        data = await self._chat_json(system_prompt, user_prompt, temperature=0.35, max_tokens=220)
        normalized = normalize_spoken_and_question(
            spoken_reply=str(data.get("spoken_reply", "")),
            next_question=str(data.get("next_question", "")),
            next_action=decision.next_action,
        )
        # Guard against small 3B models repeating verbatim "Got it, thank you." in Real Mode
        if (
            policy.mode == InterviewMode.REAL
            and decision.next_action != NextAction.END_INTERVIEW
            and normalized["spoken_reply"].strip().lower().startswith("got it, thank you")
        ):
            normalized["spoken_reply"] = REAL_MODE_TRANSITIONS[
                turn.turn_index % len(REAL_MODE_TRANSITIONS)
            ]
        return normalized

    async def generate_hiring_and_communication_report(
        self,
        job_role: str,
        summary_metrics: Dict[str, Any],
        speech_summary: Dict[str, Any],
        vision_summary: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Produce Real-Mode talking-style critique and calibrated hiring decision."""
        fallback = build_fallback_hiring_and_communication(
            job_role=job_role,
            summary_metrics=summary_metrics,
            speech_summary=speech_summary,
            vision_summary=vision_summary,
        )
        total_turns = int(summary_metrics.get("total_turns", 0) or 0)
        if total_turns <= 0:
            return fallback

        avg_scores = summary_metrics.get("average_scores") or {}
        reviews = list(summary_metrics.get("question_reviews") or [])
        compact_turns = []
        for item in reviews[:8]:
            q_short = str(item.get("question_text", ""))[:120]
            a_short = str(item.get("user_transcript", ""))[:180]
            score = item.get("overall_score", 0)
            compact_turns.append(f"- Q ({score}/10): {q_short} | Ans: {a_short}")

        spoken_turns = int(speech_summary.get("spoken_turns", 0) or 0)
        frames = int(vision_summary.get("frames_analyzed", 0) or 0)
        speech_line = (
            f"Voice telemetry ({spoken_turns} turns): avg {speech_summary.get('average_wpm', 0)} WPM, "
            f"{speech_summary.get('total_filler_words', 0)} fillers, "
            f"{speech_summary.get('total_pauses', 0)} pauses, "
            f"pitch std {speech_summary.get('avg_pitch_std_hz', 0)} Hz, "
            f"clarity='{speech_summary.get('clarity_summary', '')}'."
            if spoken_turns > 0
            else "Voice telemetry: none recorded (written session; do NOT invent pace or voice metrics)."
        )
        vision_line = (
            f"Vision telemetry ({frames} frames): face presence {vision_summary.get('face_presence_pct', 0)}%, "
            f"screen eye-contact {vision_summary.get('screen_attention_pct', 0)}%, "
            f"upright posture {vision_summary.get('posture_upright_pct', 0)}%."
            if frames > 0
            else "Vision telemetry: camera disabled (do NOT claim eye-contact or posture numbers)."
        )

        system_prompt = (
            "You are a senior hiring panelist finalizing a Real Technical + HR Mock Interview report. "
            "Assess BOTH technical readiness AND communication/talking style honestly using ONLY the "
            "provided transcript excerpts, scores, and telemetry numbers. Never invent metrics. "
            "Respond ONLY with valid JSON."
        )
        user_prompt = (
            f"Target role: {job_role}\n"
            f"Scores (out of 10): {avg_scores}\n"
            f"Flagged mistakes: {summary_metrics.get('mistakes_to_review', [])[:6]}\n"
            f"Missing concepts: {summary_metrics.get('missing_concepts_to_study', [])[:6]}\n"
            f"{speech_line}\n"
            f"{vision_line}\n"
            "Interview transcript summary:\n"
            + ("\n".join(compact_turns) or "No turns recorded.")
            + "\n\nReturn JSON with exactly these keys:\n"
            "{\n"
            '  "hiring_decision": "Strong Hire" | "Hired" | "Borderline - Needs Improvement" | "Not Hired",\n'
            '  "verdict_summary": "2-3 sentence hiring decision explanation addressing candidate in second person",\n'
            '  "decision_reasons": ["2-4 concrete reasons why hired or not hired referencing answers/scores"],\n'
            '  "weak_areas": ["2-4 specific technical or delivery weak areas"],\n'
            '  "improvement_plan": ["3-4 concrete actionable improvements"],\n'
            '  "talking_style": "short label describing candidate speaking/answering style",\n'
            '  "tone_and_professionalism": "1 sentence on composure, confidence, and rapport",\n'
            '  "clarity_and_structure": "1 sentence on phrasing clarity and answer organization",\n'
            '  "delivery_feedback": "2-3 sentences analyzing communication style using actual telemetry/answers",\n'
            '  "style_improvements": ["2-4 concrete communication/talking-style tips"]\n'
            "}"
        )

        try:
            raw = await self._chat_json(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=0.25,
                max_tokens=550,
            )
        except OllamaServiceError:
            return fallback

        final_decision = resolve_hiring_decision(
            str(raw.get("hiring_decision", "")),
            avg_scores,
            total_turns,
        )
        fb_verdict = fallback["hiring_verdict"]
        fb_comm = fallback["communication_analysis"]

        reasons = _to_str_list(raw.get("decision_reasons")) or fb_verdict["decision_reasons"]
        weak_areas = _to_str_list(raw.get("weak_areas")) or fb_verdict["weak_areas"]
        plan = _to_str_list(raw.get("improvement_plan")) or fb_verdict["improvement_plan"]
        style_tips = _to_str_list(raw.get("style_improvements")) or fb_comm["style_improvements"]

        return {
            "hiring_verdict": {
                "decision": final_decision,
                "overall_score": fb_verdict["overall_score"],
                "summary": str(raw.get("verdict_summary") or "").strip() or fb_verdict["summary"],
                "decision_reasons": reasons[:4],
                "weak_areas": weak_areas[:5],
                "improvement_plan": plan[:4],
            },
            "communication_analysis": {
                "talking_style": str(raw.get("talking_style") or "").strip() or fb_comm["talking_style"],
                "tone_and_professionalism": str(raw.get("tone_and_professionalism") or "").strip()
                or fb_comm["tone_and_professionalism"],
                "clarity_and_structure": str(raw.get("clarity_and_structure") or "").strip()
                or fb_comm["clarity_and_structure"],
                "delivery_feedback": str(raw.get("delivery_feedback") or "").strip()
                or fb_comm["delivery_feedback"],
                "style_improvements": style_tips[:4],
            },
        }
