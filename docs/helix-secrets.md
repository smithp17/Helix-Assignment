---
product_area: security
title: Secrets Management
---

# Secrets Management

Helix Secrets lets you store encrypted key-value pairs that are injected as environment variables into your builds and deployments.

## Creating a Secret

**Repository secret:**
1. **Repository Settings → Secrets → New secret**
2. Name: use UPPER_SNAKE_CASE (e.g. `DATABASE_URL`)
3. Value: paste the secret value
4. Click **Add secret**

**Organization secret** (available to multiple repos):
1. **Organization Settings → Secrets → New secret**
2. Name, value, then choose repository scope (All / Selected)

## Using Secrets in Builds

Secrets are automatically available as environment variables:

```yaml
pipeline:
  stages:
    - name: deploy
      commands:
        - echo "Deploying to $ENVIRONMENT"
        - ./deploy.sh
      env:
        ENVIRONMENT: production
        # DATABASE_URL is injected automatically from secrets
```

Helix **never** prints secret values in build logs. Any output matching a secret value is masked with `***`.

## Rotating a Secret

1. Go to the secret's settings page
2. Click **Update**
3. Enter the new value and save
4. The next build run automatically uses the updated value
5. A `secret.rotated` webhook event is fired

## Deleting a Secret

Click **Delete** on the secret. Running builds that already loaded the secret value are unaffected; future builds will not have the variable.

## Secret Precedence

When the same secret name exists at multiple scopes, the most specific scope wins:

1. Build-level override (inline env in pipeline.yml)
2. Repository secret
3. Organization secret
4. Environment secret (see Environments docs)

## Encryption

All secrets are encrypted at rest using AES-256-GCM. Keys are managed by Helix's key management service and rotated annually. Secrets are decrypted only at build runtime and are never stored in plaintext.

## Secret Scanning

Helix scans all pushes for accidentally committed secrets using pattern matching for common credential formats (API keys, private keys, connection strings). A push containing a detected secret is rejected with an explanation.

To allowlist a false positive, add it to `.helix/secret-scanning-allowlist.txt`.

## Audit Trail

Every secret creation, update, deletion, and access event is recorded in the audit log under `event:secret.*`.
