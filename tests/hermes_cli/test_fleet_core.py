from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml


class FakeDocker:
    def __init__(self):
        self.containers: dict[str, dict] = {}
        self.actions: list[tuple[str, str]] = []

    def inspect(self, name: str) -> dict | None:
        return self.containers.get(name)

    def create(self, manifest, *, data_dir: Path, env_file: Path) -> dict:
        name = manifest.container_name
        info = {
            "name": name,
            "status": "created",
            "labels": {
                "com.openai.hermes.fleet": "true",
                "com.openai.hermes.agent-id": manifest.id,
            },
        }
        self.containers[name] = info
        self.actions.append(("create", name))
        return info

    def action(self, name: str, action: str) -> dict:
        self.actions.append((action, name))
        info = self.containers[name]
        info["status"] = {
            "start": "running",
            "stop": "exited",
            "restart": "running",
            "remove": "removed",
        }[action]
        if action == "remove":
            self.containers.pop(name)
        return info

    def rename(self, name: str, new_name: str) -> dict:
        self.actions.append(("rename", f"{name}->{new_name}"))
        info = self.containers.pop(name)
        info["name"] = new_name
        self.containers[new_name] = info
        return info

    def stats(self, name: str) -> dict:
        return {"cpu_percent": 1.5, "memory_bytes": 64 * 1024 * 1024}

    def logs(self, name: str, tail: int = 200) -> list[str]:
        return ["gateway ready"]

    def environment(self, name: str) -> dict[str, str]:
        return {
            "TELEGRAM_BOT_TOKEN": "987654:existing-secret",
            "OPENROUTER_API_KEY": "shared-key",
        }

    def read_file(self, name: str, path: str) -> bytes | None:
        if path == "/opt/data/config.yaml":
            return b"model:\n  provider: openai-codex\n  default: gpt-5.4\n"
        if path == "/opt/data/.codex/auth.json":
            return json.dumps({"tokens": {"access_token": "imported-codex-sentinel", "refresh_token": "refresh"}}).encode()
        return None

    def write_file(self, name: str, path: str, content: bytes) -> None:
        self.actions.append(("write_file", f"{name}:{path}:{content.decode()}"))

    def delete_codex_auth(self, *, data_host_path: Path, agent_id: str) -> None:
        self.actions.append(("delete_codex_auth", f"{agent_id}:{data_host_path}"))


@pytest.fixture
def manager(tmp_path):
    from hermes_cli.fleet.manager import FleetManager

    docker = FakeDocker()
    return FleetManager(
        root=tmp_path / "fleet",
        docker=docker,
        telegram_validator=lambda token: {
            "ok": True,
            "bot_id": "42",
            "username": "fleet_test_bot",
        },
    ), docker


def _request(**overrides):
    from hermes_cli.fleet.models import CreateAgentRequest

    values = {
        "id": "research",
        "name": "Research Agent",
        "template": "read-only-researcher",
        "telegram_token": "123456:secret-token",
        "credential_policy": "shared",
        "provider": "openai-codex",
        "model": "gpt-5.4",
        "mounts": {"/vault": "ro", "/workspace": "ro"},
        "cpu_limit": 1.0,
        "memory_mb": 1024,
    }
    values.update(overrides)
    return CreateAgentRequest(**values)


def test_create_agent_writes_private_state_without_returning_token(manager):
    fleet, docker = manager

    summary = fleet.create_agent(_request())

    assert summary.id == "research"
    assert summary.telegram.username == "fleet_test_bot"
    assert "secret-token" not in summary.model_dump_json()
    agent_dir = fleet.root / "agents" / "research"
    assert (agent_dir / "manifest.yaml").exists()
    assert (agent_dir / "secrets.env").stat().st_mode & 0o777 == 0o600
    assert (agent_dir / "data").stat().st_mode & 0o777 == 0o700
    assert docker.actions == [("create", "hermes-research")]
    config = yaml.safe_load((agent_dir / "data" / "config.yaml").read_text())
    assert config["model"] == {
        "provider": "openai-codex",
        "default": "gpt-5.4",
    }


