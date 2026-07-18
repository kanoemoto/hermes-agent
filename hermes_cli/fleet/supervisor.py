from __future__ import annotations

import os
import shutil
from functools import lru_cache
from pathlib import Path
from typing import Annotated

import httpx
import psutil
from fastapi import Depends, FastAPI, HTTPException, Query, status
from pydantic import BaseModel, Field

from .docker_backend import DockerEngineBackend
from .manager import FleetManager
from .models import CreateAgentRequest, ImportAgentRequest


app = FastAPI(
    title="Hermes Fleet Supervisor",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


def validate_telegram_token(token: str) -> dict:
    try:
        response = httpx.get(
            f"https://api.telegram.org/bot{token}/getMe",
            timeout=10.0,
        )
        body = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        return {"ok": False, "error": f"Telegram validation failed: {type(exc).__name__}"}
    if not response.is_success or not body.get("ok"):
        return {"ok": False, "error": "Telegram rejected the bot token"}
    result = body.get("result") or {}
    return {
        "ok": True,
        "bot_id": str(result.get("id", "")),
        "username": str(result.get("username", "")),
    }


@lru_cache(maxsize=1)
def get_manager() -> FleetManager:
    root = Path(os.environ.get("HERMES_FLEET_ROOT", "/fleet"))
    return FleetManager(
        root=root,
        docker=DockerEngineBackend(local_fleet_root=root),
        telegram_validator=validate_telegram_token,
    )


Manager = Annotated[FleetManager, Depends(get_manager)]


class CredentialSecretRequest(BaseModel):
    secret: str = Field(min_length=1, max_length=8192, repr=False)


def _call(callback):
    try:
        return callback()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/health")
def health():
    return {"ok": True, "service": "hermes-fleet-supervisor"}


@app.get("/host")
def host_capacity():
    memory = psutil.virtual_memory()
    disk = shutil.disk_usage(
        Path(os.environ.get("HERMES_FLEET_HOST_USAGE_PATH", "/fleet"))
    )
    return {
        "cpu_count": psutil.cpu_count() or 1,
        "memory_total": memory.total,
        "memory_available": memory.available,
        "disk_total": disk.total,
        "disk_available": disk.free,
    }


@app.get("/agents")
def list_agents(manager: Manager):
    return {"agents": manager.list_agents()}


@app.get("/credentials")
def list_credentials(manager: Manager):
    return {"providers": manager.list_shared_credentials()}


@app.put("/credentials/{provider}")
def set_credential(
    provider: str,
    request: CredentialSecretRequest,
    manager: Manager,
):
    return _call(lambda: manager.set_shared_credential(provider, request.secret))


@app.post("/credentials/openai-codex/import")
def import_codex_auth(manager: Manager):
    source = Path(
        os.environ.get(
            "HERMES_FLEET_CODEX_SOURCE",
            "/shared-codex/auth.json",
        )
    )
    return _call(lambda: manager.import_codex_auth(source))


@app.post("/agents", status_code=status.HTTP_201_CREATED)
def create_agent(request: CreateAgentRequest, manager: Manager):
    return _call(lambda: manager.create_agent(request))


@app.post("/import", status_code=status.HTTP_201_CREATED)
def import_existing(request: ImportAgentRequest, manager: Manager):
    return _call(lambda: manager.import_existing(request))


@app.get("/agents/{agent_id}")
def get_agent(agent_id: str, manager: Manager):
    return _call(lambda: manager.get_agent(agent_id))


@app.post("/agents/{agent_id}/start")
def start_agent(agent_id: str, manager: Manager):
    return _call(lambda: manager.lifecycle(agent_id, "start"))


@app.post("/agents/{agent_id}/stop")
def stop_agent(agent_id: str, manager: Manager):
    return _call(lambda: manager.lifecycle(agent_id, "stop"))


@app.post("/agents/{agent_id}/restart")
def restart_agent(agent_id: str, manager: Manager):
    return _call(lambda: manager.lifecycle(agent_id, "restart"))


@app.post("/agents/{agent_id}/adopt")
def adopt_agent(agent_id: str, manager: Manager):
    return _call(lambda: manager.adopt_existing(agent_id))


@app.delete("/agents/{agent_id}")
def delete_agent(agent_id: str, manager: Manager):
    return _call(lambda: manager.delete_agent(agent_id))


@app.post("/agents/{agent_id}/restore")
def restore_agent(agent_id: str, manager: Manager):
    return _call(lambda: manager.restore_agent(agent_id))


@app.get("/agents/{agent_id}/logs")
def agent_logs(
    agent_id: str,
    manager: Manager,
    tail: int = Query(default=200, ge=1, le=2000),
):
    return _call(lambda: {"lines": manager.logs(agent_id, tail)})


def main() -> None:
    import uvicorn

    socket_path = Path(
        os.environ.get(
            "HERMES_FLEET_SOCKET",
            "/run/hermes-fleet/supervisor.sock",
        )
    )
    socket_path.parent.mkdir(parents=True, exist_ok=True, mode=0o770)
    if socket_path.exists():
        socket_path.unlink()
    uvicorn.run(app, uds=str(socket_path), log_level="info")


if __name__ == "__main__":
    main()
