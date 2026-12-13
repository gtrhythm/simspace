//! 零件接口/类型(第四层)—— 让"设计一个零件就能调用物理库"成立。
//!
//! ★ **这一层解决什么**:今天库条目靠**量名字符串**与零件对话
//!   (`theta` / `pos_target` / `contact_force` …)⇒ 新零件量名一变就接不上物理,
//!   复用被"命名巧合"卡死。本层给出一层**显式声明**的接口:
//!   **类型 = 一组标准量名 + 量纲 + 归属(member/pair)**。
//!   零件**显式声明**自己属于哪个类型 ⇒ 挂在该类型上的库条目自动成为它可用的物理。
//!
//! ★ **不做什么**(纪律,见 `docs/adr/0055-part-interfaces.md`):
//!   - **不做**自动推断零件类型(必须显式声明);
//!   - **不做**数量/拓扑推理;
//!   - **不改**扩展 C ABI、**不改**三动作与装载两阶段、**不新增**系统概念。
//!
//! ★ **量纲口径**:唯一真源是 `kernel-rs/src/units.rs` 的 `Dimension::parse`
//!   (基单位表 `BASE_UNITS` / 导出单位表 `DERIVED_UNITS` / 前缀表 `PREFIXES`)。
//!   ★ 框架词表里**没有弧度**(`kernel-rs/src/laser.rs:446` 已有同样的口径)
//!   ⇒ 角度按 SI 无量纲记 `1`;角速度记 `s^-1`;含 rad 的系数按 `rad≡1` 折算。
//!
//! ★ **两份定义必须一致**:
//!   - 本文件(`INTERFACES`)—— Rust 常量,供内核侧读;
//!   - `interfaces.json`(`INTERFACES_JSON`)—— 同一份定义的 JSON 孪生,供 Python 机检读。
//!   ⇒ **逐条一致性由 `tools/validate/check_interfaces.py` 核对**(不一致即红)。
//!
//! ★ **接线状态(2026-12-12 · 已接线)**:
//!   - `kernel-rs/src/lib.rs` **已**有 `pub mod interfaces;` ⇒ 本模块参与 crate 编译;
//!   - ★ **装载期执行挂接**已落地:`kernel-rs/src/loader.rs` 的「装载期执行挂接」一节
//!     读本文件的 `BINDINGS`(绑定表的 Rust 孪生)⇒ 成员声明了类型 ⇒ 装载器**自动生成**
//!     对应的函数声明 ⇒ 「设计一个零件就能调用物理」从**示意**变成**已实现行为**;
//!   - 绑定表孪生与 `models/interfaces.json` 的一致性由机检 **C1c** 核对(不一致即红)。
//!   ⇒ 独立自测(不依赖 crate 接线)仍然可用:
//!     `rustc --edition 2021 --crate-type lib kernel-rs/src/interfaces/mod.rs -o /tmp/libinterfaces.rlib`。

/// 归属模式:量挂在**某一个成员**上(可以是零件自己,也可以是它依赖的上下文成员)。
///
/// 出处口径:`kernel-rs/src/laser.rs:496`「框架的依赖图按(量名, 归属模式)建边」。
pub const SCOPE_MEMBER: &str = "member";

/// 归属模式:量挂在**成员对**上(两个成员之间的界面量,如间隙、接触力)。
pub const SCOPE_PAIR: &str = "pair";

/// 接口面的一条**标准量**:名字 + 量纲 + 归属。
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Quantity {
    /// 标准量名(库条目的 `reads`/`writes` 里的那个名字)。
    pub name: &'static str,
    /// 量纲(按 `kernel-rs/src/units.rs` 的 `Dimension::parse` 口径;`1` = 无量纲)。
    pub dimension: &'static str,
    /// 归属模式:`member` 或 `pair`。
    pub scope: &'static str,
}

/// 一个**零件类型**(= 一组标准量名 + 量纲 + 归属)。
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PartInterface {
    /// 类型 id(`rotary_axis` / `linear_axis` / `contact_body` / `heat_source`)。
    pub id: &'static str,
    /// 中文标题。
    pub title: &'static str,
    /// 该类型的默认归属(`member` 或 `pair`)。
    pub scope: &'static str,
    /// 量表。
    pub quantities: &'static [Quantity],
}

