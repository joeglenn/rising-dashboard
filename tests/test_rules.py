# Copyright 2026 Joe Glenn
import json
import os
import unittest
from datetime import date

from rising import rules as R


class Growth(unittest.TestCase):
    def test_future_days_are_not_zeros(self):
        h = [{"week": 1797724800, "days": [217, 214, 151, 119, 0, 0, 0]},
             {"week": 1797120000, "days": [17, 11, 13, 7, 262, 127, 139]}]
        self.assertEqual(R.daily(h, date(2026, 12, 24))[-5:], [139, 217, 214, 151, 119])

    def test_only_42_days_are_kept_oldest_first(self):
        h = [{"week": 1797724800 - 604800 * i, "days": [i] * 7} for i in range(8)]
        d = R.daily(h, date(2026, 12, 24))
        self.assertEqual((len(d), d[-1], d[0]), (42, 0, 6))

    def test_growth_rate(self):
        d = [13, 7, 17, 11, 13, 7, 133] + [262, 127, 139, 217, 214, 151, 115]
        self.assertEqual(R.growth(d), {"d7": 1225, "p7": 201, "rate": 1225 / 201})

    def test_one_day_spike_left_out(self):
        d = [0] * 4 + [384, 3, 947, 6, 2, 4, 3, 3, 0, 0]
        self.assertEqual(R.left_out(d), "70% of its recent stars came in one day")

    def test_forty_percent_drop_left_out(self):
        self.assertEqual(R.left_out([223] * 7 + [132] * 7), "Down 41% on the week before")

    def test_new_repo_with_short_history(self):
        d = [20, 25, 30, 35, 40]
        self.assertEqual(R.growth(d)["rate"], 15.0)
        self.assertIsNone(R.left_out(d))

    def test_no_stars_at_all(self):
        self.assertIsNone(R.left_out([]))
        self.assertEqual(R.growth([])["rate"], 0)


class Fit(unittest.TestCase):
    def test_fit(self):
        for text, want in [("Requires NVIDIA GPU with CUDA 13", "no"),
                           ("Needs an NVIDIA card. AMD on Linux works for one model", "unclear"),
                           ("NVIDIA, AMD on Linux, Intel Arc", "likely"),
                           ("Built for Strix Halo", "likely"),
                           ("Runs on Linux. Uses NVIDIA's Parakeet model; other languages only get Whisper", "unclear"),
                           ("Works on CPU. Requires CUDA for the big model", "unclear"),
                           ("Self-host with Docker: docker compose up -d", "runs"),
                           ("A nice library", "unclear"), ("", "unclear")]:
            self.assertEqual(R.repo_fit(text)[0], want, text)

    def test_sample_readmes(self):
        """Sample READMEs written for this test. "ok" in the labels means "runs" or "likely"."""
        here = os.path.join(os.path.dirname(__file__), "fixtures", "readme")
        for file, judge in (("labels.json", R.repo_fit), ("labels-cuda.json", R.nvidia_fit)):
            with open(os.path.join(here, file)) as f:
                labels = json.load(f)
            got = {}
            for name in labels:
                with open(os.path.join(here, name.replace("/", "__") + ".md")) as f:
                    fit = judge(f.read())[0]
                got[name] = "ok" if fit in ("runs", "likely") else fit
            self.assertEqual((file, got), (file, labels))

    def test_laptop(self):
        for text, want in [("Requires an NVIDIA GPU with 24 GB of VRAM", "no"), ("Requires 12 GB VRAM. NVIDIA, Windows", "likely"),
                           ("Windows with an NVIDIA card (24 GB for most apps)", "no"), ("Built for Strix Halo", "no"),
                           ("A Windows app", "runs"), ("Windows is not supported yet. Runs on Linux", "likely"),
                           ("Needs CUDA", "unclear"), ("Requires CUDA on Linux", "likely"), ("NVIDIA RTX 40 series", "likely"),
                           ("Fast on any GPU", "unclear"), ("", "unclear")]:
            self.assertEqual(R.nvidia_fit(text)[0], want, text)

    def test_every_verdict_has_a_reason(self):
        for t in ("Requires CUDA", "docker", "", "AMD on Linux"):
            self.assertTrue(R.repo_fit(t)[1])

    def test_media_model_never_wont_fit(self):
        self.assertEqual(R.model_fit("image-to-video", False, "")[0], "unclear")
        self.assertEqual(R.model_fit("text-generation", False, "")[0], "no")
        self.assertEqual(R.model_fit("image-to-3d", False, "a Mac or Linux with an NVIDIA GPU")[0], "no")
        self.assertEqual(R.model_fit("text-generation", True, "")[0], "fits")


