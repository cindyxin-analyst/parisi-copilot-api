# Render MVP Deployment Guide

**Deployment Status: PASS**

Public API Base URL: `https://parisi-copilot-api.onrender.com`

## A. Prerequisites

- GitHub repository pushed
- Render account
- OpenAI API key (store it in Render, never in Git)
- Required application, configuration, dependency, and knowledge files present

## B. Render service settings

| Setting | Value |
|---|---|
| Service type | Web Service |
| Runtime | Python 3 |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `uvicorn app:app --host 0.0.0.0 --port $PORT` |
| Health Check Path | `/health` |

Connect the GitHub repository, choose the deployment branch, and use the repository root as the service root.

## C. Render environment variables

```text
OPENAI_API_KEY
PRIMARY_MODEL
FALLBACK_MODEL
FALLBACK_MODEL_CALLABLE_ID
MODEL_TIMEOUT_SECONDS
FALLBACK_ENABLED
CHAT_ALLOWED_ORIGINS
CHAT_API_TOKEN
ADMIN_TOKEN
KNOWLEDGE_FILE
TRUST_PROXY_HEADERS=true
TRUSTED_PROXY_HOPS=1
CHAT_RATE_LIMIT_PER_MINUTE=15
CHAT_TOKEN_RATE_LIMIT_PER_MINUTE=300
PRIMARY_MAX_OUTPUT_TOKENS=600
FALLBACK_MAX_OUTPUT_TOKENS=1500
```

`TRUST_PROXY_HEADERS=true` is required on Render: without it every visitor
shares the proxy's IP and therefore a single rate-limit bucket. After the first
deploy, confirm the hop count by checking that two different networks are
limited independently.

Use `.env.example` as the non-secret template. Set `CHAT_ALLOWED_ORIGINS` to the exact production WordPress origins. If tokens are configured, add `X-Chat-Token` or `X-Admin-Token` to the corresponding test request.

## D. Post-deploy test commands

```powershell
Invoke-RestMethod -Uri "https://parisi-copilot-api.onrender.com/health"

$response = Invoke-RestMethod -Uri "https://parisi-copilot-api.onrender.com/wp-chat" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10

$response = Invoke-RestMethod -Uri "https://parisi-copilot-api.onrender.com/chat" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10
```

Complete test harness:

```powershell
.\scripts\test_api_endpoints.ps1 `
  -BaseUrl "https://parisi-copilot-api.onrender.com" `
  -ChatToken "YOUR_CHAT_TOKEN" `
  -AdminToken "YOUR_ADMIN_TOKEN"
```

## E. WordPress plugin endpoint

Recommended endpoint:

```text
https://parisi-copilot-api.onrender.com/wp-chat
```

Request:

```json
{
  "message": "What is AOS Live (Advanced)?"
}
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

Final WordPress plugin configuration:

| Setting | Value |
|---|---|
| API URL | `https://parisi-copilot-api.onrender.com/wp-chat` |
| Method | `POST` |
| Content-Type | `application/json` |
| Response field | `answer` |

Request body:

```json
{
  "message": "{{user_message}}"
}
```

## F. Admin dashboard

```text
https://parisi-copilot-api.onrender.com/admin
```

The dashboard data requests require `X-Admin-Token` when `ADMIN_TOKEN` is configured.

## G. Notes

- Localhost URLs such as `http://127.0.0.1:8000` cannot be used by WordPress after deployment.
- WordPress must call the public Render HTTPS URL.
- For the MVP, SQLite logging is acceptable on a single instance.
- Render's default filesystem is ephemeral. Use a persistent disk if logs must survive deploys and restarts.
- For production or horizontal scaling, consider PostgreSQL for long-term logs.
- Model fallback remains automatic and backend-only; WordPress should not select a model.
