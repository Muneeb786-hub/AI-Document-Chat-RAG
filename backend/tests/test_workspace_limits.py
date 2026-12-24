"""Workspace question and storage limits through the real API, with scripted providers and synthetic PDFs."""
import asyncio
import json
import time
import types
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException

from app.core import spending
from app.core.config import Settings, settings
from app.core.exceptions import LLMServiceException
from app.core.identity import Member, owner_scope
from app.models.schemas import DocumentItem
from app.services import usage_service as usage
from app.services.document_repository import DocumentRepository
from app.services.embedding_service import embedding_service
from app.services.llm_service import llm_service
from tests.test_accounts_workspaces import World, pdf, world  # noqa: F401

TEXT = 'Private backups last 14 days.'
ANSWER = 'Private backups last 14 days. [S1]'


@pytest.fixture
def provider(monkeypatch):
    state = types.SimpleNamespace(outcome=ANSWER, calls=0)

    async def stream(messages, temperature=None):
        state.calls += 1
        if state.outcome == 'hang':
            await asyncio.sleep(30)
        if isinstance(state.outcome, Exception):
            raise state.outcome
        yield state.outcome

    async def embed(texts):
        return [embedding_service._demo_vector(text) for text in texts]
    monkeypatch.setattr(llm_service, 'stream_response', stream)
    monkeypatch.setattr(embedding_service, 'embed_texts', embed)
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    return state


async def ask(person, workspace, doc, key=None, path='/chat/stream', **extra):
    body = {'query': 'How long are private backups kept?', 'document_ids': [doc], 'score_threshold': 0} | extra
    return await person('POST', path, workspace, json=body, headers={'Idempotency-Key': key} if key else None)


async def used(person, workspace):
    return (await person('GET', '/workspace/usage', workspace)).json()['questions']['used']


def test_the_agreed_limits_are_the_defaults():
    fields = Settings.model_fields
    assert [fields[name].default for name in ('WORKSPACE_MONTHLY_QUESTIONS', 'WORKSPACE_MAX_DOCUMENTS', 'WORKSPACE_MAX_STORAGE_MB')] == [500, 100, 500]


@pytest.mark.asyncio
async def test_members_see_only_their_workspace_totals(world, provider):
    doc = await world.ed.upload(world.a, TEXT)
    await ask(world.rae, world.a, doc)
    await ask(world.ann, world.a, doc)
    reply = await world.rae('GET', '/workspace/usage', world.a)
    body = reply.json()
    assert set(body) == {'questions', 'documents', 'storage_bytes', 'simulated_plan', 'live'}
    assert body['questions'] == {'used': 2, 'limit': 500, 'resets_at': spending.next_month(time.time())}
    assert body['simulated_plan'] is None  # Plans are off by default, so the server's own limits apply.
    assert body['documents'] == {'used': 1, 'limit': 100} and body['storage_bytes']['used'] == len(pdf(TEXT))
    assert not any(word in reply.text for word in ('cost', 'usd', world.ann.id, world.ann.email))
    other = (await world.ben('GET', '/workspace/usage', world.b)).json()
    assert other['questions']['used'] == other['documents']['used'] == other['storage_bytes']['used'] == 0
    assert (await world.ben('GET', '/workspace/usage', world.a)).status_code == 404


@pytest.mark.asyncio
async def test_every_kind_of_answer_counts_once_and_searching_does_not(world, provider):
    docs = [await world.ed.upload(world.a, TEXT, name) for name in ('a.pdf', 'b.pdf')]
    assert (await ask(world.rae, world.a, docs[0], path='/chat/query')).status_code == 200
    assert (await world.rae('POST', '/documents/compare', world.a, json={'document_ids': docs, 'comparison_topic': 'backups'})).status_code == 200
    provider.outcome = json.dumps({'entities': ['Backups']})
    extracted = await world.rae('POST', '/chat/extract', world.a, json={'query': 'private backups', 'document_ids': docs[:1], 'schema_type': 'entities'})
    assert extracted.status_code == 200, extracted.text
    assert await used(world.rae, world.a) == 3
    assert (await ask(world.rae, world.a, docs[0], path='/documents/query')).status_code == 200
    assert await used(world.rae, world.a) == 3


@pytest.mark.asyncio
async def test_at_the_limit_nothing_is_asked_but_everything_else_works(world, provider, monkeypatch):
    doc = await world.ed.upload(world.a, TEXT)
    shown = await ask(world.rae, world.a, doc, conversation_id='new')
    conversation = json.loads([line for line in shown.text.split('\n\n') if '"saved"' in line][0][6:])['saved']['conversation_id']
    monkeypatch.setattr(settings, 'WORKSPACE_MONTHLY_QUESTIONS', 1)
    monkeypatch.setattr(settings, 'WORKSPACE_MAX_DOCUMENTS', 1)
    calls = provider.calls
    streamed = await ask(world.ann, world.a, doc)
    assert 'has used its 1 questions' in streamed.text and '14 days' not in streamed.text
    refused = await ask(world.ann, world.a, doc, path='/chat/query')
    assert refused.status_code == 429 and '(UTC)' in refused.json()['detail']
    upload = await world.ed('POST', '/documents/upload', world.a, files={'file': ('b.pdf', pdf('Second'), 'application/pdf')})
    assert upload.status_code == 409 and 'Delete some' in upload.text
    assert provider.calls == calls
    # Another workspace is unaffected, and so is everything that does not add usage.
    assert (await world.ben.upload(world.b, 'Beta text.'))
    for method, path in (('GET', '/documents'), ('GET', f'/documents/{doc}/chunks'), ('GET', f'/conversations/{conversation}'),
                         ('GET', '/workspace/usage'), ('GET', '/auth/me'), ('DELETE', f'/conversations/{conversation}')):
        assert (await world.rae(method, path, world.a)).status_code in (200, 204), path
    assert (await world.ed('DELETE', f'/documents/{doc}', world.a)).status_code == 200
    assert await world.ed.upload(world.a, 'There is room again.')


