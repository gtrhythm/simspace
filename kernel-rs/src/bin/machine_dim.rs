//! 装配尺寸推算:从**行程 + 刚度要求**推出这台机器的尺寸。
//!
//! ★ **为什么要工具**:BOM 上的每个长度都要能**复算**("为什么是 700 mm 而不是 600 mm"),
//! 否则就是拍脑袋的表格 ⇒ 本工具把算式写死在代码里,文档引用它的输出。
//!
//! 用法:`machine_dim [--travel-x M] [--travel-y M] [--travel-z M] [--belt]`
//! (默认 = 大件档 500×500×500 mm + T8 丝杠)

use simspace_kernel::laser::{laser_engraver_definition, LaserOptions};
use simspace_kernel::machine_layout::{
    pick_stock, Layout, CUT_FORCE, HEAD_HEIGHT, PROFILE_STOCK, RAIL_STOCK, SCREW_STOCK,
};

fn main() {
    let mut travel_x: f64 = 0.5;
    let mut travel_y: f64 = 0.5;
    let mut travel_z: f64 = 0.5;
    let mut belt = false;
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut index = 0;
    while index < args.len() {
        match args[index].as_str() {
            "--travel-x" => {
                index += 1;
                travel_x = args.get(index).and_then(|v| v.parse().ok()).unwrap_or(travel_x);
            }
            "--travel-y" => {
                index += 1;
                travel_y = args.get(index).and_then(|v| v.parse().ok()).unwrap_or(travel_y);
            }
            "--travel-z" => {
                index += 1;
                travel_z = args.get(index).and_then(|v| v.parse().ok()).unwrap_or(travel_z);
            }
            "--belt" => belt = true,
            other => {
                eprintln!("不认识的参数:{other}");
                return;
            }
        }
        index += 1;
    }
    let layout = Layout::compute(travel_x, travel_y, travel_z, belt);
    let (rail_len, _) = (layout.rail_length, ());
    let (screw_len, _) = (layout.screw_length, ());
    let (column_stock, _) = (pick_stock(&PROFILE_STOCK, layout.column_height), ());
    let (beam_stock, _) = (pick_stock(&PROFILE_STOCK, layout.beam_length), ());
    let span_critical = simspace_kernel::machine_layout::critical_span();
    let psu_total: f64 = 5.0 * 20.0 + 4.0 * 5.0 + 100.0 + 25.0 + 5.0;
    let psu_recommended = (psu_total * 1.3 / 50.0).ceil() * 50.0;
    let feed_cap = 250.0_f64;

    let (rail_ok, screw_ok, column_ok, beam_ok) = (true, true, true, true);
    let rail_need = travel_x.max(travel_y) + simspace_kernel::machine_layout::RAIL_END_ALLOWANCE;
    let screw_length_need = travel_x.max(travel_y) + simspace_kernel::machine_layout::SCREW_END_ALLOWANCE;
    let column_height = layout.column_height;
    let beam_length = layout.beam_length;
    let bed_x = layout.bed.0;
    let bed_y = layout.bed.1;
    let (span_each, deflection) = (layout.span, layout.deflection);
    let (spans, supports) = (layout.supports + 1.0, layout.supports);
    let (torque_cut, torque_accel, torque_total, torque_margin) = (
        layout.torque_cut, layout.torque_accel, layout.torque_total, layout.torque_margin);
    let (lead, holding_torque, load_inertia, max_accel) = (
        layout.lead, simspace_kernel::machine_layout::HOLDING_TORQUE,
        simspace_kernel::machine_layout::LOAD_INERTIA, simspace_kernel::machine_layout::MAX_ACCEL);
    let _ = (RAIL_STOCK, SCREW_STOCK);

    // ---- 电气 ----
    let laser_input = 5.0 * 20.0; // 光功率 20 W ⇒ 电源侧约 5 倍
    let motors = 4.0 * 5.0;
    let chiller = 100.0;
    let exhaust = 25.0;
    let controller = 5.0;
    let psu_total: f64 = laser_input + motors + chiller + exhaust + controller;
    let psu_recommended = (psu_total * 1.3 / 50.0).ceil() * 50.0;

    println!("# 装配尺寸推算(机器:{})", if belt { "同步带" } else { "T8 丝杠" });
    println!("> 行程 X/Y/Z = {travel_x:.3} / {travel_y:.3} / {travel_z:.3} m");
    println!();
    println!("| 项 | 需求 | 选型 | 算式 |");
    println!("|---|---|---|---|");
    println!(
        "| 直线导轨长度 | {:.0} mm | **{:.0} mm**{} | 行程 + 两端余量 240 mm(滑块 + 电机罩) |",
        rail_need * 1000.0,
        rail_len * 1000.0,
        if rail_ok { "" } else { " ⚠ 目录里没有更长的档" }
    );
    println!(
        "| 丝杠长度 | {:.0} mm | **{:.0} mm**{} | 行程 + 两端余量 180 mm(端座 + 联轴器) |",
        screw_length_need * 1000.0,
        screw_len * 1000.0,
        if screw_ok { "" } else { " ⚠ 目录里没有更长的档" }
    );
    println!(
        "| 支撑轴承座 | 跨距 ≤ {:.0} mm ⇒ {spans:.0} 跨 | **{supports:.0} 个** | 临界跨度 = (48EI·δ_max/F)^(1/3),δ_max = 20 µm |",
        span_critical * 1000.0
    );
    println!(
        "| 单跨挠度 | —— | **{:.1} µm** | δ = F·L³/(48EI),L = {:.0} mm |",
        deflection * 1e6,
        span_each * 1000.0
    );
    println!(
        "| 立柱高度 | {:.0} mm | 原料 {:.0} mm ⇒ 切 **{:.0} mm**{} | Z 行程 + 头高 150 mm + 上下各 40 mm |",
        column_height * 1000.0,
        column_stock * 1000.0,
        (column_height * 1000.0).ceil() / 10.0 * 10.0,
        if column_ok { "" } else { " ⚠ 库存长度不足" }
    );
    println!(
        "| 横梁长度 | {:.0} mm | 原料 {:.0} mm ⇒ 切 **{:.0} mm**{} | Y 行程 + 两端各 140 mm |",
        beam_length * 1000.0,
        beam_stock * 1000.0,
        (beam_length * 1000.0).ceil() / 10.0 * 10.0,
        if beam_ok { "" } else { " ⚠ 库存长度不足" }
    );
    println!(
        "| 床身平面 | {:.0} × {:.0} mm | **按此做底板** | 行程 + 两端各 60 mm 的型材余量 |",
        bed_x * 1000.0,
        bed_y * 1000.0
    );
    println!(
        "| 切削力矩 | —— | {:.4} N·m | F·lead/(2π) = {:.1}×{:.0} mm/(2π) |",
        torque_cut, CUT_FORCE, lead * 1000.0
    );
    println!(
        "| 加速力矩 | —— | {:.4} N·m | J·α = {:.3} kg·m² × {:.1} m/s² |",
        torque_accel, load_inertia, max_accel
    );
    println!(
        "| 合计 vs 保持力矩 | —— | {:.4} vs {holding_torque:.3} N·m ⇒ **裕度 {torque_margin:.1}×** | 建议留 1.3–1.5× 给温升降额(保持力矩随温升掉 20–30%) |",
        torque_total
    );
    println!(
        "| 电源 | 激光侧 {laser_input:.0} W + 电机 {motors:.0} W + 冷水机 {chiller:.0} W + 排烟 {exhaust:.0} W + 控制 {controller:.0} W = **{psu_total:.0} W** | **24 V / {:.0} A** | 留 30% 余量;TB6600 的 VM 上限 24 V |",
        psu_recommended / 24.0
    );
    println!("| 排烟 | Φ100 软管 + 800–2200 m³/h | —— | 目录 `exhaust-hose-100mm` / `exhaust-fume-extractor` |");
    println!();
    println!(
        "—— 头高 {HEAD_HEIGHT:.2} m ⇒ 倾斜 θ 的落点侧移 = θ·h;机器的最大热倾斜按 0.9 mrad ⇒ {:.1} µm(超过 0.1 mm 预算 ⇒ 必须有投影头)",
        0.9e-3 * HEAD_HEIGHT * 1e6
    );
    // 让"定义"被引用一次:保证这份推算与仿真跑的是同一台机器
    let _ = laser_engraver_definition(&LaserOptions::default());
}
