# Copyright 2026 Joe Glenn
import os
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

from rising import collect
from rising.db import DB

D = date(2026, 12, 24)


def repo(n, fit="runs", rate=3.0, d7=200, authors=3, **kw):
    return {"n": n, "desc": "d", "topic": "t", "stars": 900, "days": [1] * 42, "d7": d7, "p7": 60, "rate": rate, "fit": fit,
            "why": "Runs in Docker", "authors": authors, "released": "2026-12-20", "tag": "v1", "seen_on": "GitHub search",
            "trending": False, **kw}


def engine(name, version="1.0", supports=("A 1B",), machines=("halo",)):
    return {"name": name, "repo": f"o/{name}", "version": version, "date": "2026-12-20", "notes": "Adds things.", "url": "https://x", "machines": list(machines),
            "supports": [{"name": s, "url": "https://x/" + s, "official": True, "aka": [], "added": None, "size_gb": None} for s in supports]}


def model(id, runs_on=("Gufo",), **kw):
    return {"id": id, "by": "a", "kind": "text-generation", "trend": 9, "added": "2026-12-20", "licence": "mit", "size_gb": 9,
            "quant": "Q8_0", "runs_on": list(runs_on), "fit": "runs", "why": "Runs on Gufo", "versions": 1, "on_provider": False, **kw}


def star(n, tag=None, day=""):
    return {"n": n, "d": "", "s": 1, "c": "2020-01-01", "p": "2020-01-01", "a": False, "l": "", "t": [], "at": "2020-01-01", "r": [tag, day]}


class FakeLLM:
    up = True

    def models(self):
        return ["a"] if self.up else None

    def categorize(self, rows):
        return {r["n"]: 2 for r in rows} if self.up else {}

    def summarize(self, name, notes):
        return "A summary." if self.up else None

    def describe(self, name, about):
        self.asked.append(name)
        return f"About {name}." if self.up else None

    def keywords(self, name, about):
        return "some words"

    def choose(self, name, about, options):
        return 0

    def translate(self, texts):
        self.asked += texts
        return {t: t.replace("Hola", "Hello") for t in texts}


