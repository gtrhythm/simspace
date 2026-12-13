# G4 · 库函数沉淀（横切）—— 落地记录

> **状态**：现行（2026-11-27 · task-3 承接记录，teammate g4-libs）。**不是真源**：算式口径真源仍是
> [`../../kernel-rs/src/canonical.rs`](../../kernel-rs/src/canonical.rs) 与
> [`conformance/envelope.md`](../../conformance/envelope.md) §5.2；本文记的是沉淀过程与守法。
> **一句话**：把 G1/G2 中重复出现、且已以"外部算式"形态验证过的逻辑收进共享库；内核语义零改动，
> 原调用方只改"引用"，复跑机检全绿。

## 1 · 落地物

| 件 | 说明 |
|---|---|
| `apps/laser-engraver/tools/provenance.py` | 共享库 `simspace-provenance/1.0`：canonical 出处算式（`canonical_json` / `canonical_hash`），逐字对齐 canonical.rs 与 envelope.md §5.2；仅 stdlib（json/hashlib），零第三方依赖 |
| `apps/laser-engraver/tools/cad_project.py` | 唯一改动 = 删除本地复刻的 canonical 段，改为 `from provenance import …`；无任何算法/输出变化（复写产物逐字节一致） |

## 2 · 验收三条对账

| # | 验收 | 结果 |
|---|---|---|
| ① | 被沉淀算式先在 G1/G2 里验证过 | canonical 出处算式在 G2（`cad_project.py`，2026-11-26 验收通过：产物带 canonical hash、重跑逐字节一致）以外部算式形态验证过；G1（`gcode_export.rs`）侧已直接复用内核 `canonical_hash`，是单点实现、无重复 ⇒ 不动 |
| ② | 共享库声明读集与版本号 | `provenance.py` 顶部 `PROVENANCE_VERSION = "simspace-provenance/1.0"`、`READ_SET = []`（纯算式库：不读文件/属性/环境量，输入即参数）；零第三方依赖声明在案 |
| ③ | 改引用后机检全绿 | `g1-gcode-check.sh` **5 过 / 0 红**；`cad_project.py --check-only` 基准 **15/15** · gear-plan-b **16/16** · gear-long-stroke **16/16**；复写产物与既有 `artifacts/gear-design-A` **逐字节一致**（diff 通过）；`selfcheck.py` **395/395 全绿**（2026-11-27 实测） |

## 3 · 候选②（行程比例换算）的处置：不沉淀，记录理由

按优先级候选②"GCode 按 travel 比例 ↔ 实际坐标换算"经查**现状没有可沉淀的重复实现**：

* Rust 侧：换算只存在于 `kernel-rs/src/bin/gcode_export.rs` 一处（G1 的已验收实现文件，且读的是
  定义属性里的 `travel`，与内核 `canonical_hash` 同属单点）——硬约束"不碰 G1 实现文件"⇒ 不动。
* Python 侧：`cad_project.py` 不做行程换算（grep 无 `travel`）；G2 的换行程变体
  （`gear-long-stroke`）改的是几何属性（筒长→行程），不经过比例换算代码。
* 结论：没有"两处重复且各自验证过"的形态，沉淀只会制造无验证的第二实现，违反验收①。
  若未来 Python 侧出现第二个 travel 换算调用方，再按同一流程沉淀（届时应有 G1/G2 任一侧的
  外部算式验证记录）。

## 4 · 四纪律的守法

| 纪律 | 守法 |
|---|---|
| 投影只读 | 共享库是纯算式，一个字节不写 Space/Run；调用方写行为不变 |
| 声明读集 | 库声明 `READ_SET = []`；`cad_project.py` 原有读集不变 |
| 带出处 | canonical 口径收拢到一处（canonical.rs 同口径）；`PROVENANCE_VERSION` 供调用方产物记库版本 |
| 机检验收 | §2 ③ 全绿；内核（`kernel-rs/src` 非 bin 部分）语义零改动、零第三方依赖不动 |

## 5 · 诚实边界

1. 本轮只沉淀了候选①——候选②无重复实现形态（§3），不硬凑。
2. Rust 侧无新增共享库：`gcode_export.rs` 已复用内核 `canonical_hash`，再抽层只会破坏"内核零改动"。
3. `cad_project.py` 通过 `sys.path.insert(同目录)` 引用共享库（脚本式调用，无包结构），依赖关系记录在本文件与两份源码注释里。

## 6 · ★ 废弃登记（2026-11-27 · task-8 P3）

Lead 于 2026-11-27 指令"**投影器一律 Rust**"（见 [`g2-cad-projection.md`](./g2-cad-projection.md) §3b）：

* `apps/laser-engraver/tools/provenance.py` —— **废弃删除**。canonical 口径的真源本就是内核
  `kernel-rs/src/canonical.rs`；Python 共享库只是"第二份口径"，Rust 投影器直调
  `simspace_kernel::canonical::canonical_hash`（单点实现）后即无存在必要。删除前确认无残留引用
  （p2-lab / p2-coffee / p2-tele 三个 P2 承接早已各自直用内核 canonical_hash；
  `g1-gcode-check.sh` 里的 "provenance" 字样是 GCode 信封字段名 `provenance_canonical_sha256`，非本库引用）。
* `apps/laser-engraver/tools/cad_project.py` —— **废弃删除**。已迁移为 Rust
  `apps/laser-engraver/tools/cad_project/`；迁移验收 = 三套产物（CSV×12 + 报告×3，含 canonical
  hash）与 Python 版既有产物**逐字节一致**（2026-11-27 实测全过）。
* G4 本身的沉淀结论不受影响：canonical 算式的"唯一真源 = 内核"这一条反而更纯粹了 ——
  现在全仓只有内核一处实现，无任何语言侧的第二份口径。
