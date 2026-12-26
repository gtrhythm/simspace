# ADR-0074 · 重力与平面运动:把「g」落成可算的量(并把推车母例接上)

- 状态:Accepted
- 日期:2026-12-26
- 关联:[ADR-0071](./0071-motion-expectation-contract.md)(运动期望契约 · 最小切片 S1/S2)**未实现** ·
  [ADR-0073](./0073-worn-motion-chain-and-expectation-arbitration.md)(穿戴态运动闭环)·
  [`segmented-abstraction.md`](../design/model-library/segmented-abstraction.md) §4.5(`mech.ballistic` **已登记规格**)·
  [`physics-gaps.json`](../../models/physics-gaps.json)(缺口登记)· [`layer-contract.md`](../design/layer-contract.md)
- 机器可复现:`python3 tools/validate/check_physics_coverage.py` ·
  `python3 tools/validate/benchmark_ballistic.py` · `python3 tools/validate/check_motion_expectations.py`

---

## 背景

### ① 上一轮的自述**低估了地基**(本 ADR 的直接起因)

上一轮收尾时我把「重量对动力学的影响判不了」写成「**重力本身缺 ⇒ 需另立 ADR 加原语**」。
这句话**方向对、账单错**:写它之前我**没有去读**缺口登记 —— 而登记里早就有这张工单:

| 项 | 值 | 出处 |
|---|---|---|
| 缺口 id | `mech.ballistic` | `models/physics-gaps.json:561` |
| 类型 / 档 / 粒度 | model / **T1** / **L1** | 同上 |
| 状态 | **已登记规格**(不是"缺") | 同上 |
| 读集 | `gravity` `mass` `launch_velocity` `drag_coeff` | 同上 |
| 写集 | `position` `velocity` `altitude` `flight_time` | 同上 |
| 判据 | 射程/飞行时间在区间 · 落点误差 ≤ 允许 | 同上 |
| 规格出处 | `docs/design/model-library/segmented-abstraction.md` §4.5 | 同上 |
| 谁在引用它 | 「篮球弹起」现象 ⇒ `gap: model:mech.ballistic` | `models/physics-cases.json:871` |

⇒ **「重力」不是缺一个原语,是一张已登记、已排期、没人施工的 T1 工单。**
⇒ 且我上一轮把**最贵那一档**(接触求解器 / 静置态 / T3 空气动力)的账单,套到了**最便宜那一档**(T1 闭式)上 ⇒ **局部化**。

### ② 你最早的母例是**推车**,而它今天仍然「必然通过」

用户 2026-12-25 原话(ADR-0071 背景):「**我推动一辆车,推的力量会带着它走,如果没有带着它走,它散架了……说明不符合运动期望**」。
⇒ ADR-0071 把这条写成**可证伪的运动期望**契约(Accepted),并给出最小切片:

| 切片 | 内容 | 今天的实现状态 |
|---|---|---|
| **S1** | 重力静置:`rest_on_support`(不穿地)+ `self_intact`(不散架) | ❌ 无代码 |
| **S2** | 推力⇒位移:`force_moves`(被带走)+ `no_input_no_motion`(无输入不动) | ❌ 无代码 |

⇒ 而现有 `motion.expected` 三档(geometry/state/none)只表达 presence ⇒ 判据唯一形态 =「首末姿态顶点集合差 > 0」
(`tools/validate/check_pose_world.py:126-135`)⇒ ⇒ **「推车没被带走」在今天口径下必然通过**(期望 ≡ 观测 ⇒ 永不红)
⇒ 台账 `docs/design/goal-ledger-3.md` §3bh 第 3 行已登记此缺口。

### ③ 框架侧其实**不缺地基**,缺的是**一次取舍**

