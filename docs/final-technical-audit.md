# Technical audit of 11 December 2026

> **Historical record.** It describes commit `d88a9d3`, before accounts, roles, saved conversations, usage limits and simulated billing.
> For the current state see the [README](../README.md), the [case study](case-study.md) and the [advisory review](advisory-review.md).

Reviewed **11 December 2026** against runtime commit `d88a9d3`. The accompanying portfolio update
changes documentation and screenshot capture only. This consolidates the earlier `ff0d832` audit;
its original findings are historical, not the current feature inventory. Detailed remediation and
migration notes remain linked below.

**Verdict:** ready for a clearly scoped, synthetic-data engineering portfolio demonstration.
Not independently validated for unrestricted enterprise/customer production. No new Critical defect
was demonstrated in this review; this is not proof of absence. No paid services or live model calls
were used. Working security, persistence and retrieval do not require a rewrite.

## Implemented controls and evidence

| Area | Current implementation and source evidence |
| --- | --- |
| Architecture/storage | Next.js 16/React 19, FastAPI, SQLite lifecycle journal, persistent source PDFs and embedded Chroma. [Repository](../backend/app/services/document_repository.py), [workspace lock](../backend/app/core/workspace_lock.py). One backend writer, not a distributed storage service. |
| Authentication/authorization | Personal bearer credentials with hashed comparisons, expiry and private owner scoping; explicit migration for legacy documents. Shared-token mode remains deliberately shared. [Identity](../backend/app/core/identity.py), [auth](../backend/app/core/auth.py), [migration guide](high-findings-remediation.md). No SSO/password signup/collaborative roles. |
| Document lifecycle | Durable ingest/retry/delete/tombstones and restart recovery; eligibility and ownership rechecked around retrieval/deletion. [Document service](../backend/app/services/document_service.py), [lifecycle tests](../backend/tests/test_document_lifecycle.py). |
| Parser/security | Fresh bounded parser child processes, CPU/memory/wall-time limits and Linux syscall allowlist. Persistent local quotas/admission; default-deny external AI transfers and best-effort masking. [Parser parent](../backend/app/services/pdf_service.py), [worker](../backend/app/services/pdf_worker.py), [config](../backend/app/core/config.py), [Medium controls](medium-findings-remediation.md). Container confinement is not independent exploit certification. |
| Retrieval/citations | Page-local Unicode code-point spans with exclusive ends, stable source labels and exact snippets. Exact search for small eligible scopes, bounded approximate candidates for larger scopes, query-coverage reranking and deletion checks. [Chunker](../backend/app/services/chunking_service.py), [vector store](../backend/app/services/vector_store.py), [retrieval](../backend/app/services/retrieval_service.py). |
| Answer integrity | Demo uses lexical embeddings/literal excerpts. Live answers require validated complete source quotations or refusal; provider errors/incomplete streams fail visibly. [Quotation checks](../backend/app/services/answer_support.py), [RAG](../backend/app/services/rag_service.py), [provider regressions](../backend/tests/test_provider_integrity.py). Fidelity is not relevance or real-world truth. Structured fields remain explicitly unverified. |
| Feedback/comparison | Durable private client-reported votes, ownership checks, bounded retention and document-deletion cleanup. Comparison columns use immutable IDs and actual retrieved excerpts, including same-named files. [Feedback](../backend/app/services/feedback_service.py), [tests](../backend/tests/test_feedback.py), [Low controls](low-findings-remediation.md). Chat history remains memory-only. |
| Frontend/accessibility | Exact span highlighting, escaped exports, restricted Markdown, visible failures, native narrow-screen modals and keyboard focus return. [Chat renderer](../frontend/src/components/chat/ChatMessage.tsx), [browser flows](../frontend/e2e/workspace.spec.ts). OCR remains unsupported; screenshots do not certify accessibility. |
| Operations/supply chain | Non-root containers, capability drops, loopback ports, readiness, pinned base digests, Python/image advisory gates and SBOMs. Offline checksummed snapshots, trusted-key signatures and post-gate GitHub source-manifest attestations. [Compose](../docker-compose.yml), [workflow](../.github/workflows/ci.yml), [snapshot](../backend/operations/snapshot.py), [signature scope](low-findings-remediation.md). Attestation does not sign published container images. |

## Remaining findings and deployment gates

