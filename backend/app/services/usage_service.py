"""Each workspace's monthly live questions and stored documents. Costs are in core/spending.py, for the operator only."""
import asyncio
import re
import time
import uuid

from fastapi import Header, HTTPException

from app.core.config import settings
from app.core.identity import Member, current_member
from app.core.logging import logger
from app.core.spending import month_of, next_month
from app.services.account_service import AccountService, database_path

# Longer than any request can take. After a crash, an unfinished question stops counting when this has passed.
PENDING_SECONDS = 15 * 60
MEGABYTE = 1024 * 1024


def stored(db, workspace_id):
    """Documents and bytes a workspace keeps now, including failed ones, whose files can still be there."""
    count, size = db.execute("""SELECT COUNT(*),COALESCE(SUM(json_extract(payload,'$.file_size_bytes')),0)
        FROM documents WHERE workspace_id=? AND status!='deleted'""", (workspace_id,)).fetchone()
    return count, size


def check_room(db, workspace_id, size):
    """Run in the transaction that adds the document, so two uploads cannot both take the last place."""
    count, used = stored(db, workspace_id)
    if count >= settings.WORKSPACE_MAX_DOCUMENTS:
        raise HTTPException(409, f'This workspace already has {settings.WORKSPACE_MAX_DOCUMENTS} documents. Delete one to add another.')
    if used + size > settings.WORKSPACE_MAX_STORAGE_MB * MEGABYTE:
        raise HTTPException(409, f'This file does not fit in the workspace storage of {settings.WORKSPACE_MAX_STORAGE_MB} MB. Delete a document to make room.')


class UsageService(AccountService):
    @staticmethod
    def _used(db, workspace_id, now):
        return db.execute("""SELECT COUNT(*) FROM question_uses WHERE workspace_id=? AND month=?
            AND (state='counted' OR (state='pending' AND started_at>?))""", (workspace_id, month_of(now), now - PENDING_SECONDS)).fetchone()[0]

    def reserve(self, member, key):
        """Hold one question before any work starts. Returns the attempt, which `finish` needs."""
        now = time.time()
        with self.connection() as db:
            if not db.execute('SELECT 1 FROM memberships WHERE workspace_id=? AND user_id=?', (member.workspace_id, member.user_id)).fetchone():
                raise HTTPException(404, 'You no longer have access to this workspace.')
            earlier = db.execute('SELECT state,started_at FROM question_uses WHERE workspace_id=? AND request_key=?', (member.workspace_id, key)).fetchone()
            if earlier and (earlier['state'] == 'counted' or (earlier['state'] == 'pending' and earlier['started_at'] > now - PENDING_SECONDS)):
                raise HTTPException(409, 'This question was already received, so it was not asked or counted again.')
            if self._used(db, member.workspace_id, now) >= settings.WORKSPACE_MONTHLY_QUESTIONS:
                day = time.strftime('%d %B %Y', time.gmtime(next_month(now))).lstrip('0')
                raise HTTPException(429, f'This workspace has used its {settings.WORKSPACE_MONTHLY_QUESTIONS} questions for this month. '
                                         f'More are available from {day} (UTC). You can still read, export and delete.')
            attempt = str(uuid.uuid4())
            db.execute("INSERT OR REPLACE INTO question_uses VALUES (?,?,?,?,'pending',?)", (member.workspace_id, key, attempt, month_of(now), now))
        return attempt

    def finish(self, member, key, attempt, state):
        """An attempt can only settle itself, never a later retry with the same key."""
        with self.connection() as db:
            db.execute("UPDATE question_uses SET state=? WHERE workspace_id=? AND request_key=? AND attempt=? AND state='pending'",
                       (state, member.workspace_id, key, attempt))

    def summary(self, member):
        now = time.time()
        with self.connection(write=False) as db:
            count, size = stored(db, member.workspace_id)
            questions = self._used(db, member.workspace_id, now)
        return {
            'questions': {'used': questions, 'limit': settings.WORKSPACE_MONTHLY_QUESTIONS, 'resets_at': next_month(now)},
            'documents': {'used': count, 'limit': settings.WORKSPACE_MAX_DOCUMENTS},
            'storage_bytes': {'used': size, 'limit': settings.WORKSPACE_MAX_STORAGE_MB * MEGABYTE},
            'live': settings.APP_MODE == 'live',
        }


def usage_service():
    return UsageService(database_path())


class CountedQuestion:
    """Counts one live question in accounts mode: answered or stopped by the person counts, a failure does not."""

    def __init__(self, key):
        self.key, self.held = key, None

    async def __aenter__(self):
        if settings.APP_MODE == 'live' and settings.ACCESS_MODE == 'accounts':
            member = current_member()
            self.held = (member, self.key, await asyncio.to_thread(usage_service().reserve, member, self.key))

    async def __aexit__(self, kind, error, trace):
        if not self.held:
            return
        failed = kind is not None and issubclass(kind, Exception)
        try:
            # Not awaited, so that a stopped request cannot interrupt it.
            usage_service().finish(*self.held, 'released' if failed else 'counted')
        except HTTPException:
            logger.error('A question could not be settled.')
            if not failed:
                raise


def counted_question(idempotency_key: str | None = Header(default=None)):
    """Dependency for every route that answers. Repeating a request with the same key never counts it twice."""
    if idempotency_key is not None and not re.fullmatch(r'[A-Za-z0-9_-]{8,64}', idempotency_key):
        raise HTTPException(400, 'Invalid Idempotency-Key header.')
    return CountedQuestion(idempotency_key or str(uuid.uuid4()))
