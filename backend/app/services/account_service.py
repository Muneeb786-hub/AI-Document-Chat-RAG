"""Accounts, sessions and one-time links in the metadata database. Raw tokens are never stored."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
from pathlib import Path
import secrets
import sqlite3
import time

from fastapi import HTTPException

from app.core import passwords
from app.core.account_schema import ACCOUNT_SCHEMA, hash_token, normalize_email

IDLE_SECONDS = 8 * 3600
ABSOLUTE_SECONDS = 7 * 86400
TOUCH_SECONDS = 60
MAX_SESSIONS_PER_USER = 20
FAILURE_WINDOW_SECONDS = 15 * 60
MAX_ACCOUNT_FAILURES = 10
MAX_ADDRESS_FAILURES = 50
INVALID_SIGN_IN = 'The email or password is incorrect.'
INVALID_LINK = 'This link is invalid, expired or already used. Ask for a new one.'


def clean_name(value, label):
    name = ' '.join(value.split())
    if not 1 <= len(name) <= 80 or not name.isprintable():
        raise HTTPException(422, f'{label} must have 1 to 80 characters.')
    return name


@dataclass(frozen=True)
class Session:
    token_hash: str
    user_id: str
    email: str
    display_name: str


class SignInThrottle:
    """Counts attempts before checking a password, so parallel guesses cannot slip past the limit."""

    def __init__(self, database_path):
        self.database_path = Path(database_path)

    @contextmanager
    def _connection(self):
        try:
            db = sqlite3.connect(self.database_path, timeout=5, isolation_level=None)
        except sqlite3.Error:
            raise HTTPException(503, 'Sign-in is unavailable. Please retry.') from None
        try:
            db.execute('CREATE TABLE IF NOT EXISTS sign_in_attempts (account TEXT, address TEXT, stamp REAL)')
            db.execute('CREATE INDEX IF NOT EXISTS sign_in_account ON sign_in_attempts(account,stamp)')
            db.execute('CREATE INDEX IF NOT EXISTS sign_in_address ON sign_in_attempts(address,stamp)')
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.execute('COMMIT')
        except sqlite3.Error:
            raise HTTPException(503, 'Sign-in is unavailable. Please retry.') from None
        finally:
            db.close()  # An open transaction rolls back.

    @staticmethod
    def _key(kind, value):
        return hashlib.sha256(f'{kind}:{value}'.encode()).hexdigest()

    def attempt(self, account, address):
        now = time.time()
        keys = self._key('account', account), self._key('address', address)
        with self._connection() as db:
            db.execute('DELETE FROM sign_in_attempts WHERE stamp<=?', (now - FAILURE_WINDOW_SECONDS,))
            retry = 0
            for column, key, limit in zip(('account', 'address'), keys, (MAX_ACCOUNT_FAILURES, MAX_ADDRESS_FAILURES)):
                stamps = db.execute(f'SELECT stamp FROM sign_in_attempts WHERE {column}=? ORDER BY stamp DESC LIMIT ?', (key, limit)).fetchall()
                if len(stamps) >= limit:
                    retry = max(retry, int(stamps[-1][0] + FAILURE_WINDOW_SECONDS - now) + 1)
            if not retry:
                db.execute('INSERT INTO sign_in_attempts VALUES (?,?,?)', (*keys, now))
        if retry:
            raise HTTPException(429, 'Too many sign-in attempts. Please try again later.', headers={'Retry-After': str(retry)})

    def succeeded(self, account):
        with self._connection() as db:
            db.execute('DELETE FROM sign_in_attempts WHERE account=?', (self._key('account', account),))


class AccountService:
    def __init__(self, database_path, throttle_path=None):
        self.database_path = Path(database_path)
        self.throttle = SignInThrottle(throttle_path or self.database_path.with_name('sign_in_limits.sqlite3'))

    @contextmanager
    def connection(self, *, write=True):
        """One transaction, write-locked unless it only reads. Exceptions roll it back."""
        db = None
        try:
            db = sqlite3.connect(self.database_path.resolve().as_uri() + '?mode=rw', uri=True, timeout=10, isolation_level=None)
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA synchronous=FULL')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            if db.execute('PRAGMA user_version').fetchone()[0] != ACCOUNT_SCHEMA:
                raise HTTPException(503, 'Accounts are not set up for this workspace.')
            yield db
            db.execute('COMMIT')
        except sqlite3.Error:
            raise HTTPException(503, 'Account storage is unavailable. Please retry.') from None
        finally:
            if db is not None:
                db.close()

    @staticmethod
    def audit(db, action, *, actor=None, subject=None, workspace=None, role=None):
        db.execute('INSERT INTO audit_events (occurred_at,action,actor_user_id,subject_user_id,workspace_id,role) VALUES (?,?,?,?,?,?)',
                   (int(time.time()), action, actor, subject, workspace, role))

    @staticmethod
    def _expire(db, now):
        db.execute('DELETE FROM sessions WHERE expires_at<=? OR last_used_at<=? OR revoked_at IS NOT NULL', (now, now - IDLE_SECONDS))

    @staticmethod
    def _open_session(db, user_id, now):
        # Keep the newest sessions; an old forgotten browser is signed out first.
        db.execute("""DELETE FROM sessions WHERE user_id=? AND token_hash NOT IN
            (SELECT token_hash FROM sessions WHERE user_id=? ORDER BY last_used_at DESC,created_at DESC LIMIT ?)""",
            (user_id, user_id, MAX_SESSIONS_PER_USER - 1))
        token = secrets.token_urlsafe(32)
        db.execute('INSERT INTO sessions VALUES (?,?,?,?,?,NULL)', (hash_token(token), user_id, now, now, now + ABSOLUTE_SECONDS))
        return token

    def _password_row(self, email):
        with self.connection(write=False) as db:
            return db.execute("SELECT id,password_hash FROM users WHERE email=? AND status='active'", (email,)).fetchone()

    async def sign_in(self, email, password, address):
        from asyncio import to_thread
        try:
            email = normalize_email(email)
        except ValueError:
            raise HTTPException(422, 'Enter a valid email address.') from None
        await to_thread(self.throttle.attempt, email, address)
        user = await to_thread(self._password_row, email)
        if not await passwords.run(passwords.verify_password, password, user['password_hash'] if user else None):
            raise HTTPException(401, INVALID_SIGN_IN)
        token = await to_thread(self._start_session, user['id'], user['password_hash'])
        await to_thread(self.throttle.succeeded, email)
        return token

    def _start_session(self, user_id, verified_hash):
        now = int(time.time())
        with self.connection() as db:
            self._expire(db, now)
            # The account may have been disabled, or its password changed, while the hash was running.
            if not db.execute("SELECT 1 FROM users WHERE id=? AND status='active' AND password_hash=?", (user_id, verified_hash)).fetchone():
                raise HTTPException(401, INVALID_SIGN_IN)
            token = self._open_session(db, user_id, now)
            self.audit(db, 'signed_in', actor=user_id, subject=user_id)
        return token

    def session(self, token):
        """The live session for a cookie, or None. Checked against the database on every request."""
        if not token or len(token) > 128:
            return None
        now, hashed = int(time.time()), hash_token(token)
        with self.connection(write=False) as db:
            row = db.execute("""SELECT s.last_used_at,u.id,u.email,u.display_name FROM sessions s JOIN users u ON u.id=s.user_id
                WHERE s.token_hash=? AND s.revoked_at IS NULL AND s.expires_at>? AND s.last_used_at>? AND u.status='active'""",
                (hashed, now, now - IDLE_SECONDS)).fetchone()
        if row is None:
            return None
        if row['last_used_at'] <= now - TOUCH_SECONDS:
            with self.connection() as db:
                db.execute('UPDATE sessions SET last_used_at=? WHERE token_hash=?', (now, hashed))
        return Session(hashed, row['id'], row['email'], row['display_name'])

    def sign_out(self, session):
        with self.connection() as db:
            if db.execute('DELETE FROM sessions WHERE token_hash=?', (session.token_hash,)).rowcount:
                self.audit(db, 'signed_out', actor=session.user_id, subject=session.user_id)

    @staticmethod
    def _live_link(db, token, purpose, now):
        return db.execute("""SELECT l.*,u.id AS user_id,u.status AS user_status FROM one_time_links l LEFT JOIN users u ON u.email=l.email
            WHERE l.token_hash=? AND l.used_at IS NULL AND l.expires_at>? AND l.purpose=?""",
            (hash_token(token), now, purpose)).fetchone()

    @staticmethod
    def _usable(link, purpose):
        return link is not None and link['user_status'] == {'activation': 'invited', 'password_reset': 'active'}[purpose]

    def _link_email(self, token, purpose):
        with self.connection(write=False) as db:
            link = self._live_link(db, token, purpose, int(time.time()))
        if not self._usable(link, purpose):
            raise HTTPException(400, INVALID_LINK)
        return link['email']

    async def set_password_from_link(self, token, password, purpose):
        """Use an activation or reset link once. The person then signs in with the new password."""
        from asyncio import to_thread
        email = await to_thread(self._link_email, token, purpose)
        passwords.check_new_password(password, email)
        hashed = await passwords.run(passwords.hash_password, password)
        await to_thread(self._finish_link, token, hashed, purpose)
        await to_thread(self.throttle.succeeded, email)

    def _finish_link(self, token, hashed, purpose):
        now = int(time.time())
        with self.connection() as db:
            link = self._live_link(db, token, purpose, now)
            if not self._usable(link, purpose):
                raise HTTPException(400, INVALID_LINK)
            user = link['user_id']
            db.execute('UPDATE one_time_links SET used_at=? WHERE token_hash=?', (now, link['token_hash']))
            db.execute("UPDATE users SET password_hash=?,status='active',updated_at=? WHERE id=?", (hashed, now, user))
            db.execute('DELETE FROM sessions WHERE user_id=?', (user,))
            db.execute("DELETE FROM one_time_links WHERE email=? AND used_at IS NULL AND purpose IN ('activation','password_reset')", (link['email'],))
            self.audit(db, 'account_activated' if purpose == 'activation' else 'password_reset', actor=user, subject=user)

    async def change_password(self, session, current, new, address):
        """Replace the password, end every session, and return a fresh one for this browser."""
        from asyncio import to_thread
        passwords.check_new_password(new, session.email)
        await to_thread(self.throttle.attempt, session.email, address)
        user = await to_thread(self._password_row, session.email)
        if user is None or not await passwords.run(passwords.verify_password, current, user['password_hash']):
            raise HTTPException(400, 'The current password is incorrect.')
        hashed = await passwords.run(passwords.hash_password, new)
        token = await to_thread(self._finish_change, session, user['password_hash'], hashed)
        await to_thread(self.throttle.succeeded, session.email)
        return token

    def _finish_change(self, session, verified_hash, hashed):
        now = int(time.time())
        with self.connection() as db:
            if not db.execute('SELECT 1 FROM sessions WHERE token_hash=?', (session.token_hash,)).fetchone() or not db.execute(
                    "UPDATE users SET password_hash=?,updated_at=? WHERE id=? AND status='active' AND password_hash=?",
                    (hashed, now, session.user_id, verified_hash)).rowcount:
                raise HTTPException(409, 'Your account changed during the request. Sign in again.')
            db.execute('DELETE FROM sessions WHERE user_id=?', (session.user_id,))
            db.execute("DELETE FROM one_time_links WHERE email=? AND used_at IS NULL AND purpose='password_reset'", (session.email,))
            self.audit(db, 'password_changed', actor=session.user_id, subject=session.user_id)
            return self._open_session(db, session.user_id, now)


def database_path():
    """Read per call so importing the application never touches account storage."""
    from app.core.config import settings
    return Path(settings.CHROMA_PERSIST_DIRECTORY) / 'documents.sqlite3'


def account_service():
    return AccountService(database_path())
