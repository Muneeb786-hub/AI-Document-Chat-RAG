"""The monthly ceiling on paid calls, with scripted providers. Nothing here can reach a real provider."""
import asyncio
import types
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock

import httpx
import pytest
from openai import APIConnectionError, APIStatusError

from app.core import spending
from app.core.config import Settings, settings
from app.core.exceptions import LLMServiceException
from app.core.identity import Member, owner_scope
from app.services.embedding_service import OpenAIEmbeddingService
from app.services.llm_service import OpenAILLMService
from operations import usage

REQUEST = httpx.Request('POST', 'https://provider.test')
QUESTION = [{'role': 'user', 'content': 'Synthetic question'}]
HIGHEST = (len('Synthetic question') + 16) * 125 + 2048 * 500


@pytest.fixture(autouse=True)
def live(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    monkeypatch.setattr(settings, 'CHROMA_PERSIST_DIRECTORY', str(tmp_path / 'vectors'))
    monkeypatch.setattr(settings, 'MONTHLY_AI_BUDGET_USD', 5)
    monkeypatch.setattr(spending, '_delay', lambda *_: 0)


def rows(columns='cost,reported'):
    with spending.ledger() as db:
        return db.execute(f'SELECT {columns} FROM provider_calls ORDER BY id').fetchall()


def refusal(code):
    return APIStatusError('refused', response=httpx.Response(code, request=REQUEST), body=None)


class Reply:
    """A provider stream: words, then the terminal event, then the usage event that has no choices."""
    def __init__(self, tokens=(100, 40, 20), fail=False):
        self.tokens, self.fail, self.close = tokens, fail, AsyncMock()

    async def __aiter__(self):
        yield types.SimpleNamespace(choices=[types.SimpleNamespace(delta=types.SimpleNamespace(content='Answer'), finish_reason='stop')], usage=None)
        if self.fail:
            raise RuntimeError('connection lost')
        if self.tokens:
            total, cached, output = self.tokens
            yield types.SimpleNamespace(choices=[], usage=types.SimpleNamespace(prompt_tokens=total, completion_tokens=output,
                                        prompt_tokens_details=types.SimpleNamespace(cached_tokens=cached)))


def answering(*outcomes):
    service = OpenAILLMService()
    create = AsyncMock(side_effect=outcomes)
    service._client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))
    return service, create


def test_everything_is_off_by_default():
    fields = Settings.model_fields
    assert fields['PAID_AI_ENABLED'].default is False and fields['MONTHLY_AI_BUDGET_USD'].default == 0
    assert fields['OPENAI_MODEL'].default == 'gpt-6-luna'


@pytest.mark.asyncio
@pytest.mark.parametrize('enabled,budget', [(False, 5), (True, 0), (False, 0)])
async def test_both_settings_are_needed_before_any_call(monkeypatch, enabled, budget):
    monkeypatch.setattr(settings, 'PAID_AI_ENABLED', enabled)
    monkeypatch.setattr(settings, 'MONTHLY_AI_BUDGET_USD', budget)
    service, create = answering(Reply())
    embedding = OpenAIEmbeddingService()
    embedding._client = types.SimpleNamespace(embeddings=types.SimpleNamespace(create=create))
    with pytest.raises(spending.PaidCallsUnavailable):
        await service.generate_response(QUESTION)
    with pytest.raises(spending.PaidCallsUnavailable):
        await embedding.embed_texts(['Synthetic text'])
    create.assert_not_called()


@pytest.mark.asyncio
async def test_a_reported_answer_costs_what_the_provider_says():
    service, create = answering(Reply())
    with owner_scope(Member('w1', 'u1', 'reader')):
        assert await service.generate_response(QUESTION) == 'Answer'
    assert rows('cost,reported,workspace_id,input_tokens,cached_tokens,output_tokens') == [(60 * 125 + 40 * 10 + 20 * 500, 1, 'w1', 100, 40, 20)]
    sent = create.call_args.kwargs
    assert sent['reasoning_effort'] == 'none' and sent['temperature'] == 0.2 and sent['stream_options'] == {'include_usage': True}


@pytest.mark.asyncio
async def test_the_previous_model_is_not_sent_a_setting_it_does_not_know(monkeypatch):
    service, create = answering(Reply())
    service._model = 'gpt-4o-mini'
    await service.generate_response(QUESTION)
    assert 'reasoning_effort' not in create.call_args.kwargs


@pytest.mark.asyncio
@pytest.mark.parametrize('reply', [Reply(None), Reply(fail=True), Reply((5, 9, 1)), Reply((-1, 0, 1))])
async def test_without_a_usable_report_the_highest_cost_stays(reply):
    service, _ = answering(reply)
    try:
        await service.generate_response(QUESTION)
    except LLMServiceException:
        assert reply.fail
    assert rows() == [(HIGHEST, 0)]


