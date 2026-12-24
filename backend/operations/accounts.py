"""Offline move from token access to accounts. Explicit paths; no provider calls and no application startup."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import sys
import tempfile
import time
from urllib.parse import urlsplit
import uuid

from app.core.account_schema import (ACCOUNT_SCHEMA, ACCOUNT_TABLES, CONVERSATION_TABLES, DOCUMENT_TABLES, FIRST_ACCOUNT_SCHEMA, PLAN_TABLES, QUESTION_TABLES, TOKEN_SCHEMA,
                                     hash_token, normalize_email)
from app.core.storage_privacy import private_directory
from app.core.workspace_lock import WorkspaceLock

DATABASE = 'documents.sqlite3'
LINK_LIFETIME_SECONDS = 72 * 3600
DOCUMENT_COLUMNS = 'id,status,index_name,payload,cleanup_pending,updated_at'


@contextmanager
def _connect(path, *, read_only=False):
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        db.execute('PRAGMA synchronous=FULL')
        if read_only:
            db.execute('PRAGMA query_only=ON')
        yield db
    finally:
        db.close()


def load_mapping(path):
    path = Path(path)
    if os.name == 'posix' and path.stat().st_mode & 0o077:
        raise ValueError('The mapping file contains email addresses. Make it private first: chmod 600')

    def unique(pairs):
        if len({key for key, _ in pairs}) != len(pairs):
            raise ValueError('The mapping file lists an owner more than once')
        return dict(pairs)
    return normalize_mapping(json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique))


def normalize_mapping(mapping):
    if not isinstance(mapping, dict) or not mapping or not all(isinstance(k, str) and k for k in mapping):
        raise ValueError('The mapping must be a JSON object of owner IDs to email addresses')
    result = {owner: normalize_email(email) for owner, email in mapping.items()}
    if len(set(result.values())) != len(result):
        raise ValueError('Two owners map to the same email address')
    return result


def _require_token_schema(db):
    version = db.execute('PRAGMA user_version').fetchone()[0]
    if FIRST_ACCOUNT_SCHEMA <= version <= ACCOUNT_SCHEMA:
        raise ValueError('This workspace already uses accounts')
    if version != TOKEN_SCHEMA:
        raise ValueError('Start the current release once before migrating, so its metadata schema is up to date')


def _digests(db, owner_column, owner_of=lambda value: value):
    """Per-owner counts and content digests, comparable before and after ownership is rewritten."""
    result = {}
    queries = {
        'documents': f'SELECT {owner_column},{DOCUMENT_COLUMNS} FROM documents ORDER BY id',
        'feedback': f'SELECT {owner_column},message_id,answer_sha256,rating,updated_at FROM feedback ORDER BY message_id',
        'feedback_sources': f'SELECT {owner_column},message_id,doc_id FROM feedback_sources ORDER BY message_id,doc_id',
    }
    for table, query in queries.items():
        for owner, *row in db.execute(query):
            entry = result.setdefault((owner_of(owner), table), [0, hashlib.sha256()])
            entry[0] += 1
            entry[1].update(json.dumps(row).encode())
    return {key: (count, digest.hexdigest()) for key, (count, digest) in result.items()}


def _token_contents(db):
    _require_token_schema(db)
    return _digests(db, 'owner_id')


def _full_contents(db):
    """A digest of every table and row, for changes that must keep all of them."""
    digest = hashlib.sha256()
    for statement in db.iterdump():
        digest.update(statement.encode() + b'\0')
    return db.execute('PRAGMA user_version').fetchone()[0], digest.hexdigest()


def _plan(db, mapping):
    _require_token_schema(db)
    before = _digests(db, 'owner_id')
    unmapped = sorted({owner for owner, _ in before} - set(mapping))
    if unmapped:
        raise ValueError('No email address for owner: ' + ', '.join(unmapped))
    people = []
    for owner, email in sorted(mapping.items()):
        name = email.split('@')[0]
        statuses = dict(db.execute('SELECT status,COUNT(*) FROM documents WHERE owner_id=? GROUP BY status', (owner,)))
        people.append({
            'owner': owner, 'email': email, 'display_name': name,
            'workspace': 'Shared documents' if owner == 'legacy' else f'{name} workspace',
            'documents': sum(count for status, count in statuses.items() if status != 'deleted'),
            'deletion_records': statuses.get('deleted', 0),
            'feedback': before.get((owner, 'feedback'), (0,))[0],
        })
    return people, before


def _database(vectors):
    path = Path(vectors) / DATABASE
    if not path.is_file():
        raise ValueError('No document metadata found in the vectors directory')
    return path


def preview(vectors, mapping):
    """Report what a migration would create. Nothing is written to the database."""
    path, mapping = _database(vectors), normalize_mapping(mapping)
    with WorkspaceLock(vectors), _connect(path, read_only=True) as db:
        return _plan(db, mapping)[0]


def _verify_snapshot(snapshot, current, read):
    """Rollback depends on this snapshot, so it must be intact and hold exactly the data being changed."""
    from operations.snapshot import inventory
    snapshot = Path(snapshot)
    actual = inventory(snapshot)
    actual.pop('manifest.json', None)
    actual.pop('manifest.json.sig', None)
    if json.loads((snapshot / 'manifest.json').read_text()).get('files') != actual:
        raise ValueError('Snapshot integrity validation failed')
    with tempfile.TemporaryDirectory() as temporary:
        copy_database(snapshot / 'vectors', temporary)
        with _connect(_database(temporary), read_only=True) as db:
            if read(db) != current:
                raise ValueError('The snapshot does not match this workspace. Take a new snapshot with the backend stopped')


def copy_database(source, destination):
    """Copy the metadata database with its write-ahead files, which may hold committed rows."""
    for suffix in ('', '-wal', '-shm'):
        path = Path(source) / (DATABASE + suffix)
        if path.is_file():
            shutil.copy2(path, Path(destination) / path.name)


def _issue_link(db, purpose, email, user_id, now):
    token = secrets.token_urlsafe(32)
    db.execute('INSERT INTO one_time_links (token_hash,purpose,email,created_at,expires_at) VALUES (?,?,?,?,?)',
               (hash_token(token), purpose, email, now, now + LINK_LIFETIME_SECONDS))
    db.execute('INSERT INTO audit_events (occurred_at,action,subject_user_id) VALUES (?,?,?)',
               (now, f'{purpose}_link_created', user_id))
    return token


def _apply(db, people, before, now, base):
    """Runs inside the caller's transaction. Returns one activation token per email address."""
    for table in ('documents', 'feedback', 'feedback_sources'):
        db.execute(f'ALTER TABLE {table} RENAME TO old_{table}')
    for index in ('documents_status', 'documents_owner', 'feedback_document', 'feedback_expiry'):
        db.execute(f'DROP INDEX IF EXISTS {index}')
    for statement in ACCOUNT_TABLES + DOCUMENT_TABLES + CONVERSATION_TABLES + QUESTION_TABLES + PLAN_TABLES:
        db.execute(statement)
    tokens, owners = {}, {}
    for person in people:
        user, workspace, owner = str(uuid.uuid4()), str(uuid.uuid4()), person['owner']
        owners[workspace] = owner
        db.execute("INSERT INTO users (id,email,display_name,status,created_at,updated_at) VALUES (?,?,?,'invited',?,?)",
                   (user, person['email'], person['display_name'], now, now))
        db.execute("INSERT INTO workspaces VALUES (?,?,'active',?)", (workspace, person['workspace'], now))
        db.execute('INSERT INTO workspace_plans (workspace_id,base) VALUES (?,?)', (workspace, base))
        db.execute("INSERT INTO memberships VALUES (?,?,'admin',?)", (workspace, user, now))
        db.execute('INSERT INTO audit_events (occurred_at,action,subject_user_id,workspace_id,role) VALUES (?,?,?,?,?)',
                   (now, 'workspace_migrated', user, workspace, 'admin'))
        db.execute(f'INSERT INTO documents SELECT {DOCUMENT_COLUMNS},?,? FROM old_documents WHERE owner_id=?', (workspace, user, owner))
        db.execute('INSERT INTO feedback SELECT ?,?,message_id,answer_sha256,rating,updated_at FROM old_feedback WHERE owner_id=?', (workspace, user, owner))
        db.execute('INSERT INTO feedback_sources SELECT ?,?,message_id,doc_id FROM old_feedback_sources WHERE owner_id=?', (workspace, user, owner))
        tokens[person['email']] = _issue_link(db, 'activation', person['email'], user, now)
    if _digests(db, 'workspace_id', owners.get) != before or db.execute('PRAGMA foreign_key_check').fetchone():
        raise RuntimeError('Migrated records do not match the originals; nothing was changed')
    for table in ('documents', 'feedback', 'feedback_sources'):
        db.execute(f'DROP TABLE old_{table}')
    db.execute(f'PRAGMA user_version={ACCOUNT_SCHEMA}')
    return tokens


