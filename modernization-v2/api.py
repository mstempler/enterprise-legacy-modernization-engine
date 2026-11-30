import os
import time
import secrets
from threading import RLock
from dataclasses import asdict
from typing import Literal
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from engine import Modernization, CustomerSession, BrowseSession

app = FastAPI(
    title="Enterprise Legacy Modernization Engine",
    version="0.3.0",
    description="Behavior-preserving modernization laboratory."
)

LOCK = RLock()
SESSIONS = {}
TTL = 900
MAX_SESSIONS = 1000

class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transaction: Literal["customer", "browse"]

class Contact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str = Field(default="", max_length=30)
    street: str = Field(default="", max_length=32)
    city: str = Field(default="", max_length=20)
    state_cd: str = Field(default="", max_length=2)
    zip_code: str = Field(default="", max_length=5)
    phone: str = Field(default="", max_length=10)

class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=8)
    identifier: str = Field(default="", max_length=8)
    contact: Contact = Field(default_factory=Contact)

def prune():
    now = time.monotonic()
    expired = [
        key for key, value in SESSIONS.items()
        if value["expires"] <= now
    ]
    for key in expired:
        del SESSIONS[key]

@app.get("/health")
def health():
    engine = None
    try:
        engine = Modernization()
        engine.db.execute("SELECT 1")
        return {"status":"healthy","backend":"postgresql"}
    except Exception:
        raise HTTPException(503, "Database unavailable")
    finally:
        if engine is not None:
            engine.close()

@app.post("/sessions", status_code=201)
def create_session(request: SessionRequest):
    with LOCK:
        prune()
        if len(SESSIONS) >= MAX_SESSIONS:
            raise HTTPException(429, "Session capacity reached")

        token = secrets.token_urlsafe(32)
        state = (
            CustomerSession() if request.transaction == "customer"
            else BrowseSession()
        )

        SESSIONS[token] = {
            "transaction": request.transaction,
            "state": state,
            "expires": time.monotonic() + TTL
        }

        return {
            "session_id": token,
            "transaction": request.transaction,
            "expires_in": TTL
        }

@app.delete("/sessions/{session_id}")
def close_session(session_id: str):
    with LOCK:
        prune()
        if SESSIONS.pop(session_id, None) is None:
            raise HTTPException(404, "Session not found")
        return {"closed": True}

@app.post("/sessions/{session_id}/{transaction}")
def execute(
    session_id: str,
    transaction: Literal["customer","browse"],
    request: Request
):
    with LOCK:
        prune()
        entry = SESSIONS.get(session_id)

        if entry is None:
            raise HTTPException(404, "Session not found")

        if entry["transaction"] != transaction:
            raise HTTPException(409, "Transaction mismatch")

        engine = None
        try:
            engine = Modernization()
            state = entry["state"]

            if transaction == "customer":
                screen = engine.customer(
                    state, request.key, request.identifier,
                    **request.contact.model_dump(exclude_unset=True)
                )
            else:
                screen = engine.browse(
                    state, request.key, request.identifier
                )

            entry["expires"] = time.monotonic() + TTL

            return {"screen":asdict(screen),"position":asdict(state)}

        except Exception:
            SESSIONS.pop(session_id, None)
            raise HTTPException(503, "Transaction unavailable; session invalidated")

        finally:
            if engine is not None:
                engine.close()
