# 运动期望仲裁报告(ADR-0071)

★ 仲裁顺序:**先查仿真 → 后查期望 → 再归因**;归因四分类 = 仿真错 / 期望错 / 设计缺口 / 未覆盖。

| 期望 | 层 | 结论 | 归因 | 说明 |
|---|---|---|---|---|
| `E1.motion-realized` | L1 | 成立 | — | 手真的动了(运动指令被执行) |
| `E2.tip-force-delivered` | L2 | 成立 | — | 握合过程中远端指尖力达到该档目标 |
| `E3.wrist-carrying` | L1 | 判不了 | 未覆盖 | 设备随手一起转(穿戴保持) |
| `E4.master-effort-within-human-limit` | L2 | 判不了 | 无鉴别力 | 主端所需关节力矩不超过人的能力上限 |

## 期望纪律(兄弟树 H02–H04 口径 · 只报告不判红)

- **H02 判据↔期望双向对账**:2/9 条判据有期望出处 · **无主判据 7 条**:fidelity_ok, backlash_ok, cable_loss_ok, tension_variation_ok, assist_gain_ok, tip_force_ok, energy_ok
- **H03 观测量唯一写者**:2 个观测量 · 无写者 0 · 多写者 0 · 属性冒充 0
- **H04 判定口径已声明**:4 条期望缺口径声明 · E1.motion-realized, E2.tip-force-delivered, E3.wrist-carrying, E4.master-effort-within-human-limit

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

