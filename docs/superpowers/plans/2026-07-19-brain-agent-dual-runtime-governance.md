# Brain-Agent Dual Runtime Governance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make primary Hermes the sole brain-agent Wiki/Git manager while every non-primary agent submits writes through one shared inbox, with the personal Obsidian vault kept separate.

**Architecture:** Primary Hermes retains brain-agent RW and Git credentials and runs a three-minute manager cron. Localbot keeps brain-agent RO and writes only collision-resistant requests to the shared host inbox. Both retain personal-vault RW, with explicit routing rules preventing cross-vault contamination.

**Tech Stack:** Docker Compose, Hermes skills, Hermes cron, Bash/Git, Obsidian Markdown Wiki

## Global Constraints

- Never stop both production Hermes containers together.
- Only primary `hermes` receives `/brain-agent:rw` and its deploy key.
- `hermes-localbot` and future non-primary agents use `/brain-agent:ro`.
- Both containers mount `${HOME}/.hermes/wiki-inbox` at `/opt/data/wiki-inbox:rw`.
- Only primary Hermes may classify, edit, commit, pull/rebase, and push brain-agent.
- `/vault` is a personal research/learning vault and never inherits brain-agent schema automatically.
- Queue failures preserve the original request; no force-push or automatic conflict resolution.
- Do not delete credentials, session history, unrelated user skills, personal-vault content, application data volumes, or global Docker build cache.

---

### Task 1: Define Manager, Producer, and Vault-Routing Skills

**Files:**
- Create: `/home/hermes/ai-agents/skills/hermes/brain-agent-manager/SKILL.md`
- Create: `/home/hermes/ai-agents/skills/hermes/brain-agent-inbox/SKILL.md`
- Create: `/home/hermes/ai-agents/skills/hermes/vault-routing/SKILL.md`
- Install: `/home/hermes/.hermes/skills/brain-agent-manager/SKILL.md`
- Install: `/home/hermes/.hermes/skills/vault-routing/SKILL.md`
- Install: `/home/hermes/.hermes-localbot/skills/brain-agent-inbox/SKILL.md`
- Install: `/home/hermes/.hermes-localbot/skills/vault-routing/SKILL.md`

**Interfaces:**
- Consumes: brain-agent schema at `/brain-agent/AGENTS.md`; queue root `/opt/data/wiki-inbox`.
- Produces: primary-only `brain-agent-manager`; non-primary `brain-agent-inbox`; common `vault-routing`.

- [ ] **Step 1: Write the role-contract assertions**

Run:

```bash
test -f /home/hermes/ai-agents/skills/hermes/brain-agent-manager/SKILL.md
test -f /home/hermes/ai-agents/skills/hermes/brain-agent-inbox/SKILL.md
test -f /home/hermes/ai-agents/skills/hermes/vault-routing/SKILL.md
```

Expected before implementation: FAIL because the canonical skill files do not all exist.

- [ ] **Step 2: Write the canonical primary manager skill**

The skill must require:

```text
read /brain-agent/AGENTS.md, /brain-agent/index.md, and recent log.md;
claim one request by atomic rename inbox/ -> processing/;
hold /opt/data/wiki-inbox/.manager.lock;
apply Save Filter and schema;
stage explicit paths only;
pull --rebase --autostash origin main;
commit as brain-agent-vpc <wiki@vpc.local>;
push origin main;
move success to done/ and failure to failed/;
never force-push or include secrets.
```

- [ ] **Step 3: Write the canonical inbox producer skill**

The skill must write only to:

```text
/opt/data/wiki-inbox/inbox/<UTC timestamp>-<source-agent>-<random suffix>-<slug>.md
```

Required frontmatter:

```yaml
---
command: save
source_agent: hermes-localbot
reply_to: ""
created: 2026-07-19T00:00:00Z
---
```

It must forbid direct `/brain-agent` writes and Git.

- [ ] **Step 4: Write the common vault-routing skill**

The routing table must map:

```text
brain-agent / llm wiki / 위키에 저장 / save / ingest / reference / lint -> /brain-agent workflow
개인 메모 / 연구 노트 / 학습 기록 / 일반 볼트 / 옵시디언 노트 -> /vault
ambiguous write -> ask which vault
```

It must forbid automatic copying or promotion between vaults.

- [ ] **Step 5: Install skills and remove replaced skill directories**

Use explicit copies, then remove only:

```text
/home/hermes/.hermes/skills/brain-agent-inbox
/home/hermes/.hermes-localbot/skills/brain-agent-read
```

after replacements are present.

- [ ] **Step 6: Verify role wording**

Run:

```bash
rg -n "sole|유일|manager|inbox|/brain-agent|/vault" \
  /home/hermes/ai-agents/skills/hermes/brain-agent-manager/SKILL.md \
  /home/hermes/ai-agents/skills/hermes/brain-agent-inbox/SKILL.md \
  /home/hermes/ai-agents/skills/hermes/vault-routing/SKILL.md
```

Expected: primary manager, producer-only, and vault boundary contracts are explicit.

---

### Task 2: Align Compose Mounts and Runtime Permissions

**Files:**
- Modify: `/home/hermes/ai-agents/docker-compose.yml`
- Modify: `/home/hermes/.hermes/config.yaml`
- Verify: `/home/hermes/.hermes-localbot/config.yaml`

**Interfaces:**
- Consumes: canonical skill roles from Task 1.
- Produces: shared queue mount, primary-only Git/RW boundary, localbot producer permissions.

- [ ] **Step 1: Capture protected runtime and configuration backups**

Run:

```bash
docker inspect --format '{{.Name}} {{.Id}} {{.State.Status}}' hermes hermes-localbot
cp /home/hermes/ai-agents/docker-compose.yml /tmp/docker-compose.brain-agent-before.yml
cp /home/hermes/.hermes/config.yaml /tmp/hermes-config.brain-agent-before.yaml
cp /home/hermes/.hermes-localbot/config.yaml /tmp/localbot-config.brain-agent-before.yaml
```

Expected: both containers are running and backups exist.

- [ ] **Step 2: Add the shared inbox mount to both services**

Required Compose entry:

```yaml
- ${HOME}/.hermes/wiki-inbox:/opt/data/wiki-inbox:rw
```

Keep primary `/brain-agent:rw`, deploy key, and `GIT_SSH_COMMAND`. Keep localbot
`/brain-agent:ro` and no deploy key.

- [ ] **Step 3: Keep primary Git allowlist and localbot denial**

Primary retains the six scoped `git -C /brain-agent ...` entries. Localbot
`command_allowlist` remains empty.

- [ ] **Step 4: Create queue directories**

Run:

```bash
install -d -m 770 \
  /home/hermes/.hermes/wiki-inbox/inbox \
  /home/hermes/.hermes/wiki-inbox/processing \
  /home/hermes/.hermes/wiki-inbox/done \
  /home/hermes/.hermes/wiki-inbox/failed
```

- [ ] **Step 5: Validate the rendered Compose model**

Run:

```bash
docker compose -f /home/hermes/ai-agents/docker-compose.yml config --quiet
docker compose -f /home/hermes/ai-agents/docker-compose.yml config > /tmp/brain-agent-compose-rendered.yml
```

Expected: exit 0; rendered model shows exactly one brain-agent RW mount and one deploy-key mount.

---

### Task 3: Configure Primary Automatic Inbox Processing

**Files:**
- Create: `/home/hermes/.hermes/cron/jobs.json` through `hermes cron create`
- Runtime: primary Hermes cron scheduler

**Interfaces:**
- Consumes: `brain-agent-manager`, shared inbox, `/brain-agent:rw`.
- Produces: enabled recurring job named `brain-agent-inbox-manager`.

- [ ] **Step 1: Verify no duplicate manager job**

Run:

```bash
docker exec hermes hermes cron list --all
```

Expected: zero or one job named `brain-agent-inbox-manager`.

- [ ] **Step 2: Create the recurring job**

Run inside primary:

```bash
hermes cron create "every 3m" \
  "Process at most one shared brain-agent inbox request. Exit silently when empty. Follow the brain-agent-manager skill exactly." \
  --name brain-agent-inbox-manager \
  --skill brain-agent-manager \
  --workdir /brain-agent
```

- [ ] **Step 3: Verify scheduler and job**

Run:

```bash
docker exec hermes hermes cron status
docker exec hermes hermes cron list --all
```

Expected: scheduler active; exactly one enabled three-minute manager job.

---

### Task 4: Update Obsidian Governance Decisions

**Files:**
- Modify: `/home/hermes/brain-agent/AI-Sessions/wiki/decisions/inbox-watcher-brain-agent-pipeline.md`
- Create: `/home/hermes/brain-agent/AI-Sessions/wiki/decisions/primary-hermes-brain-agent-manager.md`
- Modify: `/home/hermes/brain-agent/index.md`
- Modify: `/home/hermes/brain-agent/log.md`

**Interfaces:**
- Consumes: approved governance design and implemented runtime roles.
- Produces: active primary-manager decision and superseded host-watcher decision.

- [ ] **Step 1: Mark the host watcher decision superseded**

Set:

```yaml
status: superseded
superseded_by: "[[primary-hermes-brain-agent-manager]]"
superseded_on: 2026-07-19
```