def _app_url(value):
    parts = urlsplit(value)
    if (parts.scheme not in ('http', 'https') or not parts.hostname or parts.query or parts.fragment or parts.username
            or (parts.scheme == 'http' and parts.hostname not in ('localhost', '127.0.0.1', '::1'))):
        raise ValueError('The application URL must use https, or http on this computer')
    return value.rstrip('/')


def _write_links(path, app_url, tokens, page='activate'):
    # The fragment keeps tokens out of server and proxy logs.
    content = ''.join(f'{email}\t{app_url}/{page}#token={token}\n' for email, token in tokens.items())
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())


def _migrate(vectors, mapping, links_output, app_url, check, new=False, base='original'):
    vectors, links_output, app_url = Path(vectors).resolve(), Path(links_output).resolve(), _app_url(app_url)
    path, mapping = vectors / DATABASE if new else _database(vectors), normalize_mapping(mapping)
    if links_output.is_relative_to(vectors):
        raise ValueError('Write activation links outside application storage')
    if links_output.exists():
        raise ValueError('The activation links file already exists')
    written = False
    with WorkspaceLock(vectors), _connect(path) as db:
        if new:
            db.execute('PRAGMA journal_mode=WAL')
        db.execute('BEGIN IMMEDIATE')
        try:
            if new:
                _create_empty_tables(db)
            check(_token_contents(db))
            people, before = _plan(db, mapping)
            tokens = _apply(db, people, before, int(time.time()), base)
            # Links are saved before the commit: a committed migration always has its links.
            _write_links(links_output, app_url, tokens)
            written = True
            db.execute('COMMIT')
        except BaseException:
            if db.in_transaction:
                db.execute('ROLLBACK')
            if written:
                links_output.unlink(missing_ok=True)
            raise
    return people


