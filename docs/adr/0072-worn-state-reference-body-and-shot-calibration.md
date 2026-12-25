# ADR-0072 · 「穿戴态」成为可复算的拓扑:人手参照体 + 索路 Z 栈 + 机位 fit-to-frame 标定

- 状态:Accepted
- 日期:2026-12-25
- 关联:[ADR-0067](./0067-object-first-class-and-export-pipeline.md)(对象一等化)· [ADR-0069](./0069-exact-profile-v2-and-position-truth.md)(精确档 v2 · 位置真源)· [ADR-0070](./0070-information-budget-contract.md)(信息量契约)· [`layout-and-fixture.md`](../../apps/telehand/docs/layout-and-fixture.md)(telehand 布局权威稿)· [`layer-contract.md`](../design/layer-contract.md)
- 机器可复现:`python3 tools/package/build_telehand_worn.py` · `python3 tools/package/build_telehand_hand.py --check` · `python3 tools/package/calibrate_shots.py --app telehand` · `python3 tools/validate/check_information_budget.py --app telehand`

---

## 背景

用户 2026-12-24/25 原话:**「对于那个 telehand，我想让你设置一个 goal，直接建模出整个产品穿戴在手上的状态」**、**「这个是不是还要表达一个『手』的对象」**。

**实测暴露的四件事**(2026-12-25,全部可复算):

① **原布局不是「能戴的产品」**。telehand 的空间定义里 83 个件是**零件平铺**:5 根 350 mm 腱鞘并排漂在 z=175 · 5 段 180 mm 臂管排在 x=100..900 且段间差 20 mm · 7 块板件全在原点 · 指垫与远端手分离 ⇒ ⇒ **没有任何一件能说「戴在手上」**。
② ★ **资产的朝向与设计意图不一致**:指套(85 mm)、腱鞘套管(350 mm)、远端指节(60…85 mm)、臂管(180 mm)、万向节(43 mm)在真源里的**长轴分别是 Z / Z / Z / X / X** ⇒ ⇒ 而穿戴态要求手指沿 **+Y**、臂沿 **−Y** ⇒ ⇒ 摆过去之后**指套是竖的、臂管是横的** ⇒ ⇒ 渲染图上「手」根本不是手。
③ ★ **索路与轮**错高 24 mm:索路平面 Z=16(文档 §2 绳平面)· 臂上导向滑轮却放在臂管轴高 Z=40 ⇒ ⇒ **索不碰轮** ⇒ ⇒ 索路在几何上不成立。
④ ★ **机位取景把主体拍没了**:渲染器的 `subject_center` 是**各件中心的平均值**(`renderkit/src/bin/export_pose.rs:370`,排除 decorative)⇒ ⇒ 穿戴态下臂在 Y≈−1000、穿戴端在 Y≈0 ⇒ ⇒ 平均瞄点偏 300+ mm ⇒ ⇒ 加上按「k × 包围盒对角线」定距 ⇒ ⇒ **主视图占用率 0.62% / 0.95%**(已登记缺口)⇒ ⇒ 用户看交付图时只看到一根 1 m 长的管子,看不到「戴在手上的产品」。

另有一条**框架词汇表**的硬约束:`kind` 只允许 `own` / `assembly`(`renderkit/src/obs.rs:1735-1738`)⇒ ⇒ 「人手参照体」**不能**用 `kind="reference"` 表达 ⇒ ⇒ 语义必须落在 `role="reference"` 上。

## 决策

### ① 人手参照体 = `role="reference"` + `kind="assembly"` 的正式对象

- 17 件(腕 1 + 掌 1 + 5 指 × 3 节)由 **`tools/package/build_telehand_hand.py`** 按 `catalog/params.json#/hand` 的解剖参数程序化生成 ⇒ **规范几何基准 `simspace-mesh/1.0`**(与产品件同构)⇒ ⇒ 成为 telehand 的**正式资产与对象层一等对象**(`member_id = wearer_hand`)。
- ★ **`kind="assembly"`**(人手是多件组成)· **语义由 `role="reference"` 承载**(参照体 ≠ 产品件)⇒ ⇒ **导出/下单包/BOM 默认按 role 过滤掉这 17 件**(`export_pipeline.py --include-reference` 才带)。
- ★ **6 条机器断言**写进脚本(FAIL ⇒ 非零退出):① 15 节指骨 ⊆ 对应指套(逐轴容差 0)② 掌骨 XY ⊆ 掌板外廓且顶面恰贴掌板底 ③ 腕骨顶面恰贴腕托底(间隙 0)④ 全部件不与 `arm_*` 相交 ⑤ 每节 Y 跨度 == 解剖长 40/25/20 mm(证明**没有缩放**)⑥ 腕骨 Y 与掌骨 Y 不相交。
- ★ **指套壁厚显式进特征树**(`provenance.generation.tree.radius_m`)⇒ ⇒ 避开「同一个描述能生成无穷多个几何」的坑(见 ADR-0070 的诚实边界)。

