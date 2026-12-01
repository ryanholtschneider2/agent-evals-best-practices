# Agent Evals Best Practices

This is a starter convention for agent evaluation repos. It distills the local patterns in Prefect Orchestration, Nanocorp, and Polymer Data Agent, then aligns them with current public eval guidance from OpenAI, Pydantic Evals, LangSmith, Braintrust, DeepEval, and Docker Agent.

The repo ships **two things**:

1. **A runnable Python package — `aeval`** — for projects that want a base to depend on (the `Claude Code judge`, deterministic evaluators, YAML loaders, and a runner). See **Use as a library** below.
2. **Templates + examples in `templates/` and `examples/`** — for projects that want to copy the patterns and own them.

## Use as a library

```bash
pip install -e 'path/to/agent-evals-best-practices[claude]'
```

### One-call LLM judge (the simplest path)

For "does this implementation match this spec" — spawn a Claude Code agent with full Read+Bash+Grep+Glob tools, hand it the spec + target, let it exercise capabilities behaviorally, get back a structured verdict:

```bash
aeval grade --spec path/to/spec.md --target path/to/impl --json
```

Or from Python:

```python
import asyncio
from aeval.judges.claude_code import grade

verdict = asyncio.run(grade("spec.md", "impl/"))
print(verdict["score"], verdict["verdict"])
for cap in verdict["capabilities"]:
    print(cap["status"], cap["name"])
```

