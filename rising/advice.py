# Copyright 2026 Joe Glenn
"""What a find means for you: is it better than what you have, how fast is it, do you like this sort of thing."""
import re
from datetime import timedelta
from urllib.parse import quote, urlencode

from . import rules
from .models import API, _base

FAILURES = (OSError, KeyError, TypeError, ValueError, IndexError)
# Benchmarks many language models report, where a higher score is better
TESTS = {("datacurve/deep-swe", "deep_swe"): "DeepSWE", ("harborframework/terminal-bench", "terminalbench_4_1"): "Terminal-Bench 4.1",
         ("harborframework/terminal-bench-2.1", "terminalbench_2_1"): "Terminal-Bench 2.1",
         ("harborframework/terminal-bench-science", "terminalbenchscience_0_1"): "Terminal-Bench Science",
         ("ScaleAI/SWE-bench_Pro", "SWE_Bench_Pro"): "SWE-bench Pro", ("Idavidrein/gpqa", "diamond"): "GPQA Diamond",
         ("cais/hle", "hle"): "Humanity's Last Exam", ("google/physical-engineerings-last-exam", "overall-score"): "Engineering's Last Exam",
         ("IntelligenceLab/Long-Horizon-Terminal-Bench", "lhtb2_solved"): "Long-Horizon Terminal-Bench"}
DESKTOP = "https://github.com/{}/blob/HEAD/{}"
# engine, machine, repo, page, heading, row, column, model (None: the row's first cell), where it was measured
SPEEDS = [
    ("Crucible", "halo", "jaedync/crucible-strix-halo", "README.md", "", "", "1 stream", None, "Strix Halo"),
    ("Kyojin", "halo", "Yamz-Labs/kyojin", "doc/benchmarks.md", "", "", "Spec chat", None, "Strix Halo"),
    # The laptop RTX 4090 uses the desktop RTX 4080's chip, so that is the nearest published match
    ("FLYX", "cuda", "enwove/flyx", "docs/benchmarks.md", "All 6 Consumer GPUs", "RTX 4080", "MTP", "Qwen3.8-27B", "a desktop RTX 4080 16 GB"),
    ("FLYX", "cuda", "enwove/flyx", "docs/benchmarks.md", "### Qwen4-35B-A3B", "RTX 5070 Ti", "`auto`", "Qwen4-35B-A3B", "a desktop RTX 5070 Ti 16 GB"),
    ("FLYX", "cuda", "enwove/flyx", "docs/benchmarks.md", "### Muse-Glimmer-1.5-30B (`UD", "RTX 5070 Ti", "chat_short", "Muse-Glimmer-1.5-30B", "a desktop RTX 5070 Ti 16 GB"),
]
ABANDONED_DAYS = 730
SWAPS_PER_RUN = 40


# Better than what you have
def scores(client, id):
    rows = client.json(f"{API}models/{quote(id)}?expand[]=evalResults").get("evalResults") or []
    out = {}
    for r in rows:
        d = r["data"]
        name, value = TESTS.get((d["dataset"]["id"], d["dataset"].get("task_id"))), d["value"]
        if name and isinstance(value, (int, float)):
            out[name] = max(value, out.get(name, value))
    return out


def owned_ids(client, db, on_provider, folders):
    """Hugging Face ids of the models on the Inference Provider. A folder name is looked up once; one that matches nothing is remembered as ''."""
    known = db.get_setting("owned_ids", {})
    for name in folders:
        if name in known or not rules.tokens(name):
            continue
        try:
            q = urlencode({"search": re.sub(r"[-_.]gguf$", "", name, flags=re.I), "sort": "downloads", "limit": 100})
            known[name] = next((_base(m) or m["id"] for m in client.json(f"{API}models?{q}")
                                if rules.tokens(m["id"]) == rules.tokens(name)), "")
        except FAILURES:
            continue
    db.set_setting("owned_ids", known)
    return sorted({*on_provider, *(known.get(n) for n in folders)} - {"", None})


def versus(mine, owned):
    """How a model does against the best model you have, on each test that both took. None if they share no test."""
    tests = []
    for name, value in mine.items():
        best = max(((s[name], id) for id, s in owned.items() if name in s), default=None)
        if best:
            tests.append({"test": name, "score": value, "best": best[0], "by": best[1]})
    won = sum(t["score"] > t["best"] for t in tests)
    return {"won": won, "of": len(tests), "upgrade": len(tests) >= 2 and won * 2 > len(tests), "tests": tests} if tests else None


# Speeds
def _squeeze(name):
    return re.sub(r"[^a-z0-9]", "", name.split("/")[-1].lower())


