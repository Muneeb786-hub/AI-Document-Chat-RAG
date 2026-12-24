# Security scope and deployment requirements

## Workspace access

There are two access modes. [Accounts mode](access-model.md#accounts-mode) gives people their own sign-in,
workspaces and roles. The rest of this section describes token mode, the default.

`WORKSPACE_ACCESS_TOKEN` is required in live and demo mode. Generate at least 32 random characters
with `secrets.token_urlsafe(32)` and distribute it privately. All token holders share the corpus and
can upload, read, query and delete documents. This is a single-workspace access gate, not individual
identity, roles, enterprise SSO or tenant isolation. Rotate by changing the server environment and
restarting; existing tokens immediately stop working. Use HTTPS outside localhost.

API authorization is checked before body parsing and again on protected routers. The browser keeps
the token in memory only; it is sent in Authorization headers, never URL parameters or persistent
browser storage. No token is bundled into the frontend. Health/readiness and the OpenAPI schema are public and return no
source text. Swagger uses the schema to expose its Bearer authorization control. CORS is an origin policy, not an authorization mechanism.

## Live and demo

Live mode requires OpenAI configuration. Embedding and generation failures return errors with safe
messages. The chat endpoint waits for provider completion and quotation validation before sending
answer text over SSE. A failed provider response or rejected answer sends an error event. Demo mode makes no
provider requests, stores files/vectors under separate demo directories and shows explicitly labeled
lexical retrieval excerpts. Legacy fallback-contaminated collections remain untouched but are excluded
from new searches. Re-ingest source documents to the new model/dimension-specific collection.

## Input and output controls

- Bound JSON bodies to 64 KiB and upload request bodies to the file limit plus 1 MiB multipart overhead,
  even when Content-Length is absent. Uploaded files are read with a bounded read.
- File names are shown as uploaded, without folders, control characters or direction marks. The stored file, and the name
  sent to a provider, use only letters A to Z, digits, `_`, `-` and `.`. Names are escaped wherever Markdown is shown.
- Check filename, PDF signature and active-content byte patterns; bound decompression allocations,
  page count and extracted text size. These are heuristics, not a PDF sandbox or malware scanner.
- Apply rate limits to upload, sample, chat, retrieval, extraction and comparison. Limits remain
  per-process; run one backend process until shared rate-limit storage is added.
- The limiter uses the ASGI peer address, never arbitrary forwarded headers. Uvicorn starts with
  `--no-proxy-headers`. If deployment needs forwarded client addresses, configure a known trusted proxy
  explicitly with Uvicorn's `--forwarded-allow-ips` and prevent direct access to the origin.
- Escape every untrusted value in print exports. Markdown is rendered there without raw HTML, links or images. Normal chat Markdown disables raw HTML and remote
  images. Source text is displayed as text, not injected HTML.
- Prompt delimiting and regex injection detection are defense-in-depth heuristics; they do not create
  an immutable security boundary or guarantee factual answers.

- The website refuses to be framed and sends no referrer. It has no script allowlist (a stricter
  Content-Security-Policy), so escaping remains the main defence against injected scripts.

## Privacy and remaining limitations

Live embeddings send document text and search queries to OpenAI. Generation applies best-effort regex
PII masking. Comparison sends the topic for its embedding but makes no generation call. This is not comprehensive DLP or a data-residency guarantee.
Raw PDFs and chunk text remain on local disk; the application does not configure disk encryption.
Use platform storage encryption, backups, retention controls and suitable provider agreements before
processing sensitive customer data. Query text and request validation payloads are not logged.

Document metadata and lifecycle cleanup now persist in SQLite; failed uploads retain their source
for explicit retry or deletion. Pending/failed/deleted records are excluded from retrieval. Startup
reconciliation makes no provider calls. See `document-lifecycle.md` for retention and backup behavior.
Accounts mode records sign-ins, membership changes and invitations, but there is no screen to read those
records. Provider billing quotas remain follow-up work. Do not describe this P0 baseline as
an enterprise multi-tenant security implementation.