/// 全部零件类型(5 个;2026-12-12 起 +engrave_head,挂接缺口 ⑩ 闭合)。
pub const INTERFACES: &[PartInterface] = &[
    PartInterface {
        id: "rotary_axis",
        title: "旋转轴接口",
        scope: "member",
        quantities: &[
            Quantity { name: "theta", dimension: "1", scope: "member" },
            Quantity { name: "omega", dimension: "s^-1", scope: "member" },
            Quantity { name: "motor_omega", dimension: "s^-1", scope: "pair" },
            Quantity { name: "motor_omega_actual", dimension: "s^-1", scope: "pair" },
            Quantity { name: "motor_voltage", dimension: "kg*m^2/(A*s^3)", scope: "pair" },
            Quantity { name: "motor_kv", dimension: "kg*m^2/(A*s^2)", scope: "pair" },
            Quantity { name: "motor_r", dimension: "kg*m^2/(A^2*s^3)", scope: "pair" },
            Quantity { name: "limit_current", dimension: "A", scope: "pair" },
            Quantity { name: "motor_current", dimension: "A", scope: "pair" },
            Quantity { name: "stall_torque", dimension: "N*m", scope: "pair" },
            Quantity { name: "motor_torque", dimension: "N*m", scope: "pair" },
            Quantity { name: "gear_ratio", dimension: "1", scope: "pair" },
            Quantity { name: "motor_stalled", dimension: "1", scope: "pair" },
        ],
    },
    PartInterface {
        id: "linear_axis",
        title: "直线轴接口",
        scope: "member",
        quantities: &[
            Quantity { name: "pos_target", dimension: "m", scope: "member" },
            Quantity { name: "cmd_vel", dimension: "m/s", scope: "member" },
            Quantity { name: "prog_index", dimension: "1", scope: "member" },
            Quantity { name: "max_speed", dimension: "m/s", scope: "member" },
            Quantity { name: "max_accel", dimension: "m/s^2", scope: "member" },
            Quantity { name: "travel", dimension: "m", scope: "member" },
            Quantity { name: "lead", dimension: "m", scope: "member" },
            Quantity { name: "steps_per_rev", dimension: "1", scope: "member" },
            Quantity { name: "microsteps", dimension: "1", scope: "member" },
            Quantity { name: "backlash", dimension: "m", scope: "member" },
            Quantity { name: "pitch_err_ppm", dimension: "1", scope: "member" },
            Quantity { name: "thermal_coeff", dimension: "K^-1", scope: "member" },
            Quantity { name: "axial_compliance", dimension: "m/N", scope: "member" },
            Quantity { name: "cut_force", dimension: "N", scope: "member" },
            Quantity { name: "holding_torque", dimension: "N*m", scope: "member" },
            Quantity { name: "tilt_coupling", dimension: "m", scope: "member" },
            Quantity { name: "part_role", dimension: "1", scope: "member" },
            Quantity { name: "dir_state", dimension: "1", scope: "pair" },
            Quantity { name: "cam_sigma", dimension: "m", scope: "member" },
            Quantity { name: "head_temp", dimension: "K", scope: "member" },
            Quantity { name: "ambient_temp", dimension: "K", scope: "member" },
            Quantity { name: "tilt_x", dimension: "1", scope: "member" },
            Quantity { name: "tilt_meas_x", dimension: "1", scope: "member" },
            Quantity { name: "pos_act", dimension: "m", scope: "pair" },
            Quantity { name: "pos_prev", dimension: "m", scope: "pair" },
            Quantity { name: "backlash_err", dimension: "m", scope: "pair" },
            Quantity { name: "pitch_err", dimension: "m", scope: "pair" },
            Quantity { name: "thermal_err", dimension: "m", scope: "pair" },
            Quantity { name: "defl_err", dimension: "m", scope: "pair" },
            Quantity { name: "lost_err", dimension: "m", scope: "pair" },
            Quantity { name: "tilt_err", dimension: "m", scope: "pair" },
            Quantity { name: "err_total", dimension: "m", scope: "pair" },
            Quantity { name: "err_abs", dimension: "m", scope: "pair" },
            Quantity { name: "cam_obs", dimension: "m", scope: "pair" },
            Quantity { name: "cal_corr", dimension: "m", scope: "pair" },
            Quantity { name: "cal_new", dimension: "m", scope: "pair" },
            Quantity { name: "cal_resid", dimension: "m", scope: "pair" },
            Quantity { name: "cal_dist", dimension: "m", scope: "pair" },
            Quantity { name: "cal_interval", dimension: "m", scope: "pair" },
            Quantity { name: "cal_temp", dimension: "K", scope: "pair" },
            Quantity { name: "cal_temp_delta", dimension: "K", scope: "pair" },
        ],
    },
    PartInterface {
        id: "contact_body",
        title: "接触体接口",
        scope: "pair",
        quantities: &[
            Quantity { name: "nominal_gap", dimension: "m", scope: "pair" },
            Quantity { name: "seat_shift", dimension: "m", scope: "member" },
            Quantity { name: "stiffness", dimension: "N/m", scope: "member" },
            Quantity { name: "part_role", dimension: "1", scope: "member" },
            Quantity { name: "gap", dimension: "m", scope: "pair" },
            Quantity { name: "preload_force", dimension: "N", scope: "pair" },
            Quantity { name: "contact_limit", dimension: "m", scope: "pair" },
            Quantity { name: "contact_state", dimension: "1", scope: "pair" },
            Quantity { name: "contact_area", dimension: "m^2", scope: "pair" },
            Quantity { name: "normal_force", dimension: "N", scope: "pair" },
            Quantity { name: "target_friction", dimension: "1", scope: "pair" },
            Quantity { name: "friction_coeff", dimension: "1", scope: "pair" },
            Quantity { name: "slip", dimension: "m", scope: "pair" },
            Quantity { name: "contact_force", dimension: "N", scope: "pair" },
            Quantity { name: "contact_stiffness", dimension: "N/m", scope: "pair" },
            Quantity { name: "contact_length", dimension: "m", scope: "pair" },
            Quantity { name: "curvature_a", dimension: "m^-1", scope: "pair" },
            Quantity { name: "curvature_b", dimension: "m^-1", scope: "pair" },
            Quantity { name: "modulus_a", dimension: "Pa", scope: "pair" },
            Quantity { name: "modulus_b", dimension: "Pa", scope: "pair" },
            Quantity { name: "poisson_a", dimension: "1", scope: "pair" },
            Quantity { name: "poisson_b", dimension: "1", scope: "pair" },
            Quantity { name: "spring_len", dimension: "m", scope: "pair" },
            Quantity { name: "free_len", dimension: "m", scope: "pair" },
            Quantity { name: "spring_k", dimension: "N/m", scope: "pair" },
            Quantity { name: "spring_force", dimension: "N", scope: "pair" },
        ],
    },
    PartInterface {
        id: "heat_source",
        title: "热源接口",
        scope: "member",
        quantities: &[
            Quantity { name: "laser_power", dimension: "W", scope: "member" },
            Quantity { name: "beam_power", dimension: "W", scope: "member" },
            Quantity { name: "duty", dimension: "1", scope: "member" },
            Quantity { name: "thermal_res", dimension: "K/W", scope: "member" },
            Quantity { name: "thermal_tau", dimension: "s", scope: "member" },
            Quantity { name: "ambient_temp", dimension: "K", scope: "member" },
            Quantity { name: "head_temp", dimension: "K", scope: "member" },
            Quantity { name: "derate_start", dimension: "K", scope: "member" },
            Quantity { name: "derate_span", dimension: "K", scope: "member" },
            Quantity { name: "tilt_coef", dimension: "K^-1", scope: "member" },
            Quantity { name: "tilt_x", dimension: "1", scope: "member" },
            Quantity { name: "tilt_y", dimension: "1", scope: "member" },
        ],
    },
    PartInterface {
        id: "engrave_head",
        title: "激光加工头接口",
        scope: "member",
        quantities: &[
            Quantity { name: "beam_power", dimension: "W", scope: "member" },
            Quantity { name: "absorbance", dimension: "1", scope: "member" },
            Quantity { name: "feed_rate", dimension: "m/s", scope: "member" },
            Quantity { name: "beam_dia", dimension: "m", scope: "member" },
            Quantity { name: "thickness", dimension: "m", scope: "member" },
            Quantity { name: "engrave_energy", dimension: "J/m^2", scope: "member" },
            Quantity { name: "cut_energy", dimension: "J/m^2", scope: "member" },
            Quantity { name: "kerf_factor", dimension: "1", scope: "member" },
            Quantity { name: "energy_density", dimension: "J/m^2", scope: "member" },
            Quantity { name: "mark_depth", dimension: "m", scope: "member" },
            Quantity { name: "kerf", dimension: "m", scope: "member" },
        ],
    },
];

