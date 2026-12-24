# Copyright 2026 Joe Glenn
"""The site, its JSON API, and the once-a-day schedule."""
import argparse
import fcntl
import hmac
import ipaddress
import json
import logging
import mimetypes
import os
import re
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from . import collect, stars
from .db import DB
from .engines import ENGINES
from .llm import CATEGORIES, LLM
from .machines import MACHINES
from .net import Client

STATIC = Path(__file__).resolve().parent.parent / "static"
HOME = ZoneInfo(os.environ.get("RISING_TZ") or "UTC")
RUN_HOUR = 6
RETRY_SECONDS = 3600
MAX_BODY = 256 * 1024
REPO = re.compile(r"(?!\.)[\w.-]+/(?!\.\.?$)[\w.-]+", re.A)
SORTING = threading.Lock()
log = logging.getLogger("rising")


class Refuse(Exception):
    def __init__(self, status, text):
        super().__init__(text)
        self.status, self.text = status, text


def known_host(header, site):
    """One of the names in RISING_SITE or a private address. Refusing the rest stops other websites reaching us through DNS tricks."""
    try:
        name = urlsplit("//" + header).hostname or ""
        if name and name in ("localhost", *site.lower().replace(" ", "").split(",")):
            return True
        ip = ipaddress.ip_address(name)
        return ip.is_private or ip in ipaddress.ip_network("100.64.0.0/10")
    except (ValueError, TypeError):
        return False


def need(ok, text="That request doesn't look right."):
    if not ok:
        raise Refuse(400, text)


def item(body):
    need(isinstance(body, dict))
    kind, id = body.get("kind"), body.get("id")
    need(isinstance(kind, str) and isinstance(id, str) and 0 < len(id) <= 200)
    return kind, id


def star_choice(body, optional=False):
    need(isinstance(body, dict))
    repo, k = body.get("repo"), body.get("category")
    need(isinstance(repo, str) and REPO.fullmatch(repo))
    need((optional and k is None) or (type(k) is int and 0 <= k < len(CATEGORIES)))
    return repo, k


