# 咖啡机开关执行器 —— 模型契约(MODEL · v2)

> **这份文件是契约**:空间定义(`space/cs-actuator.json`)、行为语义、判据、变体都按它写。
> 改这份 ⇒ 定义与算式**一起改**。
>
> **v2 的触发**:需求方给出了真实几何(顶面开关 / 离前缘 25 mm / 离左缘 30 mm /
> 横杆高 40–50 mm / 开关活动范围 15–20 mm / 机器纵深 300 mm)⇒
> **机构族整个换掉**:从"旋转 → 小位移"改成"**直线滑块 + 25 mm 行程 + 沿波形面过峰翻档**"。
>
> 上位文档:[`README.md`](./README.md)(总览 · **要你拍板的清单**)·
> [`docs/decision-table.md`](./docs/decision-table.md)(方案对比)·
> [`docs/force-and-tolerance-budget.md`](./docs/force-and-tolerance-budget.md)(数字预算)·
> [`docs/layout-and-fixture.md`](./docs/layout-and-fixture.md)(布局与夹持)·
> [`docs/drive-and-transmission.md`](./docs/drive-and-transmission.md)(传动与电机)·
> [`docs/electrical-and-control.md`](./docs/electrical-and-control.md)(电气与控制)。

---

## §0 建模约定

| # | 约定 | 理由 |
|---|---|---|
| **C1** | **长度一律 SI**(m),时间 s,力 N,能量 J,功率 W,压强 Pa | 框架的量纲检查按基单位走 |
| **C2** | **每个真实零件 = 一个成员**;不变的规格 = **属性**(只读),会变的 = **变量**(写者唯一) | 框架的第一性 |
| **C3** | **跨成员的影响挂在成员对上**;力学闭环折进**一个**行为 | 依赖图必须无环(照抄 `le.axis_closed_loop`) |
| **C4** | **属性 = 装配与选型**;**变量 = 状态**;**参数覆盖只能改属性** | 换电机/换传动/换行程 = 一行覆盖 |
| **C5** | **力是"能力"而不是"结果"**:`F_cap` 由扭矩上限与力臂决定,**与固件无关** | ★ 安全底线:固件全错也拨不坏 |
| **C6** | **三个位置靠"示教标定",不靠计算** | 开关几何因机型/批次而异 ⇒ 峰位必须标定 |
| **C9** | **★ 按"最坏情况"设计,不按标称**:行程按 `span_max`、力窗口下限按 `detent_force_max` | 需求方:"波形几何应该做成可调" ⇒ 型号差异靠**换档 + 标定**,不靠量 |
| **C10** | **★ 三层可调**:位置(端挡长圆孔 + 标定)· 力(机械限位块档 + `R_ILIM` 档,**串联取小**)· 顺应(压指软硬 + 蠕行自动学) | 一套硬件吃下 15–20 mm 跨度 / 3–8 N 阻力 / 4–9 mm 凸出高度 |
| **C7** | **安培 / 伏 / 欧姆 / 弧度 / 牛顿米 不在量纲词表** ⇒ 一律 `dim: null`,单位在本文注明 | 照抄激光雕刻机的做法 |
| **C8** | **复位 = 滑块回谷底 + 压指被抬起** ⇒ 残余力 0 | 需求方:"不给它任何方向的力" |
| **C11** | **输入源(`kind: "input"`)= 外部给定、不是任何行为算出来的量**:只读 · **不需要写者** · 能进读集 · 不参与依赖图 | 区分"**输入假设**"与"**物理结论**"(ADR-0059) |

---

## §1 成员与关系对

### 1.1 成员(5 个)

