# prompts/design —— 活提示词(实现)

> **一个 session 做完一次完整的推演。**
> 设计轮的输入是**第一性定义 + 场景清单 + 需求口径**,产出是**一份设计方案 + 一条 ADR**。
> 实现轮的输入是**三篇施工文档**,产出是**能跑、能被证伪的代码 + 落档的进度**。
>
> ✅ **刚消费完的提示词**:[`nonlocal-neighbor-relation.md`](./nonlocal-neighbor-relation.md) ——
> **非局部落成:把 B-5 的"配方①"变成真用例(主线 B 的第三变体)**(2026-10-25 完成):①**主线场景可运行化**:三块邻座散热芯 + **装载期落成的邻居关系对** ⇒ 邻座互热 ⇒ 逐对留历史、逐对判(新夹具 `conf.cross_heat` + 新定义 + 新用例 + 快照;**1 夹具 + 1 用例**,都在上限内);
> ②**诚实收口**:手册 §8 从"两变体"变"**三变体**";B-5 的**配方① 从【配方】升级为【已实现】**;**配方② 仍留在【配方】档**(它把并行度压到 1 ⇒ 是 **M3 的考题**,本轮不收);
> ③**机检**:新夹具规格与实现同名 · 新用例存在 · 手册 §8 出现变体三 · 两条变通的标注都还在。
> 施工底座:[`../../docs/WALKTHROUGH.md`](../../docs/WALKTHROUGH.md)(§6.5 / §8 / §13)· [`../../docs/USAGE.md`](../../docs/USAGE.md) §8「非局部怎么办」· [`../../docs/design/expression-matrix.md`](../../docs/design/expression-matrix.md) §1 **B-5 行(行 9)** · [`../../conformance/fixtures.md`](../../conformance/fixtures.md)(夹具规格 = 规格的一部分)。
> **产出**:手册 §8.6(变体三整节)· 套件 **115 → 116 个用例** + 快照人工评审 · 新登记 **1 个夹具**(`conf.cross_heat`)· 自检 **290 → 296 项**。
> ⚠ **三条记账**(`core_temp` 是属性 ⇒ **钉不进状态记录** · "延迟一步"**未被本用例证明** · 配方② **仍为配方**)—— 逐条清单见手册 §13.4。
> —— 刚消费掉的是 [`walkthrough.md`](./walkthrough.md)(**走查手册**,2026-10-24 完成):
> **走查手册:把"怎么造一个东西"讲透**(主线场景 + 全部用例展开):
> ①**主线场景可运行化**:拼接装配件(吻合/预紧/接触/摩擦)+ **散热器 + 风扇两粒度**
> (细:风扇结构 + 流场 / 粗:风扇整体 + 抽象风道)⇒ 新夹具 + 新用例 + 快照(例子**必须是跑过的**);
> ②**`docs/WALKTHROUGH.md`** 13 节:设计逻辑 → 词汇对照表(你的说法 → 系统的类)→ 对外接口全集 →
> 五段怎么写 → 行为(函数)怎么定义与接入 → **两个主线走到底** → 框架在判断里做了什么 →
> 能力与边界总表 → 怎么扩展 → **112+N 条用例逐条索引** → 诚实表;
> ③**机检**:每条用例 id 都被引用(覆盖率 100%)· 反向引用合法 · 能力状态标记(`【已实现】`/`【归外部】`/
> `【需 M3】`/`【不支持】`/`【配方】`)在位。
> 施工底座:[`../../docs/design/expression-matrix.md`](../../docs/design/expression-matrix.md)
> (48 条配方与档位)· [`../../docs/USAGE.md`](../../docs/USAGE.md)(语法参考 + §8"非局部怎么办")·
> [`../../conformance/fixtures.md`](../../conformance/fixtures.md)(夹具规格 = 规格的一部分)。
> **产出**:[`../../docs/WALKTHROUGH.md`](../../docs/WALKTHROUGH.md)(13 节)· 套件 **112 → 115 个用例** + 快照人工评审 ·
> 新登记 **5 个夹具**(风扇曲线 · 风道阻力 · 一维平流 · 抽风力 · **下限判据**)· 自检 **266 → 287 项**。
> ⚠ **两处记账**(夹具 **5** > 提示词上限 4;用例 **3** > 上限 2)= **多出的下限判据**与**主线 B 的两个变体** ⇒
> 理由与逐条清单见手册 §13.4。
> —— 刚消费掉的是[`contract-closure.md`](./contract-closure.md) ——
> **契约收口(M2-E)**(2026-10-24 消费完):把上一轮对账留下的**两条 C 行**从"候选"变成"**落地或降档**":
> ①**数值健全性** —— 扩展写进 NaN 会被静默收下(还可能让信封变成**非法 JSON**)⇒
> 补**一句契约 + 两处诊断**(写侧拦 ⇒ 那次写不生效 + `NON_FINITE_VALUE`;聚合侧兜底 ⇒ 结论**判不了**)
> + **信封永远是合法 JSON**(跑测器**常设**扫描)—— 正式 [ADR-0041](../../docs/adr/0041-numeric-domain-contract.md);
> ②**非局部关系(B-5)** —— **拍板"不给"** ⇒ **降档** + 两条变通的**配方与代价**写进矩阵与手册 §8"非局部怎么办"
> ⇒ **C 行 2 → 0,没有悬案**;套件 **108 → 112 个用例**。
> 施工底座:[`../../docs/design/expression-matrix.md`](../../docs/design/expression-matrix.md) §3(两条 ADR 候选的结论)· §4.3(收口表)· §6(并行就绪结论)。
> —— 再上一轮的是[`capability-and-manual.md`](./capability-and-manual.md) ——
> **能力对账 + 表达力用例 + 编程模型手册**(2026-10-24 消费完):
> **48 条场景逐条写配方并定档(A 24 · B 22 · C 2)** · **5 个场景端到端跑成用例**(套件 100 → **108**)·
> **`docs/USAGE.md` 八节手册** ⇒ **框架一行没改**。
> 产出:[`../../docs/design/expression-matrix.md`](../../docs/design/expression-matrix.md)(矩阵 · 配方 · ADR 候选 · 并行就绪结论)·
> [`../../docs/USAGE.md`](../../docs/USAGE.md)(使用说明)。
> —— 下一轮(再往后)是 **M3 并行**(切分器)。
> 施工底座已经备好:[`../../docs/design/expression-matrix.md`](../../docs/design/expression-matrix.md) §6
> (**并行就绪结论 + 验收用例集**)—— 可以开始,但要带上三条硬约束:
> ① **I-11 / I-12 / I-13 仍未覆盖**(通信点逐量记账 · 同标签同单元 · 跨机本地权威);
> ② **承诺 1 / 7 / 8 只守住前提**(切分器不能拿"现有用例全绿"当证据);
> ③ **C 行 0 条**(M2-E 已收口:F-4 → 正式 ADR-0041;B-5 → **不给** + 配方写进手册)。
> —— 刚消费掉的那份是[`capability-and-manual.md`](./capability-and-manual.md) ——
> **能力对账 + 表达力用例 + 编程模型手册**(2026-10-24 消费完):
> **48 条场景逐条写配方并定档(A 24 · B 22 · C 2)** · **5 个场景端到端跑成用例**(套件 100 → **108**)·
> **`docs/USAGE.md` 八节手册** ⇒ **框架一行没改**。
> 产出:[`../../docs/design/expression-matrix.md`](../../docs/design/expression-matrix.md)(矩阵 · 配方 · ADR 候选 · 并行就绪结论)·
> [`../../docs/USAGE.md`](../../docs/USAGE.md)(使用说明)。
> —— 再上一轮的 [`cleanup-rust-only.md`](./cleanup-rust-only.md) ——
> **纯 Rust 化**(2026-10-23 消费完):把仓库里最后一点 Python 去掉(内核 · 测试 · 夹具 · 适配器 · **跑测器** · **生成器**)
> ⇒ **一个 `.py` 都不留**。⚠ **先补网,再删实现**:删掉差分对拍之前,必须先把
> **逐字段快照 + Rust 白盒测试 + Rust 生成器**补上,否则唯一的第二意见就没了。
> 施工图与产出:[`../../docs/design/cleanup-rust-only.md`](../../docs/design/cleanup-rust-only.md)(九步 · 闸门 · 回填清单)。
> —— 再上一轮的 [`implementation-m2-batch.md`](./implementation-m2-batch.md)(M2 批量台账)**已消费(2026-10-23)**,
> 产出在 [`../../docs/design/implementation-m2.md`](../../docs/design/implementation-m2.md)
> (**参数覆盖在装载期** · **批量运行入口** · **批量台账**(索引不是总判断)· 套件 100 个用例 ·
> 差分对拍逐字段一致 · 每变体固定成本实测)。
> 更上一轮的 [`implementation-r1-rust.md`](./implementation-r1-rust.md)(M1-R)已消费,
> 产出在 [`../../docs/design/implementation-r1.md`](../../docs/design/implementation-r1.md)
> (Rust 内核 + 验收套件 + 差分对拍逐字段一致 + 热路径重做)。
> ⚠ **差分对拍已于 2026-10-23 退役**(Python 参考实现删掉了)⇒ 下一轮(O 组:检查层 / 量纲 / 承诺对账 / 过拟合可见性)的设计提示词**待写** —— 写的时候:
> **输入是 [`../../docs/design/`](../../docs/design/)(现有设计)+ [`../../docs/CASES.md`](../../docs/CASES.md) §9(N 组已压完)+ 未决 3 条**,
> **不要重开** [`../../docs/LESSONS.md`](../../docs/LESSONS.md) §6 的 8 个议题。

