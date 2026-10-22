# C2 验证手册:表达力论证的可跑样例

> 🗄 **归档说明(2026-10-22)**:本目录已从 `docs/verification/` 归档到这里。
> **模型格式是旧框架的**(`simspace/model@1`:`materials` / `entities` / `kind`),与现行设计(顶层五段:成员 / 函数 / 属性 / 判据 / 设置)**不兼容** ⇒ **不能当新内核的回归基线**,也不能直接喂给新内核。
> 下面的相对路径(如 `docs/research/verification/`)是**历史路径,已失效**。
> 新基线怎么建:见 [`../../../design/implementation-plan.md`](../../../design/implementation-plan.md) §6。
> 本目录的价值:① 记录了当时的实测输出("当年错成什么样")② 是 9 条缺陷 / 5 条体检指标 / 27 条辅案例的出处。

> 本目录的 `C2_*` 文件是 **C2 表达力论证**(2026-10-21)的可跑证据。
> 配套文档:[`../expressiveness/cases.md`](../research/expressiveness/cases.md)(27 个案例)·
> [`../expressiveness/criterion.md`](../research/expressiveness/criterion.md)(六条判据)·
> [`../expressiveness/gap-roadmap.md`](../research/expressiveness/gap-roadmap.md)(缺口与轨道)
>
> **用法**:每个样例一条命令,一分钟内出结果;**"应看到"** 那一栏是 2026-10-21 的**实测输出**。
> 全部样例在 `docs/research/verification/`,不污染 `examples/`(场景基线)。

```bash
cd /data/wyc/for_docker/simspace/kernel
V=../docs/research/verification
```

> **容器内跑(权威)**:
> `docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli run /opt/simspace/docs/research/verification/C2_R1_wind_crane.json --out /workspace/artifacts"`

---

## 0. 样例清单

| 文件 | 类型 | 对应案例 | 一句话 |
|---|---|---|---|
| `C2_R1_wind_crane.json` | 模型 | 案例 1 | 风载下的起重机臂 ⇒ `drag_ok` 判 UNKNOWN,且 assumptions 写明"风没吹" |
| `C2_R2_buoyancy.json` | 模型 | 案例 2 | 浮箱浮力 + 附加质量 ⇒ `added_mass` 是惰性参数 |
| `C2_R3_thermal_chain.json` | 模型 | 案例 7 | 热传导三节点链 ⇒ 温度/热流不可观测 |
| `C2_R4_electrical_strike.json` | 模型 | 案例 3 | 闪电电气侧 ⇒ 电流/电压不可观测 |
| `C2_R5_sensor_feedback.json` | 模型 | 案例 19 | 传感-反馈闭环的**读端**断了 |
| `C2_R6_wear_law_ignored.json` | 模型 | 案例 5 | 磨损(慢变量)+ 未来形态的 `laws`/`library`/`uses`/`containment` ⇒ **全被静默忽略** |
| `C2_R7_rope_elastic.json` | 模型 | 案例 13 | 柔性绳 ⇒ L2 因 `elastic` 无质点实现而拒绝 |
| `C2_R8_speed_out_contract.json` | 模型 | 案例 23 | `plan` 说"能产出 speed_out",`run` 判 UNKNOWN |
| `C2_R9_two_grasps.json` | 模型 | 案例 12 / 22 | 两条抓取 ⇒ 为一个**不存在的抓取**发 PASS |
| `C2_R10_window_ignored.json` | 模型 | 案例 24 | 谓词 `window.mode='final'` 被忽略 ⇒ 报全程最小 |
| `C2_R11_l2_dof_veto.json` | 模型 | 案例 25 | L2 的否决式检查误杀可判定模型 |
| `C2_R12_species_transport.json` | 模型 | 案例 20 | 物质输运 ⇒ L1 `UNKNOWN_RELATION_TYPE`(词表不够用) |
| `C2_R13_fracture_toggle.json` | 模型 | 案例 6 | 断裂属性被静默忽略 ⇒ 拓扑变化不可表达 |
| `C2_R14_exists_question.json` | 模型 | 案例 21 | 存在性提问被**安静地**当成"当前参数的合取" |
| `C2_R14b_disjunction.json` | 模型 | 案例 21b | 写 `or` ⇒ `run` **崩溃**(NameError) |
| `C2_R15_ablations.py` | 脚本 | 案例 5/6/24/27 | **6 组 A/B 对照**:只改一处,看结论变不变 |
| `C2_R16_provides_audit.py` | 脚本 | 案例 23 | `Impl.provides` 契约与 `probes.py` 产出的差集审计 |
| `C2_R17_torque_limit_contract.json` | 模型 | 案例 23 | `provides=("torque_limit")` 少一个逗号 ⇒ 永远覆盖不到 |
| `C2_R18_two_stage_composition.json` | 模型 | 案例 26 | 两级减速器 ⇒ 速比误差从 0 变 24%,引擎自报 2.2e-16 |