| id | group | 是什么 | 关键属性 | 关键变量 |
|---|---|---|---|---|
| `drive` | `drive` | **驱动总成**:电机 + 减速 + 传动(同步带/齿条/丝杠)+ **滑架(横杆)** + **弹性压指** | `mech` `gear_ratio` `eta_gear` `eta_mech` `rpm_free` `tau_stall_out` `pulley_r` `pitch_r` `lead` `crank_r` `stroke` `spring_k` `preload` `spring_travel_max` `park_lift` `clearance` `v_nom` `r_arm` `k_t` `i_stall` `i_free` `i_limit` `inertia` `motor_kind` `cmd_target` | `carriage_pos` `contact_force` `switch_state` `flip_margin` `peak_force` `residual_force` `stall_flag` `action_time` `damage_risk` `phase` `motor_i` `motor_omega` + 派生量 |
| `machine` | `machine` | **咖啡机 + 它的波形面开关** | `span` `detent_force` `peak_width` `slope_force` `overrun` `force_break` + 布局 `offset_front` `offset_left` `bar_height` `machine_depth` `keepout_front` + 误差 `misfit_dx/dz/tilt` | —— |
| `bracket` | `support` | **支架/夹持脊**(胶垫隔漆) | `pad_count` `pad_k` `pad_area` `clamp_force` `paint_press_limit` `mu` `grip_need` `adj_x` `adj_z` | `pad_deflect` `pad_force` `pad_press` `grip_margin` |
| `ble` | `comms` | **蓝牙模块** | `protocol` `conn_interval_ms` **`app_latency_ms`(输入源)** `i_active` `i_sleep` | `latency`(在 `ble_power` 对上) |
| `power` | `power` | **供电** | `v_in` `v_motor` `v_logic` `capacity_ah` `converter_eff` `i_run` `t_action` **`actions_per_day`(输入源)** | ——(三个电气量都在**对级 `ble_power`** 上,见 §1.2) |

### 1.2 关系对(3 个)

| id | 成员对 | 语义 | 关键对级量 |
|---|---|---|---|
| `drive_machine` | (`drive`, `machine`) | **力学闭环**:电机 → 传动 → 滑架 → 压指 → 波形面 → 越峰翻档 | `actuation_role` `carriage_pos` `contact_force` `switch_state` `flip_margin` `peak_force` `residual_force` `stall_flag` `action_time` `damage_risk` `phase` |
| `bracket_machine` | (`bracket`, `machine`) | **夹持与漆面** | `mounting_role` `pad_deflect` `pad_force` `pad_press` `grip_margin` |
| `ble_power` | (`ble`, `power`) | **指令与电** | `supply_role` `latency` `energy_action` `avg_current` `battery_days` |

---

## §2 机构原理(这一轮的核心)

```
  波形面(顶面上那个"波动"的开关):

        ╱╲              ╱╲
       ╱  ╲____________╱  ╲        ← 两个"峰"= 两个翻档点
      开位峰            关位峰        ← 峰之间是"谷底"= 中位(复位位)
        │                │
        └──── 跨度 span 15~20 mm ────┘

  滑架(横杆)在导轨上前后走,带着压指从上方压住波形面:

      横杆/滑架  ─────────────────────  ← 离开关面 40~50 mm
                    │ 压指(40.5 mm)
                    │  ├ 竖直跟随弹簧(贴着波形起伏)
                    ▼ 硅胶垫(柔性接触面)
                 ╱╲      ╱╲
                ╱  ╲____╱  ╲
```

| 动作 | 滑架做什么 | 开关发生什么 | 结束时压指 |
|---|---|---|---|
| **开** | 向"机器外/前"走,蹭过开位峰 | 越峰 ⇒ 翻到开位 | 回谷底(抬起 ⇒ 零受力) |
| **关** | 向"机器内/后"走,蹭过关位峰 | 越峰 ⇒ 翻到关位 | 回谷底(抬起 ⇒ 零受力) |
| **复位** | 回谷底 | **不动**(开关自己锁着) | 抬起 ⇒ **零受力** |

> ★ **三个动作统一成"走到位再回谷底"** —— 这就是需求方说的
> "拨完之后肯定不会接着停" + "把它放到中间的位置,不给它任何方向的力"。

---

## §3 行为(3 个)

### 3.1 `cs.actuate@2.0` —— 力学闭环(成员对 `drive_machine`)

