# TeleHand —— 架构契约（**唯一真源 / 跨人协作的合同**）

> ★ **这份文件由 Lead 维护**，是本项目**所有并行分工的共同依据**。
> 任何人改数值 ⇒ 改 `catalog/params.json`；任何人改**接口语义** ⇒ 先改本文件再改代码。
> 本文件**不是**成果文档，是**接口**。成果在 `docs/`、`space/`、`media/`。

---

## 0. 一句话与验收口径

**TeleHand = 穿戴式操纵端（纯机械 + 电助力） → 1 m 可弯折机械传动臂 → 远端多指机械手（增力 / 微操 / 助力电机 / 记录 / 摄像头）。**

**"完成"的唯一口径（用户原话翻译成可核对条件）**：

| # | 完成条件 | 核对方式 |
|---|---|---|
| C1 | **空间定义可装载、力学判据可跑**，判定记录逐字段可复核 | 内核 `--request … --envelope` 退出码 0/1 可区分，判定记录落盘 |
| C2 | **CAD 能落地**：每个自制件有 STL/DXF，能打印/能加工；装配图有尺寸链 | `media/stl/*.stl` 可读、`media/dxf/*.dxf` 过 `verify_dxf`、装配图存在 |
| C3 | **能采购**：BOM 每行有型号 / 规格 / 数量 / 出处 / 单价区间 / 不确定度 | `docs/bom.csv` + `catalog/parts-*.json` |
| C4 | **能装配**：制造计划给出工序、工具、公差、校准流程、装配顺序 | `docs/manufacturing-plan.md` |
| C5 | **长视频 ≥ 5 分钟**：宏观总装 → 机构原理 → 各自由度 → 助力 → 远端操作 → 判据与诚实边界 | `media/telehand-demo.mp4` 时长 ≥ 300 s，帧数与 fps 可核 |
| C6 | **库函数对账**：库函数哪些已满足 / 哪些缺失 / 框架自身暴露什么问题 ⇒ 有台账 | `docs/design/library-gap-ledger.md`（框架侧） |

> ⚠ **诚实边界**：本项目**不是**"通用机械手设计"，是**一套可落地 + 可仿真 + 可复核的具体装置**。
> 视频是**设计说明动画**（数据来自模型，不是实拍）——这一点必须在视频里说清楚。

---

## 1. 系统架构（三段式，**传信与承力分离**）

```
   [A 穿戴端]  ──指令(5 路 Bowden 索)──▶  [B 1m 传动臂]  ──指令──▶  [C 远端手]
   人手 + 指套 + 连杆                    5 节 × 200 mm              5 指 + 电机盒
   + 输出轴 + 编码器                      万向节 + 导向滑轮           + 摄像头 + 记录
   + 单向离合 + 助力弹簧 + 助力电机
        ▲ 助力只"加力"不"夺权"：离合器允许人手自由带动
```

### 1.1 A 段 · 穿戴端（**纯机械 + 电助力**）

| 子件 | 机械方案 | 关键点 |
|---|---|---|
| 指套 | 每指 3 段（近/中/远）薄壁可打印件，扣在指节 | 尺寸三档（S/M/L）⇒ 变体 |
| **指节绳鼓** | 绳固定在指套上，随指节屈曲卷绕在**指节小鼓**上 | 鼓半径 = **r_f,i = k_i × 12 mm**（7.2/10.8/12/12/10.8 mm）⇒ **恒比、无奇异点** |
| **输出轴卷筒** | 每指 1 根轴 + 1 个带槽卷筒，**r_s = 12 mm（∅24）** | 索行程 = r_f,i × 85° ⇒ **10.7/16.0/17.8/17.8/16.0 mm** ⇒ **输出轴转角 = k_i × 85° = 51.0/76.5/85.0/85.0/76.5°** |
| **恒力张紧器** | 每指 1 个（打印件 + 弹簧），消除索松弛 | ★ 直接决定"回差 ≤ 0.6°"能不能达标 |
| 输出轴 | 每指 1 根，∅6 轴 + **AS5600** 级 12 bit 绝对编码器 | 孔径 ∅6.0 正对轴径；分辨率 0.0225°/LSB |
| **单向离合** | 每指 1 个**超越离合轮**（容量 3.0 N·m），装在输出轴与助力侧 | ★ 助力源断电 ⇒ 人手零阻力 |
| **助力源** | **1 套**（助力弹簧 + 绞盘）⇒ **公共助力带**分到 5 个离合轮 | 单套助力，避免 5 套弹簧的重量 |
| 助力弹簧 | 线性弹簧 k=2.0 N/mm，预压 20 N，行程 40 mm | 最大助力 100 N（叠加在指端力上） |
| 助力电机 | 12 V 减速电机 + 绞盘 ∅10 | 拉索张紧；断电松索 |
| 传感 | 编码器 ×5 · 索张力（弹簧片+霍尔）×1 · 可选 IMU | 张力 = 助力是否真的在出力 |

