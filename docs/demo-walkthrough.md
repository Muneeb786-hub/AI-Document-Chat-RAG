# Five-minute demo walkthrough

Use a disposable local **demo-mode** workspace and synthetic text-searchable PDFs. No provider key,
cloud account or paid service is needed. Follow the README's Docker commands. Enter the disposable
workspace token before recording; never display it. The shared demo token grants the same corpus to
all holders. Personal credentials can instead enable private corpora; see [access setup](high-findings-remediation.md).

## Synthetic material

Prepare two one-page text-searchable PDFs locally (print these sentences to PDF). Do not use scans:

- `lyra-policy.pdf`: **Lyra production backups are retained for 30 days.**
- `orion-policy.pdf`: **Orion production backups are retained for 14 days.**

The browser tests generate equivalent PDFs without extra tools. Screenshots use `browser-desktop.pdf`
for the single-document flow and two `operations.pdf` files for the same-name comparison regression.
These are test fixtures, not customer policies. OCR is unsupported; do not imply scanned pages work.

| Time | Action | Explain |
| --- | --- | --- |
| 0:00 | Open the workspace after token entry | Demo mode uses lexical retrieval and literal excerpts; no generated model answer or provider call. |
| 0:25 | Expand the sidebar and upload `lyra-policy.pdf` | Source bytes, metadata and index persist on disk; upload failures remain visible. |
| 0:55 | Select Lyra; ask “How many days are Lyra production backups retained?” | Document selection scopes retrieval. The expected excerpt states 30 days; similarity is not confidence. |
| 1:25 | Open S1; inspect the highlight, page and source range | Offsets refer to extracted page text, not a rendered PDF. Keyboard tabs use arrows/Home/End; Escape closes the narrow modal and restores focus. |
| 2:00 | Close the inspector and mark the answer helpful | The vote is saved privately after API success. It is client-reported metadata, not proof of correct generation. Chat history remains memory-only. |
| 2:20 | Upload Orion, select both, then choose Compare Selected | Retrieve evidence for “production backups retained days”. Columns use document IDs; cells should show 30 and 14 days. These are excerpts, not inferred metrics. |
| 3:00 | Restart only the backend; reload and re-enter the same token | Documents and the index survive; in-memory chat and credentials clear. Keep the same project and volumes. |
| 3:40 | Delete both demo documents; query again | With no indexed evidence, expect the explicit no-evidence response and no citations. Deletion removes the active documents/index and associated votes. |
| 4:15 | Show CI, evaluation limits and the audit | Automated fixtures test ranking, offsets, refusal and failure handling; they do not measure general live-model accuracy or certify enterprise security. |

An unrelated question can still retrieve lexical neighbors in demo mode. Use the **empty-corpus**
step for a deterministic no-evidence demonstration; do not promise semantic answerability detection.
A failed provider stream is tested locally by browser interception, not by sending paid requests.
Do not present those injected test responses as real provider outages.

## Plans and simulated billing

This part needs a separate, disposable accounts workspace. Everything runs locally with synthetic data and costs nothing.

1. Follow [New installation](deployment.md#new-installation), adding `SIMULATED_BILLING=true` to the first `export` line.
2. Sign in and open **Account**. The workspace is on Free: 50 questions, 10 documents and 50 MB.
3. Choose **Switch to Pro**, then **Switch to Team**. The limits rise at once and usage carries over.
4. Choose **Simulate failed payment**, then **Simulate successful payment**. The plan stays throughout.
5. Choose **Switch to Pro**. Team stays until you choose **End billing period**.
6. Choose **Cancel plan**, then **End billing period**. The workspace returns to Free and no document is deleted.
7. Invite a reader from **Members**. They see the plan and usage, but no billing controls.

Say clearly that the prices and payments are simulated. Demo answers do not count as questions, so to show a limit being
reached, upload more than 10 small PDFs on Free: the eleventh is refused, and the others can still be read and deleted.

## Restart and reproduce

```sh
docker compose restart backend
docker compose up -d --wait --wait-timeout 180
```

Do not use `down --volumes` on valuable data. In a separate disposable workspace, export its token
and run from `frontend/`:

```sh
npm ci --no-audit --no-fund
npx playwright install chromium
npm run test:e2e
# Opt-in: refresh actual synthetic UI captures, including phone and comparison views
PORTFOLIO_SCREENSHOTS=1 npm run test:e2e
```

The six flows cover upload, exact highlights, successful/failed feedback, incomplete/error streams,
keyboard focus and same-named document comparison. They delete their own documents in cleanup.
Docker restart/private-ownership checks are separate CI smoke tests. See [screenshots](screenshots/README.md)
and the [current audit](final-technical-audit.md). No public deployment or independent accessibility,
security or model-quality certification is implied.
