import asyncio
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.core.identity import current_member
from app.core.sessions import accounts_only
from app.services.billing_service import billing_service
from app.services.usage_service import usage_service
from app.services.workspace_service import workspace_service

router = APIRouter(dependencies=[Depends(accounts_only)])
Role = Literal['reader', 'editor', 'admin']


class _Body(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Rename(_Body):
    name: str = Field(max_length=200)


class ChangeRole(_Body):
    role: Role


class Invite(_Body):
    email: str = Field(max_length=320)
    role: Role


class SimulatedAction(_Body):
    action: Literal['pro', 'team', 'cancel', 'payment_failed', 'payment_succeeded', 'period_ended']
    version: int = Field(ge=0)


async def _call(method, *arguments):
    return await asyncio.to_thread(getattr(workspace_service(), method), current_member(), *arguments)


@router.patch('')
async def rename(body: Rename):
    return await _call('rename', body.name)


@router.get('/usage')
async def usage():
    """Totals for the whole workspace: never a count per person, and never a cost."""
    return await asyncio.to_thread(usage_service().summary, current_member())


@router.get('/billing')
async def billing():
    return await asyncio.to_thread(billing_service().state, current_member())


@router.post('/billing')
async def simulate_billing(body: SimulatedAction):
    """Demonstration only: scripted subscription events. Nothing is charged."""
    return await asyncio.to_thread(billing_service().act, current_member(), body.action, body.version)


@router.get('/members')
async def members():
    return {'members': await _call('members')}


@router.patch('/members/{user_id}', status_code=204)
async def change_role(user_id: str, body: ChangeRole):
    await _call('set_role', user_id, body.role)


@router.delete('/members/{user_id}', status_code=204)
async def remove(user_id: str):
    await _call('remove', user_id)


@router.post('/leave', status_code=204)
async def leave():
    await _call('remove', current_member().user_id)


@router.get('/invitations')
async def invitations():
    return {'invitations': await _call('invitations')}


@router.post('/invitations', status_code=201)
async def invite(body: Invite):
    return await _call('invite', body.email, body.role)


@router.delete('/invitations/{invitation_id}', status_code=204)
async def cancel_invitation(invitation_id: str):
    await _call('cancel_invitation', invitation_id)
