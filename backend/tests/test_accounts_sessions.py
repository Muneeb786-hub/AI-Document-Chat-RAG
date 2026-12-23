"""Sign-in, sessions, links and forged-request checks against a real migrated database."""
import asyncio
import os
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core import account_schema, passwords
from app.core.config import Settings, settings
from app.main import app
from app.services import account_service as service_module
from app.services.account_service import AccountService, account_service
from operations import accounts

ORIGIN = 'http://localhost:3000'
HEADERS = {'Origin': ORIGIN, 'X-Requested-With': 'document-chat'}
PASSWORD, OTHER = 'synthetic orchard lantern 42', 'different synthetic harbour 77'
EMAIL = 'person@example.test'
API = '/api/v1'


@pytest.fixture
def world(tmp_path, monkeypatch):
    # Cheap hashing keeps the suite quick; one test below checks the real cost.
    monkeypatch.setattr(passwords, 'COST', 2 ** 4)
    monkeypatch.setattr(passwords, '_UNKNOWN', passwords._UNKNOWN.replace('$32768$', '$16$'))
    monkeypatch.setattr(settings, 'ACCESS_MODE', 'accounts')
    monkeypatch.setattr(settings, 'CHROMA_PERSIST_DIRECTORY', str(tmp_path / 'vectors'))
    monkeypatch.setattr(settings, 'BACKEND_CORS_ORIGINS', [ORIGIN])
    accounts.create_first_admin(tmp_path / 'vectors', EMAIL, tmp_path / 'first.tsv', ORIGIN)
    world = World(tmp_path)
    world.activation = world.token('first.tsv')
    return world


class World:
    def __init__(self, root):
        self.root, self.vectors = root, root / 'vectors'
        self.count = 0

    def token(self, name):
        return (self.root / name).read_text().strip().split('#token=')[1]

    def link(self, email=EMAIL):
        self.count += 1
        name = f'link-{self.count}.tsv'
        return accounts.access_link(self.vectors, email, self.root / name, ORIGIN), self.token(name)

    def sql(self, query, *parameters):
        db = sqlite3.connect(self.vectors / 'documents.sqlite3')
        try:
            with db:
                return db.execute(query, parameters).fetchall()
        finally:
            db.close()

    def client(self):
        return TestClient(app, base_url='https://testserver', headers=HEADERS, raise_server_exceptions=False)

    def activate(self):
        assert self.client().post(f'{API}/auth/activate', json={'token': self.activation, 'password': PASSWORD}).status_code == 204

    def signed_in(self, password=PASSWORD):
        client = self.client()
        response = sign_in(client, password=password)
        assert response.status_code == 204, response.text
        return client


def sign_in(client, email=EMAIL, password=PASSWORD):
    return client.post(f'{API}/auth/sign-in', json={'email': email, 'password': password})


def status(client):
    return client.get(f'{API}/auth/me').status_code


def test_activate_sign_in_and_sign_out(world):
    assert sign_in(world.client()).status_code == 401  # Not activated yet.
    world.activate()
    client = world.client()
    response = sign_in(client, email=' Person@Example.TEST ')
    cookie = response.headers['set-cookie']
    assert cookie.startswith('__Host-session=')
    for attribute in ('HttpOnly', 'Secure', 'SameSite=lax', 'Path=/', 'Max-Age=604800'):
        assert attribute in cookie
    assert 'Domain' not in cookie
    me = client.get(f'{API}/auth/me')
    assert me.json()['email'] == EMAIL and me.headers['cache-control'] == 'no-store'
    stolen = client.cookies['__Host-session']
    assert stolen not in str(world.sql('SELECT * FROM sessions'))
    assert client.post(f'{API}/auth/sign-out').status_code == 204
    assert status(client) == 401
    replay = world.client()
    replay.cookies.set('__Host-session', stolen)
    assert status(replay) == 401
    assert [row[0] for row in world.sql('SELECT action FROM audit_events ORDER BY id')][-3:] == ['account_activated', 'signed_in', 'signed_out']


def test_local_http_uses_a_separate_cookie(world, monkeypatch):
    monkeypatch.setattr(settings, 'SECURE_COOKIES', False)
    world.activate()
    cookie = sign_in(world.client()).headers['set-cookie']
    assert cookie.startswith('local_session=') and 'Secure' not in cookie and 'HttpOnly' in cookie


