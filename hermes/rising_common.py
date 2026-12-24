# Copyright 2026 Joe Glenn
"""Shared by Rising's Hermes jobs, which run on the Inference Provider. Each setting is an environment variable."""
import json
import os
import urllib.request
from pathlib import Path


def path_setting(name, default):
    return Path(os.environ.get(name) or default).expanduser()


SITE = (os.environ.get("RISING_URL") or "http://127.0.0.1:8620").rstrip("/")
TOKEN_FILE = path_setting("RISING_TOKEN_FILE", "~/.config/rising/token")


def call(path, body=None):
    token = TOKEN_FILE.read_text().strip()
    req = urllib.request.Request(f"{SITE}/api/provider/{path}", json.dumps(body).encode() if body is not None else None,
                                 {"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)
