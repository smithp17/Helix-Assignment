---
product_area: admin
title: Organizations
---

# Organizations

Organizations are shared accounts that allow teams to collaborate across many repositories simultaneously.

## Creating an Organization

1. Click your avatar → **New Organization**
2. Choose a unique slug (e.g. `acme-corp`) — this cannot be changed later
3. Select a billing plan
4. Invite initial members

## Organization Roles

| Role | Permissions |
|---|---|
| **Owner** | Full admin: billing, delete org, manage all members |
| **Admin** | Manage members, repos, and settings; cannot delete org |
| **Member** | Access repositories per team membership |
| **Billing Manager** | View and manage billing only |
| **Guest** | Read-only access to specific repos |

## Managing Members

- **Invite**: Organization Settings → Members → Invite member (enter email or username)
- **Remove**: Members list → click user → Remove from organization
- **Change role**: Members list → click user → Change role

Removed members lose access immediately. Their commits and contributions remain.

## Teams

Teams are groups of members with shared repository access:

1. Go to **Organization Settings → Teams → New team**
2. Name the team (e.g. `backend-engineers`)
3. Add members to the team
4. Grant the team access to repositories with a permission level (read, write, or admin)

## SSO (Enterprise)

Enterprise organizations can enforce SAML 2.0 SSO:
- **Settings → Authentication → Enable SAML SSO**
- Members must authenticate through your IdP (Okta, Azure AD, Google Workspace)
- All existing members are required to link their accounts within 24 hours

## Audit Log

All organization actions are logged at **Organization Settings → Audit Log**:
- Member invitations and removals
- Repository creation and deletion
- Permission changes
- SSO events
- Billing changes

Audit logs are retained for 90 days (Pro) or 365 days (Enterprise).

## Organization-level Secrets

Secrets defined at the organization level are available to all repositories (or a subset you select):
1. **Organization Settings → Secrets → New secret**
2. Set the secret name and value
3. Choose repository access: All repositories, Public only, or Selected repositories
