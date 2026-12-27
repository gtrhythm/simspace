# 6 台设备 · 可产出实物总览

> 一页看完：**到哪一步 · 还差什么 · 谁来做**。数据来自产物（就绪度/装配绑定/采购/几何档/粒度）⇒ 不会与实物漂移。

## 状态总表

| 设备 | 逐件就绪 | **判据状态**(造的那台) | 装配紧固件 | 几何档(解析/兜底) | 粒度 | 采购待补(规格页/交期/备选) | 所选变体 | 变体归属 |
|---|---|---|---|---|---|---|---|---|
| **遥操作手** | 112/112 | 基线 A-baseline:判据 7 条**全过** | 已确认 0 · 有首选 84 | 75 / 0 | L1 | 3 / 40 / 40 | **未记录** | 0/115 已归属 |
| **咖啡机开关执行器** | 130/162 | 基线 A-belt-n20-slide:判据 10 条**全过** | 已确认 0 · 有首选 15 | 5 / 0 | L1 | 35 / 147 / 147 | **未记录** | 0/165 已归属 |
| **热学实验台** | 15/15 | 基线 A-baseline:判据 6 条**全过** | 已确认 0 · 有首选 14 | 12 / 3 | L1 | 3 / 40 / 40 | **未记录** | 0/45 已归属 |
| **激光雕刻机** | 78/78 | 基线 screw:判据 4 条**全过** | 已确认 0 · 有首选 12 | 12 / 0 | L1 | 76 / 64 / 64 | **未记录** | 0/78 已归属 |
| **扑翼轮式小车** | 54/65 | 所选 baseline:判据 128 条**全过** | 已确认 0 · 有首选 0 | None / None | L4 | 0 / 0 / 0 | baseline | 0/65 已归属 |
| **遥控飞机** | 14/21 | 所选 baseline:判据 21 条**全过** | 已确认 0 · 有首选 0 | None / None | L1 | 0 / 0 / 0 | baseline | 0/16 已归属 |

## 各台变体：判据现状（**机检算出来的**，不是抄的）

| 设备 | 变体 | 判据 | 状态 |
|---|---|---|---|
| 遥操作手 | `A-baseline` (基线) | 7 条 | **全过** |
| 遥操作手 | `B-remote-assist` | 7 条 | 变体特有:assist_gain_ok |
| 遥操作手 | `C-force-remote` | 7 条 | **全过** |
| 遥操作手 | `D-belt-power` | 7 条 | 变体特有:cable_loss_ok |
| 遥操作手 | `E-no-assist` | 7 条 | 变体特有:assist_gain_ok |
| 遥操作手 | `F-bend-extreme` | 7 条 | 变体特有:fidelity_ok |
| 遥操作手 | `G-worn-motion` | 2 条 | **全过** |
| 咖啡机开关执行器 | `A-belt-n20-slide` (基线) | 10 条 | **全过** |
| 咖啡机开关执行器 | `B-rack-n20-slide` | 10 条 | **全过** |
| 咖啡机开关执行器 | `C-screw-stepper-slide` | 10 条 | 变体特有:action_time_ok,i_limit_ok |
| 咖啡机开关执行器 | `D-screw-n20-slide` | 10 条 | 变体特有:action_time_ok,i_limit_ok |
| 咖啡机开关执行器 | `E-crank-n20-slide` | 10 条 | 变体特有:flip_ok,no_stall,stroke_ok |
| 咖啡机开关执行器 | `F-servo-rack-slide` | 10 条 | **全过** |
| 咖啡机开关执行器 | `G-belt-n20-nolift` | 10 条 | 变体特有:reset_clean |
| 咖啡机开关执行器 | `H-belt-n20-misfit-max` | 10 条 | **全过** |
| 咖啡机开关执行器 | `I-belt-n20-off` | 10 条 | **全过** |
| 咖啡机开关执行器 | `J-belt-stepper40t-slide` | 10 条 | **全过** |
| 咖啡机开关执行器 | `K-belt2to1-screw-stepper` | 10 条 | 变体特有:action_time_ok,flip_ok,i_limit_ok,no_stall |
| 咖啡机开关执行器 | `K2-belt2to1-screw4-stepper` | 10 条 | 变体特有:action_time_ok |
| 热学实验台 | `A-baseline` (基线) | 6 条 | **全过** |
| 热学实验台 | `B-fan-low` | 6 条 | 变体特有:local_temp_rise_ok |
| 热学实验台 | `C-tight-spacing` | 6 条 | 变体特有:cross_heat_ok |
| 热学实验台 | `D-exhaust-off` | 6 条 | 变体特有:exhaust_margin_ok |
| 热学实验台 | `E-sensor-drift` | 6 条 | 变体特有:sensor_agreement_ok |
| 热学实验台 | `F-overload` | 6 条 | 变体特有:exhaust_margin_ok,local_temp_rise_ok,power_headroom_ok |
| 激光雕刻机 | `belt` | 4 条 | 变体特有:drift_bounded |
| 激光雕刻机 | `cal-tight` | — | **没有判据产物**(缺跑) |
| 激光雕刻机 | `large-500` | 4 条 | **全过** |
| 激光雕刻机 | `no-projector` | 4 条 | 变体特有:drift_bounded |
| 激光雕刻机 | `open-loop` | 4 条 | 变体特有:drift_bounded |
| 激光雕刻机 | `optics-355` | 1 条 | 变体特有:resolution_ok |
| 激光雕刻机 | `optics-fiber` | — | **没有判据产物**(缺跑) |
| 激光雕刻机 | `power-10` | — | **没有判据产物**(缺跑) |
| 激光雕刻机 | `power-15` | — | **没有判据产物**(缺跑) |
| 激光雕刻机 | `power-2` | — | **没有判据产物**(缺跑) |
| 激光雕刻机 | `power-5` | 1 条 | 变体特有:resolution_ok |
| 激光雕刻机 | `screw` (基线) | 4 条 | **全过** |
| 激光雕刻机 | `small-200` | 4 条 | 变体特有:drift_bounded |
| 扑翼轮式小车 | `baseline` (基线) | 128 条 | 设备级缺口:backlash_ok,battery_cg_ok,battery_fit_ok,battery_supply_ok,bearing_clearance_ok,car_moves_ok,crown_no_slip_ok,cut_envelope_ok,dowel_fit_ok,dowel_play_ok,energy_ok,flap_amplitude_ok,gear_mesh_ok,gear_ratio_ok,gear_tooth_ok,glue_free_ok,ground_balance_ok,joint_face_hold_ok,joint_fit_ok,joint_preload_ok,knock_ok,mass_ok,motor_margin_ok,nest_area_ok,no_slip_ok,omega_e_steady_ok,prop_clearance_ok,sheet_thickness_ok,stall_ok,tip_ok,torque_chain_ok,wheel_load_ok |
| 遥控飞机 | `baseline` (基线) | 21 条 | **全过** |

