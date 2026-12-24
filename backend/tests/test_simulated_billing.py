"""Simulated plans and billing events through the real API and SQLite. Nothing here contacts a provider."""
import itertools
import socket
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException

from app.core import plans, spending
from app.core.config import Settings, settings
from app.core.identity import Member, owner_scope
from app.main import app, lifespan
from app.models.schemas import DocumentItem
from app.services import usage_service as usage
from app.services.billing_service import billing_service
from app.services.document_repository import DocumentRepository
from operations import accounts
from operations.snapshot import backup
from tests.test_accounts_workspaces import World, pdf, world  # noqa: F401
from tests.test_conversations_storage import store  # noqa: F401
from tests.test_workspace_limits import ask, provider  # noqa: F401


@pytest.fixture
def billing(world, monkeypatch):
    monkeypatch.setattr(settings, 'SIMULATED_BILLING', True)
    return world


def admin(world):
    return Member(world.a, world.ann.id, 'admin')


async def act(person, workspace, action, version=None):
    if version is None:
        version = (await person('GET', '/workspace/billing', workspace)).json()['version']
    return await person('POST', '/workspace/billing', workspace, json={'action': action, 'version': version})


async def summary(person, workspace):
    body = (await person('GET', '/workspace/usage', workspace)).json()
    return body['simulated_plan'], body['questions']['limit'], body['documents']['limit'], body['storage_bytes']['limit'] // usage.MEGABYTE


def test_the_agreed_plans_and_safe_defaults():
    agreed = {plan.name: (plan.demo_price_usd, plan.questions, plan.documents, plan.storage_mb) for plan in (plans.FREE, *plans.SUBSCRIPTIONS.values())}
    assert agreed == {'Free': (0, 50, 10, 50), 'Pro': (15, 500, 100, 500), 'Team': (39, 2000, 400, 2000)}
    assert [Settings.model_fields[name].default for name in ('SIMULATED_BILLING', 'PAID_AI_ENABLED', 'MONTHLY_AI_BUDGET_USD')] == [False, False, 0]


@pytest.mark.asyncio
async def test_a_subscription_from_start_to_end(billing):
    ann, a = billing.ann, billing.a
    assert await summary(ann, a) == ('Free', 50, 10, 50)
    story = [  # action, event, plan, status, renews as, limits now in force
        ('pro', 'subscription_started', 'pro', 'active', 'pro', 'Pro'),
        ('team', 'subscription_upgraded', 'team', 'active', 'team', 'Team'),
        ('pro', 'downgrade_scheduled', 'team', 'active', 'pro', 'Team'),
        ('team', 'renewal_resumed', 'team', 'active', 'team', 'Team'),
        ('pro', 'downgrade_scheduled', 'team', 'active', 'pro', 'Team'),
        ('period_ended', 'subscription_renewed', 'pro', 'active', 'pro', 'Pro'),
        ('payment_failed', 'payment_failed', 'pro', 'past_due', 'pro', 'Pro'),
        ('payment_succeeded', 'payment_succeeded', 'pro', 'active', 'pro', 'Pro'),
        ('cancel', 'cancellation_scheduled', 'pro', 'active', None, 'Pro'),
        ('period_ended', 'subscription_ended', None, 'ended', None, 'Free'),
        ('team', 'subscription_started', 'team', 'active', 'team', 'Team'),
        ('payment_failed', 'payment_failed', 'team', 'past_due', 'team', 'Team'),
        ('period_ended', 'subscription_ended', None, 'ended', None, 'Free'),
    ]
    for version, (action, event, plan, status, renews_as, now) in enumerate(story):
        reply = await act(ann, a, action, version)
        assert reply.status_code == 200, reply.text
        body = reply.json()
        assert (body['events'][0]['type'], body['plan'], body['status'], body['renews_as'], body['current']) == (event, plan, status, renews_as, now)
        assert body['simulated'] is True and body['version'] == version + 1 and len(body['events']) <= 10
        assert (await summary(ann, a))[0] == now
    assert await summary(billing.ben, billing.b) == ('Free', 50, 10, 50)
    actions = [row[0] for row in billing.sql("SELECT action FROM audit_events WHERE action LIKE 'simulated%' AND actor_user_id=? ORDER BY id", ann.id)]
    assert actions == [f'simulated_{event}' for _, event, *_ in story]


@pytest.mark.asyncio
async def test_impossible_changes_are_refused_and_not_offered(billing):
    ann, a = billing.ann, billing.a
    async def refused(*actions):
        offered = (await ann('GET', '/workspace/billing', a)).json()['actions']
        assert not set(actions) & set(offered)
        for action in actions:
            assert (await act(ann, a, action)).status_code == 409, action
    await refused('cancel', 'payment_failed', 'payment_succeeded', 'period_ended')
    await act(ann, a, 'pro')
    await refused('pro', 'payment_succeeded')
    await act(ann, a, 'payment_failed')
    await refused('pro', 'team', 'payment_failed')
    await act(ann, a, 'cancel')
    await refused('cancel')
    for body in ({'action': 'free', 'version': 3}, {'action': 'pro'}, {'action': 'pro', 'version': 3, 'workspace_id': billing.b}):
        assert (await ann('POST', '/workspace/billing', a, json=body)).status_code == 422


