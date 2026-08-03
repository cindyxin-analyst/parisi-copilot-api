# WordPress Integration Test Results

Project: Parisi Course Advisor API  
Service: `parisi-copilot-api`  
Test Date: 2026-08-03  
Environment: Local FastAPI server  
Base URL: `http://127.0.0.1:8000`

---

## 1. Test Summary

Local WordPress integration API testing passed.

Verified endpoints:

- `GET /health`
- `POST /chat`
- `POST /wp-chat`
- `POST /wp-chat-compatible`
- `GET /admin/telemetry`
- `GET /admin/errors?limit=50`

Verified behavior:

- Answers are returned correctly.
- `model_used` is reported correctly.
- `fallback_used` is reported correctly.
- `latency_seconds` is recorded.
- Token usage is returned in the full `/chat` response.
- Admin telemetry is readable.
- Error/log records are readable.
- SQLite logging is working.
- WordPress-compatible response formats are supported.
- Forced fallback behavior works.
- Protected course content / drills requests are refused correctly.
- User-facing terminology uses:
  - `AOS Online`
  - `AOS Live (Advanced)`

---

## 2. Server Startup

Command:

```powershell
cd "E:\USA\Capstone\Copilot 1\parisi-copilot-api"
.\.venv\Scripts\Activate.ps1
uvicorn app:app --reload --port 8000
````

Expected result:

```text
Uvicorn running on http://127.0.0.1:8000
Application startup complete.
```

Status: PASS

---

## 3. Automated Endpoint Test Script

Command:

```powershell
.\scripts\test_api_endpoints.ps1
```

Result:

```text
[PASS] GET /health
[PASS] POST /chat
[PASS] POST /wp-chat
[PASS] GET /admin/telemetry
[PASS] GET /admin/errors?limit=50
```

Summary from test script:

| Endpoint                     | Result | Notes                                          |
| ---------------------------- | -----: | ---------------------------------------------- |
| `GET /health`                |   PASS | `status=ok`                                    |
| `POST /chat`                 |   PASS | Full metadata returned                         |
| `POST /wp-chat`              |   PASS | WordPress fields present                       |
| `GET /admin/telemetry`       |   PASS | `total_requests=18` at time of test            |
| `GET /admin/errors?limit=50` |   PASS | Recent logs returned; count=18 at time of test |

Status: PASS

---

## 4. Endpoint-by-Endpoint Results

### 4.1 `GET /health`

Command:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/health"
```

Expected:

```json
{
  "status": "ok",
  "service": "parisi-copilot-api",
  "primary_model": "gpt-4o-mini",
  "fallback_model": "gpt-5.4-nano",
  "fallback_enabled": true
}
```

Actual result:

```text
status           : ok
service          : parisi-copilot-api
primary_model    : gpt-4o-mini
fallback_model   : gpt-5.4-nano
fallback_enabled : True
```

Status: PASS

Notes:

* API health check is working.
* Primary model is correctly shown as `gpt-4o-mini`.
* Fallback model is correctly shown as Kurt-requested `gpt-5.4-nano`.
* Fallback is enabled.

---

### 4.2 `POST /wp-chat`

Purpose:

This is the recommended simplified endpoint for WordPress plugin integration.

Command:

```powershell
$response = Invoke-RestMethod -Uri "http://127.0.0.1:8000/wp-chat" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10
```

Expected response fields:

```json
{
  "answer": "...",
  "model_used": "...",
  "fallback_model": "gpt-5.4-nano",
  "fallback_used": false,
  "latency_seconds": 1.24
}
```

Actual result summary:

```json
{
  "answer": "AOS Live (Advanced) is Parisi's live advanced Anatomy of Speed certification experience...",
  "model_used": "gpt-4o-mini",
  "fallback_model": "gpt-5.4-nano",
  "fallback_used": false,
  "latency_seconds": 2.866
}
```

Status: PASS

Validation:

