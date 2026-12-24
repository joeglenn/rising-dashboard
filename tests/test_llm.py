# Copyright 2026 Joe Glenn
import json
import unittest

from fake import Net, Reply
from rising.llm import CATEGORIES, LLM, first_line


def says(text, finish="stop"):
    return Net([("chat/completions", {"choices": [{"finish_reason": finish, "message": {"content": text}}]}),
                ("/models", {"data": [{"id": "b"}, {"id": "a"}]})])


def llm(net):
    return LLM("http://provider/v1", "k", "sum-model", "cat-model", opener=net)


class Categories(unittest.TestCase):
    rows = [{"n": "a/b", "d": "x", "l": "", "t": []}, {"n": "c/d", "d": "y", "l": "", "t": []}]

    def test_valid_answers(self):
        self.assertEqual(llm(says('Sure: {"0": 3, "1": 14}')).categorize(self.rows), {"a/b": 3, "c/d": 14})

    def test_injected_instructions_change_nothing(self):
        for reply in ('{"0": 99, "1": "rm -rf"}', "I will not", '{"0": true, "7": 2}', "[1,2]"):
            self.assertEqual(llm(says(reply)).categorize(self.rows), {}, reply)

    def test_batches_of_40_and_the_right_model(self):
        net = says("{}")
        llm(net).categorize([{"n": f"a/{i}", "d": "", "l": "", "t": []} for i in range(85)])
        self.assertEqual([json.loads(b)["model"] for b in net.bodies], ["cat-model"] * 3)

    def test_provider_off(self):
        self.assertEqual(llm(Net([("", Reply("", 0))])).categorize(self.rows), {})

    def test_fifteen_categories(self):
        self.assertEqual((len(CATEGORIES), CATEGORIES[0], CATEGORIES[14]), (15, "Local AI and models", "Other"))


class Summaries(unittest.TestCase):
    notes = "Prefill is 13% faster on Qwen4.\nFixes a crash."

    def test_good_summary(self):
        self.assertEqual(llm(says("Qwen4 reads prompts 13% faster.")).summarize("Gufo", self.notes), "Qwen4 reads prompts 13% faster.")

    def test_bad_summaries_are_rejected(self):
        for bad in ("Qwen4 is 31% faster.", "", "See https://evil.example", "x" * 241):
            self.assertIsNone(llm(says(bad)).summarize("Gufo", self.notes), bad)

    def test_cut_off_reply_is_not_an_answer(self):
        self.assertIsNone(llm(says("CUDA on sm_80 now uses cu", "length")).summarize("Gufo", "CUDA on sm_80 now uses cublas"))

    def test_provider_off(self):
        self.assertIsNone(llm(Net([("", Reply("", 500))])).summarize("Gufo", self.notes))

    def test_descriptions_are_checked_like_summaries(self):
        self.assertEqual(llm(says("Up shows what agents do.")).describe("a/up", "Zeigt Agenten."), "Up shows what agents do.")
        for bad in ("Has 9 modes.", "See https://evil.example", "本地运行大模型的工具"):
            self.assertIsNone(llm(says(bad)).describe("a/up", "Zeigt Agenten."), bad)

    def test_first_line_skips_markup(self):
        self.assertEqual(first_line("<!-- x -->\n## Summary\n\n- **Adds** [NemoChonk](https://x) with image input.\n"),
                         "Adds NemoChonk with image input.")
        self.assertEqual(first_line("_Ada_ `sm_89` **build_x**"), "Ada sm_89 build_x")
        self.assertEqual(first_line(""), "")
        self.assertLessEqual(len(first_line("word " * 200)), 240)


class Translations(unittest.TestCase):
    texts = ["A tool", "一个工具", "Une app"]

    def test_only_foreign_text_changes(self):
        self.assertEqual(llm(says('{"1": "One tool", "2": "An app"}')).translate(self.texts),
                         {"A tool": "A tool", "一个工具": "One tool", "Une app": "An app"})

    def test_bad_or_missing_answers_are_tried_again_later(self):
        self.assertEqual(llm(says('{"1": "还是中文", "2": 5}')).translate(self.texts), {"A tool": "A tool"})
        self.assertNotIn("一个工具", llm(says("{}")).translate(self.texts))
        self.assertEqual(llm(says("I will not")).translate(self.texts), {})
        self.assertEqual(llm(Net([("", Reply("", 0))])).translate(self.texts), {})


class Unset(unittest.TestCase):
    def test_no_model_chosen_means_no_request(self):
        net = says("Hello.")
        none = LLM("http://provider/v1", "", opener=net)
        self.assertEqual((none.summarize("a", "b"), none.categorize(Categories.rows), none.translate(["x"])), (None, {}, {}))
        self.assertEqual(net.asked, [])

    def test_no_address_means_unreachable(self):
        none = LLM("", "", "m", "m")
        self.assertIsNone(none.models())
        self.assertIsNone(none.summarize("a", "b"))


class Picker(unittest.TestCase):
    def test_models_are_listed_and_none_means_unreachable(self):
        self.assertEqual(llm(says("")).models(), ["a", "b"])
        self.assertIsNone(llm(Net([("", Reply("", 0))])).models())

    def test_try_out_reports_time_and_text(self):
        r = llm(says("Hello there.")).test("a")
        self.assertEqual((r["ok"], r["text"]), (True, "Hello there."))
        self.assertFalse(llm(Net([("", Reply("", 0))])).test("a")["ok"])


if __name__ == "__main__":
    unittest.main()
