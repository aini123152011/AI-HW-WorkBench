---
name: hw-product-flow
description: Full-lifecycle hardware product orchestrator and PCB engineering SOP covering co-design contract freeze (spec, pinmap, mechanical, protocol), component sourcing, datasheet verification, KiCad/EasyEDA Pro schematic & PCB design, Ngspice simulation, visual audit loop, 5-domain independent blind audit, and lessons capture. Trigger when starting a complete hardware product or designing/auditing a PCB.
---

# Full-Product Orchestrator & Hardware PCB Flow (`hw-product-flow`)

An agent-agnostic, cross-platform orchestrator for end-to-end physical products (**Hardware PCB + Enclosure CAD + Embedded Firmware + Companion Software**) and the complete PCB engineering SOP for **KiCad 10** and **EasyEDA Pro V4**.

## Architecture: 4 Orthogonal Skills + 3 Shared Contracts

Every full-stack hardware product stays synchronized through **3 contract files** under `contracts/`:
- `contracts/pinmap.json` — Hardware PCB ↔ Embedded Firmware (`hw-firmware-bringup`)
- `contracts/mechanical.json` — Hardware PCB ↔ Mechanical Enclosure (`hw-enclosure-cad`)
- `contracts/protocol.md` — Embedded Firmware ↔ Companion App/Web/Host (`hw-companion-app`)

**Concurrency Rule (Single-Writer EDA Lock):**
- Never allow two agents to edit the same KiCad or EasyEDA document simultaneously.
- Once Stage 0 freezes `spec.md` + `contracts/`, 4 disciplines CAN execute safely in parallel in separate folders: `hardware/` (1 EDA writer), `firmware/`, `software/`, and `enclosure/` (once PCB dimensions/`board.step` are finalized).

---

## Stage 0: Co-Design Alignment & Contract Freeze
1. Initialize the workspace via `fabloom init` (or `fabloom new <path> --embed-skill` / `python3 hw.py init`).
2. **Adaptive Discovery (only when user requirements are incomplete)**: Ask concise, high-signal hardware/firmware questions (1–2 per turn) covering only the missing boundaries:
   - Input supply & worst-case voltage drop (e.g., USB cable droop or Li-ion `3.0–4.2V`)
   - Continuous vs peak current (e.g., Wi-Fi/BLE TX bursts) & enclosure thermal environment
   - Target PCB size, mounting holes, connector faces, and component height limits
   - Protection & compliance needs (ESD, reverse-polarity, fuse, battery NTC/protection)
   - Assembly method (hand-solder `0805` vs JLCPCB Economic SMT `0603`/`0805` Basic Parts) & BOM budget
   - MCU/firmware framework & companion software/protocol needs
3. Present 2–3 viable architecture/chip trade-offs when choices are non-obvious.
4. Freeze **`spec.md`** + **`contracts/pinmap.json`** + **`contracts/mechanical.json`** + **`contracts/protocol.md`** + verified BOM (checking live JLCPCB Basic Part stock & downloading official PDF datasheets into `datasheets/`).
5. Run **`fabloom validate --strict`** (0 errors, 0 unfilled `<...>` placeholders) and **`fabloom codegen`** to generate `firmware/bsp/board_pins.h` and `enclosure/mechanical_params.{scad,py}`.
6. **GATE 1 — STOP & CONFIRM** before schematic entry.

## Stage 1: Schematic Design & Ngspice Pre-Verification
1. Draw clean left-to-right schematics (all power symbols upright, all GND downward; explicit names for key internal nets; title block version synchronized with PCB).
2. Verify **Native ERC / `sch drc` = 0 violations** (`floatingPinCount = 0`, `sch bridge-check` = 0 on EasyEDA) after save + reload.
3. **Visual Audit (Schematic)**: Export PNG into `audit/` and inspect visually (0 dead stubs, 0 overlapping labels).
4. **Ngspice Pre-Simulation (`hardware/sim/`)**: Run `.OP`, `.DC` (dropout), `.TRAN` (startup + rated max load step), and `.AC` (PDN impedance) via `ngspice -b` / `ngspice_con -b`.
5. **GATE 2 — STOP & CONFIRM** before PCB layout.

## Stage 2: PCB Layout, Thermal Copper, Routing & Silkscreen
1. Sync schematic → PCB → save → reload.
2. Lock board outline, rounded corners, mounting holes, and edge connectors to match `contracts/mechanical.json` (align pin headers on `100 mil / 2.54 mm` pitch with uniform Power-top / GND-bottom polarity).
3. Place components following signal flow with zero courtyard overlap; route strictly horizontal, vertical, or exact **45°** segments (`6–12 mil` signal, `20–40 mil` power).
4. Add solid Top thermal copper fills around dissipating tabs (`RθJA` sized for rated load), unbroken Bottom GND plane, Top GND pour, and `12/24 mil` GND stitching vias.
5. Align upright silkscreens (`≥32 mil` height, `≥6 mil` stroke, 0 pad/via/text overlap), centered board title with rated current & version, and outer-margin connector labels with zero traces underneath.
6. Run `save` (`saved: true`) → `doc reload` → **Native PCB DRC (`passed: true, violations: []`)**.