class Daily(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.db = DB(os.path.join(d.name, "r.db"))
        self.addCleanup(self.db.close)
        login = mock.patch.object(collect.stars, "LOGIN", "someone")
        login.start()
        self.addCleanup(login.stop)
        self.llm, self.releases = FakeLLM(), {}
        self.llm.asked = []
        self.repos = [repo("a/one"), repo("b/two", rate=2), repo("c/three", rate=1.5)]
        self.engines, self.models, self.stars = [engine("Gufo")], [model("m/M-9B")], [star("s/s")]
        self.cuda_repos, self.cuda_models = [], []

    def run_day(self, day=D, **broken):
        client = mock.Mock()
        client.github.side_effect = lambda p: [{"tag_name": self.releases[p.split("/releases")[0][6:]], "html_url": "https://r"}] \
            if p.split("/releases")[0][6:] in self.releases else []
        client.json.return_value = []

        def give(name, value):
            return mock.Mock(side_effect=OSError(broken[name])) if name in broken else mock.Mock(side_effect=lambda *a: value)
        with mock.patch.object(collect.repos, "collect", give("repos", {"ranked": {"halo": self.repos, "cuda": self.cuda_repos}, "left_out": [], "problems": []})), \
             mock.patch.object(collect.engines, "collect", give("engines", (self.engines, {}))), \
             mock.patch.object(collect.engines, "spotted", give("spotted", {})), \
             mock.patch.object(collect.models, "collect", give("models", ({"halo": self.models, "cuda": self.cuda_models}, []))), \
             mock.patch.object(collect.advice, "published", give("speeds", ({"halo": [], "cuda": []}, []))), \
             mock.patch.object(collect.stars, "collect", give("stars", self.stars)):
            return collect.run(self.db, client, self.llm, day)

    def page(self, name, day=D, machine="halo"):
        return self.db.snapshot(str(day), f"{machine}:{name}")

    def texts(self):
        return [a["text"] for a in self.db.pending_alerts()]

    def test_a_normal_day(self):
        self.assertEqual(set(self.run_day().values()), {"ok"})
        t = self.page("today")
        self.assertEqual((t["lead"]["n"], [r["n"] for r in t["runners"]]), ("a/one", ["b/two", "c/three"]))
        self.assertEqual(self.db.stars()[0]["k"], 2)
        self.assertEqual(self.page("engines")["engines"][0]["summary"], "A summary.")

    def test_without_a_github_login_only_stars_are_skipped(self):
        with mock.patch.object(collect.stars, "LOGIN", ""):
            got = self.run_day()
        self.assertEqual(got.pop("stars"), "not set up")
        self.assertEqual(set(got.values()), {"ok"})
        self.assertEqual((self.db.stars(), self.page("today")["lead"]["n"]), ([], "a/one"))

    def test_provider_off_still_publishes(self):
        self.run_day(D - timedelta(days=1))
        self.llm.up = False
        self.stars.append(star("n/new"))
        self.engines = [engine("Gufo", "1.1")]
        self.assertEqual(set(self.run_day().values()), {"ok"})
        self.assertEqual({s["n"]: s["k"] for s in self.db.stars()}, {"s/s": 2, "n/new": None})
        self.assertEqual(self.page("engines")["engines"][0]["summary"], "Adds things.")

    def test_one_failed_source_keeps_the_others(self):
        self.run_day(D - timedelta(days=1))
        got = self.run_day(repos="503 from GitHub")
        self.assertEqual((got["repos"], got["models"]), ("503 from GitHub", "ok"))
        self.assertEqual(len(self.page("discover")["repos"]), 3)
        self.assertEqual(self.db.source("repos")["error"], "503 from GitHub")

    def test_first_ever_run_with_everything_down_still_makes_pages(self):
        self.run_day(repos="x", engines="x", models="x", stars="x", spotted="x")
        self.assertIsNone(self.page("today")["lead"])

    def test_unreadable_engine_keeps_its_last_entry(self):
        self.engines = [engine("Gufo"), engine("Halogen")]
        self.run_day(D - timedelta(days=1))
        self.engines = [engine("Gufo")]
        self.run_day()
        self.assertEqual({e["name"] for e in self.page("engines")["engines"]}, {"Gufo", "Halogen"})

    def test_lead_not_repeated_within_7_days(self):
        self.run_day(D - timedelta(days=1))
        self.run_day()
        self.assertEqual(self.page("today")["lead"]["n"], "b/two")
        self.run_day()
        self.assertEqual(self.page("today")["lead"]["n"], "b/two", "a second run the same day changes nothing")

    def test_hidden_repo_never_leads(self):
        self.db.hide("repo", "a/one")
        self.run_day()
        self.assertEqual(self.page("today")["lead"]["n"], "b/two")

    def test_new_official_model_is_announced_without_watching(self):
        self.run_day(D - timedelta(days=1))
        self.assertEqual(self.texts(), [])
        self.engines = [engine("Gufo", supports=("A 1B", "DeepSeek V5 Engram"))]
        self.run_day()
        self.assertEqual(len(self.texts()), 1)
        self.assertIn("Gufo added DeepSeek V5 Engram", self.texts()[0])
        self.assertEqual(self.page("engines")["additions"][0]["name"], "DeepSeek V5 Engram")
        self.assertIn("DeepSeek V5 Engram", self.page("today")["changed"][0]["title"])
        self.run_day()
        self.assertEqual(len(self.texts()), 1)

    def test_recent_uploads_show_on_the_first_day_without_an_alert(self):
        self.engines[0]["supports"] += [{**self.engines[0]["supports"][0], "name": n, "added": a}
                                        for n, a in (("New 9B", "2026-12-20"), ("Old 9B", "2026-01-01"))]
        self.run_day()
        self.assertEqual([a["name"] for a in self.page("engines")["additions"]], ["New 9B"])
        self.assertEqual(self.texts(), [])

    def test_resorting_keeps_your_choices_and_survives_provider_off(self):
        self.stars.append(star("t/t"))
        self.run_day()
        self.db.set_category("s/s", 7, "you")
        self.llm.up = False
        collect.sort_stars(self.db, self.llm, again=True)
        self.assertEqual({s["n"]: s["k"] for s in self.db.stars()}, {"s/s": 7, "t/t": 2})
        self.llm.up, self.llm.categorize = True, lambda rows: {r["n"]: 4 for r in rows}
        collect.sort_stars(self.db, self.llm, again=True)
        self.assertEqual({s["n"]: s["k"] for s in self.db.stars()}, {"s/s": 7, "t/t": 4})

    def test_many_additions_make_one_message(self):
        self.run_day(D - timedelta(days=1))
        self.engines = [engine("Gufo", supports=["A 1B"] + [f"M{i} 9B" for i in range(12)])]
        self.run_day()
        self.assertEqual(len(self.texts()), 1)
        self.assertIn("7 more", self.texts()[0])

    def test_first_watch_is_silent_then_release_alerts_once(self):
        self.db.save("repo", "w/w", {}, shelf="Watch")
        self.releases = {"w/w": "v1"}
        self.run_day(D - timedelta(days=2))
        self.assertEqual(self.texts(), [])
        self.releases = {"w/w": "v2"}
        self.run_day(D - timedelta(days=1))
        self.run_day()
        self.assertEqual(self.texts(), ["w released v2. https://r"])

    def test_only_blank_descriptions_are_written_and_only_once(self):
        self.repos = [repo("a/one", desc=""), repo("b/two")]
        with mock.patch.object(collect.repos, "readme", return_value="# One\n\nWatches your\nagents.\n"):
            self.run_day(D - timedelta(days=1))
            self.assertEqual({r["n"]: r["desc"] for r in self.page("discover", D - timedelta(days=1))["repos"]},
                             {"a/one": "About a/one.", "b/two": "d"})
            self.assertNotIn("b/two", self.llm.asked)
            self.llm.asked.clear()
            self.repos = [repo("a/one", desc="")]
            self.run_day()
            self.assertNotIn("a/one", self.llm.asked)

    def test_readme_opening_stands_in_when_provider_is_off(self):
        self.llm.up, self.repos = False, [repo("a/one", desc="")]
        with mock.patch.object(collect.repos, "readme", return_value="# One\n\nWatches your\nagents.\n"):
            self.run_day()
        self.assertEqual(self.page("discover")["repos"][0]["desc"], "Watches your agents.")

    def test_foreign_star_descriptions_are_translated_once(self):
        self.stars = [{**star("s/s"), "d": "Hola"}]
        self.run_day(D - timedelta(days=1))
        self.assertEqual(self.db.stars()[0]["d"], "Hello")
        self.llm.asked.clear()
        self.stars = [{**star("s/s"), "d": "Hola"}]
        self.run_day()
        self.assertEqual((self.db.stars()[0]["d"], self.llm.asked), ("Hello", []))

    def test_kept_items_never_alert(self):
        self.db.save("repo", "w/w", {})
        self.releases = {"w/w": "v1"}
        self.run_day(D - timedelta(days=1))
        self.releases = {"w/w": "v2"}
        self.run_day()
        self.assertEqual(self.texts(), [])

    def test_watched_engine_release(self):
        self.db.save("engine", "Gufo", {}, shelf="Watch")
        self.run_day(D - timedelta(days=1))
        self.engines = [engine("Gufo", "1.1")]
        self.run_day()
        self.assertEqual(self.texts(), ["Gufo released 1.1. https://x"])

    def test_new_engine_support_for_a_watched_model(self):
        self.db.save("model", "m/M-9B", {}, shelf="Watch")
        self.models = []
        self.engines.append(engine("Halogen"))
        self.run_day(D - timedelta(days=1))
        self.engines[1] = engine("Halogen", supports=("A 1B", "M 9B"))
        self.run_day()
        self.assertIn("M-9B now runs on Halogen. https://huggingface.co/m/M-9B", self.texts())

    def test_second_surge_once_in_14_days(self):
        self.db.save("repo", "a/one", {}, shelf="Watch")
        self.repos[0]["rate"] = 1.0
        self.run_day(D - timedelta(days=3))
        self.repos[0]["rate"] = 2.5
        for n in (2, 1, 0):
            self.run_day(D - timedelta(days=n))
        self.assertEqual(self.texts(), ["one is surging again: 200 new stars this week. https://github.com/a/one"])

    def test_what_changed_order(self):
        self.db.save("repo", "w/w", {}, shelf="Watch")
        self.db.put_source("inventory", data={"models": [], "engines": {"Gufo": "1.0"}})
        self.releases = {"w/w": "v1"}
        self.run_day(D - timedelta(days=1))
        self.releases = {"w/w": "v2"}
        self.engines = [engine("Gufo", "1.1", ("A 1B", "New 5B"))]
        self.stars = [star("s/s", "v9", "2026-12-24")]
        self.run_day()
        self.assertEqual([c["kind"] for c in self.page("today")["changed"]], ["watch", "update", "model"])

    def test_quiet_day_has_nothing_new(self):
        self.run_day(D - timedelta(days=1))
        self.run_day()
        self.assertEqual(self.page("today")["changed"], [])

    def test_installed_engine_status(self):
        self.engines = [engine("Crucible"), engine("Gufo", "0.44.0"), engine("Kyojin", "2.0")]
        self.db.put_source("inventory", data={"models": [], "engines": {"Gufo": "0.44.0-3-ge87582a", "Kyojin": "1.9.3"}})
        self.run_day()
        self.assertEqual([(e["name"], e["status"]) for e in self.page("engines")["engines"]],
                         [("Kyojin", "update"), ("Gufo", "current"), ("Crucible", "none")])

    def test_friday_has_at_most_three_and_skips_seen(self):
        self.repos = [repo("a/one"), repo("b/two"), repo("c/three"), repo("d/four"), repo("e/solo", authors=1), repo("f/no", fit="unclear")]
        self.models = [model("m/M-9B"), model("m/Have", on_provider=True)]
        self.db.save("repo", "a/one", {})
        self.db.hide("repo", "b/two")
        self.run_day()
        text = collect.friday(self.db, "2026-12-25")
        self.assertEqual(sum(x in text for x in ("c/three", "d/four", "m/M-9B")), 3)
        for no in ("a/one", "b/two", "e/solo", "f/no", "Have"):
            self.assertNotIn(no, text)
        self.assertEqual(collect.friday(self.db, "2026-12-25"), text)
        self.assertEqual(collect.friday(self.db, "2027-01-01"), "Nothing new worth your time this week.")

    def test_friday_covers_both_machines(self):
        self.cuda_repos, self.cuda_models = [repo("z/laptop")], [model("m/Tiny-9B", ("Basalt-Ada",), why="Runs on Basalt-Ada")]
        self.run_day()
        text = collect.friday(self.db, "2026-12-25")
        self.assertIn("The 4090 laptop: Runs on Basalt-Ada", text)
        self.assertIn("The Inference Provider: Runs on Gufo", text)
        self.assertEqual(text.count("https://"), 3)

    def test_each_machine_sees_only_its_engines_and_news(self):
        self.engines = [engine("Gufo"), engine("Basalt-Ada", machines=["cuda"]), engine("llama.cpp", machines=["halo", "cuda"])]
        self.cuda_repos = [repo("z/laptop")]
        self.run_day(D - timedelta(days=1))
        self.engines[1] = engine("Basalt-Ada", supports=("A 1B", "New 9B"), machines=["cuda"])
        self.run_day()
        names = {m: {e["name"] for e in self.page("engines", machine=m)["engines"]} for m in ("halo", "cuda")}
        self.assertEqual(names, {"halo": {"Gufo", "llama.cpp"}, "cuda": {"Basalt-Ada", "llama.cpp"}})
        self.assertEqual((self.page("today")["changed"], self.page("engines")["additions"]), ([], []))
        self.assertEqual(self.page("today", machine="cuda")["changed"][0]["title"], "Basalt-Ada added New 9B")
        self.assertIn("For the 4090 laptop.", self.texts()[0])

    def test_the_two_pages_do_not_repeat_each_other(self):
        self.cuda_repos = [*self.repos, repo("z/laptop")]
        self.run_day()
        self.assertEqual(self.page("today", machine="cuda")["lead"]["n"], "z/laptop")

    def test_community_uploads_show_without_a_message(self):
        self.run_day(D - timedelta(days=1))
        self.engines = [engine("Gufo", supports=("A 1B", "Loom 9B"))]
        self.engines[0]["supports"][1]["official"] = False
        self.run_day()
        self.assertEqual(self.texts(), [])
        self.assertEqual(self.page("engines")["additions"][0]["name"], "Loom 9B")

    def test_history_is_pruned(self):
        self.db.put_snapshot("2026-12-01", "today", {})
        self.run_day()
        self.assertEqual(self.db.days(), ["2026-12-24"])


if __name__ == "__main__":
    unittest.main()
