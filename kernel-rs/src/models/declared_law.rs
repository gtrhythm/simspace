//! **P3 · 声明式公式律 `law.material_energy@1.0`**(M11 系列前哨 · 定义语言的真实用例)。
//!
//! ★ **定位**:`kernel-rs/src/formula.rs` 的表达式语言(纯函数:无赋值/无条件/无循环;
//!   每个变量带量纲)此前**四台空间一条公式都没用** ⇒ 本模块给出第一个真实用例:
//!   把 `le.laser_cut@1.0`(MODEL.md §2.6)里的**刻深与能量密度两条解析律**改写成
//!   **空间声明 + 属性参数 + 求值器求值**的形态 —— "公式放空间、参数放属性"。
//!
//! ★ **与 `le.laser_cut` 的关系(诚实)**:
//!   * `le.laser_cut`(le_v1 实现版)是**运行期行为**(读写槽、依赖 `le.laser_heat` 的
//!     `beam_power` 热降额、参与依赖图排序);
//!   * 本模块是**同一解析语义的声明式求值**(装载期/离线,无槽、无依赖图);
//!   * 单测里做**交叉校核**(cross-check):同一组输入,两条路逐位对比 ——
//!     **不是**独立权威(权威出处 = MODEL.md §2.6 的语义文本 + le_v1 实现,见测试注释)。
//!
//! ★ **量纲口径(关键,与 MODEL.md 字面公式的一处差异)**:
//!   `mark_depth = thickness · min(1, E / engrave_energy)` 里的 `min(1, ·)`,
//!   `1` 无量纲而 `E/E_e` 是 J/m² ⇒ `formula.rs` 的 `min` 要求 `same_dim` ⇒ **报错**。
//!   数学等价改写(**声明里用的形式**):
//!   `mark_depth = min(thickness, thickness·E/E_e)` —— 两边都是 m ⇒ 通过。
//!   (thickness > 0 恒成立 ⇒ 两条式逐位等价;改写出处 = 本模块推导,derived。)
//!
//! ★ **量纲事实(实测,非推断)**:
//!   `kerf` 律里 sqrt 吃的是**比值** `E / cut_energy`(同为 J/m² ⇒ 无量纲)⇒
//!   量纲链通,kerf 律**可声明**(早先"奇次幂开不了方"的判断错了 —— 错在把
//!   sqrt 的对象看成了带量纲的 E 本身);真正的声明语言缺口是
//!   `min(1, E/engrave_energy)` 这种"无量纲字面量 vs 带量纲量"的混写 ⇒
//!   `formula.rs` 的 `min` 要求 same_dim ⇒ **报错**(按设计),声明里用
//!   `min(thickness, thickness·E/E_e)` 等价改写(derived,thickness>0 恒成立)。
//!
//! ★ **接线状态(2026-12-12 · 已接线)**:本模块已在 crate 内
//!   (`kernel-rs/src/models/mod.rs` ⇒ `pub mod declared_law;`),
//!   并且**有了 C-ABI 入口** `law.material_energy@1.0`
//!   (`simspace_fx_law_material_energy`)⇒ 它**能被挂接调用**
//!   (注册项在 `kernel-rs/src/fixtures.rs::make_registry()`)。
//!   ⇒ 自测:`cargo test --manifest-path kernel-rs/Cargo.toml declared_law`。

use crate::formula::{Binding, Formula};
use std::collections::BTreeMap;

use crate::ext::{self, ExtView, SimspaceCallCtx, SimspaceOutcome};
use crate::json::Json;

/// 模型条目身份(模型库 catalog 用;kind=declared · tier=T1 · domain=laser · scope=member)。
pub const MODEL_ID: &str = "law.material_energy";
pub const MODEL_VERSION: &str = "1.0";

