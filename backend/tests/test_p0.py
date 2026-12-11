import json
import types
from pathlib import Path
from unittest.mock import AsyncMock

import fitz
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from starlette.requests import Request

from app.main import app
from app.core.config import Settings, settings
from app.core.exceptions import LLMServiceException, VectorStoreException
from app.core.rate_limiter import InMemoryRateLimiter
from app.services.embedding_service import OpenAIEmbeddingService, embedding_service
from app.services.llm_service import OpenAILLMService
from app.services.rag_service import rag_service
from app.services.retrieval_service import retrieval_service
from app.services.vector_store import vector_store
from app.models.schemas import DocumentChunk
from app.api.v1.endpoints import documents
from tests.conftest import AUTH_HEADERS, TEST_TOKEN

PROTECTED_ROUTES = [
    ('GET', '/session'), ('GET', '/documents'), ('GET', '/documents/id/chunks'),
    ('POST', '/documents/upload'), ('DELETE', '/documents/id'),
    ('POST', '/documents/sample'), ('POST', '/documents/query'), ('POST', '/documents/id/retry'),
    ('POST', '/documents/compare'), ('POST', '/chat/query'),
    ('POST', '/chat/stream'), ('POST', '/chat/extract'),
]

@pytest.mark.asyncio
@pytest.mark.parametrize('method,path', PROTECTED_ROUTES)
@pytest.mark.parametrize('headers', [{}, {'Authorization': 'Bearer wrong'}, {'Authorization': 'Basic wrong'}])
async def test_all_workspace_operations_require_authorization(method, path, headers):
    # Authorization must run before JSON or multipart parsing.
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        response = await client.request(method, '/api/v1' + path, headers=headers, content=b'invalid')
        assert response.status_code == 401
        assert response.headers['www-authenticate'] == 'Bearer'

@pytest.mark.asyncio
async def test_session_and_cors_preflight():
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        response = await client.get('/api/v1/session', headers=AUTH_HEADERS)
        assert response.json() == {'mode': 'demo', 'access': 'shared_workspace'}
        response = await client.options('/api/v1/chat/stream', headers={
            'Origin': 'http://localhost:3002', 'Access-Control-Request-Method': 'POST',
            'Access-Control-Request-Headers': 'authorization,content-type',
        })
        assert response.status_code == 200
        assert response.headers['access-control-allow-origin'] == 'http://localhost:3002'

@pytest.mark.asyncio
async def test_unconfigured_auth_fails_closed(monkeypatch):
    monkeypatch.setattr(settings, 'WORKSPACE_ACCESS_TOKEN', SecretStr(''))
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        assert (await client.get('/api/v1/documents')).status_code == 503
        assert (await client.get('/api/v1/health')).status_code == 200


def test_mode_isolation_and_runtime_configuration(tmp_path):
    base = dict(_env_file=None, WORKSPACE_ACCESS_TOKEN=TEST_TOKEN,
                CHROMA_PERSIST_DIRECTORY=str(tmp_path / 'chroma'), UPLOAD_DIRECTORY=str(tmp_path / 'uploads'))
    live = Settings(**base, APP_MODE='live', OPENAI_API_KEY='')
    demo = Settings(**base, APP_MODE='demo', OPENAI_API_KEY='')
    assert live.CHROMA_PERSIST_DIRECTORY != demo.CHROMA_PERSIST_DIRECTORY
    assert live.UPLOAD_DIRECTORY != demo.UPLOAD_DIRECTORY
    with pytest.raises(RuntimeError, match='Live mode requires'):
        live.validate_runtime()
    demo.validate_runtime()


def test_forwarded_headers_do_not_reset_quota():
    limiter = InMemoryRateLimiter(requests_per_window=1)
    def req(value):
        return Request({'type': 'http', 'client': ('192.0.2.1', 123), 'headers': [(b'x-forwarded-for', value)]})
    assert limiter.check_rate_limit(req(b'one'))[0]
    assert not limiter.check_rate_limit(req(b'two'))[0]


def chunk(score=0.1):
    return DocumentChunk(chunk_id='test-chunk', doc_id='test-doc', doc_name='evidence.pdf',
                         chunk_index=0, page_number=1, content='Actual source evidence: revenue grew 28%.',
                         char_start=0, char_end=len('Actual source evidence: revenue grew 28%.'),
                         chunking_version='page-spans-v2', similarity_score=score)

@pytest.mark.asyncio
async def test_threshold_does_not_force_an_irrelevant_match(monkeypatch):
    from app.services.document_repository import document_repository
    monkeypatch.setattr(document_repository, 'ready_ids', lambda index, candidates=None: ['test-doc'])
    monkeypatch.setattr(embedding_service, 'embed_query', AsyncMock(return_value=[1.0]))
    monkeypatch.setattr(vector_store, 'query_similar_chunks', lambda **_: [chunk()])
    chunks, context = await retrieval_service.retrieve_relevant_chunks('revenue', score_threshold=0.9)
    assert chunks == [] and context == ''
    assert await retrieval_service.retrieve_relevant_chunks('revenue', document_ids=[]) == ([], '')

