# Hermes Fleet Console Stabilization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the existing Fleet Console implementation pass backend, frontend, Compose, and isolated Docker lifecycle validation without changing the existing `hermes` or `hermes-localbot` containers.

**Architecture:** Validate from narrow unit contracts outward: Python API/core, React helpers and build, merged Compose security boundaries, then a Docker-gated integration test. The Docker test talks through the existing `FleetManager` and `DockerEngineBackend`, uses unique `fleet-e2e-*` resources, and snapshots protected containers before any mutation.

**Tech Stack:** Python 3.13, pytest 9, FastAPI, Pydantic 2, httpx Unix-domain-socket transport, React 19, TypeScript 6, Vitest 4, Vite 8, Docker Engine API, Docker Compose v5.

## Global Constraints

- Do not stop, restart, adopt, delete, or recreate `hermes` or `hermes-localbot`.
- Do not overwrite or repair the existing broken `.venv`; use `.venv-fleet`.
- Do not use a real Telegram bot token.
- The dashboard must not receive the Docker socket.
- Secrets must not appear in API responses, application logs, Docker logs, or Fleet audit logs.
- Docker resources created by validation must contain a unique `fleet-e2e-`
  agent identifier; manager-created containers therefore use
  `hermes-fleet-e2e-*`.
- Product defects follow red-green-refactor: demonstrate the failed contract before changing implementation.
- Cleanup may target only resources created by the current validation run.

---

### Task 1: Establish Reproducible Validation Tooling and Backend Baseline

**Files:**
- Modify only if a failing contract requires it: `hermes_cli/fleet/models.py`
- Modify only if a failing contract requires it: `hermes_cli/fleet/manager.py`
- Modify only if a failing contract requires it: `hermes_cli/fleet/router.py`
- Modify only if a failing contract requires it: `hermes_cli/fleet/supervisor.py`
- Modify only if a failing contract requires it: `hermes_cli/fleet/docker_backend.py`
- Test: `tests/hermes_cli/test_fleet_api.py`
- Test: `tests/hermes_cli/test_fleet_core.py`
- Test: `tests/hermes_cli/test_fleet_docker_backend.py`
- Test: `tests/hermes_cli/test_fleet_supervisor.py`
- Test: `tests/hermes_cli/test_dashboard_admin_endpoints.py`

**Interfaces:**
- Consumes: `pyproject.toml` extras `dev` and `web`.
- Produces: `.venv-fleet/bin/python` as the sole Python command path for later tasks; a green focused backend suite.

- [ ] **Step 1: Create the isolated Python environment**

Run:

```bash
python3 -m venv .venv-fleet
.venv-fleet/bin/python -m pip install --upgrade pip
.venv-fleet/bin/python -m pip install -e '.[dev,web]'
```

Expected: `.venv-fleet/bin/python --version` reports Python 3.13.x and
`.venv-fleet/bin/python -m pytest --version` reports pytest 9.0.2. If package
download is blocked, request network approval for the same pip commands; do not
switch to the broken `.venv`.

- [ ] **Step 2: Run the focused backend suite**

Run:

```bash
.venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_api.py \
  tests/hermes_cli/test_fleet_core.py \
  tests/hermes_cli/test_fleet_docker_backend.py \
  tests/hermes_cli/test_fleet_supervisor.py \
  tests/hermes_cli/test_dashboard_admin_endpoints.py
```

Expected: all collected tests pass. Preserve the complete first failure output
for each failing test.

- [ ] **Step 3: For each product failure, tighten the failing contract**

Add one assertion to the closest existing test before changing production code.
For a secret leak, the assertion must use a sentinel:

```python
sentinel = "fleet-secret-must-not-escape"
response = client.post("/api/fleet/agents", json={**payload, "telegram_token": sentinel})
assert sentinel not in response.text
assert sentinel not in caplog.text
```

For an ownership violation, assert the backend is not called:

```python
backend.inspect.return_value = {
    "name": manifest.container_name,
    "status": "running",
    "labels": {},
}
with pytest.raises(PermissionError, match="Fleet labels"):
    manager.lifecycle(manifest.id, "stop")
backend.action.assert_not_called()
```

Run the individual test and confirm it fails for the observed reason:

