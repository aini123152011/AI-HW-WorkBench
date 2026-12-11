import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run(script, *args):
    return subprocess.run(
        [sys.executable, str(script), *map(str, args)], capture_output=True, text=True, encoding="utf-8"
    )


class ProjectInstallTests(unittest.TestCase):
    def link_directory(self, link, target):
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                raise
            result = subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
            if result.returncode:
                self.skipTest("Directory links unavailable")

    def test_project_install_preserves_shared_skill_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            shared = Path(tmp) / "shared-skills"
            shared.mkdir()
            original = shared / "SKILL.md"
            original.write_text("team skill", encoding="utf-8")
            for index, location in enumerate((".agents/skills", ".agents/skills/hw-product-flow")):
                with self.subTest(location=location):
                    project = Path(tmp) / f"sensor{index}"
                    link = project / location
                    link.parent.mkdir(parents=True)
                    self.link_directory(link, shared)
                    args = ("--mode", "project", "--target", project)
                    for flags, expected in (((), 0), ((), 0), (("--update",), 1)):
                        result = run(ROOT / "install.py", *args, *flags)
                        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                        self.assertEqual(link.resolve(), shared)
                        self.assertEqual(list(shared.iterdir()), [original])
                        self.assertEqual(original.read_text(), "team skill")
                    self.assertIn("[CONFLICT]", result.stdout)

    def test_init_preserves_shared_directories_and_rejects_outside_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            shared = Path(tmp) / "shared"
            shared.mkdir()
            for folder, expected in (("datasheets", 0), ("contracts", 1), ("enclosure", 1)):
                with self.subTest(folder=folder):
                    project = Path(tmp) / folder
                    project.mkdir()
                    link = project / folder
                    self.link_directory(link, shared)
                    result = run(ROOT / "hw.py", "init", project, "--no-embed")
                    self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                    if expected:
                        self.assertIn("outside the project", result.stderr)
                    self.assertEqual(link.resolve(), shared)
                    self.assertEqual(list(shared.iterdir()), [])

    def test_init_keeps_dangling_product_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "sensor"
            project.mkdir()
            external = Path(tmp) / "shared-ignore"
            gitignore = project / ".gitignore"
            try:
                gitignore.symlink_to(external)
            except OSError:
                if os.name != "nt":
                    raise
                # A dangling junction also occupies this path on Windows without symlink privileges.
                external.mkdir()
                self.link_directory(gitignore, external)
                external.rmdir()
            result = run(ROOT / "hw.py", "init", project, "--no-embed")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(os.path.lexists(gitignore))
            self.assertFalse(external.exists())

    def test_init_twice_preserves_product_content_and_restores_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "sensor"
            cli = ROOT / "hw.py"
            result = run(cli, "init", project)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            owned = (
                "AGENTS.md", "CLAUDE.md", ".mcp.template.json", ".gitignore", "spec.md",
                ".agents/skills/hw-product-flow/SKILL.md", ".agents/skills/hw-product-flow/site-rule.md",
                "firmware/bsp/board_pins.h",
            )
            for name in owned:
                (project / name).write_text("product-owned\n", encoding="utf-8")
            removed = (
                ".agents/skills/hw-product-flow/templates/pinmap.template.json", "enclosure/mechanical_params.py",
            )
            for name in removed:
                (project / name).unlink()
            for _ in range(2):
                result = run(cli, "init", project)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                for name in owned:
                    self.assertEqual((project / name).read_text(encoding="utf-8"), "product-owned\n", name)
                for name in removed:
                    self.assertTrue((project / name).is_file(), name)
            check = run(cli, "codegen", project, "--check")
            self.assertNotEqual(check.returncode, 0)
            self.assertIn("board_pins.h", check.stdout)
            self.assertEqual(run(cli, "codegen", project).returncode, 0)
            self.assertEqual(run(cli, "codegen", project, "--check").returncode, 0)

            # An engineer repairing an incomplete contract can still restore missing skills.
            (project / "contracts" / "pinmap.json").write_text("{}", encoding="utf-8")
            (project / removed[0]).unlink()
            result = run(cli, "init", project)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue((project / removed[0]).is_file())
            self.assertEqual((project / "contracts" / "pinmap.json").read_text(), "{}")

    def test_upgrade_tracks_baseline_handles_legacy_files_and_previews_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "package"
            source = package / "skills" / "team"
            source.mkdir(parents=True)
            installer = package / "install.py"
            shutil.copy2(ROOT / "install.py", installer)
            (package / "AGENTS.md").write_text("upstream v1", encoding="utf-8")
            (package / "mcp.template.json").write_text("{}", encoding="utf-8")
            (package / "skills.manifest.json").write_text(json.dumps({"skills": [
                {"name": "team", "sourceType": "local", "path": "skills/team"}
            ]}), encoding="utf-8")
            (source / "SKILL.md").write_text("skill v1", encoding="utf-8")
            (source / "legacy.md").write_text("upstream legacy", encoding="utf-8")
            project = Path(tmp) / "product"
            skill = project / ".agents" / "skills" / "team"
            skill.mkdir(parents=True)
            legacy = skill / "legacy.md"
            legacy.write_text("existing team data", encoding="utf-8")
            args = ("--mode", "project", "--target", project)
            state = project / ".fabloom" / "install-state.json"
            incoming = project / ".fabloom" / "incoming"

            preview = run(installer, *args, "--dry-run")
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertFalse((project / ".fabloom").exists())
            installed = run(installer, *args)
            self.assertEqual(installed.returncode, 0, installed.stderr)
            self.assertNotIn(".agents/skills/team/legacy.md", json.loads(state.read_bytes())["files"])
            site_rules = project / "AGENTS.md"
            site_rules.write_text("custom rules", encoding="utf-8")
            (project / ".mcp.template.json").write_text("local MCP", encoding="utf-8")
            (package / "AGENTS.md").write_text("upstream v2", encoding="utf-8")
            (source / "SKILL.md").write_text("skill v2", encoding="utf-8")
            baseline = state.read_bytes()
            self.assertEqual(run(installer, *args).returncode, 0)
            self.assertEqual((skill / "SKILL.md").read_text(), "skill v1")

            preview = run(installer, *args, "--update", "--dry-run")
            self.assertEqual(preview.returncode, 1, preview.stderr)
            self.assertIn("[CONFLICT] AGENTS.md", preview.stdout)
            self.assertIn("[UPDATE] CLAUDE.md", preview.stdout)
            self.assertFalse(incoming.exists())
            self.assertEqual(state.read_bytes(), baseline)
            self.assertEqual((project / "CLAUDE.md").read_text(), "upstream v1")

            updated = run(installer, *args, "--update")
            self.assertEqual(updated.returncode, 1, updated.stderr)
            self.assertIn("no previous install record", updated.stdout)
            self.assertEqual((project / "CLAUDE.md").read_text(), "upstream v2")
            self.assertEqual((skill / "SKILL.md").read_text(), "skill v2")
            self.assertEqual((project / ".mcp.template.json").read_text(), "local MCP")
            self.assertEqual(site_rules.read_text(), "custom rules")
            self.assertEqual(legacy.read_text(), "existing team data")
            shutil.copy(next(incoming.rglob("AGENTS.md")), site_rules)
            shutil.copy(next(incoming.rglob("legacy.md")), legacy)
            resolved = run(installer, *args, "--update")
            self.assertEqual(resolved.returncode, 0, resolved.stderr)
            site_rules.write_text("upstream v2 + site rules", encoding="utf-8")
            self.assertEqual(run(installer, *args, "--update").returncode, 0)
            self.assertEqual(site_rules.read_text(), "upstream v2 + site rules")

    def test_cli_project_update_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "product"
            result = run(ROOT / "hw.py", "install", "--mode", "project", "--target", project, "--update", "--dry-run")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(project.exists())
            result = run(ROOT / "install.py", "--mode", "global", "--update", "--dry-run")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("--update requires --mode project", result.stderr)
