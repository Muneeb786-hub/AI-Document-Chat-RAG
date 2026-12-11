"""Disposable local demo load probe. No provider calls, existing data or external HTTP."""
import argparse
import asyncio
import json
import math
import os
from pathlib import Path
import secrets
import tempfile
import time


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction)-1)] if ordered else None


async def run(documents=6, queries=24, concurrency=8):
    import fitz
    from httpx import ASGITransport, AsyncClient
    from app.main import app
    from app.services.document_service import document_service
    from app.core.config import settings
    assert settings.APP_MODE == 'demo' and not settings.OPENAI_API_KEY
    gate = asyncio.Semaphore(concurrency)
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://load-check',
                           headers={'Authorization':'Bearer '+settings.WORKSPACE_ACCESS_TOKEN.get_secret_value()}) as client:
        await document_service.recover()
        ingestion = []
        for number in range(documents):
            with fitz.open() as pdf:
                for page in range(20 if number == 0 else 1):
                    pdf.new_page().insert_text((50,72), f'Project sample{number} retains backups for {number+10} days. Page {page+1}.')
                started=time.perf_counter()
                response=await client.post('/api/v1/documents/upload',files={'file':('synthetic.pdf',pdf.tobytes(),'application/pdf')})
                if response.status_code != 201:
                    raise RuntimeError('Synthetic ingestion failed')
                ingestion.append((time.perf_counter()-started)*1000)
        async def query(number):
            async with gate:
                started=time.perf_counter()
                response=await client.post('/api/v1/documents/query',json={
                    'query':f'Project sample{number % documents} backup retention', 'score_threshold':0.1, 'top_k':1})
                elapsed=(time.perf_counter()-started)*1000
                valid=response.status_code == 429 or (response.status_code == 200 and bool(response.json()['chunks']))
                return response.status_code,elapsed,valid
        results=await asyncio.gather(*(query(i) for i in range(queries)))
        latencies=[elapsed for status,elapsed,_ in results if status == 200]
        return {'mode':'demo','provider_calls':0,'documents':documents,'queries':queries,'concurrency':concurrency,
                'accepted':len(latencies),'busy_or_limited':sum(status == 429 for status,_,_ in results),
                'unexpected_failures':sum(not valid for _,_,valid in results),
                'query_p50_ms':percentile(latencies,0.5),'query_p95_ms':percentile(latencies,0.95),
                'ingestion_p95_ms':percentile(ingestion,0.95),
                'scope':'In-process ASGI, synthetic local corpus; not network throughput, live latency or a production SLO.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--documents',type=int,default=6,choices=range(1,13))
    parser.add_argument('--queries',type=int,default=24,choices=range(1,121))
    parser.add_argument('--concurrency',type=int,default=8,choices=range(1,33))
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='rag-load-') as folder:
        os.environ.update(APP_MODE='demo',OPENAI_API_KEY='',ALLOW_EXTERNAL_AI='false',USER_CREDENTIALS='',LEGACY_OWNER_ID='',
                          WORKSPACE_ACCESS_TOKEN=secrets.token_urlsafe(40),CHROMA_PERSIST_DIRECTORY=str(Path(folder)/'vectors'),
                          UPLOAD_DIRECTORY=str(Path(folder)/'uploads'),ANONYMIZED_TELEMETRY='False')
        report=asyncio.run(run(args.documents,args.queries,args.concurrency))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))
    raise SystemExit(1 if report['unexpected_failures'] or report['accepted'] == 0 else 0)


if __name__ == '__main__':
    main()
