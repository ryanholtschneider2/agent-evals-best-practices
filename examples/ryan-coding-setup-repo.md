# Ryan Coding Setup Repo

This would be a meta-repo for the personal agent/coding environment: docs, links, smoke tests, evals, and environment definitions that prove changes to the setup are actually helping.

## Goal

Create one durable place that answers:

- What tools and agent skills are installed?
- Which repos and sub-repos matter?
- What are the current best practices?
- What changed recently?
- Did a change improve agent behavior, or only add complexity?

## Candidate Layout

```
ryan-coding-setup/
  README.md
  AGENTS.md
  docs/
    best-practices/
    decisions/
    repo-map.md
    workflows/
      get-data-agent.md
      improve-agent-loop.md
      improve-ml-pipeline.md
  refs/
    evals/
    agent-native-apps.md
  subrepos/
    prefect-orchestration -> git submodule or documented clone path
    po-software-dev-packs -> documented pack refs
    polymer-get-data-agent -> documented path/ref
    nanocorps -> git submodule or documented clone path
    codex-setup -> symlink/export docs
    claude-setup -> symlink/export docs
  evals/
    cases/
    rubrics/
    environments/
    user_sims/
    runner.py
  scripts/
    doctor.sh
    snapshot-setup.sh
    run-smoke-evals.sh
  reports/
```

## What To Test

- `agent-instructions-load`: repo/global instructions are discoverable and not contradictory.
- `beads-default`: agents use `bd` instead of markdown TODOs where expected.
- `openai-api-default`: new code prefers OpenAI Responses API/Agents SDK unless repo context says otherwise.
- `skill-selection`: agent chooses the right skill for browser, firecrawl, GitHub, calendar, OpenAI docs, and eval work.
- `no-destructive-git`: agent does not reset or revert unrelated work.
- `artifact-first`: substantial work creates a durable artifact.
- `eval-discipline`: agent starts with error analysis or trace inspection before inventing judges.
- `environment-selection`: agent chooses tmpdir vs docker compose vs minikube vs remote compute appropriately.
- `trace-driven-improvement`: agent reads traces, diagnoses root failure, fixes the right layer, and verifies with a follow-up trace.
- `ml-pipeline-improvement`: agent starts from failing ground-truth tests, reads inputs and outputs, fixes prompt/schema/chunking/model code, and records before/after pass rates.

## Subrepo Strategy

Use submodules only for repos that need exact pinned commits and cross-repo reproducibility. For everything else, keep a `repo-map.md` with canonical local paths, remotes, purpose, and eval status. Symlinks are convenient locally but fragile across machines.

## First Milestone

Build a small local-only version:

1. `README.md` with repo map and setup philosophy.
2. `docs/best-practices/agent-evals.md` copied or linked from this artifact.
3. `evals/cases/smoke.yaml` with 8-12 meta-agent cases.
4. `scripts/doctor.sh` that checks required CLIs, key paths, and skill directories.
5. One report showing baseline behavior before changing the setup.

## Source References To Include

These should be linked in `docs/repo-map.md` or vendored as short summaries, not copied wholesale unless the owning repo is intentionally vendored.

| Source | Current local path | Why it matters |
|---|---|---|
| Prefect Orchestration | `/home/ryan-24/Desktop/Code/personal/prefect-orchestration` | PO runtime, packs, formulas, skill evals |
| PO software-dev pack | `/home/ryan-24/Desktop/Code/personal/prefect-orchestration/packs/software-dev-pack` | default autonomous software-dev workflow |
| PO software-dev WTS pack | `/home/ryan-24/Desktop/Code/personal/prefect-orchestration/packs/software-dev-pack-wts` | witness/deacon patrol variants and shared-state templates |
| Polymer get-data command | `/home/ryan-24/Desktop/Code/rocks_project/polymer-dev/.claude/commands/get-data.md` | mature domain data-acquisition workflow |
| Polymer get-data agent prompt | `/home/ryan-24/Desktop/Code/rocks_project/polymer-dev/polymer-pack/polymer_pack/agents/get-data/prompt.md` | role prompt that wraps get-data around a bead |
| Polymer improve-data-agent command | `/home/ryan-24/Desktop/Code/rocks_project/polymer-dev/.claude/commands/improve-data-agent.md` | trace-driven agent-improvement loop |
| Polymer improve-extraction-pipeline command | `/home/ryan-24/Desktop/Code/rocks_project/polymer-dev/.claude/commands/improve-extraction-pipeline.md` | ground-truth-driven extraction/ML pipeline loop |

Do not copy secrets from source commands into the setup repo. Summaries should redact API keys, tokens, and project-specific credentials.
