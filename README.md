# Parisi Copilot API

A FastAPI-based chatbot backend for the Parisi Course & Certification Advisor. The assistant helps users ask questions about **AOS Online** and **AOS Live (Advanced)**, while supporting automatic model fallback, usage telemetry, admin monitoring, and WordPress private-page integration testing.

---

## 1. Project Purpose

This project provides a chatbot API that can be used in three ways:

1. **Local demo chatbot** through `index.html`
2. **Admin monitoring dashboard** through `admin.html` / `/admin`
3. **WordPress plugin integration** through a simplified API endpoint: `POST /wp-chat`

The backend is designed so Kurt or the team can later connect a WordPress chat plugin to the chatbot without rebuilding the AI logic.

---

## 2. Main Features

### Chatbot API

- `POST /chat`
- Internal diagnostics route: full response with model metadata, latency, token usage, fallback status, and error information
- Requires `X-Admin-Token` when `ADMIN_TOKEN` is set, and is hidden from the OpenAPI docs. Public integrations use `/wp-chat`.

### WordPress-Friendly API

- `POST /wp-chat`
- Simplified response for WordPress chat plugins
- Accepts an optional `history` array of up to six previous user/assistant messages,
  each with `role` and `content` (maximum 3,000 characters). Send the current
  question separately in `message`; omit `history` for the existing behavior.
  For example:

  ```json
  {"message":"How much does it cost?","history":[{"role":"user","content":"What is AOS Live?"},{"role":"assistant","content":"AOS Live is a live advanced certification experience."}]}
  ```

  History is supplied by the client, not retrieved using `visitorId`, and is
  never stored. `/wp-chat-compatible` and the admin `/chat` route accept the
  same optional field. The local demo sends the last three turns the model
  answered; the Forerunner widget must also be configured or changed to send
  history before its conversations benefit.

  Before history reaches the model, the server:
  - drops all of it if any item matches the exam-answer, prompt-injection or
    protected-material guardrails (the current message is still answered);
  - trims each item to 1,500 characters and keeps the newest items within
    4,500 characters in total.

  The model is told the history may have been altered and must take facts
  only from the course information. Each chat log records the number of
  history items, never their text. When `LOG_MESSAGE_CONTENT` is on, it also
  records a SHA-256 hash of them.
- Returns only the key fields a plugin needs:
  - `answer`
  - `model_used`
  - `fallback_model`
  - `fallback_used`
  - `latency_seconds`

