#!/usr/bin/env python3
"""
Cross-platform initializer for a full-stack FabLoom hardware product workspace:
  spec.md, contracts/ (pinmap/mechanical/protocol), datasheets/, hardware/ (eda+sim),
  enclosure/, firmware/ (bsp/drivers/app/bringup), software/ (protocol/transport/mock/app/tests),
  audit/ (+lessons.md), production/

Uses Python 3.9+ standard library only.
Example:
  fabloom init
  python3 init_hw_project.py ./my_product_v1 --name "My Smart Sensor" --embed-skill
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

PROJECT_GITIGNORE = """# OS & Editor
.DS_Store
Thumbs.db
.vscode/
.idea/

# Python / Node / Build outputs
__pycache__/
*.py[cod]
.venv/
node_modules/
dist/
build/

# EDA Temporary & Lock files (KiCad / EasyEDA / Ngspice)
*-backups/
fp-info-cache
*.lck
*~
*.bak
*.raw

# Embedded Firmware Build Caches
.pio/
managed_components/
sdkconfig.old
"""


def _require_local_destination(project: Path, dst: Path) -> None:
    resolved = dst.resolve()
    if not resolved.is_relative_to(project):
        raise ValueError(f"Cannot create {dst.relative_to(project)} outside the project (resolves to {resolved})")


def _write_missing_text(project: Path, dst: Path, content: str) -> None:
    if os.path.lexists(dst):
        return
    _require_local_destination(project, dst)
    try:
        with dst.open("x", encoding="utf-8") as stream:
            stream.write(content)
    except FileExistsError:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize a full-stack FabLoom hardware product workspace.")
    parser.add_argument("project_path", help="Destination project directory")
    parser.add_argument("--name", default="", help="Human-readable project name (defaults to directory name)")
    parser.add_argument(
        "--embed-skill",
        action="store_true",
        help="Embed AGENTS.md, CLAUDE.md, .mcp.template.json, and all 4 FabLoom skills into the project",
    )
    parser.add_argument(
        "--include-external",
        action="store_true",
        help="When combined with --embed-skill, also fetch and embed upstream external skills",
    )
    args = parser.parse_args()

    project_dir = Path(args.project_path).resolve()
    project_name = args.name.strip() or project_dir.name

    skill_dir = Path(__file__).resolve().parent.parent
    repo_root = skill_dir.parent.parent
    tpl_dir = skill_dir / "templates"

    directories = (
        "contracts",
        "datasheets",
        "hardware/eda",
        "hardware/sim",
        "enclosure",
        "firmware/bsp",
        "firmware/drivers",
        "firmware/app",
        "firmware/bringup",
        "software/protocol",
        "software/transport",
        "software/mock",
        "software/app",
        "software/tests",
        "audit",
        "production",
    )
    templates = (
        ("spec.template.md", "spec.md"),
        ("pinmap.template.json", "contracts/pinmap.json"),
        ("mechanical.template.json", "contracts/mechanical.json"),
        ("protocol.template.md", "contracts/protocol.md"),
        ("audit_report.template.md", "audit/audit_report_template.md"),
        ("lessons.template.md", "audit/lessons.md"),
    )
    try:
        project_dir.mkdir(parents=True, exist_ok=True)
        for sub in directories:
            directory = project_dir / sub
            if not directory.is_dir():
                _require_local_destination(project_dir, directory)
                directory.mkdir(parents=True, exist_ok=True)
        _write_missing_text(project_dir, project_dir / ".gitignore", PROJECT_GITIGNORE)
        for name, destination in templates:
            template = tpl_dir / name
            if template.is_file():
                content = template.read_text(encoding="utf-8").replace("<Project Name>", project_name)
                _write_missing_text(project_dir, project_dir / destination, content)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    # Generate initial contract-derived BSP & mechanical parameter headers
    codegen_script = repo_root / "scripts" / "codegen_contracts.py"
    if codegen_script.is_file():
        result = subprocess.run([sys.executable, str(codegen_script), str(project_dir), "--missing-only"])
        if result.returncode:
            return result.returncode

    if args.embed_skill:
        installer = repo_root / "install.py"
        if installer.is_file():
            inst_cmd = [sys.executable, str(installer), "--mode", "project", "--target", str(project_dir)]
            if args.include_external:
                inst_cmd.append("--include-external")
            result = subprocess.run(inst_cmd)
            if result.returncode:
                return result.returncode

    print(f"[OK] Initialized full-stack hardware project '{project_name}' at: {project_dir}")
    print("     Structure: spec.md, contracts/, datasheets/, hardware/(eda,sim), enclosure/, firmware/, software/, audit/, production/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
