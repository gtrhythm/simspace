# 多物理耦合组合件 —— 宏观运动 + 摩擦损失 + 摩擦生热 + 弹性形变

> **状态**:现行(2026-12-09)。**模型库条目**(`heat.from_power@1.0`)+ 一个空间定义;
> 实现:[`kernel-rs/src/models/heat_from_power.rs`](../../../kernel-rs/src/models/heat_from_power.rs);
> 空间:[`apps/laser-engraver/space/joint-friction-heat.json`](../../../apps/laser-engraver/space/joint-friction-heat.json);
> 对拍:[`tools/validate/benchmark_joint.py`](../../../tools/validate/benchmark_joint.py)。
> **一句话**:把四个**已有**角色(宏观运动 / 摩擦 / 接触力 / 生热)挂到**一个成员对**上,
> 并把唯一的反馈圈 `μ(T) ↔ T ↔ P_f` **折进一个 pair 作用域行为 + 一步延迟**
> ([`MODEL.md`](../../../apps/laser-engraver/MODEL.md) §0 **C6**)⇒ 装载期无环、可跑、可对拍。
>
> ★ **本条目补的是哪一环**:库里**已有**宏观运动(`le.gcode_motion` / `gear.rotary_drive`)、
> 摩擦损失(`asm.friction` 的 μ + 滑移累积;`mech.gear_ratio` / `mech.bend_loss` 的传动损耗)、
> 弹性形变(`contact.stiffness` 的 k = πE′L/2,**接触点层面**);
> **缺的是中间那一步**:摩擦功 → 温升(此前 `le.laser_heat@1.0` 只有**一阶热滞后 + 降额**,
> 没有"功率进、温升出"这条)。本条目补的就是它,并把四个角色串成一条链。

---

## 1 · 四角色与耦合图

```text
                       ┌──────────────────────────── 成员对 joint_pair(plate, slider) ────────────────────────────┐
                       │                                                                                       │
 ① 宏观运动            │        ② 摩擦                 ③ 接触力(弹性形变)              ④ 生热(本条目新增)          │
 le.gcode_motion@1.0  │        asm.friction@1.0        asm.preload@1.0                heat.from_power@1.0        │
 (成员级 · 梯形剖面)   │        (μ + 滑移累积)          asm.contact_eval@1.0          (ΔT = P·dt/(m·c))           │
        │              │             │                        │                          │                     │
        ▼              │             ▼                        ▼                          ▼                     │
   cmd_vel ───────────┼──────▶ (v_slip = |Δcmd_vel|)        │                          │                     │
   (member)           │             │                        │                          │                     │
                       │             ▼                        ▼                          │                     │
                       │      friction_coeff ─────────▶ normal_force ────────────────▶ P_f = μ_eff·N·|v_slip|    │
                       │      (μ₀;contact_state 门控)      (N = k·δ;k = πE′L/2)        │                     │
                       │             ▲                        ▲                          ▼                     │
                       │             │                        │                    ΔT = P_f·dt/(m·c)        │
                       │             │                        │                          │                     │
                       │             │              stiffness(πE′L/2)·δ                  ▼                     │
                       │             │              (contact.stiffness)          temp@pair(节点温度)      │
                       │             │                                                 │                     │
                       │             │        ┌────────────────────────────────────────┘                     │
                       │             │        │  ★ 反馈圈(唯一):μ_eff = μ₀ + β·(T_lag − T_ref)              │
                       │             │        │    T_lag = 滞后寄存器(**上一帧末**的温度)                  │
                       │             │        └────────────────────────────────────────┘                    │
                       └───────────────────────────────────────────────────────────────────────────────┘
```

