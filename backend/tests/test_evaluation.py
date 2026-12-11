"""Gold benchmark integration and scorer sensitivity; no paid requests or model-quality claims."""
from copy import deepcopy
import json
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

from evaluation.scoring import load_dataset, score, aggregate, REFUSAL, contains_evidence
from evaluation.corpus import ingest_corpus, evidence_recall
from app.core.config import settings
from app.services.document_repository import DocumentRepository
from app.services.document_service import DocumentService
from app.services.vector_store import ChromaVectorStore
from app.services.retrieval_service import retrieval_service
from app.services.rag_service import rag_service
from app.services.llm_service import llm_service
from app.services.citation_service import citation_service

DATASET = load_dataset()


@pytest_asyncio.fixture
async def benchmark(tmp_path, monkeypatch):
    from app.services import retrieval_service as retrieval_module
    monkeypatch.setattr(settings, 'CHROMA_PERSIST_DIRECTORY', str(tmp_path / 'vectors'))
    vectors = ChromaVectorStore()
    repository = DocumentRepository(tmp_path / 'metadata.sqlite3')
    service = DocumentService(repository, tmp_path / 'uploads', vectors=vectors)
    monkeypatch.setattr(retrieval_module, 'document_repository', repository)
    monkeypatch.setattr(retrieval_module, 'vector_store', vectors)
    cases, pages = await ingest_corpus(service, DATASET)
    return cases, pages, service


def gold_response(case, sources):
    """Scripted contract fixture, never reported as measured provider accuracy."""
    if not case['claims']:
        return {'answer': REFUSAL, 'citations': []}
    sentences, citations = [], []
    for claim in case['claims']:
        source = next(s for s in sources if any(
            s.doc_id == e['document_id'] and s.page_number == e['page'] and contains_evidence(s.snippet, e['quote'])
            for e in claim['evidence']))
        sentences.append(claim['evidence'][0]['quote'].rstrip('.') + f' [{source.label}].')
        if source not in citations:
            citations.append(source)
    return {'answer': '\n'.join(sentences), 'citations': [c.model_dump() for c in citations]}


@pytest.mark.asyncio
@pytest.mark.parametrize('case_id', [case['id'] for case in DATASET['cases']])
async def test_benchmark_retrieval_and_scripted_answer_contract(benchmark, monkeypatch, case_id):
    cases, pages, _ = benchmark
    case = next(c for c in cases if c['id'] == case_id)
    # Real PDFs, lifecycle, SQLite eligibility, lexical embeddings, Chroma, chunker and snippets.
    top_k = 1 if len(case['claims']) <= 1 else 2
    chunks, _ = await retrieval_service.retrieve_relevant_chunks(
        case['question'], case['document_ids'], top_k=top_k, score_threshold=0.1)
    if case['claims']:
        assert evidence_recall(case, chunks) == 1
    assert all(c.doc_id in case['document_ids'] for c in chunks)
    sources = citation_service.generate_grounded_citations(chunks, query=case['question'])
    scripted = gold_response(case, sources)
    # Keep real retrieval; replace only generation. This verifies pipeline wiring, not a model.
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    # Lexical embeddings remain isolated even though generation takes the live code path.
    from app.services.embedding_service import embedding_service
    monkeypatch.setattr(embedding_service, 'embed_query', AsyncMock(return_value=embedding_service._demo_vector(case['question'])))
    provider = AsyncMock(return_value=scripted['answer'])
    monkeypatch.setattr(llm_service, 'generate_response', provider)
    result = await rag_service.query_rag_sync(case['question'], case['document_ids'], top_k=top_k, score_threshold=0.1)
    assert score(case, result.model_dump(), pages)['passed']
    if not chunks:
        provider.assert_not_called()
    else:
        prompt = provider.call_args.args[0]
        assert REFUSAL in prompt[0]['content']
        for source in sources:
            assert source.label in prompt[1]['content']


