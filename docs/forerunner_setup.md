# Connect Forerunner AI Live Chat to the production API

## 1. Prepare the new Render service

Generate a production chat token once and save the output in your password manager.

```sh
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

The command prints a random value. In the new Render service’s **Environment** settings, set `CHAT_API_TOKEN` to that value and deploy. Copy the new service’s HTTPS URL and check that `/health` reports `ok`.

## 2. Configure Forerunner in WordPress

Record the current endpoint, auth type and field mappings so you can restore the test chat if needed. In WordPress admin, open **Forerunner AI Live Chat** settings. The labels below are from version 2.9.1. Proxy limits are available starting in 2.9.0.

| Section | Field | Value |
|---|---|---|
| Webhook Connection | Endpoint URL | The new Render HTTPS URL followed by `/wp-chat` |
| Authentication | Auth Type | **API Key Header** |
| Authentication | Header Name | `X-Chat-Token` |
| Authentication | API Key | The exact production `CHAT_API_TOKEN` value, without quotes or a prefix |
| Request & Response Mapping | Request Field | `message` |
| Request & Response Mapping | Response Field | `answer` |
| Performance | Webhook Proxy Limits | **20** messages per visitor per minute and **300** per IP per minute |

Save the settings. Selecting **API Key Header** automatically sends widget messages through the WordPress proxy. WordPress adds the header when it forwards the message to Render. A limit of zero disables its corresponding check.

## 3. Verify the test page

Reload the WordPress test page, open the browser’s **Network** panel, and send “What is AOS Online?” Confirm the widget displays a course answer and the chat POST returns HTTP 200 from the WordPress REST route `forerunner-ai/v1/webhook`. The production token stays on the WordPress server.

If you see a direct POST to Render, recheck the saved auth type and reload the page. For HTTP 401, check the header name and compare the WordPress API Key with the token on the new Render service. If the limits are missing or the proxy still fails, restore the previous endpoint and its matching auth and mapping settings while investigating.

[Forerunner plugin and changelog](https://wordpress.org/plugins/forerunner-ai-live-chat/#developers) · [Forerunner 2.9.1 settings and proxy source](https://plugins.svn.wordpress.org/forerunner-ai-live-chat/tags/2.9.1/forerunner-ai-live-chat.php)
