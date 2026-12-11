"""Exercise the public Node CLI against KiCad 10's installed Arduino_Nano template.

Set FABLOOM_KICAD_ARDUINO_NANO to the Arduino_Nano template directory if it
is installed outside the usual KiCad data directory. Run with
python -m unittest discover -s tests -p test_native_kicad.py -v.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BOARD = Path("hardware/eda/Arduino_Nano.kicad_pcb")
HOLES = {"MH1": (1.27, 1.27), "MH2": (1.27, 16.51), "MH3": (41.91, 16.51), "MH4": (41.91, 1.27)}


def official_template(cli):
    configured = os.environ.get("FABLOOM_KICAD_ARDUINO_NANO")
    if configured:
        candidates = [Path(configured)]
    else:
        prefix = Path(cli).resolve().parents[1]
        candidates = [prefix / "share/kicad/template/Arduino_Nano",  # Windows / Linux
                      prefix / "SharedSupport/template/Arduino_Nano"]  # macOS app bundle
        if os.environ.get("KICAD10_TEMPLATE_DIR"):
            candidates.insert(0, Path(os.environ["KICAD10_TEMPLATE_DIR"]) / "Arduino_Nano")
    required = (BOARD.name, "Arduino_Nano.kicad_pro", "Arduino_Nano.kicad_sch", "fp-lib-table")
    for candidate in candidates:
        library = candidate / "Arduino_MountingHole.pretty"
        if all((candidate / relative).is_file() for relative in required) and any(library.glob("*.kicad_mod")):
            return candidate
    raise unittest.SkipTest("Complete KiCad 10 Arduino_Nano template missing. Set FABLOOM_KICAD_ARDUINO_NANO "
                            f"to its directory. Checked: {', '.join(map(str, candidates))}")


class NativeKiCadCaptureTests(unittest.TestCase):
    def test_arduino_nano_holes_and_connector_change(self):
        node, cli = shutil.which("node"), shutil.which("kicad-cli")
        if not node or not cli:
            self.skipTest("Native test requires node and KiCad 10 kicad-cli on PATH")
        version = subprocess.run([cli, "version"], check=True, capture_output=True, text=True).stdout.strip()
        if not version.startswith("10."):
            self.skipTest(f"Native test requires KiCad 10, found {version}")
        template = official_template(cli)

        with tempfile.TemporaryDirectory(prefix="fabloom-native-kicad-") as temp:
            product = Path(temp) / "product"
            # Only the geometry comes from the Arduino fixture. The simulation supplies the other contracts.
            env = dict(os.environ, HW_PYTHON=sys.executable, PYTHONIOENCODING="utf-8")
            prepare = subprocess.run([sys.executable, str(ROOT / "examples/env_sensor/prepare.py"), "A", str(product)],
                                     env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(prepare.returncode, 0, prepare.stdout + prepare.stderr)
            board = product / BOARD
            shutil.copytree(template, board.parent, dirs_exist_ok=True)
            mechanical = product / "contracts/mechanical.json"
            data = json.loads(mechanical.read_text(encoding="utf-8"))
            data["pcb"].update(width_mm=43.18, height_mm=17.78, corner_radius_mm=0)
            data["mounting_holes"] = [
                {"id": ref, "x_mm": x, "y_mm": y, "drill_mm": 1.651, "plated": False}
                for ref, (x, y) in HOLES.items()
            ]
            data["edge_features"] = [{"designator": "J1", "kind": "PinHeader", "edge": "bottom",
                                      "center_x_mm": 3.81, "center_y_mm": 1.27, "center_z_above_pcb_mm": 1.6,
                                      "cutout_width_mm": 2, "cutout_height_mm": 2, "opening_offset_board_xy_mm": [0, 0],
                                      "footprint_pose": {"side": "bottom", "rotation_deg": 270}}]
            mechanical.write_text(json.dumps(data, indent=2), encoding="utf-8")

            def fabloom(*args, expected=0):
                proc = subprocess.run([node, str(ROOT / "bin/fabloom.mjs"), *args], cwd=product, env=env,
                                      capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
                self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
                return proc.stdout

            def verify():
                report = json.loads(fabloom("verify", "--stage", "fabrication", "--json", expected=1))
                self.assertFalse(report["passed"], report)
                return report["capture"], {row["check"]: row for row in report["checks"]}

            fabloom("codegen", "--python-bsp")
            fabloom("capture", "--board", BOARD.as_posix())
            first_id, first = verify()
            self.assertEqual(first["engineering review"]["status"], "missing")
            for field, expected in (("pcb.width_mm", 43.18), ("pcb.height_mm", 17.78),
                                    ("J1.center_x_mm", 3.81), ("J1.center_y_mm", 1.27)):
                self.assertEqual((first[field]["status"], first[field]["actual_mm"]), ("pass", expected))
            self.assertEqual(first["J1.footprint_pose"]["status"], "pass")
            for ref, (x, y) in HOLES.items():
                for key, expected in (("x_mm", x), ("y_mm", y), ("drill_mm", 1.651)):
                    row = first[f"{ref}.{key}"]
                    self.assertEqual((row["status"], row["actual_mm"]), ("pass", expected), row)
                row = first[f"{ref}.plating"]
                self.assertEqual((row["status"], row["actual"]), ("pass", "NONPLATED"), row)

            # KiCad writes a footprint's placement before its Reference property.
            source = board.read_text(encoding="utf-8")
            reference = re.search(r'\(property\s+"Reference"\s+"J1"\s', source)
            self.assertIsNotNone(reference, "Missing J1 Reference property in installed template")
            start = source.rfind("(footprint ", 0, reference.start())
            self.assertGreaterEqual(start, 0)
            position = re.search(r"\(at\s+([-\d.]+)\s+[-\d.]+", source[start:reference.start()])
            self.assertIsNotNone(position, "Missing J1 footprint placement in installed template")
            moved_x = f"{float(position[1]) + 2:g}"
            board.write_text(source[:start + position.start(1)] + moved_x + source[start + position.end(1):],
                             encoding="utf-8")

            stale_id, stale = verify()
            self.assertEqual(stale_id, first_id)
            self.assertEqual(stale["source freshness"]["status"], "stale")
            self.assertIn(BOARD.as_posix(), stale["source freshness"]["detail"])
            fabloom("capture", "--board", BOARD.as_posix())
            second_id, second = verify()
            self.assertNotEqual(second_id, first_id)
            self.assertEqual(second["J1.center_x_mm"]["status"], "violation")
            self.assertEqual(second["J1.center_x_mm"]["delta_mm"], 2.0)
            self.assertEqual(second["J1.center_y_mm"]["delta_mm"], 0.0)
            self.assertEqual(second["engineering review"]["status"], "missing")
