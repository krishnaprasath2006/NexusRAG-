import asyncio
import jwt
from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.rag.llm import validated_quotes, ABSTENTION
from app.rag.service import _evidence_supported
from app.retrieval.search import Evidence
from .conftest import bootstrap_owner, csrf


def test_logout_revokes_copied_token_and_expired_token(client):
    owner = bootstrap_owner(client)
    token = client.cookies.get('nexusrag_access')
    assert client.post('/api/v1/auth/logout', headers=csrf(client)).status_code == 200
    client.cookies.set('nexusrag_access', token)
    assert client.get('/api/v1/auth/me').status_code == 401
    client.cookies.clear()
    expired = jwt.encode({'sub': owner['id'], 'jti': 'expired', 'iat': datetime.now(timezone.utc) - timedelta(hours=2),
                          'exp': datetime.now(timezone.utc) - timedelta(hours=1)}, settings.nexus_secret_key, algorithm='HS256')
    client.cookies.set('nexusrag_access', expired)
    assert client.get('/api/v1/auth/me').status_code == 401


def test_kb_lifecycle_and_missing_admin_access(client):
    bootstrap_owner(client)
    assert client.get('/api/v1/knowledge-bases/does-not-exist').status_code == 404
    kb = client.post('/api/v1/knowledge-bases', headers=csrf(client), json={'name': 'Before'}).json()['id']
    changed = client.patch(f'/api/v1/knowledge-bases/{kb}', headers=csrf(client), json={'name': 'After'})
    assert changed.status_code == 200 and changed.json()['name'] == 'After'
    session = client.post('/api/v1/chat/sessions', headers=csrf(client), json={'kb_id': kb}).json()['id']
    assert client.delete(f'/api/v1/chat/sessions/{session}', headers=csrf(client)).status_code == 204
    assert client.get(f'/api/v1/chat/sessions/{session}/messages').status_code == 404
    assert client.delete(f'/api/v1/knowledge-bases/{kb}', headers=csrf(client)).status_code == 204
    assert client.get(f'/api/v1/knowledge-bases/{kb}').status_code == 404


def test_quote_validation_rejects_invented_claim_with_valid_citation():
    evidence = [{'source_id': 'S1', 'text': 'The readiness probe uses port 8080.'}]
    assert validated_quotes({'quotes': [{'source_id': 'S1', 'quote': 'The readiness probe uses port 9090.'}]}, evidence) == ABSTENTION
    assert validated_quotes({'quotes': [{'source_id': 'S99', 'quote': evidence[0]['text']}]}, evidence) == ABSTENTION
    assert validated_quotes({'quotes': [{'source_id': 'S1', 'quote': evidence[0]['text']}]}, evidence).endswith('[S1]')


def test_absent_incident_id_is_not_supported_by_high_rank():
    item = Evidence('c', 1, 'd', 'runbook.pdf', 1, None, None, 'Incident AR-503-042 uses port 8080.', .9, .04, 'S1')
    assert not _evidence_supported([item], 'What caused incident MOON-999?')
    assert _evidence_supported([item], 'Which port does incident AR-503-042 use?')


def test_missing_model_returns_actionable_error(monkeypatch):
    import httpx
    import app.rag.llm as llm
    class Client:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def post(self, url, **kwargs):
            return httpx.Response(404, request=httpx.Request('POST', url))
    monkeypatch.setattr(llm.httpx, 'AsyncClient', Client)
    import pytest
    with pytest.raises(RuntimeError, match='ollama pull'):
        asyncio.run(llm.generate_grounded_answer('Which port?', [{'source_id':'S1', 'filename':'x.txt', 'text':'Use port 8080.'}]))


def test_process_memory_measurement_on_current_platform():
    from app.api.routes import process_rss_mb

    value = process_rss_mb()
    assert value is not None and value > 0
