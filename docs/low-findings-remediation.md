# Low-finding remediation

This change addresses L1–L3 in the historical [audit](final-technical-audit.md) without paid services,
provider calls, a new database engine or changes to source/chunk identities. It does not remove the
remaining [Medium deployment requirements](medium-findings-remediation.md).

## L1: honest feature boundaries, durable feedback and evidence comparison

Completed responses can receive a private helpful/needs-review vote. The UI waits for the server
before marking a vote saved and shows failed writes. The authenticated API accepts only a response
UUID, answer SHA-256 digest, rating and up to 20 source document IDs. Source ownership/readiness is
checked in the same SQLite transaction as the write. No question, answer text, filename, raw token
or free-text comment is retained. A vote is **client-reported**, not proof of a genuine server answer,
semantic correctness or verified training data. Hashes/IDs can still be linkable metadata.

Votes live in the existing coordinated SQLite volume, survive restarts and explicit legacy-owner
migration, and are removed when any referenced document enters deletion. A user can remove a vote;
records expire after 90 days, with pruning on feedback operations. Storage is capped at 1,000 records
per owner. Old snapshots may still contain deleted/expired votes: apply the existing backup retention
policy. Chat history itself remains memory-only; feedback does not silently turn on conversation storage.
The original chat export preserves response UUIDs, and the bearer-protected `GET /api/v1/feedback/{id}`
retrieves that owner's vote. There is no public feedback dashboard or cross-user evaluation endpoint.

**Compare Selected** now opens a real evidence table. Every document has its own immutable ID column,
even when filenames are identical. Cells contain retrieved source excerpts and supplied citation labels;
missing evidence is explicit. No AI summary is requested in any
mode, so none can be refused or cost money: `summary` lists the same retrieved excerpts and says so.
This is a retrieved-evidence matrix, not generated quantitative extraction or an inferred differences
report. It remains usable in offline demo mode.

**OCR remains unsupported deliberately.** The upload control states that text-searchable PDFs are
required; empty/scanned documents continue to fail visibly. The list asks for a readable copy and offers deletion, not a retry.
Use a trusted local OCR tool first, inspect its output, then upload the searchable copy as a new source.
Offsets refer to that uploaded copy's extracted text. Never substitute synthetic text for failed OCR.
Adding an OCR engine requires separate resource, language and accuracy tests; this change makes no OCR claim.

Evidence: [feedback service](../backend/app/services/feedback_service.py),
[ownership/deletion regressions](../backend/tests/test_feedback.py),
[comparison contract](../backend/app/services/rag_service.py), and the real browser comparison flow.

## L2: phone and keyboard access

The header wraps at narrow widths, hides technical status pills before they crowd out actions, and
keeps icon controls named. Message actions are available on touch and keyboard focus; vote buttons
expose pressed/busy/error states. Theme/export triggers expose expanded state and Escape returns focus.

On screens below 1024 px, the source inspector uses a native modal dialog: background content becomes
inert, keyboard focus stays inside, Escape closes it and focus returns to the invoking source control.
Desktop inspection stays alongside chat. Comparison uses the same modal boundary, with a separately
scrollable labelled table and document column headers. Upload guidance explicitly excludes OCR.

Browser regressions cover 1280, 768 and 390 px, actual uploads/retrieval, successful/failed feedback,
source offsets, modal keyboard containment, focus return, incomplete streams and same-named document
comparison. These checks are not an independent screen-reader review or WCAG certification.

## L3: authenticated provenance and optional signed snapshots

For this public repository, successful push workflows generate a GitHub keyless build-provenance
attestation **after** both test and container jobs pass. Only that final job can request OIDC/signing
permissions. Pull requests cannot mint these attestations. The signed subject is the source-only
release manifest, binding its digest to this repository/workflow/run/commit; it does not attest live
provider quality or make unsigned image layers into published signed releases.

Download the `release-manifest` artifact from the intended successful run and verify it with the
[GitHub CLI](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations):

```sh
gh attestation verify /path/to/release-manifest.json \
  --repo Muneeb786-hub/AI-Document-Chat-RAG \
  --signer-workflow Muneeb786-hub/AI-Document-Chat-RAG/.github/workflows/ci.yml
```

Also check the intended commit/ref/run and verify the manifest against a clean matching checkout
using `python -m operations.release`. GitHub public-repository attestations are available on its free
plan. No paid runner, signing account or customer-data publication is introduced.

Offline release manifests and coordinated snapshots can also use existing local OpenSSH signing
keys, without uploading private data or keys. The [signature helper](../backend/operations/signatures.py)
uses separate release/snapshot namespaces and requires a trusted external allowed-signers file.
Private keys stay outside repository, source directories and snapshot destinations. Example with
operator-provided paths, from `backend`:

```sh
python -m operations.signatures sign --kind release \
  --manifest /private/release-manifest.json --key /private/signing-key
python -m operations.signatures verify --kind release \
  --manifest /private/release-manifest.json \
  --allowed-signers /private/trusted-signers --identity operator

# Stop the backend first. Use exact live/demo storage namespaces.
python -m operations.snapshot backup --vectors /private/vectors --uploads /private/uploads \
  --snapshot /private/snapshot --signing-key /private/signing-key
python -m operations.snapshot restore --vectors /private/restored-vectors --uploads /private/restored-uploads \
  --snapshot /private/snapshot --allowed-signers /private/trusted-signers --signer-identity operator
```

The allowed-signers file maps the expected identity to a separately trusted public key, for example
`operator ssh-ed25519 <operator-public-key>`. Establish that trust out of band; a public key shipped
inside an untrusted snapshot does not authenticate it. Signing requires OpenSSH with `-Y` support and
an available key/agent; no real signing key is generated by this change. Offline commands belong on
the operator host; the application images do not contain OpenSSH installers or private keys.

CLI restores now require signature verification by default. Old unsigned snapshots remain readable
through explicit `--allow-unsigned`; that option accepts checksum integrity only, not authenticity.
Signed snapshots never silently fall back to unsigned when trusted signer configuration is missing.
Signatures are checked before any restore output is written. Release-bound snapshots still require
the matching clean checkout/release manifest too. Do not remove signatures to bypass verification.

A valid signature authenticates a selected key or workflow identity and exact bytes, not human review,
confidentiality, freshness, legal compliance, recovery compatibility or correctness. Keep encrypted
backups and the existing coordinated restore checks. Tests use ephemeral synthetic keys only.
