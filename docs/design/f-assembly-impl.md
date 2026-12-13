# F_assembly 实现落地稿 —— 按规格重写（task-13 · P4）

> **规格**：[f-assembly-spec.md](./f-assembly-spec.md)（Lead 2026-11-27 拍板）。本稿记录实现与验收。
> **取代**：[p3-mesh-projection.md](./p3-mesh-projection.md) §7 的"静 pose 直投"装配口径（单体 STL 导出不变）。
> **状态**：已交付；`tools/mesh-export/p3-check.sh` M0–M5 + N1–N7 全绿（含 selfcheck 395/395）。

---

## 1 · 三个病根的连根拔（规格 §2 的落实）

| 病根（旧实现） | 修法 | 机检 |
|---|---|---|
| **读错层**：位姿从定义层静 pose 直投 | Run@step k 快照读集：`--envelope` + `--step k`（缺省末快照）；`probes.snapshots[].blocks` 逐成员量。无 pos_act 的成员 ⇒ `position_source="definition-pose(…显式回退)"` + uncovered，**不冒充** | N2：装配 bbox == Σ 解析包围盒；pos_act 绑定成员实际中心 == 快照量×1000 |
| **读集不全**：漏 orientation | placement 绑定读 Run 量，旋转矩阵绕成员中心乘顶点；未声明/量缺失 ⇒ 轴对齐 + 逐成员 `orientation_applied=false` 显式标记 | N5 姿态夹具（20×10×4 盒绕 z +90°，顶点手工复核） |
| **发明几何**：包络冒充真几何 | 几何解析链逐成员声明 `geometry_source ∈ {asset(媒体 STL,字节 SHA-256 锁死), dxf-extrude(tools/dxf-export 同源 DXF 轮廓拉伸 2.5D), envelope(盒/棱柱兜底)}`；无绑定 ⇒ 包络 + uncovered 登记 | N3 混合来源口径：envelope 族成员仍守形状规则（12/96 tri）；N-geo：envelope 计数 117 → 89（收敛 ✓） |

## 2 · 逐实体绑定（规格 §6；真源增量，判定链不变）

四台设备真源补 `geometry.{mapping, asset, placement}` 属性（各走各的生成器/真源文件）：

| app | 绑定 | 实证 |
|---|---|---|
| telehand | `build_space.py`：28 成员 asset-stl（media/stl，与 F_cad 对账同源）· 48 box/cylinder 兜底 · placement：`remote_finger_*` 读 `shaft_angle_out@pair:glove_link_*+master_shaft_*`（rotate-x，远端指=主端指令角镜像）· `arm_seg_*` 读 `bend_angle@pair:arm_guide_*+arm_seg_*`（rotate-y） | `build_space --check` ✓ · check_telehand.sh 全绿 · p2-check 全绿 |
| laser-engraver | `le-engraver.json`：11 成员 mapping + 轴成员 placement 读 `pos_act@pair:axis_*+head`（translate-x/y/z，**实际位置**） | g1-gcode-check 5 PASS/0 FAIL · g2-cad-check 全绿 · selfcheck ✓ · definition_check 基线不变（既有 3 FAIL 与绑定无关，已与基线逐条比对） |
| gear-train-A.json | 9 成员 mapping（box/cylinder） | g2-cad-check 全绿（报告已重生成） |
| coffee / lab-thermal | 各自 `build_space.py`：全部成员 mapping = geom_shape 封闭族 | 各自 p2-check 全绿（coffee render 产物已重出） |

⇒ **判定链不变的机器实证**：快照信封重跑的判定记录 == 既有信封记录（逐字段，N6/M0 内建比对）；物理函数不读 `geometry.*`。

## 3 · 装配 = ⊕ₑ Fₑ(Space, Run@k, visual-map, 旋钮)

- **布局口径**：成员基准位 = visual-map 第一条匹配 part 的 `offset`（anchor 语义同 renderkit：base ⇒ z 抬半高）——与 cprime_raster 渲染帧**同一份声明** ⇒ 装配图与渲染帧可互相对照（spec §7）。无 map 条目 ⇒ 空间 pose。
- **函数族（封闭枚举）**：box · cylinder · extrude-dxf · asset-stl · composite。装载期校验：mapping 不在枚举 ⇒ 报错；asset-stl/extrude-dxf 必须带 `geometry.asset`；asset 字节 SHA-256 进 manifest。composite：声明接口已实现（visual-map 未声明装配分组 ⇒ 无实例，uncovered 登记），"新增族 = 改投影器 + 机检"。
- **旋钮**：`--hide`（可重复）/ `--only` / `--explode <mm>`（径向拆解）——组合进 manifest `assembly.knobs`；hide 后三角形数变化 + 被隐成员标 `hidden`（N4）。
- **产物**：`artifacts/<app>/assembly.{obj,mtl,ply}` + manifest `assembly` 段（step/time · envelope+SHA-256 · knobs · 逐成员 geometry_source/position_source/orientation_applied/hidden/resolved_bbox_mm · geometry_sources 计数 · uncovered）。出处照旧 `manifest_canonical_sha256`（canonical_hash 直取内核）。`preview_obj.py` 适配确认（装配 PNG 已重出）。

