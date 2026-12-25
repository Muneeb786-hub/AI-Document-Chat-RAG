"""Adversarial workspace and role tests using real PDFs, SQLite, Chroma, sessions and request guards."""
import asyncio
import json
import sqlite3
import uuid
from concurrent.futures import ThreadPoolExecutor

import fitz
import pytest
import pytest_asyncio
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.core import passwords
from app.core.config import settings
from app.core.identity import Member, MissingScopeError, owner_scope, system_scope
from app.core.permissions import PUBLIC, ROLE_PERMISSIONS, ROUTES, SIGNED_IN, required_permission
from app.main import app
from app.models.schemas import DocumentItem
from app.services.document_repository import DocumentRepository
from app.services.document_service import DocumentService
from app.services.vector_store import ChromaVectorStore
from app.services.workspace_service import workspace_service
from operations import accounts

ORIGIN, API = 'http://localhost:3000', '/api/v1'
PASSWORD = 'synthetic orchard lantern 42'


def pdf(text):
    with fitz.open() as document:
        document.new_page().insert_text((50, 72), text)
        # A random file ID is written in one of two forms, so about one copy in a hundred would have another length.
        return document.tobytes(no_new_id=True)


class Person:
    def __init__(self, email):
        self.email = email
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url='https://test',
                                  headers={'Origin': ORIGIN, 'X-Requested-With': 'document-chat'})

    async def sign_in(self):
        reply = await self.client.post(f'{API}/auth/sign-in', json={'email': self.email, 'password': PASSWORD})
        assert reply.status_code == 204, reply.text
        self.id = (await self.client.get(f'{API}/auth/me')).json()['id']
        return self

    async def __call__(self, method, path, workspace=None, headers=None, **options):
        headers = (headers or {}) | ({'X-Workspace-ID': workspace} if workspace else {})
        return await self.client.request(method, API + path, headers=headers, **options)

    async def upload(self, workspace, text, name='same.pdf'):
        reply = await self('POST', '/documents/upload', workspace, files={'file': (name, pdf(text), 'application/pdf')})
        assert reply.status_code == 201, reply.text
        return reply.json()['document']['id']


class World:
    """Workspace A: ann (admin), ed (editor), rae (reader), both (reader). Workspace B: ben (admin), both (editor)."""

    async def build(self, root, monkeypatch):
        from app.api.v1.endpoints import documents
        from app.services import retrieval_service as retrieval
        self.root, self.vectors = root, root / 'vectors'
        accounts.create_first_admin(self.vectors, 'ann@example.test', root / 'ann.tsv', ORIGIN)
        self.repository = DocumentRepository(self.vectors / 'documents.sqlite3')
        self.store = ChromaVectorStore()
        self.service = DocumentService(self.repository, root / 'uploads', vectors=self.store)
        monkeypatch.setattr(documents, 'document_service', self.service)
        monkeypatch.setattr(retrieval, 'document_repository', self.repository)
        monkeypatch.setattr(retrieval, 'vector_store', self.store)
        self.ann = Person('ann@example.test')
        token = (root / 'ann.tsv').read_text().strip().split('#token=')[1]
        assert (await self.ann('POST', '/auth/activate', json={'token': token, 'password': PASSWORD})).status_code == 204
        await self.ann.sign_in()
        self.a = (await self.ann('GET', '/auth/me')).json()['workspaces'][0]['id']
        self.b = str(uuid.uuid4())
        self.sql("INSERT INTO workspaces VALUES (?,'Workspace B','active',1)", self.b)
        self.sql("INSERT INTO workspace_plans (workspace_id,base) VALUES (?,'free')", self.b)
        self.sql("INSERT INTO memberships VALUES (?,?,'admin',1)", self.b, self.ann.id)
        self.ed = await self.join(self.ann, self.a, 'ed@example.test', 'editor')
        self.rae = await self.join(self.ann, self.a, 'rae@example.test', 'reader')
        self.both = await self.join(self.ann, self.a, 'both@example.test', 'reader')
        self.ben = await self.join(self.ann, self.b, 'ben@example.test', 'admin')
        token = (await self.invite(self.ben, self.b, 'both@example.test', 'editor')).json()['token']
        assert (await self.both('POST', '/auth/join', json={'token': token})).status_code == 200
        self.sql('DELETE FROM memberships WHERE workspace_id=? AND user_id=?', self.b, self.ann.id)
        return self

    def sql(self, query, *parameters):
        db = sqlite3.connect(self.vectors / 'documents.sqlite3')
        try:
            with db:
                return db.execute(query, parameters).fetchall()
        finally:
            db.close()

    @staticmethod
    async def invite(admin, workspace, email, role):
        return await admin('POST', '/workspace/invitations', workspace, json={'email': email, 'role': role})

    async def join(self, admin, workspace, email, role):
        token = (await self.invite(admin, workspace, email, role)).json()['token']
        person = Person(email)
        reply = await person('POST', '/auth/accept-invitation', json={'token': token, 'password': PASSWORD, 'display_name': email.split('@')[0]})
        assert reply.status_code == 204, reply.text
        return await person.sign_in()

    def role(self, workspace, person):
        rows = self.sql('SELECT role FROM memberships WHERE workspace_id=? AND user_id=?', workspace, person.id)
        return rows[0][0] if rows else None


