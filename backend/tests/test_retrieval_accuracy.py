"""Source-span, reference-validation and retrieval-score regression coverage."""
import json
import random
import types
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.core.exceptions import LLMServiceException, VectorStoreException, DocumentProcessingException
from app.models.schemas import DocumentChunk, PageExtract
from app.services.chunking_service import ChunkingService, CHUNKING_VERSION
from app.services.citation_service import citation_service
from app.services.rag_service import rag_service
from app.services.retrieval_service import retrieval_service
from app.services.llm_service import llm_service
from app.services.vector_store import ChromaVectorStore


def page(text, number=1):
    return PageExtract(page_number=number, text=text, char_count=len(text), word_count=len(text.split()))


def chunks(text='Revenue grew 28 percent.', *, doc_id='document-one', name='report.pdf', size=1000, overlap=150):
    return ChunkingService(size, overlap).chunk_extracted_pages(doc_id, name, [page(text)])


def assert_source_spans(source, result, maximum):
    covered = set()
    for chunk in result:
        assert 0 <= chunk.char_start < chunk.char_end <= len(source)
        assert chunk.content == source[chunk.char_start:chunk.char_end]
        assert len(chunk.content) <= maximum
        assert chunk.chunking_version == CHUNKING_VERSION
        covered.update(range(chunk.char_start, chunk.char_end))
    assert all(index in covered for index, character in enumerate(source) if not character.isspace())
    assert all(left.char_start < right.char_start for left, right in zip(result, result[1:]))


@pytest.mark.parametrize('source', [
    'x' * 5000,
    'same beginning ' * 400,
    '  First paragraph.\n\n' + 'A long section; ' * 250 + '\nEND!  ',
    '🙂 café 漢字 العربية\n' * 240,
    'Short.\n\n' + 'z' * 3000 + '\n7%',
    '\n\t  yes  ',
])
@pytest.mark.parametrize('size,overlap', [(1000,150), (100,0), (19,18)])
def test_chunks_cover_source_without_exceeding_bounds(source, size, overlap):
    result = chunks(source, size=size, overlap=overlap)
    assert_source_spans(source, result, size)
    if overlap == 0:
        assert all(left.char_end <= right.char_start for left, right in zip(result, result[1:]))


def test_zero_overlap_does_not_copy_the_previous_chunk():
    source = '0123456789' * 10
    result = chunks(source, size=20, overlap=0)
    assert [chunk.char_start for chunk in result] == [0,20,40,60,80]
    assert ''.join(chunk.content for chunk in result) == source


def test_short_tail_and_leading_whitespace_have_exact_offsets():
    source = '   ' + 'x' * 32 + '7%  '
    result = chunks(source, size=32, overlap=0)
    assert [(chunk.char_start, chunk.char_end) for chunk in result] == [(3,35), (35,37)]
    assert result[-1].content == '7%'


def test_repeated_prefixes_and_multiple_pages_do_not_reuse_offsets():
    source = 'Repeated prefix. ' * 50
    result = ChunkingService(80,10).chunk_extracted_pages('doc','same.pdf',[page(source),page(source,2)])
    for number in (1,2):
        assert_source_spans(source, [c for c in result if c.page_number == number], 80)
    assert len({c.chunk_id for c in result}) == len(result)
    assert [c.chunk_index for c in result] == list(range(len(result)))
    assert result == ChunkingService(80,10).chunk_extracted_pages('doc','same.pdf',[page(source),page(source,2)])


def test_randomized_source_coverage_and_offsets():
    randomizer = random.Random(1042)
    for _ in range(100):
        source = ''.join(randomizer.choice('abc. \n\t🙂漢') for _ in range(randomizer.randrange(1,400)))
        size = randomizer.randrange(1,90)
        overlap = randomizer.randrange(size)
        assert_source_spans(source, chunks(source, size=size, overlap=overlap), size)


@pytest.mark.parametrize('size,overlap', [(0,0),(-1,0),(100,-1),(100,100),(100,101)])
def test_invalid_chunk_parameters_fail_fast(size, overlap):
    with pytest.raises(ValueError):
        ChunkingService(size, overlap)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, CHUNK_SIZE=size, CHUNK_OVERLAP=overlap)


def test_citations_deduplicate_exact_passages_without_merging_different_chunks_on_a_page():
    source = 'Alpha contains the first finding. Beta contains the second finding.'
    result = chunks(source, size=34, overlap=0)
    citations = citation_service.generate_grounded_citations([result[0], result[0], result[1]])
    assert len(citations) == 2
    assert [c.label for c in citations] == ['S1','S2']
    for citation in citations:
        assert source[citation.char_start:citation.char_end] == citation.snippet
        assert citation.chunk_char_start <= citation.char_start < citation.char_end <= citation.chunk_char_end
        assert citation.offset_basis == 'extracted_page_text'
    assert [c.id for c in citations] == [c.id for c in citation_service.generate_grounded_citations(result)]


