"""State-driven conversational interview engine.

Manages interview lifecycle states, Practice vs Real Interview feedback policies,
deterministic rubric scoring, adaptive difficulty, and conversation history.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from time import monotonic
from typing import Any, Dict, List, Optional, Set


class InterviewState(str, Enum):
    """Finite states for a single voice interview session."""

    IDLE = "IDLE"
    AI_ASKING = "AI_ASKING"
    WAITING_FOR_USER = "WAITING_FOR_USER"
    USER_SPEAKING = "USER_SPEAKING"
    PROCESSING_TURN = "PROCESSING_TURN"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"


class InterviewMode(str, Enum):
    """Controls when corrections and ideal explanations are revealed."""

    PRACTICE = "practice"
    REAL = "real"


class DifficultyLevel(str, Enum):
    """Supported question difficulty levels."""

    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class NextAction(str, Enum):
    """Decision taken after evaluating a candidate's answer."""

    FOLLOW_UP = "FOLLOW_UP"
    NEXT_TOPIC = "NEXT_TOPIC"
    END_INTERVIEW = "END_INTERVIEW"


class InvalidStateTransitionError(RuntimeError):
    """Raised when an operation violates the allowed interview state flow."""


ALLOWED_TRANSITIONS: Dict[InterviewState, Set[InterviewState]] = {
    InterviewState.IDLE: {InterviewState.AI_ASKING, InterviewState.COMPLETED},
    InterviewState.AI_ASKING: {
        InterviewState.WAITING_FOR_USER,
        InterviewState.PAUSED,
        InterviewState.COMPLETED,
    },
    InterviewState.WAITING_FOR_USER: {
        InterviewState.USER_SPEAKING,
        InterviewState.PROCESSING_TURN,  # Supports direct push-to-talk audio submit
        InterviewState.PAUSED,
        InterviewState.COMPLETED,
    },
    InterviewState.USER_SPEAKING: {
        InterviewState.PROCESSING_TURN,
        InterviewState.PAUSED,
        InterviewState.COMPLETED,
    },
    InterviewState.PROCESSING_TURN: {
        InterviewState.AI_ASKING,
        InterviewState.WAITING_FOR_USER,  # Recover cleanly if STT/LLM/TTS errors
        InterviewState.COMPLETED,
    },
    InterviewState.PAUSED: {
        InterviewState.AI_ASKING,
        InterviewState.WAITING_FOR_USER,
        InterviewState.COMPLETED,
    },
    InterviewState.COMPLETED: set(),
}

DIFFICULTY_ORDER: List[DifficultyLevel] = [
    DifficultyLevel.EASY,
    DifficultyLevel.MEDIUM,
    DifficultyLevel.HARD,
]

# Transparent weights summing to 1.00 so overall scores are explainable, not black-box.
RUBRIC_WEIGHTS: Dict[str, float] = {
    "technical_correctness": 0.30,
    "conceptual_understanding": 0.25,
    "relevance": 0.15,
    "completeness": 0.15,
    "communication_quality": 0.15,
}


def _clamp_score(value: float) -> float:
    """Clamp any rubric sub-score to the valid 0.0–10.0 range."""
    return round(max(0.0, min(10.0, float(value))), 2)


@dataclass
class TurnEvaluation:
    """Structured rubric evaluation produced for one student answer."""

    technical_correctness: float
    conceptual_understanding: float
    relevance: float
    completeness: float
    communication_quality: float
    incorrect_statements: List[str] = field(default_factory=list)
    missing_concepts: List[str] = field(default_factory=list)
    ideal_explanation: str = ""
    needs_follow_up: bool = False
    follow_up_reason: str = ""

    def __post_init__(self) -> None:
        self.technical_correctness = _clamp_score(self.technical_correctness)
        self.conceptual_understanding = _clamp_score(self.conceptual_understanding)
        self.relevance = _clamp_score(self.relevance)
        self.completeness = _clamp_score(self.completeness)
        self.communication_quality = _clamp_score(self.communication_quality)

    @property
    def overall_score(self) -> float:
        """Compute deterministic weighted score out of 10."""
        weighted = (
            self.technical_correctness * RUBRIC_WEIGHTS["technical_correctness"]
            + self.conceptual_understanding * RUBRIC_WEIGHTS["conceptual_understanding"]
            + self.relevance * RUBRIC_WEIGHTS["relevance"]
            + self.completeness * RUBRIC_WEIGHTS["completeness"]
            + self.communication_quality * RUBRIC_WEIGHTS["communication_quality"]
        )
        return round(weighted, 2)


