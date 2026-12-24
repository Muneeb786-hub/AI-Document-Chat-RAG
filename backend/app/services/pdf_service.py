import re
from contextlib import nullcontext
from pathlib import Path
from typing import List, Tuple, Dict, Any
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

from app.core.logging import logger
from app.core.config import settings
from app.core.exceptions import DocumentProcessingException, InvalidFileException
from app.models.schemas import PageExtract


# Shown to the person. The reason that goes with each error is for the server log and the API's error context.
TOO_COMPLEX = 'This PDF is too complex to process. Try a smaller or simpler file.'
UNREADABLE = 'The text of this PDF could not be read.'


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

    @staticmethod
    def _communicate(process: subprocess.Popen, content: bytes | None, memory_bytes: int) -> None:
        timeout = settings.PDF_TIMEOUT_SECONDS
        if sys.platform != 'darwin':
            process.communicate(content, timeout=timeout)
            return

        # Darwin rejects RLIMIT_AS on supported local hosts. Sample resident
        # memory while the disposable worker runs and reap it on budget failure.
        import psutil

        deadline = time.monotonic() + timeout
        worker = None
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(process.args, timeout)
            try:
                process.wait(timeout=min(remaining, 0.05))
                return
            except subprocess.TimeoutExpired:
                pass
            try:
                if worker is None:
                    worker = psutil.Process(process.pid)
                if worker.memory_info().rss > memory_bytes:
                    raise DocumentProcessingException(TOO_COMPLEX, {"reason": "memory"})
            except psutil.NoSuchProcess:
                pass  # communicate will collect the exit status.

    def _run(self, content: bytes, operation: str = "extract"):
        if not content:
            raise InvalidFileException("This file is empty.", {"reason": "empty"})
        if len(content) > settings.MAX_FILE_SIZE_MB * 1024 * 1024:
            raise InvalidFileException(f"This file is larger than the {settings.MAX_FILE_SIZE_MB} MB limit.", {"reason": "size"})
        if not self._slots.acquire(blocking=False):
            raise DocumentProcessingException("Other PDFs are being processed. Try again in a moment.", {"reason": "busy"})
        try:
            # Polling a worker must not interrupt delivery of a multi-buffer PDF.
            # On macOS pass the bounded input via a disposable file descriptor.
            input_file = tempfile.TemporaryFile() if sys.platform == 'darwin' else nullcontext(None)
            with tempfile.TemporaryDirectory(prefix='rag-parser-') as directory, tempfile.TemporaryFile() as output, input_file as source:
                if source is not None:
                    source.write(content)
                    source.seek(0)
                memory_bytes = settings.PDF_MEMORY_MB * 1024 * 1024
                command = [sys.executable, '-I', str(Path(__file__).with_name('pdf_worker.py')),
                           operation, str(settings.MAX_FILE_SIZE_MB * 1024 * 1024),
                           str(settings.MAX_PDF_PAGES), str(settings.MAX_EXTRACTED_CHARACTERS),
                           str(settings.PDF_CPU_SECONDS), str(memory_bytes)]
                # No API keys, credential registry, storage paths, dotenv or inherited cwd.
                with subprocess.Popen(command, stdin=source if source is not None else subprocess.PIPE,
                                      stdout=output, stderr=subprocess.DEVNULL,
                                      cwd=directory, env={'PATH':os.defpath, 'PYTHONIOENCODING':'utf-8'},
                                      close_fds=True) as process:
                    try:
                        self._communicate(process, content if source is None else None, memory_bytes)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.communicate()
                        raise DocumentProcessingException(TOO_COMPLEX, {"reason": "time"}) from None
                    except Exception:
                        process.kill()
                        process.communicate()
                        raise
                if process.returncode != 0:
                    raise DocumentProcessingException(TOO_COMPLEX, {"reason": "worker"})
                output.seek(0)
                limit = min(64 * 1024 * 1024, settings.MAX_EXTRACTED_CHARACTERS * 6 + settings.MAX_PDF_PAGES * 256 + 8192)
                raw = output.read(limit + 1)
                if len(raw) > limit:
                    raise DocumentProcessingException(TOO_COMPLEX, {"reason": "output"})
                try:
                    result = json.loads(raw)
                except (ValueError, UnicodeError):
                    raise DocumentProcessingException(UNREADABLE, {"reason": "result"}) from None
                errors = {
                    'signature': (InvalidFileException, 'This file is not a valid PDF.'),
                    'unsafe': (InvalidFileException, 'This PDF contains scripts or other active content, or unpacks to an unsafe size, so it was not added.'),
                    'invalid': (InvalidFileException, 'This PDF is damaged or protected with a password.'),
                    'pages': (DocumentProcessingException, f'This PDF has no pages, or more than {settings.MAX_PDF_PAGES}.'),
                    'text': (DocumentProcessingException, 'This PDF contains more text than can be added. Split it into smaller files.'),
                    'memory': (DocumentProcessingException, TOO_COMPLEX),
                    'failed': (DocumentProcessingException, UNREADABLE),
                }
                if result.get('error'):
                    reason = result['error'] if result['error'] in errors else 'failed'
                    exception, message = errors[reason]
                    raise exception(message, {'reason': reason})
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
            raise DocumentProcessingException("The stored PDF is unavailable.") from None


pdf_service = PDFService()
