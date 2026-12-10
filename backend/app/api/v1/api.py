from fastapi import APIRouter, Depends
from app.api.v1.endpoints import health, documents, chat
from app.core.auth import require_workspace_access
from app.core.config import settings

api_router = APIRouter()
api_router.include_router(health.router, tags=["System Health"])
protected_router = APIRouter(dependencies=[Depends(require_workspace_access)])

@protected_router.get("/session", tags=["Workspace"])
async def workspace_session():
    return {"mode": settings.APP_MODE, "access": "shared_workspace"}

protected_router.include_router(documents.router, prefix="/documents", tags=["Document Management"])
protected_router.include_router(chat.router, prefix="/chat", tags=["RAG Chat"])
api_router.include_router(protected_router)
