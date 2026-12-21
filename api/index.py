"""Vercel/serverless entrypoint for the QuickBasket API."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from copilot.api import create_app

app = create_app()
