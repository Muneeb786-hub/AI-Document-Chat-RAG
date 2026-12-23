"""Private durable votes are unverified client reports, never answer/citation proof."""
import hashlib
import json
import time
import uuid
import pytest
from fastapi import HTTPException
from httpx import ASGITransport,AsyncClient
from pydantic import SecretStr
from app.core.config import settings
from app.core.identity import owner_context, system_scope
from app.main import app
from app.models.schemas import DocumentItem
from app.services.document_repository import DocumentRepository
from app.services.feedback_service import FeedbackService
from tests.test_private_corpora import TOKENS


def create(repository,owner):
    document=DocumentItem(id=str(uuid.uuid4()),filename='synthetic.pdf',original_filename='synthetic.pdf',file_size_bytes=10,page_count=1,status='ready')
    context=owner_context.set(owner)
    try: repository.create(document,'synthetic-index',cleanup_pending=False)
    finally: owner_context.reset(context)
    return document


def test_feedback_is_private_durable_bound_to_response_and_deleted_with_source(tmp_path):
    path=tmp_path/'documents.sqlite3'
    repository=DocumentRepository(path)
    alice,bob=create(repository,'alice'),create(repository,'bob')
    service=FeedbackService(repository)
    message=str(uuid.uuid4())
    context=owner_context.set('alice')
    try:
        service.save(message,'a'*64,'up',[alice.id])
        reopened=FeedbackService(DocumentRepository(path))
        assert reopened.get(message)['rating']=='up'
        assert reopened.get(message)['verification']=='client_reported'
        reopened.save(message,'a'*64,'down',[alice.id])
        with pytest.raises(HTTPException) as error: reopened.save(message,'b'*64,'up',[alice.id])
        assert error.value.status_code==409
        with pytest.raises(HTTPException): reopened.save(str(uuid.uuid4()),'a'*64,'up',[bob.id])
    finally: owner_context.reset(context)
    context=owner_context.set('bob')
    try:
        with pytest.raises(HTTPException): service.get(message)
        service.delete(message)
    finally: owner_context.reset(context)
    context=owner_context.set('alice')
    try:
        assert service.get(message)['rating']=='down'
        repository.update(alice.model_copy(update={'status':'deleting'}),expected={'ready'})
        with pytest.raises(HTTPException): service.get(message)
    finally: owner_context.reset(context)
    assert b'client question text' not in path.read_bytes()


def test_feedback_retention_and_anonymous_rejection(tmp_path):
    repository=DocumentRepository(tmp_path/'metadata.sqlite3')
    document=create(repository,'alice')
    service=FeedbackService(repository)
    with pytest.raises(HTTPException): service.save(str(uuid.uuid4()),'a'*64,'up',[document.id])
    context=owner_context.set('alice')
    try:
        message=str(uuid.uuid4())
        service.save(message,'a'*64,'up',[document.id])
        with repository.connection() as db: db.execute('UPDATE feedback SET updated_at=?',(time.time()-91*86400,))
        with pytest.raises(HTTPException): service.get(message)
        with repository.connection() as db: assert db.execute('SELECT COUNT(*) FROM feedback_sources').fetchone()[0]==0
    finally: owner_context.reset(context)


@pytest.mark.asyncio
async def test_feedback_api_rejects_foreign_ids_and_raw_payload_fields(tmp_path,monkeypatch):
    from app.api.v1.endpoints import documents
    repository=DocumentRepository(tmp_path/'metadata.sqlite3')
    alice,bob=create(repository,'alice'),create(repository,'bob')
    monkeypatch.setattr(documents.document_service,'repository',repository)
    registry={owner:{'token_sha256':hashlib.sha256(token.encode()).hexdigest(),'expires_at':int(time.time())+3600} for owner,token in TOKENS.items()}
    monkeypatch.setattr(settings,'USER_CREDENTIALS',SecretStr(json.dumps(registry)))
    message=str(uuid.uuid4()); path='/api/v1/feedback/'+message
    payload={'rating':'up','answer_sha256':'a'*64,'document_ids':[alice.id]}
    headers=lambda owner:{'Authorization':'Bearer '+TOKENS[owner]}
    async with AsyncClient(transport=ASGITransport(app=app),base_url='http://test') as client:
        assert (await client.put(path,json=payload)).status_code==401
        assert (await client.put(path,headers=headers('alice'),json=payload | {'answer':'private raw text'})).status_code==422
        assert (await client.put(path,headers=headers('alice'),json=payload | {'document_ids':[bob.id]})).status_code==404
        assert (await client.put(path,headers=headers('alice'),json=payload)).json()['rating']=='up'
        assert (await client.get(path,headers=headers('bob'))).status_code==404
        assert (await client.delete(path,headers=headers('bob'))).status_code==204
        assert (await client.get(path,headers=headers('alice'))).json()['rating']=='up'
        assert (await client.delete(path,headers=headers('alice'))).status_code==204
        assert (await client.get(path,headers=headers('alice'))).status_code==404


def test_explicit_legacy_owner_migration_preserves_votes(tmp_path):
    repository=DocumentRepository(tmp_path/'metadata.sqlite3')
    document=create(repository,'legacy')
    message=str(uuid.uuid4()); context=owner_context.set('legacy')
    try: FeedbackService(repository).save(message,'a'*64,'up',[document.id])
    finally: owner_context.reset(context)
    with system_scope(): repository.assign_legacy('alice')
    context=owner_context.set('alice')
    try:
        assert FeedbackService(repository).get(message)['document_ids']==[document.id]
    finally: owner_context.reset(context)


def test_cleanup_removes_all_references_for_affected_votes_only(tmp_path):
    repository=DocumentRepository(tmp_path/'metadata.sqlite3')
    first,second=create(repository,'alice'),create(repository,'alice')
    service=FeedbackService(repository)
    affected,unrelated=str(uuid.uuid4()),str(uuid.uuid4())
    context=owner_context.set('alice')
    try:
        service.save(affected,'a'*64,'up',[first.id,second.id])
        service.save(unrelated,'b'*64,'down',[second.id])
        repository.update(first.model_copy(update={'status':'deleting'}),expected={'ready'})
        with pytest.raises(HTTPException): service.get(affected)
        assert service.get(unrelated)['rating']=='down'
        with repository.connection() as db:
            assert db.execute('SELECT COUNT(*) FROM feedback_sources WHERE message_id=?',(affected,)).fetchone()[0]==0
            assert db.execute('SELECT COUNT(*) FROM feedback_sources').fetchone()[0]==1
    finally: owner_context.reset(context)
