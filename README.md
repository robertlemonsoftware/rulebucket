# Rule Bucket

RobLemon.net app `rulebucket`, created from `roblemon-app-template` (version in
`.copier-answers.yml`). Sign-in, entitlements, database, UI and security come from the
template; rules for working here are in `AGENTS.md`.

## Run it locally (Windows 11, PowerShell)

```powershell
py -m uv sync --locked                       # .venv with the locked dependencies
Copy-Item .env.example .env                  # then fill in every value
.venv\Scripts\python.exe -m flask --app wsgi migrate
.venv\Scripts\python.exe -m flask --app wsgi run --debug --port 5003
```

Open `http://localhost:5003`. The app must be registered on the dev portal
(`http://localhost:5000/admin/apps/new`) with callback
`http://localhost:5003/auth/callback`.

## Checks (CI runs the same)

```powershell
.venv\Scripts\python.exe -m ruff check .; .venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m mypy; .venv\Scripts\python.exe -m pytest
```

## Delete the example feature

The example (`/items`) shows a yes/no entitlement gate and a number limit enforced by
counting rows. Once your first real route exists, delete:

1. `app/example/`, `app/templates/example/` and `tests/test_example.py`.
2. The two lines marked "example feature" in `app/__init__.py`.
3. The "Example items" link in `app/templates/public/index.html`.
4. The `items` table: rename it for your app, or remove it from `app/models.py` and
   add an Alembic revision that drops it.
5. The `example_feature` and `example_max_items` entitlements on the portal.

## Template updates

`py -m copier update` (see `roblemon-portal/docs/NEW_APP_FROM_TEMPLATE.md`). Deploy
files in `deploy/` are stubs until the hosting decision (P:D-005).
