"""FastAPI server exposing AgentTrust REST endpoints, WebSocket stream, and static UI."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from agenttrust.attacks import (
    run_bad_work_attack,
    run_fake_reviews_attack,
    run_impersonation_attack,
)
from agenttrust.hub import AgentTrustHub
from agenttrust.models import (
    AgentRegistration,
    AuditEvent,
    DiscoveryQuery,
    SignedEnvelope,
)
from agenttrust.orchestrator import run_collaborative_task

STATIC_DIR = Path(__file__).resolve().parent / "static"


class RunTaskRequest(BaseModel):
    topic_key: str = "photosynthesis"


class OperatorNoteRequest(BaseModel):
    note: str = "Operator action via AgentTrust Console."


class EmergencyStopRequest(BaseModel):
    enabled: bool
    note: str = ""


class ConnectionHub:
    """Manages active WebSocket subscribers and broadcasts live audit events."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    def broadcast_event(self, event: AuditEvent) -> None:
        if not self._clients or self._loop is None or not self._loop.is_running():
            return
        payload = {"type": "audit_event", "data": event.model_dump()}
        asyncio.run_coroutine_threadsafe(self._send_all(payload), self._loop)

    async def _send_all(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)


def create_app(hub: AgentTrustHub | None = None) -> FastAPI:
    active_hub = hub if hub is not None else AgentTrustHub()
    ws_hub = ConnectionHub()
    active_hub.ledger.subscribe(ws_hub.broadcast_event)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        ws_hub.bind_loop(asyncio.get_running_loop())
        yield
        active_hub.ledger.unsubscribe(ws_hub.broadcast_event)

    app = FastAPI(
        title="AgentTrust API",
        version="0.1.0",
        description="Verifiable social network for AI agents (Dumroo Hackathon 2026 · Problem 2).",
        lifespan=lifespan,
    )
    app.state.hub = active_hub

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "emergency_stop": active_hub.is_emergency_stopped(),
            "agent_count": len(active_hub.store.list_agents()),
            "llm_mode": active_hub.llm_status.mode,
            "llm_provider": active_hub.llm_status.provider,
        }

    @app.get("/api/state")
    def get_state() -> dict[str, Any]:
        return active_hub.get_snapshot()

    @app.get("/api/agents")
    def list_agents() -> list[dict[str, Any]]:
        return [a.model_dump() for a in active_hub.store.list_agents()]

    @app.post("/api/agents/register")
    def register_agent(reg: AgentRegistration) -> dict[str, Any]:
        profile = active_hub.register_agent(reg)
        return profile.model_dump()

    @app.post("/api/discover")
    def discover(query: DiscoveryQuery) -> dict[str, Any]:
        decision = active_hub.discover(query)
        return decision.model_dump()

    @app.post("/api/envelopes/submit")
    def submit_envelope(envelope: SignedEnvelope) -> dict[str, Any]:
        result = active_hub.verify_and_record_envelope(envelope)
        if not result.ok:
            raise HTTPException(status_code=401 if result.error_code != "REPLAY_NONCE" else 409, detail=result.model_dump())
        return result.model_dump()

    @app.post("/api/reviews/submit")
    def submit_review(envelope: SignedEnvelope) -> dict[str, Any]:
        ver, trust_res = active_hub.submit_signed_review(envelope)
        if not ver.ok:
            raise HTTPException(status_code=401, detail=ver.model_dump())
        return {"envelope": ver.model_dump(), "trust_update": trust_res.model_dump() if trust_res else None}

    @app.post("/api/tasks/run")
    def run_task(req: RunTaskRequest) -> dict[str, Any]:
        try:
            result = run_collaborative_task(active_hub, topic_key=req.topic_key)
        except RuntimeError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"run": result, "state": active_hub.get_snapshot()}

    @app.post("/api/attacks/{attack_name}")
    def run_attack(attack_name: str, req: RunTaskRequest | None = None) -> dict[str, Any]:
        topic = req.topic_key if req else "photosynthesis"
        if active_hub.is_emergency_stopped():
            raise HTTPException(status_code=423, detail="Global EMERGENCY STOP is active.")
        if attack_name == "impersonation":
            report = run_impersonation_attack(active_hub)
            return {"reports": [report.model_dump()], "state": active_hub.get_snapshot()}
        if attack_name == "fake-reviews":
            report = run_fake_reviews_attack(active_hub)
            return {"reports": [report.model_dump()], "state": active_hub.get_snapshot()}
        if attack_name == "bad-work":
            report = run_bad_work_attack(active_hub, topic_key=topic)
            return {"reports": [report.model_dump()], "state": active_hub.get_snapshot()}
        if attack_name == "all":
            reports = [
                run_impersonation_attack(active_hub).model_dump(),
                run_fake_reviews_attack(active_hub).model_dump(),
                run_bad_work_attack(active_hub, topic_key=topic).model_dump(),
            ]
            return {"reports": reports, "state": active_hub.get_snapshot()}
        raise HTTPException(status_code=404, detail=f"Unknown attack '{attack_name}'.")

    # --- Human controls ---
    @app.post("/api/agents/{agent_id}/pause")
    def pause_agent(agent_id: str, req: OperatorNoteRequest) -> dict[str, Any]:
        try:
            agent = active_hub.pause_agent(agent_id, note=req.note)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"agent": agent.model_dump(), "state": active_hub.get_snapshot()}

    @app.post("/api/agents/{agent_id}/resume")
    def resume_agent(agent_id: str, req: OperatorNoteRequest) -> dict[str, Any]:
        try:
            agent = active_hub.resume_agent(agent_id, note=req.note)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"agent": agent.model_dump(), "state": active_hub.get_snapshot()}

    @app.post("/api/agents/{agent_id}/kill")
    def kill_agent(agent_id: str, req: OperatorNoteRequest) -> dict[str, Any]:
        try:
            agent = active_hub.kill_agent(agent_id, note=req.note)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"agent": agent.model_dump(), "state": active_hub.get_snapshot()}

    @app.post("/api/agents/{agent_id}/clear-quarantine")
    def clear_quarantine(agent_id: str, req: OperatorNoteRequest) -> dict[str, Any]:
        try:
            agent = active_hub.clear_quarantine(agent_id, note=req.note)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"agent": agent.model_dump(), "state": active_hub.get_snapshot()}

    @app.post("/api/system/emergency-stop")
    def emergency_stop(req: EmergencyStopRequest) -> dict[str, Any]:
        enabled = active_hub.set_emergency_stop(req.enabled, note=req.note)
        return {"emergency_stop": enabled, "state": active_hub.get_snapshot()}

    @app.post("/api/system/reset")
    def reset_system() -> dict[str, Any]:
        active_hub.seed_core_network()
        return {"reset": True, "state": active_hub.get_snapshot()}

    @app.get("/api/ledger")
    def get_ledger(limit: int = 150) -> list[dict[str, Any]]:
        return [e.model_dump() for e in active_hub.ledger.recent(limit=min(limit, 500))]

    @app.get("/api/ledger/verify")
    def verify_ledger() -> dict[str, Any]:
        return active_hub.verify_ledger().model_dump()

    @app.websocket("/ws/events")
    async def ws_events(websocket: WebSocket) -> None:
        await ws_hub.connect(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            ws_hub.disconnect(websocket)

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(str(STATIC_DIR / "index.html"))

    return app
