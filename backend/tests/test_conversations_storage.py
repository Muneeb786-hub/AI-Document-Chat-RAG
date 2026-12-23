"""Schema upgrade and erasure rules for saved conversations, on real SQLite files with synthetic records."""
import json
import sqlite3

import pytest

from app.core.account_schema import ACCOUNT_SCHEMA, FIRST_ACCOUNT_SCHEMA
from app.core.identity import Member, owner_scope
from app.models.schemas import DocumentItem
from app.services.document_repository import DocumentRepository
from app.services.feedback_service import FeedbackService
from app.services.workspace_service import WorkspaceService
from operations import accounts
from operations.snapshot import backup, restore

URL = 'http://localhost:3000'
QUOTE = 'Synthetic budget is 40.'


class Store:
    def __init__(self, root):
        self.root, self.vectors, self.uploads, self.snapshot = root, root / 'vectors', root / 'uploads', root / 'snapshot'
        self.uploads.mkdir()
        accounts.create_first_admin(self.vectors, 'ann@example.test', root / 'links.tsv', URL)
        self.workspace, self.ann = self.sql('SELECT workspace_id,user_id FROM memberships')[0]
        self.sql("INSERT INTO users VALUES ('rae','rae@example.test','rae','x','active',0,1,1)")
        self.sql("INSERT INTO memberships VALUES (?,'rae','reader',1)", self.workspace)
        self.sql("UPDATE users SET status='active',password_hash='x'")

    def sql(self, query, *parameters):
        db = sqlite3.connect(self.vectors / 'documents.sqlite3')
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db:
                return db.execute(query, parameters).fetchall()
        finally:
            db.close()

    def dump(self):
        db = sqlite3.connect(self.vectors / 'documents.sqlite3')
        try:
            return list(db.iterdump()), db.execute('PRAGMA user_version').fetchone()[0]
        finally:
            db.close()

    def make_old(self, version=FIRST_ACCOUNT_SCHEMA):
        newer = {6: ('billing_events', 'workspace_plans'), 5: ('question_uses',), 4: ('turn_documents', 'conversation_turns', 'conversations')}
        for table in (table for added, tables in newer.items() if added > version for table in tables):
            self.sql(f'DROP TABLE {table}')
        self.sql(f'PRAGMA user_version={version}')

    def member(self, user=None, role='admin'):
        return Member(self.workspace, user or self.ann, role)

    def document(self, doc_id):
        repository = DocumentRepository(self.vectors / 'documents.sqlite3', accounts=True)
        with owner_scope(self.member()):
            repository.create(DocumentItem(id=doc_id, filename='a.pdf', original_filename='a.pdf', file_size_bytes=1, page_count=1), 'i', False)
        return repository

    def turn(self, turn_id, user, documents):
        self.sql('INSERT OR IGNORE INTO conversations VALUES (?,?,?,?,1,1)', f'c-{user}', self.workspace, user, 'Budget?')
        position = self.sql('SELECT COUNT(*) FROM conversation_turns WHERE conversation_id=?', f'c-{user}')[0][0]
        self.sql("INSERT INTO conversation_turns VALUES (?,?,?,'Budget?',NULL,?,?,'[]','demo',1)", turn_id, f'c-{user}', position, QUOTE,
                 json.dumps([{'doc_id': doc, 'snippet': QUOTE} for doc in documents]))
        for doc in documents:
            self.sql('INSERT INTO turn_documents VALUES (?,?)', turn_id, doc)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)


def test_upgrade_adds_tables_and_keeps_every_record(store):
    store.make_old()
    store.sql("INSERT INTO sessions VALUES ('h','rae',1,1,9999999999,NULL)")
    before = {table: store.sql(f'SELECT * FROM {table}') for table in ('users', 'workspaces', 'memberships', 'sessions', 'one_time_links', 'documents')}
    with pytest.raises(RuntimeError, match='upgrade'):
        DocumentRepository(store.vectors / 'documents.sqlite3', accounts=True)
    with pytest.raises(RuntimeError, match='uses accounts'):
        DocumentRepository(store.vectors / 'documents.sqlite3', accounts=False)
    backup(store.vectors, store.uploads, store.snapshot)
    accounts.main(['upgrade', '--vectors', str(store.vectors), '--snapshot', str(store.snapshot)])
    assert {table: store.sql(f'SELECT * FROM {table}') for table in before} == before
    assert store.dump()[1] == ACCOUNT_SCHEMA
    DocumentRepository(store.vectors / 'documents.sqlite3', accounts=True)
    done = store.dump()
    with pytest.raises(ValueError, match='already up to date'):
        accounts.upgrade(store.vectors, store.snapshot)
    assert store.dump() == done


