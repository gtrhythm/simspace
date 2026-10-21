# 统一过期目录:提示词(Archive · Prompts)

> **这里放"已经消费完、且结论已被取代"的提示词。**
> `prompts/` 的其它文件是**待办**:照着做,产出落到 `docs/`。
> 提示词是一次性的:投喂完、结论落地后,它的使命就结束了 ⇒ 归档(而不是留在原地让人重复投喂)。

## 索引

| 文件 | 原路径 | 什么时候、为什么作废 | 产出去哪了 |
|---|---|---|---|
| [`C2-expressiveness.md`](./C2-expressiveness.md) | `prompts/C2-expressiveness.md` | 2026-10-21。**前提错了**:它要"给图灵完备找一个可判定的替身",而 [ADR-0031](../../docs/adr/0031-turing-complete-substrate.md) 判定那是**错的问题** —— 正确的问题是"把方案推翻,重做一个真的图灵完备的方案" | 27 案例 / 9 缺陷 / 5 体检指标 ⇒ `docs/research/expressiveness/`(**仍是新基座的验收清单**);DEC 判据本身 ⇒ [`docs/research/archive/criterion-dec-2026-10.md`](../../docs/research/archive/criterion-dec-2026-10.md) |

## 已消费但不归档的提示词

| 提示词 | 消费情况 | 产出 |
|---|---|---|
| `prompts/design/turing-complete-design.md` | ✅ 2026-10-21 已跑完一轮(口径经修订:补丁 A–E) | `docs/research/design-discussion/turing-design-notes.md` + [ADR-0032](../../docs/adr/0032-case-battery-verdict.md)。**提示词本身留着**:它还有下一轮(压更难的案例)的用途 |
| `prompts/A0-baseline.md` | ✅ v0.1.0 | `kernel/tests/` + `docs/BASELINE.md` |
| `prompts/C2-expressiveness.md` | ✅ v0.1.1(方向已作废) | 见上表 ⇒ **归档** |

> 归档判据:**结论已被取代且不会再照做** ⇒ 归档;**做过一轮但还会再做** ⇒ 留在原位。