---

## 1. 逐条样例:命令 + 应看到

### V-C2-1 风:词表有、库里没有 ⇒ 判 UNKNOWN 且**不假装**

```bash
python3 -m simspace.cli plan $V/C2_R1_wind_crane.json
python3 -m simspace.cli run  $V/C2_R1_wind_crane.json --out /tmp/c2art
```
**应看到**:
```
✅ 静态检查通过 (L3)   引擎: planar
  mount            -> fixed                tier=0
  j1               -> penalty_joint        tier=2  同一运动链上存在动力学关系,本关系同步提升到 penalty_joint
  m1               -> motor_dynamic        tier=2  满足谓词所需可观测量 ['applied_torque'] 的最低成本实现
  wind             -> resolved_cfd         tier=3  满足谓词所需可观测量 ['drag_force'] 的最低成本实现
---
运行 ...  (1 passed, 0 failed, 1 unknown)
✅ torque_ok        PASS     value=0.0 threshold=4000.0 margin=1.0
❓ drag_ok          UNKNOWN  value=None threshold=None margin=None
    原因: 可观测量缺失: ['drag_force'];当前实现集无法判定该谓词
```
证书里的假设(`/tmp/c2art/<run_id>/certs.json`):
```
assumptions = ['engine_builtin:0+', 'relation_not_dynamics:wind(fluid_coupling/resolved_cfd)', 'quasistatic_init']
```
⇒ **"风在吹"这句话被挡住了**(这是 V4 的加强版:V4 只验"能选到",这里验"证书不骗人")。

### V-C2-2 浮力与附加质量:参数被声明,但没人读它

```bash
python3 -m simspace.cli plan $V/C2_R2_buoyancy.json
python3 -m simspace.cli run  $V/C2_R2_buoyancy.json --out /tmp/c2art
```
**应看到**:
```
  buoy             -> resolved_cfd         tier=3  低保真实现 resolved_cfd 缺少可观测量 ['added_mass'],谓词只能判为 UNKNOWN
⚠ 无法判定的谓词:
  buoy_ok: 关系 buoy 需要能产出 ['added_mass'] 的实现;当前最高档 resolved_cfd 也不支持
  added_mass_ok: 关系 buoy 需要能产出 ['added_mass'] 的实现;当前最高档 resolved_cfd 也不支持
---
❓ buoy_ok          UNKNOWN    原因: 可观测量缺失: ['lift_force'];当前实现集无法判定该谓词
    归因: insufficient_fidelity — 关系 buoy 的实现缺少 ['added_mass']
❓ added_mass_ok    UNKNOWN    原因: 可观测量缺失: ['added_mass'];当前实现集无法判定该谓词
```
⚠ 注意消息措辞:"**低保真**实现 resolved_cfd"(tier=3 其实是最高档)—— `select.py` 的文案缺陷(缺口 N3 邻近)。