def same_model(name, id):
    """A benchmark's short name for this model: nothing may follow it but size, date or release words."""
    name = _squeeze(re.sub(r"^(gufo|kyojin|halogen)-", "", name))
    return len(name) > 4 and re.fullmatch(re.escape(name) + r"(\d+b)?(a\d+b)?(preview|instruct|it|chat)?(\d{4})?", _squeeze(id)) is not None


def table_speeds(page, heading, row, column, model):
    """[(model, tokens per second)] from one Markdown table. The column's bold number wins, and its last one if there are several."""
    page, out, at = page[max(page.find(heading), 0):] if heading in page else "", [], None
    for line in page.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.startswith("|") else []
        if not cells:
            if out:
                break
            at = None
        elif at is None:
            at = next((i for i, c in enumerate(cells) if column in c), -1)
        elif 0 <= at < len(cells) and row in cells[0]:
            bold = re.search(r"\*\*(.+?)\*\*", cells[at])
            found = re.findall(r"\d[\d,]*(?:\.\d+)?", bold[1] if bold else cells[at])
            name = model or re.sub(r"\(.*?\)", "", re.sub(r"<br>.*|[*\[]|\]\(.*?\)", "", cells[0].replace("](", " ](")))
            if found:
                out.append((name.strip(), float(found[-1].replace(",", ""))))
    return out


def published(client):
    """({machine: rows}, problems)"""
    pages, out, problems = {}, {"halo": [], "cuda": []}, []
    for engine, machine, repo, path, heading, row, column, model, card in SPEEDS:
        if (repo, path) not in pages:
            try:
                pages[repo, path] = client.text(f"https://raw.githubusercontent.com/{repo}/HEAD/{path}")
            except OSError:
                pages[repo, path] = ""
        rows = table_speeds(pages[repo, path], heading, row, column, model)
        if not rows:
            problems.append(f"{engine}'s speed table couldn't be read")
        out[machine] += [{"model": m, "speed": s, "engine": engine, "card": card, "url": DESKTOP.format(repo, path)} for m, s in rows]
    return out, list(dict.fromkeys(problems))


def speeds_for(id, own, rows):
    mine = [{"speed": v["speed"], "day": v["day"]} for n, v in own.items() if same_model(n, id)]
    return mine + [{k: r[k] for k in ("speed", "engine", "card", "url")} for r in rows if same_model(r["model"], id)]


# Taste
def taste(db, rows):
    """{topic: -3..3} from the repos you saved, kept or hid. A single choice says nothing, so it takes two."""
    topics = db.get_setting("topics", {})
    topics |= {r["n"]: r["topic"] for r in rows}
    db.set_setting("topics", topics)
    votes = {}
    likes = [s["id"] for s in db.saved() if s["kind"] == "repo"] + [r["id"] for r in db.results() if r["kind"] == "repo" and r["outcome"] == "kept"]
    for ids, n in ((set(likes), 1), ([id for kind, id in db.hidden() if kind == "repo"], -1)):
        for id in ids:
            topic = topics.get(id)
            if topic and topic != "Seen elsewhere":
                votes[topic] = votes.get(topic, 0) + n
    return {t: max(-3, min(3, n)) for t, n in votes.items() if abs(n) >= 2}


# Stars worth replacing
def replace_stars(db, client, llm, stars, today):
    """Find a maintained alternative to starred repos that are archived or untouched for two years.

    shortcut: each star is looked up once and never again; clear the "swaps" setting to redo them.
    """
    swaps, old = db.get_setting("swaps", {}), str(today - timedelta(days=ABANDONED_DAYS))
    todo = [s for s in stars if (s["a"] or s["p"] < old) and s["d"] and s["n"] not in swaps]
    for s in todo[:SWAPS_PER_RUN]:
        words = llm.keywords(s["n"], s["d"])
        if words is None:
            continue
        try:
            q = urlencode({"q": f"{words} archived:false stars:>20 pushed:>{today - timedelta(days=180)}", "sort": "stars", "per_page": 8})
            found = [r for r in client.github("search/repositories?" + q)["items"] if r["full_name"] != s["n"] and r["description"]
                     and not rules.looks_fake(r["stargazers_count"], r["forks_count"], r["open_issues_count"])]
        except FAILURES:
            continue
        pick = llm.choose(s["n"], s["d"], [f"{r['full_name']}: {r['description'][:200]}" for r in found]) if found else -1
        if pick is None:
            continue
        swaps[s["n"]] = {"n": found[pick]["full_name"], "d": found[pick]["description"][:200]} if pick >= 0 else None
        db.set_setting("swaps", swaps)
