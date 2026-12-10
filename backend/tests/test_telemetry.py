"""Correlation, safe failures and streaming integrity without external monitoring."""
import asyncio
import json
from unittest.mock import Mock
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.core.telemetry import RequestTelemetryMiddleware
from app.core.logging import request_id_context


@pytest.mark.asyncio
async def test_ids_on_success_and_authorization_failure_are_server_generated():
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        one = await client.get('/api/v1/health', headers={'X-Request-ID':'untrusted-secret'})
        two = await client.get('/api/v1/documents')
    assert one.status_code == 200 and two.status_code == 401
    assert len(one.headers['X-Request-ID']) == 32
    assert one.headers['X-Request-ID'] != two.headers['X-Request-ID']
    assert 'untrusted-secret' != one.headers['X-Request-ID']
    assert request_id_context.get() == '-'


@pytest.mark.asyncio
async def test_unexpected_error_is_sanitized_and_cors_readable(monkeypatch):
    from app.core import telemetry
    log = Mock()
    monkeypatch.setattr(telemetry.logger, 'info', log)
    application = FastAPI()
    application.add_middleware(RequestTelemetryMiddleware)
    @application.get('/items/{item_id}')
    async def broken(item_id: str):
        raise RuntimeError('private-provider-key')
    async with AsyncClient(transport=ASGITransport(app=application), base_url='http://test') as client:
        response = await client.get('/items/private-document?token=private-query')
    assert response.status_code == 500
    assert response.json()['error']['request_id'] == response.headers['X-Request-ID']
    assert 'private' not in response.text
    event = json.loads(log.call_args.args[0])
    assert event['route'] == '/items/{item_id}' and event['outcome'] == 'failed'
    assert 'private' not in json.dumps(event)


@pytest.mark.asyncio
async def test_concurrent_requests_keep_distinct_contexts():
    application = FastAPI()
    application.add_middleware(RequestTelemetryMiddleware)
    @application.get('/correlation')
    async def correlation():
        before = request_id_context.get()
        await asyncio.sleep(0)
        return {'before':before, 'after':request_id_context.get()}
    async with AsyncClient(transport=ASGITransport(app=application), base_url='http://test') as client:
        responses = await asyncio.gather(*(client.get('/correlation') for _ in range(10)))
    assert len({r.headers['X-Request-ID'] for r in responses}) == 10
    for response in responses:
        assert response.json()['before'] == response.json()['after'] == response.headers['X-Request-ID']
    assert request_id_context.get() == '-'


@pytest.mark.asyncio
async def test_partial_stream_never_receives_replacement_success():
    messages = []
    async def stream(scope, receive, send):
        await send({'type':'http.response.start','status':200,'headers':[]})
        await send({'type':'http.response.body','body':b'partial','more_body':True})
        raise RuntimeError('interrupted')
    async def send(message):
        messages.append(message)
    with pytest.raises(RuntimeError):
        await RequestTelemetryMiddleware(stream)({'type':'http'}, None, send)
    assert len([m for m in messages if m['type'] == 'http.response.start']) == 1
    assert messages[-1]['body'] == b'partial' and messages[-1]['more_body']
    assert request_id_context.get() == '-'


@pytest.mark.asyncio
async def test_browser_can_read_correlation_header():
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        response = await client.get('/api/v1/health', headers={'Origin':'http://localhost:3002'})
    assert 'x-request-id' in response.headers['access-control-expose-headers'].lower()


@pytest.mark.asyncio
async def test_cancelled_request_resets_context_and_propagates():
    async def cancelled(scope, receive, send):
        raise asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await RequestTelemetryMiddleware(cancelled)({'type':'http'}, None, None)
    assert request_id_context.get() == '-'
