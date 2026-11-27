# App: instructions for AI assistants

This app was created from `roblemon-app-template` (P:R-005). Platform rules (identity,
design system, Windows/PowerShell, token budget) are in the workspace `../AGENTS.md`
and apply here; this file wins for anything app-specific. `P:` refers to the portal's
tracking (`../roblemon-portal/docs/tracking/`), plain IDs to this app's `docs/tracking/`.

## Stack

Python 3.13, Flask 3 (factory `app.create_app`), SQLAlchemy Core + Alembic, SQLite,
Flask-WTF (CSRF), uv lock file (D-012), pytest, ruff, mypy (strict), bandit, pip-audit.

## Commands (Windows 11, PowerShell; Rob runs them)

uv may not be on PATH: use `py -m uv ...` for locking and the venv's Python for the rest.

```powershell
py -m uv sync --locked                                   # create/refresh .venv
Copy-Item .env.example .env                              # then fill in every value
.venv\Scripts\python.exe -m flask --app wsgi migrate     # create/upgrade DATABASE_PATH
.venv\Scripts\python.exe -m flask --app wsgi run --debug --port 5003
.venv\Scripts\python.exe -m pytest tests\test_buckets.py -k draw   # narrowest test first
# full check (same as CI)
.venv\Scripts\python.exe -m ruff check .; .venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m mypy; .venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m bandit -q -c pyproject.toml -r app; .venv\Scripts\python.exe -m pip_audit
```

Adding a dependency: edit `pyproject.toml`, run `py -m uv lock`, then `py -m uv sync`
(or `.venv\Scripts\python.exe -m pip install <pkg>`). Commit `uv.lock` with it; CI runs
`uv sync --locked` and fails if they disagree. pre-commit (`.venv\Scripts\python.exe -m
pre_commit install`) runs ruff and file hygiene on commit; mypy and pytest run in CI.

## Rules

- Config comes only from the environment via `app/config.py`; a missing or blank
  required var stops startup. Never log or print config values.
- Template-owned plumbing (`app/vendor/`, `app/auth/`, `app/security.py`, `app/db.py`,
  `app/meta.py`, `app/static/ui/`, `app/templates/ui/`, tooling config, `.github/`) is
  changed in the template, not in apps. `app_meta.toml` and `.copier-answers.yml` are
  written by copier: never edit them by hand.
- Every route declares exactly one access rule: `@public`, `@login_required` or
  `@entitled("key")` (P:D-009); undeclared routes are refused. Read limits with
  `entitlement(key, default=<least privileged>)` and enforce them by counting in the
  app. Call `recheck(force=True)` before an action that uses up a limit or is sensitive.
- Import the portal client only from `app/auth/client.py`, never from `app/vendor/`
  (P:D-027). Tests never hit the network: use the `portal` fixture (`tests/fake_portal.py`).
- Data: SQLAlchemy Core only (no ORM), tables in `app/models.py`, every schema change an
  Alembic revision in `migrations/versions/` (`NNNN_snake_case.py`). Key user rows by `sub`.
- UI: pages extend `layout.html`; use `ui/macros.html` and tokens only. Never edit
  `app/static/ui/` or `app/templates/ui/` (vendored, P:D-006): they change in the template
  and arrive with `copier update`. Look: HUD-lite (P:D-033, `../roblemon-portal/docs/DESIGN_LANGUAGE.md`).
- Every POST form includes `csrf_token()`. No inline `<script>` without
  `nonce="{{ csp_nonce() }}"` and no inline styles (CSP, P:D-031).
- Slip text is secret until drawn: never send `slips.body` to the host screen's state
  endpoint or any page other than `/buckets/<code>/manage` and a draw
  (`tests/test_buckets.py::test_stage_state_never_sends_undrawn_text`). The one exception
  is a player's own slips, sent only to that player (`/p/<code>/mine`, D-010).
- Animations live in `app/static/js/` and `app.css`; every one must check `RB.reduced`
  and set user text with `textContent` only.
- Production: nginx + systemd + gunicorn on the platform server (P:D-005, D-011);
  `deploy/README.md` lists the files. Changing them is a deployment decision for Rob.

## Tracking

Log as you go in `docs/tracking/`: `BUGS.md` (B-xxx), `DECISIONS.md` (D-xxx; anything
touching auth, tokens, cookies, redirects, entitlements or deployment is a decision for
Rob, never a guess), `ROADMAP.md` (R-xxx; holds the new-app checklist). Never delete
entries; close them with a status and date. Cross-app items (anything another app could
reuse) go to the portal's tracking with Area `infra`, `ui`, `sso` or `ai-workflow`.
Update `CHANGELOG.md` with every change.
