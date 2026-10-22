# 验证手册:亲手检验"分层"是怎么发挥作用的

> 🗄 **归档说明(2026-10-22)**:本目录已从 `docs/verification/` 归档到这里。
> **模型格式是旧框架的**(`simspace/model@1`:`materials` / `entities` / `kind`),与现行设计(顶层五段:成员 / 函数 / 属性 / 判据 / 设置)**不兼容** ⇒ **不能当新内核的回归基线**,也不能直接喂给新内核。
> 下面的相对路径(如 `docs/research/verification/`)是**历史路径,已失效**。
> 新基线怎么建:见 [`../../../design/implementation-plan.md`](../../../design/implementation-plan.md) §6。
> 本目录的价值:① 记录了当时的实测输出("当年错成什么样")② 是 9 条缺陷 / 5 条体检指标 / 27 条辅案例的出处。

> ⚠ **旧内核已于 2026-10-21 删除**,本目录的样例**暂时不能跑**。
> 它们保留下来是因为:① 记录了当时的实测输出;② 是 `docs/CASES.md` 里案例的可执行形式。
> 运行时重做后,按各文件里的"应看到"恢复即可。

> 用法:每个样例一条命令,一分钟内出结果;**"应看到"** 那一栏是本机(2026-10-20)实测输出。
> 全部样例在 `docs/research/verification/`,都不在 `examples/` 里(不污染场景基线)。
> 前 6 个是**今天就能跑**的(用现有内核);V5 是**纸面示例**(那几段今天还不存在,只用于展示分层怎么组合)。

```bash
cd /data/wyc/for_docker/simspace/kernel
V=../docs/research/verification
```

---

## V1 同一份模型,两个问题 → 两个引擎(目标导向选档)

```bash
python3 -m simspace.cli plan ../examples/robot_arm_dynamic.json
python3 -m simspace.cli plan $V/V1_same_model_two_questions.json
```
**应看到**(实测):
| 模型 | 引擎 | 关键选择 |
|---|---|---|
| 原件(问"力矩") | `planar` | `j1 → penalty_joint (tier=2)` 理由:**"同一运动链上存在动力学关系,本关系同步提升"** |
| 改问几何 | `kinematic` | `j1 → analytic_constraint (tier=0)` 理由:**"满足谓词所需可观测量 ['joint_margin','reach_error'] 的最低成本实现"** |

⇒ **档位由问题决定,不由模型决定**;同一份模型换个问法,整条链换档(运动学 5 ms vs 动力学 6 s)。

## V2 同一关系换实现 → 结论不变(实现晶格)

```bash
python3 -m simspace.cli plan $V/V2_impl_analytic_ratio.json
python3 -m simspace.cli run  $V/V2_impl_analytic_ratio.json --out /tmp/v2
```
**应看到**:`gearAB → mesh_tooth`;`ratio_ok PASS value=0.0`;`torque_ok PASS value=2.902853879413146`(与默认件**逐位相同**)。

⚠️ **这一条在本次验证中暴露了一个真 bug**:`impl_pref` 被解析、被 L1 校验,然后**被选档器静默丢弃**
(`sorted(cands, key=(tier, cost))` 把偏好顺序抹掉了),于是"用偏好选更高保真度"根本无效——
而 `run.py` 的归因还在建议用户"用 `impl_pref` 选更高保真度的实现"。**已修**,并加了 5 条选档回归用例。

## V3 三张坏模型 → 三层各司其职

```bash
for f in $V/V3a_bad_L1_structure.json $V/V3b_bad_L2_dimension.json $V/V3c_bad_L3_physics.json; do
  python3 -m simspace.cli plan $f; done
```
**应看到**(实测):
```
[L1:UNKNOWN_RELATION_TYPE] $.relations[gearAB].type
    未知关系类型: hyperdrive
    期望: rigid_joint, contact, transmission, …   实际: hyperdrive
[L2:DIM_MISMATCH] $.relations[gearAB].params.max_torque
    参数 max_torque 量纲错误
    期望: m^2*kg/s^2   实际: kg
[L3:RATIO_TEETH_INCONSISTENT] $.relations[gearAB].params.ratio
    传动比与齿数不符: |z_in/z_out| = 20/40 = 0.5, 但 |ratio| = 1
    期望: 0.5   实际: 1
```
⇒ **层是有意义的分类**:结构错 / 接口量纲错 / 物理不成立,三类错误落在三层,互不混淆;
每条都带 **JSON 路径 + 期望值 + 实际值**,可直接照着改。

## V4 词表已为"风/水"预留,但库里还没有实现

```bash
python3 -m simspace.cli plan $V/V4_fluid_coupling_not_lowered.json
python3 -m simspace.cli run  $V/V4_fluid_coupling_not_lowered.json --out /tmp/v4
```
**应看到**(实测):
- `plan`:`hull_air → resolved_cfd (tier=3)`,静态检查通过;
- `plan` 的 `unsupported` 段:`hull_air` —— **"该关系在当前引擎中无动态实现,只参与静态/解析判定"**;
- 证书 `assumptions` 里现在有:`relation_not_dynamics:hull_air(fluid_coupling/resolved_cfd)`。

