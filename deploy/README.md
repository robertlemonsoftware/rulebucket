# Deploy stubs: PENDING P:D-005

Hosting and the reverse proxy are not decided yet (P:D-005: VPS + Caddy, VPS + Nginx,
or a PaaS). These files show the intended shape only. **Don't use them in production
until D-005 is answered** and they are reviewed (deployment is a security decision).

- `gunicorn.conf.py`: how the app is served (`gunicorn -c deploy/gunicorn.conf.py wsgi:app`).
  Gunicorn is not a dependency yet; it is added with the deploy step.
- `Caddyfile.example`: proxy route for one app if D-005 picks Caddy.

Open points for D-005: proxy headers (Werkzeug `ProxyFix` or not), the port per app,
where `.env` and the SQLite file live, the service manager (systemd), backups.
