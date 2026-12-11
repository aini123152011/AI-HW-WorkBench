<div align="center">

<img src="./assets/banner.svg" alt="FabLoom — Full-Stack AI Hardware Product Workbench" width="100%" />

<br />

[![CI](https://github.com/aini123152011/Fabloom/actions/workflows/ci.yml/badge.svg)](https://github.com/aini123152011/Fabloom/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-0.3.0-10b981.svg)](./package.json)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-0ea5e9.svg)](#)
[![Node](https://img.shields.io/badge/node-%3E%3D18-339933.svg)](https://nodejs.org/)
[![Python](https://img.shields.io/badge/python-%3E%3D3.9-3776ab.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-f59e0b.svg)](./LICENSE)

**跨平台 · 零本机硬编码路径 · 开放标准（`SKILL.md` / `AGENTS.md` / `mcpServers`）的软硬一体 AI 研发工作台**

兼容 **Antigravity** · **Claude Code** · **Codex** · **Cursor** · **Gemini CLI** · **OpenCode**

[快速上手](#-30-秒快速上手) · [两版板卡离线联调](./examples/env_sensor/README.md) · [KiCad 投板交接](./docs/fabrication.md) · [CLI 命令速查](#-cli-命令速查) · [架构与适用场景](./docs/architecture-review.md)

</div>

---

## ✨ 核心亮点

FabLoom 帮助做板、写固件、画外壳和写上位机的人使用同一版接口定义。例如改版时，固件工程师可以从契约更新传感器地址，结构工程师可以把 USB 开口中心与实际 PCB 比对。小团队可以从已有 KiCad 工程接入，也可以先用离线样例熟悉流程。

| 工程痛点 | FabLoom 解决方案 |
| :--- | :--- |
| **软硬结构四端脱节** | `fabloom validate --strict` 检查引脚、I²C 地址、安装孔与板边开口范围；具体封装可登记经原厂手册核对的引脚清单。有配套软件时，固件与上位机共享 `protocol.md`。 |
| **手写引脚与尺寸易错** | **确定性代码生成（`fabloom codegen`）**：一键从契约生成固件 `firmware/bsp/board_pins.h` 与参数化外壳常量 `enclosure/mechanical_params.{py,scad}`，支持 `--check` 零漂移校验。 |
| **投板时交错版本** | KiCad 10 的 `capture` 从同一次设计采集 ERC、含原理图一致性的 DRC、装配与制板导出和目审图。`verify` 复查输入和导出摘要、机械 XY 差值、工程评审记录。[投板交接指南](./docs/fabrication.md) |
| **丝印干涉与视觉漏检** | EasyEDA 的 `render --strict` 以导出几何估算丝印文字、焊盘、过孔和器件外框的重叠；输入缺失会单独报告。工程师还需回到原生规则和目审图复核。 |
| **投板前的跨专业评审** | 工作流提供 MCU 启动、电源、SI/ESD、功率与热、结构避让五项评审提纲，供团队或独立审查者对照手册、设计和仿真结果填写。[评审流程](./skills/hw-product-flow/SKILL.md) |
| **等板回厂才写上位机** | 参考工程演示用同一上位机验收 A/B 板、注入传感器无响应，并回放按行记录的协议回复。[离线示例](./examples/env_sensor/README.md) |

---

## 🧭 全链路架构：3 份契约 + 4 条并行产线

<div align="center">

<img src="./assets/architecture.svg" alt="FabLoom 全链路架构：3 份唯一契约驱动 4 条正交并行产线" width="100%" />

</div>

---

## 🚀 30 秒快速上手

### 1. 全局安装 CLI

```bash
# 从克隆的 FabLoom 仓库根目录安装当前工作树的 CLI
npm install -g .

# 也可直接安装 GitHub 上的版本
# npm install -g github:aini123152011/Fabloom

# 发布至 npmjs.com 后亦可直接安装或 npx 免装运行：
# npm install -g fabloom
```

安装后自动注册跨平台全局命令 **`fabloom`**（同时提供短别名 **`fl`** 与 **`hw`**）。

### 2. 新建或接入产品工程

```bash
# 建工程前检查契约校验和代码生成所需的 Python
fabloom doctor --workflow contracts

# 从 FabLoom 仓库根目录执行，在相邻目录建立产品工程
fabloom init ../my_sensor_v1
```

初次接入已有产品，可以在产品根目录运行 `fabloom init`。它补齐缺失的契约模板、派生文件和项目内嵌的规则与技能。填好实际型号、板框、安装孔及协议后，运行 `fabloom validate --strict`，再用 `fabloom codegen` 同步固件和外壳参数。后续可在 CI 运行 `fabloom codegen --check` 检查漂移。需要在本机多个工程共享技能时，可单独运行 `fabloom install --mode global --include-external`。

`--include-external` 按完整 Git 提交取回 `pcb-layout-design` 和 `kicad-happy`，按 SHA-256 校验 `easyeda-api` 发布包，再用包内的 `package-lock.json` 和 `npm ci` 恢复桥接程序依赖。项目记录所用 FabLoom 源码提交或已发布的精确 npm 版本后，换机可从同一版清单恢复。`fabloom install --mode global --include-external --dry-run` 可离线查看各项锁定值及 `easyeda-agent` 的单独安装命令。[依赖清单](./skills.manifest.json)

没有配套软件的产品可以在 `contracts/scope.json` 声明 `{"companion": false, "reason": "设备仅亮灯告警，所有操作通过本地按键完成"}`。校验器随后只要求规格书、引脚和机械契约；已有工程默认仍检查通信协议。封装核对可在 `pinmap.json` 的 `mcu.reviewed_pinout` 内记录 `part`、`package`、`source` 和 `pins`。`source` 可填写手册版本、页码和表号，校验器据此核查所声明的型号、封装和使用的引脚名，手册内容由设计者核实。

对使用 `ack`、`seq`、`err` 回应的 JSON 命令协议，可在 `contracts/protocol.md` 选择加入一个 `fabloom-protocol` 代码块，声明协议版本、命令、成功应答字段的类型和必填性、物理量单位与错误码。`fabloom validate --strict` 会报告矛盾或缺失定义的字段路径。下方示例的上位机直接读取该块检查 Mock 和回放帧，例如 `uptime_s` 需要整数，传入 `true` 会在 `info.uptime_s` 报错。板版和预期传感器地址由独立验收用例维护。已有纯 Markdown 协议沿用原检查。[协议模板](./skills/hw-product-flow/templates/protocol.template.md)

### 3. 在离线示例里验证一次改版

从 FabLoom 仓库根目录运行以下命令，目标使用一个尚未存在的目录。

```bash
python examples/env_sensor/prepare.py B ../sensor-b
python hw.py codegen ../sensor-b --check --python-bsp
python ../sensor-b/software/host.py B --mock ../sensor-b
```

预期输出包含 `PASS (mock)`。B 版把 U2 的七位 I²C 地址从 `0x44` 改为 `0x45`，J1 的开口沿 Y 移动 2 mm。这个虚拟器件样例可以检验固件头文件、CAD 参数和上位机验收数据之间的交接。实际端口和样板需另行验证。[A/B 对照、故障注入与真实帧回放](./examples/env_sensor/README.md)

### 4. 升级产品内嵌规则和技能

```bash
fabloom install --mode project --target ../my_sensor_v1 --update --dry-run
fabloom install --mode project --target ../my_sensor_v1 --update
```

第一条预览改动。第二条用 `.fabloom/install-state.json` 中的摘要识别可直接升级的文件。遇到团队和上游都改过的文件，或内容不同且缺少安装记录的旧文件，命令保留现场内容并返回非零；有新版候选时会列出 `.fabloom/incoming/<sha256>/<文件名>`。可先用版本控制保存本地修改，然后按命令提示接收新版并重跑 `--update` 建立基线，再合入所需的工程差异。升级覆盖项目内嵌的规则、MCP 配置模板和技能。产品的规格、契约及派生代码分别通过工程变更与 `codegen` 维护。

---

## 🛠️ CLI 命令速查

| 命令 | 用途说明 |
| :--- | :--- |
| `fabloom` | 启动交互式向导菜单（环境体检 / 技能安装 / 新建工程 / 契约校验同步 / EasyEDA 守护进程） |
| `fabloom init [dir]` | 将当前（或指定）目录初始化为全栈硬件工程，默认嵌入 `AGENTS.md`、`CLAUDE.md` 与 4 大技能 |
| `fabloom new <dir> --embed-skill` | 在指定外部路径新建完整硬件产品工程（可加 `--name "Product Name"`） |
| `fabloom validate [--strict]` | 校验 `spec.md` 与三大契约的一致性；`--strict` 用于 Gate 1 冻结，拦截所有未填 `<...>` 占位符 |
| `fabloom codegen`（或 `sync`） | 从契约自动生成 `firmware/bsp/board_pins.h` 与 `enclosure/mechanical_params.{py,scad}` |
| `fabloom codegen --check` | 盲审 / CI 门禁：不改磁盘，校验生成的固件与结构参数文件是否与 `contracts/` 完全同步 |
| `fabloom capture [dir] --board hardware/eda/board.kicad_pcb` | 用 KiCad 10 采集当前设计，`--board` 相对于产品根目录；产物保存到 `audit/fabrication/` |
| `fabloom verify [dir] --stage fabrication --json` | 离线核验最近采集，将 EDA 导出坐标与机械契约逐项对照，并检查本次工程评审记录 |
| `fabloom render <dump> <silk> <png> --strict --report-json audit.json` | 对 EasyEDA 导出数据作几何筛查，严格模式退出码 0 / 1 / 2 分别代表通过、发现干涉、输入覆盖不足 |
| `fabloom daemon` | 自动检测、后台拉起本地 `easyeda daemon` 并执行 `easyeda health` 活体连接检查 |
| `fabloom install` | 将内置及外部技能安装至全局（`--mode global`）或嵌入指定项目（`--mode project --target <dir>`） |
| `fabloom doctor` | 列出本机运行时、EDA、仿真、结构和固件工具的探测结果。未安装可选工具时仍返回 0。 |
| `fabloom doctor --workflow contracts` | 检查运行契约校验及代码生成所需的 Python 3.9+。 |
| `fabloom doctor --workflow fabrication` | 在采集机确认 `PATH` 上的 `kicad-cli` 报告 10.x。离线复核 `verify` 只需 Python 和待查工程资料。 |
| `fabloom doctor --workflow render` | 用渲染器选中的 Python 和 Pillow 实际绘制文字并编码 PNG。 |
| `fabloom doctor --workflow enclosure` | 检查能运行的 OpenSCAD、FreeCAD 或 CadQuery，任一后端可用即可。 |

带 `--workflow` 的检查在依赖就绪时输出 `[READY]` 并返回 0，缺少依赖时输出 `[MISSING]` 并返回 1，可用作相应 CI 作业的第一步。实际设计文件、库与模型的可用性由对应的导出或建模步骤验证。

*(若不想通过 npm 安装，`git clone` 本仓库后使用 `python3 hw.py <子命令>` 拥有 100% 相同功能。)*

---

## ⚙️ 前置软件与 EDA 配置

### 1. 基础运行时（按入口选择）

| 软件 | 版本要求 | 核心用途 | 获取方式 |
| :--- | :--- | :--- | :--- |
| **Python 3** | `3.9+` | 直接运行 `python hw.py <子命令>`，也是 npm 入口调用的实际运行时。离线示例、契约校验和 `verify` 使用标准库 | [python.org](https://www.python.org/) |
| **Node.js**（含 `npm` / `npx`） | `18+`（推荐 `20+`） | 安装全局命令 `fabloom`、运行 Node 生态的 MCP 服务 | [nodejs.org](https://nodejs.org/) |
| **Pillow** | 用于 `render` | 生成 EasyEDA 的 PNG 审计图 | `python -m pip install Pillow` |
| **Git** | 现代版本 | 拉取上游外部 Skills 与 MCP 仓库 | [git-scm.com](https://git-scm.com/) |

### 2. 硬件 EDA 路线（二选一或双栈并存）

#### 🅰️ 路线 A：嘉立创 EDA 专业版（EasyEDA Pro V4）
1. **主程序**：安装 [嘉立创 EDA 专业版 V4](https://pro.lceda.cn/download/)（推荐 `4.1.60+`）。
2. **CLI 与随附技能**。`easyeda-agent` 由上游单独安装。运行上方的 `--include-external --dry-run` 可查看 Windows 和 macOS/Linux 命令，两者均指定发行版 `v1.25.2` 和对应安装脚本的 Git 提交。[上游发行版](https://github.com/zhoushoujianwork/easyeda-agent/releases/tag/v1.25.2)
3. **画布连接器插件**：在嘉立创 EDA「立创扩展市场」搜索安装 **`easyeda-agent-connector`**（或导入本地 `.eext`），使 `fabloom daemon` 直连活体画布。

#### 🅱️ 路线 B：KiCad 10

`capture` 要求 `kicad-cli version` 输出 `10.x`，并能在采集设备上解析项目用到的库和 3D 模型。`verify` 读取当前工程和采集包，在只有 Python 的机器上也可运行。安装、几何坐标、人工评审格式与交接范围见 [KiCad 投板交接指南](./docs/fabrication.md)。

1. **主程序**：安装 [KiCad 10](https://www.kicad.org/download/)，并将 `kicad-cli` 所在 `bin` 目录加入系统 `PATH`。
2. **可选的交互式编辑**：使用依赖 IPC 的编辑工具时，在 KiCad 的「设置 → 偏好设置 → 插件」启用 KiCad API。
3. **打板导出插件（推荐）**：在 KiCad「插件与内容管理器（PCM）」中安装 **Fabrication Toolkit**（一键导出立创格式 Gerber / BOM / CPL）。
4. **可选的 KiCad MCP Server**：
   ```bash
   git clone https://github.com/mixelpixx/KiCAD-MCP-Server.git
   cd KiCAD-MCP-Server
   git checkout --detach efb5ad6bfc19a165d156dc3615525d3f474d4acd
   npm ci && npm run build
   ```

### 3. 仿真、结构 CAD 与固件工具链（按需选装）

| 领域 | 推荐工具 | 安装提示 |
| :--- | :--- | :--- |
| **电路预仿真** | **Ngspice 47+** | Windows 解压加 `PATH`（或设 `NGSPICE_PATH`）；macOS `brew install ngspice`；Linux `apt install ngspice` |
| **外壳参数化 CAD** | **CadQuery** / **OpenSCAD** / **FreeCAD** | `pip install cadquery` 或安装 [OpenSCAD](https://openscad.org/) / [FreeCAD](https://www.freecad.org/)，用于生成水密 STL / STEP |
| **嵌入式固件** | **PlatformIO** / **ESP-IDF** / **STM32CubeCLT** | 按目标 MCU 安装对应编译、烧录与串口调试工具链 |

> [!IMPORTANT]
> **MCP 客户端配置**。将配置模板合并至 AI 客户端。客户端通过 `npx` 单独启动社区维护的元器件查询服务 `@jlcpcb/mcp@0.5.0`。模板固定了顶层包版本，`npx` 仍按上游声明的范围解析传递依赖。使用 KiCad 服务时，将模板中的占位符替换为本机 `KiCAD-MCP-Server` 与 `KiCad/bin` 路径。[客户端配置](./mcp.template.json) · [元器件服务源码](https://github.com/l3wi/jlc-cli/tree/main/packages/jlc-mcp)

---

## 📂 新建产品的标准目录结构

执行 `fabloom init` 后，生成的软硬一体产品工程结构如下：

```text
my_sensor_v1/
├── spec.md                         # 产品总规格书（电气预算 / 结构约束 / 冻结 BOM / 6 道放行门禁）
├── contracts/                      # 🔒 三大跨学科唯一契约（任何跨端修改必须先改契约！）
│   ├── pinmap.json                 #   硬件 PCB ↔ 嵌入式固件
│   ├── mechanical.json             #   硬件 PCB ↔ 外壳结构 CAD
│   └── protocol.md                 #   嵌入式固件 ↔ 配套软件 / 上位机 / App
├── datasheets/                     # 原厂芯片官方 PDF 数据手册（严禁凭记忆猜 Pinout）
├── hardware/
│   ├── eda/                        # 嘉立创 EDA / KiCad 工程文件与导出快照
│   └── sim/                        # Ngspice 关键支路仿真网表与波形数据（.OP / .DC / .TRAN / .AC）
├── enclosure/                      # 参数化外壳脚本 + 自动生成的 mechanical_params.{py,scad}
├── firmware/
│   ├── bsp/                        # 自动生成的 board_pins.h + 时钟与外设底层初始化
│   ├── drivers/                    # 传感器与外设驱动（不含业务逻辑）
│   ├── app/                        # 状态机与 contracts/protocol.md 协议实现
│   └── bringup/                    # 首次上电 selftest 自检固件（串口横幅 / I2C 扫描 / ADC 校准）
├── software/                       # 配套上位机 / Web / App（protocol / transport / mock / app / tests）
├── audit/                          # 目审图、工程评审与 lessons.md，capture 后增加 fabrication/ 证据目录
└── production/                     # 最终投产交付包（Gerber / BOM / CPL / pcb_3d.step / 外壳 STL & STEP）
```

---

## 🧪 开发测试与发版维护

```bash
# 运行端到端自动化回归测试（脚手架 / 契约故障注入 / 代码漂移检测 / PCB 视觉红线审计）
npm test

# 预览纯净 npm 发包清单
npm pack --dry-run
```

<details>
<summary><b>📦 维护者指南：发布到 npmjs.com</b></summary>

仓库已配置跨平台 CI（[.github/workflows/ci.yml](./.github/workflows/ci.yml)）与 Tag 自动发版工作流（[.github/workflows/publish-npm.yml](./.github/workflows/publish-npm.yml)）：

- **手动发布**：`npm test && npm login && npm publish --access public`
- **GitHub Tag 自动发布**：在 GitHub 仓库 `Settings → Secrets and variables → Actions` 中配置 `NPM_TOKEN`，随后推送版本标签：
  ```bash
  git tag v0.3.0 && git push origin v0.3.0
  ```

</details>

---

## 📄 License

本项目基于 [MIT License](./LICENSE) 开源。