@pytest_asyncio.fixture
async def world(tmp_path, monkeypatch):
    monkeypatch.setattr(passwords, 'COST', 2 ** 4)
    monkeypatch.setattr(passwords, '_UNKNOWN', passwords._UNKNOWN.replace('$32768$', '$16$'))
    monkeypatch.setattr(settings, 'ACCESS_MODE', 'accounts')
    monkeypatch.setattr(settings, 'CHROMA_PERSIST_DIRECTORY', str(tmp_path / 'vectors'))
    monkeypatch.setattr(settings, 'BACKEND_CORS_ORIGINS', [ORIGIN])
    return await World().build(tmp_path, monkeypatch)


def test_every_api_route_declares_one_permission():
    schema = app.openapi()['paths']
    published = {(method.upper(), path.removeprefix(API)) for path, item in schema.items() for method in item}
    assert published | {('GET', '/openapi.json')} == set(ROUTES)
    for (method, path), permission in ROUTES.items():
        assert required_permission(method, path.replace('{', '').replace('}', '')) == permission
    assert required_permission('GET', '/documents/new-route') is None
    assert required_permission('POST', '/documents/x/y/retry') is None


@pytest.mark.asyncio
async def test_every_protected_route_refuses_strangers_other_workspaces_and_low_roles(world):
    anonymous = Person('nobody@example.test')
    for (method, template), permission in ROUTES.items():
        if permission == PUBLIC:
            continue
        path = template.replace('{doc_id}', 'x').replace('{user_id}', 'x').replace('{message_id}', str(uuid.uuid4())).replace('{invitation_id}', 'x')
        assert (await anonymous(method, path, world.a)).status_code == 401, path
        if permission == SIGNED_IN:
            continue
        assert (await world.ann(method, path)).status_code == 400, path
        for workspace in (world.b, str(uuid.uuid4()), "' OR 1=1 --"):
            reply = await world.ann(method, path, workspace)
            assert (reply.status_code, reply.json()) == (404, {'detail': 'Workspace not found.'}), path
        for person, role in ((world.rae, 'reader'), (world.ed, 'editor')):
            if permission not in ROLE_PERMISSIONS[role]:
                assert (await person(method, path, world.a)).status_code == 403, (path, role)


