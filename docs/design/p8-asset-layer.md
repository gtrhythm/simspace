# P8-B · 资产层扩到四台落地记录（task-23）

> **状态**：现行（2026-11-29 · 机检全绿）。
> **一句话**：把"程序化真几何资产"从只有 laser-engraver 一台扩到**四台**（laser-engraver / telehand /
> coffee-switch-actuator / lab-thermal）—— 资产层由此成为**几何唯一真源之外的渲染几何真源**：
> 渲染读资产层（`assets/meshes/<part_id>.mesh.json`），CAD 投影读属性层包络（F_cad），两条管线**同源于空间定义的 `geom_*` / 映射表**。
> 依据：用户"CAD 还是块拼接"的反馈 → 根因 = 两条几何管线从未交汇 + 资产层只覆盖一台。

---

## 1 · 生成器参数化（tools/gen_mesh_parts.py）

| 改动 | 内容 |
|---|---|
| **空间真源定位** | 原来硬编码 `space/le-engraver.json` ⇒ 新 `resolve_space_path()`：`SPACE_FILES` 表登记四台的空间文件名；表外 app 用 glob 兜底（`space/*.json` 里含 `members` 的唯一文件，多于一个报错不猜） |
| **尺寸继承** | 新 `resolve_size()`：映射表 `size` 给了用映射表；`size: null` ⇒ **继承成员 `geom_size_x/y/z`**（visual-binding-spec §2.3 原文口径）⇒ telehand 76 件 / lab-thermal 15 件（全 null）由此拿到真源尺寸；两处都没有 ⇒ 记 skip 不猜 |
| **按 app 派生形态** | `CYLINDER_PREFIXES`（前缀 → 圆柱 + 轴向：telehand 的臂管/关节沿 x、滑轮/绳鼓/绕线轮/弹簧/腱鞘沿 z）；`APP_BUILDERS`（整件构造器：lab-thermal 的 rack → **型材框架**、fan/exhaust_fan → **风机**） |
| **新几何** | `profile_frame()`：四立柱 + 顶/底各四道横梁（截面复用 `alu_profile`，30 mm…40 mm 铝型材）⇒ **直接修掉 D6"机架是实心盒"缺陷**（渲染里能看见框内设备）；`fan_geometry()`：机箱 + 前面板风扇圈 + 轮毂；`alu_profile()` 增相邻重复点去重（修出 192 个退化三角形的既有隐患） |
| **零改动** | rounded_box / cylinder / extrude_profile / bench / rail_profile 等既有算式一行未动 ⇒ laser-engraver 重生成聚合哈希不变（机检 A4 钉死） |

## 2 · 三台新资产

| app | 件数 | 形态要点 |
|---|---|---|
| `apps/telehand/assets/` | 76 mesh + manifest | 指套盒（圆角盒）· 滑轮/绳鼓/绕线轮/弹簧卷/腱鞘（**真圆柱**，轴向按运动学：盘类沿 z、管类沿 x）· 臂管/关节（圆柱）· 电机/相机/连杆/张紧座（圆角盒） |
| `apps/coffee-switch-actuator/assets/` | 20 mesh + manifest（**合并**，见 §4-3） | 机壳/滑架/压指/支架/电机板/夹具（按 visual-map 显式尺寸的圆角盒/小件） |
| `apps/lab-thermal/assets/` | 15 mesh + manifest | **机架 = 型材框架**（D6 修法）· 风机/排风机 = 风机构造器 · 其余（电源/加热/制冷/传感器/相机/dev）圆角盒 · 尺寸全继承空间 `geom_*` |

manifest schema 与 laser-engraver 同规格（`simspace-asset-manifest/1.0`）：`asset_id / kind / path / sha256 / license=CC0-1.0 / source=meshgen/1.0 / author=human / acquired_on`，全部仓库内自产、零许可争议。

## 3 · 机检（tools/check_asset_layer.sh，一条命令，A1–A4）

| # | 管什么 | 实测 |
|---|---|---|
| A1 | manifest 每条 sha256 与文件字节一致 · path 存在 · license 在允许表 | 四台全过（laser 50 · telehand 76 · coffee 50 · lab 15 条） |
| A2 | mesh.json 自洽（复用 `check_asset_health.py`：索引范围/退化三角形/绕向）| 四台全过（lab 曾报 192 退化三角形 ⇒ 根因 alu_profile 角点重复，已在生成器修掉） |
| A3 | **渲染侧一致性**：`meshes/<part_id>.mesh.json` 与 visual-map parts 一一对应（extra 件必须登记在 manifest，如 laser 的 uv_probe）| 四台全过（76/20/15 全覆盖） |
| A4 | **可复现**：laser-engraver 重生成聚合哈希不变 | 过（5e4d2837…） |
| 渲染实证 | `export_pose` + `cprime_studio --geometry-assets apps/lab-thermal/assets/meshes` 出帧 320×240 | **15592 个三角面被渲染侧真实读入**；机架呈开放型材框架，设备可见 ✓ |

