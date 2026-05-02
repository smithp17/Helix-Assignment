---
product_area: security
title: Deploy Keys
---

# Deploy Keys

Deploy keys are SSH keys that grant read-only or read-write access to a single Helix repository without requiring a personal account.

## Creating a Deploy Key

1. Go to **Repository Settings → Deploy Keys**
2. Click **Add deploy key**
3. Paste your public SSH key (`.pub` file contents)
4. Enter a descriptive title (e.g. `prod-deployer-2025`)
5. Select **Read-only** or **Read-write** access
6. Click **Add key**

## Rotating a Deploy Key

Rotation replaces an existing key without downtime if done in order:

1. Generate a new key pair on your server:
   ```bash
   ssh-keygen -t ed25519 -C "helix-deploy-$(date +%Y%m%d)" -f ~/.ssh/helix_deploy_new
   ```
2. Copy the public key: `cat ~/.ssh/helix_deploy_new.pub`
3. Add the **new** public key via **Repository Settings → Deploy Keys → Add deploy key**
4. Update all services (CI runners, deployment scripts) to use the new private key
5. Verify deployments succeed with the new key
6. Delete the **old** key from the Deploy Keys list
7. Remove the old private key from servers

## Deleting a Deploy Key

Navigate to **Repository Settings → Deploy Keys**, find the key, click **Delete**, and confirm.

## Key Permissions

| Permission | Clone | Pull | Push | Branch create |
|---|---|---|---|---|
| Read-only | ✓ | ✓ | ✗ | ✗ |
| Read-write | ✓ | ✓ | ✓ | ✓ |

## Security Best Practices

- Rotate deploy keys every 90 days or immediately after any suspected compromise
- Use a separate key for each environment (dev, staging, production)
- Store private keys in a secrets manager (Helix Secrets, Vault, AWS SSM)
- Never commit private key files to any repository
- Grant read-only access unless the deployment pipeline requires push access
- Set key expiry reminders in your team calendar

## Auditing Deploy Key Usage

All deploy key activity (clone, pull, push) is recorded in **Repository Settings → Audit Log**. Filter by `event:deploy_key` to view usage.
