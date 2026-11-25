"""Gunicorn settings. PENDING P:D-005 (hosting/proxy): a stub, not reviewed for production.

Run: gunicorn -c deploy/gunicorn.conf.py wsgi:app
"""

# Only the local reverse proxy may connect. Port: one per app, fixed by D-005.
bind = "127.0.0.1:8001"
# SQLite with WAL: a few sync workers are plenty for a small app.
workers = 2
timeout = 30
# Logs to stdout/stderr for the service manager to collect.
accesslog = "-"
errorlog = "-"
# PENDING D-005: trust X-Forwarded-* only from the proxy on this host.
forwarded_allow_ips = "127.0.0.1"
