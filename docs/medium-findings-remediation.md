# Medium-finding remediation and deployment boundary

This increment addresses M1–M6 from the historical [audit](final-technical-audit.md), preserving the
private corpus, lifecycle journal, source bytes, offset contracts and offline demo. It adds no paid
infrastructure or model calls. This is an engineering review, not a penetration test or certification.

| Finding | Changes and evidence | Remaining boundary |
| --- | --- | --- |
| M1: parser resources | [Disposable parser](../backend/app/services/pdf_worker.py) and [parent supervisor](../backend/app/services/pdf_service.py): fixed CPU, address-space, wall-time, output and descriptor budgets; no inherited provider credentials; Linux seccomp uses an allowlist for memory/clocks/existing-descriptor I/O after trusted imports; new files/sockets/processes, filesystem mutation and cross-process signals are denied. Tests exercise real allocation/descriptor/CPU failures and timeout kill/reap/recovery. | Linux/non-root containers are the validated target. This is a restricted process under the same OS user, not a VM or a guarantee against native/kernel exploits. Byte/token screening is not malware certification. |
| M2: local limits/capacity | [Atomic SQLite quotas](../backend/app/core/rate_limiter.py) persist across restarts and use authenticated stable user IDs; legacy mode uses the ASGI peer, never forwarded headers. Admission rejects excess ingestion/query work with 429 before body parsing, and retains the existing one-writer lock. [Load probe](../backend/operations/load_check.py) measures a disposable corpus. | One backend process, one host, local volumes only. Quotas are not a distributed service. No production SLO or live-provider latency is claimed. Do not add replicas or share these volumes over network storage. |
| M3: outbound policy | [Default-deny provider policy](../backend/app/core/data_policy.py), masking in **both embedding and generation adapters**, additional modern key/PEM/database credential patterns, Unicode-evasion and adversarial-quotation tests. | Regex masking is best effort, not comprehensive PII/DLP. Names, addresses and arbitrary identifiers can remain. Live use requires a reviewed data-transfer policy and explicit operator consent; the public example stays offline and synthetic. |
| M4: storage/log privacy | Private 0700 directories/0600 files, process umask 077, permissions tightened on startup and snapshot/restore, source/filename/path/native-error text removed from lifecycle logs. Existing deletion still removes sources/vectors and retains minimal tombstones. | These controls are **not encryption**. Require encrypted host/volume/backup storage for confidential data. Host administrators and backups retain access; deletion does not erase retained snapshots or guarantee secure SSD erasure. |
| M5: evaluation breadth | Unchanged baseline plus separate Spanish/French/German [regression expansion](../backend/evaluation/multilingual.json), exact source/scorer checks, and a 150-distractor-page restart/deletion test. Scopes up to 256 chunks use bounded exact cosine scoring to prevent demonstrated ANN misses; larger scopes retain the existing bounded ANN/reranking path. Source vectors and owner scope are unchanged. | Added examples are authored regression fixtures, **not independently reviewed holdout data**. Demo vectors are lexical. Cross-language semantic retrieval, Arabic/CJK quality, large customer corpora and live generation accuracy remain unmeasured. |
| M6: dependency/image evidence | Isolated pinned pip-audit, digest-pinned Trivy without Docker-socket access, full Python/OS inventory and CycloneDX image SBOMs, retained raw advisory reports, and [fail-closed review gate](../backend/operations/vulnerability_gate.py). Tests reject new IDs, changed package versions, expired exceptions and skipped inventories. | Unpatched OS advisories remain prominently reported, alongside narrow expiring Python decisions below. Green CI is not a claim of zero vulnerabilities. |

## Running and upgrading safely

Use the existing offline setup (`APP_MODE=demo`). `ALLOW_EXTERNAL_AI=false` is the default. A live
operator must explicitly set `ALLOW_EXTERNAL_AI=true` **and** the existing credentials/provider key.
This acknowledges that chunks (during embedding), questions and retrieved excerpts are sent to the
provider. Never use this flag as proof that a document is safe to send. No key or customer content is
needed for this change's tests. Provider policy changes create a new live index identity: existing
sources/metadata remain, and the normal explicit **rebuild** operation creates masked embeddings.
Demo index identity is unchanged. Never silently reuse vectors made before an outbound policy change.

Take a coordinated offline backup before upgrading valuable data. Source/vector directories and
snapshot roots are tightened to owner-only POSIX access. Run under the same storage owner; do not
run as root. Existing shared-user filesystem workflows must migrate deliberately. Windows is not a
supported confined-parser target. On native macOS, the parent samples the parser's resident memory
and the worker checks peak resident memory before returning a result. Sampling can miss a brief
spike while the worker is active. Use the Linux container for syscall confinement and a hard
address-space limit.

