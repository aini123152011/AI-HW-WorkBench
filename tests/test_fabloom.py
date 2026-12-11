#!/usr/bin/env python3
"""
End-to-end automated test suite for FabLoom (`fabloom` / `hw.py`).
Uses Python standard library `unittest` only.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HW_PY = REPO_ROOT / "hw.py"
FABLOOM_MJS = REPO_ROOT / "bin" / "fabloom.mjs"
HAS_NODE = shutil.which("node") is not None


def run_cli(*args: str, use_node: bool = False) -> subprocess.CompletedProcess[str]:
    if use_node and HAS_NODE:
        cmd = ["node", str(FABLOOM_MJS), *args]
    else:
        cmd = [sys.executable, str(HW_PY), *args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")


class FabLoomEndToEndTests(unittest.TestCase):
    def test_version_and_doctor(self) -> None:
        res = run_cli("--version", use_node=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("fabloom 0.3.0", res.stdout)

        doc = run_cli("doctor")
        self.assertEqual(doc.returncode, 0, doc.stderr)
        self.assertIn("FabLoom Environment Readiness Check", doc.stdout)

    def test_repo_pollution_guard(self) -> None:
        inside_target = REPO_ROOT / "_forbidden_product_inside_repo"
        try:
            res = run_cli("init", str(inside_target))
            self.assertNotEqual(res.returncode, 0)
            self.assertFalse(inside_target.exists())
        finally:
            if inside_target.exists():
                shutil.rmtree(inside_target, ignore_errors=True)

    def test_init_validate_and_codegen_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory(prefix="fabloom-e2e-") as tmp:
            proj = Path(tmp) / "env_sensor_v1"

            # 1. Initialize workspace with embedded skills
            res = run_cli("init", str(proj), "--name", "Env Sensor V1", use_node=True)
            self.assertEqual(res.returncode, 0, res.stderr)

            for expected in (
                "spec.md",
                ".gitignore",
                "AGENTS.md",
                "CLAUDE.md",
                ".mcp.template.json",
                "contracts/pinmap.json",
                "contracts/mechanical.json",
                "contracts/protocol.md",
                "firmware/bsp/board_pins.h",
                "enclosure/mechanical_params.scad",
                "enclosure/mechanical_params.py",
                ".agents/skills/hw-product-flow/SKILL.md",
                ".agents/skills/hw-enclosure-cad/SKILL.md",
                ".agents/skills/hw-firmware-bringup/SKILL.md",
                ".agents/skills/hw-companion-app/SKILL.md",
            ):
                self.assertTrue((proj / expected).is_file(), f"Missing expected file: {expected}")

            # 2. Initial codegen --check must pass
            chk = run_cli("codegen", str(proj), "--check")
            self.assertEqual(chk.returncode, 0, chk.stderr)

            # 3. Non-strict validation passes, strict fails on remaining template placeholders
            val_soft = run_cli("validate", str(proj), "--json")
            self.assertEqual(val_soft.returncode, 0, val_soft.stderr)
            soft_json = json.loads(val_soft.stdout)
            self.assertEqual(soft_json["errorCount"], 0)
            self.assertGreater(soft_json["warningCount"], 0)

            val_strict_fail = run_cli("validate", str(proj), "--strict")
            self.assertNotEqual(val_strict_fail.returncode, 0)

            # 4. Freeze contracts cleanly (remove <...> placeholders & add STM32 + ESP pins)
            pinmap_path = proj / "contracts" / "pinmap.json"
            pinmap = json.loads(pinmap_path.read_text(encoding="utf-8"))
            pinmap["mcu"]["part"] = "ESP32-S3-WROOM-1-N8R8"
            pinmap["mcu"]["package"] = "SMD-Module-41"
            pinmap["i2c_devices"][0]["part"] = "SHT40-AD1B-R2"
            pinmap["pins"].append(
                {
                    "mcu_pin": "PA9",
                    "net": "AUX_UART_TX",
                    "direction": "OUTPUT",
                    "active_level": "HIGH",
                    "pull": "NONE",
                    "function": "Auxiliary MCU UART TX",
                    "firmware_macro": "PIN_AUX_UART_TX",
                }
            )
            pinmap_path.write_text(json.dumps(pinmap, indent=2), encoding="utf-8")

            # Remove any <...> placeholders in spec.md if present
            for md_rel in ("spec.md", "contracts/protocol.md"):
                md_file = proj / md_rel
                cleaned = re.sub(r"<[^>\n]+>", "FROZEN_VALUE", md_file.read_text(encoding="utf-8"))
                md_file.write_text(cleaned, encoding="utf-8")

            # Strict validation must now pass with 0 warnings and 0 errors
            val_strict_ok = run_cli("validate", str(proj), "--strict", "--json")
            self.assertEqual(val_strict_ok.returncode, 0, val_strict_ok.stdout + val_strict_ok.stderr)
            ok_json = json.loads(val_strict_ok.stdout)
            self.assertEqual(ok_json["errorCount"], 0)
            self.assertEqual(ok_json["warningCount"], 0)

            # 5. Drift detection: pinmap changed since initial codegen, so --check must detect drift
            drift = run_cli("codegen", str(proj), "--check")
            self.assertNotEqual(drift.returncode, 0)
            self.assertIn("[DRIFT]", drift.stdout)

            # Sync via `sync` alias + `--python-bsp`
            sync_res = run_cli("sync", str(proj), "--python-bsp")
            self.assertEqual(sync_res.returncode, 0, sync_res.stderr)

            pins_h = (proj / "firmware" / "bsp" / "board_pins.h").read_text(encoding="utf-8")
            self.assertIn("#define PIN_LED_STATUS (1)", pins_h)
            self.assertIn("#define PIN_AUX_UART_TX_PORT ('A')", pins_h)
            self.assertIn("#define PIN_AUX_UART_TX_PIN (9)", pins_h)
            self.assertIn("#define I2C_ADDR_U2 (0x44)", pins_h)
            self.assertTrue((proj / "firmware" / "bsp" / "board_pins.py").is_file())

            chk_after = run_cli("codegen", str(proj), "--check")
            self.assertEqual(chk_after.returncode, 0, chk_after.stderr)

    def test_contract_fault_detection(self) -> None:
        with tempfile.TemporaryDirectory(prefix="fabloom-faults-") as tmp:
            proj = Path(tmp) / "faulty_board"
            self.assertEqual(run_cli("init", str(proj), "--no-embed").returncode, 0)

            pinmap_path = proj / "contracts" / "pinmap.json"
            mech_path = proj / "contracts" / "mechanical.json"

            base_pinmap = json.loads(pinmap_path.read_text(encoding="utf-8"))
            base_mech = json.loads(mech_path.read_text(encoding="utf-8"))

            # Fault A: Duplicate MCU pin + I2C address collision
            bad_pinmap = json.loads(json.dumps(base_pinmap))
            bad_pinmap["pins"].append(
                {
                    "mcu_pin": "GPIO1",
                    "net": "BUZZER",
                    "direction": "OUTPUT",
                    "firmware_macro": "PIN_BUZZER",
                }
            )
            bad_pinmap["i2c_devices"].append(
                {"designator": "U3", "part": "TMP117", "address_7bit": "0x44", "bus": "I2C0"}
            )
            pinmap_path.write_text(json.dumps(bad_pinmap, indent=2), encoding="utf-8")
            res_a = run_cli("validate", str(proj), "--json")
            self.assertNotEqual(res_a.returncode, 0)
            err_text_a = "\n".join(json.loads(res_a.stdout)["errors"])
            self.assertIn("MCU pin conflict", err_text_a)
            self.assertIn("I2C address collision", err_text_a)
            pinmap_path.write_text(json.dumps(base_pinmap, indent=2), encoding="utf-8")

            # Fault B: Mounting hole outside PCB outline + revision mismatch
            bad_mech = json.loads(json.dumps(base_mech))
            bad_mech["revision"] = "v2.0"
            bad_mech["mounting_holes"][0]["x_mm"] = 55.0  # width is 50.0
            mech_path.write_text(json.dumps(bad_mech, indent=2), encoding="utf-8")
            res_b = run_cli("validate", str(proj), "--json")
            self.assertNotEqual(res_b.returncode, 0)
            err_text_b = "\n".join(json.loads(res_b.stdout)["errors"])
            self.assertIn("protrudes outside", err_text_b)
            self.assertIn("Revision mismatch", err_text_b)

    def test_install_dry_run(self) -> None:
        res = run_cli("install", "--mode", "global", "--include-external", "--dry-run")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("[DRY-RUN]", res.stdout)

    def test_pcb_visual_renderer_and_redline_audit(self) -> None:
        # Check if Pillow is available via hw.py helper
        sys.path.insert(0, str(REPO_ROOT))
        import hw as hw_mod

        pil_py = hw_mod._find_python_with_module("PIL")
        probe = subprocess.run([pil_py, "-c", "import PIL"], capture_output=True)
        if probe.returncode != 0:
            self.skipTest("Pillow not installed in environment")

        with tempfile.TemporaryDirectory(prefix="fabloom-render-") as tmp:
            tdir = Path(tmp)
            clean_dump = {
                "outline": {"points": [[0, 0], [1000, 0], [1000, 600], [0, 600]]},
                "copper": {
                    "fills": [{"layer": 2, "points": [[0, 0], [1000, 0], [1000, 600], [0, 600]]}],
                    "lines": [{"layer": 1, "x1": 200, "y1": 300, "x2": 700, "y2": 300, "width": 12}],
                    "vias": [{"id": "V1", "x": 500, "y": 150, "diameter": 24, "holeDiameter": 12}],
                },
                "components": [
                    {
                        "designator": "U1",
                        "layer": 1,
                        "bbox": {"minX": 150, "minY": 250, "maxX": 300, "maxY": 350},
                        "pads": [{"number": "1", "x": 200, "y": 300, "width": 40, "height": 40, "layer": 1}],
                    },
                    {
                        "designator": "R1",
                        "layer": 1,
                        "bbox": {"minX": 650, "minY": 260, "maxX": 760, "maxY": 340},
                        "pads": [{"number": "1", "x": 700, "y": 300, "width": 36, "height": 36, "layer": 1}],
                    },
                ],
            }
            clean_silks = {
                "result": {
                    "texts": [
                        {"text": "U1", "visible": True, "layer": 3, "bbox": {"minX": 180, "minY": 370, "maxX": 230, "maxY": 410}},
                        {"text": "R1", "visible": True, "layer": 3, "bbox": {"minX": 680, "minY": 370, "maxX": 730, "maxY": 410}},
                    ]
                }
            }

            dump_p = tdir / "dump.json"
            silk_p = tdir / "silks.json"
            png_p = tdir / "audit" / "clean.png"
            rep_p = tdir / "audit" / "report.json"

            dump_p.write_text(json.dumps(clean_dump), encoding="utf-8")
            silk_p.write_text(json.dumps(clean_silks), encoding="utf-8")

            ok_res = run_cli(
                "render", str(dump_p), str(silk_p), str(png_p), "--report-json", str(rep_p), "--strict"
            )
            self.assertEqual(ok_res.returncode, 0, ok_res.stdout + ok_res.stderr)
            self.assertTrue(png_p.is_file())
            self.assertEqual(png_p.read_bytes()[:4], b"\x89PNG")
            rep_data = json.loads(rep_p.read_text(encoding="utf-8"))
            self.assertTrue(rep_data["passed"])
            self.assertEqual(rep_data["totalViolations"], 0)

            # Now inject silkscreen-on-pad, silkscreen-on-silkscreen, silkscreen-on-via, and courtyard overlap
            bad_dump = json.loads(json.dumps(clean_dump))
            bad_dump["components"][1]["bbox"] = {"minX": 250, "minY": 270, "maxX": 360, "maxY": 340}  # overlaps U1
            bad_silks = {
                "result": {
                    "texts": [
                        {"text": "U1", "visible": True, "layer": 3, "bbox": {"minX": 185, "minY": 285, "maxX": 240, "maxY": 320}},  # hits pad U1.1
                        {"text": "VCC", "visible": True, "layer": 3, "bbox": {"minX": 210, "minY": 295, "maxX": 270, "maxY": 330}},  # hits U1 text & pad
                        {"text": "GND", "visible": True, "layer": 3, "bbox": {"minX": 490, "minY": 140, "maxX": 540, "maxY": 170}},  # hits via V1
                    ]
                }
            }
            bad_dump_p = tdir / "bad_dump.json"
            bad_silk_p = tdir / "bad_silks.json"
            bad_png_p = tdir / "audit" / "bad.png"
            bad_rep_p = tdir / "audit" / "bad_report.json"
            bad_dump_p.write_text(json.dumps(bad_dump), encoding="utf-8")
            bad_silk_p.write_text(json.dumps(bad_silks), encoding="utf-8")

            bad_res = run_cli(
                "render",
                str(bad_dump_p),
                str(bad_silk_p),
                str(bad_png_p),
                "--report-json",
                str(bad_rep_p),
                "--strict",
            )
            self.assertNotEqual(bad_res.returncode, 0)
            self.assertTrue(bad_png_p.is_file())
            bad_rep = json.loads(bad_rep_p.read_text(encoding="utf-8"))
            self.assertFalse(bad_rep["passed"])
            self.assertGreaterEqual(len(bad_rep["silkToSilk"]), 1)
            self.assertGreaterEqual(len(bad_rep["silkOnPad"]), 1)
            self.assertGreaterEqual(len(bad_rep["silkOnVia"]), 1)
            self.assertGreaterEqual(len(bad_rep["courtyardOverlaps"]), 1)


if __name__ == "__main__":
    unittest.main()