- 状态量有地方放:`mech.revolute` 的 `joint_angle` / `joint_rate` 就是**对级变量**(owner = pair)⇒ 平动状态可以照抄这个范式。
- 环境有声明位:`settings.env_assumptions` + 成员 `env_accept`(`kernel-rs/src/definitions.rs:216-220`)⇒ 但它**只带 id/描述**,不带数值。
- 模型登记有现成通道:`kernel-rs/src/fixtures.rs` 的注册表 ⇒ **加模型不改扩展 C ABI**(ABI v1 一字未改)。

⇒ ⇒ **真缺的不是"地基",是「谁负责把 g 表达成量」这个决定。**

---

## 决策

### D1 · g 是**对级声明量**,不是内核级力场(★ 核心取舍)

- `gravity`(dim `m/s^2`)声明在**跑运动模型的那个成员对**上(对级属性),值由**参数真源**给(地球 9.80665)。
- ⇒ **不新增系统概念**:内核不认识"重力场";内核只多两条会读 `gravity` 的模型条目。
- ⇒ **不改扩展 C ABI**(ADR-0052)/ **不改三动作** / **不改装载两阶段** / **不改判定记录四槽**。
- 为什么不放 `settings.params`:那是**全局**量,而框架的量归属只有「成员级 / 成员对级」两种 ⇒ 全局量无处可归属 ⇒ **放对级**才自洽。
- 为什么不用 `env_assumptions` 承载数值:它的结构只有 `{id, description, members_accept}` ⇒ 改它 = **改契约**(要另立小 ADR)⇒ 本轮**不改**。

### D2 · 三档口径一次写死(★ 别把最贵那档的账单套上来)

| 档 | 内容 | 本轮 |
|---|---|---|
| **L1 / T1 闭式** | 自由抛体/落体(重力 + 初速 + 阻尼):位置/速度/落点/飞行时间 | ✅ **本轮实现**(`mech.ballistic@1.0`) |
| **L2 / T2 逐帧** | 被推物体在水平面上滑行(库仑摩擦:静/动)+ 重力法向载荷 ⇒ 位移、「有没有被带动」 | ✅ **本轮实现**(`mech.push_slide@1.0`) |
| **L2/L3 不可判** | 多点接触求解 · 滚动阻力(轮子)· 结构**散架**(连接失效)· **自持/不穿手**(需接触求解)· 空气动力 | ❌ **显式登记为缺口**(见 §后果) |

### D3 · 摩擦口径(推车判据的地基)

- 法向载荷 `N = m·g`(水平面、无其它竖向力)。
- **静摩擦**:`|F_push| ≤ μ_s·N` ⇒ **不动**(速度保持 0,位移 0)⇒ 这就是「推了没被带走」的判据。
- **动摩擦**:一旦 `|F_push| > μ_s·N` ⇒ 起动,加速度 `a = (F_push − μ_k·N)/m`(方向同推力)⇒ 位移 `s = ½at²`(或逐帧积分)。
- ⇒ **「被带走」= 位移 ≥ 阈值**;**「没被带走」= 位移 ≤ 漂移阈值** ⇒ ⇒ S2 的两条判据**第一次不是恒真**。
- ★ 诚实边界:这是**滑块**模型(把轮子当滑块)⇒ 真实小车的**滚动阻力**比滑块小 ⇒ ⇒ 位移是**乐观的上界**(走得比真车远)⇒ 登记。

### D4 · 散架(`self_intact`)判不了 —— 显式登记,不许假装

「散架」= 结构连接失效 ⇒ 需要**强度/连接失效模型**(应力、连接件许用、疲劳)⇒ 模型库**没有**该域条目
(`models/catalog.json` 的 `gaps` 只有应力集中 Kt 与疲劳 S-N,**没有承载/连接失效**)⇒
⇒ ⇒ S1 的 `self_intact` **本轮仍判不了** ⇒ 登记为缺口 `struct.connection_failure`(候选)⇒ **只做 S1 的 `rest_on_support`**。

### D5 · 期望侧的落点:**工具层,引擎零改动**(沿用 ADR-0071 的设计)

