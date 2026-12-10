"""Disposable CI workspace only. Upload, retrieve, restart externally, verify and delete."""
import json
import os
from pathlib import Path
import sys
import urllib.request
import urllib.error
import uuid
import fitz

ORIGIN = 'http://127.0.0.1:8008/api/v1'


def request(path, data=None, method='GET', content_type='application/json', authorized=True):
    headers = {'Content-Type': content_type}
    if authorized:
        headers['Authorization'] = 'Bearer ' + os.environ['WORKSPACE_ACCESS_TOKEN']
    with urllib.request.urlopen(urllib.request.Request(ORIGIN + path, data=data, headers=headers, method=method), timeout=60) as response:
        return json.load(response)


def main():
    mode, state = sys.argv[1], Path(sys.argv[2])
    if mode not in {'seed', 'verify'}:
        raise ValueError('Expected seed or verify')
    assert request('/ready')['status'] == 'ready'
    try:
        request('/documents', authorized=False)
    except urllib.error.HTTPError as exc:
        assert exc.code == 401
    else:
        raise AssertionError('Anonymous document access succeeded')
    with urllib.request.urlopen('http://127.0.0.1:3002', timeout=30) as response:
        assert response.status == 200
    if mode == 'seed':
        with fitz.open() as pdf:
            pdf.new_page().insert_text((50,72), 'Lyra production backups are retained for 30 days.')
            content = pdf.tobytes()
        boundary = uuid.uuid4().hex
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="smoke.pdf"\r\nContent-Type: application/pdf\r\n\r\n'.encode()
                + content + f'\r\n--{boundary}--\r\n'.encode())
        document = request('/documents/upload', body, 'POST', 'multipart/form-data; boundary=' + boundary)['document']
        state.write_text(json.dumps(document))
    else:
        document = json.loads(state.read_text())
    restored = next(item for item in request('/documents')['documents'] if item['id'] == document['id'])
    for field in ('content_sha256', 'created_at', 'page_count', 'chunk_count'):
        assert restored[field] == document[field], 'Persisted metadata changed: ' + field
    assert restored['status'] == 'ready' and restored['searchable']
    source = request('/documents/' + document['id'] + '/chunks')['chunks']
    assert source and all(chunk['char_end'] - chunk['char_start'] == len(chunk['content']) for chunk in source)
    payload = json.dumps({'query':'Lyra backup retention', 'document_ids':[document['id']], 'score_threshold':0.1, 'top_k':1}).encode()
    result = request('/documents/query', payload, 'POST')
    assert result['chunks'][0]['doc_id'] == document['id']
    assert '30 days' in result['chunks'][0]['content']
    if mode == 'verify':
        request('/documents/' + document['id'], method='DELETE')
        assert request('/documents/query', payload, 'POST')['chunks'] == []
    print(mode + ': deployment checks passed')


if __name__ == '__main__':
    main()
