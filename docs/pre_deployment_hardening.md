# Pre-deployment hardening: running change log

Branches: `bounded-usage` (merged in #10, §1–7), `remember-conversation`
(merged in #12, §8), and `fix/knowledge-validation-and-chat-503` (merged in #13, §9).
Sections 10 and 11 cover admin authentication and PostgreSQL persistence.
Updated as work lands; one entry per change, newest
commits at the bottom of each section.

| Commit | Summary |
|---|---|
| `5ca8bf2` | Bound public chat usage and disable content logging by default |
| `59530ea` | Harden public chat API and clean up before deployment |
| `9c4f9c2` | Raise model timeout to 20s and SDK retries to one |
| `ca7a07b` | Accept optional conversation history on `/wp-chat` |
| `85ea341` | Harden chat history against guardrail bypass and cost growth |
| `cc5fc2a` | Validate the course brief and return HTTP 503 for WordPress chat outages |
| `a4059c4` | Validate the brief at import and set `fallback_used` only when the fallback answers |

---

## 1. Usage limits

| Change | Why | Where | Commit |
|---|---|---|---|
| Messages limited to 1,500 characters, request bodies to 32 KiB | Stops oversized prompts that cost tokens and slow answers | `ChatRequest`, `CompatibleChatRequest`, `ChatBodyLimitMiddleware` in `app.py` | `5ca8bf2` |
| Output capped: 600 tokens (primary), 1,500 (fallback); capped answers trimmed to last full sentence; empty answer counts as a model failure and triggers the fallback | A long answer could outlast the timeout on both models | `call_openai_model` | `59530ea` |

The WordPress routes require a shared chat token by default. Forerunner's
server-side webhook proxy handles per-visitor and per-IP limits.

## 2. Model calls

| Change | Why | Commit |
|---|---|---|
| Timeout restored to 20s (`config/settings.json`, `storage.py` defaults, env templates) | Allow more time for model responses | `9c4f9c2` |
| OpenAI SDK retries set to one (`max_retries=1`) | Retry transient failures once before the fallback | `9c4f9c2` |
| Fallback standardized on `gpt-5.4-nano` (README previously said `gpt-5-nano`) | Both IDs exist on OpenAI; the admin form already enforced `gpt-5.4-nano` | `59530ea` |

Primary model is unchanged: `gpt-4o-mini`.

With a 20-second timeout and one SDK retry per model, a request can exceed
Forerunner's 30-second widget timeout, especially if the fallback is needed.
Existing saved admin settings can override the 20-second default.

## 3. API surface and security

| Change | Why | Commit |
|---|---|---|
| `/chat` requires `X-Admin-Token` and is hidden from `/openapi.json` | It returned raw OpenAI error text, model IDs and token usage to the public. `/wp-chat` is the production route | `59530ea` |
| CORS `allow_credentials` set to `False` | Auth uses headers, not cookies | `59530ea` |
| Admin and chat tokens compared in constant time | Prevents timing-based guessing | `59530ea` |

## 4. Escalation routing (guardrails)

| Change | Why | Commit |
|---|---|---|
| Keywords matched as whole words (plus plural `-s`/`-es` and listed inflections such as *cancelled*, *renewal*) | Substring matching misrouted normal questions: "update" matched "date", "promotion" matched "promo", "exercise science" was refused as a drill request, "cheat sheet" as exam cheating | `59530ea` |

Verified: routing and answer text for all 107 regression questions are identical
before and after; only the four false positives above changed.

A question such as “I’m a gym owner. Can I get a refund?” now gets the refund
reply and is flagged for human follow-up. The change is narrow: only a refund
or cancellation request overrides the sales replies (sign-up, gym-owner
recommendation and why-choose-Parisi). The override selects the refund reply
directly, so “I’m a gym owner. Can I get a refund for my gym?” also gets refund
guidance even though “my gym” matches the hosting rule. Both requests are
logged as `human_escalation` with `needs_human=True`.
Regression case `REG-108` covers the refund request and `REG-104` covers a gym
owner asking for a course recommendation.

## 5. Logging and privacy

| Change | Why | Commit |
|---|---|---|
| Visitor questions and answers no longer logged by default (`LOG_MESSAGE_CONTENT=true` to opt in) | Privacy; existing logs are not removed | `5ca8bf2` |
| `error_message` kept in logs even when content logging is off | It is OpenAI's error text, not visitor content, and the only clue to why a model failed | `59530ea` |
| A logging failure no longer fails the chat request | The answer is already generated and paid for | `59530ea` |
| Real environment variables now take precedence over `.env` | `override=True` let a stale `.env` silently beat values set on Render or in the shell | `59530ea` |

## 6. Dependencies and cleanup

| Change | Commit |
|---|---|
| Direct dependencies pinned in `requirements.txt` (not a full freeze, which would pin `uvloop` and break Windows installs) | `59530ea` |
| Removed unused `prompts.py`, `providers/`, `upload_knowledge.py` | `59530ea` |
| Admin dashboard rendering deduplicated into `renderTelemetryAndLogs()` | `59530ea` |
| `index.html` (local test page) now calls `/wp-chat`; API URL derived from where the page is served, overridable with `?api=` | `59530ea` |
| Both regression scripts (Python and PowerShell) send `X-Admin-Token` / `X-Chat-Token` from the environment | `59530ea` |
| Unused env vars (`MODEL_TEMPERATURE`, `MODEL_MAX_OUTPUT_TOKENS`) replaced with the real output-cap settings | `59530ea` |

## 7. New and changed configuration

| Variable | Default | Notes |
|---|---|---|
| `LOG_MESSAGE_CONTENT` | `false` | Opt in to logging visitor content |
| `PRIMARY_MAX_OUTPUT_TOKENS` / `FALLBACK_MAX_OUTPUT_TOKENS` | `600` / `1500` | |
| `timeout_seconds` (settings) | `20` | Existing saved settings may override this default |

## 8. Conversation history

| Change | Why | Commit |
|---|---|---|
| `/wp-chat` accepts optional `history` with up to six previous `user` or `assistant` messages, each limited to 3,000 characters | Gives the model context for follow-up questions while preserving single-message requests and the 32 KiB body limit | `ca7a07b` |
| The primary and fallback model calls receive the supplied history; previous answers are identified as untrusted context, not verified facts | Keeps context available if the primary model fails | `ca7a07b` |
| The local `index.html` demo sends the last three turns the model answered, skipping error text and scripted replies | Allows the history contract to be exercised locally | `ca7a07b`, `85ea341` |
| History is dropped when any item matches the exam-answer, prompt-injection or protected-material guardrails | A blocked request cannot reach the model by being placed in an earlier turn | `85ea341` |
| Each item is trimmed to 1,500 characters and only the newest items within 4,500 characters in total are kept | Keeps per-request token cost bounded, on both the primary and fallback calls | `85ea341` |
| The prompt says assistant turns may have been altered and that facts come only from the course information | Lowers the risk of the model repeating a forged "earlier answer" | `85ea341` |
| `/wp-chat-compatible` and the admin `/chat` route accept and pass `history` | Avoids silently dropping it, and lets admins replay a conversation | `85ea341` |
| Chat logs record `history_count`, plus `history_sha256` only when `LOG_MESSAGE_CONTENT` is on (JSONL and SQLite); JSONL also records how many items were sent and why history was dropped | Answers shaped by history can be traced without storing its text | `85ea341` |

The current Forerunner widget calls the staging `/wp-chat` endpoint directly
with `message` and `visitorId`, but no history. The API does not use `visitorId`
to retrieve conversations, so the widget remains stateless until it sends
history. Forerunner lists history mapping as a Pro feature; confirm its payload
and configuration, or another WordPress integration, before enabling it.
Forged assistant turns are mitigated by the prompt, not prevented: the API
keeps no conversation state, so it cannot tell a real earlier answer from a
made-up one. The changes have not yet been deployed or verified with a live
model conversation.

## 9. Knowledge file validation and chat outages

| Condition | API behavior |
|---|---|
| The approved brief is missing, unreadable, invalid UTF-8, or blank at startup | The app validates `KNOWLEDGE_FILE` at import and again at FastAPI lifespan startup. An invalid brief stops startup even when lifespan events are disabled. |
| The brief becomes unusable while the API is running | `/health` and WordPress questions that need the brief return 503. Chat logs record `KnowledgeFileError` and neither model is called. Restoring the brief restores service without a restart. |
| All enabled model calls fail | `/wp-chat` and `/wp-chat-compatible` return 503 with the usual JSON fields and a Parisi contact message. Provider errors are recorded in the logs. |
| The fallback answers, or a scripted reply handles the question | The WordPress endpoints return 200. |

For questions that need the brief, the API builds the prompt once and reuses it
if it calls the fallback. In WordPress responses, `fallback_used` is true only
when the fallback supplied the answer. It is false even if both models failed.
Both routes document their 503 response in OpenAPI. The contact message appears
in `answer` and, on `/wp-chat-compatible`, also in `message`, `text`, and `response`.

The widget calls the API directly. A local check with Forerunner 2.9.1's
response parser confirmed that both `auto` and `answer` select the contact
message from the API's 503 body. The local demo also renders a contact link.
With the WordPress webhook proxy enabled, the proxy replaces the 503 body and
the site must supply its own contact link. [Forerunner outage handling](wordpress_plugin_compatibility.md#forerunner-outage-handling)
After deployment to the new production server, use the test WordPress page
to send “What is AOS Online?” and confirm a 200 with a course answer.
Monitor chat 503s for brief failures and model outages. `/health` checks the brief
without calling a model.

## 10. Admin token enforcement

Previously, omitting `ADMIN_TOKEN` opened the settings API and exposed diagnostic data. The API now returns HTTP 503 when the token is unset or blank. This protects model settings (read and write), telemetry, error logs, and the diagnostic `POST /chat` route. Startup logs warn when the token is missing and identify whether access is disabled or the local override is active.

Local route tests cover all five endpoints. With a configured token, a missing or incorrect `X-Admin-Token` returns 401 and the correct token allows the request (200 for the test inputs). For local development, `ALLOW_UNAUTHENTICATED_ADMIN=true` opens access only when the token is empty; it must never be set in production. The dashboard token entry was also verified manually on a local server.

## 11. PostgreSQL persistence

The `postgres` branch replaces the settings file, SQLite request history and JSONL writer with two PostgreSQL tables. The rollout starts with empty request history. Startup seeds the single settings row once. Dashboard edits survive restarts and redeploys.

Each chat turn contributes one request record. UTC date ranges drive daily and monthly totals. The dashboard can display a conversation ID and, when `LOG_MESSAGE_CONTENT=true`, the recorded question and answer. The ID groups records for review. The client still supplies model context.

Startup requires PostgreSQL. After startup, a connection outage lets chat use the worker’s last known settings. Failed request writes leave a gap in telemetry. Admin data endpoints return 503, while `/health` reports `database: unavailable` and returns 200 if the course brief is healthy.

---

## How to verify

```bash
.venv/bin/python -m unittest discover -s tests
```

Database tests create and remove disposable databases on local PostgreSQL. The test role needs database creation privileges. Tests use mocked model calls, though `app.py` still needs
`OPENAI_API_KEY` set and a readable, nonblank UTF-8 course brief to import. Live checks done during development (local
server, real API):
- `/wp-chat` answers with `gpt-4o-mini`; `gpt-5.4-nano` answers through the same code path
- `/chat` returns 401 without the admin token and 200 with it
- A deliberately long question stays under the output cap (about 5.6s)

After deploying, run the live regression suite:
`ADMIN_TOKEN=... CHAT_API_TOKEN=... python scripts/run_regression_tests.py --base-url <url>`

## Open follow-ups (tracked as GitHub issues)

- **Production chat setup.** Set `CHAT_API_TOKEN` on Render and in Forerunner’s API Key Header settings. Verify a course answer on the WordPress test page.
- **Production admin handoff.** Set a separate `ADMIN_TOKEN` on Render, share it with the client through a password manager, and verify that applying it at `/admin` loads settings and telemetry. [Render deployment guide](render_deployment_guide.md)
- **Production PostgreSQL setup.** Provision Render Postgres, set the web service’s `DATABASE_URL` to its internal URL, and verify a dashboard edit and request record survive a redeploy.
