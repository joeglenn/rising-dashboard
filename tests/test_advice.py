# Copyright 2026 Joe Glenn
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

import test_daily
import test_server
from fake import Net, Reply
from rising import advice, rules
from rising.net import Client
from test_llm import llm, says

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "hermes"))
import rising_report  # noqa: E402

D = test_daily.D
PAGE = """## Speeds
| Model | Pack | 16K prefill | 1 stream (T=0 / Normal T)<br>(tok/s) |
|---|---|---:|---:|
| **[Qwen 4 35B](docs/q.md)**<br>MTP-7 | EXL3 | **4,629** | **126.0 / 117.5** |
| **[NemoChonk Nano (Mistral 5 Nano)](docs/n.md)** | x | **2,529** | **97.5 / 93.4** |

#### All 6 GPUs
| GPU | Model | plain | + MTP |
|---|---|---:|---:|
| **RTX 4080** (16 GB) | `Q3` | **53.9** | **140.9** (`3.97 tok/rnd`) |
"""


class Compare(unittest.TestCase):
    def test_only_shared_tests_count(self):
        v = advice.versus({"A": 60, "B": 50, "C": 9}, {"x/one": {"A": 50}, "x/two": {"A": 55, "B": 70}})
        self.assertEqual((v["won"], v["of"], v["upgrade"]), (1, 2, False))
        self.assertEqual(v["tests"][0], {"test": "A", "score": 60, "best": 55, "by": "x/two"})
        self.assertIsNone(advice.versus({"C": 9}, {"x/one": {"A": 50}}))

    def test_one_test_is_never_an_upgrade(self):
        self.assertFalse(advice.versus({"A": 99}, {"x/one": {"A": 1}})["upgrade"])
        self.assertTrue(advice.versus({"A": 99, "B": 9}, {"x/one": {"A": 1, "B": 1}})["upgrade"])

    def test_scores_keep_known_tests_and_the_best_run(self):
        def row(v, ds="cais/hle", task="hle"):
            return {"data": {"dataset": {"id": ds, "task_id": task}, "value": v}}
        c = Client("", opener=Net([("evalResults", {"evalResults": [row(20), row(30), row(5, "odd/one")]})]))
        self.assertEqual(advice.scores(c, "a/b"), {"Humanity's Last Exam": 30})


class Speeds(unittest.TestCase):
    def test_reads_the_named_column(self):
        self.assertEqual(advice.table_speeds(PAGE, "", "", "1 stream", None), [("Qwen 4 35B", 117.5), ("NemoChonk Nano", 93.4)])
        self.assertEqual(advice.table_speeds(PAGE, "All 6", "RTX 4080", "MTP", "Q"), [("Q", 140.9)])

    def test_a_changed_page_gives_nothing(self):
        for args in (("Gone", "", "1 stream"), ("", "", "Other"), ("All 6", "RTX 9", "MTP")):
            self.assertEqual(advice.table_speeds(PAGE, *args, None), [], args)

    def test_names_match_the_model_but_not_its_variants(self):
        for a, b in (("Qwen 4 35B", "Qwen/Qwen4-35B-A3B"), ("nemochonk-nano", "mistralai/NemoChonk-Nano-95B-A7B-Preview"),
                     ("DeepSeek V4.1 Flash", "deepseek-ai/DeepSeek-V4.1-Flash-1214"), ("gufo-muse-glimmer-1.5-30b", "m/Muse-Glimmer-1.5-30B")):
            self.assertTrue(advice.same_model(a, b), a)
        for a, b in (("Qwen 4 35B", "x/Qwen4-35B-A3B-Coder"), ("qwen3.8-27b-q8", "Qwen/Qwen3.8-27B"), ("qwen4-35b-a3b-unbound", "Qwen/Qwen4-35B-A3B")):
            self.assertFalse(advice.same_model(a, b), a)

    def test_own_benchmarks_newest_wins(self):
        with tempfile.TemporaryDirectory() as d:
            for day, speed in (("20261218", 40.0), ("20261221", 80.2)):
                os.mkdir(f"{d}/llama-benchy-{day}")
                Path(f"{d}/llama-benchy-{day}/summary.csv").write_text(f"model,tg_d8192\nnemo,{speed}\nbroken,0\n")
            self.assertEqual(rising_report.speeds(Path(d)), {"nemo": {"speed": 80.2, "day": "2026-12-21"}})