```bash
.venv-fleet/bin/python -m pytest -q path/to/test_file.py::test_name
```

Expected: FAIL at the new contract assertion, not during test setup.

- [ ] **Step 4: Implement only the minimal backend correction**

Use the existing responsibility boundary:

- request validation stays in `models.py`;
- dashboard proxy and response stripping stay in `router.py`;
- state, ownership, audit, quarantine, and credentials stay in `manager.py`;
- Docker request construction stays in `docker_backend.py`;
- HTTP status translation stays in `supervisor.py`.

Do not add a new core tool, user-facing environment option, or alternate
Supervisor transport.

- [ ] **Step 5: Re-run the focused test and full backend suite**

Run the individual failing test, then repeat Step 2.

Expected: the individual regression and the complete focused suite pass.

- [ ] **Step 6: Commit the backend baseline**

```bash
git add hermes_cli/fleet hermes_cli/web_server.py \
  tests/hermes_cli/test_fleet_api.py \
  tests/hermes_cli/test_fleet_core.py \
  tests/hermes_cli/test_fleet_docker_backend.py \
  tests/hermes_cli/test_fleet_supervisor.py \
  tests/hermes_cli/test_dashboard_admin_endpoints.py
git commit -m "feat: add hardened fleet supervisor backend"
```

Expected: the commit contains no frontend or deployment files.

---

### Task 2: Stabilize Frontend Contracts and Production Build

**Files:**
- Modify: `web/src/App.tsx`
- Modify: `web/src/lib/api.ts`
- Create/modify: `web/src/lib/fleet.ts`
- Create/modify: `web/src/lib/fleet.test.ts`
- Create/modify: `web/src/pages/FleetPage.tsx`
- Create/modify: `web/src/pages/FleetAgentPage.tsx`
- Create/modify: `web/src/pages/FleetBuilderPage.tsx`
- Create/modify: `web/src/pages/FleetCredentialsPage.tsx`
- Create/modify: `web/src/pages/FleetImportPage.tsx`

**Interfaces:**
- Consumes: `/api/fleet/*` response shapes exposed by Task 1.
- Produces: typed `FleetAgent`, `FleetHost`, `CreateFleetAgent`, and `ImportFleetAgent` contracts; five registered Fleet routes; a buildable production bundle.

- [ ] **Step 1: Run the helper test in an isolated Node container**

Run:

```bash
docker run --rm \
  -v "$PWD/web:/app" \
  -w /app \
  node:22-bookworm \
  sh -lc 'npm ci && npm test -- src/lib/fleet.test.ts'
```

Expected: all tests in `src/lib/fleet.test.ts` pass. If the image or packages
cannot be downloaded, request network approval; do not install Node globally.

- [ ] **Step 2: Add a failing helper contract for each observed UI defect**

Keep pure transformations in `fleet.ts`. For API values that can be absent,
add an explicit regression such as:

```typescript
it("does not report negative capacity when reserve exceeds free space", () => {
  expect(
    estimateAgentCapacity(
      { memory_available: 128, disk_available: 128 },
      { memory_mb: 1024, disk_reserve_mb: 2048 },
    ),
  ).toBe(0);
});
```

Run:

```bash
docker run --rm -v "$PWD/web:/app" -w /app node:22-bookworm \
  sh -lc 'npm test -- src/lib/fleet.test.ts'
```

Expected: FAIL at the newly added assertion.

- [ ] **Step 3: Implement the minimal frontend correction**

Keep API calls inside `api.ts`, pure formatting/validation inside `fleet.ts`,
and page orchestration in the five `Fleet*.tsx` pages. Do not introduce a new
state library or duplicate backend validation rules beyond immediate form
feedback.

- [ ] **Step 4: Run tests, type checking, and production build**

Run:

```bash
docker run --rm \
  -v "$PWD/web:/app" \
  -w /app \
  node:22-bookworm \
  sh -lc 'npm ci && npm test && npm run typecheck && npm run build'
```

Expected: Vitest exits 0, TypeScript exits 0, and Vite writes `web/dist`
without unresolved imports.

- [ ] **Step 5: Confirm route registration**

Run:

```bash
rg -n '"/fleet(|/new|/credentials|/import|/:agentId)"' web/src/App.tsx
```

