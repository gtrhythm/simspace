# lab-thermal —— 实验室热学/公用台(`lab.thermal-env.bench`)

> **状态**：**场景已落地** · 2026-11-24 · lab-twin 线
> **一句话**：一个实验台上摆 **4 台设备 + 加热源 + 冷却源 + 循环风扇 + 排风机 + 4 支温度传感器 + 配电**，
> 判据是 **局地温升上限 · 设备间互热裕度 · 功率余量 · 排风能力 · 传感器一致性**(外加一条风扇叶片受力上限)。
> **上游规格**：[`docs/design/lab-digital-twin.md`](../../../design/lab-digital-twin.md) §10.2。
>
> ★ **本场景的硬约束**：**只用库里已有的行为**(零新增夹具、零内核改动、零新增系统概念)⇒
> 它同时是对框架"库函数复用"的一次检验 —— 见 §7 的 `--library usage` 四段。
>
> **纪律**(照抄框架既有纪律，不新增)：
> ① **真源唯一**：数值只在 [`catalog/params.json`](../catalog/params.json)；
> ② **外部算式**：[`tools/budget.py`](../tools/budget.py) 只做算术，**不做时间步积分、不产判定记录**；
> ③ **每条结论配机检**：命令 + 日期 + 数字；
> ④ **诚实缺口**：做不到的写在 §8，**不藏**。

---

## 0. 边界(先划清)

| 维度 | **在边界内** | **不在边界内**(明确排除) |
|---|---|---|
| 空间 | 一张实验台 + 台上的设备 + 公用(供电/风/排风) | 整间实验室、楼体气流、洁净室等级 |
| 物理 | 一维平流(风道)· 邻座互热(关系对)· 电功率账 · 排风能力 | 二维/三维流场、辐射、凝结、噪声 |
| 时间 | 稳态附近的 **1 s 工况窗口**(100 个 0.01 s 子步) | 长时间漂移、启停瞬态、故障传播 |
| 判据 | 5 条主判据 + 1 条附加 | 洁净度/振动/EMC 等其它域 |

> ★ **这是"概念实验室"**：参数是**占位值**(见 [`catalog/params.json`](../catalog/params.json) 的 `provenance`)，
> 结论只对"这套参数 + 这套模型"成立 ⇒ **不等于"某个真实房间成立"**。

---

## 1. 功能 → 设备 → 接口 → 判据(**映射表**)

> 左边接 [`docs/design/lab-digital-twin.md`](../../../design/lab-digital-twin.md) §2 的功能清单，
> 右边落到本场景**实际跑出来的**判据记录。

| 功能(§2) | 设备(成员) | 接口形态(框架里的量) | 判据(记录里的 id) | 用的库条目 |
|---|---|---|---|---|
| **E1** 温湿度在带内 | 设备列 `dev_01..04` · 风扇 `fan_01` · 温度传感器 `sensor_01..04` | 成员对级量 `temp_rise@pair`(风道)· `sensor_deviation@pair`(探头对) | `local_temp_rise_ok` · `sensor_agreement_ok` | `conf.air_flow` · `conf.formula` · `conf.criterion` |
| **E2** 供电容量 | 配电 `power_01` · 机架 `rack_01` · 设备列 | 成员对级量 `power_headroom@pair`(回路对) | `power_headroom_ok` | `conf.formula` · `conf.min_criterion` |
| **E3** 排风/散热 | 排风机 `exhaust_fan_01` · 机架(排风口) | 成员对级量 `exhaust_margin@pair`(排风对) | `exhaust_margin_ok` | `conf.channel` · `conf.formula` · `conf.min_criterion` |
| **E4** 邻座串扰(热) | 设备列的**邻座关系对**(装载期声明) | 成员对级量 `cross_heat@pair` · `cross_heat_total@pair` | `cross_heat_ok` | `conf.cross_heat` |
| **E3 附** 风扇不过载 | 风扇 `fan_01` | 成员对级量 `blade_load@pair` | `blade_load_ok` | `conf.fan_force` · `conf.criterion` |
| **I4** 结论可复核 | 全部 | 判定记录四槽(结论/见证点/依赖/未覆盖) | 全部 6 条 | —— |

★ **未覆盖的功能域**：§2 的 C(控制)、S(样品流)、I1–I3、A(分析)在本场景**没有对应设备** ⇒
本场景**只回答 E 域(环境)+ 一条 I4**。这不是遗漏，是**边界声明**(见 §8)。

