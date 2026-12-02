import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

import app
import storage


def run_middleware(paths_and_bodies, ip="1.2.3.4", headers=()):
    """Send requests through ChatLimitsMiddleware; return the response status codes."""

    async def run():
        async def endpoint(scope, receive, send):
            await receive()
            await app.Response(status_code=200)(scope, receive, send)

        middleware = app.ChatLimitsMiddleware(endpoint)
        statuses = []
        for path, chunks in paths_and_bodies:
            events = [
                {"type": "http.request", "body": chunk, "more_body": i < len(chunks) - 1}
                for i, chunk in enumerate(chunks)
            ]
            sent = []

            async def receive():
                return events.pop(0)

            async def send(event):
                sent.append(event)

            scope = {
                "type": "http",
                "method": "POST",
                "path": path,
                "client": (ip, 123),
                "headers": [(k.lower().encode(), v.encode()) for k, v in headers],
            }
            await middleware(scope, receive, send)
            statuses.append((sent[0]["status"], dict(sent[0]["headers"])))
        return statuses

    return asyncio.run(run())


def sample_result():
    return app.ChatResponse(
        answer="private answer", primary_model="a", fallback_model="b",
        used_model="a", primary_success=True, fallback_triggered=False,
        fallback_success=False, error_type="timeout", error_message="upstream timed out",
        primary_latency_ms=1, fallback_latency_ms=None, total_latency_ms=1,
        token_usage={}, needs_human=False, reason=None,
    )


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

    @patch.object(app, "CHAT_RATE_LIMIT_PER_MINUTE", 15)
    def test_shared_rate_and_streamed_body_limit(self):
        paths = sorted(app.CHAT_PATHS)
        results = run_middleware([(paths[i % 3], [b"{}"]) for i in range(16)])
        self.assertEqual([status for status, _ in results[:15]], [200] * 15)
        status, headers = results[15]
        self.assertEqual(status, 429)
        self.assertIn(b"retry-after", headers)
        results = run_middleware([("/chat", [b"a" * 20000, b"b" * 13000])], ip="2.3.4.5")
        self.assertEqual(results[0][0], 413)

    @patch.object(app, "CHAT_RATE_LIMIT_PER_MINUTE", 2)
    @patch.object(app, "TRUST_PROXY_HEADERS", True)
    @patch.object(app, "TRUSTED_PROXY_HOPS", 1)
    def test_proxy_ip_uses_rightmost_forwarded_hop(self):
        # Behind a proxy every request arrives from the proxy's IP; the visitor
        # is the hop the proxy appended (rightmost). A spoofed leftmost entry
        # must not give the visitor a fresh bucket.
        results = run_middleware(
            [("/wp-chat", [b"{}"])] * 3, ip="10.0.0.1",
            headers=[("X-Forwarded-For", "spoof, 9.9.9.9")],
        )
        self.assertEqual([s for s, _ in results], [200, 200, 429])

        scope = {"client": ("10.0.0.1", 1), "headers": [(b"x-forwarded-for", b"1.1.1.1, 8.8.8.8")]}
        self.assertEqual(app.get_client_ip(scope), "8.8.8.8")
        with patch.object(app, "TRUSTED_PROXY_HOPS", 2):
            self.assertEqual(app.get_client_ip(scope), "1.1.1.1")
        with patch.object(app, "TRUST_PROXY_HEADERS", False):
            self.assertEqual(app.get_client_ip(scope), "10.0.0.1")

    @patch.object(app, "CHAT_RATE_LIMIT_PER_MINUTE", 1)
    @patch.object(app, "ADMIN_TOKEN", "secret-admin")
    def test_admin_token_bypasses_rate_limit_but_not_body_limit(self):
        results = run_middleware([("/wp-chat", [b"{}"])] * 3, headers=[("X-Admin-Token", "secret-admin")])
        self.assertEqual([s for s, _ in results], [200, 200, 200])
        results = run_middleware([("/wp-chat", [b"{}"])] * 2, headers=[("X-Admin-Token", "wrong")])
        self.assertEqual([s for s, _ in results], [200, 429])
        results = run_middleware([("/wp-chat", [b"a" * 40000])], headers=[("X-Admin-Token", "secret-admin")])
        self.assertEqual(results[0][0], 413)

    @patch.object(app, "CHAT_RATE_LIMIT_PER_MINUTE", 1)
    @patch.object(app, "CHAT_TOKEN_RATE_LIMIT_PER_MINUTE", 3)
    @patch.object(app, "CHAT_API_TOKEN", "wp-proxy-token")
    def test_trusted_chat_token_gets_its_own_higher_limit(self):
        # Forerunner's server-side proxy sends every visitor from one IP.
        results = run_middleware([("/wp-chat", [b"{}"])] * 4, ip="203.0.113.5",
                                 headers=[("X-Chat-Token", "wp-proxy-token")])
        self.assertEqual([s for s, _ in results], [200, 200, 200, 429])
        results = run_middleware([("/wp-chat", [b"{}"])] * 2, ip="203.0.113.5",
                                 headers=[("X-Chat-Token", "guess")])
        self.assertEqual([s for s, _ in results], [200, 429])

    @patch.object(app, "CHAT_RATE_LIMIT_PER_MINUTE", 0)
    def test_rate_limit_can_be_disabled(self):
        results = run_middleware([("/wp-chat", [b"{}"])] * 30)
        self.assertTrue(all(status == 200 for status, _ in results))

    def test_openai_client_does_not_retry(self):
        self.assertEqual(app.client.max_retries, 0)


