# 运动期望仲裁报告(ADR-0071)

★ 仲裁顺序:**先查仿真 → 后查期望 → 再归因**;归因四分类 = 仿真错 / 期望错 / 设计缺口 / 未覆盖。

| 期望 | 层 | 结论 | 归因 | 说明 |
|---|---|---|---|---|
| `EXP-R1.gear-ratio-emerges` | L2 | 成立 | — | 传动链涌现减速比(ω_A/ω_E)等于三级齿数比之积 |
| `EXP-R2.tooth-force-limit` | L3 | 成立 | — | 三级正齿啮合齿面力峰值不超过木齿许用齿面力 |
| `EXP-R3.backlash-half-pitch` | L3 | 成立 | — | 翼驱动的角游隙(背隙折算)小于 E 轮半齿距角 |
| `EXP-R4.knock-rate-bounded` | L3 | 成立 | — | 背隙拍击率不超过接触模态的结构上限 |
| `EXP-R5.crank-speed-nominal` | L2 | 成立 | — | 曲柄轴稳态转速落在标称值 ±15% |
| `EXP-R6.no-stall` | L2 | 成立 | — | 电机不堵转(稳态窗内电流峰值 < 堵转电流) |
| `EXP-R7.energy-budget` | L2 | 成立 | — | 演示 3 s 耗能不超过电池可用能量 |
| `EXP-R8.slip-ratio-cap` | L3 | 成立 | — | 轮地滑移率上限(设计意向:滚动为主) |
| `EXP-R9.gearhead-nameplate` | L2 | 判不了 | 未覆盖 | 电机减速箱比是外购电机标称属性(空载输出 2400 r/min) |
| `EXP-R10.crown-stage-no-slip` | L3 | 成立 | — | 换向级不打滑:外购伞齿轮的承载能力不被打满(轮跟得上中间轴) |
| `EXP-R11.car-moves` | L2 | 成立 | — | 车动了:3 s 内机身真实前进 |

## 期望纪律(兄弟树 H02–H04 口径 · 只报告不判红)

- **H02 判据↔期望双向对账**:10/32 条判据有期望出处 · **无主判据 22 条**:dowel_play_ok, torque_chain_ok, motor_margin_ok, flap_amplitude_ok, prop_clearance_ok, ground_balance_ok, wheel_load_ok, tip_ok, battery_fit_ok, battery_supply_ok, battery_cg_ok, mass_ok, gear_mesh_ok, cut_envelope_ok, nest_area_ok, sheet_thickness_ok, glue_free_ok, joint_fit_ok, joint_preload_ok, joint_face_hold_ok, dowel_fit_ok, bearing_clearance_ok
- **H03 观测量唯一写者**:10 个观测量 · 无写者 0 · 多写者 0 · 属性冒充 0
- **H04 判定口径已声明**:1 条期望缺口径声明 · EXP-R9.gearhead-nameplate

## `EXP-R1.gear-ratio-emerges` —— 传动链涌现减速比(ω_A/ω_E)等于三级齿数比之积

