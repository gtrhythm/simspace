# 模型库 · 咖啡机开关执行器(cs.actuate / cs.mount / cs.supply @2.0)

> **状态**:三个行为**已实现并注册进内核**(2026-12-12)⇒ 内核**能出数值结论**了(此前只能证"定义自洽且可装载")。
> **一句话**:把 MODEL.md §3 的三个行为做成**内核里的外部程序**(C ABI),让同一份空间定义
> 在**内核**里跑出与外部算式(`tools/budget.py`)**逐位相同**的量 ⇒ 判据(§4)不再只由脚本给。

| 件 | 路径 | 说明 |
|---|---|---|
| 空间定义 | [`apps/coffee-switch-actuator/space/cs-actuator.json`](../../../apps/coffee-switch-actuator/space/cs-actuator.json) | 16 成员 · 119 量 · 3 函数 · 10 判据 · 3 成员对 |
| 生成器 | [`apps/coffee-switch-actuator/tools/build_space.py`](../../../apps/coffee-switch-actuator/tools/build_space.py) | ★ 已与落库定义**同步**(2026-12-12):角色量拆分 · 对级 owner · `kind:"input"` · 读集收窄 · 版本戳钉内容哈希 |
| 行为实现 | [`kernel-rs/src/cs_v1.rs`](../../../kernel-rs/src/cs_v1.rs) | 三个行为(闭式两个 + 力学闭环一个) |
| 注册 | [`kernel-rs/src/fixtures.rs`](../../../kernel-rs/src/fixtures.rs) | `("cs.actuate","2.0")` `("cs.mount","2.0")` `("cs.supply","2.0")` + 库清单条目 |
| 对拍 | [`tools/validate/benchmark_cs.py`](../../../tools/validate/benchmark_cs.py) | 708 行 · 0 不通过 · 4 条负向测试全命中(退出码 0) |
| **规格** | [`conformance/fixtures.md`](../../../conformance/fixtures.md) **§12** | ★ 2026-12-12 **补写**:三个行为的 id/版本/作用域/读写集/语义/精确数值/失败分类/三态与见证点/**11 条缺口** |
| **用例** | [`conformance/cases/cs-*.json`](../../../conformance/cases/)(**12** 条)+ 同名快照 **12** 份 | ★ 2026-12-12 **补写**:正常 · 退化(判不了)· 输入源被写(装载期红)⇒ 套件 **144 → 156** |
| 契约 | [`apps/coffee-switch-actuator/MODEL.md`](../../../apps/coffee-switch-actuator/MODEL.md) | §3 行为语义 · §4 判据 · §6 接线清单 · §7 诚实的边界 |

---

## 1 · 三个行为各自做到哪一步

| 行为 | 作用域 | 写集 | 做到哪一步 | 状态 |
|---|---|---|---|---|
| `cs.supply@2.0` | 对级 `ble_power`(ble × power) | `latency` `avg_current` `battery_days` `energy_action` | **全算出来**(四项闭式:MODEL.md §3.3) | ✅ 已实现 |
| `cs.mount@2.0` | 对级 `bracket_machine`(bracket × machine) | `pad_force` `pad_press` `pad_deflect` `grip_margin` | **全算出来**(四项闭式:MODEL.md §3.2) | ✅ 已实现 |
| `cs.actuate@2.0` | 对级 `drive_machine`(drive × machine) | 17 个(见下) | **力学闭环整段算出来**(速度环/蠕行/波形面阻力/电机/传动/出力上限/接触力/越峰翻档/三道保护/堵转判据:MODEL.md §3.1 ①–⑨) | ✅ 已实现(内部自积分) |

### 1.1 `cs.supply@2.0` —— 四项闭式

```
latency       = (conn_interval_ms + app_latency_ms) / 1000        [s]
energy_action = v_in · i_run · t_action / converter_eff           [J]
avg_current   = i_run · t_action · actions_per_day / 86400 + i_sleep [A]
battery_days  = capacity_ah / avg_current / 24                     [天]
```

* `actions_per_day`(使用强度假设)与 `app_latency_ms`(App 侧延迟假设)带 `kind:"input"`(ADR-0059)
  ⇒ 外部给定 · 只读 · 不需要写者 · 能进读集 · 不参与依赖图;
* **`energy_action` 现在有写者了**(此前它挂在 `power` 的成员级量上且**没有任何行为写它** —— MODEL.md §8.1 登记的缺口)⇒ 写集补齐。

### 1.2 `cs.mount@2.0` —— 四项闭式

```
pad_force   = clamp_force / pad_count                              [N]
pad_press   = pad_force / pad_area                                 [Pa]
pad_deflect = pad_force / pad_k                                     [m]
grip_margin = μ · clamp_force / grip_need                           [无量纲]
```

### 1.3 `cs.actuate@2.0` —— 一次动作的整段评估(内部自积分)

* **为什么是"整段"**:空间的 `cmd_target` 语义就是"装载期覆盖 ⇒ **一个变体 = 一次动作**"
  ⇒ 行为一次调用把整段动作(接近 → 越峰翻档 → 回谷底)算完,写**终态**;
* **内部步长** `dt = 0.0002 s`、上限 `4 s` —— 与 `tools/budget.py` 的 `simulate()` **同口径**;
* 逐步语义见 MODEL.md §3.1 ①–⑨(速度环半速接近 / 离峰 `peak_width` 降到 12% 蠕行 ·
  波形面阻力 `F_slope + (F_detent − F_slope)·max(0, 1 − d/d_peak)` · 直流 `τ = K_t·(I_limit − I_free·ω/ω_free)` ·
  传动 `x(θ)`/`m(θ)` · `F_cap = min(η_gear·η_mech·τ_max/m_min, preload + k·限动簧)` ·
  `F = min(波形面阻力, 机构出力, 机械封顶)` · 越峰且力到门槛 ⇒ 翻档 · 三道保护 · 堵转判据)。

**derived 量清单**(运行期有、脚本没有 ⇒ 对拍行 `reference = None`):
`carriage_pos`(终态滑架位置)· `contact_force`(终态接触力)· `switch_state`(0 开位 / 1 关位)·
`phase`(0 待命 / 1 动作中 / 2 完成 / 3 堵转保护)· `motor_i`(终态电流)· `motor_omega`(终态角速度)。

---

## 2 · ★ 口径差异:运行期取值 ≠ 预算脚本取值

`tools/budget.py` 是**装载期之外的外部算式**(自己读定义、自己建模、自己判);
运行期是**内核里的 Rust 扩展**(能力式供给 · 写侧对账 · 数值域)。
⇒ 同一个物理模型有**两条独立实现** ⇒ 对拍**不是"自己跟自己比"**。
⇒ 差异有三条,**逐条登记**:

| # | 差异来源 | 影响的量 | 性质 | 处置 |
|---|---|---|---|---|
| **D1** | 脚本走**设计流程**:先把**反解出的**限流电流代回再仿真;运行期用**空间里声明的** `i_limit` 仿真,`i_limit_set` 只当**设计建议**产出(判据 C10 判的就是它) | `action_time` `peak_force` `damage_risk` `flip_margin` `stall_flag` | 参数取值路径不同(模型一样) | **登记**;对拍第三组把差量出来 |
| **D2** | ~~最坏值不在读集~~ **已闭合(G-1 · 2026-12-12)**:Lead 已把 `span_max`/`detent_force_max` 接进读集,实现真读真用 ⇒ 行程预算与力窗口**两侧同按最坏算** | `stroke_needed` **0.027 m** · `i_limit_set` **0.195 A**(两侧一致) | ~~缺口~~ **闭合** | — |
| **D3** | ~~保守档~~ **已闭合(G-2 · 2026-12-12)**:`geom_stop`/`grip_need_residual` 真读真用 ⇒ 夹持余量按**几何限位档**(残余反力 2.5 N)算,两侧同式 | `grip_margin` **3.840**(两侧一致) | ~~缺口~~ **闭合** | — |
| **D4** | ~~脚本缺活动期项~~ **已闭合(task-55 · 2026-12-12)**:`budget.py supply()` 补同一项(注释标明建模选择 = BLE 动作期间活跃)⇒ 两侧 `avg_current = 58.75 µA`、`battery_days = 1418.4 天` 逐位一致 | — | ~~差异~~ **闭合** | — |

### 2.1 对拍怎么证明"移植是忠实的"

`tools/validate/benchmark_cs.py` 跑**三组**:

| 组 | 运行期 | 脚本参考 | 期望 |
|---|---|---|---|
| **对齐组** | `i_limit` 被覆盖成脚本的取值 | `budget.evaluate()`(设计流程) | **逐位相同**(rel_diff = 0) |
| **声明组** | 空间里写的 `i_limit` | `budget.simulate()`(**同一** `i_limit`) | **逐位相同**(rel_diff = 0) |
| **D1 登记行** | 声明组 | `budget.evaluate()` | 差异**量出来**(不藏) |

⇒ 两条独立实现在**两个工作点**上逐位相同 ⇒ 差异**只可能**来自 D1/D2/D3。

### 2.2 实测(方案 A · 同步带 + N20 直流)

| 量 | 运行期(声明组) | 脚本 `simulate()`(同一 `i_limit`) | 脚本 `evaluate()`(设计流程) |
|---|---|---|---|
| `action_time` | 0.6882 s | **0.6882 s** | 0.6858 s(D1 差 0.35%) |
| `peak_force` | 3.49292 N | **3.49292 N** | 3.49253 N(D1 差 0.011%) |
| `f_cap` | 9.5 N | **9.5 N** | 9.5 N |
| `stroke_needed` | **0.027 m** | — | **0.027 m**(D2 闭合,两侧一致) |
| `i_limit_set` | **0.1947 A** | — | **0.1947 A**(D2 闭合,两侧一致) |
| `grip_margin` | **3.840** | — | **3.840**(D3 闭合,两侧一致) |
| `latency` / `energy_action` / `avg_current` / `battery_days` | 0.15 s / 2.8588 J / **58.75 µA** / **1418.4 d**(G-5:含活动期项 1.25 µA) | **同左** | **同左**(D4 闭合) |
| `force_margin_worst` | **0.1875**(最坏比值;task-55 新增) | — | **0.1875**(同口径) |
| `stroke_slack` | **0.003 m**(task-55 新增) | — | **0.003**(同口径) |
| `i_limit_ratio` | **1.4749**(task-55 新增) | — | **1.4749**(同口径) |

---

## 3 · ★ 显式登记的缺口(不算,就说)

> **纪律**:算不出来的**不用假实现糊过去** —— 登记成缺口,并写清"缺什么权威/机理"。

| # | 缺口 | 缺什么 | 影响 |
|---|---|---|---|
| G-1 | ~~D2~~ **已闭合(2026-12-12,task-52)**:读集由 Lead 接线,实现真读真用(`cs_v1.rs` simulate:`side = span_max/2 + …`、`f_lo = detent_force_max`) | — | **结论翻转**:stroke_needed 0.025→**0.027**;i_limit_set 0.129→**0.195**;force_margin 1.714→**0.1875** ⇒ C2 翻为**不成立**;C10 值变(0.1947 ≥ 0.132 仍成立) |
| G-2 | ~~D3~~ **已闭合(2026-12-12,task-52)**:实现按 `geom_stop ≥ 0.5 ⇒ 用 grip_need_residual` 两档算 | — | **结论翻转**:grip_margin 0.842→**3.840** ⇒ C8 翻为**成立** |
| G-3 | 真实 **μ(T)**(摩擦系数随温度) | 实验数据 | 夹持余量按常温常系数算(μ = 0.8 常量) |
| G-4 | 胶垫的**滞回/蠕变**(加载-卸载不同路径) | 实验数据 | `pad_deflect` 只按线性弹性算 |
| G-5 | **BLE 占空比**(已闭合,2026-12-12 task-52 + task-55):`i_active` 真读真用(内核),`budget.py supply()` 补同一项(task-55)⇒ avg_current 57.5→**58.75 µA**、续航 1449.3→**1418.4 天**,两侧逐位一致;**仍缺**(诚实登记):BLE 全天连接的真实占空比曲线无权威数据 ⇒ "动作期间活跃"是**建模选择**,不是实测 | 真实 BLE 功耗曲线 | 闭合(对拍口径);物理曲线仍缺 |
| G-6 | **电池内阻 / 自放电 / 温度效应** | 电芯实测数据 | `battery_days` 只按标称容量算(理想) |
| G-7 | **压指与波形面的接触力学**(摩擦、爬坡、抬起机构) | 实验/仿真权威 | 波形面阻力是**唯象曲线**(`F_slope + (F_detent − F_slope)·max(0, 1 − d/d_peak)`)⇒ 无摩擦、无爬坡 |
| G-8 | ~~表达不出来~~ **已闭合(2026-12-12,task-52)**:新增故障注入输入位 `switch_jammed`(`kind:"input"`,ADR-0059 口径:只读、不可写、不进依赖图);实现口径与 budget.py `--jam` 同式(脱扣阻力 → 1e6 N)⇒ ⑧⑨ 两道闸运行期可触发(单测 `jammed_switch_trips_stall_protection`:卡死 ⇒ flip 0 · stall 1 · phase 3 · 残余力 0) | — | 闭合;`cs-actuate-i-limit-infeasible`(推不动)与 jam(卡死)是**两个不同**工况,都各有运行期证据 |
| G-9 | 真实**电机特性**(力矩-转速曲线、温度、批次差) | 电机实测 | 直流机按 `τ = K_t·(I_limit − I_free·ω/ω_free)` 的线性摩擦地板算 |
| G-10 | ~~`k_t` 不自洽~~ **已闭合(2026-12-12,task-52)**:属性 `k_t` 从空间定义**删除**(生成器 build_space.py 同步;行为从来不用它,一直用输出侧自洽值 `tau_stall_out/i_stall` = 0.458,与 `tools/budget.py` 同口径) | — | 闭合 |
| G-11 | ★ **2026-12-13 更正**:梁挠曲链未进模型(**不是**「PA12 打印柱 8.0 mm」——那根件不在 BOM 里,是早期方案)⇒ 交付结构逐段结果见 layout-and-fixture.md §7(合计 0.230 mm/0.275°) | 见 MODEL.md §7 第 8 条 + 交付台账 A-5 | 越峰角度偏差**未建模**(数值取自布局稿手算)⇒ 方向已可判(乐观侧)+ 中支撑必须装 |

---

## 4 · ★ 顺带发现:**空间定义里两条判据的方向是反的**

> 这是**接线之后才暴露**的缺陷(此前内核只证"可装载",不判结论,所以没人看见)。

| 判据 | 空间定义里的写法 | MODEL.md §4 的意图 | 后果 |
|---|---|---|---|
| **C1 `flip_ok`** | `conf.criterion`(阈值 **≤** 0.5) | `flip_margin ≥ 0.5` | 运行期**越峰成功**(flip_margin = 1)反而判**不成立** ⇒ 与脚本的结论相反 |
| **C10 `i_limit_ok`** | `conf.criterion`(阈值 **≤** 0.132) | `≥ 1.1×空载电流` | 同样方向相反(部分变体因数值巧合而"碰巧"一致) |

⇒ **建议补丁**(Lead 决策 —— 改判据口径要**定义与 MODEL.md 一起改**):
`apps/coffee-switch-actuator/tools/build_space.py` 的 `CRITERIA` 表里,把
`flip_ok` 与 `i_limit_ok` 的 `impl` 从 `{"id": "conf.criterion", "version": "1.0"}`
改成 `{"id": "conf.min_criterion", "version": "1.0"}`(内核里 `conf.min_criterion` = "值 ≥ 阈值 ⇒ 成立"),
然后重建空间定义(生成器已与落库定义同步 ⇒ 重建即可)。
⇒ **本次没有改**:判据口径是**定义**的属性,且 MODEL.md §4 不在本次写域 ⇒ 登记在此,交 Lead 拍板。

---

## 5 · 对拍(tools/validate/benchmark_cs.py,退出码 0)

* **708 条对拍行** · **0 条不通过**;其中 **120 条**是判据结论对拍(内核的**四槽判定记录** ↔ 脚本 `judge()`);
* **28 条判据结论不同**,逐条归因:
  * **C1**(12 条)—— §4 的**方向缺陷**(待 Lead 修);
  * **C8**(12 条)—— **D3** 缺口;
  * **C2 / C10**—— **D2** 缺口;
* **4 条负向测试全部命中**:

| # | 负向测试 | 实测 |
|---|---|---|
| N1 | 把**输入源** `actions_per_day` 写进 `supply` 的写集 | 装载期红:`INPUT_SOURCE_WRITE` ✓ |
| N2 | 变体覆盖**输入源**的**值**(`i_sleep` ×10) | 运行期 `avg_current` 5.75e-05 → 2.375e-04(相对差 3.13 ⇒ 对拍抓到)✓ |
| N3 | 变体覆盖**不存在的量** | 装载期红(`OVERRIDE_UNKNOWN_QUANTITY`)✓ |
| N4 | 曲柄方案 E(行程不够 ⇒ 越不过峰) | 运行期与脚本**都**判"没越峰" ⇒ 不假绿 ✓ |

---

## 6 · `models/catalog.json` 的条目补丁建议(★ Lead 共享文件,**本次没改**)

> `models/catalog.json` 是 Lead 的共享文件 ⇒ 这里只给**补丁建议**(条目 id / kind / tier / domain / scope /
> reads / writes / spec / authority / supported …)。

```jsonc
// 追加三条(按 id 排序插入;字段与既有条目同形)
{
 "id": "cs.actuate", "version": "2.0", "kind": "function",
 "domain": "kinematics", "scope": "pair", "tier": "T2",
 "summary": "成员对级(drive×machine):力学闭环(速度环/蠕行/波形面阻力/出力上限/越峰翻档/堵转保护)",
 "reads": ["actuation_role", "carriage_pos", "contact_force", "switch_state", "flip_margin", "peak_force",
           "residual_force", "stall_flag", "action_time", "damage_risk", "phase", "motor_i", "motor_omega",
           "stroke_needed", "stroke_available", "f_cap", "force_margin", "i_limit_set", "mech", "motor_kind",
           "eta_gear", "eta_mech", "rpm_free", "tau_stall_out", "pulley_r", "pitch_r", "lead", "crank_r",
           "tongue_r", "stroke", "spring_k", "preload", "spring_travel_max", "park_lift", "clearance", "v_nom",
           "r_arm", "i_stall", "i_free", "i_limit", "inertia", "cmd_target", "span", "detent_force",
           "peak_width", "slope_force", "overrun", "force_break", "offset_front", "offset_left", "bar_height",
           "machine_depth", "keepout_front", "misfit_dx", "misfit_dz", "misfit_tilt"],
 "writes": ["carriage_pos", "contact_force", "switch_state", "flip_margin", "peak_force", "residual_force",
            "stall_flag", "action_time", "damage_risk", "phase", "motor_i", "motor_omega", "stroke_needed",
            "stroke_available", "f_cap", "force_margin", "i_limit_set"],
 "depends": [], "time_scope": "always", "unit": null,
 "authority": null,
 "spec": "docs/design/model-library/coffee-behaviors.md",
 "supported": true,
 "supported_reason": null,
 "tags": ["coffee", "actuation", "closed-loop"]
},
{
 "id": "cs.mount", "version": "2.0", "kind": "function",
 "domain": "fixtures", "scope": "pair", "tier": "T1",
 "summary": "成员对级(bracket×machine):夹持与漆面(胶垫力/压强/变形/夹持余量)",
 "reads": ["mounting_role", "pad_deflect", "pad_force", "pad_press", "grip_margin", "pad_count", "pad_k",
           "pad_area", "clamp_force", "paint_press_limit", "mu", "grip_need", "adj_x", "adj_z", "self_weight",
           "surface_paint"],
 "writes": ["pad_deflect", "pad_force", "pad_press", "grip_margin"],
 "depends": [], "time_scope": "always", "unit": null,
 "authority": null,
 "spec": "docs/design/model-library/coffee-behaviors.md",
 "supported": true,
 "supported_reason": null,
 "tags": ["coffee", "clamping", "paint"]
},
{
 "id": "cs.supply", "version": "2.0", "kind": "function",
 "domain": "electromagnetic", "scope": "pair", "tier": "T1",
 "summary": "成员对级(ble×power):指令延迟/单次能耗/日均电流/续航(四项闭式)",
 "reads": ["supply_role", "latency", "avg_current", "battery_days", "protocol", "conn_interval_ms",
           "app_latency_ms", "i_active", "i_sleep", "v_logical", "v_in", "v_motor", "v_logic", "capacity_ah",
           "converter_eff", "i_run", "t_action", "actions_per_day"],
 "writes": ["latency", "avg_current", "battery_days", "energy_action"],
 "depends": [], "time_scope": "always", "unit": null,
 "authority": null,
 "spec": "docs/design/model-library/coffee-behaviors.md",
 "supported": true,
 "supported_reason": null,
 "tags": ["coffee", "power", "ble"]
}
```

★ **另建议在 `gaps[]` 里补两条**(与本文件的 G-1/G-3 同口径):

```jsonc
{"domain": "kinematics",
 "name": "咖啡机:最坏跨度/最坏脱扣阻力不在行为读集里",
 "note": "cs.actuate@2.0 的读集缺 span_max 与 detent_force_max ⇒ 行程预算与力窗口只能按标称值算 ⇒ 运行期的 C2/C10 结论与 tools/budget.py 不同(见 docs/design/model-library/coffee-behaviors.md §3 G-1)"},
{"domain": "electromagnetic",
 "name": "BLE 功耗曲线与电池内阻",
 "note": "cs.supply@2.0 只按『动作电流摊到一天 + 睡眠电流』算日均电流(i_active 声明在读集里但没进模型);缺 BLE 占空比功耗曲线与电池内阻/自放电实测 ⇒ 续航偏乐观"}
```

---

## 7 · 装载/复检命令

```bash
# ① 行为库 + 内核全绿
~/.cargo/bin/cargo test --release --manifest-path kernel-rs/Cargo.toml

# ② 空间定义可装载(判据 ① PASS)
kernel-rs/target/release/definition_check \
  --space apps/coffee-switch-actuator/space/cs-actuator.json --variants /tmp/cs-variants

# ③ 生成器与落库定义逐字段一致(重建 = 文件不变)
(cd apps/coffee-switch-actuator && python3 tools/build_space.py --check)

# ④ 对拍(退出码 0;负向测试全命中)
python3 tools/validate/benchmark_cs.py
```

## 8 · 与外部算式的分工(**不变**)

* **运行期**(内核里的 `cs-v1`):给**状态量**与**判据结论**;
* **外部算式**(`tools/budget.py`):给**方案预算表**(12 个变体 × 10 条判据的横向对比);
  ⇒ 两边同源不同路 ⇒ **对拍**(`benchmark_cs.py`)是它们之间的**交叉核对**,不是重复。

---

## 9 · 规格与用例(2026-12-12 **补写**:把"实现先于规格"的逆序补回来)

> ★ **为什么有这一节**:三个行为是 **2026-12-12 先实现的**(本文件 §1–§5),
> **规格与 conformance 用例当时没做** ⇒ MODEL.md §6 第 3/4 步登记的就是这件事
> ⇒ **"实现先于规格"(逆序)**。
> ⇒ 本节(2026-12-12 补)把**规格**与**用例**补齐,并把**逆序这件事保留在案**:
> **规格是照实现补写的**,不是"先有规格再有实现"。

### 9.1 规格在哪

| 件 | 位置 | 内容 |
|---|---|---|
| **规格** | [`../../../conformance/fixtures.md`](../../../conformance/fixtures.md) **§12**(`cs-v1` 行为库) | 作用域/谓词(`actuation_role@pair` / `mounting_role@pair` / `supply_role@pair`)· **读集**(实现真读的 vs 落库定义**声明但不读**的)· **写集** · 时间作用域(`always`)· **判据三态与见证点要求** · ★ **11 条缺口逐条写明** · 精确数值 · 失败分类(`BAD_RESULT` / `NON_FINITE_VALUE` / `INPUT_SOURCE_WRITE`) |
| **用例** | [`../../../conformance/cases/`](../../../conformance/cases/)(**12** 条 `cs-*.json`)+ 同名快照 **12** 份 | 每个行为:**正常工况**(结论成立 + 见证点齐全)· **边界/退化**(参数非法 ⇒ `BAD_RESULT` ⇒ 判据落 **判不了**)· **输入源被写**(`INPUT_SOURCE_WRITE` ⇒ 装载期红) |
| **跑法** | `./kernel-rs/target/release/conformance --case cs-` | ★ 跑测器**按目录扫描** ⇒ 新用例**自动进套件**(**不靠登记**)⇒ 套件 **144 → 156**,实测 **156/156 通过** |

> ★ **用例里的空间是"缩减空间"**:落库定义 16 个成员里只有 5 个参与这三个行为
> (`drive` `machine` `bracket` `ble` `power`)⇒ 用例只带这 5 个
> ⇒ **读集/写集/判据/阈值与落库定义逐条一致,数值逐位相同**;
> 期望值是**手写**的(按 MODEL.md §3/§4 的算式),再与内核实测**对账** —— 对不上就不发文件。

### 9.2 用例逐条(★ 判据三态)

| 用例 | 钉住什么 | 三态 |
|---|---|---|
| `cs-actuate-flip-success` | 正常:越峰**成立**(`flip_margin = 1`)· `f_cap = 9.5 N` · `peak_force = 3.4929 N` · `action_time = 0.6882 s` · 无堵转 · 复位零残余力 | **成立** |
| `cs-actuate-stroke-nominal-span` | ★ **G-1 闭合后的翻转**:行程预算改按最坏 `span_max`(20 mm)⇒ `stroke_needed = 0.027 m` > 0.025 ⇒ C2 **不成立**(旧值 0.025 ⇒ 曾判成立) | **不成立**(翻转) |
| `cs-actuate-degenerate-illegal-param` | 退化:`stroke = 0` ⇒ `BAD_RESULT`(`reads/stroke`)+ `EMPTY_WINDOW` ⇒ **判不了** | **判不了** |
| `cs-actuate-i-limit-infeasible` | 边界:`i_limit = 0` ⇒ 堵转保护(`stall_flag = 1` · `phase = 3` · `motor_i = 1.2`)⇒ 越峰 **不成立** · 退出码 1 | **不成立** |
| `cs-mount-clamp-and-paint` | 正常:胶垫力 6.0 N · 压强 40 kPa ⇒ 漆面**成立** · 压缩量 0.1 m · 夹持余量 **3.84**(G-2 限位档) | **成立** |
| `cs-mount-grip-not-met` | ★ **G-2 闭合后的翻转**:几何限位档 ⇒ `grip_margin = 3.84 ≥ 1` ⇒ C8 **成立**(旧值 0.842 ⇒ 曾判不成立) | **成立**(翻转) |
| `cs-mount-degenerate-pad-k` | 退化:`pad_k = 0` ⇒ `BAD_RESULT`(`reads/pad_area`)⇒ **判不了** | **判不了** |
| `cs-supply-closed-form` | 正常:延迟 0.15 s · 能耗 2.8588 J · 日均电流 **58.75 µA**(G-5 活动期项 1.25 µA)· 续航 **1418.4 天** ⇒ 续航**成立** | **成立** |
| `cs-supply-degenerate-efficiency` | 退化:`converter_eff = 0` ⇒ `BAD_RESULT`(`reads/converter_eff`)⇒ **判不了** | **判不了** |
| `cs-actuate-input-source-write` | 装载期:写集塞输入源 ⇒ `INPUT_SOURCE_WRITE` | ——(装载期红) |
| `cs-mount-input-source-write` | 装载期:同上 | ——(装载期红) |
| `cs-supply-input-source-write` | 装载期:同上 | ——(装载期红) |

### 9.3 ★ 补写时**精确化**的一条(G-8)

§3 的 **G-8** 写的是「"开关卡死"(堵转演练)在空间定义里表达不出来 ⇒ ⑧⑨ 两道闸在运行期触发不了」。
**补写时实测出的精确边界**(已写进 §12.5 的 G-8):

| 工况 | 运行期能不能表达 | 实测 |
|---|---|---|
| **"开关卡死"**(波形面阻力无限大) | **不能** —— 空间里没有"阻力无限大"的输入(脚本有 `--jam`) | 脚本的 `--jam` 演练**没有运行期对应证据** |
| **"驱动推不动"**(`i_limit` 不足 ⇒ 电流顶在限流上**而且**滑架没动) | **能** | `i_limit = 0` ⇒ `stall_flag = 1` · `phase = 3` · `motor_i = 1.2` ⇒ **堵转闸被触发**(用例 `cs-actuate-i-limit-infeasible`) |

⇒ ⇒ **G-8 的说法要按这个精确边界读**:不是"⑧⑨ 触发不了",而是
**"'开关卡死'这个工况没有输入;'推不动'这个工况有输入、闸也真的会被触发"**。

### 9.4 ★ 补写时发现的**第二件**逆序代价:判据方向

落地稿 §4 登记过「C1 / C10 两条判据的方向是反的 ⇒ 待 Lead 修判据口径」。
**2026-12-12 补写时,落库定义与生成器已改成 `conf.min_criterion`(判 ≥)**
⇒ §12.4 把**方向**写进规格(C1/C4/C8/C10 = ≥ · 其余 = ≤)⇒ **方向再搞错一次就有用例顶着**。

### 9.6 ★ task-52 重建的判据阈值(诚实登记)

supply/mount/actuate 的**退化用例**旧定义里还有三条 case 专属判据
(`avg_current_ok` / `battery_days_ok` / `energy_ok` / `latency_ok`),旧 JSON 被本轮刷新覆盖、
**旧阈值无权威留痕** ⇒ 按工程口径重建并在此登记(不是考古复原):

| 判据 | 语义 | 重建阈值 | 依据 |
|---|---|---|---|
| `battery_days_ok` | 续航 ≥ 阈值(`conf.min_criterion`) | **30 天** | 与旧 expect 见证阈值逐位一致(有留痕) |
| `avg_current_ok` | 日均电流 ≤ 阈值(`conf.criterion`) | **60 µA** | 重建:9 V/2 A 适配器连续负载 0.45 A ⇒ 日均 60 µA 量级为合理上限 |
| `latency_ok` | 指令延迟 ≤ 阈值(`conf.criterion`) | **0.2 s** | 重建:BLE conn 30 ms + app 120 ms = 0.15 s ⇒ 0.2 s 为合理上限 |
| ~~`energy_ok`~~ | — | **已删** | 旧 13 条清单里有它,但**退化用例**的 13 条清单里没有 ⇒ 按旧清单逐 case 对齐(正常 12 条 / 退化 13 条,见快照 `unevaluated_criteria`) |

⇒ 若 Lead 手上有旧阈值的权威留痕,以那份为准替换(判据名与语义不变 ⇒ 替换只动 `params.threshold`)。

### 9.7 ★ task-55(2026-12-12):对拍口径统一 —— **改的是口径,不是物理**

对拍表(benchmark_cs.py)曾 144 行红 / 26 条判据结论不同;逐条归因后全是**口径分裂**,逐条修复:

| # | 口径变更 | 改了什么 | 依据 |
|---|---|---|---|
| K-1 | **`force_margin` 拆成两个量** | 内核恢复**标称**比值 `(f_cap − detent_force)/detent_force`(与脚本同名同义);新增 `force_margin_worst` = 最坏比值 `(f_cap − detent_force_max)/detent_force_max`(与 budget.py:430 同量同单位)。一个量扛两种口径 ⇒ 空间判据与脚本同名不同义 ⇒ 拆开就没有分裂 | 口径分裂修复;★ budget.py 的 `force_margin_worst` 实形是**比值**(不是任务描述里说的"绝对 N")⇒ 以 budget.py 实现为准 |
| K-2 | **空间判据 `force_margin_ok` 换基准量与阈值** | 改读 `force_margin_worst`、阈值 **0.0**(与脚本同名同义同阈值:"出力上限 ≥ 最坏脱扣阻力(8 N)")。旧口径读标称比值、阈值 1.0("出力上限 ≥ 2× 脱扣阻力")—— **无权威出处的工程要求** ⇒ 让位 | budget.py 同名判据 + note 原文;**设计余量提示**(登记,不判红):最坏脱扣阻力下出力余量比值只有 **0.1875**(绝对余量 1.5 N,相对最坏值 18.75%)⇒ 真要 2× 覆盖就得加大力簧/限流,那是**设计决策**不是判据 |
| K-3 | **空间判据 `stroke_ok` 换基准量** | 改读新派生量 `stroke_slack = stroke_available − stroke_needed` ≥ 0(与脚本"需要的行程 ≤ 有的行程"同义;框架判据只能"单量 vs 常数",旧常数 0.025 m 与脚本同名不同义) | budget.py `judge()/stroke_ok` |
| K-4 | **空间判据 `i_limit_ok` 方向修正 + 换基准量** | 改读新派生量 `i_limit_ratio = i_limit_set/(1.1×i_free)` ≥ 1(MODEL §4 / fixtures §12.4:C10 判 ≥;旧 conf.criterion(≤ 0.132) 方向相反,是 benchmark_cs JUDGE_CAUSE 里登记过的**定义缺陷**)。常数 0.132 只对基线直流(i_free=0.12)成立;步进 i_free=0.05 ⇒ 阈值随电机变 ⇒ 必须用比值 | MODEL.md §4;benchmark_cs JUDGE_CAUSE(定义缺陷:待修 ⇒ 已修) |
| K-5 | **budget.py 两处补齐** | ① `supply()` 补 BLE 活动期项(D4,见 §2);② `i_limit_ok` 下限(≥ 1.1×i_free)改为**全电机种类**成立 —— 旧"非直流 ⇒ 无条件成立"掩盖了 C/K 变体真不可行(实测 C=0.0255 A、K=0.0503 A 均 < 1.1×0.05 A);上限(≤ 堵转)仅直流保留(步进 holding torque 非热学堵转限 ⇒ 不检查,登记) | 物理事实:限流低于空载电流 ⇒ 电机转不起来,与种类无关 |
| K-6 | **对拍表重分类** | `grip_margin`/`stroke_needed`/`i_limit_set` 三行 gap → cross(缺口已闭合 ⇒ 两侧逐位相同,按容差判);新增 `force_margin_worst`/`stroke_slack`/`i_limit_ratio` 行;判据结论对拍改按**对齐组**(i_limit 用脚本反解值 ⇒ 与 budget.evaluate() 同一工作流;声明组的 D1 动态差异不再串进判据结论,它自有登记行) | 对拍口径 = 同工作流才能同结论 |

### 9.5 本轮**没做**的(诚实登记)

| # | 事项 | 原因 |
|---|---|---|
| 1 | 把 12 条用例并进 `kernel-rs/src/bin/gen_cases.rs` | 本轮**写域不含**它 ⇒ 用例是手写的(已在 §12.7 末尾登记为偏差) |
| 2 | `models/catalog.json` 的三条目录条目 | Lead 的共享文件 ⇒ 本轮**没改**(补丁建议见 §6) |
| 3 | 把 `span_max` / `detent_force_max` / `geom_stop` / `grip_need_residual` **加回读集** | 要改**空间定义** ⇒ Lead 决策(缺口 G-1 / G-2) |

