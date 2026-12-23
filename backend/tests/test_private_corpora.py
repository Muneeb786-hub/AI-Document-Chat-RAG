"""Adversarial two-user isolation using real PDFs, SQLite, Chroma and request guards."""
import asyncio
import hashlib
import json
import time
from unittest.mock import AsyncMock
import fitz
import pytest
from pydantic import SecretStr
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.core.config import settings
from app.core.identity import owner_context
from app.services.document_repository import DocumentRepository
from app.services.document_service import DocumentService
from app.services.vector_store import ChromaVectorStore

TOKENS = {'alice':'alice-personal-token-'+'a'*40,'bob':'bob-personal-token-'+'b'*40}


def pdf(text):
    with fitz.open() as document:
        document.new_page().insert_text((50,72),text)
        return document.tobytes()


@pytest.mark.asyncio
async def test_private_users_cannot_read_query_modify_or_delete_each_others_documents(tmp_path,monkeypatch):
    from app.api.v1.endpoints import documents
    from app.services import retrieval_service as retrieval
    registry = {owner:{'token_sha256':hashlib.sha256(token.encode()).hexdigest(),'expires_at':int(time.time())+3600}
                for owner,token in TOKENS.items()}
    monkeypatch.setattr(settings,'USER_CREDENTIALS',SecretStr(json.dumps(registry)))
    monkeypatch.setattr(settings,'CHROMA_PERSIST_DIRECTORY',str(tmp_path/'vectors'))
    repository = DocumentRepository(tmp_path/'metadata.sqlite3')
    vectors = ChromaVectorStore()
    service = DocumentService(repository,tmp_path/'uploads',vectors=vectors)
    monkeypatch.setattr(documents,'document_service',service)
    monkeypatch.setattr(retrieval,'document_repository',repository)
    monkeypatch.setattr(retrieval,'vector_store',vectors)
    async with AsyncClient(transport=ASGITransport(app=app),base_url='http://test') as client:
        def headers(owner): return {'Authorization':'Bearer '+TOKENS[owner]}
        async def upload(owner,text):
            response = await client.post('/api/v1/documents/upload',headers=headers(owner),files={'file':('same.pdf',pdf(text),'application/pdf')})
            assert response.status_code == 201,response.text
            return response.json()['document']
        alice,bob = await asyncio.gather(upload('alice','Alice private backups last 14 days.'),upload('bob','Bob private backups last 30 days.'))
        for owner,own,foreign in [('alice',alice,bob),('bob',bob,alice)]:
            session = await client.get('/api/v1/session',headers=headers(owner))
            assert session.json()['access'] == 'private_corpus' and session.json()['owner_id'] == owner
            listing = await client.get('/api/v1/documents',headers=headers(owner))
            assert [d['id'] for d in listing.json()['documents']] == [own['id']]
            forged = await client.get('/api/v1/documents',headers=headers(owner) | {'X-Owner-ID':'alice','X-Workspace-ID':'alice'})
            assert [d['id'] for d in forged.json()['documents']] == [own['id']]
            compared = await client.post('/api/v1/documents/compare',headers=headers(owner),json={'document_ids':[own['id'],foreign['id']],'comparison_topic':'private backups'})
            assert compared.status_code == 404,compared.text
            assert ('Bob private' if owner=='alice' else 'Alice private') not in compared.text
            from app.services.llm_service import llm_service
            provider = AsyncMock(side_effect=AssertionError('Foreign evidence must not reach generation'))
            with monkeypatch.context() as scoped:
                scoped.setattr(settings,'APP_MODE','live')
                scoped.setattr(llm_service,'generate_response',provider)
                extraction = await client.post('/api/v1/chat/extract',headers=headers(owner),json={'query':'private backups','document_ids':[foreign['id']]})
                assert extraction.status_code == 422,extraction.text
                provider.assert_not_called()
            for method,path in [('GET',f"/documents/{foreign['id']}/chunks"),('DELETE',f"/documents/{foreign['id']}"),('POST',f"/documents/{foreign['id']}/retry?force=true")]:
                response = await client.request(method,'/api/v1'+path,headers=headers(owner))
                assert response.status_code == 404,response.text
            for path in ['/documents/query','/chat/query','/chat/stream']:
                result = await client.post('/api/v1'+path,headers=headers(owner),json={'query':'private backups','document_ids':[foreign['id']], 'score_threshold':0})
                assert result.status_code == 200,result.text
                assert foreign['id'] not in result.text and ('Bob private' if owner=='alice' else 'Alice private') not in result.text
            all_results = await client.post('/api/v1/documents/query',headers=headers(owner),json={'query':'private backups','score_threshold':0})
            assert {c['doc_id'] for c in all_results.json()['chunks']} == {own['id']}
        # Reopening and system recovery preserve durable ownership.
        restarted = DocumentService(DocumentRepository(repository.database_path),service.upload_directory,vectors=vectors)
        await restarted.recover()
        for owner,own in [('alice',alice),('bob',bob)]:
            context = owner_context.set(owner)
            try:
                assert [d.id for d in restarted.documents()] == [own['id']]
                assert restarted.repository.ready_ids(vectors.COLLECTION_NAME) == [own['id']]
            finally:
                owner_context.reset(context)
        # Rotation/revocation and expiration remove access without changing document ownership.
        registry['alice']['expires_at'] = 1
        monkeypatch.setattr(settings,'USER_CREDENTIALS',SecretStr(json.dumps(registry)))
        assert (await client.get('/api/v1/documents',headers=headers('alice'))).status_code == 401
        assert (await client.get('/api/v1/documents',headers={'Authorization':'Bearer '+settings.WORKSPACE_ACCESS_TOKEN.get_secret_value()})).status_code == 401
        del registry['bob']
        monkeypatch.setattr(settings,'USER_CREDENTIALS',SecretStr(json.dumps(registry)))
        assert (await client.get('/api/v1/documents',headers=headers('bob'))).status_code == 401
    assert owner_context.get() == 'legacy'  # Restored to the test's own scope after every request.


