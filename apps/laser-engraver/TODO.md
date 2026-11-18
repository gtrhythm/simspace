# 激光雕刻机 —— 待做清单(TODO)

> **这份文件是这台机器的"未完成部分"的唯一清单**。
> 做完一条就在表里划掉并写清"做成了什么、证据在哪"(与仓库其它部分同一个纪律:
> **改了语义 ⇒ 改期望 + 改快照 + 写理由**)。
>
> 上位文档:[`README.md`](./README.md)(怎么跑 · 怎么改机器)· [`MODEL.md`](./MODEL.md)(模型契约)·
> [`docs/machine-design.md`](./docs/machine-design.md)(机器设计 · 精度论证)。

---

## §0 现在**有**什么 / **没有**什么(2026-11-15)

| 产物 | 有没有 | 路径 |
|---|---|---|
| **仿真模型**(空间定义,可直接喂内核) | ✅ | [`space/le-engraver.json`](./space/le-engraver.json) |
| **BOM / 零件目录**(76 条真实零件 · 16 类 · 带厂商出处) | ✅ | [`catalog/parts.json`](./catalog/parts.json) · [`catalog/README.md`](./catalog/README.md) |
| **机器设计与精度论证** | ✅ | [`docs/machine-design.md`](./docs/machine-design.md) |
| **运行产物**(请求 + 信封) | ✅ | [`run/out/`](./run/out/)(信封含逐步事件流 ⇒ 默认不落盘;`LE_ENGRAVER_ENVELOPE=1` 才留) |
| **一致性用例 + 快照** | ✅ | [`../../conformance/cases/le-laser-*.json`](../../conformance/cases/) · [`../../conformance/snapshots/`](../../conformance/snapshots/) |
| **行为库规格** | ✅ | [`../../conformance/fixtures.md`](../../conformance/fixtures.md) §9 |
| **2D 装配图**(DXF + SVG + PNG) | ✅ | [`media/machine-layout.dxf`](./media/machine-layout.dxf) · [`media/machine-layout.svg`](./media/machine-layout.svg) · [`media/machine-layout.png`](./media/machine-layout.png) |
| **3D 示意装配模型**(STL + OBJ + 等轴预览 SVG/PNG) | ✅(示意级) | [`media/machine-model.stl`](./media/machine-model.stl) · [`machine-model.obj`](./media/machine-model.obj) · [`machine-model.svg`](./media/machine-model.svg) · [`machine-model.png`](./media/machine-model.png) |
| ★ **工程级 3D 装配**(STEP / 参数化零件) | ❌ **没有** | ——(本机没有 CAD 内核 ⇒ 见 T-5 的诚实表) |
| ★ **视频 / 动画**(mp4 · gif · 运动仿真) | ❌ **没有** | —— |
| ★ **装配尺寸表**(导轨长度 / 丝杠长度 / 横梁跨距 / 立柱高 / 底板) | ❌ **没有** | —— |
| ★ **固件可直接抄的工艺参数表**(材料 × 功率 × 速度 × 切缝/刻深) | ❌ **没有** | —— |

> ⇒ **为什么没有几何**:这套框架是**物理运行时**,不是 CAD。
> 它的约定是"**几何全部外置**"(ADR-0040 §3):定义里只放**属性**(尺寸、规格),**几何由外部工具产出**。
> ⇒ 做 CAD **不是**给框架加功能,而是**在框架外面**画好、再把尺寸当属性挂进来。

---

## §1 待做清单

### T-1 · 零件目录 ↔ 模型属性的**逐条对账** 【优先级:高 · 约 0.5 天】