**力学链**：人力 → 指套 → 指节绳鼓 → 索 → 输出轴卷筒 → (离合叠加助力) → 编码器 → 指令索。

> ★ **V1 为什么选"绳传动"而不是刚性四杆**：① **恒传动比**（四杆的比值随位形变化 ⇒ 还要额外标定曲线）；
> ② **无奇异点**（四杆在接近死点时行程塌陷 —— 已在 CAD 阶段实测撞上：37° vs 需要的 85°）；
> ③ **可加工**（鼓 + 槽 + 绳锚）；④ 引入的**松弛/回差已在模型内**（Bowden 损耗 + 张力波动），不是新问题。
> **刚性四杆保留为变体 V4**（layout 稿标注"刚性版，可换装"），其**非线性传动比**是框架缺口 **G1 关节非线性**的原始证据。


### 1.2 B 段 · 1 m 传动臂（**弯折后结构一样**）

- 5 节 × 200 mm，6061 铝管 ∅25 × 2 mm；节间 **Hooke 万向节**（允许单节 ±35°，全臂可绕障碍）。
- 每节末端 1 组 **导向滑轮**（∅20）+ 1 个 **张紧弹簧轮**；索路经节点转向 ⇒ 弯折只增摩擦、不丢行程。
- **指令通道**：每指 1 根 Bowden 内丝（∅1.5 不锈钢 7×7）+ PTFE 外管（∅3）。
- **动力通道**：主方案 = **远端自带电机** ⇒ 臂只传信号、不传力 ⇒ 弯折不影响负载能力。
  变体 A = **穿戴端助力、动力走臂**（同步带/万向轴）⇒ 弯折误差进入载荷路径 ⇒ 需量化。
- **"结构还是一样"的可核对口径**（不是口号，是判据）：
  **F1 指令保真度**：任意弯折角组合下，远端角度误差 ≤ 2.0°；
  **F2 回差**：全行程往返回差 ≤ 0.6°；
  **F3 摩擦损耗**：全力拉索的沿程损耗 ≤ 25%；
  **F4 变形**：索张力变化 ≤ ±15%（张力随行程的"弓形效应"）。

### 1.3 C 段 · 远端手（**多分支**）

| 分支 | 定位 | 差异 |
|---|---|---|
| `micro` | 微操 | 小步进（0.05 mm 分辨率）、指尖力 10 N、相机双路 |
| `force` | 增力 | **1:6 增力放在远端电机盒的减速级**（★ **不放指根杠杆** —— 那会把行程压到 1/6）⇒ 指尖力 60 N、分辨率 0.5 mm |
| `dual` | 双模式 | 可切 micro/force，带离合换挡 |

- 每指 1 根腱（∅1.5 钢索），卷筒 ∅8（r=4 mm）⇒ 扭矩 = F·r；
- 电机盒：每指 1 路 12 V 减速电机 + 编码器 + 霍尔（力传感）；
- 记录：关节角 / 腱张力 / 电流 / 时间戳 ⇒ 落进**空间定义的成员变量**（⇒ 状态记录可回放）；
- 摄像头：腕部 RGB + 掌部 RGB ⇒ **位姿与时间戳由本项目产出，渲染在另一 session**（接口：帧交接面 `simspace-frame-handoff/1.0`）。

---

## 2. 关键参数（**初值**；唯一可改处 = `catalog/params.json`）