- 期望声明 = 数据(`motion_expectation` 字段,带 `source` / `applies_if` / `falsifiers` 三件套)。
- 判定器 = **工具层脚本**(读 Run 的 state 帧)⇒ **引擎零改动** ⇒ 不碰 ABI。
- ⇒ 仲裁程序沿用 ADR-0073 的 `tools/validate/check_motion_expectations.py`(先查仿真 → 后查期望 → 归因四分类)。

---

## 后果

**得到**

1. 「重力」在框架里**第一次成为可算的量**:`mech.ballistic@1.0`(T1 闭式)+ `mech.push_slide@1.0`(T2 逐帧)。
2. 缺口 `mech.ballistic` 从「已登记规格」变成「**已实现**」⇒ 案例台账里「篮球弹起」的那条 `gap` 可以闭合。
3. **推车母例第一次有物理**:被推 ⇒ 位移;不动 ⇒ 位置不变 ⇒ ADR-0071 的 S2 两条判据**第一次可能不通过** ⇒ 期望不再恒真。
4. 穿戴保持(E3)依旧判不了 —— 但**理由更准了**:缺的不是"重力",而是**接触求解器 + 自持**(D2 第三档)⇒ 登记更准,不是更乐观。

**没做(显式登记)**

| # | 未覆盖 | 为什么 | 登记处 |
|---|---|---|---|
| 1 | 多点接触 / 接触求解器 / 冲击 | 需要新概念 + 状态爆炸 | `models/physics-gaps.json`(机制级缺口位) |
| 2 | 滚动阻力(轮子) | 依赖 `flex.body`(轮胎变形)⇒ 未实现 | 同上(`tire.rolling` 已登记) |
| 3 | **散架 / 连接失效** | 模型库无承载/连接失效条目 | 本 ADR D4 |
| 4 | 自持 / 不穿手 / 掉在手上 | 需接触求解器 + 位姿求值 | `apps/telehand/catalog/fidelity.json` `known_uncovered` |
| 5 | 空气动力(飞机) | 只能自写 L1 代理并显式标注;真空气动力 = T3 | `models/physics-cases.json`(新案例) |
| 6 | 摩擦/接触参数的真实取值 | 目录里没有 μ_s/μ_k 的实测值 ⇒ **参数化代理**,须标来源 | 各 app 的 `catalog/params.json` |

**不变的东西**

扩展 C ABI(ADR-0052)· 三动作 · 装载两阶段 · 判定记录四槽 · 「不新增系统概念」· 判定器在工具层。

---

## 备选方案

| 备选 | 为什么没选 |
|---|---|
| 在内核加**全局重力场**(新系统概念) | 违反「不新增系统概念」;且量无处归属(框架只有成员级/对级)⇒ D1 选对级 |
| 用 `mech.revolute` 硬凑平动 | 它是 **1 自由度转动**(α = τ_net/I)⇒ 语义错;平动另立条目更诚实 |
| 直接上 **T2/T3 多体接触求解** | 成本与风险最大,而**判别力最小的正是它**(见 D2)⇒ 先做便宜且判别力大的两档 |
| 引入外部求解器(政策:不引入) | 项目政策明确 ⇒ 不引入 |
| 只写文档不动代码 | 用户诉求是「加进来」⇒ 不接受 |

---

## 机器可复现

```bash
python3 tools/validate/check_physics_coverage.py     # 缺口 ⇄ 现象 ⇄ 模型库 三方一致
python3 tools/validate/benchmark_ballistic.py        # 跨实现对拍(内核 Rust ⇄ 独立 Python)
python3 tools/validate/benchmark_push_slide.py       # 同上(推车)
bash apps/benchmark/experiments/push-cart/run.sh     # 推车母例:物理 + 期望 + 仲裁
python3 tools/validate/check_motion_expectations.py  # 仲裁程序(先查仿真 → 后查期望)
```
