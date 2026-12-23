"""Run `python -m evaluation.run --help` from backend. Provider use is opt-in."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import tempfile

from evaluation.scoring import aggregate, load_dataset, score


async def evaluate(mode, top_k, threshold, dataset_name="baseline"):
    # Imports follow CLI environment isolation so application singletons cannot open user storage.
    from app.core.config import settings
    from app.services.chunking_service import CHUNKING_VERSION
    from app.services.ranking_service import RANKING_VERSION, LEXICAL_WEIGHT
    from app.services.document_service import document_service
    from app.services.retrieval_service import retrieval_service
    from app.services.rag_service import rag_service
    from evaluation.corpus import ingest_corpus, evidence_recall

    dataset = load_dataset(None if dataset_name == "baseline" else Path(__file__).with_name("multilingual.json"))
    cases, pages = await ingest_corpus(document_service, dataset)
    results = []
    for case in cases:
        chunks, _ = await retrieval_service.retrieve_relevant_chunks(
            case['question'], case['document_ids'], top_k, threshold)
        result = {'id': case['id'], 'split':case['split'], 'evidence_recall': evidence_recall(case, chunks),
                  'evidence_recall_at_1': evidence_recall(case, chunks[:1])}
        if mode == 'live':
            try:
                response = await rag_service.query_rag_sync(case['question'], case['document_ids'],
                                                           top_k, threshold, temperature=0)
                result.update(score(case, response.model_dump(), pages))
            except Exception:
                # Fail the case without serializing exception strings or credentials.
                result.update(answer_accuracy=False, citation_support=False,
                              refusal_correct=False if not case['claims'] else None,
                              passed=False, error='request_failed')
        results.append(result)
    recalls = [r['evidence_recall'] for r in results if r['evidence_recall'] is not None]
    report = {'dataset_name':dataset_name, 'dataset_version': dataset['version'], 'mode': mode, 'top_k': top_k,
              'threshold': threshold, 'exact_search_max_chunks':settings.EXACT_SEARCH_MAX_CHUNKS, 'ranking_version': RANKING_VERSION, 'lexical_weight': LEXICAL_WEIGHT,
              'chunking_version': CHUNKING_VERSION,
              'chunk_size': settings.CHUNK_SIZE, 'chunk_overlap': settings.CHUNK_OVERLAP,
              'embedding_dimensions': settings.EMBEDDING_DIMENSION, 'embedding_model': settings.EMBEDDING_MODEL if mode == 'live' else 'demo-lexical-v1',
              'generation_model': settings.OPENAI_MODEL if mode == 'live' else None,
              'cases': results, 'mean_evidence_recall': sum(recalls) / len(recalls),
              'mean_evidence_recall_at_1': sum(r['evidence_recall_at_1'] for r in results
                                             if r['evidence_recall_at_1'] is not None) / len(recalls)}
    report['splits'] = {}
    for split in sorted({r['split'] for r in results}):
        subset = [r for r in results if r['split'] == split]
        evidence = [r['evidence_recall'] for r in subset if r['evidence_recall'] is not None]
        report['splits'][split] = {'cases':len(subset), 'mean_evidence_recall':sum(evidence)/len(evidence) if evidence else None}
    if mode == 'live':
        report['quality'] = aggregate(results)
    return report


def main():
    parser = argparse.ArgumentParser(description='Disposable synthetic retrieval benchmark; live mode incurs provider costs.')
    parser.add_argument('--mode', choices=['retrieval', 'live'], default='retrieval')
    parser.add_argument('--dataset', choices=['baseline','multilingual'], default='baseline')
    parser.add_argument('--top-k', type=int, default=2)
    parser.add_argument('--threshold', type=float, default=0.1)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.top_k <= 15 or not 0 <= args.threshold <= 1:
        parser.error('top-k must be 1..15 and threshold must be 0..1')
    if args.mode == 'live' and not os.environ.get('OPENAI_API_KEY', '').strip():
        parser.error('Live evaluation requires an explicitly exported OPENAI_API_KEY')
    with tempfile.TemporaryDirectory(prefix='rag-evaluation-') as directory:
        os.environ.update(APP_MODE='live' if args.mode == 'live' else 'demo',
                          WORKSPACE_ACCESS_TOKEN=secrets.token_urlsafe(40), USER_CREDENTIALS='', LEGACY_OWNER_ID='',
                          CHROMA_PERSIST_DIRECTORY=str(Path(directory) / 'vectors'),
                          UPLOAD_DIRECTORY=str(Path(directory) / 'uploads'),
                          ANONYMIZED_TELEMETRY='False')
        if args.mode != 'live':
            os.environ['OPENAI_API_KEY'] = ''
        from app.core.identity import owner_scope
        with owner_scope('evaluation'):
            report = asyncio.run(evaluate(args.mode, args.top_k, args.threshold, args.dataset))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    failed = report['mean_evidence_recall'] < 1 or (args.mode == 'live' and report['quality']['passed'] < 1)
    raise SystemExit(1 if failed else 0)


if __name__ == '__main__':
    main()
