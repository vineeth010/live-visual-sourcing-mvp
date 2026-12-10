"""Vercel Python serverless entrypoint wrapping SourcingHandler from app.py."""

import sys
from pathlib import Path

ROOT_DIR = str(Path(__file__).resolve().parent.parent)
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app import SourcingHandler  # noqa: E402


class handler(SourcingHandler):
    """Vercel expects a class named `handler` inheriting from BaseHTTPRequestHandler."""
    pass
