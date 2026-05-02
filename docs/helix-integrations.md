---
product_area: integrations
title: Third-Party Integrations
---

# Third-Party Integrations

Helix integrates with popular developer tools for notifications, project management, and cloud deployments.

## Slack

Receive build and deployment notifications in Slack channels.

**Setup:**
1. **Organization Settings → Integrations → Slack → Connect**
2. Authorize Helix in your Slack workspace
3. Choose default channels for build events
4. Override per-repository at **Repository Settings → Integrations → Slack**

**Notification events**: build started, build passed, build failed, deployment succeeded, deployment failed, PR merged.

## GitHub / GitLab Mirror

Mirror a Helix repository to or from GitHub/GitLab:
1. **Repository Settings → Integrations → Mirror**
2. Select direction: push (Helix → remote) or pull (remote → Helix)
3. Enter the remote URL and credentials (deploy key or personal access token)
4. Set sync frequency (on push or scheduled hourly/daily)

## Jira

Link Helix builds and deployments to Jira issues:
1. **Organization Settings → Integrations → Jira**
2. Enter your Jira instance URL and API token
3. Helix parses commit messages for issue keys (e.g. `PROJ-123`) and posts build status as a Jira comment

## PagerDuty

Trigger PagerDuty incidents on build or deployment failures:
1. **Organization Settings → Integrations → PagerDuty**
2. Enter your PagerDuty routing key
3. Choose which events trigger alerts (failed builds on `main`, failed production deployments, etc.)

## AWS CodeDeploy

Deploy build artifacts to AWS:
1. **Repository Settings → Integrations → AWS → CodeDeploy**
2. Enter AWS IAM role ARN with CodeDeploy permissions
3. Configure application name and deployment group
4. Add a deploy stage to `.helix/pipeline.yml`:

```yaml
- name: deploy-aws
  integration: aws-codedeploy
  config:
    application: myapp
    deployment_group: production
    artifact: dist/app.zip
```

## Datadog

Send build metrics and traces to Datadog:
1. **Organization Settings → Integrations → Datadog**
2. Enter your Datadog API key
3. Build durations, success rates, and deployment frequency appear in Datadog under `helix.*` metrics

## Custom Integrations via Webhooks

For any tool not listed here, use [Webhooks](helix-webhooks.md) to build a custom integration. Helix's webhook payloads are documented in the Webhooks guide.