@pytest.mark.asyncio
async def test_only_admins_of_the_same_workspace_control_billing(billing):
    for person in (billing.ed, billing.rae):
        assert (await person('GET', '/workspace/billing', billing.a)).status_code == 403
        assert (await act(person, billing.a, 'team', 0)).status_code == 403
        assert (await summary(person, billing.a))[0] == 'Free'
    assert (await billing.ben('GET', '/workspace/billing', billing.a)).status_code == 404
    assert (await act(billing.ben, billing.a, 'team', 0)).status_code == 404
    forged = await billing.ann.client.post('/api/v1/workspace/billing', json={'action': 'team', 'version': 0},
                                           headers={'X-Workspace-ID': billing.a, 'Origin': 'https://elsewhere.test'})
    assert forged.status_code == 403
    # Someone who lost the role after the request was checked is refused by the change itself.
    with pytest.raises(HTTPException) as caught:
        billing_service().emit(Member(billing.a, billing.rae.id, 'admin'), 'team', 0)
    assert caught.value.status_code == 403
    assert billing.sql('SELECT COUNT(*) FROM billing_events') == [(0,)]
    assert (await act(billing.ben, billing.b, 'team', 0)).status_code == 200
    assert (await summary(billing.ann, billing.a))[0] == 'Free' and (await summary(billing.ben, billing.b))[0] == 'Team'


@pytest.mark.asyncio
async def test_when_off_the_server_limits_apply_and_nothing_can_change(world):
    world.sql("UPDATE workspace_plans SET plan='team',status='active',renews_as='team'")
    assert await summary(world.ann, world.a) == (None, 500, 100, 500)
    assert (await world.ann('GET', '/workspace/billing', world.a)).status_code == 404
    assert (await act(world.ann, world.a, 'pro', 0)).status_code == 404


def test_repeated_and_out_of_order_events_end_in_the_newest_state(billing):
    service, actor = billing_service(), admin(billing)
    events = [service.emit(actor, action, version) for version, action in enumerate(('pro', 'team', 'payment_failed', 'payment_succeeded'))]
    row = "SELECT plan,status,renews_as,version FROM workspace_plans WHERE workspace_id=?"
    for order in itertools.permutations(events):
        billing.sql("UPDATE workspace_plans SET plan=NULL,status='none',renews_as=NULL,period=0,version=0")
        billing.sql('UPDATE billing_events SET outcome=NULL')
        for event in (*order, *order):
            service.deliver(event)
        assert billing.sql(row, billing.a) == [('team', 'active', 'team', 4)]
        assert billing.sql('SELECT outcome FROM billing_events WHERE sequence=4') == [('applied',)]


@pytest.mark.asyncio
async def test_a_change_interrupted_by_a_crash_finishes_after_a_restart(billing, monkeypatch):
    billing_service().emit(admin(billing), 'team', 0)  # The server stopped before applying it.
    assert (await summary(billing.ann, billing.a))[0] == 'Free'
    monkeypatch.setattr('app.main.document_service', billing.service)
    async with lifespan(app):
        assert (await summary(billing.ann, billing.a))[0] == 'Team'
    billing_service().emit(admin(billing), 'cancel', 1)
    assert (await act(billing.ann, billing.a, 'period_ended', 2)).json()['current'] == 'Free'  # Without a restart, too.


def test_simultaneous_changes_apply_once(billing):
    def change(action):
        try:
            billing_service().act(admin(billing), action, 0)
            return action
        except HTTPException as error:
            assert error.status_code == 409
    with ThreadPoolExecutor(8) as pool:
        won = [action for action in pool.map(change, ['pro', 'team'] * 8) if action]
    assert len(won) == 1
    assert billing.sql('SELECT plan,version FROM workspace_plans WHERE workspace_id=?', billing.a) == [(won[0], 1)]


def test_limits_hold_while_the_plan_changes(billing, monkeypatch):
    """Questions race an upgrade: never more than the higher limit, and usage carries over."""
    monkeypatch.setattr(plans, 'FREE', plans.Plan('Free', 0, 3, 10, 50))
    monkeypatch.setitem(plans.SUBSCRIPTIONS, 'pro', plans.Plan('Pro', 15, 6, 100, 500))
    def work(n):
        if n == 5:
            return billing_service().act(admin(billing), 'pro', 0) and False
        try:
            return bool(usage.usage_service().reserve(admin(billing), f'question-{n}'))
        except HTTPException as error:
            assert error.status_code == 429
            return False
    with ThreadPoolExecutor(8) as pool:
        allowed = sum(pool.map(work, range(30)))
        allowed += sum(pool.map(work, range(30, 40)))
    assert allowed == 6 and usage.usage_service().summary(admin(billing))['questions'] | {'resets_at': 0} == {'used': 6, 'limit': 6, 'resets_at': 0}


