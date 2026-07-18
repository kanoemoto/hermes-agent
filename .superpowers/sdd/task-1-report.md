# Task 1 Report: Backend Baseline

## Status

DONE_WITH_CONCERNS

The required isolated Python environment was established and restored to its
original AnyIO 4.14.2 resolution. The focused backend suite passes outside the
managed filesystem sandbox: **92 passed**.
The apparent Starlette/FastAPI `TestClient` hang was not a Fleet or dependency
failure. The sandbox rejects the Unix-socket write used by asyncio's
cross-thread wakeup mechanism, leaving AnyIO's blocking portal asleep.

## Environment

- Worktree: `/home/hermes/worktrees/hermes-fleet-console`
- Branch: `feature/hermes-fleet-console`
- Required command path: `.venv-fleet/bin/python`
- Python: `Python 3.13.5`
- pytest: `pytest 9.0.2`
- Installed web stack:
  - FastAPI 0.133.1
  - Starlette 1.0.1
  - AnyIO 4.14.2
  - HTTPX 0.28.1

`python3 -m venv .venv-fleet` initially failed because the system Python lacks
`ensurepip` and `python3.13-venv` is not installed. Attempts to install the OS
package failed because the execution environment cannot acquire apt's lock and
sudo requires an unavailable password. I bootstrapped the isolated environment
from the local pure-Python pip 24.0 wheel, then successfully upgraded pip and
installed `-e '.[dev,web]'` with approved network access. This did not touch
the existing broken `.venv`.

The first editable install attempt found an existing generated
`hermes_agent.egg-info` owned by `nobody:nogroup`, which pip could not update.
It was preserved as `hermes_agent.egg-info.task1-backup` in the worktree, and
pip generated fresh writable editable metadata.

## Existing Work Preserved

The branch was already dirty before Task 1 began. It contained Fleet backend,
dashboard, frontend, and deployment changes belonging to the broader effort.
No existing source or test changes were overwritten, and no frontend or
deployment file was staged or committed.

## Commands and Results

### Environment creation

```text
$ python3 -m venv .venv-fleet
The virtual environment was not created successfully because ensurepip is not
available.
...
Failing command:
/home/hermes/worktrees/hermes-fleet-console/.venv-fleet/bin/python3
```

```text
$ apt-get update && apt-get install -y python3.13-venv
E: Could not open lock file /var/lib/apt/lists/lock - open (13: Permission denied)
```

```text
$ sudo apt-get update && sudo apt-get install -y python3.13-venv
sudo: a terminal is required to read the password
sudo: a password is required
```

Local pip bootstrap:

```text
$ PYTHONPATH=/home/hermes/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/lib/python3.11/ensurepip/_bundled/pip-24.0-py3-none-any.whl \
  .venv-fleet/bin/python -m pip install --no-index \
  /home/hermes/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/lib/python3.11/ensurepip/_bundled/pip-24.0-py3-none-any.whl
Successfully installed pip-24.0
```

```text
$ .venv-fleet/bin/python -m pip install --upgrade pip
Successfully installed pip-26.1.2
```

First editable install:

```text
$ .venv-fleet/bin/python -m pip install -e '.[dev,web]'
error: Cannot update time stamp of directory 'hermes_agent.egg-info'
```

After preserving the unwritable generated directory:

```text
$ .venv-fleet/bin/python -m pip install -e '.[dev,web]'
Successfully built hermes-agent
Successfully installed ... pytest-9.0.2 ... fastapi-0.133.1 ...
starlette-1.0.1 ... hermes-agent-0.17.0
```

Version verification:

```text
$ .venv-fleet/bin/python --version
Python 3.13.5
$ .venv-fleet/bin/python -m pytest --version
pytest 9.0.2
```

### Focused suite

Exact required command:

```text
$ .venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_api.py \
  tests/hermes_cli/test_fleet_core.py \
  tests/hermes_cli/test_fleet_docker_backend.py \
  tests/hermes_cli/test_fleet_supervisor.py \
  tests/hermes_cli/test_dashboard_admin_endpoints.py
```

