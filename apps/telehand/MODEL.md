# TeleHand · 模型契约（MODEL）

> ★ 本文件是**模型侧的真源说明**：成员 / 量 / 行为 / 判据 / 变体，以及它们与**真实机器**的对应关系。
> 数值真源在 [`catalog/params.json`](./catalog/params.json)；空间定义由它生成（[`tools/build_space.py`](./tools/build_space.py)）。
> 纪律：**不新增系统概念** —— 只用框架的六类（成员 / 成员变量 / 属性 / 函数 / 判据 / 环境假设）+ 三动作（推进一步 / 求接触 / 出判定）。

---

## 0. 一句话

> 穿戴端把**手指屈曲**变成**输出轴转角**（绳传动 + 单向离合 + 电助力），
> 经 **1 m 可弯折臂**的 Bowden 索传到**远端多指手**（自有电机做增力/微操），
> 全过程的力/行程/损耗/保真度由**外部算式**算出，**内核**只负责判定与出证。

---

## 1. 成员（76 个 · 7 个组）

| 组 | 成员 | 现实对应 |
|---|---|---|
| `hand` (20) | `hand_finger_{5}` `glove_link_{5}` `master_shaft_{5}` `encoder_{5}` | 手指、绳鼓连杆、输出轴、编码器 |
| `transmission` (10) | `cable_{5}` `clutch` `assist_spring` `assist_motor` `assist_band` | Bowden 索、超越离合、助力弹簧/电机/公共带 |
| `arm` (24) | `arm_seg_{5}` `arm_joint_{4}` `arm_guide_{5}` `arm_tensioner_{5}` | 铝管节、万向节、导向滑轮、张紧轮 |
| `remote` (26) | `remote_motor_{5}` `remote_spool_{5}` `remote_link_{5}` `remote_finger_{5}` `pad_{5}` | 远端电机、卷筒、连杆、手指、指垫 |
| `sensor` (7) | `camera_wrist` `camera_palm` `object` 等 | 腕/掌相机、被抓物、力传感 |
| `assist` (3) | `assist_spring` `assist_motor` `assist_band` | 助力三件套 |
| `control` (1) | `scenario_cond` | **情景条件载体**（变体覆盖落点） |

---

## 2. 归属键（**只有两种**：成员级 / 成员对级）

| 对 | id 形如 | 承载什么 |
|---|---|---|
| `master_drive_*` | `master_drive_{指}` | 手指→输出轴的绳传动（`ratio` `efficiency` `backlash` `shaft_*`） |
| `master_clutch_*` | `master_clutch_{指}` | 超越离合（`clutch_capacity` `assist_torque` ⇒ `clutch_torque`） |
| `bowden_*` | `bowden_{指}` | 臂内索段（`tendon_len` `pulley_r` `wrap_angle` `friction_coef`） |
| `remote_tendon_*` | `remote_tendon_{指}` | 远端腱（`pulley_r` = 4 mm 卷筒） |
| `remote_drive_*` | `remote_drive_{指}` | 远端电机（`motor_*` `stall_torque` `limit_current`） |
| `pad_contact_*` | `pad_contact_{指}` | 指垫接触（`pad_stiffness` `object_stiffness` `pad_friction_coef`） |
| `arm_bend_*` | `arm_bend_{节点}` | 弯折节点（`seg_len` `wrap_angle` ⇒ `bend_loss` `bend_angle`） |
| `arm_joint_*` | `arm_joint_{节点}` | 万向节转动（`inertia` `damping` `limit_low/high`） |

> ★ **框架规矩（实测出来的，写在这里免得再踩）**：
> ① 对级变量必须挂在**每对独有**的成员上（一个成员的 vars 按量名索引 ⇒ 同名互相覆盖）；
> ② 归属键两侧按**字典序**；
> ③ 每个 scope 要有**专属角色量**（`<role>_role`）—— 否则 scope 谓词读集相交 ⇒ `LAYER_CONFLICT`。

---

## 3. 函数（12 个行为 · 全部来自 `mech-v1` 库）

