#!/usr/bin/env python3
"""
Cross-platform (Windows / macOS / Linux) helper to ensure the local easyeda-agent daemon
is running and verify live EasyEDA Pro connectivity. Zero hardcoded paths.

Example:
  python start_easyeda_daemon.py
  python start_easyeda_daemon.py --exe /path/to/easyeda
"""

import argparse
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path


def resolve_easyeda_exe(explicit: str) -> str | None:
    if explicit and Path(explicit).is_file():
        return explicit
    env_exe = os.environ.get("EASYEDA_AGENT_EXE", "")
    if env_exe and Path(env_exe).is_file():
        return env_exe
    for name in ("easyeda", "easyeda.exe"):
        found = shutil.which(name)
        if found:
            return found

    home = Path.home()
    candidates = [
        home / ".easyeda-agent" / "easyeda.exe",
        home / ".easyeda-agent" / "easyeda",
        home / ".local" / "bin" / "easyeda",
    ]
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        candidates.append(Path(local_app) / "easyeda-agent" / "easyeda.exe")

    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def is_port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Start easyeda daemon if needed and run health check.")
    parser.add_argument("--exe", default="", help="Explicit path to easyeda CLI binary")
    parser.add_argument("--port", type=int, default=60832, help="Daemon TCP port (default: 60832)")
    args = parser.parse_args()

    exe = resolve_easyeda_exe(args.exe)
    if not exe:
        print(
            "ERROR: easyeda CLI not found. Add it to PATH, set EASYEDA_AGENT_EXE, or pass --exe <path>.",
            file=sys.stderr,
        )
        return 1

    if is_port_open("127.0.0.1", args.port):
        print(f"[OK] easyeda daemon already listening on 127.0.0.1:{args.port}")
    else:
        print(f"[INFO] Starting easyeda daemon in background ({exe})...")
        kwargs = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "stdin": subprocess.DEVNULL,
        }
        if platform.system() == "Windows":
            kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            kwargs["start_new_session"] = True
        subprocess.Popen([exe, "daemon", "start"], **kwargs)
        time.sleep(2.0)

    print("\n=== Checking EasyEDA Pro Live Health ===")
    res = subprocess.run([exe, "health"])
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
