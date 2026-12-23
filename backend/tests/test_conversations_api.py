"""Saved conversations through the real API: privacy, races with deletion and removal, and limits."""
import asyncio
import json

import pytest

from app.services import conversation_service as conversations
from app.services.embedding_service import embedding_service
from operations import accounts
from tests.test_accounts_workspaces import World, world  # noqa: F401  (the fixture builds two real workspaces)

QUESTION = 'How long are private backups kept?'
TEXT = 'Private backups last 14 days.'


async def ask(person, workspace, documents, conversation='new', question=QUESTION):
    reply = await person('POST', '/chat/stream', workspace, json={'query': question, 'document_ids': documents, 'score_threshold': 0}
                         | ({'conversation_id': conversation} if conversation else {}))
    if reply.status_code != 200:
        return reply.status_code, reply.json()['detail']
    events = [json.loads(line[6:]) for line in reply.text.split('\n\n') if line.startswith('data: {')]
    merged = {key: value for event in events for key, value in event.items()}
    return 200, merged


@pytest.mark.asyncio
async def test_a_reopened_conversation_is_exactly_what_was_shown(world):
    doc = await world.ed.upload(world.a, TEXT)
    _, first = await ask(world.rae, world.a, [doc])
    conversation = first['saved']['conversation_id']
    _, second = await ask(world.rae, world.a, [doc], conversation, 'What lasts 14 days?')
    assert second['saved']['conversation_id'] == conversation
    listed = (await world.rae('GET', '/conversations', world.a)).json()['conversations']
    assert [(row['id'], row['title']) for row in listed] == [(conversation, QUESTION)]
    reply = await world.rae('GET', f'/conversations/{conversation}', world.a)
    assert reply.headers['cache-control'] == 'no-store'
    turns = reply.json()['turns']
    assert [turn['question'] for turn in turns] == [QUESTION, 'What lasts 14 days?']
    for turn, shown in zip(turns, (first, second)):
        assert (turn['id'], turn['answer'], turn['sources']) == (shown['saved']['turn_id'], shown['token'], shown['citations'])
        assert TEXT in turn['answer'] and turn['selected_documents'] == [doc] and turn['mode'] == 'demo'
    renamed = await world.rae('PATCH', f'/conversations/{conversation}', world.a, json={'title': '  Backup   rules '})
    assert renamed.json()['title'] == 'Backup rules'
    assert (await world.rae('PATCH', f'/conversations/{conversation}', world.a, json={'title': ' '})).status_code == 422


@pytest.mark.asyncio
async def test_nothing_is_saved_unless_asked(world):
    doc = await world.ed.upload(world.a, TEXT)
    _, shown = await ask(world.rae, world.a, [doc], conversation=None)
    assert TEXT in shown['token'] and 'saved' not in shown
    assert world.sql('SELECT COUNT(*) FROM conversations') == [(0,)]


@pytest.mark.asyncio
async def test_only_the_person_in_that_workspace_can_reach_a_conversation(world):
    doc = await world.ed.upload(world.a, TEXT)
    conversation = (await ask(world.both, world.a, [doc]))[1]['saved']['conversation_id']
    path = f'/conversations/{conversation}'
    before = world.sql('SELECT * FROM conversations'), world.sql('SELECT * FROM conversation_turns')
    # An admin and another member of the workspace, then the same person in their other workspace.
    for person, workspace in ((world.ann, world.a), (world.rae, world.a), (world.both, world.b), (world.ben, world.b)):
        assert (await person('GET', '/conversations', workspace)).json() == {'conversations': []}
        for method, body in (('GET', None), ('PATCH', {'title': 'Taken'}), ('DELETE', None)):
            reply = await person(method, path, workspace, json=body)
            assert (reply.status_code, reply.json()) == (404, {'detail': 'Conversation not found.'})
        assert await ask(person, workspace, None, conversation) == (404, 'Conversation not found.')
    assert (world.sql('SELECT * FROM conversations'), world.sql('SELECT * FROM conversation_turns')) == before


@pytest.mark.asyncio
async def test_deleting_a_conversation_removes_its_turns_and_votes(world):
    doc = await world.ed.upload(world.a, TEXT)
    kept, gone = [(await ask(world.rae, world.a, [doc]))[1]['saved'] for _ in range(2)]
    for saved in (kept, gone):
        vote = {'answer_sha256': 'a' * 64, 'rating': 'up', 'document_ids': [doc]}
        assert (await world.rae('PUT', f"/feedback/{saved['turn_id']}", world.a, json=vote)).status_code == 200
    path = f"/conversations/{gone['conversation_id']}"
    assert [turn['rating'] for turn in (await world.rae('GET', path, world.a)).json()['turns']] == ['up']
    assert [(await world.rae('DELETE', path, world.a)).status_code for _ in range(2)] == [204, 404]
    for table, column in (('conversation_turns', 'id'), ('turn_documents', 'turn_id'), ('feedback', 'message_id'), ('feedback_sources', 'message_id')):
        assert world.sql(f'SELECT {column} FROM {table}') == [(kept['turn_id'],)], table