## 已收口（本轮机检/工具产出）

| 事项 | 结果 | 证据 |
|---|---|---|
| 打印件工时/机器时间估算 | **0 件**已按几何算出(机器 0.0 h · 人工 0.0 h) | `tools/package/estimate_print_time.py`(体积÷流量+每层开销;非打印工艺件显式记「不适用」) |
| 按类补录模板 | 全部 6 台合计 **71 份**模板(填 defaults ⇒ `batch_fill.py --apply` 整类生效) | `apps/<app>/catalog/fills/*.json` |
| 诚实边界登记 | 各台的 `manufacturing/gaps.md` **逐台重算**（G1–G7 数字来自产物）+ 保留人工条目 | `tools/package/gen_gaps.py` |
| 采购清单（"买什么"） | **5 台**已出清单并**放进下单包**(`purchase-order.md/.csv`)，按所选变体裁剪 + 逐件标状态 | 遥操作手 外购件 37 件 · 咖啡机开关执行器 外购件 144 件 · 热学实验台 外购件 10 件 · 激光雕刻机 外购件 76 件 · 扑翼轮式小车 外购件 20 件 |
| 变体→件推导 | coffee 可**按模型数字**推件(带轮半径/带节距/丝杠导程)⇒ 只差人工确认 | `tools/package/derive_variant_parts.py` |

## 剩余动作（按谁做）