Parser defaults: 10 CPU seconds, 20 wall seconds, a 512 MiB memory budget, at most two child
processes, and bounded JSON output. A legitimate complex PDF can hit these bounds; errors remain visible and
stored sources can be retried or deleted. The bounds are configurable within validated ranges in
[settings](../backend/app/core/config.py). No parser timeout substitutes a successful empty result.

SQLite quotas apply 15 upload/rebuild requests and 45 query/generation requests per 60 seconds.
Personal mode keys them to stable owners; rotating a token does not reset a user's quota. Legacy
mode keys them to the peer IP. Corrupt/unavailable quota storage fails closed with 503. Wall-clock
rollback can conservatively prolong throttling. Admission limits are two ingestions and eight query
requests by default, with immediate retryable 429 responses and no unbounded waiting queue. Quotas
and counters do not replace a reverse proxy, network limits or a public-service abuse review.

## Reproducing free evidence

From `backend` with existing pinned dependencies:

```sh
python -m pytest -q tests
python -m evaluation.run --output /tmp/retrieval-report.json
python -m evaluation.run --dataset multilingual --output /tmp/multilingual-report.json
python -m operations.load_check --output /tmp/load-report.json
```

Evaluation and load CLIs use disposable storage, clear provider keys, and force demo mode by default.
Reports separate retrieval recall from model quality. The ASGI load probe reports accepted/busy counts,
ingestion p95 and query p50/p95. It does not measure TCP/TLS, many machines, a production-sized corpus,
or live-model performance; do not reuse its timings as an availability or throughput promise.
GitHub Actions stores these reports, image SBOMs and raw scanner results for seven days.

## Advisory review, not blanket suppression

[pip-audit](https://github.com/pypa/pip-audit) scans every pinned Python dependency; every finding
blocks unless it matches an exact package/version/advisory decision. Skipped lookups and missing
reports fail. [Trivy](https://trivy.dev/docs/latest/guide/references/configuration/cli/trivy_image/)
scans both built images; unreviewed High/Critical/Unknown language findings and OS findings with an available distribution fix block. Unpatched OS findings have their own `unpatched_os` report section, are counted prominently, and remain a customer-deployment review gate; lower severities also remain in the full report. No blanket `ignore-unfixed` scanner flag or severity-based Python exclusions are used.

The first real scan found upstream advisories in Chroma 1.5.9 and orjson 3.13.0 with no listed fixed
release. The [explicit exceptions](../security/advisory-exceptions.json) expire **8 January 2027**.
They were reassessed on 23 December 2026: PyPI still lists 1.5.9 and 3.13.0 as the latest releases, OSV
lists no fixed release for the eight known vulnerabilities, and the embedded-only regression still passes.
The gate rejects an exception on its expiry date, so 7 January 2027 is the last day it is accepted.
They are restricted to this deployment's **embedded Rust-only** storage path. Chroma HTTP/RBAC
server routes, HTTP clients, custom remote embedding functions and direct orjson serialization are
unsupported. The vector client explicitly selects the Rust implementation and disables collection
embedding functions; regressions make orjson operations raise during real ingestion/search/deletion.
These are reachability mitigations and temporary risk decisions, **not patched upstream packages**.
Do not enable the affected features or process customer data under an assumed general exemption.

Container bases move to digest-pinned Debian trixie images; builds apply available distribution security updates and update build tooling. This reduces fixable base-image findings, but does not promise reproducible OS package bytes or remove unpatched distribution advisories. Exact built image inventories are recorded in SBOMs. Runtime images omit pip/ensurepip and npm/npx: these are build-time installers, not application features. This also removes npm tooling CVEs and an obsolete setuptools build-component record inside pip’s vendored SBOM; installed setuptools is updated. Install dependencies on the host or during image builds, never inside a running service container.

Review upstream fixes and scanner artifacts weekly and before every release. New versions/advisories
or expired decisions fail the gate and require renewed evidence. Upgrade only with lifecycle,
private-corpus, source-offset and retrieval regressions passing; remove exceptions when a verified
fix exists. Independently review this reachability assessment before broadening deployment scope.

## Operator requirements still open

Enable and verify host/volume encryption through your operating system or deployment provider; this
change does not change laptop security settings. Keep snapshots on encrypted private storage with an
explicit retention period (for example, seven daily snapshots for synthetic demos), delete superseded
copies deliberately, and test restore. Store real credential registries outside Git and snapshots.
Review HTTP/third-party log settings separately; application log cleanup cannot guarantee universal
third-party redaction. Independent security testing, sensitive-data governance and a real reviewed
multilingual corpus remain requirements before customer/public production use.