---

## 2. 空间定义(生成物,不是手写的)

> 真源：[`catalog/params.json`](../catalog/params.json) ⇒ 生成器：[`tools/build_space.py`](../tools/build_space.py)
> ⇒ 产物：[`space/lab-thermal.json`](../space/lab-thermal.json)。

| 段 | 规模 | 说明 |
|---|---|---|
| 成员 | **14** | 机架 · 配电 · 循环风扇 · 排风机 · 加热源 · 冷却源 · 设备 4 台 · 温度传感器 4 支 |
| 成员对 | **13** | 风道 4 · 排风 1 · 邻座 3 · 探头 4 · 回路 1 |
| 函数 | **8** | 5 条库行为 + 3 条声明式公式 |
| 判据 | **6** | 5 条主判据 + 1 条附加 |
| 对级属性 | **70** | 装配件(风道几何/阻力/发热量/需求/耦合/读数…) |

### 2.1 行为与它的作用域谓词

| 函数 | 库条目 | 作用域谓词 | 读 → 写 |
|---|---|---|---|
| `fan_curve` | `conf.fan_curve@1.0` | 成员 · `in_group("fan")` | `rpm@member` → `fan_flow@member` · `fan_dp@member` |
| `channel` | `conf.channel@1.0` | 成员对 · `path_role == "path"` | `fan_dp@member` · `part_role@member` · `channel_R@pair` → `path_dp@pair` · `path_flow@pair` |
| `air_flow` | `conf.air_flow@1.0` | 成员对 · `duct_role == "duct"` | `path_flow` · `v` · `temp_rise` · `air_dt` · `path_length` · `path_area` · `core_heat` · `rho` · `cp` → `v@pair` · `temp_rise@pair` |
| `fan_force` | `conf.fan_force@1.0` | 成员对 · `duct_role == "duct"` | `v` · `cd` · `rho` · `blade_area` → `blade_load@pair` |
| `cross_heat` | `conf.cross_heat@1.0` | 成员对 · `nbr_role == "neighbor"` | `core_temp@member` · `coupling@pair` · `cross_heat_total@pair` → `cross_heat@pair` · `cross_heat_total@pair` |
| `exhaust_margin` | `conf.formula@1.0` | 成员对 · `exh_role == "exhaust"` | `path_dp` · `channel_R` · `exh_flow_need` → `exhaust_margin@pair` |
| `sensor_deviation` | `conf.formula@1.0` | 成员对 · `sense_role == "sensor"` | `reading_a` · `reading_b` → `sensor_deviation@pair` |
| `power_headroom` | `conf.formula@1.0` | 成员对 · `power_role == "power"` | `branch_capacity` · `branch_load` · `diversity` → `power_headroom@pair` |

> ★ **三条声明式公式**(带量纲，`params.inputs.<名>.dim` 必须与定义层声明**同一个单位**)：
> `dp / R - need`(m³/s)· `abs(ra - rb)`(K)· `cap * diver - load`(W)。
>
> ★ **为什么每个行为有专属的角色量**(`path_role` / `duct_role` / `nbr_role` / `sense_role` / `exh_role` / `power_role`)：
> 框架规矩是**同层两个行为的读写集不能相交**(相交 ⇒ `LAYER_CONFLICT`)⇒ 角色量必须**一个行为一个**。

### 2.2 三条**跨成员**的量怎么办(派生规则,只有一份)

| 量 | 规则 | 为什么不能写在库里 |
|---|---|---|
| `core_heat@pair` | 设备功率 + 服务它的加热源发热 − 服务它的冷源制冷 | 一维平流夹具的 `core_heat` 是**对级属性** ⇒ 跨成员的加热/冷源只能**折进去**(集中热源代理模型) |
| `branch_load@pair` | Σ 设备 + 加热源 + 冷源 + 两台风机的电功率 | 库里**没有跨成员求和**的行为 ⇒ 台面总负载在**生成期**由真源汇总 |
| `exh_flow_need@pair` | `branch_load / (ρ·cp·ΔT_allow)` | 同上(需求量是派生量) |

> ★ 派生规则的**唯一出处**在 [`tools/budget.py`](../tools/budget.py) 的 `derive()` ⇒
> 生成器与外部算式调**同一个函数** ⇒ 两边不会各算各的。
> ⇒ **代价**见 §8(诚实缺口 ⑧)。

