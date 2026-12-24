# Copyright 2026 Joe Glenn
import http.client
import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from unittest import mock
from zoneinfo import ZoneInfo

from rising import server
from rising.db import DB

SITE = "myserver.example.ts.net"


class FakeLLM:
    up = True
    summary_model = category_model = "a"

    def models(self):
        return ["a", "b"] if self.up else None

    def test(self, model):
        return {"ok": True, "seconds": 0.1, "text": model}

    def categorize(self, rows):
        return {r["n"]: 1 for r in rows}


class Api(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.db = DB(os.path.join(d.name, "r.db"))
        self.addCleanup(self.db.close)
        self.llm = FakeLLM()
        self.http = server.make_server(("127.0.0.1", 0), self.db, lambda: self.llm, "sekrit", f"{SITE}, MyServer,myserver.local")
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.host = f"127.0.0.1:{self.http.server_port}"

    def call(self, method, path, body=None, host=None, origin="same", token=None, raw=None, kind="application/json"):
        host = host or self.host
        head = {"Host": host}
        if origin:
            head["Origin"] = f"http://{host}" if origin == "same" else origin
        if token:
            head["Authorization"] = f"Bearer {token}"
        data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
        if data is not None:
            head["Content-Type"] = kind
        c = http.client.HTTPConnection("127.0.0.1", self.http.server_port, timeout=5)
        try:
            c.request(method, path, data, head)
            r = c.getresponse()
            text, self.headers = r.read().decode(), r.headers
        finally:
            c.close()
        try:
            return r.status, json.loads(text)
        except ValueError:
            return r.status, text

    save = {"kind": "repo", "id": "a/b", "data": {"desc": "x"}}

    def test_hosts(self):
        for good in (SITE, SITE + ":8444", "myserver:8620", "myserver.local:8620", "192.168.50.10:8620", "10.0.0.5", "localhost"):
            self.assertEqual(self.call("GET", "/healthz", host=good)[0], 200, good)
        for bad in ("evil.example", "8.8.8.8", "myserver.evil.example", "192.168.50.10.evil.example", ""):
            self.assertEqual(self.call("GET", "/healthz", host=bad or " ")[0], 403, bad)

    def test_write_from_another_site_is_403(self):
        for origin in ("https://evil.example", None, "null"):
            self.assertEqual(self.call("POST", "/api/save", self.save, origin=origin)[0], 403)
        self.assertEqual(self.call("POST", "/api/save", self.save, kind="text/plain")[0], 415)
        self.assertEqual(self.db.saved(), [])

    def test_wrong_token_is_401(self):
        for token in (None, "nope", "s\u00e9krit"):
            self.assertEqual(self.call("GET", "/api/provider/alerts", token=token)[0], 401)
        self.assertEqual(self.call("GET", "/api/provider/alerts", token="sekrit"), (200, []))

    def test_an_empty_configured_token_opens_nothing(self):
        self.http.token = ""
        self.assertEqual(self.call("GET", "/api/provider/alerts", token="")[0], 401)

    def test_note_and_shelf_round_trip(self):
        self.assertEqual(self.call("POST", "/api/save", self.save)[0], 200)
        self.call("PATCH", "/api/save", {"kind": "repo", "id": "a/b", "note": "hi"})
        self.call("PATCH", "/api/save", {"kind": "repo", "id": "a/b", "shelf": "Try"})
        s = self.call("GET", "/api/saved")[1]["saved"][0]
        self.assertEqual((s["note"], s["shelf"], s["data"]), ("hi", "Try", {"desc": "x"}))
        self.assertEqual(self.call("GET", "/api/provider/tries", token="sekrit")[1], [{"kind": "repo", "id": "a/b"}])
        self.call("DELETE", "/api/save", {"kind": "repo", "id": "a/b"})
        self.assertEqual(self.call("GET", "/api/saved")[1]["saved"], [])

    def test_bad_input_is_400(self):
        for method, path, body in (("POST", "/api/save", {**self.save, "kind": "x"}), ("POST", "/api/save", {**self.save, "id": 3}),
                                   ("POST", "/api/save", []), ("POST", "/api/save", {"kind": "repo", "id": "a/b", "data": "x"}),
                                   ("PATCH", "/api/save", {"kind": "repo", "id": "a/b", "shelf": "Bin"}),
                                   ("POST", "/api/category", {"repo": "a/b", "category": 15}),
                                   ("POST", "/api/category", {"repo": "a/b", "category": True}),
                                   ("POST", "/api/category", {"repo": "../x/y", "category": 1})):
            self.assertEqual(self.call(method, path, body)[0], 400, (path, body))
        self.assertEqual(self.call("POST", "/api/save", raw=b"{")[0], 400)
        self.assertEqual(self.call("PATCH", "/api/save", {"kind": "repo", "id": "no/pe", "note": "x"})[0], 404)

    def test_oversized_body_is_413(self):
        self.assertEqual(self.call("POST", "/api/save", raw=b"x" * (256 * 1024 + 1))[0], 413)

    def test_path_traversal_is_404(self):
        for p in ("/../secrets/rising.env", "/%2e%2e/secrets/rising.env", "/static/../server.py", "/rising.db"):
            self.assertEqual(self.call("GET", p)[0], 404, p)

    def test_page_and_security_headers(self):
        self.assertEqual(self.call("GET", "/")[0], 200)
        self.assertEqual(self.headers["Content-Security-Policy"],
                         "default-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.assertEqual(self.headers["X-Content-Type-Options"], "nosniff")

    def test_days(self):
        self.assertEqual(self.call("GET", "/api/day/latest")[0], 404)
        for d in ("2026-12-23", "2026-12-24"):
            for page in ("halo:today", "halo:discover", "halo:engines", "cuda:today"):
                self.db.put_snapshot(d, page, {"d": d})
        self.db.put_source("repos", error="503")
        got = self.call("GET", "/api/day/latest")[1]
        self.assertEqual((got["date"], got["machines"]["halo"]["today"], got["machines"]["cuda"]["discover"], got["sources"]["repos"]["error"]),
                         ("2026-12-24", {"d": "2026-12-24"}, None, "503"))
        self.assertEqual(self.call("GET", "/api/day/2026-12-23")[1]["date"], "2026-12-23")
        self.assertEqual(self.call("GET", "/api/day/2026-12-01")[0], 404)
        self.assertEqual(self.call("GET", "/api/days")[1], ["2026-12-24", "2026-12-23"])

    def test_hide_and_show_again(self):
        body = {"kind": "model", "id": "a/b"}
        self.call("POST", "/api/hide", body)
        self.assertEqual(self.call("GET", "/api/saved")[1]["hidden"], [body])
        self.call("DELETE", "/api/hide", body)
        self.assertEqual(self.call("GET", "/api/saved")[1]["hidden"], [])

    def test_stars_say_when_no_login_is_set(self):
        for login in ("", "someone"):
            with mock.patch.object(server.stars, "LOGIN", login):
                self.assertEqual(self.call("GET", "/api/stars")[1]["login"], bool(login))

    def test_move_a_star_and_undo(self):
        self.db.put_stars([{"n": "a/b"}])
        self.db.set_category("a/b", 2, "model")
        self.call("POST", "/api/category", {"repo": "a/b", "category": 6})
        s = self.call("GET", "/api/stars")[1]
        self.assertEqual((s["stars"][0]["k"], s["stars"][0]["by"], len(s["categories"])), (6, "you", 15))
        self.call("DELETE", "/api/category", {"repo": "a/b", "category": 2})
        self.assertEqual(self.call("GET", "/api/stars")[1]["stars"][0]["by"], "model")

    def test_settings(self):
        got = self.call("GET", "/api/settings")[1]
        self.assertEqual((got["models"], got["provider_reachable"], got["sorting"]), (["a", "b"], True, False))
        self.assertEqual(self.call("POST", "/api/settings", {"summary_model": "zzz"})[0], 400)
        self.assertEqual(self.call("POST", "/api/settings", {"summary_model": "b"})[0], 200)
        self.assertEqual(self.db.get_setting("summary_model"), "b")
        self.assertEqual(self.call("POST", "/api/settings/test", {"model": "b"})[1]["text"], "b")
        self.assertEqual(self.call("POST", "/api/settings/test", {"model": "zzz"})[0], 400)
        self.llm.up = False
        self.assertFalse(self.call("GET", "/api/settings")[1]["provider_reachable"])
        for path, body in (("/api/settings", {"summary_model": "b"}), ("/api/settings/test", {"model": "b"}), ("/api/settings/resort", {})):
            self.assertEqual(self.call("POST", path, body)[0], 503, path)

    def test_inventory_and_leads(self):
        inv = {"models": ["m"], "engines": {"Gufo": "1"}}
        self.assertEqual(self.call("POST", "/api/provider/inventory", inv, token="sekrit", origin=None)[0], 200)
        self.assertEqual(self.db.source("inventory")["data"], {**inv, "speeds": {}})
        self.assertEqual(self.call("POST", "/api/provider/inventory", {"models": 3}, token="sekrit")[0], 400)
        leads = [{"repo": "a/b", "why": "w", "machine": "cuda"}, {"repo": "../x", "why": "w", "machine": "halo"},
                 {"repo": "e/f", "why": "w", "machine": "mac"}, {"repo": "c/d", "machine": "halo"}, 5]
        self.assertEqual(self.call("POST", "/api/provider/leads", leads, token="sekrit")[1], {"ok": True, "kept": 1})

    def test_alerts_and_ack(self):
        self.db.add_alert("k", "t")
        a = self.call("GET", "/api/provider/alerts", token="sekrit")[1]
        self.call("POST", "/api/provider/ack", {"ids": [a[0]["id"]]}, token="sekrit")
        self.assertEqual(self.call("GET", "/api/provider/alerts", token="sekrit")[1], [])


class Schedule(unittest.TestCase):
    def at(self, *a):
        return datetime(*a, tzinfo=timezone.utc)

    @mock.patch.object(server, "HOME", ZoneInfo("UTC"))
    def test_runs_once_per_day_and_after_restart(self):
        self.assertIsNone(server.due(self.at(2026, 12, 24, 5, 59), "2026-12-23"))
        self.assertEqual(str(server.due(self.at(2026, 12, 24, 6, 0), "2026-12-23")), "2026-12-24")
        self.assertIsNone(server.due(self.at(2026, 12, 24, 6, 1), "2026-12-24"))
        self.assertEqual(str(server.due(self.at(2026, 12, 24, 10, 0), None)), "2026-12-24")

    def test_the_run_hour_follows_the_configured_zone(self):
        """Berlin is UTC+1 in winter and UTC+2 in summer, so 6 a.m. there moves by an hour."""
        with mock.patch.object(server, "HOME", ZoneInfo("Europe/Berlin")):
            self.assertIsNone(server.due(self.at(2026, 1, 15, 4, 59), "2026-01-14"))
            self.assertIsNotNone(server.due(self.at(2026, 1, 15, 5, 0), "2026-01-14"))
            self.assertIsNotNone(server.due(self.at(2026, 7, 15, 4, 0), "2026-07-14"))


if __name__ == "__main__":
    unittest.main()
