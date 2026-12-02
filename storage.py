import json
import os
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict


BASE_DIR = Path(__file__).resolve().parent
SETTINGS_FILE = BASE_DIR / "config" / "settings.json"
DATABASE_FILE = BASE_DIR / "data" / "copilot_logs.db"

DEFAULT_SETTINGS = {
    "primary_model": "gpt-4o-mini",
    "fallback_model": "gpt-5.4-nano",
    "fallback_model_callable_id": "gpt-5.4-nano",
    "timeout_seconds": 20,
    "fallback_enabled": True,
}

_settings_lock = threading.Lock()


def ensure_settings_file() -> None:
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not SETTINGS_FILE.exists():
        initial_settings = dict(DEFAULT_SETTINGS)
        environment_values = {
            "primary_model": os.getenv("PRIMARY_MODEL"),
            "fallback_model": os.getenv("FALLBACK_MODEL"),
            "fallback_model_callable_id": os.getenv("FALLBACK_MODEL_CALLABLE_ID"),
        }
        for key, value in environment_values.items():
            if value is not None and value.strip():
                initial_settings[key] = value.strip()
        if os.getenv("MODEL_TIMEOUT_SECONDS"):
            initial_settings["timeout_seconds"] = float(
                os.environ["MODEL_TIMEOUT_SECONDS"]
            )
        if os.getenv("FALLBACK_ENABLED"):
            initial_settings["fallback_enabled"] = (
                os.environ["FALLBACK_ENABLED"].strip().lower()
                in {"1", "true", "yes", "on"}
            )
        save_settings(initial_settings)


def load_settings() -> Dict[str, Any]:
    ensure_settings_file()
    with _settings_lock:
        with SETTINGS_FILE.open("r", encoding="utf-8") as settings_file:
            data = json.load(settings_file)
    return {**DEFAULT_SETTINGS, **data}


