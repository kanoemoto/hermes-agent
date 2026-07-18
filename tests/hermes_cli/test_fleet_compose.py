from pathlib import Path

import yaml


def _compose():
    root = Path(__file__).resolve().parents[2]
    return yaml.safe_load(
        (root / "deploy" / "fleet" / "docker-compose.fleet.yml").read_text()
    )


def test_fleet_compose_is_local_only_and_keeps_docker_socket_out_of_dashboard():
    compose = _compose()

    supervisor = compose["services"]["fleet-supervisor"]
    dashboard = compose["services"]["hermes"]

    assert "/var/run/docker.sock:/var/run/docker.sock" in supervisor["volumes"]
    assert all("docker.sock" not in volume for volume in dashboard["volumes"])
    assert "fleet-runtime:/run/hermes-fleet" in supervisor["volumes"]
    assert "fleet-runtime:/run/hermes-fleet" in dashboard["volumes"]
    assert "ports" not in supervisor
    assert dashboard["environment"]["HERMES_FLEET_SOCKET"].endswith(
        "supervisor.sock"
    )


def test_fleet_compose_mounts_codex_source_read_only():
    compose = _compose()

    volumes = compose["services"]["fleet-supervisor"]["volumes"]

    assert "${HOME}/.codex:/shared-codex:ro" in volumes


def test_fleet_compose_pins_dashboard_to_fleet_enabled_image():
    compose = _compose()

    assert compose["services"]["hermes"]["image"] == (
        "ai-agents/hermes:fleet-console-v1"
    )


def test_fleet_services_share_only_the_runtime_socket_volume():
    compose = _compose()
    supervisor = compose["services"]["fleet-supervisor"]
    dashboard = compose["services"]["hermes"]

    assert "fleet-runtime:/run/hermes-fleet" in supervisor["volumes"]
    assert "fleet-runtime:/run/hermes-fleet" in dashboard["volumes"]
    assert "/var/run/docker.sock:/var/run/docker.sock" in supervisor["volumes"]
    assert all("docker.sock" not in volume for volume in dashboard["volumes"])
    assert "${HOME}/.codex:/shared-codex:ro" in supervisor["volumes"]
