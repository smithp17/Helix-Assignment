---
product_area: ci
title: Builds
---

# Builds

The Helix build system runs your CI/CD pipelines on every push, pull request, or manual trigger.

## Build Lifecycle

A build transitions through these states:

| State | Description |
|---|---|
| `queued` | Build is waiting for a runner |
| `running` | Build is actively executing |
| `success` | All steps passed |
| `failed` | One or more steps returned non-zero exit code |
| `cancelled` | Manually cancelled or superseded |
| `timed_out` | Exceeded the build timeout (default 60 min) |

## Viewing Recent Builds

From the **Builds** tab, you can:
- Filter by branch, status, or trigger type
- View logs for each step in real time
- Download build artifacts
- Re-run a failed build

## Build Configuration

Builds are configured in `.helix/pipeline.yml` at the repository root:

```yaml
pipeline:
  timeout: 30m
  stages:
    - name: test
      image: python:3.11
      commands:
        - pip install -r requirements.txt
        - pytest -q
    - name: build
      image: docker:latest
      commands:
        - docker build -t myapp:$HELIX_COMMIT_SHA .
```

## Environment Variables in Builds

Helix injects these variables automatically:

| Variable | Value |
|---|---|
| `HELIX_COMMIT_SHA` | Full commit SHA |
| `HELIX_BRANCH` | Current branch name |
| `HELIX_BUILD_ID` | Unique build identifier |
| `HELIX_REPO` | `owner/repo` slug |
| `HELIX_TRIGGER` | `push`, `pr`, or `manual` |

## Re-running Builds

To re-run a failed build:
1. Open the failed build
2. Click **Re-run** (top right)
3. Choose **Re-run failed steps** or **Re-run all steps**

## Cancelling a Build

Click **Cancel** on any running or queued build. Cancellation is immediate; partial artifacts are discarded.

## Build Artifacts

Upload artifacts from a build step:
```yaml
- name: test
  commands:
    - pytest --junit-xml=report.xml
  artifacts:
    - report.xml
    - coverage/
```

Artifacts are retained for 30 days on free plans, 90 days on Pro, and 365 days on Enterprise.

## Debugging Failed Builds

1. Click the failed build to open the log view
2. Jump directly to the failed step (red indicator)
3. Expand log lines to see the full error output
4. Use **SSH into build** (Pro/Enterprise) to interactively debug

## Plan Limits

| Plan | Concurrent builds | Build minutes/month |
|---|---|---|
| Free | 1 | 2,000 |
| Pro | 5 | 20,000 |
| Enterprise | Unlimited | Unlimited |
