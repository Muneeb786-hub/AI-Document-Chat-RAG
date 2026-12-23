"""Verify independently named Compose workspaces without requiring a Docker daemon."""
import json
import os
from pathlib import Path
import shutil
import subprocess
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
