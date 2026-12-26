# 穿戴态运动链 —— 外生指令剖面 · 主端指令桥 · 主端载荷链

> **状态**:现行(2026-12-26)。**模型库条目**:`mech.joint_command@1.0` · `mech.finger_drive@1.0` ·
> `mech.finger_load@1.0`(行为库 `mech-v1`);
> 实现:[`kernel-rs/src/fixtures.rs`](../../../kernel-rs/src/fixtures.rs)
> (`simspace_fx_mech_joint_command` 3931–4067 · `simspace_fx_mech_finger_drive` 4069–4141 ·
> `simspace_fx_mech_finger_load` 4143–4414;描述面 `library_manifest()` 2257–2276;注册表 2463–2468);
> 规格:[`conformance/fixtures.md`](../../../conformance/fixtures.md) §11.13 / §11.14 / §11.15;
> 能力清单:[`models/catalog.json`](../../../models/catalog.json)(三条);
> 空间:[`apps/telehand/space/telehand.json`](../../../apps/telehand/space/telehand.json)
> (函数 `hand_motion` · `finger_drive_run` · `finger_load_run`);
> 参数真源:[`apps/telehand/catalog/params.json`](../../../apps/telehand/catalog/params.json)(`#/motion` 段 + `#/hand` · `#/arm` · `#/remote`);
> 生成:[`apps/telehand/tools/build_space.py`](../../../apps/telehand/tools/build_space.py) 1204–1293。
>
> **一句话**:把「**手怎么动**」变成可复核的**外生时间剖面**,把「**手动了设备怎么跟**」变成**运动学桥**,
> 把「**力怎么送到远端指尖**」变成**七级载荷链** —— 三条都在**成员对(pair)作用域**里跑,
> **不新增任何系统概念**(还是成员 / 成员变量 / 属性 / 函数 / 判据 / 环境假设六类,还是三动作)。

---

## 0 · 三条在链上的位置

```text
  参数真源/场景声明              内核行为(全部 pair 作用域)                  写出的量(每个量只有一个写者)
 ────────────────────────────────────────────────────────────────────────────────────────────────
 params.json#/motion ──►  mech.joint_command@1.0   scope: hand_joint   ──► joint_angle_cmd / joint_rate_cmd / motion_ratio
                                        │ (同一个成员对上)
                                        ▼
                                mech.finger_drive@1.0  scope: master_drive ──► shaft_angle_in / shaft_rate_in
                                        │
                                        ▼
                                mech.gear_ratio@1.0     scope: master_drive ──► shaft_angle_out / shaft_rate_out / …
                                        │
                                        ▼
                                mech.finger_load@1.0   scope: master_drive ──► joint_torque_cmd / rope_tension /
                                                                            shaft_torque_dyn / cmd_tension / tendon_tension /
                                                                            tip_force_dyn / tip_force_ratio
```

| # | 条目 | 回答的问题 | 作用域 role | 规格 |
|---|---|---|---|---|
| ① | `mech.joint_command@1.0` | 「**手怎么动**」——手是**输入**,不是被算出来的 | `hand_joint` | §11.13 |
| ② | `mech.finger_drive@1.0` | 「**手动了,输出轴怎么跟**」——运动学桥 | `master_drive` | §11.14 |
| ③ | `mech.finger_load@1.0` | 「**链上有没有力**」——人力 → 索张力 → 远端指尖力 | `master_drive` | §11.15 |

> ★ **为什么 ① 与 ②③ 分属两种 role**:① 挂在**腕对**(`wrist_joint` = `scenario_cond` × `wearer_hand`)
> 与**五个手指对**上(`hand_joint_role` 同时存在于这两类对,见
> `apps/telehand/space/telehand.json` 的 `hand_joint_role` 属性)⇒ 一次调用就把**腕 + 五指**的指令都算出来;
> ②③ 只挂在**五个手指对**(`master_drive_role`)⇒ 力链只对"有输出轴的手指"成立。
> ★ **框架规矩**:同层两个行为**读集相交**(哪怕都读)即冲突 ⇒ 每个 scope 要有**专属角色量**
> ([`docs/design/library-gap-ledger.md`](../library-gap-ledger.md) §4-F-1)—— 本空间用
> `hand_joint_role` / `master_drive_role` 两个专属量分开。

---

## 1 · 契约(逐条对着实现)

