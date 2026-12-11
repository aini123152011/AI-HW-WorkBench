#!/usr/bin/env node
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const hwPy = path.resolve(__dirname, "..", "hw.py");

function findPython() {
  const candidates = [];
  if (process.env.HW_PYTHON) {
    candidates.push([process.env.HW_PYTHON, []]);
  }
  if (process.platform === "win32") {
    candidates.push(["py", ["-3"]], ["python", []], ["python3", []]);
  } else {
    candidates.push(["python3", []], ["python", []]);
  }

  for (const [cmd, prefix] of candidates) {
    const probe = spawnSync(cmd, [...prefix, "-c", "import sys; assert sys.version_info >= (3, 9); print('OK')"], {
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
    });
    if (probe.status === 0 && (probe.stdout || "").includes("OK")) {
      return [cmd, prefix];
    }
  }
  return null;
}

const py = findPython();
if (!py) {
  console.error("[fabloom] ERROR: Python 3.9+ not found on PATH. Install Python 3 or set HW_PYTHON.");
  process.exit(1);
}

const [pyCmd, pyPrefix] = py;
const result = spawnSync(pyCmd, [...pyPrefix, hwPy, ...process.argv.slice(2)], {
  stdio: "inherit",
});

if (result.error) {
  console.error(`[fabloom] Failed to launch Python CLI: ${result.error.message}`);
  process.exit(1);
}
process.exit(result.status ?? 0);
