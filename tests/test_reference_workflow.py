from __future__ import annotations

import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "env_sensor"


def run_script(script: Path, *args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True, encoding="utf-8")


class ReferenceWorkflowTests(unittest.TestCase):
    def test_default_cad_consumer_loads_generated_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "cad"
            init = run_script(ROOT / "hw.py", "init", project, "--no-embed")
            self.assertEqual(init.returncode, 0, init.stderr)
            contract_path = project / "contracts" / "mechanical.json"
            contract = json.loads(contract_path.read_text(encoding="utf-8"))
            module = project / "enclosure" / "mechanical_params.py"
            self.assertEqual(runpy.run_path(str(module))["MOUNTING_HOLES"], contract["mounting_holes"])

            contract["mounting_holes"][0]["plated"] = True
            contract["edge_features"][0]["notes"] = [None, "引号\"", False]
            contract_path.write_text(json.dumps(contract), encoding="utf-8")
            gen = run_script(ROOT / "hw.py", "codegen", project)
            self.assertEqual(gen.returncode, 0, gen.stderr)
            cad_params = runpy.run_path(str(module))
            self.assertEqual(cad_params["MOUNTING_HOLES"], contract["mounting_holes"])
            self.assertEqual(cad_params["EDGE_FEATURES"], contract["edge_features"])
            check = run_script(ROOT / "hw.py", "codegen", project, "--check")
            self.assertEqual(check.returncode, 0, check.stderr)

    def test_board_revisions_propagate_to_bsp_cad_and_independent_host(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for board, address, y in (("A", 0x44, 17.5), ("B", 0x45, 19.5)):
                project = Path(tmp) / board
                prepared = run_script(EXAMPLE / "prepare.py", board, project)
                self.assertEqual(prepared.returncode, 0, prepared.stderr)
                checked = run_script(ROOT / "hw.py", "codegen", project, "--check", "--python-bsp")
                self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
                bsp = runpy.run_path(str(project / "firmware" / "bsp" / "board_pins.py"))
                cad = runpy.run_path(str(project / "enclosure" / "mechanical_params.py"))
                self.assertEqual(bsp["I2C_ADDR_U2"], address)
                self.assertIn(f"#define I2C_ADDR_U2 (0x{address:02x})", (project / "firmware/bsp/board_pins.h").read_text(encoding="utf-8"))
                j1 = next(feature for feature in cad["EDGE_FEATURES"] if feature["designator"] == "J1")
                self.assertEqual(j1["center_y_mm"], y)
                host = project / "software" / "host.py"
                mock = run_script(host, board, "--mock", project)
                self.assertEqual(mock.returncode, 0, mock.stderr)
                self.assertIn("PASS (mock)", mock.stdout)

            host = Path(tmp) / "B" / "software" / "host.py"
            project = Path(tmp) / "B"
            wrong_board = run_script(host, "B", "--mock", Path(tmp) / "A")
            self.assertNotEqual(wrong_board.returncode, 0)
            self.assertIn("info.hw_rev", wrong_board.stderr)
            absent = run_script(host, "B", "--mock", project, "--missing", "U2")
            self.assertNotEqual(absent.returncode, 0)
            self.assertIn("err=2", absent.stderr)

            pinmap_path = project / "contracts" / "pinmap.json"
            pinmap = json.loads(pinmap_path.read_text(encoding="utf-8"))
            pinmap["i2c_devices"][0]["address_7bit"] = "0x44"
            pinmap_path.write_text(json.dumps(pinmap), encoding="utf-8")
            drift = run_script(ROOT / "hw.py", "codegen", project, "--check", "--python-bsp")
            self.assertNotEqual(drift.returncode, 0)
            self.assertIn("board_pins.h", drift.stdout)
            wrong_addr = run_script(host, "B", "--mock", project)
            self.assertNotEqual(wrong_addr.returncode, 0)
            self.assertIn("expected ['0x45'], received ['0x44']", wrong_addr.stderr)

            reinit = run_script(EXAMPLE / "prepare.py", "A", project)
            self.assertNotEqual(reinit.returncode, 0)
            self.assertEqual(json.loads(pinmap_path.read_text(encoding="utf-8")), pinmap)

    def test_replay_checks_protocol_version_and_request_sequence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            capture = Path(tmp) / "synthetic.ndjson"
            frames = [
                {"ack": "info", "seq": 1, "err": 0, "hw_rev": "v1.1", "fw_ver": "0.4.7", "protocol_ver": "1.0"},
                {"evt": "telemetry", "rh_pct": 45.2},
                {"ack": "selftest", "seq": 2, "err": 0, "pass": True, "i2c_addrs": ["0x45"]},
            ]

            def replay() -> subprocess.CompletedProcess[str]:
                capture.write_text("".join(json.dumps(f) + "\n" for f in frames), encoding="utf-8")
                return run_script(EXAMPLE / "host.py", "B", "--responses", capture)

            passed = replay()
            self.assertEqual(passed.returncode, 0, passed.stderr)
            self.assertIn("PASS (replay) board=v1.1 firmware=0.4.7 protocol=1.0", passed.stdout)
            frames[0]["protocol_ver"] = "2.0"
            wrong_protocol = replay()
            self.assertNotEqual(wrong_protocol.returncode, 0)
            self.assertIn("info.protocol_ver", wrong_protocol.stderr)
            frames[0]["protocol_ver"] = "1.0"
            frames[-1]["seq"] = 1
            duplicate = replay()
            self.assertNotEqual(duplicate.returncode, 0)
            self.assertIn("repeated seq", duplicate.stderr)
            frames.pop()
            incomplete = replay()
            self.assertNotEqual(incomplete.returncode, 0)
            self.assertIn("missing selftest reply for seq 2", incomplete.stderr)

    def test_silent_mock_hits_session_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            product = Path(tmp) / "board"
            prepared = run_script(EXAMPLE / "prepare.py", "B", product)
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            host = product / "software" / "host.py"
            host.with_name("mock.py").write_text("import time\ntime.sleep(2)\n", encoding="utf-8")
            timeout = run_script(host, "B", "--mock", product, "--timeout", "0.1")
            self.assertNotEqual(timeout.returncode, 0)
            self.assertIn("did not finish within 0.1 seconds", timeout.stderr)

    def test_opt_in_protocol_drives_live_host_and_replay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            product = Path(tmp) / "product"
            prepared = run_script(EXAMPLE / "prepare.py", "B", product)
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            protocol = product / "contracts" / "protocol.md"
            text = protocol.read_text(encoding="utf-8")
            before, block = text.split("```fabloom-protocol\n", 1)
            body, after = block.split("\n```", 1)
            schema = json.loads(body)
            schema["commands"]["info"]["reply"]["uptime_s"]["required"] = True
            protocol.write_text(before + "```fabloom-protocol\n" + json.dumps(schema) + "\n```" + after, encoding="utf-8")
            host = product / "software" / "host.py"
            invalid = run_script(host, "B", "--mock", product)
            self.assertNotEqual(invalid.returncode, 0)
            self.assertIn("info.uptime_s: missing required reply field", invalid.stderr)

            frames = [
                {"ack": "info", "seq": 1, "err": 0, "hw_rev": "v1.1", "fw_ver": "0.5", "protocol_ver": "1.0", "uptime_s": 2},
                {"ack": "selftest", "seq": 2, "err": 0, "pass": True, "i2c_addrs": ["0x45"]},
            ]
            capture = Path(tmp) / "replies.ndjson"

            def replay():
                capture.write_text("".join(json.dumps(row) + "\n" for row in frames), encoding="utf-8")
                return run_script(host, "B", "--responses", capture)

            valid = replay()
            self.assertEqual(valid.returncode, 0, valid.stderr)
            for row, name, value, error in (
                (0, "uptime_s", True, "info.uptime_s: expected integer"),
                (0, "err", False, "info.err: expected a declared integer"),
                (0, "err", 2, "info.err: code 2 is not permitted"),
                (1, "pass", 1, "selftest.pass: expected boolean"),
                (1, "i2c_addrs", [True], "selftest.i2c_addrs[0]: expected string"),
            ):
                with self.subTest(field=name, value=value):
                    old = frames[row][name]
                    frames[row][name] = value
                    result = replay()
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(error, result.stderr)
                    frames[row][name] = old

    def test_strict_protocol_reports_paths_and_preserves_legacy_documents(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            product = Path(tmp) / "product"
            prepared = run_script(EXAMPLE / "prepare.py", "B", product)
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            protocol = product / "contracts" / "protocol.md"
            field = {"type": "integer", "required": True, "unit": "ms"}
            command = {"reply": {"uptime": field}, "errors": [1]}
            schema = {"version": "1.0", "commands": {"selftest": command}, "errors": {"0": "ok", "1": "timeout"}}

            def strict(text):
                protocol.write_text("# Mock and selftest\n" + text, encoding="utf-8")
                result = run_script(ROOT / "hw.py", "validate", product, "--strict", "--json")
                return result.returncode, json.loads(result.stdout)

            def block(value):
                return "```fabloom-protocol\n" + json.dumps(value) + "\n```\n"

            for legacy in ("", "```json\n{example goes here}\n```", "````md\n```fabloom-protocol\nbad example\n```\n````"):
                code, report = strict(legacy)
                self.assertEqual(code, 0, report)
            code, report = strict(block(schema))
            self.assertEqual(code, 0, report)
            for text, error in (
                (block({k: v for k, v in schema.items() if k != "version"}), "protocol.version"),
                (block(schema).replace('"required": true', '"required": 1'), "protocol.commands.selftest.reply.uptime.required"),
                (block(schema).replace('"integer"', '"boolean"'), "protocol.commands.selftest.reply.uptime.unit"),
                (block(schema).replace('"uptime":', '"err":'), "protocol.commands.selftest.reply.err"),
                (block(schema).replace('"uptime":', '"uptime": {}, "uptime":'), "protocol.commands.selftest.reply.uptime: duplicate"),
                (block(schema).replace('"errors": [1]', '"errors": [true]'), "protocol.commands.selftest.errors[0]"),
                (block(schema).replace('"errors": [1]', '"errors": [4]'), "protocol.commands.selftest.errors[0]"),
                (block(schema) + block(schema), "duplicate fabloom-protocol"),
                ("```fabloom-protocol\n{", "unclosed fabloom-protocol"),
                ("```fabloom-protocol\n{\n```", "protocol line"),
            ):
                with self.subTest(error=error):
                    code, report = strict(text)
                    self.assertEqual(code, 1, report)
                    self.assertIn(error, " ".join(report["errors"]))