Inside the managed sandbox, this produced no output after three minutes and
was interrupted with exit code 130.

Verbose isolation:

```text
$ .venv-fleet/bin/python -m pytest -vv -s \
  tests/hermes_cli/test_fleet_api.py
collected 7 items
tests/hermes_cli/test_fleet_api.py::test_list_agents_returns_fleet_summary
```

Result: hung on the first request for more than 30 seconds; interrupted.

The repository `AGENTS.md` mentions a subprocess isolation plugin and
`--no-isolate`, but this branch has no `tests/_isolate_plugin.py`, and pytest
reports:

```text
error: unrecognized arguments: --no-isolate
```

Faulthandler run:

```text
$ .venv-fleet/bin/python -m pytest -vv -s \
  -o faulthandler_timeout=5 \
  tests/hermes_cli/test_fleet_api.py::test_list_agents_returns_fleet_summary
```

After five seconds, the dump showed:

- the TestClient portal thread idle in
  `asyncio.base_events._run_once -> selectors.select`;
- the main thread blocked in
  `anyio.from_thread.start_task_soon -> starlette.testclient.handle_request`;
- no Fleet route, supervisor client, or fake request implementation frame was
  executing.

### Minimal reproduction

A bare FastAPI app with one async route also hangs:

```python
from fastapi import FastAPI
from fastapi.testclient import TestClient

app = FastAPI()

@app.get("/")
async def root():
    return {"ok": True}

TestClient(app).get("/")
```

The context-manager form (`with TestClient(app) as client`) hangs as well.
Changing the Fleet dependency override from a synchronous lambda to an async
function did not change the result.

## Root Cause

The managed sandbox blocks the Unix-domain socket write that asyncio uses to
wake an event loop from another thread. A direct minimal reproduction using
`socket.socketpair()`, a selector in a worker thread, and `send()` in the main
thread failed at the boundary with:

```text
select
Traceback (most recent call last):
  File "<stdin>", line 4, in <module>
PermissionError: [Errno 1] Operation not permitted
```

A plain `threading.Thread` completed, and `asyncio.run()` completed both in
the main thread and in a worker thread. In contrast,
`asyncio.call_soon_threadsafe()` could not wake a worker-thread event loop,
and a plain AnyIO `start_blocking_portal()` entered but hung during its
cross-thread call/exit. This exactly matches the TestClient stack: the portal
thread waits in `selectors.select`, while the caller waits for the portal.

The repository lock resolves AnyIO 4.12.1 while the editable pip install had
resolved 4.14.2. Downgrading only AnyIO in `.venv-fleet` to 4.12.1 did **not**
change the minimal hang, disproving a framework-version incompatibility as
the cause.

Running the required suite outside that sandbox boundary, using the same
worktree and isolated Python, succeeded:

```text
$ .venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_api.py \
  tests/hermes_cli/test_fleet_core.py \
  tests/hermes_cli/test_fleet_docker_backend.py \
  tests/hermes_cli/test_fleet_supervisor.py \
  tests/hermes_cli/test_dashboard_admin_endpoints.py
........................................................................ [ 78%]
....................                                                     [100%]
92 passed, 1 warning in 5.02s
```

The sole warning was a pre-existing permissions issue preventing pytest from
writing `.pytest_cache`; it did not affect collection or execution. There
were no Fleet product failures, so no assertion or production correction was
required.

## Files Changed by This Task

- Added this report:
  `.superpowers/sdd/task-1-report.md`
- Created ignored local environment `.venv-fleet/`
- Preserved generated metadata as
  `hermes_agent.egg-info.task1-backup`

No production file or test file was edited during runtime diagnosis.

## Commits

Task 1 backend commit:

```text
85d7eeb feat: add hardened fleet supervisor backend
```

## Concerns / Required Follow-up

1. Resolve or explicitly account for the stale `nobody:nogroup` generated
   egg-info backup before final branch cleanup.
2. The follow-up API redaction regressions require FastAPI `TestClient`
   outside the managed sandbox. The bounded escalated run was aborted before
   returning a result, so those three tests remain pending external validation.

