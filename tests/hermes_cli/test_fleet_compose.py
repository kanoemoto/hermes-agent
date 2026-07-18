from pathlib import Path

import yaml


def _compose():
    root = Path(__file__).resolve().parents[2]
    return yaml.safe_load(
        (root / "deploy" / "fleet" / "docker-compose.fleet.yml").read_text()
    )


def _readme():
    root = Path(__file__).resolve().parents[2]
    return (root / "deploy" / "fleet" / "README.md").read_text()


def test_fleet_compose_is_local_only_and_keeps_docker_socket_out_of_dashboard():
    compose = _compose()

    supervisor = compose["services"]["fleet-supervisor"]
    dashboard = compose["services"]["hermes"]

    assert "/var/run/docker.sock:/var/run/docker.sock" in supervisor["volumes"]
    assert all("docker.sock" not in volume for volume in dashboard["volumes"])
    runtime_bind = "${HOME}/.hermes-fleet/runtime:/run/hermes-fleet"
    assert runtime_bind in supervisor["volumes"]
    assert runtime_bind in dashboard["volumes"]
    assert "ports" not in supervisor
    assert dashboard["environment"]["HERMES_FLEET_SOCKET"].endswith(
        "supervisor.sock"
    )


def test_fleet_compose_mounts_codex_source_read_only():
    compose = _compose()

    volumes = compose["services"]["fleet-supervisor"]["volumes"]

    assert "${HOME}/.codex:/shared-codex:ro" in volumes
    supervisor = _compose()["services"]["fleet-supervisor"]
    assert "user" not in supervisor
    assert "entrypoint" not in supervisor
    assert supervisor["command"] == ["python", "-m", "hermes_cli.fleet.supervisor"]


def test_fleet_compose_pins_dashboard_to_fleet_enabled_image():
    compose = _compose()

    assert compose["services"]["hermes"]["image"] == (
        "ai-agents/hermes:fleet-console-v1"
    )


def test_fleet_services_share_only_the_host_runtime_socket_bind():
    compose = _compose()
    supervisor = compose["services"]["fleet-supervisor"]
    dashboard = compose["services"]["hermes"]

    runtime_bind = "${HOME}/.hermes-fleet/runtime:/run/hermes-fleet"
    assert runtime_bind in supervisor["volumes"]
    assert runtime_bind in dashboard["volumes"]
    assert "/var/run/docker.sock:/var/run/docker.sock" in supervisor["volumes"]
    assert all("docker.sock" not in volume for volume in dashboard["volumes"])
    assert "${HOME}/.codex:/shared-codex:ro" in supervisor["volumes"]


def test_fleet_readme_prepares_user_owned_state_and_runtime_directories():
    readme = _readme()

    assert (
        'install -d -m 700 "$HOME/.hermes-fleet" '
        '"$HOME/.hermes-fleet/runtime"'
    ) in readme