| # | 角色 | 行为(注册 id) | 作用域 | 给出 | 出处 |
|---|---|---|---|---|---|
| ① | **宏观运动** | `le.gcode_motion@1.0` | 成员(`slider`) | `cmd_vel` ⇒ **滑移速度** `v_slip = |cmd_vel(a) − cmd_vel(b)|`(两片之差 ⇒ 与成员的先后无关) | conf-v1 §9.1(梯形速度剖面) |
| ② | **摩擦** | `asm.friction@1.0` | 成员对 | `friction_coeff`(**μ₀**,`contact_state` 门控:不接触时为 0)+ `slip`(滑移累积) | conf-v1 §1.4 |
| ③ | **接触力(弹性形变)** | `asm.preload@1.0` + `asm.contact_eval@1.0` | 成员对 | `normal_force` = **N = k·δ**,`k` 取 `contact.stiffness` 的闭式 `πE′L/2` | conf-v1 §1.2/§1.3 · `contact.stiffness` 闭式 |
| ④ | **生热** | **`heat.from_power@1.0`(本条目)** | 成员对 | `temp` `temp_rise` `friction_power` `mu_eff` `temp_lag` | 本条目 §4 |

★ **为什么 ① 的"滑移速度"是**两片之差**:成员对作用域里读成员级量 ⇒ 框架给的是
**两片**(先第一个成员、再第二个;conf-v1 §7.2)⇒ **相对**滑动速度 = 两片之差,
**与成员的 id 字典序无关**(不靠"哪个是运动的"这种约定)。

---

## 2 · 依赖图:装载期**无环**(为什么反馈圈必须折起来)

依赖图的节点是 **(量名, 归属模式)**,边是 **写者 → 读者**
([`kernel-rs/src/graph.rs`](../../../kernel-rs/src/graph.rs))⇒ 本空间的层:

| 层 | 行为 | 为什么在这一层 |
|---|---|---|
| 0 | `macro_motion`(le.gcode_motion)· `seat_shift`(asm.seat_shift) | 没人写它们读的东西 |
| 1 | `preload`(asm.preload) | 读 `seat_shift@member`(层 0 写的) |
| 2 | `contact_eval`(asm.contact_eval) | 读 `gap`/`preload_force@pair`(层 1 写的) |
| 3 | `friction`(asm.friction) | 读 `contact_state@pair`(层 2 写的) |
| 4 | `coupling`(heat.from_power) | 读 `cmd_vel@member`(层 0)、`normal_force@pair`(层 2)、`friction_coeff@pair`(层 3) |

⇒ **成环的是哪一步**:`μ(T) ↔ T ↔ P_f` 若摊成三个行为,
"热写 T → 摩擦读 T 算 μ → 热读 μ 算 P" ⇒ **读写集成环** ⇒ 装载期 `DEPENDENCY_CYCLE`。
⇒ 按 **C6**:反馈圈**折进一个 pair 作用域行为**(`coupling`),并在**函数内部**做**一步延迟**
(§4)⇒ 装载期无环(已实测:见 §5 的装载/运行断言)。

★ **本条目没有新增任何系统概念**:没有新归属键(还是 member / pair 两种)、没有新动作
(还是三动作)、没有改扩展 C ABI、没有改装载两阶段。`heat.from_power@1.0` 走的是**既有**
扩展面(`SIMSPACE_CALL_FUNCTION`),与 `gear.mesh_contact@1.0` 同形。

---

## 3 · 量表(全部 SI;`dim: null` 的量在文档里注明单位)

### 3.1 成员级

| 量 | 归属 | 谁写 | 含义 | 值(本空间) |
|---|---|---|---|---|
| `cmd_vel` | member(两个成员都声明) | `le.gcode_motion` | 指令速度(m/s);固定侧恒 0 | 运动侧 ≤ 0.05 |
| `pos_target` `prog_index` | member(`slider`) | `le.gcode_motion` | 目标位置(m)/ 路点序号 | 0 → 0.05 m |
| `seat_shift` | member(`plate`) | `asm.seat_shift` | 就位微移(m) | 2.758685689455138e-11 |
| `stiffness` | member(`plate`,属性) | — | **接触刚度 k**(N/m)= `πE′L/2` | 3.6249145882128663e9 |
| `part_role` | member(两个成员,属性) | — | `plate` / `slide`(装配夹具按角色找那一半) | — |
| `travel` `lead` `steps_per_rev` `microsteps` `max_speed` `max_accel` | member(`slider`,属性) | — | 运动学的选型参数 | 0.2 m / 0.008 m / 200 / 16 / 0.05 m·s⁻¹ / 2 m·s⁻² |

