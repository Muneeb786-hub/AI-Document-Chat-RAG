# AI Document Chat (RAG) 🚀

[![Next.js](https://img.shields.io/badge/Frontend-Next.js%2016-black?logo=next.js)](https://nextjs.org/)
[![React](https://img.shields.io/badge/React-19-61DAFB?logo=react)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.0-3178C6?logo=typescript)](https://www.typescriptlang.org/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-4-38B2AC?logo=tailwind-css)](https://tailwindcss.com/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi)](https://fastapi.tiangolo.com/)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python)](https://www.python.org/)
[![ChromaDB](https://img.shields.io/badge/Vector_DB-ChromaDB-FF4F00)](https://www.trychroma.com/)
[![OpenAI](https://img.shields.io/badge/LLM-GPT--4o--mini-412991?logo=openai)](https://openai.com/)
[![Pytest](https://img.shields.io/badge/Tests-Pytest-blue?logo=pytest)](https://docs.pytest.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker)](https://www.docker.com/)

A single-workspace PDF retrieval application using Next.js 16, FastAPI, ChromaDB and OpenAI.
Live mode streams responses with validated source labels and exact excerpt references. Explicit demo mode uses isolated
lexical retrieval and displays real excerpts without AI generation. Workspace access requires a token.

## Current features

- PDF upload, page text extraction, chunking and vector indexing.
- Document-scoped retrieval and streaming chat, with visible failures and no automatic mock fallback.
- Source inspector showing actual indexed text, exact source ranges and citation highlights.
- Structured extraction validated against a schema in live mode.
- Comparative summaries through the API; comparison matrices are not implemented.
- Markdown, JSON and escaped print exports; keyboard command palette and theme controls.
- Top-k, threshold and temperature controls; hybrid search is explicitly unavailable.
- Measured duration and first-token latency; no synthetic confidence or throughput scores.
- Explicit demo sample loader; the generated sample contains illustrative Transformer excerpts,
  not a copy of the original research paper.

Per-user authorization, OCR, semantic claim verification,
retrieval evaluation and a deployment pipeline remain follow-up work. See the security and deployment
notes below before using customer documents.

## Security scope

All document and chat endpoints require a workspace Bearer token, including demo mode.
Public health/readiness probes contain no document content. Upload request bodies and PDF expansion
are bounded. Print export escapes source content. Proxy headers are disabled by default.

These controls do not establish enterprise tenancy, comprehensive DLP, PDF malware detection,
or guaranteed prompt-injection prevention. See `docs/security.md` for the current threat model.

---

## 🏛 Architecture & Data Pipeline

```mermaid
flowchart TD
    subgraph Client["Next.js 16 Client Workspace"]
        UI["Split-Pane Chat & Document Library"]
        Hook["useChatStream Hook (SSE Client)"]
        Inspector["Citation Grounding Inspector"]
        UI --> Hook
        UI --> Inspector
    end

    subgraph API["FastAPI Application Layer"]
        Router["API v1 Endpoints (/upload, /query, /chat/stream)"]
        PDFSvc["PyMuPDF Extraction Service"]
        ChunkSvc["Recursive Sliding-Window Chunker"]
        RAGSvc["RAG Orchestrator & Prompt Assembler"]
        CitSvc["Citation Mapping Service"]
        
        Router --> PDFSvc
        PDFSvc --> ChunkSvc
        Router --> RAGSvc
        RAGSvc --> CitSvc
    end

    subgraph Providers["Decoupled AI Providers"]
        EmbedInterface["BaseEmbeddingService"]
        OpenAIEmbed["OpenAI text-embedding-3-small"]
        LLMInterface["BaseLLMService"]
        OpenAILLM["OpenAI GPT-4o-mini Streaming"]
        
        EmbedInterface --> OpenAIEmbed
        LLMInterface --> OpenAILLM
    end

    subgraph Storage["Persistent Data Tier"]
        ChromaStore["ChromaDB Vector Store (Cosine Space)"]
        DiskStore["File Storage (data/uploads)"]
    end

    ChunkSvc --> EmbedInterface
    EmbedInterface --> ChromaStore
    RAGSvc --> ChromaStore
    RAGSvc --> LLMInterface
    LLMInterface -->|SSE Tokens| Hook
```

---

## 🛠 Tech Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Frontend** | [Next.js 16](https://nextjs.org/) (React 19, TypeScript) | Modern split-pane workspace, App Router, responsive state management |
| **Styling** | [Tailwind CSS](https://tailwindcss.com/) | Custom dark-slate theme (`#090d16`), responsive drawer navigation |
| **Backend** | [FastAPI](https://fastapi.tiangolo.com/) (Python 3.11) | High-concurrency async web framework with Pydantic v2 validation |
| **PDF Extraction**| [PyMuPDF / fitz](https://pymupdf.readthedocs.io/) | High-speed page-by-page document parsing and text cleaning |
| **Vector DB** | [ChromaDB](https://www.trychroma.com/) | Embedded vector store with persistent cosine similarity indexing |
| **Embeddings** | OpenAI / Explicit Demo Lexical Search | 1536-dimensional embeddings (`text-embedding-3-small`) |
| **LLM Synthesis** | OpenAI GPT-4o-mini | Document-context chat synthesis with SSE streaming |
| **Testing** | [Pytest](https://docs.pytest.org/) & AnyIO / AsyncClient | Complete automated test suite covering chunking, vectors, and RAG |
| **Containerization**| Docker & Docker Compose | Multi-stage production container builds |

---

## 📂 Repository Structure

```
AI-Document-Chat-RAG/
├── docker-compose.yml          # Unified multi-container orchestration
├── .dockerignore               # Optimized Docker build context exclusions
├── .env.example                # Environment variable blueprint
├── README.md                   # Technical documentation & usage guide
├── docs/                       # Architecture & engineering guidelines
│   ├── architecture.md
│   ├── code_standards.md
│   ├── troubleshooting.md
│   ├── design_system.md
│   ├── security.md
│   └── deployment.md
├── backend/                    # FastAPI Backend Service
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py             # App entrypoint, lifespan & CORS
│   │   ├── core/               # Configuration, logging & exceptions
│   │   │   ├── config.py
│   │   │   ├── logging.py
│   │   │   └── exceptions.py
│   │   ├── interfaces/         # Swappable provider abstractions
│   │   │   ├── embedding.py
│   │   │   └── llm.py
│   │   ├── models/             # Pydantic v2 schemas
│   │   │   └── schemas.py
│   │   ├── services/           # Core domain business logic
│   │   │   ├── pdf_service.py
│   │   │   ├── chunking_service.py
│   │   │   ├── embedding_service.py
│   │   │   ├── vector_store.py
│   │   │   ├── retrieval_service.py
│   │   │   ├── rag_service.py
│   │   │   └── citation_service.py
│   │   └── api/v1/             # REST & streaming endpoints
│   │       ├── api.py
│   │       └── endpoints/
│   │           ├── health.py
│   │           ├── documents.py
│   │           └── chat.py
│   └── tests/                  # Pytest automated test suite
└── frontend/                   # Next.js 16 Frontend Application
    ├── Dockerfile
    ├── package.json
    ├── next.config.ts
    ├── tailwind.config.ts
    ├── tsconfig.json
    └── src/
        ├── app/                # Layout & page entrypoints
        ├── components/         # Modular UI components
        │   ├── chat/           # ChatContainer, ChatMessage, ChatInput
        │   ├── documents/      # DocumentList, DocumentUpload, DocumentViewer
        │   └── layout/         # Header, Sidebar, CitationPill
        ├── hooks/              # Custom hooks (useChatStream, useDocuments)
        ├── lib/                # API client & utilities
        └── types/              # TypeScript interface definitions
```

---

## Quickstart: explicit live and demo modes

Use Python 3.11+ and Node.js 20.9+. Copy `.env.example` to the repository root as `.env`.
The backend loads this file regardless of the working directory; `backend/.env`, when present,
overrides it. Environment variables take precedence over both files.

Generate a workspace access token locally:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Set `WORKSPACE_ACCESS_TOKEN` to the generated value. It must contain at least 32 characters.
Do not commit it or place it in a `NEXT_PUBLIC_` variable. Enter it in the browser's workspace
entry screen. The token is kept in memory and cleared on reload or disconnect.

This is a **single shared workspace**: every token holder can access and delete every document.
Individual accounts, document roles and organization isolation are not implemented.

- **Live:** set `APP_MODE=live` and a valid `OPENAI_API_KEY`. Provider failures return errors;
  they never generate replacement vectors, answers, citations, or extraction records.
- **Demo:** set `APP_MODE=demo`. No OpenAI calls are made. Search uses lexical feature hashing
  and responses contain labeled excerpts from actual indexed chunks. Sample loading is demo-only;
  AI JSON extraction requires live mode. Demo files/vectors use separate `demo/` storage directories.

For local development:

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

In another terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open `http://localhost:3002`. The local frontend defaults to backend port 8000.
For another API location, set `NEXT_PUBLIC_API_URL` in `frontend/.env.local` before starting/building.
This public variable is a browser URL, and is compiled into production builds.

For Docker:

```bash
docker compose up --build
```

The frontend uses port 3002; the backend is bound to `127.0.0.1:8008` on the host.
The root `.env` example supplies `NEXT_PUBLIC_API_URL=http://localhost:8008` for this Docker setup.
Use a reachable HTTPS API origin and appropriate `BACKEND_CORS_ORIGINS` when deploying remotely.
Do not expose the token or provider key in frontend build arguments. See `docs/security.md`.

### Existing data

Legacy `document_chunks` collections are left untouched and are not searched by this version:
older versions could mix real and hash-generated embeddings. Re-upload source PDFs into the new
model/dimension-specific collection. No destructive migration is performed.

Document metadata now persists in SQLite alongside Chroma. Startup recovers interrupted ingestion
and deletion; failed sources are retained for explicit Retry or Delete. Run one backend process per
storage directory; an OS lock prevents concurrent writers. See [Document lifecycle](docs/document-lifecycle.md). Existing Docker volumes created
by root may need ownership adjusted for the new non-root backend user before deployment.

---

## 📡 REST & Streaming API Reference

### Document Management & Comparative Analysis
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/v1/documents/upload` | Upload PDF file, extract text, segment chunks, and index vectors in ChromaDB |
| `POST` | `/api/v1/documents/sample` | Ingest and index built-in sample technical specification paper for instant evaluation |
| `POST` | `/api/v1/documents/compare` | Execute cross-document comparative analysis across multiple selected documents |
| `GET` | `/api/v1/documents` | List all indexed documents with page counts and chunk statistics |
| `GET` | `/api/v1/documents/{doc_id}/chunks` | Inspect raw text chunks and page numbers for a document |
| `POST` | `/api/v1/documents/{doc_id}/retry` | Retry failed ingestion or rebuild a document for the configured index |
| `DELETE`| `/api/v1/documents/{doc_id}` | Delete PDF file from disk and purge vector embeddings from ChromaDB |

### Semantic Retrieval, RAG Chat & Structured Extraction
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/v1/documents/query` | Execute top-$k$ semantic similarity search across document corpus |
| `POST` | `/api/v1/chat/stream` | Stream grounded RAG responses token-by-token via Server-Sent Events (SSE) |
| `POST` | `/api/v1/chat/query` | Synchronous RAG endpoint returning full answer, citations, and source chunks |
| `POST` | `/api/v1/chat/extract` | Extract verified structured JSON records (metrics, entities, dates) validated against output schemas |

#### Example: Chat Stream Request (`POST /api/v1/chat/stream`)
```json
{
  "query": "What are the primary findings in the uploaded quarterly report?",
  "document_ids": ["e4a9e2d7-31b1-4bc6-bf75-0e1234567890"],
  "top_k": 4
}
```

#### SSE Stream Events:
```http
data: {"citations": [{"id": "cit_1", "doc_name": "report.pdf", "page_number": 3, "snippet": "Revenue grew by 24%..."}]}

data: {"token": "Based "}
data: {"token": "on "}
data: {"token": "the "}
data: {"token": "report..."}

data: [DONE]
```

---

## 🧪 Automated Testing Suite

The backend includes a comprehensive async test suite covering all services and API routes:

```bash
cd backend
source venv/bin/activate
pytest -v tests/
```

### Existing test areas:
- `test_health.py`: Liveness and readiness probe verification.
- `test_pdf_extraction.py`: Page-by-page text parsing, character counting, and upload endpoint validation.
- `test_chunking_and_vectors.py`: Recursive overlap chunking, vector dimension checks, and ChromaDB upsert/query.
- `test_retrieval.py`: Cosine similarity search, threshold filtering, and cited context formatting.
- `test_rag_pipeline.py`: Grounded prompt assembly, async token streaming, and SSE wire protocol.
- `test_citations.py`: Snippet clipping and page attribution; claim-level support is not evaluated.
- `test_multi_document.py`: Multi-document corpus querying, cross-document synthesis, and vector purge isolation.

---

## 📐 Engineering Standards & Design Decisions

1. **Service modules**: Parsing, embedding, retrieval and generation have separate service modules; ingestion orchestration remains in document routes.
2. **Grounding intent**: System prompts explicitly constrain answers to retrieved context passages. Empty retrieval returns a no-evidence response. Model grounding still requires evaluation.
3. **Source references**: Retrieved chunks preserve document IDs and page numbers. References identify retrieval context; they do not prove every generated claim.
4. **Explicit demo mode**: Offline tests use isolated demo storage. Live errors never switch providers or generate replacement output.

---

## 📄 License

Distributed under the MIT License. See `LICENSE` for more information.

## P0 regression checks

```bash
# From backend, with dependencies installed
python -m pytest -q tests
# From frontend
npm test
npm run lint
npm run build
```

Tests isolate storage and clear provider credentials. Security regressions cover anonymous access,
provider outages, partial streams, strict thresholds, malformed extraction, failed uploads/deletions,
request limits, SSE byte fragmentation, and export escaping. The frontend Node tests exercise
the API client, SSE parser and print exporter; they are not browser component coverage.

## Persistent documents and recovery

Metadata lives at `CHROMA_PERSIST_DIRECTORY/documents.sqlite3` and is persisted in the existing Docker
volume. Processing and deleting documents are excluded from retrieval. Complete failed uploads remain
in the library with Retry/Delete actions. Deletion is idempotent and resumes after a restart. Existing
P0 sources and matching versioned vectors can be recovered without another embedding request.

See [Document lifecycle and backup procedure](docs/document-lifecycle.md) for states, integrity checks,
model changes, retained failed sources, crash recovery and the single-writer deployment requirement.

## Source spans and citation validation

Chunks now preserve exact extracted-page character ranges. Answers attach only referenced source
labels after generation completes; invalid references produce an error. Citations identify source
provenance, not semantic proof of every claim. See [Retrieval and citation contract](docs/retrieval.md).

Existing documents remain persisted. Use **Retry / Rebuild index** to move them to the corrected
chunking index; this can call the live embedding provider. Startup never rebuilds them automatically.

### Retrieval quality benchmark

A versioned synthetic dataset and automated evaluation cover expected facts, supporting citations,
missing-evidence refusals, document scoping and distractors. See [evaluation commands and metric
limits](docs/evaluation.md). Offline tests use real ingestion/retrieval and scripted generation;
measuring provider answer quality requires the explicitly selected live benchmark.
