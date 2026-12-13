# 模型库 · 齿轮啮合组合件(gear.mesh_contact@1.0)

> **状态**:已实现并通过机检(2026-12-08)。库里**第一组组合件**(P2;纲领 [`../multi-granularity-push.md`](../multi-granularity-push.md) §0/§1)。
> **一句话**:从库里取渐开线啮合几何(KHK/JIS)+ Hertz 线接触(在册 `hertz.rs`)+ 对级量,挂在**一个成员对**上,构成可跑、可对拍、可判定的场景模型。

## 1 · 件与位置

| 件 | 路径 | 说明 |
|---|---|---|
| 空间定义 | [`apps/laser-engraver/space/gear-train-A-mesh.json`](../../../apps/laser-engraver/space/gear-train-A-mesh.json) | 单级直齿轮外啮合(`gear1` z=17 / `gear2` z=43,m=2 mm,α=20°,b=10 mm,钢 E=205 GPa ν=0.30);**不改** `gear-train-A.json`(制造包/装配门禁在引用) |
| 行为实现 | [`kernel-rs/src/models/gear_mesh.rs`](../../../kernel-rs/src/models/gear_mesh.rs) | `gear.rotary_drive@1.0`(成员)+ `gear.mesh_contact@1.0`(pair)+ 2 判据;含 6 个单元测试(**真实装载空间文件并跑内核**) |
| 对拍 | [`tools/validate/benchmark_gear_mesh.py`](../../../tools/validate/benchmark_gear_mesh.py) | G1–G6 权威对拍(逐字出处 + 容差 + 行分类) |
| 权威镜像 | [`tools/gear_design.py`](../../../tools/gear_design.py)(渐开线/接触比)· [`kernel-rs/src/hertz.rs`](../../../kernel-rs/src/hertz.rs)(Hertz) | **零新公式**;本组合件是原语的组装 |

## 2 · 读集与写集(像函数一样声明)

`gear.mesh_contact@1.0`(pair 作用域,谓词 `pair_role@gear_pair == "gear_mesh"`):

* **读**:member `theta` `z` `module` `pressure_angle` `profile_shift` `face_width` `young_modulus` `poisson` `drive_torque`;pair `theta_used`(自读,滞后寄存器)+ `pair_role`(谓词);
* **写**(全部 pair):`mesh_phase` `contact_s` `contact_x` `contact_y` `normal_force` `rho_prime` `p_max` `eps_alpha` `contact_stiffness` `theta_used`。

**derived 量清单**(全部由上列读集算出,无外部输入):`mesh_phase`(由 `theta_used` 旧值对齿距角 2π/z₁ 取余)· `contact_s`/`contact_x`/`contact_y`(相位 → 啮合线滚切坐标 → 世界坐标)· `normal_force`(T/r_b1)· `rho_prime`(渐开线曲率 = 滚切距离;外切口径)· `p_max`(Hertz)· `eps_alpha`(KHK §3.3 公式)。

## 3 · 一步延迟纪律(MODEL.md §0 C6)

相位/接触点用**上一帧**转角:`theta_used@gear_pair` 是行为自写的滞后寄存器 —— 每步先读旧值算相位,再把当前 θ 写进去。依赖图"读 θ(旧) → 写 θ(新)"无环;将来接触力反馈进驱动(ω 受力)时仍无 `DEPENDENCY_CYCLE`。

## 4 · 判据(阈值性质写清)

| 判据 | 量 | 阈值 | 阈值性质 |
|---|---|---|---|
| `mesh_ok` | `eps_alpha@gear_pair` | ≥ 1 | KHK §3.3:ε_α = 啮合线路径长/基圆齿距,实践上 ε_α ≥ 1(连续啮合);夹具对实测 **1.6211** ⇒ 成立 |
| `contact_pressure_ok` | `p_max@gear_pair` | ≤ **690 MPa** | **代理上限** = S45C 抗拉强度下限(KHK Gear Materials 表 9.1)⇒ 结论只说明"没超过抗拉强度量级",**不等于接触安全**(许用接触压力尚无权威出处;与 fidelity.json `contact_pressure_below_tensile_ok` 同口径)。夹具对实测 **328.2 MPa** ⇒ 成立 |

## 5 · 显式登记(supported=false,含理由)

