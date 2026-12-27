"""Unit tests for the conversational interview state machine."""

import unittest

from app.engine.state_machine import (
    DifficultyLevel,
    InterviewMode,
    InterviewState,
    InterviewStateMachine,
    InvalidStateTransitionError,
    NextAction,
    TurnEvaluation,
)


class TestInterviewStateMachine(unittest.TestCase):
    """Verifies state transitions, mode rules, difficulty scaling, and guardrails."""

    def test_valid_lifecycle_and_practice_mode_reveals_feedback(self) -> None:
        engine = InterviewStateMachine(
            session_id="sess-001",
            job_role="Software Engineer",
            mode=InterviewMode.PRACTICE,
            initial_difficulty=DifficultyLevel.MEDIUM,
            max_core_questions=3,
        )
        self.assertEqual(engine.state, InterviewState.IDLE)

        self.assertEqual(engine.start_interview(), InterviewState.AI_ASKING)
        self.assertEqual(engine.mark_question_spoken(), InterviewState.WAITING_FOR_USER)
        self.assertEqual(engine.start_user_speaking(), InterviewState.USER_SPEAKING)
        self.assertEqual(engine.begin_processing_answer(), InterviewState.PROCESSING_TURN)

        # Simulates the Array vs Linked List partial answer example
        evaluation = TurnEvaluation(
            technical_correctness=7.0,
            conceptual_understanding=6.0,
            relevance=9.0,
            completeness=5.0,
            communication_quality=7.0,
            incorrect_statements=[],
            missing_concepts=["Direct O(1) indexing vs O(n) traversal"],
            ideal_explanation="Arrays use contiguous memory for O(1) indexing.",
            needs_follow_up=True,
        )
        decision = engine.process_turn(
            question_text="What is the difference between an Array and a Linked List?",
            user_transcript="Array stores elements in continuous memory, linked list stores in different locations.",
            evaluation=evaluation,
        )

        self.assertEqual(decision.next_action, NextAction.FOLLOW_UP)
        self.assertEqual(decision.next_state, InterviewState.AI_ASKING)
        self.assertTrue(decision.response_policy.reveal_missing_concepts)
        self.assertTrue(decision.response_policy.reveal_ideal_explanation)
        self.assertAlmostEqual(decision.turn_record.evaluation.overall_score, 6.75)

    def test_real_mode_hides_corrections_until_final_report(self) -> None:
        engine = InterviewStateMachine(
            session_id="sess-002",
            job_role="Backend Developer",
            mode=InterviewMode.REAL,
            max_core_questions=2,
        )
        engine.start_interview()
        engine.mark_question_spoken()
        engine.begin_processing_answer()  # Direct push-to-talk submit

        evaluation = TurnEvaluation(
            technical_correctness=3.0,
            conceptual_understanding=4.0,
            relevance=6.0,
            completeness=3.0,
            communication_quality=6.0,
            incorrect_statements=["Linked lists support O(1) index lookup."],
            missing_concepts=["Pointer overhead"],
            ideal_explanation="Linked lists require O(n) traversal to reach an index.",
            needs_follow_up=False,
        )
        decision = engine.process_turn(
            question_text="Compare Array and Linked List lookup speed.",
            user_transcript="Linked lists support O(1) index lookup.",
            evaluation=evaluation,
        )

        self.assertEqual(decision.next_action, NextAction.NEXT_TOPIC)
        self.assertFalse(decision.response_policy.reveal_mistakes)
        self.assertFalse(decision.response_policy.reveal_missing_concepts)
        self.assertFalse(decision.response_policy.reveal_ideal_explanation)

        # Mistakes and per-question review must still be saved in summary for the final report
        summary = engine.build_summary_metrics()
        self.assertEqual(
            summary["mistakes_to_review"],
            ["Linked lists support O(1) index lookup."],
        )
        self.assertEqual(len(summary["question_reviews"]), 1)
        review = summary["question_reviews"][0]
        self.assertEqual(review["question_text"], "Compare Array and Linked List lookup speed.")
        self.assertEqual(review["user_transcript"], "Linked lists support O(1) index lookup.")
        self.assertIn("ideal_explanation", review)
        self.assertEqual(review["missing_concepts"], ["Pointer overhead"])

    def test_follow_up_cap_prevents_infinite_loops_and_ends_interview(self) -> None:
        engine = InterviewStateMachine(
            session_id="sess-003",
            job_role="ML Engineer",
            max_core_questions=1,
            max_follow_ups_per_topic=1,
        )
        engine.start_interview()

        weak_eval = TurnEvaluation(
            technical_correctness=4.0,
            conceptual_understanding=4.0,
            relevance=5.0,
            completeness=4.0,
            communication_quality=5.0,
            needs_follow_up=True,
        )

        # Turn 1: allowed 1 follow-up
        engine.mark_question_spoken()
        engine.begin_processing_answer()
        first = engine.process_turn("Q1", "Weak answer", weak_eval)
        self.assertEqual(first.next_action, NextAction.FOLLOW_UP)

        # Turn 2: follow-up cap reached and max_core_questions == 1 -> must END
        engine.mark_question_spoken()
        engine.begin_processing_answer()
        second = engine.process_turn("Follow-up Q1", "Still weak", weak_eval)
        self.assertEqual(second.next_action, NextAction.END_INTERVIEW)
        self.assertEqual(second.next_state, InterviewState.COMPLETED)

    def test_adaptive_difficulty_increases_after_two_strong_turns(self) -> None:
        engine = InterviewStateMachine(
            session_id="sess-004",
            job_role="SDE",
            initial_difficulty=DifficultyLevel.EASY,
            max_core_questions=4,
        )
        strong_eval = TurnEvaluation(
            technical_correctness=9.0,
            conceptual_understanding=9.0,
            relevance=9.0,
            completeness=8.5,
            communication_quality=9.0,
            needs_follow_up=False,
        )

        engine.start_interview()
        engine.mark_question_spoken()
        engine.begin_processing_answer()
        turn1 = engine.process_turn("Q1", "Great answer", strong_eval)
        # Only 1 turn so far: difficulty remains EASY
        self.assertEqual(turn1.next_difficulty, DifficultyLevel.EASY)

        engine.mark_question_spoken()
        engine.begin_processing_answer()
        turn2 = engine.process_turn("Q2", "Another great answer", strong_eval)
        # 2 strong turns >= 8.0 avg -> difficulty scales to MEDIUM
        self.assertEqual(turn2.next_difficulty, DifficultyLevel.MEDIUM)

    def test_invalid_state_transition_raises_error(self) -> None:
        engine = InterviewStateMachine(session_id="sess-005", job_role="SDE")
        with self.assertRaises(InvalidStateTransitionError):
            engine.begin_processing_answer()

    def test_recover_from_processing_error_restores_waiting_state(self) -> None:
        engine = InterviewStateMachine(session_id="sess-006", job_role="SDE", max_core_questions=2)
        engine.start_interview()
        engine.mark_question_spoken()
        snap = engine.snapshot_turn_state()
        engine.begin_processing_answer()

        # Simulate process_turn mutating before a downstream reply call failed
        engine.process_turn("Q1", "Partial", TurnEvaluation(6, 6, 7, 6, 6))
        self.assertEqual(len(engine.turns), 1)
        self.assertEqual(engine.core_questions_asked, 2)

        recovered = engine.recover_from_processing_error(snap)
        self.assertEqual(recovered, InterviewState.WAITING_FOR_USER)
        self.assertEqual(len(engine.turns), 0)
        self.assertEqual(engine.core_questions_asked, 1)

    def test_pause_and_resume_restores_previous_turn_state(self) -> None:
        engine = InterviewStateMachine(session_id="sess-007", job_role="Backend Dev", max_core_questions=3)
        engine.start_interview()
        self.assertEqual(engine.remaining_questions, 2)
        engine.mark_question_spoken()

        self.assertEqual(engine.pause_interview(), InterviewState.PAUSED)
        with self.assertRaises(InvalidStateTransitionError):
            engine.begin_processing_answer()

        self.assertEqual(engine.resume_interview(), InterviewState.WAITING_FOR_USER)
        summary = engine.build_summary_metrics()
        self.assertIn("elapsed_seconds", summary)
        self.assertEqual(summary["remaining_questions"], 2)


if __name__ == "__main__":
    unittest.main()
