# 重力与平面运动(`mech.ballistic@1.0` / `mech.push_slide@1.0`)

> **一句话**:把「**重力**」从一句"内核没有 ⇒ 判不了"变成**两个可算的模型条目** ——
> 闭式自由抛体(T1)与库仑摩擦滑移(T2)⇒ ⇒ 「没支撑的东西会往下掉」「推车有没有被带走」
> **第一次能判**,而且**期望第一次不再恒真**(推车母例:见
> [`apps/benchmark/experiments/push-cart/`](../../../apps/benchmark/experiments/push-cart/README.md))。
>
> **状态**:**现行**(2026-12-26 落地 · 口径决定见
> [ADR-0074](../../adr/0074-gravity-and-planar-motion.md))。

---

## 1 · 为什么现在做(一次自我更正)

上一轮收尾时,「重量对动力学的影响判不了」被写成「**重力本身缺 ⇒ 需另立 ADR 加原语**」。
这句话**方向对、账单错**:写它之前**没有去读缺口登记** —— 而登记里早就有这张工单:

| 项 | 值 |
|---|---|
| 缺口 id | `mech.ballistic`(T1 / L1 · 优先级 P2 · 状态「已登记规格」) |
| 读 / 写集 | `gravity` `mass` `launch_velocity` `drag_coeff` → `position` `velocity` `altitude` `flight_time` |
| 判据 | 射程/飞行时间在区间 · 落点误差 ≤ 允许 |
| 出处 | [`segmented-abstraction.md`](./segmented-abstraction.md) §4.5 · `models/physics-gaps.json` |

⇒ **「重力」不是缺一个原语,是一张已登记、已排期、没人施工的工单**;而且我把**最贵那一档**
(接触求解器 / 静置态 / T3 空气动力)的账单套到了**最便宜那一档**(T1 闭式)上 ⇒ **局部化**。
⇒ 本文档就是那张工单的施工记录。

## 2 · 三个档位(一次写死,别再把最贵那档的账单套上来)

| 档 | 内容 | 本轮 |
|---|---|---|
| **L1 / T1 闭式** | 自由抛体/落体(重力 + 初速)⇒ 位置/速度/落点/射程/飞行时间 | ✅ `mech.ballistic@1.0` |
| **L2 / T2 逐帧** | 被推物体在水平面滑移(库仑静/动摩擦 + 重力法向载荷)⇒ 位移、「有没有被带动」 | ✅ `mech.push_slide@1.0` |
| **L2/L3 判不了** | 多点接触求解 · 滚动阻力 · 结构散架 · 自持/不穿手 · 空气动力 | ❌ 显式登记为缺口(`models/physics-gaps.json`) |

★ **g 是「对级声明量」**:声明在跑运动模型的那个成员对上(照抄 `mech.revolute` 读 `inertia` 的先例)
⇒ **不新增系统概念**、**不改扩展 C ABI**、**不改契约**。

## 3 · `mech.ballistic@1.0`(T1 · 闭式)

- **语义**:发射点在原点、+z 向上、发射时刻 `t = 0`;`t` 取扩展视图的**子步起始时刻**。
- **算式**:`pos_x = v_x0·t` · `pos_y = v_y0·t` · `pos_z = v_z0·t − ½·g·t²`;
  `vel_x = v_x0` · `vel_y = v_y0` · `vel_z = v_z0 − g·t`;
  `flight_time = 2·v_z0/g`(`v_z0 ≤ 0` ⇒ `0`);`landing_x = v_x0·flight_time` · `landing_y = v_y0·flight_time`;
  `range_m = √(landing_x² + landing_y²)`。
- **★ 闭式 ⇒ 不是积分器**:每步按 `t` 重算同一条抛物线 ⇒ **结果与步长无关**
  (与 `mech.push_slide` 的 T2 积分正好构成对照)。
- **★ 只覆盖无阻力**:阻力项让质量进入 `β = k/m`,且命中时间成**超越方程** ⇒ 不在 T1 档 ⇒ 缺口 `mech.ballistic_drag`。
- **精确数值**(`g = 10`、初速 `(3, 4, 5)`、末步 `t = 0.99`):`flight_time = **1.0**` ·
  `landing = (**3.0**, **4.0**)` · `range_m = **5.0**`(3-4-5) · `vel_z = **−4.9**`。
- **失败**:`gravity ≤ 0` ⇒ `BAD_RESULT`。