def test_unknown_unactivated_and_wrong_password_look_the_same(world, monkeypatch):
    world.activate()
    checked = []
    real = passwords.verify_password
    monkeypatch.setattr(passwords, 'verify_password', lambda password, stored: checked.append(stored) or real(password, stored))
    replies = [sign_in(world.client(), email=EMAIL, password='wrong'), sign_in(world.client(), email='nobody@example.test')]
    world.sql("UPDATE users SET status='disabled'")
    replies.append(sign_in(world.client()))
    assert {(r.status_code, r.text) for r in replies} == {(401, replies[0].text)}
    assert len(checked) == 3  # Every case does the same hashing work.


def test_real_password_cost():
    stored = passwords.hash_password(PASSWORD)
    assert stored.startswith('scrypt$32768$8$3$') and PASSWORD not in stored
    assert passwords.verify_password(PASSWORD, stored) and not passwords.verify_password(OTHER, stored)
    assert passwords._UNKNOWN.startswith('scrypt$32768$8$3$') and not passwords.verify_password(PASSWORD, None)
    assert passwords.hash_password(PASSWORD) != stored
    assert passwords.verify_password('\ufb01ne synthetic text', passwords.hash_password('fine synthetic text'))


@pytest.mark.parametrize('column, age', [('last_used_at', 8 * 3600), ('created_at', None)])
def test_sessions_expire_when_idle_and_after_seven_days(world, column, age):
    world.activate()
    client, now = world.signed_in(), int(time.time())
    if age:
        world.sql('UPDATE sessions SET last_used_at=?', now - age + 30)
        assert status(client) == 200  # Use extends the idle limit.
        assert world.sql('SELECT last_used_at FROM sessions')[0][0] >= now
        world.sql('UPDATE sessions SET last_used_at=?', now - age)
    else:
        assert world.sql('SELECT expires_at-created_at FROM sessions') == [(7 * 86400,)]
        world.sql('UPDATE sessions SET expires_at=?', now)
    assert status(client) == 401


def test_changing_the_password_ends_every_other_session(world):
    world.activate()
    here, elsewhere = world.signed_in(), world.signed_in()
    old = here.cookies['__Host-session']
    body = {'current_password': 'wrong', 'new_password': OTHER}
    assert here.post(f'{API}/auth/change-password', json=body).status_code == 400
    assert here.post(f'{API}/auth/change-password', json=body | {'current_password': PASSWORD}).status_code == 204
    assert (status(here), status(elsewhere)) == (200, 401)
    assert here.cookies['__Host-session'] != old
    assert sign_in(world.client()).status_code == 401
    world.signed_in(OTHER)


def test_reset_link_ends_sessions_and_works_once(world):
    world.activate()
    client = world.signed_in()
    purpose, token = world.link()
    assert purpose == 'password_reset'
    body = {'token': token, 'password': OTHER}
    assert world.client().post(f'{API}/auth/activate', json=body).status_code == 400  # Wrong purpose.
    assert world.client().post(f'{API}/auth/reset-password', json=body | {'token': token[:-2] + 'xx'}).status_code == 400
    assert world.client().post(f'{API}/auth/reset-password', json=body).status_code == 204
    assert status(client) == 401
    assert world.client().post(f'{API}/auth/reset-password', json=body).status_code == 400
    world.signed_in(OTHER)


def test_a_new_link_replaces_the_old_one_and_links_expire(world):
    purpose, token = world.link()
    assert purpose == 'activation'
    send = lambda value: world.client().post(f'{API}/auth/activate', json={'token': value, 'password': PASSWORD}).status_code
    assert send(world.activation) == 400
    world.sql('UPDATE one_time_links SET expires_at=?', int(time.time()))
    assert send(token) == 400
    assert send(world.link()[1]) == 204


def test_simultaneous_use_of_one_link_succeeds_once(world):
    hashed = passwords.hash_password(PASSWORD)

    def use(_):
        try:
            account_service()._finish_link(world.activation, hashed, 'activation')
            return 'used'
        except HTTPException as error:
            return error.status_code
    with ThreadPoolExecutor(8) as pool:
        assert sorted(map(str, pool.map(use, range(8)))) == ['400'] * 7 + ['used']