| ID | Severity | Evidence and practical limit | Next action |
| --- | --- | --- | --- |
| R1 | **High — customer deployment gate** | Known Chroma/orjson advisories have exact embedded-only reachability exceptions expiring **8 January 2027**. Image reports retain unpatched OS findings. [Exceptions](../security/advisory-exceptions.json), [scan policy](../.github/workflows/ci.yml). Passing CI means the policy passed, not zero vulnerabilities. | Reassess before expiry/customer deployment, apply upstream fixes when available and retain embedded-only restrictions. Do not extend exceptions automatically. |
| R2 | **Medium** | Independent answer-quality evidence is missing. The 16-case baseline and nine supplemental language cases are synthetic; acceptance variations are not a hidden independently reviewed holdout. [Evaluation definitions](evaluation.md#metric-definitions-and-limits). | Add independently reviewed domain questions, larger corpora and adversarial cases before broad accuracy claims. Live-model accuracy remains unmeasured. |
| R3 | **Medium** | Single-host writer/storage and bounded larger-scope candidate search remain intentional. Persistent quotas and a synthetic ASGI load probe exist, but do not establish TLS/network/customer workload SLOs. [Lock](../backend/app/core/workspace_lock.py), [vectors](../backend/app/services/vector_store.py), [load probe](../backend/operations/load_check.py). | Measure representative workloads and recovery. Do not add replicas against shared embedded volumes; design queues/distributed storage only when justified. |
| R4 | **Medium** | Deployment requires operator-managed HTTPS, secrets, encryption, backup retention and monitoring. Regex masking is not complete DLP; private corpus isolation requires personal credentials, not the shared demo token. [Security](security.md), [deployment](deployment.md), [access model](access-model.md). | Configure and independently review these controls before customer data or public traffic. App permissions/signatures are not data encryption. |
| R5 | **Low** | OCR, SSO/collaborative roles and durable chat history are unsupported. Feedback is client-reported; comparisons are evidence tables, not verified inferred metrics. Keyboard/browser regressions are not a screen-reader/WCAG audit. [Feature boundaries](low-findings-remediation.md). | Keep scope explicit; add capabilities only with a real requirement and appropriate tests. |

## Verification and practical limits

The exact runtime baseline passed [Actions run 48805757017](https://github.com/Muneeb786-hub/AI-Document-Chat-RAG/actions/runs/48805757017):
**297 backend tests, 14 frontend regressions, six Chromium flows**, plus Docker restart/deletion,
private-corpus checks, evaluations, synthetic load checks, security policy and provenance jobs.
Normal browser widths are 1280, 768 and 390 px; portfolio capture additionally uses 1600 px desktop.
Fresh captures exercise the same real demo upload/query/highlight/feedback/comparison flows.

At that scan, Python review accepted nine explicit advisory findings. Backend/frontend image reviews
retained 64/63 unpatched OS findings and 124/121 lower-severity findings respectively; backend also
accepted four scoped advisory findings. Counts are point-in-time reports, not unique exploitable app
bugs or a claim that all packages are safe. Inspect each new run's reports and exception expiry.

Use the latest successful `main` run for the published release; baseline counts are not a coverage
percentage. Artifact attestations authenticate the source manifest's workflow identity, not model
accuracy. No throughput/SLO, independent penetration-test, compliance or multilingual-generalization
claim is established. No customer data or provider requests were used for the portfolio captures.

## Closure of the earlier audit

- **H1:** private ownership implemented; shared mode remains shared. **H2:** runtime output narrowed
  to supported quotations/refusal; independent semantic-quality evidence remains R2.
- **M1–M6:** parser confinement, persistent quotas, transfer consent/masking, private permissions/log
  cleanup, expanded synthetic evaluation and Python/image scanning implemented. Residual limits are R1–R4.
- **L1–L3:** persistent feedback, evidence matrices, phone/modal checks and signed provenance added.
  OCR and independent accessibility review remain R5.

See [High migration](high-findings-remediation.md), [Medium controls](medium-findings-remediation.md)
and [Low controls](low-findings-remediation.md) for exact behavior, regression evidence and limitations.
The earlier README/audit contradictions are consolidated in this update. Publish from the reviewed
`main` merge, demonstrate the synthetic workflow and retain these limits alongside the screenshots.
