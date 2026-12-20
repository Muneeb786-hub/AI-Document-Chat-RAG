"""Malformed and interrupted provider results must never become successful evidence."""
import json
import types
from unittest.mock import AsyncMock
import pytest
from app.core.config import settings
from app.core.exceptions import LLMServiceException
from app.models.schemas import DocumentChunk
from app.services.llm_service import OpenAILLMService, llm_service
from app.services.embedding_service import OpenAIEmbeddingService
from app.services.rag_service import rag_service, retrieval_service


@pytest.mark.asyncio
@pytest.mark.parametrize('outcome', ['valid', 'unsupported', 'interrupted', 'refusal'])
async def test_live_sse_only_emits_completed_validated_answers(monkeypatch, outcome):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    source = 'Backups are retained for 14 days.'
    chunk = DocumentChunk(
        chunk_id='source', doc_id='doc', doc_name='policy.pdf', chunk_index=0,
        page_number=1, content=source, char_start=0, char_end=len(source),
        chunking_version='page-spans-v2', similarity_score=1,
    )
    monkeypatch.setattr(retrieval_service, 'retrieve_relevant_chunks',
                        AsyncMock(return_value=([chunk], '')))
    supported = 'Backups are retained for 14 days [S1].'

    async def provider(*args):
        if outcome == 'refusal':
            yield rag_service.NO_EVIDENCE
            return
        yield supported
        if outcome == 'unsupported':
            yield '\nThe backups are encrypted [S1].'
        elif outcome == 'interrupted':
            raise LLMServiceException('Provider stream ended early.')

    monkeypatch.setattr(llm_service, 'stream_response', provider)
    events = [event[6:].strip() async for event in rag_service.stream_rag_chat('Backup retention?')]
    if outcome in {'unsupported', 'interrupted'}:
        assert len(events) == 1
        assert 'error' in json.loads(events[0])
        return

    assert events[-1] == '[DONE]'
    assert json.loads(events[0]) == {'citations': []}
    answer, citations = map(json.loads, events[1:-1])
    if outcome == 'refusal':
        assert answer['token'] == rag_service.NO_EVIDENCE
        assert citations['citations'] == []
    else:
        assert answer['token'] == supported
        assert citations['citations'][0]['label'] == 'S1'


@pytest.mark.asyncio
@pytest.mark.parametrize('reason,valid', [(None,False),('length',False),('content_filter',False),('tool_calls',False),('stop',True)])
async def test_stream_requires_successful_terminal_event(monkeypatch, reason, valid):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    class Stream:
        close = AsyncMock()
        def __aiter__(self):
            return self.events()
        async def events(self):
            yield types.SimpleNamespace(choices=[types.SimpleNamespace(delta=types.SimpleNamespace(content='Partial answer [S1].'), finish_reason=None)])
            if reason:
                yield types.SimpleNamespace(choices=[types.SimpleNamespace(delta=types.SimpleNamespace(content=None), finish_reason=reason)])
    stream = Stream()
    service = OpenAILLMService()
    service._client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=AsyncMock(return_value=stream))))
    if valid:
        assert await service.generate_response([]) == 'Partial answer [S1].'
    else:
        with pytest.raises(LLMServiceException):
            await service.generate_response([])
    stream.close.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize('indices,vector', [([0,0],[1.,0.]),([1,2],[1.,0.]),([0,1],[float('nan'),1.]),([0,1],[float('inf'),1.]),([0,1],[0.,0.])])
async def test_invalid_embedding_payload_fails_closed(monkeypatch, indices, vector):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    service = OpenAIEmbeddingService()
    service._dimension = 2
    response = types.SimpleNamespace(data=[types.SimpleNamespace(index=i, embedding=vector) for i in indices])
    service._client = types.SimpleNamespace(embeddings=types.SimpleNamespace(create=AsyncMock(return_value=response)))
    with pytest.raises(LLMServiceException):
        await service.embed_texts(['one','two'])
