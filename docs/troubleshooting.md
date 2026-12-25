# Troubleshooting & Edge Case Remediation

## Mission
Quickly diagnose, isolate, and resolve edge cases in PDF parsing, vector indexing, streaming SSE connections, and token limits.

## Finding the cause of an error message
Messages in the page are written for the person using it. **Technical details** below a message shows the request's reference. Search
the server log for it, for example `docker compose logs backend | grep <reference>`. For a refused PDF, the `Application failure` line
names the exact reason, such as `signature`, `invalid`, `memory`, `time` or `no_text`. The API also returns it as `error.context.reason`.

## Common Edge Cases & Remediation
1. **Corrupted or Scanned PDF Ingestion**:
   - *Symptom*: PyMuPDF returns empty text or raises extraction error.
   - *Fix*: Check character count per page; return user-friendly error `No searchable text was found. A scanned PDF needs text recognition (OCR) first.` rather than 500 crashes.
   - *Retry*: The same file fails again every time, so the list asks for another copy and does not offer **Retry indexing**. It does offer it after failures that can pass, such as a busy server or a time limit. A file that failed before this distinction existed still shows it until the next attempt.
2. **SSE Streaming Disconnects / Aborted Requests**:
   - *Symptom*: Client closes tab while LLM is generating tokens, leaving dangling async generator.
   - *Fix*: Wrap async iteration in `asyncio.CancelledError` handlers with graceful generator closing.
3. **Vector Dimension Mismatch**:
   - *Symptom*: ChromaDB raises error on query if query embedding dimensions differ from stored index dimensions.
   - *Fix*: Validate embedding model dimension against existing collection metadata before indexing.
4. **Context Window Exceeded**:
   - *Symptom*: LLM API rejects prompt due to token limit.
   - *Fix*: Calculate token budget for retrieved context dynamically and truncate retrieved chunks if necessary before prompt submission.
