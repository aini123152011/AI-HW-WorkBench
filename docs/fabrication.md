# 用 KiCad 10 交接一版 PCB

当硬件工程师准备交出一版装配板时，`fabloom capture` 从已保存的 KiCad 工程导出设计证据。结构工程师可以核对安装孔和板边接口，评审者可以打开同一版原理图、PCB 图和 STEP。`fabloom verify --stage fabrication` 汇总各项检查，便于在设计变更后识别已过期的交接记录。

## 1. 准备产品工程

下面的命令在产品根目录运行。已有工程可先执行 `fabloom init` 补齐项目文件。将主板、根原理图和 KiCad 项目放在同一目录、使用同一文件名，例如 `hardware/eda/board.kicad_pcb`、`board.kicad_sch`、`board.kicad_pro`。子图可使用自己的名称。按实际设计填写 `spec.md`、`contracts/pinmap.json`、`contracts/mechanical.json` 和适用的通信契约，然后生成固件与结构参数。

```sh
fabloom validate --strict
fabloom codegen
fabloom codegen --check
```

采集机需要能从 `PATH` 调用的 KiCad 10 `kicad-cli`，可用 `kicad-cli version` 核实版本。Windows 安装后可把 KiCad 安装路径下的 `bin` 加入本次终端的 `PATH`。项目局部的符号库、封装库、自定义规则与引用的 3D 模型应在该机器上可解析。把自有库和模型放在工程内并用项目相对路径引用，有助于换机重建。系统库、工程之外的模型和本机环境变量需要团队另行记录版本和来源。[KiCad 下载](https://www.kicad.org/download/)

## 2. 对齐 PCB 与外壳的坐标

`contracts/mechanical.json` 使用 `units: "mm"`、`origin: "pcb_bottom_left"`。从 PCB 顶面看，外框包围盒左下角为原点，X 向右，Y 向上。工具读取 KiCad 导出的毫米制 IPC-2581C，在这个坐标系中比较板宽、板高，以及契约中列出的孔和开口。

| 契约条目 | 如何测量 |
| --- | --- |
| `pcb.width_mm`、`pcb.height_mm` | 比较外轮廓包围盒在 X、Y 方向的跨度。当前解析器支持单板的一个闭合线段多边形外框。 |
| `mounting_holes[].id` | 填实际封装位号，如 `H1`。当前支持封装原点处的单一圆钻孔，核对 `x_mm`、`y_mm`、`drill_mm`；存在 `plated` 字段时还核对镀铜状态。 |
| `edge_features[].designator` | 填连接器等板边器件的实际位号，如 `J1`。`center_x_mm`、`center_y_mm` 表示开口中心。为每个开口声明 `opening_offset_board_xy_mm: [dx, dy]`，从贴装后的封装原点沿板坐标轴指向开口中心。 |
| `edge_features[].footprint_pose` | 偏移非零时必填。`side` 取 `top` 或 `bottom`，对应原生 IPC-2581 的 `layerRef` 值 `F.Cu` 或 `B.Cu`。`rotation_deg` 表示同一导出中 `Component/Xform` 的 `rotation` 角度，省略变换时为 0°。角度按整周等价比较，如 −90° 与 270°。 |
| `eda_xy_tolerance_mm` | 机械契约的顶层字段，默认 `0.01`。几何数值的 `delta_mm` 为 EDA 值减契约值，绝对值在此容差内通过。外壳制造和插拔所需公差分别在机械设计中评估。 |

例如，顶面零度安装的 J1 锚点为 `(3.0, 17.5) mm`，器件图纸给出的左侧开口中心为 `(0.0, 17.5) mm`。在该开口的机械契约中填入 `"opening_offset_board_xy_mm": [-3.0, 0.0]` 和 `"footprint_pose": {"side": "top", "rotation_deg": 0}`。更换安装面或旋转 J1 后，`J1.footprint_pose` 会报告新旧姿态。此时原偏移已失去依据，中心比对暂停，需按新装配方向重新测算偏移并更新契约。开口与锚点实际重合时可填 `[0.0, 0.0]`，按需声明姿态，例如用于约束插口朝向。

B 版沿 Y 正向将 J1 平移 2 mm，且安装姿态维持原值时，若契约仍写 `17.5`，`J1.center_y_mm` 应报告 `delta_mm: 2`。纯契约校验还会核对开口在板边方向的完整宽度，左、右边沿 Y 检查，上、下边沿 X 检查。

## 3. 采集并查看设计证据

```sh
fabloom capture --board hardware/eda/board.kicad_pcb
fabloom verify --stage fabrication --json
```

在产品外调用时可写 `fabloom capture ../my_sensor_v1 --board hardware/eda/board.kicad_pcb`。`--board` 始终相对于产品根目录。命令从输入文件的快照执行原生导出；成功后将 `audit/fabrication/latest.json` 指向新的采集 ID，旧采集目录继续保留。首次采集后若尚未填写评审记录，`verify` 将列出 `engineering review` 为 `missing`。

| `audit/fabrication/<采集ID>/` 中的文件 | 用途 |
| --- | --- |
| `manifest.json` | 记录板路径、机械契约的版号、KiCad 版本、采集时间，以及工程内相关输入和所有导出文件的 SHA-256。离线复查需同时取得当版工程源文件、契约、派生代码、采集目录及其 `latest.json`。 |
| `erc.json`、`drc.json` | 核查原生 ERC、DRC、未连线与原理图一致性。报告列出错误、警告、排除项和忽略规则数；存在原生错误会使该项失败，警告、排除和规则设置需在评审中判断。 |
| `board.xml`、`board.step` | IPC-2581C 用于上表中的 XY 与钻孔核对。复核会报告 STEP 导出日志中明确提示无法加入的模型或找不到的文件。还应在结构 CAD 中打开 STEP，检查封装是否关联了正确模型、器件高度、干涉与插拔空间。 |
| `schematic.pdf`、`top.svg`、`bottom.svg` | 打开原理图和两面的铜层、丝印与板框，检查接口、位号、极性标识和干涉。 |
| `gerbers/`、`drill/`、`bom.csv`、`placements.csv` | 导出 Gerber 和 Excellon 钻孔，以及排除 DNP 的 BOM 和贴装坐标。校验器读取 Gerber 作业的层列表、钻孔文件、CSV 必需列和数据行。交板厂时仍需复核具体层叠、装配面和角度约定、替代料和厂商接受的文件格式。 |

## 4. 记录本版评审并离线复核

评审者查看采集产物，在产品根目录新建 `audit/fabrication-review.json`。把 `latest.json` 的 `capture` 原值填入记录，再填写实际评审人、决定和依据。下面是暂缓交接时的格式示例。

```json
{
  "capture": "9c41814e613e4c2dbdeb52f3d60c89d6",
  "reviewer": "结构工程师（示例）",
  "decision": "hold",
  "notes": "J1 开口中心已核对，仍需检查插头尾套和外壳筋位的插拔净空。"
}
```

`decision` 接受 `hold` 或 `approved`，`reviewer` 和 `notes` 均需非空。待处理项关闭后，记录结论及对应评审图、手册或仿真记录的位置。重新采集会产生新 ID，需对新产物复核并更新评审。五个专业方向的详细审查可使用项目中的 `audit/audit_report_template.md`。[工程评审流程](../skills/hw-product-flow/SKILL.md)

```sh
fabloom verify --stage fabrication --json
```

`verify` 只读取工程和采集文件，可在只有 Python 3.9+ 的 CI 机器上用源码入口运行 `python /path/to/Fabloom/hw.py verify /path/to/product --stage fabrication --json`。只有逐项都为 `pass` 时退出码为 0。其余情况返回非零，可按项目名与 `detail` 或 `findings` 定位原因。

| 状态 | 常见原因和处理 |
| --- | --- |
| `missing` | 缺少采集、必需文件、契约位号、偏移或可解释的报告结构。根据 `detail` 补数据；几何格式不受支持时需人工核对并明确该项的范围。 |
| `stale` | 源设计、契约、派生代码、导出或评审引用已变化。检查列出的文件，按需先更新契约、生成代码，再重新采集并评审。 |
| `violation` | 原生报告有错误、尺寸差异超过容差、严格契约失败或评审为 `hold`。根据测得的差值、报告或评审意见修正对应工程环节。 |

## 5. 实际使用范围

这一流程适用于能够提供 KiCad 原生工程和装配数据的单板。第一版可用于资料交接，后续改版可发现旧评审、旧 BSP、孔位或连接器位置漂移。拼板、偏心或槽形安装孔、非支持的轮廓表达需要另行处理。空 BOM 的裸板也超出当前装配板检查范围。使用 EasyEDA 的工程可用 `fabloom render --strict` 筛查导出几何，再在 EasyEDA 内保存、重载、执行原生检查与目审；这里的 `capture` 适配 KiCad 10。

`verify` 通过表示这一版资料满足上述交接检查。原理图电源裕量、IC 封装与 PCB 网络逐脚一致性、连接器真实开口、Z 向干涉、工厂 DFM 和实板电气性能，各自需要原厂资料、设计审查或供应商及样板证据。回板后可在 `audit/` 记录样板版号、序列号、固件构建、上电电流、实测电压、满载温升和装壳结果。仓库的两版温湿度样例使用虚拟器件，适合演练软件联调与协议回放。[离线参考工程](../examples/env_sensor/README.md)
