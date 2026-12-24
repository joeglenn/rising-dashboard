# Copyright 2026 Joe Glenn
import unittest

from fake import Net
from rising import models
from rising.net import Client

GB = 10 ** 9


def m(id, trend=100, kind="text-generation", base=None, rel="quantized", gguf=False):
    tags = ["license:mit"] + ([f"base_model:{rel}:{base}"] if base else []) + (["gguf"] if gguf else [])
    return {"id": id, "trendingScore": trend, "createdAt": "2026-12-16T00:00:00Z", "tags": tags, "pipeline_tag": kind}


def f(path, gb):
    return {"type": "file", "path": path, "size": int(gb * GB)}


NEMO = [f("Q8_0/N-Q8_0-00001-of-00002.gguf", 38.2), f("Q8_0/N-Q8_0-00002-of-00002.gguf", 21.8), f("N-BF16.gguf", 105),
        f("N-Q4_K_M.gguf", 30), f("mmproj-N.gguf", 2), f("mtp-N-Q8_0.gguf", 3), f("dflash/N-Q8_0.gguf", 3), f("imatrix.gguf", 1)]
ENGINES = [{"name": "Gufo", "machines": ["halo"], "supports": [{"name": "NemoChonk Nano 95B-A7B", "aka": []}]},
           {"name": "Crucible", "machines": ["halo"], "supports": [{"name": "Nemo", "aka": ["yz/NemoChonk-Nano-95B-A7B-EXL3"]}]}]


def run(listed, fits, trees, inventory=(), canary=([{"id": "zai-org/GLM-5.4"}], []), card="", child=(), engines=ENGINES, machine="halo"):
    net = Net([("search=GLM-5.4|hardware", canary[1]), ("search=GLM-5.4", canary[0]),
               ("hardware=r", [{"id": i} for i in fits]), ("base_model%3Aquantized", list(child)),
               ("trendingScore", listed), ("README.md", card),
               *[(f"api/models/{k}/tree", v) for k, v in trees.items()], ("/tree/", [])])
    rows, problems = models.collect(Client("", opener=net, sleep=lambda s: None), engines, list(inventory))
    return {r["id"]: r for r in rows[machine]}, problems


