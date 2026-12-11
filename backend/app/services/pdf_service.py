import re
from pathlib import Path
from typing import List, Tuple, Dict, Any
import json
import os
import subprocess
import sys
import tempfile
import threading

from app.core.logging import logger
from app.core.config import settings
from app.core.exceptions import DocumentProcessingException, InvalidFileException
from app.models.schemas import PageExtract


class PDFService:
    """Service responsible for high-performance PDF ingestion, parsing, and text extraction."""

    @staticmethod
    def clean_text(text: str) -> str:
        """Normalize whitespace, remove null bytes, and clean raw extracted text."""
        if not text:
            return ""
        # Remove null characters and non-printable artifacts
        text = text.replace("\x00", " ")
        # Normalize continuous whitespace while preserving single paragraph breaks
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    # Bound parser processes even when callers run ingestion concurrently.
    _slots = threading.BoundedSemaphore(2)

    def _run(self, content: bytes, operation: str = "extract"):
        if not content:
            raise InvalidFileException("The uploaded file is empty (0 bytes).")
        if len(content) > settings.MAX_FILE_SIZE_MB * 1024 * 1024:
            raise InvalidFileException("Document exceeds the upload size limit.")
        if not self._slots.acquire(blocking=False):
            raise DocumentProcessingException("PDF processing capacity is busy. Please retry shortly.")
        try:
            with tempfile.TemporaryDirectory(prefix='rag-parser-') as directory, tempfile.TemporaryFile() as output:
                command = [sys.executable, '-I', str(Path(__file__).with_name('pdf_worker.py')),
                           operation, str(settings.MAX_FILE_SIZE_MB * 1024 * 1024),
                           str(settings.MAX_PDF_PAGES), str(settings.MAX_EXTRACTED_CHARACTERS),
                           str(settings.PDF_CPU_SECONDS), str(settings.PDF_MEMORY_MB * 1024 * 1024)]
                # No API keys, credential registry, storage paths, dotenv or inherited cwd.
                with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=output, stderr=subprocess.DEVNULL,
                                      cwd=directory, env={'PATH':os.defpath, 'PYTHONIOENCODING':'utf-8'},
                                      close_fds=True) as process:
                    try:
                        process.communicate(content, timeout=settings.PDF_TIMEOUT_SECONDS)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.communicate()
                        raise DocumentProcessingException("PDF processing exceeded its time budget.") from None
                if process.returncode != 0:
                    raise DocumentProcessingException("PDF processing failed or exceeded its resource budget.")
                output.seek(0)
                limit = min(64 * 1024 * 1024, settings.MAX_EXTRACTED_CHARACTERS * 6 + settings.MAX_PDF_PAGES * 256 + 8192)
                raw = output.read(limit + 1)
                if len(raw) > limit:
                    raise DocumentProcessingException("PDF processing exceeded its output budget.")
                try:
                    result = json.loads(raw)
                except (ValueError, UnicodeError):
                    raise DocumentProcessingException("PDF processing returned an invalid result.") from None
                errors = {
                    'signature': (InvalidFileException, 'File does not contain a valid PDF binary signature.'),
                    'unsafe': (InvalidFileException, 'PDF contains active scripting or exceeds safe decompression limits.'),
                    'invalid': (InvalidFileException, 'Corrupted or invalid PDF format. Unable to parse document.'),
                    'pages': (DocumentProcessingException, 'Document exceeds the maximum supported page count or has no pages.'),
                    'text': (DocumentProcessingException, 'Document exceeds the maximum extracted text size.'),
                    'failed': (DocumentProcessingException, 'Failed to extract text from PDF.'),
                }
                if result.get('error'):
                    exception, message = errors.get(result['error'], errors['failed'])
                    raise exception(message)
                return result
        finally:
            self._slots.release()

    def validate_bytes(self, content: bytes):
        self._run(content, 'validate')

    def extract_text_from_bytes(self, file_bytes: bytes, filename: str = "document.pdf") -> Tuple[List[PageExtract], Dict[str, Any]]:
        """Extract in a disposable, resource-bounded process; source offsets remain unchanged."""
        result = self._run(file_bytes)
        pages = [PageExtract.model_validate(page) for page in result['pages']]
        metadata = result['metadata']
        metadata['title'] = metadata['title'] or filename
        logger.info("PDF extraction completed (pages=%d, characters=%d).", len(pages), metadata['total_characters'])
        return pages, metadata

    def extract_text_from_path(self, file_path: str) -> Tuple[List[PageExtract], Dict[str, Any]]:
        path = Path(file_path)
        try:
            with path.open('rb') as stream:
                return self.extract_text_from_bytes(stream.read(settings.MAX_FILE_SIZE_MB * 1024 * 1024 + 1), filename=path.name)
        except OSError:
            raise DocumentProcessingException("The PDF source is unavailable.") from None


pdf_service = PDFService()