| 步 | 做什么 |
|---|---|
| ① 控制器 | **速度环**:正常段半速接近;离峰还有 `peak_width` 时降到 **12% 速度"蠕行越峰"** —— 直流机高速时出力会掉,一路猛推会在峰前失速 |
| ② 波形面阻力 | `F(x) = F_slope + (F_detent − F_slope)·max(0, 1 − d/d_peak)`,`d` = 到最近一个峰的距离 |
| ③ 电机 | 直流:`τ = K_t·(I_limit − I_free·ω/ω_free)`(**摩擦地板**:限流电流低于空载电流 ⇒ 转不动);步进/舵机:恒扭矩但受限流约束 |
| ④ 传动 | `x(θ)` 与**力臂** `m(θ)`:同步带 `m=r` · 齿条 `m=r` · 丝杠 `m=L/2π` · 曲柄 `x=r·sinθ, m=r·cosθ` |
| ⑤ 出力上限 | `F_cap = min(η_gear·η_mech·τ_max/m_min, F_mech)` —— 取**整段行程的最小力臂**;`F_mech = preload + k·限动簧压缩上限` = **9.5 N** |
| ⑥ 实际接触力 | `F = min(波形面阻力, 机构出力, 机械封顶)` —— 正常时**开关只挨到它自己的脱扣阻力**(3.5 N);卡死时挨到机构的全部出力 |
| ⑦ 翻档 | 滑块**越过峰**且**力确实到了门槛** ⇒ 状态翻转 ⇒ 固件立刻回谷底 |
| ⑧ 保护 | **三道闸**:① 限流(力上限)② 行程终点(机械限位)③ 堵转/超时 |
| ⑨ 堵转判据 | **"电流被顶在限流值上"**(`I_dem ≥ 0.95·I_limit`)**而且"滑架没在动"** —— 只看电流会误判(加速时电流本来就大) |

### 3.2 `cs.mount@2.0` —— 夹持与漆面
`pad_force = clamp/pad_count` → `pad_press`(判漆面)· `pad_deflect` · `grip_margin = μ·clamp/grip_need`。

### 3.3 `cs.supply@2.0` —— 指令与电
`latency` · `energy_action` · `avg_current` · `battery_days`(四个都是**它算出来的** ⇒ 对级量 + 唯一写者 = `supply`)。

---

## §4 判据(10 条)

| # | id | 判什么 | 阈值 |
|---|---|---|---|
| C1 | `flip_ok` | 真的越峰了 | `flip_margin ≥ 0.5` |
| C2 | `stroke_ok` | 需要行程 ≤ 有行程 | `25 mm ≤ stroke` |
| C3 | **`cap_safe`** | **出力上限 ≤ 0.6×断裂力** | `≤ 12 N` |
| C4 | `force_margin_ok` | 出力上限 ≥ 2×脱扣阻力 | `≥ 7 N` |
| C5 | `action_time_ok` | 一次动作 ≤ 1.5 s | |
| C6 | `reset_clean` | 复位残余力 ≈ 0 | `≤ 0.05 N` |
| C7 | `paint_ok` | 胶垫压强 ≤ 漆面上限 | `≤ 0.2 MPa` |
| C8 | `grip_ok` | 夹持摩擦 ≥ 机构反力 | `≥ 1` |
| C9 | `no_stall` | 正常动作不许靠堵转收尾 | |
| C10 | `i_limit_ok` | 反解出的限流电流 ≥ 1.1×空载电流(只对直流机判) | |

> ★ **C6 是本轮新增的硬要求**:上一轮"退回净空"就能零受力;
> 这一轮"回谷底"默认**还压着 0.5 N** ⇒ 要 0 N 就得**抬起压指**
> (`park_lift` > 0)⇒ 变体 G 专门用来展示"不抬起会怎样"。

---

## §5 变体

