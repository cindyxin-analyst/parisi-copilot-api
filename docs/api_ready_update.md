# Update 

**Subject:** WordPress Integration API Live and Ready

The Render deployment is complete, and the API has passed live testing.

Public API Base URL:

```text
https://parisi-copilot-api.onrender.com
```

The recommended WordPress endpoint is:

```text
POST https://parisi-copilot-api.onrender.com/wp-chat
```

The live API includes:

- `/health`
- `/chat`
- `/wp-chat`
- `/wp-chat-compatible`
- `/admin`
- telemetry and recent logs
- protected-content refusal
- automatic backend fallback

The configured fallback model remains `gpt-5.4-nano`.

Request:

```json
{
  "message": "What is AOS Live (Advanced)?"
}
```

Response:

```json
{
  "answer": "...",
  "model_used": "gpt-4o-mini",
  "fallback_model": "gpt-5.4-nano",
  "fallback_used": false,
  "latency_seconds": 1.24
}
```

The flexible `/wp-chat-compatible` adapter is also available for plugins that use `query`, `text`, or `prompt` instead of `message`.

The next step is connecting the WordPress private-page plugin to the recommended public endpoint.
