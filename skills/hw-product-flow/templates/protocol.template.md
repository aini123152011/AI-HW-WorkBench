# 软硬通信协议契约（contracts/protocol.md）

> **项目名称**：`<Project Name>`  
> **协议版本**：`v1.0`  
> **适用双方**：`firmware/`（嵌入式固件） ↔ `software/`（上位机 / App / Web / 云端）

---

## 1. 传输通道与参数
- **物理/无线通道**：（如 `USB CDC 虚拟串口 115200 8N1` / `BLE GATT` / `Wi-Fi MQTT` / `HTTP REST`）
- **编码格式**：（如 `换行分隔 JSON (NDJSON)` / `定长二进制帧 + CRC16`）
- **心跳与超时**：心跳周期 `___ s`，指令响应超时 `___ ms`，重连策略 `___`

## 2. 指令与数据帧定义

### 2.1 查询设备信息（Host → Device）
```json
{ "cmd": "info", "seq": 1 }
```
响应：
```json
{ "ack": "info", "seq": 1, "hw_rev": "v1.0", "fw_ver": "0.1.0", "uptime_s": 120, "err": 0 }
```

### 2.2 遥测数据上报（Device → Host）
```json
{ "evt": "telemetry", "ts_ms": 120000, "vbat_mv": 3950, "temp_c": 24.6, "rh_pct": 48.2 }
```

### 2.3 Bring-Up 自检指令（用于产测与首次点亮）
```json
{ "cmd": "selftest", "seq": 2 }
```
响应：
```json
{ "ack": "selftest", "seq": 2, "i2c_addrs": ["0x44"], "v3v3_mv": 3302, "pass": true }
```

## 3. 错误码约定
| 错误码 | 含义 | 处理建议 |
| --- | --- | --- |
| `0` | 成功 | - |
| `1` | 参数非法 / JSON 解析失败 | 检查字段与范围 |
| `2` | 传感器无应答（I2C NACK） | 排查硬件焊接/上拉/地址 |
| `3` | 电源欠压或过温告警 | 降载或停机保护 |

## 4. 无板联调 Mock 约定
- `software/` 必须提供基于本协议的 Mock 模拟器（虚拟串口 / 本地 WebSocket / Fake BLE），在 PCB 未回板前即可完成 UI 与协议联调及自动化测试。