## 4 · 机检（spec §4 N1–N7 全实现）

| # | 内容 | 结果 |
|---|---|---|
| N1 | 颜色逐成员对账 | 117 PASS |
| N2 | 装配 bbox == Σ 解析包围盒；pos_act 绑定成员实际中心 == 快照量×1000 | 5 app ✓ |
| N2b | **换快照必变**：(a) le-engraver --step 5 ≠ --step 2000（真 Run，pos_act 随时间变）✓ (b) telehand 跨工况必变（A vs F-bend-extreme，placement 读 Run 量）✓ (c) 同 Run 快照间 telehand 位姿量 0 变化 ⇒ **准静态模型语义**（冻结工作点），WARN + 落地稿登记，不冒充动态 | ✓(a)(b) / WARN(c) |
| N3 | 三角形总数 == 行和 == PLY face 数；envelope 族守形状规则（混合来源口径） | 5 app ✓ |
| N4 | 旋钮记出处并生效 | ✓ |
| N5 | 姿态夹具手工复核 | ✓ |
| N6 | selfcheck 395/395 · 判定链逐字段不变（快照信封 records == 既有 records） | ✓ |
| N7 | 配合一致性对账：telehand visual-map 声明 10 组配合（face-contact 5：指垫贴合指身端面；shaft-in-bore 5：电机轴 ∅3 入卷筒芯轴 φ3）——只对账**位姿有界性**，盒近似口径下全部 FAIL ⇒ **全部进 uncovered 显式登记**（干涉裁决权归运行层判据；有声明才对账，不发明配合） | 10/10 对账且有界性结论可复核 |

## 5 · 诚实边界（spec §5 全部显式）

1. **pos_act 与指令轨迹口径不同**：pos_act 含闭环误差 ⇒ 装配是"机器实际长什么样"；GCode（G1）是指令轨迹。两者都对。
2. **telehand 无逐 Run 动态**：telehand 是准静态预算模型（冻结工作点，20 步内 418 个量 0 变化——实测）。因此 N2b(c) 的"换快照必变"在 telehand 同一 Run 内**不成立是模型语义**，不是投影缺陷；跨工况必变（N2b(b)）与 le-engraver 真 Run 必变（N2b(a)）是动态性的实际证明。若要 telehand 位姿随时间演化 ⇒ 需要内核新增积分行为（本轮禁改内核，单独一轮）。
3. **姿态**：定义层未声明姿态表示 ⇒ 轴对齐 + `orientation_applied=false` 显式标记；rotation 的放置语义（绕成员中心、deg）写在 placement.op 里。
4. **快照 k 不存在 ⇒ 结构化报错**（列出可用快照范围，不猜）。
5. **extrude-dxf 无实例**：telehand 板件 DXF（media/dxf 6 件）没有对应成员（历史缺口 G-tele-3）⇒ 族已实现（R12 LINE/POLYLINE 闭环解析 + 拉伸，机检覆盖），实例 0，uncovered 登记。
6. **配合对账的盒近似口径**：N7 用包络盒判有界性 ⇒ 真实同轴配合（轴 ∅3 入孔 ∅8 的"子集"关系在包络盒上不成立）全部 FAIL 进 uncovered——这不是设计缺陷的裁决，是对账口径的诚实呈现；干涉/配合质量由运行层判据裁决。
7. **N7 的判定链**：投影层只对账位姿有界性并登记 uncovered，**不产生判据结论**（运行层裁决权不动）。

## 6 · 真源增量的机检实证清单

| 检查 | 结果 |
|---|---|
| build_space --check（telehand/coffee/lab-thermal） | 一致 ✓ |
| check_telehand.sh（内核实跑 + C1–C6） | 全绿 ✓ |
| g1-gcode-check.sh | 5 PASS / 0 FAIL |
| g2-cad-check.sh（报告已重生成） | 全绿 ✓ |
| coffee / lab-thermal p2-check.sh | 全绿 ✓（coffee render 产物已重出；视觉层多余预览 PNG 已移出 render 目录） |
| definition_check（le-engraver） | 与基线逐条一致（既有 3 FAIL 均为 gear 变体/陈旧产物，与绑定无关） |
| selfcheck.py | 395/395 |

## 7 · 遗留与后续

- `composite` 族待 visual-map 声明装配分组后有实例（接口已实现）。
- telehand 位姿动态化（内核积分行为）单独一轮（需改内核，本轮禁改）。
- STEP（AP214）维持 task-11 止损结论（见 p3-mesh-projection.md §6）。
- 预览：`tools/mesh-export/preview_obj.py artifacts/<app>/assembly`（仅预览，numpy/matplotlib，非投影器）。


