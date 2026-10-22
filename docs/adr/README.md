# ADR —— 架构决策记录

> **一条决策一篇,编号递增,正文不可变。**
> 要推翻旧决策:写一篇新的,并把旧的"状态"改成 `Superseded by NNNN`,**不要删改旧正文**。
> 理由:决策的**上下文**比结论更值钱 —— 半年后你要知道的是"当时为什么这么选",不是"现在选了什么"。

## 与归档的关系

| 编号段 | 在哪 | 状态 |
|---|---|---|
| **0001–0032** | [`../archive/design-2026-10/adr/`](../archive/design-2026-10/adr/) | **归档**:上一轮的设计,已被 **0033 → 0034** 取代。**保留是为了保留决策上下文**;需要查"当时为什么这么选"时:`git log -p -- docs/archive/design-2026-10/adr/` |
| **0033** | 本目录 | **Superseded by 0034**:它是"模型=程序 / 证据四维"路线的最后一版结论,**不要再沿用**(见 [`../LESSONS.md`](../LESSONS.md)) |
| **0033–** | 本目录 | **当前决策序列** |

> 新旧编号**故意连续**:0033 接在 0032 之后,0034 接在 0033 之后,不重排历史。
> 旧的 ADR 索引与规约在归档件里[`../archive/design-2026-10/adr/README.md`](../archive/design-2026-10/adr/README.md)。

## 格式

```markdown
# NNNN. 决策标题

- 状态:Proposed | Accepted | Superseded by NNNN | Deprecated
- 日期:YYYY-MM-DD
- 相关:ADR-XXXX, docs/REQUIREMENTS.md 的需求编号, docs/CASES.md 的案例编号

## 背景
(当时面临什么约束/问题 —— 写事实,不写结论)

## 决策
(选了什么。一句话 + 必要时展开)

## 后果
(得到什么 / 付出什么 / 以后要小心什么)

## 备选
(考虑过但没选的,以及为什么 —— 这一节是 ADR 最有价值的部分)
```

## 索引

| # | 标题 | 状态 | 日期 |
|---|---|---|---|
| [0033](./0033-evidence-first-runtime.md) | 模型是程序、证据是四维:面向 Agent 的仿真运行时基座 | **Superseded by 0034** | 2026-10-21 |
| [0034](./0034-space-and-extensibility.md) | 空间观:系统 = 三维空间 + 时间演化 + 扩展性(取代"模型=程序 / 证据分档"路线) | Accepted | 2026-10-21 |
| [0035](./0035-empty-space-runtime.md) | 空的空间:成员/函数/判据的运行时骨架,与证据化判定在空间观里的形态(**细化** 0034) | Accepted | 2026-10-22 |
| [0036](./0036-parallel-management-positioning.md) | 并行管理的定位:环境是对所有行为的同步与编排(**细化** 0035 的未决 U-6) | Accepted | 2026-10-22 |
| [0037](./0037-atoms-and-aggregation.md) | 原子在系统侧、聚合在调用方侧:逐对象判定与扩展的两个调用时机(**细化** 0035) | Accepted | 2026-10-22 |
| [0038](./0038-no-locks-no-data-races.md) | 为什么不需要锁:读写集切分已消除空间内竞争(修正 0036 备选段的理由) | Accepted | 2026-10-22 |

> 归档件索引:0001–0032 见 [`../archive/design-2026-10/adr/README.md`](../archive/design-2026-10/adr/README.md)。
