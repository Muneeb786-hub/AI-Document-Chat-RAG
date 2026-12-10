"""Single-workspace authorization. All token holders share the same corpus."""
import secrets
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.core.config import settings

bearer = HTTPBearer(auto_error=False)

def check_workspace_token(authorization: str) -> None:
    expected = settings.WORKSPACE_ACCESS_TOKEN.get_secret_value()
    if len(expected) < 32:
        raise HTTPException(503, "Workspace access is not configured.")
    scheme, _, token = authorization.partition(" ")
    supplied = token if scheme.lower() == "bearer" else ""
    if not secrets.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(401, "A valid workspace access token is required.", headers={"WWW-Authenticate": "Bearer"})


async def require_workspace_access(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> None:
    check_workspace_token(f"{credentials.scheme} {credentials.credentials}" if credentials else "")