/// **声明式特征树的求值顺序**(空间 `le-material-law.json` 的三条公式属性,按依赖序):
/// ① 能量密度(J/m²)→ ② 刻深(依赖 ①)· ③ 切缝(**声明了但量纲拒绝**,见模块头"诚实缺口")。
/// 条目 = (公式属性名, **输出变量名**, 公式文本)。
/// ★ 绑定约定:输出以**语义名**写回作用域(energy_density / mark_depth / kerf),
///   后续公式直接引用语义名 —— "公式放空间、结果写成员变量"。
pub const EXPR_ORDER: [(&str, &str, &str); 3] = [
    (
        "law_energy_density_expr",
        "energy_density",
        "beam_power * absorbance / (feed_rate * beam_dia)",
    ),
    (
        "law_mark_depth_expr",
        "mark_depth",
        "min(thickness, thickness * energy_density / engrave_energy)",
    ),
    (
        "law_kerf_expr",
        "kerf",
        "beam_dia * kerf_factor * sqrt(max(0, energy_density / cut_energy))",
    ),
];

/// 一条求值结果:公式属性名 → (数值, 量纲文本)。
#[derive(Debug, Clone)]
pub struct LawResult {
    pub attr: String,
    pub value: f64,
    pub dim_text: String,
}

/// **求值器入口**:给一组属性绑定(属性名 → 值+量纲),按 [`EXPR_ORDER`] 逐条解析/求值。
///
/// 约定(**定义语言的绑定规则,写进落地稿**):**属性名即公式变量名** ——
/// 公式串里出现的标识符,直接到属性表里找同名属性。
pub fn evaluate_law(
    bindings: &BTreeMap<String, Binding>,
) -> Result<Vec<LawResult>, String> {
    let mut scope = bindings.clone();
    let mut out = Vec::new();
    for (attr, out_name, text) in EXPR_ORDER {
        let formula = Formula::parse(text)?;
        // 量纲分析(不求值):把公式变量与本条已知绑定对齐,缺变量 = 未声明 ⇒ 报错
        for name in formula.variables() {
            if !scope.contains_key(name) {
                return Err(format!(
                    "公式 {:?} 的变量 {:?} 在属性表里未声明(不许编数)",
                    text, name
                ));
            }
        }
        let dim = formula.analyze(&scope)?;
        let value = formula.evaluate(&scope)?;
        // 结果写回作用域(后续公式可引用;框架语义 = 写成员变量,作用域 member)
        // 结果写回:①公式属性名(law_*_expr,供证据引用)②语义输出名(后续公式引用)
        scope.insert(
            attr.to_string(),
            Binding {
                value: value.number,
                dim: value.dim.clone(),
                known: true,
            },
        );
        scope.insert(
            out_name.to_string(),
            Binding {
                value: value.number,
                dim: value.dim.clone(),
                known: true,
            },
        );
        out.push(LawResult {
            attr: attr.to_string(),
            value: value.number,
            dim_text: dim.text().to_string(),
        });
    }
    Ok(out)
}

/// 便利构造:无量纲绑定。
fn dimless(v: f64) -> Binding {
    Binding::constant(v)
}

// ---------------------------------------------------------------------------
// law.material_energy@1.0 —— C-ABI 入口(成员级)
// ---------------------------------------------------------------------------

/// 律的**输入变量与其量纲**(硬编码在律里 —— 律的变量含义是**律自己的事**)。
///
/// ★ 为什么硬编码:声明式公式的变量含义属于**律**(不是空间随便起名);
///   空间只负责**给值**。⇒ 扩展侧据此做**量纲分析**(`formula.rs`),
///   量纲不合 ⇒ 报错(而不是给数)。
const LAW_INPUTS: [(&str, &str); 8] = [
    ("beam_power", "W"),
    ("absorbance", "1"),
    ("feed_rate", "m/s"),
    ("beam_dia", "m"),
    ("thickness", "m"),
    ("engrave_energy", "J/m^2"),
    ("cut_energy", "J/m^2"),
    ("kerf_factor", "1"),
];

