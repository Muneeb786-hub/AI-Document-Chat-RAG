"""Reject unauthorized requests before multipart parsing and bound incoming bodies."""
from fastapi import HTTPException
from starlette.responses import JSONResponse
from app.core.auth import check_workspace_token
from app.core.config import settings
from app.core.identity import owner_context
from app.core.permissions import READ, required_permission
from app.core.sessions import MembershipGuard, authorize, check_request_origin


class RequestGuardMiddleware:
    def __init__(self, app):
        self.app = app
        self.active = {"ingestion":0, "query":0}

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] == "OPTIONS":
            return await self.app(scope, receive, send)
        path = scope["path"]
        prefix = settings.API_V1_STR
        protected = path.startswith(prefix + "/") and path not in {prefix + "/health", prefix + "/ready", prefix + "/openapi.json"}
        headers = dict(scope.get("headers", []))
        owner = session = None  # Public routes get no document scope at all.
        if protected and settings.ACCESS_MODE == "accounts":
            try:
                check_request_origin(scope["method"], headers)
                session, owner = await authorize(scope["method"], path[len(prefix):], headers)
                scope.setdefault("state", {})["session"] = session
                if owner and required_permission(scope["method"], path[len(prefix):]) == READ:
                    send = MembershipGuard(send, session, owner)
            except HTTPException as exc:
                return await JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)(scope, receive, send)
        elif protected:
            try:
                owner = check_workspace_token(headers.get(b"authorization", b"").decode("latin1"))
            except HTTPException as exc:
                return await JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)(scope, receive, send)
        limit = settings.MAX_FILE_SIZE_MB * 1024 * 1024 + 1024 * 1024 if path == prefix + "/documents/upload" else 64 * 1024
        too_large = f'This file is larger than the {settings.MAX_FILE_SIZE_MB} MB limit.' if path == prefix + '/documents/upload' else 'This request is too large.'
        try:
            declared = int(headers.get(b"content-length", b"0"))
        except ValueError:
            return await JSONResponse({"detail": "Invalid Content-Length."}, status_code=400)(scope, receive, send)
        if declared > limit:
            return await JSONResponse({"detail": too_large}, status_code=413)(scope, receive, send)
        received = 0

        async def bounded_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise HTTPException(413, too_large)
                if session and not message.get("more_body"):
                    # A slow upload can outlast the person's access, so check again before acting on it.
                    await authorize(scope["method"], path[len(prefix):], headers)
            return message

        bucket = None
        if protected and scope['method'] == 'POST':
            if path == prefix + '/documents/upload' or path == prefix + '/documents/sample' or path.endswith('/retry'):
                bucket = 'ingestion'
            elif path.startswith(prefix + '/chat/') or path in {prefix + '/documents/query', prefix + '/documents/compare'}:
                bucket = 'query'
        capacity_limit = settings.MAX_CONCURRENT_INGESTIONS if bucket == 'ingestion' else settings.MAX_CONCURRENT_QUERIES
        if bucket and self.active[bucket] >= capacity_limit:
            return await JSONResponse({'detail':'The server is busy. Try again in a moment.'}, status_code=429,
                                      headers={'Retry-After':'1'})(scope, receive, send)
        if bucket:
            self.active[bucket] += 1
        identity = owner_context.set(owner)
        try:
            await self.app(scope, bounded_receive, send)
        finally:
            owner_context.reset(identity)
            if bucket:
                self.active[bucket] -= 1
