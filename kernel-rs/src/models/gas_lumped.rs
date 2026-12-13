//! **0-D 集总气路**(`gas.lumped_flow@1.0`)—— 物理模型库 · fluid 域的**第一条真流体原语**。
//!
//! ★ **为什么是这个形态**:框架里**没有"场"**(`docs/design/goal-ledger-3.md` L-1)⇒ 流体只有两种形态:
//!   **① 0-D 集总**(流体 = 状态量 + 阻力关系,逐帧积分)· **② 离散化**(格子 = 成员)。
//!   本文件是 **①**:一个**集总控制体**(腔) + 两个**节流孔口**(进/出)+ 理想气体状态方程。
//!   离散化的约定见 [`docs/adr/0056-fluid-discretization.md`](../../../../docs/adr/0056-fluid-discretization.md)。
//!
//! ★ **本条目在 catalog 里的位置**:今天是 `models/catalog.json` 的 fluid 域 4 条**全是 `conf.*` 反例**
//!   (`conf.fan_curve` / `conf.channel` / `conf.air_flow` / `conf.fan_force`)⇒ **真流体物理 0 条**。
//!   本文件把 fluid 域的第一条**真流体**条目补上(`kind=primitive` · `tier=T2` · `domain=fluid` · `scope=pair`)。
//!
//! ## 1 · 状态量(逐字口径;pair 作用域)
//!
//! 作用域取 **pair**:气路是**两个节点之间的一条关系**(气源/储气腔 ↔ 管路),框架的 pair 作用域正是
//! "两个成员 + 一条关系" ⇒ 状态挂在对上,行为也挂在对上。**全部量都是 pair 级** ⇒ 没有"两片读槽",
//! 也没有跨成员的写冲突。
//!
//! | 量 | 单位 | 角色 | 含义 |
//! |---|---|---|---|
//! | `p_tank` | Pa | **派生输出** | 储气压力(腔侧绝对压力)= `m_gas·R·T/V` |
//! | `p_line` | Pa | **积分状态** | 管路压力(管路侧绝对压力)= `m_line·R·T/V_line` |
//! | `v_tank` | m³ | **输入参数** | 腔体积(几何容积) |
//! | `v_line` | m³ | **输入参数** | 管路内容积 |
//! | `temp` | K | **输入参数** | 温度(**等温**假设 ⇒ 本条目内不变) |
//! | `v_gas` | m³ | **积分状态** | 腔内气体的**标准体积**(标准状态 `p_ref`/`t_ref`)——**流量积分回体积** |
//! | `m_gas` | kg | **派生输出** | 腔内气体质量 = `p_ref·v_gas/(R·T_ref)` |
//! | `m_line` | kg | **积分状态** | 管路内气体质量 |
//! | `p_tank_lag` / `p_line_lag` | Pa | **滞后寄存器** | 上一帧的 `p_tank` / `p_line`(**一步延迟**,见 §3) |
//!
//! ★ **`v_tank`/`v_line`/`temp` 为什么是参数而不是状态**:**写者唯一**(L-5)。若本行为去写 `v_tank`,
//!   活塞行程这类行为就再也写不了它 ⇒ 本条目**只读不写**这三个量(几何容积与热态由空间定义声明),
//!   驱动它们的别的行为可以安全地写 ⇒ 写者唯一不冲突。**积分状态**只有 `v_gas` 与 `m_line` 两个,
//!   其余全是"由积分状态导出"的量。
//!
//! ## 2 · 律(唯一的新内容):**可压缩孔口流量**(节流/管路流量律)
//!
//! 上游 `(p₁,T₁)`、下游 `p₂`、孔口面积 `A`、流量系数 `C_d`、比热比 `γ`、比气体常数 `R`:
//!
//! ```text
//! r ≡ p₂/p₁ ,   r_crit ≡ (2/(γ+1))^(γ/(γ−1))            —— 临界压力比(声速)
//! 未阻塞(r > r_crit):  ṁ = C_d·A·p₁·√[ (2γ/(R·T₁·(γ−1)))·( r^(2/γ) − r^((γ+1)/γ) ) ]
//! 阻塞  (r ≤ r_crit):  ṁ = C_d·A·p₁·√(γ/(R·T₁))·(2/(γ+1))^((γ+1)/(2(γ−1)))
//! p₁ ≤ p₂ ⇒ ṁ = 0(止回语义:本原语不倒流)
//! ```
//!
//! ★ **式形与出处(诚实)**:
//!   * 上面两式是**薄板孔口(vena contracta)**的经典形式:未阻塞支路由**能量方程**
//!     `v_c = √(2·c_p·(T₁−T_c))`、`T_c = T₁·r^((γ−1)/γ)`、`ρ_c = p₂/(R·T_c)` 推出;
//!     阻塞支路由**声速状态** `p* = p₁·(2/(γ+1))^(γ/(γ−1))`、`T* = T₁·2/(γ+1)`、`a* = √(γRT*)` 推出。
//!     ★ 这两条**推导路线与实现路线不同** ⇒ 单元测试里逐位对拍(**闭式对拍**,不是自己跟自己比)。
//!   * **式号未核**:压缩性孔口的标准式形见 **ISO 5167-2:2021**(气体孔板)与 **AGA Report No. 3**;
//!     本仓库**没有这两份标准的可核对副本** ⇒ 本条目**不引用其表号/系数**,只声明"式形"出处。
//!   * **`C_d` 的取值**:本条目**不内置** `C_d`(由空间定义给出)。工程常用值(锐边薄板孔口 ≈ 0.61~0.62、
//!     球形孔 ≈ 0.95)属**手册级经验值**,各家手册口径不同 ⇒ **本仓库不引厂商手册数字作权威行**
//!     (见 [`tools/validate/benchmark_gas.py`](../../../../tools/validate/benchmark_gas.py) 的诚实声明)。
//!   * **本条目给的是"孔口型节流件"**,不是"喷管型"(两者在 `r` 偏离 1 时的流量差 ~1.6 倍)。
//!
//! ★ **小压降极限 ⇒ 回到经典不可压孔口律**(单元测试对拍):
//!   `r → 1` 时 `ṁ → C_d·A·√(2·Δp·ρ₁)`,即 `Q = C_d·A·√(2·Δp/ρ)`(ρ₁ = p₁/(RT₁))。
//!
//! ★ **质量守恒 + 流量积分回体积**(逐帧):
//! ```text
//! Q_std ≡ ṁ·R·T_ref/p_ref                —— 标准体积流量(m³/s)
//! v_gas ← v_gas + (Q_in_std − Q_out_std)·dt     ← **流量积分回体积**
//! m_gas  = p_ref·v_gas/(R·T_ref)                 ← 质量账(由体积账换算)
//! p_tank = m_gas·R·T/v_tank                     —— 理想气体(等温)
//! ṁ_drain = p_line·q_demand/(R·T)               —— 管路远端负载(按管路压力折算)
//! m_line ← m_line + (ṁ_out − ṁ_drain)·dt ;  p_line = m_line·R·T/v_line
//! ```
//! ⇒ **守恒自检**:稳态时 `ṁ_in = ṁ_out`(腔的质量账闭合)⇒ `v_gas` 不变(腔的体积不变)——
//!   这正是 benchmark 的守恒行。★ **管路必须有负载**(`q_demand`):没有耗气方的封闭管路
//!   只会一直均压(那是气球,不是气路)⇒ 见 [`GasLumpedInputs::q_demand`] 的说明。
//!
//! ## 3 · 一步延迟纪律(MODEL.md §0 C6)
//!
//! 孔口流量用**上一帧**的 `p_tank` / `p_line`(`p_tank_lag` / `p_line_lag` 是本行为自己写的滞后寄存器):
//! 先读旧值算流量,再把本帧算出的压力写进滞后寄存器。依赖图上"读旧压力 → 写新压力"**不构成环**。
//!
//! ★ **为什么写成两个显式的滞后寄存器**(而不是直接读 `p_tank`/`p_line`):
//!   框架里"读自己写的槽"读到的**就是上一帧的值** ⇒ 两者**数值相同**;
//!   写成显式寄存器,是把"**这一步的流量用的是上一帧的压力**"这件事**写进状态**,
//!   而不是靠约定(与 `heat.from_power` 的 `temp_lag`、`gear_mesh` 的 `theta_used` 同款)。
//! ★ **代价(诚实)**:流量对压力**落后一帧** ⇒ 数值滞后 + 数值扩散(见 ADR-0056 的后果段);
//!   显式积分的稳定条件是 `dt·|∂ṁ/∂p| < 2`(本算例 `dt = 5 ms`、`∂ṁ/∂p ≈ 5.7 /s` ⇒ 余量三个数量级)。
//! ★ **这条纪律的边界(ADR-0056 §4)**:凡是把 `p_tank`/`p_line` 反馈进气源压力的回路,
//!   **必须整体放进同一个行为里**(像 [`heat_from_power.rs`](./heat_from_power.rs) 那样);
//!   跨行为闭环会成 `DEPENDENCY_CYCLE`,而**滞后寄存器消除不了它**
//!   (依赖图上"A 被 B 读"与"B 被 A 读"两条边同时存在,读旧值不改变图)⇒ 只能折进一个行为。
//!
//! ## 4 · 显式不支持(不做 ⇒ 显式登记)
//!
//! * **冲击/激波**:`r` 低于 ≈ 0.30 时空气的激波开始影响孔口流场 ⇒ 等熵律失效;
//!   本条目在该窗口外**照给数但置 `model_valid = 0`**(消费方必须自己看这个标志)。
//! * **两相/冷凝/汽化**:本条目是**单相气体**(理想气体 + 等熵膨胀)⇒ 露点以下不成立。
//! * **湍流/摩擦损失**:管路阻力只由**孔口**承担;长管路的沿程损失(摩擦因子)**不在本条目内**。
//! * **可压缩激波管/喷管型节流件**:见 §2 的口径说明。
//! * **传热**:等温 ⇒ 腔内不做能量平衡(不做 `heat.from_power` 那类耦合)。
//! * **气源/管路远端负载**:管路远端只给一个**等效体积流量负载** `q_demand`(管路压力下)
//!   ⇒ 负载的**节流特性/压力依赖/脉动**未覆盖(本条目给的是常数体积流量)。
//!
//! ## 5 · 量纲口径(与 `kernel-rs/src/units.rs` 一致)
//!
//! 全部量纲都能被 `units.rs` 的词表解析:`Pa`(kg/(m·s⁻²))· `m³` · `m²` · `K` · `kg` · `kg/s` · `m³/s` ·
//! `J/(kg·K)` · `1`。★ **框架词表里没有"弧度(rad)";`Hz` 虽在词表内但本条目用不到**
//!   ⇒ **本条目的量纲里既没有弧度也没有频率**(单元测试逐条核对)。
//!
//! ## 6 · 接线(需要 lead 落的行;本文件不改共享文件)
//!
//! ```text
//! // kernel-rs/src/models/mod.rs: pub mod gas_lumped;      ← 本次已加(唯一一行)
//! // kernel-rs/src/fixtures.rs make_registry() 的 entries 表追加:
//! ("gas.lumped_flow", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::gas_lumped::simspace_fx_gas_lumped_flow),
//! // models/catalog.json 追加一条(domain=fluid · kind=primitive · tier=T2 · scope=pair)
//! ```
//!
//! 空间:`apps/laser-engraver/space/gas-lumped-path.json`(成员 `tank` / `line`,一个 pair `gas_pair`)
//! —— **该空间文件由 lead 落**(本文件的写作用域不含 `apps/`);本文件内的单元测试**自带一份内嵌的
//! 等价空间定义**(JSON 字符串),可独立真装载真跑。