@pytest.mark.parametrize('password', ['short', 'aaaaaaaaaaaaaaaaaaaa', 'x-person@example.test-x', 'personpersonperson', 'x' * 129])
def test_weak_new_passwords_are_refused_and_keep_the_link(world, password):
    client = world.client()
    assert client.post(f'{API}/auth/activate', json={'token': world.activation, 'password': password}).status_code == 422
    world.activate()


def test_repeated_failures_lock_the_account_for_known_and_unknown_emails(world):
    world.activate()
    for email in (EMAIL, 'nobody@example.test'):
        codes = [sign_in(world.client(), email=email, password='wrong').status_code for _ in range(11)]
        assert codes == [401] * 10 + [429]
    blocked = sign_in(world.client())
    assert blocked.status_code == 429 and 0 < int(blocked.headers['retry-after']) <= 901
    # An operator-issued reset lets the person back in.
    assert world.client().post(f'{API}/auth/reset-password', json={'token': world.link()[1], 'password': OTHER}).status_code == 204
    world.signed_in(OTHER)


def test_one_address_cannot_guess_across_many_accounts(world):
    throttle = account_service().throttle
    for number in range(50):
        throttle.attempt(f'{number}@example.test', '192.0.2.1')
    with pytest.raises(HTTPException) as blocked:
        throttle.attempt('another@example.test', '192.0.2.1')
    assert blocked.value.status_code == 429
    throttle.attempt('another@example.test', '192.0.2.2')


def test_parallel_guesses_cannot_pass_the_limit(world):
    throttle = account_service().throttle

    def guess(number):
        try:
            throttle.attempt(EMAIL, f'192.0.2.{number}')
            return True
        except HTTPException:
            return False
    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(guess, range(30))) == 10


@pytest.mark.parametrize('change', [
    {'Origin': 'https://attacker.example'}, {'Origin': 'null'}, {'Origin': ''}, {'X-Requested-With': ''}, {'X-Requested-With': 'XMLHttpRequest'}])
def test_requests_from_other_sites_are_refused(world, change):
    world.activate()
    client = world.signed_in()
    for path, body in (('sign-out', None), ('sign-in', {'email': EMAIL, 'password': PASSWORD})):
        response = client.post(f'{API}/auth/{path}', json=body, headers=change)
        assert response.status_code == 403 and 'set-cookie' not in response.headers
    assert status(client) == 200


def test_disabling_takes_effect_on_the_next_request(world):
    world.activate()
    client = world.signed_in()
    assert accounts.set_enabled(world.vectors, EMAIL, False) == 'disabled'
    assert status(client) == 401 and sign_in(world.client()).status_code == 401
    with pytest.raises(ValueError, match='disabled'):
        world.link()
    assert accounts.set_enabled(world.vectors, EMAIL, True) == 'active'
    assert status(client) == 401  # The old session stays ended.
    world.signed_in()


def test_account_disabled_while_the_password_is_checked(world, monkeypatch):
    world.activate()
    real = passwords.verify_password

    def disable_then_verify(password, stored):
        accounts.set_enabled(world.vectors, EMAIL, False)
        return real(password, stored)
    monkeypatch.setattr(passwords, 'verify_password', disable_then_verify)
    assert sign_in(world.client()).status_code == 401
    assert world.sql('SELECT COUNT(*) FROM sessions') == [(0,)]


def test_oldest_sessions_are_dropped_at_the_limit(world):
    world.activate()
    service = account_service()
    user, stored = world.sql('SELECT id,password_hash FROM users')[0]
    first = service._start_session(user, stored)
    world.sql('UPDATE sessions SET last_used_at=last_used_at-100')
    tokens = [service._start_session(user, stored) for _ in range(service_module.MAX_SESSIONS_PER_USER)]
    assert service.session(first) is None and all(service.session(token) for token in tokens)


