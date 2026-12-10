# Five-minute demo walkthrough

Use a disposable local demo workspace. This walkthrough does not need a provider key, cloud account
or customer documents. Start with the demo-mode commands in the repository README. Do not show the
workspace token on a recording; enter it before starting the capture. Everyone with it shares access.

| Time | Action | What to explain |
| --- | --- | --- |
| 0:00 | Open the workspace after token entry | Point out the demo label: lexical retrieval and literal excerpts, no generated answer |
| 0:30 | Expand the sidebar; upload a synthetic text PDF or load the sample | The upload creates durable source files, metadata and an index—not a browser-only record |
| 1:15 | Select the document; ask a question about a stated fact | Selection scopes retrieval; a similarity score is not answer confidence |
| 2:00 | Select S1 | Show the exact excerpt, page number and character range; this is extracted text, not a PDF viewer |
| 2:45 | Navigate source tabs using arrows, Home and End; close the inspector | Focus returns to its source control; failures appear as alerts with safe request references |
| 3:15 | Restart only the backend, then reload and re-enter the token | The token clears on refresh; the stored document and index survive |
| 4:00 | Delete only the demo document and verify retrieval no longer uses it | Deletion and recovery use the persistent lifecycle journal |
| 4:30 | Show CI/evaluation and the final audit | Offline fixtures do not establish live-model accuracy; shared-workspace access is explicit |

For the supplied sample, try **“Explain multi-head attention”**. For a one-page synthetic policy
containing **“Lyra production backups are retained for 30 days.”**, ask **“How many days are Lyra
production backups retained?”**. Demo mode quotes relevant excerpts rather than synthesizing prose.
An unrelated question can still retrieve lexical neighbors: do not present demo lexical matching as
semantic answerability detection. Backend tests separately exercise missing-evidence refusal contracts.

Restart without destroying data:

```sh
docker compose restart backend
docker compose up -d --wait --wait-timeout 180
```

Keep the same Compose project and volumes. Do not use `down --volumes`. Use only synthetic documents
and a disposable token. Do not demonstrate actual provider failure by making paid requests: the
browser regression test injects explicit-error and missing-completion streams locally and checks that
citations and success state are cleared before a subsequent real demo query succeeds.

For independent reviewers, the reproducible tests are `npm run test:e2e` against the running demo stack
and the CI container job's API restart/deletion smoke test. A successful run is evidence of those flows,
not a public deployment, a load benchmark or an accessibility/security certification.
