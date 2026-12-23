"""Personal private-corpus credentials or explicit legacy single-workspace access."""
import secrets
from typing import AsyncGenerator
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.core.config import settings

bearer = HTTPBearer(auto_error=False)

def check_workspace_token(authorization: str) -> str:
    if settings.ACCESS_MODE != "token":
        raise HTTPException(401, "Access tokens are not accepted. Sign in to continue.")
    from app.core.identity import credentials, resolve_owner
    records = credentials()
    scheme, _, token = authorization.partition(" ")
    if records:
        owner = resolve_owner(token) if scheme.lower() == "bearer" and len(token) >= 32 else None
        if owner is None:
            raise HTTPException(401, "A valid personal access credential is required.", headers={"WWW-Authenticate":"Bearer"})
        return owner
    expected = settings.WORKSPACE_ACCESS_TOKEN.get_secret_value()
    if len(expected) < 32:
        raise HTTPException(503, "Workspace access is not configured.")
    scheme, _, token = authorization.partition(" ")
    supplied = token if scheme.lower() == "bearer" else ""
    if not secrets.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(401, "A valid workspace access token is required.", headers={"WWW-Authenticate": "Bearer"})
    return "legacy"


async def require_workspace_access(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> AsyncGenerator[object, None]:
    from app.core.identity import Member, owner_context
    if settings.ACCESS_MODE == "accounts" and isinstance(owner_context.get(), Member):
        yield owner_context.get()  # RequestGuardMiddleware verified the session and membership.
        return
    owner = check_workspace_token(f"{credentials.scheme} {credentials.credentials}" if credentials else "")
    context = owner_context.set(owner)
    try:
        yield owner
    finally:
        owner_context.reset(context)
