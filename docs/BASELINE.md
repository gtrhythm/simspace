# docs/DESIGN.md —— SimSpace 回归基线(A0 固化)

> 本文件是 **A0 基线固化** 的交付物:把当前系统的行为固化成**可执行的回归基线**,
> 让后续每一次重构都有"改动前后的可比对基准"。
>
> - 生成时间:2026-10-20
> - 基线快照:`kernel/tests/baseline/*.json`(机器可读,可 diff)
> - 用例源码:`kernel/tests/`(纯标准库 runner,容器内可直接跑)
> - 本次**不做任何架构改动**:未改 IR 语义、未加关系类型、未加文件类型。

---

## 0. 一分钟上手

```bash
# 本地(宿主机同路径可见)
cd /data/wyc/for_docker/simspace/kernel
python3 -m simspace.cli selftest            # 全部回归,退出码 0 = 全过
python3 -m simspace.cli selftest --filter negative   # 只跑负例
python3 -m simspace.cli selftest --list              # 列出全部用例

# 容器内(权威环境)
docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli selftest"

# 等价入口(同一份用例,三种跑法)
python3 -m simspace.tests.run_tests
python3 kernel/tests/run_tests.py
```

- 退出码:`0` = 全过,`1` = 有失败,`2` = `--filter` 没匹配到用例。
- 汇总行格式:`N passed, M failed  (共 K 个用例, T ms)`。
- 单个用例超过 **60 s** 判失败(场景类用例放宽到 120 s)。
- 想刷新基线(确认是"有意改动"而不是回归):
  `python3 -m simspace.cli selftest --update-baseline`,然后**必须**在提交说明里写清改了什么。

本地实测:48 个用例 ≈ 86 s;容器内 ≈ 58 s(容器更快)。
本地与容器的数值**逐位一致**(numpy 1.21 vs 2.2 不影响这些计算)。

---

## 1. 场景基线(5 个既有场景 + 1 个对照场景)

引擎档位与保真度阶梯是基线的一部分:改了实现选择,基线立刻会红。

| 场景 | 引擎档 | L1/L2/L3 | 谓词 | 结论 | 实测值 | 阈值 | 关键观测量 |
|---|---|---|---|---|---|---|---|
| `gear_pair` | planar(动力学 t2) | 全过 | `ratio_ok` | **PASS** | 0.0 | < 0.02 | ratio_error=0,torque_out=2.9029 N·m |
| | | | `no_jam` | **PASS** | 0.0 | < 0.5 | jam=0 |
| | | | `torque_ok` | **PASS** | 2.9029 | < 40 | 传递转矩 2.90 N·m(上限 40) |
| `gear_jam` | planar(动力学 t2) | 全过 | `ratio_ok` | **FAIL** | 1.3429 | < 0.02 | 实测速比 0.1229 vs 声明 −0.5 |
| | | | `no_jam` | **FAIL** | 1.0 | < 0.5 | **转矩触顶 1.00 N·m = 上限**,t=0.010 s 卡死 |
| | | | `torque_ok` | **PASS** | 1.0 | < 40 | 传递转矩 1.00 N·m |
| `robot_arm` | **kinematic**(纯 IK) | 全过 | `reach_ok` | **PASS** | 0.000906 m | < 0.01 | 亚毫米;t=0 即达标 |
| | | | `joint_ok` | **PASS** | 0.97486 rad | > 0 | 全程最小关节裕度 |
| `robot_arm_dynamic` | planar(动力学 t2) | 全过 | `reach_ok` | **PASS** | 0.004136 m | < 0.01 | 动态跟踪残差 4.1 mm(t=2.664 s 见证) |
| | | | `torque_ok` | **PASS** | 13.9617 N·m | < 25 | 峰值 14.0 N·m(m1 未触顶) |
| `robot_pick_cloth` | mixed(刚体+布料) | 全过 | `grasp_ok` | **PASS** | 1.0 | > 0.5 | 140 个质点被夹持 |
| | | | `lift_ok` | **PASS** | 1.98 s | < 6 | 布料 t=1.98 s 抬升到目标高度 |
| | | | `reach_ok` | **PASS** | 0.009428 m | < 0.02 | 夹爪到达抬升位姿 |
| `robot_arm_dynamic_saturated` | planar(动力学 t2) | 全过 | `reach_ok` | **FAIL** | 0.017280 m | < 0.01 | **预期失败**:默认增益下发散,采样到的最小残差 17 mm |
| | | | `torque_ok` | **FAIL** | 25.0 N·m | < 25 | **预期失败**:**m1 触顶 25 N·m = 上限** |