@pytest.mark.asyncio
async def test_a_stopped_request_keeps_its_highest_cost():
    async def hang(**_):
        await asyncio.sleep(30)
    service, _ = answering()
    service._client.chat.completions.create = hang
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(service.generate_response(QUESTION), 0.3)
    assert rows() == [(HIGHEST, 0)]


@pytest.mark.asyncio
async def test_retries_record_only_attempts_that_may_be_billed():
    service, create = answering(refusal(429), APIConnectionError(request=REQUEST), Reply())
    assert await service.generate_response(QUESTION) == 'Answer'
    assert create.call_count == 3
    assert [cost for cost, _ in rows()] == [0, HIGHEST, 60 * 125 + 40 * 10 + 20 * 500]


@pytest.mark.asyncio
@pytest.mark.parametrize('error,calls', [(refusal(400), 1), (refusal(503), 3)])
async def test_retries_stop(error, calls):
    service, create = answering(*[error] * 5)
    with pytest.raises(LLMServiceException):
        await service.generate_response(QUESTION)
    assert create.call_count == calls
    assert rows() == [(0, 1)] if calls == 1 else rows() == [(HIGHEST, 0)] * 3


@pytest.mark.asyncio
async def test_embeddings_are_recorded_per_batch():
    service = OpenAIEmbeddingService()
    service._dimension = 1

    async def create(input, **_):
        return types.SimpleNamespace(data=[types.SimpleNamespace(index=i, embedding=[1.0]) for i in range(len(input))],
                                     usage=types.SimpleNamespace(prompt_tokens=len(input), total_tokens=len(input)))
    service._client = types.SimpleNamespace(embeddings=types.SimpleNamespace(create=create))
    assert len(await service.embed_texts(['word'] * 70)) == 70
    assert rows() == [(64 * 20, 1), (6 * 20, 1)]


def test_simultaneous_requests_cannot_pass_the_ceiling_together(monkeypatch):
    monkeypatch.setattr(settings, 'MONTHLY_AI_BUDGET_USD', 5 * HIGHEST / spending.NANO)

    def attempt(_):
        try:
            return bool(spending.reserve('gpt-6-luna', ['Synthetic question'], 2048))
        except spending.PaidCallsUnavailable:
            return False
    with ThreadPoolExecutor(12) as pool:
        assert sum(pool.map(attempt, range(40))) == 5
    assert sum(cost for cost, _ in rows()) == 5 * HIGHEST


def test_a_new_utc_month_starts_again(monkeypatch):
    monkeypatch.setattr(settings, 'MONTHLY_AI_BUDGET_USD', HIGHEST / spending.NANO)
    december = spending.calendar.timegm((2026, 12, 31, 23, 59, 59))
    clock = types.SimpleNamespace(now=december)
    monkeypatch.setattr(spending.time, 'time', lambda: clock.now)
    assert spending.next_month(december) == december + 1
    spending.reserve('gpt-6-luna', ['Synthetic question'], 2048)
    with pytest.raises(spending.PaidCallsUnavailable, match='until next month'):
        spending.reserve('gpt-6-luna', ['x'], 1)
    clock.now += 1
    spending.reserve('gpt-6-luna', ['Synthetic question'], 2048)
    assert rows('month') == [('2026-12',), ('2027-01',)]


@pytest.mark.asyncio
async def test_damaged_records_stop_paid_calls():
    path = spending.Path(settings.CHROMA_PERSIST_DIRECTORY)
    path.mkdir()
    (path / spending.FILE_NAME).write_bytes(b'not a database' * 100)
    service, create = answering(Reply())
    with pytest.raises(spending.PaidCallsUnavailable, match='unavailable'):
        await service.generate_response(QUESTION)
    create.assert_not_called()


def test_a_model_without_a_price_cannot_start():
    options = dict(APP_MODE='live', OPENAI_API_KEY='synthetic', ALLOW_EXTERNAL_AI=True, EMBEDDING_PROVIDER='openai')
    with pytest.raises(RuntimeError, match='price of other'):
        Settings(**options, PAID_AI_ENABLED=True, OPENAI_MODEL='other').validate_runtime()
    Settings(**options, PAID_AI_ENABLED=False, OPENAI_MODEL='other').validate_runtime()


def test_the_operator_report_shows_costs_and_changes_nothing(capsys):
    with owner_scope(Member('w1', 'u1', 'reader')):
        call = spending.reserve('gpt-6-luna', ['Synthetic question'], 2048)
    spending._record(call, 2_000_000, 10, 0, 5)
    before = rows('*')
    usage.main(['--vectors', settings.CHROMA_PERSIST_DIRECTORY])
    output = capsys.readouterr().out
    assert 'w1\tgpt-6-luna\t1\t0\t10\t5\t0.002000' in output and '$0.002000' in output
    usage.main(['--vectors', settings.CHROMA_PERSIST_DIRECTORY, '--month', '2020-01'])
    assert rows('*') == before