## 活提示词

> 📌 **待投喂(下一份)**:[`dynamic-observation-and-l2.md`](./dynamic-observation-and-l2.md) —— **观测侧第二轮**(2026-11-19 写):动态几何(帧跟状态走 · SP-53 / W-7)+ 真实度旋钮(Lambert + 2×2 SSAA · SP-54 / W-8)+ 存储 L2(压缩 + 重排 + shuffle-ready · store-format §5)+ 机检 `--json` 给 CI。
> 前置:第一刀已落成(`cprime_raster` / `frame_pack` / `store_roundtrip` 三个二进制,**C1–C9 全绿**,见 [`../../conformance/store-checks.md`](../../conformance/store-checks.md));真源已先行(`REQUIREMENTS.md` §15.1 的 **SP-53 / SP-54** + `CASES.md` §11 的 **W-7 / W-8**)。

| 文件 | 是什么 | 状态 |
|---|---|---|
| [`observation-frame-packaging.md`](./observation-frame-packaging.md) | ★ **观测侧竖切(训练数据底座第一刀)**:T0 三个落地决定(帧长公式 · 分块边界 · 不可再生元数据清单)→ T1 帧/变长记录的布局约定 → T2 运行时写出路径(**只做便宜写**,观测不改状态)→ T3 分块自包含 + 全局块目录索引 → T4 离线规整/压缩进程(runtime 与存储分离)→ T5 **round-trip 逐字段机检** → T6 收口与回填;十六条完成判据 | 📌 **待投喂(下一份)** —— 内核语义零改动 · 帧与元数据分层(帧可再生 / 元数据不可再生)· schema 随文件走 · **这一轮没做什么**(无真实引擎接入 / 无真遮挡 / 无分布式写 / 无有损压缩白名单) |
| [`nonlocal-neighbor-relation.md`](./nonlocal-neighbor-relation.md) | ★ **非局部落成(B-5 配方① ⇒ 真用例)**:T0 定位(B-5 的洞在"降档是纸上做的" · 配方② 为什么**故意不做**)→ T1 **夹具 → 定义 → 用例 → 快照**(新夹具 `conf.cross_heat` · 新定义 `radiator_neighbor_definition()` · 新用例 `app-radiator-neighbor-heat`;**至多 1 夹具 + 1 用例**)→ T2 **手册 §8 三变体** + 矩阵 B-5 证据列 + selfcheck 新增 5 项 → T3 诚实性 + 人工评审 + 回填;十一条完成判据 | ✅ **已完成(2026-10-25)** | 手册 §8.6(变体三整节)· 套件 **115 → 116 个用例** + 快照人工评审 · 新登记 **1 个夹具**(`conf.cross_heat`)· 矩阵 B-5 行的**证据列**指向新用例(**定档不变**)· 自检 **290 → 296 项** · ⚠ **三条记账**见手册 §13.4 |
| [`walkthrough.md`](./walkthrough.md) | ★ **走查手册**:T0 定位(与 USAGE/handbook 的分工 · 四问写法 · 两个主线当主线)→ T1 **主线场景可运行化**(新夹具 + 新用例 + 快照;≤ 4 夹具 + 2 用例,不许为做例子而改框架)→ T2 **写 `docs/WALKTHROUGH.md`**(13 节骨架)→ T3 **112+N 条用例逐条归位** → T4 诚实性 + 机检 + 回填(12 个文件);十一条完成判据 | ✅ **已完成(2026-10-24)** | [`../../docs/WALKTHROUGH.md`](../../docs/WALKTHROUGH.md)(**13 节走查手册** · 全部 **115 条用例**逐条索引)· 套件 **112 → 115 个用例** + 快照人工评审 · 新登记 **5 个夹具** · 自检 **266 → 287 项** · ⚠ **两处记账**(夹具 5 > 4 · 用例 3 > 2)见手册 §13.4 |
| [`contract-closure.md`](./contract-closure.md) | ★ **契约收口(M2-E)**:T0 三个落地决定(数值域规则写哪一层 / 检测点放哪一步 / 非局部给不给新形态)→ T1 **数值健全性落地**(一句契约 + 两处诊断 + 夹具 + 用例 + 快照)→ T2 **B-5 拍板与落地**(正式 ADR 或降档 + 手册新增一节)→ T3 文档回填 → T4 收口(自检 + 并行就绪结论刷新);十条完成判据 | ✅ **已完成(2026-10-24)** | [`../../docs/adr/0041-numeric-domain-contract.md`](../../docs/adr/0041-numeric-domain-contract.md)(**数值域契约**)· 手册 §8"非局部怎么办"(**B-5 的答案**)· 套件 **108 → 112 个用例** · **C 行 2 → 0** |
| [`capability-and-manual.md`](./capability-and-manual.md) | ★ **能力对账 + 表达力用例 + 编程模型手册**:T0 三个落地决定(表达力的判据 · "完善"的边界 · 手册的读者与形态)→ T1 **表达力矩阵**(A–I 43 + N 组 5 = 48 行;附录按机制簇)→ T2 **补缺口**(⚠️ 逐条;扫到设计空白 ⇒ 记 ADR 候选,不硬做)→ T3 **正向用例**(≥ 8 条;表达力的证明 + 回归基线)→ T4 **使用说明**(`docs/USAGE.md` 八节)→ T5 收口(**给出并行就绪结论**) | ✅ **已完成(2026-10-24)** | [`../../docs/design/expression-matrix.md`](../../docs/design/expression-matrix.md)(**48 行逐条配方 + 定档 A 24 · B 22 · C 2** · 两条 ADR 候选 · **并行就绪结论**)· [`../../docs/USAGE.md`](../../docs/USAGE.md)(**八节使用说明**)· 套件 **100 → 108 个用例** · **框架一行没改**(只加定义构造器与用例) |
| [`cleanup-rust-only.md`](./cleanup-rust-only.md) | ★ **纯 Rust 化**:T0 已拍板的事(crate 新形状 · 跑测器命令行 · 快照格式 · 生成器要求)→ T1 **crate 拆分 + 跑测器搬进 Rust**(匹配语义一字不差)→ T2 **补网**(快照层 · 7 条白盒移植 · 生成器移植)→ T3 **删实现 + 收口** → 十条完成判据 | ✅ 已完成(2026-10-23) |
| [`implementation-m2-batch.md`](./implementation-m2-batch.md) | **实现 M2(批量台账)**:T0 三个落地决定(覆盖怎么写 · 台账长什么样 · 变体要不要一起跑)→ T1 **装载期参数覆盖**(属性只读 · 不改读写集 ⇒ 依赖图可复用 · 覆盖值进出处)→ T2 **批量运行 + 批量台账**(未判到 ≠ 不成立 · 不给总判断)→ T3 用例(≥ 85)→ T4 收口 | ✅ 已完成(2026-10-23) |
| [`implementation-r1-rust.md`](./implementation-r1-rust.md) | **实现 M1-R(Rust 内核竖切)**:T0 三个落地决定(工具链 / C ABI 形状 / 布局)→ T1 **语言中立验收套件**(信封 + 夹具扩展库 + 用例集 + 跑测器,**先做**)→ T2 Rust 内核骨架(SoA · 批处理 C ABI · 编译期谓词 · BVH)→ T3 M-1 在 Rust 上跑通 + **差分对拍** → T4 收口 | ✅ 已完成(2026-10-22) |

