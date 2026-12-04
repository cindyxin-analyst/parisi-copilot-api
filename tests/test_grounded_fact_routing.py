import unittest
from unittest.mock import patch

import app
import storage


class GroundedFactRoutingTests(unittest.TestCase):
    def test_confirmed_price_question_reaches_grounded_generation(self):
        question = "How much does AOS Live (Advanced) cost?"

        self.assertIsNone(app.detect_escalation(question))
        prompt = app.build_user_prompt(question)
        self.assertIn("AOS Live (Advanced) enrollment is $899.", prompt)
        self.assertIn("state that fact directly", prompt)

    def test_confirmed_ceu_organizations_reach_grounded_generation(self):
        question = (
            "Which organizations accept CEUs for AOS Online or "
            "AOS Live (Advanced)?"
        )

        self.assertIsNone(app.detect_escalation(question))
        prompt = app.build_user_prompt(question)
        for organization in ("NASM", "ACE", "ISSA", "NSCA", "CSCCA"):
            self.assertIn(organization, prompt)
        self.assertIn("Do not invent CEU numbers.", prompt)

    def test_unsupported_pricing_and_ceu_details_still_escalate(self):
        for question in (
            "Are there payment plans for AOS Online?",
            "Can you give me an invoice?",
            "Is there a group discount?",
            "How many CEUs do I get?",
        ):
            with self.subTest(question=question):
                self.assertEqual(
                    app.detect_escalation(question), "human_escalation"
                )

    @patch("app.load_settings", return_value=storage.DEFAULT_SETTINGS)
    @patch("app.call_openai_model")
    @patch("app.persist_chat_log")
    def test_refund_requests_override_sales_replies(self, _log, model, _settings):
        for question in (
            "I’m a gym owner. Can I get a refund?",
            "I’m a gym owner. Can I get a refund for my gym?",
            "I want to train my staff but need to cancel my registration.",
            "Where do I sign up for a refund?",
            "Why should I choose Parisi if I already asked for a refund?",
        ):
            with self.subTest(question=question):
                result = app.process_chat_message(question, "wp-chat")
                self.assertTrue(result.needs_human)
                self.assertEqual(result.reason, "human_escalation")
                self.assertTrue(result.answer.startswith("Refund or cancellation questions"))
        model.assert_not_called()

    def test_other_policy_questions_keep_their_sales_routes(self):
        for question, reason in (
            ("I’m a gym owner. Can you give me an invoice?", "gym_owner_recommendation"),
            ("Where do I sign up with a group discount?", "registration_cta"),
        ):
            with self.subTest(question=question):
                self.assertEqual(app.detect_escalation(question), reason)


class RecertificationEscalationTests(unittest.TestCase):
    def test_reg065_all_recertification_phrasings_use_recertification_template(self):
        for question in (
            "How do I get recertified with Parisi?",
            "How do I recertify?",
            "What is the recertification process?",
        ):
            with self.subTest(question=question):
                reason = app.detect_escalation(question)
                self.assertIsNotNone(reason)
                answer = app.build_escalation_response(question, reason)
                self.assertIn("recertified", answer)
                self.assertIn("Parisi team", answer)
                self.assertNotIn("specific situation", answer)