def test_legacy_migration_and_scoped_updates_never_change_ownership(tmp_path,offline_scope):
    from app.models.schemas import DocumentItem
    repository = DocumentRepository(tmp_path/'metadata.sqlite3')
    document = DocumentItem(id='original',filename='source.pdf',original_filename='source.pdf',file_size_bytes=1,page_count=1)
    repository.create(document,'index')
    repository.assign_legacy('alice')
    assert repository.owners() == {'alice'}
    context = owner_context.set('bob')
    try:
        assert repository.get('original') is None
        with pytest.raises(RuntimeError):
            repository.update(document,expected={'ready'})
        with pytest.raises(RuntimeError):
            repository.assign_legacy('bob')
    finally:
        owner_context.reset(context)
    assert repository.owners() == {'alice'}


def test_startup_requires_explicit_legacy_owner_and_blocks_shared_downgrade(tmp_path,monkeypatch,offline_scope):
    from app.core.identity import prepare_ownership
    from app.models.schemas import DocumentItem
    repository = DocumentRepository(tmp_path/'metadata.sqlite3')
    original = DocumentItem(id='original',filename='source.pdf',original_filename='source.pdf',file_size_bytes=1,page_count=1)
    repository.create(original,'index')
    configuration = {'alice':{'token_sha256':hashlib.sha256(TOKENS['alice'].encode()).hexdigest(),'expires_at':int(time.time())+3600}}
    monkeypatch.setattr(settings,'USER_CREDENTIALS',SecretStr(json.dumps(configuration)))
    monkeypatch.setattr(settings,'LEGACY_OWNER_ID','')
    with pytest.raises(RuntimeError,match='LEGACY_OWNER_ID'):
        prepare_ownership(repository)
    assert repository.owners() == {'legacy'}
    monkeypatch.setattr(settings,'LEGACY_OWNER_ID','alice')
    prepare_ownership(repository)
    assert repository.owners() == {'alice'}
    assert repository.get('original').document.created_at == original.created_at
    monkeypatch.setattr(settings,'USER_CREDENTIALS',SecretStr(''))
    with pytest.raises(RuntimeError,match='downgrade'):
        prepare_ownership(repository)


def test_invalid_identity_configuration_never_falls_back_to_shared_access(monkeypatch):
    from app.core.auth import check_workspace_token
    monkeypatch.setattr(settings,'USER_CREDENTIALS',SecretStr('{private-invalid-configuration'))
    with pytest.raises(RuntimeError) as error:
        check_workspace_token('Bearer '+settings.WORKSPACE_ACCESS_TOKEN.get_secret_value())
    assert 'private-invalid' not in str(error.value)
