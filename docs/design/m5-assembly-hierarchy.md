# M5 · 装配层级变换(父动子随)—— 落地记录

> **状态**:现行(2026-11-30 · task-41 承接记录,teammate g2-cad)。**不是真源**:挂接树真源是
> space 成员属性 `geometry.placement = {parent, frame, offset}`(f-assembly-spec §8 的挂接树,
> telehand 76/76 成员齐备、单根 `scenario_cond`、深度 10);M5 门禁口径见
> [`manufacturing-package-spec.md`](./manufacturing-package-spec.md) §1(M2 闸)。
> **一句话**:CAD 里的装配从"**世界烘焙的静态快照**"(NAUO=单位变换 ⇒ CAD 里改父件子件不动)
> 升级为"**真层级装配**"(每成员 = 子节点 + 局部 Location ⇒ 父动子随),OCCT 外部判据 7 条机检实测。

## 1 · 现状与缺口(诚实)

* `assembly.step`(mesh-export 现行产物)= 几何已烘焙进世界系、NAUO 是**单位变换**
  ⇒ 实物装配做不了:改父件,子件不动;层级信息只在 `csg-tree.json` 里,不在 STEP 里。
* 挂接树求值(mesh-export,task-15)已存在:`world_center(x) = world_center(parent) + R_parent(axis,累计角)·offset(x)`,
  但求值结果被烘焙进几何,层级被丢弃。

## 2 · 落地物

| 件 | 说明 |
|---|---|
| `tools/mesh-export/src/main.rs`(增强) | `csg-tree.json` 每成员新增 **`placement` 段**:`{parent, frame, offset_m, world_center_mm, accumulated_rot_deg, joint_axis}` —— 挂接树求值后的**逐成员局部变换表**(parent 链 · frame 语义 · 累计旋转),CAD 装配导出的真源输入 |
| `tools/validate/step_assembly.py`(新) | **真装配生成器**:世界烘焙几何**回退成局部坐标**(逆刚体变换 `R(axis,−rot) ∘ T(−wc)`),按挂接树组 **TopoDS 嵌套复合 + 局部 Location**(`L_x = R_p⁻¹ ∘ T(wc_x−wc_p) ∘ R_x`;rot=0 退化为纯平移)⇒ `AddShape(tree, makeAssembly=True)` ⇒ **NAUO + 层级 Location**;逐成员命名 + 颜色;写出 `assembly-tree.step` |
| `tools/validate/m5_check.py`(新) | **门禁机检**(外部 OCCT 判据,7 条,见 §4) |
| `tools/validate/m5-check.sh`(新) | 一键机检:重生成 → 真装配 → 门禁 → 回归(p3-check + selfcheck) |
| `artifacts/telehand/assembly-tree.step` | **M5 产物**:telehand 全机 76 成员层级装配(NAUO + 局部变换齐备) |
| `artifacts/telehand/csg-tree.json` | 增强后装配索引(含 placement 表;canonical 出处 hash 不变口径) |

## 3 · 两条轨的口径(分开,不混)

| 轨 | 坐标系 | 结构 | 不变项 |
|---|---|---|---|
| `assembly.step`(交换轨) | **世界坐标**(烘焙) | 平铺 solids(S1–S7 既有口径) | **不动**(既有消费者零影响;p3-check 实测不回归) |
| `assembly-tree.step`(M5 装配轨) | **局部坐标 + Location** | 层级装配(NAUO,根 = 挂接树根成员) | 父动子随;复合重建 = 原世界位姿(G6 逐成员实测) |
| OBJ/PLY(渲染/证据轨) | 世界坐标 | 网格 | **不动** |

## 4 · 门禁机检(外部 OCCT 判据;2026-11-30 实测 7/7)

