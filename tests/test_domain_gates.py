from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_fabloom import REPO_ROOT, run_cli


class RenderCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        sys.path.insert(0, str(REPO_ROOT))
        from hw import _find_python_with_module

        interpreter = _find_python_with_module("PIL")
        if subprocess.run([interpreter, "-c", "import PIL"], capture_output=True).returncode:
            raise unittest.SkipTest("Pillow unavailable")

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="fabloom-audit-")
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.board = {
            "outline": {"points": [[0, 0], [100, 0], [100, 100], [0, 100]]},
            "components": [], "copper": {"vias": []},
        }

    def render(self, pcb, silk):
        board_file = self.directory / "board.json"
        board_file.write_text(json.dumps(pcb), encoding="utf-8")
        silk_file = self.directory / "silk.json"
        silk_file.write_text(json.dumps(silk), encoding="utf-8")
        png = self.directory / "board.png"
        report = self.directory / "report.json"
        res = run_cli("render", str(board_file), str(silk_file), str(png), "--strict", "--report-json", str(report))
        self.assertTrue(report.is_file(), res.stdout + res.stderr)
        return res.returncode, json.loads(report.read_text(encoding="utf-8"))

    def test_explicit_empty_lists_and_missing_exports(self) -> None:
        silk = {"texts": []}
        code, report = self.render({"ok": True, "result": self.board}, silk)
        self.assertEqual((0, "passed", True, 0), (code, report["status"], report["passed"], report["totalViolations"]))
        self.assertTrue((self.directory / "board.png").is_file())
        for board, silks, error in (
            ({}, {}, "outline.points"),
            ([self.board], silk, "object"),
            ({**self.board, "components": None}, silk, "components"),
            ({**self.board, "copper": {}}, silk, "vias"),
            ({**self.board, "copper": {"availability": {"vias": "unknown"}, "vias": []}}, silk, "availability.vias"),
            (self.board, {"texts": {}}, "texts"),
            (self.board, {"texts": [{"text": "J1", "bbox": None}]}, "texts[0].bbox"),
            (self.board, {"result": {"count": 2, "texts": []}}, "count"),
        ):
            with self.subTest(error=error):
                code, report = self.render(board, silks)
                self.assertEqual((2, "incomplete", False, None), (code, report["status"], report["passed"], report["totalViolations"]))
                self.assertIn(error, " ".join(report["inputErrors"]))

    def test_via_circle_and_multilayer_pad(self) -> None:
        self.board["copper"]["vias"] = [{"id": "v1", "x": 20, "y": 20, "diameter": 20}]
        silk = {"texts": [{"text": "J1", "layer": 4, "bbox": {"minX": 28, "minY": 28, "maxX": 35, "maxY": 35}}]}
        code, report = self.render(self.board, silk)
        self.assertEqual(code, 0, report)  # inside the via bounding box, clear of its circular copper
        self.board["components"].append({
            "designator": "J1", "layer": 1, "bbox": {"minX": 5, "minY": 5, "maxX": 40, "maxY": 40},
            "pads": [{"padNumber": "A5", "layer": 12, "x": 30, "y": 30, "width": 10, "height": 10}],
        })
        code, report = self.render(self.board, silk)
        self.assertEqual((1, "violations", []), (code, report["status"], report["silkOnVia"]))
        self.assertIn("J1.A5", report["silkOnPad"][0])


class ContractValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="fabloom-contract-")
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        res = run_cli("init", str(self.project), "--no-embed")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        for filename in ("spec.md", "contracts/protocol.md", "contracts/pinmap.json", "contracts/mechanical.json"):
            path = self.project / filename
            path.write_text(re.sub(r"<[^>\n]+>", "example", path.read_text(encoding="utf-8")), encoding="utf-8")
        self.mech_path = self.project / "contracts/mechanical.json"
        self.mech = json.loads(self.mech_path.read_text(encoding="utf-8"))
        self.pinmap_path = self.project / "contracts/pinmap.json"
        self.pinmap = json.loads(self.pinmap_path.read_text(encoding="utf-8"))

    def validate(self):
        self.mech_path.write_text(json.dumps(self.mech), encoding="utf-8")
        self.pinmap_path.write_text(json.dumps(self.pinmap), encoding="utf-8")
        res = run_cli("validate", str(self.project), "--strict", "--json")
        return res.returncode, json.loads(res.stdout)

    def test_mcu_pin_families_in_gpio_and_adc(self) -> None:
        mcu = self.pinmap["mcu"]
        mcu["part"] = "ESP32-S3-WROOM-1-N8R8"
        self.pinmap["pins"][0]["mcu_pin"] = "PA9"
        self.pinmap["adc_channels"][0]["mcu_pin"] = "PA.0"
        code, report = self.validate()
        self.assertEqual(code, 1, report)
        self.assertTrue(any("pins[0].mcu_pin 'PA9'" in error and mcu["part"] in error for error in report["errors"]))
        self.assertTrue(any("adc_channels[0].mcu_pin 'PA.0'" in error for error in report["errors"]))
        gen = run_cli("codegen", str(self.project))
        self.assertNotEqual(gen.returncode, 0)

        mcu.update(part="STM32F103C8T6", package="LQFP48")
        self.pinmap["adc_channels"][0]["mcu_pin"] = "GPIO4"
        code, report = self.validate()
        self.assertEqual(code, 1, report)
        self.assertTrue(any("pins[1].mcu_pin 'GPIO8'" in error for error in report["errors"]))
        self.assertTrue(any("adc_channels[0].mcu_pin 'GPIO4'" in error for error in report["errors"]))
        self.pinmap["pins"][1]["mcu_pin"] = "PB7"
        self.pinmap["adc_channels"][0]["mcu_pin"] = "PA0"
        code, report = self.validate()
        self.assertEqual(code, 0, report)
        gen = run_cli("codegen", str(self.project))
        self.assertEqual(gen.returncode, 0, gen.stdout + gen.stderr)
        header = (self.project / "firmware/bsp/board_pins.h").read_text(encoding="utf-8")
        self.assertIn("#define PIN_LED_STATUS_PORT ('A')", header)
        self.assertIn("#define PIN_LED_STATUS_PIN (9)", header)

    def test_reviewed_package_pinout(self) -> None:
        mcu = self.pinmap["mcu"]
        mcu.update(part="EXAMPLE-MCU", package="Module")
        self.pinmap["pins"][0]["mcu_pin"] = "IO_TEST"
        code, report = self.validate()
        self.assertEqual(code, 0, report)  # Other families can use their own pin naming.
        profile = {"part": "EXAMPLE-MCU", "package": "Module", "source": "Test fixture, pin table", "pins": ["IO_TEST", "GPIO8", "GPIO4"]}
        mcu["reviewed_pinout"] = profile
        code, report = self.validate()
        self.assertEqual(code, 0, report)
        for key, value, expected in (
            ("part", "OTHER-MCU", ["does not match mcu.part"]),
            ("package", "QFN32", ["does not match mcu.package"]),
            ("source", "", [".source must be a non-empty string"]),
            ("pins", [], ["must be a non-empty list"]),
            ("pins", ["GPIO8"], ["pins[0].mcu_pin 'IO_TEST'", "adc_channels[0].mcu_pin 'GPIO4'"]),
        ):
            with self.subTest(key=key, value=value):
                mcu["reviewed_pinout"] = {**profile, key: value}
                code, report = self.validate()
                self.assertEqual(code, 1, report)
                for error in expected:
                    self.assertIn(error, " ".join(report["errors"]))

    def test_opening_bounds_and_board_origin(self) -> None:
        feature = self.mech["edge_features"][0]
        feature.update(center_x_mm=-1.2, center_y_mm=4.9, cutout_width_mm=9.8)
        code, report = self.validate()
        self.assertEqual(code, 0, report)  # edge overhang normal to the board; opening just inside the end
        for edge, x, y, expected in (
            ("left", 0, 117.5, "actual [112.6, 122.4]"),
            ("right", 49, 32.0, "actual [27.1, 36.9]"),
            ("top", 48, 35, "actual [43.1, 52.9]"),
            ("bottom", 1, 0, "actual [-3.9, 5.9]"),
            ("left", 0, float("nan"), "finite"),
        ):
            with self.subTest(edge=edge, y=y):
                feature.update(edge=edge, center_x_mm=x, center_y_mm=y)
                code, report = self.validate()
                self.assertEqual(code, 1, report)
                self.assertIn("J1", " ".join(report["errors"]))
                self.assertIn(expected, " ".join(report["errors"]))

    def test_companion_is_optional_only_with_explicit_scope_and_reason(self) -> None:
        (self.project / "contracts/protocol.md").unlink()
        spec = self.project / "spec.md"
        spec.write_text("contracts/pinmap.json contracts/mechanical.json", encoding="utf-8")
        scope = self.project / "contracts/scope.json"
        for declaration, error in (
            (None, "protocol.md"), ({"companion": "false"}, "must be true or false"),
            ({"companion": False, "reason": " "}, "reason"), ({"companion": True}, "protocol.md"),
            ({"companion": False, "reason": "Standalone logger"}, None),
        ):
            with self.subTest(declaration=declaration):
                if declaration is not None:
                    scope.write_text(json.dumps(declaration), encoding="utf-8")
                code, report = self.validate()
                if error:
                    self.assertEqual(code, 1, report)
                    self.assertIn(error, " ".join(report["errors"]))
                else:
                    self.assertEqual(code, 0, report)
        self.mech["edge_features"][0]["center_y_mm"] = 100
        code, report = self.validate()
        self.assertEqual(code, 1, report)
        self.assertIn("J1", " ".join(report["errors"]))