### ② 穿戴拓扑 = 声明 + 生成器两件套,位置真源仍是 visual-map 的 offset

- **`apps/telehand/catalog/worn-layout.json`**(`simspace-worn-layout/1.0`)= **声明**:三个坐标系(CS-M 穿戴端 / CS-A 传动臂 / CS-R 远端手)· 逐件解剖锚点 · 机位的**框选范围**。每个数带口径(【参数】/【推导】/【设计】/【文档】)。
- **`tools/package/build_telehand_worn.py`** = **生成器**:把 83 个产品件算成解剖锚点并写回 `catalog/visual-map.json` 的 `offset` ⇒ ⇒ `build_objects.py` 重生成 `objects.json` ⇒ ⇒ **CAD / 渲染 / 设计图 / 2D / 装配 / 说明书自动全变**(位置唯一真源不变)。
- ★ **参照体件不排布**:`role="reference"` 的 17 件由 `build_telehand_hand.py` 自己写回 ⇒ ⇒ 两个脚本**不抢同一件的位置**。
- ★ **网格的局部中心必须补偿**:真源派生的件(STL/DXF)的包围盒中心不在原点 ⇒ ⇒ 渲染器把网格按件中心平移 ⇒ ⇒ **件的世界包围盒中心 = 件中心 + 局部中心** ⇒ ⇒ 排布时必须按 `C − 局部中心` 写 offset(否则背板/腕托/助力板整体偏 14…59 mm)。

### ③ 朝向写在**空间的尺寸三元组**里,资产随声明重生

- 指套 / 腱鞘 / 远端指节 / 臂管 / 万向节的长轴改为 **+Y** ⇒ ⇒ 同时改**空间成员的 `geom_size_*`**(唯一真源)⇒ ⇒ `tools/gen_mesh_parts.py` 的特征树用 `axis:"y"` 声明 ⇒ ⇒ 资产重生成 ⇒ ⇒ **「形状的长轴」由参数真源决定,不是靠摆放时手转**。
- ★ 指套横截面按「**指宽 + 2 × 壁厚 1.6 mm**」定(24/18/19/18/16 ⇒ 27.2/21.2/22.2/21.2/19.2)⇒ ⇒ 否则 32 mm 的方壳与 22 mm 指距**互相穿模**(实测渲染里 5 个指套糊成一块)⇒ ⇒ 现在相邻壳之间留 0.3…1.8 mm 缝。

### ④ Z 栈按文档口径对齐(手背平面 = Z=0)

| 层 | Z 范围 | 出处 |
|---|---|---|
| 掌骨 | −8…0 | 手背平面 Z=0(`layout-and-fixture.md:57`) |
| 腕骨 | −6…−3 | 腕托底 −3 |
| 掌板(10 mm) | 0…10 | 底贴手背 Z=0 |
| 背板(3 mm) | 10…13 | 叠在掌板背侧 |
| 绳鼓(∅34 × 12) | 10…22 | 轴心 = 绳平面 16 ⇒ 坐在掌板上 |
| 导向滑轮(∅20 × 8) | 12…20 | 轴心 = 绳平面 16 ⇒ **在指套基部内**(Y = 指根 + 10) |
| MCP 轴 | 10 | 文档 §2 |
| 绳平面 | 16 | 文档 §2 |
| 指令索(∅5) | 13.5…18.5 | 与轮轴同高 ⇒ **索真的从轮上绕过** |

⇒ ⇒ **索路成立**:主端绳鼓(Y=48)→ 臂上导向轮 ×5(轮轴 = 绳平面)→ 远端掌板背面 5 个 ∅8 卷筒(Y=−968)⇒ ⇒ 远端手落在**臂末端**(旧值 `[-190,0,0]` 把远端手摆在主手旁边 ⇒ 1 m 臂失去意义 ⇒ 已纠正)。

### ⑤ 机位标定 = 「声明框选范围 + 相机内参」⇒ fit-to-frame