`selfcheck.py` 395/395 全绿。

## 4 · 诚实边界与记账（不藏）

1. **程序化资产是"按真源尺寸重建的工程近似"，不是原始工业 CAD 面** —— 圆角/截面/螺纹都是参数化近似；CAD 工具链产出同格式即可替换，渲染器与存储层不动（这是资产层格式的既定设计）。
2. **运动件两态未做**：telehand 运动件（绳鼓/关节）按**基准态**建；"按运动范围出两态/关键帧网格"属资产变体，本轮未做（记缺口，待资产变体机制）。
3. **coffee manifest 合并**：`tools/build_asset_manifest.py` 目前**整表覆盖**，会冲掉 coffee 既有的 30 条 `media/stl`（CAD 轨）清单条目 —— 本轮手工合并为 50 条（CAD 轨 + 渲染轨并存，`asset://cad/*` 与 `asset://mesh/*` 不冲突）；**建议后续给 build_asset_manifest.py 加合并语义**（不在本任务写域，记账不擅改）。
4. **laser-engraver bench 条目 sha 刷新**：重生成后 bench.mesh.json 字节与旧 manifest 不一致（生成器历轮演进所致，A4 证明现在可复现）⇒ 按清单口径刷新该条 sha256，产物字节为当前生成器输出。
5. **evidence 轨不读资产**：`cprime_raster`（证据轨）不消费资产层；资产走 display 轨（`cprime_studio` / `--geometry-assets`）。判定结论与资产层零耦合（结构上不经过）。
6. **本任务新增 `tools/check_asset_layer.sh`**（task 写域未列，为满足交付⑥新增；与 task-22 的引擎侧 asset-mesh 族写域不冲突）。

## 4b · P10-B · 薄壁壳体（task-27 · 2026-11-29）

**背景**：用户实测 coffee `machine_body` = 300³ mm **实心圆角盒**（972 三角）⇒ CAD 里不透明、内部件全被挡（D6 病根在资产层的表现）。

**口径**（gen_mesh_parts.py 新增构造器；尺寸仍全取真源 visual-map size / 空间 geom_\*，不发明）：

| 构造器 | 形态 | 用在 |
|---|---|---|
| `shell_box` | 四壁 + 顶/底板围合，**板厚 3 mm**（工程铝板量）；前壁开**窗**（尺寸以"让内部件可见"为准） | coffee `machine_body` |
| `bed_shell` | 上面板 8 mm + 四周裙板 3 mm，**底面开放** | laser `bed`（台面下方结构可见） |
| `profile_frame`（既有） | 型材框架 | lab `rack`（复核：四面敞开，无实心面 ✓） |
| `fan`（既有）/ 圆角盒（既有） | 风机面罩 / 独立器件（内部无件可看，保持实体） | lab 风机 / power 等 |

**量化机检（check_asset_layer.sh 新增 A5）**：每个壳体件在 mesh.json `provenance.shell` 记 `solid_volume_m3 / bbox_volume_m3 / volume_ratio / openings / internals`（体积按解析板件累加或 shoelace 截面×长度，不是目测）：

* 判据①：`volume_ratio ≤ 0.35`（是壳不是实心块）**或**整面开放（敞开底面/框架的等价判据）；
* 判据②：内部件包围盒与外壳**相交但未被完全包住**（被完全包住 ⇒ 不可见 ⇒ FAIL）+ 窗口面积 ≥ 内部件投影；
* **实测体积占比**：coffee machine_body **0.058**（972→8748 三角，前窗 100×100 mm）；laser bed **0.422**（20 mm 薄板 + 底面整开 0.1024 m² ⇒ 走"整面开放"支）；lab rack **0.023**（框架，复核通过）。

**诚实边界**：程序化壳体仍是**按真源尺寸重建的工程近似**（板厚/窗口为工程常见量，非原始工业 CAD 面）；薄壁板件在渲染里单面可见性依赖法线方向（fix_winding 统一纠正）。

**本轮实测登记的两个未决/缺口**：

