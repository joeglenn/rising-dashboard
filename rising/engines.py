# Copyright 2026 Joe Glenn
"""What each Strix Halo engine released, and which models its makers say it runs."""
import json
import re
from datetime import timedelta
from urllib.parse import urlencode

from . import rules
from .machines import MACHINES

TREE = """query($o:String!,$n:String!,$path:String!){repository(owner:$o,name:$n){object(expression:$path){
... on Tree{entries{name object{... on Blob{text}}}}}}}"""
RAW = "https://raw.githubusercontent.com/"
HF_LINK = re.compile(r"huggingface\.co/(?!api/|datasets/|spaces/|docs/)([\w.-]+/[\w.-]+)")
CODE_ID = re.compile(r"`([A-Za-z][\w.-]*/[\w.-]*\d+B[\w.-]*)`")
OTHER_CARDS = re.compile(r"\b(R9700|7900\w*|9070\w*|780M|890M|RTX\w*|CUDA|NVIDIA)\b", re.I)
# Hugging Face accounts whose uploads are ready to run on that engine
UPLOADS = {"Halogen": [("peonist-ai", True)], "Gufo": [("gufo-org", True), ("loom-fun", False)], "Kyojin": [("yamz-labs", True)]}


class SourceError(Exception):
    pass


def _entry(name, url, official=True, aka=(), added=None, size=None):
    return {"name": name, "url": url, "official": official, "aka": sorted(set(aka)), "added": added, "size_gb": size}


def _files(client, repo, path):
    owner, name = repo.split("/")
    folder = client.graphql(TREE, {"o": owner, "n": name, "path": f"HEAD:{path}"})["repository"]["object"]
    if not folder:
        raise SourceError(f"{repo} moved its {path} folder")
    return {e["name"]: (e["object"] or {}).get("text") or "" for e in folder["entries"]}


def _doc_pages(client, repo, path="docs/models"):
    out = []
    for file, text in _files(client, repo, path).items():
        title = re.search(r"^# (.+)", text, re.M)
        if file.endswith(".md") and file.lower() != "readme.md" and title:
            out.append(_entry(title[1].strip().removeprefix("Run "), f"https://github.com/{repo}/blob/HEAD/{path}/{file}", aka=HF_LINK.findall(text) + CODE_ID.findall(text)))
    if not out:
        raise SourceError(f"{repo} changed its model pages")
    return out


def _release(client, repo, ok=lambda tag: True):
    for r in client.github(f"repos/{repo}/releases?per_page=30"):
        if not r["draft"] and not r["prerelease"] and ok(r["tag_name"]):
            return {"version": r["tag_name"].removeprefix("v"), "date": r["published_at"][:10], "notes": r["body"] or "", "url": r["html_url"]}
    raise SourceError(f"{repo} has no releases")


def _gufo(client, today):
    supports = _doc_pages(client, "gufo-org/gufo")
    for file, text in _files(client, "gufo-org/gufo-extension", "extensions").items():
        try:
            x = json.loads(text)
            base = x["base_model"] if isinstance(x["base_model"], str) else ", ".join(x["base_model"])
            supports.append(_entry(f"{base} ({file.removesuffix('.json')} extension)", x.get("homepage", ""), False, [base]))
        except (ValueError, KeyError, TypeError):
            continue
    return {**_release(client, "gufo-org/gufo"), "supports": supports}


def _lemonade(client, today):
    models = client.json(RAW + "lemonade-sdk/lemonade/main/src/cpp/resources/server_models.json")
    url = "https://github.com/lemonade-sdk/lemonade/blob/main/src/cpp/resources/server_models.json"
    supports = []
    for name, m in models.items():
        if m.get("recipe") == "ryzenai-llm":  # Windows only, and the halo machine runs Linux
            continue
        main = m.get("checkpoint") or (m.get("checkpoints") or {}).get("main", "")
        supports.append(_entry(name, url, aka=[main.split(":")[0]] if main else [], size=m.get("size")))
    if not supports:
        raise SourceError("Lemonade's model list is empty")
    return {**_release(client, "lemonade-sdk/lemonade", lambda t: re.match(r"v\d", t)), "supports": supports}


def _halogen(client, today):
    repo = "peonist-ai/halogen-flash-server"
    top = re.search(r"^## v?(\d[\w.]*)[^\n]*\n(.*?)(?=^## |\Z)", client.text(f"{RAW}{repo}/main/CHANGELOG.md"), re.M | re.S)
    if not top:
        raise SourceError("Halogen changed its changelog")
    commit = client.github(f"repos/{repo}/commits?path=CHANGELOG.md&per_page=1")
    return {"version": top[1], "date": commit[0]["commit"]["committer"]["date"][:10] if commit else "", "notes": top[2].strip(),
            "url": f"https://github.com/{repo}/blob/main/CHANGELOG.md", "supports": []}


