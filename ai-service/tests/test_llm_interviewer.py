"""Unit tests for Ollama JSON parsing, reply normalization, and mode isolation."""

import unittest
from unittest.mock import AsyncMock

import httpx

from app.engine.conversational_runner import ConversationalInterviewRunner
from app.engine.state_machine import (
    DifficultyLevel,
    InterviewMode,
    InterviewState,
    InterviewStateMachine,
    NextAction,
    TurnDecision,
    TurnEvaluation,
)
from app.services.llm_interviewer import (
    OllamaInterviewClient,
    OllamaServiceError,
    build_fallback_hiring_and_communication,
    build_real_mode_topic_guidance,
    normalize_spoken_and_question,
    parse_json_object,
    resolve_hiring_decision,
)


class TestJSONParserAndNormalization(unittest.TestCase):
    """Verifies safe JSON extraction and single-question reply normalization."""

    def test_parses_markdown_wrapped_json(self) -> None:
        raw = '```json\n{"question": "Explain REST APIs.", "topic": "Web"}\n```'
        parsed = parse_json_object(raw)
        self.assertEqual(parsed["question"], "Explain REST APIs.")

    def test_raises_on_non_json_output(self) -> None:
        with self.assertRaises(OllamaServiceError):
            parse_json_object("Sorry, I forgot to format JSON.")

    def test_normalize_moves_stray_question_from_reply_when_next_empty(self) -> None:
        result = normalize_spoken_and_question(
            spoken_reply="Good start. Can you explain insertion complexity?",
            next_question="",
            next_action=NextAction.FOLLOW_UP,
        )
        self.assertEqual(result["spoken_reply"], "Good start.")
        self.assertEqual(
            result["next_question"], "Can you explain insertion complexity?"
        )

    def test_normalize_keeps_only_one_question_and_strips_extra_from_reply(self) -> None:
        result = normalize_spoken_and_question(
            spoken_reply="Nice point. Why did you use Redis? How does caching help?",
            next_question="How does indexing work in MongoDB? What about sharding?",
            next_action=NextAction.NEXT_TOPIC,
        )
        self.assertEqual(result["spoken_reply"], "Nice point.")
        self.assertEqual(result["next_question"], "How does indexing work in MongoDB?")

    def test_normalize_strips_stray_questions_on_end_interview(self) -> None:
        result = normalize_spoken_and_question(
            spoken_reply="Your detailed report is ready. How do you ensure consistency?",
            next_question="Should be cleared",
            next_action=NextAction.END_INTERVIEW,
        )
        self.assertEqual(result["spoken_reply"], "Your detailed report is ready.")
        self.assertEqual(result["next_question"], "")