---

## 3. 外部算式与内核实跑的对账(核心纪律)

> **口径**：外部算式用**闭式**；内核用**逐步松弛累加**(100 个子步)。
> ⇒ 两者**末位会有浮点差**(结合律)⇒ 对照用容差 `1e-9`，**差值如实记账**。

| 量 | 闭式(外部算式) | 内核 | 差 |
|---|---|---|---|
| 风道流量 `path_flow` | `k_fan·rpm² / channel_R` | `conf.channel` | **0**(同一条除法) |
| 末态风速 `v` | `v_∞·(1−(1−dt/L)^N)` | `conf.air_flow` 松弛 100 次 | `~1e-15` |
| 局地温升 `temp_rise` | `N·dt·Q/(ρ·V̇·cp)` | `conf.air_flow` 累加 100 次 | `~1e-16` |
| 互热 `cross_heat` | `coupling·|ΔT|` | `conf.cross_heat` | **0** |
| 功率余量 | `cap·diver − load` | `conf.formula` | **0** |
| 排风裕度 | `dp/R − need` | `conf.formula` | **0** |
| 探头偏差 | `|ra − rb|` | `conf.formula` | **0** |

**实测(2026-11-24)**：`bash apps/lab-thermal/run/run.sh run`
⇒ **36 次内核实跑 · 102 条判定记录 · 失败项 0 · 与外部算式不一致 0 条(容差 1e-9)**。
逐条对照结果落在 `run/out/kernel-run-summary.json` 的 `compare` 段(每条记录含内核值/预算值/差值/结论)。

---

## 4. 变体矩阵(**装载期覆盖**,不是新代码)

| 变体 | 改了什么(覆盖的量) | 预期翻转 | 实测结论分布 |
|---|---|---|---|
| `A-baseline` | —— | 基准全成立 | **成立 17** |
| `B-fan-low` | `rpm@member:fan_01` 30 → 12 | 局地温升放大 6.25 倍 | 成立 13 / **不成立 4** |
| `C-tight-spacing` | `coupling@pair:nbr_01..03` 0.35 → 0.90 | 邻座互热放大 2.57 倍 | 成立 14 / **不成立 3** |
| `D-exhaust-off` | `rpm@member:exhaust_fan_01` 30 → 0 | 排风能力归零 | 成立 16 / **不成立 1** |
| `E-sensor-drift` | `reading_b@pair:sense_03` +1.35 K | 传感器一致性越限 | 成立 16 / **不成立 1** |
| `F-overload` | `power_draw@member:dev_03` 250 → 900(连带 `core_heat`/`branch_load`/`exh_flow_need`) | 功率余量转负 ⇒ 排风需求也跟着超 | 成立 14 / **不成立 3** |

> ★ 变体文件在 [`variants/`](../variants/)；每个文件是**属性覆盖表**(`<量名>@<归属模式>:<作用对象>`)，
> 由生成器从 [`tools/budget.py`](../tools/budget.py) 的变体表产出 ⇒ 变体表**只有一份**。
> ★ **派生量跟着变**：改了设备功率 ⇒ `core_heat`/`branch_load`/`exh_flow_need` 一并覆盖
> (否则变体内部就自相矛盾了)⇒ 生成器负责这层联动。

---

## 5. **depth 分层**(框架既有词汇：`depth` = 建模深度，**不是**可信度分级)

> 分层依据：[`docs/design/lab-digital-twin.md`](../../../design/lab-digital-twin.md) §9.1/§9.2 的
> `lab.thermal-env` 约束包。

| depth | §9.2 对该域的要求 | 本场景 | 说明 |
|---|---|---|---|
| **0** 整体 | 功率冗余 / 温带 | ✅ **做了** | `power_headroom_ok`(回路余量 + 同时系数)· `local_temp_rise_ok`(温带)· `exhaust_margin_ok`(排风带走台面总发热) |
| **1** 子系统 | 热预算 / 温漂 | 🟡 **做了一半** | 热预算 ✅(逐条风道的 `core_heat` 与温升)· **温漂 ✖**(温度是**工况给定的常量**(`core_temp@member` 是属性),不是状态 ⇒ 没有"随时间漂移"的模型) |
| **2** 组件 | 结温 / 风量 | 🟡 **做了一半** | 风量 ✅(`path_flow` · `v` · `blade_load`)· 结温 ⚠(**没有真正的结温模型**:只有风道出口空气温升) |
| **3** 接口 | 导热 / 接触热阻 | ❌ **没做** | 库里**没有导热/接触热阻的行为** ⇒ 设备内部(芯 → 壳 → 空气)的热阻链**没建** ⇒ 见 §8 缺口 ⑦ |
| **4** 单件 | 翅片几何 / 材料 | ❌ **没做** | 本场景的"单件"是风扇与风道的**规格参数**,不是几何件 ⇒ 翅片/滤网/导热垫**不在建模范围内** |