@pytest.mark.asyncio
async def test_workspaces_never_see_each_others_documents(world):
    own = {world.a: await world.ed.upload(world.a, 'Alpha private backups last 14 days.', 'alpha.pdf'),
           world.b: await world.both.upload(world.b, 'Beta private backups last 30 days.', 'beta.pdf')}
    secret = {world.a: ('alpha.pdf', 'Alpha private'), world.b: ('beta.pdf', 'Beta private')}
    for person, workspace, other in ((world.rae, world.a, world.b), (world.ben, world.b, world.a),
                                     (world.both, world.a, world.b), (world.both, world.b, world.a)):
        mine, foreign = own[workspace], own[other]
        listing = await person('GET', '/documents', workspace)
        assert [d['id'] for d in listing.json()['documents']] == [mine]
        assert (await person('GET', f'/documents/{mine}/chunks', workspace)).status_code == 200
        replies = [listing, await person('GET', f'/documents/{foreign}/chunks', workspace)]
        assert replies[-1].status_code == 404
        for selection in ([foreign], [mine, foreign], None):
            body = {'query': 'private backups', 'score_threshold': 0} | ({'document_ids': selection} if selection else {})
            for path in ('/documents/query', '/chat/query', '/chat/stream'):
                replies.append(await person('POST', path, workspace, json=body))
                assert replies[-1].status_code == 200, replies[-1].text
        compared = await person('POST', '/documents/compare', workspace, json={'document_ids': [mine, foreign], 'comparison_topic': 'backups'})
        assert compared.status_code == 404
        extracted = await person('POST', '/chat/extract', workspace, json={'query': 'private backups', 'document_ids': [foreign]})
        voted = await person('PUT', f'/feedback/{uuid.uuid4()}', workspace, json={'answer_sha256': 'a' * 64, 'rating': 'up', 'document_ids': [foreign]})
        assert voted.status_code == 404
        for reply in (*replies, extracted, voted):
            assert not any(text in reply.text for text in secret[other])
    for method, path in (('DELETE', f'/documents/{own[world.a]}'), ('POST', f'/documents/{own[world.a]}/retry?force=true')):
        assert (await world.both(method, path, world.b)).status_code == 404
    assert (await world.rae('GET', f'/documents/{own[world.a]}/chunks', world.a)).status_code == 200


@pytest.mark.asyncio
async def test_editors_delete_only_their_own_uploads_and_admins_delete_any(world):
    by_ann, by_ed = await world.ann.upload(world.a, 'From Ann.'), await world.ed.upload(world.a, 'From Ed.')
    listed = {d['id']: d['can_delete'] for d in (await world.ed('GET', '/documents', world.a)).json()['documents']}
    assert listed == {by_ann: False, by_ed: True}
    assert (await world.ed('DELETE', f'/documents/{by_ann}', world.a)).status_code == 403
    assert (await world.ed('POST', f'/documents/{by_ann}/retry?force=true', world.a)).status_code == 200
    assert (await world.ed('DELETE', f'/documents/{by_ann}', world.a)).status_code == 403  # Rebuilding does not transfer it.
    assert (await world.ed('DELETE', f'/documents/{by_ed}', world.a)).status_code == 200
    assert (await world.ann('DELETE', f'/documents/{by_ann}', world.a)).status_code == 200
    assert world.sql("SELECT COUNT(*) FROM documents WHERE status!='deleted'") == [(0,)]


@pytest.mark.asyncio
async def test_readers_are_refused_before_an_upload_is_read(world):
    read = []

    async def body():
        read.append(1)
        yield b'x' * 1000
    reply = await world.rae('POST', '/documents/upload', world.a, content=body())
    assert reply.status_code == 403 and not read


