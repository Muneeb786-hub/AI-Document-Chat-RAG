# High-finding remediation: private corpora and verified quotations

This change adds a no-provider-cost private-corpus mode and tightens live answer output. It does not
certify enterprise isolation or general semantic accuracy. Existing demo retrieval remains available.

## Personal credentials and durable ownership

Configure USER_CREDENTIALS as a private JSON object mapping stable user IDs to exactly
`token_sha256` (64 lowercase hexadecimal characters) and `expires_at` (Unix seconds). Generate each
raw credential locally with at least 32 random characters; distribute it privately to its owner. The
server stores only its hash in configuration. Never reuse one raw token for multiple users or publish
real tokens/configuration in Git, screenshots or NEXT_PUBLIC variables. No signup or paid provider
is needed. Example structure, using placeholder values rather than valid credentials:

```json
{"alice":{"token_sha256":"<sha256-of-alice-token>","expires_at":1893456000}}
```

When configured, the legacy WORKSPACE_ACCESS_TOKEN is not accepted. Expired or removed credentials
are rejected; rotate/revoke by changing the private configuration and restarting the backend. Stable
user IDs retain their documents across token rotation. Never recycle an old ID for a different person. There is no client-selectable owner or public
metrics/administration endpoint. Raw credentials remain memory-only in the browser. This is personal
bearer authentication, not password login, SSO, reader/editor collaboration or a revocable cookie session.
Protect token delivery and use HTTPS outside localhost. Configure a fresh unused legacy token for
Compose's existing required-variable check; it does not grant access in personal-credential mode.

SQLite schema version 2 adds durable owner IDs. Server request context scopes get/list/update and
ready-index eligibility. Vector candidates are constrained to those scoped IDs and checked again.
Source files and vectors remain in the backend's existing UUID-based stores; they are not separate
OS accounts, database servers or encrypted tenant volumes. No owner is inferred from a submitted
header/body parameter. Startup recovery is system-scoped and preserves ownership. Client contexts
are reset after requests, including streamed responses. Operators/backups retain all-corpus access.

## Existing documents: explicit migration

Stop the backend and take a coordinated backup before enabling personal credentials. Existing rows
are marked `legacy` during the additive schema migration. Set LEGACY_OWNER_ID to one configured user
ID only if that user should own **all existing legacy documents**, then restart. Startup refuses to
serve personal users if legacy documents have no designated configured owner. The migration changes
ownership only; source bytes, IDs, timestamps and index identity remain unchanged. Imported P0 sources
are reconciled before this assignment. Disabling personal credentials with private corpora present
refuses startup rather than silently exposing those documents through a shared token.

The legacy single-workspace mode remains for the existing local demo. It is not multi-user isolation:
do not share its one credential with people who need separate corpora. Configuring personal identities
is mandatory for the H1 private-corpus deployment scope. Before downgrading to old application code,
restore a coordinated pre-migration backup into fresh storage; old code rejects the newer schema.

## Live answer support contract

The generator is instructed to return complete verbatim source quotations, one per line, each followed
by supplied plain source markers, or the exact canonical insufficient-information refusal. Completed
sync/stream/comparison answers are checked against their cited excerpts. Unknown labels, wrong numbers,
unsupported prose, uncited lines, wrong-source quotations and clipped negation fragments fail visibly.
The existing completion-marker, provider-error and source-offset checks remain in place.

This intentionally restricts generated prose. It verifies quotation fidelity, not whether a retrieved
passage answers the question, is true in the real world, or is free of misleading context. It is not
a general semantic-entailment classifier. Partial stream text is provisional; final citations/success
are withheld on failure. Demo mode still displays literal excerpts without generation. Structured
extraction remains schema-validated retrieved-context output, not field-level entailment proof, and
must not be marketed as verified factual synthesis. Live quality evaluation remains unmeasured: no
paid model request is made by the tests or this remediation.

## Verification and remaining review

Two-user regressions cover real PDF ingestion, list/source/query/stream isolation, cross-user retry
and deletion, unscoped-search filtering, metadata reopening/recovery, expired/revoked credentials and
legacy-token rejection. Quotation regressions cover numbers, negation fragments, uncited statements
and wrong-source references. Existing lifecycle, security, retrieval and browser suites remain gates.
An independent adversarial security review remains required before processing customer documents.

The hosted container gate additionally switches a disposable demo stack to two synthetic personal
credentials, explicitly assigns its legacy test rows, checks cross-user denials and legacy-token
rejection, restarts the backend and verifies ownership/source hashes. This script refuses execution
outside GitHub Actions to avoid accidentally assigning a real local corpus to its synthetic users.
