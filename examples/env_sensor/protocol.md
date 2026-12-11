# 环境传感器联调协议

演练传输为 UTF-8 NDJSON，每行一帧。请求和应答由整数 `seq` 关联，设备通过 `ack` 回显指令。上位机按会话目标板版选择固定用例，允许收到带 `evt: telemetry` 的异步遥测帧。Mock 会话默认总超时为 5 秒，可通过 `--timeout` 调整；缺帧、错序号、重复应答和超时均返回非零状态。

```fabloom-protocol
{
  "version": "1.0",
  "errors": {"0": "成功", "1": "请求非法", "2": "预期外设无应答"},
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
        "i2c_addrs": {"type": "string[]", "required": true}
      },
      "errors": [1, 2]
    }
  }
}
```

`info` 的 `hw_rev` 来自引脚契约，`fw_ver` 标识固件构建，`protocol_ver` 标识设备实现的协议版本。`selftest` 的 `i2c_addrs` 为单总线 I²C0 的七位应答地址，按 `0xNN` 编码，顺序可变。每个正常关联的回复还带有 `ack`、整数 `seq` 和整数 `err`。`reply` 中的 `required` 用于 `err` 等于零的成功应答。`errors` 列出该命令能返回的非零错误码。额外回复字段可供新版固件扩展。

`err: 0` 表示指令执行成功。缺少预期外设时，设备报告收到应答的地址、`pass: false` 和 `err: 2`。指令无法解析时返回 `ack: error`、`err: 1`，无法识别请求序号时 `seq` 为 `null`。

`software/mock.py` 提供协议 1.0 的模拟设备构建 `0.1.0`。它读取项目引脚契约作为模拟配置。`software/cases.json` 保存上位机按板版独立维护的验收值，`software/host.py` 同时支持 Mock 和原始 NDJSON 回复回放。实板报文可使用同一组断言。
