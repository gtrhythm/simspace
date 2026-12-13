# P3-mesh · F_mesh 3D 网格投影器落地稿

> **任务**：task-11（第三批编排）。承接人：teammate `p2-tele`。
> **状态**：已交付。**STL 一等交付完成**；**STEP 二档诚实止损**（§6 写明差距，未交付残缺 STEP）。
> **一句话**：一台共享投影器（不再 per-app crate），把四个 app、五个空间定义的成员几何
> `geom_shape / geom_size_* / pose` 只读投影成 117 个带出处的二进制 STL 网格。

---

## 1 · 交付物

| # | 交付 | 落点 | 规模 |
|---|---|---|---|
| ① | **共享 crate（Rust）** | [tools/mesh-export/](../../tools/mesh-export/)（`mesh-export` 二进制；仅 std + `simspace-kernel` 路径依赖，`canonical_hash` 直取内核） | 单 crate 服务全部 app（Lead 指令：不再建 per-app crate） |
| ② | **STL 网格 + manifest** | `artifacts/telehand/mesh/`（76）· `artifacts/coffee-switch-actuator/mesh/`（6）· `artifacts/lab-thermal/mesh/`（15）· `artifacts/laser-engraver/mesh/le-engraver/`（11）· `artifacts/laser-engraver/mesh/gear-train-A/`（9） | 117 个成员网格 · 每 app 一个 `manifest.json`（成员↔文件↔出处） |
| ③ | **机检** | [tools/mesh-export/p3-check.sh](../../tools/mesh-export/p3-check.sh) | M0–M5 全绿（全量跑含 selfcheck.py） |
| ④ | **落地稿** | 本文（唯一新建 docs 文件）+ README 文档地图登记 | — |

## 2 · 声明读集（纪律 2）

只读空间定义的：`members[].attrs.geom_shape` · `geom_size_x/y/z`（dim 必须 `"m"`，违者直接报错）
· `members[].pose.position`。**不读**：任何物理量、vars/functions/criteria、视觉映射表
（布局 offset 是视觉层概念）、media/stl 历史资产（对账是机检的事，工具不读）。
`--list-read-set` 可查。

## 3 · 网格规则（形状枚举词汇表，声明式）

| geom_shape | 网格 | 顶点 | 三角形 |
|---|---|---|---|
| `box`（含 cuboid/rect） | 长方体 6 面 | 8 | 12 |
| `cylinder`（含 cyl） | **24 边棱柱**（边数与 renderkit `PRISM_SIDES=24` 同档；`geom_size_x` = **直径**口径，同 renderkit `CylinderSize::Diameter`；轴=z） | 48 | 96（侧面 48 + 上下盖 48） |
| 其它/缺省 | 盒近似，manifest 标 `shape_assumed=true` | — | — |

- **坐标口径**：毫米；件中心 = 成员 `pose.position`（米⇒mm）；z 轴向上；**成员本体网格**
  （不含视觉布局 offset —— 那是映射表的概念，两套口径不打架）。
- 每成员一个 `<member_id>.stl`（二进制 STL，80 字节头含工具与口径标识；法线逐面计算）。

## 4 · manifest（成员 ↔ 文件 ↔ 出处 · 纪律 3）

每 app 一个 `manifest.json`：schema（simspace-mesh-export/1.0）· space_id · 投影器 · 声明读集 ·
输入文件字节 SHA-256 · 逐成员（形状/`shape_assumed`/尺寸 mm/pose/顶点数/三角形数/
`expected_triangles` 规则值）· `mesh_rule` 与坐标口径声明 · **非投影成员清单**（无 `geom_*`
的成员逐个列出，不静默）· `honest_bounds` ·
`provenance.manifest_canonical_sha256 = canonical_hash(manifest 体)`（kernel canonical.rs 口径）。

实测：5 个 manifest 出处复算一致（机检用**独立实现**重算——provenance.py 已被 task-8 废弃，
机检内联同口径 canonical：键码点升序 · 浮点=带引号的 17 位定点字符串）；重跑逐字节一致；
空间定义字节不变。

## 5 · 机检（tools/mesh-export/p3-check.sh，M0–M5）