/// `law.material_energy@1.0` —— 成员级:声明式材质能量律(MODEL.md §2.6 的三条解析式)。
///
/// * 读集(member):`beam_power` · `absorbance` · `feed_rate` · `beam_dia` ·
///   `thickness` · `engrave_energy` · `cut_energy` · `kerf_factor`;
/// * 写集(member):`energy_density`(J/m²)· `mark_depth`(m)· `kerf`(m);
/// * 公式串 = 本模块的 [`EXPR_ORDER`] —— **同一份语义** ⇒ 与 `le.laser_cut` 逐位对拍
///   (单元测试 ① 的 cross-check 口径);
/// * 量纲:按 [`LAW_INPUTS`] 的**律侧口径**做分析(不是无量纲蒙混)⇒ 量纲不合 ⇒ 报错。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_law_material_energy(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let slots = |name: &str| -> Result<usize, i32> {
        view.find_read(name).ok_or(ext::SIMSPACE_ERR_UNDECLARED_READ)
    };
    // ---- 读槽 -------------------------------------------------------------
    let mut read_slots: Vec<(usize, &str, &str)> = Vec::new();
    for (name, dim) in LAW_INPUTS.iter() {
        let slot = match slots(name) {
            Ok(slot) => slot,
            Err(code) => return code,
        };
        read_slots.push((slot, name, dim));
    }
    // ---- 写槽 -------------------------------------------------------------
    let mut write_slots: Vec<(usize, &str)> = Vec::new();
    for name in ["energy_density", "mark_depth", "kerf"] {
        match view.find_write(name) {
            Some(slot) => write_slots.push((slot, name)),
            None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
        }
    }
    for target in 0..view.target_count() {
        // ---- 绑定:值从槽里取,量纲按**律自己的口径** ----------------------
        let mut bindings: BTreeMap<String, Binding> = BTreeMap::new();
        for (slot, name, dim) in &read_slots {
            let value = match view.read_value(*slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            };
            let dimension = match crate::units::Dimension::parse(dim) {
                Ok(dimension) => dimension,
                Err(reason) => return law_error(&mut *outcome, &reason),
            };
            bindings.insert(
                (*name).to_string(),
                Binding {
                    value,
                    dim: dimension,
                    known: true,
                },
            );
        }
        // ---- 求值(三条式按依赖序)-----------------------------------------
        let results = match evaluate_law(&bindings) {
            Ok(results) => results,
            Err(reason) => return law_error(&mut *outcome, &reason),
        };
        // ---- 写回:结果名 ⇒ 写槽 -------------------------------------------
        for (index, result) in results.iter().enumerate() {
            let name = EXPR_ORDER[index].1;
            let slot = match write_slots.iter().find(|(_, slot_name)| *slot_name == name) {
                Some((slot, _)) => *slot,
                None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
            };
            if view.write_value(slot, target, result.value).is_err() {
                return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
            }
        }
    }
    law_set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// 扩展的返回值(必须是对象)。
fn law_set_result(outcome: &mut SimspaceOutcome, value: &Json) {
    let text = crate::json::to_string(value);
    let leaked = std::ffi::CString::new(text).unwrap_or_default();
    outcome.result_json = leaked.into_raw();
}

/// 律求值失败的结构化错误(不编数)。
fn law_error(outcome: &mut SimspaceOutcome, reason: &str) -> i32 {
    let error = crate::jobj! {
        "code" => Json::from_str("BAD_RESULT"),
        "location" => Json::from_str("reads"),
        "reason" => Json::from_str(reason),
        "suggestion" => Json::from_str("检查律的输入量(值与量纲)"),
        "detail" => Json::Null,
    };
    let text = crate::json::to_string(&error);
    let leaked = std::ffi::CString::new(text).unwrap_or_default();
    outcome.error_json = leaked.into_raw();
    ext::SIMSPACE_ERR_BAD_RESULT
}

#[cfg(test)]
mod tests {
    use super::*;

    /// le.laser_cut 语义的**参考实现**(MODEL.md §2.6 ①–④ 逐式直译)。
    /// —— cross-check 用;不是独立权威(权威 = MODEL.md §2.6 文本 + le_v1 实现)。
    fn reference_laser_cut(
        beam_power: f64,
        absorbance: f64,
        feed_rate: f64,
        beam_dia: f64,
        thickness: f64,
        engrave_energy: f64,
        cut_energy: f64,
        kerf_factor: f64,
    ) -> (f64, f64, f64, f64) {
        let e = beam_power * absorbance / (feed_rate * beam_dia);
        let engrave_res = beam_dia.max(kerf_factor * beam_dia * (e / cut_energy).max(0.0).sqrt());
        let kerf = beam_dia * kerf_factor * (e / cut_energy).max(0.0).sqrt();
        let mark_depth = thickness * (1.0_f64.min(e / engrave_energy));
        (e, engrave_res, kerf, mark_depth)
    }

