# Hermes Fleet deployment

Build the Fleet-enabled Hermes image, then merge this override with the host's
existing `ai-agents` Compose file:

```bash
install -d -m 700 "$HOME/.hermes-fleet" "$HOME/.hermes-fleet/runtime"
docker build -t ai-agents/hermes:fleet-console-v1 .
docker compose \
  -f /home/hermes/ai-agents/docker-compose.yml \
  -f deploy/fleet/docker-compose.fleet.yml \
  config
docker compose \
  -f /home/hermes/ai-agents/docker-compose.yml \
  -f deploy/fleet/docker-compose.fleet.yml \
  up -d fleet-supervisor hermes
```

The dashboard remains bound to host localhost. The Supervisor publishes no TCP
port. Only the Supervisor receives the Docker socket; the dashboard communicates
through the user-owned
`$HOME/.hermes-fleet/runtime/supervisor.sock` bind mount.

Do not recreate both existing agents together. Import and recreate one idle
agent at a time after the console health check succeeds.

## Validation

Run validation from the repository root. Before using the Node container,
confirm that the root workspace lockfile is owned by your current user; `npm
ci` can otherwise leave files that the host user cannot update:

```bash
test "$(stat -c %u package-lock.json)" = "$(id -u)"
```

The same UID must own the Fleet state bind. Set `HERMES_UID`/`HERMES_GID`
(or `PUID`/`PGID`) to that host owner; do not use a Compose `user:` override,
because the image aligns its internal `hermes` account during preflight.

Run the focused Python suite:

```bash
.venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_api.py \
  tests/hermes_cli/test_fleet_compose.py \
  tests/hermes_cli/test_fleet_core.py \
  tests/hermes_cli/test_fleet_docker_backend.py \
  tests/hermes_cli/test_fleet_supervisor.py \
  tests/hermes_cli/test_dashboard_admin_endpoints.py
```

The frontend is an npm workspace and uses the repository-root
`package-lock.json`. Keep its container dependencies in a named volume:

```bash
docker volume create hermes-fleet-node-modules
docker run --rm \
  -v "$PWD:/workspace" \
  -v hermes-fleet-node-modules:/workspace/node_modules \
  -w /workspace \
  node:22-bookworm \
  sh -lc 'npm ci && npm test --workspace web && npm run typecheck --workspace web && npm run build --workspace web'
```

Validate the merged Compose model without starting or recreating services:

```bash
docker compose \
  -f /home/hermes/ai-agents/docker-compose.yml \
  -f deploy/fleet/docker-compose.fleet.yml \
  config --quiet
```

The Docker lifecycle test is explicitly opt-in and must use a dedicated E2E
image:

```bash
HERMES_RUN_FLEET_DOCKER=1 \
HERMES_FLEET_E2E_IMAGE=ai-agents/hermes:fleet-e2e \
.venv-fleet/bin/python -m pytest -q -s \
  tests/hermes_cli/test_fleet_docker_integration.py
```

Never pass a production image, production container name, production Fleet
state directory, or production network to the E2E commands. In particular, do
not run `docker compose up` as part of validation. Snapshot protected container
IDs and statuses before Docker E2E work, clean up only the exact randomized
`hermes-fleet-e2e-*` container, and compare the snapshot afterward.
