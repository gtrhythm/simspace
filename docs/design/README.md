# docs/design —— 设计文档地图

> **一句话**:这里装的是**推论**(真源在 `docs/SPACE.md` + `docs/REQUIREMENTS.md` + `docs/CASES.md`)。
> **本表是设计文档的登记表**:新增文档必须在这里登记,`selfcheck.py` 会核对(漏登记 ⇒ 报 FAIL)。

---

## 1. 按读者选文档

| 你是谁 | 读哪几篇(按顺序) |
|---|---|
| **想搞懂这系统** | [`overview.md`](./overview.md)(总览)→ [`handbook.md`](./handbook.md)(场景手册) |
| **要写一份定义** | [`../USAGE.md`](../USAGE.md)(使用说明 · 八节 · 每个例子指向真实用例)→ [`../SPACE.md`](../SPACE.md)(第一性定义) |
| **想知道"我的场景能不能做"** | [`handbook.md`](./handbook.md)§4 场景总表 → §5 硬代价 → §6 不支持 → §8 没讨论的 |
| **要动手写内核** | [`implementation-plan.md`](./implementation-plan.md)(路线与判据)→ [`implementation-spec.md`](./implementation-spec.md)(效果+算法)→ [`system-anatomy.md`](./system-anatomy.md)(表示+接口+限制)→ [`../adr/`](../adr/README.md) |
| **想知道"这套框架现在能表达什么、表达不了什么"** | [`expression-matrix.md`](./expression-matrix.md)(48 条场景逐条**配方**:框架这边 + 外部那部分)→ [`../CASES.md`](../CASES.md)(场景原文) |
| **想知道"为什么仓库里没有 Python 了"** | [`cleanup-rust-only.md`](./cleanup-rust-only.md)(为什么删 · 怎么删 · 闸门是什么 · **差分对拍退役**的取舍)→ [`conformance/README.md`](../../conformance/README.md)(现在的三层基线) |
| **要把"物理"和"渲染"彻底分开 / 要做可换后端** | [`render-handoff-and-robustness.md`](./render-handoff-and-robustness.md)(交接契约 FHC-1 · 七条不变量 · 抗性测试集)→ [`material-dsl-spec.md`](./material-dsl-spec.md)(材质 DSL)→ [`asset-sources-and-license-manifest.md`](./asset-sources-and-license-manifest.md)(资产与许可) |
| **要做"会变旧"的机器(长线 I1)** | [`stateful-soiling-minimal-proposition.md`](./stateful-soiling-minimal-proposition.md)(观测侧演化 · 最小命题 · 人评协议) |
| **要引库 / 要看"什么能借、什么不能借"** | [`dependency-and-reference-policy.md`](./dependency-and-reference-policy.md)(三层分层 · 三档准入 · 库白名单 · 确定性策略 · CI 机检) |
| **要接渲染引擎 / 要做训练课程** | [`engine-rendering-and-curriculum.md`](./engine-rendering-and-curriculum.md)(引擎只借渲染侧 · 三种接法 · 四个旋钮 · 课程由可辨性扫描生成) |
| **要评估"自研光栅化器这条路有多远"** | [`c-prime-rasterizer-feasibility.md`](./c-prime-rasterizer-feasibility.md)(C′ 现状盘点 · 最小可跑版本 · 真实度旋钮顺序 · 遮挡口径 · 逐字节可复现 · 八条机检 · 放弃判据) |
| **要调观测旋钮 / 要做多机位视频** | [`round3-observation-knobs-and-multi-view-video.md`](./round3-observation-knobs-and-multi-view-video.md)(三个观测侧旋钮的契约 · 不变式 · 诚实边界) |
| **要让 Agent 用上这套框架**(查库 / 声明 / 扩库) | [`agent-library-entry-and-declaration.md`](./agent-library-entry-and-declaration.md)(**统一入口 · 场景库分层 · 库使用声明协议** · 讨论稿) |
| **要复核一条结论** | [`handbook.md`](./handbook.md)§9 风险表 → [`round2/scenario-matrix.md`](./round2/scenario-matrix.md)(逐条四行) |
| **要追溯"为什么这么定"** | [`round2/design-notes.md`](./round2/design-notes.md)(P0→P4)· [`round2/decision-table.md`](./round2/decision-table.md)(S15–S21)· [`../adr/`](../adr/README.md) |

## 2. 文档地图

