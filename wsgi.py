"""Entry point: `flask --app wsgi run` (dev) and Gunicorn `wsgi:app` (prod, P:D-005)."""

from app import create_app

app = create_app()