## Stage 3: Mandatory Visual Audit Loop (PCB)
- **Never stop at JSON/DRC.** Export rendered PCB PNG into `audit/` (EasyEDA: `pcb snapshot` or `pcb dump --include-copper` + `pcb silk-list` + `fabloom render <dump.json> <silks.json> audit/pcb_visual.png --strict`; KiCad: `export_pcb_svg` → PNG).
- `fabloom render --strict` automatically checks and highlights silkscreen-to-silkscreen, silkscreen-to-pad, silkscreen-to-via, and courtyard overlaps in magenta/orange; also visually inspect every pad, via, courtyard, trace, polarity mark, and silkscreen box. Fix any defect → save → reload → DRC → re-render until spotless.

## Stage 4: 5-Domain Independent Read-Only Blind Audit
Run `fabloom validate --strict` and `fabloom codegen --check` first, then spawn a **fresh, zero-history, read-only subagent** using `templates/audit_report.template.md` against `datasheets/*.pdf`, `contracts/*`, `hardware/eda/*.json`, and `audit/*.png` to verify:
1. **MCU Boot & Peripherals**: BOOT/EN/Strapping pull states, reset circuit, crystal load caps, debug header, 100% match to `contracts/pinmap.json`.
2. **Power Tree, ESR & Battery Safety**: Dropout margin at worst-case `Vin_min`, output capacitor ESR window (e.g., AMS1117 damping), reverse-polarity/overcurrent protection, battery NTC & protection IC if applicable.
3. **Signal Integrity & ESD**: USB 90Ω diff pair + CC `5.1kΩ`, I2C pull-up sizing, SPI series damping, ESD placement between connector and IC.
4. **Ampacity & Thermal Limits**: IPC-2221 trace ampacity & IR drop, measured Top/Bottom copper area (`mm²`), realistic `RθJA`, safe continuous current at `Ta=25°C` and `Ta=40°C`, MOSFET gate/flyback protection.
5. **Mechanical & Fab Readiness**: Minimum cross-net clearance, single-island GND pour continuity (0 floating islands), mounting-hole fastener head clearance, connector mating clearance, drill-to-pin diagonal fit, 100% match to `contracts/mechanical.json`.

Resolve any `FAIL` or unacceptable `CONDITIONS` before export.

## Stage 5: Manufacturing Export & Cross-Discipline Handoff

1. Reconcile intended pin and dimension changes with `contracts/pinmap.json` and `contracts/mechanical.json`. Run `fabloom validate --strict`, `fabloom codegen`, and `fabloom codegen --check` in the product root. Include `--python-bsp` in the last two commands for products that ship the Python BSP.
2. For a KiCad 10 assembly board, save the PCB, same-stem root schematic and project together. Run `fabloom doctor --workflow fabrication`, then `fabloom capture --board hardware/eda/board.kicad_pcb` with the actual project-relative board path. Read `audit/fabrication/latest.json` for the capture ID. Open `schematic.pdf`, `top.svg`, `bottom.svg` and `board.step` from that capture. Check native ERC/DRC, model completeness, connector position and assembly clearance. For EasyEDA, save and reload the design, run its native ERC/DRC, review its exports and use `fabloom render --strict` with the PCB dump, silk JSON and output PNG.
3. For the KiCad capture, run `fabloom verify --stage fabrication --json`. The first check can report a missing engineering review. Record the capture ID, reviewer, decision (`approved` or `hold`) and supporting notes in `audit/fabrication-review.json`, then rerun `verify`. Resolve missing, stale or out-of-tolerance items and review a new capture after design changes. Verification can run on a Python-only machine with the current product sources, contracts, generated files and capture package.
4. Prepare `production/` from the reviewed revision. Include the Gerbers and drills, BOM with approved purchasing part numbers, placement CSV and `production/pcb_3d.step`. Check the fabricator's and assembler's layer, side, rotation and BOM conventions. Hand the STEP to `hw-enclosure-cad`, the updated pins to `hw-firmware-bringup`, and the applicable protocol to `hw-companion-app`.
5. **GATE 3 — STOP & CONFIRM** before ordering fab/PCBA.

## Stage 6: Lessons Capture (Continuous Learning)
- After every fab, SMT, enclosure test-fit, or bring-up discovery, append the same-day entry (`Date | Discipline | Failure | Root Cause | Permanent Rule`) to `audit/lessons.md`. Promote cross-project lessons into `AGENTS.md`.

---

## Verified EDA CLI Pitfalls
- **EasyEDA Pro V4**: Run `fabloom daemon` (or `python3 hw.py daemon`) first; use `--patch-file` for `pcb modify` rotation; `pcb silk-set` takes `--ids` (plural) and supports `--ref board --align centerx`; `sch wire --points` requires JSON array; `pcb track` takes `--x1/--y1/--x2/--y2`; always `save → doc reload` before trusting `pcb drc`/`dump`; use `fabloom render --strict` when window is backgrounded; ignore `pcb check` false-positive `0.0mil drill clearance` on 2.54mm TH headers when Native `pcb drc` passes; white net/pad text in EasyEDA editor is non-printing (yellow = real silkscreen).
- **KiCad 10**: Enable **设置 → 偏好设置 → 插件 → 启用 KiCad API** (`Preferences → Preferences… → Plugins → Enable KiCad API`); if `batch_connect` fails, call `connect_to_net` per pin; run `kicad-happy` (`kicad` + `emc --spice-enhanced` + `spice` + `bom`) before export.
