"""Lifecycle regression tests with fault injection and an actual process-restart check."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import types
import uuid
from unittest.mock import AsyncMock

import fitz
import pytest
from httpx import ASGITransport, AsyncClient
from fastapi import HTTPException

from app.core.exceptions import LLMServiceException, VectorStoreException, DocumentStorageException
from app.core.workspace_lock import WorkspaceLock
from app.models.schemas import DocumentItem
from app.services.document_repository import DocumentRepository
from app.services.document_service import DocumentService
from app.services.embedding_service import embedding_service
from app.services.pdf_service import pdf_service
from app.services.chunking_service import chunking_service
from app.api.v1.endpoints import documents
from app.main import app
from tests.conftest import AUTH_HEADERS, TEST_TOKEN


class MemoryVectors:
    COLLECTION_NAME = 'index-one'

    def __init__(self):
        self.indexes = {}
        self.fail_delete = False
        self.partial_write = False

    def add_chunks(self, chunks, embeddings):
        index = self.indexes.setdefault(self.COLLECTION_NAME, {})
        for position, chunk in enumerate(chunks):
            index[chunk.chunk_id] = chunk
            if self.partial_write and position == 0:
                raise VectorStoreException('Simulated interrupted index write.')

    def get_chunks_by_document(self, doc_id, collection_name=None):
        index = self.indexes.get(collection_name or self.COLLECTION_NAME, {})
        return sorted((c for c in index.values() if c.doc_id == doc_id), key=lambda c: c.chunk_index)

    def count_document_chunks(self, doc_id, collection_name=None):
        return len(self.get_chunks_by_document(doc_id, collection_name))

    def delete_chunks_by_document(self, doc_id, collection_name=None):
        if self.fail_delete:
            raise VectorStoreException('Simulated cleanup failure.')
        index = self.indexes.setdefault(collection_name or self.COLLECTION_NAME, {})
        for key in [key for key, chunk in index.items() if chunk.doc_id == doc_id]:
            del index[key]

    def document_ids(self):
        return {chunk.doc_id for chunk in self.indexes.get(self.COLLECTION_NAME, {}).values()}

    def query_similar_chunks(self, query_embedding, doc_ids=None, top_k=4):
        return [chunk.model_copy(update={'similarity_score': 1.0})
                for chunk in self.indexes.get(self.COLLECTION_NAME, {}).values()
                if doc_ids is None or chunk.doc_id in doc_ids][:top_k]


def pdf_content():
    doc = fitz.open()
    for text in ['Project revenue grew 28 percent in 2026.', 'The deployment uses rolling releases and daily backups.']:
        doc.new_page().insert_text((50, 72), text)
    result = doc.tobytes()
    doc.close()
    return result


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    from app.services import retrieval_service as retrieval_module
    repository = DocumentRepository(tmp_path / 'metadata' / 'documents.sqlite3')
    vectors = MemoryVectors()
    embeddings = types.SimpleNamespace(embed_texts=AsyncMock(side_effect=embedding_service.embed_texts))
    service = DocumentService(repository, tmp_path / 'uploads', vectors=vectors, embeddings=embeddings)
    monkeypatch.setattr(documents, 'document_service', service)
    monkeypatch.setattr(retrieval_module, 'document_repository', repository)
    monkeypatch.setattr(retrieval_module, 'vector_store', vectors)
    return service


def reopened(service):
    return DocumentService(DocumentRepository(service.repository.database_path), service.upload_directory,
                           vectors=service.vectors, embeddings=service.embeddings)


def blank_pdf():
    doc = fitz.open()
    doc.new_page()
    result = doc.tobytes()
    doc.close()
    return result


@pytest.mark.asyncio
@pytest.mark.parametrize('content,reason', [(blank_pdf(), 'No searchable text was found.'), (b'%PDF-1.7\nnot-a-valid-document', 'This PDF is damaged')],
                         ids=['scanned', 'damaged'])
async def test_a_file_that_can_never_be_indexed_is_not_offered_for_retry(workspace, content, reason):
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test', headers=AUTH_HEADERS) as client:
        response = await client.post('/api/v1/documents/upload', files={'file': ('scan.pdf', content, 'application/pdf')})
        assert response.status_code in {400, 422}

        def check(document):
            assert document['status'] == 'error' and not document['can_retry'] and not document['searchable']
            assert document['error_message'].startswith(reason) and 'Retry' not in document['error_message']
        [failed] = (await client.get('/api/v1/documents')).json()['documents']
        check(failed)
        # Neither a restart nor an unfinished clean-up may bring the offer back.
        await reopened(workspace).recover()
        check((await client.get('/api/v1/documents')).json()['documents'][0])
        record = workspace.repository.get(failed['id'])
        workspace.repository.update(record.document, expected={'error'}, cleanup_pending=True)
        await reopened(workspace).recover()
        check((await client.get('/api/v1/documents')).json()['documents'][0])
        # A record from before this change still offers it once; that attempt settles it.
        workspace.repository.update(record.document.model_copy(update={'needs_new_file': False, 'can_retry': True}), expected={'error'})
        assert (await client.post(f"/api/v1/documents/{failed['id']}/retry")).status_code in {400, 422}
        check((await client.get('/api/v1/documents')).json()['documents'][0])
        assert (await client.delete(f"/api/v1/documents/{failed['id']}")).status_code == 200
        assert not workspace._path(record.document).exists()


@pytest.mark.asyncio
@pytest.mark.parametrize('reason', ['busy', 'time', 'memory', 'worker'])
async def test_a_failure_that_may_pass_stays_retryable(workspace, monkeypatch, reason):
    from app.core.exceptions import DocumentProcessingException
    from app.services import document_service as module
    def fail(*args, **kwargs):
        raise DocumentProcessingException('Synthetic failure.', {'reason': reason})
    with monkeypatch.context() as patch:
        patch.setattr(workspace.parser, 'extract_text_from_bytes', fail)
        with pytest.raises(DocumentProcessingException):
            await workspace.ingest(pdf_content(), 'later.pdf')
    failed = workspace.documents()[0]
    assert failed.can_retry and failed.error_message == module.NOT_INDEXED
    assert (await workspace.retry(failed.id)).status == 'ready'


@pytest.mark.asyncio
async def test_metadata_source_and_chunks_survive_repository_reopen(workspace):
    content = pdf_content()
    ready = await workspace.ingest(content, 'revenue.pdf')
    restarted = reopened(workspace)
    await restarted.recover()
    restored = restarted.documents()[0]
    assert restored.id == ready.id
    assert restored.created_at == ready.created_at
    assert restored.content_sha256 == hashlib.sha256(content).hexdigest()
    assert restored.status == 'ready' and restored.searchable
    assert len(await restarted.chunks(ready.id)) == ready.chunk_count == 2


@pytest.mark.asyncio
async def test_provider_failure_is_durable_and_explicit_retry_reuses_source(workspace):
    workspace.embeddings.embed_texts.side_effect = LLMServiceException('Provider unavailable.')
    with pytest.raises(LLMServiceException):
        await workspace.ingest(pdf_content(), 'failure.pdf')
    failed = reopened(workspace).documents()[0]
    assert failed.status == 'error' and failed.can_retry and not failed.searchable
    assert workspace._path(failed).exists()
    assert workspace.vectors.count_document_chunks(failed.id) == 0
    workspace.embeddings.embed_texts.side_effect = embedding_service.embed_texts
    ready = await reopened(workspace).retry(failed.id)
    assert ready.id == failed.id and ready.content_sha256 == failed.content_sha256
    assert ready.created_at == failed.created_at and ready.status == 'ready'
    assert len(workspace.vectors.get_chunks_by_document(ready.id)) == 2
    # Retrying a successful operation does not embed it again.
    calls = workspace.embeddings.embed_texts.call_count
    assert (await workspace.retry(ready.id)).id == ready.id
    assert workspace.embeddings.embed_texts.call_count == calls


@pytest.mark.asyncio
async def test_partial_index_never_becomes_searchable_and_cleanup_recovers(workspace):
    workspace.vectors.partial_write = True
    workspace.vectors.fail_delete = True
    with pytest.raises(VectorStoreException):
        await workspace.ingest(pdf_content(), 'partial.pdf')
    failed = workspace.documents()[0]
    assert workspace.repository.get(failed.id).cleanup_pending
    assert workspace.vectors.count_document_chunks(failed.id) == 1
    from app.services.retrieval_service import retrieval_service
    assert await retrieval_service.retrieve_relevant_chunks('revenue', score_threshold=0) == ([], '')
    workspace.vectors.fail_delete = False
    workspace.embeddings.embed_texts = AsyncMock(side_effect=AssertionError('Recovery must not call the provider'))
    await reopened(workspace).recover()
    assert workspace.vectors.count_document_chunks(failed.id) == 0
    assert workspace.documents()[0].status == 'error'
    assert not workspace.repository.get(failed.id).cleanup_pending
    workspace.embeddings.embed_texts.assert_not_called()


@pytest.mark.asyncio
async def test_interrupted_file_write_is_recorded_and_partial_file_removed(workspace, monkeypatch):
    def fail_write(document, content):
        assert workspace.repository.get(document.id).document.status == 'processing'
        workspace.upload_directory.mkdir()
        path = workspace._path(document)
        path.with_name(path.name + '.part').write_bytes(content[:20])
        raise OSError('disk write failed')
    monkeypatch.setattr(workspace, '_write_source', fail_write)
    with pytest.raises(DocumentStorageException):
        await workspace.ingest(pdf_content(), 'disk.pdf')
    document = workspace.documents()[0]
    assert document.status == 'error' and not document.can_retry
    assert list(workspace.upload_directory.iterdir()) == []
    assert not workspace.repository.get(document.id).cleanup_pending


@pytest.mark.asyncio
async def test_startup_recovers_unfinished_ingestion_without_provider_calls(workspace):
    doc_id = str(uuid.uuid4())
    content = pdf_content()
    document = DocumentItem(id=doc_id, filename=f'{doc_id}_crash.pdf', original_filename='crash.pdf',
                            file_size_bytes=len(content), page_count=0, status='processing', content_sha256=hashlib.sha256(content).hexdigest())
    workspace.repository.create(document, workspace.vectors.COLLECTION_NAME)
    workspace._write_source(document, content)
    workspace.embeddings.embed_texts = AsyncMock(side_effect=AssertionError('Do not retry automatically'))
    restarted = reopened(workspace)
    await restarted.recover()
    interrupted = restarted.documents()[0]
    assert interrupted.status == 'error' and interrupted.can_retry
    assert restarted._path(interrupted).read_bytes() == content
    workspace.embeddings.embed_texts.assert_not_called()


@pytest.mark.asyncio
async def test_vector_delete_failure_hides_document_and_restart_finishes_deletion(workspace):
    ready = await workspace.ingest(pdf_content(), 'delete.pdf')
    workspace.vectors.fail_delete = True
    with pytest.raises(VectorStoreException):
        await workspace.delete(ready.id)
    assert workspace.repository.get(ready.id).document.status == 'deleting'
    assert workspace.repository.ready_ids(workspace.vectors.COLLECTION_NAME) == []
    from app.services.retrieval_service import retrieval_service
    assert await retrieval_service.retrieve_relevant_chunks('revenue', document_ids=[ready.id]) == ([], '')
    workspace.vectors.fail_delete = False
    restarted = reopened(workspace)
    await restarted.recover()
    assert restarted.documents() == []
    assert not restarted._path(ready).exists()
    assert workspace.vectors.count_document_chunks(ready.id) == 0
    assert restarted.repository.get(ready.id).document.status == 'deleted'
    await restarted.delete(ready.id)  # Durable idempotent tombstone.


@pytest.mark.asyncio
async def test_source_delete_failure_is_retryable_after_vectors_are_gone(workspace, monkeypatch):
    ready = await workspace.ingest(pdf_content(), 'delete-source.pdf')
    def fail(_): raise PermissionError('source busy')
    monkeypatch.setattr(workspace, '_remove_sources', fail)
    with pytest.raises(DocumentStorageException):
        await workspace.delete(ready.id)
    assert workspace.vectors.count_document_chunks(ready.id) == 0
    assert workspace._path(ready).exists()
    assert workspace.repository.get(ready.id).document.status == 'deleting'
    await reopened(workspace).recover()
    assert workspace.repository.get(ready.id).document.status == 'deleted'
    assert not workspace._path(ready).exists()


@pytest.mark.asyncio
async def test_corrupted_source_fails_closed_and_cannot_be_retried(workspace):
    ready = await workspace.ingest(pdf_content(), 'corrupt.pdf')
    workspace._path(ready).write_bytes(b'changed')
    await reopened(workspace).recover()
    record = workspace.repository.get(ready.id)
    assert record.document.status == 'error' and not record.document.can_retry
    assert workspace.vectors.count_document_chunks(ready.id) == 0
    with pytest.raises(HTTPException) as exc:
        await workspace.retry(ready.id)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_deleted_tombstone_is_not_resurrected_by_p0_import(workspace):
    ready = await workspace.ingest(pdf_content(), 'old.pdf')
    chunks = workspace.vectors.get_chunks_by_document(ready.id)
    await workspace.delete(ready.id)
    # Simulate an old index backup being restored after deletion.
    workspace.vectors.add_chunks(chunks, [[0.0]] * len(chunks))
    await reopened(workspace).recover()
    assert workspace.documents() == []
    assert workspace.repository.ready_ids(workspace.vectors.COLLECTION_NAME) == []
    assert workspace.repository.get(ready.id).document.status == 'deleted'


@pytest.mark.asyncio
async def test_p0_file_and_compatible_vectors_are_imported_without_reembedding(workspace):
    doc_id = str(uuid.uuid4())
    content = pdf_content()
    document = DocumentItem(id=doc_id, filename=f'{doc_id}_p0.pdf', original_filename='p0.pdf', file_size_bytes=len(content), page_count=2)
    workspace._write_source(document, content)
    pages, _ = pdf_service.extract_text_from_bytes(content)
    chunks = chunking_service.chunk_extracted_pages(doc_id, 'p0.pdf', pages)
    workspace.vectors.add_chunks(chunks, [[0.0]] * len(chunks))
    await workspace.recover()
    restored = workspace.documents()[0]
    assert restored.id == doc_id and restored.status == 'ready' and restored.searchable
    assert restored.content_sha256 == hashlib.sha256(content).hexdigest()
    workspace.embeddings.embed_texts.assert_not_called()


@pytest.mark.asyncio
async def test_reindex_preserves_source_and_cleans_the_recorded_old_index(workspace):
    ready = await workspace.ingest(pdf_content(), 'model-change.pdf')
    old_index = workspace.vectors.COLLECTION_NAME
    workspace.vectors.COLLECTION_NAME = 'index-two'
    assert not workspace.documents()[0].searchable
    assert workspace.documents()[0].can_retry
    result = await workspace.retry(ready.id)
    assert result.id == ready.id and result.searchable
    assert workspace.vectors.count_document_chunks(ready.id, old_index) == 0
    assert workspace.vectors.count_document_chunks(ready.id) == result.chunk_count
    assert workspace.repository.get(ready.id).index_name == 'index-two'


@pytest.mark.asyncio
async def test_deletion_uses_old_index_after_model_configuration_changes(workspace):
    ready = await workspace.ingest(pdf_content(), 'old-model.pdf')
    old_index = workspace.vectors.COLLECTION_NAME
    workspace.vectors.COLLECTION_NAME = 'index-two'
    await workspace.delete(ready.id)
    assert workspace.vectors.count_document_chunks(ready.id, old_index) == 0
    assert not workspace._path(ready).exists()


@pytest.mark.asyncio
@pytest.mark.parametrize('cancel_count', [1, 2])
async def test_cancellation_waits_for_index_thread_before_cleanup(workspace, monkeypatch, cancel_count):
    entered = threading.Event()
    finish = threading.Event()
    original = workspace.vectors.add_chunks
    def blocked_add(chunks, embeddings):
        entered.set()
        assert finish.wait(timeout=5)
        original(chunks, embeddings)
    monkeypatch.setattr(workspace.vectors, 'add_chunks', blocked_add)
    task = asyncio.create_task(workspace.ingest(pdf_content(), 'cancel.pdf'))
    assert await asyncio.wait_for(asyncio.to_thread(entered.wait, 3), timeout=4)
    for _ in range(cancel_count):
        task.cancel()
        await asyncio.sleep(0)
    assert not task.done()
    finish.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    failed = workspace.documents()[0]
    assert failed.status == 'error' and not failed.searchable
    assert workspace.vectors.count_document_chunks(failed.id) == 0


@pytest.mark.asyncio
async def test_retry_and_delete_are_serialized_for_the_same_document(workspace):
    workspace.embeddings.embed_texts.side_effect = LLMServiceException('Provider unavailable.')
    with pytest.raises(LLMServiceException): await workspace.ingest(pdf_content(), 'race.pdf')
    failed = workspace.documents()[0]
    entered = asyncio.Event()
    finish = asyncio.Event()
    async def embed(texts):
        entered.set()
        await finish.wait()
        return await embedding_service.embed_texts(texts)
    workspace.embeddings.embed_texts.side_effect = embed
    retry = asyncio.create_task(workspace.retry(failed.id))
    await entered.wait()
    deletion = asyncio.create_task(workspace.delete(failed.id))
    finish.set()
    await retry
    await deletion
    assert workspace.repository.get(failed.id).document.status == 'deleted'
    assert workspace.vectors.count_document_chunks(failed.id) == 0
    assert not workspace._path(failed).exists()


def test_second_writer_is_rejected_and_lock_is_released(tmp_path):
    with WorkspaceLock(tmp_path):
        with pytest.raises(RuntimeError, match='Another backend process'):
            WorkspaceLock(tmp_path).acquire()
    with WorkspaceLock(tmp_path):
        pass


@pytest.mark.asyncio
async def test_http_failure_exposes_retryable_metadata_and_delete_is_idempotent(workspace):
    workspace.embeddings.embed_texts.side_effect = LLMServiceException('Provider unavailable.')
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test', headers=AUTH_HEADERS) as client:
        response = await client.post('/api/v1/documents/upload', files={'file': ('retry.pdf', pdf_content(), 'application/pdf')})
        assert response.status_code == 502
        failed = (await client.get('/api/v1/documents')).json()['documents'][0]
        assert failed['status'] == 'error' and failed['can_retry']
        assert (await client.get(f"/api/v1/documents/{failed['id']}/chunks")).status_code == 409
        workspace.embeddings.embed_texts.side_effect = embedding_service.embed_texts
        retried = await client.post(f"/api/v1/documents/{failed['id']}/retry")
        assert retried.status_code == 200 and retried.json()['document']['id'] == failed['id']
        assert (await client.delete(f"/api/v1/documents/{failed['id']}")).status_code == 200
        assert (await client.delete(f"/api/v1/documents/{failed['id']}")).status_code == 200
        assert (await client.get(f"/api/v1/documents/{failed['id']}/chunks")).status_code == 404


def test_documents_and_deletion_survive_real_process_restarts(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    env = dict(os.environ, APP_MODE='demo', OPENAI_API_KEY='', WORKSPACE_ACCESS_TOKEN=TEST_TOKEN,
               CHROMA_PERSIST_DIRECTORY=str(tmp_path / 'vectors'), UPLOAD_DIRECTORY=str(tmp_path / 'uploads'),
               ANONYMIZED_TELEMETRY='False', SIMILARITY_SCORE_THRESHOLD='0')
    program = r'''
import json, os, sys
from fastapi.testclient import TestClient
from app.main import app
from app.core.identity import system_scope
from app.services.document_service import document_service
from app.services.vector_store import vector_store
headers = {'Authorization': 'Bearer ' + os.environ['WORKSPACE_ACCESS_TOKEN']}
with TestClient(app) as client:
    action = sys.argv[1]
    if action in {'crash-ingestion', 'crash-deletion'}:
        update = document_service.repository.update
        def crash_at_commit(document, **kwargs):
            if document.status == ('ready' if action == 'crash-ingestion' else 'deleted'):
                os._exit(23)
            return update(document, **kwargs)
        document_service.repository.update = crash_at_commit
        if action == 'crash-ingestion':
            client.post('/api/v1/documents/sample', headers=headers)
        else:
            client.delete('/api/v1/documents/' + sys.argv[2], headers=headers)
        raise AssertionError('Crash injection did not execute')
    elif action == 'state':
        with system_scope():
            docs = document_service.documents()
            doc_id = sys.argv[2] if len(sys.argv) > 2 else docs[0].id
            record = document_service.repository.get(doc_id)
        result = {'document': record.document.model_dump(mode='json'), 'vectors': vector_store.count_document_chunks(doc_id)}
    elif action == 'retry':
        response = client.post('/api/v1/documents/' + sys.argv[2] + '/retry', headers=headers)
        assert response.status_code == 200, response.text
        result = response.json()['document']
    elif action == 'create':
        response = client.post('/api/v1/documents/sample', headers=headers)
        assert response.status_code == 201, response.text
        result = response.json()['document']
    elif action == 'read':
        docs = client.get('/api/v1/documents', headers=headers).json()['documents']
        result = {'documents': docs}
        if docs:
            doc_id = docs[0]['id']
            chunks = client.get('/api/v1/documents/' + doc_id + '/chunks', headers=headers)
            assert chunks.status_code == 200
            query = client.post('/api/v1/documents/query', headers=headers, json={'query':'attention','document_ids':[doc_id],'score_threshold':0})
            result.update(chunks=chunks.json()['total'], hits=query.json()['total_results'])
    else:
        doc_id = sys.argv[2]
        assert client.delete('/api/v1/documents/' + doc_id, headers=headers).status_code == 200
        with system_scope():
            deleted = document_service.repository.get(doc_id)
        result = {'status': deleted.document.status, 'vectors': vector_store.count_document_chunks(doc_id)}
print('RESULT:' + json.dumps(result))
'''
    def run(action, *args):
        process = subprocess.run([sys.executable, '-c', program, action, *args], cwd=backend, env=env, capture_output=True, text=True, timeout=40)
        if action.startswith('crash-'):
            assert process.returncode == 23, process.stderr + process.stdout
            return None
        assert process.returncode == 0, process.stderr + process.stdout
        return json.loads(next(line[7:] for line in process.stdout.splitlines() if line.startswith('RESULT:')))
    created = run('create')
    after_restart = run('read')
    assert after_restart['documents'][0]['id'] == created['id']
    assert after_restart['documents'][0]['created_at'] == created['created_at']
    assert after_restart['chunks'] == created['chunk_count'] and after_restart['hits'] > 0
    assert run('delete', created['id']) == {'status': 'deleted', 'vectors': 0}
    assert run('read')['documents'] == []

    # Kill the process after vector upsert but before marking the document ready.
    run('crash-ingestion')
    interrupted = run('state')
    assert interrupted['document']['status'] == 'error'
    assert interrupted['document']['can_retry'] and interrupted['vectors'] == 0
    doc_id = interrupted['document']['id']
    retried = run('retry', doc_id)
    assert retried['id'] == doc_id and retried['status'] == 'ready'

    # Kill it after source/vector deletion but before the tombstone commit.
    run('crash-deletion', doc_id)
    recovered = run('state', doc_id)
    assert recovered['document']['status'] == 'deleted' and recovered['vectors'] == 0
    assert run('read')['documents'] == []


@pytest.mark.asyncio
async def test_metadata_commit_failure_removes_index_and_retains_retryable_source(workspace, monkeypatch):
    update = workspace.repository.update
    def fail_ready(document, **kwargs):
        if document.status == 'ready':
            raise DocumentStorageException('Metadata commit failed.')
        return update(document, **kwargs)
    monkeypatch.setattr(workspace.repository, 'update', fail_ready)
    with pytest.raises(DocumentStorageException):
        await workspace.ingest(pdf_content(), 'commit-failure.pdf')
    failed = workspace.documents()[0]
    assert failed.status == 'error' and failed.can_retry
    assert workspace.vectors.count_document_chunks(failed.id) == 0
    assert workspace._path(failed).exists()


@pytest.mark.asyncio
async def test_deletion_tombstone_commit_failure_is_finished_on_restart(workspace, monkeypatch):
    ready = await workspace.ingest(pdf_content(), 'delete-commit.pdf')
    update = workspace.repository.update
    def fail_deleted(document, **kwargs):
        if document.status == 'deleted':
            raise DocumentStorageException('Metadata commit failed.')
        return update(document, **kwargs)
    monkeypatch.setattr(workspace.repository, 'update', fail_deleted)
    with pytest.raises(DocumentStorageException):
        await workspace.delete(ready.id)
    assert workspace.repository.get(ready.id).document.status == 'deleting'
    assert workspace.vectors.count_document_chunks(ready.id) == 0
    assert not workspace._path(ready).exists()
    restarted = reopened(workspace)
    await restarted.recover()
    assert restarted.repository.get(ready.id).document.status == 'deleted'


@pytest.mark.asyncio
async def test_concurrent_deletion_drops_stale_retrieval_results(workspace, monkeypatch):
    from app.services.retrieval_service import retrieval_service
    ready = await workspace.ingest(pdf_content(), 'concurrent-delete.pdf')
    original = workspace.vectors.query_similar_chunks
    def query_then_delete(**kwargs):
        chunks = original(**kwargs)
        record = workspace.repository.get(ready.id)
        deleting = record.document.model_copy(update={'status': 'deleting'})
        workspace.repository.update(deleting, expected={'ready'}, cleanup_pending=True)
        return chunks
    monkeypatch.setattr(workspace.vectors, 'query_similar_chunks', query_then_delete)
    assert await retrieval_service.retrieve_relevant_chunks('revenue', score_threshold=0) == ([], '')


def test_storage_paths_are_independent_of_process_working_directory(tmp_path, monkeypatch):
    from app.core.config import Settings
    one = Settings(_env_file=None, APP_MODE='demo', CHROMA_PERSIST_DIRECTORY='data/path-check', UPLOAD_DIRECTORY='data/upload-check')
    monkeypatch.chdir(tmp_path)
    two = Settings(_env_file=None, APP_MODE='demo', CHROMA_PERSIST_DIRECTORY='data/path-check', UPLOAD_DIRECTORY='data/upload-check')
    assert one.CHROMA_PERSIST_DIRECTORY == two.CHROMA_PERSIST_DIRECTORY
    assert one.UPLOAD_DIRECTORY == two.UPLOAD_DIRECTORY

@pytest.mark.asyncio
async def test_corrupted_p0_source_becomes_visible_error_instead_of_breaking_startup(workspace):
    ready = await workspace.ingest(pdf_content(), 'bad-p0.pdf')
    # Simulate P0 metadata being absent while its versioned vectors remain.
    with workspace.repository.connection() as db:
        db.execute('DELETE FROM documents WHERE id=?', (ready.id,))
    workspace._path(ready).write_bytes(b'%PDF-1.7\nnot-a-valid-document')
    await reopened(workspace).recover()
    recovered = workspace.repository.get(ready.id)
    assert recovered.document.status == 'error'
    assert not recovered.document.can_retry and recovered.document.error_message.startswith('This PDF is damaged')
    assert workspace.vectors.count_document_chunks(ready.id) == 0


@pytest.mark.asyncio
async def test_source_restoration_updates_retry_availability_on_restart(workspace):
    content = pdf_content()
    ready = await workspace.ingest(content, 'restore.pdf')
    workspace._path(ready).unlink()
    await reopened(workspace).recover()
    assert not workspace.repository.get(ready.id).document.can_retry
    workspace._path(ready).write_bytes(content)
    await reopened(workspace).recover()
    assert workspace.repository.get(ready.id).document.can_retry
    assert (await workspace.retry(ready.id)).status == 'ready'


@pytest.mark.asyncio
async def test_readiness_fails_when_metadata_database_is_unavailable(monkeypatch):
    from app.api.v1.endpoints import health
    def fail(): raise DocumentStorageException('Storage unavailable.')
    monkeypatch.setattr(health.document_repository, 'ping', fail)
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        response = await client.get('/api/v1/ready')
        assert response.status_code == 503
        assert response.json()['storage']['metadata_database_ready'] is False
        assert (await client.get('/api/v1/health')).status_code == 200


@pytest.mark.asyncio
async def test_retry_cleans_retained_partial_file_before_ready(workspace):
    workspace.embeddings.embed_texts.side_effect = LLMServiceException('Provider unavailable.')
    with pytest.raises(LLMServiceException):
        await workspace.ingest(pdf_content(), 'retained-partial.pdf')
    failed = workspace.documents()[0]
    source = workspace._path(failed)
    partial = source.with_name(source.name + '.part')
    partial.write_bytes(b'interrupted write')
    workspace.embeddings.embed_texts.side_effect = embedding_service.embed_texts
    assert (await workspace.retry(failed.id)).status == 'ready'
    assert not partial.exists()


@pytest.mark.asyncio
async def test_legacy_offsets_are_preserved_until_explicit_rebuild_without_provider_calls(workspace):
    from app.services.citation_service import citation_service
    content = pdf_content()
    ready = await workspace.ingest(content, 'legacy-offsets.pdf')
    old_index = workspace.vectors.COLLECTION_NAME
    legacy_chunks = workspace.vectors.get_chunks_by_document(ready.id)
    workspace.vectors.indexes[old_index] = {
        chunk.chunk_id: chunk.model_copy(update={'char_start': 0, 'char_end': 999, 'chunking_version': None})
        for chunk in legacy_chunks
    }
    workspace.vectors.COLLECTION_NAME = 'corrected-spans-index'
    workspace.embeddings.embed_texts.reset_mock()
    restarted = reopened(workspace)
    await restarted.recover()
    before = restarted.documents()[0]
    assert before.id == ready.id and before.created_at == ready.created_at
    assert before.status == 'ready' and not before.searchable and before.can_retry
    assert before.index_id == old_index
    assert restarted._path(before).read_bytes() == content
    assert workspace.vectors.count_document_chunks(ready.id, old_index) == ready.chunk_count
    workspace.embeddings.embed_texts.assert_not_called()
    rebuilt = await restarted.retry(ready.id)
    assert rebuilt.id == ready.id and rebuilt.content_sha256 == ready.content_sha256
    assert rebuilt.searchable and workspace.vectors.count_document_chunks(ready.id, old_index) == 0
    assert rebuilt.index_id == workspace.vectors.COLLECTION_NAME and rebuilt.index_id != before.index_id
    citations = citation_service.generate_grounded_citations(await restarted.chunks(ready.id))
    pages, _ = pdf_service.extract_text_from_bytes(content)
    page_text = {page.page_number: page.text for page in pages}
    for citation in citations:
        assert page_text[citation.page_number][citation.char_start:citation.char_end] == citation.snippet

@pytest.mark.asyncio
async def test_explicit_force_rebuild_repairs_current_index_without_changing_document_identity(workspace):
    ready = await workspace.ingest(pdf_content(), 'rebuild-current.pdf')
    workspace.vectors.indexes[workspace.vectors.COLLECTION_NAME] = {}
    # Ordinary retry remains idempotent; explicit force is required for a ready record.
    calls = workspace.embeddings.embed_texts.call_count
    assert (await workspace.retry(ready.id)).id == ready.id
    assert workspace.embeddings.embed_texts.call_count == calls
    rebuilt = await workspace.retry(ready.id, force=True)
    assert rebuilt.id == ready.id and rebuilt.content_sha256 == ready.content_sha256
    assert rebuilt.created_at == ready.created_at and rebuilt.index_id == ready.index_id
    assert workspace.vectors.count_document_chunks(ready.id) == rebuilt.chunk_count
    assert workspace.embeddings.embed_texts.call_count == calls + 1


@pytest.mark.asyncio
async def test_readable_names_never_become_paths_and_survive_a_restart(workspace):
    one = await workspace.ingest(pdf_content(), '\u65e5\u672c\u8a9e.pdf')
    two = await workspace.ingest(pdf_content(), '\u4e2d\u6587\u66f8.pdf')
    hostile = await workspace.ingest(pdf_content(), '../../outside.pdf')
    assert [item.filename for item in (one, two)] == [f'{one.id}____.pdf', f'{two.id}____.pdf']
    root = workspace.upload_directory.resolve()
    assert {path.name for path in root.iterdir()} == {item.filename for item in (one, two, hostile)}
    assert all(workspace._path(item).resolve().parent == root for item in (one, two, hostile))
    again = reopened(workspace)
    await again.recover()
    assert {item.id: item.original_filename for item in again.documents()}[one.id] == '\u65e5\u672c\u8a9e.pdf'
    assert {chunk.doc_name for chunk in await again.chunks(two.id)} == {'\u4e2d\u6587\u66f8.pdf'}


@pytest.mark.asyncio
async def test_documents_stored_before_readable_names_still_open_rebuild_and_delete(workspace):
    content, doc_id = pdf_content(), str(uuid.uuid4())
    legacy = DocumentItem(id=doc_id, filename=f'{doc_id}_QA-___.pdf', original_filename='QA-___.pdf', file_size_bytes=len(content),
                          page_count=0, status='error', can_retry=True, content_sha256=hashlib.sha256(content).hexdigest())
    workspace.repository.create(legacy, workspace.vectors.COLLECTION_NAME)
    workspace._write_source(legacy, content)
    rebuilt = await workspace.retry(doc_id)
    assert (rebuilt.status, rebuilt.filename, rebuilt.original_filename) == ('ready', legacy.filename, 'QA-___.pdf')
    assert await workspace.chunks(doc_id)
    await workspace.delete(doc_id)
    assert not workspace._path(legacy).exists() and workspace.documents() == []