| 文件 | 是什么 | 主要读者 | 状态 |
|---|---|---|---|
| [`overview.md`](./overview.md) | **设计总览(人话)**:系统是什么 · 四条设计主轴 · 完成度诚实表 · **需要人决策的清单** | 人 | 现行 |
| [`handbook.md`](./handbook.md) | **人话手册**:整体设计 · 每个场景怎么跑 · 支持什么/不支持什么(为什么)/ **哪些还没讨论** | 人 / Agent / 找场景的人 | 现行 |
| [`implementation-plan.md`](./implementation-plan.md) | **施工路线**:能不能开工 · 三条不许越过的线 · M0→M5 里程碑 · **10 条必须被证伪的设计承诺** | 实现者 | 现行 |
| [`implementation-spec.md`](./implementation-spec.md) | **可施工规格(M0)**:预期实现的效果 → 分层与模块 → 六类的字段 → **16 个核心算法**(步骤/不变量/复杂度/失败模式)→ 16 条不变量 → 性能热点 → 可追溯表 | 实现者 | 现行 |
| [`system-anatomy.md`](./system-anatomy.md) | **系统解剖**:Space/Run 分离 → 空间容器的表示/范围/四条硬限制 → 五段定义的字段 → 接口(三个动作 + 扩展 ABI)→ 状态/时间/并行/证据各层怎么存 → 大层次总表 + 限制总表 | 实现者 | 现行 |
| [`implementation-m1.md`](./implementation-m1.md) | **M1 竖切的实现说明**:T0 三个决定(语言/数值与单位/状态布局)→ T1.1–T1.9 落在哪个模块 → T2 六条验收口径 → T3 十条承诺的可验/不可验 → 16 条不变量自查 → 与设计是否一致 | 实现者 / 复核者 | 现行 |
| [`implementation-r1.md`](./implementation-r1.md) | **M1-R(Rust 内核竖切)的实现说明**:T0 三个落地决定(工具链进容器 / C ABI 的形状 / 数值与状态布局)→ **语言中立验收套件**怎么中立化 → Rust 内核的模块与关键选择 → **差分对拍 81/81**(⚠ **差分对拍已于 2026-10-23 退役**;文末 §11 有交代)→ **性能实测与差距**(不放水)→ 与 ADR-0040 的逐条对齐 → 没做的部分 | 实现者 / 复核者 | 现行 |
| [`implementation-m2.md`](./implementation-m2.md) | **M2(批量台账)的实现说明**:T0 三个落地决定(覆盖怎么写 / 台账长什么样 / 变体要不要一起跑)+ 第四个(增量装载)→ **装载期参数覆盖**(只改属性值 ⇒ 新 Space ⇒ 依赖图共享)→ **批量运行 + 批量台账**(索引不是总判断 · 未判到 ≠ 不成立)→ 100 个用例 · 135 条单元测试(白盒;⚠ **已随 Python 实现删除** ⇒ 现为 **Rust 单元测试 35 条**)→ **差分对拍 100/100**(⚠ **差分对拍已于 2026-10-23 退役**;文末 §12 有交代)→ **性能实测**(整步 / 只量子步 / 每变体成本)→ 16 条不变量逐条 | 实现者 / 复核者 | 现行 |
| [`expression-matrix.md`](./expression-matrix.md) | **表达力矩阵 = 词汇够不够用的实测**(M2-D 的枢纽):CASES.md 的 **43 条主案例 + N 组 5 条 = 48 行**逐条写**配方**(框架这边用什么 + 外部那部分是什么)⇒ 分三档:**A 词汇够用**(写成用例)· **B 归外部**(写清边界)· **C 词汇真缺一块**(过**三道闸**才写 ADR 候选 —— "加一个说法",不是"加一个功能");⇒ **不是功能愿望清单**,是"框架要不要动"的判据;**同时是 M3 切分器的验收集** | 实现者 / 复核者 | 现行(**M2-D 已逐条核实 · M2-E 已收口**:配方写实 · 定档 **A 26 · B 22 · C 0** · 两条 ADR 候选**都有结论**(一条否决 · 一条落成 ADR-0041)· 演练集 5 个场景 · **并行就绪结论**) |
| [`support-members-and-product-completeness.md`](./support-members-and-product-completeness.md) | **支撑物与"完整产品"**(第十二轮 T1 · 2026-11-04):**根因查实**(A / B 的支撑物**真源里就没有** —— 不是渲染漏画)→ **缺口清单**(逐器件 · 逐零件 · **参与物理** vs **只是画**)→ **范式**(照设备 C 抄,现成的)→ **新的一条机检链**(图上有支撑物 ⇒ 模型里有对应成员)→ **"能放在桌面上"的四条验收口径** → **渲染层六条缺口 + 三个选项 + 建议** → **交给 T2 的六步施工单** ⇒ **框架侧一行都不改应用侧**(渲染不在内核职责内,ADR-0040) | T2(应用) / T1(框架) / 拍板的人 | 现行(**讨论稿 + 施工单**:补支撑物**不需要新系统概念** ⇒ **不提 ADR**) |
| [`gear-train-A-production-package.md`](./gear-train-A-production-package.md) | **设备 A 齿轮传动的"生产级"数据包**(第十二轮 T1 · 2026-11-04):**传动总表** → ★ **实测出的 7 条缺陷**(小齿轮**根切** z₁=12<17.10 · **齿根圆 7.6 < 轴 ⌀8 ⇒ 根本切不出来** · CAD 的齿是**梯形示意** · **链轮 p=5.0 与 m=1.6 自相矛盾** · **链轮埋在卷筒实体里** · **壳体是实心块** · **没有制动器 ⇒ 断电 12 kg 溜车**)→ **机器算的四方案对比 + 推荐**(m0.8→**m1.0** · x₁=+0.3/x₂=−0.3 · 减速比与电机参数不变)→ **加工工艺/公差/检测**(可直接进工艺卡)→ **轴承/键/制动器/绳端固定规格** → **框架落点**(能力判据归外部,框架一行不改) | 实现者 / 工艺 / 拍板的人 | 现行(**外部算式**:`tools/gear_design.py`;产物:`artifacts/gear-design-A/`,含 **CAM 可用的逐点齿廓**) |
| [`cell-training-proposal.md`](./cell-training-proposal.md) | **提案 v2**:用本框架设计"可在真实世界训练神经网络"的物理结构(2026-11-15 · **提案,不是真源**):仿真不负责训练网络 ⇒ 负责**判定一个物理结构能不能学** ⇒ 产物是一份**结构合格证**(参数 p / 任务 T / 收敛到 ε / 失效边界) · 参照 Dishbrain 类湿实验路线 ⇒ 把"捡来的结构"换成"**第一性原理设计、逐轮被判定淘汰**" | 想读路线图的人 | **提案**(未评审 · 未进 `REQUIREMENTS.md`)|
| [`cell-training/fixtures-spec.md`](./cell-training/fixtures-spec.md) | **夹具规格(提案)**:`sub-v1` —— "训练结构 M0 竖切"的三个夹具(2026-11-15 · **提案,未登记**) | 想读路线图的人 | **提案** |
| [`cell-training/run-report.md`](./cell-training/run-report.md) | **M0 竖切的运行报告**(2026-11-15 · 提案配套) | 想读路线图的人 | **提案** |
| [`cell-training/routes-report.md`](./cell-training/routes-report.md) | **四条非生物介质路线的稳定性对比仿真报告**(2026-11-16 · 提案配套 · **实跑完成**):在 M0 夹具上**只增不改**地加入三个物理效应(保持衰减 / 器件方差 / 运行期噪声)与一个写入门控 ⇒ 对 E1 模拟电路 / E2 忆阻器 / E3 磁自旋 / O1 光子各跑**三段式考题**(训练 → 保持 1 天 → 复训)⇒ **结论:E1 淘汰**(电容漏电 ⇒ 24 个 τ_ret ⇒ 记忆全塌、每天都要重训)· E2/E3/O1 保持漂移 ~2e-5 S(阈值的 5–7%)⇒ **"平台不用每天换"**;回归:`cargo test` 38/38 · 验收套件 131/131 · **M0 基线逐位复现** | 想读路线图的人 | **提案**(未评审 · 未进 `REQUIREMENTS.md`)|
| [`visual-geometry-reconciliation.md`](./visual-geometry-reconciliation.md) | **视觉/观测层的几何对账**(2026-11-18 · **讨论稿**):把"算出来的机器"与"看起来的机器"对齐 —— **查实结论**:不存在双真源,存在的是**功能粒度(9 成员)× 装配粒度(16 装配件)两层没对齐**;**尺寸真源在 `machine_layout.rs`**,空间定义里一个尺寸属性都没有;**相机不是成员**(只是 `head` 的三个属性)⇒ "传感器=成员"现成缺口实例;传感器模型所需物理量(焦距/视场/PSF σ/分辨率/像素尺寸/光斑/投影栅距/靶标/材料)**已经齐了** ⇒ 缺的不是数据而是**绑定**;五条缺口(G1 几何 · G2 映射表 · G3 相机成员 · G4 外观真源 · G5 遮挡)· 两档工作量 · **六个要人拍板的问题** | 拍板的人 / 实现者 | **讨论稿**(不是真源 · Q1–Q6 待拍板) |
| [`visual-binding-spec.md`](./visual-binding-spec.md) | **视觉绑定规格**(2026-11-18 · **现行**):Q1–Q6 的**拍板结果** + **绑定 schema**(几何属性 / 相机成员 / 映射表 `visual-map.json`)+ **物理向 vs 渲染向传感器参数**的分类(⚠ `cam_sigma` 是物理函数读的数量 ⇒ 不得复制到相机成员)+ 两条单向关系 + role 语义 + 两个新二进制(`visual_model` / `visual_audit`)+ 观测器接口 + 七条验收清单 | 实现者 / 拍板的人 | 现行(实现依据;需求在 REQUIREMENTS §14) |
| [`engine-rendering-and-curriculum.md`](./engine-rendering-and-curriculum.md) | **引擎接入与课程生成**(2026-11-19 · **讨论稿**):引擎**只借渲染侧与资产管线**(物理真源唯一)⇒ **三种接法**(A 引擎当渲染后端 / B 离线资产烘焙 / C 独立物理渲染器 · 都不动物理结论)⇒ **引擎会作弊的三件事**(穿模修整 / 子步非确定 / 假材质)+ 声明口径(可反查 + 未覆盖 + 出处)⇒ **借表达结构不借物理**(碰撞形状 / 关节 / broadphase / LOD / 传感器 逐条借与不借)⇒ **四个独立旋钮 R1–R4**(成员粒度 / 行为复杂度 / 外观真实性 / 判据难度;**R3 独立于其余三个**)⇒ **课程由可辨性扫描自动生成**(SP-47)⇒ **Agent 主导观测变更的协议**(假设→变体→判定记录→翻转归因;弱标签与留痕)⇒ 六条诚实边界 · 八个待拍板问题 · 十六条可机检验的验收项 | 拍板的人 / 实现者 / 渲染侧应用 | **讨论稿**(不是真源 · U1–U8 待拍板 · **未新增任何系统概念**) |
| [`c-prime-rasterizer-feasibility.md`](./c-prime-rasterizer-feasibility.md) | **C′ 自研光栅化器的可行性评估**(2026-11-19 · **评估稿**):**现状盘点**(几何 / 相机与投影 / 光栅化与深度缓冲 / 着色 / 材质 / 抗锯齿 / 输出与编码 —— 逐条指到真实代码的函数与行号)→ **最小可跑版本**(六件:投影 · 三角形 + z 缓冲 · 单色 · PPM/掩码/帧头 · 与 `visual-map.json` 对上;约 900–1 500 行 / 8–11 人日)→ **真实度旋钮顺序**(单色 → Lambert → 抗锯齿 → Blinn-Phong → 纹理 → 阴影 → PBR → 景深;R3 纯观测侧;哪些旋钮会造出"看起来像真、物理上不存在"的假象)→ **遮挡口径**(z 缓冲仍是外部程序里的近似;代价 = 帧内并行度 = 1 + 被遮挡件该帧不可观测)→ **逐字节可复现的做法与代价** → **八条可机检项** → **放弃判据 X1–X5 / 软判据 Y1–Y3** ⇒ **不改真源 · 不新增系统概念 · 不写实现** | 实现者 / 拍板的人 / 渲染侧应用 | **评估稿**(不是真源 · 结论全是"建议" · **未新增任何系统概念**) |
| [`round3-observation-knobs-and-multi-view-video.md`](./round3-observation-knobs-and-multi-view-video.md) | **观测侧旋钮 + 多角度视频**(2026-11-20 · **设计稿**):本轮不新增系统概念 ⇒ 三个**纯观测侧**旋钮的契约(`--state-every` / `--orbit-deg` / `--carve-trail`)⇒ **15 条不变式**(总闸 = 判定记录 174 叶子字段 0 差异)⇒ **6 条可观测性诚实边界**(轨迹不是空间实体 / 盒近似 / 遮挡关系不正确 / 只有平行光 / 1 帧 1 步 / 亚像素看不见)⇒ 多机位视频的**合法性**(多次独立观测,不是多真相)⇒ 下一步 P1–P6 ⇒ 机检建议 M1–M16(文档层 / 产物层两把尺子) | 拍板的人 / 实现者 / 渲染侧 | **设计稿**(不是真源 · 未改任何代码) |
| [`render-handoff-and-robustness.md`](./render-handoff-and-robustness.md) | **物理层与渲染层的分离**(2026-11-21 · **讨论稿**):**交接契约 FHC-1**(帧快照逐字段表 · 完整性标记 · 负面清单)⇒ **七条不变量**(单向 / 照实不修正 / 有界 / 结论隔离 / 可反查 / 自描述 / 后端可换)⇒ **渲染层禁止的八件事** + **假象清单**(引擎会替我们补什么)⇒ **失败模型**(五类错误 + 错误对象 schema + 有界性)⇒ **抗性测试集**(四类离奇性 × 30 条用例 R-101…R-406 · 断言 T-1…T-6)⇒ **A17 判定表 + 失败归因五步** ⇒ 证据轨 vs 展示轨对照 ⇒ 落地清单 P0–P2 | 实现者 / 渲染侧 / 复核者 | **讨论稿**(不是真源 · 未新增任何系统概念 · 只新增一个交接文件格式) |
| [`material-dsl-spec.md`](./material-dsl-spec.md) | **材质 DSL**(2026-11-21 · **讨论稿**):材质 = **五层**(structure / surface / evolution / residual / environment)⇒ **封闭词汇表**(8 几何图案 + 4 噪声函数 · 附成本单位)⇒ **确定性 8 条硬规则**(整数哈希 · 定点 · 固定序)⇒ **指令预算与 10 条 lint** ⇒ **7 种可机检断言** ⇒ **残差层(I2 缝)/ 环境层(I4 缝)/ 演化层(I1 接口)三个插槽现在留** ⇒ 与现有 `visual-map.json` 的**逐字节迁移路径** | 实现者 / 渲染侧 / 模型生成材质的人 | **讨论稿**(不是真源 · 未新增任何系统概念 · 新增一个文件格式) |
| [`stateful-soiling-minimal-proposition.md`](./stateful-soiling-minimal-proposition.md) | **I1 最小命题:让"脏"从物理里长出来**(2026-11-21 · **讨论稿**):**状态归属三候选**(S-A 物理状态 / **S-B 观测侧独立演化(推荐)** / S-C 渲染器)⇒ **三条结构级隔离保证** ⇒ 演化律与 5 条纪律 ⇒ 粗面网格离散 ⇒ **可机检命题 MP-1…MP-5**(一致性 / 确定性 / 隔离 / 有界)⇒ **人评协议**(盲测 + **负对照**)⇒ 止损线 ⇒ 与 FHC-1 / DSL 的最小扩展 | 实现者 / 渲染侧 / 拍板的人 | **讨论稿**(不是真源 · **演化状态归属待拍板**) |
| [`asset-sources-and-license-manifest.md`](./asset-sources-and-license-manifest.md) | **资产来源与许可清单**(2026-11-21 · **讨论稿**):**五类资产**(程序化 / 开源下载 / 自采扫描 / 模型生成 / 派生烘焙)⇒ **清单格式** `simspace-asset-manifest/1.0`(逐字段表)⇒ **获取三件套**(清单 + 脚本 + sha256 lockfile)⇒ **许可红线 L-1…L-8** ⇒ 引用键 `asset://` 与 `material_ref` / `geometry_ref` **字面相等** ⇒ **CI 机检 M-1…M-20** ⇒ 不做的事 | 实现者 / 渲染侧 / 合规 | **讨论稿**(不是真源 · 只新增两个文件格式 + 一份白名单数据) |
| [`dependency-and-reference-policy.md`](./dependency-and-reference-policy.md) | **依赖与参考实现政策**(2026-11-21 · **讨论稿**):**自写为主 · 开源库为辅 · 外部软件整体不引入** ⇒ **三层依赖分层**(L0 内核零依赖 / L1 观测工具链可引库 / L2 构建脚本)⇒ **三档准入**(允许 / 需限定 / 禁止)⇒ **库白名单候选**(许可 · 用途 · 确定性风险)⇒ **参考实现索引**(PBRT / Filament / MaterialX / Embree / OIDN / OCIO —— 读思路不抄 GPL)⇒ **许可红线 L-1…L-8** ⇒ **确定性策略 E1…E6**(并行只 map 不归约 · 禁哈希序 · 固定编译配置)⇒ 性能预算 ⇒ **CI 机检 C-1…C-10** ⇒ **MaterialX 作为材质中间表示** ⇒ 新增 `renderkit` crate 而内核不动 | 实现者 / 渲染侧 / 合规 / 拍板的人 | **讨论稿**(不是真源 · 建议落 ADR-0049 · **未新增任何系统概念**) |
| [`how-to-add-a-backend.md`](./how-to-add-a-backend.md) | **怎么加一个新的渲染后端**(2026-11-22 · **对账稿**):后端 = **吃交接面、出帧契约**的程序 ⇒ 两件要做的事 + 帧契约目录布局 + 清单里**必须有七样东西**(format / renderer.name·version / **track** / **deterministic** / deterministic_claim / camera / parts[].mask_id) ⇒ **七项验收**(`tools/check_new_backend.sh`:布局 / 字段 / 声明 / 字节数 / **反查链** / 确定性兑现 / 判定记录不动) ⇒ 最小后端骨架 ⇒ 两条纪律 ⇒ 不做的事 | 实现者 / 外部接入方 | **对账稿**(不是真源 · 只新增一份指南与一个验收脚本 · **未新增任何系统概念**) |
| [`review-records-and-legibility.md`](./review-records-and-legibility.md) | **评审记录与「可辨识度」**(2026-11-23 · **讨论稿**):**评审是观测、不是判据**(独立目录 `review/` + `simspace-review/1.0` + 机检守住'不带结论、不被引用') ⇒ **可辨识度这把尺**(材料/洁净度/功能可信/像不像照片 ⇒ **离散读解**)⇒ 评审者**可插拔接口**(模型只做**分类**不做偏好拟合) ⇒ 长期'审美世界'的路径(参数→读解的成对数据 + 人评校准一致性)⇒ 五条诚实边界 | 实现者 / 渲染侧 / 拍板的人 | **讨论稿**(不是真源 · 新增一份观测侧记录格式 · **未新增任何系统概念**) |
| [`renderkit-as-a-component.md`](./renderkit-as-a-component.md) | **renderkit:把渲染器收成「可独立调用的组件」**(2026-11-24 · **落地记录**):**两个包一条依赖方向**(`simspace-kernel` 纯内核零依赖 ← `renderkit` 渲染侧零第三方运行时依赖)⇒ 搬了哪些模块与程序 · **二进制路径不变**(target 目录钉在 `kernel-rs/target`)⇒ 库的接口(五个纯函数模块) ⇒ 验证(内核零依赖 · 149 条 · 144/144 · 389/389 · **画面逐像素不变**)⇒ 诚实的边界(CLI 还不是薄壳 · 口径还要独立) | 实现者 / 渲染侧 | **落地记录**(不是真源 · **未新增任何系统概念** · 只搬了代码位置) |
| [`goal-ledger.md`](./goal-ledger.md) | **目标达成台账**(2026-11-22 · **对账稿**):目标五条(FHC-1 交接契约 / 材质 DSL / 证据轨渲染 / 可换后端与资产层 / I1 观测侧演化)**逐条 ⇒ 落地物 ⇒ 守它的机检 ⇒ 诚实的缺口** ⇒ 五条不变式的守法 ⇒ **两个后端的能力矩阵** ⇒ 一键复核命令 ⇒ 台账**自身被机检核对**(引用的脚本/文件必须存在) | 复核者 / 拍板的人 / 实现者 | **对账稿**(不是真源 · 只新增一份台账文档 · **未新增任何系统概念**) |
| [`center-projection.md`](./center-projection.md) | **中心—投影模型:可执行细则**(2026-11-25 · **已实施**):[ADR-0050](../adr/0050-center-projection.md) 的 M1 细则件 —— 三个登记格式(`simspace-center/1.0` · `simspace-projection/1.0` · `simspace-projection-sources/1.0`)逐字段表 ⇒ 四条不变式 CP-1…CP-4 的**机检口径**(`tools/check_projections.py`,**已实施 9 条判据**)⇒ 三级渐进接入(直算态/投影态/中心态)⇒ 已知难点诚实清单(制造投影器 / 循环依赖 / 成本)⇒ 与现有边界的关系(**零 ABI · 零新概念 · 六类仍封闭**) | 实现者 / 拍板的人 | **现行细则**(不是真源 · 机检已实施:两个应用 9/9 全绿 · 决策以 ADR-0050 为准) |
| [`ladder-l3-l5-plan.md`](./ladder-l3-l5-plan.md) | **画质阶梯 L3–L5 计划**(2026-11-24 · **讨论稿**):L3 采样正确(确定性抖动只进 free/statistical ⇒ 13r/13s · 离线 TAA 式累积 ⇒ 13t · 收敛判据复用 13l 不发明新尺子 ⇒ 13u)⇒ L4 几何正确(LOD 链 `lods[]` ⇒ 13v · 屏幕覆盖度细分 ⇒ 13w · 位移贴图 ⇒ 13x,**全档唯一允许掩码变化处**,双写口径 + 13k 体检前置)⇒ L5 成片(后处理链收进展示轨预设 · 13y 守"后处理只改 RGB + 判定记录逐字段不变" · "更好看"交给 13n A/B 分离度);每档**准入判据 + 机检设计 + 诚实边界 + 工作量**;最大风险点 = L4-c 位移与"掩码不动"纪律的正面相撞,落地先实测 | 实现者 / 拍板的人 | **讨论稿**(不是真源 · 未实施 · 13r–13y 为建议编号可顺延) |
| [`legibility-ruler-plan.md`](./legibility-ruler-plan.md) | **可辨识度尺计划**(2026-11-24 · **讨论稿**):三条可测读解(材料对不对 / 洁净度 / 功能可信,每条"问什么 · 答案离散档 · 谁答")⇒ 小而真 A/B 协议(刺激对 = 渲染旋钮差一档 · 分离度判据 · **防泄漏**:评审者不知道哪边是真)⇒ 模型分类器接口的**硬约束**(只分类不拟合偏好:请求无渲染参数/变体名,输出只许枚举档 + 描述性 reason,比较级词即违规;每次调用落 `simspace-review/1.0`;接入附**可证伪预测**,验不出撤资格)⇒ 机检挂 13m/13n 既有编号 | 拍板的人 / 渲染侧 / 评审机制实现者 | **讨论稿**(不是真源 · 未实施) |
| [`framework-improvement-roadmap.md`](./framework-improvement-roadmap.md) | **框架改进路线图 —— TeleHand 反哺出来的七个机制级缺口 + 五条扩库队列**(2026-11-24 · **设计稿**):M1 **外部输入/动作源没有表达位**(P0 · ADR-0049 已写提案)· M2 判据只能读状态 · M3 `mech.tendon` 合同口径 vs 物理口径 · M4 同名量跨 scope 冲突(角色量必须专属)· M5 归属键顺序运行期才报 · M6 非线性/标定/失效(拆三条)· M7 公差分布没有表达位 ⇒ **每条给候选/代价/最小可行动作/解锁什么** + **L1–L5 扩库队列**(L3+L5 性价比最高) + **P0–P3 排期**(一次只做一条) + **明确不做的五项**(防框架膨胀) + **本轮已兑现的框架侧成果** | 拍板的人 / 框架实现者 / 复核者 | **设计稿**(不是真源 · **未新增任何系统概念** · 与 [`library-gap-ledger.md`](./library-gap-ledger.md) 分工:**那份记账 · 这份给建议**) |
| [`lab-digital-twin.md`](./lab-digital-twin.md) | **实验室数字孪生 · 功能先行的实验室设计与仿真路线**(2026-11-23 · **设计稿**):从"**实验室要完成什么功能**"出发(六个域 · 24 条可判定功能)⇒ 功能→设备→接口映射 ⇒ **判据族 ↔ 框架能力对账**(库条目级 / 机制级 / 人-动作源级 **三类缺口分开记**)⇒ **设备来源三档**(自研 / 集成 / 采购)+ **降级阶梯六条**(把不可落地的设计压成可落地)⇒ 成本三要素与压成本杠杆 ⇒ **维护性的可核对定义** ⇒ 专利**留痕不回避** ⇒ **复用台账**(框架"六件套"范式)⇒ **场景域 × depth 链**(depth 0–4 · 约束包**单调包含**)⇒ 首批三个场景草案(热学台 **零新增行为** / 机械操作站 / 控制记录台)⇒ 辅线里程碑 L0–L5 ⇒ 诚实缺口六条 | 拍板的人 / 实验室建设者 / 实现者 | **设计稿**(不是真源 · **未新增任何系统概念** · 依赖 [`agent-library-entry-and-declaration.md`](./agent-library-entry-and-declaration.md) 的 depth 词汇) |
| [`../WALKTHROUGH.md`](../WALKTHROUGH.md) | **走查手册**(会建模的人读这本):**怎么造一个东西** —— 第一性 → 词汇(你的说法 → 系统的类)→ **对外接口全集** → 五段怎么写 → 行为(外部程序)怎么定义与接入 → **两个主线场景走到底**(拼接装配件 · 散热器 + 风扇 —— 这条主线**三变体**:细:流场 / 粗:整体抽象 / **变体三:非局部**)→ 框架在判断里做了什么 → **能力与边界总表**(按"你想做的事"排)→ 怎么扩展 → **全部 144 条用例逐条索引** → 诚实表 —— **每个例子都指向一条真用例**;每条能力断言带**状态标记** | 会建模的人 | 现行(走查手册轮新增 · 非局部落成轮加了第三变体) |
| [`agent-library-entry-and-declaration.md`](./agent-library-entry-and-declaration.md) | **Agent 统一入口 · 场景库分层 · 库使用声明协议**(2026-11-22 · **讨论稿**):**四条想法 ⇒ 四条可判定命题**(P1 查询面 / P2 完备性不可期但缺口可观测 / P3 场景库分层 / P4 库使用声明)⇒ **现状盘点**(47 条注册项 · 已有几样 / 缺的几样 / **"分级"一词三义已被占** ⇒ 本稿改用 `depth`)⇒ **三条轴**(场景库分层 = **深度链 + 约束包的单调包含**,不是交叉矩阵 · 统一入口 = 能力清单 `simspace-library/1.0` + `--library` 查询面 · 声明协议 = **指纹/开关/回执三件套 + 一条硬腿(调用台账)** + **四腿对账**)⇒ **反向引导** ⇒ **扩库停止判据**(从"世界穷尽"换成"边际产出 = 0")⇒ **设计更新的分层成本表** ⇒ **第一刀施工单 P0–P3** ⇒ 诚实边界十一条 | 拍板的人 / 实现者 / 想让 Agent 用上这套框架的人 | **讨论稿**(不是真源 · **未新增任何系统概念** · 只新增一个数据格式 + 一个可选定义段 + 一个探针字段 + 一个信封顶层键) |
| [`library-gap-ledger.md`](./library-gap-ledger.md) | **库函数缺口台账**(2026-11-24):TeleHand 真实需求 ⇄ 库的逐条对账(25 条)⇒ G1–G7 + F-1–F-6 收编 ⇒ 漂移实测 6 条 ⇒ 机制级 7 / 库条目级 5 分开写 | 拍板的人 / 实现者 | 现行 |
| [`agent-library-query-surface.md`](./agent-library-query-surface.md) | **库查询面 + 按条目实际调用台账**(2026-11-24):描述面(60/60)+ `--library` 六子命令 + `ext::ledger` 调用台账 + 声明对账 | 实现者 / 想用库的 Agent | 现行 |
| [`../USAGE.md`](../USAGE.md) | **使用说明**(写定义的人 / Agent 读这本):编程模型一页纸 · 最小可运行例子 · 五段逐段怎么写 · 扩展怎么写 · 覆盖/批量/台账 · 证据怎么读 · 常见错误表 · 完整例子 —— **每个例子都指向一个真实的验收用例 id**;**"遇到新场景先问外部那部分是什么"**写进 §1.6 | 写定义的人 / Agent | 现行(M2-D 新增) |
| [`cleanup-rust-only.md`](./cleanup-rust-only.md) | **纯 Rust 化(M2-C)的设计说明**:为什么删 Python · 怎么删(删之前**必须先做的三件事**:快照层替代差分对拍 · 白盒移植到 Rust · 生成器移植到 Rust)→ **九步执行**(每步一道闸门;分 M2-C1「加网」/ M2-C2「删实现」两个里程碑)→ 删完之后**验证能力的变化**(诚实表)→ 明确不做 → 风险与对策 → 文档回填清单 | 实现者 / 复核者 | 现行 |
| [`design-notes.md`](./design-notes.md) | **第 1 轮**的设计推演过程(P0→P4) | 追溯者 | 现行 |
| [`decision-table.md`](./decision-table.md) | **第 1 轮**的骨架答案 S1–S14 + 修订 A1–A16(**§2.2 已追加 A17–A23**) | 追溯者 / 实现者 | 现行 |
| [`scenario-matrix.md`](./scenario-matrix.md) | **第 1 轮** 38 条场景的四行裁决 | 追溯者 | 现行 |
| [`glossary.md`](./glossary.md) | **第 1 轮**的术语表(含被排除的词) | 所有人 | 现行 |
| [`round2/design-notes.md`](./round2/design-notes.md) | **第 2 轮**(N 组压测)的推演过程(P0→P4) | 追溯者 | 现行 |
| [`round2/decision-table.md`](./round2/decision-table.md) | **第 2 轮**的骨架答案 S15–S21 + 修订 A17–A23 + 被推翻的旧决策 | 追溯者 / 实现者 | 现行 |
| [`round2/scenario-matrix.md`](./round2/scenario-matrix.md) | **第 2 轮** N-1…N-5 的四行裁决 + 旧能力需求 41 条一行裁决 | 追溯者 | 现行 |
| [`round2/glossary.md`](./round2/glossary.md) | **第 2 轮**新增/改动的词 | 所有人 | 现行 |
| [`selfcheck.py`](./selfcheck.py) | **内部一致性自动核对**:矩阵四行 · 分布门槛 · 修订无孤儿 · 四槽固定 · 禁用词 · SP/ADR 编号连续 · 链接无断裂 · 手册与规格的覆盖 · **M1 实现在位**(文档 + 内核模块 + 测试)· **M1-R 实现在位**(验收套件 + Rust 内核 + C ABI 头 + 对照表)· **M2 实现在位**(批量台账文档 + 台账探针 + 覆盖 + 用例数) | 所有人 | 现行 |

