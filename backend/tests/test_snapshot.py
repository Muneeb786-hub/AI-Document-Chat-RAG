"""Snapshot safety and persistence restore regressions, entirely local."""
import shlex
import sqlite3
import subprocess
import sys
from pathlib import Path
import pytest
from operations.snapshot import backup, restore
from app.core.workspace_lock import WorkspaceLock


@pytest.fixture
def storage(tmp_path):
    vectors, uploads, snapshot = (tmp_path / name for name in ('vectors','uploads','snapshot'))
    vectors.mkdir()
    uploads.mkdir()
    with sqlite3.connect(vectors / 'documents.sqlite3') as db:
        db.execute('CREATE TABLE documents (id TEXT)')
        db.execute("INSERT INTO documents VALUES ('persistent-document')")
    (uploads / 'source.pdf').write_bytes(b'synthetic-source-bytes')
    return vectors, uploads, snapshot


def test_snapshot_restores_metadata_and_original_source(storage, tmp_path):
    vectors, uploads, snapshot = storage
    backup(vectors, uploads, snapshot)
    restored_vectors, restored_uploads = tmp_path / 'restored-vectors', tmp_path / 'restored-uploads'
    restore(snapshot, restored_vectors, restored_uploads)
    with sqlite3.connect(restored_vectors / 'documents.sqlite3') as db:
        assert db.execute('SELECT id FROM documents').fetchone()[0] == 'persistent-document'
    assert (restored_uploads / 'source.pdf').read_bytes() == b'synthetic-source-bytes'
    with pytest.raises(ValueError):
        restore(snapshot, restored_vectors, restored_uploads)


def test_active_writer_blocks_snapshot(storage):
    vectors, uploads, snapshot = storage
    with WorkspaceLock(vectors), pytest.raises(RuntimeError):
        backup(vectors, uploads, snapshot)
    assert not snapshot.exists()


def test_corrupted_backup_is_rejected_before_restore(storage, tmp_path):
    vectors, uploads, snapshot = storage
    backup(vectors, uploads, snapshot)
    (snapshot / 'uploads' / 'source.pdf').write_bytes(b'changed')
    with pytest.raises(ValueError, match='integrity'):
        restore(snapshot, tmp_path / 'new-vectors', tmp_path / 'new-uploads')
    assert not (tmp_path / 'new-vectors').exists()


def test_links_and_nested_destination_are_rejected(storage):
    vectors, uploads, snapshot = storage
    with pytest.raises(ValueError):
        backup(vectors, uploads, uploads / 'snapshot')
    (uploads / 'linked').symlink_to(vectors / 'documents.sqlite3')
    with pytest.raises(ValueError, match='symbolic'):
        backup(vectors, uploads, snapshot)


def test_release_bound_restore_requires_matching_identity_before_writing(storage, tmp_path):
    vectors, uploads, snapshot = storage
    release = {'git_revision':'a'*40,'source_fingerprint':'b'*64}
    backup(vectors,uploads,snapshot,release=release)
    target, sources = tmp_path/'target-vectors', tmp_path/'target-uploads'
    for identity in [None, release | {'git_revision':'c'*40}, release | {'source_fingerprint':'d'*64}]:
        with pytest.raises(ValueError):
            restore(snapshot,target,sources,expected_release=identity)
        assert not target.exists() and not sources.exists()
    restore(snapshot,target,sources,expected_release=release)
    assert (sources/'source.pdf').read_bytes() == b'synthetic-source-bytes'


def test_legacy_backup_cannot_claim_verified_release(storage,tmp_path):
    vectors, uploads, snapshot = storage
    backup(vectors,uploads,snapshot)
    with pytest.raises(ValueError,match='Legacy'):
        restore(snapshot,tmp_path/'new-vectors',tmp_path/'new-uploads',
                expected_release={'git_revision':'a'*40,'source_fingerprint':'b'*64})


def test_documented_commands_back_up_and_restore(storage, tmp_path):
    """Runs the first commands of the backup section exactly as written, apart from the example paths."""
    vectors, uploads, _ = storage
    guide = (Path(__file__).resolve().parents[2] / 'docs/deployment.md').read_text()
    section = guide.split('## Offline backup and restore', 1)[1]
    commands = section.split('```sh\n', 1)[1].split('```', 1)[0].strip().splitlines()
    assert [command.split()[3] for command in commands] == ['backup', 'restore']
    paths = {'/path/to/vectors/demo': vectors, '/path/to/uploads/demo': uploads, '/backups': tmp_path / 'backups',
             '/restore/vectors/demo': tmp_path / 'restored/vectors', '/restore/uploads/demo': tmp_path / 'restored/uploads'}
    for command in commands:
        words = shlex.split(command)
        for example, path in paths.items():
            words = [word.replace(example, str(path)) if word.startswith(example) else word for word in words]
        result = subprocess.run([sys.executable, *words[1:]], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
    assert (tmp_path / 'restored/uploads/source.pdf').read_bytes() == b'synthetic-source-bytes'