use std::ffi::CString;

use crate::ext::{self, ExtView, SimspaceCallCtx, SimspaceOutcome};
use crate::json::{self, Json};
use crate::jobj;

// ---------------------------------------------------------------------------
// 纯物理(无 ABI;Python 镜像 tools/validate/benchmark_gas.py 逐式对应)
// ---------------------------------------------------------------------------

/// 模型条目身份(模型库 catalog 用;kind=primitive · tier=T2 · domain=fluid · scope=pair)。
pub const MODEL_ID: &str = "gas.lumped_flow";
pub const MODEL_VERSION: &str = "1.0";

/// **摩尔气体常数** `R_u = 8.31446261815324 J/(mol·K)`。
///
/// ★ 出处:**SI 2019 定义值**(由玻尔兹曼常量与阿伏伽德罗常量的定义值算出)⇒ **精确**;
///   CODATA/NIST 给出同值。**这是本模块的常量守卫**(benchmark 里有一行专门盯它)。
pub const R_UNIVERSAL: f64 = 8.31446261815324;

/// **干空气比气体常数** `R = 287.058 J/(kg·K)`。
///
/// ★ 出处:**ISO 2533:1975 Standard Atmosphere** 表(反推):
///   `101325/(1.2250×288.15) = 287.0529`(0 m 行)· `22632.06/(0.36391×216.65) = 287.0592`(11 000 m 行)
///   ⇒ 表内两行一致到 2.2e-5 ⇒ 取 **287.058**(表本身的取整级 ±0.005)。
///   ★ 换算到摩尔基:`M = R_u/R = 28.9644 g/mol`(NIST 的干空气摩尔质量 28.9655 g/mol 落在同一取整级)。
pub const R_AIR: f64 = 287.058;

/// **干空气比热比** `γ = 1.400`。
///
/// ★ 出处:**NIST Chemistry WebBook** 的气相热力学数据(N₂ `Cp°(298.15 K) = 29.124`、O₂ `29.376`、
///   Ar `20.786`、CO₂ `37.135 J/(mol·K)`)+ **CODATA** `R_u`,按干空气摩尔组成
///   (78.08 / 20.95 / 0.93 / 0.04 %)混合 ⇒ `C_p,mix = 29.1025 J/(mol·K)` ⇒ `γ = 1.39996`
///   ⇒ 本常量与 NIST 口径一致到 **2.5e-5**(单元测试与 benchmark 各有一行盯它)。
pub const GAMMA_AIR: f64 = 1.400;

/// **孔口律的等熵有效窗口下限**(压比 `r = p₂/p₁`)。
///
/// ★ 出处(诚实):空气在孔口内的压比低于 ≈ 0.30 时,**激波**开始改变流场 ⇒ 等熵膨胀律失效。
///   这个门槛是**工程量级判断**,**没有可引的标准表号** ⇒ 标 *derived · 出处待核*。
///   本条目在该窗口外**照给数**,但把 `model_valid` 置 0 ⇒ 消费方必须自己看标志。
pub const ORIFICE_MIN_VALID_RATIO: f64 = 0.30;

/// **孔口流动的流态**。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FlowRegime {
    /// 无流动(上游压力 ≤ 下游压力 ⇒ 止回)。
    NoFlow,
    /// 亚声速(未阻塞)。
    Subsonic,
    /// 阻塞(声速;流量与下游压力无关)。
    Choked,
}

impl FlowRegime {
    /// 数值编码(写进状态的标志位:0 = 无流动 · 1 = 亚声速 · 2 = 阻塞)。
    pub fn code(self) -> f64 {
        match self {
            FlowRegime::NoFlow => 0.0,
            FlowRegime::Subsonic => 1.0,
            FlowRegime::Choked => 2.0,
        }
    }
}

/// **孔口流量的一次求解结果**(全部 SI)。
#[derive(Debug, Clone, Copy)]
pub struct OrificeFlow {
    /// 质量流量(kg/s;**恒为非负**,正 = 从上游流向下游)。
    pub mass_flow: f64,
    /// 流态。
    pub regime: FlowRegime,
    /// 压比 `r = p_down/p_up`。
    pub pressure_ratio: f64,
    /// 临界压力比 `r_crit`。
    pub critical_ratio: f64,
    /// 是否落在等熵有效窗口内(`r ≥ ORIFICE_MIN_VALID_RATIO`)。
    pub within_validity: bool,
}

/// **临界压力比** `r_crit = (2/(γ+1))^(γ/(γ−1))`。
///
/// ★ 出处:等熵流的声速条件(`M = 1`)⇒ **闭式**;基准值(γ = 1.4)为 **0.52828**。
///   单元测试里另有一条**独立的数值路线**(两条流量式在 `r_crit` 处必须相等)互证。
pub fn critical_pressure_ratio(gamma: f64) -> Result<f64, String> {
    if !gamma.is_finite() || !(gamma > 1.0) {
        return Err("比热比 γ 必须 > 1(γ = 1 ⇒ 等温,无压力比临界点)".to_string());
    }
    let ratio = 2.0 / (gamma + 1.0);
    let value = ratio.powf(gamma / (gamma - 1.0));
    if !value.is_finite() {
        return Err("临界压力比不是有限数".to_string());
    }
    Ok(value)
}

/// **孔口质量流量**(可压缩;未阻塞/阻塞两支;上游压力 ≤ 下游 ⇒ 止回)。
///
/// * `p_up` / `p_down` —— 上游 / 下游**绝对**压力(Pa);
/// * `temp_k` —— 上游温度(K);
/// * `area` —— 孔口面积(m²);
/// * `cd` —— 流量系数(无量纲;必须在 (0, 1]);
/// * `gamma` —— 比热比(> 1);`r_spec` —— 比气体常数(J/(kg·K))。
///
/// ★ **退化/非物理输入一律 `Err`(不编数)**:面积 ≤ 0、`C_d` ∉ (0,1]、`γ` ≤ 1、`R` ≤ 0、`T` ≤ 0、非有限数。
pub fn orifice_mass_flow(
    p_up: f64,
    p_down: f64,
    temp_k: f64,
    area: f64,
    cd: f64,
    gamma: f64,
    r_spec: f64,
) -> Result<OrificeFlow, String> {
    if !p_up.is_finite() || !p_down.is_finite() {
        return Err("孔口上下游压力必须是有限数".to_string());
    }
    if !temp_k.is_finite() || !(temp_k > 0.0) {
        return Err("上游温度必须为正且有限".to_string());
    }
    if !area.is_finite() || !(area > 0.0) {
        return Err("孔口面积必须为正且有限".to_string());
    }
    if !cd.is_finite() || !(cd > 0.0) || cd > 1.0 {
        return Err("流量系数 C_d 必须落在 (0, 1]".to_string());
    }
    if !r_spec.is_finite() || !(r_spec > 0.0) {
        return Err("比气体常数必须为正且有限".to_string());
    }
    let r_crit = critical_pressure_ratio(gamma)?;
    if p_up <= 0.0 {
        return Err("上游绝对压力必须为正".to_string());
    }
    let ratio = p_down / p_up;
    let within_validity = ratio >= ORIFICE_MIN_VALID_RATIO;
    if p_up <= p_down {
        return Ok(OrificeFlow {
            mass_flow: 0.0,
            regime: FlowRegime::NoFlow,
            pressure_ratio: ratio,
            critical_ratio: r_crit,
            within_validity: true,
        });
    }
    let mass_flow = if ratio > r_crit {
        // 未阻塞:薄板孔口的经典式(推导见模块头 §2)。
        let bracket = ratio.powf(2.0 / gamma) - ratio.powf((gamma + 1.0) / gamma);
        let factor = (2.0 * gamma / (r_spec * temp_k * (gamma - 1.0))) * bracket;
        cd * area * p_up * factor.sqrt()
    } else {
        // 阻塞:声速状态的质量通量(推导见模块头 §2)。
        let factor = (2.0 / (gamma + 1.0)).powf((gamma + 1.0) / (2.0 * (gamma - 1.0)));
        cd * area * p_up * (gamma / (r_spec * temp_k)).sqrt() * factor
    };
    if !mass_flow.is_finite() {
        return Err("孔口质量流量不是有限数(数值不可判)".to_string());
    }
    Ok(OrificeFlow {
        mass_flow: mass_flow.max(0.0),
        regime: if ratio > r_crit {
            FlowRegime::Subsonic
        } else {
            FlowRegime::Choked
        },
        pressure_ratio: ratio,
        critical_ratio: r_crit,
        within_validity,
    })
}

/// **理想气体压力** `p = m·R·T/V`(Pa)。
pub fn ideal_gas_pressure(
    mass_kg: f64,
    volume: f64,
    temp_k: f64,
    r_spec: f64,
) -> Result<f64, String> {
    if !mass_kg.is_finite() || mass_kg < 0.0 {
        return Err("质量必须非负且有限".to_string());
    }
    if !volume.is_finite() || !(volume > 0.0) {
        return Err("体积必须为正且有限".to_string());
    }
    if !temp_k.is_finite() || !(temp_k > 0.0) {
        return Err("温度必须为正且有限".to_string());
    }
    if !r_spec.is_finite() || !(r_spec > 0.0) {
        return Err("比气体常数必须为正且有限".to_string());
    }
    let pressure = mass_kg * r_spec * temp_k / volume;
    if !pressure.is_finite() {
        return Err("理想气体压力不是有限数".to_string());
    }
    Ok(pressure)
}