@dataclass
class ConversationTurn:
    """Immutable record of one completed Q&A turn stored in session history."""

    turn_index: int
    core_question_number: int
    is_follow_up: bool
    difficulty: DifficultyLevel
    question_text: str
    user_transcript: str
    evaluation: TurnEvaluation
    next_action: NextAction
    timestamp_utc: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


@dataclass
class ModeResponsePolicy:
    """Tells the response generator what it may reveal immediately vs defer."""

    mode: InterviewMode
    reveal_mistakes: bool
    reveal_missing_concepts: bool
    reveal_ideal_explanation: bool
    spoken_guidance: str


@dataclass
class TurnDecision:
    """Outcome returned after evaluating one turn and advancing the state machine."""

    next_action: NextAction
    next_state: InterviewState
    next_difficulty: DifficultyLevel
    turn_record: ConversationTurn
    response_policy: ModeResponsePolicy


class InterviewStateMachine:
    """Coordinates interview transitions, adaptive difficulty, and turn memory."""

    def __init__(
        self,
        session_id: str,
        job_role: str,
        mode: InterviewMode = InterviewMode.PRACTICE,
        initial_difficulty: DifficultyLevel = DifficultyLevel.MEDIUM,
        max_core_questions: int = 5,
        max_follow_ups_per_topic: int = 2,
    ) -> None:
        if max_core_questions < 1:
            raise ValueError("max_core_questions must be at least 1.")
        if max_follow_ups_per_topic < 0:
            raise ValueError("max_follow_ups_per_topic cannot be negative.")

        self.session_id = session_id
        self.job_role = job_role
        self.mode = mode
        self.current_difficulty = initial_difficulty
        self.max_core_questions = max_core_questions
        self.max_follow_ups_per_topic = max_follow_ups_per_topic

        self.state: InterviewState = InterviewState.IDLE
        self.core_questions_asked: int = 0
        self.follow_ups_on_current_topic: int = 0
        self.turns: List[ConversationTurn] = []

        self._started_at: Optional[float] = None
        self._completed_at: Optional[float] = None
        self._pause_started_at: Optional[float] = None
        self._paused_seconds_total: float = 0.0
        self._pre_pause_state: Optional[InterviewState] = None

    def _transition(self, target: InterviewState) -> InterviewState:
        """Move to target state if permitted; otherwise raise a descriptive error."""
        allowed = ALLOWED_TRANSITIONS[self.state]
        if target not in allowed:
            raise InvalidStateTransitionError(
                f"Cannot transition from {self.state.value} to {target.value}."
            )
        if target == InterviewState.COMPLETED and self._completed_at is None:
            if self._pause_started_at is not None:
                self._paused_seconds_total += max(0.0, monotonic() - self._pause_started_at)
                self._pause_started_at = None
            self._completed_at = monotonic()
        self.state = target
        return self.state

    @property
    def elapsed_seconds(self) -> int:
        """Active interview duration in seconds, excluding any paused intervals."""
        if self._started_at is None:
            return 0
        end_ref = self._completed_at if self._completed_at is not None else monotonic()
        paused_live = (
            max(0.0, monotonic() - self._pause_started_at)
            if self._pause_started_at is not None and self._completed_at is None
            else 0.0
        )
        return max(0, int(round(end_ref - self._started_at - self._paused_seconds_total - paused_live)))

    @property
    def remaining_questions(self) -> int:
        """Number of planned core questions remaining after the current question."""
        if self.state == InterviewState.COMPLETED:
            return 0
        return max(0, self.max_core_questions - self.core_questions_asked)

    def start_interview(self) -> InterviewState:
        """Begin session and move to AI_ASKING for the first core question."""
        self._transition(InterviewState.AI_ASKING)
        if self._started_at is None:
            self._started_at = monotonic()
        self.core_questions_asked = 1
        self.follow_ups_on_current_topic = 0
        return self.state

    def mark_question_spoken(self) -> InterviewState:
        """Mark TTS playback complete so the frontend can arm the microphone."""
        if self.state == InterviewState.WAITING_FOR_USER:
            return self.state
        if self.state == InterviewState.PAUSED:
            self._pre_pause_state = InterviewState.WAITING_FOR_USER
            return self.state
        return self._transition(InterviewState.WAITING_FOR_USER)

    def start_user_speaking(self) -> InterviewState:
        """Indicate the student has begun speaking."""
        if self.state == InterviewState.USER_SPEAKING:
            return self.state
        return self._transition(InterviewState.USER_SPEAKING)

    def begin_processing_answer(self) -> InterviewState:
        """Lock turn submission while STT and LLM evaluation run."""
        return self._transition(InterviewState.PROCESSING_TURN)

    def pause_interview(self) -> InterviewState:
        """Pause an active interview without losing turns or inflating duration."""
        if self.state == InterviewState.PAUSED:
            return self.state
        previous = self.state
        self._transition(InterviewState.PAUSED)
        self._pre_pause_state = (
            InterviewState.AI_ASKING
            if previous == InterviewState.AI_ASKING
            else InterviewState.WAITING_FOR_USER
        )
        self._pause_started_at = monotonic()
        return self.state

    def resume_interview(self) -> InterviewState:
        """Resume a paused interview back into active conversation."""
        if self.state != InterviewState.PAUSED:
            raise InvalidStateTransitionError(
                f"Cannot resume interview from {self.state.value}; session is not paused."
            )
        if self._pause_started_at is not None:
            self._paused_seconds_total += max(0.0, monotonic() - self._pause_started_at)
            self._pause_started_at = None
        target = self._pre_pause_state or InterviewState.WAITING_FOR_USER
        self._pre_pause_state = None
        return self._transition(target)

    def snapshot_turn_state(self) -> Dict[str, Any]:
        """Capture counters before turn evaluation so aborted turns can roll back."""
        return {
            "core_questions_asked": self.core_questions_asked,
            "follow_ups_on_current_topic": self.follow_ups_on_current_topic,
            "current_difficulty": self.current_difficulty,
            "turn_count": len(self.turns),
        }

    def recover_from_processing_error(
        self, snapshot: Optional[Dict[str, Any]] = None
    ) -> InterviewState:
        """Roll back an aborted evaluation/reply back to WAITING_FOR_USER safely."""
        if snapshot is not None:
            self.turns = self.turns[: int(snapshot["turn_count"])]
            self.core_questions_asked = int(snapshot["core_questions_asked"])
            self.follow_ups_on_current_topic = int(snapshot["follow_ups_on_current_topic"])
            self.current_difficulty = snapshot["current_difficulty"]
            self.state = InterviewState.WAITING_FOR_USER
            return self.state

        if self.state == InterviewState.PROCESSING_TURN:
            return self._transition(InterviewState.WAITING_FOR_USER)
        return self.state

    def force_end_interview(self) -> InterviewState:
        """Allow ending a session cleanly early (e.g., user clicks End Interview)."""
        if self.state == InterviewState.COMPLETED:
            return self.state
        return self._transition(InterviewState.COMPLETED)

    def _adjust_difficulty_for_next_topic(self) -> DifficultyLevel:
        """Update difficulty using a 2-turn rolling window to avoid sudden swings."""
        if len(self.turns) < 2:
            return self.current_difficulty

        recent_avg = (
            self.turns[-1].evaluation.overall_score
            + self.turns[-2].evaluation.overall_score
        ) / 2.0
        idx = DIFFICULTY_ORDER.index(self.current_difficulty)

        if recent_avg >= 8.0 and idx < len(DIFFICULTY_ORDER) - 1:
            self.current_difficulty = DIFFICULTY_ORDER[idx + 1]
        elif recent_avg <= 4.5 and idx > 0:
            self.current_difficulty = DIFFICULTY_ORDER[idx - 1]

        return self.current_difficulty

    def _build_mode_policy(
        self, evaluation: TurnEvaluation, next_action: NextAction
    ) -> ModeResponsePolicy:
        """Separate immediate coaching (Practice) from deferred feedback (Real)."""
        if self.mode == InterviewMode.REAL:
            guidance = (
                "Acknowledge briefly and professionally without revealing corrections "
                "or missing concepts. "
            )
            if next_action == NextAction.FOLLOW_UP:
                guidance += "Ask a targeted follow-up probing the weak or incomplete area."
            elif next_action == NextAction.NEXT_TOPIC:
                guidance += "Transition smoothly to the next topic question."
            else:
                guidance += "Thank the candidate professionally and conclude the interview."

            return ModeResponsePolicy(
                mode=self.mode,
                reveal_mistakes=False,
                reveal_missing_concepts=False,
                reveal_ideal_explanation=False,
                spoken_guidance=guidance,
            )

        # Practice Mode: polite coaching + reveal gaps right away
        has_mistakes = len(evaluation.incorrect_statements) > 0
        has_missing = len(evaluation.missing_concepts) > 0
        needs_ideal = evaluation.overall_score < 8.0 or has_mistakes or has_missing

        guidance = (
            "Respond as a supportive coach. Praise what is correct, politely clarify "
            "any mistakes or missing points, and then "
        )
        if next_action == NextAction.FOLLOW_UP:
            guidance += "ask a clarifying follow-up question."
        elif next_action == NextAction.NEXT_TOPIC:
            guidance += "ask the next topic question."
        else:
            guidance += "wrap up warmly and summarize readiness for the final report."

        return ModeResponsePolicy(
            mode=self.mode,
            reveal_mistakes=has_mistakes,
            reveal_missing_concepts=has_missing,
            reveal_ideal_explanation=needs_ideal,
            spoken_guidance=guidance,
        )

    def process_turn(
        self,
        question_text: str,
        user_transcript: str,
        evaluation: TurnEvaluation,
    ) -> TurnDecision:
        """Record an evaluated turn, apply follow-up/difficulty rules, and advance."""
        if self.state != InterviewState.PROCESSING_TURN:
            raise InvalidStateTransitionError(
                f"process_turn requires PROCESSING_TURN state, got {self.state.value}."
            )

        is_follow_up = self.follow_ups_on_current_topic > 0
        can_follow_up = (
            evaluation.needs_follow_up
            and self.follow_ups_on_current_topic < self.max_follow_ups_per_topic
        )

        if can_follow_up:
            next_action = NextAction.FOLLOW_UP
        elif self.core_questions_asked < self.max_core_questions:
            next_action = NextAction.NEXT_TOPIC
        else:
            next_action = NextAction.END_INTERVIEW

        turn_record = ConversationTurn(
            turn_index=len(self.turns) + 1,
            core_question_number=self.core_questions_asked,
            is_follow_up=is_follow_up,
            difficulty=self.current_difficulty,
            question_text=question_text,
            user_transcript=user_transcript,
            evaluation=evaluation,
            next_action=next_action,
        )
        self.turns.append(turn_record)

        if next_action == NextAction.FOLLOW_UP:
            self.follow_ups_on_current_topic += 1
            next_state = self._transition(InterviewState.AI_ASKING)
        elif next_action == NextAction.NEXT_TOPIC:
            self.follow_ups_on_current_topic = 0
            self.core_questions_asked += 1
            self._adjust_difficulty_for_next_topic()
            next_state = self._transition(InterviewState.AI_ASKING)
        else:
            next_state = self._transition(InterviewState.COMPLETED)

        policy = self._build_mode_policy(evaluation, next_action)
        return TurnDecision(
            next_action=next_action,
            next_state=next_state,
            next_difficulty=self.current_difficulty,
            turn_record=turn_record,
            response_policy=policy,
        )

    def get_recent_history(self, limit: int = 6) -> List[Dict[str, str]]:
        """Return recent Q&A pairs for LLM prompt context without overflowing tokens."""
        history: List[Dict[str, str]] = []
        for turn in self.turns[-limit:]:
            history.append({"role": "interviewer", "content": turn.question_text})
            history.append({"role": "candidate", "content": turn.user_transcript})
        return history

    def build_summary_metrics(self) -> Dict[str, object]:
        """Aggregate transparent, non-fabricated statistics for the final report."""
        total_turns = len(self.turns)
        if total_turns == 0:
            return {
                "session_id": self.session_id,
                "job_role": self.job_role,
                "mode": self.mode.value,
                "total_turns": 0,
                "elapsed_seconds": self.elapsed_seconds,
                "remaining_questions": self.remaining_questions,
                "average_scores": {},
                "mistakes_to_review": [],
                "missing_concepts_to_study": [],
                "question_reviews": [],
            }

        def avg(attr: str) -> float:
            return round(
                sum(getattr(t.evaluation, attr) for t in self.turns) / total_turns, 2
            )

        mistakes: List[str] = []
        missing: List[str] = []
        question_reviews: List[Dict[str, object]] = []
        for turn in self.turns:
            mistakes.extend(turn.evaluation.incorrect_statements)
            missing.extend(turn.evaluation.missing_concepts)
            question_reviews.append(
                {
                    "turn_index": turn.turn_index,
                    "core_question_number": turn.core_question_number,
                    "is_follow_up": turn.is_follow_up,
                    "difficulty": turn.difficulty.value,
                    "question_text": turn.question_text,
                    "user_transcript": turn.user_transcript,
                    "overall_score": turn.evaluation.overall_score,
                    "scores": {
                        "technical_correctness": turn.evaluation.technical_correctness,
                        "conceptual_understanding": turn.evaluation.conceptual_understanding,
                        "relevance": turn.evaluation.relevance,
                        "completeness": turn.evaluation.completeness,
                        "communication_quality": turn.evaluation.communication_quality,
                    },
                    "incorrect_statements": list(turn.evaluation.incorrect_statements),
                    "missing_concepts": list(turn.evaluation.missing_concepts),
                    "ideal_explanation": turn.evaluation.ideal_explanation,
                }
            )

        return {
            "session_id": self.session_id,
            "job_role": self.job_role,
            "mode": self.mode.value,
            "final_difficulty": self.current_difficulty.value,
            "total_turns": total_turns,
            "core_questions_covered": self.core_questions_asked,
            "remaining_questions": self.remaining_questions,
            "elapsed_seconds": self.elapsed_seconds,
            "average_scores": {
                "overall": avg("overall_score"),
                "technical_correctness": avg("technical_correctness"),
                "conceptual_understanding": avg("conceptual_understanding"),
                "relevance": avg("relevance"),
                "completeness": avg("completeness"),
                "communication_quality": avg("communication_quality"),
            },
            # Preserve insertion order while deduplicating repeated items
            "mistakes_to_review": list(dict.fromkeys(mistakes)),
            "missing_concepts_to_study": list(dict.fromkeys(missing)),
            "question_reviews": question_reviews,
        }
