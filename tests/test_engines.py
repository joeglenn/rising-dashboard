# Copyright 2026 Joe Glenn
import unittest
from datetime import date

from fake import Net, Reply
from rising import engines, rules
from rising.net import Client

TODAY = date(2026, 12, 24)


def tree(**files):
    return {"data": {"repository": {"object": {"entries": [
        {"name": k.replace("__", "."), "object": {"text": v}} for k, v in files.items()]}}}}


def release(tag, body="notes", day="2026-12-20"):
    return {"tag_name": tag, "published_at": day + "T10:00:00Z", "body": body, "html_url": f"https://github.com/x/{tag}",
            "draft": False, "prerelease": False}


def routes(**change):
    r = {
        "gufo_rel": ("repos/gufo-org/gufo/releases", [release("v0.44.0", "## Summary\n\nAdds NemoChonk.")]),
        "gufo_docs": ("graphql|gufo\"|docs/models", tree(nemochonk_nano__md="# NemoChonk Nano 95B-A7B\nhttps://huggingface.co/unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF", README__md="# Models")),
        "gufo_ext": ("graphql|gufo-extension|extensions", tree(muse_glimmer__json='{"base_model":"Muse Glimmer 1.5 and 1.0 30B","homepage":"https://github.com/m/x"}', bad__json="{")),
        "lem_rel": ("repos/lemonade-sdk/lemonade/releases", [release("pr-4574-macos-amdgpu-loom"), release("v2026.52.0")]),
        "lem_models": ("server_models.json", {"Qwen-Gufo": {"checkpoints": {"main": "unsloth/Qwen3.8-27B-GGUF:x.gguf"}, "recipe": "gufo", "size": 19.6},
                                              "Llama-NPU": {"checkpoint": "amd/Llama-3.2-1B", "recipe": "ryzenai-llm", "size": 2.0}}),
        "hal_log": ("halogen-flash-server/main/CHANGELOG.md", "# Changelog\n\n## 0.24.1\n\nLoom programs fixed.\n\n## 0.24.0\n\nOlder."),
        "hal_date": ("halogen-flash-server/commits", [{"commit": {"committer": {"date": "2026-12-23T00:00:00Z"}}}]),
        "kyo_rel": ("repos/Yamz-Labs/kyojin/releases", [release("v1.9.3")]),
        "kyo_doc": ("kyojin/main/doc/models.md", "# Models\n## GLM-5.3-Flash\nx\n## Flint-40B-A2.5B (NVIDIA)\ny\n## Options shared by the servers\n"),
        "cru_rel": ("repos/jaedync/crucible-strix-halo/releases", [release("v0.56.0")]),
        "cru_docs": ("graphql|crucible-strix-halo|docs/models", tree(qwen4__md="# Run Qwen 4 35B\nRun `Qwen/Qwen4-35B-A3B` from `models/x`")),
        "lla_rel": ("repos/ggml-org/llama.cpp/releases", [release("b13683", "vulkan: faster"), release("b13682", "add model X"), release("b1", "old", "2026-11-01")]),
        "ada_rel": ("repos/KurrynDev13/Basalt-Ada/releases", [release("v0.10.0-ada.2")]),
        "ada_docs": ("graphql|Basalt-Ada|docs/models", tree(mistral5__md="# Mistral 5 Nano\nhttps://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview", index__md="# Models")),
        "str_rel": ("repos/Niko1221/Strata/releases", [release("v0.2.41")]),
        "str_doc": ("Niko1221/Strata/HEAD/README.md", "# S\n## Models\n<details>\n<summary><b>Meta Muse-Glimmer 1.5 30B</b></summary>\n"
                    "[x](https://huggingface.co/unsloth/Muse-Glimmer-1.5-30B-GGUF)\n</details>\n## Install\n<details><b>No</b></details>"),
        "pol_rel": ("repos/simplexai-labs/PolyStrata/releases", [release("v0.2.20-poly.17")]),
        "pol_doc": ("simplexai-labs/PolyStrata/HEAD/README.md", "## How fast is it?\n| Model | Laptop | 4090 D | Every size |\n| --- | ---: | ---: | --- |\n"
                    "| Flint 40B-A2.5B | 64 | 166 | [Flint](docs/models/flint.md) |\n"
                    "| GLM 5.3 Flash | does not run: a | does not run: b | [GLM](docs/models/glm.md) |\n\n## Next\n"),
        "sep_rel": ("repos/sfumato-ai/seppia/releases", [release("v0.8.3")]),
        "sep_doc": ("sfumato-ai/seppia/HEAD/README.md", "## Supported Models\n- [Inkling-2-Mini](#inkling-2-mini)\n\n## Benchmarks\n- [No](#no)\n"),
        "fly_rel": ("repos/enwove/flyx/releases", [release("v0.4.2")]),
        "fly_doc": ("enwove/flyx/HEAD/README.md", "Fast on Qwen4-35B-A3B.\n## Supported Models & Hardware\n| Dimension | Supported | Notes |\n|---|---|---|\n"
                    "| Architectures | Qwen4Exp (`qwen4exp`, `qwen4`), Muse Glimmer 1.5 (30B dense) | n |\n| Vision | a, b | c |\n"),
        "exl_rel": ("repos/turboderp-org/exllamav3/releases", [release("v1.7.5")]),
        "exl_doc": ("turboderp-org/exllamav3/HEAD/README.md", "## Architecture support\n\n| Model family | HF |\n|---|---|\n| **Command-A**, **Command-R+** etc. | `C` |\n"),
        "tq_rel": ("repos/turbo-tan/tqllm/releases", [release("v3.7.0")]),
        "tq_doc": ("turbo-tan/tqllm/HEAD/docs/SUPPORTED.md", "# S\n| Model | Files |\n|---|---|\n| Muse Glimmer 1.5 30B (3.5.0) | x |\n| Qwen3.8-27B on a Mac | y |\n## How much\n| a | b |\n"),
        "hf": ("huggingface.co/api/models?author=peonist-ai", [
            {"id": "peonist-ai/halogen-qwen4-35b-a3b-ht5", "createdAt": "2026-12-23T00:00:00Z", "tags": ["base_model:Qwen/Qwen4-35B-A3B"]}]),
        "hf_loom": ("huggingface.co/api/models?author=loom-fun", [
            {"id": "loom-fun/Muse-Glimmer-1.5-30B-R9700-loom", "createdAt": "2026-12-21T00:00:00Z", "tags": []},
            {"id": "loom-fun/Muse-Glimmer-1.5-30B-loom", "createdAt": "2026-12-21T00:00:00Z", "tags": []}]),
        "hf_rest": ("huggingface.co/api/models?author=", []),
    }
    r.update(change)
    return list(r.values())


