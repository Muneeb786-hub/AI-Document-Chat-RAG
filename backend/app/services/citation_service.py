"""Exact source excerpts and syntactic answer-reference validation; not an entailment judge."""
import hashlib
import re
from typing import List, Optional
from app.core.exceptions import LLMServiceException, VectorStoreException
from app.core.security import sanitize_filename
from app.models.schemas import ChatCitation, DocumentChunk
from app.services.chunking_service import CHUNKING_VERSION


class CitationService:
    @staticmethod
    def snippet_span(text: str, max_length: int = 1000, query: str = '') -> tuple[int, int]:
        if max_length <= 0:
            raise ValueError('Snippet length must be positive.')
        tokens = set(re.findall(r'\w+', query.casefold()))
        matches = [match for match in re.finditer(r'\w+', text) if match.group().casefold() in tokens]
        starts = {0, *(max(0, match.start() - max_length // 3) for match in matches)}
        start = max(sorted(starts), key=lambda value: len({match.group().casefold() for match in matches
                                                          if value <= match.start() < value + max_length}))
        # Prefer complete word boundaries where possible, retaining an exact substring.
        if start and not text[start - 1].isspace():
            boundary = re.search(r'\s+', text[start:min(len(text), start + max_length // 4)])
            if boundary:
                start += boundary.end()
        end = min(len(text), start + max_length)
        if end < len(text):
            boundaries = list(re.finditer(r'\s+', text[start:end]))
            if boundaries and boundaries[-1].start() >= max_length * 3 // 4:
                end = start + boundaries[-1].start()
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        return start, end

    @classmethod
    def extract_snippet(cls, text: str, max_length: int = 160) -> str:
        start, end = cls.snippet_span(text, max_length)
        return text[start:end]

    def generate_grounded_citations(self, retrieved_chunks: List[DocumentChunk], answer_text: Optional[str] = None,
                                   query: str = '') -> List[ChatCitation]:
        sources = []
        seen = set()
        for chunk in retrieved_chunks:
            if (chunk.chunking_version != CHUNKING_VERSION or chunk.char_start < 0
                    or chunk.page_number < 1 or not chunk.content.strip()
                    or chunk.char_end - chunk.char_start != len(chunk.content)):
                raise VectorStoreException('Source offsets are unavailable or inconsistent. Rebuild this document index.')
            start, end = self.snippet_span(chunk.content, query=query)
            if start == end:
                continue
            absolute_start, absolute_end = chunk.char_start + start, chunk.char_start + end
            key = (chunk.doc_id, chunk.page_number, absolute_start, absolute_end, chunk.content[start:end])
            if key in seen:
                continue
            seen.add(key)
            identity = repr(key).encode('utf-8')
            sources.append(ChatCitation(
                id='src_' + hashlib.sha256(identity).hexdigest()[:24], label=f'S{len(sources) + 1}',
                chunk_id=chunk.chunk_id, doc_id=chunk.doc_id, doc_name=chunk.doc_name,
                page_number=chunk.page_number, snippet=chunk.content[start:end], score=chunk.similarity_score,
                char_start=absolute_start, char_end=absolute_end, chunk_char_start=chunk.char_start,
                chunk_char_end=chunk.char_end, truncated_before=start > 0, truncated_after=end < len(chunk.content),
            ))
        return self.select_answer_citations(sources, answer_text) if answer_text is not None else sources

    @staticmethod
    def format_sources(sources: List[ChatCitation]) -> str:
        # A file name is chosen by whoever uploads the file, so only its restricted form enters a prompt.
        return '\n\n---\n\n'.join(
            f'[{source.label}] [Source: {sanitize_filename(source.doc_name)} | Page {source.page_number}] '
            f'(document {source.doc_id}; extracted-page characters {source.char_start}:{source.char_end})\n{source.snippet}'
            for source in sources
        )

    @staticmethod
    def select_answer_citations(sources: List[ChatCitation], answer: str) -> List[ChatCitation]:
        # Ignore markers used as code examples. Only plain [S<number>] markers are references.
        lines = []
        fence = None
        for line in answer.splitlines():
            if fence:
                if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(fence[1]) + r',}\s*', line):
                    fence = None
                continue
            opening = re.match(r' {0,3}(`{3,}|~{3,})', line)
            if opening:
                fence = (opening[1][0], len(opening[1]))
            elif not re.match(r' {0,3}\[[^\]]+\]:', line):
                lines.append(line)
        visible = '\n'.join(lines)
        visible = re.sub(r'<!--.*?-->', '', visible, flags=re.DOTALL)
        visible = re.sub(r'(`+).*?\1', '', visible, flags=re.DOTALL)
        if re.search(r'\[S[0-9][^\]\s]*\][([]', visible):
            raise LLMServiceException('Use plain source references instead of source links. Please retry.')
        labels = re.findall(r'(?<![\w\\\[])\[(S[0-9][^\]\s]*)\]', visible)
        by_label = {source.label: source for source in sources}
        if any(label not in by_label for label in labels):
            raise LLMServiceException('The answer referenced an unknown source. Please retry.')
        if not labels:
            raise LLMServiceException('The answer did not include source references. Please retry.')
        return [by_label[label].model_copy(update={'kind': 'answer_reference'}) for label in dict.fromkeys(labels)]


citation_service = CitationService()
