# Deploy files (P:D-005: nginx + systemd + gunicorn on one Oracle VPS)

The server setup, first install and day-to-day commands are in the platform runbook:
`roblemon-portal/deploy/README.md` (§13 "Adding another app" uses Rule Bucket as its
example). This folder holds only Rule Bucket's part.

| File | Installed as |
| --- | --- |
| `gunicorn.conf.py` | used in place by the service (`127.0.0.1:8002`, 1 worker, threads) |
| `rulebucket.service` | `/etc/systemd/system/rulebucket.service` |
| `nginx-rulebucket.roblemon.net.conf` | `/etc/nginx/sites-available/rulebucket.roblemon.net` |
| `rulebucket.env.example` | template for `/etc/roblemon/rulebucket.env` (root:rulebucket 0640) |

Production settings that matter here:

- `APP_ENV=prod` (Secure cookie, HSTS) and `PROXY_FIX_HOPS=1` (client IP and https
  scheme from nginx, D-011), so join links and QR codes say `https://`. nginx adds no
  security headers for this site: the app sends its own.
- `JOIN_BASE_URL` stays unset: it is only for testing with phones on the LAN.
- One gunicorn worker with 16 threads: the host screen and every phone poll (D-003).
- Data lives only in `/var/lib/rulebucket`; the service can't write anywhere else.
