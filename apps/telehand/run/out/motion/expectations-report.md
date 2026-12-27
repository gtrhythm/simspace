# 运动期望仲裁报告(ADR-0071)

★ 仲裁顺序:**先查仿真 → 后查期望 → 再归因**;归因四分类 = 仿真错 / 期望错 / 设计缺口 / 未覆盖。

| 期望 | 层 | 结论 | 归因 | 说明 |
|---|---|---|---|---|
| `E1.motion-realized` | L1 | 成立 | — | 手真的动了(运动指令被执行) |
| `E2.tip-force-delivered` | L2 | 成立 | — | 握合过程中远端指尖力达到该档目标 |
| `E3.wrist-carrying` | L1 | 判不了 | 未覆盖 | 设备随手一起转(穿戴保持) |
| `E4.master-effort-within-human-limit` | L2 | 判不了 | 无鉴别力 | 主端所需关节力矩不超过人的能力上限 |
| `E5.backlash-within-target` | L2 | 成立 | — | 运动链回差在设计目标内 |
| `E6.cable-loss-within-target` | L2 | 成立 | — | 绳传动沿程损耗在设计目标内 |
| `E7.tension-variation-within-target` | L2 | 成立 | — | 索张力波动在设计目标内 |
| `E8.assist-gain-at-least-2` | L2 | 成立 | — | 助力增益达到设计目标(人机增益 ≥ 2) |
| `E9.tip-force-within-envelope` | L2 | 成立 | — | 远端指尖力在安全包络内 |
| `E10.energy-within-target` | L2 | 成立 | — | 单次握合能耗在设计目标内 |
| `E11.fidelity-within-target` | L2 | 成立 | — | 主端-远端角度保真在设计目标内 |

## 期望纪律(兄弟树 H02–H04 口径 · 只报告不判红)

- **H02 判据↔期望双向对账**:9/9 条判据有期望出处
- **H03 观测量唯一写者**:9 个观测量 · 无写者 0 · 多写者 0 · 属性冒充 0
- **H04 判定口径已声明**:0 条期望缺口径声明

## `E1.motion-realized` —— 手真的动了(运动指令被执行)

