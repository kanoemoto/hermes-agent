# Fleet Console Documentation Consolidation Design

## Objective

Make the Fleet Console documentation accurately describe the merged and
verified state while establishing one authoritative current-status document.

## Source of Truth

`.superpowers/sdd/final-fixes-report.md` becomes the single current-status
source of truth. It will contain:

- the delivered architecture and security boundaries;
- the local merge commit and upstream publication status;
- fresh backend, frontend, Compose, image-build, and Docker E2E evidence;
- protected-container and cleanup evidence;
- the temporary preview environment and its distinction from production;
- known warnings, limitations, and reproducible verification commands; and
- links to the design, implementation plan, deployment guide, and historical
  Task 1 report.

The original stabilization design remains the requirements record. The Task 1
report remains historical execution evidence and will be labeled accordingly;
neither document represents current completion status.

## Plan and Deployment Documentation

The stabilization plan will link to the final report and mark completed steps
as complete. Conditional steps that were not required because no corresponding
failure occurred will be marked complete with a short note rather than left
ambiguous.

The deployment README will stop depending on the removed worktree-local
`.venv-fleet`. Verification commands will use reproducible containers and the
merged repository source. Production image tag examples will remain distinct
from the dedicated E2E image tag.

## Runtime Status

The report will describe `http://127.0.0.1:9120/fleet` as a temporary,
isolated preview:

- it is not a production deployment;
- it uses dedicated preview containers and volumes;
- it does not replace or recreate `hermes` or `hermes-localbot`; and
- its lifecycle is operational state, not a permanent implementation
  guarantee.

## Accuracy Rules

- Do not claim the local merge is published: `main` contains merge commit
  `8a0a733ba`, while `origin/main` remains behind until a later push.
- Separate fresh final verification from intermediate reviewer-wave evidence.
- Preserve the pytest temporary-directory cleanup warning as a known,
  non-failing limitation.
- Record exact protected container IDs only as verification evidence, not as
  configuration.
- Avoid presenting generated development environments or deleted worktrees as
  currently available.

## Validation

After editing:

1. Scan the authoritative report, plan, README, and historical report for
   contradictory status statements.
2. Confirm every plan checkbox has an explicit final state.
3. Confirm commands reference existing repository paths or self-contained
   containers.
4. Confirm preview and production image tags are not conflated.
5. Run `git diff --check`.