| 组 | 参数 | 初值 |
|---|---|---|
| 手 | 指节长 近/中/远 | 40 / 25 / 20 mm |
| 手 | 手指屈曲范围 | 0–85° |
| 手 | 连杆比 k（拇/食/中/无名/小） | 0.6 / 0.9 / 1.0 / 1.0 / 0.9 |
| 手 | **指节绳鼓半径** r_f,i = k_i × 12 mm | 7.2 / 10.8 / 12 / 12 / 10.8 mm |
| 手 | **输出轴卷筒半径** r_s | 12 mm（∅24） |
| 手 | **各指输出轴转角** = k_i × 85° | 51.0 / 76.5 / 85.0 / 85.0 / 76.5° |
| 手 | 编码器 | AS5600 级 12 bit（0.0225°/LSB） |
| 手 | 助力弹簧 k / 预压 / 行程 | 2.0 N/mm / 20 N / 40 mm ⇒ 100 N |
| 手 | 助力源数 / 离合轮数 | **1 套** / **5 个**（公共助力带分配） |
| 手 | 离合器容量 | 3.0 N·m |
| 手 | 人手指端力（设计上限） | 30 N（单指） |
| 臂 | 节数 × 长度 | 5 × 200 mm（总 1000 mm） |
| 臂 | 单节弯折上限 | ±35° |
| 臂 | 内丝 / 外管 | ∅1.5 不锈钢 / ∅3 PTFE |
| 臂 | 导向滑轮 ∅ / 包角 | ∅20 / 每节 30° |
| 臂 | 沿程摩擦系数（PTFE+钢） | 0.18 |
| 远端 | 指长 拇/食/中/无名/小 | 60 / 75 / 85 / 80 / 65 mm |
| 远端 | 卷筒 ∅8 ⇒ r=4 mm | 腱张力→扭矩 1:4 |
| 远端 | 指根杠杆比 | **1.0**（不缩行程） |
| 远端 | **远端电机盒增力级** | **1:6**（force 档） |
| 远端 | 指尖力 micro / force | 10 N / 60 N |
| 远端 | 电机 | 12 V 减速电机，1:30，空载 300 rpm |
| 远端 | 负载 | 抓取 500 g 物体 |
| 电 | 供电 | 穿戴端 12 V/3 A；远端 24 V/5 A（外部） |
| **量纲** | 角度 | ★ **`dim: null`（无量纲）**，单位 rad 只写在 MODEL.md 量表 ⇒ 单位混淆风险已记入缺口台账 |

---

## 3. 空间定义成员（`space/telehand.json`）

**成员**（组 = 子系统）：
`hand_fingers[5]` · `glove_link[5]` · `master_shaft[5]` · `encoder[5]` · `clutch` · `assist_spring` · `assist_motor` ·
`arm_seg[5]` · `arm_joint[4]` · `arm_guide[5]` · `arm_tensioner[5]` · `cable[5]` ·
`remote_motor[5]` · `remote_spool[5]` · `remote_link[5]` · `remote_finger[5]` · `pad[5]` · `object` · `camera_wrist` · `camera_palm`

**成员变量**（节选）：`joint_angle` `joint_rate` `joint_torque` `shaft_angle` `shaft_torque` `cable_length` `cable_tension` `tendon_tension` `motor_current` `motor_omega` `pad_force` `pad_slip` `assist_gain` `command_angle` `actual_angle` `fidelity_error` `energy`

**属性**：`link_ratio` `gear_ratio` `efficiency` `backlash` `spring_k` `free_len` `clutch_capacity` `pulley_r` `wrap_angle` `friction_coef` `lever_ratio` `mass` `limit_low` `limit_high` `stiffness` `material`

**函数**（`mech-v1` 行为库，见 §4）+ **判据**（保真度 / 回差 / 助力增益 / 指尖力 / 损耗 / 限位 / 能耗）

---

## 4. `mech-v1` 行为库契约（**框架侧与仿真侧共用**，精确规格由框架线写进 `conformance/fixtures.md`）