### 1.1 `mech.joint_command@1.0` —— 外生关节运动指令

| 项 | 内容 | 出处 |
|---|---|---|
| 作用域 | 成员对 | `fixtures.rs` 2260 |
| 读集 | `cmd_angle_start` `cmd_angle_end` `cmd_t_start` `cmd_t_end` `cmd_shape` `cmd_full_deg` | `fixtures.rs` 2261 |
| 写集 | `joint_angle_cmd` `joint_rate_cmd` `motion_ratio` | `fixtures.rs` 2262 |
| 失败 | `cmd_t_end ≤ cmd_t_start` ⇒ `BAD_RESULT`;`cmd_full_deg ≤ 0` ⇒ `BAD_RESULT` | `fixtures.rs` 4019–4028 / 4046–4055 |

**逐步语义**(与 `fixtures.rs` 3937–3942、4030–4057 逐行对应):

| 步 | 做什么 |
|---|---|
| ① | `t = view.time()`(**子步的起始时刻**) |
| ② | `u_raw = (t − cmd_t_start)/(cmd_t_end − cmd_t_start)`;窗口外 `u ∈ {0, 1}` 且 `du/dt = 0` |
| ③ | 形状码:`cmd_shape < 0.5` ⇒ 线性(`u_raw`、`1/Δt`);`cmd_shape ≥ 0.5` ⇒ 平滑阶跃(`3u² − 2u³`、`(6u − 6u²)/Δt`) |
| ④ | `joint_angle_cmd = cmd_angle_start + (cmd_angle_end − cmd_angle_start)·u`(**度**) |
| ⑤ | `joint_rate_cmd = (cmd_angle_end − cmd_angle_start)·du/dt`(**度/秒**) |
| ⑥ | `motion_ratio = min(\|joint_angle_cmd\|/cmd_full_deg, 1)`(指令角占满行程的比例) |

### 1.1b 位姿轨:手腕转动 ⇒ 穿戴侧整体跟动(2026-12-26 第二轮)

> ★ **这条不是模型**,是**挂接树 + 位姿求值**的能力 ⇒ ⇒ 记在这里是因为它与本链同属「穿戴态运动」。

| 项 | 内容 | 出处 |
|---|---|---|
| 坐标系节点 | 人手参照体 `wearer_hand` **没有几何**(17 件在 visual-map 里)⇒ ⇒ 它**只当腕坐标系**(原点 + 累计角)⇒ 戴在它下面的件随手腕转 | `apps/telehand/space/telehand.json`(成员 `wearer_hand` 的 `geometry.placement`) |
| 手腕绑定 | `geometry.placement.read = joint_angle_cmd@pair:scenario_cond+wearer_hand` + `op = rotate-z` | `apps/telehand/tools/build_space.py`(`PLACEMENT_BINDINGS`) |
| 改挂的件 | 指套 ×5 · 掌板/背板/腕托 · 助力板/弹簧/电机 · 离合 · **臂首节**(⇒ 整条臂)—— 偏移**一字未动** ⇒ 绝对位逐件不变 | `build_space.py`(`TREE`) |
| 求值器改动 | `tools/mesh-export` 三处:① 挂接声明**几何有无都解析** ② 树边从声明表建(父件可以没有几何)③ 装配索引补**坐标系节点**(0 solid)—— 不补它下游会看到**两个根** | `tools/mesh-export/src/main.rs` |
| 实测 | 运动工况 0.001 s → 0.7 s:位姿表里 **56 个成员**变了 · 指套/掌板/臂首节 0°→**30°**(= 手腕指令角)· 远端指 0°→**36°**(= 40° × 0.9)· 远端掌部相机与被抓物**不动** | `artifacts/telehand/dynamic-cad-motion/motion/` |
| 仍缺 | ① **手指屈曲不带动指套**(指节转动没有关节点语义)② 「不掉、不穿手」判不了(内核无重力/接触/自持原语) | `docs/adr/0073-*.md` |

### 1.2 `mech.finger_drive@1.0` —— 主端指令桥

| 项 | 内容 | 出处 |
|---|---|---|
| 作用域 | 成员对 | `fixtures.rs` 2265 |
| 读集 | `joint_angle_cmd` `joint_rate_cmd` | `fixtures.rs` 2266 |
| 写集 | `shaft_angle_in` `shaft_rate_in` | `fixtures.rs` 2267 |
| 失败 | 无(写出的值必有限 ⇒ 非有限 ⇒ `NON_FINITE_VALUE`) | `fixtures.rs` 4130–4136 |