def save_settings(settings: Dict[str, Any]) -> Dict[str, Any]:
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    normalized = {
        "primary_model": settings["primary_model"],
        "fallback_model": settings["fallback_model"],
        "fallback_model_callable_id": settings.get(
            "fallback_model_callable_id", settings["fallback_model"]
        ),
        "timeout_seconds": settings["timeout_seconds"],
        "fallback_enabled": settings["fallback_enabled"],
    }
    temporary_file = SETTINGS_FILE.with_suffix(".json.tmp")
    with _settings_lock:
        temporary_file.write_text(
            json.dumps(normalized, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary_file.replace(SETTINGS_FILE)
    return normalized


def get_connection() -> sqlite3.Connection:
    DATABASE_FILE.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_FILE, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database() -> None:
    with closing(get_connection()) as connection:
        with connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS chat_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    user_question TEXT NOT NULL,
                    primary_model TEXT NOT NULL,
                    fallback_model TEXT NOT NULL,
                    used_model TEXT,
                    primary_success INTEGER NOT NULL DEFAULT 0,
                    fallback_triggered INTEGER NOT NULL DEFAULT 0,
                    fallback_success INTEGER NOT NULL DEFAULT 0,
                    error_type TEXT,
                    error_message TEXT,
                    final_status TEXT NOT NULL,
                    primary_latency_ms INTEGER,
                    fallback_latency_ms INTEGER,
                    total_latency_ms INTEGER NOT NULL,
                    input_tokens INTEGER,
                    output_tokens INTEGER,
                    total_tokens INTEGER,
                    needs_human INTEGER NOT NULL DEFAULT 0,
                    reason TEXT,
                    route TEXT,
                    history_count INTEGER NOT NULL DEFAULT 0,
                    history_sha256 TEXT
                )
                """
            )
            columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(chat_logs)").fetchall()
            }
            if "route" not in columns:
                connection.execute("ALTER TABLE chat_logs ADD COLUMN route TEXT")
            if "history_count" not in columns:
                connection.execute(
                    "ALTER TABLE chat_logs ADD COLUMN history_count INTEGER NOT NULL DEFAULT 0"
                )
            if "history_sha256" not in columns:
                connection.execute("ALTER TABLE chat_logs ADD COLUMN history_sha256 TEXT")
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_chat_logs_timestamp ON chat_logs(timestamp)"
            )


def write_sqlite_log(record: Dict[str, Any]) -> None:
    usage = record.get("token_usage", {}).get("final") or {}
    values = {
        "timestamp": record.get("timestamp") or datetime.now(timezone.utc).isoformat(),
        "user_question": record.get("user_question", ""),
        "primary_model": record["primary_model"],
        "fallback_model": record["fallback_model"],
        "used_model": record.get("used_model"),
        "primary_success": int(record.get("primary_success", False)),
        "fallback_triggered": int(record.get("fallback_triggered", False)),
        "fallback_success": int(record.get("fallback_success", False)),
        "error_type": record.get("error_type"),
        "error_message": record.get("error_message"),
        "final_status": record["final_status"],
        "primary_latency_ms": record.get("primary_latency_ms"),
        "fallback_latency_ms": record.get("fallback_latency_ms"),
        "total_latency_ms": record["total_latency_ms"],
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "total_tokens": usage.get("total_tokens"),
        "needs_human": int(record.get("needs_human", False)),
        "reason": record.get("reason"),
        "route": record.get("route"),
        "history_count": record.get("history_count", 0),
        "history_sha256": record.get("history_sha256"),
    }
    with closing(get_connection()) as connection:
        with connection:
            connection.execute(
                """
                INSERT INTO chat_logs (
                    timestamp, user_question, primary_model, fallback_model, used_model,
                    primary_success, fallback_triggered, fallback_success, error_type,
                    error_message, final_status, primary_latency_ms, fallback_latency_ms,
                    total_latency_ms, input_tokens, output_tokens, total_tokens,
                    needs_human, reason, route, history_count, history_sha256
                ) VALUES (
                    :timestamp, :user_question, :primary_model, :fallback_model, :used_model,
                    :primary_success, :fallback_triggered, :fallback_success, :error_type,
                    :error_message, :final_status, :primary_latency_ms, :fallback_latency_ms,
                    :total_latency_ms, :input_tokens, :output_tokens, :total_tokens,
                    :needs_human, :reason, :route, :history_count, :history_sha256
                )
                """,
                values,
            )


def get_telemetry() -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    today_prefix = now.strftime("%Y-%m-%d")
    month_prefix = now.strftime("%Y-%m")
    with closing(get_connection()) as connection:
        totals = connection.execute(
            """
            SELECT
                COUNT(*) AS total_requests,
                COALESCE(SUM(fallback_triggered), 0) AS fallback_used_count
            FROM chat_logs
            """
        ).fetchone()
        today = connection.execute(
            """
            SELECT
                COUNT(*) AS requests,
                COALESCE(SUM(input_tokens), 0) AS input_tokens,
                COALESCE(SUM(output_tokens), 0) AS output_tokens,
                COALESCE(SUM(total_tokens), 0) AS total_tokens
            FROM chat_logs
            WHERE timestamp LIKE ?
            """,
            (f"{today_prefix}%",),
        ).fetchone()
        month = connection.execute(
            """
            SELECT
                COUNT(*) AS requests,
                COALESCE(SUM(input_tokens), 0) AS input_tokens,
                COALESCE(SUM(output_tokens), 0) AS output_tokens,
                COALESCE(SUM(total_tokens), 0) AS total_tokens
            FROM chat_logs
            WHERE timestamp LIKE ?
            """,
            (f"{month_prefix}%",),
        ).fetchone()
        reasons = connection.execute(
            """
            SELECT error_type, COUNT(*) AS count
            FROM chat_logs
            WHERE fallback_triggered = 1 AND error_type IS NOT NULL
            GROUP BY error_type
            ORDER BY count DESC, error_type
            """
        ).fetchall()

    total_requests = totals["total_requests"]
    fallback_count = totals["fallback_used_count"]
    return {
        "today_input_tokens": today["input_tokens"],
        "today_output_tokens": today["output_tokens"],
        "today_total_tokens": today["total_tokens"],
        "month_input_tokens": month["input_tokens"],
        "month_output_tokens": month["output_tokens"],
        "month_total_tokens": month["total_tokens"],
        "total_requests": total_requests,
        "today_requests": today["requests"],
        "month_requests": month["requests"],
        "fallback_used_count": fallback_count,
        "fallback_rate": round((fallback_count / total_requests * 100), 2)
        if total_requests
        else 0.0,
        "fallback_error_reasons": [
            {"error_type": row["error_type"], "count": row["count"]} for row in reasons
        ],
    }


def get_error_logs(limit: int) -> list[Dict[str, Any]]:
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT
                timestamp, user_question, primary_model, fallback_model, used_model,
                primary_success, fallback_triggered, fallback_success, error_type,
                final_status, total_latency_ms, total_tokens, needs_human, reason,
                history_count, history_sha256
            FROM chat_logs
            ORDER BY timestamp DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]
