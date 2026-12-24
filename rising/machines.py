# Copyright 2026 Joe Glenn
"""Two example computers: edit them to match yours (AGENTS.md lists what else to change).

Sizes in GB. "spill" is system memory a model can overflow into. "chip" is Hugging Face's name for the hardware.
"""
MACHINES = {
    "halo": {"name": "the Inference Provider", "chip": "ryzen-ai-max-395", "memory": 110, "spill": 0,
             "spotted": ('"strix halo"', "gfx1151")},
    # 16 GB card, less room for the conversation; 64 GB of RAM, less room for Windows
    "cuda": {"name": "the 4090 laptop", "chip": "rtx-4090-laptop", "memory": 14.5, "spill": 45,
             "spotted": ('"rtx 4090"', '"basalt-ada"', '"ada lovelace"')},
}
