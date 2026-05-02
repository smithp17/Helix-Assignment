---
product_area: deployments
title: Environments
---

# Environments

Environments represent deployment targets (e.g., `staging`, `production`) and let you apply protection rules and environment-specific secrets.

## Creating an Environment

1. Go to **Repository Settings → Environments → New environment**
2. Enter a name (e.g. `production`)
3. Configure protection rules (optional)
4. Add environment secrets

## Protection Rules

### Required Reviewers

Require up to 6 reviewers to approve a deployment before it proceeds:
- Deployments pause until the required number of approvals are received
- Reviewers receive an email and in-app notification
- Any reviewer can reject to cancel the deployment

### Wait Timer

Add a delay (0–43,200 minutes) before a deployment starts. Useful for canary releases or change-window enforcement.

### Branch Policies

Restrict which branches can deploy to this environment:
- **All branches**: any branch can deploy
- **Protected branches only**: only branches with branch protection rules
- **Selected branches**: specify patterns (e.g. `main`, `release/*`)

## Environment Secrets

Secrets scoped to an environment override repository secrets of the same name when deploying to that environment:

1. **Repository Settings → Environments → [name] → Add secret**
2. Name and value (same rules as repository secrets)

## Deployment History

Each environment shows a deployment history with:
- Commit SHA and message
- Deployer (user or automated)
- Start time and duration
- Status (success, failed, in-progress)

## Deployment Variables (non-secret)

Environment variables that are not sensitive can be stored as **Variables** (visible in logs):
- **Repository Settings → Environments → [name] → Add variable**

## Example Pipeline Integration

```yaml
pipeline:
  stages:
    - name: deploy-staging
      environment: staging
      commands:
        - ./deploy.sh

    - name: deploy-production
      environment: production
      requires_approval: true
      commands:
        - ./deploy.sh
```

When a step specifies `environment: production`, the protection rules for that environment are enforced automatically.