1. **G-coffee-shell-internal（真源布局）**：coffee 真源里 `switch_housing/switch_rocker` 的世界位置在 machine 壳体**顶面之外**（壳体 z∈[−0.3,0]，件 z≥0）⇒"内部件在壳内"语义不成立（可见性反而天然成立）。A5 对"不相交"记 **WARN 不 FAIL**（可见，但"内部"语义待真源把件放进壳内——coffee 布局真源归 p2-coffee/task-16 挂接树，不在本任务写域）。
2. **G-render-coffee-pose（renderkit 缺口）**：`export_pose` 对 coffee 空间跑内核报 `BAD_DIMENSION` ⇒ coffee 资产渲染复核无正路交接面；本任务用手搓交接面 + **A5 几何判据**（可算、与渲染器无关）替代观感确认。已报 lead 记 ledger；正路修复归 renderkit 侧。另观察到：本轮 `p3-check` 重生成的四台 `assembly.step` OCCT 读出 0 形状（同一 OCP 读 12:28 旧文件正常 ⇒ 为 mesh-export 现行代码回归，属 task-22 在途改动，非本任务引入，已报 lead）。

## 4c · 文件清单增量（P10-B）

`tools/gen_mesh_parts.py`（shell_box/bed_shell/shoelace/SHELL_PARAMS/provenance.shell）· `tools/check_asset_layer.sh`（A5）· `apps/{coffee-switch-actuator,laser-engraver,lab-thermal}/assets/meshes/`（machine_body/bed/rack 重生成 + manifest sha 刷新）· `artifacts/coffee-switch-actuator/asset-render/`（渲染复核帧）。


## 4d · 轨道G · 声明化收口（task-35 · 2026-11-30 · ADR-0052 §2 反例退役）

**改动**：`APP_BUILDERS / CYLINDER_PREFIXES / PROFILE_PARTS / SHELL_PARAMS` **全部退役**（在册反例清零，机检 A6 源码扫描钉死）。形状改为**特征树声明**（`DECLS`，part_id → 树，是数据不是分支）+ **求值器** `eval_tree`（词汇封闭 10 算子：rounded_box / cylinder / washer / threaded_rod / extrude_rail(矩形截面) / bench / frame / shell / bed_shell / fan）。参数引用指向真源：`$size[i]`/`$size:min/max`（视觉绑定表 size，含继承 geom_*）· `{"$member":…,"attr":…}`（跨成员 geom_*）· `{"$part":…,"size_index":…}`（同表其它件，如 z_screw 直径 = x_screw 真源 ∅8 mm）· `ratio_of`（工程常规比，如孔径 0.45×外径、螺母座高 1.5×丝杠径——工程常规量在树里显式声明，不是拍脑袋）。每件 provenance 记 `generation = {mode: declarative-feature-tree, tree, resolved_params}`。

**新算子/新资产**：
* `washer`（带孔件环形网格，端面四边化 ⇒ 零退化）：coffee drive_pulley（皮带轮盘件，声明随形态更新 size [37,11,37] mm）· laser z_nut_seat（Z 螺母座 ∅40/孔∅8/高12）；
* `threaded_rod`（**外径=声明直径**，螺纹波幅内含；分段 16 压三角形预算）：laser x/y/z_screw（z 丝杠为此前缺件，视觉绑定表已补 axis_z 两装配件 z_screw/z_nut_seat）；
* `extrude_rail` 矩形截面（cross_i 两维 ⇒ 包络与声明逐轴一致）：coffee guide_rail / belt_loop / cross_bar（带条）；
* telehand 30 件圆柱语义化（滑轮/绳鼓/绕线轮/腱鞘/臂管/关节，此前经前缀表，现全部为显式声明）。

**覆盖统计（134/134 件全部声明化）**：laser 23（圆角盒 10 · 丝杠 3 · 导轨 4 · 圆柱 1 · 环 1 · 床身壳 1 · 台 1 · 框架 0·glb 1 · 探针 1 · 其它 1）· telehand 76（盒 46 · 圆柱 30）· coffee 20（盒 14 · 导轨/带 3 · 圆柱 1 · 壳 1 · 环 1）· lab 15（盒 12 · 风机 2 · 框架 1）。语义件（非默认圆角盒）占比 = 按设备工程语义逐件声明的结果；剩余圆角盒 = 包络为矩形的板/座/盒件（矩形包络与圆角盒一致，无语义损失）。

**真源修正两处（声明随形态更新，Lead 裁定口径）**：coffee drive_pulley size [0.006,0.0637,0.0637]→[37,11,37] mm（盘件包络 [OD,H,OD]）· laser y_screw size [0.03,…]→[0.008,0.5,0.008]（丝杠包络 = 直径∅8，原 30 mm 抄自导轨宽）。visual-map 附 size_note 留痕。

**机检新增**：A6 = 硬编码分支零残留（0 处）· A7 = **132 件可由声明重算**（同一求值器：体积解析式 == provenance 登记值 · 重算网格顶点数/包围盒 == 资产实测，界 1e-9）。

