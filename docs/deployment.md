# Deployment runbook

## What is ready, and what is not

| Operation | State |
| --- | --- |
| Offline demo mode with Docker Compose on one machine | Ready. CI builds it, tests it in a browser, restarts it and deletes its data on every change. |
| The same behind your own domain | Not tested. No server, domain, certificate or proxy has been set up for this project. |
| Live answers | Off by default. Built and tested only with scripted providers; answer quality, delay and cost are unmeasured. |
| Backups | The commands below are tested. No schedule and no off-machine copy exist. |

No release may pass its checks from 8 January 2027 until the [dependency exceptions](advisory-review.md) are resolved.

You need, before the first deployment to a server:

- [ ] A Linux machine with Docker and Compose, encrypted storage, and room for the images (about 1.7 GB), documents and backups.
- [ ] Two HTTPS addresses on one site, such as `app.example.com` and `api.example.com`, and a reverse proxy for them.
- [ ] `NEXT_PUBLIC_API_URL` set to the API address **before** the build, and `BACKEND_CORS_ORIGINS` to the website's exact address.
- [ ] A decision between a shared token and [accounts](#accounts). Use accounts for more than one person.
- [ ] `SIMULATED_BILLING=false`, unless every admin may raise their own limits.
- [ ] A place outside the machine for [backups](#offline-backup-and-restore-no-paid-services), and one restore that you have tried.
- [ ] Something that watches `/api/v1/ready` and tells you when it fails.

## Set up and start

This starts the free offline demo mode. To only look at the application, use the [guided demo](demo-walkthrough.md) instead.

```sh
cp -n .env.example .env   # keeps a .env that already exists
python3 -c "import secrets; print(secrets.token_urlsafe(32))"   # put the result in WORKSPACE_ACCESS_TOKEN in .env
docker compose up -d --build --wait
curl --fail http://localhost:8008/api/v1/ready
```

Open http://localhost:3002 and enter the token. In more detail:

1. Copy `.env.example` to `.env` at the repository root. Generate and set `WORKSPACE_ACCESS_TOKEN`
   (32+ random characters), or set up [accounts](#accounts) instead. The example selects demo mode. Live use requires `APP_MODE=live`, a real provider key and explicit `ALLOW_EXTERNAL_AI=true` after reviewing the [outbound data policy](medium-findings-remediation.md).
2. Configure `NEXT_PUBLIC_API_URL` to the API origin reachable from the visitor's browser before the
   frontend build. Docker defaults to `http://localhost:8008`; local frontend development defaults to
   `http://localhost:8000`. Set allowed browser origins in `BACKEND_CORS_ORIGINS`.
3. Run `docker compose up -d --build --wait`. Backend port 8008 is loopback-only; frontend uses port 3002.
   For remote deployment put the services behind an HTTPS reverse proxy and keep the origin private.
4. Enter the workspace access token in the UI. It is not saved across reloads. In accounts mode, sign in.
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
retrieval of the same document ID and deletion. It then migrates two personal corpora in those containers
to accounts and checks sign-in, isolation, roles and invitations in a browser. CI removes only its own disposable Compose volumes.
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
exact directories containing SQLite, vectors and source PDFs. Demo mode keeps these in a `demo/` folder;
live mode uses the configured directories themselves. Do not take a live filesystem copy of SQLite/Chroma while a writer is active.

```sh
python -m operations.snapshot backup --vectors /path/to/vectors/demo --uploads /path/to/uploads/demo --snapshot /backups/release-001
python -m operations.snapshot restore --vectors /restore/vectors/demo --uploads /restore/uploads/demo --snapshot /backups/release-001 --allow-unsigned
```

`--allow-unsigned` is needed because this backup has no signature. Every file is still checked against its recorded
hash, but nothing proves who made the snapshot, so use the option only for backups that you kept yourself. To prove
the origin too, sign the backup as described under [signed snapshots](low-findings-remediation.md#l3-authenticated-provenance-and-optional-signed-snapshots) and restore it with
`--allowed-signers` and `--signer-identity` instead.

The utility uses the same workspace lock as the backend, copies both stores, records SHA-256 hashes,
rejects symbolic links/nested paths and publishes the snapshot only after copying succeeds. Restore
validates every file before writing, requires empty destinations and never overwrites an existing
workspace. Keep the backend stopped until both restore copies complete. An interrupted restore is
not automatically rolled back: use fresh empty destinations and retry, then reconfigure storage paths.
The snapshot includes source content; keep it private and use your OS/disk encryption. It contains no
application environment files, and invokes no providers. Do not change ownership of an
existing volume without a backup.

With Docker Compose the same module runs in the backend image. These commands, from the repository root, back up the
demo-mode volumes and restore them into the new, empty volumes of a second Compose project. For live mode, remove
`/demo` from the four storage paths. The restore does not touch
the original volumes.

```sh
mkdir -m 700 "$HOME/document-chat-backups"
docker compose stop
docker compose run --rm --no-deps -v "$HOME/document-chat-backups:/backups" backend python -m operations.snapshot backup --vectors /app/data/chroma_db/demo --uploads /app/data/uploads/demo --snapshot /backups/release-001
docker compose -p document-chat-restored run --rm --no-deps -v "$HOME/document-chat-backups:/backups" backend python -m operations.snapshot restore --vectors /app/data/chroma_db/demo --uploads /app/data/uploads/demo --snapshot /backups/release-001 --allow-unsigned
docker compose -p document-chat-restored up -d --wait
```

On Linux the container's user (id 1000) must be able to write to that folder. The restored project uses the same ports, so
keep the original stopped, and keep its volumes until you have checked the restored documents.

Restoring a workspace that uses accounts also ends every session, removes unused invitation, activation
and reset links, and prints the member list. Review that list before starting the backend: an old backup
can bring back people who were removed after it was taken. Snapshots of such a workspace contain email
addresses and password hashes, so protect them like the documents themselves.

## Accounts

With `ACCESS_MODE=accounts` people sign in with an email address and password. The default is still
`ACCESS_MODE=token`. The switch to accounts is one-way for a workspace: afterwards tokens cannot open it.

The commands below use demo storage. For live storage remove `/demo` from the paths. Run them from the
repository root, with the same environment as the application.

### New installation

```sh
export ACCESS_MODE=accounts APP_MODE=demo
docker compose build
mkdir -m 700 private    # On Linux: sudo chown 1000 private
docker compose run --rm --no-deps -v "$PWD/private:/private" backend \
  python -m operations.accounts create-admin --vectors /app/data/chroma_db/demo \
  --email you@example.com --links-output /private/links.tsv --app-url http://localhost:3002
docker compose up -d --wait
```

Open the link in `private/links.tsv` to choose a password, then delete that file. Links work once and expire
after 72 hours. Invite everyone else from **Settings**, **Members** in the application. No email is sent.
Repeat `--email` to create more admins, each with a separate workspace. Do this now if you need several: workspaces cannot be
added later. One person can [belong to more than one](access-model.md#accounts-mode) by accepting an invitation.

### Existing installation

1. Stop the backend: `docker compose stop backend`.
2. Create `private` as above. In it, write `mapping.json`, which maps every current owner ID to an email
   address, and run `chmod 600 private/mapping.json`. Shared-token documents belong to the owner `legacy`.

   ```json
   {"legacy": "owner@example.com"}
   ```

3. See what would be created. `preview` changes nothing, and refuses a mapping that misses an owner or gives
   two owners the same address.

   ```sh
   docker compose run --rm --no-deps -v "$PWD/private:/private" backend \
     python -m operations.accounts preview --vectors /app/data/chroma_db/demo --mapping /private/mapping.json
   ```

4. Take a snapshot and keep it: `migrate` requires one that matches the current data.

   ```sh
   docker compose run --rm --no-deps -v "$PWD/private:/private" backend \
     python -m operations.snapshot backup --vectors /app/data/chroma_db/demo --uploads /app/data/uploads/demo \
     --snapshot /private/before-accounts
   ```

5. Migrate. This runs in one transaction and compares every record before committing.

   ```sh
   docker compose run --rm --no-deps -v "$PWD/private:/private" backend \
     python -m operations.accounts migrate --vectors /app/data/chroma_db/demo --mapping /private/mapping.json \
     --snapshot /private/before-accounts --links-output /private/links.tsv --app-url http://localhost:3002
   ```

6. Set `ACCESS_MODE=accounts`, start the application, and send each person their link privately.

To roll back, restore the snapshot into empty storage and use `ACCESS_MODE=token`. Work done after the
migration is not in that snapshot and would be lost.

### Updating a workspace that already uses accounts

If startup says that the workspace needs an update, stop the backend and take a snapshot as in step 4, then:

```sh
docker compose run --rm --no-deps -v "$PWD/private:/private" backend \
  python -m operations.accounts upgrade --vectors /app/data/chroma_db/demo --snapshot /private/before-upgrade
```

It works from any earlier accounts release, adds tables and leaves existing records as they are. Usage counts that did not exist
yet start at zero. Every existing workspace is recorded as having its **original limits**, which are the server's
`WORKSPACE_*` settings, so its limits do not change. The previous release cannot open an updated workspace; to go back, restore the snapshot into empty storage.

### Demonstrating plans

Set `SIMULATED_BILLING=true` with `ACCESS_MODE=accounts` and restart the backend. It is free and needs no outside account.
See [what is simulated](access-model.md#simulated-plans-and-billing). The [guided demo](demo-walkthrough.md) sets all of this up for you.

### Helping people later

These are safe while the application runs. `access-link` writes a new activation or password-reset link:

```sh
docker compose run --rm --no-deps -v "$PWD/private:/private" backend \
  python -m operations.accounts access-link --vectors /app/data/chroma_db/demo \
  --email person@example.com --links-output /private/reset.tsv --app-url http://localhost:3002
```

`disable` and `enable` take only `--vectors` and `--email`. Disabling ends that person's sessions at once.

### Before anyone uses it over the internet

- Serve the website and the API over HTTPS on the same site, such as `app.example.com` and
  `api.example.com`. Browsers do not send the session cookie between unrelated domains.
- List the exact website address in `BACKEND_CORS_ORIGINS`, and pass it as `--app-url`.
- Behind a reverse proxy, everyone appears to come from one address, so fifty failed sign-ins would block
  everybody for up to 15 minutes. Start Uvicorn with `--proxy-headers --forwarded-allow-ips <proxy address>`
  instead of `--no-proxy-headers`, and keep the API reachable only through that proxy. With Compose, put this in a
  `docker-compose.override.yml`, which Compose reads by itself. The address is the one the proxy has inside the container's network:

  ```yaml
  services:
    backend:
      command: [uvicorn, app.main:app, --host, 0.0.0.0, --port, "8000", --no-access-log, --proxy-headers, --forwarded-allow-ips, "<proxy address>"]
  ```

- In the proxy, allow request bodies of 26 MB, turn off response buffering for `/api/v1/chat/stream`, and allow replies to take two minutes.
- Safari refuses Secure cookies on `http://localhost`. For local use in Safari set `SECURE_COOKIES=false`;
  startup refuses that setting with any other address.

## Provider spending

No paid call is made by default, in any access mode. Live mode starts, but answers and indexing are refused until
the operator sets both:

- `PAID_AI_ENABLED=true`
- `MONTHLY_AI_BUDGET_USD`, a ceiling for the whole server, such as `5`. The default is `0`, which refuses every call.

How the ceiling works:

- Before each attempt the server records the highest cost that request could have, in one transaction that also
  checks the ceiling, so requests at the same moment cannot pass it together.
- The provider's usage report then replaces that figure. Without a report, the highest cost stays.
- A retried request is recorded once for each attempt that the provider may have billed.
- The month is the calendar month in UTC.
- Prices are in `backend/app/core/spending.py`, checked against OpenAI's pricing page on December 24, 2026. A model
  without a price cannot be used. Update the list when prices change.

To see costs by workspace, for whoever runs the server only:

```sh
docker compose exec backend python -m operations.usage --vectors /app/data/chroma_db
```

Costs are estimates; the provider's invoice is final. Records are in `usage.sqlite3` beside the vectors. Restoring a
snapshot also restores its older spending record, so check the provider's own usage page before turning calls on
again. Also set a hard limit in the OpenAI project; OpenAI says its enforcement is not instant.

### Answer model

The default is `gpt-6-luna`. OpenAI [shuts down](https://developers.openai.com/api/docs/deprecations) the previous default,
`gpt-4o-mini`, on January 14, 2027, so change `OPENAI_MODEL` if your `.env` names it. OpenAI's documentation confirms
that the new model supports the streaming Chat Completions requests this application sends, that it accepts a temperature only with
reasoning set to `none`, which the application sends, and that it costs less. **Its answer quality here has not been
measured**, because that needs paid calls. Quotation checks still refuse any answer that does not match its sources.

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
verification by default; add `--allow-unsigned` only when deliberately accepting a checksum-only
snapshot that you kept yourself. Never treat that option as authenticity verification.
