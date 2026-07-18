from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from .client import SupervisorClient, SupervisorError
from .models import CreateAgentRequest, ImportAgentRequest


router = APIRouter(prefix="/api/fleet", tags=["fleet"])


def get_supervisor_client() -> SupervisorClient:
    return SupervisorClient()


FleetClient = Annotated[SupervisorClient, Depends(get_supervisor_client)]


class CredentialSecretRequest(BaseModel):
    secret: str = Field(min_length=1, max_length=8192, repr=False)


async def _request(
    client: SupervisorClient,
    method: str,
    path: str,
    payload: dict | None = None,
):
    try:
        return await client.request(method, path, json=payload)
    except SupervisorError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/agents")
async def list_agents(client: FleetClient):
    return await _request(client, "GET", "/agents")


@router.post("/agents", status_code=status.HTTP_201_CREATED)
async def create_agent(request: CreateAgentRequest, client: FleetClient):
    result = await _request(client, "POST", "/agents", request.model_dump())
    # The Supervisor contract never echoes credentials. Defensively strip the
    # request-only field if a future implementation accidentally includes it.
    if isinstance(result, dict):
        result.pop("telegram_token", None)
    return result


@router.get("/agents/{agent_id}")
async def get_agent(agent_id: str, client: FleetClient):
    return await _request(client, "GET", f"/agents/{agent_id}")


@router.post("/agents/{agent_id}/adopt")
async def adopt_agent(agent_id: str, client: FleetClient):
    return await _request(client, "POST", f"/agents/{agent_id}/adopt")


@router.post("/agents/{agent_id}/{action}")
async def lifecycle_agent(
    agent_id: str,
    action: Literal["start", "stop", "restart"],
    client: FleetClient,
):
    return await _request(client, "POST", f"/agents/{agent_id}/{action}")


@router.delete("/agents/{agent_id}")
async def delete_agent(agent_id: str, client: FleetClient):
    return await _request(client, "DELETE", f"/agents/{agent_id}")


@router.post("/agents/{agent_id}/restore")
async def restore_agent(agent_id: str, client: FleetClient):
    return await _request(client, "POST", f"/agents/{agent_id}/restore")


@router.get("/agents/{agent_id}/logs")
async def agent_logs(agent_id: str, client: FleetClient, tail: int = 200):
    return await _request(client, "GET", f"/agents/{agent_id}/logs?tail={tail}")


@router.get("/host")
async def host_capacity(client: FleetClient):
    return await _request(client, "GET", "/host")


@router.get("/credentials")
async def list_credentials(client: FleetClient):
    return await _request(client, "GET", "/credentials")


@router.put("/credentials/{provider}")
async def set_credential(
    provider: str,
    request: CredentialSecretRequest,
    client: FleetClient,
):
    result = await _request(
        client,
        "PUT",
        f"/credentials/{provider}",
        {"secret": request.secret},
    )
    if isinstance(result, dict):
        result.pop("secret", None)
    return result


@router.post("/credentials/openai-codex/import")
async def import_codex_auth(client: FleetClient):
    return await _request(client, "POST", "/credentials/openai-codex/import")


@router.get("/health")
async def fleet_health(client: FleetClient):
    return await _request(client, "GET", "/health")


@router.post("/import", status_code=status.HTTP_201_CREATED)
async def import_existing(request: ImportAgentRequest, client: FleetClient):
    return await _request(client, "POST", "/import", request.model_dump())