| 函数 | 库条目 | 作用域角色 | 读 ⇒ 写 |
|---|---|---|---|
| `master_transmission` | `mech.gear_ratio@1.0` | `master_drive` | `ratio` `efficiency` `backlash` `shaft_*_in` `last_dir` ⇒ `shaft_*_out` `trans_loss` `last_dir` |
| `master_clutch` | `mech.overrunning_clutch@1.0` | `master_clutch` | `shaft_torque` `assist_torque` `clutch_capacity` ⇒ `clutch_torque` `clutch_state` |
| `assist_spring_run` | `mech.spring@1.0` | `assist_spring` | `spring_k` `free_len` `spring_len` ⇒ `spring_force` |
| `motor_run` | `mech.motor@1.0` | `motor` | `motor_*` `gear_ratio` `limit_current` `stall_torque` ⇒ `motor_torque` `motor_current` `motor_omega_actual` `motor_stalled` |
| `tendon_run` | `mech.tendon@1.0` | `tendon` | `tendon_len` `tendon_stretch_k` `pulley_r` `wrap_angle` `friction_coef` ⇒ `tendon_force` `tendon_torque` `guide_loss` |
| `arm_bend_loss_run` | `mech.bend_loss@1.0` | `arm_bend` | `seg_len` `wrap_angle` `friction_coef` `tendon_force` ⇒ `bend_loss` `bend_angle` |
| `arm_joint_run` | `mech.revolute@1.0` | `arm_joint` | `joint_angle` `joint_rate` `applied_torque` `inertia` `damping` `limit_*` ⇒ `joint_angle` `joint_rate` `joint_torque` `at_limit` |
| `freeze_budget` | `mech.freeze@1.0` | `freeze` | 7 个 `<名>_in` 属性 ⇒ 7 个 `<名>` 变量 |
| `pad_contact_run` | `mech.finger_pad@1.0` | `pad_contact` | `pad_gap` `pad_stiffness` `object_stiffness` `pad_friction_coef` `pad_slip` ⇒ `pad_force` `pad_contact` `pad_slip` `pad_shear` |
| `hand_motion` | `mech.joint_command@1.0` | `hand_joint` | `cmd_angle_start` `cmd_angle_end` `cmd_t_start` `cmd_t_end` `cmd_shape` `cmd_full_deg` ⇒ `joint_angle_cmd` `joint_rate_cmd` `motion_ratio` |
| `finger_drive_run` | `mech.finger_drive@1.0` | `master_drive` | `joint_angle_cmd` `joint_rate_cmd` `ratio` ⇒ `shaft_angle_in` `shaft_rate_in` |
| `finger_load_run` | `mech.finger_load@1.0` | `master_drive` | `shaft_angle_out` `shaft_full_deg` `tip_force_target` `human_force_max` `finger_len` `finger_radius` `drum_radius` `link_efficiency` `cmd_drum_radius` `cable_mu` `cable_wrap_deg` `remote_mu` `remote_wrap_deg` `spool_radius` `tendon_arm` `remote_finger_len` `force_stage` ⇒ `joint_torque_cmd` `rope_tension` `shaft_torque_dyn` `cmd_tension` `tendon_tension` `tip_force_dyn` `tip_force_ratio` |

> ★ **后三条(2026-12-26 · ADR-0073)= 穿戴态运动链**:「手怎么动」(`hand_motion`,**外生输入**)⇒
> 「输出轴怎么跟」(`finger_drive_run`)⇒ 「链上因此有了什么力」(`finger_load_run`)。
> ⇒ 三条必须**落在同一个成员对**上(`master_drive_<指>`):**框架的数据流只在成员对内流动**。
>
> ★ `mech.freeze@1.0` 是本项目的**架构关键**：**外部算式算预算 → 冻结值进属性 → 运行期搬进变量 → 判据读变量**。
> 没有它，判据就只能读属性（`EMPTY_WINDOW`）或读无写者的变量（`NO_WRITER`）—— 两条都是实测。

---

## 4. 判据（9 条 ⇒ 四槽判定记录）

