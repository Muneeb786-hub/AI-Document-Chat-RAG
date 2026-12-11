"""Server-derived private-corpus identity. None is reserved for offline startup recovery."""
from contextvars import ContextVar
import hashlib
import json
import re
import secrets
import time
from app.core.config import settings

owner_context = ContextVar('corpus_owner', default=None)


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
    records = credentials()
    owners = repository.owners()
    if records and 'legacy' in owners:
        if settings.LEGACY_OWNER_ID not in records:
            raise RuntimeError('Set LEGACY_OWNER_ID to a configured user before migrating existing documents.')
        repository.assign_legacy(settings.LEGACY_OWNER_ID)
    if not records and owners - {'legacy'}:
        raise RuntimeError('Private corpora require USER_CREDENTIALS; shared-token downgrade is disabled.')
