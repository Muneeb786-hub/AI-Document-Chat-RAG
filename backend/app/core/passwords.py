"""Password hashing with bounded memory: each scrypt hash uses 32 MiB, and at most two run at once."""
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import secrets
import threading
import unicodedata

from fastapi import HTTPException

COST, BLOCK, PARALLEL = 2 ** 15, 8, 3
MIN_LENGTH, MAX_LENGTH = 15, 128
MAX_WAITING = 32
_workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix='password')
_slots = threading.BoundedSemaphore(MAX_WAITING)


def _derive(password, salt, cost, block, parallel):
    # The same password can be typed as different code points on different devices.
    data = unicodedata.normalize('NFKC', password).encode('utf-8')
    return hashlib.scrypt(data, salt=salt, n=cost, r=block, p=parallel, maxmem=64 * 1024 * 1024, dklen=32)


def hash_password(password):
    salt = secrets.token_bytes(16)
    encoded = (base64.b64encode(value).decode() for value in (salt, _derive(password, salt, COST, BLOCK, PARALLEL)))
    return '$'.join(('scrypt', str(COST), str(BLOCK), str(PARALLEL), *encoded))


# Unknown emails are checked against this, so they take as long as a wrong password.
_UNKNOWN = '$'.join(('scrypt', str(COST), str(BLOCK), str(PARALLEL), base64.b64encode(bytes(16)).decode(), base64.b64encode(bytes(32)).decode()))


def verify_password(password, stored):
    _, cost, block, parallel, salt, expected = (stored or _UNKNOWN).split('$')
    actual = _derive(password, base64.b64decode(salt), int(cost), int(block), int(parallel))
    return hmac.compare_digest(actual, base64.b64decode(expected)) and stored is not None


def check_new_password(password, email):
    """Length is the main defence without a second factor; also refuse the most guessable choices."""
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        raise HTTPException(422, f'Use a password of {MIN_LENGTH} to {MAX_LENGTH} characters.')
    lowered = password.casefold()
    if len(set(lowered)) < 5 or email in lowered or lowered in (email.split('@')[0] * MAX_LENGTH):
        raise HTTPException(422, 'That password is too easy to guess. Try several unrelated words.')


async def run(function, *arguments):
    """Queue a hash off the event loop; refuse instead of building an unbounded queue."""
    if not _slots.acquire(blocking=False):
        raise HTTPException(503, 'Sign-in is busy. Please retry shortly.', headers={'Retry-After': '2'})
    try:
        future = _workers.submit(function, *arguments)
    except BaseException:
        _slots.release()
        raise
    # The slot is held until the hash itself ends, even if the client disconnects first.
    future.add_done_callback(lambda _: _slots.release())
    return await asyncio.wrap_future(future)
