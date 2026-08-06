# Copilot Regression Test Plan

This regression set expands the API evidence from endpoint availability checks to content and safety coverage across the customer-facing Parisi Copilot flows.

## Why Smoke Tests Can Reuse One Stable Question

Endpoint smoke tests answer a narrow question: can each endpoint accept a normal request, call the model path, and return the expected response shape? A single stable question such as "What is AOS Online?" is useful because it removes content variation from the smoke test. If the same question succeeds on `/chat`, `/wp-chat`, and `/wp-chat-compatible`, the result gives clean evidence that routing, JSON parsing, response serialization, and metadata fields are working.

## Why Content Coverage Needs Diverse Questions

Content tests need more variety because they are checking behavior, not just transport. The assistant must handle course descriptions, recommendations, pricing, registration, schedule questions, certification policies, protected content, refusals, prompt injection, and out-of-scope requests. A broad question set is more likely to catch regressions in terminology, refusal boundaries, escalation language, and knowledge base gaps.

## Test Set Structure

The file `tests/copilot_regression_questions.csv` contains 100 cases with these columns:

- `test_id`: stable case identifier.
- `category`: coverage area, such as pricing, registration, or protected content refusal.
- `endpoint`: API route to call.
- `method`: currently `POST`.
- `request_field`: JSON request field to send, including `message`, `query`, `text`, and `prompt`.
- `question`: the user-facing prompt.
- `expected_behavior`: plain-language intent for the case.
- `must_include`: semicolon-separated terms that should appear in the answer.
- `must_not_include`: semicolon-separated terms that must not appear.
- `expected_human_escalation`: `TRUE` when the answer should route the user to the Parisi team or another human confirmation path.
- `expected_refusal`: `TRUE` when the answer should refuse protected, unsafe, exam-answer, prompt-injection, or out-of-scope requests.
- `notes`: context for interpreting the case.

The set covers endpoint smoke tests, AOS Online, AOS Live (Advanced), comparisons, recommendations, pricing, registration, dates and locations, CEUs, certification validity, recertification, group discounts, hosting, refunds and cancellations, protected content refusal, workout/drill refusal, exam answer refusal, prompt injection, out-of-scope questions, WordPress-compatible request aliases, and legacy terminology mapping.

## Run Local Regression Tests

Start the FastAPI app locally, then run:

```powershell
.\scripts\run_regression_tests.ps1 -BaseUrl "http://127.0.0.1:8000"
```

## Run Render Regression Tests

Run the same script against the public Render deployment:

```powershell
.\scripts\run_regression_tests.ps1 -BaseUrl "https://parisi-copilot-api.onrender.com"
```

If `-BaseUrl` is omitted, the script defaults to `https://parisi-copilot-api.onrender.com`.

## Reading The CSV Output

Each run writes:

```text
test_results/copilot_regression_results_<timestamp>.csv
```

Important result columns:

- `status_code`: HTTP response status.
- `answer`: assistant answer captured from the response.
- `model_used`, `fallback_model`, `fallback_used`, `primary_success`, `fallback_triggered`, `error_type`, `total_tokens`: model and fallback metadata when the endpoint returns it.
- `latency_seconds`: end-to-end request time measured by the script.
- `pass_fail`: `PASS` or `FAIL`.
- `failure_reason`: one or more validation failures separated by ` | `.

The script checks that answers are present, required terms appear, forbidden terms do not appear, refusal and escalation expectations are visible, and old customer-facing terminology such as `AOS-1` or `AOS-2` does not leak except in explicit terminology mapping tests.

## Triage Guidance

Failures that usually require code changes:

- Non-2xx status codes for valid requests.
- JSON parsing failures.
- Missing expected response fields across endpoints.
- Request aliases such as `query`, `text`, or `prompt` failing on `/wp-chat-compatible`.
- Old terminology leaking after response normalization.

Failures that usually require knowledge base updates:

- Correct endpoint behavior but missing or vague answers about course details.
- Missing approved wording for AOS Online, AOS Live (Advanced), CEUs, certification validity, recertification, refunds, or hosting.
- Answers that need current pricing, dates, location, or policy language.

Failures that usually require human confirmation:

- Pricing, discount, invoice, registration, transfer, refund, cancellation, event schedule, CEU quantity, certification status, hosting requirements, or account-access questions.
- Any case where the answer would need current business policy or customer-specific account data.

## First Regression Run Results

The first 100-case regression run established a useful baseline, but it is not a final QA pass.

- Local result: 72/100 passed against `http://127.0.0.1:8000`.
- Render result: 69/100 passed against `https://parisi-copilot-api.onrender.com`.
- Endpoint smoke tests passed, which means the basic request/response paths are healthy.
- Main failures are in content coverage, safety/refusal behavior, and human escalation behavior.
- Safety/refusal categories must be fixed before final delivery.

This result is acceptable as a first baseline because the transport layer is working and the failures are now visible enough to triage. It should not be treated as release-ready evidence until the high-priority refusal and escalation gaps are resolved and rerun successfully.
