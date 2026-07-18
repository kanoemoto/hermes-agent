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

## Gateway readiness gate

The Docker integration polls every 250 ms for at most 20 seconds, requires the
exact randomized container to remain running, and requires process args to
contain `gateway run`. Teardown asserts exact container absence.

A fresh E2E image built successfully. The first run remained `running` by
inspect, but `docker top <exact> -eo args` returned empty output through the
bounded timeout. Exact cleanup succeeded; the E2E name query was empty.
Protected IDs/statuses remained:

```text
hermes da9ef0dee97d7df3efbad5910367bab4c5490935e22e6518838ecb67ca4c756d running
hermes-localbot d0dbd60b433c2c076da68230a06479fbf338ab32854052b28829692560ed7712 running
```

The parent runner owns follow-up readiness diagnosis and rerun.

## Helper image runtime semantics

The maintenance helper now overrides the image with exact entrypoint
`["/bin/rm"]` and command `["-f", "--", "/data/.codex/auth.json"]`. Its
validated source uses a structured Docker bind mount targeting `/data` with
`ReadOnly: false`; there is no `User`, environment, caller command, network,
restart, or extra capability surface. When primary work and cleanup both fail,
an `ExceptionGroup` retains the original HTTP failure plus a path/secret-free
cleanup error.

Fresh bounded units:

```text
$ .venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_docker_backend.py \
  tests/hermes_cli/test_fleet_core.py
39 passed, 1 warning in 0.71s
```

Real isolated Docker evidence used `ai-agents/hermes:fleet-e2e`, a randomized
stopped `fleet-e2e-helper-target-*`, and a `mktemp` bind owned by host UID
1000. The backend helper deleted the mode-0600 sentinel auth file, the target
status remained exactly `created`, the exact helper-name query was empty, and
the target and temporary directory were removed. No production container was
addressed.

## Final API fixture alignment

The two create-agent secret-redaction API fixtures now include the required
supported runtime selection (`openrouter` / `openai/gpt-5-mini`). Their prior
422 responses were request-validation failures caused solely by the stale
payload shape. The exact external TestClient rerun was interrupted; the parent
runner owns the final external focused-suite evidence.

## Shared-bind absence rollback helper

Adoption and rotation continue to snapshot and roll back shared-bind mutation;
the original data is not described as untouched. Prior absence is restored by
a daemon-side ephemeral helper whose API accepts only the validated data host
path and agent ID. It mounts exactly that directory at `/data`, uses network
`none`, restart `no`, Fleet maintenance labels, a collision-resistant exact
name, and fixed argv `rm -f -- /data/.codex/auth.json`. It waits synchronously
with a bounded timeout, checks the exit code, and removes the exact helper in
`finally`. The former generic exec deletion path was removed.

Manager call sites re-inspect and revalidate the current `/opt/data` bind
against the manifest immediately before invoking the helper. Focused tests
cover helper payload/lifecycle/cleanup, unsafe source rejection, adoption
failure with prior absence, and rotation failure with prior absence.

```text
$ .venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_docker_backend.py \
  tests/hermes_cli/test_fleet_core.py
38 passed, 1 warning in 0.64s

$ git diff --check
exit 0
```

## Strict tar and full rollback follow-up

Archive parsing now accepts only ordinary uncompressed tar (`r:`), parses
`Content-Length` defensively, and iterates no more than two headers before
rejecting extra members. Compressed input, malformed tar, oversized streamed
input, oversized members, and non-regular or unexpected paths fail closed.

A fixed-path Docker exec deletion contract permits rollback of a newly-created
`/opt/data/.codex/auth.json` without accepting caller-selected commands or
paths. Adoption restores prior bytes or absence after any later failure.
Rotation snapshots runtime, global, and private state; on runtime, global, or
private failure it restores prior bytes or deletes newly-created runtime/files
before re-raising.

Fresh bounded evidence:

```text
$ .venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_docker_backend.py \
  tests/hermes_cli/test_fleet_core.py
37 passed, 1 warning in 0.72s

$ git diff --check
exit 0
```

The warning is the pre-existing unwritable pytest cache. Host `npm` is absent,
so frontend typecheck/build requires the documented Node container. The
FastAPI TestClient suite still requires execution outside the managed sandbox;
the escalated attempt was interrupted. No Docker image was rebuilt and no
production or E2E container was touched.

## Remaining Important findings wave

- Adoption re-inspects and revalidates `/opt/data` immediately before rename
  and requires equality with the discovered manifest path.
- Imported provider/model and Codex auth are read through Docker's bounded
  archive API, never browser input or direct arbitrary host-path access.
- Creation seeds every configured shared provider key and Codex auth before
  Docker create; the unimplemented override policy was removed.
- Supervisor Compose no longer overrides `user` or `entrypoint`, allowing
  `/init` to perform UID/GID preflight before the wrapper launches Python.

Fresh bounded evidence:

```text
$ .venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_core.py \
  tests/hermes_cli/test_fleet_docker_backend.py \
  tests/hermes_cli/test_fleet_compose.py
31 passed, 1 warning in 0.68s

$ PYTHONDONTWRITEBYTECODE=1 .venv-fleet/bin/python -c \
  'import hermes_cli.fleet.docker_backend, hermes_cli.fleet.manager, hermes_cli.fleet.models'
exit 0

$ git diff --check
exit 0
```

Docker E2E, full TestClient, and frontend Node-container gates remain pending.

## Archive and external Codex hardening

Docker archive reads now reject a declared or streamed archive above 1 MiB,
members above 256 KiB, multiple/unexpected paths, links, directories, and
decompression expansion beyond the member cap. Docker writes are restricted
to a bounded regular `auth.json` archive at `/opt/data/.codex`.

Shared Codex adoption writes the current private shared auth into the renamed,
authorized source container before starting the replacement gateway. Later
rotation updates only label-verified managed external runtimes, rolls back
previous runtime writes on failure where prior content exists, and commits
Fleet private/global copies only after runtime writes succeed. Ordinary
Fleet-owned data remains updated through its private bind and is not sent
through Docker archive writes.

`/opt/data` bind sources are canonicalized and symlink-checked when visible,
but existence cannot be required: Docker reports paths in the daemon host
namespace, while the isolated Supervisor intentionally does not mount
arbitrary host data trees. Requiring `Path.exists()` inside the Supervisor
would reject valid daemon-host binds and weaken the isolation boundary.

Fresh bounded evidence:

```text
$ .venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_docker_backend.py \
  tests/hermes_cli/test_fleet_core.py
33 passed, 1 warning in 0.64s

$ PYTHONDONTWRITEBYTECODE=1 .venv-fleet/bin/python -c \
  'import hermes_cli.fleet.docker_backend, hermes_cli.fleet.manager'
exit 0

$ git diff --check
exit 0
```