| 变体 | 方案 | 一句话 |
|---|---|---|
| `A-belt-n20-slide` | 同步带 + N20 直流减速 | 基线;快、便宜、可限流当力旋钮 |
| `B-rack-n20-slide` | 齿条齿轮 + N20 | ★ **最快(0.44 s)**、无滑动 |
| `C-screw-stepper-slide` | T8 丝杠 + 42 步进 | 自锁、可数步,但 2.7 s 太慢 |
| `D-screw-n20-slide` | T8 丝杠 + 同一只 N20 | 慢 **且** 限流电流给不出来 |
| `E-crank-n20-slide` | 曲柄(上一轮的首推) | ★ **行程不够,被新几何淘汰** |
| `F-servo-rack-slide` | 舵机 + 齿条 | 最省事;靠机械上限兜住力 |
| `G-belt-n20-nolift` | 同步带但**不抬起**复位 | ★ 复位残余力 0.5 N ⇒ 不合格 |
| `H-belt-n20-misfit-max` | 同步带 + 最大安装误差 | 容差压力测试 |
| `I-belt-n20-off` | 同步带,反向(关) | 两个方向都要成立 |

**堵转演练**:`python3 tools/budget.py --jam`。

---

## §6 与内核的接线清单(2026-12-12 更新:三个行为**已实现**)

| # | 步骤 | 状态 | 说明 |
|---|---|---|---|
| 1 | `kernel-rs/src/cs_v1.rs` | ✅ **已做** | 三个行为(`simspace_fx_cs_actuate` / `_mount` / `_supply`):`supply` 与 `mount` 是闭式;`actuate` 是**一次动作的整段评估**(内部自积分,`dt = 0.0002 s` 与 `tools/budget.py` 同口径) |
| 2 | `kernel-rs/src/fixtures.rs` | ✅ **已做** | 注册 `cs.actuate@2.0` / `cs.mount@2.0` / `cs.supply@2.0` + 库清单条目(`--library` 查得到) |
| 3 | `conformance/fixtures.md` | ✅ **已补**(2026-12-12 **补写**) | 三个行为的规格落在 **§12**(`cs-v1` 行为库):作用域/谓词(`actuation_role@pair` / `mounting_role@pair` / `supply_role@pair`)· **读集**(实现真读的 vs 落库定义声明但不读的)· **写集** · 时间作用域 · **判据三态与见证点要求** · **11 条缺口逐条写明**(D2/D3 读集缺口 · μ(T) · 胶垫滞回/蠕变 · BLE 占空比 · 电池内阻/自放电 · 压指-波形面接触力学 · 堵转工况表达不出来 · 真实电机特性 · `k_t` 不自洽 · 立柱挠曲)⇒ ★ **本轮是"实现先于规格"(逆序)**:规格是**照实现补写**的,**历史记录保留**(不抹掉逆序这件事) |
| 4 | `conformance/cases/` | ✅ **已补**(2026-12-12) | **12 条**新用例 + **12 份**快照:每个行为各一条**正常工况**(结论成立 + 见证点齐全)· 一条**边界/退化**(参数非法 ⇒ `BAD_RESULT` ⇒ 判据落**判不了**,不是"不成立")· 一条**输入源被写**(`INPUT_SOURCE_WRITE` ⇒ 装载期红)⇒ conformance 套件 **144 → 156** |
| 5 | `apps/coffee-switch-actuator/run/run.sh` | ⬜ **仍未做** | 改成"内核 + 批量变体 ⇒ 台账" |

