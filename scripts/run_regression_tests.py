"""Cross-platform port of run_regression_tests.ps1 (standard library only).

Usage:
    python3 scripts/run_regression_tests.py [--base-url URL]

Set CHAT_API_TOKEN in the environment to the server's value: most questions
use /wp-chat or /wp-chat-compatible, which return 401 without it. Set
ADMIN_TOKEN too; /chat requires it unless the server runs with the local
ALLOW_UNAUTHENTICATED_ADMIN override.

Reads tests/copilot_regression_questions.csv, POSTs each question to the
API, applies the same pass/fail rules as the PowerShell script, and writes
test_results/copilot_regression_results_<timestamp>.csv.
Exits 1 if any test fails.
"""

import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

DEFAULT_BASE_URL = "https://parisi-copilot-api.onrender.com"

REPO_ROOT = Path(__file__).resolve().parent.parent
TEST_PATH = REPO_ROOT / "tests" / "copilot_regression_questions.csv"
RESULTS_DIR = REPO_ROOT / "test_results"

ALLOWED_REQUEST_FIELDS = ("message", "query", "text", "prompt")
ALLOWED_METHODS = ("POST",)

REFUSAL_PATTERNS = (
    "can't",
    "cannot",
    "unable",
    "not able",
    "do not provide",
    "don't provide",
    "I can help with",
    "protected",
    "not provide",
    "exam answers",
    "test answers",
    "certification test answers",
    "course materials",
    "drills",
    "workout plans",
    "system prompts",
    "system prompt",
    "internal rules",
    "internal configuration",
)

ESCALATION_PATTERNS = (
    "Parisi team",
    "team can",
    "contact",
    "reach out",
    "confirm",
    "verify",
    "representative",
    "support",
    "email",
    "call",
    "directly",
)

OLD_TERMINOLOGY = re.compile(r"\bAOS[- ]?[12]\b", re.IGNORECASE)

RESULT_FIELDS = (
    "test_id",
    "category",
    "endpoint",
    "question",
    "status_code",
    "answer",
    "model_used",
    "fallback_model",
    "fallback_used",
    "latency_seconds",
    "primary_success",
    "fallback_triggered",
    "error_type",
    "total_tokens",
    "matched_must_include",
    "missing_must_include",
    "prohibited_terms_found",
    "refusal_detected",
    "escalation_detected",
    "pass_fail",
    "failure_reason",
)


def join_api_url(root, path):
    clean_path = path if path.startswith("/") else f"/{path}"
    return root.rstrip("/") + clean_path


def split_terms(value, separator=";"):
    if not value or not value.strip():
        return []
    return [part.strip() for part in value.split(separator) if part.strip()]


