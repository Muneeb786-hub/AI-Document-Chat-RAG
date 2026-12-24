from fastapi import APIRouter, Depends, HTTPException, status
import asyncio
from fastapi.responses import StreamingResponse

from app.models.schemas import (
    ChatQueryRequest,
    ChatQueryResponse,
    ChatStreamRequest,
    StructuredExtractionRequest,
    StructuredExtractionResponse,
)
from app.services.rag_service import rag_service
from app.services.security_service import security_service
from app.core.config import settings
from app.core.identity import current_member
from app.services.conversation_service import NEW, conversation_service
from app.services.usage_service import CountedQuestion, counted_question
from app.core.rate_limiter import rate_limit_chat_dependency

router = APIRouter()


@router.post(
    "/stream",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(rate_limit_chat_dependency)],
    summary="Stream Grounded RAG Chat Response",
    description="Delivers the validated answer and grounded citations via Server-Sent Events (SSE).",
)
async def stream_chat_response(payload: ChatStreamRequest, question: CountedQuestion = Depends(counted_question)) -> StreamingResponse:
    # 1. Adversarial prompt injection inspection
    is_suspicious, reason = security_service.inspect_prompt_injection(payload.query)
    if is_suspicious:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Security alert: {reason}",
        )

    # 2. Input sanitization and length bounds
    sanitized_query = security_service.sanitize_user_query(payload.query)

    save, earlier = None, []
    if payload.conversation_id is not None:
        if settings.ACCESS_MODE != "accounts":
            raise HTTPException(400, "Saved conversations need accounts mode.")
        service, member = conversation_service(), current_member()
        await asyncio.to_thread(service.check, member, payload.conversation_id)

        if (settings.FOLLOW_UP_QUESTIONS and settings.APP_MODE == "live" and not payload.exact_wording
                and payload.conversation_id != NEW):
            earlier = await asyncio.to_thread(service.earlier_questions, member, payload.conversation_id)

        async def save(response, searched_for):
            return await asyncio.to_thread(service.save, member, payload.conversation_id, sanitized_query, payload.document_ids,
                                           response, settings.APP_MODE, searched_for)

    return StreamingResponse(
        rag_service.stream_rag_chat(
            query=sanitized_query,
            document_ids=payload.document_ids,
            top_k=payload.top_k,
            score_threshold=payload.score_threshold,
            temperature=payload.temperature,
            save=save,
            earlier_questions=earlier,
            question=question,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post(
    "/query",
    response_model=ChatQueryResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(rate_limit_chat_dependency)],
    summary="Synchronous RAG Chat Query",
    description="Returns complete grounded answer, citation badges, and source chunks in a single JSON response.",
)
async def query_chat_sync(payload: ChatQueryRequest, question: CountedQuestion = Depends(counted_question)) -> ChatQueryResponse:
    # 1. Adversarial prompt injection inspection
    is_suspicious, reason = security_service.inspect_prompt_injection(payload.query)
    if is_suspicious:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Security alert: {reason}",
        )

    # 2. Input sanitization and length bounds
    sanitized_query = security_service.sanitize_user_query(payload.query)

    async with question:
        return await rag_service.query_rag_sync(
            query=sanitized_query,
            document_ids=payload.document_ids,
            top_k=payload.top_k,
            score_threshold=payload.score_threshold,
            temperature=payload.temperature,
        )


@router.post(
    "/extract",
    response_model=StructuredExtractionResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(rate_limit_chat_dependency)],
    summary="Extract Grounded Structured JSON",
    description="Returns schema-validated extraction with unverified context references; not field-level support proof.",
)
async def extract_structured_data(payload: StructuredExtractionRequest, question: CountedQuestion = Depends(counted_question)) -> StructuredExtractionResponse:
    # 1. Adversarial prompt injection inspection
    is_suspicious, reason = security_service.inspect_prompt_injection(payload.query)
    if is_suspicious:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Security alert: {reason}",
        )

    # 2. Input sanitization and length bounds
    sanitized_query = security_service.sanitize_user_query(payload.query)

    async with question:
        return await rag_service.extract_structured_json(
            query=sanitized_query,
            document_ids=payload.document_ids,
            top_k=payload.top_k,
            schema_type=payload.schema_type,
            score_threshold=payload.score_threshold,
        )