| # | 量/现象 | 状态 | 理由 |
|---|---|---|---|
| F-2 | 接触刚度 `contact_stiffness` | **接口未接**(P1 未就绪) | 对级量已声明,值恒 **0**,`contact_stiffness_supported=false` 进空间属性 ⇒ 消费方不得使用;接 P1 后按其口径换实现 |
| F-3 | 齿面接触斑沿接触线的积分 | 未建模 | 需沿啮合线逐点 Hertz + 载荷分配,属 L3+;当前只算单接触点 |
| F-4 | 轴挠曲/支承刚度 ⇒ 齿宽方向载荷分配不均 | 未建模 | 需轴/轴承模型;当前假定齿宽方向均匀接触 |
| F-5 | 润滑(EHL) | 未建模 | 干接触 Hertz 口径;油膜厚度/摩擦未声明 |
| F-6 | 冲击/换向瞬态 | **明确不支持**(手册 §6 D-5) | 冲击/互补接触求解不在系统范围 |

## 6 · 对拍(benchmark_gear_mesh.py,退出码 0)

行分类:`authority`(逐字权威出处+容差)/ `cross-check`(在册双实现互证,容差=口径恒等)/ `finding`(权威没有的量 ⇒ 显式登记,不判红)。

* **G1** 根切界限:z_min = 2·ha*/sin²α(α=20°)= 17.0973 vs **KHK §3.5 的 17.10**(容差 5e-3)PASS;
* **G2** 夹具对啮合几何:a=60 mm · α_w=20° · T1→P=5.81434 mm · p_b=5.90426 mm · pa=4.47189 mm · pr=5.09949 mm —— 镜像 vs 在册 `mesh_analysis` 全部 0 差(cross-check;公式出处 KHK §3.3);
* **G3** 接触比:ε_α = 1.6211(KHK §3.3 公式)· ε_α ≥ 1 判据 PASS;
* **G4** Hertz(Kang 2023 式(27)/(30),逐字出处):R'=9.07894737e-3 m · E'=1.15384615e11 Pa · b=7.07756485e-5 m · σ_max=4.49744924e8 Pa,全部 PASS(容差按权威末位);
* **G5** 法向力恒等式互证(F_n=T/r_b1=125.197 N)+ **F-1 发现**:夹具对 p_max=328.2 MPa,权威无此值 ⇒ 登记进 `fidelity.known_uncovered`;
* **G6** F-2…F-6 显式登记行(上表)。

## 7 · 装载/复检命令

```bash
# 模型单元测试(含真实装载空间文件 + 跑内核 + 两判据出"成立"):6/6 绿
cd kernel-rs && rustup run 1.99.1 rustc --test --edition 2021 -O \
  --extern simspace_kernel=target/release/libsimspace_kernel.rlib \
  src/models/gear_mesh.rs -o /tmp/gear_mesh_test && /tmp/gear_mesh_test

# 对拍(退出码 0)
python3 tools/validate/benchmark_gear_mesh.py
```

⚠ 接线前(Rust 侧 `mod`/注册四行未落)上面第一条就是**唯一的**装载验证路径 —— 测试内部把四个注册项追加进 Registry(与待接线行逐字一致)。接线后:`simspace-kernel --request <含本空间定义的请求>` 直接可跑;机检口径不变。

## 8 · 接线清单(lead 落;本文件与实现都未改共享文件)

1. `kernel-rs/src/lib.rs` 追加一行:`pub mod models;`(`kernel-rs/src/models/mod.rs` 已建:`pub mod gear_mesh;`);
2. `kernel-rs/src/fixtures.rs::make_registry()` 的 entries 表追加四行:
   ```rust
   ("gear.rotary_drive", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::gear_mesh::simspace_fx_gear_rotary_drive),
   ("gear.mesh_contact", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::gear_mesh::simspace_fx_gear_mesh_contact),
   ("gear.mesh_ok", "1.0", ext::SIMSPACE_CALL_CRITERION, crate::models::gear_mesh::simspace_fx_gear_mesh_ok),
   ("gear.contact_pressure_ok", "1.0", ext::SIMSPACE_CALL_CRITERION, crate::models::gear_mesh::simspace_fx_gear_contact_pressure_ok),
   ```
3. `apps/laser-engraver/catalog/fidelity.json` 的 `known_uncovered` 追加 F-1…F-6(条目见 benchmark 输出 FINDINGS 段);
4. 门禁:`tools/check_all.sh`(若收敛)建议追加 `python3 tools/validate/benchmark_gear_mesh.py` 一行。