## 已消费的提示词(在归档里)

| 文件 | 是什么 | 状态 | 产出 |
|---|---|---|---|
| [`cleanup-rust-only.md`](./cleanup-rust-only.md) | **纯 Rust 化**:T0 已拍板的事(crate 新形状 · 跑测器命令行 · 快照格式 · 生成器要求)→ T1 crate 拆分 + 跑测器搬进 Rust → T2 补网(快照层 · 白盒移植 · 生成器移植)→ T3 删实现 + 收口 | ✅ 已完成(2026-10-23) | [`../../docs/design/cleanup-rust-only.md`](../../docs/design/cleanup-rust-only.md) + **仓库里只剩 Rust**(内核 · 验收套件 · 跑测器 · 用例生成器)· **快照层 100 个快照** · **Rust 单元测试 35 条** · ⚠ **差分对拍退役**(Python 参考实现删掉了)· 旧命令 `--adapter` / `--diff` **明确报错"已移除"** |
| [`implementation-m2-batch.md`](./implementation-m2-batch.md) | **实现 M2(批量台账)**:T0 三个落地决定 → T1 **装载期参数覆盖** → T2 **批量运行 + 批量台账** → T3 用例 → T4 收口 | ✅ 已完成(2026-10-23) | [`../../docs/design/implementation-m2.md`](../../docs/design/implementation-m2.md) + **参数覆盖在装载期**(`params` 的新语义)· **批量台账探针 `ledger`** · 套件 **81 → 100 个用例** · 单元测试 **114 → 135 条**(⚠ 随 Python 实现一起删除)· 差分对拍 **100/100**(⚠ **2026-10-23 起已退役**)· 每变体固定成本实测(≈ 274 µs @ 20 个面) |
| [`implementation-r1-rust.md`](./implementation-r1-rust.md) | **实现 M1-R(Rust 内核竖切)**:T0 三个落地决定(工具链 / C ABI 形状 / 布局)→ T1 **语言中立验收套件**(信封 + 夹具扩展库 + 用例集 + 跑测器,**先做**)→ T2 Rust 内核骨架(SoA · 批处理 C ABI · 编译期谓词 · BVH)→ T3 M-1 在 Rust 上跑通 + **差分对拍** → T4 收口 | ✅ 已完成(2026-10-22) | [`../../docs/design/implementation-r1.md`](../../docs/design/implementation-r1.md) + [`../../kernel-rs/`](../../kernel-rs/)(**正式内核**)· [`../../conformance/`](../../conformance/)(**81 个用例**的验收套件)· 差分对拍逐字段一致(⚠ **2026-10-23 起已退役**)· 热路径重做(每成员每步 ≈ 38 µs ⇒ ≈ 7–13 µs) |
| [`implementation-m1.md`](./implementation-m1.md) | 第 1 次实现:**M1 竖切(Python)** —— T0 三个决定 → T1 主链(T1.1–T1.9)→ T2 竖切场景(M-1 20 个面)→ T3 证伪测试(114 条)→ T4 收口 | ✅ 已完成(2026-10-22) | [`../../docs/design/implementation-m1.md`](../../docs/design/implementation-m1.md) + **Python 内核**(⚠ **2026-10-23 起已删除**;当时**降级为语义参考实现**· **语言被 [ADR-0040](../../docs/adr/0040-rust-core-and-extension-boundary.md) 取代**) |
| [`../archive/n-group-design.md`](../archive/n-group-design.md) | 第 2 轮:以**现有设计**为待重新论证的假设 → 押注清单 → 骨架复核 → **压 N 组五条 + 收 7 条未决** → 扩展机制 → 收口 | ✅ 已完成(2026-10-22) | [`../../docs/design/round2/`](../../docs/design/round2/) + **ADR-0039** |
| [`../archive/space-design.md`](../archive/space-design.md) | 第 1 轮:以 [`../../docs/SPACE.md`](../../docs/SPACE.md)(第一性定义)为出发点 → 澄清 → 骨架 → **压 K/J/A–I** → 扩展 → 收口 | ✅ 已完成(2026-10-22) | [`../../docs/design/`](../../docs/design/) + ADR-0035/0036/0037/0038 |
| [`../archive/turing-complete-design.md`](../archive/turing-complete-design.md) | 更早一轮(旧框架):以需求+案例为输入,压 43 案例 | ⛔ **已作废**(ADR-0033 被 0034 取代) | 旧框架设计 → 已归档到 [`../../docs/archive/design-2026-10/`](../../docs/archive/design-2026-10/) |

## 写新提示词的公共约定(仍然适用)

| # | 约定 |
|---|---|
| 1 | **只做设计推演,不做实现**;结论里不能出现"因为现在是……所以……" |
| 2 | **真源 = `docs/SPACE.md` + `docs/CASES.md` + `docs/REQUIREMENTS.md`**;归档件只作对照,**不自动继承结论** |
| 3 | 每条结论配一个具体反例;每条结论标来源(需求条目号或案例编号) |
| 4 | **不许收在"取决于场景"**;每个问题选一条路并说明代价 |
| 5 | **不许把框架做细**:每加一条机制,先问"这是否给未来每一种场景加了一道适配" |
| 6 | **ADR 正文不可变**:要推翻就写新 ADR,并把旧的"状态"改成 `Superseded by NNNN` |
| 7 | **文档路由**:需求变更 ⇒ 改 `docs/REQUIREMENTS.md`;案例变更 ⇒ 改 `docs/CASES.md`;设计产出 ⇒ `docs/design/`;**既有文档末尾追加,不改既有章节** |
| 8 | 提交:一条分支 `session/<名字>`、一次提交、里程碑 tag;不改历史、不 force push |
| 9 | 验收:`python3 docs/design/selfcheck.py` 全绿;文档链接 0 断链 |
