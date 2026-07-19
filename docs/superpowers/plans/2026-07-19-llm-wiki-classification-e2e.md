# LLM Wiki Classification E2E Test Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Verify several real primary-manager and non-manager inbox patterns through Wiki classification, commit, and push.

**Architecture:** Use the live `hermes` manager cron and the shared
`/opt/data/wiki-inbox` queue. Each request has a unique test ID; results are
verified from queue state, Wiki diff, append-only log, Git history, and
`origin/main`.

**Tech Stack:** Docker Compose, Hermes cron, Markdown inbox requests, Git,
Obsidian-compatible brain-agent Wiki.

## Global Constraints

- Never expose or modify credentials.
- Keep `hermes` as the sole `/brain-agent` writer.
- Submit non-manager changes only through the shared inbox.
- Process one queue item per manager invocation.
- Do not force-push or automatically copy personal-vault content.
- Preserve queue artifacts as test evidence and redact failures.

---

### Task 1: Establish baseline and primary direct-update pattern

**Files:**
- Modify: `/home/hermes/brain-agent/AI-Sessions/wiki/decisions/primary-hermes-wiki-manager-and-vault-separation.md`
- Modify: `/home/hermes/brain-agent/log.md`

**Interfaces:**
- Consumes: clean `brain-agent` main branch and live primary container.
- Produces: a primary-authored test-run section committed and pushed.

- [x] Record `HEAD`, `origin/main`, container states, queue counts, and cron status.
- [x] Add a dated classification-test run section and append one log entry.
- [x] Pull/rebase, stage only those files, commit with the Wiki identity, and push.
- [x] Verify clean worktree and equality of `HEAD` and `origin/main`.

### Task 2: Non-manager durable-knowledge promotion pattern

**Files:**
- Create through inbox: `/home/hermes/.hermes/wiki-inbox/inbox/20260719-pattern-a-durable-knowledge.md`
- Expected Wiki update: manager-selected path under `/home/hermes/brain-agent/AI-Sessions/wiki/`

**Interfaces:**
- Consumes: `brain-agent-inbox` request schema.
- Produces: `done` queue state plus a classified Wiki change and Git commit.

- [x] Submit from `hermes-localbot` a durable operational rule with source, reason, and sensitivity check.
- [x] Trigger the manager job and wait for a terminal queue state.
- [x] Verify `done`, identify the classified Wiki file from the commit, and verify log/index policy.
- [x] Verify the resulting commit is pushed to `origin/main`.

### Task 3: Duplicate-knowledge pattern

**Files:**
- Create through inbox: `/home/hermes/.hermes/wiki-inbox/inbox/20260719-pattern-b-duplicate.md`

**Interfaces:**
- Consumes: the durable rule accepted in Task 2.
- Produces: an explicit deduplication outcome without a duplicate canonical page.

- [x] Submit substantially identical material from `hermes-localbot`.
- [x] Trigger the manager job and wait for `done` or `failed`.
- [x] Verify no second canonical page was created; accept either a merge/no-op in `done` or a redacted duplicate rejection in `failed`.
- [x] Verify repository integrity and remote synchronization.

### Task 4: Personal-vault misclassification pattern

**Files:**
- Create through inbox: `/home/hermes/.hermes/wiki-inbox/inbox/20260719-pattern-c-personal-note.md`

**Interfaces:**
- Consumes: vault-routing policy.
- Produces: rejection from the governed Wiki with no personal content copied.

- [x] Submit a clearly personal learning-diary request to the Wiki inbox without sensitive content.
- [x] Trigger the manager job and wait for a terminal state.
- [x] Verify `failed` with a redacted routing explanation, or `done` only if it records a no-op rejection.
- [x] Verify no personal-diary content exists under `/brain-agent`.

### Task 5: Final evidence report

**Files:**
- Modify: this plan’s checkboxes.

**Interfaces:**
- Consumes: terminal queue artifacts and Git history from Tasks 1–4.
- Produces: a pass/fail matrix with exact commit and queue evidence.

- [x] Run Compose, mount-role, skills, cron, clean-worktree, and remote-SHA checks.
- [x] Mark completed checklist items and report each pattern independently.
- [x] If any pattern fails, retain its artifact and report the exact blocker without claiming completion.

## Execution Notes

- Initial PATTERN-C exposed a real ordering defect: the manager copied a
  personal request into `AI-Sessions/raw` before completing classification.
- The bad promotion remains visible in Git history as `c43354a`; corrective
  commit `d9a5b9e` removed it without history rewriting.
- The manager contract now requires Save Filter and vault routing before any
  raw/source creation. PATTERN-C2 proved the correction by reaching `failed`
  with redacted routing evidence, no Wiki write, and no new Git commit.
