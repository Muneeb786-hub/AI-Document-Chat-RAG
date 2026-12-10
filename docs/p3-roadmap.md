# P3 priorities and first increment

P3 follows the verified P2 repository baseline. It does not imply that paid hosting or a production
rollout has been selected. All work below can begin locally; live-model measurements remain opt-in.

1. Operational diagnostics: request correlation, safe unexpected-error responses and local latency
   logs; then ingestion/retrieval stage timing, failure counters and an operator troubleshooting flow.
2. Retrieval evaluation depth: expand independently reviewed questions, negative cases and a held-out
   set; measure recall/ranking and citation support without reporting scripted answers as model quality.
3. Access model: define per-user ownership and tenant isolation requirements before replacing the
   existing shared-workspace token. Avoid an unreviewed partial authentication migration.
4. Portfolio acceptance: accessible browser workflows, realistic documented demos and measured
   limitations; maintain dependency/update and backup-restore drills.

## Implemented now

`RequestTelemetryMiddleware` creates an unpredictable server request ID for each HTTP request,
returns it as `X-Request-ID`, and binds it to application log lines via a request-local context variable.
Caller-supplied IDs are ignored to prevent spoofed/log-injected correlations. Browser clients can read
the response header through CORS. No provider, monitoring account, SDK or paid service is introduced.

The completion event records only request ID, route template, status, outcome and elapsed milliseconds.
It never records bodies, authorization headers, query strings or raw URL identifiers. Unknown routes
are `unmatched`. Timing includes stream lifetime, not merely time to first byte. A streamed response
can start with HTTP 200 and later fail; outcome `failed` identifies this transport failure. Application
SSE error payloads remain the RAG service's contract and are not automatically parsed as telemetry.

Unexpected exceptions before response headers produce a generic JSON 500 containing the request ID,
without exception messages or stack traces. Exceptions after a partial stream propagate; the middleware
does not append a replacement response or a success terminator. Cancellation is propagated and logged
as cancelled. Context is reset after every request, including failures. Existing expected-error shapes,
authorization, document storage, retrieval and source offsets remain unchanged.

Docker and the Python entry point disable Uvicorn's raw access log so URLs/query strings are not
reintroduced by that logger. When launching Uvicorn manually use `--no-access-log --no-proxy-headers`.
Other application lifecycle logs may include document names/storage paths: restrict console-log access
and retention. This is diagnostic correlation, not a complete audit trail or a promise of redaction
across third-party logs. Logs stay on the operator's machine unless they configure an external sink.

Regression tests cover authorization denials, success, generic failures, concurrent requests, CORS
header visibility and partial-stream failures. No metrics endpoint is publicly exposed. P3 remains
in progress; later priorities above are not marked implemented by this first increment.

## Remaining-scope completion

Local service diagnostics now cover ingestion, retry, deletion, startup recovery, retrieval,
query embeddings and vector search. Events carry bounded labels, duration, outcome and process-local
cumulative counters; no public metrics endpoint or external sink was added. Empty retrieval is a
completed operation, while exceptions and cancellations retain their original behavior.

Dataset version 1.1 adds a separate acceptance split with four synthetic questions, including missing
facts and excluded scope. Reports expose each split separately. These questions are authored fixtures,
not independently human-reviewed or a statistically independent hidden benchmark; external human
review and live-model evaluation remain unverified. No ranking parameters were changed for this set.

The access-model decision and migration test requirements are in `access-model.md`. The supported
runtime remains shared-workspace; no tenant-isolation implementation is claimed. Portfolio and
operator acceptance checks are in `portfolio-acceptance.md`, including keyboard review and backup drills.
This closes the repository's defined no-cost P3 baseline. Independent review, full accessibility
certification, multi-user isolation and public deployment are separate work, not silently completed.
