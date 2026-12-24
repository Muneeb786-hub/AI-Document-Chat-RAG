"""Bounded source spans; offsets are Python character indices in PageExtract.text."""
from typing import Iterator, List
from app.core.config import settings
from app.core.logging import logger
from app.core.exceptions import DocumentProcessingException
from app.models.schemas import PageExtract, DocumentChunk

CHUNKING_VERSION = 'page-spans-v2'


class ChunkingService:
    VERSION = CHUNKING_VERSION

    def __init__(self, chunk_size: int = settings.CHUNK_SIZE, chunk_overlap: int = settings.CHUNK_OVERLAP):
        self.validate_parameters(chunk_size, chunk_overlap)
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.separators = ['\n\n', '\n', '. ', '; ', '! ', '? ', ', ', ' ']

    @staticmethod
    def validate_parameters(size: int, overlap: int) -> None:
        if size <= 0 or overlap < 0 or overlap >= size:
            raise ValueError('Chunk size must be positive and overlap must be between zero and chunk size minus one.')

    def split_spans(self, text: str, size: int, overlap: int) -> Iterator[tuple[int, int]]:
        """Cover every non-whitespace character without rewriting source text."""
        self.validate_parameters(size, overlap)
        start = 0
        while start < len(text):
            while start < len(text) and text[start].isspace():
                start += 1
            if start == len(text):
                break
            cut = min(start + size, len(text))
            if cut < len(text):
                # Avoid tiny chunks or an overlap large enough to prevent progress.
                lower = start + max(size // 2, overlap + 1)
                for separator in self.separators:
                    position = text.rfind(separator, lower, cut)
                    if position >= lower:
                        cut = position + len(separator)
                        break
            end = cut
            while end > start and text[end - 1].isspace():
                end -= 1
            if end > start:
                yield start, end
            if cut == len(text):
                break
            start = max(start + 1, cut - overlap)

    def _split_text_recursively(self, text: str, max_size: int, overlap: int) -> List[str]:
        """Compatibility wrapper; spans, rather than reconstructed strings, are authoritative."""
        return [text[start:end] for start, end in self.split_spans(text, max_size, overlap)]

    def chunk_extracted_pages(self, doc_id: str, doc_name: str, pages: List[PageExtract]) -> List[DocumentChunk]:
        chunks = []
        for page in pages:
            for local_index, (start, end) in enumerate(self.split_spans(page.text, self.chunk_size, self.chunk_overlap)):
                if len(chunks) >= settings.MAX_DOCUMENT_CHUNKS:
                    raise DocumentProcessingException('This PDF contains more text than can be added. Split it into smaller files.', {'reason': 'chunks'})
                chunks.append(DocumentChunk(
                    chunk_id=f'{doc_id}_p{page.page_number}_c{local_index}', doc_id=doc_id, doc_name=doc_name,
                    chunk_index=len(chunks), page_number=page.page_number, content=page.text[start:end],
                    char_start=start, char_end=end, chunking_version=self.VERSION,
                ))
        logger.info('Chunked document %s into %d source spans.', doc_id, len(chunks))
        return chunks


chunking_service = ChunkingService()
