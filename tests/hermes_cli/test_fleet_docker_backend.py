from __future__ import annotations

import json
import io
import tarfile
from pathlib import Path

import httpx


def test_create_container_uses_fixed_image_labels_limits_and_allowed_mounts(tmp_path):
    from hermes_cli.fleet.docker_backend import DockerEngineBackend
    from hermes_cli.fleet.models import AgentManifest

    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        if request.method == "POST" and request.url.path == "/containers/create":
            return httpx.Response(201, json={"Id": "abc"})
        return httpx.Response(204)

    env_file = tmp_path / "secrets.env"
    env_file.write_text("TELEGRAM_BOT_TOKEN=123:secret\n")
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    manifest = AgentManifest(
        id="research",
        name="Research",
        template="read-only-researcher",
        container_name="hermes-research",
        credential_policy="shared",
        provider="openai-codex",
        model="gpt-5.4",
        mounts={"/vault": "ro", "/workspace": "none"},
        cpu_limit=1.0,
        memory_mb=1024,
        telegram_bot_id="1",
        telegram_username="research_bot",
    )
    backend = DockerEngineBackend(
        client=httpx.Client(
            transport=httpx.MockTransport(handler),
            base_url="http://docker",
        ),
        image="ai-agents/hermes:fleet-console-v1",
        network="ai-agents_ai-agents-net",
        host_fleet_root=Path("/home/hermes/.hermes-fleet"),
        local_fleet_root=tmp_path,
        shared_mounts={"/vault": Path("/home/hermes/vault")},
    )

    result = backend.create(manifest, data_dir=data_dir, env_file=env_file)

    assert result["name"] == "hermes-research"
    create_request = captured[0]
    body = json.loads(create_request.content)
    assert body["Image"] == "ai-agents/hermes:fleet-console-v1"
    assert body["Cmd"] == ["gateway", "run"]
    assert body["Labels"]["com.openai.hermes.fleet"] == "true"
    assert body["HostConfig"]["Memory"] == 1024 * 1024 * 1024
    assert body["HostConfig"]["NanoCpus"] == 1_000_000_000
    assert "/home/hermes/vault:/vault:ro" in body["HostConfig"]["Binds"]
    assert all("/workspace" not in bind for bind in body["HostConfig"]["Binds"])
    assert all("secret" not in str(request.url) for request in captured)


def test_inspect_normalizes_engine_response():
    from hermes_cli.fleet.docker_backend import DockerEngineBackend

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "Name": "/hermes-wiki",
                "State": {"Status": "running"},
                "Config": {
                    "Labels": {
                        "com.openai.hermes.fleet": "true",
                        "com.openai.hermes.agent-id": "wiki",
                    }
                },
                "Mounts": [
                    {
                        "Type": "bind",
                        "Source": "/home/hermes/.hermes",
                        "Destination": "/opt/data",
                        "Mode": "rw",
                        "RW": True,
                    }
                ],
            },
        )

    backend = DockerEngineBackend(
        client=httpx.Client(
            transport=httpx.MockTransport(handler),
            base_url="http://docker",
        )
    )

    assert backend.inspect("hermes-wiki") == {
        "name": "hermes-wiki",
        "status": "running",
        "labels": {
            "com.openai.hermes.fleet": "true",
            "com.openai.hermes.agent-id": "wiki",
        },
        "mounts": [
            {
                "type": "bind",
                "source": "/home/hermes/.hermes",
                "destination": "/opt/data",
                "mode": "rw",
                "rw": True,
            }
        ],
    }


def test_read_file_uses_docker_archive_without_host_path_access():
    from hermes_cli.fleet.docker_backend import DockerEngineBackend

    archive_bytes = io.BytesIO()
    with tarfile.open(fileobj=archive_bytes, mode="w") as archive:
        content = b"model:\n  provider: openai\n  default: gpt-5\n"
        member = tarfile.TarInfo("config.yaml")
        member.size = len(content)
        archive.addfile(member, io.BytesIO(content))

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/containers/hermes/archive"
        assert request.url.params["path"] == "/opt/data/config.yaml"
        return httpx.Response(200, content=archive_bytes.getvalue())

    backend = DockerEngineBackend(client=httpx.Client(
        transport=httpx.MockTransport(handler), base_url="http://docker"
    ))
    assert backend.read_file("hermes", "/opt/data/config.yaml") == content