| 项 | 内容 |
|---|---|
| **要什么** | 模型里每个**属性值**都能指回目录里的某一条目与某个规格字段;每个目录条目也标明"模型用没用到" |
| **怎么做** | 写一个机检(进 `docs/design/selfcheck.py` 或独立脚本):从 `space/le-engraver.json` 抽属性 → 对 `catalog/parts.json` 的 `specs` 字段匹配 → 输出"对得上 / 只有工程估算 / **对不上**"三档 |
| **为什么** | 现在是关键件**抽查**过(光纤模块 20 W & 0.05 mm · F#4 焦镜 · NEMA17 0.4 N·m · T8 8 mm/rev · ArUco 板 · LightCrafter),其余 60+ 条**没逐条核** |
| **完成判据** | 机器输出三档清单;**"对不上"一档为空**;有工程估算的条目标出它在模型里的影响面 |
| **状态** | ✅ **已完成(2026-11-16)** —— 映射表 [`catalog/model-map.json`](../catalog/model-map.json)(54 个属性)· 工具 [`kernel-rs/src/bin/parts_audit.rs`](../../../kernel-rs/src/bin/parts_audit.rs)· 报告 [`catalog/audit.md`](../catalog/audit.md)(**15 项厂商标称核对通过 · 0 对不上**)· 自检钩子已加(对账报告里"对不上"非 0 ⇒ 自检红) |
| **顺带修掉的真问题** | ① 电机保持力矩 0.4 → **0.363 N·m**(目录标称);② 材料的雕刻/切透阈值 2e4/6e5 → **3e5/1.9e6 J/m²**(目录能量密度区间中值)⇒ 切缝从 77 µm 降到 43 µm,分辨率判据的裕度从 23% 升到 50% |

### T-2 · 按真实参数出**BOM + 装配尺寸表** 【优先级:高 · 约 1 天】

| 项 | 内容 |
|---|---|
| **要什么** | 一张能直接下单、能直接画图的表:零件清单(型号/数量/单价/出处)+ 装配尺寸(导轨长度 · 丝杠长度 · 横梁跨距 · 立柱高度 · 底板平面度要求 · 行程余量) |
| **输入** | `catalog/parts.json` 的真实件 + `docs/machine-design.md` §2 的机械设计 + `MODEL.md` §1.2 的轴属性 |
| **口径** | 以**大件档 500×500×500 mm** 为主方案(误差最紧、最能暴露问题),给 200 mm 精细档作为缩小版 |
| **完成判据** | 表里的每个尺寸都能从"行程 + 刚度要求"推出来(不拍脑袋);**丝杠长度按跨距算、支撑轴承按 §2.3 的挠曲算** |
| **状态** | ✅ **已完成(2026-11-16)** —— 文档 [`docs/bom-and-dimensions.md`](./bom-and-dimensions.md)· 推算工具 [`kernel-rs/src/bin/machine_dim.rs`](../../../kernel-rs/src/bin/machine_dim.rs)(算式写死在代码里)· 结论:**支撑轴承座是几何决定的必选件**(680 mm 无支撑单跨挠度 **0.33 mm** ⇒ 加 2 个支撑座后单跨 12.1 µm)· 力矩裕度 3.9× · 电源 24 V/15 A · 两档尺寸都给了 |

### T-3 · **固件可直接抄**的两张参数表 【优先级:高 · 约 0.5 天】

| 项 | 内容 |
|---|---|
| **表 1 · 标定触发** | 走多少 mm 标一次(`cal_interval`)+ 温升多少 K 标一次(`cal_temp_delta`)+ 标定序列(停机→关激光→拍照→解算→写补偿表)+ 残差合格线(`cal_resid` ≤ 0.05 mm)—— **对应模型里那三个参数**,固件照抄即可 |
| **表 2 · 工艺参数** | 材料(椴木/亚克力/碳纤维/…)× 功率 × 走刀速度 ⇒ 切缝宽度 / 刻深 / 是否切透(模型里 `le.laser_cut` 的公式 + `catalog` 的材料条目) |
| **完成判据** | 两张表都能从**模型的判据结果**反推出来(不是拍脑袋的工艺经验),并注明"**实测复核后再用**" |
| **状态** | ✅ **已完成(2026-11-16)** —— 文档 [`docs/firmware-tables.md`](./docs/firmware-tables.md)· 算表工具 [`kernel-rs/src/bin/fw_tables.rs`](../../../kernel-rs/src/bin/fw_tables.rs)(材料项**直接从零件目录读**)· 关键结论:① 温度触发**只管热起来那一段**(到稳态就再也不触发)⇒ 持续工作的兜底是**距离触发**(50 mm ⇒ 0.2 s 一次);② 20 W 切 3 mm 桦木只能到 175 mm/s,**切铝 7 mm/s**(基本只能打标);③ 线宽下限 = 光斑 0.05 mm,**不是靠调软件能更细的** |

### T-4 · 扩物理:Z 自动对焦 / 景深 / 联动 / 排烟 【优先级:中 · 约 1~2 天】

| 项 | 内容 |
|---|---|
| **要什么** | ① **Z 轴自动对焦**(测高 + 三点找平 + 离焦量 ⇒ 判"离焦即不成立");② **景深/焦深**限制(355 nm f/26.7 ⇒ 景深 0.5 mm ⇒ 材料起伏就离焦);③ **两轴联动**(G-code 直线段 ⇒ 现在的梯形剖面是**单轴**的);④ 排烟/气流对切缝的影响 |
| **怎么落** | 全部是**行为库 `le-v1` 的新函数 + 新对级量**(框架**一行不改**):每个新行为在 `fixtures.md` §9 加规格节 + 至少一条 `le-laser-*` 用例 + 快照 |
| **注意** | ③ 两轴联动会引入**插补**概念 ⇒ 可能需要**新的归属键或新的量** ⇒ 那才是框架级决策 ⇒ 要单写 ADR |
| **状态** | ☐ 未开始 |

### T-5 · **CAD 模型**(装配 + 零件外形) 【优先级:中 · 约 1~2 天】

| 项 | 内容 |
|---|---|
| **要什么** | ① **装配三维**:龙门/床身/四轴/激光头/相机/投影头/旋转台;② **零件外形**:至少导轨、丝杠、电机、镜头筒、投影头的简化外形(可从目录的规格反推尺寸) |
| **口径(框架约定)** | **几何在框架外**:用 FreeCAD / SolidWorks / OpenSCAD 画 ⇒ 导出 STEP/DXF ⇒ 作为**属性**(或装载期扩展产出的几何)挂进定义 ⇒ **框架不背书几何正确性**(ADR-0031/0034 的"几何全部外置") |
| **依赖** | T-2(装配尺寸表)—— 没有它,CAD 只能画个示意图 |
| **完成判据** | ① 一份能打开的 `.step`;② 关键尺寸与 T-2 的表**逐条一致**;③ 若挂进定义,须记清"几何来源 + 版本"(进出处) |
| **状态** | 🟡 **部分完成(2026-11-16)** —— ②③ 已达成,① **只做到网格级** |
| **做成了什么** | ① **二维装配图**:`media/machine-layout.dxf`(DXF R12 · 图层分 OUTLINE/RAIL/SCREW/HEAD/TARGET/DIM)+ `machine-layout.svg`(浏览器直接开)· 俯视图 + 侧视图(X–Z)+ 行程标注;② **三维示意装配**:`media/machine-model.stl`(二进制 STL · 276 面)· `machine-model.obj` · `machine-model.svg`(等轴测线框预览 + 图例)· 工具 [`machine_dxf`](../../../kernel-rs/src/bin/machine_dxf.rs) 与 [`machine_model`](../../../kernel-rs/src/bin/machine_model.rs);③ **尺寸唯一真源**:新模块 [`kernel-rs/src/machine_layout.rs`](../../../kernel-rs/src/machine_layout.rs)(BOM 文档 / `machine_dim` 推算 / 二维图 / 三维模型**取同一个数**) |
| **⚠️ 诚实表(为什么不是 STEP)** | ① 本机**没有 CAD 内核**(FreeCAD / OpenSCAD / Blender / OpenCascade 都没有)⇒ 手写 B-Rep(STEP)几何正确的实体**不现实**;② 交付的是**三角网格**(STL/OBJ)⇒ 语义只承诺"外形",不承诺"设计意图"(与 ADR-0031/0034「几何全部外置」一致);③ 因此 **工程级装配(带孔位/倒角/配合/螺纹的零件图)仍未做** —— 那需要一台装了 CAD 的机器或人;④ 模型是**示意级**:只画了主要体块(床身/立柱/导轨/横梁/丝杠/滑块/激光头/相机/投影头/旋转台),**未画**导轨截面、丝杠螺纹、轴承座、线槽等细节 |
| **踩到的坑** | ① 单位换算写重了(`mm()` 之后再 `* 1000` ⇒ 图纸宽 700 m ⇒ SVG 被拉成细条 ⇒ **图片长宽比 > 200:1 会让模型接口直接报错**,上一轮 session 就是死在这儿);② SVG 的 `viewBox` 必须是**翻转后的 (0,0)** 起点(图纸 y 向上、SVG y 向下);③ 等轴测投影里 **z 越高 ⇒ 屏幕 y 越小**,映射写反会让整个模型"倒过来";④ STL 的**法线与顶点必须是 f32** —— 写成 f64 文件长度翻倍、格式不合法(很多软件直接拒绝打开) |

### T-6 · **视频 / 动画** 【优先级:中 · 约 0.5 天】

| 项 | 内容 |
|---|---|
| **要什么(便宜版)** | 从**运行记录**直接画:① 刀路 + 实际落点的轨迹动画(`pos_target` / `pos_act`);② **误差随时间/行程**曲线(闭环 vs 开环 vs 无投影头 三条叠一起);③ 标定触发时刻的标记。⇒ 出 SVG/PNG/MP4 |
| **要什么(贵版)** | 用 CAD 工具(FreeCAD 的动画导出 / Fusion 360 渲染)导出**装配运动**的 mp4 —— 依赖 T-5 |
| **数据从哪来** | 仿真有逐步状态记录 ⇒ `LE_ENGRAVER_ENVELOPE=1` 跑一次就能拿到全部数据(信封里含 `snapshots` 探针的逐步快照) |
| **完成判据** | 至少一条 mp4 + 一条误差对比曲线图;图上标注**阈值 0.1 mm** 与三条配置的数值 |
| **状态** | ✅ **已完成(2026-11-16)** —— [`media/error-curves.mp4`](./media/error-curves.mp4)(71 KB · 10 s · 960×540 · 30 fps)· [`media/error-curves.svg`](./media/error-curves.svg)(50 KB · **带文字标注 + SMIL 动画**,浏览器里自己画出来)· 工具 [`kernel-rs/src/bin/le_video.rs`](../../../kernel-rs/src/bin/le_video.rs)(进程内跑三个配置 ⇒ PPM 帧 ⇒ ffmpeg 出 mp4)· 说明 [`media/README.md`](./media/README.md)。★ 曲线上能直接读出:**蓝(闭环+投影头)压在 0.058 mm**、**橙(拆投影头)越线到 0.153**、**红(开环大机器)越线到 0.197**;台阶 = 每次标定把误差压回去、尖刺 = 换向失动量。⚠ 踩到的坑:信封里的快照块是**预渲染**的 `Json::Raw` ⇒ 读之前要 `json::normalize` |

### T-7 · 把它接进 **viewer**(可选) 【优先级:低】

| 项 | 内容 |
|---|---|
| **要什么** | `viewer/` 是框架运行时的 Web 界面(左侧模型文档 + 右侧判定记录);把它接到"激光雕刻机"这个空间 ⇒ 能在浏览器里选场景、看判据 |
| **怎么做** | viewer 的示例来自 `/api/v1/examples`(由服务侧提供)⇒ 把 `space/le-engraver.json` 注册成一个示例即可 |
| **注意** | ★ viewer **不是 3D 视图** ⇒ 它给不了"模型长什么样";要看外形仍需 T-5 |
| **状态** | ☐ 未开始 |

---

## §2 依赖关系(谁挡住谁)

```
T-1 零件对账 ─────────► (独立,可随时做)
T-2 尺寸表+BOM ───┬──► T-5 CAD 模型 ──► T-6(贵版视频)
                  └──► T-3 参数表(工艺部分要材料参数)
T-4 扩物理 ──────► (独立;③ 两轴联动需要单独写 ADR)
T-6(便宜版视频) ──► (独立:只依赖现成的运行记录)
```

## §3 已经"算完成"的部分(免得重复做)

| 能力 | 状态 | 证据 |
|---|---|---|
| 真实零件目录(76 条 · 带出处 · 标称 vs 估算分开) | ✅ | [`catalog/parts.json`](./catalog/parts.json) |
| 尺寸/功率/传动/光学/标定参数**一条覆盖改一台机器** | ✅ | [`variants/`](./variants/) · [`README.md`](./README.md) §3 |
| X/Y/Z + **旋转轴**(同一套行为) | ✅ | `le-laser-rotary-axis-same-behaviour` |
| 闭环标定(距离 **或** 温升触发 · 校正量累积) | ✅ | `le-laser-closed-loop` · MODEL.md §3 |
| **相机在头 + 投影头在固定机架** ⇒ 姿态偏置可扣 | ✅ | `le-laser-without-projector-fails` |
| 累积误差被压住(大件开环 ⇒ 不成立) | ✅ | `le-laser-open-loop-drifts` |
| 雕刻分辨率 0.1 mm 的**能与不能**(两档光学) | ✅ | `le-laser-resolution-fiber-0p1mm` / `…-355-cannot` |
| 功率扫描台账 | ✅ | `le-laser-power-scan-ledger` |
| 减材加工的能量 → 切缝/刻深/分辨率 | ✅ | `le.laser_cut`(fixtures.md §9.6) |
| 框架两处缺陷修复(按码判"不拥有" · 两片写回) | ✅ | [ADR-0046](../../docs/adr/0046-ownership-miss-and-two-slice-write-back.md) |
