import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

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
