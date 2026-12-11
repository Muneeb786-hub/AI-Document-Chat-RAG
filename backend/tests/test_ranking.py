"""Ranking regressions independent of benchmark names, filenames and vector similarity order."""
from unittest.mock import AsyncMock

import pytest

from app.models.schemas import DocumentChunk
from app.services.ranking_service import rerank_chunks
from app.services.retrieval_service import retrieval_service


def passage(doc_id, content, score=0.6, name='operations.pdf'):
    return DocumentChunk(chunk_id=doc_id + '_p1_c0', doc_id=doc_id, doc_name=name,
                         chunk_index=0, page_number=1, content=content, char_start=0,
                         char_end=len(content), chunking_version='page-spans-v2', similarity_score=score)


def test_exact_project_term_resolves_near_identical_policies_without_changing_scores():
    wrong = passage('first', 'Vega production backups are retained for 14 days.', 0.59)
    correct = passage('second', 'Nova production backups are retained for 30 days. A team checks jobs.', 0.57)
    originals = [c.model_dump() for c in [wrong, correct]]
    assert rerank_chunks('How many days are NOVA production backups retained?', [wrong, correct]) == [correct, wrong]
    assert [c.model_dump() for c in [wrong, correct]] == originals
    assert rerank_chunks('How many days are Vega production backups retained?', [correct, wrong])[0] == wrong


def test_repetition_and_filenames_do_not_manufacture_query_coverage():
    wrong = passage('wrong', 'backups ' * 80, 0.6, name='Nova-backups-retention.pdf')
    correct = passage('right', 'Nova backup retention is 30 days.', 0.59, name='unrelated.pdf')
    assert rerank_chunks('Nova backup retention', [wrong, correct])[0] == correct
    repeated = correct.model_copy(update={'content': correct.content * 10})
    assert [c.doc_id for c in rerank_chunks('Nova backup retention', [wrong, repeated])] == ['right','wrong']


def test_semantic_matches_remain_when_query_has_no_exact_terms():
    semantic = passage('semantic', 'Vehicles require regular servicing.', 0.9)
    weak = passage('weak', 'Unrelated material.', 0.4)
    assert rerank_chunks('automobile maintenance', [weak, semantic]) == [semantic, weak]
    assert rerank_chunks('what is the', [weak, semantic]) == [semantic, weak]
    assert rerank_chunks('anything', []) == []


def test_unicode_terms_and_equal_scores_are_deterministic():
    correct = passage('b', 'Café العربية backups last 30 days.', 0.6)
    other = passage('a', 'Other project backups last 14 days.', 0.6)
    assert rerank_chunks('CAFE\u0301 العربية backups', [other, correct])[0] == correct
    same = passage('a', correct.content, 0.6)
    assert rerank_chunks('Café backups', [same, correct]) == rerank_chunks('Café backups', [correct, same])


@pytest.mark.asyncio
@pytest.mark.parametrize('top_k,candidate_k', [(1,4), (20,80)])
async def test_candidates_remain_bounded_scoped_thresholded_and_rechecked(monkeypatch, top_k, candidate_k):
    from app.services import retrieval_service as module
    vectors = module.vector_store
    repository = module.document_repository
    embed = AsyncMock(return_value=[1.0])
    monkeypatch.setattr(module.embedding_service, 'embed_query', embed)
    checks = []
    def ready_ids(index, candidates=None):
        checks.append(candidates)
        return ['eligible', 'deleted'] if len(checks) == 1 else ['eligible', 'outside']
    monkeypatch.setattr(repository, 'ready_ids', ready_ids)
    valid = passage('eligible', 'Correct policy is available.', 0.7)
    candidates = [
        passage('outside', 'Nova backup retention', 1.0),  # Unexpected out-of-scope vector result.
        passage('deleted', 'Nova backup retention', 1.0),  # Deleted during vector query.
        passage('eligible', 'Nova backup retention', 0.1),  # Cannot pass threshold via lexical boost.
        passage('eligible', 'Nova backup retention', float('nan')),
        passage('eligible', 'Nova backup retention', None), valid,
    ]
    calls = []
    def query(**kwargs):
        calls.append(kwargs)
        return candidates
    monkeypatch.setattr(vectors, 'query_similar_chunks', query)
    result, context = await retrieval_service.retrieve_relevant_chunks(
        'Nova backup retention', ['eligible','deleted'], top_k=top_k, score_threshold=0.6)
    assert result == [valid] and 'Correct policy' in context
    assert calls[0]['top_k'] == candidate_k and calls[0]['doc_ids'] == ['eligible','deleted']
    assert len(checks) == 2 and result[0].similarity_score == 0.7
    assert 'Nova backup retention' not in context