**语义**:`shaft_angle_in = joint_angle_cmd`;`shaft_rate_in = joint_rate_cmd`(`fixtures.rs` 4130–4133)。
★ 本条**只做运动学适配器**;传动比由**下游的 `mech.gear_ratio` 施加一次**;力/能量链在 `mech.finger_load@1.0`。

> ★★ **踩过的坑(2026-12-26 · 跨实现对拍抓到的,写在这里免得再踩)**:
> 本条**曾经**也乘 `ratio`(`shaft_angle_in = joint_angle_cmd · ratio`)⇒ ⇒ 下游 `mech.gear_ratio`
> 又乘一次 ⇒ ⇒ **比值被乘两遍** ⇒ 实测:`ratio = 0.6` 的拇指,内核算出的指尖力比值 **1.728**
> 而 Python 独立算的是 **2.880**(相对差 40%)⇒ ⇒ 被
> `tools/validate/check_motion_expectations.py` 的**跨实现对拍**(`cross-implementation`)抓到 ⇒ 已改成适配器。
> **教训**:「同一份契约的两次独立实现互相对拍」比「自己看一遍公式」可靠。

### 1.3 `mech.finger_load@1.0` —— 主端载荷链(七级)

| 项 | 内容 | 出处 |
|---|---|---|
| 作用域 | 成员对 | `fixtures.rs` 2270 |
| 读集 | 17 个量(见 §2 表) | `fixtures.rs` 2271–2274 |
| 写集 | 7 个量 | `fixtures.rs` 2275–2276 |
| 失败 | `shaft_full_deg ≤ 0`;`tip_force_target ≤ 0`;`finger_radius ≤ 0` / `cmd_drum_radius ≤ 0` / `remote_finger_len ≤ 0`;`link_efficiency ∉ (0,1]` ⇒ `BAD_RESULT` | `fixtures.rs` 4341–4380 |

| 级 | 做什么 | 写成 | 对应预算轨 |
|---|---|---|---|
| ① | **人力代理**:`u = min(\|shaft_angle_out\|/shaft_full_deg, 1)`;`F_human = human_force_max·u` | —— | 预算 S1(改造:力不再是常数,随输出轴角线性上升) |
| ② | `M_joint = F_human·finger_len` | `joint_torque_cmd` | 预算 S1 |
| ③ | `T_rope = M_joint/finger_radius` | `rope_tension` | 预算 S2 |
| ④ | `τ_shaft = T_rope·drum_radius·link_efficiency` | `shaft_torque_dyn` | 预算 S3 |
| ⑤ | `T_cmd = τ_shaft/cmd_drum_radius` | `cmd_tension` | 预算 S5 |
| ⑥ | `T_tendon = T_cmd/(e^{μ_arm·β_arm}·e^{μ_rem·β_rem})` | `tendon_tension` | 预算 S6 + S7 |
| ⑦ | `F_tip = T_tendon·(tendon_arm/remote_finger_len)·force_stage` | `tip_force_dyn` | 预算 S9 |
| ⑧ | `tip_force_ratio = F_tip/tip_force_target`(**档位无关** ⇒ 判据阈值可跨档复用) | `tip_force_ratio` | —— |

★ **与预算轨的差别只有两处**(其余逐字照抄 `apps/telehand/tools/budget.py` S1–S9,267–451):
① **第 ① 级**:预算里人的指尖力是**常数** `hand.human_fingertip_force_max`;
本条把它换成**随输出轴角线性上升的代理**(§4 边界 1);
② **第 ④/⑤ 级之间**:预算 S4 的**助力带 + 单向离合**那一级**不在本条里**(§4 边界 2)⇒
本条的 `τ_shaft` 是**纯人力**力矩,`T_cmd` 比预算小一个助力增量。
★ **诚实记账**:`spool_radius` 在读集里但**不参与任何算式**(预算 S8 的 `τ_spool = T_tendon·r_spool` 不在本链内)。

---

## 2 · 参数来源(逐量可追)

