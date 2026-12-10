# P5 priorities and release provenance

P5 starts with maintainability and release integrity after the verified P4 browser baseline.
The supported application remains a single-worker, shared-token workspace; no paid resources
or provider calls are required for the work below.

1. Release provenance: identify the exact tested commit, application/configuration fingerprint and
   dependency locks. Require verification before demos and rollout; distinguish source fingerprints
   from signed artifact attestations and container image digests.
2. Dependency maintenance: review advisories, update constraints/lockfiles and base digests together,
   run the complete suite and preserve an explicit rollback path. Do not enable automatic merging
   or paid vulnerability services as a substitute for review.
3. Recovery compatibility: record release identity alongside private backup records, then exercise
   restore against compatible application/index versions. Never restore over a valuable workspace.
4. Future release acceptance: retain the free demo/browser baseline, reviewed evaluation fixtures
   and operator checks; track multi-user isolation and public deployment separately.

## Implemented in the first increment

`backend/operations/release.py` generates a deterministic source-only manifest containing the full
Git commit, per-file SHA-256 hashes and an aggregate fingerprint. Inputs include application and
operator source, frontend source, dependency files, Dockerfiles/ignore rules, Compose, frontend
configuration and CI workflows. Environment files, runtime storage, uploaded documents, build output
and node_modules are excluded. File contents, credentials, host paths and document data are never
serialized. Symbolic-link inputs and invalid commit IDs are rejected.

The CLI requires a clean checkout and writes outside it. Verification recomputes the manifest and
rejects a different commit or source tree; it does not silently update a mismatched record.
From a clean checkout, in `backend/`:

```sh
python -m operations.release --root .. --output /tmp/release-manifest.json
python -m operations.release --root .. --verify /tmp/release-manifest.json
```

CI generates and verifies this manifest after backend regressions and publishes the small source-only
JSON as a seven-day artifact. Treat it as release evidence only when the **entire** workflow, including
Docker and browser tests, passes on that commit. Artifact creation alone does not prove a passing run.
Regression tests check determinism, source/commit drift, secret/data exclusion and link rejection.

The manifest is not a signature, SBOM, vulnerability scan or guarantee that an image was built from
these inputs. Anyone able to modify both source and manifest can produce a new match. Store reviewed
release identity separately and verify trusted workflow results. Backup tooling and storage formats
remain unchanged. Later priorities above remain P5 work; this increment does not certify enterprise
production readiness or automatically deploy anything.
