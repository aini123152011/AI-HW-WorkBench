#!/usr/bin/env python3
"""Build one fresh FabLoom workspace from the synthetic env_sensor design."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parent
FABLOOM = EXAMPLE.parents[1] / "hw.py"


def write_json(path: Path, values: dict) -> None:
    path.write_text(json.dumps(values, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def prepare(board: str, project: Path) -> None:
    cli = [sys.executable, str(FABLOOM)]
    subprocess.run([*cli, "init", str(project), "--no-embed", "--name", "Env Sensor"], check=True)
    revision = "v1.0" if board == "A" else "v1.1"

    pinmap_path = project / "contracts" / "pinmap.json"
    pinmap = json.loads(pinmap_path.read_text(encoding="utf-8"))
    pinmap["revision"] = revision
    pinmap["mcu"] = {"part": "FABLOOM-SIM-GPIO", "package": "SIM", "vdd_v": 3.3}
    pinmap["pins"].append({
        "mcu_pin": "GPIO9", "net": "I2C_SCL", "direction": "BIDIR", "pull": "EXTERNAL_4K7",
        "bus": "I2C0", "bus_speed_hz": 400000, "firmware_macro": "PIN_I2C0_SCL",
    })
    pinmap["i2c_devices"] = [{
        "designator": "U2", "part": "SIM-TH", "bus": "I2C0",
        "address_7bit": "0x44" if board == "A" else "0x45",
    }]
    write_json(pinmap_path, pinmap)

    mechanical_path = project / "contracts" / "mechanical.json"
    mechanical = json.loads(mechanical_path.read_text(encoding="utf-8"))
    mechanical["revision"] = revision
    connector = next(feature for feature in mechanical["edge_features"] if feature["designator"] == "J1")
    connector["center_y_mm"] = 17.5 if board == "A" else 19.5
    write_json(mechanical_path, mechanical)

    shutil.copyfile(EXAMPLE / "spec.md", project / "spec.md")
    shutil.copyfile(EXAMPLE / "protocol.md", project / "contracts" / "protocol.md")
    for filename in ("host.py", "mock.py", "cases.json"):
        shutil.copyfile(EXAMPLE / filename, project / "software" / filename)
    shutil.copyfile(FABLOOM.parent / "scripts" / "protocol_contract.py", project / "software" / "protocol_contract.py")
    subprocess.run([*cli, "validate", str(project), "--strict"], check=True)
    subprocess.run([*cli, "codegen", str(project), "--python-bsp"], check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", choices=["A", "B"])
    parser.add_argument("destination", type=Path, help="New directory outside the FabLoom checkout")
    args = parser.parse_args()
    destination = args.destination.resolve()
    if destination.exists():
        parser.error(f"destination already exists: {destination}")
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".fabloom-env-") as staging:
            project = Path(staging) / "board"
            prepare(args.board, project)
            project.rename(destination)
    except subprocess.CalledProcessError as exc:
        return exc.returncode
    except OSError as exc:
        parser.exit(1, f"{exc}\n")
    print(f"Synthetic board {args.board} workspace: {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
