#!/usr/bin/env python3
"""
Cross-platform (Windows / macOS / Linux) skill installer for FabLoom.
Uses Python standard library only.

Examples:
  fabloom install --mode global --include-external --dry-run
  fabloom install --mode global --include-external
  fabloom install --mode project --target ./my_sensor_v1
  fabloom install --mode project --target ./my_sensor_v1 --update --dry-run
"""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from contextlib import contextmanager
from pathlib import Path


IGNORE_SKILL_FILES = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store")


def is_link(path: Path) -> bool:
    # Windows directory junctions are reparse points but may not be reported as symlinks.
    if path.is_symlink():
        return True
    if os.name == "nt":
        try:
            return bool(getattr(path.lstat(), "st_reparse_tag", 0))
        except (FileNotFoundError, NotADirectoryError):
            pass
    return False


def blocked_directory(root: Path, directory: Path):
    for part in directory.relative_to(root).parts:
        root = root / part
        if is_link(root) or (root.exists() and not root.is_dir()):
            return root
    return None


@contextmanager
def atomic_output(dest: Path):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as temp:
        staging = Path(temp.name)
    try:
        yield staging
        staging.replace(dest)
    finally:
        staging.unlink(missing_ok=True)


@contextmanager
def project_lock(root: Path, dry_run: bool):
    metadata = root / ".fabloom"
    obstruction = blocked_directory(root, metadata)
    if obstruction:
        raise ValueError(f"Project installer metadata is blocked by {obstruction}")
    if dry_run:
        yield
        return
    metadata.mkdir(parents=True, exist_ok=True)
    lock = metadata / "install.lock"
    try:
        handle = lock.open("x", encoding="utf-8")
    except FileExistsError:
        raise ValueError(f"Installation already locked. After confirming no installation is running, remove {lock}.") from None
    try:
        with handle:
            handle.write(f"{os.getpid()}\n")
        yield
    finally:
        lock.unlink()


class ProjectInstall:
    def __init__(self, root: Path, update: bool, dry_run: bool):
        self.root = root
        self.update = update
        self.dry_run = dry_run
        self.prefix = "[DRY-RUN] " if dry_run else ""
        self.conflicts = 0
        self.state_path = root / ".fabloom" / "install-state.json"
        self.files = {}
        if is_link(self.state_path):
            raise ValueError(f"Expected a regular install record at {self.state_path}")
        if self.state_path.exists():
            try:
                state = json.loads(self.state_path.read_text(encoding="utf-8"))
                if state["schemaVersion"] != 1 or not isinstance(state["files"], dict):
                    raise ValueError("unsupported schema")
                if not all(isinstance(v, str) and len(v) == 64 for v in state["files"].values()):
                    raise ValueError("invalid file digest")
                self.files = state["files"]
            except (KeyError, ValueError, TypeError) as exc:
                raise ValueError(f"Invalid install record {self.state_path}: {exc}") from exc
        self.original = self.files.copy()

    def save(self):
        if self.dry_run or self.files == self.original:
            return
        state = {"schemaVersion": 1, "files": self.files}
        with atomic_output(self.state_path) as staging:
            staging.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def conflict(self, dest: Path, reason: str, src: Path = None, digest: str = ""):
        print(f"{self.prefix}[CONFLICT] {dest.relative_to(self.root)} ({reason})")
        self.conflicts += 1
        if src is None:
            return
        candidate = self.root / ".fabloom" / "incoming" / digest / src.name
        if blocked_directory(self.root, candidate.parent) or is_link(candidate):
            raise ValueError(f"Cannot stage the incoming file at {candidate}")
        if not self.dry_run and not candidate.exists():
            with atomic_output(candidate) as staging:
                shutil.copy2(src, staging)
        elif candidate.exists() and (not candidate.is_file() or file_hash(candidate) != digest):
            raise ValueError(f"Existing incoming file differs at {candidate}; move it aside and retry.")
        print(f"    Incoming copy: {candidate}")

    def copy_file(self, src: Path, dest: Path):
        key = dest.relative_to(self.root).as_posix()
        obstruction = blocked_directory(self.root, dest.parent)
        if obstruction or is_link(dest) or (dest.exists() and not dest.is_file()):
            reason = f"existing path blocks installation: {obstruction or dest}"
            if self.update:
                self.conflict(dest, reason, src, file_hash(src))
            else:
                print(f"[KEEP] {key} ({reason})")
            return
        if dest.exists() and not self.update:
            return

        incoming = file_hash(src)
        base = self.files.get(key)
        if dest.exists():
            local = file_hash(dest)
            if local == incoming:
                self.files[key] = incoming
                return
            if local != base:
                if base == incoming:
                    print(f"[KEEP] {key} (locally modified; upstream unchanged)")
                else:
                    reason = "local and upstream changed" if base else "no previous install record"
                    self.conflict(dest, reason, src, incoming)
                return
            action = f"[UPDATE] {key} ({base[:12]} -> {incoming[:12]})"
        else:
            action = f"[ADD] {key}"

        print(self.prefix + action)
        if not self.dry_run:
            with atomic_output(dest) as staging:
                shutil.copy2(src, staging)
        self.files[key] = incoming

    def skill(self, src: Path, dest: Path, use_link: bool):
        obstacle = blocked_directory(self.root, dest)
        if obstacle:
            if obstacle == dest and is_link(dest) and dest.resolve() == src.resolve():
                print(f"[KEEP] Linked skill {dest}")
            elif self.update:
                self.conflict(dest, f"move or review the existing path {obstacle}")
            else:
                print(f"[KEEP] Skill directory is blocked by {obstacle}")
            return
        if use_link and not dest.exists():
            if self.dry_run:
                print(f"[DRY-RUN] LINK {dest} -> {src}")
                return
            dest.parent.mkdir(parents=True, exist_ok=True)
            if link_skill(src, dest):
                return
        if not src.is_dir():
            raise ValueError(f"Skill source is missing: {src}")
        for directory, dirs, files in os.walk(src):
            ignored = IGNORE_SKILL_FILES(directory, dirs + files)
            dirs[:] = sorted(d for d in dirs if d not in ignored)
            folder = Path(directory)
            for name in sorted(set(files) - ignored):
                source = folder / name
                self.copy_file(source, dest / source.relative_to(src))


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def remove_existing(dest: Path) -> None:
    if not dest.exists() and not dest.is_symlink():
        return
    if dest.is_symlink():
        dest.unlink()
        return
    # Windows directory junction check
    if platform.system() == "Windows" and dest.is_dir():
        try:
            st = os.lstat(dest)
            if getattr(st, "st_reparse_tag", 0) != 0:
                os.rmdir(dest)
                return
        except OSError:
            pass
    shutil.rmtree(dest)