## 4 · `mech.push_slide@1.0`(T2 · 库仑摩擦)

- **语义**:法向载荷 `N = m·g`;**静摩擦**:`|F| ≤ μ_s·N` ⇒ **不动**;
  否则起动 `a = sign(F)·(|F| − μ_k·N)/m`(半隐式欧拉 `v' = v + a·dt`、`x' = x + v'·dt`);
  滑行中动摩擦**逆着速度**;`v'` 变号 ⇒ 回到静摩擦判定。
- **写回**:`slide_position` `slide_velocity` `moved`(0/1)`net_force` `friction_force` `normal_force`。
- **★ 滑块口径**:轮子当滑块 ⇒ 真实小车滚动阻力更小 ⇒ 位移是**乐观上界**。
- **★ T2 ⇒ 位移依赖步长**:`dt = 0.01` 给 `1.01 m`、`dt = 0.001` 给 `1.0001 m`
  (实测一阶收敛比值 **0.5000**,理论 0.5)⇒ 判据须写明步长。
- **失败**:`mass ≤ 0` / `gravity ≤ 0` / `mu < 0` / `μ_s < μ_k` ⇒ `BAD_RESULT`。
- **精确数值**(`m = 10` · `g = 10` · `μ_s = 0.3` · `μ_k = 0.2`):
  推力 `20 N` ⇒ `moved = 0`、`slide_position = 0`、`net_force = 0`、`friction_force = 20`;
  推力 `40 N` ⇒ `moved = 1`、`slide_position = **1.01**`、`slide_velocity = **2.0**`、`net_force = 20`。

## 5 · 验证(实测 · 逐条有出处)

| 证据 | 结果 |
|---|---|
| 框架级用例(三条) | `mech-ballistic-parabola` · `mech-push-slide-stuck` · `mech-push-slide-slides` ⇒ 快照逐字段钉住;**全套件 160/160 通过** |
| 跨实现对拍(`tools/validate/benchmark_gravity.py`) | **19 行全绿**:弹道 5 组输入最大相对差 `7.2e-14`;滑移 5 组工况 `6.6e-16`;自洽恒等式(落回发射平面 / 射程 / 机械能守恒 / 静摩擦阈值 / 一阶收敛比值 0.5000)全过;负向 3 例(重力 ≤ 0 · μ_s < μ_k · mass ≤ 0)全被判 `BAD_RESULT` |
| 转录守卫 | `fixtures.rs` 的 5 条关键表达式逐条命中(实现改了而脚本没改 ⇒ 红) |
| 库三方一致 | `tools/validate/check_library_truth.py` ⇒ 注册表 ⇄ 能力清单 ⇄ CLI 视图 **三方一致** |
| 覆盖度对账 | `tools/validate/check_physics_coverage.py` ⇒ 「自由抛体」现象由 `model:mech.ballistic` 变成 **covered**;缺口登记同步(状态改「已实现」) |

## 6 · 诚实边界(逐条登记)

| # | 边界 | 登记处 |
|---|---|---|
| 1 | **重量对动力学的影响**(自重下垂/放下/穿戴保持)仍**判不了** | 内核无重力/自由落体/静置/自持原语 ⇒ 缺口位(ADR-0074 §后果) |
| 2 | **散架**(结构连接失效)判不了 | 缺口 `struct.connection_failure`(本轮登记) |
| 3 | 带阻力的抛体判不了(命中时间成超越方程) | 缺口 `mech.ballistic_drag`(本轮登记) |
| 4 | 摩擦系数是**声明的代理值**(目录无实测) | 推车实验 README §3 |
| 5 | 滑块口径 ⇒ 位移是乐观上界 | 本文档 §4 |
| 6 | 扩展写接口是**标量** ⇒ 向向量量拆成分量 | 本文档 §3(登记的读/写集与原登记不同,已同步 `models/physics-gaps.json`) |

## 7 · 复核命令

```bash
python3 tools/validate/benchmark_gravity.py            # 跨实现对拍(19 行)
python3 tools/validate/check_library_truth.py           # 库三方一致
python3 tools/validate/check_physics_coverage.py        # 覆盖度对账(缺口 ⇄ 现象 ⇄ 库)
kernel-rs/target/release/conformance --case mech-      # 三条新用例
bash apps/benchmark/experiments/push-cart/run.sh        # 推车母例(物理 + 期望 + 仲裁)
```