> `robot_arm_dynamic_saturated` 是 **A0 期间新增的对照场景**(原 `robot_arm_dynamic` 的原始参数),
> 目的见 §5 与 docs/DESIGN.md §12.6:它是"预期失败"的基线用例,**必须保留**。

### 1.1 实现选择(保真度阶梯)也是基线

| 场景 | 关系 → 实现(tier) |
|---|---|
| `gear_pair` | mountA/mountB→fixed(0)、**gearAB→mesh_tooth(2)**、**motorA→motor_dynamic(2,动态性传播)** |
| `robot_arm` | mount→fixed(0)、j1/j2/j3→**analytic_constraint(0)**、m1/m2→ideal_source(0) |
| `robot_arm_dynamic` | mount→fixed(0)、j1/j2/j3→**penalty_joint(2,动态性传播)**、m1/m2→motor_dynamic(2) |
| `robot_pick_cloth` | j1/j2/j3→penalty_joint(2)、m1/m2→motor_dynamic(2)、grasp_cloth→latch_grasp(1) |

### 1.2 饱和(触顶)诊断 —— 不允许被抹掉

证书新增 `saturation[]` 字段;`summary.md` 新增"执行器/传动饱和(触顶诊断)"章节。

| 场景 | 对象 | 峰值力矩 | 上限 | 是否触顶 |
|---|---|---|---|---|
| `gear_pair` | motorA | 1.9029 N·m | 6 | 否 |
| | gearA\|gearB | 2.9029 N·m | 40 | 否 |
| `gear_jam` | motorA | 0.9104 N·m | 6 | 否 |
| | gearA\|gearB | **1.0000 N·m** | **1.0** | **是** |
| `robot_arm` | — | — | — | —(运动学档没有执行器积分) |
| `robot_arm_dynamic` | m1 | 13.9617 N·m | 25 | 否 |
| | m2 | **12.0000 N·m** | **12.0** | **是**(2001 帧里 164 帧贴顶) |
| `robot_arm_dynamic_saturated` | m1 | **25.0000 N·m** | **25.0** | **是** |
| | m2 | **12.0000 N·m** | **12.0** | **是** |
| `robot_pick_cloth` | m1 | **12.0000 N·m** | **12.0** | **是** |
| | m2 | 5.0918 N·m | 6 | 否 |

---

## 2. 负例清单(错误码 ↔ 层)

负例**不允许"任何错误都算过"**:每个用例都断言 ①错误码 ②层 ③信息里有可操作的路径/期望值,
并且 `plan` 与 `run` 两条路径都必须拒绝该模型。

