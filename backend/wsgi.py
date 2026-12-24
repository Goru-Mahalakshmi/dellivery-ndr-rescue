"""Gunicorn WSGI entrypoint (keeps importing backend.app side-effect free for tests)."""
from backend.app import create_app

app = create_app()
