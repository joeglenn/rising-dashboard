# Copyright 2026 Joe Glenn
"""Find rising repos: gather candidates, measure them, let rules.py judge."""
import base64
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from itertools import chain, zip_longest
from urllib.parse import quote, urlencode

from . import rules
from .machines import MACHINES

LIMIT = 150
TOPICS = {"local-llm": "Local LLMs", "llm": "Local LLMs", "llama-cpp": "Local LLMs", "strix-halo": "Local LLMs", "cuda": "Local LLMs",
          "tts": "Image, video and audio", "image-generation": "Image, video and audio",
          "comfyui": "Image, video and audio", "self-hosted": "Self-hosting", "godot": "Games", "ai-agents": "AI agents"}
LINK = re.compile(r"github\.com/([\w.-]+/[\w.-]+)")
NOT_REPOS = {"sponsors", "orgs", "topics", "features", "apps", "marketplace", "user-attachments", "settings", "about"}
HEALTH = """query($o:String!,$n:String!,$since:GitTimestamp!){repository(owner:$o,name:$n){
releases(first:1,orderBy:{field:CREATED_AT,direction:DESC}){nodes{tagName publishedAt}}
issues{totalCount} pullRequests{totalCount}
defaultBranchRef{target{... on Commit{history(first:100,since:$since){nodes{author{name user{login}}}}}}}}}"""


def links(text):
    found = (m.rstrip(".").removesuffix(".git") for m in LINK.findall(text or ""))
    return [n for n in dict.fromkeys(found) if n.split("/")[0].lower() not in NOT_REPOS and n.split("/")[1]]


def _searched(client, today):
    year, month = today - timedelta(days=rules.MAX_AGE_DAYS), today - timedelta(days=30)
    lists = []
    for topic, label in TOPICS.items():
        for span in (f"created:>{month}", f"created:{year}..{month}"):
            q = f"topic:{topic} {span} stars:{rules.MIN_WEEK}..{rules.MAX_STARS} archived:false"
            found = client.github("search/repositories?" + urlencode({"q": q, "sort": "stars", "per_page": 15}))
            lists.append([(i, label, "GitHub search") for i in found["items"]])
    return [x for x in chain.from_iterable(zip_longest(*lists)) if x]


def _hacker_news(client):
    since = int(time.time()) - 14 * 86400
    names = []
    for extra in ({"tags": "show_hn", "query": "github.com", "restrictSearchableAttributes": "url"},
                  {"tags": "story", "query": '"Strix Halo"'}, {"tags": "story", "query": '"RTX 4090"'}):
        q = urlencode({**extra, "numericFilters": f"created_at_i>{since},points>5", "hitsPerPage": 50})
        for hit in client.json("https://hn.algolia.com/api/v1/search_by_date?" + q)["hits"]:
            names += links(hit.get("url"))
    return names


def _forum(client):
    base = "https://community.frame.work/"
    topics = client.json(base + "search.json?q=" + quote("strix halo order:latest"))["topics"][:5]
    names = []
    for t in topics:
        for post in client.json(f"{base}t/{int(t['id'])}.json")["post_stream"]["posts"]:
            names += links(post["cooked"])
    return names


def _trending(client):
    page = client.text("https://github.com/trending")
    return {m for m in re.findall(r'<h2 class="h3 lh-condensed">\s*<a[^>]*?href="/([\w.-]+/[\w.-]+)"', page)}


def readme(client, name):
    try:
        return base64.b64decode(client.github(f"repos/{name}/readme")["content"]).decode("utf-8", "replace")
    except (OSError, KeyError, TypeError, ValueError):
        return ""


def _measure(client, info, label, seen_on, today):
    name = info["full_name"]
    days = rules.daily(client.github(f"repos/{name}/stargazers/history?per_page=7"), today)
    g = rules.growth(days)
    if g["d7"] < rules.MIN_WEEK:
        return None
    card = {"n": name, "desc": (info["description"] or "")[:300], "topic": label, "stars": info["stargazers_count"],
            "days": days, **g, "seen_on": seen_on}
    owner, repo = name.split("/")
    since = f"{today - timedelta(days=28)}T00:00:00Z"
    r = client.graphql(HEALTH, {"o": owner, "n": repo, "since": since})["repository"]
    if rules.looks_fake(info["stargazers_count"], info["forks_count"],
                        r["issues"]["totalCount"] + r["pullRequests"]["totalCount"]):
        return None
    reason = rules.left_out(days)
    if reason:
        return {**card, "out": True, "why": reason}
    text = readme(client, name)
    fits = {"halo": rules.repo_fit(text), "cuda": rules.nvidia_fit(text)}
    commits = r["defaultBranchRef"]["target"]["history"]["nodes"] if r["defaultBranchRef"] else []
    rel = (r["releases"]["nodes"] or [{}])[0]
    return {**card, "fits": fits, "tag": rel.get("tagName"), "released": (rel.get("publishedAt") or "")[:10],
            "authors": len({(c["author"]["user"] or {}).get("login") or c["author"]["name"] for c in commits})}


def collect(client, leads, today):
    problems, named = [], {}
    for source, get in (("Hacker News", lambda: _hacker_news(client)), ("Framework forum", lambda: _forum(client)),
                        ("Lead", lambda: [x["repo"] for x in leads])):
        try:
            for n in get():
                named.setdefault(n, source)
        except (OSError, KeyError, ValueError):
            problems.append(f"{source} couldn't be read")
    try:
        trending = _trending(client)
    except OSError:
        trending = set()
    if not trending:
        problems.append("GitHub Trending couldn't be read")
    searched = _searched(client, today)
    known = {i["full_name"] for i, _, _ in searched}

    def look_up(pair):
        try:
            return client.github(f"repos/{pair[0]}"), "Seen elsewhere", pair[1]
        except (OSError, ValueError):
            return None

    def judge(c):
        try:
            return _measure(client, *c, today)
        except (OSError, KeyError, TypeError, ValueError) as e:
            failed.append(str(e))
            return None

    failed = []
    with ThreadPoolExecutor(6) as pool:
        extra = [x for x in pool.map(look_up, [p for p in named.items() if p[0] not in known][:60]) if x]
        unique = {}
        for c in extra + searched:
            if c[0]["stargazers_count"] <= rules.MAX_STARS and not c[0].get("archived"):
                unique.setdefault(c[0]["full_name"], c)
        cards = [c for c in pool.map(judge, list(unique.values())[:LIMIT]) if c]
    checked = min(len(unique), LIMIT)
    if failed and len(failed) == checked:
        raise OSError(f"GitHub couldn't be read: {failed[0]}")
    if len(failed) > checked / 5:  # the odd renamed or deleted repo is normal
        problems.append(f"{len(failed)} of {checked} repos couldn't be read")
    for c in cards:
        c["trending"] = c["n"] in trending
        c["seen_on"] = named.get(c["n"], c["seen_on"])
    out = sorted((c for c in cards if c.get("out")), key=lambda c: -c["d7"])[:6]
    good = [c for c in cards if not c.get("out")]
    ranked = {m: rules.rank_repos([{**{k: v for k, v in c.items() if k != "fits"}, "fit": c["fits"][m][0], "why": c["fits"][m][1]}
                                   for c in good]) for m in MACHINES}
    return {"ranked": ranked, "left_out": out, "problems": problems}
