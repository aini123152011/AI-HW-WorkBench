#!/usr/bin/env python3
"""
High-resolution PCB visual audit renderer & geometric red-line checker for EasyEDA Pro JSON dumps.

Renders:
  - Board outline & green substrate
  - Top/Bottom copper fills (e.g., thermal pads) & Layer 12 cutouts (mounting holes)
  - Top/Bottom copper tracks, SMD/TH pads & drills, stitching vias
  - Component courtyards
  - All visible silkscreen texts with exact bounding boxes (highlighting overlaps in magenta)

Automated Red-Line Checks:
  - Silkscreen-to-silkscreen overlap
  - Silkscreen-to-pad overlap
  - Silkscreen-to-via overlap
  - Component courtyard-to-courtyard overlap

Usage:
  python render_easyeda_pcb.py <pcb_dump.json> <pcb_silks.json> <output.png> [--scale 1.4] [--report-json out.json] [--strict]
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
from typing import Any
from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = [
    os.path.join(os.environ.get("WINDIR", ""), "Fonts", "consola.ttf"),
    "/System/Library/Fonts/Menlo.ttc",
    "/Library/Fonts/Courier New.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
]


def _extract_json(path: str) -> dict[str, Any]:
    raw = Path(path).read_text(encoding="utf-8-sig").strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        # Older CLI logs can have a banner around the JSON object.
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or raw.startswith(("{", "[")):
            raise
        data = json.loads(raw[start : end + 1])
    if not isinstance(data, dict) or data.get("ok") is False:
        raise ValueError("Expected a successful EasyEDA object export")
    result = data.get("result", data)
    if not isinstance(result, dict):
        raise ValueError("Expected an object in result")
    return result


def _finite(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _records(parent: dict[str, Any], name: str, path: str) -> list[dict[str, Any]]:
    items = parent.get(name)
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError(f"{path}.{name} must be an explicit list of objects (use [] for zero)")
    return items


def _check_bbox(box: Any, path: str) -> None:
    if (not isinstance(box, dict) or not all(_finite(box.get(k)) for k in ("minX", "minY", "maxX", "maxY"))
            or box["minX"] >= box["maxX"] or box["minY"] >= box["maxY"]):
        raise ValueError(f"{path}.bbox must have finite bounds and positive area")


def _check_position_and_size(item: dict[str, Any], path: str, dimensions: tuple[str, ...]) -> None:
    if not all(_finite(item.get(k)) for k in ("x", "y")):
        raise ValueError(f"{path}.x and .y must be finite board coordinates")
    for key in dimensions:
        if not _finite(item.get(key)) or item[key] <= 0:
            raise ValueError(f"{path}.{key} must be a positive finite dimension")


def _check_pcb_export(pcb: dict[str, Any]) -> None:
    outline = pcb.get("outline")
    points = outline.get("points") if isinstance(outline, dict) else None
    if (not isinstance(points, list) or len(points) < 3
            or not all(isinstance(p, list) and len(p) == 2 and all(_finite(v) for v in p) for p in points)):
        raise ValueError("pcb.outline.points must describe a polygon with finite [x, y] vertices in mil")
    twice_area = sum(x * points[i - 1][1] - y * points[i - 1][0] for i, (x, y) in enumerate(points))
    if twice_area == 0:
        raise ValueError("pcb.outline.points must enclose a non-zero area")

    for i, comp in enumerate(_records(pcb, "components", "pcb")):
        path = f"pcb.components[{i}]"
        _check_bbox(comp.get("bbox"), path)
        if comp.get("layer", 1) not in (1, 2):
            raise ValueError(f"{path}.layer must identify the component side (1 or 2)")
        for j, pad in enumerate(_records(comp, "pads", path)):
            pad_path = f"{path}.pads[{j}]"
            _check_position_and_size(pad, pad_path, ("width", "height"))
            if pad.get("layer", comp.get("layer", 1)) not in (1, 2, 11, 12):
                raise ValueError(f"{pad_path}.layer does not identify a supported pad layer")

    copper = pcb.get("copper")
    if not isinstance(copper, dict):
        raise ValueError("pcb.copper is missing or invalid. Export with pcb dump --include-copper")
    if "availability" in copper:
        availability = copper["availability"]
        if not isinstance(availability, dict) or availability.get("vias") != "available":
            raise ValueError("pcb.copper.availability.vias must be 'available' for the via check")
    for i, via in enumerate(_records(copper, "vias", "pcb.copper")):
        _check_position_and_size(via, f"pcb.copper.vias[{i}]", ("diameter",))
    for name in ("lines", "fills"):
        if name in copper:
            _records(copper, name, "pcb.copper")


def _check_silk_export(silks: dict[str, Any]) -> None:
    texts = _records(silks, "texts", "silks")
    if "count" in silks and (type(silks["count"]) is not int or silks["count"] != len(texts)):
        raise ValueError("silks.count must match the number of exported texts")
    for i, text in enumerate(texts):
        path = f"silks.texts[{i}]"
        if not isinstance(text.get("visible", True), bool):
            raise ValueError(f"{path}.visible must be true or false")
        if text.get("visible", True):
            _check_bbox(text.get("bbox"), path)
            if text.get("layer", 3) not in (3, 4):
                raise ValueError(f"{path}.layer must identify a silkscreen side (3 or 4)")


def _find_mono_font_path() -> str | None:
    for candidate in FONT_CANDIDATES:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def _boxes_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    eps: float = 0.5,
) -> bool:
    return (
        a[0] + eps < b[2]
        and a[2] - eps > b[0]
        and a[1] + eps < b[3]
        and a[3] - eps > b[1]
    )


def audit_redlines(pcb: dict[str, Any], silks: dict[str, Any]) -> dict[str, Any]:
    silks = silks.get("result", silks)
    _check_pcb_export(pcb)
    _check_silk_export(silks)
    silk_entries: list[dict[str, Any]] = []
    texts = silks["texts"]
    for idx, s in enumerate(texts):
        if not s.get("visible", True):
            continue
        b = s.get("bbox")
        if not b or not (b["maxX"] > b["minX"] and b["maxY"] > b["minY"]):
            continue
        silk_entries.append(
            {
                "index": idx,
                "id": s.get("id", f"silk_{idx}"),
                "text": str(s.get("text", "")),
                "layer": s.get("layer", 3),  # EasyEDA: 3=TopSilk, 4=BottomSilk
                "rect": (float(b["minX"]), float(b["minY"]), float(b["maxX"]), float(b["maxY"])),
            }
        )

    pad_rects: list[tuple[str, int | None, tuple[float, float, float, float]]] = []
    comp_rects: list[tuple[str, int | None, tuple[float, float, float, float]]] = []
    for idx, comp in enumerate(pcb.get("components", [])):
        des = str(comp.get("designator", comp.get("id", f"C_{idx}")))
        comp_layer = comp.get("layer", 1)
        cb = comp.get("bbox")
        if cb and cb["maxX"] > cb["minX"] and cb["maxY"] > cb["minY"]:
            comp_rects.append(
                (
                    des,
                    comp_layer,
                    (float(cb["minX"]), float(cb["minY"]), float(cb["maxX"]), float(cb["maxY"])),
                )
            )
        for p_idx, p in enumerate(comp.get("pads", [])):
            px, py = float(p["x"]), float(p["y"])
            hw = float(p.get("width", 40)) / 2.0
            hh = float(p.get("height", 40)) / 2.0
            p_layer = p.get("layer", 11 if p.get("hole") else comp_layer)
            pad_name = f"{des}.{p.get('padNumber', p.get('number', p_idx + 1))}"
            pad_rects.append((pad_name, p_layer, (px - hw, py - hh, px + hw, py + hh)))

    via_circles: list[tuple[str, float, float, float]] = []
    for idx, v in enumerate(pcb.get("copper", {}).get("vias", [])):
        vx, vy = float(v["x"]), float(v["y"])
        vr = float(v.get("diameter", 24)) / 2.0
        via_circles.append((str(v.get("primitiveId", v.get("id", f"via_{idx}"))), vx, vy, vr))

    silk_overlaps: list[str] = []
    silk_on_pads: list[str] = []
    silk_on_vias: list[str] = []
    violating_silk_indices: set[int] = set()

    for i in range(len(silk_entries)):
        si = silk_entries[i]
        for j in range(i + 1, len(silk_entries)):
            sj = silk_entries[j]
            if si["layer"] == sj["layer"] and _boxes_overlap(si["rect"], sj["rect"]):
                silk_overlaps.append(f"'{si['text']}' <-> '{sj['text']}'")
                violating_silk_indices.update((si["index"], sj["index"]))

        is_bottom_silk = si["layer"] == 4
        for pad_name, p_layer, prect in pad_rects:
            same_side = (
                p_layer in (11, 12)
                or (is_bottom_silk and p_layer == 2)
                or (not is_bottom_silk and p_layer == 1)
            )
            if same_side and _boxes_overlap(si["rect"], prect):
                silk_on_pads.append(f"'{si['text']}' overlaps pad {pad_name}")
                violating_silk_indices.add(si["index"])

        x0, y0, x1, y1 = si["rect"]
        for via_id, vx, vy, radius in via_circles:
            dx, dy = max(x0 - vx, 0, vx - x1), max(y0 - vy, 0, vy - y1)
            if math.hypot(dx, dy) < radius:
                silk_on_vias.append(f"'{si['text']}' overlaps {via_id}")
                violating_silk_indices.add(si["index"])

    courtyard_overlaps: list[str] = []
    violating_components: set[str] = set()
    for i in range(len(comp_rects)):
        des1, lay1, r1 = comp_rects[i]
        for j in range(i + 1, len(comp_rects)):
            des2, lay2, r2 = comp_rects[j]
            if lay1 == lay2 and _boxes_overlap(r1, r2, eps=0.8):
                courtyard_overlaps.append(f"{des1} <-> {des2}")
                violating_components.update((des1, des2))

    total = len(silk_overlaps) + len(silk_on_pads) + len(silk_on_vias) + len(courtyard_overlaps)
    return {
        "passed": total == 0,
        "totalViolations": total,
        "silkToSilk": silk_overlaps,
        "silkOnPad": silk_on_pads,
        "silkOnVia": silk_on_vias,
        "courtyardOverlaps": courtyard_overlaps,
        "violatingSilkIndices": violating_silk_indices,
        "violatingComponents": violating_components,
    }


def _draw_board(
    pcb: dict[str, Any],
    silks: dict[str, Any],
    audit: dict[str, Any],
    out_path: str,
    scale: float,
) -> None:
    outline_pts = pcb["outline"]["points"]
    xs, ys = zip(*outline_pts)
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)

    pad_px = 110
    w_img = int((maxx - minx) * scale) + 2 * pad_px
    h_img = int((maxy - miny) * scale) + 2 * pad_px

    def tx(x: float) -> int:
        return int(round((x - minx) * scale + pad_px))

    def ty(y: float) -> int:
        return int(round((maxy - y) * scale + pad_px))

    img = Image.new("RGB", (w_img, h_img), (18, 22, 26))
    draw = ImageDraw.Draw(img, "RGBA")

    # 1. Board green substrate
    if outline_pts:
        poly = [(tx(p[0]), ty(p[1])) for p in outline_pts]
        draw.polygon(poly, fill=(14, 68, 38, 255))

    # 2. Copper fills (thermal pads & Layer 12 cutouts)
    fills = pcb.get("copper", {}).get("fills", [])
    cutouts = []
    for fl in fills:
        layer = fl.get("layer")
        pts = fl.get("points") or []
        if not pts and fl.get("source"):
            src = fl["source"]
            if src and isinstance(src[0], list):
                src = src[0]
            i = 0
            while i < len(src):
                if (
                    isinstance(src[i], (int, float))
                    and i + 1 < len(src)
                    and isinstance(src[i + 1], (int, float))
                ):
                    pts.append([src[i], src[i + 1]])
                    i += 2
                else:
                    i += 1
        if not pts and fl.get("bbox"):
            b = fl["bbox"]
            pts = [
                [b["minX"], b["minY"]],
                [b["maxX"], b["minY"]],
                [b["maxX"], b["maxY"]],
                [b["minX"], b["maxY"]],
            ]
        if pts:
            poly = [(tx(p[0]), ty(p[1])) for p in pts]
            if layer == 12:
                cutouts.append(poly)
            elif layer == 1:
                draw.polygon(poly, fill=(185, 50, 48, 175), outline=(230, 80, 75, 255))
            elif layer == 2:
                draw.polygon(poly, fill=(45, 95, 180, 130), outline=(80, 140, 230, 220))

    # 3. Tracks (Bottom first, then Top)
    lines = pcb.get("copper", {}).get("lines", [])
    for layer_target, col in [(2, (60, 125, 220, 230)), (1, (215, 55, 52, 240))]:
        for ln in lines:
            if ln.get("layer") != layer_target:
                continue
            x1 = ln.get("startX", ln.get("x1"))
            y1 = ln.get("startY", ln.get("y1"))
            x2 = ln.get("endX", ln.get("x2"))
            y2 = ln.get("endY", ln.get("y2"))
            w = ln.get("lineWidth", ln.get("width", 12)) or 12
            if None not in (x1, y1, x2, y2):
                pw = max(2, int(round(w * scale)))
                draw.line([(tx(x1), ty(y1)), (tx(x2), ty(y2))], fill=col, width=pw)
                r = pw // 2
                draw.ellipse([tx(x1) - r, ty(y1) - r, tx(x1) + r, ty(y1) + r], fill=col)
                draw.ellipse([tx(x2) - r, ty(y2) - r, tx(x2) + r, ty(y2) + r], fill=col)

    # 4. Component courtyards & pads
    for idx, c in enumerate(pcb.get("components", [])):
        des = str(c.get("designator", c.get("id", f"C_{idx}")))
        b = c.get("bbox")
        if b:
            is_bad_comp = des in audit["violatingComponents"]
            cy_color = (255, 90, 30, 245) if is_bad_comp else (165, 210, 185, 190)
            draw.rectangle(
                [tx(b["minX"]), ty(b["maxY"]), tx(b["maxX"]), ty(b["minY"])],
                outline=cy_color,
                width=3 if is_bad_comp else 2,
            )
        for p in c.get("pads", []):
            px, py = p["x"], p["y"]
            w, h = p.get("width", 40), p.get("height", 40)
            shape = p.get("shape", ["RECT"])
            kind = shape[0] if isinstance(shape, list) and shape else "RECT"
            rx, ry = int(round(w * scale / 2)), int(round(h * scale / 2))
            if kind == "ELLIPSE":
                draw.ellipse([tx(px) - rx, ty(py) - ry, tx(px) + rx, ty(py) + ry], fill=(215, 175, 70, 255))
            else:
                draw.rectangle([tx(px) - rx, ty(py) - ry, tx(px) + rx, ty(py) + ry], fill=(215, 175, 70, 255))
            if p.get("hole"):
                hd = p["hole"][1] if isinstance(p["hole"], list) and len(p["hole"]) > 1 else 40
                hr = int(round(hd * scale / 2))
                draw.ellipse([tx(px) - hr, ty(py) - hr, tx(px) + hr, ty(py) + hr], fill=(18, 22, 26, 255))

    # 5. Vias
    for v in pcb.get("copper", {}).get("vias", []):
        vx, vy = v["x"], v["y"]
        vr = int(round(v.get("diameter", 24) * scale / 2))
        hr = int(round(v.get("holeDiameter", 12) * scale / 2))
        draw.ellipse([tx(vx) - vr, ty(vy) - vr, tx(vx) + vr, ty(vy) + vr], fill=(195, 200, 208, 255))
        draw.ellipse([tx(vx) - hr, ty(vy) - hr, tx(vx) + hr, ty(vy) + hr], fill=(18, 22, 26, 255))

    # 6. Mounting hole cutouts
    for poly in cutouts:
        draw.polygon(poly, fill=(18, 22, 26, 255), outline=(245, 210, 75, 255))

    # 7. Board outline border
    if outline_pts:
        poly = [(tx(p[0]), ty(p[1])) for p in outline_pts]
        draw.line(poly + [poly[0]], fill=(245, 210, 75, 255), width=3)

    # 8. Visible silkscreen texts (violating boxes highlighted in magenta)
    mono_font_path = _find_mono_font_path()
    font_cache: dict[int, Any] = {}

    def get_font(px_h: int):
        sz = max(12, int(round(px_h * 0.72)))
        if sz not in font_cache:
            if mono_font_path:
                try:
                    font_cache[sz] = ImageFont.truetype(mono_font_path, sz)
                except Exception:
                    font_cache[sz] = ImageFont.load_default()
            else:
                font_cache[sz] = ImageFont.load_default()
        return font_cache[sz]

    texts = silks["texts"]
    for idx, s in enumerate(texts):
        if not s.get("visible", True):
            continue
        b = s.get("bbox")
        txt = s.get("text", "")
        if b and (b["maxX"] > b["minX"] or b["maxY"] > b["minY"]):
            x0, y0 = tx(b["minX"]), ty(b["maxY"])
            x1, y1 = tx(b["maxX"]), ty(b["minY"])
            is_bad = idx in audit["violatingSilkIndices"]
            box_outline = (255, 50, 150, 250) if is_bad else (235, 240, 245, 190)
            box_fill = (255, 30, 120, 65) if is_bad else None
            draw.rectangle([x0, y0, x1, y1], fill=box_fill, outline=box_outline, width=2 if is_bad else 1)
            fnt = get_font(max(14, y1 - y0))
            draw.text((x0 + 3, y0 + 2), txt, fill=(245, 250, 255, 255), font=fnt)

    out_file = Path(out_path).resolve()
    out_file.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_file))
    print(f"Saved: {out_file}")


def render_pcb(
    dump_path: str,
    silk_path: str,
    out_path: str,
    scale: float = 1.4,
    report_json: str = "",
) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "status": "incomplete", "passed": False, "totalViolations": None, "inputErrors": [],
        "geometryModel": "Visible silk text and component/pad envelopes (axis-aligned), circular vias; units mil",
    }
    try:
        if not math.isfinite(scale) or scale <= 0:
            raise ValueError("scale must be a positive finite number")
        pcb = _extract_json(dump_path)
        silks = _extract_json(silk_path)
        audit = audit_redlines(pcb, silks)
        _draw_board(pcb, silks, audit, out_path, scale)
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        summary["inputErrors"].append(str(exc))
        print(f"[AUDIT] INCOMPLETE: {exc}")
    else:
        summary.update({k: v for k, v in audit.items() if k not in ("violatingSilkIndices", "violatingComponents")})
        summary["status"] = "passed" if audit["passed"] else "violations"
        print(f"[AUDIT] Geometric Red-Line Check: {summary['status'].upper()} ({summary['totalViolations']} violations)")
        for category in ("silkToSilk", "silkOnPad", "silkOnVia", "courtyardOverlaps"):
            for item in summary[category][:10]:
                print(f"  [!] {category}: {item}")

    if report_json:
        rep_file = Path(report_json).resolve()
        rep_file.parent.mkdir(parents=True, exist_ok=True)
        rep_file.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render EasyEDA Pro PCB dump + silkscreen to PNG and run red-line overlap checks."
    )
    parser.add_argument("dump_json", help="Path to easyeda pcb dump --include-copper JSON")
    parser.add_argument("silk_json", help="Path to easyeda pcb silk-list JSON")
    parser.add_argument("out_png", help="Output PNG path")
    parser.add_argument("--scale", type=float, default=1.4, help="Pixels per mil (default: 1.4)")
    parser.add_argument("--report-json", default="", help="Optional path to write JSON overlap report")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 for overlaps; an incomplete or unsupported export exits 2 in all modes",
    )
    args = parser.parse_args()
    summary = render_pcb(args.dump_json, args.silk_json, args.out_png, args.scale, args.report_json)
    if summary["status"] == "incomplete":
        return 2
    if args.strict and not summary["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