Expected: exactly the dashboard, builder, credential, import, and agent-detail
route registrations are present.

- [ ] **Step 6: Commit the frontend**

```bash
git add web/src/App.tsx web/src/lib/api.ts web/src/lib/fleet.ts \
  web/src/lib/fleet.test.ts web/src/pages/FleetPage.tsx \
  web/src/pages/FleetAgentPage.tsx web/src/pages/FleetBuilderPage.tsx \
  web/src/pages/FleetCredentialsPage.tsx web/src/pages/FleetImportPage.tsx
git commit -m "feat: add fleet console dashboard"
```

---

### Task 3: Validate the Compose Security Model

**Files:**
- Create/modify: `deploy/fleet/docker-compose.fleet.yml`
- Create/modify: `deploy/fleet/README.md`
- Modify: `tests/hermes_cli/test_fleet_compose.py`

**Interfaces:**
- Consumes: Supervisor module from Task 1 and dashboard socket environment from Task 1.
- Produces: a Compose override where only `fleet-supervisor` owns `/var/run/docker.sock` and both services share `fleet-runtime`.

- [ ] **Step 1: Add merged-configuration invariants**

Extend `tests/hermes_cli/test_fleet_compose.py` with:

```python
def test_fleet_services_share_only_the_runtime_socket_volume():
    compose = _compose()
    supervisor = compose["services"]["fleet-supervisor"]
    dashboard = compose["services"]["hermes"]

    assert "fleet-runtime:/run/hermes-fleet" in supervisor["volumes"]
    assert "fleet-runtime:/run/hermes-fleet" in dashboard["volumes"]
    assert "/var/run/docker.sock:/var/run/docker.sock" in supervisor["volumes"]
    assert all("docker.sock" not in volume for volume in dashboard["volumes"])
    assert "${HOME}/.codex:/shared-codex:ro" in supervisor["volumes"]
```

- [ ] **Step 2: Run the static tests**

```bash
.venv-fleet/bin/python -m pytest -q tests/hermes_cli/test_fleet_compose.py
```

Expected: PASS. If a new assertion fails, correct the Compose override rather
than weakening the assertion.

- [ ] **Step 3: Render the real merged Compose model**

```bash
docker compose \
  -f /home/hermes/ai-agents/docker-compose.yml \
  -f deploy/fleet/docker-compose.fleet.yml \
  config --quiet
docker compose \
  -f /home/hermes/ai-agents/docker-compose.yml \
  -f deploy/fleet/docker-compose.fleet.yml \
  config > /tmp/hermes-fleet-merged-compose.yml
```

Expected: `config --quiet` exits 0. Inspect the rendered file:

```bash
rg -n 'docker.sock|supervisor.sock|shared-codex|127\\.0\\.0\\.1' \
  /tmp/hermes-fleet-merged-compose.yml
```

Expected: the Docker socket appears only under `fleet-supervisor`,
`shared-codex` is read-only, and the existing dashboard bind remains
localhost-only.

- [ ] **Step 4: Commit deployment configuration**

```bash
git add deploy/fleet tests/hermes_cli/test_fleet_compose.py
git commit -m "deploy: isolate fleet supervisor docker access"
```

---

### Task 4: Add a Docker-Gated Integration Test with Protected-Container Guards

**Files:**
- Create: `tests/hermes_cli/test_fleet_docker_integration.py`
- Modify only for an observed integration defect: `hermes_cli/fleet/docker_backend.py`
- Modify only for an observed integration defect: `hermes_cli/fleet/manager.py`

**Interfaces:**
- Consumes: `FleetManager(root, docker, telegram_validator)`,
  `DockerEngineBackend(image, network, host_fleet_root, local_fleet_root,
  shared_mounts)`, `AgentManifest`, and Fleet ownership labels.
- Produces: opt-in pytest marker `fleet_docker`; test agent IDs beginning
  `fleet-e2e-` and container names beginning `hermes-fleet-e2e-`; a guaranteed
  before/after snapshot of protected containers.

- [ ] **Step 1: Register the integration marker**

Add to `[tool.pytest.ini_options]` in `pyproject.toml`:

```toml
markers = [
  "fleet_docker: isolated Fleet Docker integration; requires HERMES_RUN_FLEET_DOCKER=1",
]
```

- [ ] **Step 2: Write the protected snapshot and cleanup fixtures**

Create `tests/hermes_cli/test_fleet_docker_integration.py` with:

```python
from __future__ import annotations

import os
import subprocess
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
    yield manager, agent_id
    subprocess.run(
        ["docker", "rm", "-f", f"hermes-{agent_id}"],
        check=False,
        capture_output=True,
        text=True,
    )
```

Expected: the fixture removes only the exact `hermes-fleet-e2e-*` name derived
from the current randomized agent ID and compares both protected container ID
and status after every test.

- [ ] **Step 3: Write the lifecycle, quarantine, restore, and redaction test**

Append:

```python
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
```

- [ ] **Step 4: Verify the opt-in guard before using Docker**

Run:

```bash
.venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_docker_integration.py
```

Expected: one skipped test and no `hermes-fleet-e2e-*` container.

- [ ] **Step 5: Build the test image without changing existing containers**

```bash
docker build \
  -t ai-agents/hermes:fleet-e2e \
  /home/hermes/worktrees/hermes-fleet-console
```

Expected: image build succeeds. Do not run `docker compose up` against the
existing `hermes` service.

- [ ] **Step 6: Run the isolated Docker test**

```bash
HERMES_RUN_FLEET_DOCKER=1 \
HERMES_FLEET_E2E_IMAGE=ai-agents/hermes:fleet-e2e \
.venv-fleet/bin/python -m pytest -q -s \
  tests/hermes_cli/test_fleet_docker_integration.py
```

Expected: PASS; no container named `hermes-fleet-e2e-*` remains; protected
snapshots match.

- [ ] **Step 7: Fix integration defects with one red-green cycle each**

For each failure, retain the failing assertion, rerun only the integration test
to confirm failure, change only `manager.py` or `docker_backend.py` at the
boundary that produced the incorrect Docker request/state transition, then
repeat Step 6. Never add a cleanup command that matches names without the
`hermes-fleet-e2e-` prefix.

- [ ] **Step 8: Commit the integration guard**

```bash
git add pyproject.toml tests/hermes_cli/test_fleet_docker_integration.py \
  hermes_cli/fleet/manager.py hermes_cli/fleet/docker_backend.py
git commit -m "test: verify isolated fleet docker lifecycle"
```

---

### Task 5: Start the Isolated Supervisor and Verify Its Runtime Boundary

**Files:**
- Modify only for an observed runtime defect: `hermes_cli/fleet/supervisor.py`
- Modify only for an observed runtime defect: `deploy/fleet/docker-compose.fleet.yml`
- Test: `tests/hermes_cli/test_fleet_supervisor.py`

**Interfaces:**
- Consumes: image `ai-agents/hermes:fleet-e2e`, Unix socket
  `/run/hermes-fleet/supervisor.sock`, Docker socket mounted only into the test
  Supervisor.
- Produces: successful `/health` and `/host` responses through the Unix socket.

- [ ] **Step 1: Capture protected state**

```bash
docker inspect --format '{{.Name}} {{.Id}} {{.State.Status}}' \
  hermes hermes-localbot | tee /tmp/fleet-protected-before.txt
```

Expected: one line per existing protected container. If either container is
absent, record the 404 as its baseline rather than creating it.

- [ ] **Step 2: Start a uniquely named Supervisor container only**

```bash
docker run -d --rm \
  --name fleet-e2e-supervisor \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v /tmp/fleet-e2e-state:/fleet \
  -v /tmp/fleet-e2e-runtime:/run/hermes-fleet \
  -e HERMES_FLEET_ROOT=/fleet \
  -e HERMES_FLEET_HOST_ROOT=/tmp/fleet-e2e-state \
  -e HERMES_FLEET_SOCKET=/run/hermes-fleet/supervisor.sock \
  -e HERMES_FLEET_AGENT_IMAGE=ai-agents/hermes:fleet-e2e \
  -e HERMES_FLEET_NETWORK=bridge \
  ai-agents/hermes:fleet-e2e \
  /opt/hermes/.venv/bin/python -m hermes_cli.fleet.supervisor
```

