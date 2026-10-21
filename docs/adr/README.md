# ADR —— 架构决策记录

> **一条决策一篇,编号递增,正文不可变。**
> 要推翻旧决策:写一篇新的,并把旧的"状态"改成 `Superseded by NNNN`,**不要删改旧正文**。
> 理由:决策的**上下文**比结论更值钱 —— 半年后你要知道的是"当时为什么这么选",不是"现在选了什么"。

## 与归档的关系

| 编号段 | 在哪 | 状态 |
|---|---|---|
| **0001–0032** | [`../archive/design-2026-10/adr/`](../archive/design-2026-10/adr/) | **归档**:属于上一轮的设计,架构部分已被 **0033** 取代。**保留是为了保留决策上下文**;需要查"当时为什么这么选"时:`git log -p -- docs/archive/design-2026-10/adr/` |
| **0033–** | 本目录 | **当前决策序列** |

> 新旧编号**故意连续**:0033 接在 0032 之后,不重排历史。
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
| [0033](./0033-evidence-first-runtime.md) | 模型是程序、证据是四维:面向 Agent 的仿真运行时基座 | Accepted | 2026-10-21 |

> 归档件索引:0001–0032 见 [`../archive/design-2026-10/adr/README.md`](../archive/design-2026-10/adr/README.md)。
