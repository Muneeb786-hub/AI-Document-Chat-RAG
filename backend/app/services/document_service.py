"""Coordinate durable metadata, source files and Chroma with recoverable lifecycle states."""
from app.core.diagnostics import measured
import asyncio
import hashlib
import os
from pathlib import Path
from datetime import datetime, timezone
import uuid
from weakref import WeakValueDictionary

from fastapi import HTTPException
from app.core.config import settings
from app.core.exceptions import AppException, DocumentProcessingException, DocumentStorageException, InvalidFileException
from app.core.identity import Member, require_scope, system_scope
from app.core.logging import logger
from app.core.security import sanitize_filename
from app.models.schemas import DocumentItem
from app.services.chunking_service import chunking_service
from app.services.document_repository import DocumentRepository, document_repository
from app.services.embedding_service import embedding_service
from app.services.pdf_service import pdf_service
from app.services.vector_store import vector_store


NOT_INDEXED = 'This document was not added completely. Retry indexing or delete it.'
# Failures that lie in the file itself. Indexing the same bytes again always ends the same way.
UNUSABLE_FILES = {
    'no_text': 'No searchable text was found. Add a copy with text recognition (OCR), or delete this one.',
    'invalid': 'This PDF is damaged or protected with a password. Add a working copy, or delete this one.',
    'signature': 'This file is not a valid PDF. Add a working copy, or delete this one.',
}


async def durable_io(function, *args, **kwargs):
    """Wait for a mutating thread before allowing cancellation cleanup to race with it."""
    task = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                continue
            except Exception:
                break
        if task.done() and not task.cancelled():
            task.exception()  # Consume a thread failure while preserving cancellation.
        raise


