# Access-model decision and acceptance criteria

This first section records the original decision about the shared token; [Accounts mode](#accounts-mode)
describes the multi-user model that followed. With a shared token, all holders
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

These requirements were written before accounts existed and guided their tests.

## Private-corpus implementation update

The later [High-finding remediation](high-findings-remediation.md) implements personal bearer
credentials and durable private-corpus ownership. Review the explicit legacy migration
and backup instructions before enabling multiple identities.

Document access without an owner fails closed. Startup recovery and offline ownership migration must
request `system_scope()` explicitly; request handlers must never use it. Public health routes receive
no document scope.

## Accounts mode

`ACCESS_MODE=accounts` implements the multi-user design above, without SSO. Schema 3 adds users, workspaces,
memberships, sessions, one-time links and audit events, and documents belong to a workspace. Access tokens
are not accepted in this mode, and token modes refuse to open such a workspace. See
[Deployment](deployment.md#accounts) for setup and migration.

- Sessions are random cookies that page scripts cannot read. Only a hash is stored. They end after 8 hours
  without use, after 7 days, on sign-out, on any password change, and when an operator disables the account.
- Passwords need 15 to 128 characters and are hashed with scrypt, at most two at a time.
- Ten failed sign-ins for one email, or fifty from one address, block further attempts for up to 15 minutes.
  Anyone who knows an email address can cause that block; an operator reset link clears it.
- Changes need an allowed `Origin` and the `X-Requested-With: document-chat` header.
- Links work once and expire after 72 hours. Operators create replacements with
  `python -m operations.accounts access-link`, and block or restore a person with `disable` and `enable`.
- The address limit uses the direct network peer. Behind a proxy everyone would share one address, so
  [trusted-proxy settings](deployment.md#before-anyone-uses-it-over-the-internet) are required.
- The interactive API pages (`/docs`, `/redoc`) are off, because they load scripts from another site.

Workspaces and roles in accounts mode:

- `backend/app/core/permissions.py` lists the permission for every API route. A route missing from it is
  refused, and a test fails. The check runs before the request body is read.
- Each request names its workspace in `X-Workspace-ID`. Unknown workspaces and ones the person does not
  belong to give the same 404. A role that is too low gives 403.
- Readers ask, compare, extract and give feedback. Editors also upload and rebuild, and delete their own
  uploads. Admins delete any document and manage members. The last active admin cannot leave or be demoted.
- Reads are checked again as the reply is sent, so an answer is withheld from someone removed, signed out
  or disabled while it was being generated. Changes are checked again once the request has fully arrived, so
  a slow upload cannot outlast the person's access.
- Invitations are for one email address, work once, expire after 72 hours, and stop working when the admin
  who made them loses that role. They can create an account but never set an existing person's password.
- An invitation is also how someone with an account joins another workspace. They open the link while signed in, choose
  **Join workspace**, and switch with the workspace menu at the top of the page. **Settings** lists their workspaces and says this.
- There is no way to create a workspace in the application. Each one is made with its first admin during
  [setup](deployment.md#accounts), so that only the operator decides who gets storage and limits of their own.
- An invitation does not prove that the person owns the email address, because no email is sent.
- Indexed text without a document record stays unavailable, because its workspace is unknown.
- Requests count toward a limit per person and one four times larger per workspace.

Saved conversations in accounts mode:

- A conversation belongs to one person in one workspace. Everyone else, admins included, gets "not found".
  The person who runs the server can read the database, which the application does not encrypt.
- Answers are quotations, so a saved answer is a copy of document text. Starting to delete a document erases
  every saved answer that quotes it, in the same transaction. The question stays, as typed.
- An answer is saved after its quotations are checked and before any of it is sent. The same transaction checks
  that the person is still a member and that every quoted document still exists.
- Leaving or being removed from a workspace erases that person's conversations there. Disabling an account
  keeps them, because it can be undone.
- Each person can keep 200 conversations per workspace, with 200 questions in each. Nothing expires by itself.
- Older backups still contain deleted conversations, and restoring one brings them back.
- Failed answers, comparisons and structured extraction are not saved. Stopping an answer prevents saving only if
  the server had not already saved it; otherwise it appears in the conversation list and can be deleted there.

Follow-up questions are off unless `FOLLOW_UP_QUESTIONS=true`, and need accounts mode with live answers:

- Up to three earlier questions from the same conversation, read from the server's records, are sent to the
  provider with the new one, in one extra model call that rewrites it as a complete question. Answers and quotes
  are never sent in that call, because document text could contain instructions.
- The rewritten question gets the same length limit, injection check and masking as a typed one, and searches only
  the selected documents. The page shows it and can ask the original wording instead.
- If rewriting fails or takes longer than 15 seconds, the original wording is used and the page says so.
- How well rewriting works with a live model has not been measured.

Usage limits in accounts mode, for each workspace:

| What | Default | Setting |
| --- | --- | --- |
| Live questions in a calendar month (UTC) | 500 | `WORKSPACE_MONTHLY_QUESTIONS` |
| Documents kept now | 100 | `WORKSPACE_MAX_DOCUMENTS` |
| Storage used by those documents | 500 MB | `WORKSPACE_MAX_STORAGE_MB` |

- An answer, comparison or extraction counts as one question, including any follow-up rewriting. A comparison counts although
  it asks for no written answer. Plain search and
  demo answers do not count.
- A question that fails does not count. One that the person stops does, because the work was already under way.
  If the server crashes, an unfinished question stops counting after 15 minutes.
- Repeating a request with the same `Idempotency-Key` never asks or counts it twice. A failed one can be retried.
- Failed uploads count toward documents and storage until they are deleted.
- At a limit only new questions or new uploads are refused. Reading, exporting, deleting and account access still work.
- A workspace already above a limit keeps everything; it only cannot add more.
- Every member sees the workspace totals under **Settings**, **Usage & Plans**. Nobody sees a count for another person, and no web page or
  API shows costs. Those are for [whoever runs the server](deployment.md#provider-spending).

## Simulated plans and billing

This is a portfolio demonstration. **No plan is sold.** Prices, subscriptions, payments and failures are scripted inside
the application. There is no payment provider, checkout, card form, invoice or payout, and no request leaves the server.

It is off unless `SIMULATED_BILLING=true`, and works only in accounts mode. While it is off, every workspace has the server's
limits above. Leave it off anywhere admins must not raise their own limits, because in the demonstration they can.

| Plan | Demo price | Questions a month | Documents | Storage |
| --- | --- | --- | --- | --- |
| Free | $0 | 50 | 10 | 50 MB |
| Pro | $15 a month | 500 | 100 | 500 MB |
| Team | $39 a month | 2,000 | 400 | 2,000 MB |
| Original limits | $0 | `WORKSPACE_MONTHLY_QUESTIONS` | `WORKSPACE_MAX_DOCUMENTS` | `WORKSPACE_MAX_STORAGE_MB` |

**Original limits** is for workspaces that existed before plans, or came from token mode, so that no one loses anything.
Installations set up with `create-admin` start on Free. When a subscription ends, a workspace returns to whichever of the two it had.

What is real:

- Limits are enforced on the server, in the same transaction that counts the question or adds the document.
- Usage carries over when the plan changes. Questions still reset on the 1st at midnight UTC, never with the billing period.
- Lower limits delete nothing. Reading, exporting, deleting and account access keep working above a limit.
- Only workspace admins see or use the controls, for their own workspace. Other members see the plan's name.
- Choosing a plan never turns on paid AI calls or changes the [spending ceiling](deployment.md#provider-spending).

What is simulated, by `script` in `backend/app/services/billing_service.py`:

- **Upgrade:** takes effect at once. **Downgrade** and **cancellation** wait for the end of the billing period.
- **Failed payment:** the plan stays until the period ends. A successful payment before then keeps it.
- **Billing period:** ends only when an admin chooses **End billing period**. No real date is involved.

Each step writes a numbered event that holds the whole subscription, then applies it in a second transaction:

- An event is applied only if it is newer than the last one applied, so repeated and late events change nothing.
- Every change names the version the admin saw. A repeated click, or a second admin's change, gets a 409 instead of applying twice.
- If the server stops between the two steps, the event is applied at the next start or before the next change.
