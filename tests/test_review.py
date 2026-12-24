# Copyright 2026 Joe Glenn
"""One test for each defect the final review found."""
import http.client
import tempfile
import unittest
from datetime import timedelta
from unittest import mock

import test_collect_models as cm
import test_collect_repos as cr
import test_daily
import test_db
import test_engines as te
import test_server
from fake import Reply
from rising import engines, repos, rules, server

D = test_daily.D


class Storage(unittest.TestCase):
    setUp = test_db.Storage.setUp

    def test_restoring_a_removed_item_brings_shelf_and_note_in_one_step(self):
        self.db.save("repo", "a/b", {}, shelf="Try", note="n")
        self.db.save("repo", "a/b", {}, shelf="Keep", note="other")
        s = self.db.saved()[0]
        self.assertEqual((s["shelf"], s["note"]), ("Try", "n"))

    def test_renamed_star_keeps_your_category(self):
        self.db.put_stars([{"n": "old/name", "id": 7}])
        self.db.set_category("old/name", 3, "you")
        self.db.put_stars([{"n": "new/name", "id": 7}])
        self.assertEqual((self.db.stars()[0]["k"], self.db.stars()[0]["by"]), (3, "you"))


class Repos(unittest.TestCase):
    def test_total_failure_is_an_error_not_an_empty_list(self):
        for route in ("stargazers/history", "graphql"):
            c, _ = cr.client([(route, Reply("", 401))])
            with self.assertRaises(OSError):
                repos.collect(c, [], cr.TODAY)

    def test_truncated_reply_is_an_ordinary_failure(self):
        def cut(req):
            raise http.client.IncompleteRead(b"")
        c, _ = cr.client([("example.com", cut)])
        self.assertRaises(OSError, c.json, "https://example.com/x")


class Claims(unittest.TestCase):
    def test_unsupported_platforms_are_not_evidence(self):
        for text in ("Docker is not supported yet. macOS only.", "Linux is not supported.", "Strix Halo is not supported.",
                     "Linux support is planned.", "There is no Linux support yet."):
            self.assertEqual(rules.repo_fit(text)[0], "unclear", text)

    def test_cards_unlike_the_laptops(self):
        for text in ("Requires an NVIDIA Blackwell GPU (sm_120) on Linux or Windows", "NVIDIA RTX 4090 (24GB) or better recommended"):
            self.assertEqual(rules.nvidia_fit(text)[0], "unclear", text)
        self.assertEqual(rules.nvidia_fit("Works with ROCm. CUDA on Windows is not tested")[0], "unclear")
        self.assertEqual(rules.nvidia_fit("NVIDIA RTX 30 / 40 / 50 series, Blackwell included, on Windows")[0], "likely")

    def test_a_variant_is_a_different_model(self):
        self.assertFalse(rules.engine_runs("t/Z-Image", ["Z-Image-Turbo"]))
        self.assertTrue(rules.engine_runs("t/Z-Image-Turbo", ["Z-Image-Turbo-GGUF"]))

    def test_small_model_is_never_too_big_when_the_filter_fails(self):
        got, _ = cm.run([cm.m("a/Small-4B")], [], {"a/Small-4B": [cm.f("a.safetensors", 8)]},
                        canary=([{"id": "zai-org/GLM-5.4"}], [{"id": "zai-org/GLM-5.4"}]))
        self.assertEqual(got["a/Small-4B"]["fit"], "unclear")

    def test_lemonade_skips_windows_only_builds(self):
        e, _ = te.run()
        self.assertEqual(te.names(e["Lemonade"]), ["Qwen-Gufo"])

    def test_retitled_model_is_not_new(self):
        entry = te.Additions().entry
        self.assertEqual(engines.additions(entry("Qwen3.8 27B"), entry("Qwen3.8-27B"), "2026-12-24"), [])


class Watching(unittest.TestCase):
    setUp, run_day, texts = test_daily.Daily.setUp, test_daily.Daily.run_day, test_daily.Daily.texts

    def test_something_already_surging_is_silent(self):
        self.db.save("repo", "a/one", {}, shelf="Watch")
        self.run_day(D - timedelta(days=1))
        self.run_day()
        self.assertEqual(self.texts(), [])

    def test_failed_lookup_is_not_a_baseline(self):
        self.db.save("repo", "w/w", {}, shelf="Watch")
        self.releases = {"w/w": "v1"}
        with mock.patch("rising.collect.Day._latest", side_effect=OSError("down")):
            self.run_day(D - timedelta(days=1))
        self.run_day()
        self.assertEqual(self.texts(), [])

    def test_watching_again_starts_fresh(self):
        self.db.save("repo", "w/w", {}, shelf="Watch")
        self.releases = {"w/w": "v1"}
        self.run_day(D - timedelta(days=3))
        self.db.update_saved("repo", "w/w", shelf="Keep")
        self.run_day(D - timedelta(days=2))
        self.releases = {"w/w": "v2"}
        self.db.update_saved("repo", "w/w", shelf="Watch")
        self.run_day(D - timedelta(days=1))
        self.assertEqual(self.texts(), [])

    def test_llama_cpp_builds_alert_weekly_at_most(self):
        self.db.save("engine", "llama.cpp", {}, shelf="Watch")
        for n in range(8, -1, -1):
            self.engines = [test_daily.engine("llama.cpp", f"b{100 - n}")]
            self.run_day(D - timedelta(days=n))
        self.assertLessEqual(len(self.texts()), 1)


class Site(unittest.TestCase):
    setUp, call = test_server.Api.setUp, test_server.Api.call

    def test_an_engine_on_the_try_shelf_points_to_its_repo(self):
        self.call("POST", "/api/save", {"kind": "engine", "id": "Gufo", "data": {}, "shelf": "Try", "note": "n"})
        self.assertEqual(self.db.saved()[0]["note"], "n")
        self.assertEqual(self.call("GET", "/api/provider/tries", token="sekrit")[1], [{"kind": "engine", "id": "gufo-org/gufo"}])

    def test_only_one_collection_at_a_time(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(server.collect, "run") as run:
            with server.only_one(d) as mine:
                self.assertTrue(mine)
                self.assertIsNone(server.collect_once(None, None, None, None, d))
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