def test_create_seeds_all_existing_shared_credentials_before_docker(manager):
    fleet, docker = manager
    fleet.set_shared_credential("openrouter", "or-sentinel")
    fleet.set_shared_credential("anthropic", "anthropic-sentinel")
    source = fleet.root / "codex.json"
    source.write_text(json.dumps({"access_token": "codex-sentinel", "refresh_token": "refresh"}))
    fleet.import_codex_auth(source)

    fleet.create_agent(_request())

    secrets = (fleet.agents_dir / "research" / "secrets.env").read_text()
    assert "OPENROUTER_API_KEY=or-sentinel" in secrets
    assert "ANTHROPIC_API_KEY=anthropic-sentinel" in secrets
    assert (fleet.agents_dir / "research" / "data" / ".codex" / "auth.json").exists()


def test_create_request_rejects_search_only_or_unknown_model_provider():
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="provider"):
        _request(provider="exa")
    with pytest.raises(ValidationError, match="provider"):
        _request(provider="unknown")


def test_duplicate_telegram_token_is_rejected(manager):
    fleet, _ = manager
    fleet.create_agent(_request())

    with pytest.raises(ValueError, match="already registered"):
        fleet.create_agent(_request(id="second", name="Second"))


def test_lifecycle_rejects_container_without_matching_fleet_labels(manager):
    fleet, docker = manager
    fleet.create_agent(_request())
    docker.containers["hermes-research"]["labels"]["com.openai.hermes.agent-id"] = "other"

    with pytest.raises(PermissionError, match="labels"):
        fleet.lifecycle("research", "restart")


def test_delete_quarantines_and_restore_recovers_agent(manager):
    fleet, docker = manager
    fleet.create_agent(_request())

    deleted = fleet.delete_agent("research")

    assert deleted.status == "quarantined"
    assert not (fleet.root / "agents" / "research").exists()
    restored = fleet.restore_agent("research")
    assert restored.id == "research"
    assert (fleet.root / "agents" / "research" / "manifest.yaml").exists()
    assert ("remove", "hermes-research") in docker.actions


def test_restore_failure_keeps_quarantine_retryable(manager, monkeypatch):
    fleet, docker = manager
    fleet.create_agent(_request())
    fleet.delete_agent("research")
    real_create = docker.create

    def partial_create(*args, **kwargs):
        real_create(*args, **kwargs)
        raise RuntimeError("create failed")

    docker.create = partial_create

    with pytest.raises(RuntimeError, match="create failed"):
        fleet.restore_agent("research")

    assert not (fleet.agents_dir / "research").exists()
    assert list(fleet.quarantine_dir.glob("*-research"))
    assert "hermes-research" not in docker.containers


def test_restore_failure_does_not_remove_same_name_unmanaged_container(manager):
    fleet, docker = manager
    fleet.create_agent(_request())
    fleet.delete_agent("research")
    docker.actions.clear()
    unmanaged = {
        "name": "hermes-research",
        "status": "running",
        "labels": {"com.docker.compose.project": "someone-else"},
    }
    docker.containers["hermes-research"] = unmanaged
    docker.create = lambda *args, **kwargs: (_ for _ in ()).throw(
        ValueError("container already exists")
    )

    with pytest.raises(ValueError, match="already exists"):
        fleet.restore_agent("research")

    assert docker.containers["hermes-research"] is unmanaged
    assert ("remove", "hermes-research") not in docker.actions
    assert not (fleet.agents_dir / "research").exists()
    assert list(fleet.quarantine_dir.glob("*-research"))


def test_audit_log_redacts_secrets(manager):
    fleet, _ = manager
    fleet.create_agent(_request())

    lines = (fleet.root / "audit.jsonl").read_text().splitlines()
    event = json.loads(lines[-1])

    assert event["action"] == "agent.create"
    assert event["agent_id"] == "research"
    assert "secret-token" not in lines[-1]


def test_shared_credential_fans_out_without_being_returned(manager):
    fleet, _ = manager
    fleet.create_agent(_request())

    status = fleet.set_shared_credential("openrouter", "sk-or-secret")

    assert status == {"provider": "openrouter", "configured": True}
    assert fleet.list_shared_credentials() == [
        {"provider": "openrouter", "configured": True}
    ]
    secrets = (fleet.root / "agents" / "research" / "secrets.env").read_text()
    assert "OPENROUTER_API_KEY=sk-or-secret" in secrets
    assert "sk-or-secret" not in json.dumps(status)


def test_shared_credential_rejects_unknown_provider(manager):
    fleet, _ = manager

    with pytest.raises(ValueError, match="unsupported credential provider"):
        fleet.set_shared_credential("arbitrary-env", "secret")


