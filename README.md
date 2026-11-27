# Rule Bucket

RobLemon.net app `rulebucket`, created from `roblemon-app-template` (version in
`.copier-answers.yml`). Sign-in, entitlements, database, UI and security come from the
template; rules for working here are in `AGENTS.md`.

A signed-in host opens a **bucket** on a big screen. Players join from their phones by
QR code or a 5-letter code (no account needed) and drop in slips: rules, consequences,
questions, dares. The host draws them at random with an animated reveal; every slip stays
secret until drawn.

| Where | What |
| --- | --- |
| `/` | Start a bucket (signed in), your buckets, join box |
| `/buckets/<code>` | Host big screen: QR, code, bucket, draw (Space), live activity |
| `/buckets/<code>/manage` | Host only: every slip, players, settings, history (keep off the big screen) |
| `/join`, `/j/<code>` | Players enter the code, then pick a name |
| `/p/<code>` | Player phone screen: write a slip, see what was just drawn |

Code: `app/buckets/` (`service.py` rules, `host.py` and `play.py` routes, `players.py`
session seats, `links.py` QR); pages in `app/templates/host/` and `play/`; animations in
`app/static/js/` and `app/static/css/app.css`.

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

### Test with phones on your Wi-Fi

Phones can't reach `localhost`. Find your PC's address (`ipconfig`, "IPv4 Address"), set
`JOIN_BASE_URL=http://<that address>:5003` in `.env`, and run with `--host 0.0.0.0`
(allow Python through Windows Firewall when asked). Open the host screen on
`http://localhost:5003` as usual; the QR code then points phones at your PC.

```powershell
.venv\Scripts\python.exe -m flask --app wsgi run --debug --host 0.0.0.0 --port 5003
```

## Checks (CI runs the same)

```powershell
.venv\Scripts\python.exe -m ruff check .; .venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m mypy; .venv\Scripts\python.exe -m pytest
```

## Template updates

`py -m copier update` (see `roblemon-portal/docs/NEW_APP_FROM_TEMPLATE.md`).

## Production

`https://rulebucket.roblemon.net`, on the platform server with nginx, systemd and
gunicorn on port 8002 (P:D-005, D-011). The files and production settings are in
`deploy/README.md`; the server steps are in `roblemon-portal/deploy/README.md` §13.
