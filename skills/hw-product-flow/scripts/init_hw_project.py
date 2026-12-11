#!/usr/bin/env python3
"""
Cross-platform initializer for a full-stack hardware product workspace:
  spec.md, contracts/ (pinmap/mechanical/protocol), datasheets/, hardware/ (eda+sim),
  enclosure/, firmware/, software/, audit/ (+lessons.md), production/

Uses Python standard library only.
Example:
  python3 init_hw_project.py ./my_product_v1 --name "My Smart Sensor" --embed-skill
"""

import argparse
import subprocess
import sys
from pathlib import Path


def _write_from_template(tpl: Path, dst: Path, project_name: str) -> None:
    if not dst.exists() and tpl.is_file():
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(
            tpl.read_text(encoding="utf-8").replace("<Project Name>", project_name),
            encoding="utf-8",
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize a full-stack hardware product workspace.")
    parser.add_argument("project_path", help="Destination project directory")
    parser.add_argument("--name", default="", help="Human-readable project name (defaults to directory name)")
    parser.add_argument(
        "--embed-skill",
        action="store_true",
        help="Embed AGENTS.md, CLAUDE.md, .mcp.template.json, and all 4 workbench skills into the project",
    )
    args = parser.parse_args()

    project_dir = Path(args.project_path).resolve()
    project_name = args.name.strip() or project_dir.name

    skill_dir = Path(__file__).resolve().parent.parent
    tpl_dir = skill_dir / "templates"

    project_dir.mkdir(parents=True, exist_ok=True)
    for sub in (
        "contracts",
        "datasheets",
        "hardware/eda",
        "hardware/sim",
        "enclosure",
        "firmware",
        "software",
        "audit",
        "production",
    ):
        (project_dir / sub).mkdir(parents=True, exist_ok=True)

    _write_from_template(tpl_dir / "spec.template.md", project_dir / "spec.md", project_name)
    _write_from_template(tpl_dir / "pinmap.template.json", project_dir / "contracts" / "pinmap.json", project_name)
    _write_from_template(tpl_dir / "mechanical.template.json", project_dir / "contracts" / "mechanical.json", project_name)
    _write_from_template(tpl_dir / "protocol.template.md", project_dir / "contracts" / "protocol.md", project_name)
    _write_from_template(tpl_dir / "audit_report.template.md", project_dir / "audit" / "audit_report_template.md", project_name)
    _write_from_template(tpl_dir / "lessons.template.md", project_dir / "audit" / "lessons.md", project_name)

    if args.embed_skill:
        repo_root = skill_dir.parent.parent
        installer = repo_root / "install.py"
        if installer.is_file():
            subprocess.run(
                [sys.executable, str(installer), "--mode", "project", "--target", str(project_dir)],
                check=True,
            )

    print(f"[OK] Initialized full-stack hardware project '{project_name}' at: {project_dir}")
    print("     Structure: spec.md, contracts/, datasheets/, hardware/(eda,sim), enclosure/, firmware/, software/, audit/, production/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
