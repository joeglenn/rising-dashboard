# Copyright 2026 Joe Glenn
import os
import sqlite3
import tempfile
import threading
import unittest

from rising.db import DB


class Storage(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.db = DB(os.path.join(self.dir.name, "r.db"))
        self.addCleanup(self.db.close)

    def test_prune_keeps_14_days_and_every_saved_item(self):
        for n in range(1, 21):
            self.db.put_snapshot(f"2026-12-{n:02d}", "today", {"n": n})
        self.db.save("repo", "a/b", {"desc": "x"})
        self.db.prune("2026-12-20")
        self.assertEqual(self.db.days(), [f"2026-12-{n:02d}" for n in range(20, 6, -1)])
        self.assertEqual(len(self.db.saved()), 1)

    def test_partial_updates_do_not_overwrite_each_other(self):
        self.db.save("repo", "a/b", {})
        self.db.update_saved("repo", "a/b", note="try this")
        self.db.update_saved("repo", "a/b", shelf="Watch")
        s = self.db.saved()[0]
        self.assertEqual((s["note"], s["shelf"]), ("try this", "Watch"))

    def test_saving_again_keeps_note_and_shelf(self):
        self.db.save("repo", "a/b", {"desc": "old"})
        self.db.update_saved("repo", "a/b", note="n", shelf="Try")
        self.db.save("repo", "a/b", {"desc": "new"})
        s = self.db.saved()
        self.assertEqual([(x["note"], x["shelf"]) for x in s], [("n", "Try")])

    def test_saved_card_survives_missing_source(self):
        self.db.put_source("repos", data=[{"n": "a/b"}])
        self.db.save("repo", "a/b", {"desc": "kept"})
        self.db.put_source("repos", data=[])
        self.assertEqual(self.db.saved()[0]["data"]["desc"], "kept")

    def test_updating_something_not_saved_reports_false(self):
        self.assertFalse(self.db.update_saved("repo", "no/pe", note="x"))

    def test_unsave_removes_only_that_item(self):
        self.db.save("repo", "a/b", {})
        self.db.save("model", "a/b", {})
        self.db.unsave("repo", "a/b")
        self.assertEqual([s["kind"] for s in self.db.saved()], ["model"])

    def test_your_category_beats_the_model(self):
        self.db.put_stars([{"n": "a/b"}, {"n": "c/d"}])
        self.db.set_category("a/b", 3, "you")
        self.db.set_category("a/b", 5, "model")
        self.db.set_category("c/d", 5, "model")
        self.db.put_stars([{"n": "a/b", "s": 9}, {"n": "c/d"}])
        got = {s["n"]: (s["k"], s["by"]) for s in self.db.stars()}
        self.assertEqual(got, {"a/b": (3, "you"), "c/d": (5, "model")})

    def test_undo_hands_the_choice_back_to_the_model(self):
        self.db.put_stars([{"n": "a/b"}])
        self.db.set_category("a/b", 3, "you")
        self.db.undo_category("a/b", 5)
        self.db.set_category("a/b", 6, "model")
        self.assertEqual((self.db.stars()[0]["k"], self.db.stars()[0]["by"]), (6, "model"))
        self.db.undo_category("a/b", None)
        self.assertIsNone(self.db.stars()[0]["k"])

    def test_unstarred_repo_leaves_but_its_category_returns_with_it(self):
        self.db.put_stars([{"n": "a/b"}])
        self.db.set_category("a/b", 3, "you")
        self.db.put_stars([{"n": "c/d"}])
        self.assertEqual([s["n"] for s in self.db.stars()], ["c/d"])
        self.db.put_stars([{"n": "a/b"}])
        self.assertEqual(self.db.stars()[0]["k"], 3)

    def test_failed_source_keeps_old_data(self):
        self.db.put_source("x", data=[1])
        before = self.db.source("x")
        self.db.put_source("x", error="503")
        after = self.db.source("x")
        self.assertEqual((after["data"], after["error"], after["ok_at"]), ([1], "503", before["ok_at"]))
        self.db.put_source("x", data=[2])
        self.assertIsNone(self.db.source("x")["error"])

    def test_alert_key_is_unique_and_ack_clears(self):
        self.db.add_alert("k", "one")
        self.db.add_alert("k", "two")
        a = self.db.pending_alerts()
        self.assertEqual([x["text"] for x in a], ["one"])
        self.db.ack_alerts([a[0]["id"]])
        self.db.add_alert("k", "three")
        self.assertEqual(self.db.pending_alerts(), [])

    def test_backup_opens_and_keeps_14(self):
        self.db.save("repo", "a/b", {"desc": "x"})
        d = os.path.join(self.dir.name, "bk")
        for n in range(1, 17):
            path = self.db.backup(d, f"2026-12-{n:02d}")
        self.assertEqual(len(os.listdir(d)), 14)
        c = sqlite3.connect(path)
        self.assertEqual(c.execute("select id from saved").fetchall(), [("a/b",)])
        c.close()

    def test_unknown_shelf_or_kind_rejected(self):
        self.db.save("repo", "a/b", {})
        for f in (lambda: self.db.save("repo", "x/y", {}, shelf="Bin"),
                  lambda: self.db.update_saved("repo", "a/b", shelf="Bin"),
                  lambda: self.db.save("bogus", "x", {})):
            self.assertRaises(ValueError, f)

    def test_hide_and_show_again(self):
        self.db.hide("repo", "a/b")
        self.db.hide("repo", "a/b")
        self.assertEqual(self.db.hidden(), {("repo", "a/b")})
        self.db.unhide("repo", "a/b")
        self.assertEqual(self.db.hidden(), set())

    def test_settings_and_leads(self):
        self.assertEqual(self.db.get_setting("m", "d"), "d")
        self.db.set_setting("m", "x")
        self.assertEqual(self.db.get_setting("m"), "x")
        self.db.put_leads([{"repo": "a/b", "why": "1", "machine": "halo"}])
        self.db.put_leads([{"repo": "a/b", "why": "2", "machine": "halo"}, {"repo": "c/d", "why": "3", "machine": "cuda"}])
        self.assertEqual({x["repo"]: x["why"] for x in self.db.leads()}, {"a/b": "2", "c/d": "3"})

    def test_many_threads_can_write(self):
        def go(i):
            self.db.save("repo", f"a/{i}", {})
        ts = [threading.Thread(target=go, args=(i,)) for i in range(20)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(self.db.saved()), 20)


if __name__ == "__main__":
    unittest.main()
