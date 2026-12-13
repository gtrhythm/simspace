# 投影目标 × 全部函数 —— 详细文档

> **状态**：现行文档（2026-11-29 · Lead 编写，事实取自实际代码与产物）。
> 配套：[`deliverables-file-inventory.md`](./deliverables-file-inventory.md)（文件清单）· [`projection-registry-spec.md`](./projection-registry-spec.md)（登记表规格）· [`f-assembly-spec.md`](./f-assembly-spec.md)（装配规格）。
> **一句话**：八个投影目标，每个目标由一组**纯函数式**映射实现；所有函数共用同一纪律——只读真源、声明读集、产物带出处、可机检验收。

---

## 0 · 全局约定

| 约定 | 内容 |
|---|---|
| **只读** | 任何投影器**一个字节不写** Space/Run 真源；判定链不经过投影 |
| **声明读集** | 每个工具用 `--list-read-set` 打印它读哪些字段（可复核） |
| **出处** | 产物带 canonical SHA-256（口径 = 内核 `canonical.rs`：键码点升序 · 浮点 17 位定点串） |
| **映射函数族封闭** | `box · cylinder · extrude-dxf · asset-stl · asset-mesh · composite · csg`；**新增族 = 改投影器 + 改机检**，不许临时加 |
| **观测旋钮** | `--hide / --only / --explode / --resolution / --step / --fov` 只改"怎么看/看多少"，不改语义；组合进出处 |
| **诚实边界** | 每一档都声明它**不是**什么（面片≠解析曲面 · 资产≈工业 CAD 面 · SDF 近似等） |

---

## 1 · 目标 `cad-step` —— 带色装配 CAD（STEP AP214）

**做什么**：把整机装配导出成第三方 CAD 能打开的 STEP（实体 + 逐成员颜色 + 装配索引）。

**实现函数**（`tools/mesh-export/` + `tools/geo-kernel/src/step.rs`）：

| 函数 | 职责 |
|---|---|
| `resolve_binding()` | 读成员 `geometry.mapping` + `geometry.asset*` → 决定几何来源族 |
| `faceted_from()` / `box_solid()` / `cyl_solid()` / `extrude_polygon()` | 各映射族的网格化（盒/棱柱/轮廓拉伸/资产网格） |
| `leaf_solid()` | CSG 叶子 → 解析实体（box/cylinder/extrude） |
| `geo_kernel::polygonize()` | SDF → 等值面网格（Surface Nets，确定性） |
| `geo_kernel::write_step()` | 网格/解析面 → **AP214 B-rep**：解析面 `MANIFOLD_SOLID_BREP+ADVANCED_FACE+PLANE`；面片 `FACETED_BREP+POLY_LOOP`；**装配上下文链**（APPLICATION_CONTEXT→PRODUCT→SHAPE_DEFINITION_REPRESENTATION→ADVANCED_BREP_SHAPE_REPRESENTATION + GEOMETRIC_REPRESENTATION_CONTEXT）；**逐成员颜色** `STYLED_ITEM→COLOUR_RGB` |
| `emit_solid()` | 边共享（键 = 顶点对）+ 壳/面/环构造；**零面积面剔除**（退化三角形登记，不静默丢） |

**读集**：`space:members[].attrs.geom_* / geometry.* / pose` · `map:parts[].member_id / color / role` · `run:probes.snapshots[]`（`--envelope --step k` 取 `pos_act`）。

**产物**：`artifacts/<app>/assembly.step` + `csg-tree.json`（装配索引：`simspace-assembly-index/1.0`，逐成员 solid 数/面数/来源资产 sha256/颜色/装配位姿）+ `assembly.{obj,mtl,ply}`。

**验收**：`tools/step-validate`（S1 头 · S2 单位 mm · S3 引用完整性 · S4 边/壳拓扑 · S5 索引逐实体对账 · S6 上下文链 · S7 面片链）+ **外部验证 `tools/validate/validate_external.py`（OCCT：读出实体 + BRep 几何有效 + solid/shell 与索引一致）**。

**诚实边界**：面片化 B-rep ≠ 解析曲面（圆孔是多边形近似）；非水密资产 = open shell（不是 solid，但 CAD 仍可见）；布尔未物化（CSG 语义在 `csg-tree.json`，STEP 是叶子交换形态）。