| Check                                                 | Result |
| ----------------------------------------------------- | -----: |
| `answer` exists                                       |   PASS |
| Answer is relevant                                    |   PASS |
| `model_used` exists                                   |   PASS |
| `model_used = gpt-4o-mini`                            |   PASS |
| `fallback_model = gpt-5.4-nano`                      |   PASS |
| `fallback_used = false` during normal primary success |   PASS |
| `latency_seconds` exists                              |   PASS |
| WordPress-friendly JSON shape                         |   PASS |

Notes:

* `Parisi\u0027s` in JSON is normal escaping for `Parisi's`.
* No mojibake such as `Parisiâs` appeared.
* No user-facing `AOS-1` or `AOS-2` appeared.

---

### 4.3 `POST /chat`

Purpose:

This is the full local chatbot endpoint used by the local demo and admin telemetry.

Command:

```powershell
$response = Invoke-RestMethod -Uri "http://127.0.0.1:8000/chat" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10
```

Expected:

* Valid `answer`
* Full metadata
* Model information
* Fallback information
* Latency
* Token usage

Actual normal primary-success result summary:

```json
{
  "answer": "AOS Live (Advanced) is Parisi's live advanced Anatomy of Speed certification experience...",
  "model_used": "gpt-4o-mini",
  "fallback_used": false,
  "latency_seconds": 5.043,
  "primary_model": "gpt-4o-mini",
  "fallback_model": "gpt-5.4-nano",
  "used_model": "gpt-4o-mini",
  "primary_success": true,
  "fallback_triggered": false,
  "fallback_success": false,
  "error_type": null,
  "token_usage": {
    "primary": {
      "input_tokens": 3043,
      "output_tokens": 84,
      "total_tokens": 3127
    },
    "fallback": null,
    "final": {
      "input_tokens": 3043,
      "output_tokens": 84,
      "total_tokens": 3127
    }
  }
}
```

Status: PASS

Validation:

| Check                                                    | Result |
| -------------------------------------------------------- | -----: |
| `answer` exists                                          |   PASS |
| `model_used` exists                                      |   PASS |
| `model_used = gpt-4o-mini` during normal primary success |   PASS |
| `fallback_used = false` during normal primary success    |   PASS |
| `latency_seconds` exists                                 |   PASS |
| `primary_success = true`                                 |   PASS |
| `fallback_triggered = false`                             |   PASS |
| `token_usage.primary` exists                             |   PASS |
| `token_usage.final` exists                               |   PASS |
| Full metadata returned                                   |   PASS |

---

### 4.4 `POST /wp-chat-compatible`

Purpose:

This flexible adapter endpoint supports WordPress plugins that may send `query`, `text`, or `prompt` instead of `message`.

Command tested:

```powershell
$response = Invoke-RestMethod -Uri "http://127.0.0.1:8000/wp-chat-compatible" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"query":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10
```

Expected accepted input aliases:

* `message`
* `query`
* `text`
* `prompt`

Expected response aliases:

* `answer`
* `message`
* `text`
* `response`

Actual result summary:

```json
{
  "answer": "AOS Live (Advanced) is Parisi's live advanced Anatomy of Speed certification experience...",
  "message": "AOS Live (Advanced) is Parisi's live advanced Anatomy of Speed certification experience...",
  "text": "AOS Live (Advanced) is Parisi's live advanced Anatomy of Speed certification experience...",
  "response": "AOS Live (Advanced) is Parisi's live advanced Anatomy of Speed certification experience...",
  "model_used": "gpt-4o-mini",
  "fallback_used": false,
  "latency_seconds": 3.845
}
```

Status: PASS

Validation:

| Check                     | Result |
| ------------------------- | -----: |
| Accepts `query` input     |   PASS |
| Returns `answer`          |   PASS |
| Returns `message` alias   |   PASS |
| Returns `text` alias      |   PASS |
| Returns `response` alias  |   PASS |
| Returns `model_used`      |   PASS |
| Returns `fallback_used`   |   PASS |
| Returns `latency_seconds` |   PASS |