def run(**change):
    found, problems = engines.collect(Client("t", opener=Net(routes(**change)), sleep=lambda s: None), TODAY)
    return {e["name"]: e for e in found}, problems


def names(e):
    return [s["name"] for s in e["supports"]]


class Engines(unittest.TestCase):
    def test_every_engine_with_its_version(self):
        e, problems = run()
        self.assertEqual({k: v["version"] for k, v in e.items()},
                         {"Gufo": "0.44.0", "Lemonade": "2026.52.0", "Halogen": "0.24.1", "Kyojin": "1.9.3",
                          "Crucible": "0.56.0", "llama.cpp": "b13683", "Basalt-Ada": "0.10.0-ada.2", "Strata": "0.2.41",
                          "PolyStrata": "0.2.20-poly.17", "seppia": "0.8.3", "FLYX": "0.4.2", "ExLlamaV3": "1.7.5", "tqLLM": "3.7.0"})
        self.assertEqual(problems, {})

    def test_halogen_notes_are_only_the_newest_version(self):
        e, _ = run()
        self.assertEqual((e["Halogen"]["notes"], e["Halogen"]["date"]), ("Loom programs fixed.", "2026-12-23"))

    def test_gufo_lists_official_models_and_extensions(self):
        e, _ = run()
        s = {x["name"]: x["official"] for x in e["Gufo"]["supports"]}
        self.assertEqual(s, {"NemoChonk Nano 95B-A7B": True, "Muse Glimmer 1.5 and 1.0 30B (muse_glimmer extension)": False,
                             "Muse-Glimmer-1.5-30B-loom": False})

    def test_laptop_engines_list_only_what_runs_there(self):
        e, _ = run()
        self.assertEqual({n: names(e[n]) for n in ("Basalt-Ada", "Strata", "PolyStrata", "seppia", "FLYX", "ExLlamaV3", "tqLLM")},
                         {"Basalt-Ada": ["Mistral 5 Nano"], "Strata": ["Meta Muse-Glimmer 1.5 30B"], "PolyStrata": ["Flint 40B-A2.5B"],
                          "seppia": ["Inkling-2-Mini"], "FLYX": ["Qwen4Exp", "Muse Glimmer 1.5"], "ExLlamaV3": ["Command-A, Command-R+"],
                          "tqLLM": ["Muse Glimmer 1.5 30B"]})
        self.assertEqual(rules.runs_on("Qwen/Qwen4-35B-A3B", list(e.values())), [n for n in e if n in ("Halogen", "Crucible", "FLYX")])
        self.assertIn("Basalt-Ada", rules.runs_on("mistralai/NemoChonk-Nano-95B-A7B-Preview", list(e.values())))

    def test_kyojin_skips_nvidia_only_models(self):
        e, _ = run()
        self.assertEqual(names(e["Kyojin"]), ["GLM-5.3-Flash"])

    def test_makers_hugging_face_uploads_count_as_support(self):
        e, _ = run()
        s = next(x for x in e["Halogen"]["supports"] if "ht5" in x["name"])
        self.assertEqual((s["url"], s["added"]), ("https://huggingface.co/peonist-ai/halogen-qwen4-35b-a3b-ht5", "2026-12-23"))
        self.assertIn("Qwen/Qwen4-35B-A3B", s["aka"])

    def test_uploads_for_other_cards_are_skipped(self):
        e, _ = run()
        self.assertFalse([n for x in e.values() for n in names(x) if "R9700" in n])
        self.assertIn("Muse-Glimmer-1.5-30B-loom", names(e["Gufo"]))

    def test_crucible_pages_name_the_model_in_code_marks(self):
        e, _ = run()
        self.assertEqual([(s["name"], s["aka"]) for s in e["Crucible"]["supports"]], [("Qwen 4 35B", ["Qwen/Qwen4-35B-A3B"])])

    def test_llama_cpp_covers_a_week_and_claims_no_models(self):
        e, _ = run()
        self.assertEqual((e["llama.cpp"]["supports"], e["llama.cpp"]["notes"]), ([], "vulkan: faster\nadd model X"))

    def test_layout_change_is_an_error_not_an_empty_list(self):
        e, problems = run(kyo_doc=("kyojin/main/doc/models.md", "all new page"))
        self.assertNotIn("Kyojin", e)
        self.assertIn("Kyojin", problems)
        self.assertEqual(len(e), 12)

    def test_engine_down_does_not_stop_the_others(self):
        e, problems = run(lem_rel=("repos/lemonade-sdk/lemonade/releases", Reply("", 503)))
        self.assertEqual((len(e), list(problems)), (12, ["Lemonade"]))


