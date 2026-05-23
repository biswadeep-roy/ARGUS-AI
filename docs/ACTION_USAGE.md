# GitHub Action usage

Drop ArgusAI into any repo's CI with a single workflow file. No
infrastructure required — the action runs on the GitHub-hosted runner and
posts the review back via the workflow's `GITHUB_TOKEN`.

## Minimal workflow

`.github/workflows/argus.yml`:

```yaml
name: ArgusAI review

on:
  pull_request:
    branches: [main]

jobs:
  argus:
    runs-on: ubuntu-latest

    permissions:
      contents: read
      pull-requests: write

    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
          cache: pip

      - uses: biswadeep-roy/argus-ai/action@v1
        with:
          openai-api-key: ${{ secrets.OPENAI_API_KEY }}
          fail-on-severity: high
```

## Inputs

| Name | Default | Description |
|---|---|---|
| `github-token` | `${{ github.token }}` | Token for posting the review. Workflow `GITHUB_TOKEN` is fine. |
| `openai-api-key` | _required_ | LLM API key. |
| `llm-model` | `gpt-4o-mini` | Any model litellm understands. |
| `fail-on-severity` | `high` | `none` / `critical` / `high` / `medium` / `low` / `nit`. |

## Outputs

| Name | Example |
|---|---|
| `verdict` | `APPROVE` / `REQUEST_CHANGES` / `COMMENT` |
| `findings_count` | `7` |
| `blocking_count` | `2` |

Use them in downstream steps, e.g.:

```yaml
- name: Tell Slack
  if: steps.argus.outputs.verdict == 'REQUEST_CHANGES'

  run: ./scripts/notify_slack.sh "ArgusAI blocked PR ${{ github.event.pull_request.number }}"
```

## Caveats

- The action runs every analyser inside the runner. Reviews take 30-90
  seconds depending on repo size and the LLM model chosen.

- For very large repos, prefer the GitHub App deployment so the heavy
  work happens on your own infrastructure.