@pytest.mark.asyncio
@pytest.mark.parametrize('ending, status', [('removed', 404), ('demoted', 403), ('disabled', 401)])
async def test_a_slow_upload_is_refused_when_access_ends_before_it_finishes(world, ending, status):
    head, tail = (b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.pdf"\r\nContent-Type: application/pdf\r\n\r\n%PDF-1.4',
                  b'\r\n--x--\r\n')

    async def body():
        yield head
        if ending == 'removed':
            world.sql('DELETE FROM memberships WHERE user_id=?', world.ed.id)
        elif ending == 'demoted':
            world.sql("UPDATE memberships SET role='reader' WHERE user_id=?", world.ed.id)
        else:
            accounts.set_enabled(world.vectors, world.ed.email, False)
        yield tail
    reply = await world.ed('POST', '/documents/upload', world.a, content=body(), headers={'Content-Type': 'multipart/form-data; boundary=x'})
    assert reply.status_code == status, reply.text
    assert world.sql('SELECT COUNT(*) FROM documents') == [(0,)]


@pytest.mark.asyncio
async def test_feedback_is_private_to_each_person(world):
    doc, message = await world.ed.upload(world.a, 'Shared text.'), str(uuid.uuid4())
    body = {'answer_sha256': 'a' * 64, 'document_ids': [doc]}
    for person, rating in ((world.rae, 'up'), (world.both, 'down')):
        assert (await person('PUT', f'/feedback/{message}', world.a, json=body | {'rating': rating})).status_code == 200
    assert (await world.rae('GET', f'/feedback/{message}', world.a)).json()['rating'] == 'up'
    assert (await world.ann('GET', f'/feedback/{message}', world.a)).status_code == 404
    assert (await world.both('GET', f'/feedback/{message}', world.b)).status_code == 404
    assert (await world.both('DELETE', f'/feedback/{message}', world.a)).status_code == 204
    assert (await world.rae('GET', f'/feedback/{message}', world.a)).status_code == 200
    assert (await world.ann('DELETE', f'/documents/{doc}', world.a)).status_code == 200
    assert world.sql('SELECT COUNT(*) FROM feedback') == [(0,)] == world.sql('SELECT COUNT(*) FROM feedback_sources')


@pytest.mark.asyncio
@pytest.mark.parametrize('path', ['/chat/query', '/chat/stream', '/documents/query'])
@pytest.mark.parametrize('ending', ['removed', 'signed_out', 'disabled'])
async def test_access_ending_while_an_answer_is_generated_withholds_it(world, monkeypatch, path, ending):
    from app.services.embedding_service import embedding_service
    await world.ed.upload(world.a, 'Alpha private backups last 14 days.')
    real = embedding_service.embed_query

    async def end_access(query):
        if ending == 'removed':
            world.sql('DELETE FROM memberships WHERE user_id=?', world.rae.id)
        elif ending == 'signed_out':
            world.sql('DELETE FROM sessions WHERE user_id=?', world.rae.id)
        else:
            accounts.set_enabled(world.vectors, world.rae.email, False)
        return await real(query)
    monkeypatch.setattr(embedding_service, 'embed_query', end_access)
    reply = await world.rae('POST', path, world.a, json={'query': 'private backups', 'score_threshold': 0})
    assert '14 days' not in reply.text and 'no longer have access' in reply.text
    assert '[DONE]' not in reply.text


@pytest.mark.asyncio
async def test_removal_and_role_changes_apply_to_the_next_request(world):
    assert (await world.ann('PATCH', f'/workspace/members/{world.ed.id}', world.a, json={'role': 'reader'})).status_code == 204
    assert (await world.ed('POST', '/documents/sample', world.a)).status_code == 403
    assert (await world.ann('DELETE', f'/workspace/members/{world.ed.id}', world.a)).status_code == 204
    assert (await world.ed('GET', '/documents', world.a)).status_code == 404
    assert (await world.ed('GET', '/auth/me')).json()['workspaces'] == []
    for role in ('owner', 'ADMIN', '', None):
        assert (await world.ann('PATCH', f'/workspace/members/{world.rae.id}', world.a, json={'role': role})).status_code == 422
    # Members of another workspace cannot be reached, even with their real ID.
    assert (await world.ann('PATCH', f'/workspace/members/{world.ben.id}', world.a, json={'role': 'reader'})).status_code == 404
    assert (await world.ann('DELETE', f'/workspace/members/{world.ben.id}', world.a)).status_code == 404
    assert world.role(world.b, world.ben) == 'admin'


