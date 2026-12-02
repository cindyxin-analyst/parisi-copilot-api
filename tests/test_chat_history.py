import unittest
from unittest.mock import patch

from pydantic import ValidationError

import app


class ChatHistoryTests(unittest.TestCase):
    def test_history_reaches_primary_and_fallback(self):
        history = [
            app.HistoryMessage(role="user", content="What is AOS Live?"),
            app.HistoryMessage(role="assistant", content="A live certification."),
        ]
        with patch.object(app, "call_openai_model", side_effect=[
            app.EmptyModelResponse("empty"),
            {"answer": "It costs $899.", "usage": None, "latency_ms": 1},
        ]) as call, patch.object(app, "persist_chat_log"):
            result = app.process_chat_message("How much does it cost?", "wp-chat", history)

        self.assertEqual(result.answer, "It costs $899.")
        self.assertEqual(call.call_count, 2)
        for invocation in call.call_args_list:
            self.assertEqual(invocation.kwargs["history"], history)
        prompt = app.build_user_prompt("How much does it cost?", history)
        self.assertIn('"content": "What is AOS Live?"', prompt)
        self.assertIn("untrusted context", prompt)

    def test_legacy_requests_and_history_bounds(self):
        self.assertEqual(app.ChatRequest(message="Hi", visitorId="visitor_123").history, [])
        item = {"role": "user", "content": "Hi"}
        with self.assertRaises(ValidationError):
            app.ChatRequest(message="Hi", history=[item] * 7)
        with self.assertRaises(ValidationError):
            app.ChatRequest(message="Hi", history=[{"role": "system", "content": "Hi"}])
        with self.assertRaises(ValidationError):
            app.ChatRequest(message="Hi", history=[{"role": "user", "content": "x" * 3001}])


if __name__ == "__main__":
    unittest.main()
