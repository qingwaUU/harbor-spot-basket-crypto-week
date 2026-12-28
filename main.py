"""Sandbox entrypoint for predicted-crypto-week-02 (Python 3.13, stdlib only).

The make.fun grading sandbox is network-isolated and takes no secrets.
All it scores here is the bind-by-receipt file: this program copies
/bot/PREDICTED.json to /output/PREDICTED.json byte for byte, twice-run
deterministic, and writes nothing else. The live trading bot that runs
against predicted.gg during the race window is bot.py in this repo; it
runs on the entrant's own machine, never in the sandbox.
"""

from __future__ import annotations

import os
import shutil
import sys

SOURCE_CANDIDATES = ("/bot/PREDICTED.json", "PREDICTED.json")
DESTINATION = "/output/PREDICTED.json"


def find_source() -> str:
    for candidate in SOURCE_CANDIDATES:
        if os.path.isfile(candidate):
            return candidate
    raise FileNotFoundError("PREDICTED.json not found in /bot or the working directory")


def main() -> int:
    source = find_source()
    os.makedirs(os.path.dirname(DESTINATION), exist_ok=True)
    # Copy raw bytes so the signed receipt is preserved exactly.
    with open(source, "rb") as src:
        payload = src.read()
    with open(DESTINATION, "wb") as dst:
        dst.write(payload)
    print(f"copied {len(payload)} bytes from {source} to {DESTINATION}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # keep the sandbox log one line and honest
        print(f"main.py failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