def migrate(vectors, mapping, snapshot, links_output, app_url):
    if Path(links_output).resolve().is_relative_to(Path(snapshot).resolve()):
        raise ValueError('Write activation links outside the snapshot')
    return _migrate(vectors, mapping, links_output, app_url, lambda current: _verify_snapshot(snapshot, current, _token_contents))


def upgrade(vectors, snapshot):
    """Add the tables that this release needs to a workspace that already uses accounts. Existing rows stay as they are."""
    with WorkspaceLock(vectors), _connect(_database(vectors)) as db:
        db.execute('BEGIN IMMEDIATE')
        try:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version == ACCOUNT_SCHEMA:
                raise ValueError('This workspace is already up to date')
            if not FIRST_ACCOUNT_SCHEMA <= version < ACCOUNT_SCHEMA:
                raise ValueError('This workspace does not use accounts')
            _verify_snapshot(snapshot, _full_contents(db), _full_contents)
            for step, action, tables in ((4, 'conversations_enabled', CONVERSATION_TABLES), (5, 'question_limits_enabled', QUESTION_TABLES),
                                          (6, 'plans_enabled', PLAN_TABLES)):
                if version < step:
                    for statement in tables:
                        db.execute(statement)
                    db.execute('INSERT INTO audit_events (occurred_at,action) VALUES (?,?)', (int(time.time()), action))
            # Every workspace from before plans keeps the limits it has now.
            db.execute("INSERT INTO workspace_plans (workspace_id,base) SELECT id,'original' FROM workspaces")
            db.execute(f'PRAGMA user_version={ACCOUNT_SCHEMA}')
            db.execute('COMMIT')
        except BaseException:
            if db.in_transaction:
                db.execute('ROLLBACK')
            raise


