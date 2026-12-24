# AI Document Chat

[![Test and build](https://github.com/Muneeb786-hub/AI-Document-Chat-RAG/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Muneeb786-hub/AI-Document-Chat-RAG/actions/workflows/ci.yml)

Ask questions about your PDFs and check every answer against the exact passage it came from. Built with **Next.js 16, React 19,
TypeScript, FastAPI, SQLite and ChromaDB**, with accounts, team workspaces, usage limits and simulated billing.

This is a portfolio project that you can run yourself. It has not been deployed, and nothing is for sale. It is **ready to run in offline
demo mode**. Live answers and running it on a public server are **not verified**; see [Limitations](#limitations).

![A question answered with quoted passages from three synthetic PDFs](docs/screenshots/workspace-desktop.png)

*Demo mode with synthetic documents. Demo answers are passages quoted word for word, not written by a model.*

**[Five-minute walkthrough](docs/demo-walkthrough.md)** · **[Case study](docs/case-study.md)** · [Screenshots](docs/screenshots/README.md) · [Architecture](docs/architecture.md)

## Try it for free

You need Docker with Compose, and Python 3.9 or later. No provider key is needed, and no paid call is possible.

```sh
git clone https://github.com/Muneeb786-hub/AI-Document-Chat-RAG.git
cd AI-Document-Chat-RAG
python3 scripts/demo.py start
```

Open **http://localhost:3002** and sign in with an account from `.demo/accounts.json`. The script prepares two separate workspaces, three
disposable accounts and synthetic PDFs, in storage of its own. It is safe to run again. `python3 scripts/demo.py remove` deletes it all.

To run it with your own documents, follow [Deployment](docs/deployment.md). Never run `docker compose down --volumes` on data you want to keep.

## What it does

- **Answers with sources.** Live answers must be exact quotations from the documents, or a refusal. Each source opens at its page with the passage highlighted.
- **Documents that survive failures.** Uploads, rebuilds and deletions recover after a crash, and PDFs are parsed in limited child processes.
- **Workspaces and roles.** Readers ask, editors add documents, and admins manage people. Every request is checked on the server.
- **Private saved conversations.** Reopen, rename, export or delete them. Even admins cannot read someone else's.
- **Limits that hold under load.** Questions, documents and storage are counted in the same transaction that uses them.
- **Simulated plans.** Upgrades, failed payments, cancellation and expiry, [clearly labelled as simulated](docs/access-model.md#simulated-plans-and-billing).
- **Spending control.** Paid AI calls are off until the operator sets both a switch and [a monthly ceiling](docs/deployment.md#provider-spending).
- **Operations.** Offline backup and restore, migrations that verify every record, request IDs, dependency and image scans, and signed release manifests.

| Exact source | Reader's view |
| --- | --- |
| ![The cited passage highlighted in the source inspector](docs/screenshots/citation-desktop.png) | ![A reader has no upload or delete controls](docs/screenshots/reader-desktop.png) |
| **Limit reached** | **Simulated plans** |
| ![An upload refused at ten documents](docs/screenshots/limit-desktop.png) | ![Usage and plans labelled as simulated](docs/screenshots/billing-desktop.png) |

## Architecture

```mermaid
flowchart LR
  Browser[Next.js] -->|Session cookie, HTTP and SSE| Access[FastAPI: session, role, workspace]
  Access --> Meta[(SQLite: accounts, documents, conversations, limits)]
  Access -->|Upload| Parse[Limited PDF process]
  Parse --> Chunks[Chunks with page and character ranges]
  Chunks --> Vectors[(Embedded Chroma)]
  Access -->|Question| Search[Search and rerank this workspace's ready documents]
  Meta --> Search
  Vectors --> Search
  Search --> Sources[Labelled exact passages]
  Sources -->|Demo| Quote[Quote the passages]
  Sources -->|Live, off by default| Model[Model, then quotation check]
  Quote --> Browser
  Model --> Browser
```

One backend process owns all storage. That keeps limits and deletion in simple transactions, and means it does not scale horizontally.
The [case study](docs/case-study.md) explains this and the other main decisions.

## Test results

Results of 24 December 2026. The badge above shows the current state of `main`.

| Check | Result |
| --- | --- |
| Backend tests | 600 passed, 1 skipped |
| Frontend unit tests | 46 passed |
| Lint, type check and production build | Passed without warnings |
| Browser flows | 21 with access tokens, 8 with accounts and 5 for the guided demo passed; 10 skipped |
| Offline retrieval evaluation | All required evidence in the first two results: 16 questions, plus 9 in other languages |
| Container checks | Restart, account migration, isolation and deletion passed |
| Known Python advisories | 13 findings under temporary exceptions that end 8 January 2027; [no fixed releases exist](docs/advisory-review.md) |

The skips are intentional. One backend test checks PDF process limits on macOS and another on Linux, so each system skips one. Five browser
flows run once, on desktop: two accounts flows use a one-time link and change a shared password, the file-drop and dictation
flows do not depend on screen size, and the deletion and export flow sets four screen sizes itself. That is 5 flows × 2 other sizes.

```sh
# From backend/, in a Python 3.12 virtual environment
python -m pip install -r requirements.txt
python -m pytest -q tests
python -m evaluation.run --output /tmp/retrieval-report.json

# From frontend/, with Node 22
npm ci
npm test && npm run lint && npm run build

# The guided demo in a browser, from frontend/ right after "python3 scripts/demo.py reset"
npx playwright install chromium
E2E_DEMO=1 npm run test:e2e
```

[The CI workflow](.github/workflows/ci.yml) has the remaining commands.

## Limitations

- **Live-model accuracy has not been measured.** The evaluation is small, synthetic and uses word matching. A checked quotation can still be irrelevant to the question.
- Scanned PDFs are not supported, because there is no text recognition.
- One backend process and local storage. There is no measured capacity or uptime.
- No second factor, single sign-on, public sign-up or email. Admins pass on invitation links themselves.
- No independent security, privacy or accessibility review.
- Two dependencies have [published vulnerabilities without a fix](docs/advisory-review.md). No way to reach them in this application was found, and CI fails from 8 January 2027 unless they are resolved.
- Before real use, an operator must provide HTTPS, secret storage, monitoring and off-machine backups. The [deployment guide](docs/deployment.md) starts with the list.
- Demo mode matches words, not meaning. With the default minimum match of 0, it quotes the closest passages [even for an unrelated question](docs/retrieval.md#unrelated-questions).
- Browser tests use Chromium only. Safari, Firefox, real phones and screen readers have not been tested.

## More documentation

[Deployment, accounts and backups](docs/deployment.md) · [Access model](docs/access-model.md) · [Security](docs/security.md) ·
[Document lifecycle](docs/document-lifecycle.md) · [Retrieval](docs/retrieval.md) · [Evaluation](docs/evaluation.md) · [Troubleshooting](docs/troubleshooting.md)

## License

[MIT](LICENSE) · Copyright © 2026 Muneeb Riaz.