★ **单调包含**：本场景是**一个扁平的空间**(depth 0 的约束包 + 一部分 depth 1/2)，
不是"逐层下钻"的链 ⇒ **depth 0 的三条约束在所有 depth 上都在跑**
(`local_temp_rise_ok` / `power_headroom_ok` / `exhaust_margin_ok` 每次实跑都判)，
符合 §9.2 的"往细里钻不能丢掉上层约束"。

★ **为什么停在 depth 2**：再往下(depth 3/4)需要**新的库条目**(导热/接触热阻/翅片几何)，
而本场景的硬约束是**零新增行为** ⇒ 停在这里，并把缺口写进 §8 与框架的缺口台账。

---

## 6. 机检(命令 · 日期 · 数字)

> 日期 = **2026-11-24**。机检脚本：[`tools/check_lab_thermal.sh`](../tools/check_lab_thermal.sh)。

| # | 检查 | 命令 | 结果 |
|---|---|---|---|
| 1 | 空间定义能装载 + 内核实跑零失败 | `bash apps/lab-thermal/run/run.sh run` | **36 次实跑 · 102 条记录 · 失败 0** |
| 2 | 判定记录四槽齐全 | 同上(读 `kernel-run-summary.json`) | **36/36** 条记录都是 结论+见证点+依赖+未覆盖 |
| 3 | 结论分布 | 同上 | **成立 90 / 不成立 12 / 判不了 0** |
| 4 | 变体数 | `ls apps/lab-thermal/variants/*.json` | **6**(≥3) |
| 5 | 预算 vs 实跑 | `run.sh run` 的 `compare` 段 | **不一致 0 条**(容差 1e-9) |
| 6 | 库复用四段 | `simspace-kernel --library usage --request <f>` | `declared_but_unused = []` · `called_but_undeclared = []` |
| 7 | 注册表 ⇄ 清单 | `simspace-kernel --library check` | 退出码 **0** |
| 8 | 生成物一致 | `python3 tools/build_space.py --check` | **一致 ✓** |
| 9 | 参数组齐全 + 证据级 | `tools/check_lab_thermal.sh` | A/B/C 三级都有登记 |
| 10 | 项目级机检全绿 | `bash apps/lab-thermal/tools/check_lab_thermal.sh` | **全绿**(见 §6.1) |

### 6.1 机检全绿的输出(实测)

```
L1 · 参数真源 / 生成物一致      ✓ params.json 参数组齐全 · ✓ provenance 含 A/B/C 级证据
                               ✓ 空间定义可解析: 成员 14 · 函数 8 · 判据 6(≥5)
                               ✓ 生成物与参数真源一致 · ✓ 变体 ≥ 3 条 (实际 6)
L2 · 内核实跑(四槽判定记录)      ✓ 内核实跑 36 次 · ✓ 判定记录 102 条 · ✓ 零失败
                               ✓ 四槽齐全 · ✓ 无『判不了』 · ✓ 与外部算式逐条一致
L3 · 库复用取证                 ✓ 台账四段齐 · ✓ declared_but_unused=[] · ✓ called_but_undeclared=[]
                               ✓ --library check 通过
L4 · 文档 / depth 分层 / 诚实缺口 ✓ 文档含功能映射/depth/诚实缺口/机检 · ✓ 实例表模板齐全
结果                            全绿 —— L1–L4 全部满足
```

---

## 7. 库复用取证(**`--library usage` 四段,原文**)

> 命令：
> ```bash
> kernel-rs/target/release/simspace-kernel --library usage \
>   --request apps/lab-thermal/run/out/A-baseline.local_temp_rise_ok.request.json
> ```

### 7.1 单个请求的台账(原文)

