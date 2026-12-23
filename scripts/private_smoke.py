"""Disposable CI only: reconfigure demo containers with two synthetic personal credentials."""
import hashlib
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
import uuid
import fitz

TOKENS = {owner:'ci-personal-'+owner+'-'+'x'*40 for owner in ('alice','bob')}
BASE = 'http://127.0.0.1:8008/api/v1'


def request(path,token,data=None,method='GET',content_type='application/json'):
    headers={'Authorization':'Bearer '+token,'Content-Type':content_type}
    with urllib.request.urlopen(urllib.request.Request(BASE+path,data=data,headers=headers,method=method),timeout=60) as response:
        return json.load(response)


def denied(path,token,code,method='GET'):
    try:
        request(path,token,method=method)
    except urllib.error.HTTPError as exc:
        assert exc.code == code
    else:
        raise AssertionError('Private-corpus boundary failed')


def upload(owner):
    with fitz.open() as pdf:
        pdf.new_page().insert_text((50,72),owner+' private backups are retained for 14 days.')
        content=pdf.tobytes()
    boundary=uuid.uuid4().hex
    body=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="private.pdf"\r\nContent-Type: application/pdf\r\n\r\n'.encode()+content+f'\r\n--{boundary}--\r\n'.encode())
    return request('/documents/upload',TOKENS[owner],body,'POST','multipart/form-data; boundary='+boundary)['document']


def personal_environment():
    configuration={owner:{'token_sha256':hashlib.sha256(token.encode()).hexdigest(),'expires_at':int(time.time())+3600}
                   for owner,token in TOKENS.items()}
    return os.environ | {'USER_CREDENTIALS':json.dumps(configuration),'LEGACY_OWNER_ID':'alice','OPENAI_API_KEY':''}


def main():
    assert os.environ.get('GITHUB_ACTIONS') == 'true', 'Run only in the disposable GitHub container job'
    assert os.environ.get('APP_MODE') == 'demo', 'Disposable demo containers required'
    env=personal_environment()
    command=['docker','compose']
    subprocess.run(command+['up','-d','--wait','--wait-timeout','180'],env=env,check=True)
    documents={owner:upload(owner) for owner in TOKENS}
    vote_id=str(uuid.uuid4())
    try:
        vote=json.dumps({'rating':'up','answer_sha256':'a'*64,'document_ids':[documents['alice']['id']]}).encode()
        assert request('/feedback/'+vote_id,TOKENS['alice'],vote,'PUT')['rating']=='up'
        denied('/feedback/'+vote_id,TOKENS['bob'],404)
        for owner,token in TOKENS.items():
            session=request('/session',token)
            assert session['access'] == 'private_corpus' and session['owner_id'] == owner
            own=documents[owner]['id']
            foreign=documents['bob' if owner=='alice' else 'alice']['id']
            assert [d['id'] for d in request('/documents',token)['documents']] == [own]
            denied('/documents/'+foreign+'/chunks',token,404)
            denied('/documents/'+foreign,token,404,'DELETE')
            payload=json.dumps({'query':'private backups','document_ids':[foreign],'score_threshold':0}).encode()
            assert request('/documents/query',token,payload,'POST')['chunks'] == []
        denied('/documents',env['WORKSPACE_ACCESS_TOKEN'],401)
        subprocess.run(command+['restart','backend'],env=env,check=True)
        subprocess.run(command+['up','-d','--wait','--wait-timeout','180'],env=env,check=True)
        assert request('/feedback/'+vote_id,TOKENS['alice'])['rating']=='up'
        denied('/feedback/'+vote_id,TOKENS['bob'],404)
        for owner,token in TOKENS.items():
            rows=request('/documents',token)['documents']
            assert [d['id'] for d in rows] == [documents[owner]['id']]
            assert rows[0]['content_sha256'] == documents[owner]['content_sha256']
        print('Private-corpus deployment checks passed')
    finally:
        for owner,document in documents.items():
            request('/documents/'+document['id'],TOKENS[owner],method='DELETE')


if __name__ == '__main__':
    main()
