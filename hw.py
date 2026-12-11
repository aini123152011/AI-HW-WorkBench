#!/usr/bin/env python3
"""
FabLoom — Unified cross-platform CLI entry point (`fabloom` / `fl` / `hw`).
- Run with no arguments (`fabloom` or `python3 hw.py`) for an interactive guided menu.
- Pass a subcommand (`init`, `new`, `doctor`, `install`, `daemon`, `render`) for non-interactive automation.
Uses Python 3 standard library only.
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
SCRIPT_CHECK_ENV = REPO_ROOT / "scripts" / "check_env.py"
SCRIPT_INSTALL = REPO_ROOT / "install.py"
SCRIPT_INIT = REPO_ROOT / "skills" / "hw-product-flow" / "scripts" / "init_hw_project.py"
SCRIPT_DAEMON = REPO_ROOT / "skills" / "hw-product-flow" / "scripts" / "start_easyeda_daemon.py"
SCRIPT_RENDER = REPO_ROOT / "skills" / "hw-product-flow" / "scripts" / "render_easyeda_pcb.py"


def _run_py(script: Path, extra_args: list[str]) -> int:
    res = subprocess.run([sys.executable, str(script), *extra_args])
    return res.returncode


def _is_inside_repo(target: Path) -> bool:
    try:
        target.resolve().relative_to(REPO_ROOT.resolve())
        return True
    except ValueError:
        return False


def _prompt(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        val = input(f"{label}{suffix}: ").strip()
    except EOFError:
        return default
    return val if val else default


def _prompt_yn(label: str, default: bool = True) -> bool:
    hint = "Y/n" if default else "y/N"
    try:
        val = input(f"{label} ({hint}): ").strip().lower()
    except EOFError:
        return default
    if not val:
        return default
    return val in ("y", "yes", "1", "true")


def _print_mcp_hint() -> None:
    kicad_cli = shutil.which("kicad-cli")
    kicad_bin = str(Path(kicad_cli).parent) if kicad_cli else "<PATH_TO_KICAD_BIN_DIR>"
    mcp_cfg = {
        "mcpServers": {
            "jlcpcb": {
                "command": "npx",
                "args": ["-y", "@jlcpcb/mcp@latest"],
            },
            "kicad": {
                "command": "node",
                "args": ["<PATH_TO_KICAD_MCP_SERVER>/dist/index.js"],
                "env": {"KICAD_PATH": kicad_bin},
            },
        }
    }
    print("\n--- Suggested MCP config (merge into your AI client) ---")
    print(json.dumps(mcp_cfg, indent=2, ensure_ascii=False))


def _scaffold_project(proj_path: str, proj_name: str, embed: bool, force: bool = False) -> int:
    resolved = Path(proj_path).resolve()
    if _is_inside_repo(resolved) and not force:
        print(
            f"[WARN] Target '{resolved}' is inside the FabLoom package/repo directory.\n"
            "       Create product projects outside FabLoom (e.g. `mkdir ../my_product && cd ../my_product && fabloom init`),\n"
            "       or pass --force to override.",
            file=sys.stderr,
        )
        return 1

    cmd = [str(resolved)]
    if proj_name:
        cmd += ["--name", proj_name]
    if embed:
        cmd.append("--embed-skill")
    rc = _run_py(SCRIPT_INIT, cmd)
    if rc == 0:
        print(f"\nNext: Open '{resolved}' in your AI Agent (no need to open the FabLoom repo).")
    return rc


def wizard_install() -> int:
    print("\n=== FabLoom: Install Skills Wizard ===")
    mode_choice = _prompt("Install mode: [1] Global (all AI agents)  [2] Embed into a project", "1")
    mode = "project" if mode_choice == "2" else "global"

    cmd = ["--mode", mode]
    if mode == "project":
        target = _prompt("Target project directory (e.g. ../my_product_v1)")
        if not target:
            print("Cancelled: project directory is required.")
            return 1
        cmd += ["--target", target]

    include_ext = _prompt_yn("Also fetch external skills (pcb-layout-design, kicad-happy, easyeda-api)?", True)
    if include_ext:
        cmd.append("--include-external")

    use_link = _prompt_yn("Use symlink/junction for local FabLoom skills?", False)
    if use_link:
        cmd.append("--link")

    dry_run = _prompt_yn("Preview with --dry-run first?", False)
    if dry_run:
        cmd.append("--dry-run")

    rc = _run_py(SCRIPT_INSTALL, cmd)
    if rc == 0 and _prompt_yn("Print suggested MCP config JSON?", True):
        _print_mcp_hint()
    return rc


def wizard_new_project() -> int:
    print("\n=== FabLoom: Create / Initialize Hardware Project ===")
    default_dir = "." if not _is_inside_repo(Path.cwd()) else "../my_product_v1"
    proj_path = _prompt("Project path", default_dir)
    if not proj_path:
        print("Cancelled: project path is required.")
        return 1
    default_name = Path(proj_path).resolve().name
    proj_name = _prompt("Project name", default_name)
    embed = _prompt_yn("Embed AGENTS.md, CLAUDE.md, .mcp.template.json & all 4 FabLoom skills into project?", True)
    return _scaffold_project(proj_path, proj_name, embed)


def interactive_menu() -> int:
    while True:
        print("\n==========================================")
        print("  FabLoom  (Full-Stack Hardware CLI)")
        print("==========================================")
        print("  [1] Environment check (doctor)")
        print("  [2] Install skills & MCP guide (install)")
        print("  [3] Initialize / create hardware project (init / new)")
        print("  [4] Start / check EasyEDA daemon (daemon)")
        print("  [0] Exit")
        try:
            choice = input("\nSelect an option [0-4]: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        if choice == "1":
            _run_py(SCRIPT_CHECK_ENV, [])
        elif choice == "2":
            wizard_install()
        elif choice == "3":
            wizard_new_project()
        elif choice == "4":
            _run_py(SCRIPT_DAEMON, [])
        elif choice == "0":
            return 0
        else:
            print("Invalid choice. Please enter 0-4.")


def main() -> int:
    if len(sys.argv) == 1:
        return interactive_menu()

    parser = argparse.ArgumentParser(
        prog="fabloom",
        description="FabLoom — Cross-platform CLI for full-stack AI hardware products. Run with no args for interactive menu.",
    )
    sub = parser.add_subparsers(dest="command")

    p_init = sub.add_parser("init", help="Initialize current directory (or target dir) as a FabLoom product project")
    p_init.add_argument("project_path", nargs="?", default=".", help="Target directory (default: current directory '.')")
    p_init.add_argument("--name", default="", help="Project name (defaults to folder name)")
    p_init.add_argument("--no-embed", action="store_true", help="Do not copy AGENTS.md / CLAUDE.md / 4 skills into the project")
    p_init.add_argument("--force", action="store_true", help="Allow initializing even inside the FabLoom repo")

    p_new = sub.add_parser("new", help="Create a new full-stack hardware product project at <project_path>")
    p_new.add_argument("project_path", help="Destination project directory (e.g. ../my_product_v1)")
    p_new.add_argument("--name", default="", help="Project name (defaults to folder name)")
    p_new.add_argument("--embed-skill", action="store_true", help="Embed AGENTS.md, CLAUDE.md, and all 4 FabLoom skills")
    p_new.add_argument("--force", action="store_true", help="Allow creating even inside the FabLoom repo")

    sub.add_parser("doctor", help="Check local environment tools (Git, Node, Ngspice, KiCad, EasyEDA, CAD, Firmware)")

    p_inst = sub.add_parser("install", help="Install FabLoom skills (and optional external skills)")
    p_inst.add_argument("--mode", choices=["global", "project"], default="global")
    p_inst.add_argument("--target", default="")
    p_inst.add_argument("--include-external", action="store_true")
    p_inst.add_argument("--link", action="store_true")
    p_inst.add_argument("--dry-run", action="store_true")

    p_daemon = sub.add_parser("daemon", help="Ensure easyeda daemon is running and check live health")
    p_daemon.add_argument("--exe", default="", help="Explicit path to easyeda CLI binary")
    p_daemon.add_argument("--port", type=int, default=60832)

    p_render = sub.add_parser("render", help="Render EasyEDA PCB dump + silkscreen JSON to PNG")
    p_render.add_argument("dump_json")
    p_render.add_argument("silk_json")
    p_render.add_argument("out_png")
    p_render.add_argument("--scale", type=float, default=1.4)

    args = parser.parse_args()

    if args.command == "init":
        return _scaffold_project(args.project_path, args.name, embed=(not args.no_embed), force=args.force)
    if args.command == "new":
        return _scaffold_project(args.project_path, args.name, embed=args.embed_skill, force=args.force)
    if args.command == "doctor":
        return _run_py(SCRIPT_CHECK_ENV, [])
    if args.command == "install":
        cmd = ["--mode", args.mode]
        if args.target:
            cmd += ["--target", args.target]
        if args.include_external:
            cmd.append("--include-external")
        if args.link:
            cmd.append("--link")
        if args.dry_run:
            cmd.append("--dry-run")
        return _run_py(SCRIPT_INSTALL, cmd)
    if args.command == "daemon":
        cmd = ["--port", str(args.port)]
        if args.exe:
            cmd += ["--exe", args.exe]
        return _run_py(SCRIPT_DAEMON, cmd)
    if args.command == "render":
        return _run_py(SCRIPT_RENDER, [args.dump_json, args.silk_json, args.out_png, "--scale", str(args.scale)])

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
