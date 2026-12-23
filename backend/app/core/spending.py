"""One server-wide monthly ceiling on paid provider calls, in every access mode. Off unless the operator turns it on.

Each attempt first records its highest possible cost. The provider's usage report replaces that figure; without a report
(a crash, a timeout, a stopped stream) the highest cost stays, so recorded spending is never too low because of a failure.
"""
import asyncio
import calendar
import math
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from openai import APIConnectionError, APIStatusError

from app.core.config import settings
from app.core.exceptions import AppException
from app.core.identity import Member, owner_context
from app.core.logging import logger
from app.core.storage_privacy import private_directory

FILE_NAME = 'usage.sqlite3'
NANO = 1_000_000_000  # Costs are whole billionths of a dollar: one embedded word costs far less than a cent.
ATTEMPTS = 3


@dataclass(frozen=True)
class Model:
    """Nanodollars per token, from OpenAI's pricing page on 2026-12-24 (dollars per million tokens x 1,000)."""
    input: int  # The dearest input rate: where writing to the prompt cache costs more, every token is charged that.
    cached: int
    output: int
    options: tuple = ()


MODELS = {
    # Reasoning is on by default for this model, and it refuses a temperature unless reasoning is off.
    'gpt-6-luna': Model(125, 10, 500, (('reasoning_effort', 'none'),)),
    'gpt-4o-mini': Model(150, 75, 600),  # OpenAI shuts this down on 2027-01-14.
    'text-embedding-3-small': Model(20, 20, 0),
    'text-embedding-3-large': Model(130, 130, 0),
}


class PaidCallsUnavailable(AppException):
    def __init__(self, detail):
        super().__init__(status_code=503, detail=detail, error_code='PAID_CALLS_UNAVAILABLE')


def month_of(moment):
    return time.strftime('%Y-%m', time.gmtime(moment))


def next_month(moment):
    """When the current UTC calendar month ends."""
    now = time.gmtime(moment)
    return calendar.timegm((now.tm_year + now.tm_mon // 12, now.tm_mon % 12 + 1, 1, 0, 0, 0))


@contextmanager
def ledger(path=None):
    path = Path(path or Path(settings.CHROMA_PERSIST_DIRECTORY) / FILE_NAME)
    private_directory(path.parent)
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        db.execute('PRAGMA synchronous=FULL')
        db.execute("""CREATE TABLE IF NOT EXISTS provider_calls (
            id INTEGER PRIMARY KEY, started_at REAL NOT NULL, month TEXT NOT NULL, workspace_id TEXT, model TEXT NOT NULL,
            cost INTEGER NOT NULL CHECK(cost>=0), reported INTEGER NOT NULL DEFAULT 0,
            input_tokens INTEGER, cached_tokens INTEGER, output_tokens INTEGER)""")
        db.execute('CREATE INDEX IF NOT EXISTS provider_calls_month ON provider_calls(month)')
        yield db
    finally:
        db.close()


def reserve(model, texts, max_output=0):
    """Record the highest possible cost of one attempt, or refuse it. A token is never shorter than one byte."""
    if not settings.PAID_AI_ENABLED:
        raise PaidCallsUnavailable('Paid AI calls are turned off on this server.')
    price = MODELS.get(model)
    if price is None:
        raise PaidCallsUnavailable('The configured AI model has no known price, so it cannot be used.')
    highest = sum(len(text.encode('utf-8')) + 16 for text in texts) * price.input + max_output * price.output
    scope, now = owner_context.get(), time.time()
    try:
        with ledger() as db:
            db.execute('BEGIN IMMEDIATE')
            spent = db.execute('SELECT COALESCE(SUM(cost),0) FROM provider_calls WHERE month=?', (month_of(now),)).fetchone()[0]
            if spent + highest > math.floor(settings.MONTHLY_AI_BUDGET_USD * NANO):
                logger.warning('Paid AI call refused by the monthly budget.')
                raise PaidCallsUnavailable('AI answers are paused on this server until next month. Saved work is still available.')
            call_id = db.execute('INSERT INTO provider_calls (started_at,month,workspace_id,model,cost) VALUES (?,?,?,?,?)',
                                 (now, month_of(now), scope.workspace_id if isinstance(scope, Member) else None, model, highest)).lastrowid
            db.execute('COMMIT')
            return call_id
    except (sqlite3.Error, OSError) as exc:
        raise PaidCallsUnavailable('Usage records are unavailable, so paid AI calls are paused. Please retry.') from exc


def _record(call_id, cost, input_tokens=None, cached=None, output=None):
    try:
        with ledger() as db:
            db.execute('UPDATE provider_calls SET cost=?,reported=1,input_tokens=?,cached_tokens=?,output_tokens=? WHERE id=? AND reported=0',
                       (cost, input_tokens, cached, output, call_id))
    except (sqlite3.Error, OSError):
        logger.error('A usage report could not be stored; the highest cost stays recorded.')


async def report(call_id, model, usage):
    """Replace the highest cost with what the provider reports. An absent or unusable report changes nothing."""
    counts = [getattr(usage, 'prompt_tokens', None), getattr(getattr(usage, 'prompt_tokens_details', None), 'cached_tokens', None) or 0,
              getattr(usage, 'completion_tokens', None) or 0]
    if not all(type(count) is int and count >= 0 for count in counts) or counts[1] > counts[0]:
        return
    price = MODELS[model]
    cost = (counts[0] - counts[1]) * price.input + counts[1] * price.cached + counts[2] * price.output
    await asyncio.to_thread(_record, call_id, cost, *counts)


async def paid_call(model, texts, send, max_output=0):
    """Send one request, retrying brief failures. Every attempt is reserved, because a lost reply may still be billed."""
    for attempt in range(1, ATTEMPTS + 1):
        call_id = await asyncio.to_thread(reserve, model, texts, max_output)
        try:
            return await send(), call_id
        except (APIConnectionError, APIStatusError) as exc:
            code = getattr(exc, 'status_code', None)
            if code is not None and 400 <= code < 500 and code != 408:
                await asyncio.to_thread(_record, call_id, 0)  # Refused before any work was done.
            if attempt == ATTEMPTS or not (code is None or code in (408, 409, 429) or code >= 500):
                raise
            await asyncio.sleep(_delay(exc, attempt))


def _delay(exc, attempt):
    try:
        asked = float(exc.response.headers.get('retry-after', ''))
    except (AttributeError, ValueError):
        asked = 0
    return asked if 0 < asked <= 30 else 0.5 * 2 ** (attempt - 1)