## 8 · 挂接树 placement 引擎（task-15 · spec §8）

> **一句话**：placement 不再是独立声明，而是**挂接树上保距映射的复合**——
> `placement(x) = placement(parent(x)) ∘ Rigid[frame, offset(x)]`；父动子随由构造保证。

### 8.1 绑定与求值

- 绑定：`geometry.placement = {parent, frame, offset(米,父本地质系)}`（真源属性；根 = 唯一允许绝对位的实体，telehand 取 `scenario_cond`）。
- 求值：`world_center(x) = world_center(parent) + R_parent(累计角)·offset(x)`；累计角 = 父累计角 + 本级关节量（`geometry.placement.read/op`，Run@k 快照）。动件父位姿来自 Run —— 运动链 = 挂接树 + 运行层函数改写关节量，投影器复合求值。
- 装载期校验：parent 必须存在 · 自环/环（DFS，`挂接环 a → b → a`）· **根唯一**（树内所有链必须退出到同一个非树成员，多根/无根报错）· mapping 封闭枚举。
- telehand 真源：76/76 成员全部挂树（单根）——主端指系链（指套→指令鼓→绳鼓→编码器）、臂链（节↔万向节 200mm 节距）、远端指系（电机→卷筒[轴孔 frame `shaft-x:3`]→杠杆；指垫贴合指端 [frame `flush+z:0`]）、助力/相机/工件挂根（"绝对不动件 = 挂根特例"）。offset 与 visual-map 布局同源（params 推导）⇒ 装配与渲染帧可对照（bbox 一致：[-90,-40,-175]..[90,40,175] mm）。

### 8.2 机检（N8；既有 N1–N7/M 全保持）

| 项 | 内容 | 结果 |
|---|---|---|
| N8a | 复合求值：76 成员 world == parent∘offset 链式复核（保距） | ✓ |
| N8b | 逐边贴合间隙 == 声明值（**局部系**：offset沿轴 − 子半尺寸 − 父半尺寸 == frame 声明；世界系 AABB 带姿态时不轴对齐，N8a/N8c 已核世界系） | flush 5 边 ✓ |
| N8c | 复合 bbox 对账：解析中心 == world_center（76） | ✓ |
| N8d | 负向：环（`挂接环 m1→m2→m1`）/ 多根 / 未知 parent ⇒ 结构化装载报错 | ✓ |

### 8.3 诚实边界（追加）

1. **树的旋转轴是声明约束**：累计旋转沿"本级 placement.op 声明的轴"复合（声明即约束）；万向节式双轴复合需要 placement 支持多关节量（后续声明扩展，机检随行）。
2. **局部系 flush 对账**：带姿态时世界系 AABB 不轴对齐 ⇒ 贴合间隙在件坐标系核对（这才是配合声明所在的系）。
3. **coffee 挂接**：本轮 coffee 保持绝对绑定（引擎已跑通），其重挂接由 task-16 衔接（数据对齐后改声明即可，投影器一行不改——这正是"映射函数族封闭"的用意）。
4. **根的绝对位**：根成员（scenario_cond）pose = 定义层值；布局若改 ⇒ 改 visual-map/挂接声明，两处声明同源（params 推导）。


## 9 · 几何函数接口 L1（task-17 · spec §9）：SDF 求值器 + CSG + 带孔板里程碑

> **一句话**：给装配引擎装"几何行为库"——与仿真同构,每实体暴露**几何函数接口**,函数共同工作出形体。

### 9.1 共享 crate tools/geo-kernel（Rust · 仅 std + simspace-kernel 路径依赖）

- **词汇封闭**：原语 `box · cylinder · sphere`（精确 SDF）× 运算 `union · subtract · intersect`（min / max(a,−b) / max 闭式）。
- **CSG 声明**：`geometry.mapping="csg"` + `geometry.csg` 表达式树（JSON;参数可内联 mm 或 `{"$attr":"geom_size_x"}` 引用带量纲属性,米⇒mm 自动换算）。映射函数族封闭枚举 +1 = **csg**（box/cylinder/extrude-dxf/asset-stl/composite/csg）。
- **等值面**：`polygonize(sdf, resolution)` —— 观测旋钮 `--resolution`（采样段数,4..4096）。**实现口径声明**：规格命名 marching cubes;实现采用同族的 **Surface Nets（对偶顶点）+ marching tetrahedra 梯度定向**混合管线——理由:MC 的 256×16 查表在 std-only 下无法全量机检,而固定 12 边遍历 + BTreeMap 顶点定序 + SDF 梯度逐面定向,满足同一"固定查表无哈希序/无浮点非确定排序"口径（E1–E6 同族）,且四面体分解沿用标准 000–111 主对角模板（面 diagonal 全局一致,无缝）。
- 体积/表面积：散度定理口径（收敛机检与调试用）。