> ⚠ **第 1 轮的四件不能移动位置** —— ADR-0035/0036/0037 的正文直接链到它们,而 **ADR 正文不可变**。

## 3. 事实的唯一真源(防漂移)

> 同一个数字在多处出现是**正常**的(不同读者看不同地方);但**它必须有一个出处**。下面这张表规定"以谁为准",其余地方只做引用。

| 事实 | 以谁为准 | 其它地方怎么写 |
|---|---|---|
| 场景条数与逐条裁决 | [`round2/scenario-matrix.md`](./round2/scenario-matrix.md) + [`scenario-matrix.md`](./scenario-matrix.md) | 只引数字,并注明"共 43 条" |
| 每个场景的机制/产出/薄弱处 | 上面两个矩阵 | handbook 只做**归纳与代价提炼** |
| 骨架答案(S1–S21) | [`decision-table.md`](./decision-table.md) + [`round2/decision-table.md`](./round2/decision-table.md) | handbook/anatomy 只引用编号 |
| 修订 A1–A23 | 同上(§2 / §2.2) | 其它地方引编号 |
| 未决清单 | [`round2/design-notes.md`](./round2/design-notes.md) P4.5 | overview §14.2/14.3 标状态 |
| 需求编号(SP-*, C-*) | [`../REQUIREMENTS.md`](../REQUIREMENTS.md) | 其它地方引编号 |
| 机制归属(归五件事) | [`round2/design-notes.md`](./round2/design-notes.md) P4.3 | anatomy §8 只做对照 |
| "明确不支持"的三条 | [ADR-0035](../adr/0035-empty-space-runtime.md) §5 + [`decision-table.md`](./decision-table.md) §3 | handbook §6 展开讲 |
| 实现期不变量(16 条) | [`implementation-spec.md`](./implementation-spec.md) §5 | anatomy §10 只补"实现期选择" |
| 里程碑与证伪清单 | [`implementation-plan.md`](./implementation-plan.md) | spec/anatomy 只引用 |