@pytest.mark.asyncio
async def test_plan_changes_keep_usage_and_downgrades_keep_data(billing, provider, monkeypatch):
    ann, a = billing.ann, billing.a
    monkeypatch.setattr(plans, 'FREE', plans.Plan('Free', 0, 1, 1, 50))
    await act(ann, a, 'pro')
    docs = [await billing.ed.upload(a, f'Private backups last {days} days.', f'{days}.pdf') for days in (14, 30)]
    provider.outcome = 'Private backups last 14 days. [S1]'
    first = await ask(ann, a, docs[0], conversation_id='new')
    assert '14 days' in first.text
    await act(ann, a, 'team')
    assert (await ann('GET', '/workspace/usage', a)).json()['questions']['used'] == 1
    await act(ann, a, 'cancel')
    await act(ann, a, 'period_ended')
    calls = provider.calls
    body = (await ann('GET', '/workspace/usage', a)).json()
    assert (body['questions']['used'], body['questions']['limit'], body['documents']) == (1, 1, {'used': 2, 'limit': 1})
    assert (await ask(ann, a, docs[0], path='/chat/query')).status_code == 429 and provider.calls == calls
    upload = {'files': {'file': ('c.pdf', pdf('Third'), 'application/pdf')}}
    assert (await billing.ed('POST', '/documents/upload', a, **upload)).status_code == 409
    # Everything already there can still be read and deleted, and conversations are untouched.
    assert (await ann('GET', '/documents', a)).json()['total'] == 2
    conversation, = (await ann('GET', '/conversations', a)).json()['conversations']
    assert '14 days' in (await ann('GET', f"/conversations/{conversation['id']}", a)).text
    assert (await ann('GET', f'/documents/{docs[1]}/chunks', a)).status_code == 200
    for doc in docs:
        assert (await ann('DELETE', f'/documents/{doc}', a)).status_code == 200
    assert await billing.ed.upload(a, 'Room again.')


@pytest.mark.asyncio
async def test_no_plan_can_enable_paid_calls_or_contact_anyone(billing, monkeypatch):
    monkeypatch.setattr(settings, 'PAID_AI_ENABLED', False)
    monkeypatch.setattr(settings, 'MONTHLY_AI_BUDGET_USD', 0)
    def no_network(*_):
        raise AssertionError('Simulated billing must not open a connection')
    monkeypatch.setattr(socket.socket, 'connect', no_network)
    for action in ('pro', 'team', 'payment_failed', 'payment_succeeded', 'period_ended'):
        assert (await act(billing.ann, billing.a, action)).status_code == 200
        with owner_scope(admin(billing)), pytest.raises(spending.PaidCallsUnavailable):
            spending.reserve('gpt-6-luna', ['question'], 1)
    assert (settings.PAID_AI_ENABLED, settings.MONTHLY_AI_BUDGET_USD) == (False, 0)


def test_the_upgrade_keeps_the_limits_a_workspace_already_had(store, monkeypatch):
    monkeypatch.setattr(settings, 'WORKSPACE_MAX_DOCUMENTS', 77)
    monkeypatch.setattr(settings, 'CHROMA_PERSIST_DIRECTORY', str(store.vectors))
    store.document('d1')
    store.sql("INSERT INTO question_uses VALUES (?,'question-1','x',?,'counted',1)", store.workspace, spending.month_of(usage.time.time()))
    store.make_old(5)
    backup(store.vectors, store.uploads, store.snapshot)
    accounts.upgrade(store.vectors, store.snapshot)
    monkeypatch.setattr(settings, 'SIMULATED_BILLING', True)
    service = usage.UsageService(store.vectors / 'documents.sqlite3')
    def now():
        body = service.summary(store.member())
        return body['simulated_plan'], body['questions']['used'], body['questions']['limit'], body['documents']
    kept = ('Original limits', 1, 500, {'used': 1, 'limit': 77})
    assert now() == kept
    # A subscription that ends returns to those limits, not to Free.
    billing = type(billing_service())(store.vectors / 'documents.sqlite3')
    for version, action in enumerate(('team', 'cancel', 'period_ended')):
        billing.act(store.member(), action, version)
    assert now() == kept


def test_a_failed_upgrade_changes_nothing(store, monkeypatch):
    store.make_old(5)
    backup(store.vectors, store.uploads, store.snapshot)
    before = store.dump()
    monkeypatch.setattr(accounts, 'PLAN_TABLES', (*accounts.PLAN_TABLES, 'CREATE TABLE broken ('))
    with pytest.raises(Exception, match='incomplete input|syntax'):
        accounts.upgrade(store.vectors, store.snapshot)
    assert store.dump() == before


def test_storage_uses_the_plan_in_force(billing, monkeypatch):
    repository = DocumentRepository(billing.vectors / 'documents.sqlite3', accounts=True)
    def add(name, megabytes):
        with owner_scope(admin(billing)):
            repository.create(DocumentItem(id=name, filename='a.pdf', original_filename='a.pdf', file_size_bytes=megabytes * usage.MEGABYTE, page_count=0), 'i')
    add('d1', 50)
    with pytest.raises(HTTPException, match='50 MB'):
        add('d2', 1)
    billing_service().act(admin(billing), 'pro', 0)
    add('d2', 450)
    with pytest.raises(HTTPException, match='500 MB'):
        add('d3', 1)
