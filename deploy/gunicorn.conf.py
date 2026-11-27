"""Gunicorn settings for rulebucket.roblemon.net (P:D-005).

Run by systemd (deploy/rulebucket.service):
    gunicorn -c deploy/gunicorn.conf.py wsgi:app
"""

# Only nginx on this host connects. Ports: portal 8000, SquadStream 8001, Rule Bucket 8002.
bind = "127.0.0.1:8002"
# One process (D-011); threads serve the polling phones and the big screen (D-003).
# SQLite WAL + busy_timeout handles the writers.
workers = 1
worker_class = "gthread"
threads = 16
timeout = 30
graceful_timeout = 20
keepalive = 5
# Logs to stdout/stderr; journald collects them (journalctl -u rulebucket).
accesslog = "-"
errorlog = "-"
# nginx on this host sets X-Forwarded-*; the app trusts one hop via PROXY_FIX_HOPS=1.
forwarded_allow_ips = "127.0.0.1"
