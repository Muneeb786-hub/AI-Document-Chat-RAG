"""Service diagnostics must preserve behavior and exclude arbitrary user values."""
import asyncio
import json
from unittest.mock import Mock
import pytest
from app.core import diagnostics


@pytest.mark.asyncio
async def test_service_outcomes_are_counted_and_values_never_logged(monkeypatch):
    log = Mock()
    monkeypatch.setattr(diagnostics.logger, 'info', log)
    before = diagnostics.snapshot()['retrieval']
    @diagnostics.measured('retrieval')
    async def service(value):
        await asyncio.sleep(0)
        if value == 'private-error':
            raise RuntimeError(value)
        return value
    assert await service('private-document') == 'private-document'
    with pytest.raises(RuntimeError, match='private-error'):
        await service('private-error')
    after = diagnostics.snapshot()['retrieval']
    assert after['completed'] == before['completed'] + 1
    assert after['failed'] == before['failed'] + 1
    assert 'private' not in str(log.call_args_list)
    assert json.loads(log.call_args.args[0])['outcome'] == 'failed'


@pytest.mark.asyncio
async def test_concurrent_and_cancelled_stages_do_not_lose_counts():
    before = diagnostics.snapshot()['query_embedding']
    @diagnostics.measured('query_embedding')
    async def service():
        await asyncio.sleep(0)
    await asyncio.gather(*(service() for _ in range(20)))
    with pytest.raises(asyncio.CancelledError):
        with diagnostics.stage_timer('query_embedding'):
            raise asyncio.CancelledError()
    after = diagnostics.snapshot()['query_embedding']
    assert after['completed'] == before['completed'] + 20
    assert after['cancelled'] == before['cancelled'] + 1


def test_arbitrary_labels_are_rejected_and_snapshots_are_detached():
    with pytest.raises(ValueError):
        with diagnostics.stage_timer('user-supplied-secret'):
            pass
    copy = diagnostics.snapshot()
    copy['retrieval']['failed'] = -100
    assert diagnostics.snapshot()['retrieval']['failed'] >= 0