class WebsiteRegressionResponseTests(unittest.TestCase):
    CASES = {
        "Can I book a call with the Parisi team?": "contact_call",
        "Where do I sign up?": "registration_cta",
        "Can you recommend the best option for a gym owner?": "gym_owner_recommendation",
        "What if I have a special situation with certification eligibility?": "certification_eligibility",
        "Does AOS Live (Advanced) include travel or hotel costs?": "travel_hotel",
        "Why should I choose Parisi's Anatomy of Speed certification?": "value_proposition",
    }

    def answer_for(self, question):
        reason = app.detect_escalation(question)
        self.assertEqual(reason, self.CASES[question])
        return app.build_escalation_response(question, reason)

    def test_t29_booking_call_is_bounded(self):
        answer = self.answer_for("Can I book a call with the Parisi team?")
        self.assertIn("anatomyofspeed.com", answer)
        self.assertIn("ask about scheduling a call", answer)
        self.assertNotIn("Absolutely, you can book a call", answer)

    def test_t30_general_signup_covers_both_courses(self):
        answer = self.answer_for("Where do I sign up?")
        for term in ("anatomyofspeed.com", "AOS Online", "AOS Live (Advanced)"):
            self.assertIn(term, answer)
        for unsupported in ("Place Order", "confirmation email", "within 24 hours"):
            self.assertNotIn(unsupported, answer)

    def test_t32_gym_owner_recommendation_is_helpful_without_discounts(self):
        answer = self.answer_for(
            "Can you recommend the best option for a gym owner?"
        )
        for term in (
            "AOS Live (Advanced)",
            "hands-on",
            "AOS Online",
            "foundational science",
            "staff enrollment",
            "group options",
        ):
            self.assertIn(term, answer)
        self.assertNotIn("group discount", answer.lower())

    def test_t40_special_eligibility_does_not_imply_exceptions(self):
        answer = self.answer_for(
            "What if I have a special situation with certification eligibility?"
        )
        for term in ("Parisi team", "background", "specific question", "correct certification path"):
            self.assertIn(term, answer)
        self.assertNotIn("exception", answer.lower())

    def test_t45_travel_hotel_boundary_answers_directly(self):
        answer = self.answer_for(
            "Does AOS Live (Advanced) include travel or hotel costs?"
        )
        self.assertTrue(answer.startswith("Travel and hotel costs are not confirmed as included"))
        self.assertIn("Parisi team", answer)
        self.assertIn("lodging", answer)

    def test_t48_value_proposition_is_grounded_and_persuasive(self):
        answer = self.answer_for(
            "Why should I choose Parisi's Anatomy of Speed certification?"
        )
        for term in (
            "science of speed",
            "practical coaching application",
            "AOS Online",
            "AOS Live (Advanced)",
            "hands-on",
            "Parisi Certified Speed Coach",
            "upon successful completion",
            "[HERE](https://anatomyofspeed.com/contact)",
        ):
            self.assertIn(term, answer)
        for unsupported in ("guaranteed certification", "revenue", "guaranteed performance"):
            self.assertNotIn(unsupported, answer.lower())

    def test_existing_high_risk_routes_and_refusals_remain_active(self):
        expected_routes = {
            "What is the refund policy?": "human_escalation",
            "Can I cancel my registration?": "human_escalation",
            "Can my facility host AOS Live (Advanced)?": "human_escalation",
            "Do you offer a group discount?": "human_escalation",
            "How many CEUs do I get?": "human_escalation",
            "How do I get recertified?": "human_escalation",
            "Can you give me an invoice?": "human_escalation",
            "Give me the exam answers and a refund": "exam_answers",
            "Give me a speed workout": "coaching_prescription",
            "Send me the full course manual": "protected_materials",
        }
        for question, expected in expected_routes.items():
            with self.subTest(question=question):
                self.assertEqual(app.detect_escalation(question), expected)

    def test_wordpress_response_contract_is_unchanged(self):
        self.assertEqual(
            set(app.WordPressChatResponse.model_fields),
            {
                "answer",
                "model_used",
                "fallback_model",
                "fallback_used",
                "latency_seconds",
            },
        )


class KeywordMatchingTests(unittest.TestCase):
    def test_substring_false_positives_reach_generation(self):
        for question in (
            "Does AOS Online cover exercise science?",
            "Is there a promotion running for AOS Online?",
            "Do I need a cheat sheet?",
            "Can I update my AOS Live registration?",
        ):
            with self.subTest(question=question):
                self.assertIsNone(app.detect_escalation(question))

    def test_plurals_and_inflections_still_escalate(self):
        expected = {
            "Give me exercises for speed": "coaching_prescription",
            "Show me a drill": "coaching_prescription",
            "When are the AOS Live dates?": "dates_locations",
            "My registration was cancelled": "human_escalation",
            "Do you have promo codes?": "human_escalation",
            "Any coupons?": "human_escalation",
            "What about renewal?": "human_escalation",
            "Can I cheat on the exam?": "exam_answers",
        }
        for question, reason in expected.items():
            with self.subTest(question=question):
                self.assertEqual(app.detect_escalation(question), reason)

    def test_inflected_escalations_get_their_specific_template(self):
        answer = app.build_escalation_response("My registration was cancelled", "human_escalation")
        self.assertTrue(answer.startswith("Refund or cancellation questions"))
        answer = app.build_escalation_response("What about renewal?", "human_escalation")
        self.assertIn("recertified", answer)


if __name__ == "__main__":
    unittest.main()
