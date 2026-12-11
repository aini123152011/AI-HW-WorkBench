#!/usr/bin/env python3
"""
Cross-platform initializer for a standardized 6-directory AI hardware product workspace.
Uses Python standard library only.

Example:
  python init_hw_project.py ./my_ldo_v1 --name "My LDO Module" --embed-skill
"""

import argparse
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize a standardized 6-directory hardware project.")
    parser.add_argument("project_path", help="Destination project directory")
    parser.add_argument("--name", default="", help="Human-readable project name (defaults to directory name)")
    parser.add_argument("--embed-skill", action="store_true", help="Embed AGENTS.md, CLAUDE.md, .mcp.template.json, and hw-product-flow into the project")
    args = parser.parse_args()

    project_dir = Path(args.project_path).resolve()
    project_name = args.name.strip() or project_dir.name

    skill_dir = Path(__file__).resolve().parent.parent
    tpl_spec = skill_dir / "templates" / "spec.template.md"
    tpl_audit = skill_dir / "templates" / "audit_report.template.md"

    project_dir.mkdir(parents=True, exist_ok=True)
    for sub in ("datasheets", "eda", "sim", "audit", "production"):
        (project_dir / sub).mkdir(exist_ok=True)

    spec_out = project_dir / "spec.md"
    if not spec_out.exists() and tpl_spec.is_file():
        spec_out.write_text(
            tpl_spec.read_text(encoding="utf-8").replace("<Project Name>", project_name),
            encoding="utf-8",
        )

    audit_out = project_dir / "audit" / "audit_report_template.md"
    if not audit_out.exists() and tpl_audit.is_file():
        audit_out.write_text(
            tpl_audit.read_text(encoding="utf-8").replace("<Project Name>", project_name),
            encoding="utf-8",
        )

    if args.embed_skill:
        repo_root = skill_dir.parent.parent
        installer = repo_root / "install.py"
        if installer.is_file():
            subprocess.run(
                [sys.executable, str(installer), "--mode", "project", "--target", str(project_dir)],
                check=True,
            )

    print(f"[OK] Initialized hardware project '{project_name}' at: {project_dir}")
    print("     Structure: spec.md, datasheets/, eda/, sim/, audit/, production/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
