# Brain-Agent Dual Runtime Governance Design

## Objective

Make the two running Hermes containers follow one explicit knowledge-management
model:

- the primary `hermes` container is the sole brain-agent Wiki manager and Git
  writer;
- `hermes-localbot` and every non-primary agent submit brain-agent writes
  through a shared inbox;
- both containers can read brain-agent context;
- the personal Obsidian vault remains separate from the governed LLM Wiki; and
- the migration finishes with sequential container recreation, obsolete-cache
  cleanup, and end-to-end verification.

## Knowledge Stores

### Governed LLM Wiki: `/brain-agent`

`/brain-agent` is the organization-style, schema-governed LLM Wiki. It uses:

- `AGENTS.md` and `CLAUDE.md`;
- the Save Filter and promotion rules;
- immutable `AI-Sessions/raw/` versus curated `AI-Sessions/wiki/`;
- `index.md`, append-only `log.md`, and Obsidian wikilinks; and
- an explicit pull/rebase, commit, and push workflow.

Only the primary Hermes container may modify this tree or use its Git
credentials.

### Personal Obsidian Vault: `/vault`

`/vault` is for personal notes, research, learning records, ideas, and drafts.
It retains the existing folder scheme such as `60_Research/` and does not
inherit brain-agent's Save Filter, index/log, promotion, or Git workflow.

Both containers may keep read-write access to `/vault`. The agent must report
personal-vault writes with a `personal-vault:` label and the absolute path.

No content moves automatically between the stores. Promotion from `/vault` to
brain-agent requires an explicit user request and becomes a brain-agent inbox
ingest request.

## Roles

### Primary `hermes`

The primary container is the sole brain-agent manager:

- reads and classifies shared inbox requests;
- applies the schema and Save Filter;
- updates Wiki pages, `index.md`, and `log.md`;
- stages only intended files;
- pulls/rebases, commits with the vault policy identity, and pushes;
- moves successful requests to `done/`;
- preserves failed requests in `failed/` with a secret-free failure summary;
- performs lint, consistency, and lifecycle management; and
- supports an explicit manual “process inbox” command.

The primary retains `/brain-agent:rw` and the read-only deploy-key mount.

### Non-primary agents

`hermes-localbot` and future non-primary agents:

- read brain-agent through `/brain-agent:ro`;
- never modify Wiki files or invoke Git against brain-agent;
- submit `save` and `ingest` requests to the shared inbox;
- omit credentials, tokens, passwords, and personal data from requests; and
- use `/vault` only for explicitly personal notes and research.

The localbot receives no brain-agent deploy key and no brain-agent Git
allowlist.

## Shared Inbox

The host directory `${HOME}/.hermes/wiki-inbox` is mounted read-write at
`/opt/data/wiki-inbox` in both containers. It contains:

- `inbox/` for new immutable requests;
- `processing/` for atomically claimed work;
- `done/` for completed requests; and
- `failed/` for preserved failures.

Request names use a collision-resistant timestamp, agent identity, and random
suffix. Frontmatter includes `command`, `source_agent`, `reply_to`, and
`created`; it never includes secrets.

The manager claims a request with a same-filesystem atomic rename from
`inbox/` to `processing/`. A manager lock prevents cron and manual processing
from running concurrently.

## Automatic Processing

The primary Hermes built-in cron runs every three minutes. The job:

1. checks the shared inbox;
2. exits silently when empty;
3. claims at most one request;
4. runs the brain-agent manager skill with `/brain-agent` as workdir;
5. applies schema-first processing and commits/pushes successful changes; and
6. records the final queue state.

Manual processing uses the same claim and lock path. There is one writer and
one queue-consumer contract even when cron and a user command overlap.

The obsolete host Codex watcher decision is superseded. No host watcher service
will be installed or started.

## Skill and Routing Rules

The primary receives a dedicated `brain-agent-manager` skill. The localbot
receives a `brain-agent-inbox` skill. Both receive an explicit vault-routing
skill or equivalent routing section that distinguishes:

- `brain-agent`, `llm wiki`, `위키에 저장`, `결정 기록`, `save`, `ingest`,
  `reference`, and `lint` → `/brain-agent` workflow;
- `개인 메모`, `연구 노트`, `학습 기록`, `일반 볼트`, and `옵시디언 노트`
  → `/vault`; and
- ambiguous writes → ask which vault before writing.

The generic bundled `llm-wiki` skill must not initialize or manage a second
Wiki when the request refers to brain-agent. Dedicated skills take precedence.

## Configuration Changes

The host Compose model will:

- retain `/brain-agent:rw` and the deploy key only for `hermes`;
- retain `/brain-agent:ro` for `hermes-localbot`;
- mount the shared inbox into both containers;
- keep `/vault:rw` for both containers; and
- document the role split inline.

Primary config keeps only the Git commands required by the manager. Localbot
config keeps an empty brain-agent Git allowlist.

Obsidian decision documents will supersede the former “host Codex watcher is
the writer” decision and record this primary-manager model.

## Cache and Obsolete-State Cleanup

Cleanup is bounded to state made obsolete by this migration:

- remove the localbot's obsolete `brain-agent-read` skill after the inbox skill
  is installed and validated;
- remove stale copied skill caches for replaced brain-agent skills;
- clear Python bytecode, pytest caches, and frontend/Vite caches created by
  validation when they are not active runtime state;
- remove stale queue lock files only after proving no processor holds them; and
- remove test inbox requests and test Wiki artifacts created by the E2E run.

Do not clear model credentials, conversation history, user skills unrelated to
brain-agent, Docker build cache, named application data volumes, or the
personal vault.

## Migration Sequence

1. Snapshot both protected container IDs and states.
2. Back up the Compose file and affected skills/config files.
3. Implement and statically validate skills, routing, queue directories, cron,
   and Compose.
4. Recreate `hermes-localbot` only; verify read-only Wiki plus inbox submission.
5. Recreate primary `hermes` only; verify manager, Git, vault routing, and cron.
6. Run a localbot-to-primary end-to-end test.
7. Remove only obsolete caches and test artifacts.
8. Re-run the complete verification and document the result.

At no point are both production agent containers intentionally stopped
together.

## Failure Handling

- If localbot recreation fails, restore its prior Compose/config/skill state
  before touching primary Hermes.
- If primary recreation fails, restore its prior state while leaving the
  already-validated localbot running.
- Queue requests are never deleted on processing failure.
- Git conflicts abort the request, preserve it in `failed/`, and require manual
  review; there is no force-push.
- Secrets found in a request cause rejection and redacted failure reporting.

## Verification

Static verification:

- Compose renders successfully.
- Exactly one container has `/brain-agent:rw` and the deploy key.
- Both containers have `/brain-agent` read access and shared inbox write access.
- Localbot has no brain-agent Git allowlist.
- Skills describe the correct paths and roles without contradictory writer
  claims.

Runtime verification:

- protected containers are recreated sequentially and return to running state;
- both can read `index.md`;
- only primary can modify brain-agent and authenticate its Git remote;
- localbot direct Wiki writes fail while inbox writes succeed;
- `/vault` writes route to the personal vault and do not update Wiki index/log;
- a secret-free localbot test request is claimed by primary, classified,
  committed, pushed, and moved to `done/`;
- cron and manual processing cannot claim the same request;
- failure handling preserves a synthetic failed request; and
- no test queue item, Wiki artifact, stale container, or obsolete cache remains.

The final report records commands, commit IDs, container identities, queue
evidence, cleanup, warnings, and remaining limitations.