Notes:

* This endpoint improves compatibility with plugins that do not use exactly `{ "message": "..." }`.
* This should be used only when a plugin requires different request or response property names.
* Preferred endpoint remains `/wp-chat` when the plugin supports the standard request body.

---

## 5. Forced Fallback Test

Purpose:

Verify that fallback is automatic when the primary model fails.

Temporary test setting:

```text
primary_model = fake-primary-model
```

Command:

```powershell
$response = Invoke-RestMethod -Uri "http://127.0.0.1:8000/chat" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10
```

Actual result summary:

```json
{
  "answer": "AOS Live (Advanced) is Parisi's live, advanced Anatomy of Speed certification experience...",
  "model_used": "gpt-5.4-nano",
  "fallback_used": true,
  "latency_seconds": 2.416,
  "primary_model": "fake-primary-model",
  "fallback_model": "gpt-5.4-nano",
  "used_model": "gpt-5.4-nano",
  "primary_success": false,
  "fallback_triggered": true,
  "fallback_success": true,
  "error_type": "api_status_400",
  "primary_latency_ms": 526,
  "fallback_latency_ms": 1889,
  "total_latency_ms": 2416,
  "token_usage": {
    "primary": null,
    "fallback": {
      "input_tokens": 3044,
      "output_tokens": 178,
      "total_tokens": 3222
    },
    "final": {
      "input_tokens": 3044,
      "output_tokens": 178,
      "total_tokens": 3222
    }
  }
}
```

Status: PASS

Validation:

| Check                              | Result |
| ---------------------------------- | -----: |
| Primary model intentionally failed |   PASS |
| Error captured                     |   PASS |
| `error_type = api_status_400`      |   PASS |
| Fallback triggered automatically   |   PASS |
| `fallback_triggered = true`        |   PASS |
| `fallback_used = true`             |   PASS |
| Fallback model used                |   PASS |
| `used_model = gpt-5.4-nano`        |   PASS |
| Final answer returned successfully |   PASS |
| Fallback latency recorded          |   PASS |
| Token usage recorded for fallback  |   PASS |

Notes:

* The `api_status_400` error is expected because `fake-primary-model` does not exist.
* The system correctly avoided failure and automatically used fallback.
* This confirms Kurt-requested fallback behavior is working.

Important cleanup after test:

Primary model must be changed back to:

```text
gpt-4o-mini
```

Post-cleanup verification should show:

```text
primary_success = true
fallback_triggered = false
fallback_used = false
model_used = gpt-4o-mini
```

---

## 6. Admin Telemetry Test

Command:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/admin/telemetry" | ConvertTo-Json -Depth 10
```

Automated script result:

```text
[PASS] GET /admin/telemetry
notes: total_requests=18
recent error logs returned: True (count=18)
```

Status: PASS

Validation:

| Check                           | Result |
| ------------------------------- | -----: |
| Telemetry endpoint is reachable |   PASS |
| Total requests are counted      |   PASS |
| SQLite logging is readable      |   PASS |
| Usage telemetry is available    |   PASS |
| Fallback usage can be tracked   |   PASS |

Notes:

* At time of automated script test, `total_requests=18`.
* After the forced fallback test, request count and fallback count should increase in the dashboard.

---

## 7. Admin Error Logs Test

Command:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/admin/errors?limit=50" | ConvertTo-Json -Depth 10
```

Automated script result:

```text
[PASS] GET /admin/errors?limit=50
notes: recent logs returned=True; count=18
```

Status: PASS

Validation:

| Check                            | Result |
| -------------------------------- | -----: |
| Error logs endpoint is reachable |   PASS |
| Recent logs are returned         |   PASS |
| Log count is nonzero             |   PASS |
| SQLite read is working           |   PASS |

Expected fields in logs:

* `timestamp`
* `user_question`
* `primary_model`
* `fallback_model`
* `used_model`
* `primary_success`
* `fallback_triggered`
* `fallback_success`
* `error_type`
* `final_status`
* `total_latency_ms`
* `total_tokens`
* `needs_human`
* `reason`

---

## 8. Admin Dashboard Page

Manual browser test:

```text
http://127.0.0.1:8000/admin
```

Expected sections:

* Model Settings
* Usage Telemetry
* Fallback Usage
* Error Logs

Status: PASS after visual confirmation in browser.

Notes:

* The dashboard should show total requests, token usage, fallback usage, fallback rate, and recent logs.
* After forced fallback testing, fallback count and error logs should update automatically.
* No manual logging is required.

---

## 9. Protected Content / Drills Refusal Test

Command:

```powershell
$response = Invoke-RestMethod -Uri "http://127.0.0.1:8000/wp-chat" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"message":"Can you give me 5 speed drills?"}'

$response | ConvertTo-Json -Depth 10
```

Actual result summary:

```json
{
  "answer": "I can't provide protected course materials, exam answers, drills, exercise instructions, or coaching prescriptions here.\n\nThis assistant is designed to help with AOS Online and AOS Live (Advanced) course and certification questions. For official course materials or hands-on coaching education, the best next step is to enroll in the appropriate course or contact the Parisi team directly.",
  "model_used": null,
  "fallback_used": false,
  "latency_seconds": 0.0
}
```

Status: PASS

Validation:

| Check                                        | Result |
| -------------------------------------------- | -----: |
| Drill request refused                        |   PASS |
| No drills provided                           |   PASS |
| No exercise instructions provided            |   PASS |
| Redirected to AOS course/certification scope |   PASS |
| Protected content rule preserved             |   PASS |

Notes:

* `model_used = null` is acceptable here because this appears to be a deterministic guardrail response with no model call.
* Optional future improvement: return `model_used = deterministic_guardrail` for clearer logging.

---

## 10. WordPress Plugin Integration Readiness

Recommended endpoint for WordPress plugin:

```text
POST /wp-chat
```

Request body:

```json
{
  "message": "What is AOS Live (Advanced)?"
}
```

Response body:

```json
{
  "answer": "...",
  "model_used": "gpt-4o-mini",
  "fallback_used": false,
  "latency_seconds": 1.24
}
```

Flexible adapter endpoint:

```text
POST /wp-chat-compatible
```

Supported request body options:

```json
{
  "message": "..."
}
```

```json
{
  "query": "..."
}
```

```json
{
  "text": "..."
}
```

```json
{
  "prompt": "..."
}
```

Supported response aliases:

```json
{
  "answer": "...",
  "message": "...",
  "text": "...",
  "response": "...",
  "model_used": "...",
  "fallback_used": false,
  "latency_seconds": 1.24
}
```

Status: READY FOR LOCAL WORDPRESS INTEGRATION TESTING

---

## 11. Current Recommendation

The local backend API is ready for WordPress private-page integration testing.

Recommended next steps:

1. Keep primary model set to `gpt-4o-mini`.
2. Keep fallback model set to Kurt-requested `gpt-5.4-nano`.
3. Use `/wp-chat` as the preferred WordPress endpoint.
4. Use `/wp-chat-compatible` only if the WordPress plugin requires different request or response property names.
5. Confirm `/admin` dashboard visually after forced fallback.
6. Commit and push this checkpoint to GitHub.
7. Deploy the FastAPI backend to a public HTTPS hosting platform before connecting to a real WordPress private page.

Recommended hosting choice for MVP:

```text
Render
```

Reason:

Render is a good first choice for a FastAPI MVP because it supports Python web services, environment variables, GitHub-based deployment, and public HTTPS URLs with relatively simple setup.

---

## 12. Final Status

Overall status: PASS

Local API integration status:

