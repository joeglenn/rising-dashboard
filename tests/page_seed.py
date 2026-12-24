# Copyright 2026 Joe Glenn
"""Turn a copy of a collected database into one that exercises every state of the page."""
import sys
from datetime import date, timedelta

from rising.db import DB

db = DB(sys.argv[1])
day = db.days()[0]
for page in ("halo:today", "halo:discover", "halo:engines", "cuda:today", "cuda:discover", "cuda:engines"):
    db.put_snapshot(str(date.fromisoformat(day) - timedelta(days=1)), page, db.snapshot(day, page))
today = db.snapshot(day, "halo:today")
today["changed"] = [
    {"kind": "watch", "key": "a", "title": "garden-map released v2.1", "text": "You're watching it.", "url": "https://github.com/a/b", "machines": ["halo"]},
    {"kind": "update", "key": "b", "title": "Gufo 0.44.0 is out", "text": "You have 0.43.1.", "url": "https://x", "machines": ["halo"]},
    {"kind": "stars", "key": "c", "title": "43 of your stars shipped a release", "text": "one and two", "url": "", "machines": ["halo", "cuda"]}]
db.put_snapshot(day, "halo:today", today)
discover = db.snapshot(day, "halo:discover")
discover["repos"][1]["desc"] = "<img src=x onerror=window.pwned=1>"
discover["repos"][0]["taste"] = 2
new = next(m for m in discover["models"] if not m["on_provider"] and m["fit"] != "no")
new["versus"] = {"won": 3, "of": 4, "upgrade": True, "tests": [{"test": "DeepSWE", "score": 80, "best": 74.1, "by": "m/Muse"}]}
new["speeds"] = [{"speed": 80.2, "day": "2026-12-21"}, {"speed": 93.4, "engine": "Crucible", "card": "Strix Halo", "url": "https://github.com/x/y"}]
db.set_setting("swaps", {db.stars()[0]["n"]: {"n": "n/better", "d": "<b>Maintained</b>"}})
for s in db.saved():
    db.unsave(s["kind"], s["id"])
for r in db.results():
    db.set_result(r["kind"], r["id"], None)
db.put_snapshot(day, "halo:discover", discover)
engines = db.snapshot(day, "halo:engines")
engines["engines"][0].update(status="update", installed="0.43.1")
db.put_snapshot(day, "halo:engines", engines)
db.put_source("models", error="503 from Hugging Face")
db.close()