class Models(unittest.TestCase):
    def test_supported_model_names_its_engines(self):
        listed = [m("mistralai/NemoChonk-Nano-95B-A7B-Preview"), m("unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF", 90, base="mistralai/NemoChonk-Nano-95B-A7B-Preview", gguf=True)]
        got, problems = run(listed, ["unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF"], {"unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF": NEMO})
        r = got["mistralai/NemoChonk-Nano-95B-A7B-Preview"]
        self.assertEqual((r["fit"], r["runs_on"], r["size_gb"], r["quant"], r["versions"], r["on_provider"]),
                         ("runs", ["Gufo", "Crucible"], 60.0, "Q8_0", 2, False))
        self.assertEqual(problems, [])

    def test_laptop_picks_the_download_that_fits_its_card(self):
        engines = [{"name": "Basalt-Ada", "machines": ["cuda"], "supports": [{"name": "Muse 1.5 30B", "aka": []}]}]
        files = [f("M-Q8_0.gguf", 29), f("M-IQ3_S.gguf", 13), f("M-IQ2_S.gguf", 9), f("M-IQ4_XS.gguf", 16)]
        got, _ = run([m("m/Muse-1.5-30B")], [], {"m/Muse-1.5-30B": files}, engines=engines, machine="cuda")
        r = got["m/Muse-1.5-30B"]
        self.assertEqual((r["fit"], r["why"], r["size_gb"], r["quant"]), ("runs", "Runs on Basalt-Ada", 13.0, "IQ3_S"))

    def test_laptop_overflows_into_system_memory(self):
        engines = [{"name": "Strata", "machines": ["cuda"], "supports": [{"name": "Nemo-95B-A7B", "aka": []}]}]
        files = {"n/Nemo-95B-A7B": [f("N-Q8_0.gguf", 96), f("N-Q4_K_M.gguf", 52)]}
        got, _ = run([m("n/Nemo-95B-A7B")], [], files, engines=engines, machine="cuda")
        self.assertEqual((got["n/Nemo-95B-A7B"]["why"], got["n/Nemo-95B-A7B"]["size_gb"]), ("Runs on Strata, partly from system memory", 52.0))
        got, _ = run([m("n/Nemo-95B-A7B")], [], files, engines=[], machine="cuda")
        self.assertEqual(got["n/Nemo-95B-A7B"]["fit"], "unclear")

    def test_laptop_makes_no_promise_beyond_its_memory(self):
        engines = [{"name": "Strata", "machines": ["cuda"], "supports": [{"name": "Giant-900B-A9B", "aka": []}]}]
        got, _ = run([m("g/Giant-900B-A9B")], [], {"g/Giant-900B-A9B": [f("G-Q4_K_M.gguf", 400)]}, engines=engines, machine="cuda")
        self.assertEqual(got["g/Giant-900B-A9B"]["fit"], "unclear")

    def test_unlabelled_helper_file_is_not_the_model(self):
        got, _ = run([m("a/Big-27B")], [], {"a/Big-27B": [f("Big-Q8_0.gguf", 29), f("dspine.gguf", 6)]})
        self.assertEqual(got["a/Big-27B"]["size_gb"], 29.0)

    def test_dense_model_too_big_for_the_card_is_a_no(self):
        got, _ = run([m("d/Dense-70B")], [], {"d/Dense-70B": [f("D-Q4_K_M.gguf", 40)]}, machine="cuda")
        self.assertEqual((got["d/Dense-70B"]["fit"], got["d/Dense-70B"]["why"]), ("no", "Too big for the 4090 laptop"))

    def test_nvidia_only_media_model_suits_the_laptop(self):
        listed, card = [m("apple/FLiTo", kind="image-to-3d")], "Requires an NVIDIA GPU"
        self.assertEqual(run(listed, [], {}, card=card, machine="cuda")[0]["apple/FLiTo"]["fit"], "unclear")
        self.assertEqual(run(listed, [], {}, card=card)[0]["apple/FLiTo"]["fit"], "no")

    def test_oversized_model(self):
        got, _ = run([m("zai-org/GLM-5.4")], [], {"zai-org/GLM-5.4": [f("a.safetensors", 780.3)]})
        self.assertEqual((got["zai-org/GLM-5.4"]["fit"], got["zai-org/GLM-5.4"]["why"], got["zai-org/GLM-5.4"]["size_gb"]),
                         ("no", "Too big for the Inference Provider", 780.3))

    def test_fits_without_engine(self):
        got, _ = run([m("nvidia/Cascade-30B")], ["nvidia/Cascade-30B"], {})
        self.assertEqual((got["nvidia/Cascade-30B"]["fit"], got["nvidia/Cascade-30B"]["why"]),
                         ("unclear", "Fits, but no engine confirmed yet"))

    def test_gguf_outside_the_trending_list_is_found(self):
        got, _ = run([m("a/Big-9B")], [], {"b/Big-9B-GGUF": [f("x-Q8_0.gguf", 9.5)]}, child=[{"id": "b/Big-9B-GGUF"}])
        self.assertEqual((got["a/Big-9B"]["size_gb"], got["a/Big-9B"]["fit"]), (9.5, "unclear"))

    def test_official_port_beats_too_big(self):
        """Halogen or Gufo ports a giant that streams from disk."""
        engines = [{"name": "Halogen", "machines": ["halo"], "supports": [{"name": "halogen-glm-5.4-engram", "aka": ["zai-org/GLM-5.4"]}]}]
        trees = {"zai-org/GLM-5.4": [f("a.safetensors", 780.3)]}
        got, _ = run([m("zai-org/GLM-5.4")], [], trees, engines=engines)
        self.assertEqual((got["zai-org/GLM-5.4"]["fit"], got["zai-org/GLM-5.4"]["why"]),
                         ("runs", "Runs on Halogen, partly from disk"))
        engines[0]["name"] = "Lemonade"
        got, _ = run([m("zai-org/GLM-5.4")], [], trees, engines=engines)
        self.assertEqual(got["zai-org/GLM-5.4"]["fit"], "no")

    def test_size_comes_from_a_plain_copy_of_the_same_model(self):
        got, _ = run([m("a/Big-9B")], [], {"z/Big-9B-Tiny-GGUF": [f("x-Q2_K.gguf", 2)], "b/Big-9B-GGUF": [f("x-Q8_0.gguf", 9.5)]},
                     child=[{"id": "z/Big-9B-Tiny-GGUF"}, {"id": "b/Big-9B-GGUF"}])
        self.assertEqual(got["a/Big-9B"]["size_gb"], 9.5)

    def test_language_model_with_gguf_ignores_the_makers_nvidia_advice(self):
        got, _ = run([m("nv/Nemo-4B")], [], {"nv/Nemo-4B-GGUF": [f("x-Q8_0.gguf", 4)]}, card="Requires NVIDIA GPU",
                     child=[{"id": "nv/Nemo-4B-GGUF"}])
        self.assertEqual(got["nv/Nemo-4B"]["fit"], "unclear")

    def test_canary_failure_makes_llms_unclear(self):
        got, problems = run([m("a/Huge-900B")], [], {}, canary=([{"id": "zai-org/GLM-5.4"}], [{"id": "zai-org/GLM-5.4"}]))
        self.assertEqual(got["a/Huge-900B"]["fit"], "unclear")
        self.assertEqual(problems, ["Hugging Face's hardware filter can't be trusted today for the Inference Provider",
                                    "Hugging Face's hardware filter can't be trusted today for the 4090 laptop"])

    def test_on_provider_matches_inventory(self):
        got, _ = run([m("mistralai/NemoChonk-Nano-95B-A7B-Preview")], [], {}, inventory=["NemoChonk-Nano-95B-A7B-Preview-GGUF"])
        self.assertTrue(got["mistralai/NemoChonk-Nano-95B-A7B-Preview"]["on_provider"])

    def test_uncensored_copy_folds_but_a_real_finetune_does_not(self):
        got, _ = run([m("q/Qwen4-35B"), m("x/Qwen4-35B-Uncensored", base="q/Qwen4-35B", rel="finetune"),
                      m("y/Medical-35B", base="q/Qwen4-35B", rel="finetune")], [], {})
        self.assertEqual(sorted(got), ["q/Qwen4-35B", "y/Medical-35B"])

    def test_media_model_is_unclear_and_mac_or_nvidia_is_no(self):
        got, _ = run([m("l/LTX", kind="image-to-video")], [], {})
        self.assertEqual(got["l/LTX"]["fit"], "unclear")
        got, _ = run([m("apple/FLiTo", kind="image-to-3d")], [], {}, card="on a Mac or on Linux with an NVIDIA GPU")
        self.assertEqual(got["apple/FLiTo"]["fit"], "no")


if __name__ == "__main__":
    unittest.main()