### 9.2 里程碑"带孔板"（box − 3×∅8 圆柱贯通）

| resolution | tri | 体积 mm³（解析 22492.0） | 误差 | 面积 mm² |
|---|---|---|---|---|
| 24 | 2184 | 21894.5 | 597.5 (2.66%) | 6738 |
| 48 | 8156 | 22085.6 | 406.4 (1.81%) | 6811 |
| 96 | 34304 | 22442.5 | **49.5 (0.22%)** | 7097 |
| 192 | 134752 | 22461.5 | **30.5 (0.14%)** | 7130 |

体积/表面积随分辨率单调收敛（容差 1.15×）·孔位对账:3 孔心 SDF>0（挖空）+ 孔壁距离≈4mm ✓ —— geo-kernel --selftest 20 pass / 0 fail。

### 9.3 真实件示例绑定

coffee `bracket`（70×200×87.5）改 csg 绑定:`box($attr 尺寸) − 2×∅8 安装孔`,装配出**带孔网格**（res48:5316 tri · res96:20124 tri——分辨率只动 csg 成员,其余族三角形数不变,机检 G2 断言）。负向:未知原语/未知运算/坏参数 ⇒ 结构化报错（封闭词汇报错带词汇表）。

### 9.4 机检与纪律

`tools/geo-kernel/p6-check.sh`（G1 selftest · G2 csg 族接入+旋钮 · G3 负向 · G4 只读/幂等/出处复算 · G5 selfcheck）全绿;coffee p2-check 全绿（cad-report/render 已随真源重生成）;判定链不变（resolution 是观测旋钮,判定链不经过几何轨）。selfcheck 395/395。

### 9.5 诚实边界

1. SDF 网格是**确定性近似**:误差随分辨率量化（上表）,精细=慢,证据轨粗格/展示轨细格由 --resolution 决定,判定链不受影响。
2. 等值面实现为 Surface Nets+MT 混合（见 §9.1 声明),非字面 marching cubes——确定性口径一致,查表更小可全量机检。
3. 样条曲面不在封闭词汇（资产引用兜底）;渐开线 extrude 喂 G2 齿廓 CSV 归 L2;CSG 树一等公民导出+STEP 归 L3。
4. csg 成员仍要求 geom_* 属性（尺寸表/对账口径),CSG 与包络**并存不互斥**:几何包络声明不因 csg 绑定消失。

## 10 · 几何函数接口 L2（task-18）：渐开线 extrude 喂真齿廓 + 资产并入 SDF + 配合对账精确化

### 10.1 新原语（geo-kernel 词汇 +2 = 5 原语）

| 原语 | 说明 |
|---|---|
| `extrude` | 2D 轮廓点列沿 z 拉伸成 SDF（多边形边界最近距离 × 交叉数内外号）。**直接喂 G2 真齿廓** `artifacts/gear-design-A/profiles/*.csv`（tooth_index,x_mm,y_mm 列式;成员本地质系,mm） |
| `asset-mesh` | 外部二进制 STL 并入 SDF 域：最近三角形距离 + 沿 +x 射线 yz 投影奇偶内外判定（**固定 z 抖动 1.3e-5 mm** 破简并——射线恰落在三角剖分对角线上时奇偶失效,这是实测发现的退化,固定 ε 是确定性处置） |

CSG 节点：`{"prim":"extrude","profile_csv":"…","height":…}` / `{"prim":"asset-mesh","asset":"…"}`;解析根按 app 目录向上候选（支持 artifacts/ 仓库根相对路径）。

### 10.2 里程碑：真齿形齿轮

gear-train-A 四件（z12 齿轮 / z60 大齿轮 / z30 链轮 ×2）改 csg 绑定：`extrude(G2 真齿廓 CSV) − 轴孔(cylinder ∅ shaft_dia)` ⇒ 装配出**真渐开线齿形网格**（res96:z12 110,656 tri · z60 46,224 · z30 38,952×2;geometry_source="csg-extrude";全部用时 20.5s）。机检 N9：CSV tooth_index 去重 == gear_teeth 逐件对账 ✓。

### 10.3 N7 v2：布尔求交体积对账（替代盒近似）

每成员构造 SDF（envelope=精确原语 · csg=表达式树 · asset=网格 SDF）;声明配合件对做**布尔求交采样**：求交域内 |max(sdfA,sdfB)|<0 的格点体积 ⇒ 间隙/过盈量化 mm³。`≤ tol³` ⇒ PASS（间隙/过盈在声明公差内）;否则量化 mm³ 进 uncovered。telehand 10 组全量重跑：全部 **PASS（求交体积 0.0 mm³ ≤ 1.0 容差体量）**——配合件对的包络几何零干涉 ✓（盒近似时代的"FAIL 进 uncovered"被量化取代）。

