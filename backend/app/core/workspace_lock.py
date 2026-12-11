"""Enforce one writer process while Chroma and filesystem operations are coordinated locally."""
import os
from pathlib import Path


class WorkspaceLock:
    def __init__(self, directory: str | Path):
        self.path = Path(directory) / '.workspace.lock'
        self.handle = None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open('a+b')
        try:
            if os.name == 'nt':
                import msvcrt
                self.handle.seek(0)
                self.handle.write(b'\0')
                self.handle.flush()
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self.handle.close()
            self.handle = None
            raise RuntimeError('Another backend process owns this workspace. Run a single worker per storage directory.') from exc
        return self

    def release(self):
        if self.handle is not None:
            # Closing the descriptor releases the OS lock, including after process exit.
            self.handle.close()
            self.handle = None

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *_):
        self.release()