def test_import_codex_auth_validates_and_distributes_private_copy(manager, tmp_path):
    fleet, _ = manager
    fleet.create_agent(_request())
    source = tmp_path / "auth.json"
    source.write_text(
        json.dumps(
            {
                "tokens": {
                    "access_token": "access-secret",
                    "refresh_token": "refresh-secret",
                }
            }
        )
    )

    status = fleet.import_codex_auth(source)

    assert status == {"provider": "openai-codex", "configured": True}
    copied = fleet.root / "agents" / "research" / "data" / ".codex" / "auth.json"
    assert copied.stat().st_mode & 0o777 == 0o600
    assert json.loads(copied.read_text())["tokens"]["refresh_token"] == "refresh-secret"
    assert "refresh-secret" not in json.dumps(status)


def test_codex_rotation_updates_managed_imported_external_runtime(manager, tmp_path):
    fleet, docker = manager
    fleet.create_agent(_request())
    manifest = fleet._load_manifest(fleet.agents_dir / "research")
    manifest.data_host_path = "/home/hermes/external"
    fleet._write_manifest(fleet.agents_dir / "research", manifest)
    docker.containers["hermes-research"]["mounts"] = [
        {"type": "bind", "source": "/home/hermes/external", "destination": "/opt/data"}
    ]
    source = tmp_path / "auth.json"
    source.write_text(json.dumps({
        "tokens": {"access_token": "rotated-secret", "refresh_token": "refresh"}
    }))

    fleet.import_codex_auth(source)

    assert any(
        action == "write_file"
        and target.startswith("hermes-research:/opt/data/.codex/auth.json:")
        and "rotated-secret" in target
        for action, target in docker.actions
    )


def test_codex_rotation_global_failure_deletes_new_external_auth(
    manager, tmp_path, monkeypatch
):
    fleet, docker = manager
    fleet.create_agent(_request())
    manifest = fleet._load_manifest(fleet.agents_dir / "research")
    manifest.data_host_path = "/home/hermes/external"
    fleet._write_manifest(fleet.agents_dir / "research", manifest)
    docker.containers["hermes-research"]["mounts"] = [
        {"type": "bind", "source": "/home/hermes/external", "destination": "/opt/data"}
    ]
    real_read = docker.read_file
    docker.read_file = lambda name, path: (
        None if path.endswith("auth.json") else real_read(name, path)
    )
    source = tmp_path / "auth.json"
    source.write_text(json.dumps({
        "tokens": {"access_token": "new-secret", "refresh_token": "refresh"}
    }))
    real_atomic = fleet._atomic_write
    monkeypatch.setattr(
        fleet,
        "_atomic_write",
        lambda path, content, mode: (
            (_ for _ in ()).throw(OSError("global write failed"))
            if path == fleet.credentials_dir / "openai-codex.json"
            else real_atomic(path, content, mode=mode)
        ),
    )

    with pytest.raises(OSError, match="global write failed"):
        fleet.import_codex_auth(source)

    assert ("delete_codex_auth", "research:/home/hermes/external") in docker.actions
    assert not (fleet.credentials_dir / "openai-codex.json").exists()


def test_import_codex_auth_rejects_missing_refresh_token(manager, tmp_path):
    fleet, _ = manager
    source = tmp_path / "auth.json"
    source.write_text(json.dumps({"tokens": {"access_token": "only-access"}}))

    with pytest.raises(ValueError, match="missing tokens"):
        fleet.import_codex_auth(source)


def test_discover_existing_agent_keeps_external_data_path_and_requires_adoption(
    manager,
):
    from hermes_cli.fleet.models import ImportAgentRequest

    fleet, docker = manager
    docker.containers["hermes"] = {
        "name": "hermes",
        "status": "running",
        "labels": {
            "com.docker.compose.project": "ai-agents",
            "com.docker.compose.service": "hermes",
        },
        "mounts": [
            {
                "type": "bind",
                "source": "/home/hermes/.hermes",
                "destination": "/opt/data",
            }
        ],
    }

    summary = fleet.import_existing(
        ImportAgentRequest(
            id="wiki",
            name="Wiki Writer",
            template="wiki-writer",
            container_name="hermes",
            mounts={"/vault": "rw", "/brain-agent": "rw"},
            cpu_limit=1.0,
            memory_mb=1536,
        )
    )

    assert summary.status == "discovered"
    manifest = fleet._load_manifest(fleet.root / "agents" / "wiki")
    assert manifest.data_host_path == "/home/hermes/.hermes"
    assert (fleet.agents_dir / "wiki" / "data" / ".codex" / "auth.json").exists()
    assert "existing-secret" not in summary.model_dump_json()
    with pytest.raises(PermissionError):
        fleet.lifecycle("wiki", "restart")


