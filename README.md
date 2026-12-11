# Document retrieval workspace

[![Test and build](https://github.com/Muneeb786-hub/AI-Document-Chat-RAG/actions/workflows/ci.yml/badge.svg?branch=fix/document-persistence)](https://github.com/Muneeb786-hub/AI-Document-Chat-RAG/actions/workflows/ci.yml)

A PDF knowledge workspace built with **Next.js 16, React 19, FastAPI, SQLite and ChromaDB**.
It demonstrates durable document ingestion, scoped retrieval, inspectable source references and
failure-safe streaming—not just a chat interface around an upload button.

**Portfolio scope:** a tested single-workspace application. The legacy demo token shares one corpus. Optional personal credentials enable private corpora
with durable owner scoping; configure them before sharing access between different users. This is not a deployed multi-tenant enterprise service.

![Demo workspace with a real retrieved source excerpt](docs/screenshots/workspace-desktop.png)

*Actual local demo-mode capture using a synthetic policy PDF. Demo answers are literal retrieved
excerpts, not generated model answers. No customer documents or provider keys are used.*

## What works

- Upload PDFs, retain source files and SQLite metadata, and index page-aware source spans in Chroma.
- Recover interrupted ingestion/deletion, retry failed documents and explicitly rebuild older indexes.
- Restrict retrieval to selected ready documents and recheck results against concurrent deletion.
- Rerank a bounded vector candidate pool using exact query coverage; retain original cosine scores.
- Inspect exact page-relative Unicode offsets and highlighted snippets through stable source labels.
- Stream live-provider answers with source-reference validation; surface outages and incomplete streams.
- Use isolated **demo mode** for lexical retrieval and quoted excerpts with no provider calls.
- Export Markdown, JSON or escaped print output; use keyboard upload and source-inspector navigation.
- Diagnose failures with server request IDs and bounded local service timing/outcome logs.
- Back up/restore an offline workspace and optionally bind snapshots to a verified release identity.

Live natural-language answers and comparisons now accept only validated source quotations or refusal.
Structured extraction is schema-validated but explicitly unverified at the field-support level. Comparison
matrices, OCR, per-user ownership and semantic claim verification are **not implemented**. Reference
validation identifies supplied sources; it does not prove that a claim follows from them.

## Try it without provider costs

Prerequisites: Docker Desktop/Engine with Compose. Local development and CI use Python 3.12 and Node 22.
These commands use demo mode and standard local containers; they do not provision cloud resources.

```sh
git clone --branch fix/document-persistence https://github.com/Muneeb786-hub/AI-Document-Chat-RAG.git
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

Named volumes persist. **Do not use `down --volumes` on valuable data.** Startup requires a token even
in demo mode. Live mode requires deliberate `APP_MODE=live`, explicit `ALLOW_EXTERNAL_AI=true` consent and an OpenAI key; it can
incur provider charges and is not needed for the portfolio demo. Set the browser-reachable API URL
before building the frontend. See [deployment and restore instructions](docs/deployment.md).

## Inspect the evidence

![Exact source highlighting in the desktop inspector](docs/screenshots/citation-desktop.png)

The inspector shows indexed extracted text, not a rendering of the original PDF. Offsets are Unicode
code points in extracted page text, with an exclusive end. Legacy indexes require an explicit rebuild;
the application does not silently regenerate embeddings on startup.

[All screenshots and capture instructions](docs/screenshots/README.md) ·
[Narrow-width capture](docs/screenshots/citation-narrow.png) ·
[Final technical audit and remaining risks](docs/final-technical-audit.md)

## Architecture and engineering decisions

```mermaid
flowchart LR
  Browser[Next.js workspace] -->|Bearer token / HTTP and SSE| API[FastAPI]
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
```

At the portfolio review baseline: **240 backend tests, 13 frontend regressions and two Chromium
viewport flows**. CI additionally checks dependency consistency, release manifests, Docker builds,
non-root users, authentication, restart persistence and deletion. Test counts are a dated baseline,
not a coverage percentage; the linked Actions run is the authority for each commit.

The versioned [evaluation dataset](backend/evaluation/dataset.json) contains 16 synthetic questions
with annotated evidence and separate development/acceptance reports. Offline generation is scripted
for contract tests. **Live-model answer accuracy has not been measured.** The strict alias scorer
is not a general semantic-entailment judge. See [evaluation definitions and limits](docs/evaluation.md).

## Remaining production requirements

- Personal credentials and explicit legacy-owner migration must be configured for private corpora;
  password login, SSO, collaborative roles and independently audited enterprise tenancy are not implemented.
- Independently reviewed evaluation data, live-provider quality measurements and broader language coverage.
- OCR, parser isolation/resource budgets, load testing and multi-worker ingestion/storage design.
- Operator-managed HTTPS hosting, private deployment secrets, monitoring/retention and off-machine backups.
- Independent accessibility/security review; tested keyboard behavior is not a certification.

No paid hosting, model calls or monitoring services were introduced for the demo, screenshots or audit.
The [final audit](docs/final-technical-audit.md) classifies these gaps and cites the actual code.

## License

[MIT](LICENSE) · Copyright © 2026 Muneeb Riaz.

See [High-finding remediation and migration instructions](docs/high-findings-remediation.md) for
private-corpus credentials, schema-version compatibility and the stricter quotation-only answer contract.


### Medium audit remediation

See [controls, migration notes and remaining deployment requirements](docs/medium-findings-remediation.md)
for bounded PDF parsing, persistent per-user quotas, expanded offline evaluation, private storage/log
permissions and free Python/image security scanning. External AI transfers now default to disabled;
live use additionally requires explicit `ALLOW_EXTERNAL_AI=true` and reviewed data-transfer consent.
Known unpatched dependencies have exact, expiring embedded-only decisions; a passing build does not
mean vulnerability-free or enterprise-certified. Host/backup encryption remains an operator requirement.


### Low audit remediation

[Feedback, comparison, accessibility and signed provenance](docs/low-findings-remediation.md) now include
private persisted votes, a source-evidence comparison table, phone keyboard checks, post-gate release
attestations and optional signed offline snapshots. Scanned PDFs still require trusted local OCR before
upload. Feedback is user-reported; comparison cells are retrieved excerpts, not verified inferred metrics.
Legacy unsigned snapshot CLI restores now require explicit `--allow-unsigned`.
