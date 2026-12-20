"""End-to-end conversational interview runner combining state machine + Ollama LLM."""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.engine.state_machine import (
    DifficultyLevel,
    InterviewMode,
    InterviewState,
    InterviewStateMachine,
    NextAction,
    TurnEvaluation,
)
from app.services.llm_interviewer import OllamaInterviewClient


@dataclass
class InterviewTurnOutput:
    """Payload returned to WebSocket/CLI/REST callers after starting or answering."""

    state: InterviewState
    spoken_text: str
    next_question: str
    is_follow_up: bool
    difficulty: DifficultyLevel
    is_completed: bool
    visible_feedback: Optional[Dict[str, Any]] = None
    final_summary: Optional[Dict[str, Any]] = None


class ConversationalInterviewRunner:
    """Orchestrates one live conversational mock interview session."""

    def __init__(
        self,
        session_id: str,
        job_role: str,
        mode: InterviewMode = InterviewMode.PRACTICE,
        initial_difficulty: DifficultyLevel = DifficultyLevel.MEDIUM,
        max_core_questions: int = 5,
        max_follow_ups_per_topic: int = 2,
        resume_summary: str = "",
        llm_client: Optional[OllamaInterviewClient] = None,
    ) -> None:
        self.resume_summary = resume_summary
        self.llm = llm_client or OllamaInterviewClient()
        self.state_machine = InterviewStateMachine(
            session_id=session_id,
            job_role=job_role,
            mode=mode,
            initial_difficulty=initial_difficulty,
            max_core_questions=max_core_questions,
            max_follow_ups_per_topic=max_follow_ups_per_topic,
        )
        self.current_question: str = ""
        self.asked_questions: List[str] = []

    async def start(self) -> InterviewTurnOutput:
        """Start the session and generate the opening greeting + first question."""
        # Call LLM before advancing state so an offline Ollama leaves state at IDLE
        opening = await self.llm.generate_opening_question(
            job_role=self.state_machine.job_role,
            difficulty=self.state_machine.current_difficulty,
            mode=self.state_machine.mode,
            resume_summary=self.resume_summary,
            max_core_questions=self.state_machine.max_core_questions,
        )
        state = self.state_machine.start_interview()
        self.current_question = opening["question"]
        self.asked_questions.append(self.current_question)
        combined_spoken = f"{opening['greeting']} {self.current_question}".strip()

        return InterviewTurnOutput(
            state=state,
            spoken_text=combined_spoken,
            next_question=self.current_question,
            is_follow_up=False,
            difficulty=self.state_machine.current_difficulty,
            is_completed=False,
        )

    def mark_ai_finished_speaking(self) -> InterviewState:
        """Transition to WAITING_FOR_USER once TTS playback completes."""
        return self.state_machine.mark_question_spoken()

    def mark_user_started_speaking(self) -> InterviewState:
        """Transition to USER_SPEAKING when mic recording begins."""
        return self.state_machine.start_user_speaking()

    @staticmethod
    def _build_visible_feedback(
        mode: InterviewMode, evaluation: TurnEvaluation
    ) -> Optional[Dict[str, Any]]:
        """Expose turn corrections immediately in Practice Mode; hide in Real Mode."""
        if mode != InterviewMode.PRACTICE:
            return None
        return {
            "overall_score": evaluation.overall_score,
            "incorrect_statements": evaluation.incorrect_statements,
            "missing_concepts": evaluation.missing_concepts,
            "ideal_explanation": evaluation.ideal_explanation,
        }

    async def submit_answer(self, student_transcript: str) -> InterviewTurnOutput:
        """Evaluate student answer, advance state machine, and craft next AI turn."""
        cleaned_answer = (student_transcript or "").strip()
        if not cleaned_answer:
            cleaned_answer = "(No clear spoken answer captured.)"

        snapshot = self.state_machine.snapshot_turn_state()
        self.state_machine.begin_processing_answer()
        recent_history = self.state_machine.get_recent_history()

        try:
            evaluation = await self.llm.evaluate_answer(
                job_role=self.state_machine.job_role,
                difficulty=self.state_machine.current_difficulty,
                question_text=self.current_question,
                student_transcript=cleaned_answer,
                recent_history=recent_history,
            )

            decision = self.state_machine.process_turn(
                question_text=self.current_question,
                user_transcript=cleaned_answer,
                evaluation=evaluation,
            )

            reply = await self.llm.generate_interviewer_reply(
                decision=decision,
                job_role=self.state_machine.job_role,
                resume_summary=self.resume_summary,
                recent_history=self.state_machine.get_recent_history(),
                asked_questions=self.asked_questions,
                upcoming_core_question=self.state_machine.core_questions_asked,
                max_core_questions=self.state_machine.max_core_questions,
            )
        except Exception:
            self.state_machine.recover_from_processing_error(snapshot)
            raise

        next_question = reply["next_question"]
        if next_question:
            self.current_question = next_question
            self.asked_questions.append(next_question)

        spoken_parts = [reply["spoken_reply"]]
        if next_question:
            spoken_parts.append(next_question)
        combined_spoken = " ".join(part for part in spoken_parts if part).strip()

        is_completed = decision.next_state == InterviewState.COMPLETED
        final_summary = (
            self.state_machine.build_summary_metrics() if is_completed else None
        )

        return InterviewTurnOutput(
            state=decision.next_state,
            spoken_text=combined_spoken,
            next_question=next_question,
            is_follow_up=(decision.next_action == NextAction.FOLLOW_UP),
            difficulty=decision.next_difficulty,
            is_completed=is_completed,
            visible_feedback=self._build_visible_feedback(
                self.state_machine.mode, evaluation
            ),
            final_summary=final_summary,
        )