def test_upgrading_the_previous_release_keeps_saved_conversations(store):
    store.document('d1')
    store.turn('t1', store.ann, ['d1'])
    store.make_old(4)
    tables = ('users', 'workspaces', 'memberships', 'documents', 'conversations', 'conversation_turns', 'turn_documents')
    before = {table: store.sql(f'SELECT * FROM {table}') for table in tables}
    with pytest.raises(RuntimeError, match='upgrade'):
        DocumentRepository(store.vectors / 'documents.sqlite3', accounts=True)
    backup(store.vectors, store.uploads, store.snapshot)
    accounts.upgrade(store.vectors, store.snapshot)
    assert {table: store.sql(f'SELECT * FROM {table}') for table in tables} == before
    assert store.sql("SELECT action FROM audit_events WHERE action LIKE '%enabled'") == [('question_limits_enabled',), ('plans_enabled',)]
    DocumentRepository(store.vectors / 'documents.sqlite3', accounts=True)


@pytest.mark.parametrize('version', [3, 4, 5])
def test_upgraded_and_new_workspaces_have_the_same_tables(store, version):
    query = "SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name"
    fresh = store.sql(query)
    store.make_old(version)
    backup(store.vectors, store.uploads, store.snapshot)
    accounts.upgrade(store.vectors, store.snapshot)
    assert store.sql(query) == fresh


def test_upgrade_needs_an_intact_matching_snapshot_and_rolls_back(store, monkeypatch):
    store.make_old()
    backup(store.vectors, store.uploads, store.snapshot)
    store.sql("UPDATE users SET display_name='changed' WHERE id='rae'")
    before = store.dump()
    with pytest.raises(ValueError, match='does not match'):
        accounts.upgrade(store.vectors, store.snapshot)
    store.sql("UPDATE users SET display_name='rae' WHERE id='rae'")
    monkeypatch.setattr(accounts, 'CONVERSATION_TABLES', accounts.CONVERSATION_TABLES[:2] + ('CREATE TABLE broken (',))
    with pytest.raises(sqlite3.OperationalError):
        accounts.upgrade(store.vectors, store.snapshot)
    store.sql("UPDATE users SET display_name='changed' WHERE id='rae'")
    assert store.dump() == before
    (store.snapshot / 'uploads' / 'extra').write_text('tampered')
    with pytest.raises(ValueError, match='integrity'):
        accounts.upgrade(store.vectors, store.snapshot)
    assert store.dump() == before


@pytest.mark.parametrize('old', [True, False])
def test_restoring_either_version_ends_sessions(store, old):
    if old:
        store.make_old()
    store.sql("INSERT INTO sessions VALUES ('h','rae',1,1,9999999999,NULL)")
    backup(store.vectors, store.uploads, store.snapshot)
    assert len(restore(store.snapshot, store.root / 'r' / 'vectors', store.root / 'r' / 'uploads')) == 2
    db = sqlite3.connect(store.root / 'r' / 'vectors' / 'documents.sqlite3')
    assert db.execute('SELECT COUNT(*) FROM sessions').fetchone() == (0,)
    db.close()


def test_deleting_a_document_erases_every_answer_that_quotes_it(store):
    repository = store.document('d1')
    store.document('d2')
    store.turn('both', store.ann, ['d1', 'd2'])
    store.turn('other', store.ann, ['d2'])
    store.turn('raes', 'rae', ['d1'])
    with owner_scope(store.member()):
        document = repository.get('d1').document.model_copy(update={'status': 'deleting'})
        repository.update(document, expected={'ready'})
    rows = {row[0]: row[1:] for row in store.sql('SELECT id,question,answer,sources FROM conversation_turns')}
    assert rows['both'] == rows['raes'] == ('Budget?', None, '[]')
    assert rows['other'][1] == QUOTE and 'd2' in rows['other'][2]
    assert store.sql('SELECT * FROM turn_documents') == [('other', 'd2')]


def test_leaving_erases_only_that_persons_conversations(store):
    repository = store.document('d1')
    store.turn('anns', store.ann, ['d1'])
    store.turn('raes', 'rae', ['d1'])
    for user, role, turn in ((store.ann, 'admin', 'anns'), ('rae', 'reader', 'raes'), ('rae', 'reader', 'unsaved')):
        with owner_scope(store.member(user, role)):
            FeedbackService(repository).save(turn, 'a' * 64, 'up', ['d1'])
    WorkspaceService(store.vectors / 'documents.sqlite3').remove(store.member(), 'rae')
    assert store.sql('SELECT id FROM conversations') == [(f'c-{store.ann}',)]
    assert store.sql('SELECT id FROM conversation_turns') == [('anns',)] and store.sql('SELECT turn_id FROM turn_documents') == [('anns',)]
    for table in ('feedback', 'feedback_sources'):
        assert sorted(store.sql(f'SELECT message_id FROM {table}')) == [('anns',), ('unsaved',)]