def link_skill(src: Path, dest: Path) -> bool:
    try:
        os.symlink(src.resolve(), dest, target_is_directory=True)
    except OSError:
        if platform.system() != "Windows" or subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(dest), str(src.resolve())], capture_output=True
        ).returncode != 0:
            print(f"[WARN] Symlink unavailable; falling back to copy for {dest}")
            return False
    print(f"[OK] Linked  {dest} -> {src}")
    return True


def install_skill_folder(
    src: Path, skill_name: str, dest_parent: Path, use_link: bool, dry_run: bool
) -> None:
    dest = dest_parent / skill_name
    if dry_run:
        action = "LINK" if use_link else "COPY"
        print(f"[DRY-RUN] {action:4s} {skill_name} -> {dest}")
        return

    dest_parent.mkdir(parents=True, exist_ok=True)
    remove_existing(dest)

    if use_link and link_skill(src, dest):
        return

    shutil.copytree(src, dest, ignore=IGNORE_SKILL_FILES)
    print(f"[OK] Copied  {dest}")


def locked_digest(entry: dict, key: str, length: int) -> str:
    value = entry.get(key)
    if not isinstance(value, str) or not re.fullmatch(rf"[0-9a-f]{{{length}}}", value):
        raise ValueError(f"{entry['name']} requires a pinned {length}-digit hexadecimal {key}")
    return value


def checkout_skill(repo: str, commit: str, directory: Path) -> None:
    # Keep Git metadata outside the skill tree copied into each installation.
    git_dir = directory.with_name(directory.name + ".git")
    subprocess.run(["git", "init", "--quiet", f"--separate-git-dir={git_dir}", str(directory)], check=True)
    subprocess.run(["git", "fetch", "--quiet", "--depth=1", "--no-tags", "--", repo, commit], cwd=directory, check=True)
    fetched = subprocess.check_output(["git", "rev-parse", "FETCH_HEAD^{commit}"], cwd=directory, text=True).strip()
    if fetched != commit:
        raise ValueError(f"{repo}: expected commit {commit}, fetched {fetched}")
    subprocess.run(["git", "-c", "core.autocrlf=false", "checkout", "--quiet", "--detach", commit], cwd=directory, check=True)
    (directory / ".git").unlink()


