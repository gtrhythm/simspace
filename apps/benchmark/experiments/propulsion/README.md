# propulsion —— 飞行推进两原语的**库级最小演示**(`aero.prop@1.0` + `aero.drive@1.0`)

> **它是什么**:一个**全库支撑**的最小空间 —— 成员 `prop_unit`(电机-桨单元)串起
> `aero.drive@1.0`(电机-桨转速积分,T2 半隐式欧拉)⇒ 涌现角速度 ω ⇒ `aero.prop@1.0`
> (桨推力/扭矩,T=K_T·ω²,闭式)读同一步的涌现 ω 算推力。ADR-0075 入库的**活样例**,
> 也是 `aero.prop` / `aero.drive` 的 **app 级 L-11 读集对账载体**(`tools/validate/check_space_library_reads.py`
> 的 `EXPERIMENT_GLOB` 扫本目录)。
>
> ★ **它不是 flap-plane 那台车的飞行场景** —— 两者别混:这里是**库级**演示(参数是演示值,
> 判据用库内建通用判据);那台车的真源与期望在 `apps/flap-plane/`(它 **飞不起来**:
> 升力/阻力仍缺,见其 README 诚实边界第一条)。

## 怎么跑

```bash
K=kernel-rs/target/release/simspace-kernel
$K --request apps/benchmark/experiments/propulsion/run-thrust.request.json --envelope   # 判推力
$K --request apps/benchmark/experiments/propulsion/run-spinup.request.json --envelope   # 判起转
python3 tools/validate/check_space_library_reads.py                                     # L-11(含本空间)
```

## 判什么(单步 dt = 0.1 s · 数值人工手算可核)

| 判据 | 读 | 阈值 | 实测(2026-12-27) | 手算 |
|---|---|---|---|---|
| `prop_thrust_ok` | `prop_thrust` | ≥ 0.04 N | **0.05 N**(margin 0.01)⇒ 成立 | drive 单步 ⇒ ω₁ = α·dt = 100 × 0.1 = 10 s^-1 ⇒ T = 5e-4 × 10² = **0.05 N** |
| `spinup_ok` | `prop_theta` | ≥ 0.9 | **1.0**(margin 0.09999999999999998,浮点尾差如实)⇒ 成立 | θ₁ = ω₁·dt = 10 × 0.1 = **1.0** |

口径(V/k_t/R/J/K_T/K_Q 全部是**外注参数**,属性注入;K_T/K_Q 已吸收 ρ/D ⇒ 换桨/换气压必须重注):
V = 6 V · k_t = 0.01 N·m/A · R = 3 Ω · J = 2e-4 kg·m² · K_Q = 2.5e-7 N·m·s² · K_T = 5e-4 N·s²。

## 与 flap-plane 的关系

物理式**逐字同源**(原型:/simspace-root/projects/simspace-apps/flap-plane/ext/aero_ext.c,
只读来源);但这里的参数是**演示值**,不是那台车的选型账;判据是库内建通用判据
(`conf.min_criterion`),不是那台车的 28 条判据账。把这台车"判成能动/能飞"的账在
`apps/flap-plane/`(运动期望)与源树 `check_consistency.py`(79 项机检)。
