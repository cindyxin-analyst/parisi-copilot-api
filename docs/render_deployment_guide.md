# Render MVP Deployment Guide

Replace `<new-service>` below with the production Render service name.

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
PRIMARY_MAX_OUTPUT_TOKENS=600
FALLBACK_MAX_OUTPUT_TOKENS=1500
```

Run the generator twice to create two independent secrets. Save both in your password manager.

```sh
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

| Render Environment setting | Who uses the same value |
|---|---|
| `CHAT_API_TOKEN` | Enter it in Forerunner’s **API Key** field with header name `X-Chat-Token`. WordPress sends it server-side. |
| `ADMIN_TOKEN` | Share it with the client through a password manager for access to the admin dashboard. |

Leave `ALLOW_UNAUTHENTICATED_ADMIN` unset on Render. Save the environment changes and deploy.

## D. Post-deploy test commands

For authenticated checks, set the matching token in the shell running PowerShell.

```powershell
Invoke-RestMethod -Uri "https://<new-service>.onrender.com/health"

$response = Invoke-RestMethod -Uri "https://<new-service>.onrender.com/wp-chat" `
  -Method POST `
  -Headers @{"X-Chat-Token"=$env:CHAT_API_TOKEN} `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10

$response = Invoke-RestMethod -Uri "https://<new-service>.onrender.com/chat" `
  -Method POST `
  -Headers @{"X-Admin-Token"=$env:ADMIN_TOKEN} `
  -ContentType "application/json" `
  -Body '{"message":"What is AOS Live (Advanced)?"}'

$response | ConvertTo-Json -Depth 10
```

Complete test harness:

```powershell
.\scripts\test_api_endpoints.ps1 `
  -BaseUrl "https://<new-service>.onrender.com" `
  -ChatToken "YOUR_CHAT_TOKEN" `
  -AdminToken "YOUR_ADMIN_TOKEN"
```

## E. WordPress plugin endpoint

Follow the [Forerunner setup guide](forerunner_setup.md) to connect WordPress to the new service and verify the test page.

## F. Admin dashboard

```text
https://<new-service>.onrender.com/admin
```

Paste the admin secret into **Admin token**, click **Apply**, and confirm settings and telemetry load. Refreshing the page clears the token. The dashboard data requests require `X-Admin-Token` on Render. Without a configured `ADMIN_TOKEN`, the admin API and `/chat` return 503.

## G. Notes

- Localhost URLs such as `http://127.0.0.1:8000` cannot be used by WordPress after deployment.
- WordPress must call the public Render HTTPS URL.
- For the MVP, SQLite logging is acceptable on a single instance.
- Render's default filesystem is ephemeral. Use a persistent disk if logs must survive deploys and restarts.
- For production or horizontal scaling, consider PostgreSQL for long-term logs.
- Model fallback remains automatic and backend-only; WordPress should not select a model.
