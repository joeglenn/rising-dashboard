# Copyright 2026 Joe Glenn
"""Print whatever you should hear about. Hermes delivers it, and sends nothing when this prints nothing."""
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from rising_common import SITE, call


def message(alerts, friday):
    parts = [a["text"] for a in alerts] + ([friday] if friday else [])
    return "\n\n".join([*parts, f"Rising: {SITE}"]) if parts else ""


def main(now=None):
    now = now or datetime.now(ZoneInfo(os.environ.get("RISING_TZ") or "UTC"))
    alerts = call("alerts")
    text = message(alerts, call("friday")["text"] if now.weekday() == 4 else "")
    if text:
        print(text, flush=True)
    if alerts:
        call("ack", {"ids": [a["id"] for a in alerts]})


if __name__ == "__main__":
    main()
