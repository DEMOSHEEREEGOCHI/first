# AGENTS.md

## Current State

Docs-only repo: only `README.md` and `.gitignore` exist. Everything in README's "Project Structure (planned)" is a target layout, not implemented code yet. There is no `requirements.txt`, `.env.example`, `config.py`, `main.py`, or test suite. Do not assume commands or modules in README exist until you create them.

## Project

Telegram bot (Russian MVP) monitoring Aviasales/Travelpayouts flight prices. Planned stack: Python 3.12+, aiogram 3.x, APScheduler (`AsyncIOScheduler`), aiohttp, SQLite (`aiosqlite` or `sqlite3`), python-dotenv. Intended layout: `main.py` (entrypoint), `config.py` (all settings/env), `bot/` (handlers, keyboards, notifications), `services/` (aviasales client, price_monitor), `storage/` (db, models).

## Hard Constraints (from README)

- Aviasales API only; do not add other travel APIs (Skyscanner, Kiwi, etc.).
- Check interval must never be more frequent than 30 minutes (rate limits + 7-day cached data, not live prices).
- Aviasales rates: 60 req/min typical; handle `429` and network timeouts with exponential backoff retry; log other `4xx` and do not retry endlessly.
- Secrets only via `os.getenv` / python-dotenv; never commit `.env` or tokens. Token goes in `X-Access-Token` header or `token` param.
- API response shape: `{ "success": bool, "data": ..., "error": ... }`; currency RUB.
- Async everywhere I/O happens; no blocking calls (`requests`, `time.sleep`) in async handlers.
- Type hints on API/DB functions; `logging` instead of `print`.
- DB schema changes require a migration or explicitly agreed DB recreation.
- Do not rewrite `config.py` without need; it is the single settings entrypoint.

## Commands (planned — verify before using)

- `pip install -r requirements.txt`
- `python main.py`
- Copy `.env.example` to `.env`, set `TELEGRAM_BOT_TOKEN` and `AVIASALES_API_TOKEN`.
- Tests: `pytest` or `python -m unittest` (README prefers these; no test runner configured yet).

## Testing Expectations

- Unit-test pure functions (price comparison, API response parsing, notification formatting).
- Mock all network calls; never hit the real API in tests.
- Test `storage/db.py` CRUD against in-memory SQLite (`:memory:`).

## TDD Protocol (non-negotiable)

- Every feature or bug fix starts with a failing test (RED).
- No production code until a test exists and fails for the right reason.
- RED → GREEN → REFACTOR: minimal code to pass, then refactor without changing behavior.
- Do not declare a task complete if new code has no corresponding test.
- Pure refactoring with no behavior change: explain why TDD does not apply and get approval first.

## Workflow

- Tasks touching more than one file: propose a plan first, wait for approval, then implement.
- After each meaningful change, list modified files and summarize the diff.
- Never commit or push without explicit user instruction.
- If a task is ambiguous, ask before guessing. Do not invent APIs, function names, or requirements.

## Scope Discipline

- Do not refactor files outside the current task's scope in the same change.
- Do not rename existing functions or classes without explicit approval.
- Do not add dependencies outside README's Tech Stack.
- Create files only as needed for the current task; do not scaffold the entire planned structure upfront.

## Language Rules

- Telegram messages shown to users: Russian.
- Code, identifiers, comments, log messages, commit messages: English.
- Replies in chat: Russian unless the user writes in English.

## Scheduler Rules (APScheduler)

- Use `AsyncIOScheduler`, timezone `Europe/Moscow` unless the user specifies otherwise.
- Persist jobs across restarts (job store backed by SQLite or equivalent); in-memory scheduler is not acceptable for active watches.
- Guard against overlapping runs for the same watch (skip if previous check is still running).

## Tooling (planned)

- Linter: `ruff check .` — write code compatible with default ruff rules.
- Type checker: `mypy .` — type hints on all public functions in `services/` and `storage/`.
- Use .venv\Scripts\python -m pytest as venv

## Configuration & Constants

- All configurable defaults and module-level constants live in `config.py` as `DEFAULT_*` constants. `config.py` is the single source of truth for: DB path, HTTP timeouts, retry counts, retry delays, and any future settings.
- Before adding a new constant or default value: check `config.py` first. It may already exist.
- New constants/defaults MUST be added to `config.py` first, then imported where needed. Never hardcode a default inline in another module (e.g., `timeout=10.0` in `services/aviasales.py` is forbidden — import `DEFAULT_REQUEST_TIMEOUT_SECONDS` from `config`).
- Constants that must be overrideable via environment: `load_settings()` reads them with `os.getenv(NAME, "") or DEFAULT_*`. Do not rely on implicit fallback.
- Tests for defaults live in `tests/test_config.py`. Prefer literal values in assertions to anchor the contract — a change to the default should break the test and prompt review. Use `config.DEFAULT_*` in tests only when the value is genuinely expected to change.
- `services/aviasales.py` `__init__` parameters like `timeout_seconds`, `max_retries`, `base_delay_seconds` must default to the corresponding `DEFAULT_*` constants from `config.py`, not to literal values.