//! `mat.constitutive@1.0` —— **塑性本构**(1D 刚塑性 + 线性各向同性硬化)(T2 逐帧积分)
//!
//! ## 定位(为什么是这个缺口)
//!
//! 框架的**弹性只有线性**(`mech.spring`:F = k(L − L₀))⇒ ⇒ 一切「**被压出痕**」的物理都表达不了:
//! 铅笔在纸上压出沟槽(残余变形)· 海绵加载-卸载有滞回 · 表面被磨掉(材料被推走)。
//! ⇒ 这是 ADR-0064 八案例反推的 **B 族(塑性/黏弹本构)**:3 条现象、横跨 3 个案例。
//!
//! ## 物理(1D)
//!
//! ```text
//! ① 弹性应变:εe = ε − εp
//! ② 试算应力:σ_trial = E · εe
//! ③ 屈服判别:|σ_trial| > σy ?
//! ④ 塑性流动(线性各向同性硬化):Δεp = (|σ_trial| − σy)/H · dt;εp ← εp + sign(σ_trial)·Δεp
//! ⑤ 实际应力:σ = E · (ε − εp)
//! ```
//!
//! ## 口径
//!
//! * 状态量 `plastic_strain` / `accumulated_plastic_strain` **自读自写**(路径依赖 ⇒
//!   不带历史就退化成线弹性;同 `mech.gear_ratio` 的 `last_dir`)。
//! * 输入用**独立命名**(`total_strain` 等)⇒ **不接** `mech.spring` 的长度量
//!   (长度⇒应变的换算依赖自由长度,而自由长度是**装置**的属性不是**材料**的)。
//! * `H ≤ 0` / `E ≤ 0` / `σy ≤ 0` ⇒ 报 `BAD_RESULT`(**不**当 0 处理 —— 那会把
//!   「没填材料参数」变成「材料没有强度」)。
//! * 卸载后残余应变 = 当前的 `plastic_strain` ⇒ 判据直接读它,不另设 `residual_strain`。
//! * ★ **粘弹不塞进本条目**(需内部变量 + 指数积分)⇒ 另立 `mat.viscoelastic`。
//! * ★ **出处诚实**:1D 线性各向同性硬化是**教科书模型**,本仓库**没有逐字权威出处**
//!   ⇒ 目录里 `authority = null`。
//!
//! 规格:[`docs/design/model-library/mat-constitutive.md`](../../docs/design/model-library/mat-constitutive.md)

use std::ffi::CString;

use crate::ext::{self, ExtView, SimspaceCallCtx, SimspaceOutcome};
use crate::json::{self, Json};

fn set_message(outcome: &mut SimspaceOutcome, message: &str) {
    let value = Json::Obj(vec![
        ("code".to_string(), Json::from_str("BAD_RESULT")),
        ("location".to_string(), Json::from_str("mat.constitutive")),
        ("reason".to_string(), Json::from_str(message)),
    ]);
    let text = crate::json::to_string(&value);
    let leaked = CString::new(text).unwrap_or_default();
    outcome.error_json = leaked.into_raw();
}

/// `mat.constitutive@1.0` —— 塑性本构(1D)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mat_constitutive(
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

    let strain_slot = match read("total_strain") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let modulus_slot = match read("elastic_modulus") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let yield_slot = match read("yield_stress") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let hardening_slot = match read("hardening_modulus") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let plastic_slot = match read("plastic_strain") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let accum_slot = match read("accumulated_plastic_strain") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_plastic = match write("plastic_strain") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_accum = match write("accumulated_plastic_strain") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_elastic = match write("elastic_strain") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_stress = match write("stress") {
        Ok(v) => v,
        Err(code) => return code,
    };

    let dt = view.step();
    for target in 0..view.target_count() {
        let strain = match view.read_value(strain_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let modulus = match view.read_value(modulus_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let yield_stress = match view.read_value(yield_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let hardening = match view.read_value(hardening_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let plastic = match view.read_value(plastic_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let accumulated = match view.read_value(accum_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };

        if !modulus.is_finite() || modulus <= 0.0 {
            set_message(
                &mut *outcome,
                "elastic_modulus 必须为正数(没填弹性模量 ⇒ 不可判;不许当 0 处理)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if !yield_stress.is_finite() || yield_stress <= 0.0 {
            set_message(&mut *outcome, "yield_stress 必须为正数(没填屈服强度 ⇒ 不可判)");
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if !hardening.is_finite() || hardening <= 0.0 {
            set_message(
                &mut *outcome,
                "hardening_modulus 必须为正数(H=0 是理想塑性 ⇒ 塑性应变会无限增长)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if !strain.is_finite() || !plastic.is_finite() || !accumulated.is_finite() {
            set_message(&mut *outcome, "应变/塑性应变不是有限数");
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }

        // ① 弹性应变 ② 试算应力
        let elastic = strain - plastic;
        let trial = modulus * elastic;
        // ③ 屈服判别 ④ 塑性流动(线性各向同性硬化)
        let mut plastic_new = plastic;
        let mut d_plastic = 0.0;
        if trial.abs() > yield_stress {
            d_plastic = (trial.abs() - yield_stress) / hardening * dt;
            plastic_new = plastic + if trial >= 0.0 { d_plastic } else { -d_plastic };
            // ★ **「流过头」的物理边界**:塑性应变不能超过**总应变**
            //   (材料压到零应变 ⇒ 再流就没几何意义了)⇒ 恒定夹持下塑性流动是**无界的**
            //   (蠕变)⇒ 不钳制 ⇒ εp 会超过 ε ⇒ 应力反号 ⇒ 数值荒谬。
            if strain > 0.0 && plastic_new > strain {
                plastic_new = strain;
            }
            if strain < 0.0 && plastic_new < strain {
                plastic_new = strain;
            }
            // 钳制后实际增量(供累积塑性应变用)
            d_plastic = (plastic_new - plastic).abs();
        }
        // ⑤ 实际应力(屈服后由硬化后的塑性应变承担)
        let stress = modulus * (strain - plastic_new);
        let accumulated_new = accumulated + d_plastic.abs();

        if view.write_value(w_plastic, target, plastic_new).is_err()
            || view.write_value(w_accum, target, accumulated_new).is_err()
            || view.write_value(w_elastic, target, elastic).is_err()
            || view.write_value(w_stress, target, stress).is_err()
        {
            set_message(&mut *outcome, "写塑性相关量失败");
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    ext::SIMSPACE_OK
}
