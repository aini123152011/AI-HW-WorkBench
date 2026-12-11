import io
import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import install


MANIFEST = json.loads(Path(install.__file__).with_name("skills.manifest.json").read_text(encoding="utf-8"))


class ExternalDependencyTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("git"), "git is required for the checkout test")
    def test_git_skills_restore_older_commit_after_branch_moves(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "upstream"
            repo.mkdir()

            def git(*args):
                return subprocess.check_output([
                    "git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                    "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args,
                ], cwd=repo, text=True).strip()

            git("init", "--quiet")
            skill = repo / "SKILL.md"
            child = repo / "skills" / "child" / "SKILL.md"
            child.parent.mkdir(parents=True)
            for version in ("first", "second"):
                skill.write_text(version, encoding="utf-8")
                child.write_text(version, encoding="utf-8")
                git("add", ".")
                git("commit", "--quiet", "-m", version)
            older = git("rev-parse", "HEAD~1")
            sources = [{"name": kind, "sourceType": kind, "repo": repo.as_uri(), "commit": older}
                       for kind in ("git-single", "git-multi")]
            staged = install.stage_external_skills({"skills": sources}, root, False)
            self.assertEqual([name for name, _, _ in staged], ["git-single", "child"])
            for _, folder, _ in staged:
                self.assertEqual((folder / "SKILL.md").read_text(encoding="utf-8"), "first")
                self.assertFalse((folder / ".git").exists())

    def test_release_verification_precedes_extraction_and_build(self):
        release = next(entry for entry in MANIFEST["skills"] if entry["sourceType"] == "github-release-zip")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "upstream.zip"
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr(f"{release['extractDirName']}/SKILL.md", "release payload")
            entry = dict(release, url=archive.as_uri(), sha256=install.file_hash(archive))
            with patch.object(install.subprocess, "run") as build:
                [(name, folder, _)] = install.stage_external_skills({"skills": [entry]}, root, False)
                self.assertEqual(name, release["name"])
                self.assertEqual((folder / "SKILL.md").read_text(encoding="utf-8"), "release payload")
                build.assert_called_once_with("npm ci --omit=dev --ignore-scripts", cwd=folder, shell=True, check=True)

            archive.write_bytes(b"incomplete or replaced release")
            retry = root / "retry"
            retry.mkdir()
            with patch.object(install.subprocess, "run") as build:
                with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                    install.stage_external_skills({"skills": [entry]}, retry, False)
                build.assert_not_called()
            self.assertFalse((retry / f"{name}-unzipped").exists())

    def test_dry_run_displays_pins_offline_and_rejects_unpinned_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = io.StringIO()
            with patch.object(install.urllib.request, "urlopen") as download, patch.object(install.subprocess, "run") as run:
                with redirect_stdout(output):
                    staged = install.stage_external_skills(MANIFEST, root, True)
                text = output.getvalue()
                self.assertEqual([name for name, _, _ in staged], ["pcb-layout-design", "kicad-happy/*", "easyeda-api"])
                for entry in MANIFEST["skills"]:
                    if entry["sourceType"] == "local":
                        continue
                    if entry["sourceType"] == "external-installer":
                        self.assertIn(entry["installPosix"], text)
                        continue
                    field = "sha256" if entry["sourceType"] == "github-release-zip" else "commit"
                    self.assertIn(entry[field], text)
                    with self.subTest(skill=entry["name"]), self.assertRaisesRegex(ValueError, field):
                        install.stage_external_skills({"skills": [dict(entry, **{field: "main"})]}, root, True)
                download.assert_not_called()
                run.assert_not_called()
                self.assertFalse(list(root.iterdir()))