| 项 | 判什么 | 结果 |
|---|---|---|
| M0 | 5 个空间全量出 mesh | 117 件 ✓ |
| M1 | 网格规则：三角形数=形状规则（12/96）· 头部三角形数=文件长度公式（84+50n）· 三角形极值包围盒=声明尺寸（盒精确；棱柱按内接 -0.71% 容差）· 顶点数（8/48） | PASS 117 ✓ |
| M2 | 与各 app F_cad 尺寸一致：telehand/coffee `cad-report.json`、lab-thermal `cad/bbox.json`（三种产物格式都认）、laser-engraver 两空间 geom 覆盖完整性 | 逐成员一致 ✓ |
| M3 | 与 media/stl 历史资产对账（8 组：shaft-drum/clutch-housing/guide-pulley-bracket/arm-tensioner-seat/finger-pad/camera-mount）：**盒近似包络口径**（投影盒最长轴 ≥ 实测 且 体积 ≥ 实测；差异=近似口径，可解释） | PASS 8 ✓ |
| M4 | 只读（空间字节不变）· 幂等（manifest+STL 重跑逐字节一致）· 出处复算（5/5） | ✓ |
| M5 | `docs/design/selfcheck.py` 全绿 | ✓ |

## 6 · STEP（AP214）二档：诚实止损**未交付 STEP。** 差距与所需工作量，逐条写明：

1. **差距**：合法 AP214 交换文件不只是"几何文本"——一条拉伸体至少要 `CARTESIAN_POINT` /
   `VECTOR` / `DIRECTION` / `AXIS2_PLACEMENT_3D` / `ADVANCED_FACE`(PLANE) / `EDGE_CURVE` +
   `ORIENTED_EDGE` 闭环 / `FACE_OUTER_BOUND` / `CLOSED_SHELL` / `MANIFOLD_SOLID_BREP` /
   `PRODUCT`/`SHAPE_REPRESENTATION` 层级 / 单位与不确定度上下文，且拓扑必须**流形闭合**
   （每条边恰好两邻面、环方向一致）。24 边棱柱 ×117 件手写拓扑链 ≈ 2000+ 行生成代码。
2. **为什么不是"写出来就行"**：本环境**没有 STEP 校验器**（无 OCCT/pythonocc/stepcode，且
   零第三方依赖纪律禁引入）⇒ 写出的 STEP 无法机检"可被第三方 CAD 读入"。交一份没人能证明
   不残缺的 STEP = 交付残缺 STEP，正是任务书禁止的。
3. **所需工作量（下一步收口方案）**：① 引入一次性校验器（stepcode 或 OCCT，仅做**机检侧**
   工具，不进内核依赖）+ ② 专门的 STEP 一轮（盒体 B-rep 生成器 + 拓扑自检机检：逐边二邻面、
   逐环闭合，可先只做 box=6 面、cylinder 棱柱=48 面两类规则形状）估 1–2 轮；③ 期间 STL 已
   覆盖下游（3D 打印/预览）需求，STEP 的增量价值是 CAD 互操作，不阻塞其它 goal。

## 7 · 纪律自查（四纪律逐条）

1. **投影只读** ✓：只读空间定义；写侧只有 `--out`；机检实测空间定义字节不变。
2. **声明读集** ✓：READ_SET 进 manifest，`--list-read-set` 可查；无 dim="m" 的几何直接报错
   （不可复核的几何不投影）。
3. **带出处** ✓：canonical_hash(manifest 体) 直取内核；输入文件带完整性指纹；网格规则与
   坐标口径写进产物本体。
4. **机检验收** ✓：p3-check.sh M0–M5；判定全部来自文件实测，无自评。

## 8 · 诚实边界

- **近似**：齿轮/异形件按包络棱柱投影（不是真齿廓——真齿廓是 G2 的逐点 CSV 投影，两套产物
  各司其职）；24 边棱柱内接 ⇒ 直径方向 bbox = 0.99144·d（机检容差已声明）。
- **覆盖**：117 = 有 `geom_*` 属性的成员全量；无几何的成员（telehand 的 `scenario_cond` 等）
  在 manifest `non_projected` 逐个列出。
- **laser-engraver 产物落点**：任务书落点列表未含 `artifacts/laser-engraver/mesh`（写域列表
  也没列），但交付范围明确要求覆盖其两个空间 ⇒ 已按 `artifacts/laser-engraver/mesh/<space-id>/`
  落盘并在汇报中向 Lead 报备（不影响其它 app 的写域不相交）。