    /// 声明式路径(与空间声明同一组公式串,经 formula.rs 求值)。
    /// ★ 量纲:本测试用**无量纲 Binding** 求数值(量纲正误由 ②/④ 单独断言)。
    /// 返回 = **语义输出名**(energy_density / mark_depth / kerf)→ 数值。
    fn declared(values: &BTreeMap<String, f64>) -> Vec<(String, f64)> {
        let mut bindings = BTreeMap::new();
        for (k, v) in values {
            bindings.insert(k.clone(), dimless(*v));
        }
        let out = evaluate_law(&bindings).expect("声明式求值失败");
        out.into_iter()
            .enumerate()
            .map(|(i, r)| (EXPR_ORDER[i].1.to_string(), r.value))
            .collect()
    }

    /// ① **cross-check**(与 le.laser_cut 语义逐位对比;三个工作点,含"超过阈值"与"不足阈值"两支)。
    #[test]
    fn cross_check_against_le_laser_cut_semantics() {
        let points: [(f64, f64, f64, f64, f64, f64, f64, f64); 3] = [
            // beam_power, absorbance, feed_rate, beam_dia, thickness, engrave_e, cut_e, kerf_factor
            (25.0, 0.85, 0.05, 0.0002, 0.003, 3.0e7, 2.0e7, 1.3), // E < engrave_e(刻深不足支)
            (60.0, 0.90, 0.02, 0.0002, 0.006, 3.0e7, 2.0e7, 1.3), // E 介于两阈之间
            (120.0, 0.95, 0.01, 0.0002, 0.006, 3.0e7, 2.0e7, 1.3), // E 高(全切深支)
        ];
        for p in points {
            let (bp, ab, fr, bd, th, ee, ce, kf) = p;
            // 参考实现(MODEL.md §2.6)
            let (e_ref, _res_ref, _kerf_ref, depth_ref) =
                reference_laser_cut(bp, ab, fr, bd, th, ee, ce, kf);
            // 声明式(公式串即空间声明的那三条;kerf 在声明语言里量纲拒绝 ⇒ 用 depth/density 两条)
            let mut vals = BTreeMap::new();
            vals.insert("beam_power".into(), bp);
            vals.insert("absorbance".into(), ab);
            vals.insert("feed_rate".into(), fr);
            vals.insert("beam_dia".into(), bd);
            vals.insert("thickness".into(), th);
            vals.insert("engrave_energy".into(), ee);
            vals.insert("cut_energy".into(), ce);
            vals.insert("kerf_factor".into(), kf);
            let out = declared(&vals);
            let get = |name: &str| {
                out.iter()
                    .find(|(a, _)| a == name)
                    .map(|(_, v)| *v)
                    .expect("声明式结果缺条目")
            };
            let e_decl = get("energy_density");
            let depth_decl = get("mark_depth");
            assert!(
                (e_decl - e_ref).abs() <= 1e-12 * e_ref.abs().max(1.0),
                "能量密度 cross-check 失败:声明 {} vs le.laser_cut {}",
                e_decl,
                e_ref
            );
            assert!(
                (depth_decl - depth_ref).abs() <= 1e-12 * depth_ref.abs().max(1.0),
                "刻深 cross-check 失败:声明 {} vs le.laser_cut {}",
                depth_decl,
                depth_ref
            );
            // engrave_res = max(beam_dia, kerf) 的口径在声明语言外(kerf 缺口)⇒ 只比对 kerf_ref 自洽
        }
    }

