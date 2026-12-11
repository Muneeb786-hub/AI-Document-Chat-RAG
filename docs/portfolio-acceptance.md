# No-cost portfolio acceptance and operator checks

Use demo mode with synthetic PDFs. Do not use customer documents, real personal information or a
live provider key for screenshots, recordings or public examples. Describe demo output as lexical
retrieval and literal excerpts, not generated model answers.

Before demonstrating a release:

1. Run the complete Actions test/container workflow on its exact commit. Record the dataset version,
   ranking settings and limitations; do not present scripted-generation tests as measured model quality.
2. Run the documented Docker smoke workflow: deny anonymous access, upload a PDF, retrieve and inspect
   an exact source span, restart without changing IDs/hashes, then delete and verify retrieval is empty.
3. Test keyboard entry of the workspace token, document selection, query submission and source-inspector
   navigation; check visible focus, usable names and announced errors. A manual accessibility review
   remains required; CI build success is not an accessibility certification.
4. Run an offline snapshot/restore drill in disposable directories. Never demonstrate recovery against
   an active workspace or use `down --volumes` on valuable data.
5. Show the shared-workspace warning, demo label, refusal case and provider-failure behavior. Explain
   missing OCR, single-worker storage and the need to configure personal credentials for private corpora, and the absence of general semantic guarantees.

For incidents, use the response's X-Request-ID to locate local `http_request` and `service_stage`
entries. Stage events expose bounded stage names, elapsed time, outcome and process-local cumulative
counts. Counts reset on process restart and are not durable audit records. Completion includes
legitimate empty retrieval; it is not an accuracy score. Compare embedding/vector time to overall
retrieval time to distinguish provider latency from storage/filtering work. Do not paste tokens,
source content or raw logs into public issues. Restrict log access and retention.

No cloud monitoring, paid deployment or model calls are required for these checks. Keep production
rollout and any future collaborative-role change separately reviewed.