> ★ **唯一真源**:[`apps/telehand/catalog/params.json`](../../../apps/telehand/catalog/params.json);
> 空间定义由 [`build_space.py`](../../../apps/telehand/tools/build_space.py) 从它生成
> ⇒ 下表左列是**空间里的对级属性**,右列是**参数真源的键路径**。
> 证据级记号沿用参数真源的 `provenance` 段:`A` 公式/手册页码级 · `B` 工程手册或厂商规格表级 · `C` 设计假设(待实测);
> **无 provenance 条目** = 证据级**未登记**(诚实记账,不许假装有)。

### 2.1 指令剖面(① `mech.joint_command`)

| 空间属性 | 值(腕 / 指) | 参数真源键路径 | 生成处 | 证据级 |
|---|---|---|---|---|
| `cmd_angle_start` | 0.0 / 0.0 | `#/motion/wrist/angle_start_deg` · `#/motion/finger/angle_start_deg` | `build_space.py` 1210、1249 | 无 provenance(**场景声明**) |
| `cmd_angle_end` | 30.0 / 40.0 | `#/motion/wrist/angle_end_deg` · `#/motion/finger/angle_end_deg` | 1211、1250 | 无 provenance |
| `cmd_t_start` | 0.05 s / 0.1 s | `#/motion/wrist/t_start_s` · `#/motion/finger/t_start_s` | 1212、1251 | 无 provenance |
| `cmd_t_end` | 0.45 s / 0.6 s | `#/motion/wrist/t_end_s` · `#/motion/finger/t_end_s` | 1213、1252 | 无 provenance |
| `cmd_shape` | 0.0(linear) | `#/motion/shape`(`"linear"`;`"smoothstep"` ⇒ 1.0) | 1214、1253(`SHAPE_CODES`,`build_space.py:76`) | 无 provenance |
| `cmd_full_deg` | 30.0 / 40.0 | `#/motion/wrist/full_deg` · `#/motion/finger/full_deg` | 1215、1254 | 无 provenance |

### 2.2 指令桥(② `mech.finger_drive`)

| 空间属性 | 值(拇/食/中/无名/小) | 参数真源键路径 | 生成处 | 证据级 |
|---|---|---|---|---|
| `ratio` | 0.6 / 0.9 / 1.0 / 1.0 / 0.9 | `#/hand/link_ratio/{指}` | 1239 | 无 provenance(几何比) |

### 2.3 载荷链(③ `mech.finger_load`)

| 空间属性 | 值(拇为例) | 参数真源键路径 | 生成处 | 证据级 |
|---|---|---|---|---|
| `shaft_full_deg` | 51.0 | `#/hand/shaft/travel_by_finger_deg/{指}` | 1256 | `A`(`k_i × 85°`) |
| `human_force_max` | 30 N | `#/hand/human_fingertip_force_max` | 1257 | 无 provenance(MODEL.md §7:设计假设,待实测) |
| `finger_len` | 0.085 m | `#/hand/phalange_len/{proximal+middle+distal}` | 1258 | 无 provenance |
| `finger_radius` | 0.01 m | `#/hand/shaft/finger_effective_radius/{指}` | 1259 | `B` |
| `drum_radius` | 0.016667 m | `#/hand/shaft/shaft_drum_radius_by_finger/{指}` | 1260 | `A`(`r_s = r_f/k`) |
| `link_efficiency` | 0.85 | ★ **无参数真源键** —— 常量写死在 `budget.py:295`(`eta_link = 0.85`)与 `build_space.py:1261` | 1261 | 无 provenance(**诚实记账**) |
| `cmd_drum_radius` | 0.007 m | `#/hand/shaft/command_drum_radius` | 1262 | `A` |
| `cable_mu` | 0.1 | `#/arm/cable/friction_coef` | 1263 | `B`(The Engineering ToolBox PTFE/PTFE μ=0.04 × 2.5 保守裕度) |
| `cable_wrap_deg` | 150 | `#/arm/segments`(5)× `#/arm/guide_pulley/wrap_deg_per_seg`(30) | 1264 | `B` |
| `remote_mu` | 0.15 | `#/remote/tendon/friction_coef` | 1265 | 无 provenance |
| `remote_wrap_deg` | 30 | `#/arm/guide_pulley/wrap_deg_per_seg`(卷筒出口 1 个导向点) | 1266 | `B` |
| `spool_radius` | 0.004 m | `#/remote/spool_radius` | 1267 | 无 provenance(**本条不参与算式**) |
| `tendon_arm` | 0.01 m | `#/remote/tendon_moment_arm` | 1268 | `C`(待 CAD/解剖复核) |
| `remote_finger_len` | 0.06 m | `#/remote/finger_len/{指}` | 1269 | 无 provenance |
| `force_stage` | 1.0 | `#/remote/force_stage_ratio/micro`(force 档 ⇒ 6.0) | 1272 | `A`;**变体覆盖**见 `build_space.py:2007` |
| `tip_force_target` | 10 N | `#/remote/tip_force_target/micro`(force 档 ⇒ 60 N) | 1273 | 无 provenance;**变体覆盖**见 `build_space.py:2008` |