@pytest.mark.asyncio
async def test_deleting_a_document_erases_the_saved_quotes(world):
    doc = await world.ed.upload(world.a, TEXT)
    conversation = (await ask(world.rae, world.a, [doc]))[1]['saved']['conversation_id']
    assert (await world.ed('DELETE', f'/documents/{doc}', world.a)).status_code == 200
    reply = await world.rae('GET', f'/conversations/{conversation}', world.a)
    turn, = reply.json()['turns']
    assert (turn['question'], turn['answer'], turn['sources']) == (QUESTION, None, [])
    assert '14 days' not in reply.text and 'same.pdf' not in reply.text


@pytest.mark.asyncio
@pytest.mark.parametrize('event', ['document_deleted', 'removed', 'disabled', 'conversation_deleted'])
async def test_nothing_is_saved_when_something_disappears_while_the_answer_is_prepared(world, monkeypatch, event):
    doc = await world.ed.upload(world.a, TEXT)
    conversation = (await ask(world.rae, world.a, [doc]))[1]['saved']['conversation_id']
    world.sql("UPDATE conversation_turns SET answer='kept',sources='[]'")
    real = conversations.ConversationService.save

    def save(service, *arguments):
        if event == 'document_deleted':
            world.sql("UPDATE documents SET status='deleting' WHERE id=?", doc)
        elif event == 'removed':
            world.sql('DELETE FROM memberships WHERE user_id=?', world.rae.id)
        elif event == 'disabled':
            accounts.set_enabled(world.vectors, world.rae.email, False)
        else:
            world.sql('DELETE FROM conversations')
            world.sql('DELETE FROM conversation_turns')
        return real(service, *arguments)
    monkeypatch.setattr(conversations.ConversationService, 'save', save)
    status, shown = await ask(world.rae, world.a, [doc], conversation)
    if event in ('removed', 'disabled'):
        assert (status, shown) == (404, 'You no longer have access to this workspace.')
    else:
        assert set(shown) == {'error'}
    assert all(answer == 'kept' for answer, in world.sql('SELECT answer FROM conversation_turns'))


@pytest.mark.asyncio
async def test_two_tabs_keep_both_answers_in_order(world):
    doc = await world.ed.upload(world.a, TEXT)
    conversation = (await ask(world.rae, world.a, [doc]))[1]['saved']['conversation_id']
    results = await asyncio.gather(*(ask(world.rae, world.a, [doc], conversation, f'Question {n}?') for n in range(4)))
    assert all('saved' in shown for _, shown in results)
    assert world.sql('SELECT position FROM conversation_turns ORDER BY position') == [(n,) for n in range(1, 6)]


@pytest.mark.asyncio
async def test_limits_are_explained_before_any_search(world, monkeypatch):
    doc = await world.ed.upload(world.a, TEXT)
    conversation = (await ask(world.rae, world.a, [doc]))[1]['saved']['conversation_id']
    monkeypatch.setattr(conversations, 'MAX_TURNS', 1)
    monkeypatch.setattr(conversations, 'MAX_CONVERSATIONS', 1)

    async def unexpected(_):
        raise AssertionError('Searched although the answer could not be saved')
    monkeypatch.setattr(embedding_service, 'embed_query', unexpected)
    for target, text in ((conversation, 'full'), ('new', 'Delete one')):
        status, detail = await ask(world.rae, world.a, [doc], target)
        assert status == 409 and text in detail
    monkeypatch.undo()


@pytest.mark.asyncio
async def test_token_mode_refuses_to_save(monkeypatch):
    from httpx import ASGITransport, AsyncClient
    from app.core.config import settings
    from app.main import app
    headers = {'Authorization': 'Bearer ' + settings.WORKSPACE_ACCESS_TOKEN.get_secret_value()}
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test', headers=headers) as client:
        reply = await client.post('/api/v1/chat/stream', json={'query': 'Backups?', 'conversation_id': 'new'})
        assert reply.status_code == 400
        assert (await client.get('/api/v1/conversations')).status_code == 404
