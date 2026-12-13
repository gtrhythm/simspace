# 续跑入口 · 当前状态（context 压缩后照这份接上）

> **给未来的我（压缩后）**：读完这一页 + `docs/design/m7-acceptance-report.md`（自动生成·数字权威）
> 就能继续，不需要重读历史对话。**所有"还差什么"都以产物为准，本页只给入口与纪律。**

---

## 0 · 目标与判据

**目标（用户原话）**："我最后要的就是**可以产出实物的产品**" ⇒ 四台设备各交付一套**可下单制造包**，
且**实物能通过判据**（"实物能干的事，模型说它能干"）。
**M 链**：见 `docs/design/manufacturing-package-spec.md` §1（M1 规范/登记表 → M2 精确几何 → M3 制造信息 →
M4 下料打印 → M5 装配 → M6 工艺卡 → M7 实物闭环）。

**全链门禁**：`bash tools/check_all.sh`（19 项；退出码 0 = 全绿）。
**selfcheck**：`python3 docs/design/selfcheck.py`（文档↔代码一致性）。
**验收报告（数字权威）**：`docs/design/m7-acceptance-report.md` ← 由 `tools/package/gen_acceptance_report.py` 从产物生成。

---

## 1 · 当前判据状态（只看这一行就够）

| 设备 | 判据 | 一句话 |
|---|---|---|
| 咖啡机开关执行器 | **10/10 全过** | 等选型：A / B / F / H / I / **J**（J 动作时间余量最大 3.1×） |
| 热学实验台 | **6/6 全过** | 目录已补齐；紧固件候选 14/14 |
| 激光雕刻机 | **4/4 全过** | 基线 = **`screw`**（空间真源反推来的，不是字母序第一个）⇒ 当前设计可下单 |
| 遥操作手 | **7 条全过**（基线 A-baseline） | 沿程损耗判据**已收口**（2026-12-03）：**改线缆规格**——目录 `wire-rope-1p5-7x7` 改为「304 7×7 + 内丝 PTFE 干膜润滑」⇒ 摩擦对 PTFE↔PTFE ⇒ 名义 μ=0.10（ETB 手册表 + 2.5× 装配裕度，出处已登记）⇒ 损耗 **23.0% ≤ 25%** ⇒ 内核实跑 `A-baseline/cable_loss_ok` 0 不成立 ⇒ **几何零变化**（69 个 STL 逐字节不变）· **但两个变体仍红**：① `D-belt-power` 的 `cable_loss_ok` 不成立（该路径多一段带损耗 ⇒ 名义 μ=0.10 不够，需 μ≤0.053）② `F-bend-extreme` 的 `fidelity_ok` 不成立（16.5°，**改 μ 前后逐位相同 ⇒ 与本轮无关**，已登记 G17） |

⇒ **链上红项 0**：C5（telehand 沿程损耗）**已于 2026-12-03 收口**（改线缆规格 + 出处登记，几何零变化）⇒ `bash tools/check_all.sh` 全绿 ⇒ 剩下的都是**等人拍板/填表**的事（见 §2），不是链上红项。

---

## 2 · 还没人做的（决策与填表，按此顺序）

> ★ **下一个目标已开**（harness goal `goal-bbde58ee-3cbc-4abd-a4a0-4a3efb337c58`，armed · 60 轮）：三条框架级工作线 ——
> **① 粒度局部化**（信赖基座下沉到成员/关系/函数级 · 全局层表改「真源声明优先」 · 覆盖表搬进真源 · 新增 G6/G7/G8）·
> **② 帧交接面与压缩**（仿真的帧按 L0/L1 形状落盘 + 抽稀 + sidecar 关系表 · 单帧体积降一个量级）·
> **③ 动态 CAD**（帧→多姿态 STEP / XCAF 动画 / GLB 关键帧 · 门禁「CAD 末帧位姿 == 仿真末帧位姿」 · L3 真接触走声明式扩展）。
> **落地物 + 守它的机检 + 诚实缺口**逐条写在台账：`docs/design/goal-ledger-2.md`（台账自检 `tools/check_goal_ledger.sh`）。

