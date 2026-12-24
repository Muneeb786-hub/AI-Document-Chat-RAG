"""Medium-finding regressions: real worker limits, persistent quotas and provider boundaries."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import types
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from starlette.requests import Request
from app.core.config import settings, Settings
from app.core.identity import owner_context
from app.core.exceptions import DocumentProcessingException, LLMServiceException, InvalidFileException
from app.core.rate_limiter import PersistentRateLimiter
from app.services.pdf_service import pdf_service
from app.services.embedding_service import OpenAIEmbeddingService
from app.services.llm_service import OpenAILLMService
from tests.test_pdf_extraction import create_test_pdf_bytes


def peer():
    return Request({'type':'http','client':('192.0.2.1',1234),'headers':[(b'x-forwarded-for',b'untrusted')]})


def test_quotas_are_atomic_survive_reopen_and_scope_to_authenticated_owner(tmp_path):
    path = tmp_path/'quota.sqlite3'
    limiter = PersistentRateLimiter('uploads',3,path)
    def consume(_):
        token=owner_context.set('alice')
        try: return limiter.check_rate_limit(peer())[0]
        finally: owner_context.reset(token)
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(consume,range(12))) == 3
    reopened = PersistentRateLimiter('uploads',3,path)
    token=owner_context.set('alice')
    try:
        assert not reopened.check_rate_limit(peer())[0]
    finally: owner_context.reset(token)
    token=owner_context.set('bob')
    try: assert reopened.check_rate_limit(peer())[0]
    finally: owner_context.reset(token)
    assert b'alice' not in path.read_bytes() and b'192.0.2.1' not in path.read_bytes()


def test_quota_storage_failure_does_not_allow_requests(tmp_path):
    path=tmp_path/'quota.sqlite3'
    path.write_bytes(b'corrupted')
    with pytest.raises(HTTPException) as error:
        PersistentRateLimiter('chat',1,path).check_rate_limit(peer())
    assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_capacity_rejects_excess_work_and_releases_on_cancellation(monkeypatch):
    from app.core.request_guard import RequestGuardMiddleware
    from tests.conftest import AUTH_HEADERS
    entered, release = asyncio.Event(), asyncio.Event()
    async def inner(scope,receive,send):
        entered.set()
        await release.wait()
    guard=RequestGuardMiddleware(inner)
    monkeypatch.setattr(settings,'MAX_CONCURRENT_QUERIES',1)
    scope={'type':'http','method':'POST','path':'/api/v1/chat/stream',
           'headers':[(b'authorization',AUTH_HEADERS['Authorization'].encode())]}
    async def receive(): return {'type':'http.request','body':b'', 'more_body':False}
    messages=[]
    async def send(message): messages.append(message)
    task=asyncio.create_task(guard(scope,receive,send))
    await entered.wait()
    await guard(scope,receive,send)
    assert messages[0]['status'] == 429
    task.cancel()
    with pytest.raises(asyncio.CancelledError): await task
    assert guard.active == {'query':0,'ingestion':0}
    release.set()
    await guard(scope,receive,send)
    assert guard.active['query'] == 0


def test_parser_preserves_offsets_and_never_inherits_private_configuration(monkeypatch):
    import app.services.pdf_service as module
    original=module.subprocess.Popen
    configurations=[]
    def launch(*args,**kwargs):
        configurations.append(kwargs)
        return original(*args,**kwargs)
    monkeypatch.setenv('OPENAI_API_KEY','synthetic-private-value')
    monkeypatch.setattr(module.subprocess,'Popen',launch)
    pages,metadata=pdf_service.extract_text_from_bytes(create_test_pdf_bytes(), 'private-customer-name.pdf')
    assert metadata['page_count'] == 2 and pages[0].char_count == len(pages[0].text)
    assert configurations[0]['close_fds'] and 'OPENAI_API_KEY' not in configurations[0]['env']
    assert configurations[0]['cwd'] != str(Path.cwd())


def test_parser_timeout_kills_reaps_and_recovers(tmp_path,monkeypatch):
    import app.services.pdf_service as module
    original=module.subprocess.Popen
    worker=tmp_path/'sleep.py'
    worker.write_text('import time; time.sleep(60)')
    processes=[]
    def launch(command,**kwargs):
        process=original([sys.executable,'-I',str(worker)],**kwargs)
        processes.append(process)
        return process
    with monkeypatch.context() as context:
        context.setattr(settings,'PDF_TIMEOUT_SECONDS',1)
        context.setattr(module.subprocess,'Popen',launch)
        with pytest.raises(DocumentProcessingException,match='too complex') as refused:
            pdf_service.extract_text_from_bytes(create_test_pdf_bytes())
        assert refused.value.context == {'reason':'time'}
    assert processes[0].poll() is not None
    assert len(pdf_service.extract_text_from_bytes(create_test_pdf_bytes())[0]) == 2


@pytest.mark.skipif(sys.platform != 'linux', reason='Verifies Linux syscall and address-space limits')
def test_worker_hard_limits_deny_new_files_sockets_and_large_allocations(tmp_path):
    worker=Path(__file__).resolve().parents[1]/'app/services/pdf_worker.py'
    marker=tmp_path/'private-marker'
    marker.write_text('synthetic-private-file')
    code = """
