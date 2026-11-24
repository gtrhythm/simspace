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
| **M0** | 架构契约 + 参数真源 | `ARCHITECTURE.md` · `catalog/params.json` | 🟢 | 契约含 6 条完成条件 / 9 行为 / 6 变体 / 5 参数组；params 带 **provenance 证据级**（A/B/C/待，29+ 条） |
| **M1** | 空间定义 + 变体矩阵 | `space/telehand.json` · `variants/A–F` · `tools/build_space.py` | 🟢 | 成员 **76** · 函数 **9** · 判据 **7** · 对级属性 **617**；**内核实跑 264 条判定记录、零失败** |
| **M2** | 库函数缺口台账 + `mech-v1` + 查询面 | `kernel-rs/src/fixtures.rs` · `conformance/fixtures.md` §11 · `docs/design/library-gap-ledger.md` · `docs/design/agent-library-query-surface.md` | 🟢 | `mech-v1` **12 条**（含 `mech.freeze`）+ 13 用例 + 13 快照；conformance **144/144**；cargo test **149/0**；selfcheck **388/388**；`--library check` ok=60/60；台账 25 条需求对账 + G1–G7 + F-1–F-6 |
| **M3** | 力学预算与判据 | `tools/budget.py` · `run/out/budget-*.json` · `docs/force-and-tolerance-budget.md` | 🟢 | A 基线 **8 成立 / 1 不成立（沿程损耗 37.6%>25%）/ 0 判不了**；F 全弯 **6/3/0**；**显式结论**：F1 在 **≤13.1°/节** 成立、35°/节 ⇒ 16.25° 不成立；人机力比 **0.70×** |
| **M4** | CAD + BOM + 制造计划 | `media/stl/*` · `media/dxf/*` · `media/assembly.svg` · `docs/bom.csv` · `docs/manufacturing-plan.md` · `docs/procurement.md` | 🟢 | **STL 69 件（全部标准 50 B/面）· DXF 6 · assembly.svg 41 KB · BOM 111 行 · `gen_cad.py --check` 总判定"全部通过"**；5 个卷筒已改为回转体（**非流形边 0**）· 掌板例外已登记（覆盖 77%/碎片 14%，体积与解析值一致） |
| **M5** | 长视频 ≥ 5 min | `media/telehand-demo.mp4` · `docs/video-plan.md` | 🟢 | **340.000000 s / 6800 帧 @20fps / 1280×720**；**两次生成帧 PNG 与 mp4 逐字节相同**（连续三轮）；⑥ 幕读**内核实跑**（42 组 / 264 条 / 0 失败）；文字重叠已按**像素级机检**修掉（3/4/7 px） |
| **M8** | **Rev B：远端单向棘轮（负载反力不回传）** | `params.remote.clutch` · `budget.py` S11 · `mechanism-design.md` §7 · 决策 D21 · 装配清单 A10 · 框架侧 L6 | 🟡 | ★ 由"力怎么传"核账发现：**反力放大 8.59× ⇒ 远端 10 N ⇒ 主端 86 N（人上限 30 N）⇒ 主端锁死**；修法 = 远端卷筒侧加单向棘轮（索上只剩 1–3 N）⇒ **代价：无机械力反馈**（改走力传感通道）；⚠ CAD 侧 `M04-<指>` ×5 **未出图**；⚠ 框架侧 `mech.overunning_clutch` 语义是主端专属 ⇒ 搬用即语义拉伸（已记 L6） |
| **M7** | **框架改进路线图**（改进建议收口） | `docs/design/framework-improvement-roadmap.md` · `docs/adr/0049-input-source-mechanism.md` | 🟢 | M1–M7 **逐条给候选/代价/最小可行动作/解锁什么**；L1–L5 扩库队列（L3+L5 性价比最高）；**P0–P3 排期**（一次只做一条）；**明确不做的五项**（防框架膨胀） |
| **M6** | 装配级核对与深化 | `tools/check_telehand.sh` 全绿 + `assembly-checks.json` 35 条 + `docs/assembly-deepening.md` + `docs/procurement-completeness.md` + `docs/control-law.md` | 🟡 | **C1–C6 全绿**；装配清单 **35 条：done 12 · todo-physical 8（设计侧已自证，待实物）· todo 15**（B01–B08/B10 + C01–C06 ⇒ **全部需要实物**）；**《装配级深化书》**（每条量具/步骤/阈值/记录/不合格处置 + 6 条尺寸链与公差）· **《采购完备化》**（9 个关键件第二来源 + 成本区间 ¥1339–2397 + 7 项收窄计划 + 专利留痕 8 条 + 备件 14 项 ¥545）· **《控制律》**（四层权限/弯折角修正/两级限矩/七态状态机/延迟 ≤18 ms/7 步标定） |
| **L1** | 实验室数字孪生：功能→设备→接口 + depth 模型 + 成本/复用 | `docs/design/lab-digital-twin.md` | 🟢 | 6 域 **24 条功能** + 映射表 + 判据族对账 + 三档来源 + 降级阶梯 + 复用台账 + depth 链 + 首批 3 场景 + 诚实缺口 6 条 |
| **L2** | 实验室首个场景落地（`lab.thermal-env.bench`，**零新增行为**） | `apps/lab-thermal/` | 🟢 | 空间定义 成员 14 · 函数 8 · 判据 6 · 对级属性 70；**内核实跑 36 次 / 102 条判定记录 / 零失败**；**`--library usage`：declared 8 = called 8，`declared_but_unused` 与 `called_but_undeclared` **均为空** ⇒ 零新增夹具**；外部算式与内核**不一致 0 条**；`check_lab_thermal.sh` 退出码 0 |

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
| R1 | 索摩擦随弯折角非线性 ⇒ 保真度不达标 | F1 判据不成立 | ★ **已量化**：F1 ≤13.1°/节 成立 ⇒ 改为**软件标定限位**（Q2） | 🟢 |
| R7 | 沿程摩擦损耗超标（37.6% > 25%） | F3 判据不成立 | 待 Q1：惰性涂层 / 减包角 / 加大滑轮 | 🔴 |
| R8 | 电机扭矩口径不一致（内核乘减速比 vs 预算当输出值） | 口径差 30× | ★ **已统一**：stall=电机轴值，**固件限矩**在 spool 侧（micro 0.5 / force 3.0 N·m）⇒ 缺口 M3 已记 | 🟢 |
| R9 | 判据输入的"属性→变量"搬运无框架支持 | `EMPTY_WINDOW` / `NO_WRITER` | ★ **已解决**：新增 `mech.freeze@1.0`（框架线实现 + 用例 + 快照） | 🟢 |
| R10 | **跨 session 事故**：并行渲染 session 在途重构，`kernel-rs/src/bin/cprime_*.rs` 等**暂不在工作树** | `selfcheck` 4 项红（观测侧二进制/纹理模块/相对链接/项数） | ★ **非本项目引入**（本 session 开始时这些文件还在）；**不代为恢复**（会与对方重构打架）⇒ 由渲染 session 收口时一并修 | 🟡 **对方在途** |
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
| **框架"输入源"机制**（连续外部输入） | 只有提案（ADR-0049，状态 Proposed） | 等拍板；实现要走需求条目 + 用例 |
| **卷筒等关键打印件的网格质量** | 5 个卷筒碎片率 59–63%（已登记为例外） | 改回转体/单次布尔，或改判为"机加工件"并更新 BOM |
| **装配级实物核对** | 35 条中 **12 pass / 8 设计侧已自证待实物 / 15 todo** | 装配后逐条回填 `assembly-checks.json` |
