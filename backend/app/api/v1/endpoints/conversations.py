"""The signed-in person's own saved conversations in the current workspace."""
import asyncio

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field

from app.core.identity import current_member
from app.core.sessions import accounts_only
from app.services.conversation_service import conversation_service


async def _private(response: Response):
    response.headers['Cache-Control'] = 'no-store'

router = APIRouter(dependencies=[Depends(accounts_only), Depends(_private)])


class Rename(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(max_length=200)


async def _call(method, *arguments):
    return await asyncio.to_thread(getattr(conversation_service(), method), current_member(), *arguments)


@router.get('')
async def conversations():
    return {'conversations': await _call('list')}


@router.get('/{conversation_id}')
async def conversation(conversation_id: str):
    return await _call('get', conversation_id)


@router.patch('/{conversation_id}')
async def rename(conversation_id: str, body: Rename):
    return await _call('rename', conversation_id, body.title)


@router.delete('/{conversation_id}', status_code=204)
async def delete(conversation_id: str):
    await _call('delete', conversation_id)