Expected: only `fleet-e2e-supervisor` starts.

- [ ] **Step 3: Query health and capacity through the Unix socket**

```bash
docker exec fleet-e2e-supervisor \
  curl --fail --unix-socket /run/hermes-fleet/supervisor.sock \
  http://localhost/health
docker exec fleet-e2e-supervisor \
  curl --fail --unix-socket /run/hermes-fleet/supervisor.sock \
  http://localhost/host
```

Expected: health returns only stable status fields and no environment or
credential values; host returns CPU, memory, and disk capacity fields.

- [ ] **Step 4: Stop only the test Supervisor and compare protected state**

```bash
docker stop fleet-e2e-supervisor
docker inspect --format '{{.Name}} {{.Id}} {{.State.Status}}' \
  hermes hermes-localbot | tee /tmp/fleet-protected-after.txt
diff -u /tmp/fleet-protected-before.txt /tmp/fleet-protected-after.txt
```

Expected: `diff` exits 0.

- [ ] **Step 5: If runtime behavior fails, add a focused test first**

For environment leakage, add to
`tests/hermes_cli/test_fleet_supervisor.py`:

```python
def test_supervisor_health_does_not_expose_environment(client, monkeypatch):
    monkeypatch.setenv("FLEET_E2E_SENTINEL", "must-not-escape")
    response = client.get("/health")
    assert response.status_code == 200
    assert "must-not-escape" not in response.text
    assert "FLEET_E2E_SENTINEL" not in response.text
```

Run the test to confirm failure, make the minimal correction in
`supervisor.py`, rerun it, and repeat Steps 2–4.

- [ ] **Step 6: Commit any Supervisor runtime correction**

If no correction was required, do not create an empty commit. Otherwise:

```bash
git add hermes_cli/fleet/supervisor.py \
  tests/hermes_cli/test_fleet_supervisor.py \
  deploy/fleet/docker-compose.fleet.yml
git commit -m "fix: harden fleet supervisor runtime boundary"
```

---

### Task 6: Final Verification and Evidence Report

**Files:**
- Modify: `deploy/fleet/README.md`

**Interfaces:**
- Consumes: all prior task deliverables.
- Produces: a reproducible verification section and final clean-resource evidence.

- [ ] **Step 1: Run the complete focused Python verification**

```bash
.venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_api.py \
  tests/hermes_cli/test_fleet_compose.py \
  tests/hermes_cli/test_fleet_core.py \
  tests/hermes_cli/test_fleet_docker_backend.py \
  tests/hermes_cli/test_fleet_supervisor.py \
  tests/hermes_cli/test_dashboard_admin_endpoints.py
```

Expected: all focused non-Docker tests pass.

- [ ] **Step 2: Run complete frontend verification**

```bash
docker run --rm -v "$PWD/web:/app" -w /app node:22-bookworm \
  sh -lc 'npm ci && npm test && npm run typecheck && npm run build'
```

Expected: tests, type checking, and production build all exit 0.

- [ ] **Step 3: Repeat Compose and Docker verification**

Run Task 3 Step 3, Task 4 Step 6, and Task 5 Steps 1–4.

Expected: each command exits 0 and protected container snapshots match.

- [ ] **Step 4: Verify no test resources or sentinels remain**

```bash
docker ps -a --format '{{.Names}}' | rg '^(hermes-)?fleet-e2e-' && exit 1 || true
rg -n 'secret-fleet-e2e-|must-not-escape' \
  /tmp/fleet-e2e-state /tmp/fleet-e2e-runtime 2>/dev/null && exit 1 || true
```

Expected: neither command finds a match.

- [ ] **Step 5: Document the reproducible commands**

Add a `Validation` section to `deploy/fleet/README.md` containing the focused
pytest command, the Node-container verification command, `docker compose
config --quiet`, the explicit opt-in variables for the Docker test, and the
warning that production containers must not be passed to the E2E commands.

- [ ] **Step 6: Commit documentation and run diff checks**

```bash
git add deploy/fleet/README.md
git commit -m "docs: add fleet console validation workflow"
git diff --check HEAD~5..HEAD
git status --short --branch
```

Expected: no whitespace errors. Only intentional pre-existing user changes, if
any, remain uncommitted.
