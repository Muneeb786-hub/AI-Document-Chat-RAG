"""Additional language/scale regressions, explicitly not an independent semantic benchmark."""
from pathlib import Path
from unittest.mock import AsyncMock
import fitz
import pytest
from app.core.config import settings
from app.services.document_repository import DocumentRepository
from app.services.document_service import DocumentService
from app.services.vector_store import ChromaVectorStore
from app.services.retrieval_service import retrieval_service
from app.services.rag_service import rag_service
from app.services.llm_service import llm_service
from app.services.embedding_service import embedding_service
from app.services.citation_service import citation_service
from evaluation.scoring import load_dataset,score
from evaluation.corpus import ingest_corpus,evidence_recall
from tests.test_evaluation import gold_response


def isolated_service(tmp_path,monkeypatch):
    from app.services import retrieval_service as module
    monkeypatch.setattr(settings,'CHROMA_PERSIST_DIRECTORY',str(tmp_path/'vectors'))
    vectors=ChromaVectorStore()
    repository=DocumentRepository(tmp_path/'metadata.sqlite3')
    service=DocumentService(repository,tmp_path/'uploads',vectors=vectors)
    monkeypatch.setattr(module,'document_repository',repository)
    monkeypatch.setattr(module,'vector_store',vectors)
    return service


@pytest.mark.asyncio
async def test_multilingual_retrieval_citations_and_scripted_refusal(tmp_path,monkeypatch):
    service=isolated_service(tmp_path,monkeypatch)
    dataset=load_dataset(Path(__file__).resolve().parents[1]/'evaluation/multilingual.json')
    cases,pages=await ingest_corpus(service,dataset)
    for case in cases:
        chunks,_=await retrieval_service.retrieve_relevant_chunks(case['question'],case['document_ids'],top_k=1,score_threshold=0.1)
        if case['claims']: assert evidence_recall(case,chunks) == 1, case['id']
        sources=citation_service.generate_grounded_citations(chunks,query=case['question'])
        answer=gold_response(case,sources)
        with monkeypatch.context() as context:
            context.setattr(settings,'APP_MODE','live')
            context.setattr(embedding_service,'embed_query',AsyncMock(return_value=embedding_service._demo_vector(case['question'])))
            context.setattr(llm_service,'generate_response',AsyncMock(return_value=answer['answer']))
            result=await rag_service.query_rag_sync(case['question'],case['document_ids'],top_k=1,score_threshold=0.1)
        assert score(case,result.model_dump(),pages)['passed'],case['id']


@pytest.mark.asyncio
async def test_retrieval_with_150_distractor_pages_survives_restart_and_deletion(tmp_path,monkeypatch):
    service=isolated_service(tmp_path,monkeypatch)
    with fitz.open() as pdf:
        for number in range(150):
            pdf.new_page().insert_text((50,72),f'Project decoy{number} retains development logs for {number+1} days.')
        decoy=await service.ingest(pdf.tobytes(),'operations.pdf')
    with fitz.open() as pdf:
        pdf.new_page().insert_text((50,72),'Vega production backups are retained for 42 days.')
        target=await service.ingest(pdf.tobytes(),'operations.pdf')
    assert decoy.chunk_count >= 150
    before={d.id:d.content_sha256 for d in service.documents()}
    await service.recover()
    result,_=await retrieval_service.retrieve_relevant_chunks('How many days are Vega production backups retained?',top_k=1,score_threshold=0.1)
    assert result[0].doc_id == target.id
    citation=citation_service.generate_grounded_citations(result)[0]
    assert '42 days' in citation.snippet
    assert {d.id:d.content_sha256 for d in service.documents()} == before
    await service.delete(target.id)
    result,_=await retrieval_service.retrieve_relevant_chunks('Vega production backups',document_ids=[target.id],score_threshold=0)
    assert result == []