```json
{
  "declared": [
    { "id": "conf.fan_curve",  "version": "1.0" },
    { "id": "conf.channel",    "version": "1.0" },
    { "id": "conf.air_flow",   "version": "1.0" },
    { "id": "conf.fan_force",  "version": "1.0" },
    { "id": "conf.cross_heat", "version": "1.0" },
    { "id": "conf.formula",    "version": "1.0" },
    { "id": "conf.criterion",  "version": "1.0" },
    { "id": "conf.min_criterion", "version": "1.0" }
  ],
  "called": [
    { "id": "conf.air_flow",   "version": "1.0", "kind": "function",  "calls": 100, "failures": 0 },
    { "id": "conf.channel",    "version": "1.0", "kind": "function",  "calls": 100, "failures": 0 },
    { "id": "conf.criterion",  "version": "1.0", "kind": "criterion", "calls": 4,   "failures": 0 },
    { "id": "conf.cross_heat", "version": "1.0", "kind": "function",  "calls": 100, "failures": 0 },
    { "id": "conf.fan_curve",  "version": "1.0", "kind": "function",  "calls": 100, "failures": 0 },
    { "id": "conf.fan_force",  "version": "1.0", "kind": "function",  "calls": 100, "failures": 0 },
    { "id": "conf.formula",    "version": "1.0", "kind": "function",  "calls": 300, "failures": 0 }
  ],
  "declared_but_unused": [ "conf.min_criterion@1.0" ],
  "called_but_undeclared": [],
  "run_exit_code": 0
}
```

> ★ **口径提醒(不是取巧,是事实)**：**一个请求只判一条判据** ⇒
> 这个请求里 `conf.min_criterion` 出现在 `declared_but_unused` —— 它是**请求期**的事实
> (本请求判的是上限判据 `conf.criterion`)，**不是场景期**的事实。
> ⇒ **场景期的结论要把全部 36 个请求的台账取并集**。

### 7.2 场景级台账(36 个请求取并集,原文)

> 由 [`tools/library_usage.py`](../tools/library_usage.py) 产出，落盘 `run/out/library-usage.json`
> (每个请求的原始台账也逐个留档在 `run/out/library-usage/`)。

```json
{
  "requests": 36,
  "declared": [
    { "id": "conf.air_flow",      "version": "1.0", "declared_in_requests": 36 },
    { "id": "conf.channel",       "version": "1.0", "declared_in_requests": 36 },
    { "id": "conf.criterion",     "version": "1.0", "declared_in_requests": 36 },
    { "id": "conf.cross_heat",    "version": "1.0", "declared_in_requests": 36 },
    { "id": "conf.fan_curve",     "version": "1.0", "declared_in_requests": 36 },
    { "id": "conf.fan_force",     "version": "1.0", "declared_in_requests": 36 },
    { "id": "conf.formula",       "version": "1.0", "declared_in_requests": 36 },
    { "id": "conf.min_criterion", "version": "1.0", "declared_in_requests": 36 }
  ],
  "called": [
    { "id": "conf.air_flow",      "version": "1.0", "kind": "function",  "calls": 3600,  "failures": 0 },
    { "id": "conf.channel",       "version": "1.0", "kind": "function",  "calls": 3600,  "failures": 0 },
    { "id": "conf.criterion",     "version": "1.0", "kind": "criterion", "calls": 90,    "failures": 0 },
    { "id": "conf.cross_heat",    "version": "1.0", "kind": "function",  "calls": 3600,  "failures": 0 },
    { "id": "conf.fan_curve",     "version": "1.0", "kind": "function",  "calls": 3600,  "failures": 0 },
    { "id": "conf.fan_force",     "version": "1.0", "kind": "function",  "calls": 3600,  "failures": 0 },
    { "id": "conf.formula",       "version": "1.0", "kind": "function",  "calls": 10800, "failures": 0 },
    { "id": "conf.min_criterion", "version": "1.0", "kind": "criterion", "calls": 12,    "failures": 0 }
  ],
  "declared_but_unused": [],
  "called_but_undeclared": []
}
```

> ★ **这一格能判的事**：**这个场景用了库里的 8 条行为，一条"声明了却一次没跑"也没有**，
> 也**没有"跑了却没声明"的** ⇒ 本场景**确实是"库复用"而不是"自己重写一遍"**。
>
> ★ **顺带记一个口径**：`conf.formula` 的 10800 次调用 = 3 条公式 × 36 个请求 × 100 个子步。

