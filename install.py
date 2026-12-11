#!/usr/bin/env python3
"""
Cross-platform (Windows / macOS / Linux) skill installer for FabLoom.
Uses Python standard library only.

Examples:
  fabloom install --mode global --include-external --dry-run
  fabloom install --mode global --include-external
  fabloom install --mode project --target ./my_sensor_v1
"""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path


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

    if use_link:
        try:
            os.symlink(src.resolve(), dest, target_is_directory=True)
            print(f"[OK] Linked  {dest} -> {src}")
            return
        except OSError:
            if platform.system() == "Windows":
                res = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(dest), str(src.resolve())],
                    capture_output=True,
                    text=True,
                )
                if res.returncode == 0:
                    print(f"[OK] Linked  {dest} -> {src}")
                    return
            print(f"[WARN] Symlink unavailable; falling back to copy for {dest}")

    shutil.copytree(
        src,
        dest,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store"),
    )
    print(f"[OK] Copied  {dest}")


def stage_external_skills(manifest: dict, temp_dir: Path, dry_run: bool):
    staged = []
    for entry in manifest.get("skills", []):
        stype = entry.get("sourceType")
        name = entry.get("name", "")
        if stype == "local":
            continue

        if stype == "external-installer":
            print(f"\n[INFO] '{name}' stays version-locked with its CLI. Install via upstream:")
            print(f"       Windows:     {entry.get('installWindows')}")
            print(f"       macOS/Linux: {entry.get('installPosix')}")
            continue

        url = entry.get("repo") or entry.get("url")
        if dry_run:
            print(f"[DRY-RUN] FETCH {name} ({stype}) from {url}")
            label = f"{name}/*" if stype == "git-multi" else name
            staged.append((label, Path(f"<staged>/{label}"), False))
            continue

        if stype == "git-single":
            clone_dir = temp_dir / name
            print(f"[FETCH] Cloning {url}...")
            subprocess.run(
                ["git", "clone", "--depth", "1", "--branch", entry.get("branch", "main"), url, str(clone_dir)],
                check=True,
            )
            git_dir = clone_dir / ".git"
            if git_dir.exists():
                shutil.rmtree(git_dir, ignore_errors=True)
            staged.append((name, clone_dir, False))

        elif stype == "git-multi":
            clone_dir = temp_dir / name
            print(f"[FETCH] Cloning {url}...")
            subprocess.run(
                ["git", "clone", "--depth", "1", "--branch", entry.get("branch", "main"), url, str(clone_dir)],
                check=True,
            )
            sub_root = clone_dir / entry.get("skillsSubdir", "skills")
            for sub in sorted(sub_root.iterdir()):
                if sub.is_dir() and (sub / "SKILL.md").is_file():
                    staged.append((sub.name, sub, False))

        elif stype == "github-release-zip":
            zip_path = temp_dir / f"{name}.zip"
            extract_dir = temp_dir / f"{name}-unzipped"
            print(f"[FETCH] Downloading {url}...")
            urllib.request.urlretrieve(url, zip_path)
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)
            skill_folder = extract_dir / entry.get("extractDirName", name)
            if not skill_folder.is_dir():
                skill_folder = extract_dir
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
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent
    manifest = json.loads((repo_root / "skills.manifest.json").read_text(encoding="utf-8"))
    agents_md = repo_root / "AGENTS.md"
    mcp_tpl = repo_root / "mcp.template.json"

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
        if not args.dry_run:
            target_dir.mkdir(parents=True, exist_ok=True)
        target_roots = [target_dir / ".agents" / "skills"]

        for src, dst in [
            (agents_md, target_dir / "AGENTS.md"),
            (agents_md, target_dir / "CLAUDE.md"),
            (mcp_tpl, target_dir / ".mcp.template.json"),
        ]:
            if args.dry_run:
                print(f"[DRY-RUN] COPY {src.name} -> {dst}")
            else:
                shutil.copy2(src, dst)
                print(f"[OK] Copied  {dst}")

    staged_skills = []
    for entry in manifest.get("skills", []):
        if entry.get("sourceType") == "local":
            staged_skills.append((entry["name"], repo_root / entry["path"], args.link))

    temp_ctx = tempfile.TemporaryDirectory(prefix="fabloom-")
    try:
        if args.include_external:
            staged_skills.extend(stage_external_skills(manifest, Path(temp_ctx.name), args.dry_run))

        for root in target_roots:
            for name, src_path, allow_link in staged_skills:
                install_skill_folder(src_path, name, root, allow_link, args.dry_run)
    finally:
        temp_ctx.cleanup()

    print("\nDone. Run 'fabloom doctor' (or 'python3 hw.py doctor') to verify local tools.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