@pytest.mark.asyncio
async def test_live_embedding_outage_never_returns_demo_vectors(monkeypatch):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    service = OpenAIEmbeddingService()
    service._client = types.SimpleNamespace(embeddings=types.SimpleNamespace(create=AsyncMock(side_effect=RuntimeError('private provider detail'))))
    with pytest.raises(LLMServiceException) as error:
        await service.embed_texts(['source text'])
    assert 'private provider detail' not in error.value.detail

@pytest.mark.asyncio
async def test_live_llm_outage_never_returns_canned_text(monkeypatch):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    service = OpenAILLMService()
    service._client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=AsyncMock(side_effect=RuntimeError('private detail')))))
    with pytest.raises(LLMServiceException):
        await service.generate_response([{'role': 'user', 'content': 'Question'}])

@pytest.mark.asyncio
async def test_partial_provider_stream_closes_and_reports_failure(monkeypatch):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    class FailingStream:
        closed = False
        def __aiter__(self): return self.iterate()
        async def iterate(self):
            yield types.SimpleNamespace(choices=[types.SimpleNamespace(delta=types.SimpleNamespace(content='partial'))])
            raise RuntimeError('private detail')
        async def close(self): self.closed = True
    upstream = FailingStream()
    service = OpenAILLMService()
    service._client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=AsyncMock(return_value=upstream))))
    parts = []
    with pytest.raises(LLMServiceException):
        async for token in service.stream_response([{'role': 'user', 'content': 'Question'}]): parts.append(token)
    assert parts == ['partial']
    assert upstream.closed

@pytest.mark.asyncio
async def test_rag_stream_failure_is_an_error_event_not_done(monkeypatch):
    monkeypatch.setattr(retrieval_service, 'retrieve_relevant_chunks', AsyncMock(side_effect=LLMServiceException('Provider unavailable.')))
    events = [event async for event in rag_service.stream_rag_chat('Question')]
    assert len(events) == 1
    assert json.loads(events[0][6:])['error']['message'] == 'Provider unavailable.'
    assert not any('[DONE]' in event for event in events)

@pytest.mark.asyncio
async def test_no_evidence_abstains_without_provider(monkeypatch):
    from app.services.llm_service import llm_service
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    monkeypatch.setattr(retrieval_service, 'retrieve_relevant_chunks', AsyncMock(return_value=([], '')))
    provider = AsyncMock(side_effect=AssertionError('Provider must not be called'))
    monkeypatch.setattr(llm_service, 'generate_response', provider)
    response = await rag_service.query_rag_sync('Unknown')
    assert response.answer == rag_service.NO_EVIDENCE
    assert response.citations == []
    provider.assert_not_called()

@pytest.mark.asyncio
async def test_invalid_extraction_does_not_become_success(monkeypatch):
    from app.services.llm_service import llm_service
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    monkeypatch.setattr(retrieval_service, 'retrieve_relevant_chunks', AsyncMock(return_value=([chunk()], 'source')))
    monkeypatch.setattr(llm_service, 'generate_response', AsyncMock(return_value='not JSON'))
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test', headers=AUTH_HEADERS) as client:
        response = await client.post('/api/v1/chat/extract', json={'query': 'Extract metrics'})
        assert response.status_code == 502
        assert 'extracted_data' not in response.json()

@pytest.mark.asyncio
async def test_valid_extraction_is_preserved(monkeypatch):
    from app.services.llm_service import llm_service
    data = {'summary': 'Revenue grew.', 'key_entities': [], 'quantitative_metrics': {'growth_percent': 28}, 'dates_or_milestones': [], 'findings': ['Revenue grew 28%.']}
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    monkeypatch.setattr(retrieval_service, 'retrieve_relevant_chunks', AsyncMock(return_value=([chunk()], 'source')))
    monkeypatch.setattr(llm_service, 'generate_response', AsyncMock(return_value=json.dumps(data)))
    result = await rag_service.extract_structured_json('Extract revenue')
    assert result.extracted_data == data


def pdf_bytes(text='Actual document content for indexing.'):
    doc = fitz.open(); page = doc.new_page()
    if text: page.insert_text((50, 72), text)
    data = doc.tobytes(); doc.close()
    return data

@pytest.mark.asyncio
async def test_failed_upload_is_visible_and_retryable_without_ready_vectors(monkeypatch):
    before_docs = set(documents.get_document_store())
    monkeypatch.setattr(embedding_service, 'embed_texts', AsyncMock(side_effect=LLMServiceException('Provider unavailable.')))
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test', headers=AUTH_HEADERS) as client:
        response = await client.post('/api/v1/documents/upload', files={'file': ('failed.pdf', pdf_bytes(), 'application/pdf')})
        assert response.status_code == 502
    new_ids = set(documents.get_document_store()) - before_docs
    assert len(new_ids) == 1
    failed = documents.get_document_store()[new_ids.pop()]
    assert failed.status == 'error' and failed.can_retry and not failed.searchable
    assert (Path(settings.UPLOAD_DIRECTORY) / failed.filename).exists()
    assert vector_store.get_chunks_by_document(failed.id) == []