---

## 8. 诚实缺口(**做不到的,不藏**)

| # | 缺口 | 严重度 | 现在的替代说法 | 怎么补 |
|---|---|---|---|---|
| ① | **全部数值是占位/估计**：设备功率、额定温度、耦合系数、回路容量、同时系数、排风允许温升、全部判据阈值 | **高** | `provenance` 里逐项标了 A/B/C/待 + 出处 + "怎么知道" | L1：实地盘点 + 计量(见 [`docs/lab/README.md`](../../../lab/README.md) 的实例表) |
| ② | **邻座耦合系数 `coupling` 没有材质律** | **高** | 一个无量纲占位(0.35 / 0.90 两档) | 新增一条"间距 → 耦合"的声明式公式(要扩库 ⇒ 走缺口台账) |
| ③ | **设备温度是"工况给定"的常量**，不是状态 | 中 | `core_temp@member` 是属性 ⇒ 没有升温过程、没有温漂 | 需要"热容 + 热阻"的行为(库里没有) |
| ④ | **没有"测量链"**：传感器一致性只判**两支探头示值之差**(校准/漂移口径)，**不含**动态滞后、不含"测量 = 真值 + 偏置 + 噪声" | 中 | 判据名 `sensor_agreement_ok` 刻意叫"一致性"而不是"准确性" | 库里有 `le.projector_pose`（测量 = 真值 + 偏置 + 噪声）但它是**激光头专用** ⇒ 需要一条**通用观测行为**(库条目级缺口) |
| ⑤ | **风机关机(rpm=0)时温升判据会"假通过"**：夹具在热容为 0 时把 `temp_rise` 留在 0 ⇒ 温升上限判据成立 | 中 | 本场景**不用 rpm=0 做循环风扇变体**(改用降速)，避免踩这个坑 | 夹具语义问题(要改库 ⇒ 缺口台账)；本场景绕开并记录 |
| ⑥ | **台面总负载/风道发热量/排风需求是"生成期派生"**，不是内核里的运行期量 | 中 | 派生规则只有一份(`budget.derive()`)，生成器与外部算式共用 | 需要"跨成员求和"的行为(库里没有) |
| ⑦ | **depth 3/4 没做**：导热/接触热阻/翅片几何 | 中 | 明确停在这里(本场景硬约束 = 零新增行为) | L3/L4：扩库 ⇒ 缺口台账 |
| ⑧ | **判据没有作用域字段** ⇒ "判谁"是**请求期**决定的 | 低 | 跑测脚本按"谁拥有这个量"算 targets(与 telehand 同一口径)；本场景 6 条判据的作用对象**互不重叠** | 框架层缺口(判据需要作用域) |
| ⑨ | **只覆盖 E 域**：C/S/A 域与 I1–I3 没有设备 | 低 | 边界声明(§0) | 后续场景(§10.1/§10.3) |
| ⑩ | **二维/三维流场、辐射、长时间漂移、故障传播**全无 | 低 | 边界声明(§0) | 需要新的机制级能力(L3/L4) |

> ★ ⑩ 与 [§4 的机制级缺口](../../../design/lab-digital-twin.md)是一回事 ⇒
> 本场景**没有**去碰"失效语义/标定语义/跨场景世界模型"这三类缺口(它们属于 L3/L4 的 ADR 候选)。

---

## 9. 下一步(按"能立刻减少不确定性"排序)

| # | 做什么 | 消掉哪个缺口 | 成本 |
|---|---|---|---|
| 1 | 用 [`docs/lab/README.md`](../../../lab/README.md) 的实例表填**一个真实房间** | ① | 一次盘点 + 计量 |
| 2 | 用**两个已知功率的加热块**做一次互热标定 ⇒ 得到 `coupling` 的实测值 | ② | 两件小事 + 一次量测 |
| 3 | 把 `targets` 的六个阈值和**实验室 SOP** 对齐(谁定的、依据什么) | ① | 一次评审 |
| 4 | 给框架提一条**通用观测行为**的库条目级缺口(测量 = 真值 + 偏置 + 噪声) | ④ | 一条 ADR 候选 |
| 5 | 评估"跨成员求和"是否值得做成一条库行为 | ⑥ | 一条 ADR 候选 |
