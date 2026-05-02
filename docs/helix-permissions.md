---
product_area: admin
title: Permissions and RBAC
---

# Permissions and RBAC

Helix uses role-based access control (RBAC) at both the repository and organization level.

## Repository Roles

| Role | Read | Write | Admin |
|---|---|---|---|
| **Read** | ✓ | ✗ | ✗ |
| **Triage** | ✓ | Issues/PRs only | ✗ |
| **Write** | ✓ | ✓ | ✗ |
| **Maintain** | ✓ | ✓ | Partial |
| **Admin** | ✓ | ✓ | ✓ |

### Role Capabilities

**Read**: Clone, pull, view builds and artifacts.

**Triage**: Read + create/edit/close issues and pull requests, but cannot push code.

**Write**: Triage + push to non-protected branches, create branches, manage secrets they create.

**Maintain**: Write + manage branches, environments, webhooks. Cannot change repo settings or manage collaborators.

**Admin**: Full control — manage settings, collaborators, protected branches, deploy keys, and can delete the repository.

## Granting Repository Access

1. **Repository Settings → Collaborators → Add people**
2. Enter username or email
3. Select a role
4. Send invitation (they must accept)

For organizations, grant access through **Teams** instead of individual collaborators.

## Branch Protection Rules

Protect branches from force-pushes and require checks before merging:

1. **Repository Settings → Branches → Add rule**
2. Enter a branch name pattern (e.g. `main`, `release/*`)
3. Configure:
   - Require pull request reviews (min 1–6 reviewers)
   - Require status checks to pass (select which CI jobs)
   - Require branches to be up to date before merging
   - Restrict who can push (only Admins, or specific users/teams)
   - Require signed commits

## Organization-Level Permissions

Set a baseline permission for all organization members:

- **Organization Settings → Member privileges → Base permissions**
- Options: None, Read, Write, Admin
- This is the floor for all repositories in the org; individual repo roles can only increase above this floor

## Fine-Grained Permissions (Enterprise)

Enterprise plans support custom roles:
1. **Organization Settings → Roles → Create role**
2. Choose a base role
3. Enable/disable specific permissions (e.g. "can manage secrets" without "can delete repo")
4. Assign to teams or individuals

## Permission Inheritance

```
Organization owner
  └─ Organization admin
       └─ Team maintainer
            └─ Team member
                 └─ Repository collaborator (direct)
```

The highest role across all assignment paths is effective.

## Viewing Effective Permissions

Any admin can check a user's effective permissions:
- **Repository Settings → Collaborators → [username] → Effective permissions**
