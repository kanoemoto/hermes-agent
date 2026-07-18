from __future__ import annotations

from fastapi.testclient import TestClient
import httpx
import pytest


class FakeManager:
    def __init__(self):
        self.actions: list[tuple[str, str]] = []

    def list_agents(self):
        return []

    def lifecycle(self, agent_id: str, action: str):
        self.actions.append((agent_id, action))
        return {
            "id": agent_id,
            "name": "Wiki",
            "template": "wiki-writer",
            "container_name": "hermes-wiki",
            "status": "running",
            "provider": "openai-codex",
            "model": "gpt-5.4",
            "credential_policy": "shared",
            "telegram": {"username": "wiki_bot", "bot_id": "1"},
            "resources": {},
        }


def test_supervisor_exposes_only_declared_lifecycle_actions():
    from hermes_cli.fleet.supervisor import app, get_manager

    manager = FakeManager()
    app.dependency_overrides[get_manager] = lambda: manager
    try:
        client = TestClient(app)
        assert client.post("/agents/wiki/restart").status_code == 200
        assert client.post("/agents/wiki/exec").status_code == 404
        assert manager.actions == [("wiki", "restart")]
    finally:
        app.dependency_overrides.clear()


def test_supervisor_health_does_not_expose_environment():
    from hermes_cli.fleet.supervisor import app

    body = TestClient(app).get("/health").json()

    assert body == {"ok": True, "service": "hermes-fleet-supervisor"}


@pytest.mark.anyio
@pytest.mark.parametrize(
    "error",
    [
        httpx.ReadTimeout("slow"),
        httpx.WriteError("broken"),
        httpx.RemoteProtocolError("bad protocol"),
    ],
)
async def test_supervisor_client_maps_transport_failures_to_503(monkeypatch, error):
    from hermes_cli.fleet.client import SupervisorClient, SupervisorError

    async def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(httpx.AsyncClient, "request", fail)
    with pytest.raises(SupervisorError) as caught:
        await SupervisorClient().request("GET", "/health")
    assert caught.value.status_code == 503
