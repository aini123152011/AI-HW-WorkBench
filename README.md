# FabLoom

> **Weave Hardware PCB, Enclosure CAD, Embedded Firmware, and Companion Software into shippable physical products.**

一套**跨平台（Windows / macOS / Linux）、零本机路径绑定、遵循开放标准（`SKILL.md` / `AGENTS.md` / `mcpServers`）**的 AI 硬件产品全链路研发工作台。支持通过 **npm 全局安装 CLI（`fabloom` / `fl` / `hw`）** 或直接克隆使用，兼容 **Antigravity、Claude Code、Codex、Cursor、Gemini CLI、OpenCode** 等主流 AI Agent。

---

## 一、全链路架构：4 个正交技能 + 3 份共享契约

真实硬件产品最怕「四端脱节」（硬件改了脚位固件不知道、外壳开孔对不上 USB-C、上位机协议与固件字段不一致）。**FabLoom** 通过 **`contracts/` 三大唯一契约** 锁定四端接口，契约冻结后 4 条研发线可安全并行，回板后合流验收：

```text
阶段 0 · 软硬结联合定需求 & 冻结契约（spec.md + contracts/）
  ├── contracts/pinmap.json      ──▶ 硬件 PCB ↔ 嵌入式固件（唯一引脚真相源）
  ├── contracts/mechanical.json  ──▶ 硬件 PCB ↔ 外壳结构 CAD（尺寸/孔位/接口/限高）
  └── contracts/protocol.md      ──▶ 嵌入式固件 ↔ 配套软件（帧格式/指令/Mock 联调）
          │
          ├──▶ [1] hw-product-flow       硬件选型 → 原理图/Ngspice → PCB/视觉审计 → 5大专项独立盲审 → Gerber/BOM/CPL/3D STEP
          ├──▶ [2] hw-enclosure-cad      参数化外壳建模（CadQuery/OpenSCAD/FreeCAD）→ 3D 干涉与公差审计 → STL/STEP
          ├──▶ [3] hw-firmware-bringup   由 pinmap 生成 BSP → 硬件安全防呆 → Bring-Up 自检固件 → 上电点亮与测温
          └──▶ [4] hw-companion-app      由 protocol 写编解码与 Mock 模拟器 → 无板先行联调 → 实板端到端验收
          │
          ▼
回板合流验收（点亮 → 装壳试配 → 软硬联调） → 教训当日沉淀至 audit/lessons.md
```

---

## 二、安装与快速上手（npm 全局 CLI）

### 1. 安装 FabLoom CLI（推荐）
```bash
# 当前可直接从 GitHub 安装（免注册 npm 账号即刻可用）
npm install -g github:aini123152011/Fabloom

# 发布到 npmjs.com 后，可直接短名安装或免装直跑：
# npm install -g fabloom
# npx fabloom init
```
安装完成后，Windows / macOS / Linux 都会自动注册全局命令 **`fabloom`**（以及短别名 **`fl`**、**`hw`**）。

### 2. 三步启动一个完整硬件产品
```bash
# 第 1 步：检查本机工具链（Git / Node / Python+Pillow / EDA / Ngspice / CAD / 固件）
fabloom doctor

# 第 2 步：全局同步 4 个内置技能 + 上游外部技能（kicad-happy / pcb-layout-design / easyeda-api）
fabloom install --mode global --include-external

# 第 3 步：在任意新产品目录里原地初始化（默认嵌入 AGENTS.md / CLAUDE.md 与 4 个技能）
mkdir my_sensor_v1 && cd my_sensor_v1
fabloom init
```
初始化完成后，**直接用你的 AI Agent 打开 `my_sensor_v1/` 目录即可开工**（无需打开 FabLoom 源码目录）。

### 3. 交互式菜单（不记任何参数）
```bash
fabloom
```
直接运行不带参数即可进入数字菜单：`[1]` 环境体检、`[2]` 技能安装与 MCP 配置参考、`[3]` 初始化/新建产品项目、`[4]` 契约一致性校验与跨端代码生成、`[5]` EasyEDA 守护进程检查。

### 4. 核心工程化子命令
```bash
fabloom validate --strict                                       # 契约冻结门禁：检查引脚冲突、I2C地址碰撞、孔位越界与未填占位符
fabloom codegen                                                 # 从契约确定性生成 firmware/bsp/board_pins.h 与 enclosure/mechanical_params.{py,scad}
fabloom codegen --check                                         # CI / 盲审门禁：校验生成代码与 contracts/ 是否零漂移
fabloom new ../my_sensor_v1 --name "My Sensor" --embed-skill    # 在指定外部路径新建项目
fabloom daemon                                                  # 拉起/检查 EasyEDA daemon 健康状态
fabloom render hardware/eda/pcb_dump.json hardware/eda/pcb_silks.json audit/pcb_visual.png --strict
```
*(其中 `fabloom render --strict` 不仅生成高清视觉审计 PNG，还会自动检测并用洋红/橙色高亮**丝印互叠、丝印压焊盘/压过孔、器件 Courtyard 互侵**。若未通过 npm 全局安装，也可直接运行 `python3 hw.py ...`。)*

---

## 三、前置软件与插件安装