/// **理想气体密度** `ρ = p/(R·T)`(kg/m³)。
pub fn ideal_gas_density(pressure: f64, temp_k: f64, r_spec: f64) -> Result<f64, String> {
    if !pressure.is_finite() || pressure < 0.0 {
        return Err("压力必须非负且有限".to_string());
    }
    if !temp_k.is_finite() || !(temp_k > 0.0) {
        return Err("温度必须为正且有限".to_string());
    }
    if !r_spec.is_finite() || !(r_spec > 0.0) {
        return Err("比气体常数必须为正且有限".to_string());
    }
    let density = pressure / (r_spec * temp_k);
    if !density.is_finite() {
        return Err("理想气体密度不是有限数".to_string());
    }
    Ok(density)
}

/// **标准体积** `V_std = m·R·T_ref/p_ref`(m³;标准状态由 `p_ref`/`T_ref` 显式给出)。
pub fn standard_volume(
    mass_kg: f64,
    r_spec: f64,
    t_ref: f64,
    p_ref: f64,
) -> Result<f64, String> {
    if !mass_kg.is_finite() || mass_kg < 0.0 {
        return Err("质量必须非负且有限".to_string());
    }
    if !r_spec.is_finite() || !(r_spec > 0.0) {
        return Err("比气体常数必须为正且有限".to_string());
    }
    if !t_ref.is_finite() || !(t_ref > 0.0) {
        return Err("标准温度必须为正且有限".to_string());
    }
    if !p_ref.is_finite() || !(p_ref > 0.0) {
        return Err("标准压力必须为正且有限".to_string());
    }
    let volume = mass_kg * r_spec * t_ref / p_ref;
    if !volume.is_finite() {
        return Err("标准体积不是有限数".to_string());
    }
    Ok(volume)
}

/// **0-D 集总气路的一步输入**(全部 SI;除 `v_gas`/`m_line` 外都不是状态量)。
#[derive(Debug, Clone, Copy)]
pub struct GasLumpedInputs {
    /// 气源压力(绝对,Pa)。
    pub p_supply: f64,
    /// 腔体积(m³)。
    pub v_tank: f64,
    /// 管路内容积(m³)。
    pub v_line: f64,
    /// 温度(K;等温 ⇒ 本条目内不变)。
    pub temp_k: f64,
    /// 进孔口面积(m²)。
    pub a_in: f64,
    /// 进孔口流量系数(无量纲)。
    pub cd_in: f64,
    /// 出孔口面积(m²)。
    pub a_out: f64,
    /// 出孔口流量系数(无量纲)。
    pub cd_out: f64,
    /// 比热比(无量纲)。
    pub gamma: f64,
    /// 比气体常数(J/(kg·K))。
    pub r_spec: f64,
    /// 标准压力(Pa;标准体积的参考压力)。
    pub p_ref: f64,
    /// 标准温度(K;标准体积的参考温度)。
    pub t_ref: f64,
    /// **管路远端负载**:在**管路压力下**消耗的体积流量(m³/s)。
    ///
    /// ★ 为什么必须有它:管路若是一个**封闭**的 lumped 体积,长期行为是"全系统均压"
    ///   (没有耗气方 ⇒ 气源一直往管路里灌)⇒ 那不是气路,是气球。
    ///   有了负载才有**稳态**:稳态时 `ṁ_out = 负载`,而腔侧 `ṁ_in = ṁ_out`
    ///   ⇒ **流入 = 流出 ⇒ 腔的体积不变**(这正是守恒自检要验的那件事)。
    /// ★ 口径:负载按**管路压力下的体积流量**给(气动元件的耗气量通常这样标)。
    pub q_demand: f64,
}

/// **推进一步所需的携带状态**(全部 SI;pair 级)。
///
/// ★ 节点在空间里的**完整**状态 = 本结构 + 上一步输出的 `p_tank`/`p_line`
///   (那两个是**输出**,不是推进下一步所必需的输入)。
#[derive(Debug, Clone, Copy)]
pub struct GasLumpedState {
    /// 腔内气体的标准体积(m³;**积分状态**)。
    pub v_gas: f64,
    /// 管路内气体质量(kg;**积分状态**)。
    pub m_line: f64,
    /// **滞后寄存器**:上一帧的 `p_tank`(Pa)—— 孔口流量用它算(一步延迟)。
    pub p_tank_lag: f64,
    /// **滞后寄存器**:上一帧的 `p_line`(Pa)—— 孔口流量与负载折算用它算(一步延迟)。
    pub p_line_lag: f64,
}

/// **一步积分的结果**(全部 SI)。
#[derive(Debug, Clone, Copy)]
pub struct GasLumpedStep {
    /// 进孔口质量流量(kg/s;正 = 气源 → 腔)。
    pub flow_in: f64,
    /// 出孔口质量流量(kg/s;正 = 腔 → 管路)。
    pub flow_out: f64,
    /// 进孔口标准体积流量(m³/s @ 标准状态)。
    pub flow_in_std: f64,
    /// 出孔口标准体积流量(m³/s @ 标准状态)。
    pub flow_out_std: f64,
    /// 管路远端负载消耗的质量流量(kg/s)。
    pub flow_drain: f64,
    /// 进孔口流态编码。
    pub regime_in: FlowRegime,
    /// 出孔口流态编码。
    pub regime_out: FlowRegime,
    /// 两孔口是否都落在等熵有效窗口内(1 = 是 · 0 = 否)。
    pub model_valid: bool,
    /// 步后的储气压力(Pa)。
    pub p_tank: f64,
    /// 步后的管路压力(Pa)。
    pub p_line: f64,
    /// 步后的腔内气体标准体积(m³)。
    pub v_gas: f64,
    /// 步后的腔内气体质量(kg)。
    pub m_gas: f64,
    /// 步后的管路内气体质量(kg)。
    pub m_line: f64,
    /// **质量账的闭合残差**(kg):`Σ(ṁ_in − ṁ_out)·dt − Δm_gas`。
    /// 恒为 0(浮点意义下)⇒ 这是**记账自检**,不是权威对拍。
    pub mass_closure_residual: f64,
}

/// **0-D 集总气路走一步**(T2 逐帧积分)。
///
/// ★ **一步延迟**:孔口流量用**滞后寄存器**里的压力(`p_tank_lag` / `p_line_lag`),
///   不是本帧刚写出的压力 ⇒ 反馈圈天然不成环(见模块头 §3)。
/// ★ **流量积分回体积**:`v_gas` 是积分量,积分的是**标准体积流量**;
///   `m_gas` 由 `v_gas` 换算 ⇒ 体积账与质量账是同一条账的两种刻度。
pub fn integrate_gas_step(
    state: &GasLumpedState,
    inputs: &GasLumpedInputs,
    dt_s: f64,
) -> Result<GasLumpedStep, String> {
    if !dt_s.is_finite() || dt_s < 0.0 {
        return Err("步长必须非负且有限".to_string());
    }
    if !state.v_gas.is_finite() || state.v_gas < 0.0 {
        return Err("腔内气体的标准体积必须非负且有限".to_string());
    }
    if !state.m_line.is_finite() || state.m_line < 0.0 {
        return Err("管路内气体质量必须非负且有限".to_string());
    }
    if !state.p_tank_lag.is_finite() || !state.p_line_lag.is_finite() {
        return Err("滞后寄存器的压力必须是有限数".to_string());
    }
    // ① 一步延迟:用上一帧的压力算流量
    let p_tank_used = state.p_tank_lag;
    let p_line_used = state.p_line_lag;
    // ② 进孔口(气源 → 腔)
    let inlet = orifice_mass_flow(
        inputs.p_supply,
        p_tank_used,
        inputs.temp_k,
        inputs.a_in,
        inputs.cd_in,
        inputs.gamma,
        inputs.r_spec,
    )?;
    // ③ 出孔口(腔 → 管路)
    let outlet = orifice_mass_flow(
        p_tank_used,
        p_line_used,
        inputs.temp_k,
        inputs.a_out,
        inputs.cd_out,
        inputs.gamma,
        inputs.r_spec,
    )?;
    // ④ 标准体积流量(m³/s @ 标准状态)
    let std_factor = inputs.r_spec * inputs.t_ref / inputs.p_ref;
    let flow_in_std = inlet.mass_flow * std_factor;
    let flow_out_std = outlet.mass_flow * std_factor;
    // ④' 管路远端负载消耗的质量流量(按**管路压力**下的体积流量折算)
    let flow_drain = p_line_used * inputs.q_demand / (inputs.r_spec * inputs.temp_k);
    // ⑤ **流量积分回体积**
    let v_gas = state.v_gas + (flow_in_std - flow_out_std) * dt_s;
    if !v_gas.is_finite() || v_gas < 0.0 {
        return Err("积分后的标准体积不是非负有限数(质量被抽空或数值发散)".to_string());
    }
    // ⑥ 质量账(由体积账换算)
    let m_gas = inputs.p_ref * v_gas / (inputs.r_spec * inputs.t_ref);
    // ⑦ 理想气体(等温):腔与管路的压力
    let p_tank = ideal_gas_pressure(m_gas, inputs.v_tank, inputs.temp_k, inputs.r_spec)?;
    let m_line = state.m_line + (outlet.mass_flow - flow_drain) * dt_s;
    if !m_line.is_finite() || m_line < 0.0 {
        return Err("积分后的管路质量不是非负有限数(负载抽空或数值发散)".to_string());
    }
    let p_line = ideal_gas_pressure(m_line, inputs.v_line, inputs.temp_k, inputs.r_spec)?;
    // ⑧ 记账闭合残差(自检)
    let mass_closure_residual = (inlet.mass_flow - outlet.mass_flow) * dt_s
        - (m_gas - inputs.p_ref * state.v_gas / (inputs.r_spec * inputs.t_ref));
    Ok(GasLumpedStep {
        flow_in: inlet.mass_flow,
        flow_out: outlet.mass_flow,
        flow_in_std,
        flow_out_std,
        flow_drain,
        regime_in: inlet.regime,
        regime_out: outlet.regime,
        model_valid: inlet.within_validity && outlet.within_validity,
        p_tank,
        p_line,
        v_gas,
        m_gas,
        m_line,
        mass_closure_residual,
    })
}

