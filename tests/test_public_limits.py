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


def run_middleware(paths_and_bodies):
    """Send requests through ChatBodyLimitMiddleware; return the response status codes."""

    async def run():
        async def endpoint(scope, receive, send):
            await receive()
            await app.Response(status_code=200)(scope, receive, send)

        middleware = app.ChatBodyLimitMiddleware(endpoint)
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
            }
            await middleware(scope, receive, send)
            statuses.append(sent[0]["status"])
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

    def test_streamed_body_limit(self):
        for path in app.CHAT_PATHS:
            with self.subTest(path=path):
                results = run_middleware([
                    (path, [b"a" * 16384, b"b" * 16384]),
                    (path, [b"a" * 16384, b"b" * 16385]),
                ])
                self.assertEqual(results, [200, 413])

    def test_openai_client_does_not_retry(self):
        self.assertEqual(app.client.max_retries, 1)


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

    def test_admin_api_authentication(self):
        settings = {
            "primary_model": "test",
            "fallback_model": "gpt-5.4-nano",
            "fallback_model_callable_id": "gpt-5.4-nano",
            "timeout_seconds": 20,
            "fallback_enabled": True,
        }
        routes = [
            ("GET", "/admin/settings", None),
            ("POST", "/admin/settings", settings),
            ("GET", "/admin/telemetry", None),
            ("GET", "/admin/errors", None),
            ("POST", "/chat", {"message": "test"}),
        ]
        cases = [
            # Configured token, local override, supplied token, status
            ("", False, None, 503),
            ("", False, "arbitrary", 503),
            ("", True, None, 200),
            ("secret", False, None, 401),
            ("secret", False, "wrong", 401),
            ("secret", False, "", 401),
            ("secret", True, None, 401),
            ("secret", False, "secret", 200),
        ]
        for token, override, supplied, status in cases:
            with (
                patch.object(app, "ADMIN_TOKEN", token),
                patch.object(app, "ALLOW_UNAUTHENTICATED_ADMIN", override),
                patch.object(app, "load_settings", return_value=settings),
                patch.object(app, "save_settings") as save,
                patch.object(app, "get_telemetry", return_value={}),
                patch.object(app, "get_error_logs", return_value=[]),
                patch.object(app, "process_chat_message", return_value=sample_result()) as chat,
            ):
                headers = {"X-Admin-Token": supplied} if supplied is not None else {}
                for method, path, body in routes:
                    with self.subTest(path=path, method=method, token=token, override=override, supplied=supplied):
                        response = self.client.request(method, path, json=body, headers=headers)
                        self.assertEqual(response.status_code, status)
                if status != 200:
                    save.assert_not_called()
                    chat.assert_not_called()

    def test_full_chat_route_hidden_from_openapi(self):
        self.assertNotIn("/chat", self.client.get("/openapi.json").json()["paths"])

    def test_wordpress_chat_authentication(self):
        cases = [
            # Configured token, supplied token, expected status
            ("", None, 503),
            ("", "arbitrary", 503),
            ("secret", None, 401),
            ("secret", "wrong", 401),
            ("secret", "secret", 200),
        ]
        for path in ("/wp-chat", "/wp-chat-compatible"):
            for token, supplied, status in cases:
                with (
                    self.subTest(path=path, token=token, supplied=supplied),
                    patch.object(app, "CHAT_API_TOKEN", token),
                    patch.object(app, "process_chat_message", return_value=sample_result()) as process,
                ):
                    headers = {"X-Chat-Token": supplied} if supplied else {}
                    response = self.client.post(path, json={"message": "What is AOS Online?"}, headers=headers)
                    self.assertEqual(response.status_code, status)
                    if status == 200:
                        process.assert_called_once()
                        self.assertNotIn("error_message", response.json())
                    else:
                        process.assert_not_called()

    def test_cors_does_not_allow_credentials(self):
        response = self.client.options(
            "/wp-chat",
            headers={"Origin": app.CHAT_ALLOWED_ORIGINS[0], "Access-Control-Request-Method": "POST"},
        )
        self.assertNotIn("access-control-allow-credentials", response.headers)


if __name__ == "__main__":
    unittest.main()