### 1. 基础运行环境（必装）
| 软件 | 版本要求 | 用途 | 获取方式 |
| --- | --- | --- | --- |
| **Node.js**（含 `npm`/`npx`） | `18+`（推荐 `20+`） | 运行 `fabloom` CLI、`@jlcpcb/mcp`、`KiCAD-MCP-Server` 与 `easyeda-api` | https://nodejs.org/ |
| **Python 3** + **Pillow** | `3.9+` | 运行核心 CLI 模块与 PCB 视觉审计渲染器 | https://www.python.org/，安装依赖：`pip install pillow` |
| **Git** | 任意现代版本 | 拉取上游外部 Skills 与 MCP 仓库 | https://git-scm.com/ |

### 2. 硬件 EDA 软件与必备插件（二选一或同时安装）

#### 路线 A：嘉立创 EDA 专业版（EasyEDA Pro V4）
1. **主软件**：安装 [嘉立创 EDA 专业版 V4](https://pro.lceda.cn/download/)（推荐 `4.1.60+`）。
2. **CLI + 扩展连接器（`easyeda-agent`）**：安装配套 CLI 与版本一致的技能/扩展：
   - Windows (PowerShell)：`irm https://raw.githubusercontent.com/zhoushoujianwork/easyeda-agent/main/install.ps1 | iex`
   - macOS / Linux：`curl -fsSL https://raw.githubusercontent.com/zhoushoujianwork/easyeda-agent/main/install.sh | bash`
3. **客户端插件**：在嘉立创 EDA 内通过**立创扩展市场**安装 **`easyeda-agent-connector`**（或在「扩展管理器」中安装本地 `.eext` 连接器），使本地 `easyeda daemon` 能直连活体画布。

#### 路线 B：KiCad 10
1. **主软件**：安装 [KiCad 10](https://www.kicad.org/download/)，并将 `kicad-cli` 所在 `bin` 目录加入系统 `PATH`。
2. **开启 IPC API**：打开 KiCad → **「设置 → 偏好设置 → 插件 → 启用 KiCad API」**（英文界面：`Preferences → Preferences… → Plugins → Enable KiCad API`；macOS：`KiCad → Settings… → Plugins → Enable KiCad API`）。
3. **推荐打板插件（可选）**：打开 KiCad **「插件与内容管理器（PCM）」**，搜索安装 **Fabrication Toolkit**（一键导出嘉立创格式 Gerber / BOM / CPL）。
4. **KiCad MCP Server（MIT 开源，本地编译一次）**：
   ```bash
   git clone https://github.com/mixelpixx/KiCAD-MCP-Server.git
   cd KiCAD-MCP-Server
   npm install && npm run build
   ```

### 3. 仿真、外壳 CAD 与嵌入式工具链（按项目需要选装）
| 领域 | 推荐工具 | 安装说明 |
| --- | --- | --- |
| **电路仿真** | **Ngspice 47+** | Windows 解压加 `PATH`（或设 `NGSPICE_PATH`）；macOS：`brew install ngspice`；Ubuntu：`sudo apt install ngspice` |
| **外壳参数化 CAD** | **OpenSCAD** / **CadQuery** / **FreeCAD** | OpenSCAD（https://openscad.org/）、CadQuery（`pip install cadquery`）或 FreeCAD（https://www.freecad.org/），用于生成 STL / STEP |
| **嵌入式固件工具链** | **PlatformIO** / **ESP-IDF** / **STM32CubeCLT** / **Arduino CLI** | 按所选 MCU 安装对应编译与烧录工具链 |

### 4. 配置 MCP（按需）
将 [mcp.template.json](./mcp.template.json)（或 `fabloom` 安装向导输出的 JSON）合并到你所用 AI 客户端的 MCP 配置中；如使用 KiCad 路线，替换 `<PATH_TO_KICAD_MCP_SERVER>` 与 `<PATH_TO_KICAD_BIN_DIR>` 为本机路径（`@jlcpcb/mcp` 通过 `npx` 零路径直用）。

---

## 四、新建出来的产品工程目录结构

```text
my_sensor_v1/
├── spec.md                    # 软硬结一体产品总规格书
├── contracts/                 # 三大跨学科唯一契约（任何修改必须先改契约！）
│   ├── pinmap.json            #   硬件 PCB ↔ 嵌入式固件
│   ├── mechanical.json        #   硬件 PCB ↔ 外壳结构 CAD
│   └── protocol.md            #   嵌入式固件 ↔ 配套软件/App/上位机
├── datasheets/                # 原厂芯片 PDF 手册
├── hardware/
│   ├── eda/                   # KiCad / 嘉立创工程与只读快照
│   └── sim/                   # Ngspice 电路仿真网表与结果
├── enclosure/                 # 外壳参数化 CAD 脚本 + 自动同步的 mechanical_params.{py,scad}
├── firmware/                  # 嵌入式固件工程（bsp/board_pins.h 自动生成 + drivers/app/bringup）
├── software/                  # 配套软件工程（protocol / transport / mock / app / tests）
├── audit/                     # 视觉审计图 + 5大专项独立盲审报告 + lessons.md
└── production/                # 最终交付包（Gerber / BOM / CPL / PCB STEP / 外壳 STL & STEP）
```

## 五、发布到 npmjs.com（注册账号后 1 步搞定）

仓库已内置 [package.json](./package.json)、端到端自动化测试（`npm test`）与自动发布工作流 [.github/workflows/publish-npm.yml](./.github/workflows/publish-npm.yml)：
- **方式 A（手动发布）**：`npm test && npm login && npm publish --access public`
- **方式 B（Tag 自动发布）**：在 GitHub 仓库 Settings → Secrets 中添加 `NPM_TOKEN`，然后推 Tag：`git tag v0.3.0 && git push origin v0.3.0`

## License

[MIT](./LICENSE)
