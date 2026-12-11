#!/usr/bin/env python3
"""Check info and selftest for a selected board revision using the reference cases."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTOCOL = HERE.parent / "contracts" / "protocol.md"
if (HERE / "protocol.md").is_file():  # Run directly from the FabLoom checkout.
    sys.path.append(str(HERE.parents[1] / "scripts"))
    PROTOCOL = HERE / "protocol.md"

from protocol_contract import read_protocol, validate_reply


def check_session(lines: str, requests: list[dict], board: dict, schema: dict) -> str:
    replies = {}
    for n, line in enumerate(lines.splitlines(), 1):
        frame = json.loads(line)
        if not isinstance(frame, dict):
            raise ValueError(f"line {n} is not an object")
        if frame.get("evt") == "telemetry" and "ack" not in frame:
            continue
        seq = frame.get("seq")
        if type(seq) is not int or seq in replies:
            raise ValueError(f"line {n} has an invalid or repeated seq: {seq!r}")
        replies[seq] = frame

    firmware = ""
    for request in requests:
        cmd, seq = request["cmd"], request["seq"]
        if seq not in replies:
            raise ValueError(f"missing {cmd} reply for seq {seq}")
        frame = replies.pop(seq)
        validate_reply(schema, cmd, frame)
        if frame["err"] != 0:
            raise ValueError(f"{cmd} failed: err={frame['err']}, {schema['errors'][str(frame['err'])]}")
        if cmd == "info":
            for key, expected in (("hw_rev", board["hw_rev"]), ("protocol_ver", schema["version"])):
                if frame.get(key) != expected:
                    raise ValueError(f"info.{key}: expected {expected!r}, received {frame.get(key)!r}")
            firmware = frame.get("fw_ver")
            if not isinstance(firmware, str) or not firmware.strip():
                raise ValueError("info.fw_ver must identify the firmware build")
        elif cmd == "selftest":
            detected = frame.get("i2c_addrs")
            if frame.get("pass") is not True:
                raise ValueError(f"selftest.pass: expected true, received {frame.get('pass')!r}")
            addresses = sorted(str(addr).lower() for addr in detected) if isinstance(detected, list) else None
            if addresses != sorted(board["i2c_addrs"]):
                raise ValueError(f"selftest.i2c_addrs: expected {board['i2c_addrs']}, received {detected}")
    if replies:
        raise ValueError(f"unexpected reply sequence numbers: {list(replies)}")
    return firmware


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", choices=["A", "B"], help="Select independent expected results")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--mock", type=Path, metavar="PROJECT", help="Run mock.py with this project's pinmap")
    source.add_argument("--responses", type=Path, metavar="NDJSON", help="Replay captured device replies")
    parser.add_argument("--missing", metavar="DESIGNATOR", help="Simulate a missing device with --mock")
    parser.add_argument("--timeout", type=float, default=5.0, metavar="SECONDS",
                        help="Deadline for the entire mock exchange (default: 5 seconds)")
    args = parser.parse_args()
    if args.missing and args.mock is None:
        parser.error("--missing requires --mock")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be a finite positive number of seconds")
    try:
        cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
        schema = read_protocol(PROTOCOL)
        if args.mock is not None:
            cmd = [sys.executable, str(HERE / "mock.py"), str(args.mock)]
            if args.missing:
                cmd.extend(["--missing", args.missing])
            requests = "".join(json.dumps(req) + "\n" for req in cases["requests"])
            session = subprocess.run(
                cmd, input=requests, stdout=subprocess.PIPE, text=True, timeout=args.timeout, check=True,
            )
            lines, origin = session.stdout, "mock"
        else:
            lines, origin = args.responses.read_text(encoding="utf-8"), "replay"
        board = cases["boards"][args.board]
        firmware = check_session(lines, cases["requests"], board, schema)
    except subprocess.TimeoutExpired:
        parser.exit(1, f"FAIL: mock did not finish within {args.timeout:g} seconds\n")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"FAIL: {exc}\n")
    print(f"PASS ({origin}) board={board['hw_rev']} firmware={firmware} protocol={schema['version']} I2C0={board['i2c_addrs']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
