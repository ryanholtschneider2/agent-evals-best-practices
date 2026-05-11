# Improve Agent Loop

This is the generalized version of Polymer's `/improve-data-agent` workflow.

## Inputs

- A real agent endpoint or CLI.
- Observability traces with model calls, tool calls, outputs, and state changes.
- A task tracker.
- A clean local/staging environment for verification.

## Loop

1. Run a real task.
   Use the same API, SDK, CLI, or UI path that users use.

2. Fetch the trace.
   Capture final answer, tool trajectory, failures, latency, token use, files written, and external calls.

3. Critique answer quality first.
   Ask whether the answer is correct, complete, grounded, numerically coherent, and honest about uncertainty.

4. Diagnose mechanics second.
   Look for failed tool calls, redundant calls, wrong hosts, missing docs, repeated failed approaches, and expensive work caused by poor discoverability.

5. Choose the right fix layer.

| Symptom | Likely Fix |
|---|---|
| Agent ignores a requirement | system prompt or skill doc |
| Repeated multi-step workflow | skill doc or helper script |
| Boilerplate code repeated across traces | helper module plus helper index |
| Wrong API shape | SDK docs or SDK method |
| Tool absent but existing tool can support a flag | add a flag, not a new tool |
| Tool output too thin | richer return type |
| External service flaky in evals | recorded replay or mock |
| Domain answer plausible but shallow | mandatory critic or stronger rubric |

6. Verify with a follow-up trace.
   Do not stop at "tests pass" if the bug was behavioral. Re-run the same or adjacent user task and compare before/after.

7. Record the result.
   Save trace IDs, before/after metrics, changed files, and residual risks.

## Metrics

Track these, but interpret them carefully:

- answer-quality pass/fail
- task completion
- grounded numeric claims
- tool failure count
- redundant tool count
- latency
- cost
- artifacts produced
- user-sim success
- environment verifier pass/fail

Avoid optimizing tool count alone. A thorough answer with many useful calls can be better than a shallow fast answer.

## Evals To Add

- `single_step`: correct first tool/action for a specific scenario.
- `full_turn`: correct answer and state after one complete task.
- `multi_turn_sim`: agent handles clarification, pushback, and hidden constraints.
- `critic_required`: structured deliverables must call a critic before final answer.
- `discoverability`: agent finds helper docs before hand-writing boilerplate.