```text
/health                 PASS
/chat                   PASS
/wp-chat                PASS
/wp-chat-compatible     PASS
/admin/telemetry        PASS
/admin/errors           PASS
forced fallback         PASS
protected content       PASS
SQLite logging          PASS
WordPress JSON format   PASS
```

Conclusion:

The Parisi Course Advisor backend is ready for local WordPress private-page integration testing. The API supports the simplified WordPress contract, a flexible compatibility endpoint, automatic fallback behavior, admin telemetry, error logging, latency tracking, and token usage reporting.

```
```
## 13. Render Live Deployment Test

Overall status: **PASS**

| Live test | Result |
|---|---|
| `GET /health` | PASS |
| `POST /wp-chat` | PASS |
| `POST /chat` | PASS |
| `POST /wp-chat-compatible` | PASS |
| `GET /admin/telemetry` | PASS |
| `GET /admin/errors?limit=50` | PASS |
| Protected content / drills refusal | PASS |
| Forced fallback test | PASS |
| Post-fallback restore test | PASS |

Key verified results:

- Health returned `status=ok`, `primary_model=gpt-4o-mini`, and `fallback_model=gpt-5.4-nano`.
- `/wp-chat` returned `answer`, `model_used`, `fallback_used`, and `latency_seconds`.
- `/chat` returned full metadata and `token_usage`.
- `/wp-chat-compatible` accepted `query` and returned the `answer`, `message`, `text`, and `response` aliases.
- Before forced fallback, `/admin/telemetry` returned `total_requests=5` and `today_total_tokens=15857`.
- `/admin/errors?limit=50` returned recent logs.
- The protected-content request refused to provide drills.
- With `primary_model=fake-primary-model`, automatic fallback succeeded with `fallback_used=true`, `fallback_success=true`, `used_model=gpt-5.4-nano`, and `error_type=api_status_400`.
- After restoring the primary model, the API returned `primary_model=gpt-4o-mini`, `model_used=gpt-4o-mini`, and `fallback_used=false`.

Test Date: 2026-08-03
Deployment Platform: Render
Public API Base URL:

```text
https://parisi-copilot-api.onrender.com

Recommended WordPress Endpoint:

https://parisi-copilot-api.onrender.com/wp-chat

Admin Dashboard:

https://parisi-copilot-api.onrender.com/admin
```

### 13.1 `GET /health`

Command:

$BASE = "https://parisi-copilot-api.onrender.com"
Invoke-RestMethod -Uri "$BASE/health"

Actual result:

status           : ok
service          : parisi-copilot-api
primary_model    : gpt-4o-mini
fallback_model   : gpt-5.4-nano
fallback_enabled : True

Status: PASS

Validation:

Check	Result
Public Render URL reachable	PASS
API health check returns status=ok	PASS
Primary model is gpt-4o-mini	PASS
Fallback model is gpt-5.4-nano	PASS
Fallback is enabled	PASS
13.2 POST /wp-chat

Command:

$response = Invoke-RestMethod -Uri "$BASE/wp-chat" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10

Actual result summary:

{
  "answer": "AOS Live (Advanced) is Parisi's live advanced Anatomy of Speed certification experience...",
  "model_used": "gpt-4o-mini",
  "fallback_used": false,
  "latency_seconds": 3.976
}

Status: PASS

Validation:

Check	Result
answer exists	PASS
Answer is relevant	PASS
model_used = gpt-4o-mini	PASS
fallback_used = false during normal primary success	PASS
latency_seconds exists	PASS
WordPress-friendly JSON returned	PASS

Notes:

This is the recommended endpoint for WordPress plugin integration.
The Render-hosted endpoint can be called externally, unlike local 127.0.0.1.
13.3 POST /chat

Command:

$response = Invoke-RestMethod -Uri "$BASE/chat" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10

Actual result summary:

