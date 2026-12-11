"""
High-resolution PCB visual audit renderer for EasyEDA Pro JSON dumps.

Renders:
  - Board outline & green substrate
  - Top/Bottom copper fills (e.g., thermal pads) & Layer 12 cutouts (mounting holes)
  - Top/Bottom copper tracks, SMD/TH pads & drills, stitching vias
  - Component courtyards
  - All visible silkscreen texts with exact bounding boxes

Usage:
  python render_easyeda_pcb.py <pcb_dump.json> <pcb_silks.json> <output.png> [--scale 1.4]

Note:
  Requires Pillow (`pip install pillow`). On machines with KiCad installed,
  KiCad's bundled Python typically already includes Pillow.
"""

import argparse
import json
import os
from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = [
    os.path.join(os.environ.get("WINDIR", ""), "Fonts", "consola.ttf"),
    "/System/Library/Fonts/Menlo.ttc",
    "/Library/Fonts/Courier New.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
]


def _extract_json(path: str):
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"No JSON object found in {path}")
    return json.loads(raw[start : end + 1])


def _find_mono_font_path():
    for candidate in FONT_CANDIDATES:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def render_pcb(dump_path: str, silk_path: str, out_path: str, scale: float = 1.4) -> None:
    pcb = _extract_json(dump_path)
    silks = _extract_json(silk_path)

    outline_pts = pcb.get("outline", {}).get("points", [])
    if outline_pts:
        xs = [p[0] for p in outline_pts]
        ys = [p[1] for p in outline_pts]
        minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    else:
        minx, maxx, miny, maxy = 0.0, 1500.0, 0.0, 680.0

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
    for c in pcb.get("components", []):
        b = c.get("bbox")
        if b:
            draw.rectangle(
                [tx(b["minX"]), ty(b["maxY"]), tx(b["maxX"]), ty(b["minY"])],
                outline=(165, 210, 185, 190),
                width=2,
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

    # 8. Visible silkscreen texts
    mono_font_path = _find_mono_font_path()
    font_cache = {}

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

    texts = silks.get("result", silks).get("texts", [])
    for s in texts:
        if not s.get("visible", True):
            continue
        b = s.get("bbox")
        txt = s.get("text", "")
        if b and (b["maxX"] > b["minX"] or b["maxY"] > b["minY"]):
            x0, y0 = tx(b["minX"]), ty(b["maxY"])
            x1, y1 = tx(b["maxX"]), ty(b["minY"])
            draw.rectangle([x0, y0, x1, y1], outline=(235, 240, 245, 190), width=1)
            fnt = get_font(max(14, y1 - y0))
            draw.text((x0 + 3, y0 + 2), txt, fill=(245, 250, 255, 255), font=fnt)

    img.save(out_path)
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Render EasyEDA Pro PCB dump + silkscreen to PNG.")
    parser.add_argument("dump_json", help="Path to easyeda pcb dump --include-copper JSON")
    parser.add_argument("silk_json", help="Path to easyeda pcb silk-list JSON")
    parser.add_argument("out_png", help="Output PNG path")
    parser.add_argument("--scale", type=float, default=1.4, help="Pixels per mil (default: 1.4)")
    args = parser.parse_args()
    render_pcb(args.dump_json, args.silk_json, args.out_png, args.scale)
