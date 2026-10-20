# ROADMAP —— 状态看板

> **每个 session 结束前必须更新本文件**(状态、产出、下一跳)。
> 轨道定义见 [`../prompts/README.md`](../prompts/README.md)。

---

## 0. 当前状态

| 项 | 状态 |
|---|---|
| 最近完成 | **A0 基线固化**(v0.1.0,2026-10-20) |
| 下一个 | **A1 RuleSet**(提示词:`prompts/A1-ruleset.md`) |
| 回归基线 | 43 用例 / 6 份快照,本地与容器均全绿 |
| 版本 | v0.1.0 |

---

## 1. 串行主链 A

| 轨道 | 状态 | 产出 | 下一跳 |
|---|---|---|---|
| A0 基线固化 | ✅ v0.1.0 | `kernel/tests/`(43 用例)、`docs/DESIGN.md`、`simspace selftest`、证书 `saturation[]`、`robot_arm_dynamic` 判定(参数问题 → 重整定增益后 2/2 PASS) | A1 |
| A1 RuleSet | ⬜ 下一步 | `space.rules` 段、法则注册表、L2 规则检查、规则参与实现选择、`energy_drift`/`momentum_drift` | A2 |
| A2 Containment | ⬜ | 装配树(rigid/compliant/free)+ 局部坐标栈;`puppet_leg_draft.json` 变成能跑的样例 | A3 |
| A3 Fragment | ⬜ | 可实例化零件库 + 接口契约 + 宏展开 + 来源追踪 | A4 |
| A4 结构视图 | ⬜ | 聚合/展开(保真度的**结构**维度) | A5 |
| A5 并行 L-1 | ⬜ | 冲突图 + 着色 Jacobi + 欠松弛 | FINAL |

## 2. 并行轨道

| 轨道 | 状态 | 边界 | 产出 |
|---|---|---|---|
| B1 RL 适配层 | ⬜ | 只写新文件 + `api.py` 新增端点 | `task.py`/`observe.py`/`domrand.py`、`docs/rl_adapter.md` |
| B2 基准回归 | ⬜ | 只写 `kernel/tests/`、`kernel/bench/`、`docs/bench.md` | 性能基准套件 + 性能回归 |
| C1 降阶理论 | ⬜ | 只写 `docs/research/` | 聚合等效规则与误差界的理论依据 |
| D1 文档审校 | ⬜ | 只写 `docs/` + DESIGN/ARCHITECTURE 末尾追加 | "文档说 X / 代码是 Y"清单 |
| B3 求解器 ABI | ⬜ **新增** | 只写 `docs/` + 新增 `kernel/simspace/abi.py` 等新文件 | 场景数据契约 + 求解器 ABI + 一个外部后端样例 |

## 3. 可选终局

| 轨道 | 状态 | 说明 |
|---|---|---|
| FINAL RL/批量 | ⬜ | 规整化 + 批量 + GPU 评估 + 与 B1 对接 |

---

## 4. 待决策 / 悬而未决(累积区)

| # | 问题 | 状态 | 相关 |
|---|---|---|---|
| Q1 | **求解器 ABI 何时冻结**?B3 是插在 A1 之前(先立地基)还是并行 | 待拍板 | B3 / §4.2 |
| Q2 | `joint_margin_final`(稳态裕度)何时补 | 未做 | `docs/BASELINE.md` §4 缺口表 |
| Q3 | 增益 auto-tune 的等效惯量取法(并联值 → 链上真实值)何时改 | 未做(用用户覆盖绕开) | DESIGN §12.3 第 4 条 |
| Q4 | 性能 SLO 数值定多少(运动学档 / 动力学档 / 批量) | 待定 | B2 |
| Q5 | 3D 渲染放前端(three.js)还是 Python 侧离屏 | 待定 | 可视化 |

---

## 5. 里程碑与版本

| 版本 | 包含 | 日期 |
|---|---|---|
| v0.1.0 | M0 骨架 + A0 基线固化 | 2026-10-20 |
| v0.2.0 | A1 RuleSet | — |
| v0.3.0 | A2 Containment | — |

---

## 6. 变更记录

| 日期 | 变更 | 触发 |
|---|---|---|
| 2026-10-20 | 建立本看板;docs/ 与 prompts/ 两组目录成型;工程独立成 git 仓库 | A0 收尾 + 架构讨论(并行/外接/可视化) |
