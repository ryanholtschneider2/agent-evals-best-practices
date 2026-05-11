# Environment Profiles

Agent evals need clean, reproducible environments. The right depth depends on what the case is trying to prove.

## Levels

| Level | Use When | Reset Strategy | Examples |
|---|---|---|---|
| `tmpdir` | filesystem-only tasks | create a fresh temp dir per case | memory file update, note synthesis |
| `docker_compose` | app plus services | compose down/up, seed fixtures | local API, Postgres, Redis, MinIO |
| `minikube_namespace` | Kubernetes behavior matters | fresh namespace per run or case | NATS, service discovery, Helm charts |
| `remote_compute` | GPU, browser isolation, or realistic infra needed | provision disposable remote workspace | Daytona, cloud VM, Browserbase |
| `recorded_replay` | external APIs are costly or unstable | replay HTTP/tool fixtures | calendar/email/Stripe-like integrations |
| `staging_shadow` | final pre-release check | isolated tenant, seeded accounts | deployed agent against real services |

## Environment Contract

Every environment profile should define:

- `name`
- `level`
- `purpose`
- `setup_command`
- `reset_command`
- `teardown_command`
- `state_roots`
- `network_policy`
- `secrets_policy`
- `fixtures`
- `health_check`
- `artifact_roots`
- `verifier_command`

## YAML Sketch

```yaml
environments:
  - name: nanocorp-chief-tmpdir
    level: tmpdir
    purpose: Chief voice and task ownership evals
    setup_command: uv run python evals/envs/setup_nanocorp_tmpdir.py
    reset_command: rm -rf "$EVAL_WORKDIR" && mkdir -p "$EVAL_WORKDIR"
    state_roots:
      - "$EVAL_WORKDIR/.beads"
      - "$EVAL_WORKDIR/.planning"
    network_policy: disabled
    secrets_policy: none
    verifier_command: uv run python -m evals.verify_nanocorp_state

  - name: health-research-recorded
    level: recorded_replay
    purpose: Health research and citation discipline without live web drift
    setup_command: uv run python evals/envs/setup_health_recorded.py
    reset_command: uv run python evals/envs/reset_health_recorded.py
    fixtures:
      - fixtures/pubmed_apob_snapshot.json
      - fixtures/longevity_notes/
    network_policy: replay_only
    secrets_policy: none
    verifier_command: uv run python -m evals.verify_health_report
```

## Design Rules

- Reset between cases unless the case explicitly tests longitudinal memory.
- Pin fixture snapshots for regression runs; use live web only for current-awareness evals.
- Capture artifacts: files written, command output, traces, HTTP exchanges, screenshots, and final state.
- Avoid broad live credentials in evals. Prefer mocked, replayed, or tenant-scoped credentials.
- Score intermediate progress for long tasks. A final-only verifier is too blunt for multi-step agent work.
