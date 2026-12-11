"""Compare FabLoom's XY contracts to a KiCad IPC-2581C board viewed from above."""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from pathlib import Path


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"Expected a finite number, got {value!r}")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("Coordinate or tolerance is not finite")
    return value


def xy(element):
    return number(element.attrib["x"]), number(element.attrib["y"])


def read_board(path: Path):
    root = ET.parse(path).getroot()
    namespace = "{http://webstds.ipc.org/2581}"
    if root.tag != namespace + "IPC-2581" or root.get("revision") != "C":
        raise ValueError("Expected KiCad IPC-2581C")
    for element in root.iter():
        element.tag = element.tag.removeprefix(namespace)
    header = root.find("Ecad/CadHeader")
    if header is None or header.get("units") != "MILLIMETER":
        raise ValueError("IPC-2581 coordinates must be in millimeters")
    steps = root.findall("Ecad/CadData/Step")
    if len(steps) != 1 or steps[0].get("type") != "BOARD":
        raise ValueError("Expected one board step (panel coordinates are unsupported)")
    return steps[0]


def check_footprint_pose(component, expected):
    field = component.attrib["refDes"] + ".footprint_pose"
    if not isinstance(expected, dict) or expected.get("side") not in ("top", "bottom"):
        return {"check": field, "status": "missing", "detail": "Declare footprint_pose with side 'top' or 'bottom' and rotation_deg for the installed opening offset"}
    degrees = expected.get("rotation_deg")
    if type(degrees) not in (float, int) or not math.isfinite(degrees):
        return {"check": field, "status": "missing", "detail": "footprint_pose.rotation_deg must be a finite number in degrees"}

    side = {"F.Cu": "top", "B.Cu": "bottom"}.get(component.get("layerRef"))
    transforms = component.findall("Xform")
    if side is None or len(transforms) > 1:
        return {"check": field, "status": "missing", "detail": "Expected one placement on F.Cu or B.Cu with at most one IPC-2581 Xform"}
    try:
        rotation = number(transforms[0].get("rotation", "0")) if transforms else 0.0
    except ValueError as exc:
        return {"check": field, "status": "missing", "detail": f"Invalid IPC-2581 Xform.rotation: {exc}"}
    angle_delta = math.remainder(rotation % 360.0 - degrees % 360.0, 360.0)
    matches = side == expected["side"] and abs(angle_delta) <= 1e-6
    result = {"check": field, "status": "pass" if matches else "violation",
              "expected": {"side": expected["side"], "rotation_deg": degrees},
              "actual": {"side": side, "rotation_deg": rotation}, "delta_deg": angle_delta}
    if not matches:
        result["detail"] = "Placement changed; remeasure any nonzero opening offset in board coordinates before using it"
    return result


def compare_geometry(path: Path, contract: dict) -> list[dict]:
    if contract.get("units") != "mm" or contract.get("origin") != "pcb_bottom_left":
        raise ValueError("Expected a top-view pcb_bottom_left contract in mm")
    step = read_board(path)
    profiles = step.findall("Profile/Polygon")
    if len(profiles) != 1:
        raise ValueError("Expected one outer board profile")
    profile = profiles[0]
    if not len(profile) or profile[0].tag != "PolyBegin" or any(p.tag != "PolyStepSegment" for p in profile[1:]):
        raise ValueError("Unsupported board profile; expected a polygon exported by KiCad")
    points = [xy(p) for p in profile]
    if len(set(points)) < 3 or points[0] != points[-1]:
        raise ValueError("Empty or unclosed IPC-2581 board profile")
    xs, ys = zip(*points)
    origin_x, origin_y = min(xs), min(ys)
    tolerance = number(contract.get("eda_xy_tolerance_mm", 0.01))
    if tolerance < 0:
        raise ValueError("eda_xy_tolerance_mm must be nonnegative")
    checks = []

    def compare(field, expected, actual):
        expected = number(expected)
        delta = round(actual - expected, 9)
        checks.append({"check": field, "status": "pass" if abs(delta) <= tolerance else "violation",
                       "expected_mm": expected, "actual_mm": round(actual, 9), "delta_mm": delta,
                       "tolerance_mm": tolerance})

    for field, length in (("width_mm", max(xs) - origin_x), ("height_mm", max(ys) - origin_y)):
        compare("pcb." + field, contract["pcb"][field], length)

    components = {}
    for component in step.findall("Component"):
        ref = component.attrib["refDes"]
        location = component.find("Location")
        if location is None or ref in components:
            raise ValueError(f"Missing or ambiguous IPC-2581 placement for {ref}")
        x, y = xy(location)
        components[ref] = x - origin_x, y - origin_y, component

    for feature in contract.get("edge_features", []):
        ref = feature["designator"]
        if ref not in components:
            checks.append({"check": ref, "status": "missing", "detail": "No footprint with this designator"})
            continue
        offset = feature.get("opening_offset_board_xy_mm")
        if not isinstance(offset, list) or len(offset) != 2:
            checks.append({"check": ref, "status": "missing", "detail": "Declare opening_offset_board_xy_mm from the installed footprint origin to the opening center"})
            continue
        dx, dy = map(number, offset)
        x, y, component = components[ref]
        if dx or dy or "footprint_pose" in feature:
            pose = check_footprint_pose(component, feature.get("footprint_pose"))
            checks.append(pose)
            if pose["status"] != "pass" and (dx or dy):
                continue
        for axis, center in (("x", x + dx), ("y", y + dy)):
            field = f"center_{axis}_mm"
            compare(f"{ref}.{field}", feature[field], center)

    drills = [(x - origin_x, y - origin_y, number(hole.attrib["diameter"]), hole.get("platingStatus"))
              for hole in step.findall("LayerFeature/Set/Hole") for x, y in [xy(hole)]]
    for hole in contract.get("mounting_holes", []):
        ref = hole["id"]
        if ref not in components:
            checks.append({"check": ref, "status": "missing", "detail": "Mounting-hole footprint reference absent"})
            continue
        # IPC hole names are generated serials, not footprint references. Support centered round drills.
        x, y, _ = components[ref]
        candidates = [d for d in drills if math.hypot(d[0] - x, d[1] - y) <= 0.00001]
        if len(candidates) != 1:
            checks.append({"check": ref, "status": "missing", "detail": "Expected one round drill at the footprint origin"})
            continue
        x, y, diameter, plating = candidates[0]
        compare(f"{ref}.x_mm", hole["x_mm"], x)
        compare(f"{ref}.y_mm", hole["y_mm"], y)
        compare(f"{ref}.drill_mm", hole["drill_mm"], diameter)
        if "plated" in hole:
            expected = "PLATED" if hole["plated"] else "NONPLATED"
            checks.append({"check": f"{ref}.plating", "status": "pass" if expected == plating else "violation",
                           "expected": expected, "actual": plating})
    return checks
