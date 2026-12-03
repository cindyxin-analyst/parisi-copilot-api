import logging
import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool


DEFAULT_SETTINGS = {
    "primary_model": "gpt-4o-mini",
    "fallback_model": "gpt-5.4-nano",
    "fallback_model_callable_id": "gpt-5.4-nano",
    "timeout_seconds": 20,
    "fallback_enabled": True,
}

# Seconds a request waits for a database connection before giving up.
DATABASE_TIMEOUT_SECONDS = 5

logger = logging.getLogger("uvicorn.error")
_pool: ConnectionPool | None = None
# Last settings read from the database, used if a later read fails.
_last_settings: dict | None = None


def initial_settings() -> dict:
    settings = DEFAULT_SETTINGS.copy()
    for key in ("primary_model", "fallback_model", "fallback_model_callable_id"):
        value = os.getenv(key.upper(), "").strip()
        if value:
            settings[key] = value
    if value := os.getenv("MODEL_TIMEOUT_SECONDS"):
        settings["timeout_seconds"] = float(value)
    if value := os.getenv("FALLBACK_ENABLED"):
        settings["fallback_enabled"] = value.strip().lower() in {"1", "true", "yes", "on"}
    return settings


@contextmanager
def database_session():
    global _pool, _last_settings
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("Set DATABASE_URL to the Parisi PostgreSQL database")
    # check= tests each connection before handing it out, so connections dropped
    # while idle (a database restart, a proxy timeout) are replaced, not used.
    pool = ConnectionPool(url, min_size=1, max_size=4, open=False,
                          check=ConnectionPool.check_connection,
                          timeout=DATABASE_TIMEOUT_SECONDS,
                          kwargs={"row_factory": dict_row, "options": "-c timezone=UTC",
                                  "connect_timeout": DATABASE_TIMEOUT_SECONDS})
    try:
        pool.open(wait=True)
        with pool.connection() as conn:
            # Serialize first startup across concurrent application workers.
            conn.execute("SELECT pg_advisory_xact_lock(1519926810)")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    id smallint PRIMARY KEY CHECK (id = 1),
                    values_json jsonb NOT NULL
                )
            """)
            if not conn.execute("SELECT 1 FROM settings WHERE id = 1").fetchone():
                conn.execute("INSERT INTO settings VALUES (1, %s)", (Jsonb(initial_settings()),))
            conn.execute("""
                CREATE TABLE IF NOT EXISTS chat_requests (
                    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    timestamp timestamptz NOT NULL,
                    conversation_id varchar(128),
                    user_question text,
                    answer text,
                    primary_model text NOT NULL,
                    fallback_model text NOT NULL,
                    used_model text,
                    primary_success boolean NOT NULL,
                    fallback_triggered boolean NOT NULL,
                    fallback_success boolean NOT NULL,
                    error_type text,
                    error_message text,
                    final_status text NOT NULL,
                    primary_latency_ms integer,
                    fallback_latency_ms integer,
                    total_latency_ms integer NOT NULL,
                    input_tokens integer,
                    output_tokens integer,
                    total_tokens integer,
                    token_usage jsonb NOT NULL,
                    needs_human boolean NOT NULL,
                    reason text,
                    route text,
                    history_count integer NOT NULL,
                    history_sha256 text,
                    history_sent integer,
                    history_dropped_reason text
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS chat_requests_timestamp_idx
                ON chat_requests (timestamp DESC, id DESC)
            """)
        _pool = pool
        yield
    finally:
        _pool = None
        _last_settings = None
        pool.close()


def connection():
    if _pool is None:
        raise RuntimeError("Database pool has not started")
    return _pool.connection()


def load_settings() -> dict:
    """Return the saved settings, with defaults for any key the saved row lacks.

    If the database cannot be read, return the last settings read from it (or the
    startup settings) so visitor chat keeps working through a database outage.
    """
    global _last_settings
    try:
        with connection() as conn:
            row = conn.execute("SELECT values_json FROM settings WHERE id = 1").fetchone()
    except psycopg.Error as exc:
        logger.warning("Could not read settings from the database; using the last known settings: %s", exc)
        return dict(_last_settings or initial_settings())
    _last_settings = {**DEFAULT_SETTINGS, **row["values_json"]}
    return dict(_last_settings)


def save_settings(settings: dict) -> dict:
    values = {key: settings[key] for key in DEFAULT_SETTINGS}
    with connection() as conn:
        conn.execute("UPDATE settings SET values_json = %s WHERE id = 1", (Jsonb(values),))
    return values


def database_available() -> bool:
    try:
        with connection() as conn:
            conn.execute("SELECT 1")
    except psycopg.Error:
        return False
    return True


def write_chat_request(record: dict) -> None:
    usage = record["token_usage"]
    with connection() as conn:
        conn.execute("""
            INSERT INTO chat_requests (
                timestamp, conversation_id, user_question, answer, primary_model, fallback_model,
                used_model, primary_success, fallback_triggered, fallback_success, error_type,
                error_message, final_status, primary_latency_ms, fallback_latency_ms, total_latency_ms,
                input_tokens, output_tokens, total_tokens, token_usage, needs_human, reason, route,
                history_count, history_sha256, history_sent, history_dropped_reason
            ) VALUES (
                %(timestamp)s, %(conversation_id)s, %(user_question)s, %(answer)s, %(primary_model)s,
                %(fallback_model)s, %(used_model)s, %(primary_success)s, %(fallback_triggered)s,
                %(fallback_success)s, %(error_type)s, %(error_message)s, %(final_status)s,
                %(primary_latency_ms)s, %(fallback_latency_ms)s, %(total_latency_ms)s,
                %(input_tokens)s, %(output_tokens)s, %(total_tokens)s, %(token_usage)s, %(needs_human)s,
                %(reason)s, %(route)s, %(history_count)s, %(history_sha256)s, %(history_sent)s,
                %(history_dropped_reason)s
            )
        """, {
            "conversation_id": None, "answer": None, "history_sent": None, "history_dropped_reason": None,
            **record,
            **{key: (usage.get("final") or {}).get(key)
               for key in ("input_tokens", "output_tokens", "total_tokens")},
            "token_usage": Jsonb(usage),
        })


def get_telemetry() -> dict:
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    month = today.replace(day=1)
    next_month = (month + timedelta(days=32)).replace(day=1)
    result = {}
    with connection() as conn:
        totals = conn.execute("""
            SELECT count(*) AS total_requests,
                   count(*) FILTER (WHERE fallback_triggered) AS fallback_used_count
            FROM chat_requests
        """).fetchone()
        result.update(totals)
        for period, start, end in (("today", today, today + timedelta(days=1)),
                                   ("month", month, next_month)):
            row = conn.execute("""
                SELECT count(*) AS requests, coalesce(sum(input_tokens), 0) AS input_tokens,
                       coalesce(sum(output_tokens), 0) AS output_tokens,
                       coalesce(sum(total_tokens), 0) AS total_tokens
                FROM chat_requests WHERE timestamp >= %s AND timestamp < %s
            """, (start, end)).fetchone()
            result.update({f"{period}_{key}": value for key, value in row.items()})
        result["fallback_error_reasons"] = conn.execute("""
            SELECT error_type, count(*) AS count FROM chat_requests
            WHERE fallback_triggered AND error_type IS NOT NULL
            GROUP BY error_type ORDER BY count DESC, error_type
        """).fetchall()
    count = totals["total_requests"]
    result["fallback_rate"] = round(totals["fallback_used_count"] * 100 / count, 2) if count else 0.0
    return result


def get_error_logs(limit: int) -> list[dict]:
    with connection() as conn:
        return conn.execute("""
            SELECT timestamp, conversation_id, user_question, answer, primary_model, fallback_model,
                   used_model, primary_success, fallback_triggered, fallback_success, error_type,
                   final_status, total_latency_ms, total_tokens, needs_human, reason,
                   history_count, history_sha256
            FROM chat_requests ORDER BY timestamp DESC, id DESC LIMIT %s
        """, (limit,)).fetchall()
