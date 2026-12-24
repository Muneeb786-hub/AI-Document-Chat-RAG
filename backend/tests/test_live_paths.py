"""Live-mode answers, comparison and extraction through the real API, with scripted providers and synthetic PDFs."""
import json

import pytest

from app.core.config import settings
from app.core.exceptions import LLMServiceException
from app.services import retrieval_service as retrieval
from app.services.rag_service import MetricsExtraction, markdown_text, rag_service
from tests.test_accounts_workspaces import world  # noqa: F401
from tests.test_workspace_limits import provider, used  # noqa: F401

LYRA, ORION = 'Lyra backups are retained for 30 days.', 'Orion backups are retained for 14 days.'
RECORD = MetricsExtraction(summary=None, key_entities=['Lyra'], quantitative_metrics={}, dates_or_milestones=[], findings=[]).model_dump_json()


@pytest.mark.asyncio
@pytest.mark.parametrize('reply', ['Backup periods differ [S1].', LLMServiceException('Provider unavailable.')])
async def test_comparison_returns_its_passages_without_asking_a_provider(world, provider, reply):
    provider.outcome = reply
    docs = [await world.ed.upload(world.a, LYRA, 'policy.pdf'), await world.ed.upload(world.a, ORION, 'policy.pdf')]
    foreign = await world.ben.upload(world.b, LYRA)
    body = {'document_ids': docs, 'comparison_topic': 'backups retained', 'score_threshold': 0}
    reply = await world.rae('POST', '/documents/compare', world.a, json=body)
    assert reply.status_code == 200, reply.text
    result = reply.json()
    details = result['comparison_matrix'][0]['document_details']
    assert '30 days' in details[docs[0]] and '14 days' in details[docs[1]]
    assert 'no AI summary was requested' in result['summary'] and 'Offline demo' not in result['summary']
    assert [(source['doc_id'], source['label'], source['kind']) for source in result['citations']] == [
        (docs[0], 'S1', 'quoted_excerpt'), (docs[1], 'S2', 'quoted_excerpt')]
    assert provider.calls == 0 and await used(world.rae, world.a) == 1

    nothing = (await world.rae('POST', '/documents/compare', world.a, json=body | {'score_threshold': 1})).json()
    assert (nothing['summary'], nothing['citations'], nothing['matrix_sources']) == (rag_service.NO_EVIDENCE, [], [])
    refused = await world.rae('POST', '/documents/compare', world.a, json=body | {'document_ids': [docs[0], foreign]})
    assert refused.status_code == 404 and '30 days' not in refused.text
    assert provider.calls == 0


@pytest.mark.asyncio
async def test_extraction_uses_the_threshold_chosen_for_questions(world, provider, monkeypatch):
    monkeypatch.setattr(retrieval.retrieval_service, 'default_threshold', 0.99)
    provider.outcome = RECORD
    doc, foreign = await world.ed.upload(world.a, LYRA), await world.ben.upload(world.b, ORION)

    async def extract(**extra):
        return await world.rae('POST', '/chat/extract', world.a, json={'query': 'How long are backups kept?', 'document_ids': [doc]} | extra)
    found = await extract(score_threshold=0)
    assert found.status_code == 200, found.text
    assert found.json()['citations'][0]['snippet'] == LYRA and found.json()['verification'] == 'unverified_context'
    assert provider.calls == 1
    for refused in (await extract(), await extract(score_threshold=1), await extract(score_threshold=0, document_ids=[foreign])):
        assert refused.status_code == 422 and 'No relevant source text' in refused.text
    for value in (-0.1, 1.1, 'high'):
        assert (await extract(score_threshold=value)).status_code == 422
    assert provider.calls == 1 and await used(world.rae, world.a) == 1