- **STEP**：见 §6，未交付，差距与工作量已写明。

## 7 · 整机装配带色 CAD 模型（task-12 P3-mesh-2）

> ⚠ **已被取代**（部分）：本节"静 pose 直投"装配口径由 [f-assembly-spec.md](./f-assembly-spec.md) + [f-assembly-impl.md](./f-assembly-impl.md)（task-13）取代 —— 装配 = Run@step k 的观测（快照位姿/姿态/绑定几何/旋钮）。单体 STL 导出与本节其余内容仍现行。

> **一句话**：`--map <visual-map> --assembly-out <dir>` 开装配模式 —— 全部成员网格合并、
> 各自 translate 到空间 pose，出**带颜色的整体模型**：`assembly.obj` + `assembly.mtl` 一等，
> `assembly.ply`（二进制，face 红/绿/蓝属性）为免 MTL 查看器的同源备份。

### 7.1 产物与口径

| 项 | 口径 |
|---|---|
| `assembly.obj` | 每成员一段 `o <member_id>` + `usemtl mtl_<member_id>`；顶点已在 pose 平移后的装配坐标（mm）；`mtllib assembly.mtl` |
| `assembly.mtl` | 每成员一个 material；`Kd` 颜色 = visual-map 里该成员**第一条匹配 part** 的 `color`（RGB 0–1）；part 无 `color` ⇒ 按 role 固定色，**与 renderkit `ROLE_COLORS` 同一数值口径**（structure .55/.56/.58 · motion .13/.42/.78 · sensing .10/.70/.70 · target .62/.40/.20 · decorative .42/.42/.44）；成员不在 map ⇒ 结构缺省色，manifest 显式标 `color_source`，不静默 |
| `assembly.ply` | `binary_little_endian`；顶点 3×f32 + face（uchar 3 + 3×int32 索引 + uchar red/green/blue）；face 颜色 = 成员 material 颜色 ×255 取整 |
| manifest 追加段 | `assembly`：map 路径+字节 SHA-256 · 逐成员 material/rgb/`color_source`/triangles · 装配包围盒（= 各成员网格极值并集）· `triangles_total` · 出处照旧盖 `manifest_canonical_sha256`（装配段进 manifest 体 ⇒ 哈希覆盖它） |

覆盖 5 个装配（与 M0 同一批空间）：telehand 76 成员 / 912 tri · coffee 6 / 72 · lab-thermal 15 / 180 ·
le-engraver 11 / 216 · gear-train-A 9 / 612。

### 7.2 机检（p3-check.sh 追加 N1–N4；M5 自检即 N5）

| 项 | 判什么 | 结果 |
|---|---|---|
| N1 | 颜色逐成员对账：MTL `Kd` == manifest `color_rgb` == visual-map color（或 role 缺省色）；OBJ `usemtl`/`f` 行数 == 成员数 / triangles_total；PLY 头合法性 | PASS 117 ✓ |
| N2 | 装配包围盒 == 各成员 pose±size 的并集（从 manifest 逐成员重算并集，与装配段 bbox 逐轴比对） | 5 app ✓ |
| N3 | 三角形总数：装配 == 单体 STL 之和 == PLY face 数（PLY 面块字节数必须 16 的倍数） | 5 app ✓ |
| N4 | 只读 / 幂等（assembly.obj/.mtl/.ply 重跑逐字节一致）/ 出处复算（含装配段的 manifest 体） | ✓ |
| N5 | `selfcheck.py` 全绿 | ✓ |

### 7.3 诚实边界

- 颜色是**逐成员一个材质**（成员本体网格的近似包络体着色），不是逐零件纹理/材质 DSL ——
  那是 visual-map `materials` 段 + renderkit 纹理轨的事，两套口径不混。
- 成员间没有装配约束求解：装配坐标 = 空间 `pose`（四个空间 pose 均为原点或简单偏移）；
  le-engraver 的真实装配布局在 `machine_model.rs`（手写参考实现），本装配是**成员几何的
  pose 直投**，两者不是一回事，也不该是一回事（投影不反作用于真源）。
- gear-train-A 的"齿轮"是包络棱柱（§3 近似口径），带色装配不改这一点；真齿廓见 G2 CSV。