/// 同一份定义的 **JSON 孪生**(便于 Python 机检读)。
///
/// ★ 两处必须逐条一致 —— 由 `tools/validate/check_interfaces.py` 核对(不一致即红)。
pub const INTERFACES_JSON: &str = include_str!("interfaces.json");

// ---- 绑定表(类型 → 可用库条目)· Rust 常量孪生 --------------------------------
//
// ★ **为什么这里有一份 Rust 孪生**:`models/interfaces.json` 是**绑定表的真源**
//   (Lead 共享文件,装载器在运行期读不到仓库文件)⇒ 内核侧需要一份**编译期就位**的副本。
//   ⇒ 两处**必须逐条一致**,由 `tools/validate/check_interfaces.py` 的 **C1c** 核对
//   (不一致即红)⇒ 不会漂。
//
// ★ **装载器怎么用**(`kernel-rs/src/loader.rs` 的「装载期执行挂接」):
//   成员声明了类型 ⇒ 查本表 ⇒ 拿到该类型可用的库条目 `id@version`
//   ⇒ 再到库清单(`kernel-rs/src/fixtures.rs::library_manifest()`)取该条目的
//   **作用域 / 读集 / 写集** ⇒ 生成函数声明。

/// 一条绑定:**类型 → 可用库条目**。
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Binding {
    /// 类型 id(`rotary_axis` / `linear_axis` / `contact_body` / `heat_source`)。
    pub type_id: &'static str,
    /// 库条目 id(`gear.rotary_drive` …)。
    pub entry_id: &'static str,
    /// 库条目版本(`1.0`)。
    pub entry_version: &'static str,
}

