"""Capture KiCad 10 outputs and verify a fabrication handoff offline."""

from __future__ import annotations

import argparse
import csv
import contextlib
import hashlib
import io
import json
import locale
import os
import re
import shutil
import subprocess
import tempfile
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from kicad_geometry import compare_geometry
from codegen_contracts import generate_all
from validate_contracts import validate_project

ARCHIVE = Path("audit/fabrication")
EDA_SUFFIXES = {".kicad_pcb", ".kicad_pro", ".kicad_dru", ".kicad_sch", ".kicad_mod",
                ".kicad_sym", ".kicad_wks", ".step", ".stp", ".wrl", ".kicad_jobset"}
REQUIRED_OUTPUTS = {"erc.json", "drc.json", "board.xml", "bom.csv", "placements.csv", "board.step",
                    "schematic.pdf", "top.svg", "bottom.svg"}
DATA_ERRORS = (OSError, ValueError, TypeError, KeyError, ET.ParseError, csv.Error)


def project_path(root, relative):
    if not isinstance(relative, (str, Path)) or not str(relative).strip():
        raise ValueError("Expected a project-relative path")
    rel = Path(relative)
    if rel.is_absolute() or rel.drive or ".." in rel.parts:
        raise ValueError(f"Expected a project-relative path: {relative}")
    path = (root / rel).resolve()
    path.relative_to(root)
    return path


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_object(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path.name}")
    return data


def file_digests(manifest, field):
    entries = manifest.get(field)
    if not isinstance(entries, dict) or not entries or not all(
        isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest) for digest in entries.values()
    ):
        raise ValueError(f"Manifest {field} must map file paths to SHA-256 digests")
    return entries


def input_files(root, board):
    # Capture project-local EDA dependencies, including child sheets and custom rule files.
    paths = {board, board.with_suffix(".kicad_sch"), board.with_suffix(".kicad_pro"),
             root / "spec.md", root / "contracts/mechanical.json", root / "contracts/pinmap.json"}
    paths.update(p for p in (root / "contracts").iterdir() if p.is_file())
    for directory, children, files in os.walk(root):
        children[:] = [d for d in children if not d.startswith(".") and not d.endswith("-backups")
                       and d not in {"node_modules", "production", "audit", "__pycache__"}]
        folder = Path(directory)
        for name in files:
            path = folder / name
            if path.suffix.lower() in EDA_SUFFIXES or name in {"sym-lib-table", "fp-lib-table"}:
                paths.add(path)
    return {p.relative_to(root).as_posix(): sha256(project_path(root, p.relative_to(root))) for p in sorted(paths)}


