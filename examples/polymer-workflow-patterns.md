# Polymer Workflow Patterns To Generalize

These notes distill reusable ideas from Polymer's `get-data`, `improve-data-agent`, and `improve-extraction-pipeline` commands.

## Source Paths

- Get Data command: `/home/ryan-24/Desktop/Code/rocks_project/polymer-dev/.claude/commands/get-data.md`
- Get Data agent prompt: `/home/ryan-24/Desktop/Code/rocks_project/polymer-dev/polymer-pack/polymer_pack/agents/get-data/prompt.md`
- Improve Data Agent command: `/home/ryan-24/Desktop/Code/rocks_project/polymer-dev/.claude/commands/improve-data-agent.md`
- Improve Extraction Pipeline command: `/home/ryan-24/Desktop/Code/rocks_project/polymer-dev/.claude/commands/improve-extraction-pipeline.md`

## Pattern 1: Domain Data Acquisition Agent

The Polymer get-data flow is a mature example of a domain acquisition skill that should become a template:

1. Read the tracked work item.
2. Treat the work item as the acquisition target.
3. Search for all viable sources, not the first plausible source.
4. Compare candidates on fidelity, license, schema, freshness, and loadability.
5. Validate endpoints before writing loader code.
6. Choose dedicated vs shared storage with explicit rules.
7. Implement against known loader patterns.
8. Register the dataset and update source inventory.
9. File follow-up work for blocked, paid, manual, or license-gated data.
10. Close the original task with a concrete result or blocker trail.

Reusable lesson: acquisition agents need a source-discovery ladder, a blocker taxonomy, and follow-up creation rules. Otherwise they hallucinate completion or lose business-development opportunities.

## Pattern 2: Trace-Driven Agent Improvement

The improve-data-agent loop is the best local model for improving an agent that already exists:

1. Trigger a real task through the same API/SDK users hit.
2. Fetch the trace from observability.
3. Judge answer quality before optimizing mechanics.
4. Identify failed or wasted tool calls, but do not punish useful thoroughness.
5. Fix the right layer: prompt, skill doc, helper library, SDK, Dockerfile, or service code.
6. Prefer discoverability and agent experience over adding new tools.
7. Verify with a follow-up trace.
8. Record the fix in task tracking and publish a short completion note.

Reusable lesson: "fewer tool calls" is not the goal. Correct, grounded answers are the goal. Failed calls, repeated calls, and calls caused by missing discoverability are the waste.

## Pattern 3: Ground-Truth-Driven ML Pipeline Improvement

The extraction-pipeline loop generalizes beyond PDFs:

1. Run the full test suite and find the worst pass rate.
2. Inspect actual failures, not just aggregate metrics.
3. Compare output against ground truth.
4. Read the original input artifact.
5. Diagnose the failure class: classification, prompt, schema, chunking, model, parser, postprocess, or verifier.
6. Fix the highest-leverage layer.
7. Re-run the targeted test, then the broader suite.
8. Record before/after pass rates and artifacts.

Reusable lesson: do not tune from summary metrics alone. Read the input and the failed output. Ground truth must come from independent review, not from model output.

## Pattern 4: Actor-Critic As Workflow, Not Vibes

Polymer's agent-improvement notes make a strong case for mandatory critic passes on structured deliverables:

- Actor drafts the report or recommendation.
- Fresh critic agent reviews from a domain-skeptical persona.
- Actor revises before returning final.
- The critic prompt names domain-specific failure modes.

Reusable lesson: self-review in the same context is weak. A fresh critic with a different job catches subtle, plausible-sounding errors.

## Pattern 5: Progressive Disclosure And Agent Experience

The data-agent loop repeatedly found that helpers only help when the agent can discover them early.

- Level 0: tiny always-loaded index and top helper imports.
- Level 1: reference docs loaded on demand.
- Level 2: live inspection only when needed.

Reusable lesson: every new concept is a tax. Prefer one flag on an existing tool over a new tool, richer return values over investigation loops, and a short helper index over buried docs.
