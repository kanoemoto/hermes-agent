from __future__ import annotations

import os
import subprocess
import time
import uuid
from pathlib import Path

import pytest

from hermes_cli.fleet.docker_backend import DockerEngineBackend
from hermes_cli.fleet.manager import FleetManager
from hermes_cli.fleet.models import CreateAgentRequest


pytestmark = pytest.mark.fleet_docker
PROTECTED = ("hermes", "hermes-localbot")


def docker_inspect(names: tuple[str, ...]) -> dict[str, tuple[str, str] | None]:
    result: dict[str, tuple[str, str] | None] = {}
    for name in names:
        probe = subprocess.run(
            ["docker", "inspect", "--format", "{{.Id}} {{.State.Status}}", name],
            check=False,
            capture_output=True,
            text=True,
        )
        result[name] = (
            tuple(probe.stdout.strip().split(maxsplit=1))
            if probe.returncode == 0
            else None
        )
    return result


def wait_for_gateway_process(container_name: str, timeout: float = 20.0) -> str:
    deadline = time.monotonic() + timeout
    last = ""
    while time.monotonic() < deadline:
        status = docker_inspect((container_name,))[container_name]
        if status is None:
            raise AssertionError(f"{container_name} disappeared before readiness")
        if status[1] != "running":
            raise AssertionError(
                f"{container_name} exited before readiness (status={status[1]})"
            )
        probe = subprocess.run(
            ["docker", "top", container_name],
            check=False,
            capture_output=True,
            text=True,
        )
        last = probe.stdout or probe.stderr
        if probe.returncode == 0 and "gateway run" in last:
            return last
        time.sleep(0.25)
    raise AssertionError(
        f"{container_name} did not expose a gateway run process; last top={last!r}"
    )


@pytest.fixture(scope="module", autouse=True)
def require_opt_in():
    if os.environ.get("HERMES_RUN_FLEET_DOCKER") != "1":
        pytest.skip("set HERMES_RUN_FLEET_DOCKER=1 to run Docker integration")


@pytest.fixture
def protected_snapshot():
    before = docker_inspect(PROTECTED)
    yield before
    assert docker_inspect(PROTECTED) == before


@pytest.fixture
def fleet_runtime(tmp_path: Path):
    suffix = uuid.uuid4().hex[:10]
    agent_id = f"fleet-e2e-{suffix}"
    container_name = f"hermes-{agent_id}"
    backend = DockerEngineBackend(
        image=os.environ["HERMES_FLEET_E2E_IMAGE"],
        network="bridge",
        host_fleet_root=tmp_path,
        local_fleet_root=tmp_path,
        shared_mounts={},
    )
    manager = FleetManager(
        root=tmp_path,
        docker=backend,
        telegram_validator=lambda _: {
            "ok": True,
            "bot_id": f"bot-{suffix}",
            "username": f"fleet_e2e_{suffix}",
        },
    )
    try:
        yield manager, agent_id
    finally:
        subprocess.run(
            ["docker", "rm", "-f", container_name],
            check=False,
            capture_output=True,
            text=True,
        )
        assert docker_inspect((container_name,))[container_name] is None


def test_isolated_agent_lifecycle_and_restore(
    fleet_runtime,
    protected_snapshot,
    tmp_path: Path,
):
    manager, agent_id = fleet_runtime
    sentinel = f"secret-{agent_id}"
    request = CreateAgentRequest(
        id=agent_id,
        name="Fleet E2E",
        template="general",
        telegram_token=sentinel,
        provider="openrouter",
        model="openai/gpt-5-mini",
        mounts={},
        cpu_limit=0.25,
        memory_mb=256,
    )

    created = manager.create_agent(request)
    assert created.id == agent_id
    assert created.status == "running"
    assert sentinel not in created.model_dump_json()
    container_name = f"hermes-{agent_id}"
    process_args = wait_for_gateway_process(container_name)
    assert "gateway run" in process_args
    assert docker_inspect((container_name,))[container_name][1] == "running"

    assert manager.lifecycle(agent_id, "stop").status == "exited"
    assert manager.lifecycle(agent_id, "start").status == "running"
    assert manager.lifecycle(agent_id, "restart").status == "running"

    manager.lifecycle(agent_id, "stop")
    deleted = manager.delete_agent(agent_id)
    assert deleted.status == "quarantined"
    restored = manager.restore_agent(agent_id)
    assert restored.id == agent_id

    audit = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert sentinel not in audit