## Final Verification

```text
$ .venv-fleet/bin/python -m pip install 'anyio==4.14.2'
Successfully installed anyio-4.14.2

$ .venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_api.py \
  tests/hermes_cli/test_fleet_core.py \
  tests/hermes_cli/test_fleet_docker_backend.py \
  tests/hermes_cli/test_fleet_supervisor.py \
  tests/hermes_cli/test_dashboard_admin_endpoints.py
........................................................................ [ 78%]
....................                                                     [100%]
92 passed, 1 warning in 4.91s
```

## Reviewer Follow-up

Implemented failure-atomic restore, adoption rollback using a temporary
container rename, container cleanup after a final create manifest-write
failure, and recursive submitted-secret redaction for successful and error
Supervisor payloads.

Commit:

```text
bb400ec fix: make fleet operations failure atomic
```

Verification:

```text
$ .venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_core.py \
  tests/hermes_cli/test_fleet_docker_backend.py
................                                                         [100%]
16 passed, 1 warning in 0.49s
```

The warning is the previously documented `.pytest_cache` permissions warning.

```text
$ timeout 60s .venv-fleet/bin/python -m pytest -vv \
  tests/hermes_cli/test_fleet_api.py::test_create_agent_forwards_secret_once_without_echoing_it \
  tests/hermes_cli/test_fleet_api.py::test_shared_credential_secret_is_not_echoed \
  tests/hermes_cli/test_fleet_api.py::test_supervisor_error_detail_does_not_echo_create_secret
```

Result: the escalated command was aborted before it returned output; API
validation is pending. A subsequent `py_compile` check was also inconclusive
because the existing source `__pycache__` directory is not writable.

## Second Reviewer Follow-up

Closed the remaining rollback gaps:

- partial Docker create/start failures are detected through Fleet ownership
  labels and cleaned up;
- adoption persists the managed manifest before deleting the original backup;
- manifest persistence and backup-removal failures roll back to the original
  service and discovered manifest while the backup still exists;
- a post-removal Docker error preserves the managed service and manifest when
  the original backup is already gone.

Commit:

```text
37035a7 fix: close fleet rollback gaps
```

Fresh verification:

```text
$ .venv-fleet/bin/python -m pytest -q \
  tests/hermes_cli/test_fleet_core.py \
  tests/hermes_cli/test_fleet_docker_backend.py
...................                                                      [100%]
19 passed, 1 warning in 0.55s
```

```text
$ timeout --signal=KILL 30s .venv-fleet/bin/python -m pytest -vv -s \
  tests/hermes_cli/test_fleet_api.py::test_create_agent_forwards_secret_once_without_echoing_it \
  tests/hermes_cli/test_fleet_api.py::test_shared_credential_secret_is_not_echoed \
  tests/hermes_cli/test_fleet_api.py::test_supervisor_error_detail_does_not_echo_create_secret
...
tests/hermes_cli/test_fleet_api.py::test_create_agent_forwards_secret_once_without_echoing_it PASSED
tests/hermes_cli/test_fleet_api.py::test_shared_credential_secret_is_not_echoed PASSED
tests/hermes_cli/test_fleet_api.py::test_supervisor_error_detail_does_not_echo_create_secret PASSED
3 passed, 1 warning in 0.60s
```

Both warnings are the previously documented inability to write
`.pytest_cache`; collection and execution completed successfully.

## Critical Restore Ownership Follow-up

Restore failure cleanup now removes a same-name container only when it has
both the Fleet ownership label and the exact agent-id label from the
quarantined manifest. The ownership predicate is shared by create, adopt,
restore, and lifecycle ownership checks.

Commit:

```text
7ea78a6 fix: guard restore cleanup by fleet ownership
```

Fresh verification:

```text
$ .venv-fleet/bin/python -m pytest -q tests/hermes_cli/test_fleet_core.py
..................                                                       [100%]
18 passed, 1 warning in 0.42s
```

The warning is the previously documented `.pytest_cache` permissions warning.
