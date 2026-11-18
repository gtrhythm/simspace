//! 机器的**装配布局**(尺寸的唯一真源)。
//!
//! ★ 为什么要有这个模块:BOM 文档的尺寸表、`machine_dim` 的推算输出、DXF/SVG 的装配图
//!   **必须给出同一个数** ⇒ 算式只写一份,三个工具都从这里取。
//!
//! 约定:长度一律 **米**(SI);画图时再乘 1000 变毫米。

/// T8 梯形丝杠的大径(m)
pub const SCREW_DIA: f64 = 0.008;
/// 钢的弹性模量(Pa)
pub const STEEL_E: f64 = 2.0e11;
/// 挠曲预算(m):丝杠在切削反力下的挠度上限
pub const DEFLECTION_BUDGET: f64 = 2.0e-5;
/// 切削时的轴向反力(N)
pub const CUT_FORCE: f64 = 2.0;
/// 激光头/相机在工件上方的高度(m)
pub const HEAD_HEIGHT: f64 = 0.15;
/// 导轨两端余量(滑块 + 电机罩)(m)
pub const RAIL_END_ALLOWANCE: f64 = 0.24;
/// 丝杠两端余量(端座 + 联轴器)(m)
pub const SCREW_END_ALLOWANCE: f64 = 0.18;
/// 型材/机架安装余量(m)
pub const FRAME_ALLOWANCE: f64 = 0.06;
/// 型材截面(m)(4040)
pub const PROFILE: f64 = 0.04;
/// 目录里 NEMA 17 42-38 的保持力矩(N·m)
pub const HOLDING_TORQUE: f64 = 0.363;
/// 头的负载惯量(kg·m²)(头 2 kg,回转半径 ≈ 头高)
pub const LOAD_INERTIA: f64 = 0.045;
/// 最大加速度(m/s²)
pub const MAX_ACCEL: f64 = 2.0;

/// 目录里的长度备选(m)
pub const RAIL_STOCK: [f64; 10] = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0, 1.5];
pub const SCREW_STOCK: [f64; 5] = [0.3, 0.5, 0.7, 1.0, 1.2];
pub const PROFILE_STOCK: [f64; 3] = [1.0, 2.0, 3.0];

/// 丝杠的截面惯性矩(m⁴)
pub fn screw_inertia() -> f64 {
    std::f64::consts::PI * SCREW_DIA.powi(4) / 64.0
}

/// 临界跨度:挠度不超过预算时的最大单跨(m)
pub fn critical_span() -> f64 {
    ((48.0 * STEEL_E * screw_inertia() * DEFLECTION_BUDGET) / CUT_FORCE).cbrt()
}

/// 从备选长度里挑**不小于需求**的最小一档
pub fn pick_stock(options: &[f64], need: f64) -> f64 {
    let mut best = f64::INFINITY;
    for option in options {
        if *option >= need && *option < best {
            best = *option;
        }
    }
    if best.is_finite() {
        best
    } else {
        need
    }
}

/// 一台机器的装配布局(全部 m)
#[derive(Clone, Debug)]
pub struct Layout {
    pub travel_x: f64,
    pub travel_y: f64,
    pub travel_z: f64,
    /// 床身平面(X × Y)
    pub bed: (f64, f64),
    /// 导轨长度(选型后)
    pub rail_length: f64,
    /// 丝杠长度(选型后)
    pub screw_length: f64,
    /// 支撑轴承座数
    pub supports: f64,
    /// 单跨长度
    pub span: f64,
    /// 单跨挠度(m)
    pub deflection: f64,
    /// 立柱高度
    pub column_height: f64,
    /// 横梁长度
    pub beam_length: f64,
    /// 切削力矩(N·m)
    pub torque_cut: f64,
    /// 加速力矩(N·m)
    pub torque_accel: f64,
    /// 合计力矩(N·m)
    pub torque_total: f64,
    /// 相对保持力矩的裕度
    pub torque_margin: f64,
    /// 导程(m/rev)
    pub lead: f64,
}

impl Layout {
    /// 按行程与传动方式算布局
    pub fn compute(travel_x: f64, travel_y: f64, travel_z: f64, belt: bool) -> Layout {
        let lead = if belt { 0.032 } else { 0.008 };
        let span_critical = critical_span();
        let screw_need = travel_x.max(travel_y) + SCREW_END_ALLOWANCE;
        let spans = (screw_need / span_critical).ceil().max(1.0);
        let span = screw_need / spans;
        let deflection = CUT_FORCE * span.powi(3) / (48.0 * STEEL_E * screw_inertia());
        let rail_need = travel_x.max(travel_y) + RAIL_END_ALLOWANCE;
        Layout {
            travel_x,
            travel_y,
            travel_z,
            bed: (travel_x + 2.0 * FRAME_ALLOWANCE, travel_y + 2.0 * FRAME_ALLOWANCE),
            rail_length: pick_stock(&RAIL_STOCK, rail_need),
            screw_length: pick_stock(&SCREW_STOCK, screw_need),
            supports: spans - 1.0,
            span,
            deflection,
            column_height: travel_z + HEAD_HEIGHT + 0.08,
            beam_length: travel_y + 2.0 * FRAME_ALLOWANCE + 0.08,
            torque_cut: CUT_FORCE * lead / (2.0 * std::f64::consts::PI),
            torque_accel: LOAD_INERTIA * MAX_ACCEL,
            torque_total: CUT_FORCE * lead / (2.0 * std::f64::consts::PI) + LOAD_INERTIA * MAX_ACCEL,
            torque_margin: HOLDING_TORQUE
                / (CUT_FORCE * lead / (2.0 * std::f64::consts::PI) + LOAD_INERTIA * MAX_ACCEL),
            lead,
        }
    }
}
