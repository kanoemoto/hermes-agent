from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient


class FakeSupervisorClient:
    def __init__(self):
        self.calls: list[tuple[str, str, dict | None]] = []

    async def request(self, method: str, path: str, json: dict | None = None):
        self.calls.append((method, path, json))
        if method == "GET" and path == "/agents":
            return {
                "agents": [
                    {
                        "id": "wiki",
                        "name": "Wiki Writer",
                        "template": "wiki-writer",
                        "container_name": "hermes",
                        "status": "running",
                        "provider": "openai-codex",
                        "model": "gpt-5.4",
                        "credential_policy": "shared",
                        "telegram": {
                            "username": "wiki_bot",
                            "bot_id": "1",
                            "status": "healthy",
                        },
                        "resources": {
                            "cpu_percent": 0.5,
                            "memory_bytes": 1234,
                        },
                    }
                ]
            }
        if path == "/host":
            return {
                "cpu_count": 4,
                "memory_total": 8_000,
                "memory_available": 6_000,
                "disk_total": 75_000,
                "disk_available": 42_000,
            }
        return {"ok": True}


def _client():
    from hermes_cli.fleet.router import get_supervisor_client, router

    fake = FakeSupervisorClient()
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_supervisor_client] = lambda: fake
    return TestClient(app), fake


def test_list_agents_returns_fleet_summary():
    client, fake = _client()

    response = client.get("/api/fleet/agents")

    assert response.status_code == 200
    assert response.json()["agents"][0]["id"] == "wiki"
    assert fake.calls == [("GET", "/agents", None)]


def test_create_agent_forwards_secret_once_without_echoing_it():
    client, fake = _client()
    payload = {
        "id": "research",
        "name": "Research",
        "template": "read-only-researcher",
        "telegram_token": "123456:super-secret",
        "credential_policy": "shared",
        "provider": "openai-codex",
        "model": "gpt-5.4",
        "mounts": {"/vault": "ro"},
        "cpu_limit": 1.0,
        "memory_mb": 1024,
    }

    response = client.post("/api/fleet/agents", json=payload)

    assert response.status_code == 201
    assert "super-secret" not in response.text
    assert fake.calls[0][2]["telegram_token"] == "123456:super-secret"


def test_lifecycle_route_rejects_unknown_action_without_contacting_supervisor():
    client, fake = _client()

    response = client.post("/api/fleet/agents/wiki/exec")

    assert response.status_code == 422
    assert fake.calls == []


def test_host_capacity_is_proxied():
    client, fake = _client()

    response = client.get("/api/fleet/host")

    assert response.status_code == 200
    assert response.json()["cpu_count"] == 4
    assert fake.calls == [("GET", "/host", None)]


def test_shared_credential_secret_is_not_echoed():
    client, fake = _client()

    response = client.put(
        "/api/fleet/credentials/openrouter",
        json={"secret": "sk-or-secret"},
    )

    assert response.status_code == 200
    assert "sk-or-secret" not in response.text
    assert fake.calls == [
        (
            "PUT",
            "/credentials/openrouter",
            {"secret": "sk-or-secret"},
        )
    ]


def test_import_current_codex_auth_uses_supervisor_source():
    client, fake = _client()

    response = client.post("/api/fleet/credentials/openai-codex/import")

    assert response.status_code == 200
    assert fake.calls == [
        ("POST", "/credentials/openai-codex/import", None)
    ]


def test_existing_agent_import_and_adopt_are_explicit_operations():
    client, fake = _client()
    payload = {
        "id": "wiki",
        "name": "Wiki Writer",
        "template": "wiki-writer",
        "container_name": "hermes",
        "data_host_path": "/home/hermes/.hermes",
        "credential_policy": "shared",
        "provider": "openai-codex",
        "model": "gpt-5.4",
        "mounts": {"/vault": "rw"},
        "cpu_limit": 1.0,
        "memory_mb": 1536,
    }

    assert client.post("/api/fleet/import", json=payload).status_code == 201
    assert client.post("/api/fleet/agents/wiki/adopt").status_code == 200
    assert fake.calls == [
        ("POST", "/import", payload),
        ("POST", "/agents/wiki/adopt", None),
    ]
