# Final technical audit — portfolio review

Reviewed 10 December 2026. Runtime reference: commit `ff0d832`; the portfolio update changes docs,
screenshot capture and tests, not application behavior. This is a source and regression review,
not an independent penetration test, compliance certification or live-model benchmark.

**Assessment:** suitable for a clearly scoped, synthetic-data portfolio demonstration. Not ready to
be represented as a multi-tenant enterprise production platform. No Critical defect was identified
in the inspected scope; this is not proof that none exists. High findings below are explicit gates
for a broader deployment, rather than failures of the supported local shared-workspace demo.

## Implemented controls verified in code

| Area | Evidence and assessment |
| --- | --- |
| Architecture | Next.js/React client, FastAPI service, SQLite lifecycle journal, file sources and embedded Chroma. The journal is a real database, not an in-memory document list: [repository](../backend/app/services/document_repository.py#L23). |
| Authorization | Constant-time bearer comparison and a pre-parsing request guard; all holders share the same scope: [auth](../backend/app/core/auth.py#L11), [guard](../backend/app/core/request_guard.py#L17). |
| Ingestion and deletion | Source/metadata/index orchestration, explicit failure/retry and startup recovery: [document service](../backend/app/services/document_service.py#L144), [lifecycle tests](../backend/tests/test_document_lifecycle.py). |
| Storage recovery | SQLite WAL/schema checks, one-writer workspace lock, offline snapshots, checksums and optional release identity: [repository](../backend/app/services/document_repository.py#L27), [lock](../backend/app/core/workspace_lock.py#L11), [snapshot utility](../backend/operations/snapshot.py). |
| Chunking and ranking | Bounded original-source slices and Unicode offsets; scoped vector candidates, readiness/deletion rechecks and bounded query-coverage reranking: [chunker](../backend/app/services/chunking_service.py#L25), [retrieval](../backend/app/services/retrieval_service.py#L61). |
| Citations | Exact source text/ranges, stable IDs and used-label validation; unknown/missing labels fail: [citation service](../backend/app/services/citation_service.py#L40), [span regressions](../backend/tests/test_retrieval_accuracy.py). |
| Provider failure integrity | Demo/live separation, required successful stream completion and malformed-vector rejection: [generation](../backend/app/services/llm_service.py#L18), [provider tests](../backend/tests/test_provider_integrity.py). |
| Frontend safety | Source highlighting checks exact spans; raw HTML/images disabled in answer Markdown and print export escaped: [message renderer](../frontend/src/components/chat/ChatMessage.tsx#L132), [exports](../frontend/src/lib/export.ts), [frontend tests](../frontend/tests/p0.test.mjs). |
| Error handling and observability | Server IDs, generic unexpected errors, bounded timing labels and no new paid sink: [request telemetry](../backend/app/core/telemetry.py), [stage diagnostics](../backend/app/core/diagnostics.py). |
| Deployment | Non-root, capability-dropped containers, loopback ports, explicit readiness, pinned base digests and dependency constraints: [Compose](../docker-compose.yml), [Dockerfiles](../backend/Dockerfile), [CI](../.github/workflows/ci.yml). |
| Browser acceptance | Real PDF upload, demo query, source highlight, keyboard tabs/focus, failed/truncated streams and retry at two widths: [Chromium tests](../frontend/e2e/workspace.spec.ts). |

## Remaining findings

| ID | Severity | Finding, evidence and practical consequence | Recommended next action |
| --- | --- | --- | --- |
| H1 | **High** | No per-user ownership or tenant isolation. [Auth](../backend/app/core/auth.py#L1) grants a shared workspace; [SQLite schema](../backend/app/services/document_repository.py#L33) has no tenant/membership model. A token holder can access every corpus document. | Keep the demo private/synthetic. Implement the [access-model acceptance specification](access-model.md) end to end before multi-user/customer use. |
| H2 | **High** | Runtime citation validation is syntactic, not semantic entailment. [Label selection](../backend/app/services/citation_service.py#L77) checks markers, not whether each factual statement is supported. [Evaluation scoring](../backend/evaluation/scoring.py#L40) uses approved aliases and gold evidence; live-provider accuracy remains unmeasured. | Independently review a held-out corpus and measure real-provider claim support/refusal before making reliability claims. Do not describe similarity as confidence. |
| M1 | **Medium** | PDF processing has byte/page/text/decompression limits and token screening, but native parsing runs in-process/thread workers rather than a confined parser process with a hard CPU/memory budget: [PDF parser](../backend/app/services/pdf_service.py#L39), [ingestion](../backend/app/services/document_service.py#L148). Screening is not malware certification. | Add isolated parsing and resource/load tests before accepting arbitrary public uploads. Existing bounds reduce risk; no exploit was demonstrated in this review. |
| M2 | **Medium** | Deployment remains single-writer and rate limits/counters are process-local: [workspace lock](../backend/app/core/workspace_lock.py#L11), [rate limiter](../backend/app/core/rate_limiter.py#L8). No distributed workers, queue, shared quotas or load/SLO evidence. | Retain one backend process. Benchmark representative files/concurrency before designing managed/distributed storage and ingestion. Do not scale replicas against these volumes. |
| M3 | **Medium** | PII masking is a small regex set, not comprehensive DLP: [patterns](../backend/app/core/security.py#L21), [prompt construction](../backend/app/services/rag_service.py#L75). Prompts delimit document instructions but cannot guarantee prompt-injection resistance. | Keep demo mode for public examples. Review data-transfer policy and adversarial cases before live use with sensitive documents. No tool execution or provider-secret access is exposed to the generator. |
| M4 | **Medium** | Source PDFs, SQLite/vector data and snapshots are not application-encrypted. Lifecycle logs can include filenames/paths and parse exceptions: [source storage](../backend/app/services/document_service.py#L74), [parser logging](../backend/app/services/pdf_service.py#L42), [snapshot copy](../backend/operations/snapshot.py). | Use OS/volume encryption, private storage/backup permissions, deliberate retention and restricted logs. New request logs exclude content; that is not universal third-party log redaction. |
| M5 | **Medium** | Evaluation is small/synthetic, candidate search is bounded, and lexical reranking uses English stop words: [dataset](../backend/evaluation/dataset.json), [ranker](../backend/app/services/ranking_service.py#L13), [candidate bound](../backend/app/services/retrieval_service.py#L70). No independent multilingual or corpus-scale evidence. | Expand reviewed questions and corpus/language coverage. Preserve existing fixtures and report improvements separately rather than tuning against a renamed "holdout". |
| M6 | **Medium** | Dependency consistency and npm auditing are present, but `pip check` is not Python CVE scanning. No complete SBOM/image vulnerability gate or load/penetration test was performed: [CI](../.github/workflows/ci.yml), [dependency gate](../backend/operations/dependencies.py). | Add reviewed open-source Python/image scanning and a maintenance policy when extending the deployment scope. Do not interpret a green build as a vulnerability-free system. |
| L1 | **Low** | OCR and comparison matrices are absent; feedback buttons are client-local rather than durable evaluation records: [empty-text rejection](../backend/app/services/document_service.py#L150), [comparison response](../backend/app/services/rag_service.py), [feedback state](../frontend/src/components/chat/ChatMessage.tsx#L29). | Keep these limits visible. Add features only with explicit persistence/quality requirements; never substitute successful mock output. |
| L2 | **Low** | The toolbar is dense at intermediate widths and the narrow inspector intentionally overlays chat. Keyboard tests cover 1280px/768px, not every viewport, screen reader or WCAG criterion: [header](../frontend/src/components/layout/Header.tsx), [browser config](../frontend/playwright.config.ts). | Conduct independent visual/assistive-technology review and phone-width testing. Screenshots are not accessibility certification. |
| L3 | **Low** | Release manifests and snapshot hashes are unsigned. Matching a manifest does not authenticate its author or guarantee environment/provider compatibility: [release utility](../backend/operations/release.py), [P5 limits](p5-roadmap.md). | Trust reviewed commits and fully passing runs; preserve private configuration separately. Add signed artifact provenance if the threat model requires it. |

## Validation and limits of evidence

- Local backend suite: **240 passed**, including authorization, restart/crash recovery, deletion,
  chunk/offset coverage, ranking, citation contracts, malformed providers, snapshots and provenance.
- Frontend baseline: **13 regressions** for SSE parsing, API errors/auth, safe exports, exact highlights
  and accessible tabs. Browser acceptance passes at the normal CI viewports; portfolio capture adds a
  1600px desktop run and retains 768px narrow coverage. Tests use synthetic documents/demo mode.
- Current `npm audit --audit-level=high`: **zero reported vulnerabilities** at review time. This is
  point-in-time registry evidence, not a claim covering Python, OS images or undisclosed defects.
- Docker lifecycle and hosted CI are release gates. The preceding runtime baseline passed
  [Actions run 48561105192](https://github.com/Muneeb786-hub/AI-Document-Chat-RAG/actions/runs/48561105192).
  The portfolio commit's workflow must also pass before presenting it as the final tested release.
- No coverage percentage, model-accuracy percentage, throughput or latency SLO is claimed. No paid
  provider requests, customer-data tests, public rollout or independent security certification occurred.

## Recommended order after portfolio acceptance

1. Keep the current synthetic demo and shared-workspace disclosure; present the implementation and
   test evidence accurately. Documentation/screenshots are updated in this portfolio commit.
2. Before customer data: resolve H1/H2 for the intended access/accuracy scope, decide data-transfer,
   encryption/retention requirements and add parser confinement/security review.
3. Before public traffic: select a deployment target, configure HTTPS/secrets/monitoring/backups,
   load-test, then design distributed ingestion only if measurements justify it.

Working persistence and retrieval do not need a rewrite to polish this portfolio. The next production
increment should be driven by an explicit target and threat model, rather than inventing phase labels
or treating completed repository milestones as enterprise certification.

## Subsequent High-finding remediation

The findings above record the audited `ff0d832` baseline. A later remediation adds optional personal
credentials, durable private-corpus scoping, explicit legacy-owner migration and a quotation-only live
answer contract. See [migration, tests and remaining limits](high-findings-remediation.md). Legacy mode
remains shared and is not safe for mutually untrusted users. Quotation fidelity does not establish
question relevance, real-world truth or general semantic entailment; structured fields remain explicitly
unverified. Do not treat this addendum as independent production certification.


## Subsequent Medium-finding remediation

M1–M6 now have additional controls, tests and release evidence described in the
[Medium remediation guide](medium-findings-remediation.md). These include bounded isolated parsing,
persistent local quotas/admission, default-deny external AI transfers, private permissions/log cleanup,
separate multilingual and scale regressions, and Python/image advisory scanning with image SBOMs.
The original table is historical evidence; it must not be read as the current implementation inventory.

Residual gates remain explicit: application data is not encrypted by this code, regex masking is not
DLP, the backend remains single-host, model/multilingual quality is not independently measured, and
unpatched Chroma/orjson advisories have narrowly scoped expiring reachability decisions. See the guide
and retained scan artifacts before extending deployment scope. No production certification is implied.


## Subsequent Low-finding remediation

L1–L3 now have scoped fixes described in the [Low remediation guide](low-findings-remediation.md):
durable private client-reported feedback, a document-ID-based retrieved-evidence comparison table,
explicit searchable-PDF/OCR boundaries, phone-width and modal keyboard regressions, post-gate hosted
release attestations and optional trusted-key offline manifest/snapshot signatures. OCR is deliberately
unsupported, inferred comparison metrics are not fabricated, and accessibility/answer accuracy are
not independently certified. Legacy unsigned snapshot CLI restores require explicit acceptance.