- **说法**:在 G-worn-motion 工况下,运动剖面走到 0.60 s 时,五指与手腕的指令角都应到达各自满行程(运动比例 ≥ 0.99)。
- **出处**:scenario-declaration(apps/telehand/catalog/params.json#/motion)—— 手怎么动是**场景声明**(外生输入);神经肌肉系统不在框架内 ⇒ 这一条只判『指令有没有被执行』,不判『人能不能做到』。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"wrist_joint": "成立", "master_drive_thumb": "成立", "master_drive_index": "成立", "master_drive_middle": "成立", "master_drive_ring": "成立", "master_drive_pinky": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过
- **健全性 cross-implementation**:通过

## `E2.tip-force-delivered` —— 握合过程中远端指尖力达到该档目标

- **说法**:握合到指令行程(40°)时,远端指尖力应达到该档目标( micro 档 10 N / force 档 60 N)的 90% 以上。
- **出处**:design-target(apps/telehand/catalog/params.json#/remote/tip_force_target)—— 目标值来自参数真源;判据用的是**比值**(tip_force_dyn / tip_force_target)⇒ 阈值跨档位通用。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"master_drive_thumb": "成立", "master_drive_index": "成立", "master_drive_middle": "成立", "master_drive_ring": "成立", "master_drive_pinky": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过
- **健全性 cross-implementation**:通过

## `E3.wrist-carrying` —— 设备随手一起转(穿戴保持)

- **说法**:手腕转动 30° 时,戴在手上的设备应随手一起转(穿戴保持:不掉、不穿手、不错位)。
- **出处**:user-requirement(用户 2026-12-26 原话:『这个设备穿戴在手上,手运动,设备跟着运动』)—— 这是**穿戴态的核心要求**,但今天判不了。
- **结论**:判不了
- **归因**:未覆盖
- **未覆盖**:内核**没有重力/自由落体/静置/自持原语**,也**没有挂接树(placement)的运行期求值** ⇒ 穿戴保持(不掉、不穿手)与位姿跟随今天**没有可判的量**。

## `E4.master-effort-within-human-limit` —— 主端所需关节力矩不超过人的能力上限

- **说法**:屈指过程中,主端 MCP 关节力矩不得超过人的能力上限(指尖力 30 N × 指长 85 mm = 2.55 N·m)。
- **出处**:design-target(apps/telehand/catalog/params.json#/hand/human_fingertip_force_max)
- **结论**:判不了
- **归因**:无鉴别力
- **无鉴别力**:★ **当前的人手代理**把握力定义成『随输出轴转角线性上升到人的上限』⇒ M = F_human·L ≤ 上限 **恒成立** ⇒ 这条期望**没有鉴别力**(恒真)。它仍然被记录,但**不能**用来判设计好坏。

## `E5.backlash-within-target` —— 运动链回差在设计目标内

- **说法**:G-worn-motion 工况全程,运动链可写节点(arm_joint_1–4;这 7 个量按运动链广播,freeze 预算口径下只有这四条关节对可写)的回差 backlash_deg 应在 [0.0, 0.6] deg 内(全程 max 过判)。
- **出处**:design-target(apps/telehand/catalog/params.json#/targets)—— 上限来自设计目标真源 params.json#/targets/backlash_max_deg = 0.6 deg;设计值(优化前口径)是 hand/shaft/backlash_deg = 0.25 deg(棘爪间隙 0.20° + 卷筒槽隙 0.05°,provenance level C,待装配后回差实测)⇒ 期望判的是"实测回差不超过设计目标 0.6",不是"等于设计值 0.25"。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"arm_joint_1": "成立", "arm_joint_2": "成立", "arm_joint_3": "成立", "arm_joint_4": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过
- **健全性 cross-implementation**:通过

## `E6.cable-loss-within-target` —— 绳传动沿程损耗在设计目标内

- **说法**:G-worn-motion 工况全程,运动链可写节点(arm_joint_1–4)的沿程损耗 loss_frac 应在 [0.0, 0.25] 内(全程 max 过判)。
- **出处**:design-target(apps/telehand/catalog/params.json#/targets)—— 上限来自设计目标真源 params.json#/targets/cable_loss_max_frac = 0.25;相关设计口径:arm/cable/pre_tension 的注释"T_nom ≥ ΔT/0.15"(弓形效应判据按 15% 损耗反解预紧)⇒ 判据的 0.25 比 15% 反解口径更宽松,是**安全上限**而非设计点。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"arm_joint_1": "成立", "arm_joint_2": "成立", "arm_joint_3": "成立", "arm_joint_4": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过
- **健全性 cross-implementation**:通过

## `E7.tension-variation-within-target` —— 索张力波动在设计目标内

- **说法**:G-worn-motion 工况全程,运动链可写节点(arm_joint_1–4)的张力波动 tension_var 应在 [−0.15, 0.15] 内(全程 max 过判;双侧对称 ⇒ 抛体两侧都算被推翻)。
- **出处**:design-target(apps/telehand/catalog/params.json#/targets)—— 上限来自设计目标真源 params.json#/targets/tension_variation_max_frac = 0.15;同一口径的力学出处:arm/cable/pre_tension(预紧 2 N 由弓形效应判据按 ΔT/0.15 反解 ⇒ 0.15 正是"张力波动/预紧"的设计比例)。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"arm_joint_1": "成立", "arm_joint_2": "成立", "arm_joint_3": "成立", "arm_joint_4": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过
- **健全性 cross-implementation**:通过

## `E8.assist-gain-at-least-2` —— 助力增益达到设计目标(人机增益 ≥ 2)

- **说法**:G-worn-motion 工况全程,在**助力离合级**(助力弹簧作用处,五条 master_clutch_* 对)读的助力增益 assist_gain 应 ≥ 2.0(全程 max 过判)。
- **出处**:design-target(apps/telehand/catalog/params.json#/targets)—— 下限来自设计目标真源 params.json#/targets/assist_gain_min = 2.0;可达成性出处:assist/clutch_capacity = 3.0 N·m(每指超越离合轮,对最大助力力矩 1.2 N·m 有 2.5× 裕度,provenance level B)⇒ 2.0 的目标在助力硬件能力之内。★ 作用对象口径:assist_gain 的源头是预算轨属性 assist_gain_in(=3.255,只放在 5 个 master_clutch_* 对上)⇒ 增益必须在助力离合级读;臂关节上框架没有这个量(独立覆盖缺口,见台账 §3bp)。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"master_clutch_thumb": "成立", "master_clutch_index": "成立", "master_clutch_middle": "成立", "master_clutch_ring": "成立", "master_clutch_pinky": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过
- **健全性 cross-implementation**:通过

## `E9.tip-force-within-envelope` —— 远端指尖力在安全包络内

- **说法**:G-worn-motion 工况全程,五指远端指尖力 tip_force_N 应在 [0.0, 1000.0] N 内(全程 max 过判)。
- **出处**:design-target(apps/telehand/catalog/params.json#/targets)—— 上限 1000.0 N 是**空间判据自带的安全上限**(声明值:空间 criteria tip_force_ok params.max;params.json 的 targets 只给了**下限** tip_force_min_N micro 8 N / force 50 N ⇒ 下限归 E2 判,本条只判安全包络)。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"arm_joint_1": "成立", "arm_joint_2": "成立", "arm_joint_3": "成立", "arm_joint_4": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过
- **健全性 cross-implementation**:通过

## `E10.energy-within-target` —— 单次握合能耗在设计目标内

- **说法**:G-worn-motion 工况全程,传动链能耗 energy_J 应在 [0.0, 120.0] J 内(全程 max 过判)。
- **出处**:design-target(apps/telehand/catalog/params.json#/targets)—— 上限来自设计目标真源 params.json#/targets/energy_max_J = 120.0 J。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"arm_joint_1": "成立", "arm_joint_2": "成立", "arm_joint_3": "成立", "arm_joint_4": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过
- **健全性 cross-implementation**:通过

## `E11.fidelity-within-target` —— 主端-远端角度保真在设计目标内

- **说法**:G-worn-motion 工况全程,运动链可写节点(arm_joint_1–4)的角度误差 angle_err_deg 应 ≤ 2.0 deg(全程 max 过判)。
- **出处**:design-target(apps/telehand/catalog/params.json#/targets)—— 上限来自设计目标真源 params.json#/targets/fidelity_max_deg = 2.0 deg。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"arm_joint_1": "成立", "arm_joint_2": "成立", "arm_joint_3": "成立", "arm_joint_4": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过
- **健全性 cross-implementation**:通过