### V-C2-3 热传导:链在、库没有

```bash
python3 -m simspace.cli run $V/C2_R3_thermal_chain.json --out /tmp/c2art
```
**应看到**:`temp_ok UNKNOWN(可观测量缺失: ['temperature'])`、`flux_ok UNKNOWN(['heat_flow'])`,
`assumptions` 含 `relation_not_dynamics:cond_heater_plate(thermal_link/lumped_thermal)` 与 `cond_plate_sink(...)`。

### V-C2-4 闪电(电气):同上

```bash
python3 -m simspace.cli run $V/C2_R4_electrical_strike.json --out /tmp/c2art
```
**应看到**:`current_ok UNKNOWN(['current'])`、`voltage_ok UNKNOWN(['voltage'])`。

### V-C2-5 传感:反馈链的**读端**是断的

```bash
python3 -m simspace.cli run $V/C2_R5_sensor_feedback.json --out /tmp/c2art
```
**应看到**:`sense_ok UNKNOWN(可观测量缺失: ['value'])`,
`assumptions` 含 `relation_not_dynamics:thermistor(sensor/ideal)`。
⇒ ADR-0013 §5"传感实现的读端是断的"由本例坐实。

### V-C2-6 磨损:模型里写的一切**都没被消费**,而且**零诊断**

```bash
python3 -m simspace.cli plan $V/C2_R6_wear_law_ignored.json
python3 -m simspace.cli run  $V/C2_R6_wear_law_ignored.json --out /tmp/c2art
python3 $V/C2_R15_ablations.py
```
**应看到**:
```
✅ 静态检查通过 (L3)          ← 没有任何关于 laws/library/uses/containment 的诊断
  rub              -> aabb_test  tier=0  低保真实现 aabb_test 缺少可观测量 ['wear'],谓词只能判为 UNKNOWN
---
❓ wear_ok          UNKNOWN    原因: 可观测量缺失: ['wear'];当前实现集无法判定该谓词
---
A1 未知顶层段是否被消费
  删除 laws/library/uses/containment/space.rules 后 observables 逐位相同 : True
  plan 是否给出任何关于这些段的诊断                                 : 否(静默忽略)
  plan 的诊断总数                                                 : 0
```
⇒ **缺陷 C2-B3**。同时,`docs/research/verification/README.md` 的 V5 条目
("今天跑它会被 L1 拒绝(未知顶层段 → 报错)")与实测**不符** —— 实测它是因为 `DANGLING_PREDICATE_REF` 被拒。

### V-C2-7 柔性绳:词表够,库不够,还被 L2 误杀

```bash
python3 -m simspace.cli plan $V/C2_R7_rope_elastic.json
```
**应看到**:
```
❌ 静态检查未通过
  [L2:DOF_UNSUPPORTED] $.relations[cord].impl_pref
      实现 linear_spring 不支持实体 rope 的自由度剖面
      期望: 支持 lumped_rigid   实际: pointwise
  [L2:DOF_UNSUPPORTED] $.relations[cord].impl_pref
      实现 nonlinear_spring 不支持实体 rope 的自由度剖面
      期望: 支持 lumped_rigid   实际: pointwise
```
⚠ 诊断路径指向 `impl_pref`,而这份模型**没有** `impl_pref` 字段 ⇒ 路径也是错的。

### V-C2-8 plan 与 run 自相矛盾(`speed_out`)

```bash
python3 -m simspace.cli plan $V/C2_R8_speed_out_contract.json
python3 -m simspace.cli run  $V/C2_R8_speed_out_contract.json --out /tmp/c2art
```
**应看到**:
```
  gearAB           -> mesh_tooth           tier=2  满足谓词所需可观测量 ['ratio_error', 'speed_out'] 的最低成本实现
---
❓ speed_ok          UNKNOWN  原因: 可观测量缺失: ['speed_out'];当前实现集无法判定该谓词
```
⇒ **plan 说"这个实现能产出 speed_out",run 说"没有 speed_out"**。