> ★ **落地稿**:[`docs/design/model-library/coffee-behaviors.md`](../../docs/design/model-library/coffee-behaviors.md)
> (三个行为各自做到哪一步 · derived 量清单 · **显式登记的缺口** · 对拍结果 · `models/catalog.json` 条目补丁建议)。
>
> ★ **对拍**:`python3 tools/validate/benchmark_cs.py` —— 运行期(内核扩展)↔ `tools/budget.py`(外部算式)
> **两条独立实现**逐项对拍(708 行 · 0 不通过 · 4 条负向测试全命中 · 退出码 0)。
>
> ★ **接线之后才暴露的两件事**(如实登记,详见落地稿 §3–§4):
> 1. ★ **空间定义里 C1 / C10 两条判据的方向是反的**(`conf.criterion` = "≤ 阈值 ⇒ 成立",
>    而 §4 的意图是 **≥**)⇒ 运行期"越峰成功"反而判**不成立** ⇒ **待 Lead 修判据口径**;
> 2. ★ **`cs.actuate` 的读集缺 `span_max` 与 `detent_force_max`**、`cs.mount` 的读集缺
>    `geom_stop` 与 `grip_need_residual` ⇒ 运行期只能按**标称/保守档**算
>    ⇒ **连带 C2 / C8 / C10 的结论与脚本不同** ⇒ **待 Lead 把这四个量加回读集**。
>
> ★ **参数只有一份**:`space/cs-actuator.json` + `variants/*.json` ⇒ 内核接线时参数不用改。
> ★ **生成器已同步**:`tools/build_space.py` 与落库定义**逐字段一致**(重建 = 文件不变)
> ⇒ 以后跑重建流程**不会**把 ①–④ 的改动冲掉。
>
> ★ **规格与用例(2026-12-12 补齐)**:
> | 件 | 位置 |
> |---|---|
> | 规格 | [`conformance/fixtures.md`](../../conformance/fixtures.md) **§12**(`cs-v1` 行为库:作用域/谓词 · 读写集 · 时间作用域 · 判据三态与见证点 · **11 条缺口**) |
> | 用例 | [`conformance/cases/cs-*.json`](../../conformance/cases/)(**12** 条)· 同名快照 **12** 份 |
> | 跑法 | `./kernel-rs/target/release/conformance --case cs-` —— ★ 跑测器**按目录扫描** ⇒ 新用例**自动进套件**(**不靠登记**) |
>
> ⇒ ★ **§6 的第 3/4 步已闭合**;但**逆序的历史保留在案**:规格是**照实现补写**的(不是"先有规格再有实现")。

---

## §7 诚实的边界

| # | 这份模型**没有**覆盖 | 影响 |
|---|---|---|
| 1 | ~~波形面的真实形状~~ | ✅ 已解:改成"最坏设计 + 三层可调"(见 §0 C9/C10) |
| 2 | **压指与波形面的接触力学**(摩擦、爬坡、抬起的具体机构) | 复位零受力靠"抬起",具体怎么做在布局稿里;★ 2026-12-12:**波形面阻力是唯象曲线**(无摩擦、无爬坡) |
| 3 | 导轨跨距 200 mm 的**挠曲与侧向跳动** | 影响"过峰"的角度偏差(布局稿 §7 给了估算) |
| 4 | **电磁兼容**(咖啡机有加热器/水泵/电磁阀) | 见电气文档 §6 |
| 5 | 蓝牙断链/重启/手机不在家等异常态 | 状态机按"断链 = 不动作"设计,没做随机测试 |
| 6 | 支架强度与疲劳、胶垫老化 | 只算了漆面压强与夹持力;★ 2026-12-12:**胶垫的滞回/蠕变**也没建模 |
| 7 | **左右参照系**(需求方说的"左"是机器自身的左还是面向机器时的左) | ★ 图可能画反 ⇒ 见布局稿 Q3 |
| 8 | **梁挠曲链不进模型** —— ★ **2026-12-13 更正**:传动稿那个「PA12 打印柱 8.0 mm」对应的是**早期方案的件**(不在 BOM 里)⇒ **不是交付结构的数**;交付结构(悬臂 铝20×20×2 + 导轨 Ø8 + 压指 PA-CF 12×12)的逐段结果在 `layout-and-fixture.md` §7:合计 **0.230 mm / 0.275°** ⇒ 横向力分量 0.046 N(0.48%)⇒ 可忽略 ⇒ **方向已可判**(只让真机更差 ⇒ 乐观侧)| ★ 缺口仍在:**这条链没进仿真**(数值取自布局稿手算)⇒ 交付台账 A-5 已如实登记;⇒ ★ 真正的硬约束是**中支撑必须装**(拆掉 ⇒ 0.73 mm) |
| 9 | ~~波形的"跨度"口径~~ | ✅ 已解:按**最坏 20 mm** 设计(总行程 27 mm ≤ 30 mm 导轨),实际峰位靠标定 |
| 10 | ★ **最坏跨度 `span_max` 与最坏脱扣阻力 `detent_force_max` 不在 `cs.actuate` 的读集里** | ★ **2026-12-12 接线后暴露**:运行期的行程预算与力窗口**只能按标称值算** ⇒ 连带 **C2 / C10** 的结论与 `tools/budget.py` 不同 ⇒ **待 Lead 把这两个量加回读集** |
| 11 | ★ **几何限位标志 `geom_stop` 与残余反力 `grip_need_residual` 不在 `cs.mount` 的读集里** | 运行期的夹持余量只能按**保守档**算 ⇒ 连带 **C8** 的结论与脚本不同 ⇒ **待 Lead 加回读集** |
| 12 | ★ **真实 μ(T) / BLE 功耗曲线 / 电池内阻 / 真实电机特性** | 摩擦系数、BLE 占空比、电池内阻、电机力矩-转速曲线都没有权威数据 ⇒ 对拍能核对**实现**,给不出**物理正确性** |
| 13 | ★ **"开关卡死"(堵转演练)在空间定义里表达不出来** | 脚本有 `--jam`,空间里没有对应输入 ⇒ **⑧⑨ 两道闸在运行期触发不了** ⇒ 保护逻辑只有静态形态、没有运行期证据 |
| 14 | ★ **C1 / C10 两条判据的比较方向与 §4 的意图相反** | ★ 2026-12-12 接线后暴露:空间里用 `conf.criterion`(≤ 阈值 ⇒ 成立),而 §4 要的是 **≥** ⇒ 运行期"越峰成功"反判**不成立** ⇒ **待 Lead 修判据口径**(改判据 = 改定义 ⇒ 定义与 §4 一起改) |
| 15 | ★ **`conformance/fixtures.md` 的规格**(本轮补在 **§12**;任务单说的 §10 已被 `visual-map`/`mech-v1` 占用) | ★ **本轮是"实现先于规格"(逆序)** ⇒ 规格与用例**已于 2026-12-12 补齐**(§12 + 12 条用例 + 12 份快照)⇒ ★ **逆序这件事本身保留在案**:规格是**照实现补写**的,不是"先有规格再有实现" |