| 层 | 错误码 | 触发方式 | 用例名 |
|---|---|---|---|
| L1 | `UNKNOWN_RELATION_TYPE` | 把 transmission 改成 `hyperdrive` | `negative_L1_unknown_relation_type` |
| L1 | `DANGLING_REFERENCE` | 关系引用不存在的实体 `gearZ` | `negative_L1_dangling_reference` |
| L1 | `DANGLING_PREDICATE_REF` | 谓词 `depends_on` 指向不存在的关系 | `negative_L1_dangling_predicate_ref` |
| L1 | `BAD_ARITY` | transmission 只给 1 个参与实体 | `negative_L1_bad_arity` |
| L1 | `UNKNOWN_ENTITY_KIND` | 实体 kind=`unicorn` | `negative_L1_unknown_entity_kind` |
| L1 | `DUPLICATE_PREDICATE` | 两个谓词同 id | `negative_L1_duplicate_predicate` |
| L1 | `UNKNOWN_IMPLEMENTATION` | `impl_pref` 指向未注册实现 | `negative_L1_unknown_implementation` |
| L1 | `MISSING_QUERY` | 删掉整个 `query` 段 | `negative_L1_missing_query` |
| L1 | `SELF_CONNECTION` | 关系两端同一个实体 | `negative_L1_self_connection` |
| L1 | `UNKNOWN_MATERIAL` | 实体引用未定义材料 | `negative_L1_unknown_material` |
| L1 | `IR_PARSE_ERROR` | 删掉 `schema` 字段 | `negative_L1_ir_parse_error` |
| L2 | `MISSING_PARAM` | 删掉 transmission 的必填 `ratio` | `negative_L2_missing_param` |
| L2 | `DIM_MISMATCH` | `max_torque="40 kg"`(质量当力矩) | `negative_L2_dim_mismatch` |
| L2 | `PARAM_OUT_OF_RANGE` | `friction=9`(上界 5) | `negative_L2_param_out_of_range` |
| L2 | `ENTITY_KIND_MISMATCH` | transmission 接了一个 deformable | `negative_L2_entity_kind_mismatch` |
| L3 | `RATIO_TEETH_INCONSISTENT` | teeth 20/40 但 `ratio=1.0` | `negative_L3_ratio_teeth_inconsistent` |
| L3 | `INIT_RATIO_INCONSISTENT` | `ω_in=1.0`、`ω_out=3.0`、`ratio=−0.5` | `negative_L3_init_ratio_inconsistent` |
| L3 | `NONPOSITIVE_MASS` | `mass="-1 kg"` | `negative_L3_nonpositive_mass` |
| L3 | `BAD_LIMITS` | `limit_lo=170 deg` ≥ `limit_hi=−170 deg` | `negative_L3_bad_limits` |
| L3 | `BAD_EFFICIENCY` | `efficiency=0`(必须落在 (0,1]) | `negative_L3_bad_efficiency` |
| L3 | `BAD_RATIO` | `ratio=0` | `negative_L3_bad_ratio` |
| — | `DIM_MISMATCH` 的可操作性 | 断言同时给出**期望量纲**与**实际量纲** | `negative_error_message_actionable` |

共 22 个负例(任务要求的 10 个全部覆盖,另加 12 个)。

> 注意 `efficiency=1.8` 命中的是 **L2 `PARAM_OUT_OF_RANGE`**(注册表里 efficiency 上界就是 1),
> L3 的 `BAD_EFFICIENCY` 只有在 `efficiency ≤ 0` 时才会触发 —— 这不是 bug,是分层顺序的结果。

---

## 3. docs/DESIGN.md §12.3 五条工程结论的锁定方式

| 结论 | 锁定用例 | 断言要点 |
|---|---|---|
| 1 运动学档 vs 动力学档 | `conclusion_kinematic_vs_dynamic_tier` | 同一机械臂:问几何→`kinematic`;问力矩→`planar`;运动学残差 ≤ 2 mm,动力学残差是跟踪误差 |
| 2 动态性传播 | `conclusion_dynamic_propagation` | `gearAB`(自己需要动态)→`motorA` 被提升为 `motor_dynamic`,理由里必须写明"动力学";纯运动学场景不得发生传播 |
| 3 块求解 | `conclusion_block_solve_stable_chain` | 铰点残差 ≤ 1e-3 m、`max|ω| ≤ 50 rad/s`;对照组必须表现为发散(`max|ω| > 1000`) |
| 4 增益自动标定 | `conclusion_motor_gain_autotune` | 未覆盖时严格满足 `kp=0.2I/dt²`、`kd=1.8√(kpI)`、`ki=0.15kp`;用户给的 kp/kd/ki 必须覆盖它 |
| 5 最终态 vs 过程极值 | `conclusion_process_extremum_vs_final_state` | `joint_margin` **等于全程最小裕度**(独立重算比对),且 ≤ 最终帧裕度 |

