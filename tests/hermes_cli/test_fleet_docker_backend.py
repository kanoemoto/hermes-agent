from __future__ import annotations

import json
import io
import tarfile
from pathlib import Path

import httpx
import pytest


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


def test_read_file_rejects_oversized_archive_header():
    from hermes_cli.fleet.docker_backend import DockerEngineBackend

    backend = DockerEngineBackend(client=httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(
            200, headers={"Content-Length": str(1024 * 1024 + 1)}, content=b"x"
        )), base_url="http://docker",
    ))
    with pytest.raises(ValueError, match="archive exceeds"):
        backend.read_file("hermes", "/opt/data/config.yaml")


def test_read_file_rejects_chunked_archive_over_limit():
    from hermes_cli.fleet.docker_backend import DockerEngineBackend

    class OversizedStream(httpx.SyncByteStream):
        def __iter__(self):
            yield b"x" * (1024 * 1024)
            yield b"x"

    backend = DockerEngineBackend(client=httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, stream=OversizedStream())
        ), base_url="http://docker",
    ))
    with pytest.raises(ValueError, match="archive exceeds"):
        backend.read_file("hermes", "/opt/data/config.yaml")


def test_read_file_rejects_member_over_limit():
    from hermes_cli.fleet.docker_backend import DockerEngineBackend

    payload = io.BytesIO()
    content = b"x" * (256 * 1024 + 1)
    with tarfile.open(fileobj=payload, mode="w") as archive:
        member = tarfile.TarInfo("config.yaml")
        member.size = len(content)
        archive.addfile(member, io.BytesIO(content))
    backend = DockerEngineBackend(client=httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=payload.getvalue())
        ), base_url="http://docker",
    ))
    with pytest.raises(ValueError, match="member exceeds"):
        backend.read_file("hermes", "/opt/data/config.yaml")


def test_read_file_rejects_compressed_tar():
    from hermes_cli.fleet.docker_backend import DockerEngineBackend

    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w:gz") as archive:
        content = b"safe"
        member = tarfile.TarInfo("config.yaml")
        member.size = len(content)
        archive.addfile(member, io.BytesIO(content))
    backend = DockerEngineBackend(client=httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=payload.getvalue())
        ), base_url="http://docker",
    ))
    with pytest.raises(ValueError, match="uncompressed tar"):
        backend.read_file("hermes", "/opt/data/config.yaml")


def test_read_file_rejects_second_member_without_scanning_rest():
    from hermes_cli.fleet.docker_backend import DockerEngineBackend

    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w") as archive:
        for index in range(1000):
            content = b"x"
            member = tarfile.TarInfo(f"file-{index}")
            member.size = 1
            archive.addfile(member, io.BytesIO(content))
    backend = DockerEngineBackend(client=httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=payload.getvalue())
        ), base_url="http://docker",
    ))
    with pytest.raises(ValueError, match="exactly one"):
        backend.read_file("hermes", "/opt/data/config.yaml")


def test_delete_codex_auth_uses_isolated_helper_and_always_removes_it():
    from hermes_cli.fleet.docker_backend import DockerEngineBackend

    requests = []
    def handler(request):
        requests.append(request)
        if request.url.path == "/containers/create":
            return httpx.Response(201, json={"Id": "helper"})
        if request.url.path.endswith("/wait"):
            return httpx.Response(200, json={"StatusCode": 0})
        return httpx.Response(200)
    backend = DockerEngineBackend(client=httpx.Client(
        transport=httpx.MockTransport(handler), base_url="http://docker"
    ))
    backend.delete_codex_auth(
        data_host_path=Path("/home/hermes/external"), agent_id="wiki"
    )
    body = json.loads(requests[0].content)
    assert body["Entrypoint"] == ["/bin/rm"]
    assert body["Cmd"] == ["-f", "--", "/data/.codex/auth.json"]
    assert body["HostConfig"] == {
        "Mounts": [{
            "Type": "bind",
            "Source": "/home/hermes/external",
            "Target": "/data",
            "ReadOnly": False,
        }],
        "NetworkMode": "none",
        "RestartPolicy": {"Name": "no"},
    }
    assert "Env" not in body
    assert "User" not in body
    assert requests[-1].method == "DELETE"
    assert requests[-1].url.params["force"] == "true"


def test_delete_codex_auth_rejects_unsafe_source_without_docker_call():
    from hermes_cli.fleet.docker_backend import DockerEngineBackend

    calls = []
    backend = DockerEngineBackend(client=httpx.Client(
        transport=httpx.MockTransport(
            lambda request: calls.append(request) or httpx.Response(500)
        ), base_url="http://docker",
    ))
    with pytest.raises(ValueError, match="canonical"):
        backend.delete_codex_auth(data_host_path=Path("relative"), agent_id="wiki")
    assert calls == []


def test_delete_codex_auth_preserves_primary_when_cleanup_also_fails():
    from hermes_cli.fleet.docker_backend import DockerEngineBackend

    def handler(request):
        if request.url.path == "/containers/create":
            return httpx.Response(201, json={"Id": "helper"})
        return httpx.Response(500)
    backend = DockerEngineBackend(client=httpx.Client(
        transport=httpx.MockTransport(handler), base_url="http://docker"
    ))
    with pytest.raises(ExceptionGroup) as caught:
        backend.delete_codex_auth(
            data_host_path=Path("/home/hermes/external"), agent_id="wiki"
        )
    assert any(isinstance(error, httpx.HTTPStatusError) for error in caught.value.exceptions)
    assert any(
        isinstance(error, RuntimeError) and str(error) == "Fleet helper cleanup failed"
        for error in caught.value.exceptions
    )


@pytest.mark.parametrize("kind", [tarfile.SYMTYPE, tarfile.DIRTYPE])
def test_read_file_rejects_non_regular_archive_member(kind):
    from hermes_cli.fleet.docker_backend import DockerEngineBackend

    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w") as archive:
        member = tarfile.TarInfo("config.yaml")
        member.type = kind
        member.linkname = "other"
        archive.addfile(member)
    backend = DockerEngineBackend(client=httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=payload.getvalue())
        ), base_url="http://docker",
    ))
    with pytest.raises(ValueError, match="regular file"):
        backend.read_file("hermes", "/opt/data/config.yaml")


def test_write_file_puts_bounded_regular_archive_at_exact_directory():
    from hermes_cli.fleet.docker_backend import DockerEngineBackend

    captured = {}
    def handler(request):
        captured["request"] = request
        return httpx.Response(200)
    backend = DockerEngineBackend(client=httpx.Client(
        transport=httpx.MockTransport(handler), base_url="http://docker"
    ))
    backend.write_file("hermes", "/opt/data/.codex/auth.json", b'{"ok":true}')
    request = captured["request"]
    assert request.method == "PUT"
    assert request.url.params["path"] == "/opt/data/.codex"
    with tarfile.open(fileobj=io.BytesIO(request.content), mode="r:") as archive:
        member = archive.getmembers()[0]
        assert member.name == "auth.json"
        assert member.isfile()
