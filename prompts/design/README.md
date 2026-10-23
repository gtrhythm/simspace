# prompts/design —— 活提示词(实现)

> **一个 session 做完一次完整的推演。**
> 设计轮的输入是**第一性定义 + 场景清单 + 需求口径**,产出是**一份设计方案 + 一条 ADR**。
> 实现轮的输入是**三篇施工文档**,产出是**能跑、能被证伪的代码 + 落档的进度**。
>
> ⚠ **当前待投喂的提示词**:[`capability-and-manual.md`](./capability-and-manual.md) ——
> **能力对账 + 表达力用例 + 编程模型手册**(并行之前的准备轮):
> ①**框架到底符不符合设计预期**(逐条对账 —— 表达力矩阵,43 条主案例逐条判"能不能表达");
> ②**用更多例子看表达能力与效果**(能表达的写成用例 ⇒ ≥ 8 条正向用例);
> ③**给整个框架一份使用说明**(`docs/USAGE.md` —— 让人看清"现在这是一个什么样的编程模型")。
> ⇒ 这轮的产出同时是 **M3 切分器的验收底座**(并行要在这些用例上证明"切分前后输出不变")。
> —— 刚消费掉的那份是[`cleanup-rust-only.md`](./cleanup-rust-only.md) ——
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

| 文件 | 是什么 | 状态 |
|---|---|---|
| [`capability-and-manual.md`](./capability-and-manual.md) | ★ **能力对账 + 表达力用例 + 编程模型手册**:T0 三个落地决定(表达力的判据 · "完善"的边界 · 手册的读者与形态)→ T1 **表达力矩阵**(A–I 43 + N 组 5 = 48 行;附录按机制簇)→ T2 **补缺口**(⚠️ 逐条;扫到设计空白 ⇒ 记 ADR 候选,不硬做)→ T3 **正向用例**(≥ 8 条;表达力的证明 + 回归基线)→ T4 **使用说明**(`docs/USAGE.md` 八节)→ T5 收口(**给出并行就绪结论**) | ⬜ **待投喂** |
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
