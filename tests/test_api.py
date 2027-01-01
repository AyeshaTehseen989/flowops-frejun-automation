import hashlib, hmac, json
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def lead_payload(**overrides):
    data = {"name":"Aarav Mehta", "email":"aarav@example.com", "company":"Acme SaaS",
            "phone":"+919876543210", "source":"Website", "notes":"Need a demo and pricing this week"}
    data.update(overrides)
    return data


def test_health():
    r = client.get('/api/health')
    assert r.status_code == 200 and r.json()['status'] == 'ok'


def test_lead_creation_classifies_and_queues_call():
    r = client.post('/api/leads', json=lead_payload())
    assert r.status_code == 201
    body = r.json()
    assert body['automation']['category'] == 'sales_qualified'
    assert body['automation']['status'] == 'call_queued'
    assert body['lead']['status'] == 'call_queued'
    assert client.get('/api/calls').json()[0]['lead_id'] == body['lead']['id']


def test_invalid_email_rejected():
    r = client.post('/api/leads', json=lead_payload(email='not-an-email'))
    assert r.status_code == 422


def test_call_simulation_updates_lead_and_summary():
    created = client.post('/api/leads', json=lead_payload(notes='urgent enterprise deployment')).json()
    call_id = created['automation']['call_id']
    r = client.post(f'/api/calls/{call_id}/simulate', json={"outcome":"connected","duration_seconds":75,"transcript":"Great, we are interested. Please book a demo."})
    assert r.status_code == 200
    assert r.json()['sentiment'] == 'positive'
    assert r.json()['lead_status'] == 'contacted'
    assert client.get('/api/leads').json()[0]['status'] == 'contacted'


def test_call_cannot_be_completed_twice():
    created = client.post('/api/leads', json=lead_payload()).json()
    call_id = created['automation']['call_id']
    payload = {"outcome":"no_answer","duration_seconds":0,"transcript":""}
    assert client.post(f'/api/calls/{call_id}/simulate', json=payload).status_code == 200
    assert client.post(f'/api/calls/{call_id}/simulate', json=payload).status_code == 409


def test_webhook_requires_valid_signature_and_is_idempotent():
    payload = json.dumps({"event_id":"evt-test-unique","type":"call.completed","call_id":"call-demo"}).encode()
    bad = client.post('/api/webhooks/voice', content=payload, headers={'Content-Type':'application/json','X-Flowops-Signature':'bad'})
    assert bad.status_code == 401
    signature = hmac.new(b'dev-secret-change-me', payload, hashlib.sha256).hexdigest()
    headers = {'Content-Type':'application/json','X-Flowops-Signature':f'sha256={signature}'}
    first = client.post('/api/webhooks/voice', content=payload, headers=headers)
    second = client.post('/api/webhooks/voice', content=payload, headers=headers)
    assert first.status_code == 200 and first.json()['duplicate'] is False
    assert second.status_code == 200 and second.json()['duplicate'] is True
