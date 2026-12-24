"""Offline coordinated snapshots; explicit paths, no provider calls or application imports."""
import argparse
import hashlib
import json
import re
from pathlib import Path
import shutil
import tempfile

from app.core.workspace_lock import WorkspaceLock
from app.core.storage_privacy import secure_tree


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


def validate_release(release):
    if (not isinstance(release,dict) or set(release) != {'git_revision','source_fingerprint'}
            or not isinstance(release['git_revision'],str) or not re.fullmatch(r'[0-9a-f]{40}',release['git_revision'])
            or not isinstance(release['source_fingerprint'],str) or not re.fullmatch(r'[0-9a-f]{64}',release['source_fingerprint'])):
        raise ValueError('Invalid snapshot release identity')


def backup(vectors, uploads, destination, release=None, signing_key=None):
    if release is not None:
        validate_release(release)
    vectors, uploads, destination = validate_paths(vectors, uploads, destination)
    if signing_key and any(Path(signing_key).resolve().is_relative_to(root) for root in (vectors,uploads,destination)):
        raise ValueError('Signing keys must remain outside source storage and snapshots')
    if not vectors.is_dir() or not uploads.is_dir() or destination.exists():
        raise ValueError('Storage must exist and snapshot destination must not exist')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with WorkspaceLock(vectors), tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        staging = Path(temporary) / 'snapshot'
        staging.mkdir()
        for name, source in [('vectors', vectors), ('uploads', uploads)]:
            inventory(source)  # Reject links before following any filesystem content.
            shutil.copytree(source, staging / name, ignore=shutil.ignore_patterns('.workspace.lock'))
        manifest = {'version': 2 if release is not None else 1, 'files': inventory(staging)}
        if release is not None:
            manifest['release'] = dict(release)
        (staging / 'manifest.json').write_text(json.dumps(manifest, indent=2))
        if signing_key:
            from operations.signatures import sign
            sign(staging / 'manifest.json',signing_key,'snapshot')
        secure_tree(staging)
        staging.rename(destination)


def restore(snapshot, vectors, uploads, expected_release=None, allowed_signers=None, signer_identity=None, require_signature=False):
    snapshot, vectors, uploads = validate_paths(snapshot, vectors, uploads)
    manifest_bytes=(snapshot / 'manifest.json').read_bytes()
    signed=(snapshot / 'manifest.json.sig').exists()
    if signed or require_signature or allowed_signers or signer_identity:
        if not allowed_signers or not signer_identity:
            raise ValueError('Signed restore requires external allowed signers and signer identity'
                             + ('' if signed else '. For a snapshot made without a signing key, add --allow-unsigned'))
        if Path(allowed_signers).resolve().is_relative_to(snapshot):
            raise ValueError('Trusted signer configuration must be outside the snapshot')
        from operations.signatures import verify
        verify(snapshot/'manifest.json',allowed_signers,signer_identity,'snapshot',data=manifest_bytes)
    manifest = json.loads(manifest_bytes)
    actual = inventory(snapshot)
    actual.pop('manifest.json', None)
    actual.pop('manifest.json.sig', None)
    if manifest.get('version') not in (1,2) or manifest.get('files') != actual:
        raise ValueError('Snapshot integrity validation failed')
    if manifest['version'] == 2:
        validate_release(manifest.get('release'))
        validate_release(expected_release)
        if manifest['release'] != expected_release:
            raise ValueError('Snapshot release does not match the target checkout')
    elif expected_release is not None:
        raise ValueError('Legacy snapshot has no release identity to verify')
    if not (snapshot / 'vectors').is_dir() or not (snapshot / 'uploads').is_dir():
        raise ValueError('Snapshot is missing storage directories')
    if any(path.exists() and any(path.iterdir()) for path in (vectors, uploads)):
        raise ValueError('Restore requires empty destinations; existing workspaces are never overwritten')
    # Keep the backend stopped until BOTH copies finish. On interruption use fresh empty destinations.
    from operations.accounts import DATABASE, clear_restored_access, copy_database
    top_level = str(snapshot / 'vectors')
    def metadata(directory, names):
        return [name for name in names if directory == top_level and name in {DATABASE, DATABASE + '-wal', DATABASE + '-shm'}]
    with WorkspaceLock(vectors), tempfile.TemporaryDirectory() as temporary:
        # Old sessions and links are cleared before the metadata reaches its destination, and it is placed last.
        copy_database(snapshot / 'vectors', temporary)
        members = clear_restored_access(temporary) if (Path(temporary) / DATABASE).exists() else None
        shutil.copytree(snapshot / 'vectors', vectors, dirs_exist_ok=True, ignore=metadata)
        shutil.copytree(snapshot / 'uploads', uploads, dirs_exist_ok=True)
        copy_database(temporary, vectors)
        secure_tree(vectors)
        secure_tree(uploads)
    return members


def main():
    parser = argparse.ArgumentParser(description='Offline backup/restore. Stop the backend first; use exact live/demo namespace paths.')
    parser.add_argument('operation', choices=['backup', 'restore'])
    parser.add_argument('--vectors', required=True, type=Path)
    parser.add_argument('--uploads', required=True, type=Path)
    parser.add_argument('--snapshot', required=True, type=Path)
    parser.add_argument('--signing-key',type=Path)
    parser.add_argument('--allowed-signers',type=Path)
    parser.add_argument('--signer-identity')
    parser.add_argument('--allow-unsigned',action='store_true',help='Accept a snapshot made without --signing-key: its files are checked, but not who made it')
    parser.add_argument('--release-root',type=Path)
    parser.add_argument('--release-manifest',type=Path)
    args = parser.parse_args()
    if bool(args.release_root) != bool(args.release_manifest):
        parser.error('Use --release-root and --release-manifest together')
    release = None
    if args.release_manifest:
        from operations.release import verified_checkout
        release = verified_checkout(args.release_root,json.loads(args.release_manifest.read_text()))
    if args.operation == 'backup':
        if args.allowed_signers or args.signer_identity or args.allow_unsigned:
            parser.error('Restore-only signature options supplied for backup')
        backup(args.vectors, args.uploads, args.snapshot, release=release,signing_key=args.signing_key)
    else:
        if args.signing_key:
            parser.error('Signing keys are backup-only')
        members = restore(args.snapshot, args.vectors, args.uploads, expected_release=release,allowed_signers=args.allowed_signers,
                          signer_identity=args.signer_identity,require_signature=not args.allow_unsigned)
        if members is not None:
            print('All sessions and unused links were cleared. Review who has access before starting the backend:')
            for member in members:
                print(f"{member['workspace']}: {member['email']} ({member['role']}, {member['status']})")
    print(args.operation + ' completed')


if __name__ == '__main__':
    main()
