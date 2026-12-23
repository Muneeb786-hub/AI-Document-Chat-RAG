from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,Response
from pydantic import BaseModel,ConfigDict,Field
from app.core.rate_limiter import rate_limit_chat_dependency
from app.models.schemas import MAX_SELECTED_DOCUMENTS
from app.services.feedback_service import FeedbackService

router=APIRouter(dependencies=[Depends(rate_limit_chat_dependency)])


class FeedbackRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    answer_sha256: str=Field(pattern=r'^[a-f0-9]{64}$')
    rating: Literal['up','down']
    document_ids: list[UUID]=Field(min_length=1,max_length=MAX_SELECTED_DOCUMENTS)


def service():
    from app.api.v1.endpoints.documents import document_service
    return FeedbackService(document_service.repository)


@router.put('/{message_id}')
async def save_feedback(message_id:UUID,payload:FeedbackRequest):
    return service().save(str(message_id),payload.answer_sha256,payload.rating,[str(value) for value in payload.document_ids])


@router.get('/{message_id}')
async def get_feedback(message_id:UUID):
    return service().get(str(message_id))


@router.delete('/{message_id}',status_code=204)
async def delete_feedback(message_id:UUID):
    service().delete(str(message_id))
    return Response(status_code=204)