class DocumentService:
    def __init__(self, repository: DocumentRepository, upload_directory: str | Path, vectors=vector_store,
                 embeddings=embedding_service, parser=pdf_service, chunker=chunking_service):
        self.repository = repository
        self.upload_directory = Path(upload_directory)
        self.vectors = vectors
        self.embeddings = embeddings
        self.parser = parser
        self.chunker = chunker
        self._locks = WeakValueDictionary()

    def _lock(self, doc_id: str):
        lock = self._locks.get(doc_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[doc_id] = lock
        return lock

    def _path(self, document: DocumentItem) -> Path:
        if Path(document.filename).name != document.filename or not document.filename.startswith(document.id + '_'):
            raise DocumentProcessingException('Stored document path is invalid.')
        return self.upload_directory / document.filename

    @staticmethod
    def _sync_directory(directory: Path):
        # Windows does not expose directory fsync through os.open.
        if os.name != 'nt':
            descriptor = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)

    def _write_source(self, document: DocumentItem, content: bytes):
        from app.core.storage_privacy import private_directory
        private_directory(self.upload_directory)
        target = self._path(document)
        temporary = target.with_name(target.name + '.part')
        with temporary.open('xb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        self._sync_directory(self.upload_directory)

    def _read_source(self, document: DocumentItem) -> bytes:
        with self._path(document).open('rb') as stream:
            content = stream.read(settings.MAX_FILE_SIZE_MB * 1024 * 1024 + 1)
        if len(content) != document.file_size_bytes or len(content) > settings.MAX_FILE_SIZE_MB * 1024 * 1024:
            raise DocumentProcessingException('Stored source size does not match the upload.')
        if hashlib.sha256(content).hexdigest() != document.content_sha256:
            raise DocumentProcessingException('Stored source failed its integrity check.')
        return content

    @staticmethod
    def _read_candidate(path: Path) -> bytes:
        with path.open('rb') as stream:
            content = stream.read(settings.MAX_FILE_SIZE_MB * 1024 * 1024 + 1)
        if len(content) > settings.MAX_FILE_SIZE_MB * 1024 * 1024:
            raise InvalidFileException('Existing source exceeds the upload limit.')
        return content

    def _source_available(self, document: DocumentItem) -> bool:
        try:
            self._read_source(document)
            return True
        except (OSError, DocumentProcessingException):
            return False

    def _remove_sources(self, document: DocumentItem):
        target = self._path(document)
        target.unlink(missing_ok=True)
        target.with_name(target.name + '.part').unlink(missing_ok=True)
        if self.upload_directory.exists():
            self._sync_directory(self.upload_directory)

    def _purge_vectors(self, doc_id: str, index_name: str):
        if index_name == self.vectors.COLLECTION_NAME:
            self.vectors.delete_chunks_by_document(doc_id)
        else:
            self.vectors.delete_chunks_by_document(doc_id, collection_name=index_name)
        if self.vectors.count_document_chunks(doc_id, index_name) != 0:
            raise DocumentProcessingException('Document vector cleanup is incomplete.')

    async def _failed_ingestion(self, doc_id: str, reason: str, cause: BaseException | None = None):
        record = self.repository.get(doc_id)
        if record is None or record.document.status not in {'processing', 'error'}:
            return
        pending = True
        try:
            await durable_io(self._purge_vectors, doc_id, record.index_name)
            pending = False
        except Exception as exc:
            logger.warning('Ingestion cleanup pending for %s (%s).', doc_id, type(exc).__name__)
        target = self._path(record.document)
        try:
            await durable_io(target.with_name(target.name + '.part').unlink, missing_ok=True)
        except OSError:
            pending = True
        unusable = UNUSABLE_FILES.get(cause.context.get('reason')) if isinstance(cause, AppException) else None
        if unusable is None and record.document.needs_new_file:
            unusable = record.document.error_message  # A later clean-up must not bring back the offer to retry.
        retryable = unusable is None and await durable_io(self._source_available, record.document)
        failed = record.document.model_copy(update={'status': 'error', 'error_message': unusable or reason, 'searchable': False,
                                                    'can_retry': retryable, 'needs_new_file': unusable is not None})
        self.repository.update(failed, expected={'processing', 'error'}, cleanup_pending=pending)

    async def _index_source(self, doc_id: str) -> DocumentItem:
        record = self.repository.get(doc_id)
        document = record.document
        content = await durable_io(self._read_source, document)
        pages, metadata = await durable_io(self.parser.extract_text_from_bytes, content, filename=document.original_filename)
        chunks = await durable_io(self.chunker.chunk_extracted_pages, doc_id, document.original_filename, pages)
        if not chunks:
            raise DocumentProcessingException('No searchable text was found. A scanned PDF needs text recognition (OCR) first.', {'reason': 'no_text'})
        embeddings = await self.embeddings.embed_texts([chunk.content for chunk in chunks])
        await durable_io(self.vectors.add_chunks, chunks, embeddings)
        if await durable_io(self.vectors.count_document_chunks, doc_id) != len(chunks):
            raise DocumentProcessingException('This document could not be indexed. Try again.', {'reason': 'index_count'})
        ready = document.model_copy(update={
            'status': 'ready', 'error_message': None, 'can_retry': False, 'searchable': True,
            'index_id': self.vectors.COLLECTION_NAME,
            'page_count': metadata['page_count'], 'chunk_count': len(chunks),
            'summary': f"Indexed {len(chunks)} chunks across {metadata['page_count']} pages ({metadata['total_characters']} chars). Title: {metadata['title']}.",
        })
        self.repository.update(ready, expected={'processing'}, cleanup_pending=False)
        return ready

    @measured('ingestion')
    async def ingest(self, content: bytes, original_filename: str) -> DocumentItem:
        doc_id = str(uuid.uuid4())
        document = DocumentItem(
            id=doc_id, filename=f'{doc_id}_{sanitize_filename(original_filename)}', original_filename=original_filename,
            file_size_bytes=len(content), page_count=0, status='processing',
            content_sha256=hashlib.sha256(content).hexdigest(),
        )
        # The journal is committed before the first filesystem or vector write.
        self.repository.create(document, self.vectors.COLLECTION_NAME)
        async with self._lock(doc_id):
            try:
                await durable_io(self._write_source, document, content)
                return await self._index_source(doc_id)
            except BaseException as exc:
                await asyncio.shield(self._failed_ingestion(doc_id, NOT_INDEXED, exc))
                if isinstance(exc, OSError):
                    raise DocumentStorageException("The file could not be stored. Retry indexing or delete the document.") from exc
                raise

    @measured('retry')
    async def retry(self, doc_id: str, force: bool = False) -> DocumentItem:
        async with self._lock(doc_id):
            record = self.repository.get(doc_id)
            if record is None or record.document.status == 'deleted':
                raise HTTPException(404, 'Document not found.')
            if record.document.status not in {'error', 'ready'}:
                raise HTTPException(409, 'Document is already processing or being deleted.')
            if record.document.status == 'ready' and record.index_name == self.vectors.COLLECTION_NAME and not force:
                return record.document.model_copy(update={'searchable': True, 'index_id': record.index_name})
            if not await durable_io(self._source_available, record.document):
                raise HTTPException(409, 'Source file is unavailable or has changed. Upload the original PDF again.')
            processing = record.document.model_copy(update={'status': 'processing', 'error_message': None, 'searchable': False, 'can_retry': False, 'needs_new_file': False})
            self.repository.update(processing, expected={'ready', 'error'}, cleanup_pending=True)
            try:
                # Keep the old index in the journal until its vectors have been purged.
                target = self._path(record.document)
                await durable_io(target.with_name(target.name + '.part').unlink, missing_ok=True)
                await durable_io(self._purge_vectors, doc_id, record.index_name)
                self.repository.update(processing, expected={'processing'}, index_name=self.vectors.COLLECTION_NAME)
                return await self._index_source(doc_id)
            except BaseException as exc:
                await asyncio.shield(self._failed_ingestion(doc_id, NOT_INDEXED, exc))
                if isinstance(exc, OSError):
                    raise DocumentStorageException("The file could not be stored. Retry indexing or delete the document.") from exc
                raise

    @measured('deletion')
    async def delete(self, doc_id: str):
        async with self._lock(doc_id):
            record = self.repository.get(doc_id)
            if record is None:
                raise HTTPException(404, 'Document not found.')
            if record.document.status == 'deleted':
                return
            if not self._may_delete(record):
                raise HTTPException(403, 'Editors can delete only the documents they uploaded.')
            deleting = record.document.model_copy(update={'status': 'deleting', 'searchable': False, 'can_retry': False, 'error_message': None})
            self.repository.update(deleting, expected={'ready', 'error', 'deleting', 'processing'}, cleanup_pending=True)
            try:
                await durable_io(self._purge_vectors, doc_id, record.index_name)
                await durable_io(self._remove_sources, deleting)
                deleted = DocumentItem(id=doc_id, filename='', original_filename='', file_size_bytes=0, page_count=0,
                                       status='deleted', created_at=deleting.created_at)
                self.repository.update(deleted, expected={'deleting'}, cleanup_pending=False)
            except BaseException as exc:
                deleting.error_message = 'Deletion is incomplete. Retry deletion to finish removing this document.'
                self.repository.update(deleting, expected={'deleting'}, cleanup_pending=True)
                if isinstance(exc, OSError):
                    raise DocumentStorageException(deleting.error_message) from exc
                raise

    @staticmethod
    def _may_delete(record):
        scope = require_scope()
        return not isinstance(scope, Member) or scope.role == 'admin' or (scope.role == 'editor' and record.created_by == scope.user_id)

    def documents(self) -> list[DocumentItem]:
        result = []
        for record in self.repository.list():
            document = record.document.model_copy(update={'index_id': record.index_name})
            document.searchable = document.status == 'ready' and record.index_name == self.vectors.COLLECTION_NAME
            document.can_retry = document.can_retry or (document.status == 'ready' and not document.searchable)
            document.can_delete = self._may_delete(record)
            result.append(document)
        return result

    async def chunks(self, doc_id: str):
        record = self.repository.get(doc_id)
        if record is None or record.document.status == 'deleted':
            raise HTTPException(404, 'Document not found.')
        if record.document.status != 'ready':
            raise HTTPException(409, 'Document is not ready for source inspection.')
        chunks = await durable_io(self.vectors.get_chunks_by_document, doc_id, collection_name=record.index_name)
        if len(chunks) != record.document.chunk_count:
            raise DocumentProcessingException('The index of this document is incomplete. Rebuild it to read the source text.')
        # A concurrent deletion must not leak stale chunks after the query finishes.
        current = self.repository.get(doc_id)
        if current is None or current.document.status != 'ready':
            raise HTTPException(409, 'Document is no longer available.')
        return chunks

    @measured('recovery')
    async def recover(self):
        """No provider calls: reconcile interrupted work before accepting requests."""
        with system_scope():
            await self._recover()

    async def _recover(self):
        if self.repository.accounts:
            await self._report_orphans()
        else:
            await self._import_p0_documents()
        for record in self.repository.list():
            doc_id = record.document.id
            if record.document.status == 'deleting':
                try:
                    await self.delete(doc_id)
                except Exception as exc:
                    logger.warning('Deletion recovery pending for %s (%s).', doc_id, type(exc).__name__)
            elif record.document.status == 'processing' or (record.document.status == 'error' and record.cleanup_pending):
                await self._failed_ingestion(doc_id, NOT_INDEXED)
            elif record.document.status == 'error':
                available = not record.document.needs_new_file and await durable_io(self._source_available, record.document)
                if available != record.document.can_retry:
                    updated = record.document.model_copy(update={'can_retry': available})
                    self.repository.update(updated, expected={'error'})
            elif record.document.status == 'ready':
                source_ok = await durable_io(self._source_available, record.document)
                try:
                    count = await durable_io(self.vectors.count_document_chunks, doc_id, record.index_name)
                except Exception:
                    count = -1
                if not source_ok or count != record.document.chunk_count:
                    failed = record.document.model_copy(update={'status': 'error', 'searchable': False})
                    self.repository.update(failed, expected={'ready'}, cleanup_pending=True)
                    await self._failed_ingestion(doc_id, 'The stored file or its index has changed. Retry indexing or delete this document.')

    async def _report_orphans(self):
        """Vectors without a record stay quarantined: nobody can tell which workspace they belong to."""
        orphans = [doc_id for doc_id in await durable_io(self.vectors.document_ids) if self.repository.get(doc_id) is None]
        if orphans:
            logger.warning('%d indexed documents have no record and stay unavailable.', len(orphans))

    async def _import_p0_documents(self):
        """Restore lost P0 registry entries only from matching sources and versioned vectors."""
        for doc_id in await durable_io(self.vectors.document_ids):
            if self.repository.get(doc_id) is not None:
                continue  # Includes tombstones: deleted documents must never be resurrected.
            try:
                if str(uuid.UUID(doc_id)) != doc_id:
                    continue
                chunks = await durable_io(self.vectors.get_chunks_by_document, doc_id)
                if not chunks:
                    continue
                name = chunks[0].doc_name
                document = DocumentItem(id=doc_id, filename=f'{doc_id}_{name}', original_filename=name,
                                        file_size_bytes=0, page_count=max(c.page_number for c in chunks),
                                        chunk_count=len(chunks), status='processing')
                path = self._path(document)
                # Only inspect bounded source files; missing files get a visible failed record.
                content = b''
                if path.is_file() and path.stat().st_size <= settings.MAX_FILE_SIZE_MB * 1024 * 1024:
                    content = await durable_io(self._read_candidate, path)
                document.file_size_bytes = len(content)
                document.content_sha256 = hashlib.sha256(content).hexdigest()
                if path.exists():
                    document.created_at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
                self.repository.create(document, self.vectors.COLLECTION_NAME)
                if content:
                    await durable_io(self.parser.validate_bytes, content)
                    pages, meta = await durable_io(self.parser.extract_text_from_bytes, content, filename=name)
                    expected = await durable_io(self.chunker.chunk_extracted_pages, doc_id, name, pages)
                    if {(c.chunk_id, c.content) for c in expected} == {(c.chunk_id, c.content) for c in chunks}:
                        document.status = 'ready'
                        document.page_count = meta['page_count']
                        document.summary = 'Recovered from existing source file and compatible P0 vector index.'
                        self.repository.update(document, expected={'processing'}, cleanup_pending=False)
                if document.status != 'ready':
                    await self._failed_ingestion(doc_id, 'The stored file and its index could not be matched. Retry indexing or delete this document.')
            except (ValueError, OSError, InvalidFileException, DocumentProcessingException) as exc:
                logger.warning('Unverified P0 document %s (%s).', doc_id, type(exc).__name__)
                if self.repository.get(doc_id) is not None:
                    await self._failed_ingestion(doc_id, 'The stored file and its index could not be matched. Retry indexing or delete this document.', exc)


document_service = DocumentService(document_repository, settings.UPLOAD_DIRECTORY)