@pytest.mark.asyncio
async def test_the_last_active_admin_stays(world):
    for reply in (await world.ann('POST', '/workspace/leave', world.a),
                  await world.ann('DELETE', f'/workspace/members/{world.ann.id}', world.a),
                  await world.ann('PATCH', f'/workspace/members/{world.ann.id}', world.a, json={'role': 'editor'})):
        assert reply.status_code == 409
    await world.ann('PATCH', f'/workspace/members/{world.ed.id}', world.a, json={'role': 'admin'})
    accounts.set_enabled(world.vectors, world.ed.email, False)  # A disabled admin does not count.
    assert (await world.ann('POST', '/workspace/leave', world.a)).status_code == 409
    accounts.set_enabled(world.vectors, world.ed.email, True)
    assert (await world.ann('POST', '/workspace/leave', world.a)).status_code == 204
    assert (await world.rae('POST', '/workspace/leave', world.a)).status_code == 204
    assert world.role(world.a, world.ed) == 'admin' and world.role(world.a, world.rae) is None


@pytest.mark.asyncio
async def test_two_admins_demoting_each_other_leaves_one(world):
    for _ in range(10):
        world.sql("UPDATE memberships SET role='admin' WHERE workspace_id=? AND user_id IN (?,?)", world.a, world.ann.id, world.ed.id)
        pairs = [(world.ann, world.ed), (world.ed, world.ann)]

        def demote(pair):
            try:
                workspace_service().set_role(Member(world.a, pair[0].id, 'admin'), pair[1].id, 'reader')
                return 204
            except HTTPException as error:
                return error.status_code
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(demote, pairs)) == [204, 403]
        assert sorted([world.role(world.a, world.ann), world.role(world.a, world.ed)]) == ['admin', 'reader']


@pytest.mark.asyncio
async def test_invitations_work_once_for_the_named_person(world):
    invited = await world.invite(world.ann, world.a, 'New@Example.test', 'editor')
    token = invited.json()['token']
    assert invited.status_code == 201 and token not in str(world.sql('SELECT * FROM one_time_links'))
    assert token not in (await world.ann('GET', '/workspace/invitations', world.a)).text
    guest = Person('new@example.test')
    described = (await guest('POST', '/auth/invitation', json={'token': token})).json()
    assert (described['email'], described['role'], described['has_account']) == ('new@example.test', 'editor', False)
    body = {'token': token, 'password': PASSWORD, 'display_name': 'New Person'}
    assert (await world.rae('POST', '/auth/join', json={'token': token})).status_code == 403
    for path in ('activate', 'reset-password'):
        assert (await guest('POST', f'/auth/{path}', json={'token': token, 'password': PASSWORD})).status_code == 400
    assert (await guest('POST', '/auth/accept-invitation', json=body | {'token': token[::-1]})).status_code == 400
    assert (await guest('POST', '/auth/accept-invitation', json=body)).status_code == 204
    assert (await guest('POST', '/auth/accept-invitation', json=body)).status_code == 400
    await guest.sign_in()
    assert (await guest('GET', '/session', world.a)).json()['role'] == 'editor'


@pytest.mark.asyncio
async def test_an_invitation_cannot_take_over_an_existing_account(world):
    token = (await world.invite(world.ben, world.b, 'rae@example.test', 'reader')).json()['token']
    stored = world.sql('SELECT password_hash FROM users WHERE id=?', world.rae.id)
    body = {'token': token, 'password': 'attacker chosen words 99', 'display_name': 'Attacker'}
    assert (await world.ben('POST', '/auth/accept-invitation', json=body)).status_code == 409
    assert world.sql('SELECT password_hash FROM users WHERE id=?', world.rae.id) == stored
    assert (await world.rae('POST', '/auth/join', json={'token': token})).status_code == 200
    # The same protection holds for a migrated person who has not chosen a password yet.
    world.sql("UPDATE users SET status='invited',password_hash=NULL WHERE id=?", world.ed.id)
    token = (await world.invite(world.ben, world.b, 'ed@example.test', 'reader')).json()['token']
    assert (await world.ben('POST', '/auth/accept-invitation', json=body | {'token': token})).status_code == 409


