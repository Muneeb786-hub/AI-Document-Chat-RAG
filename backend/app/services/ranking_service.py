"""Bounded lexical query coverage reranking without changing cosine scores or source data."""
import math
import re
import unicodedata
from collections import Counter
from typing import List

from app.models.schemas import DocumentChunk

RANKING_VERSION = 'query-coverage-cosine-v1'
LEXICAL_WEIGHT = 0.35
# Question scaffolding should not outweigh project names, identifiers or factual terms.
STOP_WORDS = frozenset('a an the is are was were be been being do does did how what which who '
                       'when where why many much of for to in on at by with from and or as '
                       'it its this that these those please explain tell me'.split())


def tokens(text: str) -> set[str]:
    return set(re.findall(r'\w+', unicodedata.normalize('NFKC', text).casefold())) - STOP_WORDS


def rerank_chunks(query: str, chunks: List[DocumentChunk]) -> List[DocumentChunk]:
    """Blend cosine with IDF-weighted exact query coverage among eligible candidates.

    Unique terms prevent repetition from increasing coverage. The bounded boost
    complements semantic retrieval, rather than requiring an exact lexical match.
    Returned chunks retain their original cosine similarity and provenance.
    """
    query_terms = tokens(query)
    content_terms = [tokens(chunk.content) for chunk in chunks]
    frequency = Counter(term for terms in content_terms for term in terms & query_terms)
    weights = {term: 1 + math.log((len(chunks) + 1) / (frequency[term] + 1)) for term in query_terms}
    total_weight = sum(weights.values())

    def key(item):
        chunk, terms = item
        coverage = sum(weights[term] for term in query_terms & terms) / total_weight if total_weight else 0.0
        cosine = chunk.similarity_score
        # The retrieval service excludes missing/invalid scores before reranking.
        combined = cosine + LEXICAL_WEIGHT * coverage
        return (-combined, -cosine, chunk.doc_id, chunk.page_number, chunk.chunk_index, chunk.chunk_id)

    return [chunk for chunk, _ in sorted(zip(chunks, content_terms), key=key)]