class Ranking(unittest.TestCase):
    def test_fit_first_then_rate(self):
        rows = [{"n": n, "fit": f, "rate": r, "d7": 50} for n, f, r in
                (("a", "no", 9), ("b", "unclear", 5), ("c", "runs", 1), ("d", "likely", 2))]
        self.assertEqual([r["n"] for r in R.rank_repos(rows)], ["d", "c", "b", "a"])

    def test_huge_rates_from_nothing_are_ranked_by_stars(self):
        rows = [{"n": "small", "fit": "runs", "rate": 30, "d7": 60}, {"n": "big", "fit": "runs", "rate": 12, "d7": 900}]
        self.assertEqual([r["n"] for r in R.rank_repos(rows)], ["big", "small"])

    def test_bought_stars_are_spotted(self):
        self.assertTrue(R.looks_fake(395, 0, 0))
        self.assertFalse(R.looks_fake(167, 14, 3))
        self.assertFalse(R.looks_fake(60, 0, 0))
        self.assertFalse(R.looks_fake(400, 1, 9))

    def test_lead_needs_more_than_one_contributor(self):
        self.assertEqual(R.pick_lead([{"n": "a/x", "fit": "runs", "authors": 1}, {"n": "b/y", "fit": "runs", "authors": 2}], set())["n"], "b/y")

    def test_lead_not_repeated(self):
        rows = [{"n": "a/x", "fit": "runs", "authors": 3}, {"n": "b/y", "fit": "likely", "authors": 3}, {"n": "c/z", "fit": "unclear", "authors": 3}]
        self.assertEqual(R.pick_lead(rows, set())["n"], "a/x")
        self.assertEqual(R.pick_lead(rows, {"a/x"})["n"], "b/y")
        self.assertIsNone(R.pick_lead(rows, {"a/x", "b/y"}))

    def test_headline(self):
        self.assertEqual(R.headline({"n": "g/garden-map", "rate": 6.09, "d7": 1225, "p7": 201}),
                         "garden-map drew six times the stars it did the week before")
        self.assertEqual(R.headline({"n": "m/night-owl", "rate": 1.04, "d7": 1322, "p7": 1271}),
                         "night-owl gained 1,322 stars this week")
        self.assertEqual(R.headline({"n": "a/new", "rate": 30.0, "d7": 300, "p7": 3}),
                         "new went from almost nothing to 300 new stars this week")
        self.assertEqual(R.headline({"n": "a/dbl", "rate": 2.1, "d7": 210, "p7": 100}),
                         "dbl drew twice the stars it did the week before")


class Models(unittest.TestCase):
    def test_engine_runs_needs_every_token(self):
        self.assertTrue(R.engine_runs("mistralai/NemoChonk-Nano-95B-A7B-Preview", ["NemoChonk Nano 95B-A7B"]))
        self.assertTrue(R.engine_runs("zai-org/GLM-5.3-Flash", ["GLM 5.3 Flash"]))
        self.assertTrue(R.engine_runs("meta-models/Muse-Glimmer-1.5-30B", ["Muse Glimmer 1.5 and 1.0 30B"]))
        self.assertTrue(R.engine_runs("Qwen/Qwen3.8-27B", ["unsloth/Qwen3.8-27B-GGUF:Qwen3.8-27B-UD-Q4_K_XL.gguf"]))
        self.assertFalse(R.engine_runs("x/Muse-Glimmer-1.5-30B-Uncensored", ["Muse Glimmer 1.5 30B"]))
        self.assertFalse(R.engine_runs("x/Muse-30B", ["Muse 7B", "Other 30B"]))
        self.assertFalse(R.engine_runs("x/chat", ["anything"]))

    def test_reuploads_fold_into_base(self):
        rows = [{"id": "u/Muse-GGUF", "base": "m/Muse", "trend": 60, "passes": True},
                {"id": "m/Muse", "base": None, "trend": 90, "passes": False},
                {"id": "z/Muse-Uncensored-GGUF", "base": "m/Muse", "trend": 50, "passes": False}]
        g = R.group_models(rows)
        self.assertEqual([(x["id"], x["versions"], x["passes"], x["trend"]) for x in g], [("m/Muse", 3, True, 90)])
        self.assertEqual(g[0]["children"], ["u/Muse-GGUF", "z/Muse-Uncensored-GGUF"])

    def test_reupload_without_its_base_in_the_list_still_makes_one_card(self):
        rows = [{"id": "u/Muse-GGUF", "base": "m/Muse", "trend": 60, "passes": True},
                {"id": "z/Muse-GGUF", "base": "m/Muse", "trend": 50, "passes": True}]
        self.assertEqual([(x["id"], x["versions"]) for x in R.group_models(rows)], [("m/Muse", 2)])

    def test_chain_of_bases_folds_to_the_root(self):
        rows = [{"id": "a/base", "base": None, "trend": 5, "passes": True},
                {"id": "b/tune", "base": "a/base", "trend": 9, "passes": True},
                {"id": "c/tune-GGUF", "base": "b/tune", "trend": 3, "passes": True}]
        self.assertEqual([(x["id"], x["versions"]) for x in R.group_models(rows)], [("a/base", 3)])


if __name__ == "__main__":
    unittest.main()
