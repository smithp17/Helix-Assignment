---
product_area: api
title: API Reference
---

# Helix API Reference

The Helix REST API lets you automate repository management, trigger builds, and query resources programmatically.

## Base URL

```
https://api.helix.dev/v1
```

## Authentication

All API requests require a Bearer token:

```
Authorization: Bearer <your-personal-access-token>
```

Generate tokens at **User Settings → Developer → Personal Access Tokens**.

## Rate Limits

| Plan | Requests/hour |
|---|---|
| Free | 1,000 |
| Pro | 10,000 |
| Enterprise | 100,000 |

Rate limit headers are returned on every response:
- `X-RateLimit-Limit`: maximum requests per hour
- `X-RateLimit-Remaining`: remaining requests this hour
- `X-RateLimit-Reset`: Unix timestamp when the limit resets

## Core Endpoints

### Repositories

```
GET    /repos/{owner}/{repo}           # Get repository details
POST   /repos                          # Create repository
DELETE /repos/{owner}/{repo}           # Delete repository
GET    /repos/{owner}/{repo}/builds    # List builds
```

### Builds

```
GET    /repos/{owner}/{repo}/builds/{build_id}   # Get build
POST   /repos/{owner}/{repo}/builds/{build_id}/cancel
POST   /repos/{owner}/{repo}/builds/{build_id}/rerun
GET    /repos/{owner}/{repo}/builds/{build_id}/logs
```

### Deploy Keys

```
GET    /repos/{owner}/{repo}/keys           # List deploy keys
POST   /repos/{owner}/{repo}/keys           # Add deploy key
DELETE /repos/{owner}/{repo}/keys/{key_id}  # Delete deploy key
```

### Secrets

```
GET    /repos/{owner}/{repo}/secrets          # List secret names
PUT    /repos/{owner}/{repo}/secrets/{name}   # Create or update secret
DELETE /repos/{owner}/{repo}/secrets/{name}   # Delete secret
```

### Organizations

```
GET    /orgs/{org}              # Get organization
GET    /orgs/{org}/members      # List members
POST   /orgs/{org}/invitations  # Invite member
DELETE /orgs/{org}/members/{username}
```

## Pagination

List endpoints return paginated results:
- `?page=1&per_page=30` (max per_page: 100)
- `Link` header contains `rel="next"` and `rel="last"` URLs

## Error Codes

| HTTP Status | Code | Meaning |
|---|---|---|
| 400 | `validation_error` | Request body failed validation |
| 401 | `unauthorized` | Missing or invalid token |
| 403 | `forbidden` | Token lacks required permission |
| 404 | `not_found` | Resource does not exist |
| 409 | `conflict` | Resource already exists |
| 422 | `unprocessable` | Semantic validation error |
| 429 | `rate_limited` | Too many requests |
| 500 | `internal_error` | Helix server error |

## Webhooks API

```
GET    /repos/{owner}/{repo}/hooks          # List webhooks
POST   /repos/{owner}/{repo}/hooks          # Create webhook
PATCH  /repos/{owner}/{repo}/hooks/{id}     # Update webhook
DELETE /repos/{owner}/{repo}/hooks/{id}     # Delete webhook
POST   /repos/{owner}/{repo}/hooks/{id}/deliveries/{delivery_id}/redelivery
```