def kicad(cli, *args):
    env = dict(os.environ, LC_ALL="C", LANGUAGE="C")
    result = subprocess.run([cli, *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    output = result.stdout.decode(locale.getpreferredencoding(False), errors="replace").strip()
    if result.returncode != 0:
        raise ValueError(f"KiCad {' '.join(map(str, args[:2]))} failed ({result.returncode}): {output}")
    return output


def export_evidence(cli, board, out):
    schematic = board.with_suffix(".kicad_sch")
    # Keep negative design evidence as well. The report supplies severity and rule outcomes.
    native = ["--format", "json", "--severity-all"]
    kicad(cli, "sch", "erc", *native, "-o", out / "erc.json", schematic)
    kicad(cli, "pcb", "drc", "--schematic-parity", *native, "-o", out / "drc.json", board)
    kicad(cli, "pcb", "export", "ipc2581", "--version", "C", "--units", "mm", "-o", out / "board.xml", board)
    kicad(cli, "sch", "export", "bom", "--exclude-dnp", "-o", out / "bom.csv", schematic)
    kicad(cli, "pcb", "export", "pos", "--exclude-dnp", "--format", "csv", "--units", "mm", "-o", out / "placements.csv", board)
    kicad(cli, "pcb", "export", "gerbers", "--no-protel-ext", "-o", out / "gerbers", board)
    kicad(cli, "pcb", "export", "drill", "--format", "excellon", "-o", out / "drill", board)
    step_log = kicad(cli, "pcb", "export", "step", "--subst-models", "-o", out / "board.step", board)
    if step_log:
        (out / "step-export.log").write_text(step_log, encoding="utf-8")
    kicad(cli, "sch", "export", "pdf", "-o", out / "schematic.pdf", schematic)
    for side, layer in (("top", "F"), ("bottom", "B")):
        kicad(cli, "pcb", "export", "svg", "--mode-single", "--fit-page-to-board", "--exclude-drawing-sheet",
              "--layers", f"{layer}.Cu,{layer}.Silkscreen,Edge.Cuts", "-o", out / (side + ".svg"), board)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def capture(root, board_path):
    board = project_path(root, board_path)
    if board.suffix != ".kicad_pcb":
        raise ValueError("--board must identify the project's root .kicad_pcb")
    cli = shutil.which("kicad-cli")
    if not cli:
        raise ValueError("KiCad 10 kicad-cli must be on PATH for capture")
    version = kicad(cli, "version")
    if not version.startswith("10."):
        raise ValueError(f"This capture adapter supports KiCad 10, found {version}")
    inputs = input_files(root, board)
    archive = project_path(root, ARCHIVE)
    archive.mkdir(parents=True, exist_ok=True)
    ident = uuid.uuid4().hex
    out = archive / ident
    with tempfile.TemporaryDirectory(dir=archive) as temporary, contextlib.ExitStack() as rollback:
        work = Path(temporary)
        checkout = work / "source"
        # Only latest.json publishes a capture. KiCad output directories can still be locked on Windows.
        out.mkdir()
        rollback.callback(shutil.rmtree, out)
        for rel, digest in inputs.items():
            dest = checkout / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / rel, dest)
            if sha256(dest) != digest:
                raise ValueError(f"Input changed during capture: {rel}")
        export_evidence(cli, checkout / board.relative_to(root), out)
        if input_files(root, board) != inputs:
            raise ValueError("Inputs changed during capture; retry after saving the design")
        outputs = {p.relative_to(out).as_posix(): sha256(p) for p in sorted(out.rglob("*")) if p.is_file()}
        missing = REQUIRED_OUTPUTS - outputs.keys()
        if missing:
            raise ValueError("Native export omitted: " + ", ".join(sorted(missing)))
        if not (out / "gerbers" / (board.stem + "-job.gbrjob")).is_file() or not any((out / "drill").glob("*.drl")):
            raise ValueError("Native export omitted the Gerber job or Excellon drill file")
        manifest = {"format": 1, "board": board.relative_to(root).as_posix(), "kicad": version,
                    "pythonBsp": (root / "firmware/bsp/board_pins.py").is_file(),
                    "revision": read_object(checkout / "contracts/mechanical.json")["revision"],
                    "createdUtc": datetime.now(timezone.utc).isoformat(), "inputs": inputs, "outputs": outputs}
        write_json(out / "manifest.json", manifest)
        write_json(work / "latest.json", {"capture": ident, "manifestSha256": sha256(out / "manifest.json")})
        os.replace(work / "latest.json", archive / "latest.json")
        rollback.pop_all()
    print(f"Captured {ARCHIVE.as_posix()}/{ident}. Run 'fabloom verify --stage fabrication' in the project.")


def native_result(path, kind, source, version):
    data = read_object(path)
    included = data.get("included_severities")
    if (data.get("$schema") != f"https://schemas.kicad.org/{kind}.v1.json" or data.get("kicad_version") != version
            or data.get("source") != source or not isinstance(included, list) or "error" not in included):
        raise ValueError(f"Invalid {kind.upper()} schema, source, tool version or severity selection")
    if kind == "erc":
        sheets = data["sheets"]
        if not isinstance(sheets, list) or not sheets:
            raise ValueError("ERC sheet results missing")
        sections = [sheet["violations"] for sheet in sheets]
    else:
        sections = [data[key] for key in ("violations", "unconnected_items", "schematic_parity")]
    counts = {"error": 0, "warning": 0, "exclusion": 0}
    for findings in sections:
        if not isinstance(findings, list):
            raise ValueError("Missing native findings array")
        for item in findings:
            severity = item.get("severity") if isinstance(item, dict) else None
            if not isinstance(severity, str) or severity not in counts:
                raise ValueError(f"Unrecognized KiCad severity: {severity}")
            counts[severity] += 1
    ignored = data.get("ignored_checks", [])
    if not isinstance(ignored, list):
        raise ValueError("Invalid native ignored_checks array")
    return {"check": kind, "status": "violation" if counts["error"] else "pass", **counts,
            "ignoredRules": len(ignored)}


def step_result(out):
    log = out / "step-export.log"
    if log.is_file():
        failures = [line.strip() for line in log.read_text(encoding="utf-8").splitlines()
                    if "could not add 3d model" in line.lower() or "file not found:" in line.lower()]
        if failures:
            return {"check": "STEP export", "status": "missing", "findings": failures}
    return {"check": "STEP export", "status": "pass"}


def fabrication_files(out, board):
    job = read_object(out / "gerbers" / (board.stem + "-job.gbrjob"))
    layers = job["FilesAttributes"]
    if not isinstance(layers, list) or not all(isinstance(x, dict) and isinstance(x.get("FileFunction"), str) for x in layers):
        raise ValueError("Invalid Gerber job layer inventory")
    functions = {layer["FileFunction"].split(",")[0] for layer in layers}
    if not {"Copper", "Profile"}.issubset(functions):
        raise ValueError("Gerber job lacks copper or board profile")
    for layer in layers:
        gerber = project_path(out / "gerbers", layer["Path"])
        if not gerber.is_file() or not gerber.stat().st_size:
            raise ValueError(f"Gerber job references a missing or empty layer: {layer['Path']}")
    if not any(p.stat().st_size for p in (out / "drill").glob("*.drl")):
        raise ValueError("Excellon drill export missing")
    for name, columns in (("bom.csv", {"Refs", "Value", "Footprint", "Qty"}),
                          ("placements.csv", {"Ref", "PosX", "PosY", "Side"})):
        with (out / name).open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not columns.issubset(reader.fieldnames or []) or not any(row for row in reader if any(row.values())):
                raise ValueError(f"{name} requires headers and populated rows (assembled-board workflow)")
    return {"check": "fabrication files", "status": "pass", "gerberLayers": len(layers)}


def review_result(root, ident):
    review = read_object(project_path(root, "audit/fabrication-review.json"))
    if review.get("capture") != ident:
        return {"check": "engineering review", "status": "stale", "detail": "Review belongs to a different capture"}
    if any(not isinstance(review.get(k), str) or not review[k].strip() for k in ("reviewer", "notes")):
        raise ValueError("Engineering review needs reviewer and notes")
    if review.get("decision") not in {"approved", "hold"}:
        raise ValueError("Engineering review decision must be approved or hold")
    return {"check": "engineering review", "status": "pass" if review["decision"] == "approved" else "violation",
            "reviewer": review["reviewer"], "detail": review["notes"]}


def verify(root):
    checks = []
    result = {"stage": "fabrication", "checks": checks}

    def check(name, operation):
        try:
            finding = operation()
            checks.extend(finding if isinstance(finding, list) else [finding])
        except DATA_ERRORS as exc:
            checks.append({"check": name, "status": "missing", "detail": str(exc)})

    def inspect():
        archive = project_path(root, ARCHIVE)
        latest = read_object(project_path(archive, "latest.json"))
        ident = latest["capture"]
        if not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{32}", ident):
            raise ValueError("Invalid fabrication capture ID")
        out = project_path(archive, ident)
        manifest_path = project_path(out, "manifest.json")
        if sha256(manifest_path) != latest["manifestSha256"]:
            return {"check": "manifest", "status": "stale", "detail": "Capture manifest digest changed"}
        manifest = read_object(manifest_path)
        if type(manifest.get("format")) is not int or manifest["format"] != 1:
            raise ValueError("Unsupported fabrication manifest version")
        recorded = file_digests(manifest, "inputs")
        outputs = file_digests(manifest, "outputs")
        if not isinstance(manifest.get("kicad"), str) or not manifest["kicad"].startswith("10."):
            raise ValueError("Expected a KiCad 10 fabrication manifest")
        result.update(capture=ident, revision=manifest["revision"], kicad=manifest["kicad"])
        board = project_path(root, manifest["board"])
        try:
            current = input_files(root, board)
        except FileNotFoundError as exc:
            return {"check": "source freshness", "status": "missing", "detail": str(exc)}
        if current != recorded:
            changed = sorted(rel for rel in current.keys() | recorded.keys() if current.get(rel) != recorded.get(rel))
            return {"check": "source freshness", "status": "stale", "detail": ", ".join(changed)}
        if not REQUIRED_OUTPUTS.issubset(outputs):
            raise ValueError("Missing capture outputs: " + ", ".join(sorted(REQUIRED_OUTPUTS - outputs.keys())))
        actual_files = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()} - {"manifest.json"}
        recorded_files = set(outputs)
        for rel in sorted(actual_files ^ recorded_files):
            checks.append({"check": rel, "status": "missing" if rel in recorded_files else "stale", "detail": "Capture inventory changed"})
        for rel in sorted(actual_files & recorded_files):
            path = project_path(out, rel)
            if sha256(path) != outputs[rel]:
                checks.append({"check": rel, "status": "stale", "detail": "Output digest changed"})
            elif not path.stat().st_size:
                checks.append({"check": rel, "status": "missing", "detail": "Empty native output"})
        if checks:
            return {"check": "capture integrity", "status": "stale", "detail": "Recapture before interpreting these outputs"}
        contracts = validate_project(root)
        checks.append({"check": "strict contracts", "status": "pass" if contracts.ok(strict=True) else "violation",
                       "findings": contracts.errors + contracts.warnings})
        if not contracts.errors:
            diagnostics = io.StringIO()
            python_bsp = manifest.get("pythonBsp", False) or (root / "firmware/bsp/board_pins.py").is_file()
            with contextlib.redirect_stdout(diagnostics), contextlib.redirect_stderr(diagnostics):
                code = generate_all(root, check_only=True, include_py_bsp=python_bsp)
            drift = [line for line in diagnostics.getvalue().splitlines() if line.startswith("[DRIFT]")]
            checks.append({"check": "generated files", "status": "stale" if code else "pass", "findings": drift})
        check("erc", lambda: native_result(out / "erc.json", "erc", board.with_suffix(".kicad_sch").name, manifest["kicad"]))
        check("drc", lambda: native_result(out / "drc.json", "drc", board.name, manifest["kicad"]))
        check("fabrication files", lambda: fabrication_files(out, board))
        check("STEP export", lambda: step_result(out))
        check("board geometry", lambda: compare_geometry(out / "board.xml", read_object(root / "contracts/mechanical.json")))
        check("engineering review", lambda: review_result(root, ident))
        return {"check": "capture integrity", "status": "pass"}

    check("capture", inspect)
    result["passed"] = all(c["status"] == "pass" for c in checks)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    cap = sub.add_parser("capture")
    cap.add_argument("project")
    cap.add_argument("--board", required=True)
    ver = sub.add_parser("verify")
    ver.add_argument("project")
    ver.add_argument("--json", action="store_true")
    args = parser.parse_args()
    root = Path(args.project).resolve()
    if args.command == "capture":
        try:
            capture(root, args.board)
            return 0
        except DATA_ERRORS as exc:
            parser.exit(1, f"Capture failed: {exc}\n")
    report = verify(root)
    if args.json:
        print(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        for item in report["checks"]:
            details = {k: v for k, v in item.items() if k not in {"status", "check"}}
            print(f"[{item['status'].upper()}] {item['check']}  {json.dumps(details, ensure_ascii=False)}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