---

## 2 · 目标 `cad-dxf` —— 板件 2D 下料轮廓

**做什么**：把板件类零件的 2D 切割轮廓导出为 ASCII DXF（R12），供激光/线切割下料。

**实现函数**（`tools/dxf-export/`）：`parse_dxf_loop()`（读板件轮廓）· `extrude_loop()`（轮廓 → 2.5D 侧壁）· 轮廓点数/范围对账。

**读集**：`space:members[].attrs.geom_*`（板件尺寸）· `catalog` 板件定义 · `params`。

**产物**：`artifacts/<app>/dxf/*.dxf` + `dxf-projection.json`（实体计数/坐标范围/出处）。

**验收**：与旧管线 `media/dxf/*.dxf` **逐字节一致**（12/12）· 实体计数/坐标范围对账（≤1e-6 mm）· 外部验证 `ezdxf` 读出实体数与包围范围。

**诚实边界**：折弯件导出的是**折弯前**平面下料轮廓；轮廓真源目前是声明式 BLUEPRINT 常数（板件在空间里尚无成员几何，G-tele-3 族缺口）。

---

## 3 · 目标 `cad-bom` —— 零件配置合并视图

**做什么**：BOM（零件目录）× 空间成员几何 × 变体覆盖 → 每零件一行的合并视图。

**实现函数**（`tools/bom-projection/`）：目录读法（`parts-*.json` 与 `categories[]` 两代形态）· 挂接发现（成员在视觉绑定表里的引用）· 变体覆盖叠加 · 未挂接件显式登记。

**产物**：`artifacts/<app>/bom.json` + `bom.csv`（part_id · 类别 · 数量 · 挂接成员 · 来源文件+sha256 · geom 尺寸 · role）。

**验收**：数量对账（目录条目数 == 视图行数，零丢失）· 未挂接显式列出（`linked=false` + `summary.unlinked_ids`）· 变体覆盖后视图随之变 · 行内 `source_sha256` 与文件字节一致。

**诚实边界**：无 qty 的目录按 1 记并标 `qty_source`；`--map-as-bom` 模式（无采购目录时以视觉绑定表为源）。

---

## 4 · 目标 `gcode` —— 反向刀路导出

**做什么**：把一次物理运行**实际走过的路**投影回 GCode（机器指令）。

**实现函数**（`kernel-rs/src/bin/gcode_export.rs`）：路点重建（`prog_index` 递增事件 ⇒ 到位路点）· 开光区间（`beam_power`）· 比例语义（刀路按行程比例给，换行程不用改刀路）· 逐路径对账。

**读集**：`run:probes.snapshots[]` 的 `pos_target/prog_index@axis_*` 与 `beam_power@head`；**不读**刀路真值 `params.program`（从轨迹投影）。

**产物**：`reverse.gcode`（头部带 `; provenance:` + canonical 哈希）+ `reconcile.json`（逐路径 input/output/误差/容差/pass）。

**验收**：4 路点 × 4 轴 = 16 条路径全过，最大误差 **7.82e-11 m**（容差 = 细分步 2.5e-6 m）· 判定记录四槽逐字段不变（`--diff-records`）。

**诚实边界**：投影的是**指令轨迹 + 观测光功率**；实际落点（`pos_act`）不进刀路；`M3 S` 是开光区间的观测均值（le_v1 无开/关控制量）。

---

## 5 · 目标 `render` —— 呈现轨（渲染引擎）

**做什么**：把同一份空间投影成图像/视频（**外部渲染引擎 renderkit 承担**，非本仓实现）。

**接口**：读同一份 `space` + `visual-map` +（可选）`--envelope`；产物 `render/manifest.json` + `raw/*.rgb/.mask` + `frame_*.png`；**掩码 = 像素↔成员反查链**。

**验收**：visual_audit（映射表对账）· 确定性（两遍渲染逐字节）· 未覆盖清单（遮挡件如实登记）。

**纪律**：渲染器**不得**回写任何状态；换后端结论不变（SP-46/SP-59）。

**本仓另有 `world-render`**（`tools/geo-kernel/src/bin/world_render.rs`）：**世界函数渲染器**——整机装配 = 世界坐标函数 W(p)，渲染 = 球体步进求最近命中，遮挡/深度/颜色由同一个函数给出；证据轨纯平色（颜色==实体逐像素可机检）+ 实体索引图 + 深度图。