### 3.0 中心—投影模式的工具(ADR-0050)

| 工具 | 干什么 |
|---|---|
| [`tools/init_center.py`](../../tools/init_center.py) | **接入口子**:一条命令生成中心登记 / 投影登记 / 来源表骨架;`--scan` 自动把产物里的数值变成带落点的登记;`--self-test` 自测 |
| [`tools/check_projections.py`](../../tools/check_projections.py) | **执法机检**:9 条判据(覆盖性 / 一致性 / 单源性 / 单向性 / 判定隔离 / 格式 / 文件存在 / 非空 / **落点接地**) |
| [`tools/check_center_provenance.py`](../../tools/check_center_provenance.py) | **出处真实性机检**:`envelope` 真读信封核对 · `solver` 真跑命令核对产物哈希(`--recompute`)· `product` 核对产物文件哈希 |
| [`tools/migrate_to_center.py`](../../tools/migrate_to_center.py) | **迁移清单生成器**:扫描应用 ⇒ 输出 M2/M3/M4 三段可勾选清单(参数副本 / 候选产物 / 对账式断言)+ 一条接入口子命令 |
| [`tools/check_single_source.py`](../../tools/check_single_source.py) | **「唯一一份」机检**:顶层不得分叉 · 框架重构本体必须在 git 里 · 共享子树逐文件一致 |
| [`tools/cad_geom.py`](../../tools/cad_geom.py) | **几何落点读取器**(零第三方依赖):DXF / STL 读取 + `resolve(locator, path)` —— 判据 9 判几何产物时用的就是它 |
| [`tools/cad_summary.py`](../../tools/cad_summary.py) | **CAD 摘要生成/自校**:把每个 CAD 产物抽成「值 + 几何落点」(`simspace-cad-summary/1.0`);`--verify` 逐条回产物重取,证明摘要与产物是同一个数 |

