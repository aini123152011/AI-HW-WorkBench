# ai-hw-workbench

一套**跨平台（Windows / macOS / Linux）、零本机路径绑定、遵循开放标准（`SKILL.md` / `AGENTS.md` / `mcpServers`）**的 AI 硬件产品研发工作流仓库。所有自动化脚本均基于 Python 3 标准库实现，适用于 **Antigravity、Claude Code、Codex、Cursor、Gemini CLI、OpenCode** 等主流 AI Agent。

---

## 一、核心工作流（6 阶段闭环 + 3 处人工卡口）

1. **选型与原厂防幻觉**：优先核查嘉立创基础库与实时库存，下载原厂 PDF Datasheet 核对引脚、耐压、ESR 与热阻 → **【人工卡口 1：冻结 `spec.md` 与 BOM】**
2. **原理图设计**：在 KiCad 10 或嘉立创 EDA 专业版中按「左进右出、上电源下 GND」绘制，确保原生 ERC/DRC = 0 错误与视觉自检通过
3. **电路预验证仿真**：使用 `Ngspice 47+` 验证工作点（`.OP`）、压差（`.DC`）、负载阶跃（`.TRAN`）与 PDN 阻抗（`.AC`） → **【人工卡口 2：冻结原理图与仿真】**
4. **PCB 布局布线与散热**：固定板框/安装孔/接口栅格 → 45° 分级走线 → 局部散热铜皮 + 双层 GND 铺铜 + 缝合过孔 → 丝印对称避让 → 保存重载后原生 DRC = 0
5. **视觉审计硬门禁（Visual Audit Loop）**：强制导出原理图与 PCB 渲染图，多模态逐项看图检查重叠、压焊盘/压过孔、极性与比例，严禁只看 JSON/DRC 盲交
6. **独立子 Agent 盲审 & 投板导出**：由脱离画板上下文的独立只读 Agent 重新对照原厂 PDF 复核 Pinout、ESR、热阻、载流压降与间距，闭环后导出 Gerber / BOM / CPL → **【人工卡口 3：投板前终审】**

---

## 二、前置软件与插件安装

### 1. 基础运行环境（必装）
| 软件 | 版本要求 | 用途 | 获取方式 |
| --- | --- | --- | --- |
| **Git** | 任意现代版本 | 拉取上游 Skills 与 MCP 仓库 | https://git-scm.com/ |
| **Node.js**（含 `npx`） | `20+` | 运行 `@jlcpcb/mcp`、`KiCAD-MCP-Server` 与 `easyeda-api` | https://nodejs.org/ |
| **Python 3** + **Pillow** | `3.10+` | 运行 `hw.py` 统一 CLI 与 PCB 视觉审计渲染器 | https://www.python.org/，安装依赖：`pip install pillow` |

### 2. EDA 软件与必备插件（二选一或同时安装）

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
4. **KiCad MCP Server（本地编译一次）**：
   ```bash
   git clone https://github.com/mixelpixx/KiCAD-MCP-Server.git
   cd KiCAD-MCP-Server
   npm install && npm run build
   ```

