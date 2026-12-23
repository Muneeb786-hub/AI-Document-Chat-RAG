"""Cookie sessions and forged-request checks for accounts mode."""
import asyncio
from http.cookies import CookieError, SimpleCookie
import json

from fastapi import HTTPException, Request

from app.core.config import settings
from app.core.permissions import PUBLIC, ROLE_PERMISSIONS, SIGNED_IN, required_permission

REQUEST_HEADER, REQUEST_VALUE = 'x-requested-with', 'document-chat'


def cookie_name():
    # The __Host- prefix makes browsers refuse the cookie unless it is Secure and set by this exact host.
    return '__Host-session' if settings.SECURE_COOKIES else 'local_session'


def set_session_cookie(response, token):
    from app.services.account_service import ABSOLUTE_SECONDS
    response.set_cookie(cookie_name(), token, max_age=ABSOLUTE_SECONDS, path='/', secure=settings.SECURE_COOKIES,
                        httponly=True, samesite='lax')


def clear_session_cookie(response):
    response.delete_cookie(cookie_name(), path='/', secure=settings.SECURE_COOKIES, httponly=True, samesite='lax')


def check_request_origin(method, headers):
    """Another website can make a browser send the cookie, but not this header from an allowed origin."""
    if method in {'GET', 'HEAD', 'OPTIONS'}:
        return
    origin = headers.get(b'origin', b'').decode('latin1')
    if origin not in settings.BACKEND_CORS_ORIGINS or headers.get(REQUEST_HEADER.encode(), b'') != REQUEST_VALUE.encode():
        raise HTTPException(403, 'This request did not come from the application.')


async def resolve_session(headers):
    from app.services.account_service import account_service
    cookies = SimpleCookie()
    try:
        cookies.load(headers.get(b'cookie', b'').decode('latin1'))
    except CookieError:
        cookies = {}
    morsel = cookies.get(cookie_name())
    session = await asyncio.to_thread(account_service().session, morsel.value) if morsel else None
    if session is None:
        raise HTTPException(401, 'Sign in to continue.')
    return session


async def resolve_member(session, headers):
    """404 for workspaces that do not exist and for ones the person does not belong to, so neither is revealed."""
    from app.services.workspace_service import workspace_service
    workspace_id = headers.get(b'x-workspace-id', b'').decode('latin1')
    if not workspace_id:
        raise HTTPException(400, 'Choose a workspace first.')
    member = await asyncio.to_thread(workspace_service().member, session, workspace_id)
    if member is None:
        raise HTTPException(404, 'Workspace not found.')
    return member


async def authorize(method, path, headers):
    """Returns (session, member) for a request in accounts mode; either is None when the route needs none."""
    permission = required_permission(method, path)
    if permission is None:
        raise HTTPException(404, 'Not Found')
    if permission == PUBLIC:
        return None, None
    session = await resolve_session(headers)
    if permission == SIGNED_IN:
        return session, None
    member = await resolve_member(session, headers)
    if permission not in ROLE_PERMISSIONS[member.role]:
        raise HTTPException(403, 'Your role in this workspace does not allow this.')
    return session, member


class MembershipGuard:
    """Recheck access before each part of a read reaches the client: an answer can take seconds to generate."""

    def __init__(self, send, session, member):
        self.send, self.session, self.member = send, session, member
        self.start = None  # Held back until the first content, so a refusal can still replace the whole reply.
        self.blocked = False

    async def __call__(self, message):
        if self.blocked:
            return
        if message['type'] == 'http.response.start':
            self.start = message
            return
        if message.get('body'):
            from app.services.workspace_service import workspace_service
            if await asyncio.to_thread(workspace_service().member, self.session, self.member.workspace_id) is None:
                self.blocked = True
                return await self._refuse()
        if self.start:
            start, self.start = self.start, None
            await self.send(start)
        await self.send(message)

    async def _refuse(self):
        detail = 'You no longer have access to this workspace.'
        if self.start is None:  # Only streamed answers have several parts.
            body = 'data: ' + json.dumps({'error': {'code': 'ACCESS_ENDED', 'message': detail}}) + '\n\n'
            return await self.send({'type': 'http.response.body', 'body': body.encode(), 'more_body': False})
        body = json.dumps({'detail': detail}).encode()
        await self.send({'type': 'http.response.start', 'status': 404, 'headers': [
            (b'content-type', b'application/json'), (b'content-length', str(len(body)).encode())]})
        await self.send({'type': 'http.response.body', 'body': body, 'more_body': False})


async def accounts_only():
    if settings.ACCESS_MODE != 'accounts':
        raise HTTPException(404, 'Not Found')


async def current_session(request: Request):
    """Set by RequestGuardMiddleware, which checks every protected request before its body is read."""
    session = getattr(request.state, 'session', None)
    if session is None:
        raise HTTPException(401, 'Sign in to continue.')
    return session