### 3.2 对级(全部挂在 `joint_pair`)

| 量 | dim | 谁写 | 含义 | 值(2 s 运行后) |
|---|---|---|---|---|
| `gap` | m | `asm.preload` | 名义压平量 + 就位微移 | 3.002758685689455e-08 |
| `preload_force` | N | `asm.preload` | `k·gap` | 108.84743764638598 |
| `contact_state` | null | `asm.contact_eval` | 接触判定(1/0) | 1 |
| `contact_area` | m² | `asm.contact_eval` | **夹具常量** 3.14e-4(★ 不是 Hertz 面积) | 3.14e-4 |
| `normal_force` | N | `asm.contact_eval` | **N = k·δ** | 108.84743764638598 |
| `friction_coeff` | null | `asm.friction` | **μ₀**(接触时取 `target_friction`) | 0.15 |
| `slip` | m | `asm.friction` | 滑移累积(★ 夹具口径:每步 +1e-6,**不是**物理滑移距离) | 2.0e-03 |
| `temp` | K | `heat.from_power` | 节点温度(状态量,自读自写) | 293.238472641424551 |
| `temp_lag` | K | `heat.from_power` | **滞后寄存器**(§4) | 293.238472641424551 |
| `temp_rise` | K | `heat.from_power` | 一步的温升 `P·dt/(m·c)` | ≈ 0 |
| `friction_power` | W | `heat.from_power` | `P_f = μ_eff·N·|v_slip|` | 0(运动已结束) |
| `mu_eff` | null | `heat.from_power` | **温度修正后的有效摩擦系数** | 0.14911527358575427 |

### 3.3 对级属性(只读;装载期可覆盖)

| 量 | dim | 值 | 出处(诚实) |
|---|---|---|---|
| `pair_role` | null | `"joint_friction_heat"` | 作用域标签 |
| `nominal_gap` | m | 3.0e-08 | ★ **口径登记**:本组合件把它当**法向压平量 δ**(`asm.preload` 的契约是 `preload_force = stiffness × (nominal_gap + seat_shift)`,即把它乘刚度);★ 夹具原意里 `nominal_gap` 是"间隙"(正 = 分离)⇒ **这是本组合件的解释,不是夹具原意**;置 0 ⇒ N = 0.1 N(夹具原口径),机制不变 |
| `contact_limit` | m | 1.0e-03 | `asm.contact_eval` 的接触容差(conf-v1 §1.3 同口径) |
| `target_friction` | null | 0.15 | **μ₀**(`asm.friction` 的口径) |
| `mass` | kg | 0.02 | ★ **模型设定**:接副的等效热质量;**出处待核**(本仓库无在册的接副热质量数据) |
| `specific_heat` | J/(kg·K) | 460.0 | ★ **模型设定**:钢的比热;**出处待核**(本仓库在册的只有 conf-v1 §7.3 的**空气** cp = 1005 J/(kg·K)) |
| `temp_ref` | K | 293.15 | ★ **模型设定**:μ(T) 的参考温度 |
| `mu_temp_coeff` | K⁻¹ | −0.01 | ★ **derived · 出处待核**(见 §6) |

---

## 4 · 一步延迟:机制依据与代价(★ 本节不许被省略)

### 4.1 机制(为什么必须有;C6 + `theta_used` 先例)

* 框架的依赖图**必须无环**(成环 = 装载期 `DEPENDENCY_CYCLE`)⇒ 物理反馈圈**必然**要打断;
  MODEL.md §0 **C6** 规定:**折进一个行为函数,并在函数内部显式做一步延迟**。
* 本条目的做法与 [`space/gear-train-A-mesh.json`](../../../apps/laser-engraver/space/gear-train-A-mesh.json)
  的 **`theta_used`** 同构:
  * `temp@pair` 是**状态量,自读自写**(框架允许:自读自写不构成自环);
  * **`temp_lag@pair` 是滞后寄存器**:本帧末写入"本帧算出的温度",下一帧开头**读它**算 μ;
  * ⇒ **μ 的输入永远落后温度整整一帧**。
* 逐步语义(`heat.from_power@1.0`):

