# Copyright 2026 Joe Glenn
import contextlib
import io
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "hermes"))
import rising_alerts  # noqa: E402
import rising_report  # noqa: E402
import rising_tries  # noqa: E402

real_speeds, real_answer = rising_report.speeds, rising_report.latest_answer
THURSDAY, FRIDAY = datetime(2026, 12, 24, 7), datetime(2026, 12, 25, 7)


class Alerts(unittest.TestCase):
    def go(self, now, replies):
        self.sent = []

        def call(path, body=None):
            self.sent.append((path, body))
            if isinstance(replies.get(path), Exception):
                raise replies[path]
            return replies.get(path)
        out = io.StringIO()
        with mock.patch.object(rising_alerts, "call", call), contextlib.redirect_stdout(out):
            rising_alerts.main(now)
        return out.getvalue()

    def test_nothing_to_say_prints_nothing(self):
        self.assertEqual(self.go(THURSDAY, {"alerts": []}), "")
        self.assertEqual([p for p, _ in self.sent], ["alerts"])

    def test_prints_then_acknowledges(self):
        text = self.go(THURSDAY, {"alerts": [{"id": 4, "text": "Gufo added X."}]})
        self.assertIn("Gufo added X.", text)
        self.assertEqual(self.sent[-1], ("ack", {"ids": [4]}))

    def test_not_acknowledged_when_the_fetch_fails(self):
        with self.assertRaises(OSError):
            self.go(FRIDAY, {"alerts": [{"id": 4, "text": "x"}], "friday": OSError("down")})
        self.assertNotIn("ack", [p for p, _ in self.sent])

    def test_friday_added_only_on_friday(self):
        replies = {"alerts": [], "friday": {"text": "Worth trying"}}
        self.assertEqual(self.go(THURSDAY, replies), "")
        self.assertIn("Worth trying", self.go(FRIDAY, replies))


class Report(unittest.TestCase):
    def test_malformed_leads_are_dropped(self):
        for text in ("", "no json", "[oops", '[{"repo": "../x", "why": "w", "machine": "halo"}]', '[{"repo": "a/b"}]', "[1]",
                     '[{"repo": "a/b", "why": "w", "machine": "mac"}]'):
            self.assertEqual(rising_report.leads(text), [], text)

    def test_good_leads_pass(self):
        self.assertEqual(rising_report.leads('Here: [{"repo": "a/b", "why": "w", "machine": "cuda", "x": 1}]'),
                         [{"repo": "a/b", "why": "w", "machine": "cuda"}])


class MissingFolders(unittest.TestCase):
    def test_a_bare_machine_reports_nothing_and_does_not_crash(self):
        with tempfile.TemporaryDirectory() as d:
            gone, sent = Path(d) / "gone", []
            with mock.patch.multiple(rising_report, MODELS=gone, COMFYUI=gone, LLAMA_SERVER=gone, CHECKOUTS={"Gufo": gone},
                                     speeds=lambda: real_speeds(gone), latest_answer=lambda: real_answer(cron=gone),
                                     call=lambda *a: sent.append(a)):
                rising_report.main()
        self.assertEqual(sent, [("inventory", {"models": [], "engines": {}, "speeds": {}})])


class Tries(unittest.TestCase):
    def test_same_shelf_in_another_order_is_identical(self):
        a = [{"kind": "repo", "id": "b/b"}, {"kind": "model", "id": "a/a"}, {"kind": "engine", "id": "Gufo"}]
        self.assertEqual(rising_tries.lines(a), rising_tries.lines(a[::-1]))
        self.assertEqual(rising_tries.lines(a), ["https://github.com/b/b", "https://huggingface.co/a/a"])


if __name__ == "__main__":
    unittest.main()
