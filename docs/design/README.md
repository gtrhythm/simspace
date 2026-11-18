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
| [`../WALKTHROUGH.md`](../WALKTHROUGH.md) | **走查手册**(会建模的人读这本):**怎么造一个东西** —— 第一性 → 词汇(你的说法 → 系统的类)→ **对外接口全集** → 五段怎么写 → 行为(外部程序)怎么定义与接入 → **两个主线场景走到底**(拼接装配件 · 散热器 + 风扇 —— 这条主线**三变体**:细:流场 / 粗:整体抽象 / **变体三:非局部**)→ 框架在判断里做了什么 → **能力与边界总表**(按"你想做的事"排)→ 怎么扩展 → **全部 116 条用例逐条索引** → 诚实表 —— **每个例子都指向一条真用例**;每条能力断言带**状态标记** | 会建模的人 | 现行(走查手册轮新增 · 非局部落成轮加了第三变体) |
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