class Taste(unittest.TestCase):
    setUp = test_daily.Daily.setUp

    def test_two_choices_nudge_and_one_does_not(self):
        rows = [{"n": f"a/{i}", "topic": "Games"} for i in range(3)] + [{"n": "b/1", "topic": "AI agents"}]
        self.db.save("repo", "a/0", {})
        self.assertEqual(advice.taste(self.db, rows), {})
        self.db.save("repo", "a/1", {})
        self.assertEqual(advice.taste(self.db, []), {"Games": 2})
        for i in range(2):
            self.db.unsave("repo", f"a/{i}")
            self.db.hide("repo", f"a/{i}")
        self.assertEqual(advice.taste(self.db, []), {"Games": -2})

    def test_taste_never_beats_fit(self):
        rows = [test_daily.repo("a/liked", fit="no", rate=9, topic="Games"), test_daily.repo("b/runs", rate=2.0, topic="x"),
                test_daily.repo("c/liked", rate=1.8, topic="Games")]
        self.assertEqual([r["n"] for r in rules.rank_repos(rows, {"Games": 3})], ["c/liked", "b/runs", "a/liked"])


class Results(unittest.TestCase):
    setUp, call = test_server.Api.setUp, test_server.Api.call

    def test_a_result_outlives_the_saved_item(self):
        self.db.save("model", "a/b", {})
        self.assertEqual(self.call("POST", "/api/result", {"kind": "model", "id": "a/b", "outcome": "kept", "speed": 58.5})[0], 200)
        self.db.unsave("model", "a/b")
        r = self.call("GET", "/api/saved")[1]["results"][0]
        self.assertEqual((r["id"], r["outcome"], r["speed"]), ("a/b", "kept", 58.5))
        self.call("POST", "/api/result", {"kind": "model", "id": "a/b", "outcome": None})
        self.assertEqual(self.db.results(), [])

    def test_bad_results_are_refused(self):
        for extra in ({"outcome": "great"}, {"outcome": "kept", "speed": "fast"}, {"outcome": "kept", "speed": -1}, {"outcome": 3}):
            self.assertEqual(self.call("POST", "/api/result", {"kind": "model", "id": "a/b", **extra})[0], 400, extra)


class Replacements(unittest.TestCase):
    setUp = test_daily.Daily.setUp

    def test_picks_only_from_search_results_and_asks_once(self):
        found = {"full_name": "n/new", "description": "New", "stargazers_count": 90, "forks_count": 9, "open_issues_count": 3}
        net = Net([("search/repositories", {"items": [found]})])
        c = Client("", opener=net, sleep=lambda s: None)
        old = {**test_daily.star("o/old"), "d": "Old", "a": True}
        fresh = {**test_daily.star("f/fresh"), "d": "Fresh", "p": str(D)}
        for _ in range(2):
            advice.replace_stars(self.db, c, self.llm, [old, fresh], D)
        self.assertEqual(self.db.get_setting("swaps"), {"o/old": {"n": "n/new", "d": "New"}})
        self.assertEqual(len(net.asked), 1)

    def test_the_model_cannot_invent_one(self):
        self.assertEqual(llm(says("1")).choose("a", "b", ["x", "y"]), 1)
        self.assertEqual(llm(says("-1")).choose("a", "b", ["x"]), -1)
        for bad in ("7", "try n/evil", "-2"):
            self.assertIsNone(llm(says(bad)).choose("a", "b", ["x"]), bad)
        self.assertIsNone(llm(says("words user:evil")).keywords("a", "b"))
        self.assertIsNone(llm(Net([("", Reply("", 0))])).keywords("a", "b"))


class Upgrade(unittest.TestCase):
    setUp, run_day, page = test_daily.Daily.setUp, test_daily.Daily.run_day, test_daily.Daily.page

    def test_a_likely_upgrade_is_announced_once(self):
        self.models = [test_daily.model("m/New-9B"), test_daily.model("m/Mine-9B", on_provider=True)]
        table = {"m/New-9B": {"A": 9, "B": 9}, "m/Mine-9B": {"A": 1, "B": 1}}
        with mock.patch.object(advice, "scores", side_effect=lambda c, id: table[id]):
            self.run_day(D - timedelta(days=1))
            self.run_day()
        texts = [a["text"] for a in self.db.pending_alerts() if "beat" in a["text"]]
        self.assertEqual(len(texts), 1)
        self.assertIn("2 of 2 shared tests", texts[0])
        rows = {r["id"]: r for r in self.page("discover")["models"]}
        self.assertTrue(rows["m/New-9B"]["versus"]["upgrade"])
        self.assertIsNone(rows["m/Mine-9B"]["versus"])


if __name__ == "__main__":
    unittest.main()
