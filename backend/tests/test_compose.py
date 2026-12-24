"""Verify independently named Compose workspaces without requiring a Docker daemon."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import pytest


def test_compose_projects_do_not_claim_global_container_names():
    if not shutil.which('docker'):
        pytest.skip('Docker CLI unavailable')
    root = Path(__file__).resolve().parents[2]
    env = os.environ | {'APP_MODE':'demo', 'WORKSPACE_ACCESS_TOKEN':'configuration-test-token-' + 'x'*40}
    configs = []
    for name in ['verification-one', 'verification-two']:
        result = subprocess.run(['docker','compose','--env-file','/dev/null','-p',name,'config','--format','json'],
                                cwd=root, env=env, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, 'Compose configuration failed'
        config = json.loads(result.stdout)
        assert all('container_name' not in service for service in config['services'].values())
        for service in config['services'].values():
            assert service['init'] is True
            assert 'ALL' in service['cap_drop']
            assert 'no-new-privileges:true' in service['security_opt']
            assert all(port['host_ip'] == '127.0.0.1' for port in service['ports'])
        assert '/ready' in str(config['services']['backend']['healthcheck']['test'])
        assert config['services']['frontend']['depends_on']['backend']['condition'] == 'service_healthy'
        configs.append(config)
    assert configs[0]['volumes']['chroma_data']['name'] != configs[1]['volumes']['chroma_data']['name']


def test_accounts_mode_reaches_the_container_without_a_token():
    if not shutil.which('docker'):
        pytest.skip('Docker CLI unavailable')
    env = {k: v for k, v in os.environ.items() if k not in {'WORKSPACE_ACCESS_TOKEN', 'SECURE_COOKIES'}} | {'ACCESS_MODE': 'accounts'}
    result = subprocess.run(['docker', 'compose', '--env-file', '/dev/null', 'config', '--format', 'json'],
                            cwd=Path(__file__).resolve().parents[2], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, 'Compose configuration failed'
    values = json.loads(result.stdout)['services']['backend']['environment']
    assert (values['ACCESS_MODE'], values['SECURE_COOKIES'], values['WORKSPACE_ACCESS_TOKEN']) == ('accounts', 'true', '')


SEARCH_SETTINGS = ('CHUNK_SIZE', 'CHUNK_OVERLAP', 'MAX_DOCUMENT_CHUNKS', 'TOP_K_RETRIEVAL', 'SIMILARITY_SCORE_THRESHOLD')


def backend_environment(env_file):
    env = {name: value for name, value in os.environ.items() if name not in SEARCH_SETTINGS}
    result = subprocess.run(['docker', 'compose', '--env-file', str(env_file), 'config', '--format', 'json'],
                            cwd=Path(__file__).resolve().parents[2], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, 'Compose configuration failed'
    return json.loads(result.stdout)['services']['backend']['environment']


def test_documented_search_settings_reach_the_running_backend(tmp_path):
    if not shutil.which('docker'):
        pytest.skip('Docker CLI unavailable')
    chosen = dict(zip(SEARCH_SETTINGS, ('777', '77', '5000', '9', '0.23')))
    env_file = tmp_path / 'search.env'
    env_file.write_text(''.join(f'{name}={value}\n' for name, value in chosen.items()))
    resolved = backend_environment(env_file)
    assert {name: resolved[name] for name in SEARCH_SETTINGS} == chosen

    # The same values in a fresh backend process, where the services read them at import.
    code = """import json
from app.services.chunking_service import chunking_service as c
from app.services.retrieval_service import retrieval_service as r
from app.core.config import settings as s
print(json.dumps([c.chunk_size, c.chunk_overlap, s.MAX_DOCUMENT_CHUNKS, r.default_top_k, r.default_threshold]))"""
    storage = {'CHROMA_PERSIST_DIRECTORY': str(tmp_path / 'v'), 'UPLOAD_DIRECTORY': str(tmp_path / 'u'), 'APP_MODE': 'demo'}
    run = subprocess.run([sys.executable, '-c', code], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=60,
                         env=os.environ | {name: str(value) for name, value in resolved.items()} | storage)
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout.splitlines()[-1]) == [777, 77, 5000, 9, 0.23]


def test_search_defaults_agree_in_compose_the_example_and_the_application():
    if not shutil.which('docker'):
        pytest.skip('Docker CLI unavailable')
    from app.core.config import Settings
    defaults = {name: float(Settings.model_fields[name].default) for name in SEARCH_SETTINGS}
    for source in (os.devnull, Path(__file__).resolve().parents[2] / '.env.example'):
        resolved = backend_environment(source)
        assert {name: float(resolved[name]) for name in SEARCH_SETTINGS} == defaults


@pytest.mark.parametrize('name,value', [('TOP_K_RETRIEVAL', '0'), ('TOP_K_RETRIEVAL', '21'), ('SIMILARITY_SCORE_THRESHOLD', '1.5'),
                                        ('CHUNK_SIZE', '0'), ('CHUNK_OVERLAP', '1000'), ('MAX_DOCUMENT_CHUNKS', 'many')])
def test_unusable_search_settings_stop_the_start(monkeypatch, name, value):
    from pydantic import ValidationError
    from app.core.config import Settings
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings()
