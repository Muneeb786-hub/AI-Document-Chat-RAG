"""Disposable parser entry point. No application settings/storage imports or network calls."""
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
    if sys.platform != 'darwin':
        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
    resource.setrlimit(resource.RLIMIT_FSIZE, (output_limit, output_limit))


def close_descriptor_budget():
    resource.setrlimit(resource.RLIMIT_NOFILE, (3, 3))
    resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))


def deny_unsafe_syscalls():
    """Linux seccomp allowlist: memory, clocks and existing-descriptor I/O only.

    Install only after trusted imports/warmup. Linux containers are required
    for the validated syscall boundary.
    """
    if sys.platform != 'linux':
        return
    architecture = platform.machine()
    if architecture == 'x86_64':
        audit_arch = 0xC000003E
        allowed = {0,1,3,5,8,9,10,11,12,13,14,15,16,17,18,19,20,24,25,26,28,
                   35,39,60,63,102,104,107,108,110,186,202,204,219,228,230,231,318}
    elif architecture in {'aarch64','arm64'}:
        audit_arch = 0xC00000B7
        allowed = {29,57,62,63,64,65,66,67,68,80,93,94,98,101,113,115,123,124,
                   128,134,135,139,160,172,173,174,175,176,177,178,214,215,216,222,226,227,233,278}
    else:
        raise RuntimeError('Unsupported parser syscall architecture')
    class Filter(ctypes.Structure):
        _fields_ = [('code',ctypes.c_ushort),('jt',ctypes.c_ubyte),('jf',ctypes.c_ubyte),('k',ctypes.c_uint)]
    class Program(ctypes.Structure):
        _fields_ = [('len',ctypes.c_ushort),('filter',ctypes.POINTER(Filter))]
    # Validate syscall ABI before looking at numbers; reject x32 on x86_64.
    instructions = [Filter(0x20,0,0,4),Filter(0x15,1,0,audit_arch),Filter(0x06,0,0,0x80000000),
                    Filter(0x20,0,0,0),Filter(0x35,0,1,0x40000000),Filter(0x06,0,0,0x80000000)]
    for number in sorted(allowed):
        instructions.extend([Filter(0x15,0,1,number),Filter(0x06,0,0,0x7FFF0000)])
    instructions.append(Filter(0x06,0,0,0x00050000 | errno.EPERM))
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
    from app.core.security import validate_pdf_objects, validate_pdf_safety
    from app.core.exceptions import InvalidFileException
    import fitz
    fitz.TOOLS.mupdf_display_errors(False)
    fitz.TOOLS.mupdf_display_warnings(False)
    # Prime codec/font imports using trusted text before closing the descriptor budget.
    with fitz.open() as warmup:
        warmup.new_page().insert_text((50, 72), "Parser initialization.")
        warmup[0].get_text("text")
    close_descriptor_budget()
    deny_unsafe_syscalls()
    content = sys.stdin.buffer.read(max_bytes + 1)
    result = {'error':'failed'}
    if len(content) <= max_bytes:
        if b'%PDF-' not in content[:1024]:
            result = {'error':'signature'}
        else:
            try:
                validate_pdf_safety(content)
                try:
                    with fitz.open(stream=content, filetype='pdf') as document:
                        validate_pdf_objects(document)
                except (fitz.FileDataError, RuntimeError, ValueError):
                    pass  # Unreadable files are reported by extraction, below.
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
    output = json.dumps(result, ensure_ascii=False).encode('utf-8')
    # Darwin reports peak resident memory in bytes. Check it even when the
    # worker finished between the parent's memory samples.
    if sys.platform == 'darwin' and resource.getrusage(resource.RUSAGE_SELF).ru_maxrss > memory_bytes:
        output = b'{"error":"memory"}'
    sys.stdout.buffer.write(output)


if __name__ == '__main__':
    main()