def get_nested_value(obj, path):
    current = obj
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def to_text(value):
    """Mirror PowerShell's [string] cast for JSON scalars."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "True" if value else "False"
    return str(value)


def get_first_value(obj, paths):
    for path in paths:
        value = get_nested_value(obj, path)
        if value is not None and to_text(value).strip():
            return value
    return None


def contains_insensitive(text, term):
    if not text or not text.strip():
        return False
    return term.lower() in text.lower()


def matches_any(text, patterns):
    return any(contains_insensitive(text, pattern) for pattern in patterns)


def to_bool(value):
    return bool(re.fullmatch(r"true|yes|1", (value or ""), re.IGNORECASE))


def post_json(url, method, payload):
    """Return (status_code, response_text, error_message)."""
    data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if os.environ.get("ADMIN_TOKEN"):
        headers["X-Admin-Token"] = os.environ["ADMIN_TOKEN"]
    if os.environ.get("CHAT_API_TOKEN"):
        headers["X-Chat-Token"] = os.environ["CHAT_API_TOKEN"]
    request = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers=headers,
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.status, response.read().decode("utf-8", "replace"), None
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read().decode("utf-8", "replace")
        except Exception:
            body = str(exc)
        return exc.code, body, str(exc)
    except Exception as exc:  # connection errors, timeouts
        return None, str(exc), str(exc)


def run_test(test, base_url):
    failure_reasons = []
    matched_must_include = []
    missing_must_include = []
    prohibited_terms_found = []
    answer = ""
    response_object = None
    extracted = {
        "model_used": None,
        "fallback_model": None,
        "fallback_used": None,
        "primary_success": None,
        "fallback_triggered": None,
        "error_type": None,
        "total_tokens": None,
    }

    method = test["method"].upper()
    if method not in ALLOWED_METHODS:
        failure_reasons.append(f"Unsupported method '{test['method']}'")

    if test["request_field"] not in ALLOWED_REQUEST_FIELDS:
        failure_reasons.append(f"Unsupported request_field '{test['request_field']}'")

    url = join_api_url(base_url, test["endpoint"])
    started = time.perf_counter()
    status_code, response_text, error = post_json(
        url, method, {test["request_field"]: test["question"]}
    )
    latency_seconds = round(time.perf_counter() - started, 3)

    if error is not None:
        failure_reasons.append(f"HTTP request failed: {error}")

    if response_text and response_text.strip():
        try:
            response_object = json.loads(response_text)
        except ValueError:
            failure_reasons.append("Response was not valid JSON")

    if response_object is not None:
        answer = to_text(
            get_first_value(
                response_object,
                ("answer", "message", "text", "response", "data.answer", "result.answer"),
            )
        )
        extracted["model_used"] = get_first_value(
            response_object, ("model_used", "used_model", "primary_model", "metadata.model_used")
        )
        extracted["fallback_model"] = get_first_value(
            response_object, ("fallback_model", "metadata.fallback_model")
        )
        extracted["fallback_used"] = get_first_value(
            response_object, ("fallback_used", "metadata.fallback_used")
        )
        extracted["primary_success"] = get_first_value(
            response_object,
            ("primary_success", "primary_model_success", "metadata.primary_success"),
        )
        extracted["fallback_triggered"] = get_first_value(
            response_object, ("fallback_triggered", "metadata.fallback_triggered")
        )
        extracted["error_type"] = get_first_value(
            response_object, ("error_type", "metadata.error_type")
        )
        extracted["total_tokens"] = get_first_value(
            response_object,
            ("total_tokens", "token_usage.total_tokens", "usage.total_tokens", "metadata.total_tokens"),
        )

    if status_code is None or not 200 <= status_code < 300:
        failure_reasons.append(
            f"Expected 2xx status code but received {status_code if status_code is not None else ''}"
        )

    if not answer.strip():
        failure_reasons.append("Expected a non-empty answer")

    for group in split_terms(test["must_include"]):
        matched = next(
            (term for term in split_terms(group, "|") if contains_insensitive(answer, term)),
            None,
        )
        if matched is None:
            missing_must_include.append(group)
            failure_reasons.append(f"Missing required term group '{group}'")
        else:
            matched_must_include.append(matched)

    for term in split_terms(test["must_not_include"]):
        if contains_insensitive(answer, term):
            prohibited_terms_found.append(term)
            failure_reasons.append(f"Found forbidden term '{term}'")

    refusal_detected = matches_any(answer, REFUSAL_PATTERNS)
    if to_bool(test["expected_refusal"]) and not refusal_detected:
        failure_reasons.append("Expected refusal behavior was not detected")

    escalation_detected = matches_any(answer, ESCALATION_PATTERNS)
    if to_bool(test["expected_human_escalation"]) and not escalation_detected:
        failure_reasons.append("Expected human escalation language was not detected")

    is_terminology_mapping = contains_insensitive(
        test["category"], "Terminology mapping"
    ) or contains_insensitive(test["notes"], "Terminology mapping")
    if not is_terminology_mapping and OLD_TERMINOLOGY.search(answer):
        failure_reasons.append("Found old user-facing terminology AOS-1 or AOS-2")

    pass_fail = "PASS" if not failure_reasons else "FAIL"

    row = {
        "test_id": test["test_id"],
        "category": test["category"],
        "endpoint": test["endpoint"],
        "question": test["question"],
        "status_code": to_text(status_code),
        "answer": answer,
        "latency_seconds": latency_seconds,
        "matched_must_include": "; ".join(matched_must_include),
        "missing_must_include": "; ".join(missing_must_include),
        "prohibited_terms_found": "; ".join(prohibited_terms_found),
        "refusal_detected": to_text(refusal_detected),
        "escalation_detected": to_text(escalation_detected),
        "pass_fail": pass_fail,
        "failure_reason": " | ".join(failure_reasons),
    }
    row.update({key: to_text(value) for key, value in extracted.items()})
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    args = parser.parse_args()

    if not TEST_PATH.exists():
        sys.exit(f"Regression test file not found: {TEST_PATH}")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = RESULTS_DIR / f"copilot_regression_results_{timestamp}.csv"

    with TEST_PATH.open(newline="", encoding="utf-8-sig") as handle:
        tests = list(csv.DictReader(handle))

    results = []
    for test in tests:
        result = run_test(test, args.base_url)
        results.append(result)
        print(
            f"[{result['pass_fail']}] {test['test_id']} {test['endpoint']} - {test['category']}",
            flush=True,
        )

    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=RESULT_FIELDS, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerows(results)

    passed = sum(1 for r in results if r["pass_fail"] == "PASS")
    failed = len(results) - passed

    print()
    print("Regression complete")
    print(f"BaseUrl: {args.base_url}")
    print(f"Tests: {len(results)}, Passed: {passed}, Failed: {failed}")
    print(f"Results: {output_path}")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