### V-C2-9 两条抓取:为**不存在的抓取**发 PASS

```bash
python3 -m simspace.cli run  $V/C2_R9_two_grasps.json --out /tmp/c2art
python3 $V/C2_R15_ablations.py
```
**应看到**:
```
✅ hold_cloth       PASS     value=1.0 threshold=0.5 margin=1.0
✅ hold_cloth2_scoped PASS     value=1.0 threshold=0.5 margin=1.0   ← cloth2 在 1.5 m 外
✅ hold_cloth2_typed PASS     value=1.0 threshold=0.5 margin=1.0
---
A5 抓取可观测量是不是'逐关系'的
  夹爪抓取半径 = 0.0554 m;cloth2 质点到夹爪的最小距离 = 1.1601 m
  ⇒ cloth2 从未进入抓取半径(绝不可能被夹住): True
  grasp_cloth_hold  = 1.0
  grasp_cloth2_hold = 1.0  ← cloth2 根本没被夹住
  两个数字是否相同: True
```
⚠ 反向破口:`plan` 会警告 `⚠ 无法判定的谓词: hold_cloth2_typed …`,而 `run` 照样给 **PASS**。

### V-C2-10 谓词的取窗口语义被忽略

```bash
python3 -m simspace.cli run  $V/C2_R10_window_ignored.json --out /tmp/c2art
python3 $V/C2_R15_ablations.py
```
**应看到**:
```
✅ joint_ok_final   PASS     value=0.8190097397116913 threshold=0.0 …
✅ joint_ok_all     PASS     value=0.8190097397116913 threshold=0.0 …   ← 两条声明不同取法,数值相同
---
A3 谓词 window.mode='final' 是否被消费
  全程最小裕度 = 0.8190097397116913
  末帧裕度     = 1.0060725875189882
  证书报出的值 = 0.8190097397116913  (谓词声明 window.mode='final')
  证书 value 等于全程最小值(窗口被忽略): True
  证书 value 等于末帧值  (窗口被消费): False
```

### V-C2-11 L2 的否决式检查误杀模型

```bash
python3 -m simspace.cli plan $V/C2_R11_l2_dof_veto.json
```
**应看到**:
```
❌ 静态检查未通过
  [L2:DOF_UNSUPPORTED] $.relations[hull_air].impl_pref
      实现 linear_drag 不支持实体 air 的自由度剖面
      期望: 支持 lumped_rigid   实际: continuum
```
⇒ 同一份模型加一行 `"impl_pref": ["resolved_cfd"]` 就能通过(实测 `✅ 静态检查通过`),
证明**被否决的是错误的检查对象**(应查被选中的实现,而不是全部候选)。

### V-C2-12 物质输运:词表真的不够用

```bash
python3 -m simspace.cli plan $V/C2_R12_species_transport.json
```
**应看到**:
```
❌ 静态检查未通过
  [L1:UNKNOWN_RELATION_TYPE] $.relations[permeation].type
      未知关系类型: mass_flow
      期望: rigid_joint, contact, transmission, elastic, actuation, sensor, support, grasp, thermal_link, electrical_link, fluid_coupling   实际: mass_flow
```

### V-C2-13 断裂:属性被静默忽略

```bash
python3 -m simspace.cli run  $V/C2_R13_fracture_toggle.json --out /tmp/c2art
python3 $V/C2_R15_ablations.py
```
**应看到**:
```
✅ strut_intact     PASS     value=3.141592653589793 threshold=0.0 …
---
A2 断裂属性是否被消费
  删掉 fracture_at/fracture_load 后 observables 逐位相同 : True
  结论:属性被忽略 ⇒ 拓扑变化(关系集合在运行期改变)不可表达
```

### V-C2-14 存在性提问:安静地答成了"当前参数"

