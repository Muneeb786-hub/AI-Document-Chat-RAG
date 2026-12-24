import re
import hashlib
import zlib
import unicodedata
from pathlib import Path
from typing import NamedTuple
from app.core.exceptions import InvalidFileException
from app.core.logging import logger

# PDF names that run scripts, start programs, send data or carry other files. A form (/AcroForm) is
# harmless without one of these. XFA forms are refused because they hold their scripts in XML instead.
DANGEROUS_PDF_NAMES = frozenset({
    b"JavaScript", b"JS", b"Launch", b"EmbeddedFiles", b"SubmitForm", b"ImportData", b"RichMedia", b"XFA",
})
PDF_NAME = re.compile(rb"/([^\x00\t\n\x0c\r ()<>\[\]{}/%]+)")
PDF_STRING = re.compile(rb"\((?:\\.|[^\\()])*\)", re.DOTALL)
PDF_STREAM = re.compile(rb"stream[\r\n]+(.*?)endstream", re.DOTALL)
PDF_OBJECT_HEADER = re.compile(rb"\d\s+\d+\s+obj\b")

# Zero-width characters and marks that reverse the text direction.
INVISIBLE = re.compile(r"[\u200B-\u200F\u202A-\u202E\uFEFF]")

# Sensitive PII and API Secret patterns for outbound redaction
PII_PATTERNS = [
    (r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----.*?-----END (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", "[REDACTED_PRIVATE_KEY]"),
    (r"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})", "[REDACTED_ACCESS_TOKEN]"),
    (r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}", "[REDACTED_API_KEY]"),
    (r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^\s/@:]+:[^\s/@]+@", "[REDACTED_DATABASE_CREDENTIAL]@"),
    (r"\b(?:api[_-]?key|password|client[_-]?secret)\s*[:=]\s*[^\s,;]{8,}", "[REDACTED_SECRET]"),
    # API Keys (OpenAI, AWS, Generic Bearer tokens)
    (r"sk-[a-zA-Z0-9]{20,}", "[REDACTED_API_KEY]"),
    (r"(?:AKIA|ASIA)[0-9A-Z]{16}", "[REDACTED_AWS_KEY]"),
    (r"bearer\s+[a-zA-Z0-9_\-\.]{30,}", "[REDACTED_BEARER_TOKEN]"),
    # Credit Card Numbers (13-16 digits with hyphens/spaces)
    (r"\b(?:\d{4}[-\s]?){3}\d{4}\b", "[REDACTED_CREDIT_CARD]"),
    # Social Security Numbers (US SSN)
    (r"\b\d{3}-\d{2}-\d{4}\b", "[REDACTED_SSN]"),
    # Email addresses
    (r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b", "[REDACTED_EMAIL]"),
]


def display_filename(filename: str) -> str:
    """
    The name people see: readable in any language, without folders, control characters or marks that reverse
    the text direction. Never use it as a path; sanitize_filename makes the stored name.
    """
    name = unicodedata.normalize("NFC", filename).replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"\s+", " ", name)
    # Joiners are part of the spelling in several scripts and in emoji.
    name = "".join(char for char in name if char in "\u200c\u200d"
                   or unicodedata.category(char) not in {"Cc", "Cf", "Cs", "Co"}).strip()
    if not name.strip(". \u200c\u200d"):
        return "document.pdf"
    if len(name) > 180:
        suffix = Path(name).suffix[:16]
        name = name[:180 - len(suffix)] + suffix
    return name


def sanitize_filename(filename: str) -> str:
    """
    Sanitize uploaded filenames to prevent directory traversal and special character exploits.
    Strips directory paths and restricts characters to alphanumeric, underscores, hyphens, and periods.
    """
    normalized = filename.replace("\\", "/")
    base_name = Path(normalized).name
    sanitized = re.sub(r"[^a-zA-Z0-9_.-]", "_", base_name)
    if not sanitized or sanitized.replace(".", "") == "":
        return "document.pdf"
    if len(sanitized) > 180:
        suffix = Path(sanitized).suffix[:16]
        sanitized = sanitized[:180 - len(suffix)] + suffix
    return sanitized


def compute_content_sha256(content: bytes) -> str:
    """Generate SHA-256 cryptographic digest for file integrity verification."""
    return hashlib.sha256(content).hexdigest()


def validate_pdf_compression_ratio(content: bytes, max_uncompressed_bytes: int = 150 * 1024 * 1024) -> None:
    """
    Inspect PDF compressed object streams for decompression bomb (zip bomb) payloads.
    Prevents CPU and memory starvation attacks during parsing.
    """
    matches = PDF_STREAM.findall(content)
    total_uncompressed = 0

    for stream_data in matches:
        if len(stream_data) > 0:
            try:
                # Limit allocation while decompressing, not after full expansion.
                decoder = zlib.decompressobj()
                pending = stream_data
                while pending:
                    remaining = max_uncompressed_bytes - total_uncompressed
                    expanded = decoder.decompress(pending, remaining + 1)
                    total_uncompressed += len(expanded)
                    if total_uncompressed > max_uncompressed_bytes:
                        raise InvalidFileException("Security validation failed: Document payload exceeds safe uncompressed memory boundaries.")
                    pending = decoder.unconsumed_tail
            except zlib.error:
                # Not a standard zlib stream, continue scan
                continue


def dangerous_pdf_name(syntax: bytes) -> str | None:
    """The first dangerous name in PDF syntax. Names may be written with #xx escapes, such as /J#53."""
    for match in PDF_NAME.finditer(syntax):
        name = re.sub(rb"#([0-9A-Fa-f]{2})", lambda code: bytes([int(code[1], 16)]), match[1])
        if name in DANGEROUS_PDF_NAMES:
            return name.decode("ascii")
    return None


def refuse_active_content(name: str) -> None:
    logger.warning("Security alert: Blocked PDF upload containing active content '/%s'", name)
    raise InvalidFileException(
        f"Security validation failed: PDF contains active scripting or executable actions (/{name})."
    )


def validate_pdf_objects(document) -> None:
    """
    Check every object of an opened PDF, including those inside compressed object streams, which a search
    of the file's bytes cannot see. Call only after validate_pdf_safety, which bounds decompression.
    """
    for xref in (-1, *range(1, document.xref_length())):  # -1 is the trailer.
        try:
            syntax = document.xref_object(xref, compressed=True)
        except (RuntimeError, ValueError):
            continue  # Damaged, so the parser cannot read it either.
        # Text such as (see /JS) is not a name. The parser prints strings with their brackets escaped.
        name = dangerous_pdf_name(PDF_STRING.sub(b"()", syntax.encode("utf-8", "replace")))
        if name:
            refuse_active_content(name)


def validate_pdf_safety(content: bytes) -> None:
    """
    PDF safety inspection of the file's bytes, before any parser opens it:
    1. Header Magic Bytes verification (%PDF-)
    2. Names of scripts and other active content outside stream data
    3. Decompression bomb ratio defense
    validate_pdf_objects then checks the parsed objects.
    """
    if len(content) < 5:
        raise InvalidFileException("File is corrupted or too small to be a valid document.")

    # 1. Check first 1024 bytes for standard PDF header signature
    header_chunk = content[:1024]
    if b"%PDF-" not in header_chunk:
        raise InvalidFileException(
            "Security validation failed: File does not contain a valid PDF binary signature."
        )

    # 2. Search the syntax between streams. Compressed image data can contain "/JS" by chance, so stream
    # data is skipped, unless it holds a written-out object that another reader could be led to.
    name = dangerous_pdf_name(PDF_STREAM.sub(
        lambda stream: stream[0] if PDF_OBJECT_HEADER.search(stream[1]) else b"stream endstream", content))
    if name:
        refuse_active_content(name)

    # 3. Verify decompression safety
    validate_pdf_compression_ratio(content)


def validate_pdf_magic_bytes(content: bytes) -> None:
    """Legacy alias for validate_pdf_safety."""
    validate_pdf_safety(content)


def sanitize_xmp_metadata(metadata_str: str) -> str:
    """Sanitize XML metadata against XML External Entity (XXE) injection vectors."""
    cleaned = re.sub(r"<!ENTITY.*?>", "", metadata_str, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<!DOCTYPE.*?>", "", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"(SYSTEM|PUBLIC)\s+[\"'].*?[\"']", "", cleaned, flags=re.IGNORECASE)
    return cleaned


def normalize_outbound(text: str) -> str:
    """Text as the provider receives it, before anything is masked."""
    return INVISIBLE.sub("", unicodedata.normalize("NFKC", text))


def redact_sensitive_pii(text: str) -> str:
    """
    Scan and redact sensitive personally identifiable information (PII) and secret keys.
    """
    sanitized_text = normalize_outbound(text)
    for pattern, replacement in PII_PATTERNS:
        sanitized_text = re.sub(pattern, replacement, sanitized_text, flags=re.IGNORECASE | re.DOTALL)
    return sanitized_text


class OriginalSpan(NamedTuple):
    """Where one character of outbound text came from in the original."""
    start: int
    end: int
    masked: bool


def outbound_spans(text: str) -> tuple[str, list[OriginalSpan]]:
    """
    The same text as redact_sensitive_pii, with the original span behind each of its characters. Characters
    that were normalized together share a span, and so do all characters of one placeholder.
    """
    characters: list[tuple[str, OriginalSpan]] = []
    start = 0
    while start < len(text):
        end, normalized = start + 1, unicodedata.normalize("NFKC", text[start])
        while end < len(text):
            following = unicodedata.normalize("NFKC", text[end])
            joined = unicodedata.normalize("NFKC", text[start:end + 1])
            # An accent can still join a letter before the previous accent, so accents never start a span.
            if not unicodedata.combining(following[0]) and joined == normalized + following:
                break
            end, normalized = end + 1, joined
        characters += [(char, OriginalSpan(start, end, False)) for char in normalized if not INVISIBLE.match(char)]
        start = end
    for pattern, replacement in PII_PATTERNS:
        current, kept, position = "".join(char for char, _ in characters), [], 0
        for match in re.finditer(pattern, current, flags=re.IGNORECASE | re.DOTALL):
            hidden = OriginalSpan(characters[match.start()][1].start, characters[match.end() - 1][1].end, True)
            kept += characters[position:match.start()] + [(char, hidden) for char in replacement]
            position = match.end()
        characters = kept + characters[position:]
    return "".join(char for char, _ in characters), [span for _, span in characters]