def _kyojin(client, today):
    text = client.text(RAW + "Yamz-Labs/kyojin/main/doc/models.md")
    found = [h.strip() for h in re.findall(r"^## (.+)", text, re.M) if re.search(r"\d", h) and not OTHER_CARDS.search(h)]
    if not found:
        raise SourceError("Kyojin changed its models page")
    url = "https://github.com/Yamz-Labs/kyojin/blob/main/doc/models.md"
    return {**_release(client, "Yamz-Labs/kyojin"), "supports": [_entry(h, url) for h in found]}


def _crucible(client, today):
    return {**_release(client, "jaedync/crucible-strix-halo"), "supports": _doc_pages(client, "jaedync/crucible-strix-halo")}


def _llama_cpp(client, today):
    week = str(today - timedelta(days=7))
    recent = [r for r in client.github("repos/ggml-org/llama.cpp/releases?per_page=100") if r["published_at"][:10] >= week]
    if not recent:
        raise SourceError("llama.cpp has no releases this week")
    lines = [next((x.strip() for x in (r["body"] or "").splitlines() if x.strip() and not x.startswith("<")), "") for r in recent]
    return {"version": recent[0]["tag_name"], "date": recent[0]["published_at"][:10], "notes": "\n".join(x for x in lines if x),
            "url": "https://github.com/ggml-org/llama.cpp/releases", "supports": []}


def _readme(client, repo, heading):
    """One section of a README, up to the next heading of the same size."""
    found = re.search(rf"^## {heading}[^\n]*\n(.*?)(?=^## |\Z)", client.text(f"{RAW}{repo}/HEAD/README.md"), re.M | re.S)
    if not found:
        raise SourceError(f"{repo} changed its README")
    return found[1]


def _listed(repo, supports):
    if not supports:
        raise SourceError(f"{repo} changed its model list")
    return supports


def _table(text):
    rows = [[c.strip() for c in x.strip().strip("|").split("|")] for x in text.splitlines() if x.startswith("|")]
    return [r for r in rows if not set(r[0]) <= set("-: ")][1:]


def _basalt_ada(client, today):
    repo = "KurrynDev13/Basalt-Ada"
    return {**_release(client, repo), "supports": [s for s in _doc_pages(client, repo) if s["name"] != "Models"]}


def _strata(client, today):
    repo, url = "Niko1221/Strata", "https://github.com/Niko1221/Strata#models"
    blocks = _readme(client, repo, "Models").split("<details>")[1:]
    found = [(re.search(r"<b>(.+?)</b>", b), b) for b in blocks]
    return {**_release(client, repo), "supports": _listed(repo, [_entry(m[1], url, aka=HF_LINK.findall(b)) for m, b in found if m])}


def _polystrata(client, today):
    repo = "simplexai-labs/PolyStrata"
    supports = []
    for row in _table(_readme(client, repo, "How fast is it")):
        page = re.search(r"\((docs/models/[\w.-]+)\)", row[-1])
        if page and " ".join(row).count("does not run") < 2:
            supports.append(_entry(row[0], f"https://github.com/{repo}/blob/HEAD/{page[1]}"))
    return {**_release(client, repo), "supports": _listed(repo, supports)}


def _seppia(client, today):
    repo = "sfumato-ai/seppia"
    names = re.findall(r"^- \[(.+?)\]\((#[\w.-]+)\)", _readme(client, repo, "Supported Models"), re.M)
    return {**_release(client, repo), "supports": _listed(repo, [_entry(n, f"https://github.com/{repo}{a}") for n, a in names])}


def _flyx(client, today):
    repo, url = "enwove/flyx", "https://github.com/enwove/flyx#supported-models--hardware"
    row = next((r for r in _table(_readme(client, repo, "Supported Models")) if r[0] == "Architectures"), None)
    full = client.text(f"{RAW}{repo}/HEAD/README.md")
    ids = set(re.findall(r"\b[A-Z][A-Za-z]+[\w.-]*-\d+B(?:-A\d+B)?\b", full))
    names = [n.strip() for n in re.sub(r"\([^()]*\)", "", row[1] if row else "").split(",") if n.strip()]
    supports = []
    for n in names:
        # "Qwen4Exp" is an architecture; the README names its models elsewhere, as in Qwen4-35B-A3B
        family = re.match(r"[A-Za-z]+(?:\d+(?:\.\d+)?)?", n)
        supports.append(_entry(n, url, aka=[i for i in ids if family and i.lower().startswith(family[0].lower())]))
    return {**_release(client, repo), "supports": _listed(repo, supports)}


def _exllama(client, today):
    repo = "turboderp-org/exllamav3"
    names = [", ".join(re.findall(r"\*\*(.+?)\*\*", r[0])) for r in _table(_readme(client, repo, "Architecture support"))]
    url = f"https://github.com/{repo}#architecture-support"
    return {**_release(client, repo), "supports": _listed(repo, [_entry(n, url) for n in names if n])}