```bash
python3 -m simspace.cli run $V/C2_R14_exists_question.json --out /tmp/c2art
```
**应看到**:`✅ feasible_now PASS value=1.0` —— 证书里**没有任何字段**说明"这是在给定参数下求值的"。

### V-C2-14b 析取:本该大声失败,实际**崩溃**

```bash
python3 -m simspace.cli run $V/C2_R14b_disjunction.json --out /tmp/c2art
```
**应看到**:
```
  File ".../simspace/run.py", line 193, in _certificates
      c.verdict = ERROR
NameError: name 'ERROR' is not defined
```
⇒ **缺陷 C2-B1**(一行修复;本次只报告不修)。

### V-C2-15 A/B 对照总表

```bash
python3 $V/C2_R15_ablations.py
```
**应看到**(全部为 `True` 表示"该处声明未被内核消费 / 该处契约未兑现"):
```
A1: True   未知顶层段被静默忽略
A2: True   断裂属性被静默忽略
A3: True   谓词 window 被静默忽略
A4: True   证书无 provenance(两份不同参数的模型给出逐字段相同的证书)
A5: True   抓取可观测量是场景级单一量
A6: True   退出码无法区分 FAIL 与 UNKNOWN(都是 2)
```

### V-C2-16 `provides` 契约审计

```bash
python3 $V/C2_R16_provides_audit.py
```
**应看到**:
```
[0] provides 字段类型异常的实现(应为 tuple,实际是 str):
    actuation/ideal_source           provides='torque_limit'  ⇒ set(provides) = ['_', 'e', 'i', 'l', 'm', 'o', 'q', 'r', 't', 'u']
[4] 实现晶格承诺(20 个实现 / 35 个不重复的 provides 名)
    (a) 真的产出了(全局名):10 个
    (b) 只在'关系作用域'下产出(<rid> + 后缀),不是全局名:4 个
    (c) probes.py 里**根本没有**任何地方产出:21 个
[5] 结论
    实现晶格承诺了 35 个可观测量,其中 25 个(71%)在探针层没有对应产出。
```

### V-C2-17 一个逗号的代价

```bash
python3 -m simspace.cli plan $V/C2_R17_torque_limit_contract.json
python3 -m simspace.cli run  $V/C2_R17_torque_limit_contract.json --out /tmp/c2art
```
**应看到**:
```
  m1               -> ideal_source         tier=0  低保真实现 ideal_source 缺少可观测量 ['torque_limit'],谓词只能判为 UNKNOWN
---
❓ limit_ok         UNKNOWN    原因: 可观测量缺失: ['torque_limit'];当前实现集无法判定该谓词
    归因: insufficient_fidelity — 关系 m1 的实现缺少 ['torque_limit']
```
⇒ `ideal_source` **声明了** `provides=("torque_limit")`,却因少一个逗号而永远覆盖不到它。

### V-C2-18 两级串联:结论不守恒,内部诊断看不见

```bash
python3 -m simspace.cli run $V/C2_R18_two_stage_composition.json --out /tmp/c2art
```
**应看到**:
```
❌ ratio_ok         FAIL     value=0.2433293512452992 threshold=0.02 margin=-11.16646756226496
    归因: transmission_ratio_mismatch — 实测速比 -0.3783 与声明 ratio -0.5000 不一致
✅ no_jam           PASS     value=0.0 threshold=0.5 margin=1.0
✅ torque_ok        PASS     value=6.074768421623449 threshold=40.0 margin=0.8481307894594139
```
**单级对照**(把 `gearBC`/`mountC`/`gearC` 去掉)⇒ 三个谓词**全 PASS**,`ratio_error = 0.0`(精确为 0)。
引擎内部诊断(`frames[-1]["gears"]`):
```
gearA|gearB: {"torque": -4.0, "slip": 0.008, "slipping": false, "ratio_error": 2.220446049250313e-16}
gearB|gearC: {"torque":  1.0, "slip": 0.008, "slipping": false, "ratio_error": 9.992007221626409e-16}
实际角速度:ω_B/ω_A = -0.4335(应为 -0.5)   ω_C/ω_B = -2.0000(正确)
```
⇒ **引擎的 `ratio_error` 测的是"该约束自己投影完的残差"(`engine.py:403-406`),不是最终状态的残差**。