import json,runpy,socket,sys
worker=runpy.run_path(sys.argv[1])
worker['resource_limits'](2,128*1024*1024,1024*1024)
worker['close_descriptor_budget']()
worker['deny_unsafe_syscalls']()
# Closing stdin must not bypass the descriptor limit by freeing descriptor zero.
import os
os.close(0)
checks=[]
for operation in (lambda:open('/etc/passwd'),lambda:socket.socket(),lambda:bytearray(256*1024*1024),lambda:os.unlink(sys.argv[2]),lambda:os.kill(os.getppid(),0)):
    try: operation()
    except (OSError,MemoryError): checks.append(True)
    else: checks.append(False)
print(json.dumps(checks))
"""
    result=subprocess.run([sys.executable,'-I','-c',code,str(worker),str(marker)],capture_output=True,text=True,timeout=10)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [True,True,True,True,True]
    assert marker.read_text() == 'synthetic-private-file'


@pytest.mark.skipif(sys.platform != 'darwin', reason='Verifies native macOS parser supervision')
def test_macos_parser_accepts_pdf_and_reaps_worker_over_memory_budget(monkeypatch):
    import app.services.pdf_service as module
    import fitz

    with fitz.open() as pdf:
        for _ in range(150):
            pdf.new_page().insert_text((50, 72), 'Synthetic parser input larger than a pipe buffer.')
        content = pdf.tobytes()
    assert len(content) > 32 * 1024
    pdf_service.validate_bytes(content)
    assert len(pdf_service.extract_text_from_bytes(content)[0]) == 150

    launch_worker = module.subprocess.Popen
    workers = []

    def launch(command, **kwargs):
        process = launch_worker(
            [sys.executable, '-c', 'import time; data = bytearray(192 * 1024**2); time.sleep(30)'],
            **kwargs,
        )
        workers.append(process)
        return process

    with monkeypatch.context() as scoped:
        scoped.setattr(settings, 'PDF_MEMORY_MB', 128)
        scoped.setattr(module.subprocess, 'Popen', launch)
        with pytest.raises(DocumentProcessingException, match='too complex') as refused:
            pdf_service.validate_bytes(content)
        assert refused.value.context == {'reason': 'memory'}

    assert workers[0].poll() is not None
    pdf_service.validate_bytes(content)


def test_worker_cpu_budget_terminates_busy_process():
    worker=Path(__file__).resolve().parents[1]/'app/services/pdf_worker.py'
    code="import runpy,sys; w=runpy.run_path(sys.argv[1]); w['resource_limits'](1,256*1024*1024,1024); exec('while True: pass')"
    result=subprocess.run([sys.executable,'-I','-c',code,str(worker)],capture_output=True,timeout=5)
    assert result.returncode < 0


@pytest.mark.asyncio
async def test_external_transfers_default_deny_before_provider_calls(monkeypatch):
    monkeypatch.setattr(settings,'APP_MODE','live')
    monkeypatch.setattr(settings,'ALLOW_EXTERNAL_AI',False)
    create=AsyncMock(side_effect=AssertionError('No network request allowed'))
    embedding=OpenAIEmbeddingService()
    embedding._client=types.SimpleNamespace(embeddings=types.SimpleNamespace(create=create))
    llm=OpenAILLMService()
    llm._client=types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))
    with pytest.raises(LLMServiceException,match='disabled'): await embedding.embed_texts(['private text'])
    with pytest.raises(LLMServiceException,match='disabled'): await llm.generate_response([{'role':'user','content':'private text'}])
    create.assert_not_called()
    configuration=Settings(APP_MODE='live',OPENAI_API_KEY='synthetic',ALLOW_EXTERNAL_AI=False)
    with pytest.raises(RuntimeError,match='ALLOW_EXTERNAL_AI'): configuration.validate_runtime()


@pytest.mark.asyncio
async def test_embeddings_mask_sensitive_content_at_transport_boundary(monkeypatch):
    monkeypatch.setattr(settings,'APP_MODE','live')
    monkeypatch.setattr(settings,'ALLOW_EXTERNAL_AI',True)
    response=types.SimpleNamespace(data=[types.SimpleNamespace(index=0,embedding=[1.,0.])])
    create=AsyncMock(return_value=response)
    service=OpenAIEmbeddingService()
    service._dimension=2
    service._client=types.SimpleNamespace(embeddings=types.SimpleNamespace(create=create))
    secret='sk-proj-'+('Ab9_'*10)
    await service.embed_texts(['Contact client@example.com with '+secret])
    sent=create.call_args.kwargs['input'][0]
    assert 'client@example.com' not in sent and secret not in sent
    assert '[REDACTED_EMAIL]' in sent and '[REDACTED_API_KEY]' in sent


def test_private_source_snapshot_and_restored_permissions(tmp_path):
    from operations.snapshot import backup,restore
    from app.core.storage_privacy import secure_tree
    vectors,uploads=tmp_path/'vectors',tmp_path/'uploads'
    vectors.mkdir(); uploads.mkdir()
    (vectors/'data').write_bytes(b'synthetic-index')
    (uploads/'source').write_bytes(b'synthetic-source')
    for path in (vectors,uploads):
        path.chmod(0o755)
        for child in path.iterdir(): child.chmod(0o644)
    secure_tree(vectors); secure_tree(uploads)
    snapshot=tmp_path/'snapshot'
    backup(vectors,uploads,snapshot)
    restore(snapshot,tmp_path/'restored-vectors',tmp_path/'restored-uploads')
    for root in (vectors,uploads,snapshot,tmp_path/'restored-vectors',tmp_path/'restored-uploads'):
        assert root.stat().st_mode & 0o777 == 0o700
        assert all(p.stat().st_mode & 0o777 == (0o700 if p.is_dir() else 0o600) for p in root.rglob('*'))


def test_load_probe_isolated_from_existing_data_and_provider_keys(tmp_path):
    report=tmp_path/'load.json'
    original=tmp_path/'existing'
    original.mkdir()
    marker=original/'keep'
    marker.write_text('existing-corpus')
    environment=os.environ | {'APP_MODE':'live','OPENAI_API_KEY':'synthetic-private-secret',
                              'CHROMA_PERSIST_DIRECTORY':str(original),'UPLOAD_DIRECTORY':str(original)}
    result=subprocess.run([sys.executable,'-m','operations.load_check','--documents','2','--queries','12','--concurrency','12','--output',str(report)],
                          cwd=Path(__file__).resolve().parents[1],env=environment,capture_output=True,text=True,timeout=60)
    assert result.returncode == 0, result.stderr
    data=json.loads(report.read_text())
    assert data['provider_calls'] == data['unexpected_failures'] == 0
    assert data['accepted'] + data['busy_or_limited'] == 12
    assert data['query_p95_ms'] is not None
    assert list(original.iterdir()) == [marker]
    assert 'synthetic-private-secret' not in result.stdout+result.stderr+report.read_text()


@pytest.mark.asyncio
async def test_embedded_storage_never_uses_vulnerable_http_orjson_paths(tmp_path,monkeypatch):
    import orjson
    from tests.test_multilingual_scale import isolated_service
    def forbidden(*args,**kwargs):
        raise AssertionError('Unsupported HTTP JSON adapter invoked')
    monkeypatch.setattr(orjson,'dumps',forbidden)
    monkeypatch.setattr(orjson,'loads',forbidden)
    service=isolated_service(tmp_path,monkeypatch)
    assert type(service.vectors.client._server).__module__ == 'chromadb.api.rust'
    document=await service.ingest(create_test_pdf_bytes(),'synthetic.pdf')
    assert await service.chunks(document.id)
    from app.services.retrieval_service import retrieval_service
    chunks,_=await retrieval_service.retrieve_relevant_chunks('Architectural foundations',document_ids=[document.id],score_threshold=0)
    assert chunks
    await service.delete(document.id)
    assert service.repository.ready_ids(service.vectors.COLLECTION_NAME) == []


def test_the_application_never_loads_the_chroma_server_or_its_http_clients(tmp_path):
    """The accepted Chroma advisories are in its server, so docs/advisory-review.md depends on this staying true."""
    code = ("import sys, app.main; print([name for name in sys.modules if name.startswith("
            "('chromadb.server', 'chromadb.api.fastapi', 'chromadb.api.async_fastapi', 'sentence_transformers'))])")
    environment = os.environ | {'APP_MODE': 'demo', 'ACCESS_MODE': 'token', 'WORKSPACE_ACCESS_TOKEN': 'x' * 40, 'OPENAI_API_KEY': '',
                                'CHROMA_PERSIST_DIRECTORY': str(tmp_path / 'vectors'), 'UPLOAD_DIRECTORY': str(tmp_path / 'uploads')}
    result = subprocess.run([sys.executable, '-c', code], cwd=Path(__file__).resolve().parents[1], env=environment,
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == '[]'


@pytest.mark.parametrize('secret',[
    'github_pat_'+('a'*32), 'ghp_'+('b'*32), 'xoxb-'+('12a-'*12),
    'postgresql://user:private-password@database.local/app',
    '-----BEGIN PRIVATE KEY-----\nprivate-key-material\n-----END PRIVATE KEY-----',
    'api_key=private-key-value', 'ＡＫＩＡ'+'A'*16,
])
def test_extended_masking_and_unicode_evasion(secret):
    from app.core.security import redact_sensitive_pii
    masked=redact_sensitive_pii(secret)
    assert '[REDACTED_' in masked and secret not in masked


@pytest.mark.asyncio
async def test_generation_masks_the_transport_payload(monkeypatch):
    monkeypatch.setattr(settings,'APP_MODE','live')
    monkeypatch.setattr(settings,'ALLOW_EXTERNAL_AI',True)
    class Stream:
        close=AsyncMock()
        def __aiter__(self): return self.events()
        async def events(self):
            yield types.SimpleNamespace(choices=[types.SimpleNamespace(delta=types.SimpleNamespace(content='Synthetic output'),finish_reason='stop')])
    create=AsyncMock(return_value=Stream())
    service=OpenAILLMService()
    service._client=types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))
    await service.generate_response([{'role':'user','content':'client@example.com '+('ghp_'+'a'*32)}])
    sent=create.call_args.kwargs['messages'][0]['content']
    assert 'client@example.com' not in sent and 'ghp_' not in sent


@pytest.mark.asyncio
async def test_lifecycle_logs_do_not_contain_filenames_source_text_or_parse_errors(tmp_path,monkeypatch,caplog):
    from tests.test_multilingual_scale import isolated_service
    service=isolated_service(tmp_path,monkeypatch)
    caplog.clear()
    document=await service.ingest(create_test_pdf_bytes(),'private-customer-name.pdf')
    await service.delete(document.id)
    with pytest.raises((InvalidFileException,DocumentProcessingException)):
        pdf_service.extract_text_from_bytes(b'%PDF-private-parse-data', 'private-customer-name.pdf')
    text=caplog.text
    assert 'private-customer-name' not in text and 'private-parse-data' not in text
    assert 'Architectural foundations' not in text


def test_exact_small_scope_is_bounded_and_preserves_cosine_scores(monkeypatch):
    from app.services.vector_store import ChromaVectorStore
    monkeypatch.setattr(settings,'EXACT_SEARCH_MAX_CHUNKS',2)
    calls=[]
    def fetch(**kwargs):
        calls.append(kwargs)
        return {'ids':['near','far'],'documents':['near text','far text'],
                'metadatas':[{},{}],'embeddings':[[2.,0.],[0.,3.]]}
    store=ChromaVectorStore.__new__(ChromaVectorStore)
    store.collection=types.SimpleNamespace(get=fetch)
    result=store._exact_small_scope([1.,0.],{'doc_id':'allowed'},1)
    assert calls == [{'where':{'doc_id':'allowed'},'limit':3,'include':['documents','metadatas','embeddings']}]
    assert result['ids'] == [['near']] and result['distances'] == [[0.]]
    monkeypatch.setattr(settings,'EXACT_SEARCH_MAX_CHUNKS',1)
    assert store._exact_small_scope([1.,0.],{'doc_id':'allowed'},1) is None
    assert store.query_similar_chunks([1.,0.],doc_ids=[]) == []
