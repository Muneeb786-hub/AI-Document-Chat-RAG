"""Disposable parser entry point. No application/configuration imports or network calls."""
import json
import ctypes
import errno
import platform
import logging
import re
import resource
import sys
from pathlib import Path


def resource_limits(cpu_seconds, memory_bytes, output_limit):
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
    resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
    resource.setrlimit(resource.RLIMIT_FSIZE, (output_limit, output_limit))


def close_descriptor_budget():
    resource.setrlimit(resource.RLIMIT_NOFILE, (3, 3))
    resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))


def deny_unsafe_syscalls():
    """Linux seccomp: descriptor closure cannot reopen files or create sockets/processes.

    Install only after trusted imports/warmup. Native macOS keeps resource limits;
    Linux containers are required for the validated syscall boundary.
    """
    if sys.platform != 'linux':
        return
    architecture = platform.machine()
    if architecture == 'x86_64':
        audit_arch = 0xC000003E
        denied = {2,85,257,437,41,53,42,43,288,49,50,56,57,58,435,59,322,
                  101,310,311,438,425,319,321,165,272,308}
    elif architecture in {'aarch64','arm64'}:
        audit_arch = 0xC00000B7
        denied = {56,437,198,199,203,202,242,200,201,220,435,221,281,
                  117,270,271,438,425,279,280,40,97,268}
    else:
        raise RuntimeError('Unsupported parser syscall architecture')
    class Filter(ctypes.Structure):
        _fields_ = [('code',ctypes.c_ushort),('jt',ctypes.c_ubyte),('jf',ctypes.c_ubyte),('k',ctypes.c_uint)]
    class Program(ctypes.Structure):
        _fields_ = [('len',ctypes.c_ushort),('filter',ctypes.POINTER(Filter))]
    # Validate syscall ABI before looking at numbers; reject x32 on x86_64.
    instructions = [Filter(0x20,0,0,4),Filter(0x15,1,0,audit_arch),Filter(0x06,0,0,0x80000000),
                    Filter(0x20,0,0,0),Filter(0x35,0,1,0x40000000),Filter(0x06,0,0,0x80000000)]
    for number in sorted(denied):
        instructions.extend([Filter(0x15,0,1,number),Filter(0x06,0,0,0x00050000 | errno.EPERM)])
    instructions.append(Filter(0x06,0,0,0x7FFF0000))
    filters=(Filter * len(instructions))(*instructions)
    program=Program(len(instructions),filters)
    libc=ctypes.CDLL(None,use_errno=True)
    if libc.prctl(38,1,0,0,0) != 0 or libc.prctl(22,2,ctypes.byref(program),0,0) != 0:
        raise RuntimeError('Parser syscall confinement is unavailable')


def main():
    operation, max_bytes, max_pages, max_chars, cpu_seconds, memory_bytes = sys.argv[1:]
    max_bytes, max_pages, max_chars, cpu_seconds, memory_bytes = map(int, (max_bytes, max_pages, max_chars, cpu_seconds, memory_bytes))
    output_limit = min(64 * 1024 * 1024, max_chars * 6 + max_pages * 256 + 8192)
    resource_limits(cpu_seconds, memory_bytes, output_limit)
    # Import trusted dependencies before denying all new descriptors and child processes.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    logging.disable(logging.CRITICAL)
    from app.core.security import validate_pdf_safety
    from app.core.exceptions import InvalidFileException
    import fitz
    fitz.TOOLS.mupdf_display_errors(False)
    fitz.TOOLS.mupdf_display_warnings(False)
    # Prime codec/font imports using trusted text before closing the descriptor budget.
    with fitz.open() as warmup:
        warmup.new_page().insert_text((50, 72), "Parser initialization.")
        warmup[0].get_text("text")
    deny_unsafe_syscalls()
    close_descriptor_budget()
    content = sys.stdin.buffer.read(max_bytes + 1)
    result = {'error':'failed'}
    if len(content) <= max_bytes:
        if b'%PDF-' not in content[:1024]:
            result = {'error':'signature'}
        else:
            try:
                validate_pdf_safety(content)
            except InvalidFileException:
                result = {'error':'unsafe'}
            else:
                if operation == 'validate':
                    result = {'valid':True}
                else:
                    try:
                        with fitz.open(stream=content, filetype='pdf') as document:
                            if not 0 < len(document) <= max_pages:
                                result = {'error':'pages'}
                            else:
                                pages, total = [], 0
                                for number, page in enumerate(document, 1):
                                    text = page.get_text('text').replace('\x00', ' ')
                                    text = re.sub(r'[ \t]+', ' ', text)
                                    text = re.sub(r'\n{3,}', '\n\n', text).strip()
                                    total += len(text)
                                    if total > max_chars:
                                        result = {'error':'text'}
                                        break
                                    pages.append(dict(page_number=number, text=text, char_count=len(text), word_count=len(text.split())))
                                else:
                                    metadata = document.metadata or {}
                                    result = {'pages':pages, 'metadata':{
                                        'title':(metadata.get('title') or '')[:512],
                                        'author':(metadata.get('author') or 'Unknown')[:512],
                                        'subject':(metadata.get('subject') or '')[:512],
                                        'page_count':len(document), 'total_characters':total,
                                        'is_scanned_warning':total < 50}}
                    except (fitz.FileDataError, RuntimeError, ValueError):
                        result = {'error':'invalid'}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode('utf-8'))


if __name__ == '__main__':
    main()
