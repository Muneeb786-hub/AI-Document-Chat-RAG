"""Malformed and interrupted provider results must never become successful evidence."""
import types
from unittest.mock import AsyncMock
import pytest
from app.core.config import settings
from app.core.exceptions import LLMServiceException
from app.services.llm_service import OpenAILLMService
from app.services.embedding_service import OpenAIEmbeddingService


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
