"""Local request correlation without logging bodies, credentials, queries or raw URLs."""
import asyncio
import json
import time
import uuid
from starlette.responses import JSONResponse
from app.core.logging import logger, request_id_context


class RequestTelemetryMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        request_id = uuid.uuid4().hex
        token = request_id_context.set(request_id)
        scope.setdefault('state', {})['request_id'] = request_id
        started, status, outcome = time.monotonic(), 500, 'completed'
        response_started = False

        async def correlated_send(message):
            nonlocal response_started, status
            if message['type'] == 'http.response.start':
                response_started = True
                status = message['status']
                message = dict(message)
                message['headers'] = [(k,v) for k,v in message.get('headers', []) if k.lower() != b'x-request-id']
                message['headers'].append((b'x-request-id', request_id.encode('ascii')))
            await send(message)

        try:
            await self.app(scope, receive, correlated_send)
        except asyncio.CancelledError:
            outcome = 'cancelled'
            raise
        except Exception:
            outcome = 'failed'
            if response_started:
                # Never append a replacement response or success terminator to a partial stream.
                raise
            response = JSONResponse({'error': {'code':'INTERNAL_ERROR',
                'message':'The request could not be completed. Please retry.', 'request_id':request_id}},
                status_code=500, headers={'X-Content-Type-Options':'nosniff', 'X-Frame-Options':'DENY'})
            await response(scope, receive, correlated_send)
        finally:
            route = scope.get('route')
            logger.info(json.dumps({'event':'http_request', 'request_id':request_id,
                'route':getattr(route, 'path', 'unmatched'), 'status':status, 'outcome':outcome,
                'duration_ms':round((time.monotonic() - started) * 1000, 2)}))
            request_id_context.reset(token)
