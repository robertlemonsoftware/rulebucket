"""Entry point: `flask --app wsgi run` (dev) and Gunicorn `wsgi:app` (prod, pending D-005)."""

from app import create_app

app = create_app()