---

## 4. 已知"非 bug"结论(不要去"修"它们)

| 现象 | 结论 | 说明 |
|---|---|---|
| 动力学档跟踪残差(4.1 mm)> 运动学档(0.9 mm) | **正常** | 运动学档直接给 IK 解;动力学档是积分出来的跟踪误差,量级差 10 倍以上是预期的 |
| `robot_arm` 的 `joint_ok` margin = 9.7e11 | **正常** | 阈值是 0,margin 用 `v/threshold` 归一化 → 极大;这是 `margin_of` 的既有定义,不是数值 bug |
| `gear_pair` 的 `ratio_error` 恒等于 0 | **正常** | 齿轮约束是速度级硬约束,比值精确成立;误差只在校验失效(卡死)时才非零 |
| `robot_arm_dynamic` 的 m2 贴顶 12 N·m | **正常且必须保留** | 12 N·m 是 m2 的能力上限;贴顶是有效诊断信息,已在 `saturation[]` 里显式暴露 |
| `gear_jam` 的 `torque_ok` 通过但 `no_jam` 失败 | **正常** | 传递转矩 1.00 N·m 远小于 40 N·m 的判据;卡死由"转速跟不上"判定,不是由转矩判定 |

### 已知缺口(本轮**故意没做**,留给后续 session)

| 缺口 | 现状 | 影响 |
|---|---|---|
| `joint_margin_final`(稳态裕度)未实现 | docs/DESIGN.md §12.3 第 5 条说要同时暴露"全程最小"与"稳态"两个取法,目前只有 `joint_margin`(全程最小) | 想区分"瞬态越限"与"稳态越限"暂时做不到 |
| `DUPLICATE_PREDICATE` 的诊断信息偏弱 | 只说"谓词 id 重复",没点名是哪个 id | 属于 verify.py 的信息完善,**A0 未改**(见 §6 保护文件) |
| 增益自动标定用的是"两连杆 ixx 的并联等效惯量" | 对链式机构偏小约 120 倍,导致默认增益过硬 | 已用"用户覆盖"绕开(见 §5);修 auto-tune 本身属于 lower.py 语义改动,A0 不做 |
| `initial omega` 带单位字符串时不参与初值一致性检查 | `_init_omega` 只认裸数值 | 已知行为;负例用例按"裸数值"构造 |

---

## 5. `robot_arm_dynamic` 的 2 个 FAIL:判定与处理

### 5.1 判定:**参数问题(控制器增益标定),不是真实物理结论**

证据链:

1. **几何上可达**:同一模型在运动学档残差 0.9 mm → 不是"够不着"。
2. **力矩上限物理上够**:静态重力力矩约 6 N·m(机械臂总质量 3.4 kg,最远 0.55 m),
   远低于 25 N·m 上限 → **不是"力矩上限确实不够"**。
3. **失败的真因是数值发散**:默认自动标定 `kp = 0.2I/dt²` 用的 `I` 是两个连杆 `ixx` 的
   **并联等效值**(j1 处 0.00286 kg·m²),而链上真实等效惯量约 **0.34 kg·m²**,
   位置环因此过硬 → 关节甩动(实测 `max|ω| ≈ 2900 rad/s`,状态以 10 步为周期剧烈振荡)
   → 跟踪残差 17 mm 是**采样混叠的产物**,不是收敛后的跟踪误差。
4. **反证**:把 m1 力矩上限提到 60 N·m,`reach_ok` 立刻通过(9.2 mm)—— 说明阻滞确实来自力矩上限;
   反过来把目标改平滑(waypoints)后力矩不再触顶(峰值 15.8 N·m),残差仍是 17 mm
   —— 说明残差**不是**力矩饱和造成的。两者合起来说明:上限被触顶是**暂态**现象,
   残差是**发散**现象,二者都不是物理不可行的证据。

