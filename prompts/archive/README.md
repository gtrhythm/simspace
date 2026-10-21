# prompts/archive —— 已消费的提示词

> **这里放"投喂过、使命结束"的提示词。**
> 活提示词只有一个:[`../design/turing-complete-design.md`](../design/turing-complete-design.md)。
>
> **归档判据**:
> - **做过一轮但结论被取代 / 方向错了** ⇒ 归档(防止有人照旧投喂已知错误方向);
> - **对应的工作已经不需要做**(实现已归档待删) ⇒ 归档;
> - **还会再做**(设计讨论)⇒ 留在 `../design/`。
>
> **归档件全部在 git 里**(`git log -- prompts/archive/`),确认无用后可整体删除。

## 索引

| 文件 | 是什么 | 归档原因 | 产出去哪了 |
|---|---|---|---|
| [`C2-expressiveness.md`](./C2-expressiveness.md) | 表达力论证:给"图灵完备"找一个可判定的替身 | **方向错了**(DEC 六判据的前提被推翻:正确的问题是"把方案推翻,重做真的 TC 方案") | 27 案例 / 9 缺陷 / 5 指标 → 已提取进 [`../../docs/CASES.md`](../../docs/CASES.md) 与 [`../../docs/REQUIREMENTS.md`](../../docs/REQUIREMENTS.md) |
| [`A0-baseline.md`](./A0-baseline.md) | A0 基线固化:回归测试 + 修已知问题 | 对应的实现已归档待删 | `kernel/tests/`(60 用例)· 行为契约(已归档 `docs/archive/design-2026-10/BASELINE.md`) |
| [`A1-ruleset.md`](./A1-ruleset.md) | RuleSet:可自定义的规则集 | 实现待删 | 同上 |
| [`A2-containment.md`](./A2-containment.md) | Containment:装配树 + 局部坐标栈 | 实现待删 | 同上 |
| [`A3-fragment.md`](./A3-fragment.md) | Fragment:可实例化零件库 | 实现待删;且该机制在新基座里被"程序"取代 | — |
| [`A4-views.md`](./A4-views.md) | 结构视图:聚合/展开 | 实现待删 | — |
| [`A5-parallel.md`](./A5-parallel.md) | 并行 L-1:冲突图 + 着色 Jacobi | 实现待删 | — |
| [`A6-co-simulation.md`](./A6-co-simulation.md) | 分区共仿真 | 实现待删 | — |
| [`FINAL-rl-batch.md`](./FINAL-rl-batch.md) | 规整化 + 批量 + GPU + RL 对接 | 实现待删 | — |
| [`B1-rl-interface.md`](./B1-rl-interface.md) | RL 适配层 | 实现待删;且伴随梯度路线未决(U6) | — |
| [`B2-bench.md`](./B2-bench.md) | 性能基准与回归套件 | 实现待删 | — |
| [`B3-solver-abi.md`](./B3-solver-abi.md) | 求解器 ABI + 场景数据契约 | 实现待删 | — |
| [`C1-reduction.md`](./C1-reduction.md) | 降阶误差界与聚合等效规则 | 实现待删;误差界问题未决(U4) | — |
| [`D1-audit.md`](./D1-audit.md) | 文档一致性审校 | 文档体系已重构(本轮),需求重审 | — |