---

## §8 · 口径统一与差异登记(2026-12-12)

> ★ **本节是登记**:把「`MODEL.md` 与落库空间定义」的差异**逐条写清楚**,
> 并说明**以哪边为准**。**不偷偷改一边**。

### 8.1 · 三个电气量:以 **MODEL.md §1.2** 为准(改的是空间定义)

| 量 | MODEL.md 说的 | 落库定义(改前) | 改后 | 依据 |
|---|---|---|---|---|
| `latency` | `ble_power` 对级量 | `ble_power` 对级量 ✓ | 不变 | —— |
| `avg_current` | `ble_power` 对级量 | **`power` 的成员级量(无 owner)** ❌ | **`ble_power` 对级量** | `supply` 读/写它 ⇒ 必须对级 |
| `battery_days` | `ble_power` 对级量 | **`power` 的成员级量(无 owner)** ❌ | **`ble_power` 对级量** | 同上 |
| `energy_action` | `ble_power` 对级量 + `cs.supply` 产出 | **`power` 的成员级量(无 owner)**,且**没有任何行为写它** ❌ | **`ble_power` 对级量** + 列入 `supply` 的写集 | §3.3 说 `supply` 产它 ⇒ 它得有写者 |

⇒ **口径**:跨成员的量(它同时用到 `ble` 的 `i_sleep` 与 `power` 的 `i_run`/`t_action`/`capacity_ah`)
⇒ **挂在对级 `ble_power` 上**,不是 `power` 的成员级量。
⇒ **数值口径不变**:`budget.py` 的算式一字未改
(`energy_action = v_in·i_run·t_action/eff = 2.859 J`、`avg_current = 57.5 µA`、`battery_days = 1449 天`;
与 `research/electronics-and-control.md` §"动作时间/单次能耗"给的 2.86 J 一致)。

### 8.2 · **这三个量不是"输入源"**(为什么)