| 谁 | 事项 | 规模 | 工具/入口 |
|---|---|---|---|
| **采购** | 外购件厂商规格页 URL | 117 件 | `tools/package/procurement_checklist.py` + 按类批量补录 `catalog/fills/*.json` |
| **采购** | 外购件交期 | 291 件 | 同上（标准件填标称；定制件问供应商） |
| **采购** | 外购件备选来源 | 291 件 | 同上（国产替代/不同品牌各记一条） |
| **工程** | 紧固件签字（★ 工作量 = **9 个类级开关**（`confirmed: true`），覆盖 107 条连接 ⇒ 不是逐条签 107 条） | 9 个开关 | `manufacturing/assembly/fastener_confirmations.json` 的 `classes` |
| **工程** | 紧固件选型（目录无候选 ⇒ 按规格建议采购） | 0 条 | 同上（`procurement_spec` 给规格与检索提示） |
| **工程/采购** | 检验量具采购登记（目录里买不到 ⇒ 必须外购登记） | 4 类 | 采购清单 §② |
| **工程** | 装配步骤**工具/扭矩**确认 —— ★ **它依赖紧固件签字**：工具跟着该连接的紧固件走 ⇒ 签完紧固件，`tools/package/derive_step_tools.py` 自动推出 ⇒ **每台只需 1 个 `confirm_all` 开关**（不是逐步签 140 步） | 4 个开关 | `manufacturing/assembly/step_tool_confirmations.json`（`confirm_all: true`） |
| **用户/工程** | **记录所选变体**（2 台已记 · 4 台还没记:遥操作手、咖啡机开关执行器、热学实验台、激光雕刻机） | 4 项 | `catalog/selected_variant.json`（工具 `tools/package/select_variant.py set --app <app> --variant <id> --decided-by "<谁>"`）· 机检 `tools/validate/check_selected_variant.py`：**造的那台判据不过 ⇒ 门禁红** |
| **工程** | 变体→件归属（**裁剪采购清单**）：共享件**只确认一次** + 各变体专属件 ⇒ **396 件次**（朴素做法 4050 件次 ⇒ 降到 10%）| 396 件次 | `catalog/variant_usage.json`（`ownership_suggestion`）· 推导 `derive_variant_parts.py` · 切分 `variant_ownership.py` |
| **工程** | 给 laser 变体表补一条**基线(default)**条目 | 1 项 | laser 的 16 个变体全是参数改动 ⇒ 「所选变体」无从填 |
| **工程** | lab 的件**没有目录条目** ⇒ 按类补录与变体归属两条路对 lab 无效 | 15 件 | lab 的件直接写在 `manufacturing/package.json`；须先立目录或让工具支持该口径 |
| **用户** | coffee 传动选型：**可选集已由机检算出 = 6 个**(A/B/F/H/I/J 判据全过)⇒ 真正不同的机器只有 4 种 | 1 项 | `docs/design/coffee-transmission-options.md` §8（实测表 + 按数字推的件 + 三个工具）；★ **J 的带轮是 `pulley-htd5m-16t`（r_p=12.73 ⇒ 80 mm/转），不是 40T**；模型 `_note` 写「GT2-40T」与目录实现口径不同 ⇒ 拍板时须统一 |
| **出仓轮** | 真实实物实测（打印/切割/装配后测量与试验） | 4 台 | 需外部设备与量具 |
| **工程/用户** | telehand 线缆损耗的**可算选项**(基线 37.6% vs 上限 25%)⇒ μ ≤ 0.110 ⇒ 损耗 ≤ 25%（现值 0.18 ⇒ 37.6%） ★ **各变体需要的 μ 不一样** —— 最严的是 0.053 ⇒ 若选那个变体,μ=0.10 **不够**(同步带路径多一段损耗) ⇒ **全部 9 条判据成立**（基线变体） · β ≤ 91.6° ⇒ 损耗 ≤ 25%（现值 150° ⇒ 37.6%）⇒ 例如 3 段×30° ⇒ 24.6% ⇒ **派生量,不是可 ｜ ★ **A 是数据问题**(目录无线缆 μ 的出处⇒ 需厂商数据表;几何不动)，**B 是重新建模级**(臂 1.0→0.6 m;空间生成会失败⇒ 需重投影几何/装配/BOM) | 2 条 | `apps/telehand/tools/loss_sensitivity.py`(用 app 自己的 capstan/wrap_total 反解)· `apps/telehand/tools/apply_fix.py`(A 一条命令;B 需显式 `--i-accept-rebuild`) |

## 交付演练（2026-12-01 · 决策全落地时的端到端压测）

> 副本上把三个待决事项（选型 / 紧固件签字 / 采购数据）**做掉**再跑一遍全链 ⇒ 完整报告见 [`rehearsal-report.md`](rehearsal-report.md)（复跑：`python3 tools/package/rehearsal.py`，真源一字不改）。

| 演练结论 | 含义 |
|---|---|
| 三个决策对**逐件就绪度零影响** | 「就绪度满」≠「能下单」,别把前者当前者的信号 |
| 采购类项（单价/交期/备选/打印工时）**一次填模板即全绿** | 纯数据活,按类填 `catalog/fills/*.json` → `batch_fill.py --apply` |
| 有候选的紧固件**签字即生效**（telehand 76 · coffee 5 · laser 12） | lab 的 14 条**目录里无对应规格** ⇒ 光签字不生效,须先采购选型 |
| 变体归属仍基本为空 | 采购清单**无法自动裁剪** ⇒ 这一步是人工活 |
| 装配步骤工具/扭矩确认仍红 | 紧固件签字**不等于**装配步骤有工具 ⇒ 还要人确认一步 |

演练同时查出并已修 **5 个机制问题**（下单包门禁不验「包 == 当前真源」、几何源哈希与 STL 哈希苹果比橘子、审计与签字工作流不同源、签字无 fastener_id 被静默丢弃、派生文件在链里不刷新）⇒ 详见报告 §⑦。

## 复核命令

```bash
bash tools/check_all.sh                    # 全链机检
python3 tools/package/order_readiness.py  # 逐件就绪度
python3 tools/package/preorder_audit.py    # 下单前审计
python3 tools/package/delivery_overview.py  # 本总览
```