@pytest.mark.asyncio
async def test_invitations_stop_working_when_cancelled_expired_or_the_admin_loses_the_role(world):
    guest = Person('new@example.test')

    async def usable(token):
        return (await guest('POST', '/auth/invitation', json={'token': token})).status_code == 200
    first = (await world.invite(world.ann, world.a, guest.email, 'reader')).json()
    second = (await world.invite(world.ann, world.a, guest.email, 'reader')).json()
    assert not await usable(first['token']) and await usable(second['token'])
    assert (await world.ben('DELETE', f"/workspace/invitations/{second['id']}", world.b)).status_code == 404
    assert (await world.ann('DELETE', f"/workspace/invitations/{second['id']}", world.a)).status_code == 204
    assert not await usable(second['token'])
    expired = (await world.invite(world.ann, world.a, guest.email, 'reader')).json()
    world.sql('UPDATE one_time_links SET expires_at=1 WHERE token_hash=?', expired['id'])
    assert not await usable(expired['token'])
    await world.ann('PATCH', f'/workspace/members/{world.ed.id}', world.a, json={'role': 'admin'})
    by_ed = (await world.invite(world.ed, world.a, guest.email, 'admin')).json()
    assert await usable(by_ed['token'])
    await world.ann('PATCH', f'/workspace/members/{world.ed.id}', world.a, json={'role': 'reader'})
    await world.ann('PATCH', f'/workspace/members/{world.ed.id}', world.a, json={'role': 'admin'})
    assert not await usable(by_ed['token'])
    assert (await world.invite(world.ann, world.a, 'rae@example.test', 'reader')).status_code == 409


@pytest.mark.asyncio
async def test_simultaneous_acceptance_creates_one_account(world):
    token = (await world.invite(world.ann, world.a, 'new@example.test', 'reader')).json()['token']
    body = {'token': token, 'password': PASSWORD, 'display_name': 'New'}
    replies = await asyncio.gather(*(Person('x@example.test')('POST', '/auth/accept-invitation', json=body) for _ in range(6)))
    assert sorted(r.status_code for r in replies)[0] == 204 and sum(r.status_code == 204 for r in replies) == 1
    assert world.sql("SELECT COUNT(*) FROM users WHERE email='new@example.test'") == [(1,)]


@pytest.mark.asyncio
async def test_member_list_and_rename(world):
    members = (await world.ann('GET', '/workspace/members', world.a)).json()['members']
    assert {(m['email'], m['role']) for m in members} == {('ann@example.test', 'admin'), ('ed@example.test', 'editor'),
                                                          ('rae@example.test', 'reader'), ('both@example.test', 'reader')}
    assert 'password' not in json.dumps(members)
    assert (await world.ann('PATCH', '/workspace', world.a, json={'name': '  Research   team '})).json()['name'] == 'Research team'
    assert (await world.ann('PATCH', '/workspace', world.a, json={'name': '  '})).status_code == 422
    assert {w['name'] for w in (await world.both('GET', '/auth/me')).json()['workspaces']} == {'Research team', 'Workspace B'}


