#!/usr/bin/env python3
"""
FabLoom — Unified cross-platform CLI entry point (`fabloom` / `fl` / `hw`).
- Run with no arguments (`fabloom` or `python3 hw.py`) for an interactive guided menu.
- Pass a subcommand (see `--help`) for automation.
Uses Python 3.9+ standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
PACKAGE_JSON = REPO_ROOT / "package.json"
SCRIPT_CHECK_ENV = REPO_ROOT / "scripts" / "check_env.py"
SCRIPT_VALIDATE = REPO_ROOT / "scripts" / "validate_contracts.py"
SCRIPT_CODEGEN = REPO_ROOT / "scripts" / "codegen_contracts.py"
SCRIPT_FABRICATION = REPO_ROOT / "scripts" / "fabrication.py"
SCRIPT_INSTALL = REPO_ROOT / "install.py"
SCRIPT_INIT = REPO_ROOT / "skills" / "hw-product-flow" / "scripts" / "init_hw_project.py"
SCRIPT_DAEMON = REPO_ROOT / "skills" / "hw-product-flow" / "scripts" / "start_easyeda_daemon.py"
SCRIPT_RENDER = REPO_ROOT / "skills" / "hw-product-flow" / "scripts" / "render_easyeda_pcb.py"


def _get_version() -> str:
    try:
        data = json.loads(PACKAGE_JSON.read_text(encoding="utf-8"))
        return str(data.get("version", "0.3.0"))
    except Exception:
        return "0.3.0"


def _find_python_with_module(module_name: str) -> str:
    candidates: list[str] = []
    hw_py = os.environ.get("HW_PYTHON", "")
    if hw_py and Path(hw_py).is_file():
        candidates.append(hw_py)
    candidates.append(sys.executable)

    for cmd in ("python3", "python", "py"):
        found = shutil.which(cmd)
        if found:
            candidates.append(found)

    kicad_cli = shutil.which("kicad-cli")
    if kicad_cli:
        kdir = Path(kicad_cli).parent
        for name in ("python3", "python", "python.exe"):
            p = kdir / name
            if p.is_file():
                candidates.append(str(p))

    seen: set[str] = set()
    for py in candidates:
        norm = os.path.normcase(os.path.abspath(py))
        if norm in seen or "windowsapps\\python" in norm:
            continue
        seen.add(norm)
        try:
            res = subprocess.run(
                [py, "-c", f"import {module_name}; print('MOD_OK')"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0 and "MOD_OK" in res.stdout:
                return py
        except Exception:
            pass
    return sys.executable


def _run_py(script: Path, extra_args: list[str], python_exe: str | None = None) -> int:
    exe = python_exe or sys.executable
    res = subprocess.run([exe, str(script), *extra_args])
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
    mcp_cfg = json.loads((REPO_ROOT / "mcp.template.json").read_text(encoding="utf-8"))
    kicad_cli = shutil.which("kicad-cli")
    if kicad_cli:
        mcp_cfg["mcpServers"]["kicad"]["env"]["KICAD_PATH"] = str(Path(kicad_cli).parent)
    print("\n--- Suggested MCP config (merge into your AI client) ---")
    print(json.dumps(mcp_cfg, indent=2, ensure_ascii=False))


def _scaffold_project(
    proj_path: str,
    proj_name: str,
    embed: bool,
    include_external: bool = False,
    force: bool = False,
) -> int:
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
    if include_external:
        cmd.append("--include-external")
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


def wizard_contracts() -> int:
    print("\n=== FabLoom: Validate & Sync Contracts ===")
    default_dir = "." if not _is_inside_repo(Path.cwd()) else "../my_product_v1"
    proj_path = _prompt("Project path", default_dir)
    strict = _prompt_yn("Strict Gate-1 freeze mode (fail on unfilled <...> placeholders)?", False)
    v_cmd = [proj_path] + (["--strict"] if strict else [])
    rc = _run_py(SCRIPT_VALIDATE, v_cmd)
    if rc == 0 and _prompt_yn("Regenerate firmware BSP & enclosure CAD parameters (codegen)?", True):
        rc = _run_py(SCRIPT_CODEGEN, [proj_path])
    return rc


def interactive_menu() -> int:
    ver = _get_version()
    while True:
        print("\n==========================================")
        print(f"  FabLoom v{ver}  (Full-Stack Hardware CLI)")
        print("==========================================")
        print("  [1] Environment check (doctor)")
        print("  [2] Install skills & MCP guide (install)")
        print("  [3] Initialize / create hardware project (init / new)")
        print("  [4] Validate & sync project contracts (validate / codegen)")
        print("  [5] Start / check EasyEDA daemon (daemon)")
        print("  [0] Exit")
        try:
            choice = input("\nSelect an option [0-5]: ").strip()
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
            wizard_contracts()
        elif choice == "5":
            _run_py(SCRIPT_DAEMON, [])
        elif choice == "0":
            return 0
        else:
            print("Invalid choice. Please enter 0-5.")


def main() -> int:
    if "PYTHONIOENCODING" not in os.environ:
        # Piped CLI output and child processes use the same encoding on Windows and Unix.
        os.environ["PYTHONIOENCODING"] = "utf-8"
        for stream in (sys.stdout, sys.stderr):
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8")
    if len(sys.argv) == 1:
        return interactive_menu()

    parser = argparse.ArgumentParser(
        prog="fabloom",
        description="FabLoom — Cross-platform CLI for full-stack AI hardware products. Run with no args for interactive menu.",
    )
    parser.add_argument("-V", "--version", action="version", version=f"fabloom {_get_version()}")
    sub = parser.add_subparsers(dest="command")

    p_init = sub.add_parser("init", help="Initialize current directory (or target dir) as a FabLoom product project")
    p_init.add_argument("project_path", nargs="?", default=".", help="Target directory (default: current directory '.')")
    p_init.add_argument("--name", default="", help="Project name (defaults to folder name)")
    p_init.add_argument("--no-embed", action="store_true", help="Do not copy AGENTS.md / CLAUDE.md / 4 skills into the project")
    p_init.add_argument("--include-external", action="store_true", help="Also embed upstream external skills")
    p_init.add_argument("--force", action="store_true", help="Allow initializing even inside the FabLoom repo")

    p_new = sub.add_parser("new", help="Create a new full-stack hardware product project at <project_path>")
    p_new.add_argument("project_path", help="Destination project directory (e.g. ../my_product_v1)")
    p_new.add_argument("--name", default="", help="Project name (defaults to folder name)")
    p_new.add_argument("--embed-skill", action="store_true", help="Embed AGENTS.md, CLAUDE.md, and all 4 FabLoom skills")
    p_new.add_argument("--include-external", action="store_true", help="Also embed upstream external skills when --embed-skill is set")
    p_new.add_argument("--force", action="store_true", help="Allow creating even inside the FabLoom repo")

    p_val = sub.add_parser("validate", help="Validate spec.md + contracts/ (pinmap, mechanical, protocol) consistency")
    p_val.add_argument("project_path", nargs="?", default=".", help="Target project directory (default: '.')")
    p_val.add_argument("--strict", action="store_true", help="Fail on warnings & unfilled <...> placeholders (Gate-1 freeze)")
    p_val.add_argument("--json", action="store_true", help="Output machine-readable JSON summary")

    p_gen = sub.add_parser(
        "codegen",
        aliases=["sync"],
        help="Generate firmware BSP pin headers and enclosure CAD constants from contracts/",
    )
    p_gen.add_argument("project_path", nargs="?", default=".", help="Target project directory (default: '.')")
    p_gen.add_argument("--check", action="store_true", help="Verify generated files are in sync without modifying disk")
    p_gen.add_argument("--python-bsp", action="store_true", help="Also generate firmware/bsp/board_pins.py")

    p_capture = sub.add_parser("capture", help="Capture a versioned KiCad fabrication evidence set")
    p_capture.add_argument("project_path", nargs="?", default=".")
    p_capture.add_argument("--board", required=True, help="Project-relative path to the .kicad_pcb")

    p_verify = sub.add_parser("verify", help="Check a captured fabrication handoff without updating it")
    p_verify.add_argument("project_path", nargs="?", default=".")
    p_verify.add_argument("--stage", choices=["fabrication"], default="fabrication")
    p_verify.add_argument("--json", action="store_true", help="Return per-check status and measurements")

    p_doctor = sub.add_parser("doctor", help="Check local environment tools (Git, Node, Ngspice, KiCad, EasyEDA, CAD, Firmware)")
    p_doctor.add_argument("--workflow", choices=("contracts", "fabrication", "render", "enclosure"),
                          help="Check prerequisites for one workflow and return 1 when they are missing")

    p_inst = sub.add_parser("install", help="Install FabLoom skills (and optional external skills)")
    p_inst.add_argument("--mode", choices=["global", "project"], default="global")
    p_inst.add_argument("--target", default="")
    p_inst.add_argument("--include-external", action="store_true")
    p_inst.add_argument("--link", action="store_true")
    p_inst.add_argument("--dry-run", action="store_true")
    p_inst.add_argument("--update", action="store_true", help="Update project templates against their recorded installation digests")

    p_daemon = sub.add_parser("daemon", help="Ensure easyeda daemon is running and check live health")
    p_daemon.add_argument("--exe", default="", help="Explicit path to easyeda CLI binary")
    p_daemon.add_argument("--port", type=int, default=60832)

    p_render = sub.add_parser("render", help="Render EasyEDA PCB dump + silkscreen JSON to PNG and audit red-line overlaps")
    p_render.add_argument("dump_json")
    p_render.add_argument("silk_json")
    p_render.add_argument("out_png")
    p_render.add_argument("--scale", type=float, default=1.4)
    p_render.add_argument("--report-json", default="", help="Optional path to save JSON overlap audit report")
    p_render.add_argument("--strict", action="store_true", help="Exit 1 for overlaps or 2 for incomplete audit data")

    args = parser.parse_args()

    if args.command == "init":
        return _scaffold_project(
            args.project_path,
            args.name,
            embed=(not args.no_embed),
            include_external=args.include_external,
            force=args.force,
        )
    if args.command == "new":
        return _scaffold_project(
            args.project_path,
            args.name,
            embed=args.embed_skill,
            include_external=args.include_external,
            force=args.force,
        )
    if args.command == "validate":
        cmd = [args.project_path]
        if args.strict:
            cmd.append("--strict")
        if args.json:
            cmd.append("--json")
        return _run_py(SCRIPT_VALIDATE, cmd)
    if args.command in ("codegen", "sync"):
        cmd = [args.project_path]
        if args.check:
            cmd.append("--check")
        if args.python_bsp:
            cmd.append("--python-bsp")
        return _run_py(SCRIPT_CODEGEN, cmd)
    if args.command == "doctor":
        cmd = ["--workflow", args.workflow] if args.workflow else []
        python_exe = _find_python_with_module("PIL") if args.workflow == "render" else None
        return _run_py(SCRIPT_CHECK_ENV, cmd, python_exe=python_exe)
    if args.command == "capture":
        return _run_py(SCRIPT_FABRICATION, ["capture", args.project_path, "--board", args.board])
    if args.command == "verify":
        return _run_py(SCRIPT_FABRICATION, ["verify", args.project_path] + (["--json"] if args.json else []))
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
        if args.update:
            cmd.append("--update")
        return _run_py(SCRIPT_INSTALL, cmd)
    if args.command == "daemon":
        cmd = ["--port", str(args.port)]
        if args.exe:
            cmd += ["--exe", args.exe]
        return _run_py(SCRIPT_DAEMON, cmd)
    if args.command == "render":
        cmd = [args.dump_json, args.silk_json, args.out_png, "--scale", str(args.scale)]
        if args.report_json:
            cmd += ["--report-json", args.report_json]
        if args.strict:
            cmd.append("--strict")
        pil_python = _find_python_with_module("PIL")
        return _run_py(SCRIPT_RENDER, cmd, python_exe=pil_python)

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