// ---------------------------------------------------------------------------
// 扩展面(gas.lumped_flow@1.0 —— pair 作用域:0-D 集总气路)
// ---------------------------------------------------------------------------

fn set_result(outcome: &mut SimspaceOutcome, value: &Json) {
    let text = json::to_string(value);
    let leaked = CString::new(text).unwrap_or_default();
    outcome.result_json = leaked.into_raw();
}

fn set_message(outcome: &mut SimspaceOutcome, text: &str) {
    let leaked = CString::new(text).unwrap_or_default();
    outcome.message = leaked.into_raw();
}

/// `gas.lumped_flow@1.0` —— **pair 作用域**:0-D 集总气路(进/出孔口 + 质量守恒 + 一步延迟)。
///
/// * **读集(pair)**:`p_supply` `v_tank` `v_line` `temp` `a_in` `cd_in` `a_out` `cd_out`
///   `gamma` `r_spec` `p_ref` `t_ref` `q_demand` `v_gas` `m_line` `p_tank_lag` `p_line_lag`;
/// * **写集(pair)**:`p_tank` `p_line` `m_gas` `v_gas` `m_line` `p_tank_lag` `p_line_lag`
///   `flow_in` `flow_out` `flow_in_std` `flow_out_std` `flow_drain`
///   `regime_in` `regime_out` `model_valid`;
/// * **一步延迟**:流量用 `p_tank_lag`/`p_line_lag` 的**旧值**算;算完把本帧的压力写进滞后寄存器。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_gas_lumped_flow(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let read = |name: &str| -> Result<usize, i32> {
        view.find_read(name).ok_or(ext::SIMSPACE_ERR_UNDECLARED_READ)
    };
    let write = |name: &str| -> Result<usize, i32> {
        view.find_write(name).ok_or(ext::SIMSPACE_ERR_UNDECLARED_WRITE)
    };
    let slots: Vec<(&str, usize)> = match [
        "p_supply",
        "v_tank",
        "v_line",
        "temp",
        "a_in",
        "cd_in",
        "a_out",
        "cd_out",
        "gamma",
        "r_spec",
        "p_ref",
        "t_ref",
        "q_demand",
        "v_gas",
        "m_line",
        "p_tank_lag",
        "p_line_lag",
    ]
    .iter()
    .map(|name| read(name).map(|slot| (*name, slot)))
    .collect::<Result<Vec<_>, i32>>()
    {
        Ok(slots) => slots,
        Err(code) => return code,
    };
    let write_slots: Vec<(&str, usize)> = match [
        "p_tank",
        "p_line",
        "m_gas",
        "v_gas",
        "m_line",
        "p_tank_lag",
        "p_line_lag",
        "flow_in",
        "flow_out",
        "flow_in_std",
        "flow_out_std",
        "flow_drain",
        "regime_in",
        "regime_out",
        "model_valid",
    ]
    .iter()
    .map(|name| write(name).map(|slot| (*name, slot)))
    .collect::<Result<Vec<_>, i32>>()
    {
        Ok(slots) => slots,
        Err(code) => return code,
    };
    let find = |table: &Vec<(&str, usize)>, name: &str| -> usize {
        table.iter().find(|(key, _)| *key == name).map(|(_, slot)| *slot).unwrap_or(0)
    };
    let r_supply = find(&slots, "p_supply");
    let r_v_tank = find(&slots, "v_tank");
    let r_v_line = find(&slots, "v_line");
    let r_temp = find(&slots, "temp");
    let r_a_in = find(&slots, "a_in");
    let r_cd_in = find(&slots, "cd_in");
    let r_a_out = find(&slots, "a_out");
    let r_cd_out = find(&slots, "cd_out");
    let r_gamma = find(&slots, "gamma");
    let r_r_spec = find(&slots, "r_spec");
    let r_p_ref = find(&slots, "p_ref");
    let r_t_ref = find(&slots, "t_ref");
    let r_q_demand = find(&slots, "q_demand");
    let r_v_gas = find(&slots, "v_gas");
    let r_m_line = find(&slots, "m_line");
    let r_p_tank_lag = find(&slots, "p_tank_lag");
    let r_p_line_lag = find(&slots, "p_line_lag");
    let w_p_tank = find(&write_slots, "p_tank");
    let w_p_line = find(&write_slots, "p_line");
    let w_m_gas = find(&write_slots, "m_gas");
    let w_v_gas = find(&write_slots, "v_gas");
    let w_m_line = find(&write_slots, "m_line");
    let w_p_tank_lag = find(&write_slots, "p_tank_lag");
    let w_p_line_lag = find(&write_slots, "p_line_lag");
    let w_flow_in = find(&write_slots, "flow_in");
    let w_flow_out = find(&write_slots, "flow_out");
    let w_flow_in_std = find(&write_slots, "flow_in_std");
    let w_flow_out_std = find(&write_slots, "flow_out_std");
    let w_flow_drain = find(&write_slots, "flow_drain");
    let w_regime_in = find(&write_slots, "regime_in");
    let w_regime_out = find(&write_slots, "regime_out");
    let w_model_valid = find(&write_slots, "model_valid");

    let dt = view.step();
    let count = view.target_count();
    for target in 0..count {
        let get = |slot: usize| -> Result<f64, i32> { view.read_value(slot, target) };
        let state = GasLumpedState {
            v_gas: match get(r_v_gas) {
                Ok(v) => v,
                Err(code) => return code,
            },
            m_line: match get(r_m_line) {
                Ok(v) => v,
                Err(code) => return code,
            },
            p_tank_lag: match get(r_p_tank_lag) {
                Ok(v) => v,
                Err(code) => return code,
            },
            p_line_lag: match get(r_p_line_lag) {
                Ok(v) => v,
                Err(code) => return code,
            },
        };
        let inputs = GasLumpedInputs {
            p_supply: match get(r_supply) {
                Ok(v) => v,
                Err(code) => return code,
            },
            v_tank: match get(r_v_tank) {
                Ok(v) => v,
                Err(code) => return code,
            },
            v_line: match get(r_v_line) {
                Ok(v) => v,
                Err(code) => return code,
            },
            temp_k: match get(r_temp) {
                Ok(v) => v,
                Err(code) => return code,
            },
            a_in: match get(r_a_in) {
                Ok(v) => v,
                Err(code) => return code,
            },
            cd_in: match get(r_cd_in) {
                Ok(v) => v,
                Err(code) => return code,
            },
            a_out: match get(r_a_out) {
                Ok(v) => v,
                Err(code) => return code,
            },
            cd_out: match get(r_cd_out) {
                Ok(v) => v,
                Err(code) => return code,
            },
            gamma: match get(r_gamma) {
                Ok(v) => v,
                Err(code) => return code,
            },
            r_spec: match get(r_r_spec) {
                Ok(v) => v,
                Err(code) => return code,
            },
            p_ref: match get(r_p_ref) {
                Ok(v) => v,
                Err(code) => return code,
            },
            t_ref: match get(r_t_ref) {
                Ok(v) => v,
                Err(code) => return code,
            },
            q_demand: match get(r_q_demand) {
                Ok(v) => v,
                Err(code) => return code,
            },
        };
        let step = match integrate_gas_step(&state, &inputs, dt) {
            Ok(step) => step,
            Err(reason) => {
                set_message(&mut *outcome, &reason);
                return ext::SIMSPACE_ERR_BAD_RESULT;
            }
        };
        if view.write_value(w_p_tank, target, step.p_tank).is_err()
            || view.write_value(w_p_line, target, step.p_line).is_err()
            || view.write_value(w_m_gas, target, step.m_gas).is_err()
            || view.write_value(w_v_gas, target, step.v_gas).is_err()
            || view.write_value(w_m_line, target, step.m_line).is_err()
            // ★ 滞后寄存器:发布**本帧末**的压力 ⇒ 下一帧的流量用它(落后一帧)
            || view.write_value(w_p_tank_lag, target, step.p_tank).is_err()
            || view.write_value(w_p_line_lag, target, step.p_line).is_err()
            || view.write_value(w_flow_in, target, step.flow_in).is_err()
            || view.write_value(w_flow_out, target, step.flow_out).is_err()
            || view.write_value(w_flow_in_std, target, step.flow_in_std).is_err()
            || view.write_value(w_flow_out_std, target, step.flow_out_std).is_err()
            || view.write_value(w_flow_drain, target, step.flow_drain).is_err()
            || view.write_value(w_regime_in, target, step.regime_in.code()).is_err()
            || view.write_value(w_regime_out, target, step.regime_out.code()).is_err()
            || view.write_value(w_model_valid, target, if step.model_valid { 1.0 } else { 0.0 })
                .is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &jobj! {});
    ext::SIMSPACE_OK
}