- [ ] **Step 2: Write the active runtime decision**

Document primary sole-writer ownership, non-primary inbox use, three-minute cron,
`/brain-agent` versus `/vault`, failure preservation, and no force-push.

- [ ] **Step 3: Update index and append log**

Add the new decision to `### Decisions` and append:

```text
## [2026-07-19] save | 메인 Hermes 단일 writer와 비메인 shared inbox 관리체계 확정 | [[decisions/primary-hermes-brain-agent-manager]]
```

- [ ] **Step 4: Commit and push the vault update**

Run:

```bash
git -C /home/hermes/brain-agent pull --rebase --autostash origin main
git -C /home/hermes/brain-agent add \
  AI-Sessions/wiki/decisions/inbox-watcher-brain-agent-pipeline.md \
  AI-Sessions/wiki/decisions/primary-hermes-brain-agent-manager.md \
  index.md log.md
git -C /home/hermes/brain-agent commit -m "save: primary Hermes Wiki governance (2026-07-19)"
git -C /home/hermes/brain-agent push origin main
```

Expected: one vault commit pushed with no unrelated files.

---

### Task 5: Recreate Containers Sequentially and Verify End to End

**Files:**
- Runtime: `hermes-localbot`, then `hermes`
- Test artifacts: one collision-resistant shared inbox request and one personal-vault note

**Interfaces:**
- Consumes: Tasks 1–4.
- Produces: verified production runtime with no obsolete caches or test artifacts.

- [ ] **Step 1: Recreate localbot only**

Run:

```bash
docker compose -f /home/hermes/ai-agents/docker-compose.yml up -d --no-deps --force-recreate hermes-localbot
```

Expected: primary ID/state remains unchanged; localbot returns to running.

- [ ] **Step 2: Verify localbot boundaries**

Run:

```bash
docker exec hermes-localbot test -r /brain-agent/index.md
docker exec hermes-localbot sh -lc 'test ! -w /brain-agent'
docker exec hermes-localbot test -w /opt/data/wiki-inbox/inbox
docker exec hermes-localbot sh -lc 'test ! -e /opt/data/.ssh/brain_agent_deploy'
```

Expected: all exit 0.

- [ ] **Step 3: Recreate primary only**

Run:

```bash
docker compose -f /home/hermes/ai-agents/docker-compose.yml up -d --no-deps --force-recreate hermes
```

Expected: localbot ID/state remains unchanged; primary returns to running.

- [ ] **Step 4: Verify primary boundaries and Git**

Run:

```bash
docker exec hermes test -w /brain-agent
docker exec hermes test -w /opt/data/wiki-inbox/inbox
docker exec hermes test -r /opt/data/.ssh/brain_agent_deploy
docker exec hermes git -C /brain-agent fetch origin main
```

Expected: all exit 0.

- [ ] **Step 5: Run a non-destructive queue E2E**

Create a secret-free localbot request asking the manager to record a temporary
validation decision. Trigger the manager job manually, verify the request moves
through `processing/` to `done/`, the Wiki commit is pushed, then create a
follow-up manager request that removes the temporary Wiki artifact and records
the validation only in the final governance document.

Expected: both commits push; no test Wiki page remains.

- [ ] **Step 6: Verify personal-vault routing**

Create a temporary note under `/vault/70_DevLog/` from localbot. Verify
brain-agent `index.md` and `log.md` do not change, then remove the temporary note.

- [ ] **Step 7: Clean only obsolete caches and test state**

Remove:

```text
replaced brain-agent skill directories;
__pycache__ and *.pyc under the two replaced skill roots;
.vite and .vite-temp caches created by this validation;
stale queue lock files not held by a process;
temporary queue requests and personal-vault test notes.
```

Do not run `docker system prune` or remove application volumes.

- [ ] **Step 8: Run final verification**

Run:

```bash
docker compose -f /home/hermes/ai-agents/docker-compose.yml config --quiet
docker inspect --format '{{.Name}} {{.Id}} {{.State.Status}}' hermes hermes-localbot
docker exec hermes hermes cron status
docker exec hermes hermes cron list --all
git -C /home/hermes/brain-agent status --short
git -C /home/hermes/brain-agent log -1 --oneline
find /home/hermes/.hermes/wiki-inbox/inbox /home/hermes/.hermes/wiki-inbox/processing -type f -print
```

Expected: Compose valid; both containers running; one manager job; vault clean;
no queued or processing test request.

- [ ] **Step 9: Commit implementation documentation**

Stage only the governance plan/report files in the Hermes source repository and
commit with:

```bash
git commit -m "docs: record brain-agent governance rollout"
```
