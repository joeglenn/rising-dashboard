# Copyright 2026 Joe Glenn
"""Tell Rising what is on the Inference Provider, and pass on the leads the web-search job found. Silent when it works."""
import csv
import json
import re
import subprocess

from rising_common import call, path_setting

MODELS = path_setting("RISING_MODELS_DIR", "~/models")  # one folder per model
COMFYUI = path_setting("RISING_COMFYUI_DIR", "~/ComfyUI/models")
BENCH = path_setting("RISING_BENCH_DIR", "~/bench")
LLAMA_SERVER = path_setting("RISING_LLAMA_SERVER", "~/llama.cpp/build/bin/llama-server")
CHECKOUTS = {"Gufo": path_setting("RISING_GUFO_DIR", "~/gufo"), "Kyojin": path_setting("RISING_KYOJIN_DIR", "~/kyojin")}
CRON = path_setting("HERMES_HOME", "~/.hermes") / "cron"
REPO = re.compile(r"(?!\.)[\w.-]+/(?!\.)[\w.-]+", re.A)


def run(*command):
    try:
        r = subprocess.run(command, capture_output=True, text=True, timeout=30)
        return (r.stdout + r.stderr).strip() if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def engines():
    found = {name: run("git", "-C", str(folder), "describe", "--tags").removeprefix("v") for name, folder in CHECKOUTS.items()}
    build = re.search(r"build (\d+)", run(str(LLAMA_SERVER), "--version"))
    found["llama.cpp"] = f"build {build[1]}" if build else ""
    return {k: v for k, v in found.items() if v}


def models():
    names = {p.name for p in MODELS.glob("*") if p.is_dir()}  # glob, because a missing folder is simply empty
    for kind in ("*.safetensors", "*.gguf"):
        names |= {p.stem for p in COMFYUI.rglob(kind)}
    return sorted(names)


def speeds(bench=BENCH):
    """Your own llama-benchy results: writing speed with 8K of context, the newest run of each model."""
    out = {}
    for f in sorted(bench.glob("llama-benchy-2*/summary.csv")):
        d = f.parent.name[-8:]
        with open(f, newline="") as rows:
            for r in csv.DictReader(rows):
                if float(r.get("tg_d8192") or 0) > 0:
                    out[r["model"]] = {"speed": float(r["tg_d8192"]), "day": f"{d[:4]}-{d[4:6]}-{d[6:]}"}
    return out


def leads(text):
    """The JSON list in the search job's answer. Anything malformed is dropped."""
    found = re.search(r"\[.*\]", text, re.S)
    try:
        rows = json.loads(found[0]) if found else []
    except ValueError:
        return []
    return [{"repo": x["repo"], "why": x["why"][:300], "machine": x["machine"]} for x in rows if isinstance(x, dict)
            and all(isinstance(x.get(k), str) for k in ("repo", "why", "machine")) and x["machine"] in ("halo", "cuda")
            and REPO.fullmatch(x["repo"])][:20]


def latest_answer(name="rising-leads", cron=CRON):
    if not (cron / "jobs.json").exists():
        return ""
    jobs = json.loads((cron / "jobs.json").read_text())["jobs"]
    id = next((j["id"] for j in jobs if j["name"] == name), None)
    files = sorted((cron / "output" / id).glob("*.md")) if id else []
    return files[-1].read_text().split("## Response")[-1] if files else ""


def main():
    call("inventory", {"models": models(), "engines": engines(), "speeds": speeds()})
    found = leads(latest_answer())
    if found:
        call("leads", found)


if __name__ == "__main__":
    main()