### 3.1 跨文件数字口径(唯一出处 · **机检守着** · ADR-0050)

> ★ **同一个数字出现在多处是正常的(不同读者看不同地方),但它必须有一个出处。**
> 这张表就是**跨文件数字的唯一出处**;`docs/design/selfcheck.py` 会**逐项核对下面的值与实测一致**
> ⇒ 任何人改了真实数量而忘了改表,自检就红。
> (其它地方若写了自己的版本 ⇒ 以本表为准,或明确标注"某轮当时口径"。)

| 事实 | **当前值** | 怎么量 |
|---|---|---|
| 验收用例数 | **144** | `ls conformance/cases/*.json \| wc -l` |
| 源码 `#[test]` 点 | **38** | `grep -rn "#\[test\]" kernel-rs/src --include="*.rs" \| wc -l` |
| 表达力矩阵主表 | **49 行 · A 27 · B 22 · C 0** | 数 `expression-matrix.md` §1 主表的行与档列 |
| 案例矩阵条数 | **38** | `docs/design/scenario-matrix.md`(自检已核) |
| 资产清单条目 | **41** | `apps/laser-engraver/assets/manifest.json` |
| 渲染质量机检 | **(见 `tools/check_render_quality.sh` 末行)** | `bash tools/check_render_quality.sh` |

