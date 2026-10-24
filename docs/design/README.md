# docs/design —— 设计文档地图

> **一句话**:这里装的是**推论**(真源在 `docs/SPACE.md` + `docs/REQUIREMENTS.md` + `docs/CASES.md`)。
> **本表是设计文档的登记表**:新增文档必须在这里登记,`selfcheck.py` 会核对(漏登记 ⇒ 报 FAIL)。

---

## 1. 按读者选文档

| 你是谁 | 读哪几篇(按顺序) |
|---|---|
| **想搞懂这系统** | [`overview.md`](./overview.md)(总览)→ [`handbook.md`](./handbook.md)(场景手册) |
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
| [`expression-matrix.md`](./expression-matrix.md) | **表达力矩阵 = 词汇够不够用的实测**(M2-D 的枢纽):CASES.md 的 **43 条主案例 + N 组 5 条 = 48 行**逐条写**配方**(框架这边用什么 + 外部那部分是什么)⇒ 分三档:**A 词汇够用**(写成用例)· **B 归外部**(写清边界)· **C 词汇真缺一块**(过**三道闸**才写 ADR 候选 —— "加一个说法",不是"加一个功能");⇒ **不是功能愿望清单**,是"框架要不要动"的判据;**同时是 M3 切分器的验收集** | 实现者 / 复核者 | 现行(配方与档位为**起点**,待逐条核实) |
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