def test_identical_filenames_do_not_merge_different_documents():
    one = chunks(doc_id='one', name='report.pdf')
    two = chunks(doc_id='two', name='report.pdf')
    sources = citation_service.generate_grounded_citations(one + two)
    assert len(sources) == 2 and sources[0].id != sources[1].id
    selected = citation_service.select_answer_citations(sources, 'Only the second document is used [S2].')
    assert len(selected) == 1 and selected[0].doc_id == 'two'
    assert selected[0].kind == 'answer_reference' and selected[0].label == 'S2'


def test_snippets_focus_on_late_query_terms_and_remain_exact_source_text():
    source = 'Introductory background. ' * 120 + 'Revenue increased 28 percent in December.'
    result = chunks(source, size=5000, overlap=0)
    citation = citation_service.generate_grounded_citations(result, query='Revenue December')[0]
    assert 'Revenue increased 28 percent' in citation.snippet
    assert citation.truncated_before and citation.char_start > 0
    assert len(citation.snippet) <= 1000
    assert source[citation.char_start:citation.char_end] == citation.snippet
    assert '...' not in citation.snippet


def test_stale_or_inconsistent_offsets_cannot_be_presented_as_citations():
    valid = chunks()[0]
    for invalid in [valid.model_copy(update={'chunking_version': None}), valid.model_copy(update={'char_end': 999})]:
        with pytest.raises(VectorStoreException, match='Source offsets'):
            citation_service.generate_grounded_citations([invalid])


@pytest.mark.parametrize('answer', [
    'Unsupported answer.', 'A claim [S99].', 'A claim [S01].', 'A claim [S2x].',
    'A claim `[S1]`.', '```text\n[S1]\n````', '<!-- [S1] -->',
    '[S1]: https://example.com', 'A claim [S1](https://example.com).',
    'A claim [S1][reference].', 'An escaped example \\[S1].',
])
def test_missing_unknown_and_non_answer_references_are_rejected(answer):
    with pytest.raises(LLMServiceException):
        citation_service.select_answer_citations(citation_service.generate_grounded_citations(chunks()), answer)


def test_references_are_selected_in_first_use_order_and_code_examples_are_ignored():
    sources = citation_service.generate_grounded_citations(chunks(doc_id='one') + chunks(doc_id='two'))
    answer = 'Second source [S2]. First source [S1], again [S2].\n\n```python\nprint("[S999]")\n```'
    assert [c.label for c in citation_service.select_answer_citations(sources, answer)] == ['S2','S1']


@pytest.mark.asyncio
async def test_live_answers_only_attach_sources_that_were_referenced(monkeypatch):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    retrieved = chunks(doc_id='one') + chunks(doc_id='two')
    monkeypatch.setattr(retrieval_service, 'retrieve_relevant_chunks', AsyncMock(return_value=(retrieved,'old context')))
    provider = AsyncMock(return_value='Revenue grew 28 percent [S2].')
    monkeypatch.setattr(llm_service, 'generate_response', provider)
    result = await rag_service.query_rag_sync('Revenue?')
    assert [c.doc_id for c in result.citations] == ['two']
    messages = provider.call_args.args[0]
    assert '[S1]' in messages[1]['content'] and '[S2]' in messages[1]['content']
    assert 'extracted-page characters' in messages[1]['content']


@pytest.mark.asyncio
async def test_refusal_does_not_attach_unrelated_retrieved_sources(monkeypatch):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    monkeypatch.setattr(retrieval_service, 'retrieve_relevant_chunks', AsyncMock(return_value=(chunks(),'context')))
    monkeypatch.setattr(llm_service, 'generate_response', AsyncMock(return_value=rag_service.NO_EVIDENCE))
    result = await rag_service.query_rag_sync('Unanswerable?')
    assert result.citations == []


@pytest.mark.asyncio
async def test_stream_only_publishes_citations_after_complete_reference_validation(monkeypatch):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    monkeypatch.setattr(retrieval_service, 'retrieve_relevant_chunks', AsyncMock(return_value=(chunks(),'context')))
    async def provider(*_):
        yield 'Revenue grew '
        yield '28 percent [S1].'
    monkeypatch.setattr(llm_service, 'stream_response', provider)
    events = [event async for event in rag_service.stream_rag_chat('Revenue?')]
    assert json.loads(events[0][6:]) == {'citations': []}
    assert json.loads(events[-2][6:])['citations'][0]['label'] == 'S1'
    assert events[-1] == 'data: [DONE]\n\n'


@pytest.mark.asyncio
async def test_unknown_stream_reference_ends_with_error_and_no_final_citations(monkeypatch):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    monkeypatch.setattr(retrieval_service, 'retrieve_relevant_chunks', AsyncMock(return_value=(chunks(),'context')))
    async def provider(*_): yield 'Invented finding [S99].'
    monkeypatch.setattr(llm_service, 'stream_response', provider)
    events = [event async for event in rag_service.stream_rag_chat('Question?')]
    assert 'error' in json.loads(events[-1][6:])
    assert not any('[DONE]' in event for event in events)
    assert all(not json.loads(event[6:]).get('citations') for event in events)


