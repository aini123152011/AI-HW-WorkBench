#!/usr/bin/env python3
"""
Cross-platform (Windows / macOS / Linux) environment readiness checker for FabLoom.
Uses Python standard library only; zero hardcoded paths.
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
from pathlib import Path


def check_tool(label: str, commands: list[str], hint: str, env_var: str = "") -> str | None:
    if env_var:
        val = os.environ.get(env_var, "")
        if val and Path(val).is_file():
            print(f"[OK]   {label:<18} -> {val} (via {env_var})")
            return val
    for cmd in commands:
        found = shutil.which(cmd)
        if found:
            print(f"[OK]   {label:<18} -> {found}")
            return found
    print(f"[MISS] {label:<18} -> not found ({hint})")
    return None


def check_python_module(label: str, module_name: str, hint: str, probe: str = "", timeout: int = 5) -> bool:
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

    seen = set()
    for py in candidates:
        norm = os.path.normcase(os.path.abspath(py))
        if norm in seen or "windowsapps\\python" in norm:
            continue
        seen.add(norm)
        try:
            res = subprocess.run(
                [py, "-c", f"{probe or 'import ' + module_name}\nprint('MOD_OK')"],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            if res.returncode == 0 and "MOD_OK" in res.stdout:
                print(f"[OK]   {label:<18} -> {py} ({module_name} available)")
                return True
        except (OSError, subprocess.SubprocessError, UnicodeError):
            continue

    if hint:
        print(f"[MISS] {label:<18} -> {hint}")
    return False


def tool_version(exe: str, flag: str) -> str:
    result = subprocess.run([exe, flag], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, errors="replace", timeout=10, check=True)
    return result.stdout.strip()


def workflow_ready(workflow: str) -> bool:
    print(f"=== FabLoom Environment Readiness Check ({workflow}) ===")
    if sys.version_info < (3, 9):
        print(f"[MISS] Python 3.9+ -> found {sys.version.split()[0]} at {sys.executable}")
        return False
    print(f"[OK]   Python {sys.version.split()[0]} -> {sys.executable}")
    if workflow == "contracts":
        return True
    if workflow == "fabrication":
        cli = shutil.which("kicad-cli")
        if not cli:
            print("[MISS] KiCad 10 -> add the KiCad 10 bin directory to PATH for capture")
            return False
        try:
            version = tool_version(cli, "version")
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"[MISS] KiCad 10 -> could not read version from {cli} ({exc})")
            return False
        if not version.startswith("10."):
            print(f"[MISS] KiCad 10 -> {cli} reports {version!r}. Capture requires KiCad 10.x")
            return False
        print(f"[OK]   KiCad {version} -> {cli}")
        return True
    if workflow == "render":
        # The dispatcher runs this check under the same interpreter as the renderer.
        try:
            from PIL import Image, ImageDraw, ImageFont

            canvas = Image.new("RGB", (16, 16))
            ImageDraw.Draw(canvas).text((0, 0), "A", font=ImageFont.load_default())
            canvas.save(io.BytesIO(), format="PNG")
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            print(f"[MISS] Pillow -> {exc}. Install Pillow for this interpreter or set HW_PYTHON")
            return False
        print("[OK]   Pillow -> text drawing and PNG encoding available")
        return True
    if workflow == "enclosure":
        for command in ("openscad", "freecadcmd", "FreeCADCmd"):
            exe = shutil.which(command)
            if not exe:
                continue
            try:
                version = tool_version(exe, "--version")
            except (OSError, subprocess.SubprocessError) as exc:
                print(f"[MISS] {command} -> {exe} failed its version check ({exc})")
                continue
            print(f"[OK]   Enclosure CAD -> {exe} {version}")
            return True
        if check_python_module("CadQuery", "cadquery", "", "from cadquery import Workplane", timeout=20):
            return True
        if check_python_module("FreeCAD", "FreeCAD", "", "from FreeCAD import Vector\nimport Part", timeout=20):
            return True
        print("[MISS] Enclosure CAD -> install OpenSCAD, FreeCAD or CadQuery, or set HW_PYTHON to a CAD interpreter")
        return False
    raise ValueError(f"Unknown workflow {workflow!r}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Check local FabLoom runtime dependencies")
    parser.add_argument("--workflow", choices=("contracts", "fabrication", "render", "enclosure"),
                        help="Check only the selected workflow and return 1 when its prerequisites are missing")
    args = parser.parse_args()
    if args.workflow:
        ready = workflow_ready(args.workflow)
        print(f"[{'READY' if ready else 'MISSING'}] {args.workflow}")
        return 0 if ready else 1
    print("=== FabLoom Environment Readiness Check ===")
    print("\n-- Core Runtime --")
    check_tool("Git", ["git"], "Required for --include-external git skills")
    check_tool("Node.js", ["node"], "Required for MCP servers & easyeda-api bridge")
    check_tool("npx", ["npx"], "Required for @jlcpcb/mcp")
    check_python_module("Python + Pillow", "PIL", "Pillow not found (run 'pip install pillow' or set HW_PYTHON)")

    print("\n-- Hardware EDA & Simulation (Optional by workflow) --")
    check_tool("KiCad CLI", ["kicad-cli"], "Optional: KiCad workflow (add KiCad bin dir to PATH)")
    check_tool("EasyEDA CLI", ["easyeda"], "Optional: EasyEDA Pro workflow (add to PATH or set EASYEDA_AGENT_EXE)", env_var="EASYEDA_AGENT_EXE")
    check_tool("Ngspice", ["ngspice_con", "ngspice"], "Optional: pre-fab circuit simulation (add to PATH or set NGSPICE_PATH)", env_var="NGSPICE_PATH")

    print("\n-- Enclosure CAD & Embedded Firmware (Optional by product) --")
    check_tool("Enclosure CAD", ["openscad", "freecadcmd", "FreeCADCmd"], "Optional: OpenSCAD / FreeCAD (or install Python cadquery)")
    check_python_module("CadQuery", "cadquery", "Optional: Python parametric CAD (pip install cadquery)")
    check_tool("Firmware CLI", ["pio", "platformio", "idf.py", "arduino-cli", "arm-none-eabi-gcc"], "Optional: PlatformIO / ESP-IDF / Arduino CLI / ARM GCC")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