class Api:
    """One method per route, named <method>_<path>. Methods under provider_ need the shared token."""

    def __init__(self, db, make_llm):
        self.db, self.make_llm = db, make_llm

    def day(self, wanted):
        days = self.db.days()
        date = days[0] if wanted == "latest" and days else wanted
        if date not in days:
            raise Refuse(404, "There's nothing saved for that day.")
        names = ("repos", "models", "engines", "stars", "spotted", "speeds")
        sources = {n: {k: v for k, v in self.db.source(n).items() if k != "data"} for n in names}
        return {"date": date, "sources": sources,
                "machines": {m: {p: self.db.snapshot(date, f"{m}:{p}") for p in ("today", "discover", "engines")} for m in MACHINES}}

    def get_days(self):
        return self.db.days()

    def get_stars(self):
        swaps = self.db.get_setting("swaps", {})
        return {"stars": [{**s, "swap": swaps.get(s["n"])} for s in self.db.stars()], "categories": CATEGORIES, "login": bool(stars.LOGIN)}

    def get_saved(self):
        return {"saved": self.db.saved(), "results": self.db.results(), "hidden": [{"kind": k, "id": i} for k, i in sorted(self.db.hidden())]}

    def post_save(self, body):
        kind, id = item(body)
        need(isinstance(body.get("data"), dict))
        shelf, note = body.get("shelf", "Keep"), body.get("note", "")
        need(isinstance(shelf, str) and isinstance(note, str))
        self.db.save(kind, id, body["data"], shelf, note)

    def patch_save(self, body):
        kind, id = item(body)
        note, shelf = body.get("note"), body.get("shelf")
        need(all(x is None or isinstance(x, str) for x in (note, shelf)))
        if not self.db.update_saved(kind, id, shelf=shelf, note=note):
            raise Refuse(404, "That isn't saved any more.")

    def delete_save(self, body):
        self.db.unsave(*item(body))

    def post_result(self, body):
        kind, id = item(body)
        outcome, speed = body.get("outcome"), body.get("speed")
        need(outcome is None or isinstance(outcome, str))
        need(speed is None or (type(speed) in (int, float) and 0 < speed < 100000), "Enter the speed as a number.")
        self.db.set_result(kind, id, outcome, speed)

    def post_hide(self, body):
        self.db.hide(*item(body))

    def delete_hide(self, body):
        self.db.unhide(*item(body))

    def post_category(self, body):
        self.db.set_category(*star_choice(body), "you")

    def delete_category(self, body):
        self.db.undo_category(*star_choice(body, optional=True))

    # Settings
    def _models(self):
        models = self.make_llm().models()
        if models is None:
            raise Refuse(503, "The Inference Provider isn't answering, so its models can't be used right now.")
        return models

    def get_settings(self):
        llm = self.make_llm()
        models = llm.models()
        return {"summary_model": llm.summary_model, "category_model": llm.category_model, "models": models or [],
                "provider_reachable": models is not None, "sorting": SORTING.locked()}

    def post_settings(self, body):
        need(isinstance(body, dict))
        picked = {k: body[k] for k in ("summary_model", "category_model") if k in body}
        models = self._models()
        need(picked and all(m in models for m in picked.values()), "The Inference Provider doesn't have that model.")
        for k, m in picked.items():
            self.db.set_setting(k, m)

    def post_settings_test(self, body):
        need(isinstance(body, dict) and body.get("model") in self._models(), "The Inference Provider doesn't have that model.")
        return self.make_llm().test(body["model"])

    def post_settings_resort(self, body):
        self._models()
        if not SORTING.acquire(blocking=False):
            raise Refuse(409, "Your stars are already being sorted.")

        def work():
            try:
                collect.sort_stars(self.db, self.make_llm(), again=True)
            except Exception:
                log.exception("re-sort failed")
            finally:
                SORTING.release()
        threading.Thread(target=work, daemon=True).start()

    # The Hermes jobs
    def post_provider_inventory(self, body):
        need(isinstance(body, dict))
        models, engines = body.get("models"), body.get("engines")
        need(isinstance(models, list) and all(isinstance(m, str) for m in models))
        need(isinstance(engines, dict) and all(isinstance(v, str) for v in engines.values()))
        speeds = body.get("speeds", {})
        need(isinstance(speeds, dict) and all(isinstance(v, dict) and type(v.get("speed")) in (int, float) and isinstance(v.get("day"), str)
                                              for v in speeds.values()))
        self.db.put_source("inventory", data={"models": models, "engines": engines, "speeds": speeds})

    def post_provider_leads(self, body):
        need(isinstance(body, list))
        good = [{"repo": x["repo"], "why": x["why"][:300], "machine": x["machine"]} for x in body[:20] if isinstance(x, dict)
                and x.get("machine") in MACHINES and isinstance(x.get("why"), str) and isinstance(x.get("repo"), str) and REPO.fullmatch(x["repo"])]
        self.db.put_leads(good)
        return {"ok": True, "kept": len(good)}

    def get_provider_alerts(self):
        return self.db.pending_alerts()

    def post_provider_ack(self, body):
        need(isinstance(body, dict) and isinstance(body.get("ids"), list) and all(type(i) is int for i in body["ids"]))
        self.db.ack_alerts(body["ids"])

    def get_provider_tries(self):
        return sorted(({"kind": s["kind"], "id": ENGINES[s["id"]][0] if s["id"] in ENGINES else s["id"]}
                       for s in self.db.saved() if s["shelf"] == "Try"),
                      key=lambda s: (s["kind"], s["id"]))

    def get_provider_friday(self):
        return {"text": collect.friday(self.db, str(datetime.now(HOME).date()))}


