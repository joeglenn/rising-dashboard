# Copyright 2026 Joe Glenn
"""The Try shelf, one item a line. Hermes wakes an agent only when this output changes, so it must be stable."""
from rising_common import call

HOST = {"model": "https://huggingface.co/"}


def lines(items):
    return sorted(HOST.get(i["kind"], "https://github.com/") + i["id"] for i in items if "/" in i["id"])


if __name__ == "__main__":
    print("\n".join(lines(call("tries"))) or "The Try shelf is empty.")
