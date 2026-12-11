#!/usr/bin/env python3
"""
Cross-platform (Windows / macOS / Linux) environment readiness checker for ai-hw-workbench.
Uses Python standard library only; zero hardcoded paths.
"""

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


def check_python_pillow() -> None:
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
                [py, "-c", "import PIL; print('PIL_OK')"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0 and "PIL_OK" in res.stdout:
                print(f"[OK]   {'Python + Pillow':<18} -> {py} (Pillow available)")
                return
        except Exception:
            pass

    print(f"[MISS] {'Python + Pillow':<18} -> Pillow not found (run 'pip install pillow' or set HW_PYTHON)")


def main() -> int:
    print("=== ai-hw-workbench Environment Readiness Check ===")
    check_tool("Git", ["git"], "Required for --include-external git skills")
    check_tool("Node.js", ["node"], "Required for MCP servers & easyeda-api bridge")
    check_tool("npx", ["npx"], "Required for @jlcpcb/mcp")
    check_tool("Ngspice", ["ngspice_con", "ngspice"], "Optional: pre-fab circuit simulation (add to PATH or set NGSPICE_PATH)", env_var="NGSPICE_PATH")
    check_tool("KiCad CLI", ["kicad-cli"], "Optional: KiCad workflow (add KiCad bin dir to PATH)")
    check_tool("EasyEDA CLI", ["easyeda"], "Optional: EasyEDA Pro workflow (add to PATH or set EASYEDA_AGENT_EXE)", env_var="EASYEDA_AGENT_EXE")
    check_python_pillow()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