| 谁 | 事项 | 入口 |
|---|---|---|
| 用户 | telehand：**线缆规格确认**（μ 出处已按 ETB 手册表登记 ⇒ 方向已定，剩**确认来料按「内丝 PTFE 干膜润滑」规格供货**并写进采购单）| 目录 `wire-rope-1p5-7x7`（`surface_treatment` + `key_specs.friction_source`）· 采购清单 P02（`apps/telehand/docs/bom.csv`）· **兜底**：若来料不按规格供货（退化 μ=0.18 ⇒ 损耗 37.6% 超判据）⇒ 需叠加 **C 方案**（每节包角 30°→18.3°，臂长不变，已在副本端到端验证）⇒ `python3 tools/package/verify_fix_option.py --option C`（**退出码 2 = 环境问题 ≠ 修法不可行**）|
| 用户 | coffee 选型 | `docs/design/coffee-transmission-options.md` §8（并排对比表）· `tools/package/select_variant.py set --app coffee-switch-actuator --variant <id> --decided-by "<谁>"` |
| 用户 | laser 传动 | 选 `screw`（基线）；`belt` 漂移超预算 |
| 用户/工程 | 记录四台所选变体 | `apps/<app>/catalog/selected_variant.json`（工具同上加 `set`） |
| 工程 | 紧固件签字（**9 个类级开关**，覆盖 107 条连接） | `apps/<app>/manufacturing/assembly/fastener_confirmations.json` 的 `classes.*.confirmed: true` → `tools/package/apply_fastener_confirmations.py` |
| 工程 | 装配步骤工具/扭矩（**每台 1 个开关**） | `tools/package/derive_step_tools.py`（先签紧固件，它自动推出工具）→ `step_tool_confirmations.json` 的 `confirm_all: true` |
| 工程 | 变体→件归属（**396 件次**） | `catalog/variant_usage.json` 的 `part_ids`（`ownership_suggestion` 已给出可确认清单） |
| 工程 | 件→装配成员归属（**38 件**·自制件） | `catalog/part_members.json`（逐件一行：`member_id` + `confirmed:true` 才生效）→ `python3 tools/package/apply_part_members.py`（回填制造包 + 生成件级装配次序 `assembly/part_order.json`）|
| 采购 | 342 件外购件（**71 个类**）：规格页/交期/备选/型号/单价/材料 + 量具 | **清单**：`docs/design/delivery/fill-checklist.md`（每类缺什么一眼可见）→ 填 `catalog/fills/<类>.json` 的 `defaults` → `tools/package/batch_fill.py --app <app> --apply` → `preorder_audit.py` 看缺口变化；量具占位见 `tools/package/register_gauges.py` |
| 出仓轮 | 真实打印/切割/装配后的测量与试验 | 本环境无设备 ⇒ 永久挂账 |

---

## 3 · 工具地图（做什么用哪个）

| 目的 | 命令 |
|---|---|
| 全链机检 | `bash tools/check_all.sh` |
| 逐件就绪度 + 基线不回退 | `python3 tools/package/order_readiness.py` |
| 下单前审计 | `python3 tools/package/preorder_audit.py` |
| **采购清单（买什么）** | `python3 tools/package/build_purchase_order.py` → `artifacts/purchase-orders/<app>/` |
| 下单包构建/门禁 | `python3 tools/package/build_order_package.py` · `python3 tools/package/check_order_package.py` |
| 选型（记录/差分/列表） | `python3 tools/package/select_variant.py {list,diff,set}` |
| 变体→件**按数字推导** | `python3 tools/package/derive_variant_parts.py --app <app> --variant <id>` |
| 变体归属切分（共享 vs 专属） | `python3 tools/package/variant_ownership.py` |
| 紧固件提议/确认 | `tools/package/torque_plan.py` · `tools/package/apply_fastener_confirmations.py` |
| 步骤工具/扭矩（自动推出） | `python3 tools/package/derive_step_tools.py` |
| 打印工时估算（按几何） | `python3 tools/package/estimate_print_time.py` |
| 诚实边界登记（逐台重算） | `python3 tools/package/gen_gaps.py --apply` |
| 目录缺位时**反向归位** | `python3 tools/package/make_catalog_from_package.py --app lab-thermal --apply` |
| 标准件（紧固件/轴承…）带出处归位 | `python3 tools/package/sync_standard_parts.py --app lab-thermal --apply` |
| 检验量具登记（占位，不刷绿审计） | `python3 tools/package/register_gauges.py --apply` |
| 材料按 vendor_model 明示校正 | `python3 tools/package/fix_material_from_vendor_model.py --apply` |
| 几何源哈希刷新（只改几何可证相同的） | `python3 tools/package/refresh_source_hashes.py --apply` |
| 按变体各跑一次判据（laser 用） | `python3 tools/package/run_variant_judgement.py --app laser-engraver --all` |
| 几何可复现性（头部不许带日期） | `python3 tools/validate/check_geometry_determinism.py` |
| 所选变体判据（C5，含负向测试） | `python3 tools/validate/check_selected_variant.py` |
| 实物闭环 C1–C4 | `python3 tools/validate/check_physical_closure.py` |
| 交付演练（副本上跑，真源不动） | `python3 tools/package/rehearsal.py` |
| 验收报告（重生成） | `python3 tools/package/gen_acceptance_report.py` |
| 两套求值器对比（自研 vs OCCT） | `python3 tools/package/compare_evaluators.py --json <文件>`（★ 找出**几何真的不同**的件） |
| OCCT 布尔后端（打印 STL 的正确来源） | `tools/package/occt_solid.py`（生成器已改用它 ⇒ 与精确档同引擎） |
| 打印可行性机检（封闭/逐体/壁厚） | `python3 tools/check_printability.py`（★ 已接进链；当前红项 = 76 件打印 STL 有「体不封闭」⇒ 各台 gaps.md **G15**） |
| 交付目录同步+核验 | `python3 tools/package/sync_export.py`（增量 · 逐文件哈希 · 生成 MANIFEST.sha256） |
| 采购填写清单（重生成） | `python3 tools/package/gen_fill_checklist.py` |
| 件→成员归属表（生成/回填） | `python3 tools/package/gen_part_member_table.py --apply` · `python3 tools/package/apply_part_members.py` |

