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

## Remaining P5 baseline completion

Snapshots can now be bound to a verified release manifest. Pass both `--release-root` and
`--release-manifest` to the backup command; the CLI verifies a clean checkout and records only the
commit and source fingerprint in a version-2 snapshot. Restore requires the same verified identity
and rejects mismatches before creating either destination. Version-1 snapshots remain usable through
the existing unbound workflow, but cannot claim release verification. No existing snapshot or database
is automatically migrated, overwritten or deleted.

From `backend/`, with the backend stopped and the release manifest generated from a clean checkout:

```sh
python -m operations.snapshot backup --vectors /storage/vectors/demo --uploads /storage/uploads/demo --snapshot /backups/release-001 --release-root .. --release-manifest /tmp/release-manifest.json
python -m operations.snapshot restore --vectors /restore/vectors/demo --uploads /restore/uploads/demo --snapshot /backups/release-001 --release-root .. --release-manifest /tmp/release-manifest.json
```

Matching source identity is a conservative release gate, not proof of runtime configuration
compatibility: environment settings and provider availability are deliberately not part of a public
manifest. Preserve the private deployment configuration separately. The existing collection identity
and ready-index rules still quarantine incompatible vectors. Restore initially with the original
release/configuration into fresh storage, verify metadata, source hashes and retrieval, then test an
upgrade separately. Do not bypass a mismatch by editing backup metadata or overwriting an old backup.
Snapshots and release manifests are integrity records, not authenticated signatures or encryption.

The offline `python -m operations.dependencies` gate checks exact direct pins against normalized
constraint names and rejects ranges, duplicates, missing entries and version drift. CI also runs
`pip check` after installation and retains the npm security gate. The consistency gate is not a
resolver, complete lock validator or vulnerability scanner. Neither dependencies nor base digests
are automatically updated or merged.

## Maintenance and rollback procedure

1. Review npm advisories and the Python package/base-image release notes without enabling paid
   services. Create an isolated branch; preserve the last passing commit and its private backup.
2. Update direct pins and constraints deliberately using a disposable environment. Update the npm
   lockfile with compatible changes; avoid an unreviewed forced major upgrade. Review base-image
   digests for both AMD64 and ARM64 before changing them.
3. Run consistency checks, pip check, all regressions, evaluation, build, Docker lifecycle and browser
   acceptance. Generate release provenance only from the clean committed tree. A manifest artifact
   is accepted only alongside a fully passing workflow on that exact commit.
4. Drill restore with the original release before upgrading a copy. Confirm document IDs, creation
   times, hashes, source offsets, retrieval and deletion. Keep single-worker and shared-token boundaries.
5. Roll back application code/images only when data compatibility is established; otherwise restore
   a coordinated backup into new empty storage using its original release and private configuration.

This completes the repository-level no-cost P5 baseline: provenance, maintenance gates/procedure and
release-aware recovery checks. Paid scanning, cloud backups, signed image attestations, public rollout,
per-user isolation and independent security certification are not enabled or claimed complete.
