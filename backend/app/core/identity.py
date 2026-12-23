"""Server-derived private-corpus identity. A missing scope is an error, never unrestricted access."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import hashlib
import json
import re
import secrets
import time
from app.core.config import settings

owner_context = ContextVar('corpus_owner', default=None)


class _SystemScope:
    """All-corpus access for startup recovery and offline migration. Not a string, so no owner ID can equal it."""
    def __repr__(self):
        return '<system scope>'


SYSTEM_SCOPE = _SystemScope()


@dataclass(frozen=True)
class Member:
    """One person acting in one workspace. Created only from a verified session and stored membership."""
    workspace_id: str
    user_id: str
    role: str


class MissingScopeError(RuntimeError):
    def __init__(self):
        super().__init__('Document access requires an owner or an explicit system scope.')


def require_scope():
    """Return the current owner ID, Member or SYSTEM_SCOPE; unset or empty scopes fail closed."""
    scope = owner_context.get()
    if scope is SYSTEM_SCOPE or isinstance(scope, Member) or (isinstance(scope, str) and scope):
        return scope
    raise MissingScopeError()


def current_member():
    scope = require_scope()
    if not isinstance(scope, Member):
        raise MissingScopeError()
    return scope


@contextmanager
def _scope(value):
    token = owner_context.set(value)
    try:
        yield
    finally:
        owner_context.reset(token)


def system_scope():
    """Never use while serving a request."""
    return _scope(SYSTEM_SCOPE)


def owner_scope(owner):
    """Act as one owner or member outside HTTP requests, for example in offline evaluation."""
    if not isinstance(owner, Member) and (not isinstance(owner, str) or not owner):
        raise MissingScopeError()
    return _scope(owner)


def credentials(configuration=None):
    raw = (configuration or settings).USER_CREDENTIALS.get_secret_value()
    if not raw.strip():
        return {}
    if len(raw) > 131072:
        raise RuntimeError('Invalid USER_CREDENTIALS configuration.')
    try:
        def unique(pairs):
            result = {}
            for key,value in pairs:
                if key in result:
                    raise ValueError()
                result[key] = value
            return result
        records = json.loads(raw,object_pairs_hook=unique)
        if not isinstance(records,dict) or not records or len(records) > 256:
            raise ValueError()
        for owner, record in records.items():
            if (not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',owner) or owner == 'legacy'
                    or not isinstance(record,dict) or set(record) != {'token_sha256','expires_at'}
                    or not isinstance(record['token_sha256'],str)
                    or not re.fullmatch(r'[a-f0-9]{64}',record['token_sha256'])
                    or type(record['expires_at']) is not int or record['expires_at'] <= 0):
                raise ValueError()
        if len({r['token_sha256'] for r in records.values()}) != len(records):
            raise ValueError()
        return records
    except Exception:
        raise RuntimeError('Invalid USER_CREDENTIALS configuration.') from None


def resolve_owner(supplied):
    records = credentials()
    if not records:
        return None
    digest = hashlib.sha256(supplied.encode('utf-8')).hexdigest()
    matched = None
    for owner, record in records.items():
        if secrets.compare_digest(digest,record['token_sha256']) and record['expires_at'] > time.time():
            matched = owner
    return matched

def prepare_ownership(repository):
    if repository.accounts:
        return  # The repository already verified that every document has a workspace.
    with system_scope():
        _prepare_ownership(repository)


def _prepare_ownership(repository):
    records = credentials()
    owners = repository.owners()
    if records and 'legacy' in owners:
        if settings.LEGACY_OWNER_ID not in records:
            raise RuntimeError('Set LEGACY_OWNER_ID to a configured user before migrating existing documents.')
        repository.assign_legacy(settings.LEGACY_OWNER_ID)
    if not records and owners - {'legacy'}:
        raise RuntimeError('Private corpora require USER_CREDENTIALS; shared-token downgrade is disabled.')