```text
① v_slip  = |cmd_vel(a) − cmd_vel(b)|            (两片 ⇒ 相对滑移速度)
② μ_eff  = μ₀ + β·(T_lag − T_ref)                 ★ 用**上一帧末**的温度(一步延迟)
           (μ₀ ≤ 0 ⇒ 没有接触 ⇒ 没有摩擦界面 ⇒ μ_eff = 0)
③ P_f    = μ_eff · N · |v_slip|                    (恒为非负 ⇒ 摩擦只会生热)
④ ΔT     = P_f·dt/(m·c)                           (T2 原语;退化输入 ⇒ Err 不编数)
⑤ temp   ← temp + ΔT ;  temp_lag ← temp            (本帧末发布 ⇒ 下一帧的 μ 用它)
```

### 4.2 代价(两条,都要写进台账)

| 代价 | 机理 | 量级(本空间的参数下) |
|---|---|---|
| **数值滞后** | μ 的响应比温度晚一帧 ⇒ 反馈回路整体推迟 `dt` | 反馈强度 `βγ ≈ −5.9e-6`(`γ = N·v·dt/(m·c)`)⇒ "一步延迟"与"瞬时耦合"的差别只有 **~3.5e-9 相对量级** ⇒ ★ **在空间给定的参数下,这两个模型分不出来**(见 §5 的强耦合算例:β = −0.5 /K 时差别放大到 ~1e-7 才可分辨) |
| **数值扩散** | 显式一阶滞后把反馈的高频成分**抹平**(相当于给 μ(T) 加了一个一阶低通) | ★ 后果:**真实的热冲击**(一次急加速/一次落刀)引起的 μ 骤降会被抹平 ⇒ 本模型**不能**用来判断"某一瞬间的摩擦峰值" |

⇒ ★ **不许装作瞬时耦合**:本条目给的是**带一步延迟的耦合**;
§6 的"未覆盖"槽必须原样写上这句话。

### 4.3 判据的「未覆盖」槽(**逐字**建议)

> **未覆盖**:瞬时耦合(μ 与温度在同一时刻互相求解)。本模型按 MODEL.md §0 C6 把反馈圈
> 折进一个行为并显式**滞后一帧** ⇒ 有**数值滞后**与**数值扩散**(见 §4.2);
> 在本空间的参数下,滞后与瞬时的差别 ~3.5e-9 相对量级 ⇒ **不可分辨**。
> 需要瞬时耦合的场合(热冲击下的摩擦峰值)⇒ 本模型**不覆盖**。

---

## 5 · 对拍(先审检查本身)

`python3 tools/validate/benchmark_joint.py`(退出码 0)。三层防"自己跟自己比":

1. **实现闸门**:`cargo test --release --lib models::heat_from_power` 必须全绿(否则脚本直接红);
2. **转录保真**:脚本里的公式必须与 `heat_from_power.rs` 的**逐字表达式**对应(6 处核心表达式);
3. **`ours` 来自 Rust 二进制**(脚本解析测试吐出的 `BENCH|` / `SPACE|` 行),
   **`reference` 是独立推导的解析闭式**(或与空间文件的**交叉核对**)⇒ **不是文献权威**。

