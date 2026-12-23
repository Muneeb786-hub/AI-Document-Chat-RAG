"""A forgotten owner must fail, never widen access to every corpus."""
import asyncio
import pytest
from httpx import ASGITransport, AsyncClient
from app.core.identity import (MissingScopeError, SYSTEM_SCOPE, owner_context, owner_scope, require_scope,
                               system_scope)
from app.models.schemas import DocumentItem
from app.services.document_repository import DocumentRepository
from app.services.feedback_service import FeedbackService


def item(name):
    return DocumentItem(id=name,filename=name+'_a.pdf',original_filename='a.pdf',file_size_bytes=1,page_count=1)


@pytest.fixture
def repository(tmp_path):
    repository = DocumentRepository(tmp_path/'metadata.sqlite3')
    for owner in ('alice','bob'):
        with owner_scope(owner):
            repository.create(item(owner+'-doc'),'index')
    return repository


@pytest.mark.parametrize('scope',[None,''])
def test_every_scoped_operation_rejects_a_missing_owner_without_changing_data(repository,scope):
    operations = {
        'create': lambda: repository.create(item('new'),'index'),
        'get': lambda: repository.get('alice-doc'),
        'list': lambda: repository.list(),
        'update': lambda: repository.update(item('alice-doc'),expected={'ready'},index_name='changed'),
        'ready_ids': lambda: repository.ready_ids('index'),
        'ready_ids_selected': lambda: repository.ready_ids('index',['alice-doc']),
        'owners': lambda: repository.owners(),
        'assign_legacy': lambda: repository.assign_legacy('bob'),
    }
    token = owner_context.set(scope)
    try:
        for name,operation in operations.items():
            with pytest.raises(MissingScopeError):
                operation()
                pytest.fail(name+' ran without a scope')
        with pytest.raises(Exception) as rejected:
            FeedbackService(repository).get('message')
        assert rejected.value.status_code == 403
    finally:
        owner_context.reset(token)
    with system_scope():
        assert {(r.document.id,r.index_name) for r in repository.list()} == {('alice-doc','index'),('bob-doc','index')}
        assert repository.owners() == {'alice','bob'}


def test_system_scope_is_explicit_restored_and_unavailable_to_owners(repository):
    with owner_scope('alice'):
        with pytest.raises(RuntimeError):
            repository.owners()
        with pytest.raises(RuntimeError):
            with system_scope():
                assert require_scope() is SYSTEM_SCOPE and len(repository.list()) == 2
                raise RuntimeError('interrupted recovery')
        assert require_scope() == 'alice'
        assert [r.document.id for r in repository.list()] == ['alice-doc']
    with system_scope(), pytest.raises(Exception) as rejected:
        FeedbackService(repository).owner()
    assert rejected.value.status_code == 403
    for invalid in (None,'',SYSTEM_SCOPE):
        with pytest.raises(MissingScopeError):
            owner_scope(invalid)


@pytest.mark.asyncio
async def test_worker_threads_inherit_only_the_scope_of_their_own_task(repository):
    async def visible(owner):
        with owner_scope(owner):
            await asyncio.sleep(0)
            return [r.document.id for r in await asyncio.to_thread(repository.list)]
    assert await asyncio.gather(visible('alice'),visible('bob')) == [['alice-doc'],['bob-doc']]


@pytest.mark.asyncio
async def test_public_routes_have_no_document_scope_and_protected_routes_restore_it(monkeypatch):
    from app.api.v1.endpoints import health
    from app.main import app
    from tests.conftest import AUTH_HEADERS
    health.settings.ensure_directories()  # Readiness needs them, whichever test runs first.
    seen = []
    monkeypatch.setattr(health.document_repository,'ping',lambda: seen.append(owner_context.get()))
    async with AsyncClient(transport=ASGITransport(app=app),base_url='http://test') as client:
        assert (await client.get('/api/v1/ready')).status_code == 200
        assert (await client.get('/api/v1/documents',headers=AUTH_HEADERS)).status_code == 200
    assert seen == [None]
    assert owner_context.get() == 'legacy'  # The test's own scope, unchanged by either request.
