# System Architecture & Design Principles

## Mission
Ensure system extensibility, clean architecture, separation of concerns, and clear domain boundaries throughout the development of the AI Document Chat (RAG) platform.

## Architecture Principles
1. **Layered Separation**:
   - `api/`: Transport and serialization layer only. No direct database or LLM calls in route handlers.
   - `services/`: Business logic, document ingestion pipelines, chunking, retrieval logic, prompt formatting.
   - `interfaces/`: Abstract base classes for swappable components (Embeddings, LLMs, Vector Stores).
   - `models/`: Pydantic schemas enforcing strict input validation and response contracts.
2. **Provider Neutrality**:
   - Never tightly couple core RAG logic to a single proprietary vendor.
   - Abstract `BaseEmbeddingService` and `BaseLLMService` to support future provider implementations. Only OpenAI live mode and explicit lexical demo mode are currently implemented.
3. **Data Integrity & Traceability**:
   - Every chunk indexed in ChromaDB must carry traceable metadata (`doc_id`, `page_number`, `chunk_id`, `char_start`, `char_end`).
   - Current responses attach retrieved-source references. Claim-to-source validation remains follow-up work.

## P0 access and mode boundaries

Protected API routers and pre-parser authorization require a shared-workspace bearer token.
This authorizes the whole corpus; there is no user/organization permission model yet.
Demo storage and collection identity are separate from live model/dimension-specific collections.
Live provider errors fail the operation rather than changing providers or returning fixtures.
The source inspector reads real indexed chunks. Legacy fallback indexes are retained but quarantined.
Document metadata now uses a SQLite lifecycle journal beside Chroma, with recoverable ingestion and
deleting states. Files and vectors are coordinated through `DocumentService`; state transitions commit
before external writes. An OS lock enforces a single writer. Rate limits remain process-local.
See `document-lifecycle.md` for recovery and migration details.

## Exact source spans

Chunk boundaries use original page-text slices, and collection identity includes the chunker version
and settings. Citation labels map to exact excerpts, with final answer references published only after
syntax validation. This does not establish semantic entailment. See `retrieval.md`.
