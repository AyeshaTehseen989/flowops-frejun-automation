from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.getenv("FLOWOPS_DB", ROOT / "flowops.db"))
WEBHOOK_SECRET = os.getenv("FLOWOPS_WEBHOOK_SECRET", "dev-secret-change-me")

app = FastAPI(title="FlowOps – FreJun Automation Control Centre", version="1.0.0")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def connect() -> sqlite3.Connection:
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS leads (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL,
          company TEXT NOT NULL, phone TEXT NOT NULL, source TEXT NOT NULL,
          notes TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'new',
          ai_category TEXT, ai_summary TEXT, created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS calls (
          id TEXT PRIMARY KEY, lead_id TEXT NOT NULL REFERENCES leads(id),
          status TEXT NOT NULL, outcome TEXT, duration_seconds INTEGER DEFAULT 0,
          summary TEXT, sentiment TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
          id TEXT PRIMARY KEY, event_key TEXT UNIQUE NOT NULL, event_type TEXT NOT NULL,
          entity_id TEXT, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 1,
          payload TEXT NOT NULL, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS activity (
          id TEXT PRIMARY KEY, level TEXT NOT NULL, message TEXT NOT NULL,
          details TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
        );
        """)


def log(level: str, message: str, details: dict[str, Any] | None = None) -> None:
    with connect() as db:
        db.execute("INSERT INTO activity VALUES (?, ?, ?, ?, ?)",
                   (str(uuid.uuid4()), level, message, json.dumps(details or {}), now()))


class LeadIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=150)
    company: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=7, max_length=30)
    source: str = Field(default="Website", max_length=50)
    notes: str = Field(default="", max_length=2000)


class CallResult(BaseModel):
    outcome: str = Field(pattern="^(connected|no_answer|busy|voicemail|failed)$")
    duration_seconds: int = Field(default=0, ge=0, le=7200)
    transcript: str = Field(default="", max_length=5000)


def classify_lead(lead: dict[str, Any]) -> tuple[str, str]:
    """Deterministic AI stand-in; replace with an LLM provider adapter in production."""
    text = f"{lead.get('notes', '')} {lead.get('company', '')}".lower()
    if any(k in text for k in ("enterprise", "1000 users", "large deployment", "annual contract")):
        category = "enterprise"
    elif any(k in text for k in ("urgent", "today", "asap", "immediately")):
        category = "high_intent"
    elif any(k in text for k in ("pricing", "demo", "trial", "quote")):
        category = "sales_qualified"
    else:
        category = "needs_review"
    summary = f"{lead['name']} from {lead['company']} is classified as {category.replace('_', ' ')}. Source: {lead['source']}."
    return category, summary


def create_call(lead_id: str) -> str:
    call_id = str(uuid.uuid4())
    stamp = now()
    with connect() as db:
        db.execute("INSERT INTO calls (id, lead_id, status, created_at, updated_at) VALUES (?, ?, 'queued', ?, ?)",
                   (call_id, lead_id, stamp, stamp))
        db.execute("UPDATE leads SET status='call_queued', updated_at=? WHERE id=?", (stamp, lead_id))
    return call_id


def process_lead(lead_id: str) -> dict[str, Any]:
    with connect() as db:
        row = db.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Lead not found")
        lead = dict(row)
        if lead["status"] != "new":
            return {"lead_id": lead_id, "status": lead["status"], "message": "Lead already processed"}
    category, summary = classify_lead(lead)
    with connect() as db:
        db.execute("UPDATE leads SET ai_category=?, ai_summary=?, status='qualified', updated_at=? WHERE id=?",
                   (category, summary, now(), lead_id))
    call_id = create_call(lead_id)
    log("success", "Lead classified and call task queued", {"lead_id": lead_id, "call_id": call_id, "category": category})
    return {"lead_id": lead_id, "call_id": call_id, "category": category, "status": "call_queued"}


@app.get("/")
def home():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "flowops", "timestamp": now()}


@app.get("/api/stats")
def stats():
    with connect() as db:
        leads = db.execute("SELECT COUNT(*) n FROM leads").fetchone()["n"]
        calls = db.execute("SELECT COUNT(*) n FROM calls").fetchone()["n"]
        connected = db.execute("SELECT COUNT(*) n FROM calls WHERE status='completed' AND outcome='connected'").fetchone()["n"]
        pending = db.execute("SELECT COUNT(*) n FROM events WHERE status IN ('pending','failed')").fetchone()["n"]
        qualified = db.execute("SELECT COUNT(*) n FROM leads WHERE ai_category IS NOT NULL").fetchone()["n"]
    return {"leads": leads, "calls": calls, "connected_calls": connected, "pending_events": pending,
            "qualified_leads": qualified, "connection_rate": round(connected / calls * 100) if calls else 0}


@app.get("/api/leads")
def list_leads():
    with connect() as db:
        rows = db.execute("SELECT * FROM leads ORDER BY created_at DESC LIMIT 100").fetchall()
    return [dict(r) for r in rows]


@app.post("/api/leads", status_code=201)
def add_lead(payload: LeadIn):
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", payload.email):
        raise HTTPException(422, "Please provide a valid email address")
    lead_id, stamp = str(uuid.uuid4()), now()
    with connect() as db:
        db.execute("INSERT INTO leads (id,name,email,company,phone,source,notes,status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,'new',?,?)",
                   (lead_id, payload.name, payload.email, payload.company, payload.phone,
                    payload.source, payload.notes, stamp, stamp))
    log("info", "New lead received", {"lead_id": lead_id, "source": payload.source})
    result = process_lead(lead_id)
    return {"lead": {"id": lead_id, **payload.model_dump(), "status": result["status"]}, "automation": result}


@app.post("/api/leads/{lead_id}/process")
def run_lead(lead_id: str):
    return process_lead(lead_id)


@app.get("/api/calls")
def list_calls():
    with connect() as db:
        rows = db.execute("SELECT calls.*, leads.name lead_name, leads.company FROM calls JOIN leads ON leads.id=calls.lead_id ORDER BY calls.created_at DESC LIMIT 100").fetchall()
    return [dict(r) for r in rows]


@app.post("/api/calls/{call_id}/simulate")
def simulate_call(call_id: str, result: CallResult):
    with connect() as db:
        call = db.execute("SELECT * FROM calls WHERE id=?", (call_id,)).fetchone()
        if not call:
            raise HTTPException(404, "Call not found")
        if call["status"] == "completed":
            raise HTTPException(409, "Call has already been completed")
        lead = db.execute("SELECT * FROM leads WHERE id=?", (call["lead_id"],)).fetchone()
    transcript = result.transcript.strip()
    summary = (transcript[:180] + ("…" if len(transcript) > 180 else "")) if transcript else f"Simulated call outcome: {result.outcome.replace('_', ' ')}."
    sentiment = "positive" if any(x in transcript.lower() for x in ("interested", "great", "yes", "book")) else "negative" if any(x in transcript.lower() for x in ("not interested", "stop", "angry")) else "neutral"
    stamp = now()
    with connect() as db:
        db.execute("UPDATE calls SET status='completed', outcome=?, duration_seconds=?, summary=?, sentiment=?, updated_at=? WHERE id=?",
                   (result.outcome, result.duration_seconds, summary, sentiment, stamp, call_id))
        new_status = "follow_up" if result.outcome in ("no_answer", "busy", "voicemail") else "contacted"
        db.execute("UPDATE leads SET status=?, updated_at=? WHERE id=?", (new_status, stamp, call["lead_id"]))
    log("success", "Call processed and CRM activity synced", {"call_id": call_id, "outcome": result.outcome, "sentiment": sentiment})
    return {"call_id": call_id, "status": "completed", "outcome": result.outcome,
            "summary": summary, "sentiment": sentiment, "lead_status": new_status,
            "suggested_follow_up": "Send a follow-up email" if new_status == "follow_up" else "No follow-up required"}


def verify_signature(body: bytes, signature: str | None) -> bool:
    if not signature:
        return False
    expected = hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    supplied = signature.removeprefix("sha256=")
    return hmac.compare_digest(expected, supplied)


@app.post("/api/webhooks/voice")
async def voice_webhook(request: Request, x_flowops_signature: str | None = Header(default=None), x_event_id: str | None = Header(default=None)):
    body = await request.body()
    if not verify_signature(body, x_flowops_signature):
        raise HTTPException(401, "Invalid webhook signature")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise HTTPException(400, "Webhook body must be valid JSON")
    event_key = x_event_id or payload.get("event_id")
    if not event_key:
        raise HTTPException(422, "event_id is required for idempotency")
    event_type = payload.get("type", "call.event")
    stamp = now()
    with connect() as db:
        existing = db.execute("SELECT * FROM events WHERE event_key=?", (event_key,)).fetchone()
        if existing:
            return {"accepted": True, "duplicate": True, "event_id": existing["id"]}
        event_id = str(uuid.uuid4())
        db.execute("INSERT INTO events (id,event_key,event_type,entity_id,status,attempts,payload,created_at,updated_at) VALUES (?,?,?,?, 'processed',1,?,?,?)",
                   (event_id, event_key, event_type, payload.get("call_id"), json.dumps(payload), stamp, stamp))
    log("success", "Voice webhook accepted", {"event_id": event_id, "event_type": event_type})
    return {"accepted": True, "duplicate": False, "event_id": event_id}


@app.get("/api/activity")
def activity():
    with connect() as db:
        rows = db.execute("SELECT * FROM activity ORDER BY created_at DESC LIMIT 30").fetchall()
    return [dict(r) for r in rows]


@app.get("/api/events")
def events():
    with connect() as db:
        rows = db.execute("SELECT * FROM events ORDER BY created_at DESC LIMIT 50").fetchall()
    return [dict(r) for r in rows]


@app.post("/api/demo/reset")
def reset_demo():
    with connect() as db:
        db.execute("DELETE FROM events")
        db.execute("DELETE FROM activity")
        db.execute("DELETE FROM calls")
        db.execute("DELETE FROM leads")
    log("info", "Demo workspace reset")
    return {"reset": True}


init_db()
