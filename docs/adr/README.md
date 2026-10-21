# ADR —— 架构决策记录

> **一条决策一篇,编号递增,正文不可变。**
> 要推翻旧决策:写一篇新的,并把旧的"状态"改成 `Superseded by NNNN`,**不要删改旧正文**。
> 理由:决策的**上下文**比结论更值钱——半年后你要知道的是"当时为什么这么选",不是"现在选了什么"。

## 格式

```markdown
# NNNN. 决策标题

- 状态:Proposed | Accepted | Superseded by NNNN | Deprecated
- 日期:YYYY-MM-DD
- 相关:ADR-XXXX, docs/DESIGN.md §N

## 背景
(当时面临什么约束/问题——写事实,不写结论)

## 决策
(选了什么。一句话 + 必要时展开)

## 后果
(得到什么 / 付出什么 / 以后要小心什么)

## 备选
(考虑过但没选的,以及为什么——这一节是 ADR 最有价值的部分)
```

> **编号预留**:0017–0028 留给后续 session(design-delta 提出的建议编号),
> 在对应 ADR 真正写出来之前**不建占位文件**,以免索引指向空链接。

## 索引

| # | 标题 | 状态 | 日期 |
|---|---|---|---|
| [0001](./0001-three-tier-verification.md) | 三层验证是唯一的"编译期"通道 | Accepted | 2026-10-20 |
| [0002](./0002-no-new-relation-types.md) | 不变量:加场景不加关系类型 | Accepted | 2026-10-20 |
| [0003](./0003-evidence-carrying-certificate.md) | 证书三要素:见证点 / 证据 / 归因 | Accepted | 2026-10-20 |
| [0004](./0004-goal-directed-selection.md) | 目标导向实现选择 + 动态性传播 | Accepted | 2026-10-20 |
| [0005](./0005-kinematic-vs-dynamic.md) | 可达性用运动学档,不用动力学档 | Accepted | 2026-10-20 |
| [0006](./0006-block-solve-and-gain-calibration.md) | 链式约束用块求解;增益按惯量自动标定 | Accepted | 2026-10-20 |
| [0007](./0007-regression-baseline.md) | 回归基线必须钉住"预期失败" | Accepted | 2026-10-20 |
| [0008](./0008-saturation-diagnostic.md) | 饱和(触顶)诊断不得抹除 | Accepted | 2026-10-20 |
| [0009](./0009-docs-and-prompts-split.md) | 文档分两组:prompts/ 与 docs/ | Accepted | 2026-10-20 |
| [0010](./0010-standalone-git-repo.md) | 工程独立成 git 仓库 + 分支/标签规约 | Accepted | 2026-10-20 |
| [0011](./0011-vocabulary-library-linker.md) | 词汇/库/链接器三分 + 分区共仿真 | Accepted | 2026-10-20 |
| [0012](./0012-primitives-and-laws.md) | 基元层(状态/作用/账本)与定律层;退化的处理 | Accepted | 2026-10-20 |
| [0013](./0013-open-state-and-laws.md) | 开放状态通道 + 律是一等公民(空间的第一性原理) | Accepted | 2026-10-20 |
| [0014](./0014-reproducibility-vs-evidence.md) | 可复现性 vs 证据:证书必须带不确定性 | Accepted | 2026-10-20 |
| [0015](./0015-judgment-function-first-class.md) | 判定函数是一等公民(Agent 全程 coding + 自验) | Accepted | 2026-10-20 |
| [0016](./0016-certificate-alignment.md) | 证书对齐 NASA-STD-7009B + GSN + 运行时合同;承认保真度无标尺 | Accepted | 2026-10-20 |
| [0029](./0029-ir-field-naming-arbitration.md) | IR 顶层段的字段级裁决(两份规格并存时的唯一真源) | Accepted | 2026-10-20 |
| [0030](./0030-decidable-evidence-closure.md) | "图灵完备"的替身 = 可判定证据闭包(DEC)六判据 | **Superseded by 0031** | 2026-10-21 |
| [0031](./0031-turing-complete-substrate.md) | 模型 = 程序:重做成图灵完备;信任从"语言封闭"换成"证据分档" | Accepted | 2026-10-21 |
| [0032](./0032-case-battery-verdict.md) | 对 ADR-0031 的压测裁决:架构保留,补 11 条规格(证据/声明/粒度/失败) | Accepted | 2026-10-21 |
