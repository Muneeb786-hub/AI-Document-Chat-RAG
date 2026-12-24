import time
from collections import defaultdict
from typing import Dict, List, Tuple
from fastapi import Request, HTTPException, status
from app.core.logging import logger


class InMemoryRateLimiter:
    """
    Sliding-window in-memory rate limiter per client IP address.
    Prevents denial-of-service, API abuse, and excessive LLM token costs.
    """

    def __init__(self, requests_per_window: int = 40, window_seconds: int = 60):
        self.requests_per_window = requests_per_window
        self.window_seconds = window_seconds
        self._access_records: Dict[str, List[float]] = defaultdict(list)

    def _cleanup_old_records(self, ip: str, current_time: float) -> None:
        """Remove timestamps older than the active rate limit window."""
        cutoff = current_time - self.window_seconds
        self._access_records[ip] = [t for t in self._access_records[ip] if t > cutoff]

    def check_rate_limit(self, request: Request) -> Tuple[bool, int]:
        """
        Evaluate client IP request rate against the sliding window threshold.

        Returns:
            Tuple of (is_allowed: bool, retry_after_seconds: int)
        """
        # Only use the ASGI peer. Uvicorn proxy-header processing is disabled by default.
        client_ip = request.client.host if request.client else "unknown"
        current_time = time.monotonic()
        cutoff = current_time - self.window_seconds
        for ip in list(self._access_records):
            if not self._access_records[ip] or self._access_records[ip][-1] <= cutoff:
                del self._access_records[ip]
        self._cleanup_old_records(client_ip, current_time)

        records = self._access_records[client_ip]

        if len(records) >= self.requests_per_window:
            oldest_active = records[0]
            retry_after = int(self.window_seconds - (current_time - oldest_active)) + 1
            logger.warning("Rate limit exceeded for client IP '%s'. Retry after %ds.", client_ip, retry_after)
            return False, max(1, retry_after)

        self._access_records[client_ip].append(current_time)
        return True, 0


WORKSPACE_MULTIPLE = 4
MAX_QUOTA_EVENTS = 10000


class PersistentRateLimiter:
    """Atomic on-disk quotas for the supported single-host backend; never store bearer tokens."""

    def __init__(self, name, requests_per_window, database_path=None, window_seconds=60):
        from app.core.config import settings
        from pathlib import Path
        self.name = name
        self.requests_per_window = requests_per_window
        self.window_seconds = window_seconds
        self.database_path = Path(database_path or Path(settings.CHROMA_PERSIST_DIRECTORY) / 'quotas.sqlite3')

    def _connection(self):
        import sqlite3
        from app.core.storage_privacy import private_directory
        private_directory(self.database_path.parent)
        db = sqlite3.connect(self.database_path, timeout=2)
        try:
            db.execute('CREATE TABLE IF NOT EXISTS quota_events (bucket TEXT, subject TEXT, stamp REAL)')
            db.execute('CREATE INDEX IF NOT EXISTS quota_subject ON quota_events(bucket,subject,stamp)')
            return db
        except Exception:
            db.close()
            raise

    def reset(self):
        # Offline/test maintenance only, never an HTTP endpoint.
        with self._connection() as db:
            db.execute('DELETE FROM quota_events WHERE bucket IN (?,?)', (self.name, self.name + ':workspace'))
        db.close()

    def check_rate_limit(self, request):
        import hashlib
        import sqlite3
        from app.core.identity import Member, owner_context
        owner = owner_context.get()
        if isinstance(owner, Member):
            # One member cannot use up the workspace's share alone, and many members share one larger limit.
            quotas = [(self.name, 'user:' + owner.user_id, self.requests_per_window),
                      (self.name + ':workspace', 'workspace:' + owner.workspace_id, self.requests_per_window * WORKSPACE_MULTIPLE)]
        else:
            subject = ('user:' + owner) if isinstance(owner, str) and owner and owner != 'legacy' else 'peer:' + (request.client.host if request.client else 'unknown')
            quotas = [(self.name, subject, self.requests_per_window)]
        quotas = [(bucket, hashlib.sha256(subject.encode()).hexdigest(), limit) for bucket, subject, limit in quotas]
        now = time.time()
        db = None
        try:
            db = self._connection()
            with db:
                db.execute('BEGIN IMMEDIATE')
                db.execute('DELETE FROM quota_events WHERE stamp<=?', (now-self.window_seconds,))
                for bucket, subject, limit in quotas:
                    count, oldest = db.execute('SELECT COUNT(*),MIN(stamp) FROM quota_events WHERE bucket=? AND subject=?', (bucket,subject)).fetchone()
                    if count >= limit:
                        return False, max(1, int(self.window_seconds - (now-oldest)) + 1)
                if db.execute('SELECT COUNT(*) FROM quota_events').fetchone()[0] >= MAX_QUOTA_EVENTS * len(quotas):
                    return False, self.window_seconds
                db.executemany('INSERT INTO quota_events VALUES (?,?,?)', [(bucket, subject, now) for bucket, subject, _ in quotas])
            return True, 0
        except sqlite3.Error:
            raise HTTPException(503, 'Request quota storage is unavailable. Please retry.') from None
        finally:
            if db is not None:
                db.close()


upload_rate_limiter = PersistentRateLimiter('upload', 15)
chat_rate_limiter = PersistentRateLimiter('chat', 45)


async def rate_limit_upload_dependency(request: Request) -> None:
    import asyncio
    allowed, retry_after = await asyncio.to_thread(upload_rate_limiter.check_rate_limit, request)
    if not allowed:
        raise HTTPException(429, 'Too many uploads in a short time. Try again in a minute.', headers={'Retry-After':str(retry_after)})


async def rate_limit_chat_dependency(request: Request) -> None:
    import asyncio
    allowed, retry_after = await asyncio.to_thread(chat_rate_limiter.check_rate_limit, request)
    if not allowed:
        raise HTTPException(429, 'Too many questions in a short time. Try again in a minute.', headers={'Retry-After':str(retry_after)})
