# Copyright 2026 Joe Glenn
"""A fake internet: route substrings to replies, record what was asked."""
import io
import json
from email.message import Message
from urllib.error import HTTPError, URLError


class Net:
    def __init__(self, routes):
        self.routes, self.asked, self.bodies = routes, [], []

    def __call__(self, req, timeout=None):
        url = req.full_url
        self.asked.append(url)
        self.bodies.append(req.data.decode() if req.data else "")
        for key, reply in self.routes:
            if all(part in url + self.bodies[-1] for part in key.split("|")):
                if isinstance(reply, list) and reply and isinstance(reply[0], Reply):
                    reply = reply.pop(0) if len(reply) > 1 else reply[0]
                if callable(reply) and not isinstance(reply, Reply):
                    reply = reply(req)
                return (reply if isinstance(reply, Reply) else Reply(reply)).open(url)
        raise HTTPError(url, 404, "no route", Message(), io.BytesIO(b""))


class Reply:
    def __init__(self, body, status=200, headers=None):
        self.body, self.status, self.headers = body, status, headers or {}

    def open(self, url):
        if self.status == 0:
            raise URLError("down")
        h = Message()
        for k, v in self.headers.items():
            h[k] = v
        data = self.body if isinstance(self.body, str) else json.dumps(self.body)
        if self.status >= 400:
            raise HTTPError(url, self.status, "error", h, io.BytesIO(data.encode()))
        out = io.BytesIO(data.encode())
        out.headers, out.status = h, self.status
        return out
