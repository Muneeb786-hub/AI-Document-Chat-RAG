# P1 reliability acceptance checklist

This checklist makes the scope used in this implementation explicit. The repository did not contain
an original prioritized audit ledger. P1 here means durable single-workspace ingestion and retrieval,
accurate source provenance, measurable retrieval regressions and failure-safe provider responses.
It does not certify that all enterprise production requirements are complete.

| Requirement | Implementation and regression evidence |
| --- | --- |
| Persistent metadata and source files | `document_repository.py`, `document_service.py`, `test_document_lifecycle.py` |
| Interrupted ingestion/deletion recovery and retry | Lifecycle journal, tombstones, forced-crash and restart tests in `test_document_lifecycle.py` |
| Exact bounded chunks and Unicode offsets | `chunking_service.py`, `test_retrieval_accuracy.py`, frontend citation tests |
| Citation identity, page/span integrity and reference validation | `citation_service.py`, source inspector, `test_retrieval_accuracy.py` |
| Ready-index eligibility, scope and deletion rechecks | `retrieval_service.py`, lifecycle and ranking regression tests |
| Similar-policy ranking, including Lyra | `ranking_service.py`, `test_ranking.py`, rank-one evaluation tests |
| Versioned answer/evidence/refusal benchmark | `evaluation/`, `test_evaluation.py`; see `evaluation.md` for limits |
| Explicit provider errors without fabricated success | `llm_service.py`, `embedding_service.py`, P0 and provider-integrity tests |
| Reject interrupted generation and malformed vectors | Successful stream terminal event required; unique embedding indices, finite nonzero vectors; `test_provider_integrity.py` |
| Existing security boundaries retained | Token authorization, explicit isolated demo mode, upload limits and export escaping regressions |

Provider integrity checks do not change document schemas, vector collection identity or source offsets.
No rebuild is required. A partial stream can be displayed while arriving, but cannot finish successfully
without a provider `stop` event; the RAG layer reports failure and withholds final citations/success.

## Before claiming production readiness

Live-provider answer accuracy and ranking remain unmeasured: offline generation tests are scripted.
The small alias-based benchmark does not prove semantic entailment or broad multilingual quality.
Citation validation identifies references but cannot guarantee that every runtime claim is supported.
These require real-provider evaluation and reviewed held-out questions rather than fabricated scores.

Separate subsequent work includes per-user/tenant authorization, managed database/storage strategy,
distributed ingestion workers, OCR, operational monitoring, dependency pinning/security maintenance,
CI/CD and deployment hardening. The present application remains a shared-token, single-worker workspace.
These are not silently implemented or marked complete by this P1 checklist. Review this explicit scope
against the original audit if that audit is recovered before labeling the entire roadmap complete.