@pytest.mark.asyncio
async def test_failures_do_not_count_and_a_stopped_question_does(world, provider):
    doc = await world.ed.upload(world.a, TEXT)
    for outcome in (LLMServiceException('down'), 'Backups are encrypted [S1].', spending.PaidCallsUnavailable('off')):
        provider.outcome = outcome
        assert 'error' in (await ask(world.rae, world.a, doc)).text
    assert await used(world.rae, world.a) == 0
    provider.outcome = 'hang'
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(1):
            with owner_scope(Member(world.a, world.rae.id, 'reader')):
                async with usage.CountedQuestion('stopped-question'):
                    await llm_service.generate_response([])
    assert await used(world.rae, world.a) == 1


@pytest.mark.asyncio
async def test_a_repeated_request_is_neither_asked_nor_counted_twice(world, provider):
    doc, key = await world.ed.upload(world.a, TEXT), str(uuid.uuid4())
    provider.outcome = LLMServiceException('down')
    await ask(world.rae, world.a, doc, key)
    provider.outcome = ANSWER
    assert '14 days' in (await ask(world.rae, world.a, doc, key)).text  # A failed request may be retried.
    calls = provider.calls
    repeated = await ask(world.rae, world.a, doc, key, path='/chat/query')
    assert repeated.status_code == 409 and provider.calls == calls and await used(world.rae, world.a) == 1
    assert (await ask(world.rae, world.a, doc, 'bad key!')).status_code == 400


@pytest.mark.asyncio
async def test_demo_answers_do_not_count(world):
    doc = await world.ed.upload(world.a, TEXT)
    assert '14 days' in (await ask(world.rae, world.a, doc)).text
    assert (await world.rae('GET', '/workspace/usage', world.a)).json()['questions']['used'] == 0
    assert world.sql('SELECT COUNT(*) FROM question_uses') == [(0,)]


def test_simultaneous_questions_and_uploads_cannot_pass_a_limit(world, monkeypatch):
    monkeypatch.setattr(settings, 'WORKSPACE_MONTHLY_QUESTIONS', 5)
    monkeypatch.setattr(settings, 'WORKSPACE_MAX_DOCUMENTS', 5)
    member = Member(world.a, world.ed.id, 'editor')
    repository = DocumentRepository(world.vectors / 'documents.sqlite3', accounts=True)

    def question(n):
        usage.usage_service().reserve(member, f'question-{n}')

    def upload(n):
        with owner_scope(member):
            repository.create(DocumentItem(id=f'd{n}', filename='a.pdf', original_filename='a.pdf', file_size_bytes=1, page_count=0), 'i')

    def allowed(action):
        def attempt(n):
            try:
                action(n)
                return True
            except HTTPException as error:
                assert error.status_code in (409, 429)
                return False
        with ThreadPoolExecutor(10) as pool:
            return sum(pool.map(attempt, range(25)))
    assert (allowed(question), allowed(upload)) == (5, 5)


def test_storage_counts_what_is_kept_now(world, monkeypatch):
    monkeypatch.setattr(settings, 'WORKSPACE_MAX_STORAGE_MB', 1)
    repository = DocumentRepository(world.vectors / 'documents.sqlite3', accounts=True)

    def add(name, size, status='ready'):
        repository.create(DocumentItem(id=name, filename='a.pdf', original_filename='a.pdf', file_size_bytes=size, page_count=0, status=status), 'i')
    with owner_scope(Member(world.a, world.ed.id, 'editor')):
        add('failed', 600_000, 'error')
        with pytest.raises(HTTPException, match='does not fit'):
            add('large', 448_577)
        add('exact', 448_576)
        document = repository.get('failed').document.model_copy(update={'status': 'deleted'})
        repository.update(document, expected={'error'})
        add('after', 600_000)
    with owner_scope(Member(world.b, world.ben.id, 'admin')):
        add('elsewhere', usage.MEGABYTE)


def test_months_crashes_and_late_finishes(world, monkeypatch):
    monkeypatch.setattr(settings, 'WORKSPACE_MONTHLY_QUESTIONS', 1)
    clock = types.SimpleNamespace(now=spending.calendar.timegm((2027, 1, 31, 23, 0, 0)))
    monkeypatch.setattr(usage.time, 'time', lambda: clock.now)
    service, member = usage.usage_service(), Member(world.a, world.rae.id, 'reader')
    lost = service.reserve(member, 'crashed-question')
    with pytest.raises(HTTPException, match='1 February 2027'):
        service.reserve(member, 'next-question')
    clock.now += usage.PENDING_SECONDS + 1  # The server crashed: the unanswered question stops counting, and can be repeated.
    retry = service.reserve(member, 'crashed-question')
    service.finish(member, 'crashed-question', lost, 'released')  # The lost attempt cannot settle the retry.
    assert service.summary(member)['questions']['used'] == 1
    service.finish(member, 'crashed-question', retry, 'counted')
    with pytest.raises(HTTPException, match='already received'):
        service.reserve(member, 'crashed-question')
    clock.now = spending.calendar.timegm((2027, 2, 1, 0, 0, 0))
    assert service.summary(member)['questions']['used'] == 0
    service.reserve(member, 'next-question')


def test_counting_records_hold_no_person_or_text(world):
    columns = [row[1] for row in world.sql('PRAGMA table_info(question_uses)')]
    assert columns == ['workspace_id', 'request_key', 'attempt', 'month', 'state', 'started_at']