| 算例 | 量 | ours | reference | rel_diff | tol | 性质 |
|---|---|---|---|---|---|---|
| const_power | 末温 | 295.8673913043725 K | 295.8673913043478 | 8.36e-14 | 1e-12 | **解析对照**:`T(t)=T₀+P·t/(m·c)`(常数热容 ⇒ 每步精确) |
| const_power | 能量 | 24.999999999999115 J | 25.0 | 3.54e-14 | 1e-12 | **解析对照**:`P·t` |
| const_power | 热容 | 9.200000000000001 J/K | 9.2 | 0 | 1e-15 | **解析对照**:`m·c` |
| zero_power | 温升 | 0.0 K | 0 | 0 | 0 | **解析对照**:零功率 ⇒ ΔT ≡ 0(**逐位**为 0) |
| zero_power | 末温 | 293.15 K | 293.15 | 0 | 1e-15 | **解析对照**:温度不变 |
| lagged_mu_loop | 末温 | 293.32642345778925 K | 293.3264234577888 | 1.55e-15 | 1e-12 | **解析对照**:一步延迟的 μ(T) 反馈 ⇒ **仿射递推的不动点闭式** `T_n = T_*+(T₀−T_*)·a^n` |
| lagged_mu_loop | 末帧 μ | 0.148236642333992 | 0.14823664233399653 | 3.05e-14 | 1e-12 | **解析对照**:μ 用 `T_{n-1}` ⇒ **一步延迟的直接证据** |
| lagged_mu_loop | 末帧功率 | 0.8067589341679409 W | 0.8067589341679654 | 3.04e-14 | 1e-12 | **解析对照**:`P_f = μ_eff·N·|v_slip|` |
| lagged_mu_loop | 能量 | 1.623095811653594 J | 1.6230958116570948 | 2.16e-12 | 1e-9 | **解析对照**:能量守恒 `ΣP·dt == m·c·(T_n−T₀)` |
| strong_coupling | 末温 | 293.28397592468986 K | 293.2839759246894 | 1.55e-15 | 1e-12 | **解析对照**:强耦合(β = −0.5 /K)⇒ 延迟效应放大到 ~1e-7 ⇒ **可分辨** |
| strong_coupling | 末帧 μ | 0.0830365983098261 | 0.08303659831005347 | 2.74e-12 | 1e-11 | **解析对照**(容差来历:闭式 `a^(N−1)` 带 O(N·ε) ≈ 2e-13 的相对误差,经 β = −0.5 放大到 μ 上) |
| space_declared | `stiffness_k` | 3.6249145882128663e9 N/m | 空间文件里的 `plate.stiffness` | 0 | 1e-12 | **交叉核对**:原语的闭式 `πE′L/2` vs 空间文件声明的 k(两个独立产物) |
| space_run | `normal_force` | 108.84743764638598 N | 按空间声明值独立复算的 `k·(δ+seat_shift)` | 0 | 1e-9 | **交叉核对**:conf-v1 §1.1/§1.2 的公式,脚本独立复算 |
| space_run | `mu_eff` | 0.14911527358575427 | `μ₀+β·(T_lag−T_ref)` | 0 | 1e-9 | ★ **derived 行**:β 是模型设定 ⇒ 只验**代数自洽**(μ 的输入确实是滞后寄存器里的温度) |

**负向测试**(检查本身的闸门;任一条"没红"⇒ 脚本失败):

| # | 改坏什么 | 相对偏差 | 结论 |
|---|---|---|---|
| (A) | 比热 `c` × 1.01 | 9.094e-05 | **被抓到** ✓ |
| (B) | 去掉一步延迟(改成代数圈当场解开的"瞬时耦合"),空间工况 β = −0.01 /K | 3.537e-09 | **被抓到** ✓ |
| (C) | 同上,强耦合工况 β = −0.5 /K | 9.906e-08 | **被抓到** ✓ |

Rust 单元测试(`cargo test --release --lib models::heat_from_power`,9 条全绿):

1. **恒定功率下 T 线性上升**(解析对照 `T(t)=T₀+P·t/(m·c)`);
2. **零功率 ⇒ 温度不变**(且温升逐位为 0);
3. **非法输入 ⇒ 报错不给数**(`c ≤ 0` / `m ≤ 0` / `dt < 0` / 非有限数 ⇒ `Err`);
4. **能量自检**:`P·dt == m·c·ΔT`;
5. **μ(T) 滞后闭环 vs 仿射递推闭式**(含末帧 μ 与闭环能量守恒);
6. **空间文件真装载真跑**(测试内自行注册 `heat.from_power@1.0`,与 fixtures.rs 待接线的那一行逐字一致)⇒ 判定"成立";
7. **空间跑出来的耦合关系自洽**:末帧 `ΔT == P·dt/(m·c)`、末帧 `μ_eff == μ₀+β·(T_lag−T_ref)`、**温度涨 ⇒ μ 真的降**;
8. **空间文件里的 k == `contact.stiffness` 的闭式 `πE′L/2`**(出处链可复算);
9. 对拍行输出(`BENCH|` / `SPACE|`)。

