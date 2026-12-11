---
name: hw-product-flow
description: End-to-end AI hardware and PCB product development SOP covering component sourcing, datasheet verification, KiCad/EasyEDA Pro schematic & PCB design, Ngspice simulation, visual audit loop, and independent read-only blind auditing. Trigger when starting a new hardware product, designing a PCB from scratch, auditing an existing board before fabrication, or coordinating multi-agent hardware design.
---

# Hardware Product Development Flow (`hw-product-flow`)

An agent-agnostic, end-to-end hardware product engineering workflow for **KiCad 10** and **EasyEDA Pro V4 (嘉立创 EDA 专业版)**.

## Core Operating Principles

1. **Single-Writer EDA Lock (单写多读)**
   - **Never allow two agents to mutate the same KiCad or EasyEDA document concurrently.** Concurrent writes corrupt coordinates, undo history, and trigger stale engine states (`staleRisk`).
   - Run **1 EDA Writer Agent** alongside parallel **Read-Only Specialist Agents** (component/datasheet researcher, Ngspice simulator, independent blind auditor).
2. **File-Based Handoffs (确定性文件交接)**
   - Every stage persists artifacts into the 6-directory project layout created by `scripts/init_hw_project.py`:
     - `spec.md` — Frozen requirements, power tree, mechanical limits, BOM table
     - `datasheets/` — Downloaded official manufacturer PDFs
     - `eda/` — EDA project files and read-only JSON dumps
     - `sim/` — Ngspice `.cir` netlists and simulation logs
     - `audit/` — Exported schematic/PCB PNGs and independent blind audit reports
     - `production/` — Final Gerber ZIP, BOM CSV, CPL CSV, 3D STEP
3. **Three Mandatory Human Approval Gates (三处人工卡口)**
   - Pause and get user sign-off after **Stage 1 (Spec + BOM Freeze)**, **Stage 2 (Schematic + SPICE Freeze)**, and **Stage 3 (PCB + Visual Audit + Blind Audit before Fab)**.

---

## 6-Stage End-to-End SOP

### Stage 1: Requirements, Sourcing & Datasheet Verification
1. Initialize the workspace via `scripts/init_hw_project.py` (if starting fresh) and populate `spec.md` using `templates/spec.template.md`.
2. Clarify any missing hard constraints upfront: input voltage/current, output rails & peak/continuous load, board size/thickness/layers, mounting holes, edge connector orientation, hand-solder (`0805`) vs JLCPCB Economic SMT (`0603`/`0805` Basic Parts), and target BOM cost.
3. Search real parts via `@jlcpcb/mcp` (`component_search`) or LCSC/DigiKey tools:
   - Prefer **JLCPCB Basic Parts** with healthy live stock for all SMD components.
   - Flag through-hole headers/connectors if they are Extended parts (recommend leaving unpopulated for hand-soldering on Economic PCBA).
4. **Download official manufacturer PDF datasheets** into `datasheets/` for every IC, LED, MOSFET, and connector. Extract and verify:
   - Exact physical pinout (top view) & polarity markers
   - Input/output voltage limits, dropout voltage, quiescent current
   - Output capacitor **capacitance & ESR stability window** (e.g., AMS1117 requires tantalum or series damping resistor `0.47–1Ω` with MLCC!)
   - Thermal resistance `RθJA` / `RθJC` & max `Tj`, and preliminary max continuous load current
   - Mechanical pin diagonal vs recommended PCB drill diameter
5. **GATE 1 — STOP & CONFIRM**: Present the block diagram, power tree, verified BOM table, and key datasheet constraints in `spec.md`. Wait for user approval before drawing schematics.

### Stage 2: Schematic Design & Pre-Fab Circuit Verification
1. Draw the schematic cleanly:
   - Signal & power flow **left-to-right**; **all power symbols upward, all GND symbols downward**.
   - Direct local wiring within functional modules; net labels across modules.
   - Explicitly name internal two-pin nets if cross-referenced in simulation/PCB (e.g., `LED1_N2`, `C3_ESR`).
   - Synchronize title block version (e.g., `V1.0`) with the planned PCB silkscreen version.
2. **Persistence & Native Check Gate**:
   - Save (`saved: true`) → reload → verify **Native ERC / `sch drc` = 0 violations** (`0 fatal / 0 error / 0 warn / 0 info`) and `floatingPinCount = 0` (`sch bridge-check` = 0 problem trees on EasyEDA).