def _tqllm(client, today):
    repo, url = "turbo-tan/tqllm", "https://github.com/turbo-tan/tqllm/blob/HEAD/docs/SUPPORTED.md"
    text = client.text(f"{RAW}{repo}/HEAD/docs/SUPPORTED.md").split("\n## ")[0]
    rows = [r for r in _table(text) if not re.search(r"\bMac\b|CPU only", r[0])]
    found = [_entry(re.sub(r" \(\d[\d.]*\)$", "", r[0]), url, aka=HF_LINK.findall(" ".join(r))) for r in rows]
    return {**_release(client, repo), "supports": _listed(repo, found)}


HALO, CUDA, BOTH = ["halo"], ["cuda"], ["halo", "cuda"]
ENGINES = {
    "Gufo": ("gufo-org/gufo", _gufo, HALO), "Lemonade": ("lemonade-sdk/lemonade", _lemonade, HALO),
    "Halogen": ("peonist-ai/halogen-flash-server", _halogen, HALO), "Kyojin": ("Yamz-Labs/kyojin", _kyojin, HALO),
    "Crucible": ("jaedync/crucible-strix-halo", _crucible, HALO),
    "Basalt-Ada": ("KurrynDev13/Basalt-Ada", _basalt_ada, CUDA), "Strata": ("Niko1221/Strata", _strata, CUDA),
    "PolyStrata": ("simplexai-labs/PolyStrata", _polystrata, CUDA), "seppia": ("sfumato-ai/seppia", _seppia, CUDA),
    "FLYX": ("enwove/flyx", _flyx, CUDA), "ExLlamaV3": ("turboderp-org/exllamav3", _exllama, CUDA),
    "tqLLM": ("turbo-tan/tqllm", _tqllm, CUDA), "llama.cpp": ("ggml-org/llama.cpp", _llama_cpp, BOTH)}


def _uploads(client, account, official):
    q = urlencode([("author", account), ("sort", "createdAt"), ("direction", -1), ("limit", 100),
                   ("expand[]", "createdAt"), ("expand[]", "tags")])
    out = []
    for m in client.json("https://huggingface.co/api/models?" + q):
        name = m["id"].split("/")[1]
        if not OTHER_CARDS.search(name.replace("-", " ")):
            base = [t.split(":")[-1] for t in m["tags"] if t.startswith("base_model:")]
            out.append(_entry(name, "https://huggingface.co/" + m["id"], official, [*base, m["id"]], m["createdAt"][:10]))
    return out


def collect(client, today):
    """(engines, problems). An engine that can't be read is missing, so its last good data stays in use."""
    found, problems = [], {}
    for name, (repo, read, machines) in ENGINES.items():
        try:
            e = read(client, today)
            for account, official in UPLOADS.get(name, ()):
                e["supports"] += _uploads(client, account, official)
            found.append({"name": name, "repo": repo, "machines": machines, **e})
        except (OSError, SourceError, KeyError, TypeError, ValueError, IndexError) as err:
            problems[name] = str(err) or type(err).__name__
    return found, problems


def additions(before, after, day):
    """Models an engine lists now and didn't before. An engine with no earlier record sets a baseline."""
    def key(name):
        return frozenset(rules.tokens(name)) or name  # a reworded title is still the same model

    old = {e["name"]: {key(s["name"]) for s in e["supports"]} for e in before or []}
    return [{"engine": e["name"], "day": day, **s} for e in after if e["name"] in old
            for s in e["supports"] if key(s["name"]) not in old[e["name"]]]


def spotted(client, leads, today):
    """Possible new engines per machine. Leads only: nothing here is evidence that something runs."""
    known = {repo.lower() for repo, _, _ in ENGINES.values()}
    since, out = today - timedelta(days=30), {}
    for machine, about in MACHINES.items():
        rows = {x["repo"]: {"repo": x["repo"], "desc": x["why"], "stars": None, "pushed": "", "source": "Web search"}
                for x in leads if x["machine"] == machine}
        for term in about["spotted"]:
            q = urlencode({"q": f"{term} in:name,description,topics pushed:>{since}", "sort": "updated", "per_page": 30})
            for r in client.github("search/repositories?" + q)["items"]:
                if r["pushed_at"][:10] < str(since) or rules.looks_fake(r["stargazers_count"], r["forks_count"], r["open_issues_count"]):
                    continue
                if r["stargazers_count"] >= 5:
                    rows.setdefault(r["full_name"], {"repo": r["full_name"], "desc": (r["description"] or "")[:300],
                                                     "stars": r["stargazers_count"], "pushed": r["pushed_at"][:10], "source": "GitHub search"})
        fresh = [r for r in rows.values() if r["repo"].lower() not in known]
        out[machine] = sorted(fresh, key=lambda r: (r["source"] != "Web search", -(r["stars"] or 0)))[:10]
    return out
