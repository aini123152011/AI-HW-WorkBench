from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from test_fabloom import REPO_ROOT, run_cli

sys.path.insert(0, str(REPO_ROOT))
from scripts import check_env


class WorkflowDoctorTests(unittest.TestCase):
    def test_public_contracts_and_missing_fabrication(self) -> None:
        with patch.dict(os.environ, {"PATH": "", "HW_PYTHON": sys.executable}):
            base = run_cli("doctor")
            self.assertEqual(base.returncode, 0, base.stderr)
            self.assertIn("Optional by workflow", base.stdout)
            result = run_cli("doctor", "--workflow", "contracts")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("[READY] contracts", result.stdout)
            self.assertNotIn("KiCad", result.stdout)
            result = run_cli("doctor", "--workflow", "fabrication")
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("KiCad 10", result.stdout)
            self.assertIn("[MISSING] fabrication", result.stdout)

    def test_fabrication_checks_the_version_used_by_capture(self) -> None:
        for version, ready in (("9.0.5", False), ("10.0.0", True), ("11.0.0", False)):
            with self.subTest(version=version), redirect_stdout(io.StringIO()), \
                    patch.object(check_env.shutil, "which", return_value="on-path/kicad-cli"), \
                    patch.object(check_env, "tool_version", return_value=version) as query:
                self.assertEqual(check_env.workflow_ready("fabrication"), ready)
                query.assert_called_once_with("on-path/kicad-cli", "version")

    def test_render_checks_actual_imaging_modules_in_selected_interpreter(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # A root import satisfies interpreter discovery but cannot draw or encode PNGs.
            package = Path(td) / "PIL"
            package.mkdir()
            (package / "__init__.py").write_text("", encoding="utf-8")
            with patch.dict(os.environ, {"HW_PYTHON": sys.executable, "PYTHONPATH": td}):
                result = run_cli("doctor", "--workflow", "render")
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("Pillow", result.stdout)
            self.assertIn("[MISSING] render", result.stdout)

    def test_enclosure_accepts_each_backend_independently(self) -> None:
        for backend in ("openscad", "FreeCADCmd", "cadquery", "FreeCAD", None):
            with self.subTest(backend=backend), redirect_stdout(io.StringIO()), \
                    patch.object(check_env.shutil, "which", side_effect=lambda cmd: cmd if cmd == backend else None), \
                    patch.object(check_env, "tool_version", return_value="test-version"), \
                    patch.object(check_env, "check_python_module", side_effect=lambda label, mod, *a, **kw: mod == backend):
                self.assertEqual(check_env.workflow_ready("enclosure"), backend is not None)
