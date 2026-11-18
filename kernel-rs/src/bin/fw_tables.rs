//! 固件参数表:从**模型 + 零件目录**算出固件可以直接抄的两张表。
//!
//! ① **标定触发表**:距离触发 / 温度触发各多久触发一次(头的升温曲线 ⇒ 触发间隔会变长);
//! ② **工艺表**:材料 × 目标(雕刻/切透)× 可用功率 ⇒ **能走多快** + 切缝多宽。
//!
//! 用法:`fw_tables [--power W] [--feed-mm-s MM]`

use simspace_kernel::json::{self, Json};

/// 机器常数(与模型一致 —— 见 apps/laser-engraver/MODEL.md)
const BEAM_DIA: f64 = 5.0e-5; // m(光纤档标称光斑)
const ABSORBANCE: f64 = 0.35; // 木材对 1064 nm 的吸收率(工程估算)
const KERF_FACTOR: f64 = 1.6;
const THERMAL_TAU: f64 = 30.0; // s
const THERMAL_RISE: f64 = 30.0; // K(20 W 稳态温升)
const CAL_TEMP_DELTA: f64 = 2.0; // K
const CAL_INTERVAL: f64 = 0.05; // m

fn main() {
    let mut power = 20.0_f64;
    let mut feed_mm_s = 250.0_f64;
    let mut catalog_path = String::new();
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut index = 0;
    while index < args.len() {
        match args[index].as_str() {
            "--power" => {
                index += 1;
                power = args.get(index).and_then(|v| v.parse().ok()).unwrap_or(power);
            }
            "--catalog" => {
                index += 1;
                catalog_path = args.get(index).cloned().unwrap_or_default();
            }
            "--feed-mm-s" => {
                index += 1;
                feed_mm_s = args.get(index).and_then(|v| v.parse().ok()).unwrap_or(feed_mm_s);
            }
            other => {
                eprintln!("不认识的参数:{other}");
                return;
            }
        }
        index += 1;
    }
    let feed = feed_mm_s / 1000.0;

    // ---- ① 标定触发表 ----
    println!("## ① 标定触发表(头的升温曲线 ⇒ 触发间隔会变长)\n");
    println!("| 头温 ΔT(K) | 到达该温升的时刻(s) | 与上次触发的间隔(s) |");
    println!("|---|---|---|");
    let mut previous = 0.0;
    for step in 1..=15 {
        let rise = step as f64 * CAL_TEMP_DELTA;
        let ratio = 1.0 - rise / THERMAL_RISE;
        if ratio <= 0.0 {
            println!(
                "| {rise:.0} | ∞(稳态,不再触发) | —— |"
            );
            break;
        }
        let time = -THERMAL_TAU * ratio.ln();
        let gap = time - previous;
        println!("| {rise:.0} | {time:.2} | {gap:.2} |");
        previous = time;
    }
    println!();
    println!(
        "> ★ **温度触发会随升温变慢**,而且到了稳态(ΔT = {THERMAL_RISE:.0} K)就**再也不触发**\n\
         > ⇒ **温度触发只管「热起来的那一段」**;持续工作时的兜底是**距离触发**。\n\
         > ⇒ 距离触发:每 **{:.0} mm** 一次 ⇒ 在 {feed_mm_s:.0} mm/s 下 = **{:.2} s** 一次。",
        CAL_INTERVAL * 1000.0,
        (CAL_INTERVAL / feed) as f64
    );
    println!();

    // 机器的走刀上限(丝杠 0.3 m/s ⇒ 取 250 mm/s 留余量)
    let feed_cap_mm_s = 250.0_f64;

    // ---- ② 工艺表 ----
    println!(
        "## ② 工艺表(可用功率 {power:.0} W · 光斑 {:.0} µm · 吸收率 {ABSORBANCE} · 机器走刀上限 {feed_cap_mm_s:.0} mm/s)\n",
        BEAM_DIA * 1.0e6
    );
    println!("| 材料 | 目标 | 能量阈值(J/mm²) | 极限速度(mm/s) | 建议速度(mm/s) | 切缝(mm) |");
    println!("|---|---|---|---|---|---|");
    // 目录里的材料条目:名称 + 雕刻/切透能量密度区间(J/mm²)
    let mut materials: Vec<(String, (f64, f64), (f64, f64))> = Vec::new();
    if !catalog_path.is_empty() {
        if let Ok(text) = std::fs::read_to_string(&catalog_path) {
            if let Ok(catalog) = json::parse(&text) {
                if let Some(categories) = catalog.get("categories").and_then(|c| c.as_arr()) {
                    for category in categories {
                        if category.get("category").and_then(|v| v.as_str()) != Some("material") {
                            continue;
                        }
                        for item in category.get("items").and_then(|i| i.as_arr()).cloned().unwrap_or_default() {
                            let name = item
                                .get("name")
                                .and_then(|v| v.as_str())
                                .unwrap_or("")
                                .to_string();
                            let specs = item.get("specs").cloned().unwrap_or(Json::Null);
                            let pair = |key: &str| -> Option<(f64, f64)> {
                                let list = specs.get(key)?.as_arr()?.clone();
                                if list.len() != 2 {
                                    return None;
                                }
                                let lo = list[0].as_f64()?;
                                let hi = list[1].as_f64()?;
                                Some((lo, hi))
                            };
                            if let (Some(engrave), Some(cut)) = (
                                pair("engraving_energy_density_j_per_mm2"),
                                pair("cutthrough_energy_density_j_per_mm2"),
                            ) {
                                materials.push((name, engrave, cut));
                            }
                        }
                    }
                }
            }
        }
    }
    if materials.is_empty() {
        materials = vec![
            ("椴木板".to_string(), (0.05, 0.3), (0.5, 2.0)),
            ("桦木胶合板".to_string(), (0.1, 0.5), (0.8, 3.0)),
            ("MDF".to_string(), (0.2, 1.0), (1.5, 5.0)),
            ("亚克力 PMMA".to_string(), (0.3, 1.0), (1.5, 4.0)),
            ("碳纤维板 CFRP".to_string(), (1.0, 4.0), (5.0, 12.0)),
            ("阳极氧化铝".to_string(), (5.0, 20.0), (20.0, 60.0)),
        ];
    }
    for (name, engrave, cut) in materials {
        for (target, range) in [("雕刻", engrave), ("切透", cut)] {
            let threshold = range.0; // 取**下限**(能出效果的最省功率)
            let energy_j_per_m2 = threshold * 1.0e6;
            // E = P·A/(v·d) ⇒ v = P·A/(E·d)
            let limit = power * ABSORBANCE / (energy_j_per_m2 * BEAM_DIA);
            let max_feed = limit.min(feed_cap_mm_s / 1000.0);
            // 建议速度:取极限的 60%(留余量给热与光斑差异)
            let advised = max_feed * 0.6;
            // 切缝:kerf = d·1.6·sqrt(E/E_cut)(以该材料切透阈值为参考)
            let kerf = BEAM_DIA
                * KERF_FACTOR
                * (energy_j_per_m2 / (cut.0 * 1.0e6)).sqrt();
            let speed_cell = if limit > feed_cap_mm_s / 1000.0 {
                format!("{:.0} ⇒ **{:.0}**(机器上限)", limit * 1000.0, max_feed * 1000.0)
            } else {
                format!("{:.0}", limit * 1000.0)
            };
            println!(
                "| {name} | {target} | {threshold:.2} | {speed_cell} | {:.0} | {:.3} |",
                advised * 1000.0,
                kerf * 1000.0
            );
        }
    }
    println!();
    println!(
        "> 速度算式:`E = P·A/(v·d)` ⇒ `v = P·A/(E·d)`;切缝:`kerf = d·1.6·sqrt(E/E_cut)`(与模型 `le.laser_cut` 同一个式子)。\n\
         > ⚠ 吸收率取 {ABSORBANCE}(工程估算)⇒ **不同批材料的颜色/含水率会改这些数**,固件里应留「标定」步骤。\n\
         > ⚠ 能量阈值取目录区间的**下限**(最省功率的那一档)⇒ 实际要留余量。"
    );
    let _ = json::to_string_pretty(&Json::Null);
}
