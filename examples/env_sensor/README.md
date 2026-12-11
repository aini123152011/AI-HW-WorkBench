# 两版温湿度板的离线联调

假设一次改版将 U2 的七位地址从 `0x44` 改为 `0x45`，同时将左边 USB 开口 J1 沿 Y 轴移动 2 mm。用 Python 3.9 或更高版本，从 FabLoom 目录运行以下命令。每次 `prepare` 使用一个新的项目目录，生成前执行严格契约校验。

```sh
python examples/env_sensor/prepare.py A ../sensor-a
python examples/env_sensor/prepare.py B ../sensor-b
python hw.py codegen ../sensor-b --check --python-bsp
python ../sensor-a/software/host.py A --mock ../sensor-a
python ../sensor-b/software/host.py B --mock ../sensor-b
```

两次联调均应返回 `PASS (mock)`。检查工程里的 `firmware/bsp/board_pins.h`，A 版的 `I2C_ADDR_U2` 为 `0x44`，B 版为 `0x45`。结构脚本导入 `enclosure/mechanical_params.py` 后，J1 的 `center_y_mm` 分别为 `17.5` 和 `19.5`。两版使用同一协议和固件模拟程序。模拟设计没有对应可采购料号。

运行下面两条命令，第一条模拟 B 版 U2 不应答，返回 `err=2`；第二条让 B 版验收用例连接 A 版设备，返回 `info.hw_rev` 不符。两条命令均以非零状态退出。

```sh
python ../sensor-b/software/host.py B --mock ../sensor-b --missing U2
python ../sensor-b/software/host.py B --mock ../sensor-a
```

`software/cases.json` 保存独立的 A/B 版验收样本，Mock 按当前工程的 `contracts/pinmap.json` 回应。可在临时 B 版工程里将 U2 地址改回 `0x44` 但保留板版 `v1.1`，然后重新启动第一组的 B 版联调。即使设备回报 `pass: true`，上位机仍应给出期望 `0x45`、收到 `0x44`。用 `codegen --check` 可以同时定位到 BSP 尚未跟随契约更新。

真实设备实现协议后，可发送 `cases.json` 中的两条请求，把回复按一行一帧保存，再运行 `python ../sensor-b/software/host.py B --responses capture.ndjson`。`PASS (replay)` 只表示该文件符合字段和地址用例。真实装壳、供电、温升和总线波形需要独立测量与记录。详见 [示例规格](spec.md) 和 [通信协议](protocol.md)。