3. **Visual Audit (Schematic)**:
   - Export PNG (`easyeda sch export-image` or KiCad `export_schematic_svg` → PNG) into `audit/` and inspect with multimodal vision.
   - Verify: 0 dead wire stubs, 0 overlapping labels/values, upright power flags, downward GND flags, clean whitespace.
4. **Ngspice Pre-Simulation (`sim/`)**:
   - Simulate critical analog/power subcircuits with `ngspice -b` (or `ngspice_con -b` on Windows):
     - `.OP` steady-state voltages, LED current, quiescent & resistor power dissipation
     - `.DC` input voltage sweep (dropout verification)
     - `.TRAN` startup & rated max load step (check overshoot, undershoot, ringing)
     - `.AC` PDN impedance (`10 Hz – 100 MHz`, check anti-resonance peaks)
5. **GATE 2 — STOP & CONFIRM**: Present schematic PNG, 0-ERC result, and SPICE numbers. Wait for user approval before PCB layout.

### Stage 3: PCB Layout, Routing, Copper Pour & Silkscreen
1. Sync schematic to PCB (`pcb import-changes` in EasyEDA or `sync_schematic_to_board` in KiCad) → save → reload.
2. **Mechanical First**:
   - Set compact rounded-corner board outline, mill corner mounting holes (`M2`/`M2.5`/`M3`), and place edge connectors on standard `100 mil (2.54 mm)` grids where breadboard compatibility helps.
   - Unify power/GND pin orientation across left/right headers (e.g., **Power on TOP square pad, GND on BOTTOM round pad**) for foolproofing.
3. **Placement**:
   - Place components left-to-right following signal/power flow; maintain clean courtyard separation (`≥15–25 mil`, **zero courtyard overlap**).
   - Keep decoupling capacitors close to IC power pins and align passives on uniform X/Y columns with consistent orientation.
4. **Routing, Thermal Copper & Pours**:
   - Route strictly horizontal, vertical, or exact **45°** segments (0 acute angles, 0 dangling segments, 0 tiny tilted `nonOrtho` segments).
   - Trace widths: signals `6–12 mil`, power trunks `20–40 mil`; add a dedicated solid Top thermal copper fill (`pcb fill create`) around LDO/regulator thermal tabs where dissipation warrants it.
   - Pour solid **Bottom GND plane** (unbroken single copper island) + Top GND pour + evenly distributed `12/24 mil` GND stitching vias next to every GND pad.
5. **Silkscreen Polish**:
   - Unify font height (`≥32 mil / 0.8 mm`) and stroke width (`≥6 mil / 0.15 mm`), upright (`rot=0`) or max 2 reading directions.
   - Center board title including version & rated current (e.g., `5V -> 3.3V LDO 0.5A v1.2`).
   - Label every connector pin on outer margins with **zero traces underneath**, plus LED `+`/`-` polarity.
6. **Persistence & Native DRC Gate**:
   - Always execute `save` (`saved: true`) → `doc reload` → **Native PCB DRC (`passed: true, violations: []`)**.

