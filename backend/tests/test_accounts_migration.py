"""Offline accounts migration, rollback and restore, using real SQLite files and synthetic records."""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from app.core.account_schema import ACCOUNT_SCHEMA, hash_token, normalize_email
from app.core.identity import owner_scope
from app.core.workspace_lock import WorkspaceLock
from app.models.schemas import DocumentItem
from app.services.document_repository import DocumentRepository
from app.services.feedback_service import FeedbackService
from operations import accounts
from operations.snapshot import backup, restore

URL = 'https://documents.example.test'
MAPPING = {'alice': 'Alice@Example.test', 'bob': 'bob@example.test'}


def add_document(repository, owner, doc_id, status='ready'):
    with owner_scope(owner):
        repository.create(DocumentItem(id=doc_id, filename=f'{doc_id}.pdf', original_filename=f'{owner} private.pdf',
                                       file_size_bytes=1, page_count=1, status=status), 'index-1', False)


class Workspace:
    def __init__(self, root, owners):
        self.root, self.vectors, self.uploads = root, root / 'vectors', root / 'uploads'
        self.snapshot, self.links = root / 'snapshot', root / 'links.tsv'
        self.uploads.mkdir()
        repository = DocumentRepository(self.vectors / 'documents.sqlite3')
        for owner in owners:
            add_document(repository, owner, f'{owner}-ready')
            add_document(repository, owner, f'{owner}-error', 'error')
            add_document(repository, owner, f'{owner}-deleted', 'deleted')
            with owner_scope(owner):
                FeedbackService(repository).save('same-message', 'a' * 64, 'up', [f'{owner}-ready'])

    def rows(self, query, *parameters):
        db = sqlite3.connect(self.vectors / 'documents.sqlite3')
        try:
            return db.execute(query, parameters).fetchall()
        finally:
            db.close()

    def dump(self):
        db = sqlite3.connect(self.vectors / 'documents.sqlite3')
        try:
            return list(db.iterdump()), db.execute('PRAGMA user_version').fetchone()
        finally:
            db.close()

    def backup(self):
        backup(self.vectors, self.uploads, self.snapshot)

    def migrate(self, mapping=None, **changes):
        options = {'snapshot': self.snapshot, 'links_output': self.links, 'app_url': URL} | changes
        return accounts.migrate(self.vectors, mapping or MAPPING, **options)


@pytest.fixture
def personal(tmp_path):
    workspace = Workspace(tmp_path, ['alice', 'bob'])
    workspace.backup()
    return workspace


def assert_unchanged(workspace, before):
    assert workspace.dump() == before
    assert not workspace.links.exists()


def test_personal_owners_get_separate_private_workspaces(personal):
    original = dict(personal.rows('SELECT id,payload FROM documents'))
    personal.migrate()
    rows = personal.rows("""SELECT d.id,d.payload,u.email,m.role,u.status FROM documents d
        JOIN memberships m ON m.workspace_id=d.workspace_id JOIN users u ON u.id=m.user_id AND u.id=d.created_by""")
    assert {row[0]: row[1] for row in rows} == original and len(rows) == 6
    for doc_id, _, email, role, status in rows:
        assert (email, role, status) == (f"{doc_id.split('-')[0]}@example.test", 'admin', 'invited')
    assert personal.rows('SELECT COUNT(DISTINCT workspace_id) FROM documents') == [(2,)]
    # The same message ID in two workspaces stays two separate votes.
    assert len(personal.rows("SELECT * FROM feedback WHERE message_id='same-message'")) == 2
    assert personal.rows("""SELECT COUNT(*) FROM feedback_sources s JOIN documents d
        ON d.id=s.doc_id AND d.workspace_id=s.workspace_id AND d.created_by=s.user_id""") == [(2,)]
    assert personal.rows('PRAGMA user_version') == [(ACCOUNT_SCHEMA,)]
    assert personal.rows('PRAGMA integrity_check') == [('ok',)]
    assert not personal.rows("SELECT name FROM sqlite_master WHERE name LIKE 'old_%'")


def test_shared_token_documents_move_to_one_named_admin(tmp_path):
    shared = Workspace(tmp_path, ['legacy'])
    shared.backup()
    people = shared.migrate({'legacy': 'owner@example.test'})
    assert (people[0]['documents'], people[0]['deletion_records'], people[0]['feedback']) == (2, 1, 1)
    assert shared.rows('SELECT name FROM workspaces') == [('Shared documents',)]
    assert shared.rows('SELECT COUNT(*) FROM documents') == [(3,)]