def test_tokens_and_anonymous_requests_reach_no_documents_in_accounts_mode(world):
    bearer = {'Authorization': f"Bearer {settings.WORKSPACE_ACCESS_TOKEN.get_secret_value()}"}
    for method, path in (('GET', '/documents'), ('GET', '/session'), ('GET', '/auth/me'), ('POST', '/chat/query'), ('DELETE', '/documents/x')):
        assert world.client().request(method, API + path, headers=bearer).status_code == 401
    world.activate()
    # Being signed in is not enough: a request must also name a workspace the person belongs to.
    assert world.signed_in().get(f'{API}/documents').status_code == 400


def test_account_routes_do_not_exist_in_token_mode(world, monkeypatch):
    monkeypatch.setattr(settings, 'ACCESS_MODE', 'token')
    bearer = {'Authorization': f"Bearer {settings.WORKSPACE_ACCESS_TOKEN.get_secret_value()}"}
    for path in ('sign-in', 'activate', 'reset-password', 'sign-out', 'change-password'):
        assert world.client().post(f'{API}/auth/{path}', json={}, headers=bearer).status_code in (404, 422)
    assert world.client().get(f'{API}/auth/me', headers=bearer).status_code == 404


def test_errors_never_repeat_passwords_or_tokens(world, caplog):
    client = world.client()
    secret = 'secret-value-that-must-not-appear'
    replies = [sign_in(client, password=secret), client.post(f'{API}/auth/activate', json={'token': secret, 'password': secret}),
               client.post(f'{API}/auth/activate', json={'token': secret * 9, 'password': secret, 'extra': secret})]
    assert [reply.status_code for reply in replies] == [401, 400, 422]
    assert all(secret not in reply.text for reply in replies) and secret not in caplog.text


def test_busy_password_checks_are_refused_not_queued_forever(monkeypatch):
    async def exercise():
        import threading
        release = threading.Event()
        waiting = [asyncio.ensure_future(passwords.run(release.wait)) for _ in range(passwords.MAX_WAITING)]
        await asyncio.sleep(0.05)
        with pytest.raises(HTTPException) as busy:
            await passwords.run(release.wait)
        release.set()
        await asyncio.gather(*waiting)
        assert await passwords.run(lambda: 'available again') == 'available again'
        return busy.value.status_code
    assert asyncio.run(exercise()) == 503


def test_accounts_mode_cannot_start_yet_and_needs_https(monkeypatch):
    options = {'_env_file': None, 'APP_MODE': 'demo', 'ACCESS_MODE': 'accounts'}
    with pytest.raises(RuntimeError, match='not available'):
        Settings(**options).validate_runtime()
    monkeypatch.setattr(account_schema, 'ACCOUNTS_AVAILABLE', True)
    Settings(**options, BACKEND_CORS_ORIGINS=['https://documents.example.test', ORIGIN]).validate_runtime()
    Settings(**options, BACKEND_CORS_ORIGINS=[ORIGIN], SECURE_COOKIES=False).validate_runtime()
    with pytest.raises(RuntimeError, match='https'):
        Settings(**options, BACKEND_CORS_ORIGINS=['http://documents.example.test']).validate_runtime()
    with pytest.raises(RuntimeError, match='local development'):
        Settings(**options, BACKEND_CORS_ORIGINS=['https://documents.example.test'], SECURE_COOKIES=False).validate_runtime()


def test_operator_commands(world, capsys):
    base = ['--vectors', str(world.vectors), '--email', EMAIL]
    output = world.root / 'reset.tsv'
    accounts.main(['access-link', *base, '--links-output', str(output), '--app-url', ORIGIN])
    printed = capsys.readouterr().out
    assert 'Activation link written' in printed and world.token('reset.tsv') not in printed
    if os.name == 'posix':
        assert output.stat().st_mode & 0o077 == 0
    accounts.main(['disable', *base])
    accounts.main(['enable', *base])
    assert capsys.readouterr().out.splitlines() == ['Account status is now disabled', 'Account status is now invited']
    with pytest.raises(SystemExit, match='No account'):
        accounts.main(['disable', '--vectors', str(world.vectors), '--email', 'nobody@example.test'])


def test_missing_or_older_database_fails_closed(tmp_path):
    with pytest.raises(HTTPException) as missing:
        AccountService(tmp_path / 'documents.sqlite3').session('token')
    assert missing.value.status_code == 503 and not (tmp_path / 'documents.sqlite3').exists()
