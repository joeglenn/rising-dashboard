# Copyright 2026 Joe Glenn
"""The daily run: read every source, publish the day's pages, queue your alerts."""
import re
import time
from collections import defaultdict
from datetime import timedelta
from itertools import zip_longest

from . import advice, engines, models, repos, rules, stars
from .llm import first_line
from .machines import MACHINES

KEEP_ADDITIONS = 30
DESCRIBE_SECONDS = 600
HF = "https://huggingface.co/"
GH = "https://github.com/"
FAILURES = (OSError, KeyError, TypeError, ValueError, IndexError, AttributeError)


def _short(id):
    return id.split("/")[-1]


def _read(db, results, name, get):
    """Run one source. A failure is recorded and yesterday's data stays."""
    try:
        data, problem = get()
        db.put_source(name, data=data)
        if problem:
            db.put_source(name, error=problem)
        results[name] = problem or "ok"
    except FAILURES as e:
        results[name] = str(e) or type(e).__name__
        db.put_source(name, error=results[name])
    return db.source(name)["data"]


def _download_gb(client, url):
    if not url.startswith(HF) or url.count("/") < 4:
        return None
    try:
        files = client.json(f"{HF}api/models/{url.removeprefix(HF)}/tree/main?recursive=true")
        return round(sum(f.get("size", 0) for f in files) / 1e9, 1) or None
    except FAILURES:
        return None


def _status(engine, installed):
    have = installed.get(engine["name"])
    if not have:
        return "none", None
    # llama.cpp publishes several builds a day, so "behind" would always be true and mean nothing
    current = engine["name"] == "llama.cpp" or have.startswith(engine["version"])
    return "current" if current else "update", have