def test_empty_installation_gets_a_first_admin(tmp_path):
    vectors, links = tmp_path / 'vectors', tmp_path / 'links.tsv'
    accounts.create_first_admin(vectors, 'first@example.test', links, 'http://localhost:3000')
    with pytest.raises(ValueError, match='already uses accounts'):
        accounts.create_first_admin(vectors, 'second@example.test', tmp_path / 'other.tsv', URL)
    db = sqlite3.connect(vectors / 'documents.sqlite3')
    assert db.execute('SELECT u.email,m.role FROM users u JOIN memberships m ON m.user_id=u.id').fetchall() == [('first@example.test', 'admin')]
    db.close()
    assert links.read_text().startswith('first@example.test\thttp://localhost:3000/activate#token=')


def test_several_first_admins_each_get_a_separate_workspace(tmp_path):
    vectors, links = tmp_path / 'vectors', tmp_path / 'links.tsv'
    accounts.main(['create-admin', '--vectors', str(vectors), '--email', 'one@example.test', '--email', 'two@example.test',
                   '--links-output', str(links), '--app-url', URL])
    db = sqlite3.connect(vectors / 'documents.sqlite3')
    rows = db.execute('SELECT u.email,m.workspace_id,m.role,p.base FROM users u JOIN memberships m ON m.user_id=u.id '
                      'JOIN workspace_plans p ON p.workspace_id=m.workspace_id ORDER BY u.email').fetchall()
    db.close()
    assert [(email, role, base) for email, _, role, base in rows] == [('one@example.test', 'admin', 'free'), ('two@example.test', 'admin', 'free')]
    assert rows[0][1] != rows[1][1]
    assert len(links.read_text().splitlines()) == 2


def test_first_admin_setup_never_claims_existing_documents(personal):
    before = personal.dump()
    with pytest.raises(ValueError, match='already holds documents'):
        accounts.create_first_admin(personal.vectors, 'first@example.test', personal.links, URL)
    assert_unchanged(personal, before)


def test_failed_first_setup_leaves_a_usable_empty_workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, '_write_links', lambda *_: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError):
        accounts.create_first_admin(tmp_path / 'vectors', 'first@example.test', tmp_path / 'links.tsv', URL)
    add_document(DocumentRepository(tmp_path / 'vectors' / 'documents.sqlite3'), 'legacy', 'still-works')


def test_preview_reports_the_plan_and_changes_nothing(personal):
    before = personal.dump()
    people = accounts.preview(personal.vectors, MAPPING)
    assert [(p['owner'], p['email'], p['documents'], p['deletion_records'], p['feedback']) for p in people] == [
        ('alice', 'alice@example.test', 2, 1, 1), ('bob', 'bob@example.test', 2, 1, 1)]
    assert_unchanged(personal, before)
    personal.migrate()  # A preview after the snapshot does not invalidate the snapshot.


@pytest.mark.parametrize('mapping, message', [
    ({'alice': 'alice@example.test'}, 'No email address for owner: bob'),
    ({'alice': 'same@example.test', 'bob': ' SAME@example.test '}, 'same email'),
    ({'alice': 'alice@example.test', 'bob': 'not-an-address'}, 'Invalid email'),
    ({'alice': 'alice@example.test', 'bob': None}, 'must be text'),
])
def test_ambiguous_mappings_are_refused(personal, mapping, message):
    before = personal.dump()
    for operation in (lambda: accounts.preview(personal.vectors, mapping), lambda: personal.migrate(mapping)):
        with pytest.raises(ValueError, match=message):
            operation()
    assert_unchanged(personal, before)


def test_mapping_file_must_be_private_and_unambiguous(tmp_path):
    path = tmp_path / 'mapping.json'
    path.write_text(json.dumps(MAPPING))
    path.chmod(0o644)
    if os.name == 'posix':
        with pytest.raises(ValueError, match='chmod 600'):
            accounts.load_mapping(path)
    path.chmod(0o600)
    assert accounts.load_mapping(path)['alice'] == 'alice@example.test'
    path.write_text('{"alice":"a@example.test","alice":"b@example.test"}')
    with pytest.raises(ValueError, match='more than once'):
        accounts.load_mapping(path)