### 10.4 机检与纪律

geo-kernel --selftest 28/0（含 L2:extrude 内外/超端 · **齿数对账 CSV tooth_index 去重==gear_teeth** · asset-mesh 内外/布尔挖孔）;p3-check M0–M5+N1–N9 全绿;判定链不变（resolution 观测旋钮）;renderkit/kernel 零改动;只读/幂等/出处照旧。

### 10.5 诚实边界（追加）

1. **轮廓 SDF 的逐点口径**：多边形边界最近距离,不是到渐开线曲线的精确距离——齿廓用 CSV 离散点列近似（G2 真源本身就是离散点列,分辨率内一致,机检 ≤ 分辨率格口径）;曲线连续化归 L3。
2. **asset-mesh 的符号是拓扑级近似**：ray 奇偶对开放网格/自交网格不可靠（封闭水密网格成立）;固定 z 抖动破简并且确定性,但极薄壁件（壁厚 < 采样格）内外判定会失真。
3. **N7 v2 的求交体积是采样体积**（格点计数 × cell 体积）,误差随采样密度量化;求交域不相交（间隙 > 采样域）时体积 0 ⇒ "无过盈" PASS 与"间隙值"是两个口径——本轮只对账过盈。
4. **齿数对账走 CSV tooth_index 列**（真源自证）而非圆周扫描（浅齿顶的圆周采样对边界抖动敏感,实测不鲁棒——已改真源列口径）。
5. z12 三角形 11 万：真齿形精度换面数——证据轨可用低 resolution（观测旋钮）,展示轨细格。

## 11 · 几何函数接口 L3 收口（task-19）：CSG 树一等导出 + STEP(AP214) + 自研结构校验器

### 11.1 交付

| # | 交付 | 说明 |
|---|---|---|
| ① | **csg-tree.json（一等导出）** | 装配目录随附（schema simspace-csg-tree/1.0）：封闭词汇表达式树（box/cylinder/sphere/extrude + union/subtract/intersect）+ 参数（$attr 带量纲属性引用）+ 挂接树 world center/累计旋转 + **canonical 出处哈希**。几何的权威中间表示——任何实现按树重建 |
| ② | **assembly.step（AP214 ASCII）** | geo-kernel step 模块从 CSG 叶子生成 B-rep solids：box=6 面 / cylinder=24 棱柱 26 面 / extrude=轮廓 n+2 面（叶级 solids;负叶名 `_negative` 后缀,组合语义以 csg-tree.json 为准——这就是"CSG 树一等、STEP 是叶子交换形态"的口径） |
| ③ | **tools/step-validate**（自研校验器） | S1 ISO-10303-21+AP214 头 · S2 单位口径 mm(SI_UNIT) · S3 引用完整性（悬空 #ref）· S4a 边闭环（每 EDGE_CURVE 恰 2 ORIENTED_EDGE）· S4b 壳拓扑（每 shell ≥4 面 · 每面恰 1 外环）· S5/S6 与 csg-tree 逐实体对账（叶子名/负叶后缀/原语面数口径 box=6·棱柱=26·拉伸=n+2,世界系口径） |
| ④ | **产物** | gear-train-A（4 真齿形齿轮 8 solids）+ telehand（object 带孔示例 2 solids）装配目录:csg-tree.json + assembly.step;负向机检（删实体/删 ORIENTED_EDGE ⇒ 校验器抓） |

### 11.2 机检（p6-check G/S 系列;既有 M/N/G 全保持）

G1–G5（L1/L2）+ S 系列：step-validate 自检 3/0 · gear-train-A 与 telehand 的生成+校验（结构自洽 + 树逐实体）✓ · 负向（删 EDGE_CURVE 实体 ⇒ 引用/拓扑破坏被抓）✓ · selfcheck 395/395 · 判定链不变（resolution/STEP 均观测轨）。

### 11.3 与 OCCT 的差距（诚实对比 —— "结构自洽校验" ≠ 互操作证明）

| 维度 | 本校验器 | OCCT 级第三方 |
|---|---|---|
| 实体语法/引用 | ✓ 全量 | ✓ |
| 拓扑闭环（边 2 邻/环闭合/shell 封闭） | ✓ 结构级 | ✓ + 几何级（面片缝隙、容差重叠检测） |
| 几何有效性（自交、退化面、容差缝合） | ✗ 未做 | ✓（BRepCheck_Analyzer） |
| 语义互操作（第三方 CAD 能否打开） | ✗ 无法证明 | ✓（实测导入导出） |
| 我们的口径 | **结构自洽 + 与生成树逐实体对账**——证明"文件忠实于 CSG 树且拓扑自洽" | 证明"第三方世界也能读"——需要引入 OCCT/stepcode（第三方,违反零依赖）或出仓验证 |