★ **本节的 `reference` 全部是"解析闭式 / 交叉核对",**不是文献权威**;
`μ(T)` 的系数是 **derived**(§6)⇒ 不主张任何权威出处。**

---

## 6 · 明确不支持(显式登记,不许冒充有)

| 未覆盖项 | 说明 | 若要做 |
|---|---|---|
| **瞬时耦合(μ 与温度同时刻互解)** | 按 C6 打断成**滞后一帧** ⇒ 有数值滞后 + 数值扩散(§4.2) | 需要代数求解(每步解一次非线性)⇒ 会与"依赖图必须无环"冲突;只能做成"单行为内迭代收敛"的显式算法,并放弃可对拍的闭式 |
| **冲击 / 换向瞬态(D-5)** | 手册 §6 D-5 明确不支持;本空间的路点**单调**(0 → 0.25),**不含换向** | 冲击的接触动力学是另一族模型(接触-碰撞) |
| **结构挠曲与载荷分配** | `k` 只有**接触点层面**的 `contact.stiffness`(局部压平口径)⇒ `N` 是接触点的力,**不是**轴/梁挠曲后的载荷分配 | 结构柔度(梁/轴的挠曲)条目 + 变形协调方程(域空,已登记在 model-library.md §3) |
| **EHL 润滑(弹流油膜)** | 本模型是**干摩擦 + 常数 μ₀**;没有流体膜、没有 Stribeck 曲线 | contact 域的 EHL 条目(已在缺口清单里) |
| **真实 μ(T) 的温度依赖** | ★ **derived**:本条目只给**线性代理** `μ_eff = μ₀ + β·(T − T_ref)`,β = −0.01 /K 是**模型设定**,**出处待核**;真实 μ(T) 取决于润滑状态/材料/表面/粗糙度,**没有**可引的标准曲线 | 试验标定的 μ(T) 曲线 + 适用区间;本条目只保留"线性代理 + 系数可覆盖" |
| **节点与外界的热交换** | 节点只有**内生功率**(摩擦生热),**没有热阻/对流/传导**⇒ 温度只升不散(除运动停止后功率归零) | 集中热阻网络(`R_th` `C_th`)+ 环境温度项(与 `le.laser_heat` 的 `thermal_res` 同形) |
| **接触面积的物理值** | `contact_area` 是**夹具常量** 3.14e-4 m²(不是 Hertz 面积) | 用 `hertz.rs` 的面积口径换算 |
| **`slip` 的物理口径** | `asm.friction` 的 `slip` 是**夹具的每步 +1e-6 累加**(不是物理滑移距离);本模型的**物理**滑移速度是 `v_slip`(由运动学给) | 真实滑移距离 = ∫|v_slip|dt(可加一个量,不必改行为) |
| **磨损 / 摩擦老化 / 表面状态演化** | μ₀ 是**常数属性**;不随行程、时间、表面状态演化 | 摩擦状态变量条目 |

---

## 7 · 接线(需要 Lead 落的两行;本任务不改共享文件)

```text
// ① kernel-rs/src/models/mod.rs:            ← 本任务已加(唯一一行)
pub mod heat_from_power;

// ② kernel-rs/src/fixtures.rs  make_registry() 的 entries 表追加:
("heat.from_power", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::heat_from_power::simspace_fx_heat_from_power),

// ③ models/catalog.json 登记条目(17 字段;kind=primitive · tier=T2 · domain=thermal · scope=pair):
//    id "heat.from_power" · version "1.0" · reads ["cmd_vel","friction_coeff","normal_force",
//    "temp","temp_lag","mass","specific_heat","temp_ref","mu_temp_coeff"]
//    writes ["temp","temp_lag","temp_rise","friction_power","mu_eff"]
//    authority → benchmark_joint.py(解析闭式对照,非文献权威)
//    supported_reason → "μ(T) 的系数是 derived(出处待核);一步延迟 ≠ 瞬时耦合"
```

