"""Private local permissions, not encryption or protection from the host administrator."""
import os
from pathlib import Path


def private_directory(path):
    path = Path(path)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink():
        raise RuntimeError('Private storage cannot be a symbolic link.')
    if os.name == 'posix':
        path.chmod(0o700)
    return path


def secure_tree(root):
    root = private_directory(root)
    for path in root.rglob('*'):
        if path.is_symlink():
            raise RuntimeError('Private storage cannot contain symbolic links.')
        if os.name == 'posix':
            path.chmod(0o700 if path.is_dir() else 0o600)