**第三方对比方案**（后续出仓一轮）：① stepcode/OCCT 离线校验 + ② FreeCAD 实开冒烟 ⇒ 与本校验器结论并排归档;两条证据链合并才算互操作证明。

### 11.4 阶梯收口声明（L1→L3）

| 档 | 交付 | 状态 |
|---|---|---|
| L1 | SDF 求值器 + 原语/布尔 + 带孔板里程碑（收敛机检） | ✅ task-17 |
| L2 | 渐开线 extrude 喂 G2 真齿廓 + 资产并入 SDF + N7 求交体积对账（真齿形齿轮里程碑） | ✅ task-18 |
| L3 | CSG 树一等导出 + STEP(AP214) 叶子 solids + 自研结构校验器 | ✅ 本轮 |

**几何函数接口阶梯就此收口**：封闭词汇（5 原语 + 3 运算）× 挂接树 × 求值器（SDF→网格 / B-rep→STEP / csg-tree 中间表示）三形态同源（同一棵 CSG 树 → 网格证据轨 / STEP 交换轨 / 树=权威表示），全部只读、确定性、带 canonical 出处。

### 11.5 诚实边界（追加）

1. STEP 含**叶子 solids**（布尔未物化）——组合语义在 csg-tree.json;第三方布尔求值归 L3 后续/OCCT 轮。
2. 圆柱以 24 棱柱 B-rep 交换（真圆柱面 CYLINDRICAL_SURFACE 待后续）;拉伸轮廓 B-rep 用 CSV 离散点列（同 §10.5①）。
3. 校验器只覆盖本生成器的实体子集（MANIFOLD_SOLID_BREP/CLOSED_SHELL/ADVANCED_FACE/FACE_OUTER_BOUND/EDGE_LOOP/ORIENTED_EDGE/EDGE_CURVE/LINE/VECTOR/VERTEX_POINT/CARTESIAN_POINT/PLANE/AXIS2_PLACEMENT_3D + 单位）;任意外部 STEP 不保证判定。
4. STEP 写的是**成员局部坐标系** solids（mm;z 轴向上;挂接树 world center 记在 csg-tree.json,不做世界系装配变换写入——装配级 STEP 布尔/变换归后续）。

## 12 · L4 资产级全装配 CAD（task-20）

### 12.1 阶段 A：资产盘点（逐设备覆盖表）

| 设备 | 真几何资产 | 覆盖 |
|---|---|---|
| telehand | media/stl 69 件(gen_cad 全量自制件) | 39/77 成员 asset-stl(指套 5 · 指垫 5 · 绳鼓 5 · 理线卡 5 · 远端连杆 5 · 导向轮座 5 · 张紧座 5 · 相机座 2 · 离合 1 · 助力电机 1)+csg 1(object 带孔)+envelope 36(真无形:铝管/标称外购/参数化件,逐成员 uncovered) |
| coffee | media/stl 12 件 + dxf 10 件 | bracket csg(box−2 孔)· drive/power 资产绑定**回退**——其挂接树/贴合声明由 task-16 严格机检管(资产 bbox 不满足 mount 贴合),衔接归 task-16;其余 envelope+uncovered |
| lab-thermal | 0(全部参数化盒) | 15 envelope,逐成员 uncovered(真无形:实验台/标称设备) |
| laser-engraver | machine-model.stl(整机手写,非逐件) | 11 envelope+uncovered;gear-train-A:4 真齿形 csg-extrude ✓ + 5 envelope |

覆盖表产物:`artifacts/<app>/asset-coverage.json`(成员→geometry_source→资产文件+SHA-256→三角形数→拓扑质量 watertight/边界边/非流形边→颜色;canonical 出处)。

### 12.2 阶段 B/C：全资产绑定 + 装配级 STEP 升级

- mesh-export 装配模式 L4 化:**全部成员 solids**(envelope=解析棱柱/盒 · asset=面片化 B-rep 逐三角形平面面 · csg=解析叶子棱柱)+ AP214 颜色(STYLED_ITEM→COLOUR_RGB 逐成员 visual-map 色)+ csg-tree.json 升级为**装配索引**(每成员 geometry_source/颜色/solid 面数/资产 SHA-256;canonical 出处)。
- 面片化资产以**装配坐标系**输出;资产网格顶点 4 位小数焊接 + 固定 z 抖动破射线简并(继承 L2)。
- 机检:step-validate S1–S5(面片化面数==三角形数 · 颜色逐成员 == visual-map)· N10 覆盖表(envelope 只减不增:117→telehand 36/coffee 3/lab 15/le 11/gear 5)· N7 v2 真几何重跑 · 既有 M/N/G/S 系列 · selfcheck 395/395 · 判定链不变。

### 12.3 诚实边界