★ **本清单条目在 2026-12-13 被 L-11 机检改正过**:上面这段"接线清单"里写的读集
  `["power","mass","specific_heat","dt"]` 与**实现不符**(实现是摩擦生热:读滑移速度、
  摩擦系数、法向力、温度系量,**自己导出** `P = μ_eff·N·|v_slip|`,`dt` 由框架步长给)
  ⇒ 写集也漏了 `temp_lag`/`friction_power`/`mu_eff`
  ⇒ 由 `tools/validate/check_space_library_reads.py`(L-11)对账时抓到 ⇒ 清单与
  `kernel-rs/src/fixtures.rs::library_manifest()` 同步改正为上文的实际读集/写集。

★ **接线之前,这个空间只能"装载"不能"跑"**:`heat.from_power@1.0` 未注册时,运行期会报
"扩展 heat.from_power@1.0 没有注册"。装载期不受影响(扩展查找发生在运行期)
⇒ 验收命令(装载):

```bash
mkdir -p /tmp/empty-variants
kernel-rs/target/release/definition_check \
  --space apps/laser-engraver/space/joint-friction-heat.json \
  --variants /tmp/empty-variants
```

**实测结果**(2026-12-09):

| 判据 | 本空间 | 说明 |
|---|---|---|
| ① 空间定义本身可装载(`loader::load_space`) | **PASS** | ★ 这条就是"能被 loader 装载" |
| ② 覆盖目标存在性预检 | PASS | — |
| ⑤ 成员完整性(每个成员有 `part_role`;读集里的量存在;pair 两端点存在) | **PASS** | ★ 比库里的先例 `gear-train-A-mesh.json` **更好**(后者的成员没有 `part_role` ⇒ ⑤ FAIL) |
| ③a 导出链路 | FAIL | ★ **不是本空间的问题**:该机检要跑**激光雕刻机**的既有变体(空变体目录 ⇒ 读不到 `small-200.json` 等);对仓库里已有的 `gear-train-A-mesh.json` 跑**同一条命令**,③a 同样 FAIL ⇒ 与空间内容无关 |
| ④ 陈旧产物检测 | WARN | 新空间没有 `run/out/*.request.json`(预期) |
| ⑥ 定义一致性对照(参考实现 = 激光雕刻机空间) | WARN | 本空间**不是**激光雕刻机空间 ⇒ 与 `gear-train-A-mesh.json` 同款 WARN(预期) |

⇒ `definition_check` 的**退出码仍是 1**(③a 那一条)⇒ **不能**把它当成"绿/红"的门禁读;
判"装载成功"要看 **① PASS** 与 **⑤ PASS** 两条(或直接看
`cargo test --release --lib models::heat_from_power` 全绿)。

★ **端到端可跑的证明已经在单元测试里**(`space_loads_and_runs` 与
`space_run_keeps_coupling_self_consistent`):测试内自行注册 `heat.from_power@1.0`,
装载**本文件**、跑 2000 步、判定"成立" ⇒ 接线后行为不变(gear-mesh 的同一手法)。

---

## 8 · 诚实缺口(汇总)

1. **μ(T) 是 derived**:`μ_eff = μ₀ + β·(T − T_ref)`,β = −0.01 /K 是**模型设定**,**出处待核**;
   真实 μ(T) 无可引标准曲线 ⇒ 本条目**不主张**权威。
2. **一步延迟 ≠ 瞬时耦合**:数值滞后 + 数值扩散(§4.2);在空间参数下二者之差
   ~3.5e-9 相对量级 ⇒ **不可分辨** ⇒ 判据的"未覆盖"槽必须写明。
3. **弹性形变只有接触点层面**:k = πE′L/2(局部压平口径)⇒ 没有结构挠曲、没有载荷分配。
4. **热容节点是集中参数**:没有热阻/对流/传导;`mass` 与 `specific_heat` 都是**模型设定**。
5. **`nominal_gap` 的口径登记**:本组合件把它当压平量 δ 用(夹具原意是"间隙")⇒
   N 的绝对值取决于这条解释;置 0 ⇒ N = 0.1 N(夹具原口径),机制不变。
6. **`asm.*` 夹具的两个已知性质**:`contact_area` 是常量、`slip` 是每步 +1e-6 的累加
   ⇒ 这两个量**不是**物理量,消费方须知。
7. **未注册 ⇒ 不能跑**:见 §7 的接线清单(Lead 的活)。