impl Binding {
    /// 条目的 `id@version` 文本(绑定表与清单对账用)。
    pub fn ref_text(&self) -> String {
        format!("{}@{}", self.entry_id, self.entry_version)
    }
}

/// **绑定表**(类型 → 可用库条目;12 条)。
///
/// ★ 与 `models/interfaces.json` 的 `types[].entries[].ref` **逐条一致**(C1c 核对)。
pub const BINDINGS: &[Binding] = &[
    // rotary_axis
    Binding { type_id: "rotary_axis", entry_id: "gear.rotary_drive", entry_version: "1.0" },
    Binding { type_id: "rotary_axis", entry_id: "mech.motor", entry_version: "1.0" },
    // linear_axis
    Binding { type_id: "linear_axis", entry_id: "le.gcode_motion", entry_version: "1.0" },
    Binding { type_id: "linear_axis", entry_id: "le.axis_closed_loop", entry_version: "1.0" },
    // contact_body
    Binding { type_id: "contact_body", entry_id: "asm.preload", entry_version: "1.0" },
    Binding { type_id: "contact_body", entry_id: "asm.contact_eval", entry_version: "1.0" },
    Binding { type_id: "contact_body", entry_id: "asm.friction", entry_version: "1.0" },
    Binding { type_id: "contact_body", entry_id: "contact.stiffness", entry_version: "1.0" },
    Binding { type_id: "contact_body", entry_id: "mech.spring", entry_version: "1.0" },
    // heat_source
    Binding { type_id: "heat_source", entry_id: "le.laser_heat", entry_version: "1.0" },
    Binding { type_id: "heat_source", entry_id: "le.gantry_tilt", entry_version: "1.0" },
    // engrave_head
    Binding { type_id: "engrave_head", entry_id: "law.material_energy", entry_version: "1.0" },
];

/// 某个类型挂着的**全部条目**(按绑定表顺序)。
pub fn bindings_for(type_id: &str) -> Vec<&'static Binding> {
    BINDINGS.iter().filter(|b| b.type_id == type_id).collect()
}

/// 类型 id 在不在接口表里(装载器判「声明了没定义的类型」用)。
pub fn is_known_type(type_id: &str) -> bool {
    interface(type_id).is_some()
}

/// 一个量在某类型里的**归属模式**(member / pair);不在量表里 ⇒ `None`)。
pub fn quantity_scope(interface_id: &str, name: &str) -> Option<&'static str> {
    interface(interface_id)
        .and_then(|itf| itf.quantities.iter().find(|q| q.name == name))
        .map(|q| q.scope)
}

/// 按 id 找类型。
pub fn interface(id: &str) -> Option<&'static PartInterface> {
    INTERFACES.iter().find(|itf| itf.id == id)
}

/// 类型的全部标准量名。
pub fn quantity_names(id: &str) -> Vec<&'static str> {
    match interface(id) {
        Some(itf) => itf.quantities.iter().map(|q| q.name).collect(),
        None => Vec::new(),
    }
}