class OutputLimitTests(unittest.TestCase):
    def call_with(self, output_text, status="completed"):
        response = SimpleNamespace(output_text=output_text, status=status, usage=None)
        with patch.object(app.client, "with_options") as with_options:
            with_options.return_value.responses.create.return_value = response
            result = app.call_openai_model("model-x", "question", 12, 600)
            kwargs = with_options.return_value.responses.create.call_args.kwargs
        self.assertEqual(kwargs["max_output_tokens"], 600)
        return result["answer"]

    def test_complete_answer_is_unchanged(self):
        self.assertEqual(self.call_with("Full answer. Next step."), "Full answer. Next step.")

    def test_capped_answer_is_trimmed_to_last_sentence(self):
        self.assertEqual(
            self.call_with("First point. Second point! Half a sen", status="incomplete"),
            "First point. Second point!",
        )

    def test_empty_answer_is_a_model_failure(self):
        with self.assertRaises(app.EmptyModelResponse):
            self.call_with("", status="incomplete")

    def test_empty_primary_answer_triggers_fallback(self):
        def fake_call(model_id, user_message, timeout_seconds, max_output_tokens):
            if max_output_tokens == app.PRIMARY_MAX_OUTPUT_TOKENS:
                raise app.EmptyModelResponse("empty")
            return {"answer": "Fallback answer.", "usage": None, "latency_ms": 5}

        with patch.object(app, "call_openai_model", side_effect=fake_call), \
             patch.object(app, "persist_chat_log"):
            result = app.process_chat_message("What is AOS Online?", "wp-chat")
        self.assertEqual(result.answer, "Fallback answer.")
        self.assertTrue(result.fallback_success)
        self.assertEqual(result.error_type, "EmptyModelResponse")

    def test_logging_default_and_opt_in(self):
        result = sample_result()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            with patch.object(storage, "DATABASE_FILE", path / "logs.db"), \
                 patch.object(app, "CHAT_LOG_FILE", str(path / "logs.jsonl")):
                storage.initialize_database()
                with patch.object(app, "LOG_MESSAGE_CONTENT", False):
                    app.persist_chat_log(result, "private question", "success", "chat")
                logged = json.loads((path / "logs.jsonl").read_text())
                self.assertNotIn("private", json.dumps(logged))
                # Operational error details are not visitor content and are kept.
                self.assertEqual(logged["error_message"], "upstream timed out")
                self.assertEqual(storage.get_error_logs(1)[0]["user_question"], "")
                with patch.object(app, "LOG_MESSAGE_CONTENT", True):
                    app.persist_chat_log(result, "private question", "success", "chat")
                logged = json.loads((path / "logs.jsonl").read_text().splitlines()[-1])
                self.assertEqual(logged["answer"], "private answer")
                self.assertEqual(storage.get_error_logs(1)[0]["user_question"], "private question")

    def test_logging_failure_does_not_fail_the_request(self):
        with patch.object(app, "write_chat_log", side_effect=OSError("disk full")), \
             patch.object(app, "write_sqlite_log", side_effect=Exception("db locked")) as sqlite_writer, \
             self.assertLogs(app.logger, level="ERROR") as logs:
            app.persist_chat_log(sample_result(), "q", "success", "chat")
        sqlite_writer.assert_called_once()  # still attempted after the JSONL failure
        self.assertEqual(len(logs.records), 2)


class ChatRouteAccessTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app.app)

    @patch.object(app, "ADMIN_TOKEN", "secret-admin")
    @patch.object(app, "CHAT_RATE_LIMIT_PER_MINUTE", 0)
    @patch.object(app, "CHAT_API_TOKEN", "")
    def test_full_chat_route_requires_admin_token(self):
        response = self.client.post("/chat", json={"message": ""})
        self.assertEqual(response.status_code, 401)
        with patch.object(app, "persist_chat_log"):
            response = self.client.post(
                "/chat", json={"message": ""}, headers={"X-Admin-Token": "secret-admin"}
            )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("/chat", self.client.get("/openapi.json").json()["paths"])

    @patch.object(app, "ADMIN_TOKEN", "secret-admin")
    @patch.object(app, "CHAT_RATE_LIMIT_PER_MINUTE", 0)
    @patch.object(app, "CHAT_API_TOKEN", "")
    def test_wordpress_route_does_not_need_admin_token(self):
        with patch.object(app, "persist_chat_log"):
            response = self.client.post("/wp-chat", json={"message": ""})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("error_message", response.json())

    def test_cors_does_not_allow_credentials(self):
        response = self.client.options(
            "/wp-chat",
            headers={"Origin": app.CHAT_ALLOWED_ORIGINS[0], "Access-Control-Request-Method": "POST"},
        )
        self.assertNotIn("access-control-allow-credentials", response.headers)


if __name__ == "__main__":
    unittest.main()