### 5.2 处理(按任务"若为参数问题"分支)

改的是**示例的物理/控制参数**,不是断言阈值,也没有改内核语义:

`examples/robot_arm_dynamic.json` —— 位置环增益按链上等效惯量重整定(覆盖自动标定值):

| 电机 | 关节 | kp | kd | ki | 原自动标定 kp |
|---|---|---|---|---|---|
| m1 | j1(等效惯量 ≈ 0.34 kg·m²) | 30.0 | 18.0 | 30.0 | 142.86 |
| m2 | j2(等效惯量 ≈ 0.043 kg·m²) | 4.0 | 3.0 | 6.0 | 66.67 |

结果:`reach_ok` 残差 4.1 mm(< 10 mm 阈值)、`torque_ok` 峰值 14.0 N·m(< 25 N·m)→ **两个谓词 PASS**;
`max|ω| = 7.0 rad/s`(不再发散);铰点残差 3.3e-5 m。

### 5.3 同时保留"预期失败"的对照场景

`examples/robot_arm_dynamic_saturated.json` = **原封不动的原参数**(不覆盖增益)→ 2 FAIL,
作为**预期失败基线用例**锁住,基线里带 `reason`:

- `reach_ok` FAIL:`默认自动标定增益(kp=0.2I/dt²)相对链上等效惯量过硬,关节甩动并数值发散,采样到的最小残差 17 mm > 10 mm 阈值`
- `torque_ok` FAIL:`力矩触顶:m1 峰值 25 N·m = 上限 25 N·m(饱和信息保留在证书里)`

### 5.4 这组对照说明了什么

同一个机械臂、同一套执行器上限(25 N·m)、同一个任务:

| 档位/参数 | 结论 | 诊断 |
|---|---|---|
| 运动学档 | 够得到(0.9 mm) | 不涉及力矩 |
| 动力学档(默认增益) | 够不到 + 力矩触顶 | 归因指向"跟踪误差";饱和字段指出 m1/m2 贴顶 |
| 动力学档(重整定增益) | 够得到(4.1 mm),力矩不触顶 | m2 仍贴 12 N·m 的顶 |

⇒ **"够不够得着"不是模型的固有属性,而是 (模型 × 问题 × 档位 × 参数) 的函数。**
所以证书必须同时携带 数值 / 阈值 / 裕度 / 见证点 / 假设 / **饱和信息** ——
Agent 只有拿到"触顶"这一条,才知道该改参数而不是改机构。

---

## 6. 后续 session 改代码时应该跑什么

### 6.1 最小集合(改内核后必跑)

```bash
cd /data/wyc/for_docker/simspace/kernel
python3 -m simspace.cli selftest                      # 全部 48 个用例
python3 -m simspace.cli selftest --filter scenario    # 只跑 6 个场景基线
python3 -m simspace.cli selftest --filter negative    # 只跑 22 个负例
python3 -m simspace.cli selftest --filter conclusion  # 只跑 5 条工程结论
```

容器内(权威):

```bash
docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli selftest"
```

### 6.2 基线约束(改代码时不要破坏的)

1. **不得改这 5 个文件的语义**(A0 期间**一字未动**,sha256 如下):

   | 文件 | sha256 |
   |---|---|
   | `kernel/simspace/ir.py` | `4d9aacb42d667b92b80e19f0d55833805d156f923aeced4e17e2005f0a1f8934` |
   | `kernel/simspace/registry.py` | `2038c635c77306485559aa55e93696e63df78262a3229b3e0a51ac7b0f54fdd1` |
   | `kernel/simspace/lower.py` | `7509d289fd01592d8b851de980a96b0c7f587b9e5f616affd9fa9bee74107f8c` |
   | `kernel/simspace/engine.py` | `64046eadb537b97dd6c97c8a48ee889b7ec951281f23057c482f2c2077e23a5f` |
   | `kernel/simspace/verify.py` | `9e0639db601232388b1d3598da49c86f7ffdd0b1b04d382e06b070cb7509f39a` |

