"""Durable document metadata and lifecycle journal, separate from vector content."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Iterable

from app.core.account_schema import ACCOUNT_SCHEMA, FIRST_ACCOUNT_SCHEMA, TOKEN_SCHEMA
from app.core.config import settings
from app.core.identity import SYSTEM_SCOPE, Member, MissingScopeError, require_scope
from app.models.schemas import DocumentItem
from app.core.exceptions import DocumentStorageException
from app.services.conversation_service import erase_quotes


@dataclass(frozen=True)
class DocumentRecord:
    document: DocumentItem
    index_name: str
    cleanup_pending: bool
    created_by: str | None = None


class DocumentRepository:
    def __init__(self, database_path: str | Path, accounts: bool | None = None):
        self.database_path = Path(database_path)
        self.accounts = settings.ACCESS_MODE == "accounts" if accounts is None else accounts
        if self.accounts:
            self._require_accounts()
            return
        from app.core.storage_privacy import private_directory
        private_directory(self.database_path.parent)
        with self.connection() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if FIRST_ACCOUNT_SCHEMA <= version <= ACCOUNT_SCHEMA:
                raise RuntimeError("This workspace uses accounts; shared and personal tokens cannot open it.")
            if version not in (0, 1, TOKEN_SCHEMA):
                raise RuntimeError("Unsupported document metadata schema version.")
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL CHECK(status IN ('processing','ready','error','deleting','deleted')),
                    index_name TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    cleanup_pending INTEGER NOT NULL CHECK(cleanup_pending IN (0,1)),
                    updated_at TEXT NOT NULL
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS documents_status ON documents(status)")
            columns = {row['name'] for row in db.execute('PRAGMA table_info(documents)')}
            if 'owner_id' not in columns:
                db.execute("ALTER TABLE documents ADD COLUMN owner_id TEXT NOT NULL DEFAULT 'legacy'")
            db.execute('CREATE INDEX IF NOT EXISTS documents_owner ON documents(owner_id,status,index_name)')
            db.execute(f"PRAGMA user_version={TOKEN_SCHEMA}")
            db.execute("""CREATE TABLE IF NOT EXISTS feedback (
                owner_id TEXT NOT NULL, message_id TEXT NOT NULL, answer_sha256 TEXT NOT NULL,
                rating TEXT NOT NULL CHECK(rating IN ('up','down')), updated_at REAL NOT NULL,
                PRIMARY KEY(owner_id,message_id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS feedback_sources (
                owner_id TEXT NOT NULL, message_id TEXT NOT NULL, doc_id TEXT NOT NULL,
                PRIMARY KEY(owner_id,message_id,doc_id))""")
            db.execute('CREATE INDEX IF NOT EXISTS feedback_document ON feedback_sources(doc_id)')
            db.execute('CREATE INDEX IF NOT EXISTS feedback_expiry ON feedback(updated_at)')

    def _require_accounts(self):
        """Accounts mode never creates or upgrades storage; the offline commands do that."""
        if not self.database_path.is_file():
            raise RuntimeError("Accounts are not set up. Run python -m operations.accounts create-admin first.")
        with self.connection() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if FIRST_ACCOUNT_SCHEMA <= version < ACCOUNT_SCHEMA:
                raise RuntimeError("This workspace needs an update. Run python -m operations.accounts upgrade first.")
            if version > ACCOUNT_SCHEMA:
                raise RuntimeError("This workspace was updated by a newer release.")
            if version != ACCOUNT_SCHEMA:
                raise RuntimeError("This workspace still uses tokens. Run python -m operations.accounts migrate first.")
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("Some records have no valid workspace or person. Restore a snapshot before starting.")

    @contextmanager
    def connection(self):
        db = None
        try:
            db = sqlite3.connect(self.database_path, timeout=10)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA busy_timeout=10000")
            db.execute("PRAGMA synchronous=FULL")
            if self.accounts:
                db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        except sqlite3.Error as exc:
            raise DocumentStorageException() from exc
        finally:
            if db is not None:
                db.close()

    @staticmethod
    def _record(row) -> DocumentRecord:
        document = DocumentItem.model_validate_json(row['payload'])
        # Lifecycle state is authoritative in the indexed column.
        document.status = row['status']
        created_by = row['created_by'] if 'created_by' in row.keys() else None
        return DocumentRecord(document, row['index_name'], bool(row['cleanup_pending']), created_by)

    def create(self, document: DocumentItem, index_name: str, cleanup_pending: bool = True) -> None:
        scope = require_scope()
        if self.accounts:
            if not isinstance(scope, Member):
                raise MissingScopeError()  # Nothing may create a document without a workspace and a person.
            from app.services.usage_service import check_room
            with self.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                check_room(db, scope.workspace_id, document.file_size_bytes)
                db.execute(
                    "INSERT INTO documents (id,status,index_name,payload,cleanup_pending,updated_at,workspace_id,created_by) VALUES (?,?,?,?,?,?,?,?)",
                    (document.id, document.status, index_name, document.model_dump_json(), int(cleanup_pending),
                     datetime.now(timezone.utc).isoformat(), scope.workspace_id, scope.user_id),
                )
            return
        if isinstance(scope, Member):
            raise MissingScopeError()
        # Only startup import of pre-ownership documents creates rows without a user.
        owner = "legacy" if scope is SYSTEM_SCOPE else scope
        with self.connection() as db:
            db.execute(
                "INSERT INTO documents (id,status,index_name,payload,cleanup_pending,updated_at,owner_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (document.id, document.status, index_name, document.model_dump_json(), int(cleanup_pending), datetime.now(timezone.utc).isoformat(), owner),
            )

    def _scope(self):
        scope = require_scope()
        if scope is SYSTEM_SCOPE:
            return '', ()
        if isinstance(scope, Member) != self.accounts:
            raise MissingScopeError()  # A token identity can never read an accounts workspace, or the reverse.
        return (' AND workspace_id=?', (scope.workspace_id,)) if self.accounts else (' AND owner_id=?', (scope,))

    def assign_legacy(self, owner):
        if require_scope() is not SYSTEM_SCOPE:
            raise RuntimeError('Ownership migration is offline only')
        with self.connection() as db:
            db.execute("UPDATE documents SET owner_id=? WHERE owner_id='legacy'", (owner,))
            db.execute("UPDATE feedback SET owner_id=? WHERE owner_id='legacy'", (owner,))
            db.execute("UPDATE feedback_sources SET owner_id=? WHERE owner_id='legacy'", (owner,))

    def owners(self):
        if require_scope() is not SYSTEM_SCOPE:
            raise RuntimeError('Listing owners is offline only')
        with self.connection() as db:
            return {row[0] for row in db.execute('SELECT DISTINCT owner_id FROM documents')}

    def get(self, doc_id: str) -> DocumentRecord | None:
        with self.connection() as db:
            clause, parameters = self._scope()
            row = db.execute("SELECT * FROM documents WHERE id=?" + clause, (doc_id,) + parameters).fetchone()
        return self._record(row) if row else None

    def list(self, *, include_deleted: bool = False) -> list[DocumentRecord]:
        clause, parameters = self._scope()
        with self.connection() as db:
            rows = db.execute("SELECT * FROM documents WHERE 1=1" + clause +
                ("" if include_deleted else " AND status != 'deleted'") + " ORDER BY updated_at DESC,id", parameters).fetchall()
        return [self._record(row) for row in rows]

    def update(self, document: DocumentItem, *, expected: Iterable[str], index_name: str | None = None,
               cleanup_pending: bool | None = None) -> None:
        """Compare-and-set state and payload in one transaction; never resurrect a deleted row."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            clause, parameters = self._scope()
            row = db.execute("SELECT * FROM documents WHERE id=?" + clause, (document.id,) + parameters).fetchone()
            if row is None or row['status'] not in set(expected):
                raise RuntimeError("Document state changed during the operation.")
            if document.status in {'deleting','deleted'}:
                key = 'workspace_id,user_id,message_id' if self.accounts else 'owner_id,message_id'
                for table in ('feedback', 'feedback_sources'):
                    db.execute(f"DELETE FROM {table} WHERE ({key}) IN (SELECT {key} FROM feedback_sources WHERE doc_id=?)", (document.id,))
                if self.accounts:
                    erase_quotes(db, document.id)
            db.execute(
                "UPDATE documents SET status=?, index_name=?, payload=?, cleanup_pending=?, updated_at=? WHERE id=?",
                (document.status, index_name if index_name is not None else row['index_name'], document.model_dump_json(),
                 int(cleanup_pending) if cleanup_pending is not None else row['cleanup_pending'], datetime.now(timezone.utc).isoformat(), document.id),
            )

    def ready_ids(self, index_name: str, candidates: list[str] | None = None) -> list[str]:
        if candidates == []:
            return []
        with self.connection() as db:
            clause, parameters = self._scope()
            rows = db.execute("SELECT id FROM documents WHERE status='ready' AND index_name=?" + clause, (index_name,) + parameters).fetchall()
        ready = {row['id'] for row in rows}
        return sorted(ready) if candidates is None else [doc_id for doc_id in dict.fromkeys(candidates) if doc_id in ready]

    def ping(self) -> None:
        with self.connection() as db:
            db.execute("SELECT 1 FROM documents LIMIT 1").fetchall()


# Inside Chroma's existing persistent volume and its P0 demo namespace.
document_repository = DocumentRepository(Path(settings.CHROMA_PERSIST_DIRECTORY) / 'documents.sqlite3')