def test_snapshot_must_match_the_data_being_migrated(personal, tmp_path):
    add_document(DocumentRepository(personal.vectors / 'documents.sqlite3'), 'alice', 'added-after-snapshot')
    before = personal.dump()
    with pytest.raises(ValueError, match='does not match'):
        personal.migrate()
    assert_unchanged(personal, before)
    personal.snapshot = tmp_path / 'fresh'
    personal.backup()
    (personal.snapshot / 'uploads' / 'extra').write_text('altered')
    with pytest.raises(ValueError, match='integrity'):
        personal.migrate()
    assert_unchanged(personal, before)


def test_running_backend_blocks_preview_and_migration(personal):
    before = personal.dump()
    with WorkspaceLock(personal.vectors):
        for operation in (lambda: accounts.preview(personal.vectors, MAPPING), personal.migrate):
            with pytest.raises(RuntimeError):
                operation()
    assert_unchanged(personal, before)


def test_second_run_is_refused_without_changes(personal, tmp_path):
    personal.migrate()
    before = personal.dump()
    with pytest.raises(ValueError, match='already uses accounts'):
        personal.migrate(links_output=tmp_path / 'second.tsv')
    assert personal.dump() == before and not (tmp_path / 'second.tsv').exists()


def test_any_difference_in_migrated_records_undoes_everything(personal, monkeypatch):
    before, digests, calls = personal.dump(), accounts._digests, []

    def lose_a_row(db, column, *rest):
        calls.append(column)
        if column == 'workspace_id':
            db.execute("DELETE FROM documents WHERE id='bob-error'")
        return digests(db, column, *rest)
    monkeypatch.setattr(accounts, '_digests', lose_a_row)
    with pytest.raises(RuntimeError, match='do not match'):
        personal.migrate()
    assert 'workspace_id' in calls
    assert_unchanged(personal, before)


def test_links_that_cannot_be_saved_undo_the_migration(personal):
    before = personal.dump()
    with pytest.raises(OSError):
        personal.migrate(links_output=personal.root / 'missing' / 'links.tsv')
    assert_unchanged(personal, before)


def test_process_killed_halfway_leaves_the_original_workspace(personal):
    before = personal.dump()
    script = f"""
import os
from operations import accounts
accounts._write_links = lambda *_: os._exit(9)
accounts.migrate({str(personal.vectors)!r}, {MAPPING!r}, {str(personal.snapshot)!r}, {str(personal.links)!r}, {URL!r})
"""
    result = subprocess.run([sys.executable, '-c', script], cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=60)
    assert result.returncode == 9, result.stderr.decode()
    assert_unchanged(personal, before)
    personal.migrate()


def test_activation_links_are_private_and_only_their_hash_is_stored(personal):
    personal.migrate()
    if os.name == 'posix':
        assert personal.links.stat().st_mode & 0o077 == 0
    contents = b''.join(path.read_bytes() for path in personal.vectors.iterdir())
    for line in personal.links.read_text().splitlines():
        email, link = line.split('\t')
        token = link.removeprefix(f'{URL}/activate#token=')
        assert len(token) >= 43 and token.encode() not in contents
        [(purpose, stored, lifetime, used)] = personal.rows(
            'SELECT purpose,email,expires_at-created_at,used_at FROM one_time_links WHERE token_hash=?', hash_token(token))
        assert (purpose, stored, lifetime, used) == ('activation', email, 72 * 3600, None)


@pytest.mark.parametrize('url', ['http://documents.example.test', 'ftp://localhost', 'https://x.test/?a=1', 'https://u:p@x.test'])
def test_links_need_a_safe_application_address(personal, url):
    before = personal.dump()
    with pytest.raises(ValueError, match='https'):
        personal.migrate(app_url=url)
    assert_unchanged(personal, before)


def test_token_modes_cannot_open_a_migrated_workspace(personal):
    personal.migrate()
    before = personal.dump()
    with pytest.raises(RuntimeError, match='uses accounts'):
        DocumentRepository(personal.vectors / 'documents.sqlite3')
    assert personal.dump() == before


