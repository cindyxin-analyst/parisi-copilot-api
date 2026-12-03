import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
import storage
from tests.database import temporary_database


WP_ROUTES = (("/wp-chat", "message"), ("/wp-chat-compatible", "query"))


class OutageSignalTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(temporary_database())
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.brief = Path(directory) / "brief.txt"
        self.brief.write_text("Approved course information.", encoding="utf-8")
        self.enterContext(patch.object(app, "KNOWLEDGE_FILE", str(self.brief)))
        self.enterContext(patch.object(app, "CHAT_API_TOKEN", "test-token"))
        self.log = self.enterContext(patch.object(app, "persist_chat_log"))
        self.settings = dict(storage.DEFAULT_SETTINGS)
        self.enterContext(patch.object(app, "load_settings", return_value=self.settings))
        self.model = self.enterContext(patch.object(app, "call_openai_model"))

    def test_startup_requires_a_readable_nonblank_brief(self):
        self.brief.unlink()
        for contents in (None, b"", b" \t\n", b"\xff"):
            with self.subTest(contents=contents):
                if contents is not None:
                    self.brief.write_bytes(contents)
                with self.assertRaisesRegex(app.KnowledgeFileError, "KNOWLEDGE_FILE"):
                    with TestClient(app.app, headers={"X-Chat-Token": "test-token"}):
                        pass

    def test_lost_brief_changes_health_and_chat_until_restored(self):
        with TestClient(app.app, headers={"X-Chat-Token": "test-token"}) as client:
            self.assertEqual(client.get("/health").json()["status"], "ok")
            self.brief.unlink()
            for contents in (None, "  "):
                with self.subTest(contents=contents):
                    if contents is not None:
                        self.brief.write_text(contents)
                    self.assertEqual(client.get("/health").status_code, 503)
                    for route, field in WP_ROUTES:
                        response = client.post(route, json={field: "What is AOS Online?"})
                        self.assertEqual(response.status_code, 503)
                        self.assertNotIn(str(self.brief), response.text)
                        self.assertEqual(self.log.call_args.args[0].error_type, "KnowledgeFileError")
            self.model.assert_not_called()
            self.brief.write_text("Restored brief.")
            self.assertEqual(client.get("/health").status_code, 200)
            self.model.return_value = {"answer": "Available again.", "usage": None, "latency_ms": 1}
            self.assertEqual(client.post("/wp-chat", json={"message": "What is AOS Online?"}).status_code, 200)
            self.assertIn("Restored brief.", self.model.call_args.args[1])

    def test_model_outages_return_public_contact_message_and_log_failure(self):
        self.model.side_effect = app.EmptyModelResponse("private provider details")
        with TestClient(app.app, headers={"X-Chat-Token": "test-token"}) as client:
            for route, field in WP_ROUTES:
                for enabled in (True, False):
                    with self.subTest(route=route, fallback_enabled=enabled):
                        self.settings["fallback_enabled"] = enabled
                        self.model.reset_mock()
                        response = client.post(route, json={field: "What is AOS Online?"})
                        self.assertEqual(response.status_code, 503)
                        self.assertEqual(self.model.call_count, 2 if enabled else 1)
                        body = response.json()
                        self.assertIn("https://anatomyofspeed.com", body["answer"])
                        self.assertFalse(body["fallback_used"])
                        if route == "/wp-chat-compatible":
                            for alias in ("message", "text", "response"):
                                self.assertEqual(body[alias], body["answer"])
                        self.assertNotIn("private provider details", response.text)
                        self.assertEqual(self.log.call_args.args[2], "failed")
                        self.assertIn("private provider details", self.log.call_args.args[0].error_message)

    def test_recovered_and_scripted_answers_return_200(self):
        with TestClient(app.app, headers={"X-Chat-Token": "test-token"}) as client:
            for route, field in WP_ROUTES:
                with self.subTest(route=route):
                    self.model.side_effect = [
                        app.EmptyModelResponse("empty"),
                        {"answer": "Fallback reply.", "usage": None, "latency_ms": 1},
                    ]
                    response = client.post(route, json={field: "What is AOS Online?"})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json()["answer"], "Fallback reply.")
                    self.assertTrue(response.json()["fallback_used"])
                    self.model.reset_mock()
                    response = client.post(route, json={field: "What is the refund policy?"})
                    self.assertEqual(response.status_code, 200)
                    self.assertIsNone(response.json()["model_used"])
                    self.model.assert_not_called()