class Handler(BaseHTTPRequestHandler):
    timeout = 30
    server_version, sys_version = "Rising", ""

    def log_message(self, *args):
        pass

    def reply(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        for k, v in {"Content-Type": kind, "Content-Length": str(len(data)), "X-Content-Type-Options": "nosniff",
                     "Cache-Control": "no-cache", "Referrer-Policy": "no-referrer",
                     "Content-Security-Policy": "default-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        size = self.headers.get("Content-Length", "")
        need(size.isascii() and size.isdigit())
        if int(size) > MAX_BODY:
            self.close_connection = True
            raise Refuse(413, "That's too much to send at once.")
        if self.headers.get_content_type() != "application/json":
            raise Refuse(415, "Send JSON.")
        try:
            return json.loads(self.rfile.read(int(size)))
        except ValueError:
            raise Refuse(400, "That isn't valid JSON.") from None

    def answer(self):
        s, method, path = self.server, self.command.lower(), urlsplit(self.path).path
        host = self.headers.get("Host", "")
        if not known_host(host, s.site):
            raise Refuse(403, "Unknown address.")
        if method == "get" and path == "/healthz":
            return {"ok": True, "last_run": (s.api.db.days() or [None])[0]}
        if method == "get" and path in s.files:
            return s.files[path]
        if method == "get" and path.startswith("/api/day/"):
            return s.api.day(path.removeprefix("/api/day/"))
        route = re.fullmatch(r"/api/([a-z]+(?:/[a-z]+)?)", path)
        call = getattr(s.api, f"{method}_{route[1].replace('/', '_')}", None) if route else None
        if not call:
            raise Refuse(404, "Not found.")
        if path.startswith("/api/provider/"):
            given = self.headers.get("Authorization", "").removeprefix("Bearer ").encode("utf-8", "replace")
            if not s.token or not hmac.compare_digest(given, s.token.encode()):
                raise Refuse(401, "Wrong token.")
        elif method != "get" and urlsplit(self.headers.get("Origin", "")).netloc != host:
            raise Refuse(403, "Changes are only accepted from the site itself.")
        result = call() if method == "get" else call(self.body())
        return {"ok": True} if result is None else result

    def handle_request(self):
        try:
            got = self.answer()
            if isinstance(got, tuple):
                self.reply(200, *got)
            else:
                self.reply(200, got)
        except Refuse as e:
            self.reply(e.status, {"error": e.text})
        except ValueError as e:
            self.reply(400, {"error": str(e)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception:
            log.exception("%s %s failed", self.command, self.path)
            self.reply(500, {"error": "Something went wrong on the server."})

    do_GET = do_POST = do_PATCH = do_DELETE = handle_request


def make_server(address, db, make_llm, token, site):
    http = ThreadingHTTPServer(address, Handler)
    http.api, http.token, http.site = Api(db, make_llm), token, site
    http.files = {"/" + str(f.relative_to(STATIC)): (f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
                  for f in STATIC.rglob("*") if f.is_file()}
    if "/index.html" in http.files:
        http.files["/"] = http.files["/index.html"]
    return http


def due(now, last_day):
    """The day to collect for, or None if it's too early or already done."""
    local = now.astimezone(HOME)
    return local.date() if local.hour >= RUN_HOUR and str(local.date()) != last_day else None


@contextmanager
def only_one(directory):
    """True for the one collector allowed at a time, across processes: --collect-now runs beside the server."""
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, ".collecting"), "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
        else:
            yield True


def collect_once(db, client, llm, day, backups):
    with only_one(backups) as mine:
        if not mine:
            return None
        results = collect.run(db, client, llm, day)
        db.backup(backups, str(day))
        log.info("collected %s: %s", day, results)
        return results


def schedule(db, client, make_llm, backups):
    while True:
        wait = 60
        try:
            day = due(datetime.now(timezone.utc), db.get_setting("scheduled"))
            if day and collect_once(db, client, make_llm(), day, backups):
                db.set_setting("scheduled", str(day))
        except Exception:
            log.exception("the daily run failed; trying again in an hour")
            wait = RETRY_SECONDS
        time.sleep(wait)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--collect-now", action="store_true", help="collect once and exit")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    env, data = os.environ, os.environ.get("RISING_DATA", "/data")
    db = DB(os.path.join(data, "rising.db"))
    client = Client(env.get("GITHUB_TOKEN", ""))

    def make_llm():
        return LLM(env.get("INFERENCE_URL", ""), env.get("INFERENCE_KEY", ""),
                   *(db.get_setting(k, env.get("INFERENCE_MODEL", "")) for k in ("summary_model", "category_model")))

    backups = os.path.join(data, "backups")
    if args.collect_now:
        print(json.dumps(collect_once(db, client, make_llm(), datetime.now(HOME).date(), backups), indent=1))
        return
    threading.Thread(target=schedule, args=(db, client, make_llm, backups), daemon=True).start()
    make_server(("0.0.0.0", int(env.get("PORT", "8620"))), db, make_llm, env.get("RISING_TOKEN", ""), env.get("RISING_SITE", "")).serve_forever()


if __name__ == "__main__":
    main()
