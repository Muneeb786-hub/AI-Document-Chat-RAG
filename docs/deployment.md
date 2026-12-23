# Deployment runbook

1. Copy `.env.example` to `.env` at the repository root. Generate and set `WORKSPACE_ACCESS_TOKEN`
   (32+ random characters). Select demo for offline use. Live use requires `APP_MODE=live`, a real provider key and explicit `ALLOW_EXTERNAL_AI=true` after reviewing the [outbound data policy](medium-findings-remediation.md).
2. Configure `NEXT_PUBLIC_API_URL` to the API origin reachable from the visitor's browser before the
   frontend build. Docker defaults to `http://localhost:8008`; local frontend development defaults to
   `http://localhost:8000`. Set allowed browser origins in `BACKEND_CORS_ORIGINS`.
3. Run `docker compose up --build`. Backend port 8008 is loopback-only; frontend uses port 3002.
   For remote deployment put the services behind an HTTPS reverse proxy and keep the origin private.
4. Enter the workspace access token in the UI. It is not saved across reloads.
5. Verify upload -> search -> inspect real source chunks -> delete. Check unauthenticated API requests
   return 401 and provider failures are visible. Confirm the displayed live/demo label.

The backend and frontend containers run as non-root users. Existing root-owned volumes may require
an operator-managed ownership adjustment before upgrading. Back up volumes before changing ownership.
No automatic data deletion or ownership migration is performed by this patch.

Persistent named volumes store source PDFs and Chroma data. Demo mode appends `demo/` to each storage
path. Legacy vector collections are retained but quarantined because they may contain incompatible
fallback vectors; re-upload source PDFs into the versioned index.

Document metadata persists in SQLite within the Chroma volume. Startup reconciles incomplete
operations before serving requests. Use a single backend process: an OS workspace lock rejects a
second writer, and rate-limit state is still process-local. Shared workers, backup automation and automated production rollout remain follow-up work. See `document-lifecycle.md` for coordinated backup/restore.
Relative storage paths always resolve from the backend directory; absolute Docker paths are unchanged.
Container healthchecks gate storage readiness. `/api/v1/ready` also checks metadata access and returns 503
when storage is unavailable; it does not establish retrieval accuracy or provider availability. No production
rollout is authorized by local code changes alone.

When running Uvicorn directly, use `--no-proxy-headers`; only enable proxy header processing with an
explicit trusted proxy allowlist. Do not publish the workspace token through `NEXT_PUBLIC_` settings.

## P2 build and release gates

`.github/workflows/ci.yml` runs backend regressions and the offline retrieval benchmark, frontend
regressions/lint/production build, then builds both containers. A disposable demo workspace checks
anonymous denial, browser availability, upload/search, backend restart with preserved volumes,
retrieval of the same document ID and deletion. CI removes only its own disposable Compose volumes.
It receives no production credentials and does not publish images or deploy to a server.

Backend direct and transitive versions are pinned with `requirements.txt` and `constraints.txt`.
Both base images are pinned to verified multi-platform index digests. Update these deliberately
and rerun CI; pins reduce drift but do not constitute a vulnerability audit.
Python 3.12 and Node 22 are used by Docker and CI. Both ports bind to loopback by default. Containers
drop Linux capabilities, disallow privilege escalation, use an init process and allow graceful shutdown.
Backend startup gating uses `/ready`; liveness remains separately available at `/health`.

For a release, require the workflow to pass on the exact commit (configure branch protection in
GitHub), back up both volumes together with the backend stopped, build the frontend with its public
HTTPS API origin, then deploy behind a TLS reverse proxy. Preserve volume names/project identity.
Do not use `docker compose down --volumes` on a real workspace. Roll back application images only
with a compatible schema/index; restore a coordinated backup if storage compatibility changed.
The frontend public API origin is baked into its build: changing the runtime variable alone cannot
change it. Allow long response/read timeouts and disable proxy buffering for streamed chat.

