# Twiggy Genie

Order food safely from any AI assistant, over MCP.

> Work in progress for India AI Open 2026, Round 2 (AI Engineer, Build).

## Run it locally

You need [uv](https://docs.astral.sh/uv/). It installs the right Python version for you.

```
uv sync
uv run uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/healthz. You should see `{"status":"ok","commit":"local"}`.

Settings come from environment variables. `.env.example` lists every one.

## Checks

```
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy app tests
```

GitHub runs the same checks on every push. Render deploys only when they pass.

## Feature status

| Feature | Status |
|---|---|
| Live skeleton with a health check | Built |
| M1 Accounts and profile | Not started |
| M2 Commerce API | Not started |
| M3 MCP server | Not started |
| M4 Genie agent | Not started |
| M5 Guardrails | Not started |
| M6 Evals | Not started |

## AI usage log

| Date | Part | How AI was used |
|---|---|---|
| 24 Dec | Project skeleton | Claude Code wrote the setup, health check, Dockerfile and CI, with tests. |
