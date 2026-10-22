# prompts/design —— 活提示词(设计讨论)

> **一个 session 做完一次完整的设计推演。**
> 输入是**第一性定义 + 场景清单 + 需求口径**,产出是一份设计方案 + 一条 ADR。
>
> ⚠ **当前待投喂的提示词**:[`implementation-m1.md`](./implementation-m1.md) —— **第一次实现(M1 竖切)**。
> 上一轮的两个设计提示词都已消费并归档到 [`../archive/`](../archive/README.md))。
> 下一轮(O 组:检查层 / 量纲 / 承诺对账 / 过拟合可见性)的设计提示词**待写** —— 写的时候:
> **输入是 [`../../docs/design/`](../../docs/design/)(现有设计)+ [`../../docs/CASES.md`](../../docs/CASES.md) §9(N 组已压完)+ 未决 3 条**,
> **不要重开** [`../../docs/LESSONS.md`](../../docs/LESSONS.md) §6 的 8 个议题。

## 活提示词

| 文件 | 是什么 | 状态 |
|---|---|---|
| [`implementation-m1.md`](./implementation-m1.md) | ★ **实现 M1 竖切**:输入 = 三篇施工文档(路线 · 规格 · 解剖)→ T0 三个决定 → T1 主链(T1.1–T1.9)→ T2 竖切场景(M-1 20 个面)→ T3 **证伪测试** → T4 收口(回填进度 · ADR-0040 · 基线) | ✅ 可投喂 |

## 已消费的提示词(在归档里)

| 文件 | 是什么 | 状态 | 产出 |
|---|---|---|---|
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