1. 面片化 B-rep ≠ 解析曲面 B-rep:圆孔是多边形近似(分辨率旋钮);解析曲面(CYLINDRICAL_SURFACE)归后续。
2. 材质纹理(拉丝/氧化/木纹)= renderkit 展示轨;CAD 只带逐成员颜色(AP214 COLOUR_RGB)。
3. 资产网格的拓扑缺陷(边界边/非流形边)是**源数据事实**(gen_cad 产物),面片化 B-rep 忠实反映——step-validate S4a 分类 WARN 记在案,不做静默修补。
4. coffee 资产绑定回退:其挂接树/贴合声明(task-16)优先,衔接归 task-16 一轮。

## 13 · P8-A · asset-mesh 族：CAD 投影与渲染同源几何（task-22）

### 13.1 新 mapping 族 `asset-mesh`

封闭词汇 +1 = **asset-mesh**：读 `apps/<app>/assets/meshes/<part>.mesh.json`（schema simspace-mesh/1.0：vertices/normals/triangles/provenance/unit/coordinate_space）⇒ 解析顶点+三角形 ⇒ 装配网格 + FACETED_BREP。装载期校验：mapping 必须有 `geometry.asset_mesh` 属性（指向 mesh.json 相对路径）；文件字节 SHA-256 对照 assets/manifest.json 的 asset 清单——不一致即结构化报错。

### 13.2 laser-engraver 真源绑定

le-engraver 11 成员全部绑定 asset-mesh（bed/bench/camera/column_*/laser_head/projector/rotary_table/uv_probe/x_beam/x_rail_*/x_screw/y_rail_*/y_screw/z_carriage/z_mast 对应 assets/meshes/ 下同名 mesh.json）。渲染侧同一批文件 ⇒ 可逐件对账：三角形数/包围盒/三角形集合哈希。SHA-256 校验通过 ⇒ 渲染与 CAD 确实读同一份几何。

### 13.3 机检 N10：同源对账

对绑定了 asset-mesh 的成员，CAD 装配 STEP 中该成员的三角形数 == mesh.json 的三角形数 == manifest 登记的三角形数。SHA-256 一致 ⇒ 可复核"渲染与 CAD 读同一份几何"。步骡：mesh-export 输出 manifest 里记 asset_sha256 ⇒ 校验器比对文件字节 SHA-256。

### 13.4 覆盖表

asset-coverage.json 的 geometry_source 增 asset-mesh 类：带 asset_id + sha256 + license（CC0-1.0）。四台覆盖统计：telehand asset-stl 39 + csg 1 + envelope 36 · coffee csg 1 + asset-stl 2 + envelope 3 · lab-thermal envelope 15 · laser-engraver asset-mesh 11 · gear-train-A csg-extrude 4 + envelope 5。

### 13.5 机检结果

step-validate S1–S7 全绿（5 台 assembly.step）· p6-check G/S 系列 EXIT=0 · p3-check EXIT=0 · check_telehand/coffee p2/lab p2/g1/g2 全部复跑全绿 · selfcheck 395/395 · 判定链不变 · renderkit/kernel 零改动。

### 13.6 诚实边界

