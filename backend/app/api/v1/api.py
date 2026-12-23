from fastapi import APIRouter, Depends
from app.api.v1.endpoints import auth, health, documents, chat, conversations, feedback, workspace
from app.core.auth import require_workspace_access
from app.core.config import settings

api_router = APIRouter()
api_router.include_router(health.router, tags=["System Health"])
api_router.include_router(auth.router, prefix="/auth", tags=["Accounts"])
protected_router = APIRouter(dependencies=[Depends(require_workspace_access)])

@protected_router.get("/session", tags=["Workspace"])
async def workspace_session():
    from app.core.identity import credentials, owner_context
    if settings.ACCESS_MODE == "accounts":
        member = owner_context.get()
        return {"mode": settings.APP_MODE, "access": "accounts", "workspace_id": member.workspace_id, "role": member.role}
    result = {"mode": settings.APP_MODE, "access": "private_corpus" if credentials() else "shared_workspace"}
    if result["access"] == "private_corpus":
        result["owner_id"] = owner_context.get()
    return result

protected_router.include_router(documents.router, prefix="/documents", tags=["Document Management"])
protected_router.include_router(chat.router, prefix="/chat", tags=["RAG Chat"])
protected_router.include_router(conversations.router, prefix="/conversations", tags=["Saved Conversations"])
protected_router.include_router(feedback.router, prefix="/feedback", tags=["Private Feedback"])
protected_router.include_router(workspace.router, prefix="/workspace", tags=["Workspace Members"])
api_router.include_router(protected_router)
