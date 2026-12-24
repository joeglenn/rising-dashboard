# Copyright 2026 Joe Glenn
"""Trending Hugging Face models, and whether each of your machines could run them."""
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urlencode

from . import rules
from .machines import MACHINES

API = "https://huggingface.co/api/"
CARDS = 40
COPY = re.compile(r"uncensored|abliterat|heretic|unbound|unsloth|gguf|mlx|awq|gptq|fp8|bnb|nvfp4", re.I)
EXTRA_FILE = re.compile(r"mmproj|mtp|dflash|dspark|draft|imatrix|lora|vae|encoder", re.I)
QUANT = re.compile(r"(IQ\d\w*|Q\d(?:_\w+?)?|[BF]P?16|F32)(?=[-.]|$)", re.I)


def _list(client, **params):
    q = urlencode([("sort", "trendingScore"), ("direction", -1), *params.items(),
                   *(("expand[]", x) for x in ("trendingScore", "createdAt", "tags", "pipeline_tag"))])
    return client.json(API + "models?" + q)


def _base(model):
    """The original this repackages, or None when it's a model in its own right."""
    for tag in model["tags"]:
        m = re.fullmatch(r"base_model:(quantized|finetune|merge|adapter):(.+)", tag)
        if m and (m[1] == "quantized" or COPY.search(model["id"].split("/")[1])):
            return m[2]
    return None


def size(files, limits):
    """(GB, quantization) of the best download: the largest of Q3 to Q8 under the first limit any of them meets."""
    sets = {}
    for f in files:
        path = f.get("path", "")
        if path.endswith(".gguf") and not EXTRA_FILE.search(path):
            key = re.sub(r"-\d{5}-of-\d{5}", "", path)
            sets[key] = sets.get(key, 0) + f["size"] / 1e9
    if not sets:
        weights = sum(f["size"] for f in files if f.get("path", "").endswith(".safetensors") and "/" not in f["path"]) / 1e9
        return (round(weights, 1), "full") if weights else (None, None)

    def quant(name):
        found = QUANT.findall(name.removesuffix(".gguf"))
        return found[-1].upper() if found else ""

    sets = {k: v for k, v in sets.items() if quant(k)} or sets  # an unlabelled file is usually a helper
    packed = {k: v for k, v in sets.items() if not re.match(r"[BF]P?16|F32", quant(k))}
    good = {k: v for k, v in packed.items() if not re.match(r"I?Q[12]", quant(k))}
    for choice, limit in [(good, x) for x in limits] + [(packed, limits[-1])]:
        under = {k: v for k, v in choice.items() if v < limit}
        if under:
            best = max(under, key=under.get)
            break
    else:
        best = min(sets, key=sets.get)
    return round(sets[best], 1), quant(best)


def _fitting(client, chip):
    """Model ids Hugging Face says fit this chip, or None if a giant gets through and the filter can't be trusted."""
    q = {"author": "zai-org", "search": "GLM-5.4", "limit": 5}
    if not client.json(API + "models?" + urlencode(q)) or client.json(API + "models?" + urlencode({**q, "hardware": chip})):
        return None
    return {m["id"] for m in _list(client, limit=200, hardware=chip)}


def judge(machine, card, files, text, passes, runs_on):
    """What one machine can do with one model."""
    room, most = machine["memory"], machine["memory"] + machine["spill"]
    gb, quant = size(files, [room, most])
    packed = gb is not None and quant != "full"
    # A maker's own engine beats our size check: they know how to overflow into system memory or stream from disk
    ported = [name for name in runs_on if name not in ("Lemonade", "llama.cpp")]
    language = card["kind"] in ("text-generation", "image-text-to-text", "")
    fit, why = rules.model_fit(card["kind"], passes or (packed and gb < room), "" if packed and language else text, machine["spill"] > 0)
    if gb is not None and gb >= room and ported:
        if packed and gb < most:
            fit, why = "runs", f"Runs on {', '.join(ported)}, partly from system memory"
        elif machine["spill"]:  # these engines serve many cards, so a listing doesn't mean this one is enough
            fit, why = "unclear", f"Listed by {', '.join(ported)}, but bigger than your memory"
        else:
            fit, why = "runs", f"Runs on {', '.join(ported)}, partly from disk"
    elif packed and room <= gb < most and rules.is_moe(card["id"]):
        fit, why = "unclear", "Fits with system memory, but no engine confirmed yet"
    elif fit == "fits":
        fit, why = ("runs", "Runs on " + ", ".join(runs_on)) if runs_on else ("unclear", "Fits, but no engine confirmed yet")
    elif fit == "no" and why == "Too big":
        fit, why = ("no", f"Too big for {machine['name']}") if passes is not None or (gb or 0) >= room else ("unclear", "Its size couldn't be checked today")
    return {"size_gb": gb, "quant": quant, "runs_on": runs_on, "fit": fit, "why": why}


def collect(client, engines, inventory):
    """({machine: cards}, problems)"""
    fits = {m: _fitting(client, about["chip"]) for m, about in MACHINES.items()}
    problems = [f"Hugging Face's hardware filter can't be trusted today for {MACHINES[m]['name']}" for m, ids in fits.items() if ids is None]
    listed = [{"id": m["id"], "base": _base(m), "trend": round(m["trendingScore"]), "passes": False,
               "kind": m.get("pipeline_tag") or "", "added": m["createdAt"][:10], "gguf": "gguf" in m["tags"],
               "licence": next((t[8:] for t in m["tags"] if t.startswith("license:")), "")} for m in _list(client, limit=100)]
    ggufs = {m["id"] for m in listed if m["gguf"]}

    def finish(card):
        source = next((c for c in card["children"] if c in ggufs and rules.tokens(c) == rules.tokens(card["id"])), None)
        files, text = [], ""
        try:
            if not source and card["id"] not in ggufs:
                q = urlencode({"filter": f"base_model:quantized:{card['id']}", "sort": "downloads", "direction": -1, "limit": 30})
                source = next((m["id"] for m in client.json(API + "models?" + q)
                               if "gguf" in m["id"].lower() and rules.tokens(m["id"]) == rules.tokens(card["id"])), None)
            files = client.json(f"{API}models/{quote(source or card['id'])}/tree/main?recursive=true")
        except (OSError, KeyError, ValueError):
            pass
        try:
            text = client.text(f"https://huggingface.co/{quote(card['id'])}/raw/main/README.md")
        except OSError:
            pass
        shared = {k: card[k] for k in ("id", "kind", "trend", "added", "licence", "versions")}
        out = {}
        for m, about in MACHINES.items():
            passes = None if fits[m] is None else any(i in fits[m] for i in [card["id"], *card["children"]])
            runs_on = rules.runs_on(card["id"], [e for e in engines if m in e["machines"]])
            out[m] = {**shared, "by": card["id"].split("/")[0], **judge(about, card, files, text, passes, runs_on),
                      "on_provider": m == "halo" and rules.engine_runs(card["id"], inventory)}
        return out

    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(finish, rules.group_models(listed)[:CARDS]))
    order = {"runs": 0, "unclear": 1, "no": 2}
    return {m: sorted((r[m] for r in rows), key=lambda r: (order[r["fit"]], -r["trend"])) for m in MACHINES}, problems
