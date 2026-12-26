# 推车母例(push-cart)—— 「推车没被带走 / 散架」第一次**可判**

> **一句话**:把用户 2026-12-25 的原话(「**我推动一辆车,推的力量会带着它走,如果没有带着它走,
> 它散架了,说明不符合运动期望**」)做成一个**可复算的实验**:真物理(`mech.push_slide@1.0`)、
> 可证伪的期望(ADR-0071 三件套)、以及**四分类归因**的仲裁程序 ⇒ ⇒ **期望第一次不是恒真**。

| 项 | 内容 |
|---|---|
| 物理 | `mech.push_slide@1.0`(T2 逐帧 · 库仑静/动摩擦)· 规格 [`conformance/fixtures.md`](../../../../conformance/fixtures.md) §11.20 |
| 口径决定 | [ADR-0074](../../../../docs/adr/0074-gravity-and-planar-motion.md) §D3 |
| 期望契约 | ADR-0071 · 本目录 `cart.expectations.json`(source / applies_if / falsifiers + **preconditions**) |
| 仲裁程序 | [`tools/validate/check_motion_expectations.py`](../../../../tools/validate/check_motion_expectations.py)(先查仿真 → 后查期望 → 归因四分类) |
| 跨实现对拍 | [`tools/validate/benchmark_gravity.py`](../../../../tools/validate/benchmark_gravity.py)(19 行全绿) |
| 框架纪律 | 扩展 C ABI · 三动作 · 装载两阶段 · 判定记录四槽 **一字未改**(新模型走 fixtures 注册表) |

---

## 1 · 工况与实测

参数真源(`cart.space.json`):`m = 10 kg`、`g = 10 m/s²`、`μ_s = 0.3`、`μ_k = 0.2` ⇒
**最大静摩擦 `F_s = μ_s·m·g = 30 N`**;步长 `dt = 0.01 s` × 100 步(1 s)。

| 变体 | 推力 | 物理 | 实测(末态) |
|---|---|---|---|
| `push-strong` | **40 N** | 40 N > 30 N ⇒ 起动,`a = (40 − 20)/10 = 2 m/s²` | `moved = 1`、`slide_position = **1.01 m**`(解析 `½at² = 1.0 m`,+1% 一阶收敛)、`slide_velocity = **2.0 m/s**`、`net_force = 20 N`、`friction_force = 20 N`、`normal_force = 100 N` |
| `push-weak` | **20 N** | 20 N ≤ 30 N ⇒ 静摩擦顶住 ⇒ **推不动** | `moved = 0`、`slide_position = **0 m**`、`net_force = **0 N**`、`friction_force = 20 N`(静摩擦恰好顶住外力) |
| `push-none` | **0 N** | 无外力 ⇒ 不动 | `moved = 0`、`slide_position = 0 m` |

> ★ **「推不动」是物理结论,不是失败**:静摩擦阈值是 `μ_s·m·g`,与推力比大小 ⇒
> **同样的车,推力够就被带走,不够就纹丝不动** ⇒ 这正是用户那句话的可判形态。

## 2 · 四条期望与仲裁结论(实测)

| 期望 | 层 | 说法 | 结论 | 归因 |
|---|---|---|---|---|
| `C1.pushed-moves` | L2 | 推力够(40 N > 30 N)⇒ 被带走 | **成立** | —— |
| `C2.pushed-moves-too-weak` | L2 | **同一句断言**,用在推力 20 N 的工况 | **不成立** | ★ **期望错**(适用条件写窄了) |
| `C3.no-input-no-motion` | L1 | 无输入 ⇒ 不动 | **成立** | —— |
| `C4.self-intact` | L1 | 不散架(结构连接不失效) | **判不了** | **未覆盖**(缺口 `struct.connection_failure`) |

★ **C2 是这一整轮的关键**:它和 C1 是**同一句话**,只换了工况 ⇒
⇒ 期望**不再恒真** ⇒ 仲裁程序按 ADR-0071 的顺序走:
**先查仿真**(确定性 ✓ · 量纲健全 ✓ · 基线回归 ✓(本实验无预算轨 ⇒ 显式跳过并说明)· 跨实现对拍 ✓)
⇒ **后查期望** ⇒ 期望自己声明的**适用前提**(`push_force > 30 N`)**不成立**
⇒ ⇒ 归因落到「**期望错:适用条件写窄了**」,**不是**「设计没做到」
⇒ ⇒ 这就是用户那句「**当然我们也可以说期望本身有问题**」的落点。

## 3 · 诚实边界

| # | 未覆盖 | 为什么 |
|---|---|---|
| 1 | **散架**(结构连接失效)判不了 | 模型库无承载/连接失效条目 ⇒ 缺口 `struct.connection_failure` 已登记 |
| 2 | **滑块口径**:轮子当滑块 | 真实小车滚动阻力更小 ⇒ 位移是**乐观上界** |
| 3 | **摩擦系数是声明的代理值** | 目录里没有 μ_s/μ_k 的实测值(轮子与地面都没登记)⇒ 参数必须标来源 |
| 4 | **单平面、单刚体、无多点接触** | 接触求解器 / 静置态 / 自持都不在 T1/T2 这一档(ADR-0074 §D2 第三档) |
| 5 | **位移依赖步长** | T2 半隐式欧拉一阶 ⇒ `dt = 0.01` 给 1.01 m、`dt = 0.001` 给 1.0001 m ⇒ 判据须写明步长 |

## 4 · 复核命令

```bash
# 物理(跨实现对拍:内核 Rust ⇄ 独立 Python + 自洽恒等式 + 负向反例 + 转录守卫)
python3 tools/validate/benchmark_gravity.py

# 仲裁(四条期望 + 归因)
python3 tools/validate/check_motion_expectations.py \
  --space apps/benchmark/experiments/push-cart/cart.space.json \
  --expectations apps/benchmark/experiments/push-cart/cart.expectations.json \
  --variants-dir apps/benchmark/experiments/push-cart/variants \
  --out-dir apps/benchmark/experiments/push-cart/out \
  --app-dir apps/benchmark/experiments/push-cart --steps 100

# 框架级用例(三条:抛体 / 推不动 / 被带走)
kernel-rs/target/release/conformance --case mech-push-slide
```