⇒ **"风"在词汇表里(`fluid_coupling`:端口 `drag_force/lift_force`),但库还没有实现**;
而且这个"选了但没降级"的事实**必须出现在证书里**,否则只读证书的 Agent 会以为"风在吹"。

> ⚠️ 这里也暴露了第二个证据黑洞:`unsupported` 原本只在 `plan` 里,证书的 `assumptions` 不带它。
> **已修**(probes → run → 证书)。

### V4 的反面:类型系统当场抓住错误用法

把 `hull_air` 的另一端改成 `gearA`(它是 `link` 而不是 `body`),或给 `air` 选只支持 `lumped_rigid` 的
`linear_drag`,就会得到:
```
[L2:ENTITY_KIND_MISMATCH] fluid_coupling 不接受实体类型 link(gearA)   期望: body, fluid
[L2:DOF_UNSUPPORTED]   linear_drag 不支持实体 air 的自由度剖面 continuum  期望: lumped_rigid
```
⇒ **两层各管一件事**:实体类型对不对(L2 接口)、实现适不适用这个剖面(L2 实现适用性)。

## V5 纸面示例:四个还没实现的段怎么组合(A1/A2/A3/A7 的目标形态)

```bash
cat $V/V5_paper_only_design.json
```
包含:`space.rules`(法则集)、`library`+`uses`(零件库与实例化,带 `prefix` 命名空间)、
`containment`(装配树)、`entities[].channels`(内部状态通道 `wear`,`affects: {radius_scale: "1 - wear"}`)、
`query.predicates`(判据 `wear < 0.01 and max_joint_margin > 0`)。
**今天跑它会被 L1 拒绝**(未知顶层段 → 报错,这是 §14.11 的规定行为,不是 bug)——它标的是**目标形态**。

## V6 可复现性实测(ADR-0014 的依据)

```bash
python3 - <<'PY'
import json, sys; sys.path.insert(0,'.')
from simspace.run import run_document
for name, keys in (("gear_pair",["torque_out"]), ("robot_arm_dynamic",["reach_error"]),
                    ("robot_pick_cloth",["reach_error"])):
    doc = json.load(open(f"../examples/{name}.json"))
    vs = [run_document(doc, {"horizon":0,"dt":0.002,"artifact_dir":None})["observables"] for _ in range(3)]
    for k in keys:
        xs = [v[k] for v in vs]; print(name, k, xs, "极差=", max(xs)-min(xs))
PY
```
**应看到**(实测):三个场景的极差**都是 0.000e+00** ⇒ **我们的引擎在同一台机器上逐位可复现**
(无随机源 + 浮点运算顺序固定)。

⚠️ **但不能据此宣布"我们可复现"**:arXiv 2610.00008 实测同一场景重放 1000 次出现 **584 个不同的审计链哈希**,
作者靠**关掉接触物理**才拿到字节级一致。我们今天之所以稳定,是因为接触模型简单、迭代次序固定;
**一旦接入外部后端(GPU/第三方库/更复杂的接触),就会进入论文描述的情形** ⇒ 这正是
"证书必须带不确定度、基线必须用容差而非逐位一致"的理由(ADR-0014)。

---

## 这次验证的产出(两个真 bug + 五个新用例)

| # | 问题 | 性质 | 处理 |
|---|---|---|---|
| B1 | `impl_pref` 被选档器静默丢弃(用户偏好无效,而系统还在建议用户用它) | **bug**(select.py) | 已修:偏好作为**主排序键**,但**不绕过**硬性要求(tier 下限/可观测量覆盖);新增 5 条选档回归用例 |
| B2 | "选中了但没降级"的关系只出现在 `plan`,证书的 `assumptions` 不带 | **证据黑洞**(run.py/probes.py) | 已修:`assumptions` 增加 `relation_not_dynamics:<rid>(<type>/<impl>)` |

新增用例:`selection_default_is_cheapest_that_provides` · `selection_honors_impl_pref` ·
`selection_pref_cannot_bypass_hard_requirements` · `selection_unknown_impl_pref_is_L1_error` ·
`selection_same_question_same_tier_choice` ⇒ `selftest` 由 43 涨到 **48** 个用例,全绿。

**语义澄清(值得单独记)**:V2 里偏好 `analytic_ratio` **没有**被选中——因为它产不出 `jam` 这个可观测量,
而 `no_jam` 谓词需要它。⇒ **偏好是软的,需求是硬的**:偏好只在"能满足硬性要求的候选里"决定先试谁;
若偏好的实现满足不了,回落到可用实现(而不是给出一个缺量的错误判定)。
这条已写进 `docs/DESIGN.md` §16.1 与 `docs/adr/`。