def test_adopt_existing_recreates_container_with_fleet_labels(manager):
    from hermes_cli.fleet.models import ImportAgentRequest

    fleet, docker = manager
    docker.containers["hermes"] = {
        "name": "hermes",
        "status": "exited",
        "labels": {"com.docker.compose.project": "ai-agents"},
        "mounts": [{"type": "bind", "source": "/home/hermes/.hermes", "destination": "/opt/data"}],
    }
    fleet.import_existing(
        ImportAgentRequest(
            id="wiki",
            name="Wiki Writer",
            template="wiki-writer",
            container_name="hermes",
            mounts={},
            cpu_limit=1.0,
            memory_mb=1536,
        )
    )

    adopted = fleet.adopt_existing("wiki")

    assert adopted.status == "created"
    assert ("rename", "hermes->hermes.fleet-adopt-wiki") in docker.actions
    assert ("remove", "hermes.fleet-adopt-wiki") in docker.actions
    assert ("create", "hermes-wiki") not in docker.actions
    assert ("create", "hermes") in docker.actions
    assert any(
        action == "write_file"
        and target.startswith("hermes.fleet-adopt-wiki:/opt/data/.codex/auth.json:")
        for action, target in docker.actions
    )
    docker.logs = lambda *args, **kwargs: ["token=imported-codex-sentinel"]
    assert fleet.logs("wiki") == ["token=[REDACTED]"]


def test_adopt_rejects_changed_data_bind_before_rename(manager):
    from hermes_cli.fleet.models import ImportAgentRequest

    fleet, docker = manager
    docker.containers["hermes"] = {
        "name": "hermes", "status": "exited",
        "labels": {"com.docker.compose.project": "ai-agents"},
        "mounts": [{"type": "bind", "source": "/home/hermes/.hermes", "destination": "/opt/data"}],
    }
    fleet.import_existing(ImportAgentRequest(
        id="wiki", name="Wiki", template="wiki-writer", container_name="hermes",
        mounts={}, cpu_limit=1, memory_mb=1024,
    ))
    docker.containers["hermes"]["mounts"][0]["source"] = "/home/hermes/changed"

    with pytest.raises(PermissionError, match="changed"):
        fleet.adopt_existing("wiki")
    assert not any(action[0] == "rename" for action in docker.actions)


def test_adopt_failure_restores_original_container_and_discovered_manifest(manager):
    from hermes_cli.fleet.models import ImportAgentRequest

    fleet, docker = manager
    original = {
        "name": "hermes",
        "status": "exited",
        "labels": {"com.docker.compose.project": "ai-agents"},
        "mounts": [{"type": "bind", "source": "/home/hermes/.hermes", "destination": "/opt/data"}],
    }
    docker.containers["hermes"] = original.copy()
    fleet.import_existing(
        ImportAgentRequest(
            id="wiki",
            name="Wiki Writer",
            template="wiki-writer",
            container_name="hermes",
            mounts={},
            cpu_limit=1.0,
            memory_mb=1536,
        )
    )
    real_read = docker.read_file
    docker.read_file = lambda name, path: (
        None if path.endswith("auth.json") else real_read(name, path)
    )
    real_create = docker.create

    def partial_create(*args, **kwargs):
        real_create(*args, **kwargs)
        raise RuntimeError("start failed")

    docker.create = partial_create

    with pytest.raises(RuntimeError, match="start failed"):
        fleet.adopt_existing("wiki")

    assert docker.containers["hermes"]["labels"] == original["labels"]
    assert fleet._load_manifest(fleet.agents_dir / "wiki").status == "discovered"
    assert not any(name.startswith("hermes.fleet-adopt-") for name in docker.containers)
    assert ("delete_codex_auth", "wiki:/home/hermes/.hermes") in docker.actions


def test_create_removes_container_when_final_manifest_write_fails(manager, monkeypatch):
    fleet, docker = manager
    real_write = fleet._write_manifest
    calls = 0

    def fail_second_write(agent_dir, manifest):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("disk full")
        real_write(agent_dir, manifest)

    monkeypatch.setattr(fleet, "_write_manifest", fail_second_write)

    with pytest.raises(OSError, match="disk full"):
        fleet.create_agent(_request())

    assert "hermes-research" not in docker.containers


