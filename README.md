# FlowOps — AI Automation Control Centre for FreJun

A portfolio-ready automation operations demo inspired by FreJun Dialer and FreJun Teler. It demonstrates lead intake, deterministic AI-style classification, call-task orchestration, simulated voice outcomes, post-call summaries, CRM status updates, signed webhooks, idempotency and execution logs.

> **Scope honesty:** this is a local portfolio simulation. It does not place real telephone calls, connect to a live HubSpot account, or invoke a paid LLM. Those integrations require credentials, consent controls and a deployed HTTPS endpoint. The API boundaries and Make.com scenario plan are included so those adapters can be added safely.

## Why this is relevant to FreJun

FreJun's public product positioning combines CRM-connected business calling (Dialer) with programmable voice infrastructure and webhooks (Teler). This project models the operational bridge: a business lead enters, gets classified, creates a call task, receives a simulated call result, and updates the lead record with a summary and next action.

## Features

- Responsive operations dashboard with lead, call, qualification and connection metrics.
- Lead capture form that triggers a multi-step workflow.
- Rule-based classification categories: `enterprise`, `high_intent`, `sales_qualified`, `needs_review`.
- Call task queue and simulated connected / no-answer outcomes.
- Transcript summary and basic sentiment extraction.
- Lead status sync after call completion.
- HMAC-SHA256 webhook signature verification and duplicate-event protection.
- Execution activity log and JSON API.
- Postman collection and Make.com scenario implementation guide.

## Tech stack

- Python 3.10+
- FastAPI + Uvicorn
- SQLite (no external database required)
- HTML, CSS and vanilla JavaScript
- Pytest + FastAPI TestClient

## Run locally (Windows PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:FLOWOPS_WEBHOOK_SECRET = "replace-with-a-long-random-secret"
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000. On first launch the SQLite database is created automatically.

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export FLOWOPS_WEBHOOK_SECRET="replace-with-a-long-random-secret"
uvicorn app.main:app --reload
```

## Run tests

```bash
pytest -q
```

Tests cover health, lead validation, lead classification and call queueing, call result processing, duplicate call completion protection, webhook signature rejection, and webhook idempotency.

## API quick reference

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Health check |
| GET | `/api/stats` | Dashboard metrics |
| GET | `/api/leads` | List leads |
| POST | `/api/leads` | Create lead and run automation |
| POST | `/api/leads/{id}/process` | Re-run lead processing when status is `new` |
| GET | `/api/calls` | List voice tasks |
| POST | `/api/calls/{id}/simulate` | Simulate a call result |
| POST | `/api/webhooks/voice` | Accept signed, idempotent voice events |
| GET | `/api/activity` | Execution log |
| GET | `/api/events` | Webhook event ledger |
| POST | `/api/demo/reset` | Clear local demo data |

Interactive API documentation: http://127.0.0.1:8000/docs

## Webhook contract

Send raw JSON and sign the exact raw bytes with HMAC-SHA256 using `FLOWOPS_WEBHOOK_SECRET`:

```python
import hashlib, hmac
signature = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
headers = {"X-Flowops-Signature": f"sha256={signature}", "X-Event-Id": "provider-event-unique-id"}
```

The event ID is unique per provider event. Replayed events return `duplicate: true` and are not inserted twice.

## Make.com recreation

See [`make-blueprint/README.md`](make-blueprint/README.md) for the exact module-by-module scenario, routers, webhook mapping, CRM sync and error-handling design.

## Demo walkthrough

1. Start the app and open the dashboard.
2. Add a lead with notes like "Interested in a demo and pricing this week".
3. Observe AI category `sales_qualified`, a queued call and activity log entry.
4. Click **Simulate connect**; the call is marked complete and the lead becomes `contacted`.
5. Add another lead, then click **No answer**; the lead becomes `follow_up`.
6. Open `/docs` to inspect API routes and try the endpoints.
7. Import `postman/FlowOps.postman_collection.json` into Postman.

## Suggested next production upgrades

- HubSpot OAuth + contact upsert with external ID mapping.
- Real LLM adapter with schema-validated JSON output and prompt versioning.
- FreJun Teler adapter behind a provider interface; never hard-code credentials.
- Consent, DND and local calling-hour policy before dialing.
- Durable background queue, retry/backoff and dead-letter queue.
- Role-based access control, audit retention, encryption and PII redaction.

## Repository structure

```text
flowops-frejun/
├── app/main.py
├── static/index.html
├── static/styles.css
├── static/app.js
├── tests/test_api.py
├── postman/FlowOps.postman_collection.json
├── make-blueprint/README.md
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```