@pytest.mark.asyncio
async def test_comparison_uses_globally_unique_labels_for_same_named_documents(monkeypatch):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    async def retrieve(**kwargs): return chunks(doc_id=kwargs['document_ids'][0]), 'context'
    monkeypatch.setattr(retrieval_service, 'retrieve_relevant_chunks', retrieve)
    provider = AsyncMock(return_value='Revenue grew 28 percent [S1] [S2].')
    monkeypatch.setattr(llm_service, 'generate_response', provider)
    result = await rag_service.compare_documents(['first','second'])
    assert [c.doc_id for c in result.citations] == ['first','second']
    assert 'first' in provider.call_args.args[0][1]['content']
    assert 'second' in provider.call_args.args[0][1]['content']


@pytest.mark.parametrize('distance,expected', [(0,1),(0.2,0.8),(0.8,0.2),(1,0),(2,0)])
def test_vector_scores_are_cosine_similarity_not_rescaled_confidence(distance, expected, monkeypatch):
    monkeypatch.setattr(settings, "EXACT_SEARCH_MAX_CHUNKS", 0)
    chunk = chunks()[0]
    class Collection:
        def count(self): return 1
        def query(self, **_):
            return {'ids': [[chunk.chunk_id]], 'documents': [[chunk.content]], 'distances': [[distance]],
                    'metadatas': [[{'doc_id':chunk.doc_id,'doc_name':chunk.doc_name,'chunk_index':0,'page_number':1,
                                   'char_start':chunk.char_start,'char_end':chunk.char_end,'chunking_version':CHUNKING_VERSION}]]}
    store = object.__new__(ChromaVectorStore)
    store.collection = Collection()
    assert store.query_similar_chunks([1.0])[0].similarity_score == pytest.approx(expected)


def test_chunk_count_limit_stops_excessive_overlap_before_embedding(monkeypatch):
    monkeypatch.setattr(settings, 'MAX_DOCUMENT_CHUNKS', 2)
    with pytest.raises(DocumentProcessingException, match='maximum supported chunk count'):
        chunks('x' * 100, size=20, overlap=19)


def test_index_identity_changes_with_chunk_settings_and_embedding_dimensions(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'CHROMA_PERSIST_DIRECTORY', str(tmp_path))
    first = ChromaVectorStore().COLLECTION_NAME
    monkeypatch.setattr(settings, 'CHUNK_OVERLAP', settings.CHUNK_OVERLAP + 1)
    second = ChromaVectorStore().COLLECTION_NAME
    monkeypatch.setattr(settings, 'EMBEDDING_DIMENSION', 512)
    third = ChromaVectorStore().COLLECTION_NAME
    assert len({first, second, third}) == 3

@pytest.mark.parametrize('distances', [None, [], [float('nan')], [float('inf')], [-0.1], [2.1]])
def test_missing_or_invalid_distances_are_errors_instead_of_perfect_matches(distances):
    chunk = chunks()[0]
    collection = types.SimpleNamespace(
        count=lambda: 1,
        query=lambda **_: {'ids':[[chunk.chunk_id]],'documents':[[chunk.content]],'metadatas':[[{'doc_id':chunk.doc_id}]],'distances': None if distances is None else [distances]},
    )
    store = object.__new__(ChromaVectorStore)
    store.collection = collection
    with pytest.raises(VectorStoreException):
        store.query_similar_chunks([1.0])


@pytest.mark.asyncio
async def test_live_valid_reference_cannot_support_changed_number(monkeypatch):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    monkeypatch.setattr(retrieval_service, 'retrieve_relevant_chunks', AsyncMock(return_value=(chunks(), 'context')))
    monkeypatch.setattr(llm_service, 'generate_response', AsyncMock(return_value='Revenue grew 99 percent [S1].'))
    with pytest.raises(LLMServiceException):
        await rag_service.query_rag_sync('Revenue?')


@pytest.mark.asyncio
async def test_stream_valid_reference_with_unsupported_claim_never_completes(monkeypatch):
    monkeypatch.setattr(settings, 'APP_MODE', 'live')
    monkeypatch.setattr(retrieval_service, 'retrieve_relevant_chunks', AsyncMock(return_value=(chunks(), 'context')))
    async def provider(*_):
        yield 'Revenue grew 99 percent [S1].'
    monkeypatch.setattr(llm_service, 'stream_response', provider)
    events = [event async for event in rag_service.stream_rag_chat('Revenue?')]
    assert 'error' in json.loads(events[-1][6:])
    assert not any('[DONE]' in event for event in events)
    assert all(not json.loads(event[6:]).get('citations') for event in events)
