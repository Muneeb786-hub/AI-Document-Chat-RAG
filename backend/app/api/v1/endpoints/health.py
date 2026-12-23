import asyncio
from pathlib import Path
from typing import Dict, Any
from fastapi import APIRouter, Response, status
from app.core.config import settings
from app.services.document_repository import document_repository

router = APIRouter()


@router.get(
    "/health",
    status_code=status.HTTP_200_OK,
    summary="Liveness Health Check",
    description="Returns standard system health status for monitoring probes and frontend indicators.",
)
async def health_check() -> Dict[str, Any]:
    return {
        "status": "ok",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "access_mode": settings.ACCESS_MODE,
    }


@router.get(
    "/ready",
    status_code=status.HTTP_200_OK,
    summary="Readiness Storage Check",
    description="Verifies disk storage and system resources are available to accept ingest requests.",
)
async def readiness_check(response: Response) -> Dict[str, Any]:
    upload_dir_ok = Path(settings.UPLOAD_DIRECTORY).exists()
    chroma_dir_ok = Path(settings.CHROMA_PERSIST_DIRECTORY).exists()

    try:
        await asyncio.to_thread(document_repository.ping)
        metadata_ok = True
    except Exception:
        metadata_ok = False
    is_ready = upload_dir_ok and chroma_dir_ok and metadata_ok
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ready" if is_ready else "initializing",
        "storage": {
            "upload_directory_ready": upload_dir_ok,
            "chroma_directory_ready": chroma_dir_ok,
            "metadata_database_ready": metadata_ok,
        },
        "model_config": {
            "embedding_provider": settings.EMBEDDING_PROVIDER,
            "llm_model": settings.OPENAI_MODEL,
        },
    }