| # | 判据 | 实测 |
|---|---|---|
| G0 | 自由根恰 1(根 = 挂接树根成员 scenario_cond) | ✓ |
| G1 | **装配树层级数 == 成员数**(76 挂接成员逐一名节点在树上) | ✓ 76/76 |
| G2 | **每节点有局部 Location**(组件带 XCAFDoc_Location;非单位变换 > 0) | ✓(现状对比:旧 `assembly.step` 的 77 组件 Location 全是单位变换) |
| G3 | ★ **父动子随**:对装配施加父级平移(Δ=2.5mm)⇒ 子件世界位姿跟随(Location 复合) + **落盘读回仍在**(NAUO/RTransform 持久化) | ✓(父 `hand_finger_thumb` 移动 ⇒ 子 `glove_link_thumb` 世界位姿平移分量差 == Δ,内存与落盘双向实测) |
| G4 | 颜色仍在(XCAF SurfaceColor 逐成员) | ✓ |
| G5 | 实体仍可测量(体积 > 0;开放壳按表面积 > 0 兜底) | ✓ 76/76(闭合 FACETED_BREP 体积可测;开放壳面积可测) |
| G6 | **世界位姿可复算**:复合 Location 重建的世界中心 == 挂接树声明 `world_center_mm`(rot=0 成员逐项,容差 0.5mm) | ✓ 0 偏差 |

复跑:`bash tools/validate/m5-check.sh`(全绿,exit 0;含 p3-check.sh 与 selfcheck.py 回归)。

## 5 · 实现要点(OCCT 实测,给后续轨道避坑)

1. **组件标签式装配在本 OCCT 版本活不过写出**:先 `AddShape` 建形状标签再 `AddComponent(父,子,Loc)`,
   读回后组件丢失(实测:NewShape 根 / AddShape 根 / reader-doc 上加组件,三种写法 NAUO 全数原地丢失)。
   唯一存活路径 = **TopoDS 嵌套复合 + Location**(`shape.Moved(TopLoc_Location)`)⇒ `AddShape(tree, True)`,
   writer 自动产 NAUO + 层级(读回后 G1/G3 全绿)。
2. 命名/颜色:命名挂在**引用标签**上可活;颜色挂在**组件形状**上(双挂组件形状 + 引用标签更稳)。
3. 机检下钻沿**引用标签**(`GetReferredShape_s`),组件标签下没有子组件。
4. 修改组件 Location(`XCAFDoc_Location.Set_s`)只改属性,`GetShape_s(root)` 的 TShape 复合不懒更新
   ⇒ 落盘持久化验证要在 TopoDS 层重建根复合(子形状 `Moved(Δ)`)。
5. `gp_Trsf.IsIdentity()` 在本 OCP 构建不存在 ⇒ 手写单位变换判据(scale/平移/矩阵)。

## 6 · 四条纪律的守法

* **不改内核**:`kernel-rs` 零改动(ADR-0040 零依赖不受影响;OCCT 只在 tools 层,ADR-0040 口径"工具层可引外部库")。
* **不新增系统概念**:挂接树/f-assembly-spec §8 全部既有;本条只是把既有求值结果**带层级导出**。
* **真源唯一**:局部变换真源仍是 `geometry.placement` 属性;`csg-tree.json` 是投影登记(带 canonical 出处)。
* **诚实**:面片资产在 STEP 里仍是"每三角一平面"(真解析面需 M2 精确档)——本条只解决**装配层级**;
  累计旋转 ≠0 的成员(弯曲关节,10 个)几何朝向按累计旋转回退到局部系,重建世界位姿逐成员精确(G6)。

## 7 · 范围与边界

1. 本轮落地 telehand(唯一 76/77 成员齐备挂接树的应用);其余 app(coffee/lab/laser/gear-train-A)无 placement 挂接树 ⇒ 不适用本条(工具对单根树通用,后续补树即可用)。
2. 紧固件清单 / 装配顺序 / 爆炸图(M5 规格的其余三项)= 后续(本条只做门禁"层级变换存在且父子位姿可复算"这一项)。
3. `assembly-tree.step` 体积 ~120MB(全机面片几何 + 层级);精简(只留解析件/抽壳)= 后续优化候选。