Authenticates via OAuth from `~/.claude/.credentials.json` (uses the user's Claude.ai subscription — no API key in the environment). Same pattern as `ClaudeCodeJudge` in polymer-dev/data-agent.

### Full YAML-driven suite

For per-case rubrics, tiers, and a mix of deterministic + LLM evaluators:

```bash
aeval run --cases evals/cases/smoke.yaml --rubrics evals/rubrics/shared.yaml
```

Or from Python:

```python
from aeval.runner import run_suite

report = run_suite(
    cases_path="evals/cases/smoke.yaml",
    runtime=my_agent_runtime,  # (prompt, case) -> output_str
    target_path="impl/",
)
print(report.n_passed, "/", report.n_cases, "passed")
```

Schema is in `src/aeval/schema.py`; YAML shape mirrors `templates/cases.yaml` + `templates/rubrics.yaml`.

From the CLI, `--runtime module:function` supplies the runtime, `--path` adds
its directory to `sys.path`, and `--plugin module` imports a module first so it
can register project evaluators.

#### Check the scorer before trusting a score

A scorer that passes everything, or nothing, looks the same as a real result
until you test it. Two modes test the scorer instead of the agent:

```bash
aeval run --cases cases.yaml --mode oracle   # each case's metadata.reference_output; must pass every case
aeval run --cases cases.yaml --mode null     # empty output; every case must fail
```

`oracle` is the identity control: if a case fails on its own reference answer,
the case or the evaluator is wrong. `null` is the floor: a case that passes on
an empty output measures nothing (in this mode `overall_pass` means every case
failed). Run both after adding cases or changing an evaluator.

#### Splits, repeats and frozen outputs

```bash
aeval run --cases cases.yaml --runtime evals.runtime:run \
  --group-by split --repeat 2 --outputs-dir outputs/2026-12-01
aeval run --cases cases.yaml --outputs-dir outputs/2026-12-01 --reuse-outputs
```

- `--group-by split` adds a summary per value of `metadata.split`, so a
  held-out split (cases the prompt under test has never seen) is reported apart
  from cases it may recognize.
- `--repeat N` runs each case N times; `score` is the mean and `run_scores`
  keeps each run, so run-to-run noise is visible before a change is credited.
- `--outputs-dir` stores every runtime output; `--reuse-outputs` rescores them
  without calling the runtime, and fails if one is missing rather than quietly
  running live.

#### `llm-points`

For judged cases that reduce to a list of points: `mode: recall` scores how
many of `metadata.expected_points` the output raises; `mode: absent` scores how
many it no longer raises (a false alarm on an accepted version). Verbatim
matches need no model call, so the oracle check stays deterministic; the rest
go to a one-turn Claude call over OAuth.

```yaml
evaluators:
  - kind: llm-points
    params: {points_key: expected_points, mode: recall}
```

### Deterministic evaluators

Available in the default registry — referenced by `kind:` in YAML cases:

| Kind | Params | Use when |
|---|---|---|
| `file-exists` | `path` | An artifact should exist on disk under `--target`. |
| `contains` | `keyword`, `case_sensitive?` | A substring must appear in the agent's output. |
| `regex` | `pattern` | A regex must match the agent's output. |
| `json-shape` | `required_keys` | Output must parse as JSON with given keys. |
| `responds-with-content` | `min_chars` | Output must be substantive (length floor). |

Add your own to `REGISTRY` in `aeval.evaluators` (or import + register at runtime).

### Skipping the LLM dep

If you only need the deterministic evaluators, skip the `[claude]` extra:

```bash
pip install -e 'path/to/agent-evals-best-practices'
```

### Post-ship: trace analysis & the improve loop

The eval suite above is the *pre-ship* half — grade a change on cases before it
ships. `aeval.trace` + `aeval.improve` are the *post-ship* half: read your
agents' **production traces** out of Logfire (or local fixtures), surface where
they broke down, and turn that into prompt-change recommendations + new eval
cases that feed back into the suite.

Both modules are **product-agnostic** — service names and span-attribute keys are
parameters, never hardcoded. The deterministic core is pure (no LLM, no I/O), so
it is the primary unit-test target; the live LLM step that *generates* proposals
stays in the consuming project (its system prompt names that project's agents +
evaluator kinds), which then parses the reply with `parse_proposals`.

```python
from pathlib import Path

from aeval.trace import make_source           # Logfire when a read token is set, else fixtures
from aeval.improve import build_report, parse_proposals

# 1. Ingest — normalized TraceRecords from Logfire or on-disk JSON fixtures.
src = make_source(fixtures_dir=Path("traces/"), since="7d")  # LOGFIRE_READ_TOKEN -> Logfire
records = src.records()

# 2. Analyze — deterministic FailureReport: rates, clusters, dead-ends.
report = build_report(records, low_confidence_threshold=0.8)
print("\n".join(report.summary_lines()))
print(report.to_dict())                       # fully serializable

# 3. (In your project) ask an LLM for improvements grounded in `report`,
#    then parse its reply — generated cases round-trip through CasesFile,
#    so anything proposed is loadable by the runner above.
proposals = parse_proposals(model_reply_text)
print(proposals.recommendations, proposals.cases, proposals.digest)
```

- **Trace shape** (`aeval.trace.TraceRecord`): `trace_id`, `span_name`,
  `service`, `start`, `duration_ms`, and a free-form `attributes` dict. Emit one
  span per agent turn; put per-agent signals (`error`, `escalated`, `confidence`,
  `category`, `action`, …) in `attributes`. The analyzer reads them by name and
  tolerates absence.
- **Source selection** (`make_source`): the Logfire Query API when
  `LOGFIRE_READ_TOKEN` is set, else the bundled JSON fixtures — so the analyzer
  (and a hermetic fast gate) always runs with zero external dependencies.
- **Analysis** (`aeval.improve`): `error_rate`, `escalation_rate`,
  `low_confidence_rate(threshold)`, `dead_ends`, `cluster_prompts`,
  `per_service_breakdown`, `build_report`. `low_confidence_rate`'s denominator is
  only records that carry a `confidence` signal (an errored turn has none — it is
  already counted by `error_rate`/`dead_ends`).
- **Proposal parsing** (`parse_proposals`): pure; maps a model reply to
  `Proposals` (recommendations + a validated `CasesFile` + a digest). Invalid or
  absent fields degrade to empty.

## Recommended Shape

Use a code-first eval harness with YAML-authored cases and rubrics.

```
evals/
  README.md
  runner.py
  loader.py
  schema.py
  evaluators.py
  runtime.py
  cases/
    smoke.yaml
    regression.yaml
    full.yaml
  rubrics/
    shared.yaml
  fixtures/
  reports/
    latest.json
    latest.md
    runs/
  scripts/
    eval-up.sh
    eval-reset.sh
  environments/
    local-docker-compose.yaml
    minikube-namespace.yaml
    remote-compute.yaml
  user_sims/
    personas.yaml
    policies.yaml
```

Keep this as a small standalone package or repo when multiple agents will reuse it. For one agent, embed it under that agent's repo as `evals/` and promote shared pieces later.

## Core Principles

1. Start with curated cases, not generic metrics.
   Define 5-10 examples for each critical behavior: final answer quality, source use, tool trajectory, safety escalation, state mutation, and formatting.

2. Separate answer scoring from trajectory scoring.
   A health agent can sound right while skipping the citation search, ignoring longitudinal data, or failing to flag a medical escalation. Capture tool calls, file reads/writes, source links, and state mutations as first-class eval outputs.

3. Use tiers.
   `smoke` should be cheap and fast enough for every prompt or code change. `regression` should cover known failures and representative workflows. `full` can hit browsers, real APIs, long documents, and multi-turn scenarios.

4. Prefer deterministic checks where possible.
   Use code evaluators for exact facts: file created, citation count, no raw PHI leak, date included, tool called, JSON schema valid, report path exists. Use LLM judges only for semantic quality, reasoning, tone, and nuanced medical/risk judgment.

5. Store both machine and human reports.
   Write `latest.json` for automation and `latest.md` for review. Archive timestamped runs when comparing model, prompt, or agent changes.

6. Make eval environments explicit.
   Support `local`, `staging`, and `recorded` modes where useful. Reset mutable state before cases that depend on a clean workspace.

7. Treat failures as dataset growth.
   When a real interaction fails, redact it, add it as a regression case, and encode what should have happened in the rubric or deterministic evaluator.

8. Calibrate judges.
   Keep rubrics short, concrete, and anchored with pass/revise/reject examples. Periodically compare LLM judge decisions against human review on a sample.

9. Start with error analysis.
   Do not invent a wall of evaluators before reading traces. Review real or synthetic traces, label pass/fail, identify the first thing that went wrong, group failures into 5-10 actionable categories, and only then write checks.

10. Add simulated users for trajectories.
   Multi-turn evals should not be a fixed script unless the agent path is deterministic. Use a user simulator with a persona, goal, hidden facts, allowed disclosures, stop conditions, and branch rules so later turns remain coherent when the agent deviates.

11. Version environments.
   Treat test environments as part of the dataset: task, initial state, action space, reset method, allowed network, verifier, and artifacts. A flaky environment is a flaky eval.

## Local Patterns Extracted

### Prefect Orchestration Skill Evals

Best for evaluating a skill prompt or agent instruction surface.

- `skills/<skill>/evals/cases.yaml`
- `skills/<skill>/evals/rubrics.yaml`
- smoke/regression/full tiers
- per-case evaluator lists
- per-criterion judge model overrides
- `--dry-run` with deterministic stub scores
- JSON and Markdown reports
- optional telemetry

This is the strongest base for a reusable starter because it is simple, reviewable, and portable.

### Polymer Data Agent Evals

Best for an actual deployed agent with tools, state, browser context, and external services.

- `cases/tierN.yaml` files
- `runner.py` builds a Pydantic Evals `Dataset`
- `runtime.py` drives the real REST/SSE agent
- global evaluators plus case-specific evaluators
- `expected_tools`, `needs_browser`, `setup_prompts`, and metadata fields
- mocked external services and reset/seed scripts

This is the right model when health-agent evals need to test feeds, local notes, wearable/lab ingestion, provider-message drafts, or calendar/email actions.

### Nanocorp Chief Voice Evals

Best for behavior, role, and communication style.

- high-signal prompts with realistic context
- named qualitative rubrics
- checks for inappropriate handoff, jargon, escalation, and decision shape
- live run reports in Markdown and JSON

This is directly useful for health-agent tone: direct, peer-level, no boilerplate, cite sources, quantify uncertainty, and escalate only when necessary.

### Nanocorp Dogfood Evals

Best for executable acceptance criteria.

- `eval/run.sh` emits one `PASS:` or `FAIL:` line per acceptance criterion
- a runner parses counts and writes history/report artifacts
- useful for deterministic app behavior and generated-code projects

Borrow the `PASS:` / `FAIL:` discipline for non-LLM health checks, but do not make shell scripts the main eval interface for agent quality.

## External Comparison

OpenAI's agent eval guidance centers on traces, graders, datasets, and eval runs. Its grader model supports 0-1 scoring, reference answers, tool-call grading, Python graders, and multigraders.

Pydantic Evals is the closest match to the local Python style: datasets, cases, task functions, dataset-wide evaluators, case-specific evaluators, reports, Logfire integration, and span-based evaluation for internal agent behavior.

LangSmith emphasizes defining what matters per component, starting with manually curated examples, and distinguishing offline curated-dataset evals from online production monitoring. Its complex-agent guidance explicitly separates final response evaluation from trajectory evaluation.

Braintrust's strongest concept is immutable experiment snapshots that can be compared over time and shared, with evals runnable from code, UI, or CI.

DeepEval is useful when you want pytest-like ergonomics and a broad metric catalog for agents, chatbots, RAG, traces, and production checks. It is less necessary if Pydantic Evals already fits the local Python stack.

Docker Agent evals are replay-based. They are useful for consistency/regression checks but explicitly measure behavior change, not correctness. Do not rely on replay similarity alone for health advice.

Hamel's eval skills add a useful workflow layer: audit existing evals, perform error analysis before judge design, generate synthetic data with dimension-based tuples when real traces are sparse, write one binary judge per failure mode, and validate judges with human labels using TPR/TNR rather than raw accuracy.

LangChain's Deep Agents eval writeup adds the strongest practical pattern for agent trajectories: split evals into single-step decision checks, full-turn end-state checks, and multi-turn simulated interactions. It also emphasizes bespoke assertions per datapoint and clean per-test environments.

The RL-environments framing is useful even when we are not training with RL: each eval case should define task, action space, state, and verifier. For long-horizon tasks, add intermediate progress checks so the score can distinguish "failed at step 2" from "made it to step 19 then failed."

agentskills.io documents an eval pattern specifically for **agent skills** — the same shape `aeval` uses for grading implementations against specs, applied to skill files instead. Three practices worth importing:

1. **Test cases as `{prompt, expected_output, files}` triples** in `evals/evals.json`. Each case names a realistic user message, a human-readable description of success, and any input fixtures. Don't pre-commit pass/fail assertions before the first run — write them after seeing what the agent actually produced.
2. **Workspace-per-iteration layout.** Each pass through the loop lands in `<skill>-workspace/iteration-N/eval-<case>/` with `with_skill/` and `without_skill/` subdirs, each containing `outputs/`, `timing.json`, `grading.json`. The baseline-vs-with-skill comparison is the experiment, not just the with-skill run.
3. **Description-triggering as its own eval surface.** A skill that never triggers helps no one. Test the description against labeled queries (`should_trigger: true/false`), split them into train + validation, optimize the description, and re-test on validation to catch overfitting.

## Recommendation

Use Pydantic Evals as the default runtime, keep cases and rubrics in YAML, and keep the harness provider-neutral. Add optional adapters later for OpenAI Evals, Braintrust, or LangSmith if you need hosted dashboards or production monitoring.

Use four run modes:

- `single_step`: stop after the next tool/action decision; cheap unit test for routing, tool choice, arguments, and safety gates.
- `full_turn`: run one complete user turn; score final response, trajectory, and resulting state.
- `multi_turn_sim`: run an agent against a simulated user; score conversation trajectory, hidden-goal completion, and whether the agent asks appropriate questions.
- `environment_task`: run in a clean sandbox with filesystem/services/data; score artifacts, tests, traces, and state transitions.

## Companion Docs

Inspiration material — generalized patterns we've leaned on, with attribution back to the original sources.

- [Simulated Users](examples/simulated-users.md) — multi-turn user-simulator pattern.
- [Environment Profiles](examples/environment-profiles.md) — designing clean, reproducible sandboxes.
- [Polymer Workflow Patterns](examples/polymer-workflow-patterns.md) — source notes from Polymer's `get-data` / `improve-data-agent` / `improve-extraction-pipeline` commands.
- [Improve Agent Loop](examples/improve-agent-loop.md) — generalization of Polymer's `/improve-data-agent` workflow.
- [Improve ML Pipeline Loop](examples/improve-ml-pipeline.md) — generalization of Polymer's `/improve-extraction-pipeline` workflow.

## Sources

- OpenAI Agent Evals: https://developers.openai.com/api/docs/guides/agent-evals
- OpenAI Graders: https://developers.openai.com/api/docs/guides/graders
- Pydantic Evals: https://pydantic.dev/docs/ai/evals/evals/
- LangSmith Evaluation Concepts: https://docs.langchain.com/langsmith/evaluation-concepts
- LangSmith Complex Agent Evaluation: https://docs.langchain.com/langsmith/evaluate-complex-agent
- Braintrust Experiments: https://www.braintrust.dev/docs/evaluate/run-evaluations
- DeepEval Introduction: https://deepeval.com/docs/introduction
- Docker Agent Evals: https://docs.docker.com/ai/docker-agent/evals/
- Hamel Evals Skills: https://hamel.dev/blog/posts/evals-skills/
- hamelsmu/evals-skills: https://github.com/hamelsmu/evals-skills
- LangChain Deep Agents Evals: https://www.langchain.com/blog/evaluating-deep-agents-our-learnings
- SuperAnnotate RL Environments: https://www.superannotate.com/blog/rl-environments
- Agent Skills — Evaluating Skills: https://agentskills.io/skill-creation/evaluating-skills
- Agent Skills — Optimizing Descriptions: https://agentskills.io/skill-creation/optimizing-descriptions
- Agent Skills — Using Scripts: https://agentskills.io/skill-creation/using-scripts
- Agent Skills home: https://agentskills.io/home