class Additions(unittest.TestCase):
    def entry(self, *names):
        return [{"name": "Gufo", "supports": [{"name": n, "url": "https://x", "official": True, "aka": [], "added": None} for n in names]}]

    def test_only_new_entries(self):
        got = engines.additions(self.entry("A 1B"), self.entry("A 1B", "DeepSeek V5"), "2026-12-24")
        self.assertEqual([(g["engine"], g["name"], g["day"]) for g in got], [("Gufo", "DeepSeek V5", "2026-12-24")])

    def test_first_ever_run_is_a_baseline(self):
        self.assertEqual(engines.additions(None, self.entry("A"), "2026-12-24"), [])

    def test_engine_seen_for_the_first_time_is_a_baseline(self):
        self.assertEqual(engines.additions([], self.entry("A"), "2026-12-24"), [])


class Spotted(unittest.TestCase):
    def test_known_engines_and_fakes_are_dropped(self):
        def it(n, day, forks=9):
            return {"full_name": n, "description": "d", "stargazers_count": 300, "forks_count": forks, "open_issues_count": 0,
                    "pushed_at": day + "T00:00:00Z"}
        net = Net([("search/repositories", {"items": [it("gufo-org/gufo", "2026-12-24"), it("n/new", "2026-12-23"),
                                                      it("n/fake", "2026-12-24", 0), it("o/old", "2026-01-01")]})])
        got = engines.spotted(Client("t", opener=net, sleep=lambda s: None), [{"repo": "s/lead", "why": "w", "machine": "cuda"}], TODAY)
        self.assertEqual({m: [g["repo"] for g in rows] for m, rows in got.items()}, {"halo": ["n/new"], "cuda": ["s/lead", "n/new"]})


if __name__ == "__main__":
    unittest.main()