| id | 作用域 | 读 | 写 | 语义（摘要） |
|---|---|---|---|---|
| `mech.revolute@1.0` | pair | `joint_angle` `joint_rate` `applied_torque` `inertia` `damping` `limit_low` `limit_high` | `joint_angle` `joint_rate` `joint_torque` `at_limit` | 转动副积分 + 限位钳位 |
| `mech.gear_ratio@1.0` | pair | `shaft_angle_in` `shaft_rate_in` `shaft_torque_in` `ratio` `efficiency` `backlash` | `shaft_angle_out` `shaft_rate_out` `shaft_torque_out` `trans_loss` | 传动比 + 效率 + **换向回差**（需状态 `last_dir`） |
| `mech.tendon@1.0` | pair | `tendon_len` `tendon_stretch_k` `pulley_r` `wrap_angle` `friction_coef` | `tendon_force` `tendon_torque` `guide_loss` | 弹性 + **绞盘效应** `F_out = F_in·e^{μβ}` |
| `mech.spring@1.0` | pair | `spring_len` `free_len` `spring_k` | `spring_force` | `F = k(L−L0)` |
| `mech.overrunning_clutch@1.0` | pair | `shaft_torque` `assist_torque` `clutch_capacity` | `clutch_torque` `clutch_state` | 同号才传力（≤ 容量），异号 = 0（人手自由） |
| `mech.motor@1.0` | pair | `motor_omega` `motor_voltage` `motor_kv` `motor_r` `gear_ratio` `limit_current` `stall_torque` | `motor_torque` `motor_current` `motor_omega_actual` `motor_stalled` | 力矩-转速 + 限流 + 堵转 |
| `mech.finger_pad@1.0` | pair | `pad_gap` `pad_stiffness` `object_stiffness` `friction_coef` | `pad_force` `pad_contact` `pad_slip` `pad_shear` | 指垫接触 + 摩擦滑移 |
| `mech.bend_loss@1.0` | pair | `wrap_angle` `friction_coef` `tendon_force` `seg_len` | `bend_loss` `bend_angle` | 弯折节点损耗（可并入 tendon；独立更便于**按弯折角分组取证**） |
| `mech.joint_command@1.0` | pair | `cmd_angle_start` `cmd_angle_end` `cmd_t_start` `cmd_t_end` `cmd_shape` `cmd_full_deg` | `joint_angle_cmd` `joint_rate_cmd` `motion_ratio` | **外生关节运动指令**(按时间剖面)——「手怎么动」是场景给定的输入 |
| `mech.finger_drive@1.0` | pair | `joint_angle_cmd` `joint_rate_cmd` `ratio` | `shaft_angle_in` `shaft_rate_in` | 主端指令桥:手指关节角 × 传动比 ⇒ 输出轴角 |
| `mech.finger_load@1.0` | pair | `shaft_angle_out` `shaft_full_deg` `tip_force_target` `human_force_max` `finger_len` `finger_radius` `drum_radius` `link_efficiency` `cmd_drum_radius` `cable_mu` `cable_wrap_deg` `remote_mu` `remote_wrap_deg` `spool_radius` `tendon_arm` `remote_finger_len` `force_stage` | `joint_torque_cmd` `rope_tension` `shaft_torque_dyn` `cmd_tension` `tendon_tension` `tip_force_dyn` `tip_force_ratio` | 主端载荷链:人力(代理)→ 关节力矩 → 索张力 → 远端指尖力(照抄 `budget.py` S2–S9 口径) |

**穿戴态运动链**（2026-12-26 · ADR-0073）：`mech.joint_command@1.0` → `mech.finger_drive@1.0` →
`mech.finger_load@1.0` —— 三条**必须同一个成员对**（数据流只在成员对内流动）⇒ 落在 `master_drive_<指>` 上。

**判据**：`mech.range_criterion@1.0`（区间：min/max）、`mech.fidelity_criterion@1.0`（误差 ≤ 阈值）、
`mech.ratio_criterion@1.0`（助力增益 ≥ 阈值）——**统一落到框架已有的四槽判定记录**。

> ★ **纪律**：**不新增系统概念**（六类 / 三动作 / 四槽 / 归属键两条不动）；
> 新行为 = 新夹具（新注册项 + 规格 + 用例 + 快照），照 `sub.*`/`le.*` 先例。

---

## 5. 变体矩阵（`variants/*.json`，装载期覆盖）

