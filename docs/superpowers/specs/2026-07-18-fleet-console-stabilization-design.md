# Hermes Fleet Console Stabilization Design

## Objective

Stabilize the existing Hermes Fleet Console implementation and prove it works
from its Python and React units through an isolated Docker integration run.
The validation must not stop, restart, adopt, delete, or recreate the existing
`hermes` and `hermes-localbot` containers.

This phase is complete when:

- Fleet backend unit and API tests pass.
- Fleet frontend tests, TypeScript checks, and the production build pass.
- the merged Docker Compose configuration passes validation and preserves the
  intended security boundaries;
- an isolated Supervisor responds to health and capacity requests;
- a test-only agent completes its supported lifecycle, quarantine, and restore
  checks; and
- the pre-existing agent container identities and states are unchanged after
  the run.

## Scope

### Included

- Repair or replace the unusable worktree-local development environment without
  overwriting user-owned environments.
- Run and stabilize the Fleet model, manager, Docker backend, Supervisor,
  dashboard API, and frontend tests.
- Run frontend type checking and a production build.
- Validate the Fleet Compose override merged with the existing host Compose
  file.
- Exercise an isolated Docker integration using unique project, container, and
  state-directory names.
- Add or strengthen regression tests before fixing defects found during
  validation.
- Remove only resources created by the isolated test run.

### Excluded

- Importing or adopting the existing `hermes` or `hermes-localbot` agents.
- Stopping, restarting, deleting, or recreating existing agent containers.
- Production deployment of the Fleet Console.
- UI redesign or unrelated feature development.
- Validation with a real Telegram bot token.

## Approach

Validation proceeds from the narrowest and fastest layer to the broadest:

1. Prepare worktree-scoped Python and Node tooling from the project's declared
   dependencies.
2. Run backend unit and API tests.
3. Run frontend tests, type checking, and production build.
4. Validate the merged Compose model statically.
5. Run the isolated Supervisor and test-only Docker lifecycle.
6. Verify secret handling, cleanup, and non-interference with existing agents.

This layered approach makes failures attributable to a specific boundary before
Docker integration adds more variables.

## Architecture and Boundaries

The dashboard FastAPI application exposes `/api/fleet/*` routes. Those routes
communicate with the Fleet Supervisor through its Unix socket. Only the
Supervisor receives the Docker socket. The browser and dashboard container
must never receive direct Docker access.

The integration run uses:

- a unique Docker Compose project name;
- a unique test-agent ID and container name;
- a temporary Fleet state root;
- a test-only data directory; and
- Fleet labels that cannot collide with existing containers.

The run captures the container ID and state of `hermes` and
`hermes-localbot` before starting. It compares them again after cleanup. A
difference is a failed validation, not an acceptable side effect.

## Credential and Secret Handling

Telegram tokens and provider credentials are write-only inputs:

- request models may accept them;
- API and Supervisor responses must not return them;
- application, Docker, and audit logs must not contain them; and
- shared credentials may be copied only to agents whose manifest selects the
  shared policy.

Telegram `getMe` behavior remains covered by an automated test with the network
call replaced. Docker integration does not use a production Telegram token and
does not broaden the Supervisor API to bypass production validation. The
test-only lifecycle may use a directly prepared manifest and container through
the existing internal manager/backend boundary.

## Error Handling and Safety Invariants

The following behavior is required:

- Unknown lifecycle actions are rejected before contacting the Supervisor.
- Containers without matching Fleet ownership labels cannot be mutated.
- Duplicate Telegram tokens are rejected.
- Unsupported providers, malformed manifests, and invalid mount paths fail
  without exposing secrets or environment details.
- Docker and Supervisor connection failures become bounded API errors.
- Delete quarantines agent state rather than irreversibly removing it.
- Restore recovers the same manifest and external data path.
- Cleanup targets only resources bearing the test run's unique identifiers.

If the integration run fails midway, cleanup still removes only its test
container, temporary state, and test Compose project. Existing agent resources
remain outside the cleanup selection.

## Validation Flow

### Backend

Run the focused Fleet tests for:

- request and manifest validation;
- create, list, inspect, lifecycle, delete, quarantine, and restore;
- credential distribution and redaction;
- existing-agent discovery and explicit adoption;
- Docker API request construction and label enforcement;
- dashboard-to-Supervisor API proxying; and
- Supervisor health response minimization.

When a failure represents a product defect, first add or tighten the smallest
test that demonstrates the expected contract, confirm it fails, then implement
the minimal correction.

### Frontend

Run the Fleet data-helper tests, the full TypeScript check, and the production
build. Confirm the registered routes cover:

- `/fleet`;
- `/fleet/new`;
- `/fleet/credentials`;
- `/fleet/import`; and
- `/fleet/:agentId`.

The checks must catch API/type drift between the frontend and Fleet response
models.

### Compose

Render the existing host Compose file with the Fleet override and assert:

- the dashboard remains bound to host localhost;
- only the Supervisor mounts the Docker socket;
- the dashboard reaches the Supervisor through the shared Unix-socket volume;
- any Codex credential source is read-only; and
- Fleet runtime and state paths are explicit.

### Docker Integration

Start only the isolated Supervisor resources needed by the test. Verify:

1. Supervisor health and host-capacity responses.
2. Test-agent container creation with fixed image, labels, limits, and allowed
   mounts.
3. Inspect, start, log-tail, stop, and restart behavior.
4. Mutation refusal when Fleet labels do not match.
5. Delete-to-quarantine and restore behavior.
6. Absence of injected secrets in responses, logs, and audit records.
7. Cleanup of the isolated resources.
8. Unchanged ID and state for `hermes` and `hermes-localbot`.

## Deliverables

- A reproducible worktree-local validation environment or documented command
  path that does not rely on the broken existing `.venv`.
- Passing backend and frontend verification.
- Passing Compose and isolated Docker integration checks.
- Regression tests and minimal fixes for defects discovered during validation.
- A final report listing commands run, results, remaining limitations, and
  confirmation that existing agents were untouched.