Local validation cannot establish container behavior without a running Docker daemon. Treat CI image
build and container smoke results as release blockers. This first P2 increment supplies CI and a release
procedure; registry publishing, protected production environments and deployment credentials require
a chosen hosting target and remain unconfigured. Single-worker/shared-token limitations still apply.

Compose uses project-scoped container names so an isolated verification project can coexist with an
existing stopped workspace. Local verification on Docker Desktop (Linux ARM64) built both images and
passed readiness, anonymous denial, upload/retrieval, restart persistence and deletion checks in a
separate demo project. This does not substitute for the Linux AMD64 GitHub runner: hosted Actions also passed the Linux AMD64 test and container jobs after the billing lock cleared.

## Offline backup and restore (no paid services)

Stop the backend first and keep it stopped until the operation finishes. From `backend/`, use the
exact namespace directories containing SQLite, vectors and source PDFs. In demo mode these end in
`demo/`. Do not take a live filesystem copy of SQLite/Chroma while a writer is active.

```sh
python -m operations.snapshot backup --vectors /path/to/vectors/demo --uploads /path/to/uploads/demo --snapshot /backups/release-001
python -m operations.snapshot restore --vectors /restore/vectors/demo --uploads /restore/uploads/demo --snapshot /backups/release-001
```

The utility uses the same workspace lock as the backend, copies both stores, records SHA-256 hashes,
rejects symbolic links/nested paths and publishes the snapshot only after copying succeeds. Restore
validates every file before writing, requires empty destinations and never overwrites an existing
workspace. Keep the backend stopped until both restore copies complete. An interrupted restore is
not automatically rolled back: use fresh empty destinations and retry, then reconfigure storage paths.
The snapshot includes source content; keep it private and use your OS/disk encryption. It contains no
application environment files, and invokes no providers. For named Docker volumes, use an offline
container with both volumes and a writable private backup directory mounted; the same module is
included in the backend image. Do not change ownership of an existing volume without a backup.

Restoring a workspace that uses accounts also ends every session, removes unused invitation, activation
and reset links, and prints the member list. Review that list before starting the backend: an old backup
can bring back people who were removed after it was taken. Snapshots of such a workspace contain email
addresses and password hashes, so protect them like the documents themselves.

## Accounts migration (preview only)

Accounts are being added in stages and cannot be switched on yet. `migrate` and `create-admin` refuse to
run from the command line in this release, because no released mode can open a migrated workspace.

`preview` is available now. Stop the backend, then write a JSON file that maps every current owner ID to an
email address, readable only by you (`chmod 600`). Shared-token documents belong to the owner `legacy`.

```json
{"legacy": "owner@example.com"}
```

```sh
python -m operations.accounts preview --vectors /path/to/vectors/demo --mapping /private/mapping.json
```

It lists the accounts, workspaces and record counts that a migration would create, and changes no records.
It refuses a mapping that misses an owner or gives two owners the same address.

The migration itself requires a matching snapshot, runs in one transaction under the workspace lock, and
compares every record before committing. To roll back, restore the snapshot into empty storage and run the
previous release. Work done after a migration is not in that snapshot and would be lost.

## P2 status and no-cost boundary

The repository now has build/test gates, dependency constraints, digest-pinned containers, runtime
security/readiness checks, restart persistence checks, and tested offline recovery tooling. Run all
gates on the exact release commit. No cloud resources, domain, paid API calls or production rollout
are provisioned. Local demo mode is the no-provider-cost path. Leave spending limits unchanged.

A public HTTPS deployment, hosted backups, production secrets and automated rollout require an
operator-selected target and are not marked complete here. Branch-protection settings also require
repository configuration. Single-worker and shared-workspace limitations remain. This completes the
repository-level P2 baseline, not a claim of enterprise production certification.


Signed release verification and signed/legacy snapshot restore commands are documented in
[Low-finding remediation](low-findings-remediation.md). The snapshot CLI now requires trusted signature
verification by default; add `--allow-unsigned` only when deliberately accepting an old checksum-only
snapshot. Never treat that option as authenticity verification.