**诚实边界（不变）**：程序化资产仍是"按真源尺寸重建的工程近似"，非原始工业 CAD 面；螺纹为三角波近似（波幅内含于声明直径）；圆角盒体积按包络积计（倒角不计，解析口径与 A7 一致）。


## 4e · 轨道G 追加收口（M2/M4 联动反馈 · 2026-12-01）

**三件修复**：
1. **水密性**：生成器求值后统一 `weld_vertices`（重合顶点焊接）⇒ 闭合原语（盒/圆柱/环/丝杠）边界边清零 = 水密（此前 89/135 件因逐面网格接缝重复顶点而"开放壳"）。剩余非水密 = **设计即薄壁/组合板件**（machine_body 36 · rack 272 · fan 384 · bed 12 条 T 型交界边）——多板叠加非布尔并，按纪律显式登记（`provenance.watertight` 逐件记边界边数与口径；布尔并归 geo-kernel M2 后续档）。
2. **直径引用分量修正**（M2 E2 逐件体积对账抓出的 9 件）：telehand `CYL_Z` 直径从 `size:min` 改为 **`size[0]`**（绳鼓 Ø34 曾被做成 Ø16 ⇒ 传动比错）· z_screw/z_nut_seat 声明写**本零件**尺寸（∅8×210 / ∅40×12，不抄成员包围盒）· fan 风扇圈/轮毂**内嵌**（实测 bbox == 声明 size）。新机检 **A8**：资产网格实测 bbox == 声明尺寸（≤2% 或 2mm），132 件核对通过。
3. **A9（Lead 交付）带符号体积 > 0** 保持全绿；A7 重算路径同步焊接（顶点数/包围盒与资产一致）。

**M4 制造包同步（Lead 三项必改）**：package 行新增 **`member_id` + `member_basis`**（真源关系链：同名视觉件 → 目录名词元+指位对照表 `TELEHAND_ALIAS`（以精确档文件存在为准）→ coffee member_alias → 无对应写 null + 原因）；telehand 自制件几何来源切 **精确档** `artifacts/telehand/exact-mesh/<member>.stl`（46/69 切换，恒定半径圆角=制造语义；其余 23 件无成员对应/无精确档 ⇒ 降级预览档并逐行显式登记 diff_vs_preview ~11% 圆角差额口径）。外购件 `source_geometry.kind=purchased` + 厂商来源必填。

**登记的遗留（不藏）**：① XCAF 逐件颜色本轮实测 telehand/lab/laser **带色=0**（coffee/gear 正常 8/13）⇒ mesh-export STEP 写出器在途回归（p2-tele 写域），外部验证因此红，待其收口；② telehand 剩余 23 件自制件成员对应真源未声明（对照表无法覆盖）⇒ member_id=null + 逐行原因，建议 M5 装配轨补挂接声明。


## 4f · M9 · 螺母座实体化（2026-12-01）

x_nut_seat / z_nut_seat 从"fits 孔位属性"升为**独立零件**：空间成员（geometry.asset_mesh + placement 挂 axis_z/frame + 材质 PLA-CF FDM 默认档）· washer 特征树资产（外径 40 / 孔 ∅8 引 x_screw 真源 / 高 12）· visual-map 装配件（带 ISO H8 孔带）· BOM 自制行（孔 H8 字符串档并存）· 制造包行（自制 FDM + 孔径塞规检验）。laser 资产清单 49→**50**（overview 数字口径表同步）。机检全绿：A1–A9 · 制造包（laser 自制 2/2 几何覆盖）· 公差带 T1–T8 · C1b（laser 2 件自制待精确档重生成，暂无可对账属预期）· registry R1–R8 · selfcheck。遗留：x_nut_seat 精确档文件待 M2 流水线重生成（p2-tele 写域）。

## 5 · 文件清单

| 文件 | 是什么 |
|---|---|
| `tools/gen_mesh_parts.py` | 参数化生成器（空间真源定位 / 尺寸继承 / 按 app 派生形态 / profile_frame / fan_geometry / alu_profile 去重） |
| `apps/telehand/assets/{meshes/,manifest.json}` | 76 件 + 清单 |
| `apps/coffee-switch-actuator/assets/{meshes/,manifest.json}` | 20 件 + 合并清单（50 条） |
| `apps/lab-thermal/assets/{meshes/,manifest.json}` | 15 件 + 清单（机架 = 型材框架） |
| `tools/check_asset_layer.sh` | A1–A4 机检 |
| `artifacts/lab-thermal/asset-render/` | 渲染实证（studio 320×240 · 15592 三角面） |