class TestModeIsolationAndRunner(unittest.IsolatedAsyncioTestCase):
    """Tests Real vs Practice privacy boundaries and multi-turn runner flow."""

    async def test_real_mode_prompt_never_receives_ideal_explanation(self) -> None:
        client = OllamaInterviewClient(model="qwen2.5:3b")
        captured_prompts = []

        async def fake_chat_json(
            system_prompt: str,
            user_prompt: str,
            temperature: float = 0.3,
            max_tokens: int = 350,
        ):
            captured_prompts.append(user_prompt)
            return {
                "spoken_reply": "Thank you, let's look at another aspect.",
                "next_question": "What is the time complexity of inserting at the head?",
            }

        client._chat_json = fake_chat_json  # type: ignore[method-assign]

        sm = InterviewStateMachine(
            "s1", "Backend Dev", mode=InterviewMode.REAL, max_core_questions=2
        )
        sm.start_interview()
        sm.mark_question_spoken()
        sm.begin_processing_answer()

        secret_ideal = "SECRET_IDEAL_EXPLANATION_DO_NOT_LEAK"
        evaluation = TurnEvaluation(
            technical_correctness=4.0,
            conceptual_understanding=4.0,
            relevance=6.0,
            completeness=3.0,
            communication_quality=6.0,
            incorrect_statements=["SECRET_MISTAKE_MARKER"],
            missing_concepts=["SECRET_MISSING_CONCEPT"],
            ideal_explanation=secret_ideal,
            needs_follow_up=True,
            follow_up_reason="Check insertion complexity",
        )
        decision: TurnDecision = sm.process_turn("Q1", "Bad answer", evaluation)

        reply = await client.generate_interviewer_reply(
            decision=decision,
            job_role="Backend Dev",
            resume_summary="Python, FastAPI",
            recent_history=sm.get_recent_history(),
            asked_questions=["Q1"],
        )

        self.assertIn("next_question", reply)
        sent_prompt = captured_prompts[0]
        self.assertNotIn(secret_ideal, sent_prompt)
        self.assertNotIn("SECRET_MISTAKE_MARKER", sent_prompt)
        self.assertNotIn("SECRET_MISSING_CONCEPT", sent_prompt)

    async def test_practice_mode_conversational_runner_end_to_end(self) -> None:
        mock_llm = AsyncMock(spec=OllamaInterviewClient)
        mock_llm.generate_opening_question.return_value = {
            "greeting": "Hi! Let's begin your practice interview.",
            "question": "What is the difference between an Array and a Linked List?",
            "topic": "Data Structures",
        }
        mock_llm.evaluate_answer.return_value = TurnEvaluation(
            technical_correctness=7.0,
            conceptual_understanding=6.0,
            relevance=9.0,
            completeness=5.0,
            communication_quality=7.0,
            missing_concepts=["Direct O(1) indexing vs O(n) traversal"],
            ideal_explanation="Arrays allow O(1) direct indexing; linked lists require traversal.",
            needs_follow_up=False,
        )
        mock_llm.generate_interviewer_reply.return_value = {
            "spoken_reply": "Good start! Also remember arrays support direct indexing.",
            "next_question": "",
        }

        runner = ConversationalInterviewRunner(
            session_id="cli-test",
            job_role="Software Engineer",
            mode=InterviewMode.PRACTICE,
            initial_difficulty=DifficultyLevel.MEDIUM,
            max_core_questions=1,
            llm_client=mock_llm,
        )

        start_out = await runner.start()
        self.assertEqual(start_out.state, InterviewState.AI_ASKING)
        self.assertIn("Array and a Linked List", start_out.next_question)

        runner.mark_ai_finished_speaking()
        turn_out = await runner.submit_answer(
            "Array uses continuous memory and linked list uses separate nodes."
        )

        self.assertTrue(turn_out.is_completed)
        self.assertEqual(turn_out.state, InterviewState.COMPLETED)
        self.assertIsNotNone(turn_out.visible_feedback)
        self.assertIsNotNone(turn_out.final_summary)
        self.assertEqual(turn_out.final_summary["total_turns"], 1)

    async def test_ollama_cuda_oom_automatically_falls_back_to_lower_num_gpu(self) -> None:
        client = OllamaInterviewClient(model="qwen2.5:3b")
        sent_payloads = []

        async def fake_post(payload, timeout):
            sent_payloads.append(payload)
            if len(sent_payloads) == 1:
                return httpx.Response(
                    500,
                    json={"error": "cudaMalloc failed: out of memory"},
                )
            return httpx.Response(
                200,
                json={"message": {"content": '{"greeting":"Hi!","question":"Explain OOP?","topic":"OOP"}'}},
            )

        client._post_ollama_chat = fake_post  # type: ignore[method-assign]
        res = await client.generate_opening_question(
            job_role="Software Engineer",
            difficulty=DifficultyLevel.MEDIUM,
            mode=InterviewMode.PRACTICE,
        )

        self.assertEqual(res["question"], "Explain OOP?")
        self.assertEqual(len(sent_payloads), 2)
        self.assertNotIn("num_gpu", sent_payloads[0]["options"])
        self.assertEqual(sent_payloads[1]["options"]["num_gpu"], 16)
        self.assertEqual(client._forced_num_gpu, 16)

    async def test_real_mode_topic_rotation_covers_resume_tech_and_hr(self) -> None:
        stage1 = build_real_mode_topic_guidance(1, 3, "Python, FastAPI, MongoDB")
        stage2 = build_real_mode_topic_guidance(2, 3, "Python, FastAPI, MongoDB")
        stage3 = build_real_mode_topic_guidance(3, 3, "Python, FastAPI, MongoDB")

        self.assertIn("Resume Project", stage1)
        self.assertIn("Rotating Technical", stage2)
        self.assertIn("HR & Behavioral STAR Round", stage3)

    async def test_real_mode_replaces_repetitive_got_it_phrase(self) -> None:
        client = OllamaInterviewClient(model="qwen2.5:3b")

        async def fake_chat_json(system_prompt, user_prompt, temperature=0.35, max_tokens=220):
            return {
                "spoken_reply": "Got it, thank you.",
                "next_question": "How do you prevent race conditions in FastAPI?",
            }

        client._chat_json = fake_chat_json  # type: ignore[method-assign]
        sm = InterviewStateMachine("s-real", "Backend Dev", mode=InterviewMode.REAL, max_core_questions=3)
        sm.start_interview()
        sm.mark_question_spoken()
        sm.begin_processing_answer()
        ev = TurnEvaluation(7.0, 7.0, 8.0, 7.0, 7.5, needs_follow_up=False)
        decision = sm.process_turn("Tell me about your FastAPI project.", "I built CRUD routes.", ev)

        reply = await client.generate_interviewer_reply(
            decision=decision,
            job_role="Backend Dev",
            resume_summary="Python, FastAPI",
            recent_history=sm.get_recent_history(),
            asked_questions=["Tell me about your FastAPI project."],
            upcoming_core_question=sm.core_questions_asked,
            max_core_questions=3,
        )
        self.assertNotIn("got it, thank you", reply["spoken_reply"].lower())
        self.assertTrue(reply["next_question"].endswith("?"))

    async def test_hiring_decision_calibration_and_communication_analysis(self) -> None:
        self.assertEqual(
            resolve_hiring_decision("Strong Hire", {"overall": 4.2, "technical_correctness": 4.0}, 3),
            "Not Hired",
        )
        self.assertEqual(
            resolve_hiring_decision("Hired", {"overall": 5.5, "technical_correctness": 5.2}, 3),
            "Borderline - Needs Improvement",
        )
        self.assertEqual(
            resolve_hiring_decision("Hired", {"overall": 7.6, "technical_correctness": 7.8}, 3),
            "Hired",
        )

        client = OllamaInterviewClient(model="qwen2.5:3b")

        async def fake_chat_fail(*args, **kwargs):
            raise OllamaServiceError("offline")

        client._chat_json = fake_chat_fail  # type: ignore[method-assign]
        fallback_report = await client.generate_hiring_and_communication_report(
            job_role="ML Engineer",
            summary_metrics={
                "total_turns": 2,
                "average_scores": {
                    "overall": 5.4,
                    "technical_correctness": 5.0,
                    "conceptual_understanding": 5.5,
                    "completeness": 5.0,
                    "communication_quality": 6.0,
                },
                "mistakes_to_review": ["Claimed CNNs do not use weight sharing."],
                "missing_concepts_to_study": ["Backpropagation through time"],
                "question_reviews": [],
            },
            speech_summary={
                "spoken_turns": 2,
                "average_wpm": 182.0,
                "total_filler_words": 7,
                "total_pauses": 2,
                "avg_pitch_std_hz": 20.0,
                "clarity_summary": "Clear & Expressive",
            },
            vision_summary={
                "frames_analyzed": 10,
                "face_presence_pct": 95.0,
                "screen_attention_pct": 62.0,
                "posture_upright_pct": 88.0,
            },
        )
        self.assertEqual(fallback_report["hiring_verdict"]["decision"], "Borderline - Needs Improvement")
        self.assertIn("182 WPM", fallback_report["communication_analysis"]["talking_style"])
        self.assertGreaterEqual(len(fallback_report["communication_analysis"]["style_improvements"]), 2)

        # Written-only run (0 spoken turns, 0 frames) must not fabricate delivery telemetry
        written_only = build_fallback_hiring_and_communication(
            job_role="SDE",
            summary_metrics={"total_turns": 1, "average_scores": {"overall": 8.4, "technical_correctness": 8.5}},
            speech_summary={"spoken_turns": 0},
            vision_summary={"frames_analyzed": 0},
        )
        self.assertEqual(written_only["hiring_verdict"]["decision"], "Strong Hire")
        self.assertIn("not captured", written_only["communication_analysis"]["talking_style"])

    async def test_runner_recovers_atomically_when_reply_generation_fails(self) -> None:
        mock_llm = AsyncMock(spec=OllamaInterviewClient)
        mock_llm.generate_opening_question.return_value = {
            "greeting": "Welcome.",
            "question": "Explain REST APIs.",
            "topic": "Backend",
        }
        mock_llm.evaluate_answer.return_value = TurnEvaluation(7, 7, 8, 7, 7, needs_follow_up=False)
        mock_llm.generate_interviewer_reply.side_effect = OllamaServiceError("Ollama timed out")

        runner = ConversationalInterviewRunner(
            session_id="err-recover",
            job_role="Backend Developer",
            max_core_questions=2,
            llm_client=mock_llm,
        )
        await runner.start()
        runner.mark_ai_finished_speaking()

        with self.assertRaises(OllamaServiceError):
            await runner.submit_answer("REST uses HTTP verbs cleanly.")

        # Must unlock cleanly to WAITING_FOR_USER without keeping an uncommitted turn
        self.assertEqual(runner.state_machine.state, InterviewState.WAITING_FOR_USER)
        self.assertEqual(len(runner.state_machine.turns), 0)
        self.assertEqual(runner.state_machine.core_questions_asked, 1)


if __name__ == "__main__":
    unittest.main()