class Day:
    def __init__(self, db, client, llm, today):
        self.db, self.client, self.llm, self.today, self.day = db, client, llm, today, str(today)
        self.results, self.news = {}, db.get_setting(f"news:{today}", [])
        # Asked once, so a sleeping Inference Provider costs seconds and not minutes per engine
        self.awake = llm.models() is not None
        inventory = db.source("inventory")["data"] or {}
        self.installed, self.on_provider = inventory.get("engines", {}), inventory.get("models", [])

    def tell(self, kind, key, title, text, url, alert=True, machines=tuple(MACHINES)):
        if any(n["key"] == key for n in self.news):
            return
        self.news.append({"kind": kind, "key": key, "title": title, "text": text, "url": url, "machines": list(machines)})
        if alert:
            self.db.add_alert(key, f"{title}. {url}" if kind == "watch" else f"{title}. {text} {url}".strip())

    # Engines
    def engines(self):
        before = self.db.source("engines")["data"]
        old = {e["name"]: e for e in before or []}

        def get():
            found, problems = engines.collect(self.client, self.today)
            for e in found:
                was = old.get(e["name"], {})
                if was.get("version") == e["version"] and was.get("by_model"):
                    e["summary"], e["by_model"] = was["summary"], True
                else:
                    text = self.awake and self.llm.summarize(e["name"], e["notes"])
                    e["summary"], e["by_model"] = text or first_line(e["notes"]), bool(text)
            got = {e["name"] for e in found}
            return found + [e for n, e in old.items() if n not in got], "; ".join(f"{k}: {v}" for k, v in problems.items())

        now = _read(self.db, self.results, "engines", get) or []
        for e in now:
            status, have = _status(e, self.installed)
            if status == "update" and e["name"] in old and old[e["name"]]["version"] != e["version"]:
                self.tell("update", f"update:{e['name']}:{e['version']}", f"{e['name']} {e['version']} is out",
                          f"You have {have}.", e["url"], alert=False, machines=["halo"])
        self.additions(engines.additions(before, now, self.day), {e["name"]: e["machines"] for e in now})
        return now

    def additions(self, new, machines):
        cutoff = str(self.today - timedelta(days=KEEP_ADDITIONS))
        kept = [a for a in self.db.source("additions")["data"] or [] if a["day"] > cutoff]
        seen = {(a["engine"], a["name"]) for a in kept}
        new = [a for a in new if (a["engine"], a["name"]) not in seen]
        for a in new:
            a["size_gb"] = a["size_gb"] or _download_gb(self.client, a["url"])
        self.db.put_source("additions", data=new + kept)
        groups = defaultdict(list)
        for a in new:
            if a["official"]:  # community uploads arrive most days, so they show on the page without a message
                groups[a["engine"]].append(a)
        for engine, items in groups.items():
            names = ", ".join(a["name"] for a in items[:5]) + (f" and {len(items) - 5} more" if len(items) > 5 else "")
            size = f"{items[0]['size_gb']:g} GB download. " if len(items) == 1 and items[0]["size_gb"] else ""
            where = " and ".join(MACHINES[m]["name"] for m in machines[engine])
            self.tell("model", f"added:{engine}:{self.day}:{items[0]['name']}", f"{engine} added {names}", f"{size}For {where}.",
                      items[0]["url"], machines=machines[engine])

    def latest(self, engine_rows):
        """New models per engine: what we saw arrive, plus dated uploads from before we were looking."""
        cutoff = str(self.today - timedelta(days=KEEP_ADDITIONS))
        rows = list(self.db.source("additions")["data"] or [])
        seen = {(a["engine"], a["name"]) for a in rows}
        rows += [{"engine": e["name"], "day": s["added"], **s} for e in engine_rows for s in e["supports"]
                 if (s["added"] or "") > cutoff and (e["name"], s["name"]) not in seen]
        return sorted(rows, key=lambda a: a["added"] or a["day"], reverse=True)

    # Things you watch
    def _latest(self, repo):
        r = self.client.github(f"repos/{repo}/releases?per_page=1")
        return (r[0]["tag_name"], r[0]["html_url"]) if r else (None, None)

    def watched(self, engine_rows, repo_rows):
        by_engine = {e["name"]: e for e in engine_rows}
        by_repo = {r["n"]: r for r in repo_rows}
        for item in self.db.saved():
            kind, id, slot = item["kind"], item["id"], f"watch:{item['kind']}:{item['id']}"
            if item["shelf"] != "Watch":
                self.db.set_setting(slot, None)  # watching it again later starts from that day
                continue
            base = self.db.get_setting(slot)
            now = dict(base or {})
            if kind == "model":
                now["engines"] = rules.runs_on(id, engine_rows)
                if base is not None:
                    for e in sorted(set(now["engines"]) - set(base["engines"])):
                        self.tell("watch", f"support:{id}:{e}", f"{_short(id)} now runs on {e}", "You're watching it.", HF + id)
            else:
                e = by_engine.get(id)
                try:
                    tag, url = (e["version"], e["url"]) if e else self._latest(id) if "/" in id else (None, None)
                except FAILURES:
                    continue
                if id == "llama.cpp" and base is not None and self.today.weekday() != 4:
                    tag = None  # it ships several builds a day, so Friday's news is enough
                if tag:
                    now["version"] = tag
                    if base is not None and base.get("version") != tag:
                        self.tell("watch", f"release:{id}:{tag}", f"{_short(id)} released {tag}", "You're watching it.", url)
                r = by_repo.get(id)
                if r and r["rate"] >= 2 and r["d7"] >= rules.MIN_WEEK:
                    if now.get("surged", "") <= str(self.today - timedelta(days=14)):
                        now["surged"] = self.day
                        if base is not None:
                            self.tell("watch", f"surge:{id}:{self.day}", f"{_short(id)} is surging again: {r['d7']:,} new stars this week",
                                      "You're watching it.", GH + id)
            self.db.set_setting(slot, now)

    def describe(self, cards):
        """Fill in blank descriptions from the README, once per repo, and put foreign ones into English."""
        known, stop = self.db.get_setting("about", {}), time.monotonic() + DESCRIBE_SECONDS
        for c in cards:
            n = c.get("n") or c["repo"]
            if c["desc"]:
                continue
            if n not in known:
                about = repos.readme(self.client, n)
                text = about and self.awake and time.monotonic() < stop and self.llm.describe(n, about)
                if text:
                    known[n] = text
                    self.db.set_setting("about", known)
                else:  # joining wrapped lines keeps the first sentence whole
                    c["desc"] = first_line(re.sub(r"(?<=[\w,])\r?\n(?=[a-z])", " ", about))
            c["desc"] = known.get(n) or c["desc"]
        english(self.db, self.llm if self.awake else None, cards, "desc")

    def starred(self):
        if not stars.LOGIN:
            self.results["stars"] = "not set up"
            return []
        rows = _read(self.db, self.results, "stars", lambda: (stars.collect(self.client, stars.LOGIN), None)) or []
        english(self.db, None, rows, "d")
        if self.results["stars"] == "ok":
            self.db.put_stars(rows)
        since = str(self.today - timedelta(days=1))
        fresh = sorted((s for s in rows if s["r"][0] and s["r"][1] >= since), key=lambda s: -s["s"])
        if fresh:
            names = " and ".join(_short(s["n"]) for s in fresh[:2])
            count = f"{len(fresh)} of your stars" if len(fresh) > 1 else "One of your stars"
            self.tell("stars", f"stars:{self.day}", f"{count} shipped a release", names, "", alert=False)
        return rows

    def lead(self, machine, ranked, used):
        """The lead and two runners-up, leaving out what the other machine's page already shows."""
        recent = set()
        for n in range(1, 8):
            page = self.db.snapshot(str(self.today - timedelta(days=n)), f"{machine}:today")
            if page and page["lead"]:
                recent.add(page["lead"]["n"])
        hidden = {id for kind, id in self.db.hidden() if kind == "repo"} | {r["id"] for r in self.db.results()}
        shown = [r for r in ranked if r["n"] not in hidden | used]
        lead = rules.pick_lead(shown, recent)
        good = [r for r in shown if rules.TIERS[r["fit"]] == 0 and r is not lead]
        return ({**lead, "headline": rules.headline(lead)} if lead else None), good[:2]

    def advise(self, model_rows):
        """Add benchmark comparisons and speeds to the model cards."""
        inventory = self.db.source("inventory")["data"] or {}

        def get_speeds():
            rows, problems = advice.published(self.client)
            old = self.db.source("speeds")["data"] or {}
            return {m: r or old.get(m, []) for m, r in rows.items()}, "; ".join(problems)

        speeds = _read(self.db, self.results, "speeds", get_speeds) or {}
        halo, scores = model_rows.get("halo", []), {}
        have = advice.owned_ids(self.client, self.db, [r["id"] for r in halo if r["on_provider"]], self.on_provider)
        for id in {*have, *(r["id"] for r in halo if r["fit"] != "no")}:
            try:
                scores[id] = advice.scores(self.client, id)
            except FAILURES:
                pass  # no comparison today
        owned = {id: scores[id] for id in have if id in scores}
        told = self.db.get_setting("upgrades", [])
        for machine, rows in model_rows.items():
            for r in rows:
                r["speeds"] = advice.speeds_for(r["id"], inventory.get("speeds", {}) if machine == "halo" else {}, speeds.get(machine, []))
        for r in halo:
            r["versus"] = None if r["on_provider"] or r["id"] in owned else advice.versus(scores.get(r["id"], {}), owned)
            if r["versus"] and r["versus"]["upgrade"] and r["fit"] == "runs" and r["id"] not in told:
                told.append(r["id"])
                self.tell("upgrade", f"upgrade:{r['id']}", f"{_short(r['id'])} may beat what you have",
                          f"It outscores every model on the Inference Provider in {r['versus']['won']} of {r['versus']['of']} shared tests. {r['why']}.",
                          HF + r["id"], machines=["halo"])
        self.db.set_setting("upgrades", told)

    def run(self):
        engine_rows = self.engines()

        def get_models():
            rows, problems = models.collect(self.client, engine_rows, self.on_provider)
            return rows, "; ".join(problems)

        def get_repos():
            got = repos.collect(self.client, self.db.leads(), self.today)
            return got, "; ".join(got["problems"])

        model_rows = _read(self.db, self.results, "models", get_models) or {}
        found = _read(self.db, self.results, "repos", get_repos) or {"ranked": {}, "left_out": []}
        spotted = _read(self.db, self.results, "spotted",
                        lambda: (engines.spotted(self.client, self.db.leads(), self.today), None)) or {}
        self.watched(engine_rows, found["ranked"].get("halo", []))
        star_rows = self.starred()
        self.advise(model_rows)
        likes = advice.taste(self.db, [r for rows in found["ranked"].values() for r in rows])
        for machine, rows in found["ranked"].items():
            found["ranked"][machine] = rules.rank_repos(rows, likes)
            for r in rows:
                r["taste"] = likes.get(r["topic"], 0)
        self.describe([r for rows in found["ranked"].values() for r in rows]
                      + [s for rows in spotted.values() for s in rows if s["source"] != "Web search"])

        order = ("watch", "upgrade", "update", "model", "stars")
        self.news.sort(key=lambda n: order.index(n["kind"]))
        self.db.set_setting(f"news:{self.day}", self.news)
        latest, used = self.latest(engine_rows), set()
        for machine in MACHINES:
            ranked = found["ranked"].get(machine, [])
            lead, runners = self.lead(machine, ranked, used)
            used |= {r["n"] for r in [lead, *runners] if r}
            rows = []
            for e in engine_rows:
                if machine in e["machines"]:
                    status, have = _status(e, self.installed) if machine == "halo" else ("none", None)
                    rows.append({**{k: e[k] for k in ("name", "repo", "version", "date", "url", "summary")},
                                 "models": len(e["supports"]), "status": status, "installed": have})
            rows.sort(key=lambda e: ("update", "current", "none").index(e["status"]))
            names = {e["name"] for e in rows}
            pages = {"today": {"lead": lead, "runners": runners, "changed": [n for n in self.news if machine in n["machines"]][:3]},
                     "discover": {"repos": ranked, "left_out": found["left_out"], "models": model_rows.get(machine, [])},
                     "engines": {"engines": rows, "additions": [a for a in latest if a["engine"] in names],
                                 "spotted": spotted.get(machine, [])}}
            for page, data in pages.items():
                self.db.put_snapshot(self.day, f"{machine}:{page}", data)
        self.db.prune(self.day)
        if self.awake:  # last, so a slow model never holds up the pages
            if self.results["stars"] == "ok":
                english(self.db, self.llm, star_rows, "d")
                self.db.put_stars(star_rows)
            sort_stars(self.db, self.llm)
            advice.replace_stars(self.db, self.client, self.llm, star_rows, self.today)
        return self.results