### 3. 电路仿真器（强烈推荐）
| 软件 | 安装方式 |
| --- | --- |
| **Ngspice 47+** | • **Windows**：从 [SourceForge](https://ngspice.sourceforge.io/download.html) 下载解压，将 `bin` 目录加入 `PATH`（或设置环境变量 `NGSPICE_PATH` 指向 `ngspice_con`）<br>• **macOS**：`brew install ngspice`<br>• **Ubuntu/Debian**：`sudo apt install ngspice` |

### 4. MCP Server 与外部 Skills 清单
完整的依赖与上游地址统一声明在 [skills.manifest.json](./skills.manifest.json)：
- **MCP Server**：
  - `@jlcpcb/mcp`：嘉立创/LCSC 实时查库与数据手册（通过 `npx -y @jlcpcb/mcp@latest` 自动运行，免安装）
  - `KiCAD-MCP-Server`：KiCad 10 原理图/PCB/DRC 控制（按上方步骤本地构建）
- **外部 Skills（可由 `python3 hw.py install --include-external` 一键自动拉齐）**：
  - `kicad-happy`（11 技能：`kicad` / `emc` / `spice` / `bom` / `datasheets` / `lcsc` / `digikey` / `mouser` / `element14` / `jlcpcb` / `pcbway`）
  - `pcb-layout-design`（PCB 布局布线与投板评审规范）
  - `easyeda-api`（嘉立创 EDA 官方 API 文档与 WebSocket 桥接，自动执行 `npm install --omit=dev`）
  - `easyeda-agent`（随路线 A 官方安装器与 CLI 同步安装，避免版本错配）

---

## 三、快速上手（统一入口 `hw.py`）

> 以下示例使用 `python3`（Windows 上若命令名为 `python` 或 `py`，直接替换即可）。

### 交互式引导（推荐人类使用，无需记参数）
```bash
python3 hw.py
```
运行后弹出交互菜单，按提示选择即可完成：
- `[1]` 环境自检（`doctor`）
- `[2]` 安装 Skills 并输出 MCP 配置参考（`install`）
- `[3]` 创建新硬件项目（`new` — 仅需输入路径、项目名与是否嵌入技能，产品细节在项目内直接与 AI 讨论）
- `[4]` 启动/检查 EasyEDA 守护进程（`daemon`）

### 非交互子命令（适合自动化脚本与 AI Agent 调用）
```bash
# 1. 环境自检
python3 hw.py doctor

# 2. 全局安装本仓库 hw-product-flow + 全部外部技能（加 --dry-run 可先预览，加 --link 可软链自有技能）
python3 hw.py install --mode global --include-external

# 3. 新建标准 6 目录硬件项目（加 --embed-skill 随身携带 AGENTS.md / CLAUDE.md / hw-product-flow）
python3 hw.py new ./my_sensor_v1 --name "My Sensor Node" --embed-skill

# 4. 启动/检查 EasyEDA daemon
python3 hw.py daemon

# 5. 渲染 EasyEDA PCB 视觉审计图
python3 hw.py render eda/pcb_dump.json eda/pcb_silks.json audit/pcb_visual.png
```

### 配置 MCP（按需）
将 [mcp.template.json](./mcp.template.json)（或 `hw.py` 安装向导输出的 JSON）合并到你所用 AI 客户端的 MCP 配置中；如使用 KiCad 路线，将 `<PATH_TO_KICAD_MCP_SERVER>` 与 `<PATH_TO_KICAD_BIN_DIR>` 替换为本机实际路径（`@jlcpcb/mcp` 无需改路径）。

---

## 四、一句话启动新产品

用 AI Agent 打开新建好的项目目录后，直接输入：

> 「使用 `hw-product-flow` 启动新硬件项目：我想做一款 Type-C 供电的 ESP32-S3 温湿度监控板，目标尺寸 ≤50×35mm，四角 M2.5 安装孔，使用嘉立创 EDA + 经济型 SMT（阻容 0603 基础库），请先完成阶段 1 方案与 BOM 选型并等我确认。」

## 五、仓库目录结构

```text
ai-hw-workbench/
├── README.md
├── AGENTS.md                            # 通用硬件设计红线（6 条硬规范）
├── hw.py                                # 跨平台统一 CLI 入口（交互式菜单 + 子命令双模式）
├── mcp.template.json                    # 标准 MCP 声明模板（零本机硬编码路径）
├── skills.manifest.json                 # 声明式外部 Skills / MCP / 软件依赖清单
├── install.py                           # 跨平台安装核心模块
├── scripts/
│   └── check_env.py                     # 跨平台依赖自检模块
└── skills/
    └── hw-product-flow/
        ├── SKILL.md                     # 6 阶段 SOP + 多 Agent 单写多读协议 + 独立盲审指令
        ├── templates/
        │   ├── spec.template.md         # 产品规格书模板
        │   └── audit_report.template.md # 独立盲审标准报告模板
        └── scripts/
            ├── init_hw_project.py       # 新项目 6 目录脚手架
            ├── start_easyeda_daemon.py  # 嘉立创 EDA daemon 跨平台自动发现与健康检查
            └── render_easyeda_pcb.py    # 跨平台高清 PCB 视觉审计渲染器
```