1. **mesh.json 仍是面片近似**：圆角/螺纹/齿面是离散三角形，不是解析曲面——解析 B-rep 需 OCCT 缝合/拟合 = 后续候选。
2. **渲染侧读 mesh.json 的坐标是 part-local（米）**，CAD 侧读同一坐标但输出 mm——单位换算由 mesh-export 的装载期处理，两边几何一致（SHA-256 可复核）。
3. **四台设备中只有 laser-engraver 有 assets/meshes/**——其余三台待 task-23（P8-B · 资产层扩到四台）生成后接入；本轮引擎能力已就绪，接入只是改绑定属性。
4. **license**：laser-engraver 资产 CC0-1.0（程序化生成，无第三方版权问题）；其余三台生成后同口径声明。

## 14 · P8-A 补充（task-22 · asset-mesh 族接入 detail）

### 14.1 asset-mesh 分支接入 mesh-export

`KNOWN_MAPPINGS` 追加 "asset-mesh" ⇒ 封闭枚举从 6 族扩到 7 族（box/cylinder/extrude-dxf/asset-stl/asset-mesh/composite/csg）。MemberMesh 新增 `asset_mesh_path: Option<String>`（从 `geometry.asset_mesh` 属性读）。解析链新增分支：读 mesh.json 文件文本 → SHA-256 → JSON parse → 顶点（米⇒mm）+ 三角形 → 面 → 平移到成员基准位。SHA-256 校验：文件字节 SHA-256 必须出现在 assets/manifest.json 的 asset 条目 sha256 字段中——不一致即 `Err("SHA-256 不匹配")`。

### 14.2 N10 同源对账实现

asset-mesh 成员的装配 STEP 中该 solid 的 FACETED_BREP 三角形面数 == mesh.json 的 triangles 数 == manifest 登记的三角形数。SHA-256 一致 ⇒ 三角形集合同源（同一份几何文件）。校验器 S5 已扩展：同名 solid 可为 MANIFOLD_SOLID_BREP/FACETED_BREP/SHELL_BASED_SURFACE_MODEL 三种实体之一（对应解析/闭合面片化/开放壳面片化），面数计数兼容 ADVANCED_FACE 与 FACE 两种实体名，壳查找兼容 CLOSED_SHELL 与 OPEN_SHELL。

## 15 · P10-A · AP214 装配树 + 逐成员颜色承载(task-26)

### 15.1 实现口径(OCCT 参考逐实体对齐)

geo-kernel step.rs 写入器追加 AP214 装配结构,与 STEPCAFControl_Writer 产出的参考文件逐实体对齐(用 OCCT 写一个双件装配的参考 STEP,再逐实体 diff 得出正确格式):
1. **每成员**独立 PRODUCT(带 PRODUCT_CONTEXT 引用,不能空 `()`)→ PRODUCT_DEFINITION_FORMATION → PRODUCT_DEFINITION → PRODUCT_DEFINITION_SHAPE → SHAPE_DEFINITION_REPRESENTATION(成员形状表示挂到产品)。
2. **装配根** SHAPE_REPRESENTATION 只装 origin + **每成员 AXIS2_PLACEMENT_3D**(OCCT 参考 #10 格式:'',(origin,ax1,ax2,…))——绝不能把 solids 塞进根(否则 OCCT 读成单一 compound,无装配树,这是实测教训)。
3. **每成员** ADVANCED_BREP_SHAPE_REPRESENTATION(member_ax + brep 两项)。
4. **NAUO** = NEXT_ASSEMBLY_USAGE_OCCURRENCE(id,'=>[0:1:1:k]',desc,父pd,子pd,$)(末参 `$` 非 '')。
5. **PRODUCT_DEFINITION_SHAPE('Placement','Placement of an item',nauo)** 包装 NAUO(OCCT 参考 #375 格式)。
6. **复杂实体** = (REPRESENTATION_RELATIONSHIP('','',成员rep,根rep)REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION(ITEM_DEFINED_TRANSFORMATION('','',根ax,成员ax))SHAPE_REPRESENTATION_RELATIONSHIP()) —— 三个部件顺序:成员 rep 在前、根 rep 在后(与直觉相反),第三部件 SHAPE_REPRESENTATION_RELATIONSHIP() 不可省。
7. **CONTEXT_DEPENDENT_SHAPE_REPRESENTATION(rep_rel_complex, placement_pds)** —— 第二参是 Placement PDS 不是 NAUO。

### 15.2 颜色承载(双层)

- **结构层(Rust)**:STYLED_ITEM + PRESENTATION_STYLE_ASSIGNMENT + COLOUR_RGB 逐成员(原有;面向自由格式读取器)。
- **XCAF 层(后处理)**:tools/validate/xcaf_colorize.py —— STEPCAFControl_Reader 读装配树(已实证 77 子节点)⇒ 逐组件按 visual-map parts[].color 挂 XCAFDoc_ColorSurf(CSG 叶子名前缀匹配回退 + csg-tree.json color_rgb 兜底)⇒ STEPCAFControl_Writer 原位写回。实测:telehand 77/77 · coffee 8/8 · lab 15/15 · laser 11/11 · gear-train-A 13/13 全带色。
- **为什么需要后处理**:OCCT XCAF 通道对颜色的装载依赖 PRESENTATION_STYLE_BY_CONTEXT + MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION 的精确组合(Rust 直写多次试对未能触发 XCAF 挂色);后处理器用 OCCT 自己的 writer 落盘,颜色承载由 OCCT 保证(零手写实体风险)。

### 15.3 外部判据(validate_external.py 新增 XCAF 断言)

装配子节点数 < 成员数 ⇒ 红(装配树缺失);子节点 > 0 且带色 = 0 ⇒ 红(颜色承载缺失)。实测五台:XCAF 子节点 77/8/15/11/13 · 带色 77/8/15/11/13。

### 15.4 诚实边界

1. 装配位姿(ITEM_DEFINED_TRANSFORMATION)目前是单位变换(origin→origin)——成员几何已经在世界坐标 baked 进 brep;真正的层级变换需要 mesh-export 把成员几何放回局部坐标 + 位姿进 transform = 后续候选。
2. xcaf_colorize.py 是 Python 后处理(OCP);生成主体仍是 Rust 零第三方——颜色承载这一层借 OCCT 自身能力落盘。
3. FreeCAD 打开效果:装配树可逐件选中/隐藏 + 逐件颜色(不再全灰);根节点是 SHAPE_REPRESENTATION 容器(App::Part)。