> ★ **本文档的编号 0050 之后**:新的架构决策一律先落 ADR(正文不可变),再回写本表与相关文档;
> 任何"跨文件数字"都必须在本表里有出处 —— 这是 ADR-0050 的 **CP-1(单源)** 与 **CP-3(完备)** 对**框架自己**的要求。

## 4. 四篇"人话/施工"文档的边界(别互相抄)

| 文档 | 只回答 | 明确不回答 |
|---|---|---|
| **overview** | 系统是什么 · 完成了多少 · **人要拍板什么** | 不逐条列场景;不写算法 |
| **handbook** | **每个场景**怎么跑 · 支持什么/不支持什么/还没讨论什么 | 不写字段与算法;不写"怎么推出来的" |
| **implementation-plan** | 能不能开工 · **先做什么** · 怎么验收 | 不写数据结构与算法细节 |
| **WALKTHROUGH** | **怎么造一个东西**(为什么这样切 · 怎么拼 · 边界在哪)· **全部用例逐条索引** | 不写字段清单(那是 USAGE)· 不写场景裁决(那是 handbook) |
| **implementation-spec** | **效果 → 算法**(步骤/不变量/复杂度/失败模式) | 不写空间的表示与范围(那是 anatomy) |
| **system-anatomy** | **表示 → 范围 → 限制 → 接口**(空间的容器、定义的字段、各层怎么存) | 不写算法步骤与效果清单 |

> **若两篇冲突**:以**更具体的那一篇**为准(例:字段以 anatomy 为准,算法步骤以 spec 为准),并在较泛的那篇加一句"详见 X"。

## 5. 改动规则

| # | 规则 |
|---|---|
| 1 | **新增设计文档 ⇒ 在本表 §2 登记**(否则 `selfcheck.py` 报 FAIL) |
| 2 | 改结论 ⇒ **新 ADR**(正文不可变)+ 旧 ADR 改状态行;**不要**直接改旧 ADR 正文 |
| 3 | 改需求/场景 ⇒ 改 `REQUIREMENTS.md` / `CASES.md`(**末尾追加**,不改既有章节) |
| 4 | 改实现 ⇒ 同步回 [`implementation-plan.md`](./implementation-plan.md) §9 进度表 + `system-anatomy.md` 的"实现期选择"状态 |
| 5 | 每次改完跑 `python3 docs/design/selfcheck.py`(全绿才算完) |
