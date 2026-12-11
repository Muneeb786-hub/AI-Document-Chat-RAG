"""Real ephemeral SSH signatures: no user keys, agent, provider or external trust service."""
import json
from pathlib import Path
import shutil
import subprocess
import pytest
from operations.signatures import sign,verify
from operations.snapshot import backup,restore
from tests.test_snapshot import storage

pytestmark=pytest.mark.skipif(not shutil.which('ssh-keygen'),reason='Offline signatures require OpenSSH on the operator/CI host')


@pytest.fixture
def signer(tmp_path):
    key=tmp_path/'synthetic-ed25519'
    subprocess.run(['ssh-keygen','-q','-t','ed25519','-N','','-f',str(key)],check=True,capture_output=True)
    allowed=tmp_path/'allowed-signers'
    allowed.write_text('fixture '+key.with_suffix('.pub').read_text())
    return key,allowed


def test_release_signature_binds_bytes_identity_and_namespace(tmp_path,signer):
    key,allowed=signer
    manifest=tmp_path/'release.json'
    manifest.write_text('{"source_fingerprint":"synthetic"}')
    sign(manifest,key,'release')
    verify(manifest,allowed,'fixture','release')
    for identity,kind in [('stranger','release'),('fixture','snapshot')]:
        with pytest.raises(ValueError): verify(manifest,allowed,identity,kind)
    manifest.write_text('{"source_fingerprint":"modified"}')
    with pytest.raises(ValueError): verify(manifest,allowed,'fixture','release')
    assert key.read_text() not in manifest.read_text()+manifest.with_name('release.json.sig').read_text()


def test_signed_snapshot_verifies_before_any_restore_writes(storage,tmp_path,signer):
    key,allowed=signer
    vectors,uploads,snapshot=storage
    backup(vectors,uploads,snapshot,signing_key=key)
    target,sources=tmp_path/'restored-vectors',tmp_path/'restored-uploads'
    with pytest.raises(ValueError): restore(snapshot,target,sources)
    with pytest.raises(ValueError): restore(snapshot,target,sources,allowed_signers=allowed,signer_identity='wrong')
    assert not target.exists() and not sources.exists()
    restore(snapshot,target,sources,allowed_signers=allowed,signer_identity='fixture',require_signature=True)
    assert (sources/'source.pdf').read_bytes()==b'synthetic-source-bytes'
    manifest=snapshot/'manifest.json'
    data=json.loads(manifest.read_text()); data['version']=999
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError): restore(snapshot,tmp_path/'other-vectors',tmp_path/'other-uploads',allowed_signers=allowed,signer_identity='fixture')
    assert not (tmp_path/'other-vectors').exists()


def test_stripped_signature_does_not_bypass_explicit_trust_requirement(storage,tmp_path,signer):
    key,allowed=signer
    vectors,uploads,snapshot=storage
    backup(vectors,uploads,snapshot,signing_key=key)
    (snapshot/'manifest.json.sig').unlink()
    with pytest.raises(ValueError): restore(snapshot,tmp_path/'target',tmp_path/'sources',allowed_signers=allowed,signer_identity='fixture',require_signature=True)
    assert not (tmp_path/'target').exists()