def run(db, client, llm, today):
    return Day(db, client, llm, today).run()


def english(db, llm, rows, key):
    """Swap foreign descriptions for English ones. The model is asked about each text once; without it, only known ones change."""
    known = db.get_setting("english", {})
    seen = known.keys() | set(known.values())
    new = list(dict.fromkeys(r[key] for r in rows if r[key] and r[key] not in seen)) if llm else []
    for i in range(0, len(new), 40):
        known |= llm.translate(new[i:i + 40])
        db.set_setting("english", known)
    for r in rows:
        r[key] = known.get(r[key], r[key])


def sort_stars(db, llm, again=False):
    """Categorize new stars, or with again=True every star you haven't placed yourself."""
    todo = [s for s in db.stars() if s["k"] is None or (again and s["by"] != "you")]
    for i in range(0, len(todo), 40):
        for n, k in llm.categorize(todo[i:i + 40]).items():
            db.set_category(n, k, "model")


def friday(db, day):
    """Up to three things worth trying across both machines. The same day always gets the same answer."""
    cached = db.get_setting(f"friday:{day}")
    if cached:
        return cached
    days, sent = db.days(), db.get_setting("friday_sent", [])
    skip = {id for _, id in db.hidden()} | {s["id"] for s in db.saved() + db.results()} | set(sent)
    picks, kinds = [], []
    for machine, about in MACHINES.items():
        page = (db.snapshot(days[0], f"{machine}:discover") if days else None) or {"repos": [], "models": []}
        name = about["name"][0].upper() + about["name"][1:]
        kinds.append([(m["id"], f"{name}: {m['why']}", HF) for m in page["models"] if m["fit"] == "runs" and not m["on_provider"]])
        kinds.append([(r["n"], f"{name}: {r['why']}. {r['d7']:,} new stars this week", GH) for r in page["repos"]
                      if rules.TIERS[r["fit"]] == 0 and r["authors"] >= 2])
    # One from each list in turn, so neither machine crowds out the other
    for pick in (p for row in zip_longest(*kinds) for p in row if p):
        if pick[0] not in skip and len(picks) < 3:
            skip.add(pick[0])
            picks.append(pick)
    if picks:
        text = "Worth trying this week:\n" + "\n".join(f"\n{_short(id)}\n{why}.\n{site}{id}" for id, why, site in picks)
        db.set_setting("friday_sent", (sent + [p[0] for p in picks])[-200:])
    else:
        text = "Nothing new worth your time this week."
    db.set_setting(f"friday:{day}", text)
    return text
