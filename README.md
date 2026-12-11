# ai-hw-workbench

一套**跨平台（Windows / macOS / Linux）、零本机路径绑定、遵循开放标准（`SKILL.md` / `AGENTS.md` / `mcpServers`）**的**软硬结一体硬件产品全链路研发工作流**。覆盖 **硬件 PCB 设计 + 外壳结构 CAD + 嵌入式固件与点亮 + 配套软件/上位机**，适用于 **Antigravity、Claude Code、Codex、Cursor、Gemini CLI、OpenCode** 等主流 AI Agent。

---

## 一、全链路架构：4 个正交技能 + 3 份共享契约

真实硬件产品最怕「四端脱节」（硬件改了脚位固件不知道、外壳开孔对不上 USB-C、上位机协议与固件字段不一致）。本工作流通过 **`contracts/` 三大唯一契约** 锁定四端接口，契约冻结后 4 条研发线可安全并行，回板后合流验收：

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

## 二、前置软件与插件安装

### 1. 基础运行环境（必装）
| 软件 | 版本要求 | 用途 | 获取方式 |
| --- | --- | --- | --- |
| **Git** | 任意现代版本 | 拉取上游 Skills 与 MCP 仓库 | https://git-scm.com/ |
| **Node.js**（含 `npx`） | `20+` | 运行 `@jlcpcb/mcp`、`KiCAD-MCP-Server` 与 `easyeda-api` | https://nodejs.org/ |
| **Python 3** + **Pillow** | `3.10+` | 运行 `hw.py` 统一 CLI 与 PCB 视觉审计渲染器 | https://www.python.org/，安装依赖：`pip install pillow` |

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
| **外壳参数化 CAD** | **OpenSCAD** / **CadQuery** / **FreeCAD** | OpenSCAD（https://openscad.org/）、CadQuery（`pip install cadquery`）或 FreeCAD（https://www.freecad.org/），用于生成 3D 打印 STL 与 CNC/注塑 STEP |
| **嵌入式固件工具链** | **PlatformIO** / **ESP-IDF** / **STM32CubeCLT** / **Arduino CLI** | 按所选 MCU 安装对应编译与烧录工具链 |

### 4. MCP Server 与技能清单
统一声明在 [skills.manifest.json](./skills.manifest.json)：
- **内置 4 个自有技能**：`hw-product-flow`（总控 + 硬件 PCB）、`hw-enclosure-cad`（外壳结构 CAD）、`hw-firmware-bringup`（嵌入式固件 & 点亮）、`hw-companion-app`（配套软件 & Mock 联调）
- **MCP Server**：`@jlcpcb/mcp`（`npx` 免安装直用）、`KiCAD-MCP-Server`（MIT 开源）
- **外部 Skills（可由 `python3 hw.py install --include-external` 一键拉齐）**：`kicad-happy`（11 技能）、`pcb-layout-design`、`easyeda-api`、`easyeda-agent`（随路线 A 安装器同步）

---

## 三、快速上手（统一入口 `hw.py`）

> 以下示例使用 `python3`（Windows 上若命令名为 `python` 或 `py`，直接替换即可）。

### 交互式引导（推荐人类使用，无需记参数）
```bash
python3 hw.py
```
运行后按数字菜单选择即可：
- `[1]` 环境自检（`doctor`）
- `[2]` 安装全部 4 个自有技能（及可选外部技能）并打印 MCP 配置参考（`install`）
- `[3]` 创建新硬件产品目录（`new` — 仅需输入路径、项目名与是否嵌入技能，产品细节进入项目后与 AI 讨论）
- `[4]` 启动/检查 EasyEDA 守护进程（`daemon`）

### 非交互子命令（适合自动化脚本与 AI Agent）
```bash
# 1. 环境自检（核心运行环境 + EDA/仿真 + 外壳CAD + 固件工具链）
python3 hw.py doctor

# 2. 全局安装全部 4 个自有技能 + 上游外部技能（加 --dry-run 可先预览，加 --link 可软链自有技能）
python3 hw.py install --mode global --include-external

# 3. 新建完整软硬结产品工程（自动生成 spec.md + contracts/ 三契约 + 8 大目录，加 --embed-skill 随身携带规则与 4 技能）
python3 hw.py new ./my_product_v1 --name "My Smart Sensor" --embed-skill

# 4. 启动/检查 EasyEDA daemon
python3 hw.py daemon

# 5. 渲染 EasyEDA PCB 视觉审计图
python3 hw.py render hardware/eda/pcb_dump.json hardware/eda/pcb_silks.json audit/pcb_visual.png
```

---

## 四、新建出来的产品工程目录结构

```text
my_product_v1/
├── spec.md                    # 软硬结一体产品总规格书
├── contracts/                 # 三大跨学科唯一契约（任何修改必须先改契约！）
│   ├── pinmap.json            #   硬件 PCB ↔ 嵌入式固件
│   ├── mechanical.json        #   硬件 PCB ↔ 外壳结构 CAD
│   └── protocol.md            #   嵌入式固件 ↔ 配套软件/App/上位机
├── datasheets/                # 原厂芯片 PDF 手册
├── hardware/
│   ├── eda/                   # KiCad / 嘉立创工程与只读快照
│   └── sim/                   # Ngspice 电路仿真网表与结果
├── enclosure/                 # 外壳参数化 CAD 脚本（CadQuery/OpenSCAD/FreeCAD）
├── firmware/                  # 嵌入式固件工程（BSP / Drivers / App / Bring-Up 自检）
├── software/                  # 配套软件工程（上位机 / Web / App / 协议 Mock）
├── audit/                     # 视觉审计图 + 5大专项独立盲审报告 + lessons.md
└── production/                # 最终交付包（Gerber / BOM / CPL / PCB STEP / 外壳 STL & STEP）
```

## 五、本仓库目录结构

```text
ai-hw-workbench/
├── README.md
├── AGENTS.md                            # 软硬结一体全局研发红线
├── hw.py                                # 跨平台统一 CLI 入口（交互菜单 + 子命令双模式）
├── mcp.template.json                    # 标准 MCP 声明模板（零本机路径绑定）
├── skills.manifest.json                 # 4 个自有技能 + 外部 Skills / MCP / 软件依赖清单
├── install.py                           # 跨平台安装核心模块
├── scripts/
│   └── check_env.py                     # 跨平台全栈环境自检模块
└── skills/
    ├── hw-product-flow/                 # [1] 总控 + 硬件 PCB + 5大专项盲审 + 模板与脚本
    ├── hw-enclosure-cad/                # [2] 参数化外壳 CAD 与 3D 装配审计
    ├── hw-firmware-bringup/             # [3] 契约驱动嵌入式固件 + 安全护栏 + 回板点亮
    └── hw-companion-app/                # [4] 协议驱动配套软件 + 无板 Mock 联调
```
