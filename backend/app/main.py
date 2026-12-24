from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

from app.core.config import settings
from app.core.logging import logger
from app.core.exceptions import AppException
from app.core.security_headers import SecurityHeadersMiddleware
from app.core.request_guard import RequestGuardMiddleware
from app.core.telemetry import RequestTelemetryMiddleware
from app.api.v1.api import api_router
from app.core.workspace_lock import WorkspaceLock
from app.services.document_service import document_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events for startup and shutdown hooks."""
    logger.info("Initializing %s v%s...", settings.PROJECT_NAME, settings.VERSION)
    settings.validate_runtime()
    settings.ensure_directories()
    logger.info("Private storage directories initialized.")
    with WorkspaceLock(settings.CHROMA_PERSIST_DIRECTORY):
        await document_service.recover()
        from app.core.identity import prepare_ownership
        prepare_ownership(document_service.repository)
        if settings.ACCESS_MODE == 'accounts' and settings.SIMULATED_BILLING:
            from app.services.billing_service import billing_service
            billing_service().deliver_pending()
        yield
    logger.info("Shutting down %s cleanly.", settings.PROJECT_NAME)


def create_application() -> FastAPI:
    """FastAPI application factory."""
    application = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        description="Document retrieval service with explicit live and demo modes.",
        # These pages load scripts from another site, which must not run where a session cookie is valid.
        docs_url="/docs" if settings.ACCESS_MODE == "token" else None,
        redoc_url="/redoc" if settings.ACCESS_MODE == "token" else None,
        openapi_url=f"{settings.API_V1_STR}/openapi.json",
        lifespan=lifespan,
    )

    # Attach Enterprise Security Headers Middleware
    application.add_middleware(RequestGuardMiddleware)
    application.add_middleware(SecurityHeadersMiddleware)

    application.add_middleware(RequestTelemetryMiddleware)

    # Configure CORS Middleware
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.BACKEND_CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    # Custom Exception Handlers
    @application.exception_handler(AppException)
    async def app_exception_handler(request: Request, exc: AppException):
        logger.error("Application failure (%s, %s) | Path: %s", type(exc).__name__, exc.context.get("reason", "unspecified"),
                     getattr(request.scope.get("route"), "path", "unmatched"))
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.error_code,
                    "message": exc.detail,
                    "context": exc.context,
                }
            },
        )

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        logger.warning("Request validation failed on %s", getattr(request.scope.get("route"), "path", "unmatched"))
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Invalid request payload schema.",
                    "details": [{"loc": list(e["loc"]), "type": e["type"], "msg": e["msg"]} for e in exc.errors()],
                }
            },
        )

    # Include API Routers
    application.include_router(api_router, prefix=settings.API_V1_STR)

    return application


app = create_application()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.BACKEND_HOST,
        port=settings.BACKEND_PORT,
        reload=settings.DEBUG,
        proxy_headers=False,
        access_log=False,
    )