| 量 | 是不是外部给定 | 出处 |
|---|---|---|
| `energy_action` | **否** —— 由 `v_in`·`i_run`·`t_action`/`converter_eff` **算出来** | `tools/budget.py:485` |
| `avg_current` | **否** —— 由 `i_run`·`t_action`·`actions_per_day` + `i_sleep` **算出来** | `tools/budget.py:486` |
| `battery_days` | **否** —— 由 `capacity_ah`/`converter_eff`/`avg_current` **算出来** | `tools/budget.py:487` |

⇒ ⇒ **输入源的定义是"外部给定、不是任何行为算出来的量"(ADR-0059)**
⇒ ⇒ 这三个是**模型结论**(§3.3 的 `cs.supply` 产出)⇒ **不能标成输入源**
⇒ ⇒ **用"对级量 + 唯一写者"表达**,而不是输入源。

### 8.3 · 真正的**输入源**:两个**使用假设**

| 量 | 是什么 | 为什么是输入源 |
|---|---|---|
| `power.actions_per_day`(12 次/天) | **使用强度假设**(每天拨几次) | 不是机器的物性 ⇒ 外部给定;出处:`docs/electrical-and-control.md`("每天 12 次 ⇒ 0.035 Ah/天")、`docs/drive-and-transmission.md`("12 次/天 × 365 天 × 3 年") |
| `ble.app_latency_ms`(120 ms) | **手机 App 侧的延迟假设** | 不是蓝牙模块的规格 ⇒ 外部给定 |

⇒ 落库写法(属性条目上的**可选**标注,**不改行为**):
`"kind": "input"` ⇒ 装载期知道它是输入源 ⇒ **只读**(写了要红)· **不需要写者** · 能进读集 · 不参与依赖图。
⇒ ⇒ **行为逐字不变**(它本来就只读、只是属性)⇒ 变体仍可覆盖它(覆盖只改属性值)。

### 8.4 · 角色量:每个 scope 一个专属角色量(roadmap M4)

改前三个行为**共用**一个 `pair_role@pair` ⇒ 三个行为同层时**读写集相交** ⇒ 装载期报
`LAYER_CONFLICT`(这是被 `UNDECLARED_READ` 挡在后面的**第二个**缺口)。
⇒ ⇒ 改法与其余三个空间一致(`le-engraver` 的 `axis_role`/`work_role`/`support_role`/`proj_pair_role`、
`telehand` 的 `master_drive_role`/`motor_role`/…、`lab-thermal` 的 `path_role`/`duct_role`/…):
**每个 scope 一个专属角色量** ⇒

| 对 | 角色量 | 值 | 行为 |
|---|---|---|---|
| `drive_machine` | `actuation_role` | `actuation` | `actuate` |
| `bracket_machine` | `mounting_role` | `mounting` | `mount` |
| `ble_power` | `supply_role` | `supply` | `supply` |

⇒ 附带把 `part_role@member` 从这三个**对级**行为的读集里去掉(角色量已接管"我是谁";
`part_role` 留给**成员级**行为用 —— 与其余三个空间同口径)、
把 `surface_paint@member` 从 `actuate` 的读集里去掉(漆面是**装夹**的关切 ⇒ 属于 `mount`)。
⇒ ⇒ **读集变窄 = 同层可并行的口径**(A-2 不变量),不是"藏缺口"。

### 8.5 · 装载现状与**仍需 Lead 接线**的地方

| # | 事项 | 状态 |
|---|---|---|
| 1 | 空间定义可装载 | ✅ **已通**(`definition_check` ① PASS;12 个变体逐个可装载) |
| 2 | `cs.actuate@2.0` / `cs.mount@2.0` / `cs.supply@2.0` **行为库未实现**(§6) | ⬜ **仍未做** ⇒ 内核跑不出数值结论;判据的值仍由 `tools/budget.py` 给 |
| 3 | `tools/build_space.py` **未同步**(它会重新生成改前的定义) | ⬜ **需 Lead 接线**(本次写域不含它) |
| 4 | `supply` 的写集多了 `energy_action` | ⇒ `cs.supply@2.0` 实现时必须真的写它(§3.3 的契约) |