| 变体 | 改动点 | 目的 |
|---|---|---|
| `A-baseline` | micro 远端 + 穿戴端助力 | 基准 |
| `B-remote-assist` | 助力在远端（无离合） | 对比"助力在哪端" |
| `C-force-remote` | force 档远端（杠杆 1:6） | 增力对比 |
| `D-belt-power` | 动力走臂（同步带 + 万向轴） | 弯折误差进入载荷路径 |
| `E-no-assist` | 关掉助力 | 纯人力基线（人机比对照） |
| `F-bend-extreme` | 5 节全弯 ±35° | 保真度最坏工况 |

---

## 6. 交付物清单（**缺一件 = 未完成**）

| 产物 | 路径 | 责任分工 |
|---|---|---|
| 架构契约 | `ARCHITECTURE.md` | **Lead**（只读） |
| 参数真源 | `catalog/params.json` | mech-spec |
| 空间定义 + 变体 | `space/telehand.json` · `variants/*.json` | mech-spec |
| 力学预算 / 判据 | `tools/budget.py` · `run/out/*.json` | mech-spec |
| 机构 / 预算 / 决策 / 电气文档 | `docs/mechanism-design.md` · `docs/force-and-tolerance-budget.md` · `docs/decision-table.md` · `docs/electrical-and-control.md` | mech-spec |
| 模型契约 | `MODEL.md` | mech-spec |
| 参数化 CAD | `tools/gen_cad.py` → `media/stl/*.stl` · `media/dxf/*.dxf` · `media/assembly.svg` | mech-cad |
| 自制件清单 | `catalog/parts-made.json` | mech-cad |
| 布局施工图 | `docs/layout-and-fixture.md` | mech-cad |
| 制造计划 | `docs/manufacturing-plan.md` | mech-cad |
| 采购清单 | `docs/bom.csv` · `catalog/parts-*.json` | mech-cad |
| 长视频（≥5 min） | `tools/gen_video.py` → `media/frames/` · `media/telehand-demo.mp4` | mech-video |
| 视频脚本 / 分镜 | `docs/video-plan.md` | mech-video |
| 库函数缺口台账 | `docs/design/library-gap-ledger.md` | framework-lib |
| 库查询面 + 调用台账 | 内核 CLI + `conformance/` | framework-lib |
| 行为库 `mech-v1` | `kernel-rs/src/fixtures.rs` + `conformance/fixtures.md` + 用例 | framework-lib |

---

## 7. 工作纪律（照抄框架既有纪律，不新增）

1. **真源唯一**：数值只在 `catalog/params.json`；空间定义由它生成；CAD/视频从它读 ⇒ 不许各写一份。
2. **外部算式**：力学/几何算式放 `tools/`（脚本只做测量与算术）⇒ **不许有第二个内核实现**。
3. **零第三方依赖**（内核）：`kernel-rs/Cargo.toml` 的 `[dependencies]` 仍为空。
4. **不改既有语义**：不碰 `asm.*` / `conf.*` / `le.*` / `sub.*` 的行为与快照。
5. **每条结论配机检**：不许停在纸面（命令 + 日期 + 数字）。
6. **诚实缺口**：没做到的写进 §「诚实缺口」，不藏。
7. **写入面互不重叠**：本表 §6 是**唯一**授权；越界先问 Lead。

---

## 8. 已知风险（先记着，别等踩）

| 风险 | 影响 | 处置 |
|---|---|---|
| Bowden 索摩擦随弯折角变化 ⇒ 指令非线性 | 保真度判据可能不达标 | 量化后给"弯折角 vs 误差"曲线；必要时换变体 D |
| 助力离合器方向判定易错 | 人手被"顶手"（不可接受） | `mech.overrunning_clutch` 单独用例 + 反向用例 |
| 远端 5 指腱索共 5 路 + 相机 ⇒ 装配拥挤 | 装配不现实 | 布局稿必须给尺寸链与走线通道 |
| 视频必须 ≥5 min 且"细节可辨" | 单分辨率看不到机械细节 | 多机位 + 局部特写 + 剖视，脚本在 `docs/video-plan.md` |
| 5 只手并行 ⇒ 文档/代码漂移 | 返工 | 本文件 + `params.json` 双单一真源 + 每日对账 |
