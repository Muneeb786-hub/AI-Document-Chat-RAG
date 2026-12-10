"""Offline coordinated snapshots; explicit paths, no provider calls or application imports."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from app.core.workspace_lock import WorkspaceLock


def inventory(root):
    result = {}
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ValueError('Snapshots cannot contain symbolic links')
        if path.is_file() and path.name != '.workspace.lock':
            with path.open('rb') as stream:
                result[str(path.relative_to(root))] = hashlib.file_digest(stream, 'sha256').hexdigest()
    return result


def validate_paths(*paths):
    roots = [Path(p).resolve() for p in paths]
    for i, root in enumerate(roots):
        for other in roots[i + 1:]:
            if root == other or root in other.parents or other in root.parents:
                raise ValueError('Source, destination and storage directories must be disjoint')
    return roots


def backup(vectors, uploads, destination):
    vectors, uploads, destination = validate_paths(vectors, uploads, destination)
    if not vectors.is_dir() or not uploads.is_dir() or destination.exists():
        raise ValueError('Storage must exist and snapshot destination must not exist')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with WorkspaceLock(vectors), tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        staging = Path(temporary) / 'snapshot'
        staging.mkdir()
        for name, source in [('vectors', vectors), ('uploads', uploads)]:
            inventory(source)  # Reject links before following any filesystem content.
            shutil.copytree(source, staging / name, ignore=shutil.ignore_patterns('.workspace.lock'))
        manifest = {'version': 1, 'files': inventory(staging)}
        (staging / 'manifest.json').write_text(json.dumps(manifest, indent=2))
        staging.rename(destination)


def restore(snapshot, vectors, uploads):
    snapshot, vectors, uploads = validate_paths(snapshot, vectors, uploads)
    manifest = json.loads((snapshot / 'manifest.json').read_text())
    actual = inventory(snapshot)
    actual.pop('manifest.json', None)
    if manifest.get('version') != 1 or manifest.get('files') != actual:
        raise ValueError('Snapshot integrity validation failed')
    if not (snapshot / 'vectors').is_dir() or not (snapshot / 'uploads').is_dir():
        raise ValueError('Snapshot is missing storage directories')
    if any(path.exists() and any(path.iterdir()) for path in (vectors, uploads)):
        raise ValueError('Restore requires empty destinations; existing workspaces are never overwritten')
    # Keep the backend stopped until BOTH copies finish. On interruption use fresh empty destinations.
    with WorkspaceLock(vectors):
        shutil.copytree(snapshot / 'vectors', vectors, dirs_exist_ok=True)
        shutil.copytree(snapshot / 'uploads', uploads, dirs_exist_ok=True)


def main():
    parser = argparse.ArgumentParser(description='Offline backup/restore. Stop the backend first; use exact live/demo namespace paths.')
    parser.add_argument('operation', choices=['backup', 'restore'])
    parser.add_argument('--vectors', required=True, type=Path)
    parser.add_argument('--uploads', required=True, type=Path)
    parser.add_argument('--snapshot', required=True, type=Path)
    args = parser.parse_args()
    if args.operation == 'backup':
        backup(args.vectors, args.uploads, args.snapshot)
    else:
        restore(args.snapshot, args.vectors, args.uploads)
    print(args.operation + ' completed')


if __name__ == '__main__':
    main()