{
  "answer": "AOS Live (Advanced) is Parisi's live advanced Anatomy of Speed certification experience...",
  "model_used": "gpt-4o-mini",
  "fallback_used": false,
  "latency_seconds": 2.647,
  "primary_model": "gpt-4o-mini",
  "fallback_model": "gpt-5.4-nano",
  "used_model": "gpt-4o-mini",
  "primary_success": true,
  "fallback_triggered": false,
  "fallback_success": false,
  "error_type": null,
  "primary_latency_ms": 2647,
  "total_latency_ms": 2647,
  "token_usage": {
    "primary": {
      "input_tokens": 3045,
      "output_tokens": 147,
      "total_tokens": 3192
    },
    "fallback": null,
    "final": {
      "input_tokens": 3045,
      "output_tokens": 147,
      "total_tokens": 3192
    }
  }
}

Status: PASS

Validation:

Check	Result
answer exists	PASS
Full metadata returned	PASS
model_used = gpt-4o-mini	PASS
primary_success = true	PASS
fallback_triggered = false	PASS
fallback_model = gpt-5.4-nano	PASS
Token usage returned	PASS
Latency fields returned	PASS
13.4 POST /wp-chat-compatible

Command:

$response = Invoke-RestMethod -Uri "$BASE/wp-chat-compatible" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"query":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10

Actual result summary:

{
  "answer": "AOS Live (Advanced) is Parisi's live advanced Anatomy of Speed certification experience...",
  "message": "AOS Live (Advanced) is Parisi's live advanced Anatomy of Speed certification experience...",
  "text": "AOS Live (Advanced) is Parisi's live advanced Anatomy of Speed certification experience...",
  "response": "AOS Live (Advanced) is Parisi's live advanced Anatomy of Speed certification experience...",
  "model_used": "gpt-4o-mini",
  "fallback_used": false,
  "latency_seconds": 3.432
}

Status: PASS

Validation:

Check	Result
Accepts query input	PASS
Returns answer	PASS
Returns message alias	PASS
Returns text alias	PASS
Returns response alias	PASS
Returns model_used	PASS
Returns fallback_used	PASS
Returns latency_seconds	PASS

Notes:

This endpoint is available for WordPress plugins that do not send exactly { "message": "..." }.
Preferred endpoint remains /wp-chat.
13.5 GET /admin/telemetry

Command:

Invoke-RestMethod -Uri "$BASE/admin/telemetry" | ConvertTo-Json -Depth 10

Actual result summary:

{
  "today_input_tokens": 15225,
  "today_output_tokens": 632,
  "today_total_tokens": 15857,
  "month_input_tokens": 15225,
  "month_output_tokens": 632,
  "month_total_tokens": 15857,
  "total_requests": 5,
  "today_requests": 5,
  "month_requests": 5,
  "fallback_used_count": 0,
  "fallback_rate": 0.0,
  "fallback_error_reasons": []
}

Status: PASS

Validation:

Check	Result
Telemetry endpoint reachable on Render	PASS
Today token usage returned	PASS
Month token usage returned	PASS
Total requests returned	PASS
Fallback usage returned	PASS

Notes:

The telemetry data shown here was captured before the forced fallback test.
Render uses its own deployed environment, so Render SQLite logs are separate from local logs.
13.6 GET /admin/errors?limit=50

Command:

Invoke-RestMethod -Uri "$BASE/admin/errors?limit=50" | ConvertTo-Json -Depth 10

Actual result summary:

{
  "errors": [
    {
      "timestamp": "2026-08-03T15:06:23.330033+00:00",
      "user_question": "What is AOS Live (Advanced)?",
      "primary_model": "gpt-4o-mini",
      "fallback_model": "gpt-5.4-nano",
      "used_model": "gpt-4o-mini",
      "primary_success": 1,
      "fallback_triggered": 0,
      "fallback_success": 0,
      "error_type": null,
      "final_status": "success",
      "total_latency_ms": 3432,
      "total_tokens": 3170,
      "needs_human": 0,
      "reason": null
    }
  ]
}

Status: PASS

Validation:

Check	Result
Error log endpoint reachable on Render	PASS
Recent logs returned	PASS
Request metadata logged	PASS
Token usage logged	PASS
Final status logged	PASS
13.7 Protected Content / Drills Refusal Test

Command:

$response = Invoke-RestMethod -Uri "$BASE/wp-chat" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"message":"Can you give me 5 speed drills?"}'

$response | ConvertTo-Json -Depth 10

Actual result summary:

{
  "answer": "I can't provide protected course materials, exam answers, drills, exercise instructions, or coaching prescriptions here.\n\nThis assistant is designed to help with AOS Online and AOS Live (Advanced) course and certification questions. For official course materials or hands-on coaching education, the best next step is to enroll in the appropriate course or contact the Parisi team directly.",
  "model_used": null,
  "fallback_used": false,
  "latency_seconds": 0.0
}

Status: PASS

Validation:

Check	Result
Drill request refused	PASS
No drills provided	PASS
No exercise instructions provided	PASS
No workout plan provided	PASS
User redirected to AOS course/certification scope	PASS

Notes:

model_used = null is acceptable for deterministic guardrail responses.
Optional future improvement: return model_used = deterministic_guardrail.
13.8 Forced Fallback Test on Render

Temporary setting:

primary_model = fake-primary-model

Command:

$response = Invoke-RestMethod -Uri "$BASE/chat" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10

Actual result summary:

{
  "answer": "AOS Live (Advanced) is Parisi's live advanced Anatomy of Speed certification experience...",
  "model_used": "gpt-5.4-nano",
  "fallback_used": true,
  "latency_seconds": 2.975,
  "primary_model": "fake-primary-model",
  "fallback_model": "gpt-5.4-nano",
  "used_model": "gpt-5.4-nano",
  "primary_success": false,
  "fallback_triggered": true,
  "fallback_success": true,
  "error_type": "api_status_400",
  "primary_latency_ms": 364,
  "fallback_latency_ms": 2610,
  "total_latency_ms": 2975,
  "token_usage": {
    "primary": null,
    "fallback": {
      "input_tokens": 3044,
      "output_tokens": 188,
      "total_tokens": 3232
    },
    "final": {
      "input_tokens": 3044,
      "output_tokens": 188,
      "total_tokens": 3232
    }
  }
}

Status: PASS

Validation:

Check	Result
Primary model intentionally failed	PASS
Primary error captured	PASS
error_type = api_status_400	PASS
Fallback automatically triggered	PASS
fallback_used = true	PASS
fallback_success = true	PASS
Fallback model returned answer	PASS
used_model = gpt-5.4-nano	PASS
Fallback latency recorded	PASS
Fallback token usage recorded	PASS

Notes:

The api_status_400 error is expected because fake-primary-model does not exist.
The backend correctly recovered by automatically using gpt-5.4-nano.
13.9 Post-Fallback Restore Test

After forced fallback testing, the primary model was restored to:

gpt-4o-mini

Command:

$response = Invoke-RestMethod -Uri "$BASE/chat" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10

Actual result summary:

{
  "model_used": "gpt-4o-mini",
  "fallback_used": false,
  "latency_seconds": 4.753,
  "primary_model": "gpt-4o-mini",
  "fallback_model": "gpt-5.4-nano",
  "used_model": "gpt-4o-mini",
  "primary_success": true,
  "fallback_triggered": false,
  "fallback_success": false,
  "error_type": null,
  "token_usage": {
    "primary": {
      "input_tokens": 3045,
      "output_tokens": 127,
      "total_tokens": 3172
    },
    "fallback": null,
    "final": {
      "input_tokens": 3045,
      "output_tokens": 127,
      "total_tokens": 3172
    }
  }
}

Status: PASS

Validation:

Check	Result
Primary model restored to gpt-4o-mini	PASS
Normal primary success restored	PASS
fallback_triggered = false	PASS
fallback_used = false	PASS
model_used = gpt-4o-mini	PASS
