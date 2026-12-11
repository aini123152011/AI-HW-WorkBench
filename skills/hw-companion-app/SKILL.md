---
name: hw-companion-app
description: Protocol-driven companion software development workflow (desktop CLI/GUI, Web dashboard, mobile app, or backend) for hardware products. Builds strictly against contracts/protocol.md with a hardware Mock simulator for parallel board-free development, automated protocol tests, and real-device end-to-end integration. Trigger when building host tools, dashboards, mobile apps, or test harnesses for a hardware product.
---

# Protocol-Driven Companion Software (`hw-companion-app`)

Develops the host/web/mobile/cloud software (`software/`) in parallel with hardware fabrication and firmware coding, anchored to `contracts/protocol.md`.

## Core Principle: Build & Test Before the PCB Arrives
Never wait weeks for PCB delivery to start software development:
1. Treat `contracts/protocol.md` as the strict API contract between `firmware/` and `software/`.
2. Build a **Hardware Mock Simulator** (`software/mock/`) on Day 1 that speaks the exact frames, telemetry rates, `selftest` responses, and error codes defined in `contracts/protocol.md`.
3. Keep transport (`Serial / BLE / WebSocket / MQTT / HTTP`) cleanly abstracted behind a `DeviceTransport` interface so switching from Mock → Real Hardware is a 1-flag toggle (`--mock` vs `--port /dev/tty...`).

## Recommended Directory Layout (`software/`)
```text
software/
├── protocol/   # Codec, frame parser/validator, error code map (100% matching contracts/protocol.md)
├── transport/  # Real transport adapters (Serial/BLE/HTTP/MQTT) + MockDeviceTransport
├── mock/       # Standalone simulated hardware device for UI dev, CI, and fault injection
├── app/        # User-facing CLI, Web UI, Desktop GUI, or Mobile app
└── tests/      # Automated protocol round-trip tests + fault-injection tests (disconnect, NACK, CRC err)
```

## 4-Step Software Development Workflow

### 1. Contract Verification & Codec Generation
- Read `spec.md` and `contracts/protocol.md`.
- Implement strict schema validation & typed codecs for every command, ack, telemetry event, and error code.
- Handle real-world hardware edge cases explicitly: partial packet reads, line framing splits, device reset mid-command, timeouts, auto-reconnect, and firmware version mismatch warnings.

### 2. Mock Simulator & Fault Injection
- Implement a runnable mock device that emits realistic telemetry and supports fault modes (sensor NACK, brownout warning, timeout, sudden unplug) so error UI and recovery flows are tested before physical boards exist.

### 3. Application & Diagnostic Views
- Include a built-in **Hardware Diagnostics / Bring-Up Panel** (or CLI subcommand) that calls the `info` and `selftest` commands from `contracts/protocol.md` — turning the companion app itself into a factory test & debugging tool during board bring-up!

### 4. Real-Hardware Integration & Acceptance
- Once physical boards pass `hw-firmware-bringup` Stage 4, switch from Mock to real hardware and verify:
  - Cold plug/unplug reconnection stability
  - Sustained telemetry throughput without dropped frames or memory leaks
  - End-to-end latency and error-code handling under real load
- Log any protocol ambiguities or hardware/software integration bugs into `audit/lessons.md` and keep `contracts/protocol.md` synchronized.
