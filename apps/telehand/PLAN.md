# TeleHand · 里程碑看板（**Lead 维护**）

> ★ **这份看板是"做到哪了"的唯一读法**。每行都指向**可运行的证据**（文件 / 命令 / 数字），
> 不是自我评价。机检：`bash apps/telehand/tools/check_telehand.sh`（退出码 0 = 六条完成条件全满足）。
> 架构契约见 [`ARCHITECTURE.md`](./ARCHITECTURE.md)��参数真源见 [`catalog/params.json`](./catalog/params.json)。

---

## 0. 两条长线

| 线 | 目标 | 状态 | 看板 |
|---|---|---|---|
| **T（主线）** | TeleHand 遥操作机械手：穿戴端 → 1 m 臂 → 远端手；产物 = 空间定义 + 判据 + CAD + BOM + 制造 + ≥5 min 视频 + 库函数缺口台账 | 🟡 进行中 | M1–M6 |
| **L（辅线）** | 实验室数字孪生：以"**实验室要完成什么功能**"为起点，倒推设备与技术方案，给成本/专利/复用/维护分析 | 🟡 进行中 | L1 |

> 两条线共用框架能力；**T 线产出的 `mech-v1` 行为库与"外部算式"范式是 L 线的可复用资产**。

---

## 1. 完成条件（用户口径 ⇒ 可核对条件）

| # | 完成条件 | 守它的机检 | 状态 |
|---|---|---|---|
| **C1** | 空间定义可装载、力学判据可跑、判定记录可复核 | `run/run.sh` + 内核 `--envelope` 退出码 | ⬜ |
| **C2** | CAD 可落地（STL/DXF 可打印可加工 + 装配图有尺寸链） | `tools/gen_cad.py --check` | ⬜ |
| **C3** | BOM 可采购（型号/规格/数量/出处/单价/不确定度） | `docs/bom.csv` + `catalog/parts-*.json` 字段齐全 | ⬜ |
| **C4** | 制造计划可装配（工序/工具/公差/校准/验收点） | `docs/manufacturing-plan.md` 章节齐全 | ⬜ |
| **C5** | 长视频 ≥ 5 分钟，宏观→微观全流程 | `ffprobe` 时长 ≥ 300 s | ⬜ |
| **C6** | 库函数对账台账（已满足/缺失/框架问题） | `docs/design/library-gap-ledger.md` | ⬜ |

---

## 2. 里程碑

| 里程碑 | 内容 | 落地物 | 状态 | 证据（实测数字） |
|---|---|---|---|---|
| **M0** | 架构契约 + 参数真源 | `ARCHITECTURE.md` · `catalog/params.json` | 🟢 | 契约含 6 条完成条件 / 8 行为 / 6 变体 / 5 参数组 |
| **M1** | 空间定义 + 变体矩阵 | `space/telehand.json` · `variants/A–F` · `tools/build_space.py` | 🟡 | |
| **M2** | 库函数缺口台账 + `mech-v1` + 查询面 | `kernel-rs/src/fixtures.rs` · `conformance/fixtures.md` §11 · `docs/design/library-gap-ledger.md` | 🟡 | |
| **M3** | 力学预算与判据 | `tools/budget.py` · `run/out/*.json` · `docs/force-and-tolerance-budget.md` | 🟡 | |
| **M4** | CAD + BOM + 制造计划 | `media/stl|dxf|assembly.svg` · `docs/bom.csv` · `docs/manufacturing-plan.md` | 🟡 | |
| **M5** | 长视频 ≥ 5 min | `media/telehand-demo.mp4` · `docs/video-plan.md` | 🟡 | |
| **M6** | 装配级核对与深化 | `tools/check_telehand.sh` 全绿 + 诚实缺口 | ⬜ | |
| **L1** | 实验室数字孪生：功能→设备→接口 + depth 模型 + 成本/复用 | `docs/design/lab-digital-twin.md` | 🟡 | |

---

## 3. 分工与写入面（**越界先问 Lead**）

| 成员 | 负责 | 写入面 |
|---|---|---|
| **Lead** | 架构契约 · 看板 · 实验室数字孪生 · 收口核对 | `ARCHITECTURE.md` · `PLAN.md` · `tools/check_telehand.sh` · `docs/design/lab-digital-twin.md` |
| mech-spec | 空间定义 · 变体 · 力学预算 · 机构/电气文档 | `space/` `variants/` `tools/build_space.py` `tools/budget.py` `run/` `docs/{mechanism-design,force-and-tolerance-budget,decision-table,electrical-and-control}.md` `MODEL.md` `README.md` `catalog/params.json` |
| mech-cad | CAD · 自制件/外购件目录 · 布局 · 制造 · 采购 | `tools/gen_cad.py` `media/{stl,dxf,assembly.*}` `catalog/parts-*.json`（除 params） `docs/{layout-and-fixture,manufacturing-plan,procurement}.md` `docs/bom.csv` |
| mech-video | 长视频管线 | `tools/gen_video.py` `media/frames/` `media/telehand-demo.*` `docs/video-plan.md` |
| framework-lib | `mech-v1` · 缺口台账 · 库查询面 | `kernel-rs/src/{fixtures,ext,main}.rs` `conformance/` `docs/design/{library-gap-ledger,agent-library-query-surface}.md` |

---

## 4. 风险登记（滚动更新）

| # | 风险 | 触发信号 | 处置 | 状态 |
|---|---|---|---|---|
| R1 | 索摩擦随弯折角非线性 ⇒ 保真度不达标 | F1 判据不成立 | 量化曲线 ⇒ 换变体 D（同步带+万向轴）或加预紧 | 🟡 |
| R2 | 离合器方向判定错 ⇒ 人被顶手 | 反向用例红 | 单独用例 + 装配级机械限位 | 🟡 |
| R3 | 远端 5 指 + 相机装配拥挤 | 干涉检查红 | 布局稿改走线通道 | ⬜ |
| R4 | 视频"长但不细"或"细但短" | 时长 < 300 s 或细节不可辨 | 多机位 + 剖视 + 特写；脚本先行 | 🟡 |
| R5 | 四线并行漂移 | `params.json` 与文档数字不一致 | `check_telehand.sh` 增一致性项 | 🟡 |
| R6 | 内核改动破既有基线 | `cargo test` 红 / 快照失配 | 严格新增不改动；红了先修因 | 🟡 |

---

## 5. 诚实缺口（**滚动**）

| 缺口 | 状态 | 计划 |
|---|---|---|
| 真实物理验证（实物装配后实测校核） | 未做（本项目交付的是**设计与仿真**，不是已造实物） | 装配后按 `docs/manufacturing-plan.md` 的验收点回填实测 |
| 远端指端接触的柔性/接触面真值 | 用刚度 + 摩擦近似 | 深度 3 接口层另立 |
| 相机图像与仿真帧的严格对齐 | 位姿/时间戳已给，画面在另一条线 | 交接面 `simspace-frame-handoff/1.0` 对账 |
| 库函数"实际调用台账"的长期统计 | 本轮只做最小可用版 | 下一轮补跨运行聚合 |
