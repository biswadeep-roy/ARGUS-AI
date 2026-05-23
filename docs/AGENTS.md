# Agents & tools

Six agents, each narrow-scoped, with explicit `max_iter` and
`max_execution_time` guards.

| # | Agent | Why it exists | Tools |
|---|---|---|---|
| 1 | Diff Architect | Structural map of the diff, AST-aware | `tree_sitter_tool` |
| 2 | Security Auditor | Real SAST: SQLi, command injection, secrets | `semgrep`, `bandit`, `secret_scanner`, `dependency_scanner` |
| 3 | Code Quality Critic | Lint, dead code, complexity | `ruff`, `complexity` |
| 4 | Test Coverage Analyst | New code without tests | `tree_sitter` (over test files) |
| 5 | Performance Reviewer | N+1, sync I/O in loops, hot-path costs | `complexity`, `tree_sitter` |
| 6 | Senior Synthesizer | Deduplicate, prioritise, write the review body | `knowledge_base` (RAG only — *not* GitHub-mutating tools) |

## Why so many agents

A single LLM trying to do everything produces bland, generic comments. Six
narrow agents with different system prompts and toolsets produce sharper,
more specific feedback — and the synthesizer's job is then to write
something coherent from those raw outputs. Recruiters specifically look
for systems that show this kind of decomposition.

## Tool design

`tree_sitter_tool` returns a structured analysis (functions, classes,
risky calls, parse errors). 30+ languages supported via the
`tree-sitter-languages` package — one dependency, no per-language wheels.

`semgrep_tool` shells out to the semgrep CLI with `--config=auto` plus our
own rules in `data/rules/`. Findings are mapped into the `Finding` schema
so every tool produces the same shape.

`bandit_tool` uses bandit programmatically (not subprocess) so we can plug
into the same schema cleanly.

`ruff_tool` subprocesses ruff with `--output-format=json` and maps the
codes to severity/category.

`secret_scanner` uses curated regex patterns for high-confidence matches
(AWS keys, Stripe keys, GitHub tokens, JWTs, Google API keys, Slack
tokens, PEM private keys). The detect-secrets library can be layered on
for higher recall in production.

`dependency_scanner` reads `requirements.txt` and `package-lock.json` and
matches against a small curated OSV-style index. Swap in a real OSV
client (https://osv.dev) by replacing the `scan()` function.

`complexity_tool` uses radon for Python (precise per-function cyclomatic
complexity) and a branch-density heuristic for everything else.

`github_tool` is the side-effectful tool. **It is deliberately kept out of
every agent's toolbox** — the runner uses it directly after the crew
finishes. This separates "what to say" (the LLM's job) from "do the POST"
(deterministic, type-checked, testable), and prevents an LLM hallucination
from publishing the wrong verdict to a live repo.

`knowledge_base_tool` does cosine retrieval against ChromaDB. The
synthesizer consults this for repo-specific conventions (e.g.
"this team prefers `httpx` over `requests`") if a `.argus/standards.md`
exists in the repo.

## Guardrails

- `max_iter` per agent caps tool-use loops (4-8 depending on agent).
- `max_execution_time` caps wall-clock per agent (120-300s).
- `max_rpm=30` on the crew limits OpenAI rate-limit pressure.
- Tools never raise to agents — they return `{"error": "..."}` JSON so
  agents can recover gracefully.
- The runner overrides any LLM `APPROVE` verdict if static analysis raised
  blocking findings.