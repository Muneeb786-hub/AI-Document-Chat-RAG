"""Durable document metadata and lifecycle journal, separate from vector content."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Iterable

from app.core.config import settings
from app.models.schemas import DocumentItem
from app.core.exceptions import DocumentStorageException


@dataclass(frozen=True)
class DocumentRecord:
    document: DocumentItem
    index_name: str
    cleanup_pending: bool


class DocumentRepository:
    def __init__(self, database_path: str | Path):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1):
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
            db.execute("PRAGMA user_version=1")

    @contextmanager
    def connection(self):
        db = None
        try:
            db = sqlite3.connect(self.database_path, timeout=10)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA busy_timeout=10000")
            db.execute("PRAGMA synchronous=FULL")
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
        return DocumentRecord(document, row['index_name'], bool(row['cleanup_pending']))

    def create(self, document: DocumentItem, index_name: str, cleanup_pending: bool = True) -> None:
        with self.connection() as db:
            db.execute(
                "INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?)",
                (document.id, document.status, index_name, document.model_dump_json(), int(cleanup_pending), datetime.now(timezone.utc).isoformat()),
            )

    def get(self, doc_id: str) -> DocumentRecord | None:
        with self.connection() as db:
            row = db.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        return self._record(row) if row else None

    def list(self, *, include_deleted: bool = False) -> list[DocumentRecord]:
        with self.connection() as db:
            rows = db.execute(
                "SELECT * FROM documents " + ("" if include_deleted else "WHERE status != 'deleted' ") + "ORDER BY updated_at DESC, id"
            ).fetchall()
        return [self._record(row) for row in rows]

    def update(self, document: DocumentItem, *, expected: Iterable[str], index_name: str | None = None,
               cleanup_pending: bool | None = None) -> None:
        """Compare-and-set state and payload in one transaction; never resurrect a deleted row."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM documents WHERE id=?", (document.id,)).fetchone()
            if row is None or row['status'] not in set(expected):
                raise RuntimeError("Document state changed during the operation.")
            db.execute(
                "UPDATE documents SET status=?, index_name=?, payload=?, cleanup_pending=?, updated_at=? WHERE id=?",
                (document.status, index_name if index_name is not None else row['index_name'], document.model_dump_json(),
                 int(cleanup_pending) if cleanup_pending is not None else row['cleanup_pending'], datetime.now(timezone.utc).isoformat(), document.id),
            )

    def ready_ids(self, index_name: str, candidates: list[str] | None = None) -> list[str]:
        if candidates == []:
            return []
        with self.connection() as db:
            rows = db.execute("SELECT id FROM documents WHERE status='ready' AND index_name=?", (index_name,)).fetchall()
        ready = {row['id'] for row in rows}
        return sorted(ready) if candidates is None else [doc_id for doc_id in dict.fromkeys(candidates) if doc_id in ready]

    def ping(self) -> None:
        with self.connection() as db:
            db.execute("SELECT 1 FROM documents LIMIT 1").fetchall()


# Inside Chroma's existing persistent volume and its P0 demo namespace.
document_repository = DocumentRepository(Path(settings.CHROMA_PERSIST_DIRECTORY) / 'documents.sqlite3')
