"""API boundaries that the document-selection UI relies on."""
from uuid import uuid4
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.models.schemas import MAX_COMPARED_DOCUMENTS, MAX_SELECTED_DOCUMENTS
from tests.conftest import AUTH_HEADERS


def test_published_limits_are_unchanged():
    assert (MAX_SELECTED_DOCUMENTS, MAX_COMPARED_DOCUMENTS) == (20, 10)


# The status at the limit proves validation passed: unknown IDs reach the endpoint's own handling.
@pytest.mark.asyncio
@pytest.mark.parametrize('method,path,body,limit,accepted', [
    ('POST', '/documents/query', {'query': 'backups'}, MAX_SELECTED_DOCUMENTS, 200),
    ('POST', '/chat/query', {'query': 'backups'}, MAX_SELECTED_DOCUMENTS, 200),
    ('POST', '/chat/stream', {'query': 'backups'}, MAX_SELECTED_DOCUMENTS, 200),
    ('POST', '/chat/extract', {'query': 'backups'}, MAX_SELECTED_DOCUMENTS, 409),
    ('POST', '/documents/compare', {'comparison_topic': 'backups'}, MAX_COMPARED_DOCUMENTS, 404),
    ('PUT', f'/feedback/{uuid4()}', {'rating': 'up', 'answer_sha256': 'a' * 64}, MAX_SELECTED_DOCUMENTS, 404),
])
async def test_limit_is_accepted_and_one_more_is_rejected(method, path, body, limit, accepted):
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test', headers=AUTH_HEADERS) as client:
        for count, expected in ((limit, accepted), (limit + 1, 422)):
            response = await client.request(method, '/api/v1' + path,
                                            json=body | {'document_ids': [str(uuid4()) for _ in range(count)]})
            assert response.status_code == expected, (count, response.text)