def create_first_admin(vectors, emails, links_output, app_url):
    """Set up accounts on an installation that holds no documents. Each person gets a workspace of their own."""
    def require_empty(current):
        if current:
            raise ValueError('This workspace already holds documents. Use migrate instead')
    vectors = private_directory(vectors)
    first, *others = [emails] if isinstance(emails, str) else emails
    mapping = {'legacy': first} | {f'admin-{number}': email for number, email in enumerate(others, 2)}
    return _migrate(vectors, mapping, links_output, app_url, require_empty, new=not (vectors / DATABASE).exists(), base='free')


def _create_empty_tables(db):
    """Minimal schema 2 tables, replaced in the same transaction, so setup and migration share one tested path."""
    db.execute('CREATE TABLE documents (id,status,index_name,payload,cleanup_pending,updated_at,owner_id)')
    db.execute('CREATE TABLE feedback (owner_id,message_id,answer_sha256,rating,updated_at)')
    db.execute('CREATE TABLE feedback_sources (owner_id,message_id,doc_id)')
    db.execute(f'PRAGMA user_version={TOKEN_SCHEMA}')


@contextmanager
def _accounts_transaction(vectors):
    """A short transaction that is safe beside a running backend; SQLite serializes the two writers."""
    with _connect(_database(vectors)) as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('BEGIN IMMEDIATE')
        if not FIRST_ACCOUNT_SCHEMA <= db.execute('PRAGMA user_version').fetchone()[0] <= ACCOUNT_SCHEMA:
            raise ValueError('This workspace does not use accounts')
        yield db
        db.execute('COMMIT')


def _user(db, email):
    row = db.execute('SELECT id,status,password_hash FROM users WHERE email=?', (normalize_email(email),)).fetchone()
    if row is None:
        raise ValueError('No account uses that email address')
    return row


def access_link(vectors, email, links_output, app_url):
    """Replace a person's unused link: activation if they never set a password, otherwise a password reset."""
    vectors, links_output, app_url = Path(vectors).resolve(), Path(links_output).resolve(), _app_url(app_url)
    if links_output.is_relative_to(vectors):
        raise ValueError('Write links outside application storage')
    written = False
    try:
        with _accounts_transaction(vectors) as db:
            user, status, _ = _user(db, email)
            if status == 'disabled':
                raise ValueError('That account is disabled. Enable it first')
            purpose, page = ('activation', 'activate') if status == 'invited' else ('password_reset', 'reset-password')
            db.execute("DELETE FROM one_time_links WHERE email=? AND used_at IS NULL AND purpose IN ('activation','password_reset')",
                       (normalize_email(email),))
            token = _issue_link(db, purpose, normalize_email(email), user, int(time.time()))
            _write_links(links_output, app_url, {normalize_email(email): token}, page)
            written = True
    except BaseException:
        if written:
            links_output.unlink(missing_ok=True)
        raise
    return purpose


def set_enabled(vectors, email, enabled):
    """Disabling ends the person's sessions and links at once, in every workspace."""
    with _accounts_transaction(vectors) as db:
        user, _, password = _user(db, email)
        now = int(time.time())
        status = 'disabled' if not enabled else 'active' if password else 'invited'
        db.execute('UPDATE users SET status=?,updated_at=? WHERE id=?', (status, now, user))
        if not enabled:
            db.execute('DELETE FROM sessions WHERE user_id=?', (user,))
            db.execute("DELETE FROM one_time_links WHERE email=? AND used_at IS NULL", (normalize_email(email),))
        db.execute('INSERT INTO audit_events (occurred_at,action,subject_user_id) VALUES (?,?,?)',
                   (now, 'account_enabled' if enabled else 'account_disabled', user))
    return status


