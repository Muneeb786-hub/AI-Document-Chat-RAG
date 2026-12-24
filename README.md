# Document retrieval workspace

[![Test and build](https://github.com/Muneeb786-hub/AI-Document-Chat-RAG/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Muneeb786-hub/AI-Document-Chat-RAG/actions/workflows/ci.yml)

A PDF knowledge workspace built with **Next.js 16, React 19, FastAPI, SQLite and ChromaDB**.
It demonstrates durable document ingestion, scoped retrieval, inspectable source references and
failure-safe streaming—not just a chat interface around an upload button.

**Portfolio scope:** a tested, self-hostable application with one backend writer. In accounts mode people
sign in, belong to workspaces, and have a role in each. The simpler token modes share one corpus or give
each configured credential a private one. This is not a deployed multi-tenant enterprise service.

![Demo workspace with a real retrieved source excerpt](docs/screenshots/workspace-desktop.png)

*Actual local demo-mode capture using a synthetic policy PDF. Demo answers are literal retrieved
excerpts, not generated model answers. No customer documents or provider keys are used.*

## What works

- Upload PDFs, retain source files and SQLite metadata, and index page-aware source spans in Chroma.
- Recover interrupted ingestion/deletion, retry failed documents and explicitly rebuild older indexes.
- Restrict retrieval to selected ready documents and recheck results against concurrent deletion.
- Select up to 20 documents per question and up to 10 per comparison; the workspace explains these limits before a request is sent.
- Rerank a bounded vector candidate pool using exact query coverage; retain original cosine scores.
- Inspect exact page-relative Unicode offsets and highlighted snippets through stable source labels.
- Stream live-provider answers with source-reference validation; surface outages and incomplete streams.
- Sign in with accounts, switch workspaces, invite people, and give each a reader, editor or admin role.
- Reopen, rename, export or delete your own saved conversations; nobody else in the workspace can read them.
- Limit each workspace's monthly questions, documents and storage, and cap provider spending for the whole server.
- Demonstrate Free, Pro and Team plans with simulated billing. Nothing is sold or charged.
- Or use access tokens: one shared corpus, or personal credentials with private corpora.
- Compare retrieved evidence by document ID and save private, client-reported response feedback.
- Parse PDFs in bounded child processes, with Linux syscall confinement in the supported containers.
- Use isolated **demo mode** for lexical retrieval and quoted excerpts with no provider calls.
- Export Markdown, JSON or escaped print output; use keyboard upload and source-inspector navigation.
- Diagnose failures with server request IDs and bounded local service timing/outcome logs.
- Back up/restore an offline workspace and optionally bind snapshots to a verified release identity.

Live natural-language answers and comparisons now accept only validated source quotations or refusal.
Comparison tables contain retrieved excerpts, not inferred metrics. Structured extraction is
schema-validated but explicitly unverified at the field-support level. **OCR and general semantic
claim verification are not implemented.** Quotation validation checks source fidelity; it does not
prove question relevance or real-world truth. In accounts mode conversations are saved privately for each
person; in token modes chat history stays in the browser tab. Feedback does not store questions or answers.

## Try it without provider costs

Prerequisites: Docker Desktop/Engine with Compose. Local development and CI use Python 3.12 and Node 22.
These commands use demo mode and standard local containers; they do not provision cloud resources.

```sh
git clone https://github.com/Muneeb786-hub/AI-Document-Chat-RAG.git
cd AI-Document-Chat-RAG
export APP_MODE=demo
export OPENAI_API_KEY=
export WORKSPACE_ACCESS_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker compose up --build -d --wait --wait-timeout 180
```

Open **http://localhost:3002** and enter the token from your local shell. Keep it private; do not put it
in a URL, screenshot, browser storage or `NEXT_PUBLIC_` variable. Token access is memory-only and
clears on reload. The API is at **http://localhost:8008**; both Compose ports bind to loopback.

Upload a text PDF or load the synthetic sample through the sidebar. Ask a question and select a source
label to inspect its exact excerpt. Follow the [five-minute demo walkthrough](docs/demo-walkthrough.md).

```sh
docker compose down
```

This starts token mode, which needs no setup. To try sign-in, workspaces and roles instead, follow
[Set up accounts](docs/deployment.md#accounts).

Named volumes persist. **Do not use `down --volumes` on valuable data.** Token mode requires a token
even in demo mode. Live mode requires deliberate `APP_MODE=live`, explicit `ALLOW_EXTERNAL_AI=true` consent and an OpenAI key. Paid calls stay off until you also set
`PAID_AI_ENABLED=true` and a monthly ceiling, as [Provider spending](docs/deployment.md#provider-spending) explains. Live mode can
incur provider charges and is not needed for the portfolio demo. Set the browser-reachable API URL
before building the frontend. See [deployment and restore instructions](docs/deployment.md).

## Inspect the evidence

![Exact source highlighting in the desktop inspector](docs/screenshots/citation-desktop.png)

The inspector shows indexed extracted text, not a rendering of the original PDF. Offsets are Unicode
code points in extracted page text, with an exclusive end. Legacy indexes require an explicit rebuild;
the application does not silently regenerate embeddings on startup.

[All screenshots and capture instructions](docs/screenshots/README.md) ·
[Phone capture](docs/screenshots/citation-phone.png) ·
[Evidence comparison](docs/screenshots/comparison-desktop.png) ·
[Final technical audit and remaining risks](docs/final-technical-audit.md)

## Architecture and engineering decisions

```mermaid
flowchart LR
  Browser[Next.js workspace] -->|Session cookie or token / HTTP and SSE| API[FastAPI]
  API --> Journal[SQLite lifecycle journal]
  API --> Files[Persistent source PDFs]
  API --> Extract[PyMuPDF page text and bounded chunks]
  Extract --> Embed[Explicit demo or live embeddings]
  Embed --> Vectors[Persistent Chroma index]
  Vectors --> Scope[Ready-document checks and reranking]
  Scope --> Sources[Exact excerpts and source labels]
  Sources --> Output[Demo quotations or live generation]
  Output --> Browser
```

| Decision | Why it matters | Evidence |
| --- | --- | --- |
| SQLite lifecycle journal plus source files | Documents survive process restarts; failed operations remain visible | [Document lifecycle](docs/document-lifecycle.md) |
| Versioned embedding/chunk collections | Incompatible or legacy indexes cannot masquerade as current evidence | [Retrieval contract](docs/retrieval.md) |
| Exact source spans, not prefix guessing | Repeated passages and Unicode retain accurate coordinates | [Chunker](backend/app/services/chunking_service.py) |
| Explicit live/demo separation | Provider errors cannot become fake successful answers | [RAG service](backend/app/services/rag_service.py) |
| Single writer and scoped eligibility | Recovery and deletion preserve a consistent searchable corpus | [Workspace lock](backend/app/core/workspace_lock.py) |
| Clean-checkout release manifests | Bind review and test evidence to a specific source state | [Release provenance](docs/p5-roadmap.md) |

[Architecture](docs/architecture.md) · [Threat model](docs/security.md) ·
[Access-model decision](docs/access-model.md) · [Operational diagnostics](docs/p3-roadmap.md)

## Verification

```sh
# Backend, from backend/ in an isolated virtual environment
python -m pip install -r requirements.txt
python -m pip check
python -m operations.dependencies
python -m pytest -q tests
python -m evaluation.run --output /tmp/retrieval-report.json

# Frontend, from frontend/
npm ci
npm audit --audit-level=high
npm test
npm run lint
npm run build

# Browser acceptance: requires a disposable running demo stack and its token
npx playwright install chromium
npm run test:e2e

# The same for accounts, from the repository root: migrates a disposable stack, then runs its browser flows
COMPOSE_PROJECT_NAME=accounts-smoke-local APP_MODE=demo python scripts/accounts_smoke.py /tmp/accounts-admin.tsv
(cd frontend && E2E_ACCOUNTS=1 ACCOUNTS_LINKS_FILE=/tmp/accounts-admin.tsv npm run test:e2e)
```

Verified runtime baseline [`d88a9d3`](https://github.com/Muneeb786-hub/AI-Document-Chat-RAG/actions/runs/48805757017)
passed **297 backend tests, 14 frontend regressions and six Chromium flows** at desktop, tablet and
phone widths. CI additionally checks dependency consistency, release manifests, Docker builds,
non-root users, authentication, restart persistence and deletion. Test counts are a dated baseline,
not a coverage percentage; use the latest successful `main` Actions run for the published release.
CI also produces Python/image advisory reports, image SBOMs and a post-gate source-manifest attestation.
Known dependency exceptions and unpatched OS findings remain; passing CI does not mean vulnerability-free.

The versioned [evaluation dataset](backend/evaluation/dataset.json) contains 16 synthetic questions
with annotated evidence and separate development/acceptance reports, plus nine supplemental
Spanish/French/German cases. Offline generation is scripted
for contract tests. **Live-model answer accuracy has not been measured.** The strict alias scorer
is not a general semantic-entailment judge. See [evaluation definitions and limits](docs/evaluation.md).

## Remaining production requirements

- Accounts have no second factor, SSO, public sign-up or email delivery; an admin or operator passes links on
  privately. Tenancy has not been independently audited.
- Independently reviewed evaluation data, live-provider quality measurements and broader language coverage.
- OCR if required by a real use case; it is currently unsupported.
- Representative workload/SLO testing and larger-corpus retrieval checks. Bounded parser isolation and a
  synthetic local load probe exist; distributed ingestion and multi-writer storage do not.
- Review expiring Chroma/orjson advisory exceptions before **8 January 2027**; apply fixed releases
  when available. See the [exact exceptions](security/advisory-exceptions.json).
- Operator-managed HTTPS hosting, private deployment secrets, monitoring/retention and off-machine backups.
- Independent accessibility/security review; tested keyboard behavior is not a certification.

No paid hosting, model calls or monitoring services were introduced for the demo, screenshots or audit.
The [final audit](docs/final-technical-audit.md) classifies these gaps and cites the actual code.

## License

[MIT](LICENSE) · Copyright © 2026 Muneeb Riaz.

## Implementation and migration notes

- [Private-corpus credentials, migration and quotation-only answers](docs/high-findings-remediation.md).
- [Parser confinement, quotas, data-transfer consent, evaluation and scanning](docs/medium-findings-remediation.md).
- [Persisted feedback, evidence comparison, keyboard access and signed provenance](docs/low-findings-remediation.md).

Live external transfers default to disabled. Regex masking is best effort, not comprehensive DLP;
host/backup encryption and deployment security remain operator responsibilities. Signed snapshot CLI
restore verifies trusted identities; legacy unsigned restores require explicit `--allow-unsigned`.