★ **档位口径**:`force_stage` 与 `tip_force_target` 是**档位相关量**,默认值取 micro 档,
由**变体**覆盖(`apps/telehand/variants/*.json`,覆盖逻辑 `build_space.py:2007–2008`)⇒
`tip_force_ratio`(力 / 目标)才是**跨档可比**的量,判据 `tip_force_ratio_ok` 用的就是它。

---

## 3 · 量纲口径

| 量类 | 口径 | 出处 |
|---|---|---|
| **角度**(`cmd_angle_*` `cmd_full_deg` `joint_angle_cmd` `shaft_angle_in/out` `shaft_full_deg`) | **度(deg)** —— 空间约定;框架量纲词表**没有角度** ⇒ 定义层 `dim: null`,单位只写在文档里 | `apps/telehand/MODEL.md` §6;空间属性 `dim` 见 `telehand.json` |
| 角速度 | **度/秒** | 同上 |
| 时间(`cmd_t_start/end`) | 秒(`dim: "s"`) | `telehand.json` |
| 力 / 力矩 / 长度 | `N` / `N*m` / `m` | `telehand.json` 的 `dim` 字段 |
| 无量纲比率(`motion_ratio` `tip_force_ratio` `force_stage` `ratio` `link_efficiency` `cable_mu` `remote_mu`) | `dim: null` | 同上 |
| ★ **本链内部不做弧度换算** | 剖面两端都给**度**;只有 ⑥ 级的绞盘项 `β` 用**弧度**参与 `e^{μβ}`(`fixtures.rs` 4393–4394 的 `to_radians()`) | `fixtures.rs` 4393–4394 |

★ **口径分歧登记(不粉饰)**:本链的 ⑥ 级用 `T_load = T_pull / e^{μβ}`(护套索**只减不增**),
而库里 `mech.tendon@1.0` 的合同口径是 `F_out = F_in·e^{+μβ}`(绞盘口径:驱动侧要出的力)
⇒ **两者符号相反**,这是**已登记的合同与物理张力**
([`docs/design/library-gap-ledger.md`](../library-gap-ledger.md) §6.1-M3),本链照抄**预算轨**的口径。

---

## 4 · 三条诚实的边界

### 4.1 人手握力与角度的线性关系是**声明的代理模型**(不是生理模型)

第 ① 级 `F_human = human_force_max · min(\|shaft_angle_out\|/shaft_full_deg, 1)` 是
**一条声明出来的直线**:握力随输出轴转角线性上升,满行程时取 `human_force_max = 30 N`。

* 它**不是**生理模型:真实的手指屈曲—握力关系是**非线性、迟滞、随个体与姿态变化**的,
  而且与**接触对象**耦合(抓握时才有握力)。
* 它**只**用来把「手在动」变成「链上有力」,让链路在**时间上**有可复核的量;
  **不**用来预测人能出多大力。
* 证据级:`human_force_max` 在参数真源里**没有 provenance 条目** ⇒ 设计假设,待实测
  (`apps/telehand/MODEL.md` §7「人手指力 / 腱力臂:设计假设,待实测」)。
* 真要人机耦合(人—机闭环、接触—握力)⇒ 需要**外部求解器** ⇒ 框架侧是 `T3` 挂载点一档
  ([`docs/design/model-library/t3-mounts.md`](./t3-mounts.md));本条**不**冒充那种能力。

### 4.2 助力带 / 离合那一级**不在动态链里**(仍是预算轨)

预算 S4(`apps/telehand/tools/budget.py` 308–331:助力带绞盘 → 助力索张力 → 助力力矩 → 与人力**叠加**)
是**准静态叠加**:它是**常数力矩**(弹簧 `assist.spring_max_force = 100 N` × 公共带增益)
与**当帧人力**不是同一个量纲口径 ⇒ 本链**不**把它折进来。