def stage_external_skills(manifest: dict, temp_dir: Path, dry_run: bool):
    staged = []
    for entry in manifest.get("skills", []):
        stype = entry.get("sourceType")
        name = entry.get("name", "")
        if stype == "local":
            continue

        if stype == "external-installer":
            print(f"\n[INFO] Install '{name}' {entry.get('version', '')} separately with its upstream CLI:")
            print(f"       Windows:     {entry.get('installWindows')}")
            print(f"       macOS/Linux: {entry.get('installPosix')}")
            continue

        if stype in ("git-single", "git-multi"):
            url = entry["repo"]
            commit = locked_digest(entry, "commit", 40)
            version = commit
        elif stype == "github-release-zip":
            url = entry["url"]
            sha256 = locked_digest(entry, "sha256", 64)
            version = f"{entry['version']} (SHA-256 {sha256})"
        else:
            raise ValueError(f"Unknown skill source type {stype!r} for {name}")

        prefix = "[DRY-RUN] FETCH" if dry_run else "[FETCH]"
        print(f"{prefix} {name} {version} from {url}")
        if dry_run:
            label = f"{name}/*" if stype == "git-multi" else name
            staged.append((label, None, False))
            continue

        if stype in ("git-single", "git-multi"):
            clone_dir = temp_dir / name
            checkout_skill(url, commit, clone_dir)
            if stype == "git-single":
                if not (clone_dir / "SKILL.md").is_file():
                    raise ValueError(f"{name} at {commit} has no SKILL.md")
                staged.append((name, clone_dir, False))
                continue

            sub_root = clone_dir / entry.get("skillsSubdir", "skills")
            skills = sorted(path.parent for path in sub_root.glob("*/SKILL.md") if path.is_file())
            if not skills:
                raise ValueError(f"{name} at {commit} contains no skills in {sub_root.name}")
            staged.extend((skill.name, skill, False) for skill in skills)

        elif stype == "github-release-zip":
            zip_path = temp_dir / f"{name}.zip"
            extract_dir = temp_dir / f"{name}-unzipped"
            request = urllib.request.Request(url, headers={"Accept": "application/octet-stream", "User-Agent": "FabLoom-installer"})
            with urllib.request.urlopen(request, timeout=60) as source, zip_path.open("wb") as output:
                shutil.copyfileobj(source, output)
            actual = file_hash(zip_path)
            if actual != sha256:
                raise ValueError(f"{name}: SHA-256 mismatch (expected {sha256}, downloaded {actual})")
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)
            skill_folder = extract_dir / entry.get("extractDirName", name)
            if not skill_folder.is_dir():
                skill_folder = extract_dir
            if not (skill_folder / "SKILL.md").is_file():
                raise ValueError(f"{name} release {entry['version']} has no SKILL.md in {skill_folder}")
            post_cmd = entry.get("postInstall")
            if post_cmd:
                print(f"[BUILD] Running '{post_cmd}' in {name}...")
                subprocess.run(post_cmd, cwd=skill_folder, shell=True, check=True)
            staged.append((name, skill_folder, False))

    return staged


def main() -> int:
    parser = argparse.ArgumentParser(description="Cross-platform skill installer for FabLoom.")
    parser.add_argument("--mode", choices=["global", "project"], default="global", help="Install globally or embed into a project")
    parser.add_argument("--target", default="", help="Target project directory (required when --mode project)")
    parser.add_argument("--include-external", action="store_true", help="Also fetch and install external skills declared in skills.manifest.json")
    parser.add_argument("--link", action="store_true", help="Use symlink/junction for local skill instead of copy")
    parser.add_argument("--dry-run", action="store_true", help="Preview actions without writing files")
    parser.add_argument("--update", action="store_true", help="Update managed project files and report conflicts")
    args = parser.parse_args()
    if args.update and args.mode != "project":
        parser.error("--update requires --mode project")

    repo_root = Path(__file__).resolve().parent
    manifest = json.loads((repo_root / "skills.manifest.json").read_text(encoding="utf-8"))

    if args.mode == "global":
        home = Path.home()
        target_roots = [
            home / ".agents" / "skills",
            home / ".claude" / "skills",
            home / ".codex" / "skills",
            home / ".gemini" / "antigravity" / "skills",
        ]
        if (home / ".cursor").is_dir():
            target_roots.append(home / ".cursor" / "skills")
        print("=== Installing FabLoom (Mode: global) ===")
    else:
        if not args.target:
            print("ERROR: --target is required when --mode project is used.", file=sys.stderr)
            return 1
        target_dir = Path(args.target).resolve()
        print(f"=== Embedding FabLoom into Project: {target_dir} ===")
        target_roots = [target_dir / ".agents" / "skills"]

    staged_skills = []
    for entry in manifest.get("skills", []):
        if entry.get("sourceType") == "local":
            staged_skills.append((entry["name"], repo_root / entry["path"], args.link))

    try:
        with tempfile.TemporaryDirectory(prefix="fabloom-") as temp_dir:
            if args.include_external:
                staged_skills.extend(stage_external_skills(manifest, Path(temp_dir), args.dry_run))

            if args.mode == "global":
                for root in target_roots:
                    for name, src, use_link in staged_skills:
                        install_skill_folder(src, name, root, use_link, args.dry_run)
            else:
                with project_lock(target_dir, args.dry_run):
                    project = ProjectInstall(target_dir, args.update, args.dry_run)
                    try:
                        for source, name in (
                            ("AGENTS.md", "AGENTS.md"),
                            ("AGENTS.md", "CLAUDE.md"),
                            ("mcp.template.json", ".mcp.template.json"),
                        ):
                            project.copy_file(repo_root / source, target_dir / name)
                        for name, src, use_link in staged_skills:
                            dest = target_roots[0] / name
                            if src is None:  # External dry-run does not download packages.
                                print(f"[DRY-RUN] Inspect fetched skill files for {dest}")
                            else:
                                project.skill(src, dest, use_link)
                    finally:
                        project.save()
                    if project.conflicts:
                        print(f"{project.conflicts} conflict(s). Compare the listed files. To accept an incoming file, "
                              "copy it to its destination and rerun --update. Reapply any project-specific edits afterward.")
                        return 1
    except (OSError, ValueError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print("\nDone. Run 'fabloom doctor' (or 'python3 hw.py doctor') to verify local tools.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
