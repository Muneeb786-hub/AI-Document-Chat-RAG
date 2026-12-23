# Access-model decision and acceptance criteria

The current supported model remains a single shared workspace with a bearer token. All holders
can list, read, retrieve, rebuild and delete every workspace document. The UI explicitly says this.
A shared token is not per-user authentication, role-based authorization or tenant isolation.

Do not attach an identity-provider login to the UI and call this isolated: every data operation must
first enforce the same server-derived ownership rule, including background recovery and exports.
The P3 decision is to preserve the tested shared-workspace boundary until the migration below is
implemented as one reviewed change. No account provider or paid service is required by this design.

Future multi-user acceptance requirements:

- Store stable workspace/user IDs and membership/roles in durable metadata; derive scope from a
  verified server session, never a request's arbitrary tenant ID or document selection.
- Authorize list, source/chunk reads, query, stream, comparison, extraction, rebuild and deletion.
  Unauthorized and unknown IDs must not disclose names or content. Every vector candidate must pass
  the authorized metadata scope both before query and after retrieval.
- Namespace source paths, indexes, lifecycle locks and recovery by workspace. Journal ownership
  cannot change through retry, restart, import, backup or restore. Migrate existing data explicitly
  to a designated owner; refuse startup on an ambiguous ownership migration.
- Define reader/editor/admin operations, session expiration, revocation and credential rotation.
  Keep secrets out of browser persistence, prompts, exports, URLs, public configuration and logs.
- Add adversarial two-workspace tests for every endpoint, restart/recovery, cross-document citation
  leakage and concurrent deletion before enabling the feature. A client-side filter is insufficient.

This document is a design decision and test specification, not an implemented tenancy claim.

## Private-corpus implementation update

The later [High-finding remediation](high-findings-remediation.md) implements personal bearer
credentials and durable private-corpus ownership. The collaboration/reader/editor/SSO design above
is still a future migration specification, not a feature claim. Review the explicit legacy migration
and backup instructions before enabling multiple identities.

Document access without an owner fails closed. Startup recovery and offline ownership migration must
request `system_scope()` explicitly; request handlers must never use it. Public health routes receive
no document scope.

## Accounts groundwork (not enabled)

Schema 3 adds users, workspaces, memberships, sessions, one-time links and audit events, and moves each
document from an owner to a workspace. The application still runs only in the two token modes above and
refuses to open a schema 3 workspace. `python -m operations.accounts preview` shows what a migration would
create; see [Deployment](deployment.md#accounts-migration-preview-only).

Sign-in, sign-out, activation, password reset and password change exist under `/api/v1/auth`, but answer
only in `ACCESS_MODE=accounts`, which startup refuses in this release. In that mode access tokens are not
accepted. Rules that already hold:

- Sessions are random cookies that page scripts cannot read. Only a hash is stored. They end after 8 hours
  without use, after 7 days, on sign-out, on any password change, and when an operator disables the account.
- Passwords need 15 to 128 characters and are hashed with scrypt, at most two at a time.
- Ten failed sign-ins for one email, or fifty from one address, block further attempts for up to 15 minutes.
  Anyone who knows an email address can cause that block; an operator reset link clears it.
- Changes need an allowed `Origin` and the `X-Requested-With: document-chat` header.
- Links work once and expire after 72 hours. Operators create replacements with
  `python -m operations.accounts access-link`, and block or restore a person with `disable` and `enable`.
- The address limit uses the direct network peer. Behind a proxy everyone would share one address, so
  trusted-proxy settings are required before deployment.

Workspaces and roles in accounts mode:

- `backend/app/core/permissions.py` lists the permission for every API route. A route missing from it is
  refused, and a test fails. The check runs before the request body is read.
- Each request names its workspace in `X-Workspace-ID`. Unknown workspaces and ones the person does not
  belong to give the same 404. A role that is too low gives 403.
- Readers ask, compare, extract and give feedback. Editors also upload and rebuild, and delete their own
  uploads. Admins delete any document and manage members. The last active admin cannot leave or be demoted.
- Reads are checked again as the reply is sent, so an answer is withheld from someone removed, signed out
  or disabled while it was being generated.
- Invitations are for one email address, work once, expire after 72 hours, and stop working when the admin
  who made them loses that role. They can create an account but never set an existing person's password.
- An invitation does not prove that the person owns the email address, because no email is sent.
- Indexed text without a document record stays unavailable, because its workspace is unknown.
- Requests count toward a limit per person and one four times larger per workspace.
