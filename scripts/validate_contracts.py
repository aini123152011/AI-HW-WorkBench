#!/usr/bin/env python3
"""
Cross-discipline contract validator for FabLoom hardware product workspaces.

Validates consistency and engineering constraints across:
  - spec.md
  - contracts/pinmap.json      (Hardware PCB <-> Embedded Firmware)
  - contracts/mechanical.json  (Hardware PCB <-> Enclosure CAD)
  - contracts/protocol.md      (Embedded Firmware <-> Companion Software)

Uses Python 3.9+ standard library only.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

if __package__:
    from .protocol_contract import parse_protocol
else:
    from protocol_contract import parse_protocol

C_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
I2C_ADDR_RE = re.compile(r"^0x[0-9A-Fa-f]{2}$")
PLACEHOLDER_RE = re.compile(r"<[^>\n]+>")

VALID_DIRECTIONS = {"INPUT", "OUTPUT", "BIDIR", "ANALOG", "POWER", "ALT"}
VALID_ACTIVE_LEVELS = {"HIGH", "LOW", "NONE"}
VALID_EDGES = {"left", "right", "top", "bottom", "front", "back", "internal"}


def _finite_number(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


class ValidationReport:
    def __init__(self, project_dir: Path) -> None:
        self.project_dir = project_dir
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.checks_run: int = 0

    def error(self, scope: str, msg: str) -> None:
        self.errors.append(f"[{scope}] {msg}")

    def warn(self, scope: str, msg: str) -> None:
        self.warnings.append(f"[{scope}] {msg}")

    def ok(self, strict: bool = False) -> bool:
        if self.errors:
            return False
        if strict and self.warnings:
            return False
        return True


def _check_placeholders(scope: str, text: str, report: ValidationReport) -> None:
    matches = sorted(set(PLACEHOLDER_RE.findall(text)))
    # Filter out legitimate Markdown/HTML tags or arrows if any
    real_placeholders = [
        m for m in matches if not m.startswith(("<!--", "</", "<http", "<https"))
    ]
    if real_placeholders:
        sample = ", ".join(real_placeholders[:4])
        suffix = "..." if len(real_placeholders) > 4 else ""
        report.warn(scope, f"Unfilled template placeholders remain: {sample}{suffix}")


def _load_json(path: Path, scope: str, report: ValidationReport) -> dict[str, Any] | None:
    report.checks_run += 1
    if not path.is_file():
        report.error(scope, f"Missing required contract file: {path.name}")
        return None
    raw = path.read_text(encoding="utf-8")
    _check_placeholders(scope, raw, report)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        report.error(scope, f"Invalid JSON syntax in {path.name}: {exc}")
        return None
    if not isinstance(data, dict):
        report.error(scope, f"Root of {path.name} must be a JSON object")
        return None
    return data


def _reviewed_pin_names(mcu: dict[str, Any], report: ValidationReport) -> set[str] | None:
    if "reviewed_pinout" not in mcu:
        return None
    field = "mcu.reviewed_pinout"
    profile = mcu["reviewed_pinout"]
    if not isinstance(profile, dict):
        report.error("pinmap.json", f"{field} must be an object")
        return None
    for key in ("part", "package", "source"):
        value = profile.get(key)
        if not isinstance(value, str) or not value.strip():
            report.error("pinmap.json", f"{field}.{key} must be a non-empty string")
        elif key in ("part", "package") and value != mcu.get(key):
            report.error("pinmap.json", f"{field}.{key} {value!r} does not match mcu.{key} {mcu.get(key)!r}")
    pins = profile.get("pins")
    if not isinstance(pins, list) or not pins:
        report.error("pinmap.json", f"{field}.pins must be a non-empty list of pin names")
        return None
    names: set[str] = set()
    for idx, pin in enumerate(pins):
        if not isinstance(pin, str) or not pin.strip():
            report.error("pinmap.json", f"{field}.pins[{idx}] must be a non-empty pin name")
        else:
            names.add(pin.strip().upper())
    return names


def _checked_pin_name(raw: Any, field: str, part: str, reviewed: set[str] | None, report: ValidationReport) -> str:
    if type(raw) is int:  # Existing contracts can use numeric GPIO identifiers.
        raw = str(raw)
    if not isinstance(raw, str) or not raw.strip():
        return ""
    name = raw.strip()
    canonical = name.upper()
    if (
        part.startswith("ESP32") and re.fullmatch(r"P[A-Z][_.]?\d+", canonical)
        or part.startswith("STM32") and re.fullmatch(r"GPIO\d+", canonical)
    ):
        report.error("pinmap.json", f"{field} '{name}' has a pin naming convention inconsistent with MCU '{part}'")
    if reviewed is not None and canonical not in reviewed:
        report.error("pinmap.json", f"{field} '{name}' is missing from mcu.reviewed_pinout.pins for '{part}'")
    return name


def validate_pinmap(data: dict[str, Any], report: ValidationReport) -> None:
    scope = "pinmap.json"
    report.checks_run += 1

    mcu = data.get("mcu")
    part = mcu.get("part") if isinstance(mcu, dict) else None
    reviewed = _reviewed_pin_names(mcu, report) if isinstance(mcu, dict) else None
    if not isinstance(part, str) or not part.strip():
        report.error(scope, "'mcu.part' must be a non-empty string")
        part = ""
    else:
        part = part.strip().upper()
        vdd = mcu.get("vdd_v")
        if not _finite_number(vdd) or vdd <= 0 or vdd > 24:
            report.error(scope, f"'mcu.vdd_v' must be a positive voltage (got {vdd!r})")

    rails = data.get("power_rails")
    if not isinstance(rails, list) or not rails:
        report.error(scope, "'power_rails' must be a non-empty list")
    else:
        seen_nets: set[str] = set()
        for idx, rail in enumerate(rails):
            if not isinstance(rail, dict):
                report.error(scope, f"power_rails[{idx}] must be an object")
                continue
            net = str(rail.get("net", "")).strip()
            if not net:
                report.error(scope, f"power_rails[{idx}].net must be non-empty")
            elif net in seen_nets:
                report.error(scope, f"Duplicate power rail net '{net}'")
            else:
                seen_nets.add(net)
            v = rail.get("voltage_v")
            curr = rail.get("max_current_ma")
            if not isinstance(v, (int, float)) or v <= 0:
                report.error(scope, f"power_rails[{idx}] ('{net}') voltage_v must be > 0")
            if not isinstance(curr, (int, float)) or curr <= 0:
                report.error(scope, f"power_rails[{idx}] ('{net}') max_current_ma must be > 0")

    pins = data.get("pins")
    seen_mcu_pins: dict[str, str] = {}
    seen_macros: dict[str, str] = {}
    if not isinstance(pins, list):
        report.error(scope, "'pins' must be a list")
    else:
        for idx, pin in enumerate(pins):
            if not isinstance(pin, dict):
                report.error(scope, f"pins[{idx}] must be an object")
                continue
            mcu_pin = _checked_pin_name(pin.get("mcu_pin"), f"pins[{idx}].mcu_pin", part, reviewed, report)
            net = str(pin.get("net", "")).strip()
            macro = str(pin.get("firmware_macro", "")).strip()
            direction = str(pin.get("direction", "")).strip().upper()

            if not mcu_pin:
                report.error(scope, f"pins[{idx}].mcu_pin is required")
            elif mcu_pin in seen_mcu_pins:
                report.error(
                    scope,
                    f"MCU pin conflict: '{mcu_pin}' assigned to both '{seen_mcu_pins[mcu_pin]}' and '{net or idx}'",
                )
            else:
                seen_mcu_pins[mcu_pin] = net or f"pins[{idx}]"

            if not net:
                report.error(scope, f"pins[{idx}] ('{mcu_pin}') missing 'net'")

            if not macro or not C_IDENT_RE.match(macro):
                report.error(
                    scope,
                    f"pins[{idx}] ('{mcu_pin}') firmware_macro '{macro}' must be a valid C identifier",
                )
            elif macro in seen_macros:
                report.error(
                    scope,
                    f"Duplicate firmware_macro '{macro}' on '{mcu_pin}' and '{seen_macros[macro]}'",
                )
            else:
                seen_macros[macro] = mcu_pin

            if direction not in VALID_DIRECTIONS:
                report.error(
                    scope,
                    f"pins[{idx}] ('{mcu_pin}') invalid direction '{direction}' (allowed: {sorted(VALID_DIRECTIONS)})",
                )

            if "active_level" in pin:
                lvl = str(pin["active_level"]).strip().upper()
                if lvl not in VALID_ACTIVE_LEVELS:
                    report.error(
                        scope,
                        f"pins[{idx}] ('{mcu_pin}') invalid active_level '{lvl}' (allowed: {sorted(VALID_ACTIVE_LEVELS)})",
                    )

    i2c_devs = data.get("i2c_devices", [])
    if not isinstance(i2c_devs, list):
        report.error(scope, "'i2c_devices' must be a list if present")
    else:
        seen_i2c: dict[tuple[str, str], str] = {}
        for idx, dev in enumerate(i2c_devs):
            if not isinstance(dev, dict):
                report.error(scope, f"i2c_devices[{idx}] must be an object")
                continue
            des = str(dev.get("designator", f"i2c[{idx}]")).strip()
            bus = str(dev.get("bus", "I2C0")).strip()
            addr = str(dev.get("address_7bit", "")).strip()
            if not I2C_ADDR_RE.match(addr):
                report.error(
                    scope,
                    f"i2c_devices[{idx}] ('{des}') address_7bit '{addr}' must be hex format '0xNN'",
                )
                continue
            addr_val = int(addr, 16)
            if addr_val < 0x08 or addr_val > 0x77:
                report.error(
                    scope,
                    f"i2c_devices[{idx}] ('{des}') 7-bit I2C address {addr} is outside valid 0x08..0x77 range",
                )
            key = (bus, addr.lower())
            if key in seen_i2c:
                report.error(
                    scope,
                    f"I2C address collision on {bus} at {addr}: '{seen_i2c[key]}' vs '{des}'",
                )
            else:
                seen_i2c[key] = des

    adc_chs = data.get("adc_channels", [])
    if not isinstance(adc_chs, list):
        report.error(scope, "'adc_channels' must be a list if present")
    else:
        for idx, ch in enumerate(adc_chs):
            if not isinstance(ch, dict):
                report.error(scope, f"adc_channels[{idx}] must be an object")
                continue
            mcu_pin = _checked_pin_name(ch.get("mcu_pin"), f"adc_channels[{idx}].mcu_pin", part, reviewed, report)
            macro = str(ch.get("firmware_macro", "")).strip()
            net = str(ch.get("net", "")).strip()
            ratio = ch.get("divider_ratio")
            vref = ch.get("vref_v")

            if not mcu_pin:
                report.error(scope, f"adc_channels[{idx}].mcu_pin is required")
            elif mcu_pin in seen_mcu_pins and seen_mcu_pins[mcu_pin] != net:
                report.error(
                    scope,
                    f"MCU pin conflict: ADC pin '{mcu_pin}' ('{net}') collides with '{seen_mcu_pins[mcu_pin]}'",
                )
            else:
                seen_mcu_pins[mcu_pin] = net or f"adc[{idx}]"

            if not macro or not C_IDENT_RE.match(macro):
                report.error(
                    scope,
                    f"adc_channels[{idx}] ('{mcu_pin}') firmware_macro '{macro}' must be a valid C identifier",
                )
            elif macro in seen_macros:
                report.error(
                    scope,
                    f"Duplicate firmware_macro '{macro}' in adc_channels[{idx}] (already used by '{seen_macros[macro]}')",
                )
            else:
                seen_macros[macro] = mcu_pin

            if not isinstance(ratio, (int, float)) or ratio <= 0:
                report.error(scope, f"adc_channels[{idx}] ('{mcu_pin}') divider_ratio must be > 0")
            if not isinstance(vref, (int, float)) or vref <= 0:
                report.error(scope, f"adc_channels[{idx}] ('{mcu_pin}') vref_v must be > 0")


def validate_mechanical(data: dict[str, Any], report: ValidationReport) -> None:
    scope = "mechanical.json"
    report.checks_run += 1

    if data.get("units") != "mm":
        report.error(scope, f"'units' must be 'mm' (got {data.get('units')!r})")
    if data.get("origin", "pcb_bottom_left") != "pcb_bottom_left":
        report.error(scope, f"Unsupported PCB origin {data['origin']!r}; expected 'pcb_bottom_left'")

    pcb = data.get("pcb")
    if not isinstance(pcb, dict):
        report.error(scope, "'pcb' section must be an object")
        return

    w = pcb.get("width_mm")
    h = pcb.get("height_mm")
    r = pcb.get("corner_radius_mm", 0.0)
    t = pcb.get("thickness_mm")
    top_h = pcb.get("max_component_height_top_mm", 0.0)
    bot_h = pcb.get("max_component_height_bottom_mm", 0.0)

    if not _finite_number(w) or w <= 0:
        report.error(scope, f"'pcb.width_mm' must be > 0 (got {w!r})")
        return
    if not _finite_number(h) or h <= 0:
        report.error(scope, f"'pcb.height_mm' must be > 0 (got {h!r})")
        return
    if not _finite_number(r) or r < 0 or r > min(w, h) / 2.0:
        report.error(scope, f"'pcb.corner_radius_mm' ({r!r}) must be between 0 and {min(w, h) / 2.0:.2f}")
    if not _finite_number(t) or t <= 0 or t > 5.0:
        report.error(scope, f"'pcb.thickness_mm' ({t!r}) must be in (0, 5.0] mm")
    if not _finite_number(top_h) or top_h < 0:
        report.error(scope, "'pcb.max_component_height_top_mm' must be >= 0")
    if not _finite_number(bot_h) or bot_h < 0:
        report.error(scope, "'pcb.max_component_height_bottom_mm' must be >= 0")

    holes = data.get("mounting_holes", [])
    if not isinstance(holes, list):
        report.error(scope, "'mounting_holes' must be a list")
    else:
        seen_ids: set[str] = set()
        parsed_holes: list[tuple[str, float, float, float, float]] = []
        for idx, hole in enumerate(holes):
            if not isinstance(hole, dict):
                report.error(scope, f"mounting_holes[{idx}] must be an object")
                continue
            hid = str(hole.get("id", f"H{idx + 1}")).strip()
            if hid in seen_ids:
                report.error(scope, f"Duplicate mounting hole id '{hid}'")
            seen_ids.add(hid)

            x = hole.get("x_mm")
            y = hole.get("y_mm")
            drill = hole.get("drill_mm")
            keepout = hole.get("keepout_dia_mm", drill)
            if not all(_finite_number(v) for v in (x, y, drill, keepout)):
                report.error(scope, f"Mounting hole '{hid}' coordinates/diameters must be finite numbers")
                continue
            if drill <= 0 or keepout < drill:
                report.error(
                    scope,
                    f"Mounting hole '{hid}' invalid drill_mm ({drill}) or keepout_dia_mm ({keepout})",
                )
                continue

            rad = drill / 2.0
            if x - rad < 0 or x + rad > w or y - rad < 0 or y + rad > h:
                report.error(
                    scope,
                    f"Mounting hole '{hid}' at ({x}, {y}) Ø{drill}mm protrudes outside {w}x{h}mm PCB outline",
                )
            elif min(x - rad, w - (x + rad), y - rad, h - (y + rad)) < 0.8:
                report.warn(
                    scope,
                    f"Mounting hole '{hid}' drill edge is < 0.8mm from PCB border (risk of board breakout)",
                )
            parsed_holes.append((hid, float(x), float(y), float(drill), float(keepout)))

        for i in range(len(parsed_holes)):
            id1, x1, y1, _, k1 = parsed_holes[i]
            for j in range(i + 1, len(parsed_holes)):
                id2, x2, y2, _, k2 = parsed_holes[j]
                dist = math.hypot(x2 - x1, y2 - y1)
                min_dist = (k1 + k2) / 2.0
                if dist < min_dist:
                    report.error(
                        scope,
                        f"Mounting hole keepout overlap between '{id1}' and '{id2}' (dist={dist:.2f}mm < {min_dist:.2f}mm)",
                    )

    features = data.get("edge_features", [])
    if not isinstance(features, list):
        report.error(scope, "'edge_features' must be a list")
    else:
        for idx, feat in enumerate(features):
            if not isinstance(feat, dict):
                report.error(scope, f"edge_features[{idx}] must be an object")
                continue
            des = str(feat.get("designator", f"feat[{idx}]")).strip()
            edge = str(feat.get("edge", "")).strip().lower()
            path = f"edge_features[{idx}] ('{des}')"
            if edge not in VALID_EDGES:
                report.error(
                    scope,
                    f"{path} invalid edge '{edge}' (allowed: {sorted(VALID_EDGES)})",
                )
            x, y = feat.get("center_x_mm"), feat.get("center_y_mm")
            if not _finite_number(x) or not _finite_number(y):
                report.error(scope, f"{path} center_x_mm and center_y_mm must be finite numbers in mm")
                continue
            if not _finite_number(feat.get("center_z_above_pcb_mm", 0.0)):
                report.error(scope, f"{path} center_z_above_pcb_mm must be a finite number in mm")
            cw = feat.get("cutout_width_mm")
            ch = feat.get("cutout_height_mm")
            if not _finite_number(cw) or cw <= 0 or not _finite_number(ch) or ch <= 0:
                report.error(scope, f"{path} cutout_width_mm and cutout_height_mm must be finite and > 0")
                continue
            # The footprint origin may sit inboard or overhang. Only its along-edge projection is bounded.
            if edge in ("left", "right"):
                axis, center, length = "y", y, h
            elif edge in ("top", "bottom"):
                axis, center, length = "x", x, w
            else:
                continue
            start, end = center - cw / 2.0, center + cw / 2.0
            if start < -1e-6 or end > length + 1e-6:
                report.error(
                    scope,
                    f"{path} {edge} edge opening along {axis}: expected [0, {length:g}] mm; "
                    f"actual [{start:g}, {end:g}] mm (center {center:g}, width {cw:g} mm)",
                )

    enc = data.get("enclosure")
    if isinstance(enc, dict):
        wall = enc.get("wall_thickness_mm")
        xy_clr = enc.get("pcb_xy_clearance_mm")
        fit_tol = enc.get("part_fit_tolerance_mm")
        if isinstance(wall, (int, float)) and wall < 1.2:
            report.warn(scope, f"enclosure.wall_thickness_mm ({wall}mm) is < 1.2mm (fragile wall risk)")
        if isinstance(xy_clr, (int, float)) and xy_clr < 0.15:
            report.warn(scope, f"enclosure.pcb_xy_clearance_mm ({xy_clr}mm) is < 0.15mm (interference risk)")
        if isinstance(fit_tol, (int, float)) and fit_tol < 0.08:
            report.warn(scope, f"enclosure.part_fit_tolerance_mm ({fit_tol}mm) is < 0.08mm (tight fit risk)")
    else:
        report.error(scope, "'enclosure' section must be an object")


def _has_companion(project_dir: Path, report: ValidationReport) -> bool:
    scope_path = project_dir / "contracts" / "scope.json"
    if not scope_path.exists():
        return True
    data = _load_json(scope_path, "scope.json", report)
    if data is None:
        return True
    companion = data.get("companion")
    if not isinstance(companion, bool):
        report.error("scope.json", "'companion' must be true or false")
        return True
    if not companion and not (isinstance(data.get("reason"), str) and data["reason"].strip()):
        report.error("scope.json", "'reason' must explain why this product has no companion software")
    return companion


def validate_markdown_contracts(project_dir: Path, report: ValidationReport) -> None:
    spec_path = project_dir / "spec.md"
    proto_path = project_dir / "contracts" / "protocol.md"
    has_companion = _has_companion(project_dir, report)

    report.checks_run += 1
    if not spec_path.is_file():
        report.error("spec.md", "Missing required product specification 'spec.md'")
    else:
        spec_txt = spec_path.read_text(encoding="utf-8")
        _check_placeholders("spec.md", spec_txt, report)
        contract_refs = ["contracts/pinmap.json", "contracts/mechanical.json"]
        if has_companion:
            contract_refs.append("contracts/protocol.md")
        for contract_ref in contract_refs:
            if contract_ref not in spec_txt:
                report.warn("spec.md", f"spec.md does not reference '{contract_ref}'")

    if not has_companion:
        return
    report.checks_run += 1
    if not proto_path.is_file():
        report.error("protocol.md", "Missing required protocol contract 'contracts/protocol.md'")
    else:
        proto_txt = proto_path.read_text(encoding="utf-8-sig")
        _check_placeholders("protocol.md", proto_txt, report)
        try:
            parse_protocol(proto_txt)
        except ValueError as exc:
            report.error("protocol.md", str(exc))
        if "selftest" not in proto_txt.lower():
            report.warn("protocol.md", "No 'selftest' command found in protocol.md (recommended for Bring-Up)")
        if "mock" not in proto_txt.lower():
            report.warn("protocol.md", "No Mock simulator specification found in protocol.md")


def validate_project(project_dir: Path) -> ValidationReport:
    report = ValidationReport(project_dir)
    if not project_dir.is_dir():
        report.error("workspace", f"Project directory does not exist: {project_dir}")
        return report

    pinmap_data = _load_json(project_dir / "contracts" / "pinmap.json", "pinmap.json", report)
    mech_data = _load_json(project_dir / "contracts" / "mechanical.json", "mechanical.json", report)

    if pinmap_data is not None:
        validate_pinmap(pinmap_data, report)
    if mech_data is not None:
        validate_mechanical(mech_data, report)

    if pinmap_data is not None and mech_data is not None:
        report.checks_run += 1
        p_proj = str(pinmap_data.get("project", "")).strip()
        m_proj = str(mech_data.get("project", "")).strip()
        if p_proj and m_proj and p_proj != m_proj:
            report.error(
                "cross-contract",
                f"Project name mismatch: pinmap.json ('{p_proj}') vs mechanical.json ('{m_proj}')",
            )
        p_rev = str(pinmap_data.get("revision", "")).strip()
        m_rev = str(mech_data.get("revision", "")).strip()
        if p_rev and m_rev and p_rev != m_rev:
            report.error(
                "cross-contract",
                f"Revision mismatch: pinmap.json ('{p_rev}') vs mechanical.json ('{m_rev}')",
            )

    validate_markdown_contracts(project_dir, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate FabLoom cross-discipline contracts (spec.md + contracts/*)."
    )
    parser.add_argument(
        "project_path",
        nargs="?",
        default=".",
        help="Target hardware product project directory (default: current directory '.')",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat warnings (including unfilled <...> template placeholders) as errors for Gate 1 freeze",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output machine-readable JSON validation summary",
    )
    args = parser.parse_args()

    project_dir = Path(args.project_path).resolve()
    report = validate_project(project_dir)
    passed = report.ok(strict=args.strict)

    if args.json:
        payload = {
            "project": str(project_dir),
            "passed": passed,
            "strict": args.strict,
            "checksRun": report.checks_run,
            "errorCount": len(report.errors),
            "warningCount": len(report.warnings),
            "errors": report.errors,
            "warnings": report.warnings,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0 if passed else 1

    print(f"=== FabLoom Contract Audit: {project_dir.name} ===")
    for err in report.errors:
        print(f"[ERROR] {err}")
    for wrn in report.warnings:
        tag = "[ERROR]" if args.strict else "[WARN] "
        print(f"{tag} {wrn}")

    status = "PASS" if passed else "FAIL"
    mode_note = " (strict Gate-1 mode)" if args.strict else ""
    print(
        f"\nResult: {status}{mode_note} "
        f"({report.checks_run} checks, {len(report.errors)} errors, {len(report.warnings)} warnings)"
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
