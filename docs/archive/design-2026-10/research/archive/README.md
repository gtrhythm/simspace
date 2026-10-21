# 统一过期目录:研究文档(Archive · Research)

> **这里放"整体作废"的调研/论证文档。** 目的不是删掉,而是让"哪份是现在的"一眼可辨。
> **规则**:
> 1. 归档 = **整体作废**,但**论证过程仍然有效**(它是被取代决策的上下文);
> 2. **ADR 永不归档** —— 决策记录的价值在"当时为什么这么选"(`docs/adr/README.md`);
>    ADR 被推翻时只改"状态"为 `Superseded by NNNN`,**正文不动**;
> 3. **只被部分作废的文档留在原位**(例如 `expressiveness/cases.md`:判据作废、27 案例有效),
>    只在文首挂作废横幅 —— 因为它还是新基座的**验收清单**;
> 4. **可跑证据永不归档**(`docs/research/verification/`):证据是回归基线的载体;
> 5. 归档文件的**旧路径留指路桩**,保证所有引用(包括不可变 ADR 里的引用)不失效。

## 索引

| 文件 | 原路径 | 什么时候、为什么作废 | 哪部分仍然有效 |
|---|---|---|---|
| [`criterion-dec-2026-10.md`](./criterion-dec-2026-10.md) | `docs/research/expressiveness/criterion.md` | 2026-10-21。DEC 六判据("给图灵完备找一个可判定的替身")的前提被 [ADR-0031](../../adr/0031-turing-complete-substrate.md) 推翻 —— 正确的问题是"**把方案推翻,重做一个真的图灵完备的方案**" | ①论证过程本身(为什么"绕开 TC"是错问题)②幸存的三条结论:**沉默禁令 / provenance 必备 / 逐关系可观测量**③§4 "哪些能靠案例证明、哪些只能靠维护"的区分 |

> 指路桩:[`../expressiveness/criterion.md`](../expressiveness/criterion.md) 保留原文位置(内容已迁至本目录)。

## 不在归档里、但已被取代的部分(留在原位 + 文首横幅)

| 文件 | 状态 | 处置 |
|---|---|---|
| `docs/research/expressiveness/cases.md` | **案例有效 / 判据作废** | 留原位。27 案例 + 9 缺陷(C2-B1…B9)+ 5 体检指标(M1…M5)= 新基座的**验收清单**(ADR-0031 `evidence.md` §4) |
| `docs/research/expressiveness/gap-roadmap.md` | 有效 | 留原位。缺口台账与 `docs/DESIGN.md` §24 的 G1–G12 合并去重 |
| `docs/research/design-delta/*.md` | **部分条目被取代** | 留原位。文首已挂对照:A3(零件库)、A7(律)大部分被程序基座取代 ⇒ 见 `docs/research/turing-complete/migration.md` §3.2 |
| `docs/research/survey-2026-10-similar-systems.md` | 有效 | 留原位(外部对照,§6.7 的"未能核实"条目要继续保留) |
| `docs/adr/0030-decidable-evidence-closure.md` | **Superseded by 0031** | **不归档**:ADR 正文不可变,只改状态行 |
| `docs/adr/0002` / `0011`(部分) | **Superseded by 0031** | 同上 |
