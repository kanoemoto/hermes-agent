from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Protocol

import yaml

from .models import (
    AgentManifest,
    AgentSummary,
    CreateAgentRequest,
    ImportAgentRequest,
    QuarantinedAgent,
    ResourceSummary,
    TelegramSummary,
)


FLEET_LABEL = "com.openai.hermes.fleet"
AGENT_ID_LABEL = "com.openai.hermes.agent-id"
SHARED_CREDENTIAL_ENV = {
    "openrouter": "OPENROUTER_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "exa": "EXA_API_KEY",
}


class DockerBackend(Protocol):
    def inspect(self, name: str) -> dict[str, Any] | None: ...
    def create(
        self, manifest: AgentManifest, *, data_dir: Path, env_file: Path
    ) -> dict[str, Any]: ...
    def action(self, name: str, action: str) -> dict[str, Any]: ...
    def rename(self, name: str, new_name: str) -> dict[str, Any]: ...
    def stats(self, name: str) -> dict[str, Any]: ...
    def logs(self, name: str, tail: int = 200) -> list[str]: ...
    def environment(self, name: str) -> dict[str, str]: ...
    def read_file(self, name: str, path: str) -> bytes | None: ...
    def write_file(self, name: str, path: str, content: bytes) -> None: ...
    def delete_codex_auth(
        self, *, data_host_path: Path, agent_id: str
    ) -> None: ...