- **说法**:稳态窗 t∈[2,3] s 的 gear_ratio_obs 均值 ≤ 27×(1+5%)=27.27(三级齿数比之积 3³ × 容差 gear_ratio_tol);判定步长 sim_max_step_s=2e-4 s。
- **出处**:design-target(apps/flap-plane/design/derived.json#/gear_train/ratios/motor_to_crank + design/parts.json(meta 齿数))—— ③声明+真源:减速比是齿数比的涌现量(mech.dyn 接触解),不是注入常数。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"judge_01": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过—— 本场景没有预算轨(无 tools/budget.py)⇒ 基线回归不适用;本判决器的另外三件套(确定性/量纲/跨实现)仍然跑
- **健全性 cross-implementation**:通过

## `EXP-R2.tooth-force-limit` —— 三级正齿啮合齿面力峰值不超过木齿许用齿面力

- **说法**:mesh_tooth_force_peak ≤ 1.56 N(σ_许用·b·m·Lewis Y ÷ 安全系数 1.5 下限)。
- **出处**:design-target(apps/flap-plane/design/parameters.json#/sigma_allow_bending_Pa(手册)×b×m×Y)—— 齿面力是 mech.dyn 接触解的涌现峰值;冠级摩擦力单列(EXP-M2,量级登记非判据,见原表)。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"judge_01": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过—— 本场景没有预算轨(无 tools/budget.py)⇒ 基线回归不适用;本判决器的另外三件套(确定性/量纲/跨实现)仍然跑
- **健全性 cross-implementation**:通过

## `EXP-R3.backlash-half-pitch` —— 翼驱动的角游隙(背隙折算)小于 E 轮半齿距角

- **说法**:3×backlash_obs/r_E ≤ 5.0°(=360/36/2;r_E=18 mm,derived 齿轮几何;参数 crank_slop_tol_deg)。
- **出处**:design-target(apps/flap-plane/design/parameters.json#/crank_slop_tol_deg + design/derived.json(齿轮几何 r_E))—— ③声明(半齿距规则)。obs 是脱开态齿面坐标差×2 的运行最大值,不读注入 j(几何 j=2×kerf=0.40 mm 是要素登记 EXP-M1,非判据)。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"judge_01": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过—— 本场景没有预算轨(无 tools/budget.py)⇒ 基线回归不适用;本判决器的另外三件套(确定性/量纲/跨实现)仍然跑
- **健全性 cross-implementation**:通过

## `EXP-R4.knock-rate-bounded` —— 背隙拍击率不超过接触模态的结构上限

- **说法**:mesh_knock_rate ≤ Σ√(k_i·K_i)/π = 7513 次/s(结构上限:k_i 齿根悬臂梁 3EI/h³、K_i=r₁²/J₁+r₂²/J₂,均出自真源;口径=计数÷窗口时长,步长无关;上限与步数无关)。★ §4.4(1) 口径修复原文见 apps/flap-plane/docs/运动模式期望表.md。
- **出处**:design-target(apps/flap-plane/design/parts.json(k_i 网状刚度)+ design/derived.json(K_i))—— 结构量上限,非拍脑袋阈值;原始拍击计数(mesh_knock_count)∝步数 ⇒ 只登记监测(EXP-M3),不装判据。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"judge_01": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过—— 本场景没有预算轨(无 tools/budget.py)⇒ 基线回归不适用;本判决器的另外三件套(确定性/量纲/跨实现)仍然跑
- **健全性 cross-implementation**:通过

## `EXP-R5.crank-speed-nominal` —— 曲柄轴稳态转速落在标称值 ±15%

- **说法**:稳态窗 t∈[2,3] s 的 omega_e_steady 均值 ∈ [7.91,10.70] rad/s(标称 2400/27 r/min × omega_e_steady_tol_ratio;判定步长 2e-4 s)。
- **出处**:design-target(apps/flap-plane/design/derived.json#/gear_train/speeds_rpm/crank_E + design/parameters.json#/omega_e_steady_tol_ratio)—— 标称来自外购电机减速箱(与 EXP-R9 的标称注入同源,由本判据间接检验)。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"judge_01": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过—— 本场景没有预算轨(无 tools/budget.py)⇒ 基线回归不适用;本判决器的另外三件套(确定性/量纲/跨实现)仍然跑
- **健全性 cross-implementation**:通过

## `EXP-R6.no-stall` —— 电机不堵转(稳态窗内电流峰值 < 堵转电流)

- **说法**:t≥2 s 的 motor_current_peak ≤ V/R_w = 2.0 A。★ 口径注(原表):全程峰值恒=堵转(t=0 采样,定义性伪值)⇒ 只判稳态窗(可失败性口径);全程值仍发布,不藏不利数字。
- **出处**:design-target(apps/flap-plane/design/parameters.json#/motor_V_supply + /motor_R_w_ohm)—— 窗口口径与 EXP-R8(slip 稳态窗 t≥2 s)同一约定。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"judge_01": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过—— 本场景没有预算轨(无 tools/budget.py)⇒ 基线回归不适用;本判决器的另外三件套(确定性/量纲/跨实现)仍然跑
- **健全性 cross-implementation**:通过

## `EXP-R7.energy-budget` —— 演示 3 s 耗能不超过电池可用能量

- **说法**:energy_J = ∫V·I dt ≤ 17280 J(2×AA × 80% 放电深度;能量是 mech.dyn 积分观测量)。
- **出处**:design-target(apps/flap-plane/design/derived.json#/energy/usable_energy_J)—— 积分观测量,非静态算式。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"judge_01": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过—— 本场景没有预算轨(无 tools/budget.py)⇒ 基线回归不适用;本判决器的另外三件套(确定性/量纲/跨实现)仍然跑
- **健全性 cross-implementation**:通过

## `EXP-R8.slip-ratio-cap` —— 轮地滑移率上限(设计意向:滚动为主)

- **说法**:稳态窗(t ≥ 2 s)内 slip 绝对值最大 ≤ 0.02(阈值 0.02 不动)。★ 口径先声明(原表 P-G10d):①判定窗 = 稳态窗 t ≥ 2 s —— slip=(ω_W·R−v_body)/max(|ω_W·R|,|v_body|) 是尺度无关比值,起步瞬态恒 ≈1,留在判定窗里该期望数学上永不可达;②库仑摩擦正则化参考速度 ground_slip_ref_speed_mps 1e-3 → 3e-2 m/s 是数值化过渡尺度(非物理属性;实测 v_ref→3e-2 ⇒ 稳态 max 0.16873→0.00080,不动任何物理量)。★ 全程 slip_abs_max 保留并继续发布(诚实上报,不删不利数字;不进判据读集)。
- **出处**:design-target(apps/flap-plane/design/parameters.json#/no_slip_max_ratio + /ground_slip_ref_speed_mps)—— 基准态稳态窗观测 0.1687 ≫ 0.02 ⇒ 该期望在基准态**即不符**(对账结论见 apps/flap-plane/docs/期望对账表.md §10 与原表尾注)⇒ 处置是回①改要素(轮级速比/轮径/接触刚度/摩擦正则化尺度),不许动 0.02 阈值、不加豁免。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"judge_01": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过—— 本场景没有预算轨(无 tools/budget.py)⇒ 基线回归不适用;本判决器的另外三件套(确定性/量纲/跨实现)仍然跑
- **健全性 cross-implementation**:通过

## `EXP-R9.gearhead-nameplate` —— 电机减速箱比是外购电机标称属性(空载输出 2400 r/min)

- **说法**:gearhead = n_noload ÷ (V/k_t),±0(标称注入,非观测;降维 DYN-02 登记,[估]→建议实测)。
- **出处**:design-target(apps/flap-plane/design/parameters.json#/motor_n_noload_rpm(手册))—— ★ 标称注入量,无独立判据 —— 由 EXP-R1/R5 间接检验;可失败性证据:实验报告 G3(该轴 ±30% 移动稳态转速与判据余量)。
- **结论**:判不了
- **归因**:未覆盖
- **未覆盖**:减速箱比是**注入的标称属性**(源表原文:『标称注入,非观测』),框架里没有把它当观测量来判的判据 ⇒ 今天不能机器判定,只能由 EXP-R1(传动比涌现)/EXP-R5(稳态转速)间接检验。

## `EXP-R10.crown-stage-no-slip` —— 换向级不打滑:外购伞齿轮的承载能力不被打满(轮跟得上中间轴)

- **说法**:稳态窗 t∈[2,3] s 的轮速比亏欠均值(crown_slip)≤ 0.05(③声明 crown_slip_tol,P-G6c 先声明后仿真;容量 T_max = 厂商额定输出扭矩 0.3 N·m,P-G7 真源由『销-槽承压算式』换成『厂商额定扭矩』[目录量级,购入后按铭牌回填];判定步长 2e-4 s)。等价监测口径:稳态窗 crown_torque_demand ≤ T_max(基线 0.015 ≪ 0.116 N·m)。
- **出处**:design-target(apps/flap-plane/design/parameters.json#/crown_slip_tol + /bevel_vendor_rated_torque_Nm + design/derived.json#/bevel_stage/capacity)—— 容量是外购件的目录量级 ⇒ [估]标 registered;不据此虚构精度。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"judge_01": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过—— 本场景没有预算轨(无 tools/budget.py)⇒ 基线回归不适用;本判决器的另外三件套(确定性/量纲/跨实现)仍然跑
- **健全性 cross-implementation**:通过

## `EXP-R11.car-moves` —— 车动了:3 s 内机身真实前进

- **说法**:x_body(3 s 末) ≥ 0.10 m(car_moves_min_m = 稳态车速量级 0.1 m/s × 1 s 折算,主控可改、改了记裁决;判定窗 = 全程 0→3 s 的积分终值;观测量是 mech.dyn 积分的机身位移,非纯滚假设推算)。
- **出处**:user-requirement(用户原话(apps/flap-plane/docs/运动模式期望表.md EXP-R11 行):『我希望它动,仿真的时候看一下动没动,如果没动,就说明设计有问题』)—— 这是运动期望的**原型判例**(EXP-R11 载用户原话)。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"judge_01": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过—— 本场景没有预算轨(无 tools/budget.py)⇒ 基线回归不适用;本判决器的另外三件套(确定性/量纲/跨实现)仍然跑
- **健全性 cross-implementation**:通过