- **`camera.direction`**(shots.json,新声明字段)= **由瞄点指向相机**的单位向量;**`camera.eye_offset` / `target_offset`** = **工具派生**的值 ⇒ ⇒ 方向只有一处真源。
- **`tools/package/calibrate_shots.py`**(v2):瞄点 = 该机位所框件的**世界包围盒中心**;距离由**相机内参**(3 mm 镜头 / 2.2 µm 像元 / 出图 960×720 ⇒ tan_h=0.352 · tan_v=0.264)与包围盒**八角点**解出,主体在**最紧方向**正好占满画面的 `margin` 倍 ⇒ ⇒ **只改数据,不改渲染器语义**。
- ★ **`subject_center` 口径必须与渲染器逐位一致**(`export_pose.rs:370` 用 `base + offset`,**不含**网格局部中心)⇒ ⇒ 否则相机与瞄点整体偏移 ⇒ ⇒ 距离也会算错。

## 后果

- **telehand 从「零件平铺」变成「一件能戴的产品」**:主视图占用率 **0.62% → 21.8%**(iso)/ **0.95% → 24.8%**(front)⇒ ⇒ 信息量门禁(≥8%)**由红转绿** ⇒ ⇒ `catalog/information-budget.json` 的 **known_deficiencies 清空**。
- **人变成模型的一部分**:用户要的「手的对象」有了 ⇒ ⇒ 且**它不污染产品件清单**(role 过滤)。
- **每个断言都有机器出处**:6 条手部断言 + 5 条机位标定 + 3 条 Z 栈断言 ⇒ ⇒ 「戴在手上」不再是一句话,而是可复算的账。
- **改动波及真源**:空间的 `geom_size_*` 变了 ⇒ ⇒ 资产字节变 ⇒ ⇒ 资产清单与 objects.json 必须同步重生成(`--only` 定向重生成,避免碰人手参照体的资产)。
- **诚实边界**:① 人手参照体是**解剖比例代理**(15 节骨节的 Y 跨度 == 解剖长,但骨节横截面是圆角盒,不是真实指骨)⇒ ⇒ 印刷/装配时**不能当人手指用**;② 指套横截面按「指宽 + 2×1.6」定,**未做内腔与索槽**(实心盒)⇒ ⇒ 装配冲突需人工核;③ 臂的**远端手位置**是按「臂末端」推导的,文档未直接给世界坐标 ⇒ ⇒ 已写进 worn-layout 的 `origin_world_note`;④ 机位标定按**出图分辨率 960×720**算(空间声明 1280×720 ⇒ 水平视场被裁)⇒ ⇒ 换分辨率必须重标定。

## 备选

| 备选 | 说明 | 判定 |
|---|---|---|
| 甲 | 用 `kind="reference"` 表达人手参照体 | ✘ 框架词汇表只允许 own/assembly(`obs.rs:1735-1738`)⇒ ⇒ 渲染直接报红 ⇒ ⇒ 语义改由 `role="reference"` 承载 |
| 乙 | 摆放时对资产做旋转(不改真源) | ✘ 旋转不在参数真源里 ⇒ ⇒ 「同一描述两个几何」⇒ ⇒ 违反 ADR-0070 的可复算纪律 ⇒ ⇒ 改空间的尺寸三元组 + 特征树 axis |
| 丙 | 把手当「装饰件」画(不参与取景/不参与主体统计) | ✘ 那样它就挡不住「手到底在不在产品上」的检查 ⇒ ⇒ 参照体**是正式对象**(role=reference)⇒ ⇒ 只在**导出/下单**阶段过滤 |
| 丁 | 保持原「k × 包围盒对角线」定距,只改机位方向 | ✘ 对 1 m 长臂 + 小手的产品,任何按整机定距的机位都拍不到手 ⇒ ⇒ 必须「按声明的框选范围」标定 ⇒ ⇒ 备用缺口才登记 |
| 戊 | 改渲染器的取景语义(自动按主体投影范围取景) | ★ 方向正确但属**新能力**⇒ ⇒ 须单独走 ADR(ADR-0070 备选乙已登记)⇒ ⇒ 本轮只改数据 |

## 相关的门禁

| 门禁 | 位置 | 本轮实测 |
|---|---|---|
| 手部 6 条断言 | `tools/package/build_telehand_hand.py --check` | 6/6 ✓ |
| 机位标定可复算 | `tools/package/calibrate_shots.py --app telehand --dry-run` | 5 机位 ✓ |
| 视觉层门禁 | `tools/validate/check_information_budget.py --app telehand` | iso 98 簇/21.8% · front 81 簇/24.8% ⇒ 全绿 ✓ |
| 网格↔树尺寸一致 | 同上(mesh_recompute) | 0 不一致 ✓ |
| 单一真源审计 | `tools/validate/audit_single_source.py --app telehand` | B 段 100 条(位置两处不同)=**在册既有**(visual-map offset vs 成员 pose)· C 段 0 条 ✓ |