def test_import_derives_data_path_and_rejects_unsafe_or_ambiguous_mount(manager):
    from hermes_cli.fleet.models import ImportAgentRequest

    fleet, docker = manager
    base = {
        "name": "hermes",
        "status": "exited",
        "labels": {"com.docker.compose.project": "ai-agents"},
    }
    request = ImportAgentRequest(
        id="wiki", name="Wiki", template="wiki-writer", container_name="hermes",
    )
    for mounts in (
        [],
        [{"type": "volume", "source": "data", "destination": "/opt/data"}],
        [
            {"type": "bind", "source": "/safe/a", "destination": "/opt/data"},
            {"type": "bind", "source": "/safe/b", "destination": "/opt/data"},
        ],
        [{"type": "bind", "source": "/", "destination": "/opt/data"}],
        [{"type": "bind", "source": "/etc", "destination": "/opt/data"}],
    ):
        docker.containers["hermes"] = {**base, "mounts": mounts}
        with pytest.raises(ValueError, match="/opt/data"):
            fleet.import_existing(request)


def test_logs_redact_all_stored_credentials_and_substrings(manager):
    fleet, docker = manager
    fleet.create_agent(_request())
    fleet.set_shared_credential("openrouter", "provider-secret-sentinel")
    docker.logs = lambda *args, **kwargs: [
        "token=123456:secret-token",
        "prefix-provider-secret-sentinel-suffix",
    ]

    assert fleet.logs("research") == [
        "token=[REDACTED]",
        "prefix-[REDACTED]-suffix",
    ]


def test_create_removes_container_when_docker_create_partially_fails(manager):
    fleet, docker = manager
    real_create = docker.create

    def partial_create(*args, **kwargs):
        real_create(*args, **kwargs)
        raise RuntimeError("start failed")

    docker.create = partial_create

    with pytest.raises(RuntimeError, match="start failed"):
        fleet.create_agent(_request())

    assert "hermes-research" not in docker.containers


def test_adopt_manifest_write_failure_restores_original_container(
    manager, monkeypatch
):
    from hermes_cli.fleet.models import ImportAgentRequest

    fleet, docker = manager
    original = {
        "name": "hermes",
        "status": "exited",
        "labels": {"com.docker.compose.project": "ai-agents"},
        "mounts": [{"type": "bind", "source": "/home/hermes/.hermes", "destination": "/opt/data"}],
    }
    docker.containers["hermes"] = original.copy()
    fleet.import_existing(
        ImportAgentRequest(
            id="wiki",
            name="Wiki Writer",
            template="wiki-writer",
            container_name="hermes",
            mounts={},
            cpu_limit=1.0,
            memory_mb=1536,
        )
    )
    monkeypatch.setattr(
        fleet,
        "_write_manifest",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("disk full")),
    )

    with pytest.raises(OSError, match="disk full"):
        fleet.adopt_existing("wiki")

    assert docker.containers["hermes"]["labels"] == original["labels"]
    assert fleet._load_manifest(fleet.agents_dir / "wiki").status == "discovered"
    assert not any(name.startswith("hermes.fleet-adopt-") for name in docker.containers)


def test_adopt_backup_removal_failure_restores_original_container(manager):
    from hermes_cli.fleet.models import ImportAgentRequest

    fleet, docker = manager
    original = {
        "name": "hermes",
        "status": "exited",
        "labels": {"com.docker.compose.project": "ai-agents"},
        "mounts": [{"type": "bind", "source": "/home/hermes/.hermes", "destination": "/opt/data"}],
    }
    docker.containers["hermes"] = original.copy()
    fleet.import_existing(
        ImportAgentRequest(
            id="wiki",
            name="Wiki Writer",
            template="wiki-writer",
            container_name="hermes",
            mounts={},
            cpu_limit=1.0,
            memory_mb=1536,
        )
    )
    real_action = docker.action

    def fail_backup_remove(name, action):
        if name == "hermes.fleet-adopt-wiki" and action == "remove":
            raise RuntimeError("remove failed")
        return real_action(name, action)

    docker.action = fail_backup_remove

    with pytest.raises(RuntimeError, match="remove failed"):
        fleet.adopt_existing("wiki")

    assert docker.containers["hermes"]["labels"] == original["labels"]
    assert fleet._load_manifest(fleet.agents_dir / "wiki").status == "discovered"
    assert not any(name.startswith("hermes.fleet-adopt-") for name in docker.containers)
