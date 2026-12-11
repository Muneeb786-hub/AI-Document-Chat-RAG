# Retrieval spans and source references

## Chunk contract

`ChunkingService` emits bounded slices of each `PageExtract.text` independently. It does not
reconstruct separators, search for a repeated prefix, or discard short nonempty tails. Boundaries
prefer paragraphs, lines and punctuation within the latter half of a chunk, then fall back to a
hard character limit. Overlap must satisfy `0 <= overlap < chunk_size`; zero means no overlap.
`MAX_DOCUMENT_CHUNKS` bounds memory and indexing work for extreme overlap settings.

For every generated chunk:

```text
chunk.content == page.text[chunk.char_start:chunk.char_end]
0 <= chunk.char_start < chunk.char_end <= len(page.text)
len(chunk.content) <= CHUNK_SIZE
```

The offsets are zero-based Unicode code-point indices, with an exclusive end, in the cleaned
extracted text at ingestion. They are not PDF byte offsets, glyph positions, or JavaScript UTF-16
indices. PDF whitespace cleaning occurs before this coordinate system is established. The browser
uses code-point slicing to highlight the exact cited text, including after emoji.

## Index compatibility

Collection identity now includes embedding provider/model, dimensions, chunker version, chunk size
and overlap. Earlier collections are left intact. Their durable document records remain visible,
but require **Retry / Rebuild index** before retrieval uses the corrected source spans. This is an
explicit operation; startup does not make embedding calls or automatically incur provider costs.

Use `POST /api/v1/documents/{id}/retry?force=true` to explicitly rebuild a ready current index as well.

Rebuilding preserves the document ID, source bytes, hash and creation time, uses the existing
recoverable ingestion journal, and purges the recorded old collection. Deletion also continues to
use the recorded collection. A changed index ID invalidates the browser's source-inspector cache.
Existing source text can still be inspected, but legacy offsets are labeled and never highlighted
as exact references. Unversioned fallback collections remain quarantined.

## Retrieval scores

Scores are actual cosine similarity, `1 - cosine_distance`, clamped to `[0,1]`. Missing or invalid
distances cause an error rather than a fabricated perfect match. Unknown, invalid and below-threshold
scores are excluded; threshold rejection never falls back to an irrelevant match. Existing thresholds
should be reviewed because the old distance rescaling overstated similarity. A retrieval score is
not an answer confidence or a probability of correctness.

### Ranking

After vector search, the service reranks a bounded pool of up to four times the requested result
count (capped at 80 candidates for API requests), then returns the requested top-k. Query coverage
uses unique normalized Unicode terms from source content, excluding common question words.
Terms appearing in fewer eligible candidate passages receive more weight. The internal ordering
score is `cosine_similarity + 0.35 * weighted_query_coverage`; exact identifiers can distinguish
otherwise similar policies. Repetition and filenames cannot add coverage. A deterministic source
key resolves ties. Semantic matches without exact words remain eligible.

Scope, active-index readiness, concurrent-deletion checks and the original cosine threshold are
applied before reranking. A lexical boost cannot restore a rejected passage. Returned similarity
scores remain cosine scores and need not be descending in the final hybrid order. Reranking changes
neither source text nor offsets and requires no re-embedding, schema migration or document rebuild.
This bounded candidate reranker is not full-corpus lexical search or semantic entailment; evidence
outside the vector candidate pool can still be missed. Live-provider ranking quality needs separate
evaluation. Ranking parameters are recorded in evaluation reports.

The persistent metadata eligibility checks remain in place: only ready documents in the active
collection are searched, and results are checked again for concurrent deletion.

## Citation contract

Each context source has a request-local label (`S1`, `S2`, ...), stable excerpt identity, document ID,
page, chunk ID, source character range, containing chunk range and an exact quoted substring. Large
chunks use query-focused excerpts up to 1,000 characters; those exact excerpts are the context given
to the generator. Ellipsis indicators are separate metadata and are never inserted into a quote.

Duplicate passages at the same location are removed. Different passages on the same page and
same-named files belonging to different documents remain distinct sources. Comparison labels are
assigned across the entire comparison rather than separately for each document.

Live answers must reference the provided labels using plain `[S1]` markers. Only labels actually used
in the finished answer are returned as `answer_reference` citations, in first-use order. Unknown or
missing references fail visibly. Markers inside code examples, comments or reference definitions
do not count; source labels presented as external links are rejected. The canonical no-evidence
response returns no citations, even when unrelated context was retrieved.

The stream initially clears citations and publishes final citations only after generation and
reference validation complete. A partial/provider/validation failure emits an error and no success
terminator. The frontend clears citations on failure.

Demo mode returns literal fenced excerpts tagged `quoted_excerpt`, without generation. Structured
extraction returns `retrieved_context` references; these are context provenance, not per-field proof.

Reference validation establishes which supplied excerpt a label identifies. It does **not** establish
semantic entailment, guarantee that every factual claim is cited, or provide a calibrated confidence
score. Human source inspection remains necessary. The [labeled evaluation benchmark](evaluation.md) adds
conservative gold-answer and citation-support checks; it does not replace runtime semantic validation.

## Regression checks

Run `python -m pytest -q tests` from backend and `npm test` from frontend. Tests cover long unbroken
text, repeated prefixes, leading/trailing whitespace, short tails, zero/extreme overlap, multiple
pages, Unicode, randomized coverage, stable/deduplicated sources, unused/unknown labels, streamed
validation failures, cosine scores, index changes and explicit legacy rebuilds. Persistence, forced
crash recovery, deletion and authorization regressions run alongside these checks.

## Quotation-only live answers

The [High-finding remediation](high-findings-remediation.md) adds a conservative completion gate:
live chat/comparison output must be complete verbatim source quotations with the supplied labels,
or the exact canonical refusal. Free-form generated claims are no longer accepted as completed
grounded answers. This verifies quote fidelity, not relevance, truth or general semantic entailment.
Structured extraction remains explicitly marked unverified context, not per-field support.
