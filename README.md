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

[核心亮点](#-核心亮点) · [全链路架构](#-全链路架构3-份契约--4-条并行产线) · [30 秒快速上手](#-30-秒快速上手) · [CLI 命令速查](#-cli-命令速查) · [EDA 与工具链配置](#-前置软件与-eda-配置) · [标准工程结构](#-新建产品的标准目录结构)

</div>

---

## ✨ 核心亮点

真实硬件产品研发最怕**「四端脱节」**与**「AI 盲交」**（硬件改了脚位固件不知道、外壳开孔对不上 USB-C、只跑过 DRC 却满板丝印压焊盘）。**FabLoom** 将全栈硬件工程规范固化为可执行的 CLI 工具与正交技能：

| 工程痛点 | FabLoom 解决方案 |
| :--- | :--- |
| **软硬结构四端脱节** | **契约先行（Contract-First）**：以 `pinmap.json`、`mechanical.json`、`protocol.md` 为唯一真相源；`fabloom validate --strict` 自动拦截引脚冲突、I2C 地址碰撞与安装孔越界。 |
| **手写引脚与尺寸易错** | **确定性代码生成（`fabloom codegen`）**：一键从契约生成固件 `firmware/bsp/board_pins.h` 与参数化外壳常量 `enclosure/mechanical_params.{py,scad}`，支持 `--check` 零漂移校验。 |
| **DRC 通过但丝印灾难** | **视觉 + 几何双重红线审计**：`fabloom render --strict` 离线渲染高清 PCB 审计图，自动检测并用洋红/亮橙色高亮**丝印互叠、丝印压焊盘、丝印压过孔、Courtyard 互侵**。 |
| **单模型自审自放幻觉** | **5 大专项零历史独立盲审**：投板前拉起只读子代理，对照原厂 PDF Datasheet 逐项核查 MCU 启动、电源 ESR 稳定性、SI/ESD、热阻载流与机械避让。 |
| **等板回厂才写上位机** | **Day 1 无板并行联调**：配套软件基于 `protocol.md` 先行构建硬件 Mock 模拟器与故障注入测试，回板当天即可切换真实端口完成产测 `selftest` 与端到端验收。 |

---

## 🧭 全链路架构：3 份契约 + 4 条并行产线

```mermaid
flowchart TB
    S0["Stage 0 · 联合需求收敛与契约冻结\nspec.md + 原厂 PDF Datasheets + LCSC 基础库选型"]

    subgraph Contracts ["三大跨学科唯一真相源 (contracts/)"]
        direction LR
        C1["pinmap.json\nMCU 引脚 · 电平 · I2C · ADC"]
        C2["mechanical.json\n板框 · 孔位 · 接口开口 · 限高"]
        C3["protocol.md\n帧格式 · 指令集 · 错误码 · Mock"]
    end

    Gate1{"fabloom validate --strict\n& fabloom codegen"}

    subgraph Lanes ["四端正交并行研发 (4 Orthogonal Skills)"]
        direction LR
        L1["1. hw-product-flow\n原理图 & Ngspice 预仿真\nPCB 布局 · 散热铺铜 · 视觉红线\n5 大专项独立只读盲审"]
        L2["2. hw-enclosure-cad\n读取 mechanical_params\nCadQuery / OpenSCAD 参数建模\n水密网格 & 3D 零干涉审计"]
        L3["3. hw-firmware-bringup\n读取生成版 board_pins.h\nBSP -> Drivers -> App 分层\n限流上电 & selftest 点亮 SOP"]
        L4["4. hw-companion-app\n严格对齐 protocol.md\n硬件 Mock 模拟器 & 故障注入\n内置产测自检诊断面板"]
    end

    Deliver["回板合流验收 & 生产交付 (production/ + audit/lessons.md)\nGerber · BOM · CPL · PCB 3D STEP · 外壳 STL/STEP · 软硬联调 · 当日教训沉淀"]

    S0 --> Contracts --> Gate1
    Gate1 --> L1 & L2 & L3 & L4
    L1 -- "导出 pcb_3d.step" --> L2
    L1 & L2 & L3 & L4 --> Deliver
```

---

## 🚀 30 秒快速上手

### 1. 全局安装 CLI

```bash
# 直接从 GitHub 全局安装（免 npm 账号即刻可用）
npm install -g github:aini123152011/Fabloom

# 发布至 npmjs.com 后亦可直接安装或 npx 免装运行：
# npm install -g fabloom
```

安装后自动注册跨平台全局命令 **`fabloom`**（同时提供短别名 **`fl`** 与 **`hw`**）。

### 2. 三步启动一个完整硬件产品

```bash
# Step 1 · 检查本机工具链就绪状态（Git / Node / Python+Pillow / EDA / Ngspice / CAD / 固件）
fabloom doctor

# Step 2 · 全局同步 4 个核心技能 + 上游生态技能（kicad-happy / pcb-layout-design / easyeda-api）
fabloom install --mode global --include-external

# Step 3 · 在任意新产品目录原地初始化（自动生成三契约、BSP/CAD 初始代码并内嵌规范）
mkdir my_sensor_v1 && cd my_sensor_v1
fabloom init
```

> [!TIP]
> 初始化完成后，**直接用你的 AI Agent 打开 `my_sensor_v1/` 目录即可开工**，无需打开 FabLoom 仓库目录。不记参数时，直接输入 `fabloom` 回车即可进入交互式数字向导菜单。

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
| `fabloom render <dump> <silk> <png> --strict` | 离线高清渲染嘉立创 PCB 审计图，自动检测并高亮丝印互叠、压焊盘/过孔及 Courtyard 干涉 |
| `fabloom daemon` | 自动检测、后台拉起本地 `easyeda daemon` 并执行 `easyeda health` 活体连接检查 |
| `fabloom install` | 将内置及外部技能安装至全局（`--mode global`）或嵌入指定项目（`--mode project --target <dir>`） |
| `fabloom doctor` | 一键扫描本机核心运行时、双路线 EDA、Ngspice 仿真、参数化 CAD 与嵌入式工具链 |

*(若不想通过 npm 安装，`git clone` 本仓库后使用 `python3 hw.py <子命令>` 拥有 100% 相同功能。)*

---

## ⚙️ 前置软件与 EDA 配置

### 1. 基础运行时（必装）

| 软件 | 版本要求 | 核心用途 | 获取方式 |
| :--- | :--- | :--- | :--- |
| **Node.js**（含 `npm` / `npx`） | `18+`（推荐 `20+`） | 运行 `fabloom` CLI、`@jlcpcb/mcp`、`KiCAD-MCP-Server` 与 `easyeda-api` | [nodejs.org](https://nodejs.org/) |
| **Python 3** + **Pillow** | `3.9+` | 运行核心 CLI（纯标准库）与 PCB 视觉审计渲染器（需 `Pillow`） | `pip install pillow` |
| **Git** | 现代版本 | 拉取上游外部 Skills 与 MCP 仓库 | [git-scm.com](https://git-scm.com/) |

### 2. 硬件 EDA 路线（二选一或双栈并存）

#### 🅰️ 路线 A：嘉立创 EDA 专业版（EasyEDA Pro V4）
1. **主程序**：安装 [嘉立创 EDA 专业版 V4](https://pro.lceda.cn/download/)（推荐 `4.1.60+`）。
2. **CLI 与版本锁定技能（`easyeda-agent`）**：
   - **Windows (PowerShell)**：`irm https://raw.githubusercontent.com/zhoushoujianwork/easyeda-agent/main/install.ps1 | iex`
   - **macOS / Linux**：`curl -fsSL https://raw.githubusercontent.com/zhoushoujianwork/easyeda-agent/main/install.sh | bash`
3. **画布连接器插件**：在嘉立创 EDA「立创扩展市场」搜索安装 **`easyeda-agent-connector`**（或导入本地 `.eext`），使 `fabloom daemon` 直连活体画布。

#### 🅱️ 路线 B：KiCad 10
1. **主程序**：安装 [KiCad 10](https://www.kicad.org/download/)，并将 `kicad-cli` 所在 `bin` 目录加入系统 `PATH`。
2. **开启 IPC API**：打开 KiCad → **「设置 → 偏好设置 → 插件 → 启用 KiCad API」**（英文：`Preferences → Preferences… → Plugins → Enable KiCad API`）。
3. **打板导出插件（推荐）**：在 KiCad「插件与内容管理器（PCM）」中安装 **Fabrication Toolkit**（一键导出立创格式 Gerber / BOM / CPL）。
4. **KiCad MCP Server（本地构建一次）**：
   ```bash
   git clone https://github.com/mixelpixx/KiCAD-MCP-Server.git
   cd KiCAD-MCP-Server && npm install && npm run build
   ```

### 3. 仿真、结构 CAD 与固件工具链（按需选装）

| 领域 | 推荐工具 | 安装提示 |
| :--- | :--- | :--- |
| **电路预仿真** | **Ngspice 47+** | Windows 解压加 `PATH`（或设 `NGSPICE_PATH`）；macOS `brew install ngspice`；Linux `apt install ngspice` |
| **外壳参数化 CAD** | **CadQuery** / **OpenSCAD** / **FreeCAD** | `pip install cadquery` 或安装 [OpenSCAD](https://openscad.org/) / [FreeCAD](https://www.freecad.org/)，用于生成水密 STL / STEP |
| **嵌入式固件** | **PlatformIO** / **ESP-IDF** / **STM32CubeCLT** | 按目标 MCU 安装对应编译、烧录与串口调试工具链 |

> [!IMPORTANT]
> **MCP 客户端配置**：将仓库内的 [mcp.template.json](./mcp.template.json)（或 `fabloom install` 向导打印的 JSON）合并至你的 AI 客户端配置即可。其中 `@jlcpcb/mcp` 通过 `npx` 免路径即开即用；若走 KiCad 路线，将占位符替换为本机 `KiCAD-MCP-Server` 与 `KiCad/bin` 路径。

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
├── audit/                          # 原理图与 PCB 视觉审计 PNG + 5 大专项独立盲审报告 + lessons.md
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