---

## 4 · 纪律（别再犯）

1. **诚实优先**：做不到的**显式登记**，不许"看起来对"代替"算出来对"；登记写在 `apps/<app>/manufacturing/gaps.md`（由 `gen_gaps.py` 逐台重算）。
2. **生成器不许清空人工字段**：CAD 生成器重写目录时必须**保留** `tolerance_band` / legacy `tolerance` / 材料等人工补录字段（已修 telehand / coffee）。
3. **几何文件必须逐字节可复现**：文件头**不许写日期**（写了 ⇒ 哈希天天变 ⇒ 同源对账假红）。
4. **两种目录形态都要读**：`items` / `parts` / `categories[].items`（漏读 ⇒ coffee 78 件隐形）。
5. **判定要同源**：审计/门禁读**与生产同一份产物**（如紧固件读 `fastener_bindings.json`，不读真源 `fasteners.json`）。
6. **基线变体不按名字猜**：① 名字带 `baseline` ② 名字 `A-` 开头 ③ **用空间真源反推**（laser ⇒ `screw`）。
7. **改真源前先想清楚重投影链**：catalog → BOM(`bom-projection`) → 制造包(`gen_manufacturing_package.py`) → 工艺卡(`build_process_cards.py`) → 下单包(`build_order_package.py`) ⇒ 每步都要重跑。
8. **别并发跑两个全链**：会互相覆盖 artifacts ⇒ 假红（我踩过）。
9. **几何算错比网格糙更严重**：打印 STL 必须来自 **OCCT 布尔**（`occt_solid.py`）⇒ 自研求值器在"切割跨越整个宽度"时会多切材料（实测 15 件差最多 +170%）⇒ 别退回自研路径。
10. **打印可行性要看「逐体」**：多体拼装的件**整体**不封闭但每体封闭 ⇒ 可打印 ⇒ 别拿整体 watertight 一刀切（机检已按逐体判）。
11. **外部交付目录**：`/simspace-root/export/simspace-deliverables-20261127/` ⇒ **一条命令同步并自检**：`python3 tools/package/sync_export.py`（增量拷 + 逐文件哈希核验 + 生成 `MANIFEST.sha256` 与根 `README.md`）；只核验不改：`--check-only`。

---

## 5 · 已知永久边界（不是待办）

- 精确档深层命名受本版 XCAF 写出器限制（丢 AddComponent）。
- 风机叶片 / 型材框架无解析等价（面片兜底）。
- 公差只有标称+档级，无逐件实测分布。
- 真实实物实测需出仓轮。
- laser 变体 `screw` 的 `motion@axis_a=lead_screw` 与空间真源 `rotary_screw` **不一致 1 处**（gaps.md G13）。
- laser 的 **16 个变体里 14 个已逐个跑过判据**（2026-12-02 补跑 9 个）⇒ 其中 **8 个全过**（cal-tight / large-500 / optics-fiber / power-2 / power-10 / power-15 / screw / …）；`belt` / `no-projector` / `open-loop` / `small-200` 漂移超预算；`optics-355` / `power-5` 分辨率不达标。
- laser 的 `gear-long-stroke` / `gear-plan-b` 是**几何变体** ⇒ ★ **已更正**：它们**能生成**（`cad-project --variant` 实测 16/16 通过）⇒ 只是**还没跑判据** ⇒ 补跑后即可选（gaps.md G14 给了生成命令）。
