import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

import app
import storage


class PublicLimitsTests(unittest.TestCase):
    def test_message_limits_on_all_fields(self):
        app.ChatRequest(message="x" * 1500)
        with self.assertRaises(ValidationError):
            app.ChatRequest(message="x" * 1501)
        for field in ("message", "query", "text", "prompt"):
            with self.subTest(field=field):
                app.CompatibleChatRequest(**{field: "x" * 1500})
                with self.assertRaises(ValidationError):
                    app.CompatibleChatRequest(**{field: "x" * 1501})

    def test_shared_rate_and_streamed_body_limit(self):
        async def run():
            async def endpoint(scope, receive, send):
                await receive()
                await app.Response(status_code=200)(scope, receive, send)

            middleware = app.ChatLimitsMiddleware(endpoint)

            async def request(path, chunks, ip="1.2.3.4"):
                events = [{"type": "http.request", "body": chunk,
                           "more_body": i < len(chunks) - 1}
                          for i, chunk in enumerate(chunks)]
                sent = []
                async def receive():
                    return events.pop(0)
                async def send(event):
                    sent.append(event)
                await middleware({"type": "http", "method": "POST", "path": path,
                                  "client": (ip, 123)}, receive, send)
                return sent[0]

            for i in range(15):
                result = await request(list(sorted(app.CHAT_PATHS))[i % 3], [b"{}"])
                self.assertEqual(result["status"], 200)
            result = await request("/chat", [b"{}"])
            self.assertEqual(result["status"], 429)
            self.assertIn(b"retry-after", dict(result["headers"]))
            result = await request("/chat", [b"a" * 20000, b"b" * 13000], "2.3.4.5")
            self.assertEqual(result["status"], 413)

        asyncio.run(run())

    def test_logging_default_and_opt_in(self):
        result = app.ChatResponse(answer="private answer", primary_model="a", fallback_model="b",
            used_model="a", primary_success=True, fallback_triggered=False,
            fallback_success=False, error_type=None, error_message="private error",
            primary_latency_ms=1, fallback_latency_ms=None, total_latency_ms=1,
            token_usage={}, needs_human=False, reason=None)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            with patch.object(storage, "DATABASE_FILE", path / "logs.db"), \
                 patch.object(app, "CHAT_LOG_FILE", str(path / "logs.jsonl")):
                storage.initialize_database()
                with patch.object(app, "LOG_MESSAGE_CONTENT", False):
                    app.persist_chat_log(result, "private question", "success", "chat")
                logged = json.loads((path / "logs.jsonl").read_text())
                self.assertNotIn("private", json.dumps(logged))
                self.assertEqual(storage.get_error_logs(1)[0]["user_question"], "")
                with patch.object(app, "LOG_MESSAGE_CONTENT", True):
                    app.persist_chat_log(result, "private question", "success", "chat")
                logged = json.loads((path / "logs.jsonl").read_text().splitlines()[-1])
                self.assertEqual(logged["answer"], "private answer")
                self.assertEqual(storage.get_error_logs(1)[0]["user_question"], "private question")


if __name__ == "__main__":
    unittest.main()