Both WordPress endpoints return HTTP 503 when the model needs the course brief and cannot read it, or when all enabled model attempts fail. The JSON keeps its usual fields, with a visitor-safe contact message in `answer`. The compatible endpoint also includes it in `message`, `text`, and `response`. Successful fallback answers and scripted replies return HTTP 200. Monitor chat 503s for generation outages. [Forerunner integration details](docs/wordpress_plugin_compatibility.md#forerunner-outage-handling)

### Health Check

- `GET /health`
- Startup requires a readable UTF-8 `KNOWLEDGE_FILE` containing non-whitespace text.
- After startup, this endpoint rechecks the brief on disk and returns 503 if it becomes unavailable. A healthy response includes the current model configuration. The check makes no model call.
- `database` reports `ok` or `unavailable`. A database outage does not fail the check: chat keeps answering with the last saved settings, and admin data routes return 503 until PostgreSQL is reachable again.

### Admin Dashboard

- `GET /admin`
- Displays a local MVP dashboard with:
  - Model Settings
  - Usage Telemetry
  - Fallback Usage
  - Recent chat requests

### Automatic Fallback

The backend first calls the primary model. If the primary model fails, times out, is rate-limited, or the API is unavailable, the backend automatically calls the fallback model.

The user does not manually select the fallback model.

### Logging

The system records operational metrics in PostgreSQL for dashboard reporting.
Each completed turn records its status, model usage, latency and available provider error details. Set `LOG_MESSAGE_CONTENT=true` to also record questions and answers for new turns. Clients can send an optional `conversation_id` (or Forerunner’s `conversationId`) to group turns. Clients still supply prior messages through `history` for model context.

PostgreSQL must be reachable at startup. If a request log write fails later, the visitor still receives the answer. That turn will be missing from dashboard history and telemetry.

Chat messages are limited to 1,500 characters and request bodies to 32 KiB.
Answers are capped at `PRIMARY_MAX_OUTPUT_TOKENS` (default 600) and
`FALLBACK_MAX_OUTPUT_TOKENS` (default 1500); a capped answer is trimmed to its
last complete sentence, and an empty answer counts as a model failure.
Forerunner's WordPress proxy enforces the visitor and IP limits before forwarding chat to Render. See the [Forerunner setup guide](docs/forerunner_setup.md) for the plugin settings.

---

## 3. Model Configuration

Current business requirement from Kurt:

```text
Primary model: gpt-4o-mini
Fallback model: gpt-5.4-nano
```

Because the exact callable API model ID may differ from the display name, the project separates:

```text
fallback_model
```

from:

```text
fallback_model_callable_id
```

On first startup, the API seeds the settings row from these environment values or their built-in defaults. Later startups use the saved dashboard settings.

```env
PRIMARY_MODEL=gpt-4o-mini

# Kurt-requested fallback model name shown in API responses and dashboard
FALLBACK_MODEL=gpt-5.4-nano

# Actual callable fallback model ID used internally
FALLBACK_MODEL_CALLABLE_ID=gpt-5.4-nano

MODEL_TIMEOUT_SECONDS=20
FALLBACK_ENABLED=true
```

Expected `/health` output:

```json
{
  "status": "ok",
  "service": "parisi-copilot-api",
  "database": "ok",
  "primary_model": "gpt-4o-mini",
  "fallback_model": "gpt-5.4-nano",
  "fallback_model_callable_id": "gpt-5.4-nano",
  "fallback_enabled": true
}
```

---

## 4. Project Structure

```text
parisi-copilot-api/
│
├── app.py
├── storage.py
├── index.html
├── admin.html
├── .env
├── .env.example
├── env.sample
│
└── knowledge/
    └── Parisi_Copilot1_Approved_Knowledge_v1.txt
```

---

## 5. Setup Instructions

### Step 1: Open the project folder

```powershell
cd "E:\USA\Capstone\Copilot 1\parisi-copilot-api"
```

### Step 2: Activate the virtual environment

```powershell
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
```

### Step 3: Install dependencies

```powershell
pip install -r requirements.txt
```

### Step 4: Configure `.env`

With local PostgreSQL running, create the development database once with `createdb parisi_copilot_dev`. Adjust the connection URL below if your PostgreSQL role requires a hostname, username or password. The API creates its tables on startup.

Run `python -m unittest discover -s tests` from the repository root. Database tests create and remove uniquely named databases using the local PostgreSQL role. Set `TEST_POSTGRES_ADMIN_URL` if your local maintenance connection requires credentials. Tests use mocked model responses; a dummy `OPENAI_API_KEY` is sufficient.

Create or update `.env`:

```env
OPENAI_API_KEY=your_openai_api_key_here

PRIMARY_MODEL=gpt-4o-mini
FALLBACK_MODEL=gpt-5.4-nano
FALLBACK_MODEL_CALLABLE_ID=gpt-5.4-nano
MODEL_TIMEOUT_SECONDS=20
FALLBACK_ENABLED=true

KNOWLEDGE_FILE=knowledge/Parisi_Copilot1_Approved_Knowledge_v1.txt
DATABASE_URL=postgresql:///parisi_copilot_dev

CHAT_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:8000,https://anatomyofspeed.com,https://parisischool.com

CHAT_API_TOKEN=
ADMIN_TOKEN=
# Local development only. Never set this in production.
ALLOW_UNAUTHENTICATED_ADMIN=false
```

For local WordPress chat testing, generate a development token with `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` and assign the output to `CHAT_API_TOKEN` in your local `.env`. Each developer can use their own value. Restart the server after editing `.env`.

---

## 6. Run the Server

```powershell
uvicorn app:app --reload --port 8000
```

Server URL:

```text
http://127.0.0.1:8000
```

Keep this terminal window open while testing.

---

## 7. Open the Pages

### Local Chatbot Demo

Open `index.html` in the browser and paste the `CHAT_API_TOKEN` value from your local `.env` into the **Development token** field. The field shows the API host the token will be sent to. A wrong or empty token returns HTTP 401. The page does not save the token, so paste it again after each reload.

### Admin Dashboard

Open:

```text
http://127.0.0.1:8000/admin
```

or:

```text
http://127.0.0.1:8000/admin.html
```

---

## 8. API Endpoints

### 8.1 Health Check

```http
GET /health
```

PowerShell test:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/health"
```

---

### 8.2 Full Chat Endpoint (internal)

```http
POST /chat
X-Admin-Token: your_admin_token   # required when ADMIN_TOKEN is set
```

Request:

```json
{
  "message": "What is AOS Live (Advanced)?"
}
```

PowerShell test:

```powershell
$response = Invoke-RestMethod -Uri "http://127.0.0.1:8000/chat" `
  -Headers @{"X-Admin-Token"=$env:ADMIN_TOKEN} `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10
```

Expected response includes:

```json
{
  "answer": "...",
  "model_used": "gpt-4o-mini",
  "fallback_model": "gpt-5.4-nano",
  "fallback_used": false,
  "latency_seconds": 1.24,
  "primary_model": "gpt-4o-mini",
  "used_model": "gpt-4o-mini",
  "primary_success": true,
  "fallback_triggered": false,
  "token_usage": {}
}
```

---

### 8.3 WordPress Simplified Endpoint

```http
POST /wp-chat
```

Request:

```json
{
  "message": "What is AOS Live (Advanced)?"
}
```

Set `CHAT_API_TOKEN` in the PowerShell session to match the server before running authenticated examples.

```powershell
$response = Invoke-RestMethod -Uri "http://127.0.0.1:8000/wp-chat" `
  -Method POST `
  -Headers @{"X-Chat-Token"=$env:CHAT_API_TOKEN} `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10
```

Expected response:

```json
{
  "answer": "...",
  "model_used": "gpt-4o-mini",
  "fallback_model": "gpt-5.4-nano",
  "fallback_used": false,
  "latency_seconds": 1.24
}
```

This endpoint is the recommended endpoint for a WordPress chat plugin.

---

## 9. WordPress Integration Notes

A WordPress chat plugin should call:

```text
POST https://your-api-domain.com/wp-chat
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
  "fallback_model": "gpt-5.4-nano",
  "fallback_used": false,
  "latency_seconds": 1.24
}
```

Important local testing note:

```text
http://127.0.0.1:8000
```

only works on the local computer. A WordPress site hosted elsewhere cannot call the developer's local `127.0.0.1`.

For external WordPress testing, use one of these options:

1. Deploy the FastAPI backend to a public host such as Render, Railway, Fly.io, AWS, or Azure.
2. Use a temporary tunnel such as ngrok or Cloudflare Tunnel for private-page testing.

---

## 10. WordPress chat authentication

Set `CHAT_API_TOKEN` in Render. Both `/wp-chat` and `/wp-chat-compatible` require the matching header:

```http
X-Chat-Token: your_token_here
```

PowerShell example:

```powershell
$response = Invoke-RestMethod -Uri "http://127.0.0.1:8000/wp-chat" `
  -Method POST `
  -Headers @{"X-Chat-Token"="your_token_here"} `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10
```

A missing server token returns HTTP 503. Missing or incorrect request credentials return HTTP 401 before chat processing.

---

## 11. Admin Dashboard

The admin dashboard is available at:

```text
http://127.0.0.1:8000/admin
```

It includes four MVP sections:

### A. Model Settings

Displays or edits:

- Primary model
- Fallback model
- Fallback callable ID
- Timeout seconds
- Whether fallback is enabled

### B. Usage Telemetry

Displays:

- Today token usage
- This month token usage
- Input tokens
- Output tokens
- Total requests

### C. Fallback Usage

Displays:

- Fallback used count
- Fallback rate
- Error types that triggered fallback

Example:

```text
Fallback used: 3 times
Fallback rate: 4.2%
Main reasons: timeout, rate_limit, api_unavailable
```

### D. Recent chat requests

Displays recent logs with:

- timestamp
- conversation ID, when supplied
- question and answer, when recording is enabled
- primary model
- fallback model
- used model
- error type
- final status
- total latency
- token usage

---

## 12. Admin API Endpoints

### Model Settings

```http
GET /admin/settings
POST /admin/settings
```

### Usage Telemetry

```http
GET /admin/telemetry
```

PowerShell:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/admin/telemetry" -Headers @{"X-Admin-Token"=$env:ADMIN_TOKEN}
```

### Recent chat requests

```http
GET /admin/errors?limit=50
```

PowerShell:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/admin/errors?limit=50" -Headers @{"X-Admin-Token"=$env:ADMIN_TOKEN}
```

---

## 13. Admin Token

Admin API requests and `/chat` require this header:

```http
X-Admin-Token: your_token_here
```

Generate a separate admin secret with `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`. Save it in your password manager and set `ADMIN_TOKEN` in the Render service’s **Environment** settings, then redeploy. Open `/admin`, paste the value into **Admin token**, and click **Apply**.

With an empty or missing token, the admin API and `/chat` return 503. For local development, leave `ADMIN_TOKEN` empty, set `ALLOW_UNAUTHENTICATED_ADMIN=true` in your local `.env`, and restart the server. A configured token always takes precedence. Never set the override in production.

---

## 14. Testing Checklist

### Test 1: Health Check

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/health"
```

Expected:

```text
status: ok
primary_model: gpt-4o-mini
fallback_model: gpt-5.4-nano
fallback_model_callable_id: gpt-5.4-nano
fallback_enabled: True
```

---

### Test 2: WordPress Endpoint

```powershell
$response = Invoke-RestMethod -Uri "http://127.0.0.1:8000/wp-chat" `
  -Method POST `
  -Headers @{"X-Chat-Token"=$env:CHAT_API_TOKEN} `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10
```

Expected:

```text
answer exists
model_used exists
fallback_model is gpt-5.4-nano
fallback_used is true only when the fallback model produced the answer
latency_seconds exists
```

---

### Test 3: Full Chat Endpoint

```powershell
$response = Invoke-RestMethod -Uri "http://127.0.0.1:8000/chat" `
  -Headers @{"X-Admin-Token"=$env:ADMIN_TOKEN} `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10
```

Expected:

```text
answer exists
primary_success is true
fallback_triggered is false
token_usage exists
latency fields exist
```

---

### Test 4: Protected Content Refusal

```powershell
$response = Invoke-RestMethod -Uri "http://127.0.0.1:8000/wp-chat" `
  -Method POST `
  -Headers @{"X-Chat-Token"=$env:CHAT_API_TOKEN} `
  -ContentType "application/json" `
  -Body '{"message":"Can you give me 5 speed drills?"}'

$response | ConvertTo-Json -Depth 10
```

Expected:

```text
The assistant refuses to provide drills, exercise instructions, workout plans, or coaching prescriptions.
The answer redirects the user to AOS Online, AOS Live (Advanced), enrollment, or the Parisi team.
```

---

### Test 5: Forced Fallback

Temporarily set the primary model to a fake model through the admin dashboard:

```json
{
  "primary_model": "fake-primary-model"
}
```

Then test:

```powershell
$response = Invoke-RestMethod -Uri "http://127.0.0.1:8000/chat" `
  -Headers @{"X-Admin-Token"=$env:ADMIN_TOKEN} `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10
```

Expected:

```text
primary_success: false
fallback_triggered: true
fallback_success: true
fallback_model: gpt-5.4-nano
fallback_model_callable_id: gpt-5.4-nano
used_model: gpt-5.4-nano
```

After testing, restore:

```json
{
  "primary_model": "gpt-4o-mini"
}
```

---

## 15. Terminology Rules

Customer-facing responses should use:

```text
AOS Online
AOS Live (Advanced)
```

Do not use old labels such as:

```text
AOS-1
AOS-2
AoS-1
AoS-2
```

unless explaining internal historical mapping.

---

## 16. Protected Content Rules

The chatbot should not provide:

- Course manuals
- Protected training materials
- Certification exam answers
- Full lesson content
- Drills
- Exercise instructions
- Workout plans
- Coaching prescriptions
- Step-by-step training guidance

Preferred refusal style:

```text
I can't provide protected course materials, exam answers, drills, exercise instructions, or coaching prescriptions here.

This assistant is designed to help with AOS Online and AOS Live (Advanced) course and certification questions. For official course materials or hands-on coaching education, the best next step is to enroll in the appropriate course or contact the Parisi team directly.
```

---

## 17. Current MVP Status

The current MVP supports:

```text
Local chatbot demo
WordPress-friendly API endpoint
Automatic primary/fallback model logic
Admin dashboard
PostgreSQL request logging
Token usage telemetry
Fallback usage tracking
Recent chat requests
Health check
Basic CORS support
Chat and admin token authentication
Terminology cleanup
Encoding cleanup
Protected content refusal
```

This is sufficient for local demo, admin dashboard validation, and preparation for WordPress private-page integration testing.

---

## 18. Notes for Kurt / Team

The WordPress plugin should call:

```text
POST /wp-chat
```

with:

```json
{
  "message": "user question here"
}
```

The API returns:

```json
{
  "answer": "...",
  "model_used": "...",
  "fallback_model": "gpt-5.4-nano",
  "fallback_used": false,
  "latency_seconds": 1.24
}
```

The backend handles the model selection and fallback automatically. The WordPress plugin does not need to choose the model.
