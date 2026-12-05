# AGENTS.md

UU ITE Provision Status Assistant. `prd.md` is the source of truth for scope and behavior. If a request conflicts with it, say so and ask before writing code.

## Core rule

Write the least code that fully meets the requirement and passes its tests. Minimal means less to read and maintain, not shorter lines or skipped checks.

Before writing code, stop at the first step that solves the problem:

1. Not required by `prd.md` or the task: do not build it.
2. Already in this repository: reuse it.
3. Covered by the Python standard library: use it.
4. Covered by PostgreSQL, FastAPI, Pydantic, LangGraph, or another installed dependency: use it.
5. Otherwise, write the smallest readable implementation.

## Keep it small

- No abstraction, base class, factory, or interface until a second real use exists.
- No wrapper that only forwards a call. Exception: `app/tools/web_search.py` isolates the beta MCP API.
- Prefer plain functions. Use classes for state or schemas.
- No new config option, flag, or parameter that nothing uses.
- No new dependency without asking. Confirm the package exists and is maintained, then pin it.
- Change only what the task needs. No drive-by refactors.
- Delete code your change made unused.
- No dense one-liners or clever tricks.

## Never cut these to save lines

- Validation at boundaries: API input, LLM output, web results, config at startup.
- Timeouts on every database, LLM, and MCP call.
- Limits on results, retries, and loops (see `prd.md` section 11).
- Defined behavior for every failure (section 12). No bare `except`, no silent `pass`.
- Guards (section 8.1). A guard error stops the request.
- Parameterized SQL. No string-built SQL, shell commands, or paths.
- Secrets from environment variables only. No secrets, question text, or personal data in logs.
- Tests.

## Working method

1. Read the related code and tests first.
2. For a change touching more than one module, state a short plan.
3. Write or update a test that fails without the change.
4. Implement.
5. Run the checks below and fix failures at the root cause.
6. Report what changed, which commands ran with their results, and what was not verified.

## Testing

- Test the success path and the relevant failure paths.
- Unit tests make no network calls. Fake the LLM and MCP.
- Test database behavior against real PostgreSQL, not SQLite.
- Never delete, skip, or weaken a test to make it pass.
- Never say code works unless you ran it. Otherwise write "not run".
- Never invent test results, performance numbers, or API signatures. Check the installed version or its documentation.

## Checks

These assume `uv`, `ruff`, and `pytest`. Add them during project setup.

```bash
uv run ruff format --check .
uv run ruff check .
uv run pytest
```

## Style

- Python with type hints. Follow existing patterns.
- Comments explain intent, constraints, or edge cases, in one line. Do not restate code.
- No decorative separators, emoji, or long dashes in code, comments, or commit messages.

## Project layout

```text
app/api/         routes and schemas
app/graph/       state, nodes, routing
app/retrieval/   hybrid search, status lookup
app/tools/       web_search.py
app/ingestion/   parse, chunk, load
app/config.py    validated configuration
migrations/      each with a down migration
data/            reviewed provision history
evals/
tests/
```

Create a folder or file only when it has code.

## Project rules

- Provision status comes from SQL. The LLM never decides or overrides it.
- Web results never write to the database.
- Do not invent legal text, article numbers, or dates. Missing data is marked `unverified`.

## Ask first

- Adding a dependency or service
- Changing the database schema or API contract
- Changing guard behavior or allowed domains
- Deleting data or editing the provision history
- Committing or pushing

## Done means

The requirement in `prd.md` is met, the checks pass, failure paths are tested, and no unused code remains.
