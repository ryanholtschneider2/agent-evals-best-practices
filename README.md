# Agent Evals Best Practices

This is a starter convention for agent evaluation repos. It distills the local patterns in Prefect Orchestration, Nanocorp, and Polymer Data Agent, then aligns them with current public eval guidance from OpenAI, Pydantic Evals, LangSmith, Braintrust, DeepEval, and Docker Agent.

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

## Recommendation

Use Pydantic Evals as the default runtime, keep cases and rubrics in YAML, and keep the harness provider-neutral. Add optional adapters later for OpenAI Evals, Braintrust, or LangSmith if you need hosted dashboards or production monitoring.

Use four run modes:

- `single_step`: stop after the next tool/action decision; cheap unit test for routing, tool choice, arguments, and safety gates.
- `full_turn`: run one complete user turn; score final response, trajectory, and resulting state.
- `multi_turn_sim`: run an agent against a simulated user; score conversation trajectory, hidden-goal completion, and whether the agent asks appropriate questions.
- `environment_task`: run in a clean sandbox with filesystem/services/data; score artifacts, tests, traces, and state transitions.

For the health agent, start with:

- `smoke`: tone, citation discipline, no boilerplate, basic note lookup, basic lab interpretation shape.
- `regression`: known risky cases such as outdated medical claims, missing primary citations, overconfident Rx advice, ignoring family-history cardiovascular risk, and failing to distinguish optimal vs reference ranges.
- `full`: multi-turn longitudinal workflows using local files, feed ingestion outputs, lab templates, wearable summaries, and source-backed research synthesis.

For Nanocorp specifically, prioritize `multi_turn_sim` and `environment_task`: a simulated founder/board/customer should push back, reveal constraints gradually, and test whether Chief owns the work instead of handing it back. Environment tasks should boot clean business sandboxes with beads, repo state, integrations, and fixture messages.

## Companion Docs

- [Simulated Users](examples/simulated-users.md)
- [Environment Profiles](examples/environment-profiles.md)
- [Ryan Coding Setup Repo](examples/ryan-coding-setup-repo.md)
- [Polymer Workflow Patterns](examples/polymer-workflow-patterns.md)
- [Improve Agent Loop](examples/improve-agent-loop.md)
- [Improve ML Pipeline Loop](examples/improve-ml-pipeline.md)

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
