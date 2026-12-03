import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient

import app
import storage
from tests.database import temporary_database


class PersistenceTests(unittest.TestCase):
    def test_dashboard_and_chat_survive_restart(self):
        headers = {"X-Admin-Token": "admin", "X-Chat-Token": "chat"}
        conversation = "conv_1796240000000_abcd12345"
        with temporary_database(), patch.dict(os.environ, PRIMARY_MODEL="seed-model"), \
             patch.object(app, "ADMIN_TOKEN", "admin"), patch.object(app, "CHAT_API_TOKEN", "chat"), \
             patch.object(app, "LOG_MESSAGE_CONTENT", True):
            with TestClient(app.app, headers=headers) as client:
                settings = client.get("/admin/settings").json()
                self.assertEqual(settings["primary_model"], "seed-model")
                settings["timeout_seconds"] = 45
                self.assertEqual(client.post("/admin/settings", json=settings).json(), settings)
                question = "Can I get a refund?"
                response = client.post("/wp-chat", json={"message": question, "conversationId": conversation})
                self.assertEqual(response.status_code, 200)
            with TestClient(app.app, headers=headers) as client:
                self.assertEqual(client.get("/admin/settings").json(), settings)
                self.assertEqual(client.get("/admin/telemetry").json()["today_requests"], 1)
                row, = client.get("/admin/errors").json()["errors"]
                self.assertEqual(row["answer"], response.json()["answer"])
                self.assertEqual(row["user_question"], question)
                self.assertEqual(row["conversation_id"], conversation)
                start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                with storage.connection() as conn:
                    conn.execute("UPDATE chat_requests SET timestamp = %s", (start - timedelta(seconds=1),))
                stats = client.get("/admin/telemetry").json()
                self.assertEqual(stats["month_requests"], 0)
                self.assertEqual(stats["total_requests"], 1)

    def test_settings_fill_in_new_defaults_and_drop_unknown_keys(self):
        with temporary_database(), storage.database_session():
            with storage.connection() as conn:
                conn.execute("""UPDATE settings SET values_json = '{"primary_model": "saved"}'""")
            settings = storage.load_settings()
            self.assertEqual(settings, {**storage.DEFAULT_SETTINGS, "primary_model": "saved"})
            storage.save_settings({**settings, "unknown": 1})
            with storage.connection() as conn:
                saved = conn.execute("SELECT values_json FROM settings").fetchone()["values_json"]
            self.assertEqual(saved, settings)

    def test_dropped_connection_is_replaced(self):
        with temporary_database(), storage.database_session():
            storage.load_settings()
            with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
                conn.execute("""
                    SELECT pg_terminate_backend(pid) FROM pg_stat_activity
                    WHERE datname = current_database() AND pid <> pg_backend_pid()
                """)
            # A dropped pooled connection is replaced, not used (no fallback warning).
            with self.assertNoLogs(storage.logger, level="WARNING"):
                storage.load_settings()

    def test_chat_keeps_working_when_the_database_is_down(self):
        headers = {"X-Admin-Token": "admin", "X-Chat-Token": "chat"}
        down = psycopg.OperationalError("connection refused")
        with temporary_database(), patch.dict(os.environ, PRIMARY_MODEL="seed-model"), \
             patch.object(app, "ADMIN_TOKEN", "admin"), patch.object(app, "CHAT_API_TOKEN", "chat"), \
             patch.object(app, "call_openai_model",
                          return_value={"answer": "An answer.", "usage": None, "latency_ms": 1}) as call, \
             TestClient(app.app, headers=headers) as client:
            saved = {**storage.DEFAULT_SETTINGS, "primary_model": "dashboard-model"}
            storage.save_settings(saved)
            with patch.object(storage, "connection", side_effect=down), self.assertLogs(app.logger):
                response = client.post("/wp-chat", json={"message": "What is AOS Online?"})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["answer"], "An answer.")
                self.assertEqual(call.call_args.args[0], "dashboard-model")
                self.assertEqual(client.get("/admin/settings").status_code, 503)
                health = client.get("/health")
                self.assertEqual(health.status_code, 200)
                self.assertEqual(health.json()["database"], "unavailable")
                self.assertEqual(client.get("/admin/telemetry").status_code, 503)
            self.assertEqual(client.get("/health").json()["database"], "ok")

    def test_error_message_is_kept_when_content_is_not_logged(self):
        result = app.ChatResponse(
            answer="private answer", primary_model="a", fallback_model="b", used_model="b",
            primary_success=False, fallback_triggered=True, fallback_success=True,
            error_type="timeout", error_message="upstream timed out", primary_latency_ms=1,
            fallback_latency_ms=1, total_latency_ms=2, token_usage={}, needs_human=False, reason=None,
        )
        with temporary_database(), storage.database_session(), \
             patch.object(app, "LOG_MESSAGE_CONTENT", False):
            app.persist_chat_log(result, "private question", "success", "wp-chat",
                                 app.history_log_fields([app.HistoryMessage(role="user", content="Hi")]))
            with storage.connection() as conn:
                row = conn.execute("SELECT * FROM chat_requests").fetchone()
        self.assertEqual(row["error_message"], "upstream timed out")
        self.assertEqual(row["error_type"], "timeout")
        self.assertIsNone(row["user_question"])
        self.assertIsNone(row["answer"])
        self.assertIsNone(row["history_sha256"])
        self.assertNotIn("private", str(dict(row)))
