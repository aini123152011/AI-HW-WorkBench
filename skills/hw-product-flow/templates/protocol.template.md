# 软硬通信协议契约（contracts/protocol.md）

> **项目名称**：`<Project Name>`  
> **适用双方**：`firmware/`（嵌入式固件） ↔ `software/`（上位机 / App / Web / 云端）

---

## 1. 传输通道与参数
- **物理/无线通道**：（如 `USB CDC 虚拟串口 115200 8N1` / `BLE GATT` / `Wi-Fi MQTT` / `HTTP REST`）
- **编码格式**：（如 `换行分隔 JSON (NDJSON)` / `定长二进制帧 + CRC16`）
- **心跳与超时**：心跳周期 `___ s`，指令响应超时 `___ ms`，重连策略 `___`

## 2. 指令与数据帧定义

以下示例取自板版 `v1.0`、U2 地址为 `0x44` 的假设场景。`hw_rev` 来自 `contracts/pinmap.json` 的 `revision`，`fw_ver` 来自固件构建版本，`protocol_ver` 由通信双方约定。板版或固件版本可以单独升级。归档报文时应注明适用板版和数据来源。

### 2.1 查询设备信息（Host → Device）
```json
{ "cmd": "info", "seq": 1 }
```
响应：
```json
{ "ack": "info", "seq": 1, "hw_rev": "v1.0", "fw_ver": "0.1.0", "protocol_ver": "1.0", "uptime_s": 120, "err": 0 }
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
{ "ack": "selftest", "seq": 2, "i2c_addrs": ["0x44"], "v3v3_mv": 3302, "pass": true, "err": 0 }
```

`i2c_addrs` 记录本次在约定总线上收到应答的七位地址。设备发现约定外设缺失时返回 `pass: false` 和 `err: 2`。上位机按板版选择独立确认的验收样本并核对地址。存在多条 I²C 总线的产品应在报文中标明总线。

## 3. 可执行的协议定义

对上面的请求/应答协议，使用单个 `fabloom-protocol` 代码块维护字段和错误码。既有纯文本协议可继续保留。`version` 是通信协议版本字符串。已关联的回复用 `ack` 回显命令，`seq` 是整型请求序号，`err` 是整型错误码，0 表示成功。命令的 `reply` 声明成功回复字段，支持 `integer`、`number`、`string`、`boolean` 及对应的一维数组（如 `string[]`）。`required` 指明是否必填；数字或数字数组的 `unit` 可填写工程单位。新增的回复字段可兼容旧消费者。命令的可选 `errors` 列出允许的非零错误码，省略时可使用全局表中的任意错误码。

```fabloom-protocol
{
  "version": "1.0",
  "errors": {"0": "成功", "1": "参数非法", "2": "传感器无应答", "3": "欠压或过温"},
  "commands": {
    "info": {
      "reply": {
        "hw_rev": {"type": "string", "required": true},
        "fw_ver": {"type": "string", "required": true},
        "protocol_ver": {"type": "string", "required": true},
        "uptime_s": {"type": "integer", "required": false, "unit": "s"}
      },
      "errors": [1]
    },
    "selftest": {
      "reply": {
        "pass": {"type": "boolean", "required": true},
        "i2c_addrs": {"type": "string[]", "required": true},
        "v3v3_mv": {"type": "integer", "required": false, "unit": "mV"}
      },
      "errors": [1, 2, 3]
    }
  }
}
```

## 4. 无板联调 Mock 约定
- `software/` 必须提供基于本协议的 Mock 模拟器（虚拟串口 / 本地 WebSocket / Fake BLE），在 PCB 未回板前即可完成 UI 与协议联调及自动化测试。
