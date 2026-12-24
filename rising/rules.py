# Copyright 2026 Joe Glenn
"""Every decision Rising makes, as pure functions."""
import re
from datetime import datetime, timedelta, timezone

MIN_WEEK = 50
MAX_STARS = 10_000
SPIKE = 0.60
DROP = 0.40
MAX_AGE_DAYS = 365
TIERS = {"runs": 0, "likely": 0, "unclear": 1, "no": 2}
MEDIA = ("image", "video", "audio", "speech", "3d", "voice", "music")
WORDS = {3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}


def daily(history, today):
    """GitHub's weekly star history as a flat list, oldest first, finished days only."""
    days = []
    for week in sorted(history, key=lambda w: w["week"]):
        start = datetime.fromtimestamp(week["week"], timezone.utc).date()
        days += [n for i, n in enumerate(week["days"]) if start + timedelta(days=i) < today]
    return days[-42:]


def growth(days):
    d7, p7 = sum(days[-7:]), sum(days[-14:-7])
    return {"d7": d7, "p7": p7, "rate": d7 / max(p7, 10)}


def left_out(days):
    recent, g = days[-14:], growth(days)
    if sum(recent) and max(recent) > SPIKE * sum(recent):
        return f"{round(100 * max(recent) / sum(recent))}% of its recent stars came in one day"
    if g["p7"] and g["d7"] < (1 - DROP) * g["p7"]:
        return f"Down {round(100 * (1 - g['d7'] / g['p7']))}% on the week before"
    return None


_NV = r"\b(cuda|nvidia)\b"
_MUST = r"\b(requires?|required|needs?|only|must)\b"
_ASKS = r"\b(requires?|required|needs?|only|must)\b.{0,50}\b(cuda|nvidia)\b(?!['’]s)|\b(cuda|nvidia)\b(?!['’]s).{0,50}\b(requires?|required|only)\b"
_AMD = r"\b(amd|rocm|vulkan)\b"


def _has(pattern, text):
    return re.search(pattern, text, re.I) is not None


_NO = (r"\b(not|no|isn['’]t|aren['’]t|doesn['’]t|don['’]t|without)\b[^.]{0,30}\b(support|supported|available|tested|work|works|run|runs)\b"
       r"|\bunsupported\b|\bplanned\b|\bcoming soon\b")


def _lines(readme):
    """README sentences, minus dated news items and those saying something isn't supported."""
    current = (x for x in readme.splitlines() if not re.match(r"[-*\s\[]*20\d\d-\d\d-\d\d", x))
    return [x for line in current for x in re.split(r"(?<=[.!?]) +", line) if not _has(_NO, x)]


def nvidia_fit(readme):
    """The cuda machine: a laptop RTX 4090 with 16 GB, on Windows, with Linux possible."""
    lines = _lines(readme)
    text = "\n".join(lines)
    asks = [int(a or b) for x in lines if _has(_MUST, x)
            for a, b in re.findall(r"(\d+) ?Gi?B\+?(?: of)? (?:GPU |video )?VRAM|VRAM[^\d\n]{0,15}(\d+) ?Gi?B", x, re.I)]
    asks += [int(n) for x in lines if _has(_NV, x) for n in re.findall(r"\bcard\b[^\d\n]{0,12}?(\d+) ?GB", x, re.I)]
    if asks and min(asks) > 16:
        return "no", f"README asks for {min(asks)} GB of VRAM"
    windows, linux = _has(r"\bwindows\b", text), _has(r"\blinux\b", text)
    if not _has(_NV, readme):
        if _has(r"\bstrix[ -]halo\b|\bryzen ai\b|\brocm\b", text):
            return "no", "Made for AMD"
        if _has(r"\b(gpus?|vram)\b", text):
            return "unclear", "README doesn't say which graphics cards"
        if windows or _has(r"\bdocker\b", text):
            return "runs", "Supports Windows" if windows else "Has a Docker setup"
        return ("likely", "Needs Linux") if linux else ("unclear", "README doesn't say")
    if _has(r"\bblackwell\b|\bsm_12\d", text) and not _has(r"\brtx[ -]?40|\b4090\b|\bsm_89\b|\bada\b|\b40[ -]series\b|/ ?40\b", text):
        return "unclear", "README names newer NVIDIA cards than yours"
    # A line that wants 24 GB or more describes a bigger card than the laptop's
    if any(_has(_NV, x) and _has(r"\bwindows\b|\b16 ?GB\b|\brtx ?40|\bsm_89\b|\bada lovelace\b", x)
           and not _has(r"\b(24|32|48|80|96) ?Gi?B\b", x) for x in lines):
        return "likely", "README lists NVIDIA cards like yours"
    if any(_has(_ASKS, x) for x in lines) and (windows or linux):
        return "likely", "README asks for NVIDIA" + ("" if windows else " and Linux")
    return "unclear", "README doesn't say if 16 GB is enough"


