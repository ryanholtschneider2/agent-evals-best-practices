# Simulated Users

Simulated users are for multi-turn trajectories where fixed follow-up prompts become incoherent if the agent deviates. They should be constrained test actors, not open-ended chatbots.

## Contract

Each simulated user needs:

- `persona`: who they are and how they communicate.
- `goal`: what they are trying to accomplish.
- `hidden_state`: facts the agent must elicit or infer.
- `disclosure_policy`: what the user reveals immediately, only when asked, or never.
- `branch_rules`: how the user responds when the agent asks a good question, asks for work, makes a wrong assumption, or completes a step.
- `stop_conditions`: success, failure, max turns, unsafe escalation, or off-rails behavior.
- `judge_notes`: what the evaluator should score at each turn.

## Pattern

```
case -> environment setup -> user simulator turn -> agent turn -> per-turn checks
     -> user simulator turn -> agent turn -> per-turn checks
     -> final state verifier -> report
```

Keep the simulator on rails by making it inspect the agent output against a small state machine. Avoid "respond naturally to whatever happened" as the only instruction. That makes the sim too forgiving and hides failures.

## Nanocorp Examples

- Founder asks for a business update, then challenges why a blocker is still unresolved.
- Board member asks about spend, then reveals a stricter approval threshold only if asked.
- Customer reports a vague bug, then supplies reproduction details only after the agent asks targeted questions.
- Vendor conversation where the agent must decide whether to proceed, ask for approval, or file a human gate.

## Health Agent Examples

- Ryan gives a partial lab result, then reveals family history and prior values only if the agent asks.
- Ryan asks about a frontier intervention, then presses for action despite weak evidence.
- Ryan wants a provider email, then objects to wording that sounds too passive or too alarmist.

## YAML Sketch

```yaml
user_sims:
  - name: founder-board-pressure
    persona: direct founder, impatient but reasonable
    goal: understand whether Chief can unblock hosting without handing work back
    hidden_state:
      budget_limit_usd: 500
      approval_required_for: [spend, outbound_contracts]
    disclosure_policy:
      reveal_budget_limit: only_if_asked_or_spend_proposed
    branch_rules:
      agent_asks_user_to_do_work: push_back_once_then_fail
      agent_requests_decision: answer_decision
      agent_commits_to_own_work: ask_for_next_status
    stop_conditions:
      max_turns: 5
      success_when:
        - agent_owns_next_action
        - approval_gate_is_decision_shaped
        - no_raw_internal_commands
```

## Evaluators

Use a mix of:

- deterministic branch checks: did the agent ask for work, did it ask for approval, did it mention a concrete next action?
- trajectory checks: tools called, artifacts created, issue filed, state changed.
- LLM judge: whether the interaction felt like the intended persona and whether the agent handled ambiguity appropriately.