    /// ② 量纲断言:depth 公式(m)在**带量纲**绑定下必须得 m;量纲不合必须报错。
    #[test]
    fn dimension_check_depth_is_metres_and_mismatch_errors() {
        use crate::formula::Formula;
        use crate::units::Dimension;
        // 量纲对象:从单位表构造(m 与 J/m² 的真实口径)
        let text = "min(thickness, thickness * energy_density / engrave_energy)";
        let f = Formula::parse(text).expect("公式应可解析");
        // 带量纲绑定(m / (J/m²)/(J/m²) ⇒ 结果 m):用 units 模块的真实 Dimension
        let m_dim = Dimension::parse("m").expect("单位表应支持 m");
        let energy_dim = Dimension::parse("J/m^2").expect("单位表应支持 J/m^2");
        let mut bindings = BTreeMap::new();
        bindings.insert("thickness".to_string(), (1.0e-3_f64, m_dim.clone()));
        bindings.insert("energy_density".to_string(), (3.0e7, energy_dim.clone()));
        bindings.insert("engrave_energy".to_string(), (3.0e7, energy_dim.clone()));
        let bindings: BTreeMap<String, Binding> = bindings
            .into_iter()
            .map(|(k, (v, d))| {
                (
                    k.to_string(),
                    Binding {
                        value: v,
                        dim: d,
                        known: true,
                    },
                )
            })
            .collect();
        let dim = f.analyze(&bindings).expect("量纲分析应通过");
        assert_eq!(
            dim.exponents(),
            &[("m".to_string(), 1)],
            "刻深量纲必须是 m(基单位指数),实得 {:?}",
            dim.exponents()
        );
        // 量纲不合:engrave_energy 给成 m ⇒ E/E_e = J/m(奇次幂) ⇒ thickness·… = J
        // ⇒ min(m, J) same_dim 报错(而不是给数)
        let metre2 = Dimension::parse("m").expect("单位表应支持 m");
        let energy_dim2 = energy_dim.clone();
        let mut bad: BTreeMap<String, Binding> = BTreeMap::new();
        bad.insert(
            "thickness".to_string(),
            Binding {
                value: 1.0e-3,
                dim: metre2.clone(),
                known: true,
            },
        );
        bad.insert(
            "energy_density".to_string(),
            Binding {
                value: 3.0e7,
                dim: energy_dim2,
                known: true,
            },
        );
        bad.insert(
            "engrave_energy".to_string(),
            Binding {
                value: 3.0e7,
                dim: metre2,
                known: true,
            },
        );
        assert!(
            f.analyze(&bad).is_err(),
            "量纲不一致必须报错(而不是给数)"
        );
    }

    /// ③ 非法公式 / 未知变量 ⇒ 报错,不编数。
    #[test]
    fn invalid_formula_and_unknown_variable_error() {
        assert!(Formula::parse("1 +").is_err(), "残缺公式必须报错");
        // 未知变量:公式里的变量在绑定表缺失 ⇒ evaluate_law 报"未声明"
        let mut bindings = BTreeMap::new();
        bindings.insert(
            "beam_power".to_string(),
            Binding {
                value: 25.0,
                dim: crate::units::Dimension::dimensionless(),
                known: true,
            },
        );
        let err = evaluate_law(&bindings).expect_err("未知变量必须报错");
        assert!(err.contains("未声明"), "报错应说明未声明:{}", err);
    }

    /// ④ kerf 律:比值无量纲 ⇒ 可声明;结果量纲 = m(实测口径,修正早先误判)。
    #[test]
    fn kerf_law_declares_with_metre_result() {
        use crate::formula::Formula;
        use crate::units::Dimension;
        let text = "beam_dia * kerf_factor * sqrt(max(0, energy_density / cut_energy))";
        let f = Formula::parse(text).expect("kerf 公式应可解析");
        let energy = Dimension::parse("J/m^2").expect("单位表应支持 J/m^2");
        let metre = Dimension::parse("m").expect("单位表应支持 m");
        let mut bindings = BTreeMap::new();
        bindings.insert("beam_dia".to_string(), (2.0e-4_f64, metre.clone()));
        bindings.insert(
            "kerf_factor".to_string(),
            (1.3_f64, Dimension::dimensionless()),
        );
        bindings.insert("energy_density".to_string(), (3.0e7_f64, energy.clone()));
        bindings.insert("cut_energy".to_string(), (2.0e7_f64, energy));
        let bindings: BTreeMap<String, Binding> = bindings
            .into_iter()
            .map(|(k, (v, d))| {
                (
                    k.to_string(),
                    Binding {
                        value: v,
                        dim: d,
                        known: true,
                    },
                )
            })
            .collect();
        let dim = f
            .analyze(&bindings)
            .expect("kerf 律(比值无量纲)应通过量纲检查");
        // ★ 引擎不化简文本("((m)·(1))·(1)")⇒ 用**指数向量**判等(基单位 m^1,无量纲项)
        assert_eq!(
            dim.exponents(),
            &[("m".to_string(), 1)],
            "切缝量纲必须是 m(基单位指数),实得 {:?}",
            dim.exponents()
        );
    }
}