// ---------------------------------------------------------------------------
// 单元测试:① 权威对拍(ISO 2533 / NIST)· ② 闭式对拍(独立推导路线)·
//            ③ 退化输入判不了 · ④ 守恒自检 · ⑤ 量纲口径 · ⑥ 空间真装载真跑
//            ⑦ 对拍行输出(BENCH|…)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::envelope;
    use crate::ext::Registry;
    use crate::fixtures;
    use crate::units::Dimension;

    const TOL_REL: f64 = 1e-12;

    // ---- 对拍算例参数(与 `tools/validate/benchmark_gas.py` **逐字同源**) ----

    /// ISO 2533:1975 标准大气 · 0 m 行。
    const ISO_P0: f64 = 101325.0;
    const ISO_T0: f64 = 288.15;
    const ISO_RHO0: f64 = 1.2250;
    /// ISO 2533:1975 标准大气 · 11 000 m 行。
    const ISO_P11K: f64 = 22632.06;
    const ISO_T11K: f64 = 216.65;
    const ISO_RHO11K: f64 = 0.36391;

    /// 孔口算例(未阻塞):上游 600 kPa、下游 500 kPa、20 °C、Ø1 mm 级孔口。
    const CASE_P_UP: f64 = 600000.0;
    const CASE_P_DOWN: f64 = 500000.0;
    const CASE_T: f64 = 293.15;
    const CASE_AREA: f64 = 1.0e-6;
    const CASE_CD: f64 = 0.62;

    /// 标准状态(体积账的参考):0 °C、101 325 Pa。
    const CASE_P_REF: f64 = 101325.0;
    const CASE_T_REF: f64 = 273.15;

    /// **对拍算例的统一输入**(与 `tools/validate/benchmark_gas.py` **逐字同源**)。
    fn case_inputs() -> GasLumpedInputs {
        GasLumpedInputs {
            p_supply: 600000.0,
            v_tank: 1.0e-3,
            v_line: 1.0e-3,
            temp_k: CASE_T,
            a_in: CASE_AREA,
            cd_in: CASE_CD,
            a_out: CASE_AREA,
            cd_out: CASE_CD,
            gamma: GAMMA_AIR,
            r_spec: R_AIR,
            p_ref: CASE_P_REF,
            t_ref: CASE_T_REF,
            q_demand: 1.0e-5,
        }
    }

    /// **稳态(平衡点)**:解两条平衡方程
    ///   ① `ṁ_in(p_supply → p_tank) = ṁ_out(p_tank → p_line)`(腔的质量账闭合)
    ///   ② `ṁ_out(p_tank → p_line) = ṁ_drain(p_line)`(管路的质量账闭合)
    ///
    /// 内层二分 `p_line`(`ṁ_out` 随 `p_line` 降、负载随 `p_line` 升 ⇒ 唯一交点),
    /// 外层二分 `p_tank`(`ṁ_in` 随 `p_tank` 降 ⇒ 唯一交点)。
    /// ★ 这个平衡点是**独立于时间积分**算出来的 ⇒ benchmark 侧可用它核对积分的终态。
    fn equilibrium(inputs: &GasLumpedInputs) -> (f64, f64) {
        let solve_line = |p_tank: f64| -> f64 {
            let mut lo = 1.0_f64;
            let mut hi = inputs.p_supply;
            for _ in 0..200 {
                let mid = 0.5 * (lo + hi);
                let out = orifice_mass_flow(
                    p_tank, mid, inputs.temp_k, inputs.a_out, inputs.cd_out, inputs.gamma,
                    inputs.r_spec,
                )
                .expect("出气应可算")
                .mass_flow;
                let drain = mid * inputs.q_demand / (inputs.r_spec * inputs.temp_k);
                if out > drain {
                    lo = mid;
                } else {
                    hi = mid;
                }
            }
            0.5 * (lo + hi)
        };
        let mut lo = 1.0_f64;
        let mut hi = inputs.p_supply;
        for _ in 0..200 {
            let mid = 0.5 * (lo + hi);
            let p_line = solve_line(mid);
            let inlet = orifice_mass_flow(
                inputs.p_supply, mid, inputs.temp_k, inputs.a_in, inputs.cd_in, inputs.gamma,
                inputs.r_spec,
            )
            .expect("进气应可算")
            .mass_flow;
            let outlet = orifice_mass_flow(
                mid, p_line, inputs.temp_k, inputs.a_out, inputs.cd_out, inputs.gamma,
                inputs.r_spec,
            )
            .expect("出气应可算")
            .mass_flow;
            if inlet > outlet {
                lo = mid;
            } else {
                hi = mid;
            }
        }
        let p_tank = 0.5 * (lo + hi);
        (p_tank, solve_line(p_tank))
    }

    // ---- ① 权威:ISO 2533:1975 标准大气 ----

    /// ★ **权威①**:由 ISO 2533 表的 `p`/`T` 反算密度,必须回到表里的 `ρ`。
    #[test]
    fn iso2533_density_round_trips_the_standard_atmosphere() {
        let rho0 = ideal_gas_density(ISO_P0, ISO_T0, R_AIR).expect("标准大气 0 m 行应可算");
        assert!(
            (rho0 - ISO_RHO0).abs() <= ISO_RHO0 * 1e-4,
            "0 m 行密度应回到 ISO 的 1.2250 kg/m³,实得 {rho0}"
        );
        let rho11k = ideal_gas_density(ISO_P11K, ISO_T11K, R_AIR).expect("标准大气 11 km 行应可算");
        assert!(
            (rho11k - ISO_RHO11K).abs() <= ISO_RHO11K * 1e-4,
            "11 km 行密度应回到 ISO 的 0.36391 kg/m³,实得 {rho11k}"
        );
    }

    /// ★ **权威②**:由 ISO 2533 表的 `ρ`/`T` 与体积反算压力,必须回到表里的 `p`。
    ///   (回代口径:质量来自 ISO 的密度行 ⇒ 验的是我们的状态方程,不是独立测量。)
    #[test]
    fn iso2533_pressure_round_trips_from_the_table_mass() {
        let p0 = ideal_gas_pressure(ISO_RHO0, 1.0, ISO_T0, R_AIR).expect("0 m 行应可算");
        assert!(
            (p0 - ISO_P0).abs() <= ISO_P0 * 1e-4,
            "0 m 行压力应回到 ISO 的 101325 Pa,实得 {p0}"
        );
        let p11k = ideal_gas_pressure(ISO_RHO11K, 1.0, ISO_T11K, R_AIR).expect("11 km 行应可算");
        assert!(
            (p11k - ISO_P11K).abs() <= ISO_P11K * 1e-4,
            "11 km 行压力应回到 ISO 的 22632.06 Pa,实得 {p11k}"
        );
    }

    /// ★ **权威③**:ISO 2533 的两行必须给出**同一个**比气体常数(表的自洽性)。
    #[test]
    fn iso2533_two_rows_agree_on_the_specific_gas_constant() {
        let r0 = ISO_P0 / (ISO_RHO0 * ISO_T0);
        let r11k = ISO_P11K / (ISO_RHO11K * ISO_T11K);
        let ratio = r11k / r0;
        assert!(
            (ratio - 1.0).abs() <= 1e-4,
            "ISO 两行反推的 R 应一致(比值 {ratio});我们取的 R_AIR = {R_AIR}"
        );
        assert!(
            (r0 - R_AIR).abs() <= R_AIR * 1e-4 && (r11k - R_AIR).abs() <= R_AIR * 1e-4,
            "我们取的 R_AIR 应同时落在 ISO 两行的取整级内:{r0} / {r11k} vs {R_AIR}"
        );
    }

    /// ★ **权威④**:我们的 `γ` 默认值必须与 **NIST** 的气相热力学一致。
    ///   NIST Chemistry WebBook(Cp° @ 298.15 K):N₂ 29.124 · O₂ 29.376 · Ar 20.786 · CO₂ 37.135 J/(mol·K);
    ///   CODATA `R_u = 8.31446261815324`;干空气摩尔组成 78.08 / 20.95 / 0.93 / 0.04 %。
    #[test]
    fn gamma_default_matches_the_nist_thermochemistry() {
        let cp_mix = 0.7808 * 29.124 + 0.2095 * 29.376 + 0.0093 * 20.786 + 0.0004 * 37.135;
        let gamma_nist = cp_mix / (cp_mix - R_UNIVERSAL);
        assert!(
            (GAMMA_AIR - gamma_nist).abs() <= gamma_nist * 1e-3,
            "γ 应与 NIST 口径一致(ours {GAMMA_AIR} vs NIST {gamma_nist})"
        );
        // R_u 是 SI 定义值 ⇒ 常量守卫
        assert_eq!(R_UNIVERSAL, 8.31446261815324);
    }

    // ---- ② 闭式对拍:两条**独立**的推导路线 ----

    /// ★ **闭式①(未阻塞)**:实现走"孔口经典式",对照走**能量方程 + 连续性**的独立路线
    ///   (`T_c = T₁·r^((γ−1)/γ)`、`v_c = √(2c_p(T₁−T_c))`、`ρ_c = p₂/(R·T_c)`、`ṁ = C_d·ρ_c·A·v_c`)。
    #[test]
    fn subsonic_orifice_matches_the_energy_equation_route() {
        let flow = orifice_mass_flow(
            CASE_P_UP, CASE_P_DOWN, CASE_T, CASE_AREA, CASE_CD, GAMMA_AIR, R_AIR,
        )
        .expect("合法工况应可算");
        assert_eq!(flow.regime, FlowRegime::Subsonic);
        let ratio = CASE_P_DOWN / CASE_P_UP;
        let tc = CASE_T * ratio.powf((GAMMA_AIR - 1.0) / GAMMA_AIR);
        let vc = ((2.0 * GAMMA_AIR * R_AIR / (GAMMA_AIR - 1.0)) * CASE_T
            * (1.0 - ratio.powf((GAMMA_AIR - 1.0) / GAMMA_AIR)))
            .sqrt();
        let rho_c = CASE_P_DOWN / (R_AIR * tc);
        let expected = CASE_CD * rho_c * CASE_AREA * vc;
        assert!(
            (flow.mass_flow - expected).abs() <= expected.abs() * 1e-12,
            "未阻塞流量两条路线应一致:{} vs {expected}",
            flow.mass_flow
        );
    }

    /// ★ **闭式②(连续性)**:两条支路在临界压比处必须**相等**(否则模型在声速点不连续)。
    ///
    /// 做法:用**未阻塞式**在 `r_crit` 处直接算一遍(独立于实现的分支判定),
    /// 与实现的**阻塞支路**(取 `r` 略小于 `r_crit`)逐位比对。
    #[test]
    fn the_two_branches_meet_at_the_critical_ratio() {
        let r_crit = critical_pressure_ratio(GAMMA_AIR).expect("γ 合法");
        // 未阻塞式在 r = r_crit 处的值(直接用公式,不依赖实现的分支判定)
        let bracket = r_crit.powf(2.0 / GAMMA_AIR) - r_crit.powf((GAMMA_AIR + 1.0) / GAMMA_AIR);
        let unchoked_at_crit = CASE_CD * CASE_AREA * CASE_P_UP
            * ((2.0 * GAMMA_AIR / (R_AIR * CASE_T * (GAMMA_AIR - 1.0))) * bracket).sqrt();
        // 实现的阻塞支路(压比略低于临界 ⇒ 走阻塞分支)
        let choked = orifice_mass_flow(
            CASE_P_UP,
            CASE_P_UP * r_crit - 1.0,
            CASE_T,
            CASE_AREA,
            CASE_CD,
            GAMMA_AIR,
            R_AIR,
        )
        .expect("阻塞工况应可算");
        assert_eq!(choked.regime, FlowRegime::Choked);
        assert!(
            (unchoked_at_crit - choked.mass_flow).abs() <= choked.mass_flow.abs() * 1e-12,
            "临界压比处两支应连续:{unchoked_at_crit} vs {}",
            choked.mass_flow
        );
        // 临界压比本身的数值(γ = 1.4 ⇒ 0.52828)
        assert!(
            (r_crit - 0.5282818).abs() <= 1e-7,
            "γ=1.4 的临界压比应约 0.52828,实得 {r_crit}"
        );
    }

    /// ★ **闭式③(阻塞)**:实现走"声速状态",对照走**声学路线**
    ///   (`p* = p₁(2/(γ+1))^(γ/(γ−1))`、`T* = 2T₁/(γ+1)`、`ρ* = p*/(RT*)`、`a* = √(γRT*)`、`ṁ = C_d·ρ*·a*·A`)。
    #[test]
    fn choked_orifice_matches_the_sonic_state_route() {
        let flow = orifice_mass_flow(
            CASE_P_UP, 100000.0, CASE_T, CASE_AREA, CASE_CD, GAMMA_AIR, R_AIR,
        )
        .expect("阻塞工况应可算");
        assert_eq!(flow.regime, FlowRegime::Choked);
        let two_over = 2.0 / (GAMMA_AIR + 1.0);
        let p_star = CASE_P_UP * two_over.powf(GAMMA_AIR / (GAMMA_AIR - 1.0));
        let t_star = CASE_T * two_over;
        let rho_star = p_star / (R_AIR * t_star);
        let a_star = (GAMMA_AIR * R_AIR * t_star).sqrt();
        let expected = CASE_CD * rho_star * a_star * CASE_AREA;
        assert!(
            (flow.mass_flow - expected).abs() <= expected.abs() * 1e-12,
            "阻塞流量两条路线应一致:{} vs {expected}",
            flow.mass_flow
        );
    }

    /// ★ **闭式④(小压降极限)**:压降很小时,实现必须回到经典不可压孔口律
    ///   `ṁ = C_d·A·√(2·Δp·ρ₁)`(= `ρ₁·C_d·A·√(2Δp/ρ₁)`)。
    #[test]
    fn small_pressure_drop_reduces_to_the_incompressible_orifice_law() {
        let eps = 1.0e-6;
        let p_down = CASE_P_UP * (1.0 - eps);
        let flow = orifice_mass_flow(
            CASE_P_UP, p_down, CASE_T, CASE_AREA, CASE_CD, GAMMA_AIR, R_AIR,
        )
        .expect("小压降应可算");
        let rho1 = ideal_gas_density(CASE_P_UP, CASE_T, R_AIR).expect("密度应可算");
        let expected = CASE_CD * CASE_AREA * (2.0 * (CASE_P_UP - p_down) * rho1).sqrt();
        assert!(
            (flow.mass_flow - expected).abs() <= expected.abs() * 1e-5,
            "小压降下应回到不可压孔口律:{} vs {expected}",
            flow.mass_flow
        );
    }

    /// ★ **闭式⑤(止回)**:上游压力 ≤ 下游 ⇒ 零流量,不倒流。
    #[test]
    fn no_backflow_when_upstream_is_not_higher() {
        let flow = orifice_mass_flow(
            CASE_P_DOWN, CASE_P_UP, CASE_T, CASE_AREA, CASE_CD, GAMMA_AIR, R_AIR,
        )
        .expect("合法工况应可算");
        assert_eq!(flow.regime, FlowRegime::NoFlow);
        assert_eq!(flow.mass_flow, 0.0);
    }

    // ---- ③ 退化输入:判不了,不编数 ----

    #[test]
    fn degenerate_inputs_are_refused_not_answered() {
        // 面积 ≤ 0
        assert!(orifice_mass_flow(CASE_P_UP, CASE_P_DOWN, CASE_T, 0.0, CASE_CD, GAMMA_AIR, R_AIR)
            .is_err());
        assert!(orifice_mass_flow(CASE_P_UP, CASE_P_DOWN, CASE_T, -1e-6, CASE_CD, GAMMA_AIR, R_AIR)
            .is_err());
        // C_d ∉ (0,1]
        assert!(orifice_mass_flow(CASE_P_UP, CASE_P_DOWN, CASE_T, CASE_AREA, 0.0, GAMMA_AIR, R_AIR)
            .is_err());
        assert!(orifice_mass_flow(CASE_P_UP, CASE_P_DOWN, CASE_T, CASE_AREA, 1.5, GAMMA_AIR, R_AIR)
            .is_err());
        // γ ≤ 1 / T ≤ 0 / R ≤ 0 / 非有限
        assert!(orifice_mass_flow(CASE_P_UP, CASE_P_DOWN, CASE_T, CASE_AREA, CASE_CD, 1.0, R_AIR)
            .is_err());
        assert!(orifice_mass_flow(CASE_P_UP, CASE_P_DOWN, 0.0, CASE_AREA, CASE_CD, GAMMA_AIR, R_AIR)
            .is_err());
        assert!(orifice_mass_flow(CASE_P_UP, CASE_P_DOWN, CASE_T, CASE_AREA, CASE_CD, GAMMA_AIR, 0.0)
            .is_err());
        assert!(orifice_mass_flow(f64::NAN, CASE_P_DOWN, CASE_T, CASE_AREA, CASE_CD, GAMMA_AIR, R_AIR)
            .is_err());
        // 状态方程的退化
        assert!(ideal_gas_pressure(1.0, 0.0, CASE_T, R_AIR).is_err());
        assert!(ideal_gas_pressure(-1.0, 1.0, CASE_T, R_AIR).is_err());
        assert!(ideal_gas_density(-1.0, CASE_T, R_AIR).is_err());
        assert!(standard_volume(1.0, R_AIR, CASE_T_REF, 0.0).is_err());
        // 步长为负
        let state = GasLumpedState {
            v_gas: 0.0,
            m_line: 0.0,
            p_tank_lag: CASE_P_DOWN,
            p_line_lag: CASE_P_DOWN,
        };
        let inputs = case_inputs();
        assert!(integrate_gas_step(&state, &inputs, -1e-3).is_err());
    }

    // ---- ④ 守恒自检 ----

    /// **守恒自检①**:流入 = 流出 ⇒ **腔的体积不变**(标准体积账不动)。
    ///
    /// 做法:
    /// ① 用**独立的平衡方程解**([`equilibrium`])算出稳态 `(p_tank*, p_line*)`;
    /// ② 从一个**被扰动**的初态起步跑 N 步(不给它平衡点 ⇒ 免得"从答案出发");
    /// ③ 断言三件事:
    ///    - 末态的 `ṁ_in − ṁ_out` 相对差 ≤ 1e-6 ⇒ **流入 = 流出**;
    ///    - 末段(最后 10%)的 `v_gas` 漂移相对 ≤ 1e-6 ⇒ **体积不变**;
    ///    - 末态的 `p_tank` 与**独立算出的** `p_tank*` 一致(相对 ≤ 1e-6)
    ///      ⇒ 这一条把"时间积分"和"代数平衡"两条路线互证(不是自己跟自己比)。
    #[test]
    fn balanced_inflow_outflow_leaves_the_chamber_volume_unchanged() {
        let inputs = case_inputs();
        let (p_tank_eq, p_line_eq) = equilibrium(&inputs);
        // 从被扰动的初态起步(腔 480 kPa、管路 520 kPa)
        let mass0 = 480000.0 * inputs.v_tank / (R_AIR * inputs.temp_k);
        let v_gas0 = standard_volume(mass0, R_AIR, inputs.t_ref, inputs.p_ref).expect("应可算");
        let mut state = GasLumpedState {
            v_gas: v_gas0,
            m_line: 520000.0 * inputs.v_line / (R_AIR * inputs.temp_k),
            p_tank_lag: 480000.0,
            p_line_lag: 520000.0,
        };
        let dt = 5.0e-3;
        let steps = 5000usize;
        let mut last = integrate_gas_step(&state, &inputs, dt).expect("应可算");
        let mut v_gas_at_90 = state.v_gas;
        for index in 0..steps {
            last = integrate_gas_step(&state, &inputs, dt).expect("应可算");
            if index + 1 == steps * 9 / 10 {
                v_gas_at_90 = last.v_gas;
            }
            state = GasLumpedState {
                v_gas: last.v_gas,
                m_line: last.m_line,
                p_tank_lag: last.p_tank,
                p_line_lag: last.p_line,
            };
        }
        // ① 流入 = 流出
        let balance_rel = (last.flow_in - last.flow_out).abs() / last.flow_in.max(1e-30);
        assert!(
            balance_rel <= 1e-6,
            "稳态应满足流入=流出;相对差 {balance_rel}(ṁ_in={}, ṁ_out={})",
            last.flow_in,
            last.flow_out
        );
        // ② 体积不变(末段不再变化)
        let drift = (last.v_gas - v_gas_at_90).abs() / last.v_gas;
        assert!(
            drift <= 1e-6,
            "流入=流出 ⇒ 腔的体积应不再变化;末段相对漂移 {drift}"
        );
        // ③ 与独立算出的平衡点互证
        let p_rel = (last.p_tank - p_tank_eq).abs() / p_tank_eq;
        assert!(
            p_rel <= 1e-6,
            "积分的终态应落在代数平衡点上:{p_rel}(积分 {} vs 平衡 {p_tank_eq})",
            last.p_tank
        );
        let line_rel = (last.p_line - p_line_eq).abs() / p_line_eq;
        assert!(
            line_rel <= 1e-6,
            "管路压力也应落在代数平衡点上:{line_rel}(积分 {} vs 平衡 {p_line_eq})",
            last.p_line
        );
        // 状态必须保持物理
        assert!(
            state.v_gas > 0.0 && state.p_tank_lag > 0.0 && state.p_line_lag > 0.0,
            "状态必须保持物理"
        );
    }

    /// **守恒自检②**:质量账逐步闭合(`ṁ` 的积分 = 质量的变化),体积账与质量账同刻度。
    #[test]
    fn the_mass_and_volume_ledgers_agree_step_by_step() {
        let inputs = case_inputs();
        let mut state = GasLumpedState {
            v_gas: 0.0,
            m_line: 500000.0 * inputs.v_line / (R_AIR * inputs.temp_k),
            p_tank_lag: 500000.0,
            p_line_lag: 500000.0,
        };
        let dt = 1.0e-3;
        let mut sum_in = 0.0;
        let mut sum_out = 0.0;
        for _ in 0..2000 {
            let step = integrate_gas_step(&state, &inputs, dt).expect("应可算");
            sum_in += step.flow_in * dt;
            sum_out += step.flow_out * dt;
            assert!(
                step.mass_closure_residual.abs() <= step.m_gas.abs() * 1e-12,
                "质量账不闭合:{}",
                step.mass_closure_residual
            );
            state = GasLumpedState {
                v_gas: step.v_gas,
                m_line: step.m_line,
                p_tank_lag: step.p_tank,
                p_line_lag: step.p_line,
            };
        }
        // 体积账 ⇔ 质量账(同一刻度)
        let m_from_volume = inputs.p_ref * state.v_gas / (inputs.r_spec * inputs.t_ref);
        let m_from_integral = (sum_in - sum_out) + inputs.p_ref
            * 0.0
            / (inputs.r_spec * inputs.t_ref);
        assert!(
            (m_from_volume - m_from_integral).abs() <= m_from_volume.abs() * 1e-12,
            "体积账与质量账应同刻度:{} vs {m_from_integral}",
            m_from_volume
        );
    }

    // ---- ⑤ 量纲口径(与 `kernel-rs/src/units.rs` 一致)----

    #[test]
    fn declared_dimensions_live_in_the_framework_vocabulary() {
        let dim = |text: &str| Dimension::parse(text).expect("量纲要能解析");
        // 压力:Pa ≡ kg/(m·s⁻²)
        assert!(dim("Pa").compatible_with(&dim("kg/(m*s^2)")));
        // 体积:m³ ≡ m·m·m
        assert!(dim("m^3").compatible_with(&dim("m*m*m")));
        // 面积:m²
        assert!(dim("m^2").compatible_with(&dim("m*m")));
        // 质量:kg;时间:s;温度:K
        assert!(dim("kg").compatible_with(&dim("kg")));
        assert!(dim("K").compatible_with(&dim("K")));
        // 质量流量:kg/s;体积流量:m³/s
        assert!(dim("kg/s").compatible_with(&dim("kg/s")));
        assert!(dim("m^3/s").compatible_with(&dim("m^3/s")));
        // 比气体常数:J/(kg·K)
        assert!(dim("J/(kg*K)").compatible_with(&dim("kg*m^2/(s^2*kg*K)")));
        // ★ **框架词表里没有"弧度"** ⇒ 本条目不得用 rad;`Hz` 在词表内但本条目用不到。
        assert!(
            Dimension::parse("rad").is_err(),
            "框架词表里没有弧度 ⇒ 不该在本条目里出现"
        );
        for text in ["Pa", "m^3", "m^2", "kg", "K", "kg/s", "m^3/s", "J/(kg*K)", "1"] {
            assert!(
                Dimension::parse(text).is_ok(),
                "本条目的量纲 {text} 必须能被框架词表解析"
            );
        }
    }

    // ---- ⑥ 空间定义(内嵌;真装载真跑) ----

    /// 内嵌的等价空间定义(与 lead 将落的 `apps/laser-engraver/space/gas-lumped-path.json` 同构)。
    const SPACE_JSON: &str = r#"{
  "members": [
    {
      "id": "tank",
      "pose": { "position": [0.0, 0.0, 0.0] },
      "groups": ["gas"],
      "vars": {
        "p_tank":      { "dim": "Pa",    "value": 480000.0, "owner": { "pair": ["tank", "line"], "id": "gas_pair" } },
        "p_line":      { "dim": "Pa",    "value": 520000.0, "owner": { "pair": ["tank", "line"], "id": "gas_pair" } },
        "m_gas":       { "dim": "kg",    "value": 0.005438,  "owner": { "pair": ["tank", "line"], "id": "gas_pair" } },
        "v_gas":       { "dim": "m^3",   "value": 0.004207,  "owner": { "pair": ["tank", "line"], "id": "gas_pair" } },
        "m_line":      { "dim": "kg",    "value": 0.006188,  "owner": { "pair": ["tank", "line"], "id": "gas_pair" } },
        "p_tank_lag":  { "dim": "Pa",    "value": 480000.0, "owner": { "pair": ["tank", "line"], "id": "gas_pair" } },
        "p_line_lag":  { "dim": "Pa",    "value": 520000.0, "owner": { "pair": ["tank", "line"], "id": "gas_pair" } },
        "flow_in":     { "dim": "kg/s",  "value": 0.0,      "owner": { "pair": ["tank", "line"], "id": "gas_pair" } },
        "flow_out":    { "dim": "kg/s",  "value": 0.0,      "owner": { "pair": ["tank", "line"], "id": "gas_pair" } },
        "flow_in_std": { "dim": "m^3/s", "value": 0.0,      "owner": { "pair": ["tank", "line"], "id": "gas_pair" } },
        "flow_out_std":{ "dim": "m^3/s", "value": 0.0,      "owner": { "pair": ["tank", "line"], "id": "gas_pair" } },
        "flow_drain":  { "dim": "kg/s",  "value": 0.0,      "owner": { "pair": ["tank", "line"], "id": "gas_pair" } },
        "regime_in":   { "dim": "1",     "value": 0.0,      "owner": { "pair": ["tank", "line"], "id": "gas_pair" } },
        "regime_out":  { "dim": "1",     "value": 0.0,      "owner": { "pair": ["tank", "line"], "id": "gas_pair" } },
        "model_valid": { "dim": "1",     "value": 1.0,      "owner": { "pair": ["tank", "line"], "id": "gas_pair" } }
      }
    },
    { "id": "line", "pose": { "position": [0.1, 0.0, 0.0] }, "groups": ["gas"] }
  ],
  "functions": [
    {
      "id": "gas_path",
      "impl": { "id": "gas.lumped_flow", "version": "1.0" },
      "scope": { "kind": "pair" },
      "reads": [
        { "name": "p_supply", "mode": "pair" },
        { "name": "v_tank", "mode": "pair" },
        { "name": "v_line", "mode": "pair" },
        { "name": "temp", "mode": "pair" },
        { "name": "a_in", "mode": "pair" },
        { "name": "cd_in", "mode": "pair" },
        { "name": "a_out", "mode": "pair" },
        { "name": "cd_out", "mode": "pair" },
        { "name": "gamma", "mode": "pair" },
        { "name": "r_spec", "mode": "pair" },
        { "name": "p_ref", "mode": "pair" },
        { "name": "t_ref", "mode": "pair" },
        { "name": "q_demand", "mode": "pair" },
        { "name": "v_gas", "mode": "pair" },
        { "name": "m_line", "mode": "pair" },
        { "name": "p_tank_lag", "mode": "pair" },
        { "name": "p_line_lag", "mode": "pair" }
      ],
      "writes": [
        { "name": "p_tank", "mode": "pair" },
        { "name": "p_line", "mode": "pair" },
        { "name": "m_gas", "mode": "pair" },
        { "name": "v_gas", "mode": "pair" },
        { "name": "m_line", "mode": "pair" },
        { "name": "p_tank_lag", "mode": "pair" },
        { "name": "p_line_lag", "mode": "pair" },
        { "name": "flow_in", "mode": "pair" },
        { "name": "flow_out", "mode": "pair" },
        { "name": "flow_in_std", "mode": "pair" },
        { "name": "flow_out_std", "mode": "pair" },
        { "name": "flow_drain", "mode": "pair" },
        { "name": "regime_in", "mode": "pair" },
        { "name": "regime_out", "mode": "pair" },
        { "name": "model_valid", "mode": "pair" }
      ],
      "time_scope": "always",
      "failure_policy": "abort"
    }
  ],
  "attributes": [
    { "name": "p_supply", "owner": { "pair": ["tank", "line"], "id": "gas_pair" }, "dim": "Pa", "value": 600000.0,
      "source": { "id": "models.gas.lumped_flow", "version": "1.0(气源绝对压力)" } },
    { "name": "v_tank", "owner": { "pair": ["tank", "line"], "id": "gas_pair" }, "dim": "m^3", "value": 0.001,
      "source": { "id": "models.gas.lumped_flow", "version": "1.0(腔的几何容积)" } },
    { "name": "v_line", "owner": { "pair": ["tank", "line"], "id": "gas_pair" }, "dim": "m^3", "value": 0.001,
      "source": { "id": "models.gas.lumped_flow", "version": "1.0(管路的内容积)" } },
    { "name": "temp", "owner": { "pair": ["tank", "line"], "id": "gas_pair" }, "dim": "K", "value": 293.15,
      "source": { "id": "models.gas.lumped_flow", "version": "1.0(等温节点温度)" } },
    { "name": "a_in", "owner": { "pair": ["tank", "line"], "id": "gas_pair" }, "dim": "m^2", "value": 1e-06,
      "source": { "id": "models.gas.lumped_flow", "version": "1.0(进孔口面积)" } },
    { "name": "cd_in", "owner": { "pair": ["tank", "line"], "id": "gas_pair" }, "dim": "1", "value": 0.62,
      "source": { "id": "models.gas.lumped_flow", "version": "1.0(进孔口流量系数;★ 手册级经验值,本仓库不引厂商手册数字作权威)" } },
    { "name": "a_out", "owner": { "pair": ["tank", "line"], "id": "gas_pair" }, "dim": "m^2", "value": 1e-06,
      "source": { "id": "models.gas.lumped_flow", "version": "1.0(出孔口面积)" } },
    { "name": "cd_out", "owner": { "pair": ["tank", "line"], "id": "gas_pair" }, "dim": "1", "value": 0.62,
      "source": { "id": "models.gas.lumped_flow", "version": "1.0(出孔口流量系数)" } },
    { "name": "gamma", "owner": { "pair": ["tank", "line"], "id": "gas_pair" }, "dim": "1", "value": 1.4,
      "source": { "id": "models.gas.lumped_flow", "version": "1.0(比热比;NIST 热力学 ⇒ 1.39996)" } },
    { "name": "r_spec", "owner": { "pair": ["tank", "line"], "id": "gas_pair" }, "dim": "J/(kg*K)", "value": 287.058,
      "source": { "id": "models.gas.lumped_flow", "version": "1.0(比气体常数;ISO 2533:1975 标准大气两行反推)" } },
    { "name": "p_ref", "owner": { "pair": ["tank", "line"], "id": "gas_pair" }, "dim": "Pa", "value": 101325.0,
      "source": { "id": "models.gas.lumped_flow", "version": "1.0(标准体积的参考压力)" } },
    { "name": "t_ref", "owner": { "pair": ["tank", "line"], "id": "gas_pair" }, "dim": "K", "value": 273.15,
      "source": { "id": "models.gas.lumped_flow", "version": "1.0(标准体积的参考温度)" } },
    { "name": "q_demand", "owner": { "pair": ["tank", "line"], "id": "gas_pair" }, "dim": "m^3/s", "value": 1e-05,
      "source": { "id": "models.gas.lumped_flow", "version": "1.0(管路远端负载:管路压力下的体积流量)" } }
  ],
  "settings": {
    "frame": { "name": "gas_lumped_lab", "units": { "length": "m" } },
    "step_requests": [ { "from": 0.0, "to": 25.0, "max_step": 0.005, "reason": "气路充放气是慢过程(时间常数 ≈ 10 s 量级);dt·|∂ṁ/∂p| ≪ 2 ⇒ 显式积分稳定" } ],
    "budget": { "max_steps": 100000, "max_substeps": 10000000 },
    "record_policy": { "mode": "full", "block_size": 16 },
    "read_ledger": { "max_entries": 32 },
    "seed": 20261209,
    "parallel": { "units": 1 }
  }
}"#;

    /// ★ **真装载 + 真跑**:装载内嵌空间定义 ⇒ 跑内核 ⇒ 出判定。
    #[test]
    fn space_loads_and_runs() {
        let mut registry = fixtures::make_registry();
        // ★ 与 fixtures.rs 待接线的那一行**逐字一致**
        registry.register(crate::ext::Registration {
            id: "gas.lumped_flow".to_string(),
            version: "1.0".to_string(),
            kind: ext::SIMSPACE_CALL_FUNCTION,
            func: simspace_fx_gas_lumped_flow,
            summary: String::new(),
        });
        // 判据用已在册的 `le.abs_criterion`(读 pair 级量,阈值在请求外给不了 ⇒
        // 这里只验证**装载与运行**本身:跑 2000 步,状态不崩、不出非有限值。
        let request = json::parse(&format!(
            r#"{{"space_id":"gas-lumped-path","definition":{},"steps":2000,"probes":["state_records"]}}"#,
            SPACE_JSON
        ))
        .expect("请求是合法 JSON");
        let envelope = envelope::run_request_with(&request, &registry);
        assert_eq!(
            envelope.get("status").and_then(|v| v.as_str()),
            Some("normal"),
            "装载/运行失败:{}",
            json::to_string_pretty(&envelope)
        );
    }

    // ---- ⑦ 对拍行输出(给 `tools/validate/benchmark_gas.py` 解析) ----

    #[test]
    fn bench_emit_rows() {
        // ---- 权威:ISO 2533 标准大气 ----
        emit(
            "iso2533_sealevel",
            "density_kg_per_m3",
            ideal_gas_density(ISO_P0, ISO_T0, R_AIR).expect("应可算"),
        );
        emit(
            "iso2533_11km",
            "density_kg_per_m3",
            ideal_gas_density(ISO_P11K, ISO_T11K, R_AIR).expect("应可算"),
        );
        emit(
            "iso2533_sealevel",
            "pressure_from_table_mass_Pa",
            ideal_gas_pressure(ISO_RHO0, 1.0, ISO_T0, R_AIR).expect("应可算"),
        );
        emit(
            "iso2533_11km",
            "pressure_from_table_mass_Pa",
            ideal_gas_pressure(ISO_RHO11K, 1.0, ISO_T11K, R_AIR).expect("应可算"),
        );
        emit(
            "iso2533_cross",
            "R_implied_ratio",
            (ISO_P11K / (ISO_RHO11K * ISO_T11K)) / (ISO_P0 / (ISO_RHO0 * ISO_T0)),
        );
        // ---- 权威:NIST 热力学 ⇒ γ ----
        let cp_mix = 0.7808 * 29.124 + 0.2095 * 29.376 + 0.0093 * 20.786 + 0.0004 * 37.135;
        emit("nist_thermo", "gamma_air", GAMMA_AIR);
        emit(
            "nist_thermo",
            "gamma_air_from_nist_cp",
            cp_mix / (cp_mix - R_UNIVERSAL),
        );
        emit("constants", "r_universal_J_per_mol_K", R_UNIVERSAL);
        emit("constants", "r_air_J_per_kg_K", R_AIR);
        // ---- 闭式:孔口流量(未阻塞 / 阻塞) ----
        let sub = orifice_mass_flow(
            CASE_P_UP, CASE_P_DOWN, CASE_T, CASE_AREA, CASE_CD, GAMMA_AIR, R_AIR,
        )
        .expect("应可算");
        emit("subsonic_orifice", "mass_flow_kg_s", sub.mass_flow);
        emit("subsonic_orifice", "pressure_ratio", sub.pressure_ratio);
        let chk = orifice_mass_flow(
            CASE_P_UP, 100000.0, CASE_T, CASE_AREA, CASE_CD, GAMMA_AIR, R_AIR,
        )
        .expect("应可算");
        emit("choked_orifice", "mass_flow_kg_s", chk.mass_flow);
        emit("choked_orifice", "critical_ratio", chk.critical_ratio);
        // 临界点两支的连续性(独立数值路线)
        let r_crit = critical_pressure_ratio(GAMMA_AIR).expect("应可算");
        let at_crit = orifice_mass_flow(
            CASE_P_UP,
            CASE_P_UP * r_crit,
            CASE_T,
            CASE_AREA,
            CASE_CD,
            GAMMA_AIR,
            R_AIR,
        )
        .expect("应可算");
        let just_below = orifice_mass_flow(
            CASE_P_UP,
            CASE_P_UP * r_crit - 1.0,
            CASE_T,
            CASE_AREA,
            CASE_CD,
            GAMMA_AIR,
            R_AIR,
        )
        .expect("应可算");
        emit("choked_orifice", "mass_flow_at_critical_kg_s", at_crit.mass_flow);
        emit(
            "choked_orifice",
            "mass_flow_just_below_critical_kg_s",
            just_below.mass_flow,
        );
        // ---- 闭式:小压降 ⇒ 不可压孔口律 ----
        let eps = 1.0e-6;
        let p_small = CASE_P_UP * (1.0 - eps);
        let small = orifice_mass_flow(
            CASE_P_UP, p_small, CASE_T, CASE_AREA, CASE_CD, GAMMA_AIR, R_AIR,
        )
        .expect("应可算");
        emit("incompressible_limit", "mass_flow_kg_s", small.mass_flow);
        emit(
            "incompressible_limit",
            "delta_p_Pa",
            CASE_P_UP - p_small,
        );
        // ---- 守恒自检:流入 = 流出 ⇒ 体积不变 ----
        let inputs = case_inputs();
        // 独立算出的稳态平衡点(代数解,不是积分的产物)
        let (p_tank_eq, p_line_eq) = equilibrium(&inputs);
        emit("conservation", "equilibrium_p_tank_analytic_Pa", p_tank_eq);
        emit("conservation", "equilibrium_p_line_analytic_Pa", p_line_eq);
        // 从**被扰动**的初态跑积分 ⇒ 终态应落回平衡点
        let mass0 = 480000.0 * inputs.v_tank / (R_AIR * inputs.temp_k);
        let v_gas0 = standard_volume(mass0, R_AIR, inputs.t_ref, inputs.p_ref).expect("应可算");
        let mut state = GasLumpedState {
            v_gas: v_gas0,
            m_line: 520000.0 * inputs.v_line / (R_AIR * inputs.temp_k),
            p_tank_lag: 480000.0,
            p_line_lag: 520000.0,
        };
        let dt = 5.0e-3;
        let steps = 5000usize;
        let mut last = integrate_gas_step(&state, &inputs, dt).expect("应可算");
        let mut v_gas_at_90 = state.v_gas;
        for index in 0..steps {
            last = integrate_gas_step(&state, &inputs, dt).expect("应可算");
            if index + 1 == steps * 9 / 10 {
                v_gas_at_90 = last.v_gas;
            }
            state = GasLumpedState {
                v_gas: last.v_gas,
                m_line: last.m_line,
                p_tank_lag: last.p_tank,
                p_line_lag: last.p_line,
            };
        }
        emit("conservation", "equilibrium_p_tank_Pa", last.p_tank);
        emit("conservation", "equilibrium_p_line_Pa", last.p_line);
        emit("conservation", "v_gas_drift_last_tenth_m3", last.v_gas - v_gas_at_90);
        emit("conservation", "mass_closure_residual_kg", last.mass_closure_residual);
        emit("conservation", "flow_in_minus_out_kg_s", last.flow_in - last.flow_out);
        emit("conservation", "flow_out_minus_drain_kg_s", last.flow_out - last.flow_drain);
        // ---- 负向测试:改坏系数 ⇒ 必须红 ----
        // (①) C_d 改坏(0.62 → 0.72):同一工况下的流量必须显著偏离参考值。
        let bad_cd = orifice_mass_flow(
            CASE_P_UP, CASE_P_DOWN, CASE_T, CASE_AREA, 0.72, GAMMA_AIR, R_AIR,
        )
        .expect("应可算");
        emit("negative_cd_corrupt", "mass_flow_kg_s", bad_cd.mass_flow);
        // (②) γ 改坏(1.4 → 1.3)
        let bad_gamma = orifice_mass_flow(
            CASE_P_UP, CASE_P_DOWN, CASE_T, CASE_AREA, CASE_CD, 1.3, R_AIR,
        )
        .expect("应可算");
        emit("negative_gamma_corrupt", "mass_flow_kg_s", bad_gamma.mass_flow);
        // (③) R 改坏(287.058 → 300)
        let bad_r = orifice_mass_flow(
            CASE_P_UP, CASE_P_DOWN, CASE_T, CASE_AREA, CASE_CD, GAMMA_AIR, 300.0,
        )
        .expect("应可算");
        emit("negative_r_corrupt", "mass_flow_kg_s", bad_r.mass_flow);
        // ---- derived 行(无权威值 ⇒ 显式登记) ----
        emit("derived_charge", "p_tank_final_Pa", last.p_tank);
        emit("derived_charge", "v_gas_final_m3", last.v_gas);
    }

    /// 打一行对拍数据(`BENCH|case|quantity|value`)。
    fn emit(case: &str, quantity: &str, value: f64) {
        println!("BENCH|{}|{}|{:.17e}", case, quantity, value);
    }
}
