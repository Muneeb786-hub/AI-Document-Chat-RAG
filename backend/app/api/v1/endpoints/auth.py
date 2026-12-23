import asyncio

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.core.sessions import accounts_only, clear_session_cookie, current_session, set_session_cookie
from app.services.account_service import account_service

router = APIRouter(dependencies=[Depends(accounts_only)])


class _Body(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)


class SignIn(_Body):
    email: str = Field(max_length=320)
    password: SecretStr = Field(min_length=1, max_length=1024)


class LinkPassword(_Body):
    token: SecretStr = Field(min_length=1, max_length=128)
    password: SecretStr = Field(min_length=1, max_length=1024)


class ChangePassword(_Body):
    current_password: SecretStr = Field(min_length=1, max_length=1024)
    new_password: SecretStr = Field(min_length=1, max_length=1024)


def _address(request):
    # Only the direct peer; proxy headers need explicit trust settings before deployment.
    return request.client.host if request.client else 'unknown'


@router.post('/sign-in', status_code=204)
async def sign_in(body: SignIn, request: Request, response: Response):
    token = await account_service().sign_in(body.email, body.password.get_secret_value(), _address(request))
    set_session_cookie(response, token)


@router.post('/activate', status_code=204)
async def activate(body: LinkPassword):
    await account_service().set_password_from_link(body.token.get_secret_value(), body.password.get_secret_value(), 'activation')


@router.post('/reset-password', status_code=204)
async def reset_password(body: LinkPassword):
    await account_service().set_password_from_link(body.token.get_secret_value(), body.password.get_secret_value(), 'password_reset')


@router.get('/me')
async def me(response: Response, session=Depends(current_session)):
    response.headers['Cache-Control'] = 'no-store'
    return {'id': session.user_id, 'email': session.email, 'display_name': session.display_name}


@router.post('/sign-out', status_code=204)
async def sign_out(response: Response, session=Depends(current_session)):
    await asyncio.to_thread(account_service().sign_out, session)
    clear_session_cookie(response)


@router.post('/change-password', status_code=204)
async def change_password(body: ChangePassword, request: Request, response: Response, session=Depends(current_session)):
    token = await account_service().change_password(session, body.current_password.get_secret_value(),
                                                    body.new_password.get_secret_value(), _address(request))
    set_session_cookie(response, token)