def clear_restored_access(directory):
    """End every session and unused link in a restored database, and return its members for review.

    A backup can bring back people who were removed after it was taken. Databases without accounts are untouched.
    """
    with _connect(_database(directory), read_only=True) as db:
        if not FIRST_ACCOUNT_SCHEMA <= db.execute('PRAGMA user_version').fetchone()[0] <= ACCOUNT_SCHEMA:
            return None
    with _connect(_database(directory)) as db:
        db.execute('PRAGMA secure_delete=ON')
        db.execute('BEGIN IMMEDIATE')
        db.execute('DELETE FROM sessions')
        db.execute('DELETE FROM one_time_links WHERE used_at IS NULL')
        db.execute("INSERT INTO audit_events (occurred_at,action) VALUES (?,'backup_restored')", (int(time.time()),))
        db.execute('COMMIT')
        if db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]:
            raise RuntimeError('Restored metadata could not be finalized')
        return [dict(zip(('workspace', 'email', 'role', 'status'), row)) for row in db.execute(
            """SELECT w.name,u.email,m.role,u.status FROM memberships m JOIN users u ON u.id=m.user_id
               JOIN workspaces w ON w.id=m.workspace_id ORDER BY w.name,w.id,u.email""")]


def main(arguments=None):
    parser = argparse.ArgumentParser(description='Offline accounts setup. Stop the backend first; use exact live/demo namespace paths.')
    commands = parser.add_subparsers(dest='command', required=True)
    for name, text in (('preview', 'Show what migrate would create'), ('migrate', 'Move existing documents to accounts'),
                       ('create-admin', 'Set up accounts on an empty installation')):
        command = commands.add_parser(name, help=text)
        command.add_argument('--vectors', required=True, type=Path)
        if name == 'create-admin':
            command.add_argument('--email', required=True, action='append', help='Repeat for more people, each with a separate workspace')
        else:
            command.add_argument('--mapping', required=True, type=Path, help='Private JSON file of owner IDs to email addresses')
        if name == 'migrate':
            command.add_argument('--snapshot', required=True, type=Path, help='Snapshot taken after the backend stopped')
        if name != 'preview':
            command.add_argument('--links-output', required=True, type=Path)
            command.add_argument('--app-url', required=True)
    command = commands.add_parser('upgrade', help='Update a workspace that already uses accounts to this release')
    command.add_argument('--vectors', required=True, type=Path)
    command.add_argument('--snapshot', required=True, type=Path, help='Snapshot taken after the backend stopped')
    for name, text in (('access-link', 'Write a new activation or password-reset link for one person'),
                       ('disable', 'Block one account and end its sessions'), ('enable', 'Allow a disabled account again')):
        command = commands.add_parser(name, help=text)
        command.add_argument('--vectors', required=True, type=Path)
        command.add_argument('--email', required=True)
        if name == 'access-link':
            command.add_argument('--links-output', required=True, type=Path)
            command.add_argument('--app-url', required=True)
    args = parser.parse_args(arguments)
    try:
        if args.command == 'access-link':
            purpose = access_link(args.vectors, args.email, args.links_output, args.app_url)
            print(f"{purpose.replace('_', ' ').capitalize()} link written to {args.links_output}; it expires in 72 hours")
            return
        if args.command in ('enable', 'disable'):
            print('Account status is now ' + set_enabled(args.vectors, args.email, args.command == 'enable'))
            return
        if args.command == 'upgrade':
            upgrade(args.vectors, args.snapshot)
            print('upgrade completed')
            return
        if args.command == 'preview':
            people = preview(args.vectors, load_mapping(args.mapping))
        elif args.command == 'migrate':
            people = migrate(args.vectors, load_mapping(args.mapping), args.snapshot, args.links_output, args.app_url)
        else:
            people = create_first_admin(args.vectors, args.email, args.links_output, args.app_url)
    except (ValueError, OSError, RuntimeError, sqlite3.Error) as error:
        sys.exit(f'{args.command} failed, nothing was changed: {error}')
    for person in people:
        print(f"{person['owner']} -> {person['email']} (admin of \"{person['workspace']}\"): {person['documents']} documents, "
              f"{person['deletion_records']} deletion records, {person['feedback']} feedback votes")
    print('Preview only; nothing was changed' if args.command == 'preview'
          else f'{args.command} completed. Send each person their link from {args.links_output}; links expire in 72 hours')


if __name__ == '__main__':
    main()
