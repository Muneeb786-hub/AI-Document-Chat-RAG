"""Cookie sessions and forged-request checks for accounts mode."""
import asyncio
from http.cookies import CookieError, SimpleCookie

from fastapi import HTTPException, Request

from app.core.config import settings

REQUEST_HEADER, REQUEST_VALUE = 'x-requested-with', 'document-chat'
PUBLIC_ACTIONS = ('sign-in', 'activate', 'reset-password')


def cookie_name():
    # The __Host- prefix makes browsers refuse the cookie unless it is Secure and set by this exact host.
    return '__Host-session' if settings.SECURE_COOKIES else 'local_session'


def set_session_cookie(response, token):
    from app.services.account_service import ABSOLUTE_SECONDS
    response.set_cookie(cookie_name(), token, max_age=ABSOLUTE_SECONDS, path='/', secure=settings.SECURE_COOKIES,
                        httponly=True, samesite='lax')


def clear_session_cookie(response):
    response.delete_cookie(cookie_name(), path='/', secure=settings.SECURE_COOKIES, httponly=True, samesite='lax')


def is_public(path):
    return path in {f'{settings.API_V1_STR}/auth/{action}' for action in PUBLIC_ACTIONS}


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


async def accounts_only():
    if settings.ACCESS_MODE != 'accounts':
        raise HTTPException(404, 'Not Found')


async def current_session(request: Request):
    """Set by RequestGuardMiddleware, which checks every protected request before its body is read."""
    session = getattr(request.state, 'session', None)
    if session is None:
        raise HTTPException(401, 'Sign in to continue.')
    return session
