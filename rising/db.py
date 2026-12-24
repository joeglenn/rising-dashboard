# Copyright 2026 Joe Glenn
"""The one SQLite file. Saved items leave it only through unsave()."""
import json
import os
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone

HISTORY_DAYS = 14
KINDS = ("repo", "model", "engine", "star")
SHELVES = ("Try", "Watch", "Keep")
OUTCOMES = ("kept", "works", "failed")

SCHEMA = """
create table if not exists saved(kind text, id text, shelf text not null, note text not null default '',
  data text not null, saved_at text not null, primary key(kind, id));
create table if not exists results(kind text, id text, outcome text not null, speed real, at text not null, primary key(kind, id));
create table if not exists hidden(kind text, id text, primary key(kind, id));
create table if not exists snapshots(day text, page text, data text not null, primary key(day, page));
create table if not exists sources(name text primary key, data text, ok_at text, error text);
create table if not exists stars(n text primary key, data text not null, pos integer not null);
create table if not exists categories(n text primary key, k integer not null, by text not null);
create table if not exists alerts(id integer primary key, key text unique not null, text text not null,
  created text not null, sent_at text);
create table if not exists leads(repo text primary key, why text not null, seen text not null, machine text not null);
create table if not exists settings(key text primary key, value text not null);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _check(kind=None, shelf=None):
    if kind is not None and kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}")
    if shelf is not None and shelf not in SHELVES:
        raise ValueError(f"unknown shelf {shelf!r}")


class DB:
    def __init__(self, path):
        self._lock = threading.RLock()
        self._c = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self._c.row_factory = sqlite3.Row
        self._c.execute("pragma journal_mode=wal")
        self._c.executescript(SCHEMA)

    def close(self):
        self._c.close()

    def _write(self, sql, args=()):
        with self._lock, self._c:
            return self._c.execute(sql, args).rowcount

    def _rows(self, sql, args=()):
        with self._lock:
            return [dict(r) for r in self._c.execute(sql, args)]

    # Saved items
    def save(self, kind, id, data, shelf="Keep", note=""):
        """Shelf and note apply only to a new item: saving again never overwrites them."""
        _check(kind, shelf)
        self._write("insert into saved values(?,?,?,?,?,?) on conflict(kind,id) do update set data=excluded.data",
                    (kind, id, shelf, note, json.dumps(data), now()))

    def update_saved(self, kind, id, *, shelf=None, note=None):
        _check(kind, shelf)
        return bool(self._write("update saved set shelf=coalesce(?,shelf), note=coalesce(?,note) where kind=? and id=?",
                                (shelf, note, kind, id)))

    def unsave(self, kind, id):
        self._write("delete from saved where kind=? and id=?", (kind, id))
        self._write("delete from settings where key=?", (f"watch:{kind}:{id}",))

    def saved(self):
        rows = self._rows("select * from saved order by saved_at desc, rowid desc")
        return [{**r, "data": json.loads(r["data"])} for r in rows]

    # What happened when you tried something. Kept apart from saved, so removing an item never loses it.
    def set_result(self, kind, id, outcome, speed=None):
        _check(kind)
        if outcome is None:
            self._write("delete from results where kind=? and id=?", (kind, id))
        elif outcome in OUTCOMES:
            self._write("insert or replace into results values(?,?,?,?,?)", (kind, id, outcome, speed, now()))
        else:
            raise ValueError(f"unknown outcome {outcome!r}")

    def results(self):
        return self._rows("select * from results order by at desc")

    # Not for me
    def hide(self, kind, id):
        _check(kind)
        self._write("insert or ignore into hidden values(?,?)", (kind, id))

    def unhide(self, kind, id):
        self._write("delete from hidden where kind=? and id=?", (kind, id))

    def hidden(self):
        return {(r["kind"], r["id"]) for r in self._rows("select * from hidden")}

    # History
    def put_snapshot(self, day, page, data):
        self._write("insert or replace into snapshots values(?,?,?)", (day, page, json.dumps(data)))

    def snapshot(self, day, page):
        r = self._rows("select data from snapshots where day=? and page=?", (day, page))
        return json.loads(r[0]["data"]) if r else None

    def days(self):
        return [r["day"] for r in self._rows("select distinct day from snapshots order by day desc")]

    def prune(self, today):
        cutoff = date.fromisoformat(today) - timedelta(days=HISTORY_DAYS)
        self._write("delete from snapshots where day<=?", (cutoff.isoformat(),))

    # Collected sources: a failure records the error and keeps the last good data
    def put_source(self, name, data=None, error=None):
        if error is not None:
            self._write("insert into sources(name,error) values(?,?) on conflict(name) do update set error=excluded.error",
                        (name, error))
        else:
            self._write("insert or replace into sources values(?,?,?,null)", (name, json.dumps(data), now()))

    def source(self, name):
        r = self._rows("select * from sources where name=?", (name,))
        if not r:
            return {"data": None, "ok_at": None, "error": None}
        return {"data": json.loads(r[0]["data"]) if r[0]["data"] else None, "ok_at": r[0]["ok_at"], "error": r[0]["error"]}

    # Stars. Categories live apart so your choices outlast a refresh or an unstar.
    def put_stars(self, rows):
        with self._lock, self._c:
            # GitHub's id survives a rename, so a category follows its repo to the new name
            old = {json.loads(r["data"]).get("id"): r["n"] for r in self._rows("select n,data from stars")}
            for r in rows:
                was = old.get(r.get("id")) if r.get("id") else None
                if was and was != r["n"]:
                    self._c.execute("update or replace categories set n=? where n=?", (r["n"], was))
            self._c.execute("delete from stars")
            self._c.executemany("insert or replace into stars values(?,?,?)",
                                [(r["n"], json.dumps(r), i) for i, r in enumerate(rows)])

    def stars(self):
        rows = self._rows("select s.data, c.k, c.by from stars s left join categories c on c.n=s.n order by s.pos")
        return [{**json.loads(r["data"]), "k": r["k"], "by": r["by"]} for r in rows]

    def set_category(self, repo, category, by):
        guard = "" if by == "you" else " where categories.by<>'you'"
        self._write("insert into categories values(?,?,?) on conflict(n) do update set k=excluded.k, by=excluded.by"
                    + guard, (repo, category, by))

    def undo_category(self, repo, category):
        """Give the choice back to the model, with the category it had picked."""
        self._write("delete from categories where n=?", (repo,))
        if category is not None:
            self.set_category(repo, category, "model")

    # Alerts
    def add_alert(self, key, text):
        self._write("insert or ignore into alerts(key,text,created) values(?,?,?)", (key, text, now()))

    def pending_alerts(self):
        return self._rows("select id,key,text,created from alerts where sent_at is null order by id")

    def ack_alerts(self, ids):
        for i in ids:
            self._write("update alerts set sent_at=? where id=?", (now(), i))

    # Leads and settings
    def put_leads(self, leads):
        for x in leads:
            self._write("insert or replace into leads values(?,?,?,?)", (x["repo"], x["why"], now(), x["machine"]))

    def leads(self):
        return self._rows("select repo,why,seen,machine from leads order by seen desc, rowid desc limit 100")

    def get_setting(self, key, default=None):
        r = self._rows("select value from settings where key=?", (key,))
        return json.loads(r[0]["value"]) if r else default

    def set_setting(self, key, value):
        self._write("insert or replace into settings values(?,?)", (key, json.dumps(value)))

    def backup(self, directory, day=None, keep=14):
        os.makedirs(directory, exist_ok=True)
        path = os.path.join(directory, f"rising-{day or date.today().isoformat()}.db")
        with self._lock:
            out = sqlite3.connect(path)
            self._c.backup(out)
            out.close()
        for old in sorted(f for f in os.listdir(directory) if f.startswith("rising-") and f.endswith(".db"))[:-keep]:
            os.remove(os.path.join(directory, old))
        return path