---

## 6 · 目标 `mesh-stl` —— 单体三角网格

**做什么**：逐成员导出 binary STL（mm，件中心 = 成员位姿）。

**实现函数**：`box_solid()` / `cyl_solid()` / `extrude_polygon()` / `faceted_from()`（资产网格）· `write_binary_stl()`。

**产物**：`artifacts/<app>/mesh/<member>.stl` + `mesh/manifest.json`（成员↔文件↔出处·sha256·拓扑质量）。

**验收**：三角形数与形状规则一致 · 与 F_cad 尺寸逐成员一致 · 与历史资产包络对账 · 幂等（重跑逐字节）· 退化三角形计数登记。

---

## 7 · 目标 `csg-tree` —— 几何权威表示

**做什么**：导出**封闭词汇的 CSG 表达式树**（几何的"源码"）：任何实现都能按树重建形体。

**结构**（`simspace-assembly-index/1.0`）：每成员 = 表达式树（原语/运算/$attr 参数引用）+ 挂接树位姿 + 来源资产 sha256 + 颜色 + solid 面数 + faceted 标志。

**验收**：与 STEP 逐实体对账（面数/名称/颜色）· 往返（自研读回器 == 生成树）· 外部验证 OCCT 读出的实体与树一致。

**为什么它是"权威"**：STEP/OBJ/PLY 都可从这棵树重建——**格式可换，真源唯一**。

---

## 8 · 目标 `external-validation` —— 第三方解析器验证

**做什么**：用**独立开源实现**验证我们的产物（自研校验器只证明"我们自洽"，不证明"别人读得懂"）。

| 格式 | 解析器 | 判据 |
|---|---|---|
| STEP | **OCCT / OpenCASCADE**（`cadquery-ocp`；与 FreeCAD 同源内核） | 读出实体 · BRep 几何有效 · solid/shell 数与索引一致 · 面/边数合理 |
| STL/OBJ/PLY | `trimesh` | 三角形数 == manifest · 实体数一致 · 可解析 |
| DXF | `ezdxf` | 实体数 · 包围范围 |

**脚本**：`tools/validate/validate_external.py`（只读产物）。

**它抓到过的真缺陷**（自研校验器全部看不见）：`EDGE_CURVE` 第 3 参数须是 curve 而非 DIRECTION · AP214 参数数（EDGE_CURVE 5 参 / PRESENTATION_STYLE_ASSIGNMENT 1 参 / STYLED_ITEM styles 须为 LIST）· id 字段不得补空格 · 复杂实体须整体加括号 · 单位实体 id 与几何段撞号 · 面片网格须用 FACETED_BREP 而非 ADVANCED_FACE · CSG 多叶子并进一个壳 ⇒ 非流形 · 离散轮廓不得用解析 n 边形端盖。

---

## 9 · 登记表层：目标之外的"要不要"决策

**做什么**：把"每个实体对每个目标要不要导出"变成**声明 + 论证 + 机检**（[`projection-registry-spec.md`](./projection-registry-spec.md)）。

**实现函数**（`tools/registry/`）：`decide()`（yes/no 判定 + 理由码）· `export_mode()`（按目标取 mode）· `check_registry()`（R1–R7）· overlay 合并（overrides + corrections）。

**八目标**：`cad-step · cad-dxf · cad-bom · gcode · render · mesh-stl · csg-tree · external-validation`。

**每格三件**：`decision`（yes/no，无未决）· `rationale{code, text, evidence[]}`（两侧都要白名单码）· `export_spec`（仅 yes：mode/mapping/source{sha256,license}/placement/appearance/outputs）+ `verification`（断言 + 实测值）。

**机检**：R1 决策非空 · R2 yes⇒产物存在且含该成员且来源一致 · R3 no⇒理由码合法 + evidence 非空 + **该成员在产物里确实不存在** · R4 mode 词汇封闭 · R5 provenance 哈希与真源一致（真源变即过期）· R6 覆盖率 + envelope 趋势闸门 · R7 顶层索引对账。

**当前规模**：872 格 → **654 yes / 218 no**（telehand 456/160 · coffee 37/11 · lab 90/30 · laser 71/17）。
