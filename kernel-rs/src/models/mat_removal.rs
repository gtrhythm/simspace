//! `mat.removal@1.0` —— **材料去除 + 转移 + 碎屑**(Archard 磨损律 + 粘附转移)(T2 逐帧积分)
//!
//! ## 定位(为什么是这个缺口)
//!
//! ADR-0064 的八案例反推(`models/physics-cases.json`)把 32 条「需新条目」聚成七族,
//! 其中**覆盖面最广的一族是「A 材料去除 + 转移」**:8 条现象、横跨 **5 个案例**——
//! 激光切木板的烧蚀/切屑 · 橡皮擦的磨削去除与铅粉转移 · 铅笔的石墨转移 ·
//! 轮胎的胎面磨损 · 海绵的表面磨损。⇒ **一个条目吃掉一族**。
//!
//! ## 物理
//!
//! ```text
//! ① Archard 磨损律:ΔV = k · F · v_slip · dt / H
//!      k 磨损系数(无量纲,材料对)· F 法向力(N)· v_slip 滑移速度(m/s)· H 硬度(Pa)· dt 步长(s)
//! ② 转移:去掉的部分里,粘走的那一份 = adhesion_coefficient · ΔV
//! ③ 碎屑:留在原处的 = ΔV − 粘走的那份
//! ④ 磨损深度:wear_depth = 累计去除体积 / 接触面积
//! ```
//!
//! ## 口径与边界
//!
//! * 状态量 **`removed_volume` 自读自写**(累计)⇒ 磨损是**时间积分**的结果 ⇒ **tier = T2**
//!   (步长 dt 由扩展视图给:`view.step()` ⇒ **不改扩展 ABI**)。
//! * `hardness ≤ 0` ⇒ 报 `BAD_RESULT`(**不**当 0 处理 —— 那会把"没填硬度"变成"不磨损")。
//! * `adhesion_coefficient ∉ [0,1]` ⇒ 报 `BAD_RESULT`。
//! * 无接触(法向力或滑移为零)⇒ ΔV = 0;`contact_area ≤ 0` ⇒ `wear_depth` 写 0(无接触 ⇒ 无磨损深度)。
//! * ★ 本条目**不改几何**:几何随状态演化属**机制缺口**(`geometry-evolution`,ADR-0064 §4 G 族)
//!   ⇒ 本条目只**报量**(去除体积 / 转移质量 / 碎屑 / 磨损深度)。
//! * ★ **出处诚实**:Archard 磨损律是**经典工程模型**,本仓库**没有逐字权威出处**
//!   ⇒ 目录里 `authority = null` ⇒ 计入「无独立权威出处」那一栏(不是"已对拍")。
//!
//! 规格与八案例对照:[`docs/design/model-library/segmented-abstraction.md`](../../docs/design/model-library/segmented-abstraction.md) §4 A 族。

use std::ffi::CString;

use crate::ext::{self, ExtView, SimspaceCallCtx, SimspaceOutcome};
use crate::json::{self, Json};

/// 把错误写进 outcome(简化写法,与 `heat_from_power.rs` 同口径)。
fn set_message(outcome: &mut SimspaceOutcome, message: &str) {
    let value = Json::Obj(vec![
        ("code".to_string(), Json::from_str("BAD_RESULT")),
        ("location".to_string(), Json::from_str("mat.removal")),
        ("reason".to_string(), Json::from_str(message)),
    ]);
    let text = crate::json::to_string(&value);
    let leaked = CString::new(text).unwrap_or_default();
    outcome.error_json = leaked.into_raw();
}

/// `mat.removal@1.0` —— 材料去除 + 转移 + 碎屑。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mat_removal(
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

    let force_slot = match read("wear_normal_force") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let slip_slot = match read("slip_velocity") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let hardness_slot = match read("hardness") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let wear_slot = match read("wear_coefficient") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let adhesion_slot = match read("adhesion_coefficient") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let density_slot = match read("density") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let area_slot = match read("wear_contact_area") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let removed_slot = match read("removed_volume") {
        Ok(v) => v,
        Err(code) => return code,
    };
    // ★ `transferred_mass` **自读自写**(累积)⇒ 与 `removed_volume` **同口径**
    //   (第一版只写本步值 ⇒ 与累计去除体积对不上 ⇒ 手算核对差 6000 倍 ⇒ 已修)
    let transferred_slot = match read("transferred_mass") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_removed = match write("removed_volume") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_transferred = match write("transferred_mass") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_debris = match write("debris_volume") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_depth = match write("wear_depth") {
        Ok(v) => v,
        Err(code) => return code,
    };

    let dt = view.step();
    for target in 0..view.target_count() {
        let force = match view.read_value(force_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let slip = match view.read_value(slip_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let hardness = match view.read_value(hardness_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let wear_k = match view.read_value(wear_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let adhesion = match view.read_value(adhesion_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let density = match view.read_value(density_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let area = match view.read_value(area_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let removed_before = match view.read_value(removed_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let transferred_before = match view.read_value(transferred_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };

        if !hardness.is_finite() || hardness <= 0.0 {
            set_message(
                &mut *outcome,
                "hardness 必须为正数(没填硬度 ⇒ 不可判;不许当 0 处理)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if !adhesion.is_finite() || !(0.0..=1.0).contains(&adhesion) {
            set_message(
                &mut *outcome,
                "adhesion_coefficient 必须落在 [0, 1](0 = 全部碎掉,1 = 全部粘走)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if !wear_k.is_finite() || wear_k < 0.0 {
            set_message(&mut *outcome, "wear_coefficient 必须是非负有限数");
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if !density.is_finite() || density <= 0.0 {
            set_message(&mut *outcome, "density 必须为正数(转移质量要用它换算)");
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }

        // ① Archard:ΔV = k·F·v·dt/H
        let d_volume = wear_k * force.abs() * slip.abs() * dt / hardness;
        if !d_volume.is_finite() || d_volume < 0.0 {
            set_message(&mut *outcome, "去除体积不是有限非负数");
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        // ② 转移:粘走的那一份
        let transferred_volume = adhesion * d_volume;
        let transferred_mass = transferred_before + density * transferred_volume;
        // ③ 碎屑:留在原处的
        let debris_volume = d_volume - transferred_volume;
        // ④ 累计与磨损深度
        let removed_after = removed_before + d_volume;
        let wear_depth = if area > 0.0 { removed_after / area } else { 0.0 };

        if view.write_value(w_removed, target, removed_after).is_err()
            || view.write_value(w_transferred, target, transferred_mass).is_err()
            || view.write_value(w_debris, target, debris_volume).is_err()
            || view.write_value(w_depth, target, wear_depth).is_err()
        {
            set_message(&mut *outcome, "写磨损相关量失败");
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    ext::SIMSPACE_OK
}