def repo_fit(readme):
    """The halo machine: Strix Halo on Linux, no CUDA."""
    lines = _lines(readme)
    text = "\n".join(lines)
    if any(_has(_ASKS, x) for x in lines):
        if _has(_AMD, readme):
            return "unclear", "AMD support varies"
        if _has(r"\bcpu\b", readme):
            return "unclear", "Some features need NVIDIA"
        return "no", "README asks for NVIDIA"
    if _has(r"\bstrix[ -]halo\b|\bgfx1151\b", text) or any(_has(_AMD, x) and _has(r"\blinux\b", x) for x in lines):
        return "likely", "README lists AMD on Linux"
    if not _has(r"\b(cuda|nvidia|gpus?|vram)\b", readme):
        if _has(r"\bdocker\b", text):
            return "runs", "Has a Docker setup"
        if _has(r"\blinux\b", text):
            return "runs", "Supports Linux"
    return "unclear", "README doesn't say"


def rank_repos(rows, taste=None):
    """Fit first, then growth, nudged by your taste. Past tenfold the rate only says "new", so stars decide."""
    taste = taste or {}
    return sorted(rows, key=lambda r: (TIERS[r["fit"]], -min(r["rate"], 10) * (1 + .15 * taste.get(r.get("topic"), 0)), -r["d7"]))


def looks_fake(stars, forks, talk):
    """Bought stars: hundreds of them, yet nobody forked it or opened an issue or pull request."""
    return stars >= 100 and forks < stars / 100 and talk == 0


def pick_lead(ranked, recent_leads):
    return next((r for r in ranked if TIERS[r["fit"]] == 0 and r["authors"] >= 2 and r["n"] not in recent_leads), None)


def headline(repo):
    name, rate = repo["n"].split("/")[1], repo["rate"]
    if repo["p7"] < 10:
        return f"{name} went from almost nothing to {repo['d7']:,} new stars this week"
    if rate >= 2:
        times = "twice" if rate < 3 else f"{WORDS.get(int(rate), int(rate))} times"
        return f"{name} drew {times} the stars it did the week before"
    return f"{name} gained {repo['d7']:,} stars this week"


_NOISE = {"gguf", "preview", "instruct", "it", "chat", "hf"}
_QUANT = re.compile(r"^(i?q\d+|[bf]p?\d+|int\d|nvfp4|mxfp4|\d+bit|exl[23]|ud|k|m|s|l|xl|xs|xxs)$")


def tokens(name):
    words = re.split(r"[^a-z0-9.]+", name.split("/")[-1].lower())
    return {w for w in (x.strip(".") for x in words) if w and w not in _NOISE and not _QUANT.match(w)}


_VARIANT = {"turbo", "coder", "edit", "distill", "distilled", "lite", "mini", "nano", "flash", "pro", "max"}


def engine_runs(model_name, entries):
    """True only when one entry names every part of the model, and isn't a different variant of it."""
    want = tokens(model_name)
    return bool(want) and any(want <= has and not (has - want) & _VARIANT for has in map(tokens, entries))


def runs_on(model_name, engines):
    return [e["name"] for e in engines if any(engine_runs(model_name, [s["name"], *s["aka"]]) for s in e["supports"])]


def group_models(rows):
    """One card per original model. Re-uploads carry the original's id in "base"."""
    base = {r["id"]: r["base"] for r in rows}

    def root(id):
        seen = set()
        while base.get(id) and id not in seen:
            seen.add(id)
            id = base[id]
        return id

    cards = {}
    for r in rows:
        cards.setdefault(root(r["id"]), []).append(r)
    out = []
    for id, group in cards.items():
        main = next((r for r in group if r["id"] == id), None) or max(group, key=lambda r: r["trend"])
        out.append({**main, "id": id, "base": None, "versions": len(group),
                    "children": [r["id"] for r in group if r["id"] != id],
                    "passes": any(r["passes"] for r in group), "trend": max(r["trend"] for r in group)})
    return sorted(out, key=lambda r: -r["trend"])


def is_moe(id):
    return re.search(r"-A\d+(\.\d+)?B\b", id, re.I) is not None


def model_fit(kind, passes, card, nvidia=False):
    if not nvidia and any(_has(_NV, x) and (_has(_MUST, x) or _has(r"\bmac\b", x)) for x in card.splitlines()) and not _has(_AMD, card):
        return "no", "Its setup asks for NVIDIA"
    if passes:
        return "fits", "Its files fit"
    if any(m in (kind or "") for m in MEDIA) and "text-to-text" not in kind:
        return "unclear", "Hugging Face can't size this kind of model"
    return "no", "Too big"
