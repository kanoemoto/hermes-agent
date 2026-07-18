# Final Review Fixes Report

## Status

DONE_WITH_CONCERNS. The bounded backend unit regressions pass. The Docker
gateway readiness E2E and frontend container build were not run in this wave.

## Implemented

- Fleet containers launch the supported `gateway run` command.
- Docker inspect normalizes mounts; imports derive the sole `/opt/data` bind
  source from Docker and reject missing, non-bind, multiple, non-canonical,
  symlink, root, and system paths. Browser-supplied host paths were removed.
- Agent logs redact all stored environment credentials and nested Codex auth
  string values, including embedded substrings.
- Supervisor transport, protocol, and timeout failures map to HTTP 503.
- Model providers are limited to OpenRouter, OpenAI, Anthropic, and
  OpenAI Codex; Exa remains search-only. Agent data receives the normal Hermes
  `config.yaml` `model.provider` and `model.default` settings.
- Deployment documentation aligns the Fleet state owner with the image UID/GID
  preflight and warns against a Compose `user:` override.

## Fresh evidence

```text
$ PYTHONDONTWRITEBYTECODE=1 .venv-fleet/bin/python -c \
  'import hermes_cli.fleet.client, hermes_cli.fleet.docker_backend, hermes_cli.fleet.manager, hermes_cli.fleet.models'
exit 0

$ .venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_docker_backend.py \
  tests/hermes_cli/test_fleet_core.py
23 passed, 1 warning in 0.54s

$ .venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_supervisor.py -k maps_transport_failures
3 passed, 2 deselected, 1 warning in 0.56s

$ git diff --check
exit 0
```

The warning is the pre-existing unwritable pytest cache. Host `npm` is absent,
so frontend typecheck/build requires the documented Node container. The
FastAPI TestClient suite still requires execution outside the managed sandbox;
the escalated attempt was interrupted. No Docker image was rebuilt and no
production or E2E container was touched.

