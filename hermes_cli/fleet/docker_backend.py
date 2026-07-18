from __future__ import annotations

import json
import os
import io
import tarfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from .manager import AGENT_ID_LABEL, FLEET_LABEL
from .models import AgentManifest


class DockerEngineBackend:
    """Narrow Docker Engine adapter used only by the Fleet Supervisor."""

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        socket_path: Path = Path("/var/run/docker.sock"),
        image: str | None = None,
        network: str | None = None,
        host_fleet_root: Path | None = None,
        local_fleet_root: Path | None = None,
        shared_mounts: dict[str, Path] | None = None,
    ):
        self.client = client or httpx.Client(
            transport=httpx.HTTPTransport(uds=str(socket_path)),
            base_url="http://docker",
            timeout=30.0,
        )
        self.image = image or os.environ.get(
            "HERMES_FLEET_AGENT_IMAGE",
            "ai-agents/hermes:fleet-console-v1",
        )
        self.network = network or os.environ.get(
            "HERMES_FLEET_NETWORK",
            "ai-agents_ai-agents-net",
        )
        self.host_fleet_root = host_fleet_root or Path(
            os.environ.get("HERMES_FLEET_HOST_ROOT", "/home/hermes/.hermes-fleet")
        )
        self.local_fleet_root = local_fleet_root or Path(
            os.environ.get("HERMES_FLEET_ROOT", "/fleet")
        )
        self.shared_mounts = shared_mounts or {
            "/vault": Path("/home/hermes/vault"),
            "/workspace": Path("/home/hermes/workspace"),
            "/brain-agent": Path("/home/hermes/brain-agent"),
        }

    def inspect(self, name: str) -> dict[str, Any] | None:
        response = self.client.get(f"/containers/{quote(name, safe='')}/json")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        body = response.json()
        return {
            "name": str(body.get("Name", "")).lstrip("/") or name,
            "status": body.get("State", {}).get("Status", "unknown"),
            "labels": body.get("Config", {}).get("Labels") or {},
            "mounts": [
                {
                    "type": str(mount.get("Type", "")),
                    "source": str(mount.get("Source", "")),
                    "destination": str(mount.get("Destination", "")),
                    "mode": str(mount.get("Mode", "")),
                    "rw": bool(mount.get("RW", False)),
                }
                for mount in body.get("Mounts") or []
            ],
        }

    def create(
        self,
        manifest: AgentManifest,
        *,
        data_dir: Path,
        env_file: Path,
    ) -> dict[str, Any]:
        data_host_path = (
            Path(manifest.data_host_path)
            if manifest.data_host_path
            else self._host_path(data_dir)
        )
        binds = [f"{data_host_path}:/opt/data:rw"]
        for container_path, mode in manifest.mounts.items():
            if mode == "none":
                continue
            host_path = self.shared_mounts.get(container_path)
            if host_path is None:
                raise ValueError(f"unsupported shared mount: {container_path}")
            binds.append(f"{host_path}:{container_path}:{mode}")

        env = self._read_env_file(env_file)
        env.extend(
            [
                "HERMES_DASHBOARD=1",
                "HERMES_DASHBOARD_HOST=0.0.0.0",
                "HERMES_DASHBOARD_PORT=9119",
                "HERMES_DASHBOARD_INSECURE=1",
                f"HERMES_FLEET_AGENT_ID={manifest.id}",
                f"HERMES_FLEET_CREDENTIAL_POLICY={manifest.credential_policy}",
                "CODEX_HOME=/opt/data/.codex",
            ]
        )
        payload = {
            "Image": self.image,
            "Cmd": ["gateway", "run"],
            "Env": env,
            "Labels": {
                FLEET_LABEL: "true",
                AGENT_ID_LABEL: manifest.id,
                "com.docker.compose.project": "ai-agents",
                "com.docker.compose.service": manifest.container_name,
            },
            "HostConfig": {
                "Binds": binds,
                "Memory": manifest.memory_mb * 1024 * 1024,
                "NanoCpus": int(manifest.cpu_limit * 1_000_000_000),
                "RestartPolicy": {"Name": "unless-stopped"},
                "NetworkMode": self.network,
            },
        }
        response = self.client.post(
            "/containers/create",
            params={"name": manifest.container_name},
            content=json.dumps(payload),
            headers={"Content-Type": "application/json"},
        )
        if response.status_code == 409:
            raise ValueError(f"container {manifest.container_name!r} already exists")
        response.raise_for_status()
        start = self.client.post(
            f"/containers/{quote(manifest.container_name, safe='')}/start"
        )
        start.raise_for_status()
        return {
            "name": manifest.container_name,
            "status": "running",
            "labels": payload["Labels"],
        }

    def action(self, name: str, action: str) -> dict[str, Any]:
        encoded = quote(name, safe="")
        if action == "start":
            response = self.client.post(f"/containers/{encoded}/start")
            status = "running"
        elif action == "stop":
            response = self.client.post(f"/containers/{encoded}/stop", params={"t": 20})
            status = "exited"
        elif action == "restart":
            response = self.client.post(
                f"/containers/{encoded}/restart", params={"t": 20}
            )
            status = "running"
        elif action == "remove":
            response = self.client.delete(
                f"/containers/{encoded}", params={"force": "false", "v": "false"}
            )
            status = "removed"
        else:
            raise ValueError(f"unsupported Docker action: {action}")
        response.raise_for_status()
        return {"name": name, "status": status}

    def rename(self, name: str, new_name: str) -> dict[str, Any]:
        response = self.client.post(
            f"/containers/{quote(name, safe='')}/rename",
            params={"name": new_name},
        )
        response.raise_for_status()
        return {"name": new_name}

    def stats(self, name: str) -> dict[str, Any]:
        response = self.client.get(
            f"/containers/{quote(name, safe='')}/stats",
            params={"stream": "false"},
        )
        if response.status_code == 404:
            return {"cpu_percent": 0.0, "memory_bytes": 0}
        response.raise_for_status()
        body = response.json()
        cpu = body.get("cpu_stats", {})
        previous = body.get("precpu_stats", {})
        cpu_delta = (
            cpu.get("cpu_usage", {}).get("total_usage", 0)
            - previous.get("cpu_usage", {}).get("total_usage", 0)
        )
        system_delta = cpu.get("system_cpu_usage", 0) - previous.get(
            "system_cpu_usage", 0
        )
        online = cpu.get("online_cpus") or 1
        cpu_percent = (
            (cpu_delta / system_delta) * online * 100 if system_delta > 0 else 0.0
        )
        return {
            "cpu_percent": round(cpu_percent, 2),
            "memory_bytes": int(body.get("memory_stats", {}).get("usage", 0)),
        }

    def logs(self, name: str, tail: int = 200) -> list[str]:
        response = self.client.get(
            f"/containers/{quote(name, safe='')}/logs",
            params={
                "stdout": "true",
                "stderr": "true",
                "timestamps": "true",
                "tail": str(tail),
            },
        )
        response.raise_for_status()
        return response.text.splitlines()

    def environment(self, name: str) -> dict[str, str]:
        response = self.client.get(f"/containers/{quote(name, safe='')}/json")
        response.raise_for_status()
        values: dict[str, str] = {}
        for item in response.json().get("Config", {}).get("Env") or []:
            key, separator, value = item.partition("=")
            if separator:
                values[key] = value
        return values

    def read_file(self, name: str, path: str) -> bytes | None:
        with self.client.stream(
            "GET", f"/containers/{quote(name, safe='')}/archive",
            params={"path": path},
        ) as response:
            if response.status_code == 404:
                return None
            response.raise_for_status()
            length = response.headers.get("Content-Length")
            if length and int(length) > self.MAX_ARCHIVE_BYTES:
                raise ValueError("Docker archive exceeds size limit")
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > self.MAX_ARCHIVE_BYTES:
                    raise ValueError("Docker archive exceeds size limit")
        expected = Path(path).name
        with tarfile.open(fileobj=io.BytesIO(body), mode="r:*") as archive:
            members = [member for member in archive.getmembers() if member.isfile()]
            all_members = archive.getmembers()
            if len(all_members) != 1 or len(members) != 1:
                raise ValueError("Docker archive must contain exactly one regular file")
            member = members[0]
            if member.name != expected or member.issym() or member.islnk():
                raise ValueError("Docker archive contained an unexpected file path or type")
            if member.size > self.MAX_MEMBER_BYTES:
                raise ValueError("Docker archive member exceeds size limit")
            extracted = archive.extractfile(member)
            if extracted is None:
                return None
            content = extracted.read(self.MAX_MEMBER_BYTES + 1)
            if len(content) > self.MAX_MEMBER_BYTES:
                raise ValueError("Docker archive member exceeds size limit")
            return content

    def write_file(self, name: str, path: str, content: bytes) -> None:
        if path != "/opt/data/.codex/auth.json":
            raise ValueError("unsupported container write path")
        if len(content) > self.MAX_MEMBER_BYTES:
            raise ValueError("container file exceeds size limit")
        payload = io.BytesIO()
        with tarfile.open(fileobj=payload, mode="w") as archive:
            member = tarfile.TarInfo("auth.json")
            member.size = len(content)
            member.mode = 0o600
            archive.addfile(member, io.BytesIO(content))
        if payload.tell() > self.MAX_ARCHIVE_BYTES:
            raise ValueError("Docker archive exceeds size limit")
        response = self.client.put(
            f"/containers/{quote(name, safe='')}/archive",
            params={"path": "/opt/data/.codex"},
            content=payload.getvalue(),
            headers={"Content-Type": "application/x-tar"},
        )
        response.raise_for_status()

    def _host_path(self, local_path: Path) -> Path:
        relative = local_path.resolve().relative_to(self.local_fleet_root.resolve())
        return self.host_fleet_root / relative

    @staticmethod
    def _read_env_file(path: Path) -> list[str]:
        values: list[str] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                values.append(stripped)
        return values
    MAX_ARCHIVE_BYTES = 1024 * 1024
    MAX_MEMBER_BYTES = 256 * 1024
