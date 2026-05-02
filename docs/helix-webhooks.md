---
product_area: integrations
title: Webhooks
---

# Webhooks

Webhooks let external services receive real-time notifications about events in your Helix repositories and organizations.

## Creating a Webhook

1. Go to **Repository Settings → Webhooks** (or **Organization Settings → Webhooks**)
2. Click **Add webhook**
3. Enter the **Payload URL** (your endpoint that accepts POST requests)
4. Set **Content type** to `application/json`
5. Enter a **Secret** for payload verification (highly recommended)
6. Select the events to subscribe to
7. Click **Add webhook**

## Supported Events

| Event | Trigger |
|---|---|
| `push` | Commits pushed to any branch |
| `pull_request` | PR opened, closed, merged, or updated |
| `build.started` | Build begins execution |
| `build.completed` | Build finishes (any status) |
| `build.failed` | Build fails |
| `deploy.started` | Deployment begins |
| `deploy.completed` | Deployment finishes |
| `member.added` | User added to org/repo |
| `secret.rotated` | A secret was rotated |

## Payload Format

All webhook payloads are JSON with this envelope:

```json
{
  "event": "build.failed",
  "timestamp": "2025-04-15T10:23:00Z",
  "delivery_id": "uuid-here",
  "repository": { "id": "repo_123", "name": "myapp" },
  "sender": { "user_id": "usr_abc", "username": "alice" },
  "payload": { /* event-specific data */ }
}
```

## Verifying Webhook Signatures

Helix signs every payload with HMAC-SHA256 using your secret:

```python
import hmac, hashlib

def verify(secret: str, payload: bytes, signature_header: str) -> bool:
    expected = "sha256=" + hmac.new(
        secret.encode(), payload, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header)
```

The signature is in the `X-Helix-Signature-256` header.

## Retries

Helix retries failed deliveries (non-2xx response or timeout) with exponential backoff:
- Retry 1: 5 seconds
- Retry 2: 30 seconds
- Retry 3: 5 minutes
- Retry 4: 30 minutes
- Retry 5: 2 hours

After 5 failures the webhook is **disabled** and you receive an email notification.

## Viewing Delivery History

Go to **Settings → Webhooks → [webhook name] → Recent Deliveries** to see the last 50 deliveries with full request/response payloads.

## Re-delivering a Payload

Click **Redeliver** on any delivery in the history to resend that exact payload.
