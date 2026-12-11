---
name: hw-enclosure-cad
description: Parametric mechanical enclosure design workflow for hardware products using CadQuery, OpenSCAD, or FreeCAD. Reads contracts/mechanical.json and the exported PCB 3D STEP model to produce manufacturable 3D-printable/CNC/molded enclosures (STL + STEP) with proper clearances, mounting bosses, connector cutouts, thermal vents, and visual assembly audits. Trigger when designing a case, housing, bracket, or enclosure for a PCB.
---

# Parametric Hardware Enclosure Design (`hw-enclosure-cad`)

Code-driven mechanical enclosure workflow anchored strictly to `contracts/mechanical.json` and `production/pcb_3d.step`.

## Core Principle: Code-Driven Parametric CAD
Prefer **CadQuery (Python)** or **OpenSCAD** (or FreeCAD Python scripting) over manual GUI clicking:
- Every dimension reads directly from `contracts/mechanical.json` (single source of truth).
- Changing a PCB dimension or connector position regenerates clean, watertight **STL** (3D printing) and **STEP** (CNC / injection molding / assembly inspection) deterministically.

## Mandatory Design Rules & Manufacturing Tolerances

| Feature | FDM 3D Print (Default) | SLA Resin | CNC / Injection Mold |
| --- | --- | --- | --- |
| Minimum Wall Thickness | `2.0 mm` (min `1.6 mm`) | `1.5 mm` | `1.5 mm` (+ draft `1–2°` for molding) |
| PCB X/Y Edge Clearance | `0.35–0.50 mm` per side | `0.25–0.35 mm` | `0.20–0.30 mm` |
| Two-Part Lid/Base Fit Gap | `0.25–0.35 mm` | `0.15–0.25 mm` | `0.10–0.15 mm` |
| Connector Cutout Margin | `+0.40–0.60 mm` per side | `+0.30 mm` | `+0.25 mm` |
| M2 Heat-Set Insert Boss | Hole `Ø3.2 mm`, Boss OD `≥6.0 mm` | Hole `Ø3.2 mm`, Boss OD `≥6.0 mm` | Threaded insert / tapped boss |
| M2 Self-Tapping Screw Boss | Pilot `Ø1.7 mm`, Boss OD `≥4.8 mm` | Pilot `Ø1.8 mm`, Boss OD `≥4.8 mm` | M2 brass insert recommended |

## 5-Step Enclosure Workflow

### 1. Contract & 3D PCB Verification
- Read `contracts/mechanical.json` and confirm `production/pcb_3d.step` matches:
  - Exact PCB outline (`width_mm`, `height_mm`, `corner_radius_mm`, `thickness_mm`)
  - Exact mounting hole coordinates (`x_mm`, `y_mm`) and fastener head keepout diameter
  - Every edge feature (`USB-C`, buttons, switches, LED light-pipe position, pin headers) with Z-height above PCB surface
  - Tallest top and bottom component Z-heights (`max_component_height_top_mm`, `bottom_mm`)

### 2. Architecture & Assembly Design
- Decide split-line and fastening strategy:
  - **Bottom Tray + Top Lid** with stepped lip (`0.3 mm` clearance) to hide seams and resist dust
  - **PCB Mounting**: standoffs supporting PCB bottom (`≥2.5 mm` clearance if through-hole solder tails exist on bottom!) + bosses aligned to PCB mounting holes
  - **Connector Access**: recess around USB-C plug overmold (`≥12 × 7 mm` outer plug boot pocket if wall is thick!)
  - **Buttons & LEDs**: cantilever flex-button or separate printed cap with `0.3 mm` radial clearance; `Ø1.5–2.0 mm` light-pipe hole or thin translucent window over LEDs
  - **Thermal & RF**: add convection slots above hot regulators/inductors; **keep metal fasteners and conductive parts out of RF antenna zones**

### 3. Parametric Implementation (`enclosure/`)
- Run **`fabloom codegen`** first so `enclosure/mechanical_params.py` (CadQuery / FreeCAD) and `enclosure/mechanical_params.scad` (OpenSCAD) stay 100% synchronized with `contracts/mechanical.json`.
- Import `mechanical_params` in `enclosure/enclosure.py` or `include <mechanical_params.scad>` in `enclosure/enclosure.scad` instead of hardcoding dimensions; run `fabloom codegen --check` before export to verify zero contract drift.
- Export cleanly to `production/`:
  - `production/enclosure_base.stl` & `production/enclosure_lid.stl` (oriented flat on build plate, minimal/zero supports!)
  - `production/enclosure_assembly.step` (with PCB positioned inside for interference inspection)

### 4. Automated Geometry & Visual Audit Gate
- Verify watertight manifold meshes (0 non-manifold edges, positive volume).
- Check **3D Boolean Interference** (CadQuery `.intersect()` or FreeCAD check) between PCB+components and base/lid = **0 mm³ overlap**!
- Render multi-angle views (top, bottom, isometric, cross-section through USB/mounting boss) into `audit/enclosure_*.png` and visually inspect before delivery.

### 5. Print-Fit Feedback Loop
- After the first physical 3D print test-fit, log any tight cutouts, warped walls, or boss misalignment into `audit/lessons.md`, adjust parametric tolerances in `contracts/mechanical.json`, and regenerate.
