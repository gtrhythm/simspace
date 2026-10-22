# archive —— 上一轮的设计(全部归档)

> **这里的东西不参与下一轮推演。**
> 它们被保留,是因为**决策的上下文比结论更值钱**(ADR-0009):半年后你要知道的是"当时为什么这么选",
> 以及"哪些坑已经踩过了",不是"现在选了什么"。
>
> **全部在 git 里**(`git log -- docs/archive/`),确认无用后可整体删除:
> `git rm -r docs/archive prompts/archive` —— 删了也不丢(历史仍在)。

## 目录

| 路径 | 是什么 | 状态 |
|---|---|---|
| `design-2026-10/DESIGN.md` | v1 目标设计全文(§0–§27)+ 第四部分(TC 重设计)+ 第五部分(压测裁决) | 归档 |
| `design-2026-10/adr/` | 22 条 ADR(0001–0032) | 归档(**正文不可变**:这是决策史,不是可改的设计) |
| `design-2026-10/BASELINE.md` | **当前实现**的行为契约与缺口台账 | 归档(实现已归档待删) |
| `design-2026-10/ARCHITECTURE_v1.md` | v1 提案与缺口表 | 归档 |
| `design-2026-10/research/turing-complete/` | C2′ 图灵完备重设计(架构/基座/证据/迁移) | 归档(对应 ADR-0031) |
| `design-2026-10/research/design-discussion/` | 上一轮设计推演纪要(43 案例) | 归档(对应 ADR-0032) |
| `design-2026-10/research/design-delta/` | 28 条设计增量规格 | 归档 |
| `design-2026-10/research/expressiveness/` | C2 表达力论证(判据/27 案例/缺口台账) | 归档(**案例与缺陷清单已提取进 `docs/CASES.md` / `REQUIREMENTS.md`**) |
| `design-2026-10/research/survey-*.md` | 外部系统对标调研 | 归档(**外部现实约束已提取进 `REQUIREMENTS.md` §6**;**外部系统的场景已提取进 `CASES.md` J 组**) |
| `design-2026-10/design-round1/` | **第 1 轮设计讨论的结论**(纪要 · 决策表 · 43 案例矩阵 · 术语表) | 归档 ⛔ **已被 ADR-0034 取代:不要再沿用,不要再重做**;详见 [`../LESSONS.md`](../LESSONS.md) |
| `design-2026-10/research/archive/` | 更早的作废件(DEC 六判据原文) | 归档 |
| `design-2026-10/prompts/` | 一次性工作提示词(A0–A6 / B1–B3 / C1 / C2 / D1 / FINAL) | 归档(对应实现工作) |

## 归档件的复用方式

| 想找什么 | 去哪 |
|---|---|
| 某个需求的**来龙去脉** | `design-2026-10/DESIGN.md` + `design-2026-10/adr/` |
| **已知的坑**(沉默失败、口径矛盾、承诺落空) | `docs/REQUIREMENTS.md` §4/§5(已提取) |
| **外部先例** | `design-2026-10/research/survey-*.md`;结论已提取进 `REQUIREMENTS.md` §6 |
| **27 条物理处境的完整描述** | `design-2026-10/research/expressiveness/cases.md`;索引在 `docs/CASES.md` §2 |
| **可跑证据** | `docs/verification/`(未归档) |
| 某个决策**为什么**被推翻 | `git log -p -- docs/archive/design-2026-10/adr/` |
