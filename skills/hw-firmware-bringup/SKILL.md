---
name: hw-firmware-bringup
description: Contract-driven embedded firmware development and hardware bring-up workflow (ESP-IDF, STM32, PlatformIO, Arduino CLI, Zephyr). Generates BSP pin headers directly from contracts/pinmap.json, enforces MCU hardware safety guardrails (strapping pins, DMA, ISR, stack/power), and executes structured first-power-on bring-up and selftest verification. Trigger when writing embedded firmware, BSP/drivers, or bringing up a newly fabricated PCB.
---

# Contract-Driven Embedded Firmware & Bring-Up (`hw-firmware-bringup`)

Bridges fabricated hardware (`hardware/`) and companion software (`software/`) using `contracts/pinmap.json` and `contracts/protocol.md` as the single source of truth.

## 1. Contract-First Architecture (Zero Hardcoded Pins)
- **Single Source of Truth**: Every GPIO number, active level (`HIGH`/`LOW`), pull-up/down mode, I2C address, SPI frequency, and ADC divider ratio MUST come from `contracts/pinmap.json`.
- Run **`fabloom codegen`** (add `--python-bsp` for MicroPython / test harnesses) to deterministically generate `firmware/bsp/board_pins.h` from `contracts/pinmap.json` before writing any driver code, and verify zero drift with **`fabloom codegen --check`**.
- If firmware needs a pin reassigned (e.g., due to peripheral mux conflict), **update `contracts/pinmap.json` first**, run `fabloom validate --strict && fabloom codegen`, and notify the hardware stage immediately.

## 2. Clean 3-Layer Firmware Structure (`firmware/`)
```text
firmware/
├── bsp/        # Generated board_pins.h + clock, power, GPIO/I2C/SPI/UART/ADC init
├── drivers/    # Chip-specific drivers (sensors, displays, PMICs) — NO app logic
├── app/        # State machine, protocol handler (contracts/protocol.md), OTA, telemetry
└── bringup/    # Dedicated hardware selftest mode (serial banner, LED blink, I2C scan, ADC read)
```

## 3. Mandatory MCU Hardware Safety Guardrails
Before finalizing any firmware, audit these hardware-breaking pitfalls:
1. **Strapping & Boot Pins**: Never drive ESP32 (`GPIO0/2/12/15` or S3 `GPIO0/3/45/46`) or STM32 (`BOOT0/NRST/SWDIO/SWCLK`) into states that block flashing, brownout flash voltage, or disable SWD debug unless intentionally muxed with safe recovery.
2. **Interrupt Safety (ISR)**: No `printf`, `malloc`, blocking delays, I2C/SPI transfers, or non-ISR RTOS calls inside ISRs; use flags, ring buffers, or deferred task notifications.
3. **DMA & Memory Safety**: Align DMA buffers (`4/32-byte` cache-line aligned where required), place DMA buffers in DMA-capable RAM (e.g., not PSRAM/CCM), prefer static allocation over heap fragmentation.
4. **Power & Thermal Alignment**: Verify peak RF/motor/LED current does not exceed the LDO/buck safe continuous & transient limits documented in `spec.md` and `audit/*_audit_report.md`; configure unused GPIOs cleanly to prevent floating leakage in sleep mode.
5. **Protocol Compliance**: Implement every command, telemetry frame, error code, and `selftest` command defined in `contracts/protocol.md`.

## 4. Mandatory First-Power-On Bring-Up SOP (Do Not Skip!)
When new PCBs arrive from fabrication, execute in strict order:
1. **Cold Visual & Continuity Check (Power OFF)**:
   - Visually inspect IC pin-1 orientation, diode/LED polarity, tantalum/electrolytic polarity, and solder bridges under magnification.
   - Multimeter resistance check across every power rail to GND (`+5V↔GND`, `+3V3↔GND`): confirm no dead short before applying power.
2. **Current-Limited First Power-Up**:
   - Power from a bench supply with current limit set to `~50–100 mA` (above expected idle current).
   - Measure every rail voltage (`+5V`, `+3V3`) and idle current; check with oscilloscope for LDO oscillation/ringing at no-load.
3. **Flash & Run Bring-Up Selftest Firmware (`firmware/bringup/`)**:
   - Confirm USB/SWD enumeration and serial banner output.
   - Run automated `selftest` command: LED visual blink → I2C bus scan verifying every expected 7-bit address in `contracts/pinmap.json` ACKs → button/GPIO check → ADC rail/battery calibration check.
4. **Thermal & Load Stress Test**:
   - Run at rated continuous load (e.g., Wi-Fi TX or electronic load) for 10–15 min; measure regulator/MOSFET temperature and verify voltage droop stays within spec.
5. **Log Findings**:
   - Record every bring-up defect or workaround the same day in `audit/lessons.md` (with root cause: hardware vs firmware vs assembly).