2. **关系类型表(`registry.py`)不许加类型** —— 这是 docs/DESIGN.md §0 的不变量;
   加场景只能加 Entity 属性组合 / Relation 参数 / 实现。
3. **场景基线里的数字不许"顺手改阈值"** —— 阈值在 `examples/*.json` 的 query 里,
   谓词阈值属于**任务定义**,不是可调参数;要改阈值必须同时改基线并说明理由。
4. **饱和信息不许删** —— `certificate.saturation[]`、`summary.md` 的饱和章节、
   `gear_jam`/`robot_arm_dynamic_saturated` 的 FAIL 归因都必须在。
5. **保住"预期失败"场景** —— `robot_arm_dynamic_saturated` 的 2 FAIL 是有意保留的对照,
   不是待修的 bug。

### 6.3 A0 期间改动的文件(都是**加法**,不是语义改动)

| 文件 | 改动 | 为什么 |
|---|---|---|
| `kernel/simspace/probes.py` | 新增 `_saturation()`:扫描执行器/传动的力矩占用,标出"触顶" | 保住"触顶"诊断(§12.3 第 6 条) |
| `kernel/simspace/certificate.py` | `Certificate` 新增 `saturation` 字段 | 证书里显式带饱和信息 |
| `kernel/simspace/run.py` | 把 `saturation` 挂到每张证书;`summary.md` 加"执行器/传动饱和"章节 | 证据链的第二处出口 |
| `kernel/simspace/cli.py` | 新增 `selftest` 子命令;run 输出里打印饱和诊断 | 回归入口 + 触顶信息可见 |
| `kernel/simspace/tests/__init__.py` | 新增:把 `kernel/tests/` 挂进包搜索路径 | 让 `python -m simspace.tests.run_tests` 可用 |
| `kernel/tests/**` | 新增:runner + 48 个用例 + 6 份基线快照 | 回归基线本体 |
| `examples/robot_arm_dynamic.json` | 覆盖位置环增益(见 §5.2) | 把"参数问题"改成可通过 |
| `examples/robot_arm_dynamic_saturated.json` | 新增:原参数对照组 | 保留"预期失败"基线 |

### 6.4 用例清单(43 个)

| 组 | 个数 | 前缀 |
|---|---|---|
| 场景基线 | 6 | `scenario_*` |
| 负例 | 22 | `negative_*` |
| 工程结论 | 5 | `conclusion_*` |
| 证书/产物 | 5 | `certificate_*` / `artifacts_*` |
| 单位量纲 | 5 | `units_*` |
| 选档行为 | 5 | `selection_*` |

---

## 7. 目录结构

```
simspace/
├── docs/DESIGN.md                  ← 本文件
├── docs/DESIGN.md                    ← 设计 + §12.6 本轮判定记录
├── examples/
│   ├── gear_pair.json           齿轮副正常
│   ├── gear_jam.json            齿轮卡死(预期失败)
│   ├── robot_arm.json           机械臂可达(运动学档)
│   ├── robot_arm_dynamic.json   机械臂动力学档(重整定增益 → PASS)
│   ├── robot_arm_dynamic_saturated.json  对照组(默认增益 → 预期失败)
│   └── robot_pick_cloth.json    抓布
└── kernel/
    ├── simspace/                内核(含 simspace/tests/ 桥接)
    └── tests/
        ├── run_tests.py         runner(纯标准库)
        ├── harness.py           断言与工具
        ├── cases/               48 个用例
        │   ├── test_scenarios.py    场景基线比对
        │   ├── test_negative.py     22 个负例
        │   ├── test_conclusions.py  5 条工程结论
        │   ├── test_certificate.py  证书三要素 + 饱和诊断
        │   └── test_units.py        单位/量纲
        └── baseline/*.json       6 份机器可读基线快照
```