class FleetManager:
    def __init__(
        self,
        *,
        root: Path,
        docker: DockerBackend,
        telegram_validator: Callable[[str], dict[str, Any]],
    ):
        self.root = Path(root)
        self.docker = docker
        self.telegram_validator = telegram_validator
        self.agents_dir = self.root / "agents"
        self.quarantine_dir = self.root / "quarantine"
        self.credentials_dir = self.root / "credentials" / "shared"
        for directory in (
            self.root,
            self.agents_dir,
            self.quarantine_dir,
            self.credentials_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            directory.chmod(0o700)

    def create_agent(self, request: CreateAgentRequest) -> AgentSummary:
        agent_dir = self.agents_dir / request.id
        if agent_dir.exists():
            raise ValueError(f"agent {request.id!r} already exists")
        self._reject_duplicate_token(request.telegram_token)
        telegram = self.telegram_validator(request.telegram_token)
        if not telegram.get("ok"):
            raise ValueError(telegram.get("error") or "Telegram token validation failed")

        data_dir = agent_dir / "data"
        container_name = f"hermes-{request.id}"
        agent_dir.mkdir(mode=0o700)
        data_dir.mkdir(mode=0o700)
        secrets_file = agent_dir / "secrets.env"
        container_created = False
        try:
            self._atomic_write(
                secrets_file,
                f"TELEGRAM_BOT_TOKEN={request.telegram_token}\n",
                mode=0o600,
            )
            if request.credential_policy == "shared":
                self._seed_shared_credentials(secrets_file)
            self._write_runtime_config(data_dir, request.provider, request.model)
            manifest = AgentManifest(
                **request.model_dump(exclude={"telegram_token"}),
                container_name=container_name,
                telegram_bot_id=str(telegram["bot_id"]),
                telegram_username=str(telegram["username"]),
            )
            self._write_manifest(agent_dir, manifest)
            self._copy_shared_codex_auth(agent_dir)
            info = self.docker.create(
                manifest,
                data_dir=data_dir,
                env_file=secrets_file,
            )
            container_created = True
            manifest.status = str(info.get("status") or "created")
            self._write_manifest(agent_dir, manifest)
        except Exception:
            info = self.docker.inspect(container_name)
            if container_created or self._is_owned_container(info, request.id):
                try:
                    self.docker.action(container_name, "remove")
                except Exception:
                    pass
            shutil.rmtree(agent_dir, ignore_errors=True)
            raise
        self._audit("agent.create", request.id)
        return self._summary(manifest)

    def import_existing(self, request: ImportAgentRequest) -> AgentSummary:
        agent_dir = self.agents_dir / request.id
        if agent_dir.exists():
            raise ValueError(f"agent {request.id!r} already exists")
        info = self.docker.inspect(request.container_name)
        labels = (info or {}).get("labels") or {}
        if labels.get("com.docker.compose.project") != "ai-agents":
            raise PermissionError("existing container is not in ai-agents project")
        data_host_path = self._data_bind_source(info)
        provider, model = self._runtime_model(request.container_name)
        environment = self.docker.environment(request.container_name)
        token = environment.get("TELEGRAM_BOT_TOKEN", "")
        telegram = self.telegram_validator(token)
        if not token or not telegram.get("ok"):
            raise ValueError("existing container has no valid Telegram token")
        self._reject_duplicate_token(token)
        agent_dir.mkdir(mode=0o700)
        (agent_dir / "data").mkdir(mode=0o700)
        allowed_env = {
            key: value
            for key, value in environment.items()
            if key == "TELEGRAM_BOT_TOKEN"
            or key in SHARED_CREDENTIAL_ENV.values()
        }
        self._atomic_write(
            agent_dir / "secrets.env",
            "".join(f"{key}={value}\n" for key, value in allowed_env.items()),
            mode=0o600,
        )
        imported_codex = self.docker.read_file(
            request.container_name, "/opt/data/.codex/auth.json"
        )
        if imported_codex:
            try:
                payload = json.loads(imported_codex)
                tokens = payload.get("tokens") or payload
                if tokens.get("access_token") and tokens.get("refresh_token"):
                    destination = agent_dir / "data" / ".codex"
                    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
                    self._atomic_write(
                        destination / "auth.json",
                        json.dumps(payload, separators=(",", ":")),
                        mode=0o600,
                    )
            except (UnicodeDecodeError, json.JSONDecodeError):
                pass
        manifest = AgentManifest(
            **request.model_dump(),
            credential_policy="shared",
            provider=provider,
            model=model,
            data_host_path=str(data_host_path),
            telegram_bot_id=str(telegram["bot_id"]),
            telegram_username=str(telegram["username"]),
            status="discovered",
        )
        self._write_manifest(agent_dir, manifest)
        self._audit("agent.discover", request.id)
        return self._summary(manifest)

    def adopt_existing(self, agent_id: str) -> AgentSummary:
        agent_dir = self.agents_dir / agent_id
        manifest = self._load_manifest(agent_dir)
        if manifest.status != "discovered":
            raise ValueError("agent is not awaiting adoption")
        info = self.docker.inspect(manifest.container_name)
        labels = (info or {}).get("labels") or {}
        if labels.get("com.docker.compose.project") != "ai-agents":
            raise PermissionError("existing container is not in ai-agents project")
        if (info or {}).get("status") == "running":
            raise ValueError("stop the existing agent before adoption")
        current_data_path = self._data_bind_source(info)
        if current_data_path != Path(manifest.data_host_path or ""):
            raise PermissionError("existing container /opt/data bind changed after import")
        original_name = manifest.container_name
        backup_name = f"{original_name}.fleet-adopt-{agent_id}"
        original_manifest = manifest.model_copy(deep=True)
        previous_auth = self.docker.read_file(
            original_name, "/opt/data/.codex/auth.json"
        )
        auth_mutated = False
        self.docker.rename(original_name, backup_name)
        manifest_persisted = False
        try:
            auth_file = agent_dir / "data" / ".codex" / "auth.json"
            if auth_file.exists():
                self.docker.write_file(
                    backup_name,
                    "/opt/data/.codex/auth.json",
                    auth_file.read_bytes(),
                )
                auth_mutated = True
            created = self.docker.create(
                manifest,
                data_dir=agent_dir / "data",
                env_file=agent_dir / "secrets.env",
            )
            manifest.status = str(created.get("status") or "running")
            self._write_manifest(agent_dir, manifest)
            manifest_persisted = True
            self.docker.action(backup_name, "remove")
        except Exception:
            if auth_mutated:
                restore_target = (
                    backup_name if self.docker.inspect(backup_name) else original_name
                )
                try:
                    if previous_auth is None:
                        restored_info = self.docker.inspect(restore_target)
                        restored_path = self._data_bind_source(restored_info)
                        if restored_path != Path(original_manifest.data_host_path or ""):
                            raise PermissionError("adoption data bind changed during rollback")
                        self.docker.delete_codex_auth(
                            data_host_path=restored_path,
                            agent_id=agent_id,
                        )
                    else:
                        self.docker.write_file(
                            restore_target,
                            "/opt/data/.codex/auth.json",
                            previous_auth,
                        )
                except Exception:
                    pass
            if not self.docker.inspect(backup_name):
                if not manifest_persisted:
                    self._write_manifest(agent_dir, manifest)
                manifest_persisted = True
            else:
                current = self.docker.inspect(original_name)
                if self._is_owned_container(current, agent_id):
                    self.docker.action(original_name, "remove")
                self.docker.rename(backup_name, original_name)
                try:
                    self._write_manifest(agent_dir, original_manifest)
                except Exception:
                    pass
                raise
        self._audit("agent.adopt", agent_id)
        return self._summary(manifest)

    def list_agents(self) -> list[AgentSummary]:
        summaries: list[AgentSummary] = []
        for path in sorted(self.agents_dir.iterdir()):
            if path.is_dir() and (path / "manifest.yaml").exists():
                summaries.append(self.get_agent(path.name))
        return summaries

    def get_agent(self, agent_id: str) -> AgentSummary:
        manifest = self._load_manifest(self.agents_dir / agent_id)
        info = self.docker.inspect(manifest.container_name)
        if info:
            manifest.status = str(info.get("status") or manifest.status)
        try:
            resources = ResourceSummary(**self.docker.stats(manifest.container_name))
        except Exception:
            resources = ResourceSummary()
        return self._summary(manifest, resources=resources)

    def lifecycle(self, agent_id: str, action: str) -> AgentSummary:
        if action not in {"start", "stop", "restart"}:
            raise ValueError(f"unsupported lifecycle action: {action}")
        manifest = self._load_manifest(self.agents_dir / agent_id)
        self._require_managed_container(manifest)
        info = self.docker.action(manifest.container_name, action)
        manifest.status = str(info.get("status") or manifest.status)
        self._write_manifest(self.agents_dir / agent_id, manifest)
        self._audit(f"agent.{action}", agent_id)
        return self._summary(manifest)

    def delete_agent(self, agent_id: str) -> QuarantinedAgent:
        agent_dir = self.agents_dir / agent_id
        manifest = self._load_manifest(agent_dir)
        self._require_managed_container(manifest)
        self.docker.action(manifest.container_name, "remove")
        now = datetime.now(timezone.utc)
        manifest.status = "quarantined"
        manifest.deleted_at = now
        self._write_manifest(agent_dir, manifest)
        destination = self.quarantine_dir / f"{now.strftime('%Y%m%dT%H%M%SZ')}-{agent_id}"
        os.replace(agent_dir, destination)
        self._audit("agent.delete", agent_id)
        return QuarantinedAgent(id=agent_id, deleted_at=now)

    def restore_agent(self, agent_id: str) -> AgentSummary:
        matches = sorted(self.quarantine_dir.glob(f"*-{agent_id}"), reverse=True)
        if not matches:
            raise FileNotFoundError(f"no quarantined agent {agent_id!r}")
        destination = self.agents_dir / agent_id
        if destination.exists():
            raise ValueError(f"agent {agent_id!r} already exists")
        quarantine = matches[0]
        manifest = self._load_manifest(quarantine)
        os.replace(quarantine, destination)
        try:
            manifest.status = "created"
            manifest.deleted_at = None
            info = self.docker.create(
                manifest,
                data_dir=destination / "data",
                env_file=destination / "secrets.env",
            )
            manifest.status = str(info.get("status") or "created")
            self._write_manifest(destination, manifest)
        except Exception:
            info = self.docker.inspect(manifest.container_name)
            if self._is_owned_container(info, manifest.id):
                try:
                    self.docker.action(manifest.container_name, "remove")
                except Exception:
                    pass
            os.replace(destination, quarantine)
            raise
        self._audit("agent.restore", agent_id)
        return self._summary(manifest)

    def logs(self, agent_id: str, tail: int = 200) -> list[str]:
        manifest = self._load_manifest(self.agents_dir / agent_id)
        self._require_managed_container(manifest)
        lines = self.docker.logs(manifest.container_name, max(1, min(tail, 2000)))
        secrets = self._stored_secrets(self.agents_dir / agent_id)
        return [self._redact(line, secrets) for line in lines]

    def list_shared_credentials(self) -> list[dict[str, Any]]:
        configured = [
            {"provider": path.stem, "configured": True}
            for path in sorted(self.credentials_dir.glob("*.secret"))
            if path.stem in SHARED_CREDENTIAL_ENV
        ]
        if (self.credentials_dir / "openai-codex.json").exists():
            configured.append({"provider": "openai-codex", "configured": True})
        return sorted(configured, key=lambda item: item["provider"])

    def set_shared_credential(self, provider: str, secret: str) -> dict[str, Any]:
        env_name = SHARED_CREDENTIAL_ENV.get(provider)
        if env_name is None:
            raise ValueError(f"unsupported credential provider: {provider}")
        if not secret or "\n" in secret or "\r" in secret:
            raise ValueError("credential secret must be a non-empty single line")
        self._atomic_write(
            self.credentials_dir / f"{provider}.secret",
            secret,
            mode=0o600,
        )
        for agent_dir in self.agents_dir.iterdir():
            if not agent_dir.is_dir() or not (agent_dir / "manifest.yaml").exists():
                continue
            manifest = self._load_manifest(agent_dir)
            if manifest.credential_policy != "shared":
                continue
            secrets_file = agent_dir / "secrets.env"
            values = self._parse_env_file(secrets_file)
            values[env_name] = secret
            content = "".join(f"{key}={value}\n" for key, value in values.items())
            self._atomic_write(secrets_file, content, mode=0o600)
        self._audit("credential.update", f"shared:{provider}")
        return {"provider": provider, "configured": True}

    def import_codex_auth(self, source: Path) -> dict[str, Any]:
        try:
            payload = json.loads(Path(source).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("Codex auth file is invalid") from exc
        tokens = payload.get("tokens") or payload
        if not tokens.get("access_token") or not tokens.get("refresh_token"):
            raise ValueError("Codex auth is missing tokens")
        canonical = json.dumps(payload, separators=(",", ":"))
        agent_dirs: list[Path] = []
        runtime_updates: list[tuple[str, bytes | None]] = []
        global_file = self.credentials_dir / "openai-codex.json"
        file_snapshots: dict[Path, bytes | None] = {
            global_file: global_file.read_bytes() if global_file.exists() else None
        }
        try:
            for agent_dir in self.agents_dir.iterdir():
                if not agent_dir.is_dir() or not (agent_dir / "manifest.yaml").exists():
                    continue
                manifest = self._load_manifest(agent_dir)
                if manifest.credential_policy == "shared":
                    agent_dirs.append(agent_dir)
                    private = agent_dir / "data" / ".codex" / "auth.json"
                    file_snapshots[private] = (
                        private.read_bytes() if private.exists() else None
                    )
                    if manifest.data_host_path and manifest.status != "discovered":
                        info = self._require_managed_container(manifest)
                        current_path = self._data_bind_source(info)
                        if current_path != Path(manifest.data_host_path):
                            raise PermissionError("managed data bind changed before rotation")
                        previous = self.docker.read_file(
                            manifest.container_name, "/opt/data/.codex/auth.json"
                        )
                        self.docker.write_file(
                            manifest.container_name,
                            "/opt/data/.codex/auth.json",
                            canonical.encode(),
                        )
                        runtime_updates.append((manifest.container_name, previous))
            self._atomic_write(global_file, canonical, mode=0o600)
            for agent_dir in agent_dirs:
                self._copy_shared_codex_auth(agent_dir)
        except Exception:
            for container_name, old_content in reversed(runtime_updates):
                try:
                    if old_content is None:
                        rollback_manifest = next(
                            self._load_manifest(path)
                            for path in agent_dirs
                            if self._load_manifest(path).container_name == container_name
                        )
                        info = self._require_managed_container(rollback_manifest)
                        current_path = self._data_bind_source(info)
                        if current_path != Path(rollback_manifest.data_host_path or ""):
                            raise PermissionError("managed data bind changed during rollback")
                        self.docker.delete_codex_auth(
                            data_host_path=current_path,
                            agent_id=rollback_manifest.id,
                        )
                    else:
                        self.docker.write_file(
                            container_name,
                            "/opt/data/.codex/auth.json",
                            old_content,
                        )
                except Exception:
                    pass
            for path, old_content in file_snapshots.items():
                try:
                    if old_content is None:
                        path.unlink(missing_ok=True)
                    else:
                        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                        self._atomic_write(
                            path, old_content.decode("utf-8"), mode=0o600
                        )
                except Exception:
                    pass
            raise
        self._audit("credential.update", "shared:openai-codex")
        return {"provider": "openai-codex", "configured": True}

    def _require_managed_container(self, manifest: AgentManifest) -> dict[str, Any]:
        info = self.docker.inspect(manifest.container_name)
        if not self._is_owned_container(info, manifest.id):
            raise PermissionError("container labels do not match Fleet manifest")
        return info

    @staticmethod
    def _is_owned_container(info: dict[str, Any] | None, agent_id: str) -> bool:
        labels = (info or {}).get("labels") or {}
        return (
            labels.get(FLEET_LABEL) == "true"
            and labels.get(AGENT_ID_LABEL) == agent_id
        )

    def _reject_duplicate_token(self, token: str) -> None:
        for secrets_file in self.agents_dir.glob("*/secrets.env"):
            for line in secrets_file.read_text(encoding="utf-8").splitlines():
                if line.startswith("TELEGRAM_BOT_TOKEN=") and line.partition("=")[2] == token:
                    raise ValueError("Telegram token is already registered")

    @staticmethod
    def _parse_env_file(path: Path) -> dict[str, str]:
        values: dict[str, str] = {}
        if not path.exists():
            return values
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            values[key] = value
        return values

    def _load_manifest(self, agent_dir: Path) -> AgentManifest:
        manifest_file = agent_dir / "manifest.yaml"
        if not manifest_file.exists():
            raise FileNotFoundError(f"unknown Fleet agent {agent_dir.name!r}")
        return AgentManifest.model_validate(
            yaml.safe_load(manifest_file.read_text(encoding="utf-8"))
        )

    def _copy_shared_codex_auth(self, agent_dir: Path) -> None:
        source = self.credentials_dir / "openai-codex.json"
        if not source.exists():
            return
        destination_dir = agent_dir / "data" / ".codex"
        destination_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        destination_dir.chmod(0o700)
        self._atomic_write(
            destination_dir / "auth.json",
            source.read_text(encoding="utf-8"),
            mode=0o600,
        )

    def _seed_shared_credentials(self, secrets_file: Path) -> None:
        values = self._parse_env_file(secrets_file)
        for provider, env_name in SHARED_CREDENTIAL_ENV.items():
            source = self.credentials_dir / f"{provider}.secret"
            if source.exists():
                values[env_name] = source.read_text(encoding="utf-8")
        self._atomic_write(
            secrets_file,
            "".join(f"{key}={value}\n" for key, value in values.items()),
            mode=0o600,
        )

    def _runtime_model(self, container_name: str) -> tuple[str, str]:
        raw = self.docker.read_file(container_name, "/opt/data/config.yaml")
        if raw is None:
            raise ValueError("existing container has no readable Hermes config")
        try:
            config = yaml.safe_load(raw.decode("utf-8"))
            model_config = config["model"]
            provider = str(model_config["provider"])
            model = str(model_config.get("default") or model_config["model"])
            from .models import CreateAgentRequest

            validated = CreateAgentRequest(
                id="validate", name="validate", template="general",
                telegram_token="validation-token", provider=provider, model=model,
            )
        except (KeyError, TypeError, UnicodeDecodeError, yaml.YAMLError, ValueError) as exc:
            raise ValueError("existing container has invalid model configuration") from exc
        return validated.provider, validated.model

    def _write_runtime_config(
        self, data_dir: Path, provider: str, model: str
    ) -> None:
        config_file = data_dir / "config.yaml"
        config: dict[str, Any] = {}
        if config_file.exists():
            loaded = yaml.safe_load(config_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                config = loaded
        config["model"] = {"provider": provider, "default": model}
        self._atomic_write(
            config_file,
            yaml.safe_dump(config, sort_keys=False, allow_unicode=True),
            mode=0o600,
        )

    @staticmethod
    def _data_bind_source(info: dict[str, Any] | None) -> Path:
        mounts = [
            mount
            for mount in (info or {}).get("mounts") or []
            if mount.get("destination") == "/opt/data"
        ]
        if len(mounts) != 1 or mounts[0].get("type") != "bind":
            raise ValueError(
                "existing container must have exactly one bind mount at /opt/data"
            )
        raw = str(mounts[0].get("source") or "")
        source = Path(raw)
        if not source.is_absolute() or source != Path(os.path.normpath(raw)):
            raise ValueError("/opt/data bind source must be an absolute canonical path")
        resolved = source.resolve(strict=False)
        if source.exists() and resolved != source:
            raise ValueError("/opt/data bind source must not traverse symlinks")
        protected = (Path("/boot"), Path("/dev"), Path("/etc"), Path("/proc"),
                     Path("/root"), Path("/run"), Path("/sys"), Path("/usr"), Path("/var"))
        if resolved == Path("/") or any(
            resolved == path or path in resolved.parents for path in protected
        ):
            raise ValueError("/opt/data bind source is an unsafe system path")
        return resolved

    def _stored_secrets(self, agent_dir: Path) -> tuple[str, ...]:
        values = list(self._parse_env_file(agent_dir / "secrets.env").values())
        auth_file = agent_dir / "data" / ".codex" / "auth.json"
        if auth_file.exists():
            try:
                payload = json.loads(auth_file.read_text(encoding="utf-8"))
                self._collect_string_values(payload, values)
            except (OSError, json.JSONDecodeError):
                pass
        return tuple(sorted((value for value in values if value), key=len, reverse=True))

    @classmethod
    def _collect_string_values(cls, value: Any, output: list[str]) -> None:
        if isinstance(value, dict):
            for item in value.values():
                cls._collect_string_values(item, output)
        elif isinstance(value, list):
            for item in value:
                cls._collect_string_values(item, output)
        elif isinstance(value, str):
            output.append(value)

    @staticmethod
    def _redact(value: str, secrets: tuple[str, ...]) -> str:
        for secret in secrets:
            value = value.replace(secret, "[REDACTED]")
        return value

    def _write_manifest(self, agent_dir: Path, manifest: AgentManifest) -> None:
        payload = yaml.safe_dump(
            manifest.model_dump(mode="json"),
            sort_keys=False,
            allow_unicode=True,
        )
        self._atomic_write(agent_dir / "manifest.yaml", payload, mode=0o600)

    @staticmethod
    def _atomic_write(path: Path, content: str, *, mode: int) -> None:
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(content, encoding="utf-8")
        temp.chmod(mode)
        os.replace(temp, path)
        path.chmod(mode)

    def _audit(self, action: str, agent_id: str) -> None:
        record = {
            "at": datetime.now(timezone.utc).isoformat(),
            "action": action,
            "agent_id": agent_id,
        }
        audit_file = self.root / "audit.jsonl"
        fd = os.open(audit_file, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
        try:
            os.write(fd, (json.dumps(record, separators=(",", ":")) + "\n").encode())
        finally:
            os.close(fd)
        audit_file.chmod(0o600)

    @staticmethod
    def _summary(
        manifest: AgentManifest,
        *,
        resources: ResourceSummary | None = None,
    ) -> AgentSummary:
        return AgentSummary(
            id=manifest.id,
            name=manifest.name,
            template=manifest.template,
            container_name=manifest.container_name,
            status=manifest.status,
            provider=manifest.provider,
            model=manifest.model,
            credential_policy=manifest.credential_policy,
            telegram=TelegramSummary(
                username=manifest.telegram_username,
                bot_id=manifest.telegram_bot_id,
            ),
            resources=resources or ResourceSummary(),
        )