@pytest.mark.asyncio
async def test_missing_evidence_refusal_sync_and_stream_without_provider(benchmark, monkeypatch):
    cases, _, service = benchmark
    case = next(c for c in cases if c['id'] == 'orion-retention')
    # A deleted persisted document cannot supply gold evidence or trigger generation.
    await service.delete(case['document_ids'][0])
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    generate = AsyncMock(side_effect=AssertionError('No provider call without eligible evidence'))
    monkeypatch.setattr(llm_service, 'generate_response', generate)
    monkeypatch.setattr(llm_service, 'stream_response', generate)
    result = await rag_service.query_rag_sync(case['question'], [case['document_ids'][0]])
    assert result.answer == REFUSAL and not result.citations
    events = [e async for e in rag_service.stream_rag_chat(case['question'], [case['document_ids'][0]])]
    assert events[-1] == 'data: [DONE]\n\n'
    bodies = [json.loads(e[6:]) for e in events[:-1]]
    assert ''.join(b.get('token', '') for b in bodies) == REFUSAL
    assert all(not b.get('citations') for b in bodies)
    generate.assert_not_called()


@pytest.mark.asyncio
async def test_scorer_rejects_wrong_answers_and_unsupported_citations(benchmark):
    cases, pages, _ = benchmark
    case = next(c for c in cases if c['id'] == 'orion-retention')
    chunks, _ = await retrieval_service.retrieve_relevant_chunks(case['question'], case['document_ids'], score_threshold=0)
    sources = citation_service.generate_grounded_citations(chunks)
    correct = gold_response(case, sources)
    assert score(case, correct, pages)['passed']
    wrong = deepcopy(correct)
    wrong['answer'] = wrong['answer'].replace('14 days', '30 days')
    assert not score(case, wrong, pages)['answer_accuracy']
    unsupported = deepcopy(correct)
    other = next(s for s in sources if s.doc_id != correct['citations'][0]['doc_id'])
    unsupported['citations'][0] = other.model_dump() | {'label': correct['citations'][0]['label']}
    result = score(case, unsupported, pages)
    assert result['answer_accuracy'] and not result['citation_support']
    for field, value in [('char_start', 1), ('page_number', 99), ('snippet', 'fabricated text'), ('offset_basis', 'bytes')]:
        corrupted = deepcopy(correct)
        corrupted['citations'][0][field] = value
        assert not score(case, corrupted, pages)['citation_support'], field
    for answer in [correct['answer'] + '\nOrion costs 500 dollars.', correct['answer'].replace('[S1]', '[S99]')]:
        assert not score(case, correct | {'answer': answer}, pages)['passed']
    assert not score(case, correct | {'answer': REFUSAL, 'citations': []}, pages)['passed']
    assert not score(case, correct | {'citations': []}, pages)['citation_support']
    unused = deepcopy(correct)
    unused['citations'].append(other.model_dump() | {'label': 'S99'})
    assert not score(case, unused, pages)['citation_support']
    attached = deepcopy(unused)
    attached['answer'] = correct['answer'].replace('].', '] [S99].')
    assert not score(case, attached, pages)['citation_support']


def test_refusal_scorer_rejects_guesses_and_decorated_refusals():
    case = next(c for c in DATASET['cases'] if c['id'] == 'missing-budget')
    assert score(case, {'answer': REFUSAL}, {})['passed']
    for answer in ['The budget is 1 million.', REFUSAL + ' Probably 1 million.', '']:
        assert not score(case, {'answer': answer}, {})['refusal_correct']
    assert not score(case, {'answer': REFUSAL, 'citations': [{'label':'S1'}]}, {})['passed']


def test_dataset_gold_is_valid_and_metrics_use_correct_denominators():
    assert {c['split'] for c in DATASET['cases']} == {'development', 'acceptance'}
    results = [dict(answer_accuracy=True, citation_support=False, refusal_correct=None, passed=False),
               dict(answer_accuracy=True, citation_support=True, refusal_correct=True, passed=True)]
    assert aggregate(results) == dict(answer_accuracy=1, citation_support=0.5, refusal_correct=1, passed=0.5)
    with pytest.raises(ValueError):
        aggregate([])