@pytest.mark.asyncio
async def test_requests_without_top_k_use_the_configured_number(world, provider, monkeypatch):
    provider.outcome = rag_service.NO_EVIDENCE
    docs = [await world.ed.upload(world.a, f'Policy {number}: backups are retained for {number} days.') for number in range(1, 4)]
    body = {'query': 'How long are backups retained?', 'document_ids': docs, 'score_threshold': 0}
    for configured in (1, 3):
        monkeypatch.setattr(retrieval.retrieval_service, 'default_top_k', configured)
        for path in ('/chat/query', '/documents/query'):
            assert len((await world.rae('POST', path, world.a, json=body)).json()['chunks']) == configured
    assert len((await world.rae('POST', '/chat/query', world.a, json=body | {'top_k': 2})).json()['chunks']) == 2


@pytest.mark.asyncio
async def test_masked_values_stay_masked_in_streamed_and_saved_answers(world, provider):
    doc = await world.ed.upload(world.a, 'Write to sam@example.test about private backups.')
    body = {'query': 'Who handles private backups?', 'document_ids': [doc], 'score_threshold': 0, 'conversation_id': 'new'}

    async def answer(outcome):
        provider.outcome = outcome
        text = (await world.rae('POST', '/chat/stream', world.a, json=body)).text
        return [json.loads(line[6:]) for line in text.splitlines() if line.startswith('data: {')]
    events = await answer('Write to [REDACTED_EMAIL] about private backups [S1].')
    assert [event['token'] for event in events if 'token' in event] == ['Write to [REDACTED_EMAIL] about private backups [S1].']
    source, = [event['citations'] for event in events if event.get('citations')][0]
    assert source['snippet'] == 'Write to sam@example.test about private backups.' and (source['char_start'], source['char_end']) == (0, 48)
    saved, = [event['saved'] for event in events if 'saved' in event]
    turn, = (await world.rae('GET', f"/conversations/{saved['conversation_id']}", world.a)).json()['turns']
    assert turn['answer'] == 'Write to [REDACTED_EMAIL] about private backups [S1].'
    for invented in ('sam@example.test', 'eve@example.test'):
        events = await answer(f'Write to {invented} about private backups [S1].')
        assert 'error' in events[-1] and 'example.test' not in json.dumps(events)


@pytest.mark.asyncio
async def test_readable_names_reach_people_but_not_prompts(world, provider, monkeypatch):
    name = '\u65e5\u672c\u8a9e [x](https://example.test) _draft_.pdf'
    doc = await world.ed.upload(world.a, LYRA, name)
    listed, = (await world.rae('GET', '/documents', world.a)).json()['documents']
    assert listed['original_filename'] == 'example.test) _draft_.pdf'  # Only the part after the last slash is a name.
    await world.ed('DELETE', f'/documents/{doc}', world.a)

    name = '\u65e5\u672c\u8a9e] [S9] _draft_ *a*.pdf'
    doc = await world.ed.upload(world.a, LYRA, name)
    sent = []

    async def reply(messages, temperature=None):
        sent.append(messages[1]['content'])
        return 'Lyra backups are retained for 30 days [S1].'
    monkeypatch.setattr('app.services.rag_service.llm_service.generate_response', reply)
    body = {'query': 'How long are backups retained?', 'document_ids': [doc], 'score_threshold': 0}
    answered = (await world.rae('POST', '/chat/query', world.a, json=body)).json()
    assert answered['citations'][0]['doc_name'] == name
    assert '[Source: ____' in sent[0] and '\u65e5' not in sent[0] and '[S9]' not in sent[0]

    # A demo answer names the file in Markdown, where the name must stay plain text.
    monkeypatch.setattr(settings, 'APP_MODE', 'demo')
    shown = (await world.rae('POST', '/chat/query', world.a, json=body)).json()['answer']
    assert '[S1] \u65e5\u672c\u8a9e\\] \\[S9\\] \\_draft\\_ \\*a\\*.pdf, page 1:' in shown


@pytest.mark.parametrize('name', ['test_research.pdf', 'Report (final) v1.2.pdf', '\u65e5\u672c\u8a9e.pdf'])
def test_ordinary_names_are_not_escaped(name):
    assert markdown_text(name) == name
