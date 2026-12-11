#!/usr/bin/env python3
"""NDJSON mock device for the single-bus env_sensor reference design."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

FIRMWARE_VERSION = "0.1.0"
PROTOCOL_VERSION = "1.0"


def reply(request: object, revision: str, expected: set[str], responding: set[str]) -> dict:
    if not isinstance(request, dict) or type(request.get("seq")) is not int:
        return {"ack": "error", "seq": None, "err": 1}
    cmd, seq = request.get("cmd"), request["seq"]
    if cmd == "info":
        return {
            "ack": "info", "seq": seq, "err": 0, "hw_rev": revision,
            "fw_ver": FIRMWARE_VERSION, "protocol_ver": PROTOCOL_VERSION,
        }
    if cmd == "selftest":
        passed = expected == responding
        return {
            "ack": "selftest", "seq": seq, "err": 0 if passed else 2,
            "i2c_addrs": sorted(responding), "pass": passed,
        }
    return {"ack": "error", "seq": seq, "err": 1}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--missing", metavar="DESIGNATOR", help="Simulate a device that does not acknowledge")
    args = parser.parse_args()
    try:
        pinmap = json.loads((args.project / "contracts" / "pinmap.json").read_text(encoding="utf-8"))
        revision = pinmap["revision"]
        devices = pinmap["i2c_devices"]
        if any(device["bus"] != "I2C0" for device in devices):
            parser.error("the reference device supports only I2C0")
        addresses = {device["designator"]: device["address_7bit"] for device in devices}
        if args.missing and args.missing not in addresses:
            parser.error(f"unknown I2C0 designator {args.missing}")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Invalid reference pinmap: {exc}\n")

    expected = set(addresses.values())
    responding = {addr for des, addr in addresses.items() if des != args.missing}
    for line in sys.stdin:
        try:
            request = json.loads(line)
        except ValueError:
            request = None
        print(json.dumps(reply(request, revision, expected, responding)), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
