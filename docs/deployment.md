# Deployment runbook

1. Copy `.env.example` to `.env` at the repository root. Generate and set `WORKSPACE_ACCESS_TOKEN`
   (32+ random characters). Select `APP_MODE=live` with a real OpenAI key or explicitly select demo.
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
second writer, and rate-limit state is still process-local. Shared workers, backup automation and a
deployment pipeline remain follow-up work. See `document-lifecycle.md` for coordinated backup/restore.
Relative storage paths always resolve from the backend directory; absolute Docker paths are unchanged.
Container healthchecks establish liveness. `/api/v1/ready` also checks metadata access and returns 503
when storage is unavailable; it does not establish retrieval accuracy or provider availability. No production
rollout is authorized by local code changes alone.

When running Uvicorn directly, use `--no-proxy-headers`; only enable proxy header processing with an
explicit trusted proxy allowlist. Do not publish the workspace token through `NEXT_PUBLIC_` settings.