/// 这个类型里有没有这个量名(**挂接的判据**:条目的 reads/writes 必须在里面)。
pub fn has_quantity(interface_id: &str, name: &str) -> bool {
    match interface(interface_id) {
        Some(itf) => itf.quantities.iter().any(|q| q.name == name),
        None => false,
    }
}

/// 这个量的量纲(找不到 ⇒ `None`)。
pub fn quantity_dimension(interface_id: &str, name: &str) -> Option<&'static str> {
    interface(interface_id)
        .and_then(|itf| itf.quantities.iter().find(|q| q.name == name))
        .map(|q| q.dimension)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn there_are_five_types() {
        assert_eq!(INTERFACES.len(), 5);
        for id in [
            "rotary_axis", "linear_axis", "contact_body", "heat_source", "engrave_head",
        ] {
            assert!(interface(id).is_some(), "{} 必须在接口表里", id);
        }
    }

    #[test]
    fn quantity_names_are_unique_inside_a_type() {
        for itf in INTERFACES {
            let mut names: Vec<&str> = itf.quantities.iter().map(|q| q.name).collect();
            names.sort();
            let before = names.len();
            names.dedup();
            assert_eq!(before, names.len(), "{} 里有重名的量名", itf.id);
        }
    }

    #[test]
    fn every_quantity_has_dimension_and_scope() {
        for itf in INTERFACES {
            assert!(!itf.quantities.is_empty(), "{} 的量表不能是空壳", itf.id);
            for q in itf.quantities {
                assert!(!q.dimension.is_empty(), "{}.{} 缺量纲", itf.id, q.name);
                assert!(
                    q.scope == SCOPE_MEMBER || q.scope == SCOPE_PAIR,
                    "{}.{} 的归属模式非法:{}",
                    itf.id,
                    q.name,
                    q.scope
                );
            }
        }
    }

    #[test]
    fn the_json_twin_mentions_every_type_and_quantity() {
        // ★ 弱检查(真的一致性核对在 tools/validate/check_interfaces.py):
        //   这里只保证 JSON 孪生不是空文件、且包含每个类型与每个量名。
        assert!(INTERFACES_JSON.len() > 100, "JSON 孪生不该是空的");
        for itf in INTERFACES {
            assert!(
                INTERFACES_JSON.contains(&format!("\"{}\"", itf.id)),
                "JSON 孪生里没有类型 {}",
                itf.id
            );
            for q in itf.quantities {
                assert!(
                    INTERFACES_JSON.contains(&format!("\"{}\"", q.name)),
                    "JSON 孪生里没有量名 {}",
                    q.name
                );
            }
        }
    }

    #[test]
    fn lookup_helpers_answer() {
        assert!(has_quantity("rotary_axis", "theta"));
        assert!(!has_quantity("rotary_axis", "pos_target"));
        assert_eq!(quantity_dimension("linear_axis", "pos_target"), Some("m"));
        assert_eq!(quantity_dimension("linear_axis", "cmd_vel"), Some("m/s"));
        assert_eq!(quantity_names("heat_source").len(), 12);
        assert!(quantity_names("no_such_type").is_empty());
    }

    // ---- 绑定表(Rust 孪生)-------------------------------------------------

    #[test]
    fn every_binding_points_at_a_known_type() {
        assert!(!BINDINGS.is_empty(), "绑定表不能是空的");
        for binding in BINDINGS {
            assert!(
                is_known_type(binding.type_id),
                "绑定表引用了未定义的类型:{}",
                binding.type_id
            );
            assert!(!binding.entry_id.is_empty());
            assert!(!binding.entry_version.is_empty());
        }
    }

    #[test]
    fn every_type_has_at_least_one_binding() {
        for itf in INTERFACES {
            assert!(
                !bindings_for(itf.id).is_empty(),
                "类型 {} 一个条目都没有(空壳类型)",
                itf.id
            );
        }
    }

    #[test]
    fn bindings_are_unique_per_type() {
        for itf in INTERFACES {
            let mut refs: Vec<String> = bindings_for(itf.id)
                .iter()
                .map(|binding| binding.ref_text())
                .collect();
            let before = refs.len();
            refs.sort();
            refs.dedup();
            assert_eq!(before, refs.len(), "类型 {} 的绑定表里有重复条目", itf.id);
        }
    }

    #[test]
    fn quantity_scope_lookup_answers() {
        assert_eq!(quantity_scope("rotary_axis", "theta"), Some("member"));
        assert_eq!(quantity_scope("rotary_axis", "motor_omega"), Some("pair"));
        assert_eq!(quantity_scope("rotary_axis", "no_such_quantity"), None);
    }
}