---

## 2. 缺陷清单(本次**只报告 + 加回归用例**,不改内核语义)

回归用例:`kernel/tests/cases/test_expressiveness.py`(12 个,已进 `selftest`)。
**这些用例断言的是当前的缺陷行为** —— 修掉缺陷时它们会**变红**,那时请把断言翻转成期望行为。

| # | 缺陷 | 位置 | 复现样例 | 修的代价 |
|---|---|---|---|---|
| **C2-B1** | 谓词表达式无法解析 ⇒ `run` 抛 `NameError` 崩溃(`ERROR` 常量未导入) | `kernel/simspace/run.py:193` | `C2_R14b_disjunction.json` | 1 行 |
| **C2-B2** | L2 的 DOF 检查是**否决式**(遍历全部候选实现),误杀本来可判定的模型;诊断路径指向不存在的 `impl_pref` | `kernel/simspace/verify.py:260-280` | `C2_R11_l2_dof_veto.json` | ~10 行(语义改动,需 ADR) |
| **C2-B3** | 未知顶层段被静默忽略(§14.11 规定应 L1 报错);`entities[].channels` 同样被忽略 | `kernel/simspace/ir.py` | `C2_R6_wear_law_ignored.json` | ~20 行(需 ADR) |
| **C2-B4** | `Impl.provides` 与 `probes.py` 实际产出差集 **25/35 = 71%** | `kernel/simspace/registry.py` + `probes.py` | `C2_R16_provides_audit.py` | 大(补产出或收窄承诺) |
| **C2-B5** | 抓取(等)的可观测量是**场景级**单一量,不是逐关系 ⇒ 假 PASS | `kernel/simspace/engine.py:951,998` + `probes.py:237-253` | `C2_R9_two_grasps.json` | ~15 行(动帧结构) |
| **C2-B6** | 证书无 `provenance`(引擎/步长/种子/模型哈希)⇒ 不可复核 | `kernel/simspace/certificate.py` | `C2_R15_ablations.py` A4 | ~20 行 |
| **C2-B7** | `Impl("ideal_source", …, provides=("torque_limit"))` 少一个逗号 ⇒ `provides` 是字符串 | `kernel/simspace/registry.py:247` | `C2_R17_torque_limit_contract.json` | 1 字符 |
| **C2-B8** | CLI 退出码无法区分 FAIL 与 UNKNOWN(都是 2),§21.2 承诺 0/1/2/3/4 | `kernel/simspace/cli.py:74` | `C2_R15_ablations.py` A6 | ~10 行 |
| **C2-B9** | 引擎内部 `gear.ratio_error` 量的是"自己投影完的残差",不是最终状态 ⇒ 链式违约看不见 | `kernel/simspace/engine.py:403-406` | `C2_R18_two_stage_composition.json` | 需改链式求解(块求解),较大 |

> **修的顺序建议**:C2-B7 → C2-B1 → C2-B8 → C2-B3 → C2-B2 → C2-B6 → C2-B5 → C2-B4 → C2-B9。
> 前四条各 ≤0.5 人日,合计 1 人日;**但它们直接消灭 8 处沉默**。

---

## 3. 与本目录其它文件的关系

- 本目录原有的 `V1…V6` 是 **A0 期间的验证手册**;本次新增的 `C2_*` 是 **C2 的验证手册**。
- ⚠ `V5_paper_only_design.json` 的说明与实测**不符**(见 V-C2-6 的说明):
  它**不是**因为"未知顶层段 → L1 报错"被拒的(那条规则没实现),而是因为 `DANGLING_PREDICATE_REF`。
  ⇒ 该文档条目待 D1 轨道修订。