def test_rollback_restores_the_original_workspace(personal, tmp_path):
    before = personal.dump()
    personal.migrate()
    assert restore(personal.snapshot, tmp_path / 'back' / 'vectors', tmp_path / 'back' / 'uploads') is None
    personal.vectors = tmp_path / 'back' / 'vectors'
    assert personal.dump() == before
    with owner_scope('alice'):
        assert DocumentRepository(personal.vectors / 'documents.sqlite3').get('alice-ready') is not None


def test_restored_accounts_have_no_sessions_or_unused_links(personal, tmp_path):
    personal.migrate()
    db = sqlite3.connect(personal.vectors / 'documents.sqlite3')
    user = db.execute("SELECT id FROM users WHERE email='alice@example.test'").fetchone()[0]
    session = hashlib.sha256(b'session').hexdigest()
    db.execute('INSERT INTO sessions VALUES (?,?,1,1,9999999999,NULL)', (session, user))
    db.execute("UPDATE one_time_links SET used_at=5 WHERE email='bob@example.test'")
    db.commit()
    db.close()
    documents = personal.rows('SELECT * FROM documents ORDER BY id')
    snapshot = tmp_path / 'accounts-snapshot'
    backup(personal.vectors, personal.uploads, snapshot)
    personal.vectors = tmp_path / 'restored' / 'vectors'
    members = restore(snapshot, personal.vectors, tmp_path / 'restored' / 'uploads')
    assert [(m['email'], m['role'], m['status']) for m in members] == [
        ('alice@example.test', 'admin', 'invited'), ('bob@example.test', 'admin', 'invited')]
    assert personal.rows('SELECT COUNT(*) FROM sessions') == [(0,)]
    assert personal.rows('SELECT email FROM one_time_links') == [('bob@example.test',)]
    assert personal.rows('SELECT * FROM documents ORDER BY id') == documents
    assert session.encode() not in b''.join(path.read_bytes() for path in personal.vectors.iterdir())


def test_restore_failure_never_leaves_usable_sessions(personal, tmp_path, monkeypatch):
    personal.migrate()
    snapshot = tmp_path / 'accounts-snapshot'
    backup(personal.vectors, personal.uploads, snapshot)

    def fail(_):
        raise RuntimeError('interrupted')
    monkeypatch.setattr(accounts, 'clear_restored_access', fail)
    with pytest.raises(RuntimeError, match='interrupted'):
        restore(snapshot, tmp_path / 'restored' / 'vectors', tmp_path / 'restored' / 'uploads')
    assert not (tmp_path / 'restored' / 'vectors' / 'documents.sqlite3').exists()


def test_command_line_previews_then_migrates(personal, capsys):
    before = personal.dump()
    mapping = personal.root / 'mapping.json'
    mapping.write_text(json.dumps(MAPPING))
    mapping.chmod(0o600)
    accounts.main(['preview', '--vectors', str(personal.vectors), '--mapping', str(mapping)])
    assert 'alice -> alice@example.test' in capsys.readouterr().out
    assert_unchanged(personal, before)
    accounts.main(['migrate', '--vectors', str(personal.vectors), '--mapping', str(mapping), '--snapshot',
                   str(personal.snapshot), '--links-output', str(personal.links), '--app-url', URL])
    printed = capsys.readouterr().out
    assert 'migrate completed' in printed and '#token=' not in printed and '#token=' in personal.links.read_text()


@pytest.mark.parametrize('statement', [
    "INSERT INTO memberships SELECT workspace_id,user_id,'reader',1 FROM memberships",
    "UPDATE memberships SET role='owner'",
    "UPDATE users SET status='active'",
    "UPDATE users SET email='same@example.test'",
    "INSERT INTO documents SELECT 'x','ready','i','{}',0,'now',NULL,created_by FROM documents LIMIT 1",
    "INSERT INTO one_time_links VALUES ('h','invitation','a@example.test',NULL,NULL,NULL,1,2,NULL)",
])
def test_schema_rejects_invalid_account_records(personal, statement):
    personal.migrate()
    db = sqlite3.connect(personal.vectors / 'documents.sqlite3')
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(statement)
    db.close()


def test_email_spelling_is_normalized():
    assert normalize_email(' Person@Example.TEST ') == 'person@example.test'
    for invalid in ('', 'a@b', 'a b@example.test', 'a@b@example.test', 'a@example.test\nx', None, 'x' * 250 + '@a.test'):
        with pytest.raises(ValueError):
            normalize_email(invalid)
