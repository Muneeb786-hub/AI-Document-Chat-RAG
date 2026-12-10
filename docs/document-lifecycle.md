# Durable document lifecycle

## Storage and access

Document metadata is stored in `documents.sqlite3` inside `CHROMA_PERSIST_DIRECTORY`, beside
Chroma's data. Existing Docker named volumes therefore persist both. SQLite uses WAL, full
synchronous commits, parameterized statements, and schema version 1. Source PDFs stay in
`UPLOAD_DIRECTORY`. Relative storage paths resolve against the backend directory, independently
of the shell working directory. Configure absolute paths to keep data previously started from
a different working directory in its original location.

P0 authorization remains required for listing, upload, source inspection, retrieval, comparison,
retry and deletion. Demo files, vectors and metadata use their own `demo/` directories. Only ready
records in the current embedding/chunking-specific collection participate in retrieval. Results are
checked against current metadata again before they are returned. Already-running answer streams
are not retroactively revoked when a document is deleted.

## States and guarantees

| State | Visible in library | Searchable | Available action |
|---|---|---|---|
| processing | Yes | No | Wait; startup reconciles interrupted work |
| ready | Yes | Yes, if its index matches the current configuration | Inspect, query, delete |
| error | Yes, with a safe error message | No | Retry if the source passes integrity checks, or delete |
| deleting | Yes, until removal completes | No | Retry deletion; startup also retries cleanup |
| deleted | No | No | Repeating DELETE returns success |

Upload creates a processing record before writing a source or vector. It writes a unique `.part`
file, flushes and fsyncs it, renames it atomically, then indexes deterministic chunk IDs. A document
is marked ready only after the vector count matches the generated chunks. Metadata records the
source SHA-256, byte size, original creation time and collection identity.

Provider, disk or index failures return errors. They leave an error record and retain the complete
source for explicit retry, when available. Incomplete `.part` files and partial vectors are cleaned
up. If cleanup fails, the journal records pending cleanup and excludes the document from retrieval.
A process can be terminated between any of these steps without turning incomplete work into a
ready document.

`POST /api/v1/documents/{id}/retry` reuses the document ID and original source after verifying its
size and SHA-256. Retry first clears partial vectors. If the model configuration changed, it purges
the recorded old index before writing the new one. Retrying an already-ready document in the same
index returns its metadata without another provider request. It is rate-limited and token-protected.
`?force=true` explicitly rebuilds a ready document even in the current index, so an operator can
repair stale or incomplete index data. The browser's Rebuild action opts into this operation and may
make a live embedding request. Default retry remains idempotent for an already-ready current index.
New uploads are separate documents; POST /upload does not deduplicate by content or network retry.

Deletion commits a deleting state before purging vectors from the recorded collection, verifying
that they are gone, deleting source/partial files, and committing a tombstone. Filesystem errors,
index errors and metadata commit errors leave the operation pending; they never return a false
success. Tombstones retain identifiers/timestamps but clear source metadata and prevent old vector
backups from recreating deleted records. Backup retention and physical media erasure remain operator
responsibilities.

Mutations for the same document are serialized. Cancellation waits for active mutating I/O before
cleanup, preventing a background index write from recreating vectors after cleanup.

## Startup recovery and P0 compatibility

Startup takes an OS workspace lock and reconciles records before accepting requests. A second writer
process using the same storage is rejected. Run one Uvicorn worker; a distributed worker/queue design
is separate work.

- Interrupted ingestion becomes an error record after cleanup; no provider calls are made automatically.
- Pending deletions are retried. Failed cleanup stays visible and unavailable to search.
- Ready sources and vector counts are checked. Integrity failures become unavailable error records.
- P0 files with matching, complete chunks in the current versioned collection are imported without
  re-embedding. Deleted IDs are never imported. Unversioned legacy fallback collections remain
  quarantined; unrecognized orphan files are not deleted automatically.

If a source file is missing or changed, restore the exact original file or upload it again. Retry will
not silently index different bytes. Failed uploaded sources are retained until explicit deletion.

## Operational checks and backups

Run `python -m pytest -q tests` from backend. Lifecycle tests inject provider, partial-index, source
write/delete, cancellation and metadata commit failures. A subprocess test exits abruptly before the
ready/tombstone commits and verifies recovery in new processes, alongside normal restart retrieval.

For a consistent backup, stop the backend and back up both data directories together, including
metadata and the corresponding Chroma collection. Do not copy just the SQLite main file while WAL
writers are active. Restore source files, vectors and metadata from the same snapshot, then start one
backend process and check readiness and document states. Model changes can be rebuilt using Retry.

This is a local transactional journal with recoverable coordination across three stores; it does not
claim an atomic distributed transaction or automatically retry billable provider calls.

## Retrieval index upgrade

The corrected source-span chunker uses a new collection identity that includes chunk settings. Old
records and sources survive the upgrade and are rebuilt only through explicit Retry. Source IDs,
hashes and timestamps are preserved. See `retrieval.md` for the offset and citation contracts.