| 判据 | 库条目 | 读 | 阈值 | 含义 |
|---|---|---|---|---|
| `fidelity_ok` | `mech.fidelity_criterion` | `angle_err_deg` | ≤ 2.0° | **指令保真度** |
| `backlash_ok` | `mech.range_criterion` | `backlash_deg` | 0…0.6° | **回差** |
| `cable_loss_ok` | `mech.range_criterion` | `loss_frac` | 0…0.25 | **沿程摩擦损耗** |
| `tension_variation_ok` | `mech.range_criterion` | `tension_var` | ±0.15 | **弓形效应引起的张力波动** |
| `assist_gain_ok` | `mech.ratio_criterion` | `assist_gain` | ≥ 2.0 | **助力增益** |
| `tip_force_ok` | `mech.range_criterion` | `tip_force_N` | 0…1000 N | **指尖力** |
| `energy_ok` | `mech.range_criterion` | `energy_J` | 0…120 J | **能量预算** |
| `motion_ok` | `mech.range_criterion` | `motion_ratio` | 0.99…1.0 | **动态**:指令角占满行程的比例(窗口内最大)⇒ 判「运动有没有被执行」 |
| `tip_force_ratio_ok` | `mech.range_criterion` | `tip_force_ratio` | ≥ 0.9 | **动态**:握合过程中指尖力 / 该档目标 ⇒ 判「设计把力送到没有」 |

> 另有两类**不写成判据、但必须核**的安全项：
> **离合异向传递力矩 = 0**（不被顶手）· **关节限位余量 ≥ 3°**。

---

## 5. 变体（6 条 · 装载期覆盖）

| 变体 | 场景 | 内核实跑结论（`run/out/kernel-run-summary.json`） |
|---|---|---|
| `A-baseline` | micro 远端 + 穿戴端助力 | 8 成立 / 1 不成立（**沿程损耗**） |
| `B-remote-assist` | 助力搬到远端 | 7 成立 / 1 不成立 / **1 判不了**（助力增益） |
| `C-force-remote` | force 档（1:6 增力级） | 8 成立 / 1 不成立 |
| `D-belt-power` | 动力走臂（同步带 + 万向轴） | 8 成立 / 1 不成立 |
| `E-no-assist` | 关助力（纯人力基线） | 7 成立 / 1 不成立 / **1 判不了** |
| `F-bend-extreme` | 5 节全弯 ±35° | 6 成立 / **3 不成立**（保真度 / 损耗 / 限位） |

> ★ **变体不是"再来一遍"，是"换一个工况看结论怎么变"** —— 这是框架变体机制在本项目的用法。

---

## 6. 量纲口径（**一条坑**）

| 量类 | `dim` | 单位写在 |
|---|---|---|
| 长度 m / 力 N / 力矩 N·m / 能量 J / 电流 A | 框架词表内 | 定义层 |
| **角度（rad/deg）** | **`null`（无量纲）** | ★ **只在本文/文档里**（内核单位表无 rad） |
| 无量纲比率 | `null` | —— |

> ⚠ **代价**：角度的单位信息不在定义层 ⇒ 有单位混淆风险（已记入缺口台账）。

---

## 7. 诚实边界（**模型侧**）

| 边界 | 说明 |
|---|---|
| 外部算式负责物理，框架负责判定 | 框架**不核验物理正确性**（这是它的既定边界） |
| 弓形余长模型（`R_b=30 mm`） | **证据级 C · 工程估算 · 待实测** |
| 人手指力 / 腱力臂 | 设计假设，待实测 |
| `mech.tendon` 的绞盘项按乘法写 | 预算按负载侧除法 ⇒ **口径不同**，已记台账 |
| 指垫接触 = 线性刚度 + 库仑摩擦 | 软指垫的真实本构更复杂 ⇒ 缺口 L5 |
| 关节限位余量 3° | 设计选择 |
| ~~没有"随时间变化的外部输入"~~ | **2026-12-26 已补**:`mech.joint_command@1.0` 给出**按时间剖面**的关节角(外生输入)⇒ 动态判据 `motion_ok` / `tip_force_ratio_ok` 成立;**人力与角度的关系仍是声明的代理**(人手模型不在框架内)⇒ 缺口 G7 仍在 |
