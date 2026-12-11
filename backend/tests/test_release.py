"""Provenance must detect drift without reading application configuration or user data."""
import json
import pytest
from operations.release import build_report, verify_report


@pytest.fixture
def source(tmp_path):
    (tmp_path/'backend/app').mkdir(parents=True)
    (tmp_path/'backend/app/main.py').write_text('version = 1\n')
    (tmp_path/'backend/requirements.txt').write_text('example==1\n')
    (tmp_path/'frontend/src').mkdir(parents=True)
    (tmp_path/'frontend/src/page.tsx').write_text('export default 1;')
    return tmp_path


def test_manifest_is_deterministic_and_detects_source_and_commit_drift(source):
    report = build_report(source,'a'*40)
    assert report == build_report(source,'a'*40)
    verify_report(source,report,'a'*40)
    with pytest.raises(ValueError):
        verify_report(source,report,'b'*40)
    (source/'backend/app/main.py').write_text('version = 2\n')
    with pytest.raises(ValueError):
        verify_report(source,report,'a'*40)


def test_secrets_documents_and_build_artifacts_do_not_enter_manifest(source):
    before = build_report(source,'a'*40)
    for name in ['.env','backend/data/source.pdf','frontend/src/.env.local','frontend/src/data/private.txt','frontend/node_modules/secret.js']:
        path=source/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text('private-credential-and-content')
    report = build_report(source,'a'*40)
    assert report == before
    assert 'private' not in json.dumps(report)


def test_symlinked_source_and_invalid_revision_are_rejected(source):
    (source/'frontend/src/link.ts').symlink_to(source/'backend/requirements.txt')
    with pytest.raises(ValueError,match='symbolic'):
        build_report(source,'a'*40)
    with pytest.raises(ValueError,match='commit'):
        build_report(source,'not-a-commit')


def test_cli_requires_clean_checkout_and_external_output(source):
    import subprocess
    import sys
    subprocess.run(['git','init',str(source)],check=True,capture_output=True)
    subprocess.run(['git','-C',str(source),'add','.'],check=True,capture_output=True)
    subprocess.run(['git','-C',str(source),'-c','user.name=Tests','-c','user.email=tests@example.invalid',
                    'commit','-m','Initial fixture'],check=True,capture_output=True)
    output = source.parent / (source.name + '-release.json')
    command = [sys.executable,'-m','operations.release','--root',str(source)]
    generated = subprocess.run(command+['--output',str(output)],capture_output=True,text=True,cwd=__import__('pathlib').Path(__file__).resolve().parents[1])
    assert generated.returncode == 0, generated.stderr
    verified = subprocess.run(command+['--verify',str(output)],capture_output=True,text=True,cwd=__import__('pathlib').Path(__file__).resolve().parents[1])
    assert verified.returncode == 0, verified.stderr
    backend = __import__('pathlib').Path(__file__).resolve().parents[1]
    vectors, uploads = source.parent/(source.name+'-vectors'), source.parent/(source.name+'-uploads')
    vectors.mkdir(); uploads.mkdir()
    (vectors/'index.txt').write_text('synthetic-index')
    (uploads/'source.pdf').write_bytes(b'synthetic-source')
    snapshot = source.parent/(source.name+'-snapshot')
    common = ['--release-root',str(source),'--release-manifest',str(output),'--snapshot',str(snapshot)]
    backed = subprocess.run([sys.executable,'-m','operations.snapshot','backup','--vectors',str(vectors),
                            '--uploads',str(uploads)]+common,cwd=backend,capture_output=True,text=True)
    assert backed.returncode == 0, backed.stderr
    restored_vectors = source.parent/(source.name+'-restored-vectors')
    restored_uploads = source.parent/(source.name+'-restored-uploads')
    restore_command = [sys.executable,'-m','operations.snapshot','restore','--vectors',str(restored_vectors),
                       '--uploads',str(restored_uploads)]+common
    refused = subprocess.run(restore_command,cwd=backend,capture_output=True,text=True)
    assert refused.returncode != 0 and 'Signed restore requires' in refused.stderr
    assert not restored_vectors.exists() and not restored_uploads.exists()
    restored = subprocess.run(restore_command+['--allow-unsigned'],cwd=backend,capture_output=True,text=True)
    assert restored.returncode == 0, restored.stderr
    assert (restored_uploads/'source.pdf').read_bytes() == b'synthetic-source'
    unsafe = subprocess.run(command+['--output',str(source/'manifest.json')],capture_output=True,text=True,cwd=__import__('pathlib').Path(__file__).resolve().parents[1])
    assert unsafe.returncode != 0 and not (source/'manifest.json').exists()
    (source/'backend/app/main.py').write_text('changed')
    dirty = subprocess.run(command+['--verify',str(output)],capture_output=True,text=True,cwd=__import__('pathlib').Path(__file__).resolve().parents[1])
    assert dirty.returncode != 0 and 'clean checkout' in dirty.stderr
