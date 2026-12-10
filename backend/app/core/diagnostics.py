"""Bounded process-local service outcomes; no public endpoint or external sink."""
import asyncio
from contextlib import contextmanager
from functools import wraps
import json
from threading import Lock
import time
from app.core.logging import logger

STAGES = frozenset({'ingestion', 'retry', 'deletion', 'recovery', 'retrieval', 'query_embedding', 'vector_search'})
_lock = Lock()
_counts = {stage: {'completed':0, 'failed':0, 'cancelled':0} for stage in STAGES}


def snapshot():
    with _lock:
        return {stage: dict(values) for stage, values in _counts.items()}


@contextmanager
def stage_timer(stage):
    if stage not in STAGES:
        raise ValueError('Unknown diagnostic stage')
    started, outcome = time.monotonic(), 'completed'
    try:
        yield
    except asyncio.CancelledError:
        outcome = 'cancelled'
        raise
    except Exception:
        outcome = 'failed'
        raise
    finally:
        with _lock:
            _counts[stage][outcome] += 1
            counts = dict(_counts[stage])
        logger.info(json.dumps({'event':'service_stage', 'stage':stage, 'outcome':outcome, 'counts':counts,
                               'duration_ms':round((time.monotonic() - started)*1000, 2)}))


def measured(stage):
    if stage not in STAGES:
        raise ValueError('Unknown diagnostic stage')
    def decorate(function):
        @wraps(function)
        async def wrapped(*args, **kwargs):
            with stage_timer(stage):
                return await function(*args, **kwargs)
        return wrapped
    return decorate
