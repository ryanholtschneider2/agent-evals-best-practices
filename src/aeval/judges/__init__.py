"""LLM judges. Each module is independent — import only what you need
so the package stays usable without the heavy deps.

Backends:

- `claude_code`: spawns a Claude Code agent via `claude-agent-sdk` with
  Read+Bash+Grep+Glob tool access, OAuth via `~/.claude/.credentials.json`.
  Same pattern as polymer-dev's `ClaudeCodeJudge`.
"""