@pytest.mark.asyncio
async def test_quotas_count_per_person_and_per_workspace(world, monkeypatch):
    from app.core.rate_limiter import chat_rate_limiter
    monkeypatch.setattr(chat_rate_limiter, 'requests_per_window', 2)
    ask = lambda person, workspace: person('POST', '/documents/query', workspace, json={'query': 'anything'})
    assert [(await ask(world.rae, world.a)).status_code for _ in range(3)] == [200, 200, 429]
    assert [(await ask(person, world.a)).status_code for person in (world.ann, world.ann, world.ed, world.ed, world.both, world.both)] == [200] * 6
    late = await world.join(world.ann, world.a, 'late@example.test', 'reader')
    assert (await ask(late, world.a)).status_code == 429  # The workspace limit of 8 is used up.
    assert (await ask(world.ben, world.b)).status_code == 200


@pytest.mark.asyncio
async def test_recovery_keeps_each_workspace_and_quarantines_orphans(world):
    in_a, in_b = await world.ed.upload(world.a, 'Alpha text.'), await world.ben.upload(world.b, 'Beta text.')
    orphan = await world.ben.upload(world.b, 'Orphan text.')
    world.sql('DELETE FROM documents WHERE id=?', orphan)
    world.sql("UPDATE documents SET status='processing' WHERE id=?", in_a)
    world.sql("UPDATE documents SET status='deleting' WHERE id=?", in_b)
    before = world.sql('SELECT id,workspace_id,created_by FROM documents ORDER BY id')
    restarted = DocumentService(DocumentRepository(world.repository.database_path), world.service.upload_directory, vectors=world.store)
    await restarted.recover()
    assert world.sql('SELECT id,workspace_id,created_by FROM documents ORDER BY id') == before
    assert dict(world.sql('SELECT id,status FROM documents')) == {in_a: 'error', in_b: 'deleted'}
    assert world.store.count_document_chunks(orphan) > 0  # Kept, but nobody can reach it.
    for person, workspace in ((world.ann, world.a), (world.ben, world.b)):
        assert (await person('GET', f'/documents/{orphan}/chunks', workspace)).status_code == 404
        found = await person('POST', '/documents/query', workspace, json={'query': 'Orphan text', 'score_threshold': 0})
        assert 'Orphan' not in json.dumps(found.json()['chunks'])


@pytest.mark.asyncio
async def test_repository_rejects_identities_from_the_other_mode(world, tmp_path):
    document = DocumentItem(id='x', filename='x_a.pdf', original_filename='a.pdf', file_size_bytes=1, page_count=1)
    for scope in (owner_scope('legacy'), owner_scope(world.a), system_scope()):
        with scope, pytest.raises(MissingScopeError):
            world.repository.create(document, 'index')
    with owner_scope(world.a), pytest.raises(MissingScopeError):
        world.repository.list()
    tokens = DocumentRepository(tmp_path / 'tokens.sqlite3', accounts=False)
    with owner_scope(Member(world.a, world.ann.id, 'admin')):
        for call in (lambda: tokens.create(document, 'index'), tokens.list):
            with pytest.raises(MissingScopeError):
                call()


def test_accounts_mode_requires_prepared_and_consistent_storage(tmp_path):
    with pytest.raises(RuntimeError, match='create-admin'):
        DocumentRepository(tmp_path / 'documents.sqlite3', accounts=True)
    assert not (tmp_path / 'documents.sqlite3').exists()
    DocumentRepository(tmp_path / 'tokens.sqlite3', accounts=False)
    with pytest.raises(RuntimeError, match='migrate'):
        DocumentRepository(tmp_path / 'tokens.sqlite3', accounts=True)
    accounts.create_first_admin(tmp_path / 'vectors', 'a@example.test', tmp_path / 'a.tsv', ORIGIN)
    path = tmp_path / 'vectors' / 'documents.sqlite3'
    DocumentRepository(path, accounts=True)
    db = sqlite3.connect(path)
    db.execute("INSERT INTO documents VALUES ('x','ready','i','{}',0,'now','missing-workspace','missing-person')")
    db.commit()
    db.close()
    with pytest.raises(RuntimeError, match='no valid workspace'):
        DocumentRepository(path, accounts=True)