@pytest.mark.parametrize('threshold,expected_code', [(0.1, 0), (1.0, 1)])
def test_offline_runner_isolated_and_has_no_fabricated_answer_metrics(tmp_path, threshold, expected_code):
    import os
    from pathlib import Path
    import subprocess
    import sys
    storage = tmp_path / 'existing-workspace'
    storage.mkdir()
    marker = storage / 'keep.txt'
    marker.write_text('existing data')
    report_path = tmp_path / 'report.json'
    environment = os.environ | {
        'OPENAI_API_KEY': 'synthetic-must-not-be-used-or-printed',
        'CHROMA_PERSIST_DIRECTORY': str(storage), 'UPLOAD_DIRECTORY': str(storage),
    }
    result = subprocess.run([sys.executable, '-m', 'evaluation.run', '--threshold', str(threshold), '--output', str(report_path)],
                            cwd=Path(__file__).resolve().parents[1], env=environment,
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == expected_code, result.stderr
    report = json.loads(report_path.read_text())
    assert report['mean_evidence_recall'] == (1 if expected_code == 0 else 0)
    assert len(report['cases']) == len(DATASET['cases']) and report['mode'] == 'retrieval'
    assert 'quality' not in report and report['generation_model'] is None
    assert all('answer_accuracy' not in c for c in report['cases'])
    assert 'synthetic-must-not-be-used-or-printed' not in result.stdout + result.stderr + report_path.read_text()
    assert list(storage.iterdir()) == [marker] and marker.read_text() == 'existing data'


@pytest.mark.asyncio
async def test_live_report_counts_provider_errors_as_failures_without_exposing_details(benchmark, monkeypatch):
    from evaluation import corpus
    from evaluation.run import evaluate
    from app.core.exceptions import LLMServiceException
    from app.services.embedding_service import embedding_service
    cases, pages, _ = benchmark
    monkeypatch.setattr(corpus, 'ingest_corpus', AsyncMock(return_value=(cases, pages)))
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    async def embed(query):
        return embedding_service._demo_vector(query)
    monkeypatch.setattr(embedding_service, 'embed_query', embed)
    monkeypatch.setattr(llm_service, 'generate_response', AsyncMock(
        side_effect=LLMServiceException('synthetic-private-provider-detail')))
    report = await evaluate('live', 2, 0.1)
    errors = [case for case in report['cases'] if case.get('error')]
    assert errors and all(not case['passed'] for case in errors)
    assert report['quality']['passed'] < 1
    assert report['generation_model'] == settings.OPENAI_MODEL
    assert 'synthetic-private-provider-detail' not in json.dumps(report)


@pytest.mark.asyncio
async def test_lyra_ranks_first_after_reopen_independent_of_selected_document_order(benchmark, monkeypatch):
    from app.services import retrieval_service as module
    cases, _, service = benchmark
    case = next(c for c in cases if c['id'] == 'lyra-retention')
    before = {d.id: d.model_dump() for d in service.documents()}
    reopened = DocumentService(DocumentRepository(service.repository.database_path), service.upload_directory,
                               vectors=service.vectors, embeddings=service.embeddings)
    await reopened.recover()
    monkeypatch.setattr(module, 'document_repository', reopened.repository)
    for selection in [case['document_ids'], list(reversed(case['document_ids']))]:
        result, _ = await retrieval_service.retrieve_relevant_chunks(
            case['question'], selection, top_k=1, score_threshold=0.1)
        assert len(result) == 1 and evidence_recall(case, result) == 1
        citation = citation_service.generate_grounded_citations(result)[0]
        assert citation.doc_id == case['claims'][0]['evidence'][0]['document_id']
        assert '30 days' in citation.snippet and citation.label == 'S1'
    assert {d.id: d.model_dump() for d in reopened.documents()} == before