@pytest.mark.asyncio
async def test_blank_pdf_is_not_ready():
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test', headers=AUTH_HEADERS) as client:
        response = await client.post('/api/v1/documents/upload', files={'file': ('blank.pdf', pdf_bytes(''), 'application/pdf')})
        assert response.status_code == 422

@pytest.mark.asyncio
async def test_failed_vector_delete_keeps_document_registered(monkeypatch):
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test', headers=AUTH_HEADERS) as client:
        uploaded = await client.post('/api/v1/documents/upload', files={'file': ('delete.pdf', pdf_bytes(), 'application/pdf')})
        doc = uploaded.json()['document']
        with monkeypatch.context() as patch:
            def fail(_): raise VectorStoreException('Storage unavailable.')
            patch.setattr(vector_store, 'delete_chunks_by_document', fail)
            response = await client.delete('/api/v1/documents/' + doc['id'])
            assert response.status_code == 500
            assert doc['id'] in documents.get_document_store()
            assert (Path(settings.UPLOAD_DIRECTORY) / doc['filename']).exists()
        assert (await client.delete('/api/v1/documents/' + doc['id'])).status_code == 200

@pytest.mark.asyncio
async def test_request_body_limits_with_and_without_content_length():
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test', headers=AUTH_HEADERS) as client:
        response = await client.post('/api/v1/chat/query', content=b'x' * 65537)
        assert response.status_code == 413
        async def body():
            for _ in range(3): yield b'x' * 30000
        response = await client.post('/api/v1/chat/query', content=body())
        assert response.status_code == 413

@pytest.mark.asyncio
async def test_sample_rejected_in_live_mode(monkeypatch):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test', headers=AUTH_HEADERS) as client:
        assert (await client.post('/api/v1/documents/sample')).status_code == 409

@pytest.mark.asyncio
async def test_live_generation_preserves_provider_output(monkeypatch):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    class WorkingStream:
        closed = False
        def __aiter__(self): return self.iterate()
        async def iterate(self):
            for text in ['Revenue ', 'grew 28%.']:
                yield types.SimpleNamespace(choices=[types.SimpleNamespace(delta=types.SimpleNamespace(content=text), finish_reason=None)])
            yield types.SimpleNamespace(choices=[types.SimpleNamespace(delta=types.SimpleNamespace(content=None), finish_reason='stop')])
        async def close(self): self.closed = True
    upstream = WorkingStream()
    service = OpenAILLMService()
    service._client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=AsyncMock(return_value=upstream))))
    assert await service.generate_response([{'role': 'user', 'content': 'Revenue?'}]) == 'Revenue grew 28%.'
    assert upstream.closed

@pytest.mark.asyncio
@pytest.mark.parametrize('reason', ['length', 'content_filter'])
async def test_incomplete_provider_answers_are_not_success(monkeypatch, reason):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    class IncompleteStream:
        def __aiter__(self): return self.iterate()
        async def iterate(self):
            yield types.SimpleNamespace(choices=[types.SimpleNamespace(delta=types.SimpleNamespace(content='partial'), finish_reason=reason)])
        async def close(self): pass
    service = OpenAILLMService()
    service._client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=AsyncMock(return_value=IncompleteStream()))))
    with pytest.raises(LLMServiceException):
        await service.generate_response([{'role': 'user', 'content': 'Question'}])


def test_demo_does_not_initialize_live_clients_even_with_a_key(monkeypatch):
    monkeypatch.setattr(settings, 'APP_MODE', 'demo')
    monkeypatch.setattr(settings, 'OPENAI_API_KEY', 'synthetic-unused-test-key')
    assert OpenAILLMService()._client is None
    assert OpenAIEmbeddingService()._client is None

@pytest.mark.asyncio
async def test_oversized_upload_stream_is_rejected_before_file_read(monkeypatch):
    monkeypatch.setattr(settings, 'MAX_FILE_SIZE_MB', 1)
    async def body():
        yield b'--probe\r\nContent-Disposition: form-data; name="file"; filename="large.pdf"\r\nContent-Type: application/pdf\r\n\r\n'
        for _ in range(3): yield b'x' * 750000
        yield b'\r\n--probe--\r\n'
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test', headers=AUTH_HEADERS) as client:
        response = await client.post('/api/v1/documents/upload', content=body(), headers={'Content-Type': 'multipart/form-data; boundary=probe'})
        assert response.status_code == 413


@pytest.mark.asyncio
async def test_public_api_schema_keeps_swagger_usable_without_exposing_documents():
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        response = await client.get('/api/v1/openapi.json')
        assert response.status_code == 200
        schema = response.json()
        assert schema['paths']['/api/v1/documents']['get']['security']
        assert (await client.get('/api/v1/documents')).status_code == 401