### Stage 4: Mandatory Visual Audit Loop (PCB)
- **NEVER declare completion based only on DRC/JSON.**
- Export a visual render into `audit/`:
  - EasyEDA Pro: if the window is visible use `pcb snapshot`; if `pageVisibility: "hidden"`, dump `--include-copper` + `pcb silk-list` and run `scripts/render_easyeda_pcb.py` (via KiCad's bundled Python `PIL` or any Python with Pillow).
  - KiCad: `export_pcb_svg` → PNG.
- Visually inspect the rendered PNG and reject if ANY of these appear:
  - Silkscreen-to-silkscreen overlap, silkscreen-on-pad, silkscreen-on-via, or silkscreen clipped by board edge
  - Courtyard overlap or visibly crowded clearances
  - Off-center title, ugly/unnecessary detours, or mismatched polarity markers
- Fix any visual defects → save → reload → re-verify DRC → re-render → re-inspect until spotless.

### Stage 5: Independent Read-Only Blind Audit (Subagent / Second Agent)
- Spawn a **fresh, zero-history, read-only subagent** (or hand off files to a different model) with **NO edits allowed**.
- Provide ONLY the exported snapshots (`eda/*.json`, `audit/*.png`, `datasheets/*.pdf`, `spec.md`) and `templates/audit_report.template.md`.
- Mandate the auditor to independently verify from original PDFs and raw PCB coordinates:
  1. Every IC/LED/connector physical top-view pinout & polarity against actual pad `(x, y)` coordinates and silkscreen
  2. Capacitor voltage rating, DC bias derating, and LDO ESR stability requirement
  3. IPC-2221 trace ampacity & IR drop at rated load
  4. Realistic `RθJA` thermal calculation using actual measured Top/Bottom copper area (`mm²`) → state exact safe continuous current at `Ta=25°C` and `Ta=40°C`
  5. Single-island GND pour continuity (0 floating islands), thermal spokes on all GND pads, and stitching via containment
  6. Minimum cross-net clearance, mounting-hole fastener head clearance, and through-hole pin diagonal vs drill fit
- Verdict must be `PASS`, `PASS WITH CONDITIONS`, or `FAIL`. Loop back and resolve any `FAIL` or unacceptable `CONDITIONS` before fabrication.

### Stage 6: Fabrication Package Export & Final Review
- Export JLCPCB-ready manufacturing files into `production/`: Gerber ZIP, BOM CSV (with LCSC C-numbers), CPL/Pick-and-Place CSV, and optional 3D STEP.
- Remind the user to visually double-check native 2D/3D Preview (confirming footprint-internal silkscreen like LED cathode marks and reminding that white Net/Pad labels in EasyEDA editor are non-printing overlays).
- **GATE 3 — STOP & CONFIRM**: Deliver final summary with clickable links to `spec.md`, `audit/`, `sim/`, and `production/`.

---

## Verified EDA CLI Pitfalls & Workarounds

### EasyEDA Pro V4 (`easyeda-agent` CLI)
- **Daemon**: Ensure `easyeda daemon start` is running (`python3 scripts/start_easyeda_daemon.py`) and EasyEDA Pro has the project open with `easyeda-agent-connector` connected.
- **Rotation**: Prefer writing `{"rotation": 180}` to a UTF-8 JSON file and passing `pcb modify --patch-file <file>` (avoids shell quote stripping across PowerShell/bash), then run a second `pcb modify --center --x ... --y ...`.
- **Silkscreen**: `pcb silk-set` requires `--ids` (plural), NOT `--id`; use `--ref board --align centerx` to mathematically center titles.
- **Schematic replace on rotated parts**: `sch replace` can trip a rotation-normalization guard (`90` vs `270`) on vertical passives; if so, use `sch prim-delete` + `sch place --lib ... --uuid ... --designator ... --unique-id ...` preserving the original `uniqueId` so `pcb import-changes` updates the footprint in place.
- **Wires**: `sch wire --points` requires a JSON array string (`"[x1,y1,x2,y2]"`). `pcb track` takes `--x1/--y1/--x2/--y2` (per segment, not `--points`). `pcb via` takes `--diameter` and `--hole`. `pcb pour` creates and rebuilds directly (no `create` subcommand); remove old pours with `pcb pour-delete --ids ...`.
- **Stale engine state (`staleRisk`)**: After `pcb import-changes`, `pcb modify`, `pcb via`, or `pcb pour`, always run `pcb save` → `doc reload` before trusting `pcb drc` or `pcb dump`.
- **Background window snapshot**: `pcb snapshot` refuses capture when `pageVisibility: "hidden"`. Use `pcb dump --include-copper` + `pcb silk-list` + `scripts/render_easyeda_pcb.py` for reliable visual auditing.
- **`pcb check` known false-positive**: Standard 2.54mm TH headers (`HDR-TH_2P-P2.54-V-M`) may trigger false `0.0mil drill clearance` warnings in `pcb check` (and 10× `holeGeometry.diameterMil` display bug); **Native `pcb drc`** is authoritative for clearance and netlist integrity.
- **Editor overlay vs real silkscreen**: White net/pad text (`+5V`, `GND`, `1`, `2`) in EasyEDA's editor is non-printing; only the yellow silkscreen layer prints on the physical PCB.

### KiCad 10 (`KiCAD-MCP-Server`)
- Enable **设置 → 偏好设置 → 插件 → 启用 KiCad API** (`Preferences → Preferences… → Plugins → Enable KiCad API`) in KiCad 10 and ensure the IPC socket is active.
- If `batch_connect` errors with `connections: null`, call `connect_to_net` per pin.
- Run `kicad-happy` (`kicad` + `emc --spice-enhanced` + `spice` + `bom`) before final Gerber/BOM/CPL export.