* ⇒ 本链算的是**纯人力链**:`shaft_torque_dyn` / `cmd_tension` **不含助力**。
* ⇒ **助力增益仍由预算轨判**(`mech.ratio_criterion` 判 `assist_gain`,`assist_gain_ok` 判据),
  不由本链的任何量判。
* ⇒ 混进动态链的**收益**(能算"助力 + 人动"的合成力矩)与**代价**(助力是准静态量,
  与时变人力相加**没有口径依据**)⇒ 这一层的取舍是**已登记的缺口**,不是遗漏。
* ⇒ 安全性质「**助力只加力不夺权**」仍由 `mech.overrunning_clutch@1.0`(§11.5)单独钉死
  (`mech-clutch-reverse` 用例),本链**不碰**它。

### 4.3 跨成员对的**数据流不可达** ⇒ 每指的动态链必须压在一个成员对上

框架的量按**成员对**归属(`kernel-rs/src/graph.rs` 的依赖图节点是 `(量名, 归属模式)`),
**一个对上的变量,别的对读不到** ⇒

* 手指的动态链必须**整条**压在**同一个对**上:本空间里是 `master_drive_{指}`
  (= `glove_link_{指}` × `master_shaft_{指}`,`build_space.py` 1233–1295),
  三条行为(`hand_joint` role 的 ①、`master_drive` role 的 ②③ 与既有的 `mech.gear_ratio`)都挂在它上面。
* ⇒ **这不是本设计的偏好,是框架现状**:生成器里就是这么写的,注释也这么写的
  (`build_space.py` 1231–1232:「框架的数据流只在『成员对』内流动(跨对读不到别人的量)⇒
  手指角 → 输出轴角 → 索张力 → 指尖力必须同对」)。
* ⇒ 腕对 `wrist_joint` 上也有 ①(腕指令),但腕**没有**输出轴 ⇒ 腕的指令**进不了**手指的力链
  (跨对不可达)⇒ 这也是为什么腕指令只判 `motion_ok`,不参与指尖力链。
* ⇒ 要让"腕动 ⇒ 指动"这类跨对耦合成立,得改**框架机制**(新的归属/传递语义)⇒ 要 ADR
  ([`docs/design/library-gap-ledger.md`](../library-gap-ledger.md) §6.1),**不是**本设计能解决的。

---

## 5 · 登记(接线与门禁)

| 项 | 内容 |
|---|---|
| 规格 | [`conformance/fixtures.md`](../../../conformance/fixtures.md) §11.13 / §11.14 / §11.15 |
| 能力清单 | [`models/catalog.json`](../../../models/catalog.json) 三条(`spec` 分别为 `§11.13` / `§11.14` / `§11.15`) |
| 注册表 | `fixtures.rs` 2466–2468(三个 `extern "C"` 入口) |
| 空间函数 | `hand_motion`(①)· `finger_drive_run`(②)· `finger_load_run`(③) |
| 判据 | `motion_ok`(读 `motion_ratio`,≥ 0.99)· `tip_force_ratio_ok`(读 `tip_force_ratio`,≥ 0.9)—— 两条都是 `mech.range_criterion@1.0` |
| 机检 | `python3 tools/validate/check_library_truth.py` · `python3 tools/validate/check_space_library_reads.py` · `kernel-rs/target/release/simspace-kernel --library check` |
| 期望登记 | `apps/telehand/catalog/motion-expectations.json`(E1 运动被执行 · E2 指尖力达标) |

★ **未做 / 待办(诚实登记)**:

1. **本链没有用例与快照**:§11.15 的「钉住它们的用例」小节**未新增**本链的三条用例
   ⇒ 规格里给的是**手算精确值**(见 §11.13–§11.15 的「精确数值」段),不是机跑快照。
2. **本文件未被文档地图登记**:`docs/design/README.md` 的模型库条目表**未加**本文件(不在本次改动面内)。
3. **`apps/telehand/MODEL.md` §3 的函数表仍是 9 个行为** —— 本链三条**未登记**进该表(同上,不在改动面内)。
4. **§11 的小节号重号**:规格锚点 `§11.13`–`§11.15` 由清单/注册表固定 ⇒
   `conformance/fixtures.md` §11 末尾原有的三条汇总小节(11.13 / 11.14 / 11.15)**沿用旧号未改** ⇒ 重号一处。
