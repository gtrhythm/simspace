//! 用例生成器(**开发工具**)。
//!
//! 用例 JSON 是**冻结产物**;这个生成器只是让"改一处、重新生成"变得容易。
//! 生成出来的 `conformance/cases/*.json` 是**语言中立的** —— 两边都只读 JSON。
//!
//! ```bash
//! cargo run --release --manifest-path kernel-rs/Cargo.toml --bin gen_cases
//! cargo run --release --manifest-path kernel-rs/Cargo.toml --bin gen_cases -- --only m1
//! ```
//!
//! ⚠ 生成器**不依赖任何第三方库**(ADR-0040:内核零第三方依赖)⇒ 用 crate 自己的
//! [`json`] + [`jobj!`] 写用例。
//!
//! 依据:docs/design/cleanup-rust-only.md §2.3(用例可再生)· §3 Step 5。

use std::path::{Path, PathBuf};

use simspace_kernel::json::{self, Json};
use simspace_kernel::jobj;
use simspace_kernel::laser;
use simspace_kernel::scenario::{
    self, FrictionOptions, HybridOptions, MultiRateOptions, Options, RadiatorOptions,
    ReconnectOptions, TemporalOptions,
};

// ---- 小工具 -------------------------------------------------------------------

fn i(value: i64) -> Json {
    Json::from_i64(value)
}

fn f(value: f64) -> Json {
    Json::from_f64(value)
}

fn b(value: bool) -> Json {
    Json::Bool(value)
}

fn arr(items: Vec<Json>) -> Json {
    Json::Arr(items)
}

fn strs(items: &[&str]) -> Json {
    Json::Arr(items.iter().map(|item| Json::from_str(item)).collect())
}

fn ints(items: &[i64]) -> Json {
    Json::Arr(items.iter().map(|item| Json::from_i64(*item)).collect())
}

/// `{"id": ..., "version": "1.0"}` —— 扩展/来源的身份。
fn ident(id: &str) -> Json {
    jobj! {
        "id" => Json::from_str(id),
        "version" => Json::from_str("1.0"),
    }
}

/// 读集 / 写集:`[{"name": ..., "mode": ...}]`。
fn quantities(items: &[(&str, &str)]) -> Json {
    scenario::quantity_list(items)
}

/// 判据 / 函数的读集与写集(与 `scenario::quantity_list` 同形)。
fn scope_member() -> Json {
    jobj! {
        "kind" => Json::from_str("member"),
        "predicate" => jobj! { "op" => Json::from_str("always") },
    }
}

// ---- 小场景 -------------------------------------------------------------------

/// 最小空间:`members` 个成员 · 一个函数写 `slot` · 一个判据读它。
fn minimal_definition(members: usize, max_steps: i64, max_substeps: i64, record_mode: &str) -> Json {
    let mut member_list: Vec<Json> = Vec::new();
    for index in 0..members {
        member_list.push(jobj! {
            "id" => Json::from_str(&format!("m{}", index)),
            "pose" => jobj! {
                "position" => arr(vec![
                    f(index as f64), f(0.0), f(0.0),
                ]),
            },
            "env_accept" => strs(&["inertial"]),
            "vars" => jobj! {
                "slot" => jobj! {
                    "dim" => Json::from_str("m"),
                    "value" => f(0.0),
                },
            },
            "attrs" => jobj! {
                "label" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_str("x"),
                    "source" => ident("conf.src"),
                },
            },
        });
    }
    let record_policy = if record_mode == "sampled" {
        jobj! {
            "mode" => Json::from_str(record_mode),
            "block_size" => i(8),
            "sample_every" => i(2),
        }
    } else {
        jobj! {
            "mode" => Json::from_str(record_mode),
            "block_size" => i(8),
        }
    };
    jobj! {
        "members" => arr(member_list),
        "functions" => arr(vec![jobj! {
            "id" => Json::from_str("setter"),
            "impl" => ident("conf.setter"),
            "scope" => scope_member(),
            "reads" => arr(Vec::new()),
            "writes" => quantities(&[("slot", "member")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        }]),
        "attributes" => arr(vec![jobj! {
            "name" => Json::from_str("limit"),
            "owner" => jobj! { "member" => Json::from_str("m0") },
            "dim" => Json::from_str("m"),
            "value" => f(1.0),
            "source" => ident("conf.src"),
        }]),
        "criteria" => arr(vec![jobj! {
            "id" => Json::from_str("slot_ok"),
            "impl" => ident("conf.criterion"),
            "reads" => quantities(&[("slot", "member")]),
            "window" => jobj! { "kind" => Json::from_str("final") },
            "agg" => Json::from_str("last"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => f(1.0),
                    "dim" => Json::from_str("m"),
                },
            },
        }]),
        "settings" => jobj! {
            "frame" => jobj! {
                "name" => Json::from_str("conf_frame"),
                "units" => jobj! { "length" => Json::from_str("m") },
            },
            "env_assumptions" => arr(vec![jobj! { "id" => Json::from_str("inertial") }]),
            "step_requests" => arr(vec![jobj! {
                "from" => f(0.0),
                "to" => f(1.0),
                "max_step" => f(0.1),
                "reason" => Json::from_str("调用方"),
            }]),
            "budget" => jobj! {
                "max_steps" => i(max_steps),
                "max_substeps" => i(max_substeps),
            },
            "record_policy" => record_policy,
            "read_ledger" => jobj! { "max_entries" => i(16) },
            "seed" => i(1),
            "parallel" => jobj! { "units" => i(1) },
        },
    }
}

/// 反复连断:`toggle` 每步翻转 connected,`work` 的作用域取决于它。
fn toggle_definition(members: usize) -> Json {
    let mut definition = minimal_definition(members, 10, 100, "full");
    if let Some(items) = definition.as_obj_mut() {
        for (key, value) in items.iter_mut() {
            if key == "members" {
                if let Json::Arr(member_list) = value {
                    for member in member_list.iter_mut() {
                        set_in(
                            member,
                            "vars",
                            "connected",
                            jobj! {
                                "dim" => Json::Null,
                                "value" => i(1),
                            },
                        );
                    }
                }
            }
        }
    }
    definition.set(
        "functions",
        arr(vec![
            jobj! {
                "id" => Json::from_str("toggle"),
                "impl" => ident("conf.toggle"),
                "scope" => scope_member(),
                "reads" => quantities(&[("connected", "member")]),
                "writes" => quantities(&[("connected", "member")]),
                "time_scope" => Json::from_str("always"),
            },
            jobj! {
                "id" => Json::from_str("work"),
                "impl" => ident("conf.setter"),
                "scope" => jobj! {
                    "kind" => Json::from_str("member"),
                    "predicate" => jobj! {
                        "op" => Json::from_str("eq"),
                        "read" => jobj! {
                            "name" => Json::from_str("connected"),
                            "mode" => Json::from_str("member"),
                        },
                        "value" => i(1),
                    },
                },
                "reads" => quantities(&[("connected", "member")]),
                "writes" => quantities(&[("slot", "member")]),
                "time_scope" => Json::from_str("always"),
            },
        ]),
    );
    definition
}

/// **应用场景**:仓储货位的断电轮换(证明内核不是 M-1 专用)。
///
/// 四个货位;外部节拍(`conf.toggle`)每步翻转通电标志;
/// `claim`(预定)只在**步初断电**的货位上生效;判据逐货位给"现在断电吗"。
fn bay_rotation_definition(steps: usize) -> Json {
    let mut definition = minimal_definition(4, 10, 100, "full");
    if let Some(items) = definition.as_obj_mut() {
        for (key, value) in items.iter_mut() {
            if key == "members" {
                if let Json::Arr(member_list) = value {
                    for (index, member) in member_list.iter_mut().enumerate() {
                        let position = 0.0 + index as f64;
                        member.set("id", Json::from_str(&format!("bay_{:02}", index + 1)));
                        member.set("groups", strs(&["bay"]));
                        if let Some(pose) = member.as_obj_mut() {
                            for (pose_key, pose_value) in pose.iter_mut() {
                                if pose_key == "position" {
                                    *pose_value = arr(vec![f(position), f(0.0), f(0.0)]);
                                }
                            }
                        }
                        set_in(
                            member,
                            "vars",
                            "connected",
                            jobj! {
                                "dim" => Json::Null,
                                "value" => i(1),
                            },
                        );
                    }
                }
            }
            if key == "attributes" {
                if let Json::Arr(attribute_list) = value {
                    for attribute in attribute_list.iter_mut() {
                        let owner_is_m0 = attribute
                            .get("owner")
                            .and_then(|owner| owner.get("member"))
                            .and_then(|member| member.as_str())
                            == Some("m0");
                        if owner_is_m0 {
                            attribute.set(
                                "owner",
                                jobj! { "member" => Json::from_str("bay_01") },
                            );
                        }
                    }
                }
            }
        }
    }
    definition.set(
        "functions",
        arr(vec![
            jobj! {
                "id" => Json::from_str("beat"),
                "impl" => ident("conf.toggle"),
                "scope" => scope_member(),
                "reads" => quantities(&[("connected", "member")]),
                "writes" => quantities(&[("connected", "member")]),
                "time_scope" => Json::from_str("always"),
            },
            jobj! {
                "id" => Json::from_str("claim"),
                "impl" => ident("conf.setter"),
                "scope" => jobj! {
                    "kind" => Json::from_str("member"),
                    "predicate" => jobj! {
                        "op" => Json::from_str("eq"),
                        "read" => jobj! {
                            "name" => Json::from_str("connected"),
                            "mode" => Json::from_str("member"),
                        },
                        "value" => i(0),
                    },
                },
                "reads" => quantities(&[("connected", "member")]),
                "writes" => quantities(&[("slot", "member")]),
                "time_scope" => Json::from_str("always"),
            },
        ]),
    );
    definition.set(
        "criteria",
        arr(vec![jobj! {
            "id" => Json::from_str("bay_isolated"),
            "impl" => ident("conf.criterion"),
            "reads" => quantities(&[("connected", "member")]),
            "window" => jobj! { "kind" => Json::from_str("final") },
            "agg" => Json::from_str("last"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => f(0.0),
                    "dim" => Json::Null,
                },
            },
        }]),
    );
    let mut requests: Vec<Json> = Vec::new();
    for index in 0..steps {
        requests.push(jobj! {
            "from" => f(index as f64),
            "to" => f(index as f64 + 1.0),
            "max_step" => f(0.5),
            "reason" => Json::from_str("检修节拍"),
        });
    }
    if let Some(settings_items) = definition.as_obj_mut() {
        for (key, value) in settings_items.iter_mut() {
            if key == "settings" {
                value.set("step_requests", arr(requests.clone()));
            }
        }
    }
    definition
}

/// **应用场景**:三脚架的三条腿落地 —— **复用 M-1 的行为库,换领域换拓扑**。
fn tripod_definition(legs: usize, bad_leg: Option<usize>) -> Json {
    let source = ident("tripod.cad");

    let member_entry = |mid: &str, x: f64, role: &str, stiffness: f64, groups: &[&str]| -> Json {
        jobj! {
            "id" => Json::from_str(mid),
            "pose" => jobj! {
                "position" => arr(vec![f(x), f(0.0), f(0.0)]),
            },
            "env_accept" => strs(&["inertial"]),
            "groups" => strs(groups),
            "bounds" => jobj! {
                "center" => arr(vec![f(x), f(0.0), f(0.0)]),
                "radius" => f(0.05),
            },
            "vars" => jobj! {
                "seat_shift" => jobj! {
                    "dim" => Json::from_str("m"),
                    "value" => f(0.0),
                },
            },
            "attrs" => jobj! {
                "stiffness" => jobj! {
                    "dim" => Json::from_str("N/m"),
                    "value" => f(stiffness),
                    "source" => source.clone(),
                },
                "part_role" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_str(role),
                    "source" => source.clone(),
                },
            },
        }
    };

    let mut members: Vec<Json> = vec![member_entry(
        "ground",
        0.0,
        "plate",
        1.0e6,
        &["ground", "plate"],
    )];
    let mut attributes: Vec<Json> = Vec::new();
    for index in 1..=legs {
        let leg = format!("leg_{:02}", index);
        members.push(member_entry(&leg, 0.2 * index as f64, "bolt", 5.0e5, &["leg"]));
        // 成员对按 (腿, 地面) 排 ⇒ 成员对级量挂在**第一条**(腿)上 —— 与 M-1 同一约定
        let pair = jobj! {
            "pair" => arr(vec![Json::from_str(&leg), Json::from_str("ground")]),
            "id" => Json::from_str(&format!("foot_{:02}", index)),
        };
        for (name, dim, value) in scenario::PAIR_VARS.iter() {
            set_in(
                &mut members[index],
                "vars",
                name,
                jobj! {
                    "dim" => match dim {
                        Some(text) => Json::from_str(text),
                        None => Json::Null,
                    },
                    "value" => value.to_json(),
                    "owner" => pair.clone(),
                },
            );
        }
        let nominal = if bad_leg == Some(index) { 0.002 } else { 0.0 };
        for (name, dim, value) in scenario::PAIR_ATTRS.iter() {
            let value = if *name == "nominal_gap" { f(nominal) } else { value.to_json() };
            attributes.push(jobj! {
                "name" => Json::from_str(name),
                "owner" => pair.clone(),
                "dim" => match dim {
                    Some(text) => Json::from_str(text),
                    None => Json::Null,
                },
                "value" => value,
                "source" => source.clone(),
            });
        }
    }

    let function = |fid: &str, impl_id: &str, kind: &str, reads: &[(&str, &str)], writes: &[(&str, &str)]| -> Json {
        jobj! {
            "id" => Json::from_str(fid),
            "impl" => ident(impl_id),
            "scope" => jobj! {
                "kind" => Json::from_str(kind),
                "predicate" => jobj! { "op" => Json::from_str("always") },
            },
            "reads" => quantities(reads),
            "writes" => quantities(writes),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        }
    };

    jobj! {
        "members" => arr(members),
        "functions" => arr(vec![
            function("seat_shift", "asm.seat_shift", "member",
                     &[("stiffness", "member")], &[("seat_shift", "member")]),
            function("preload", "asm.preload", "pair",
                     &[("nominal_gap", "pair"), ("stiffness", "member"),
                       ("seat_shift", "member"), ("part_role", "member")],
                     &[("gap", "pair"), ("preload_force", "pair")]),
            function("contact_eval", "asm.contact_eval", "pair",
                     &[("gap", "pair"), ("preload_force", "pair"), ("contact_limit", "pair")],
                     &[("contact_state", "pair"), ("contact_area", "pair"), ("normal_force", "pair")]),
            function("friction", "asm.friction", "pair",
                     &[("contact_state", "pair"), ("target_friction", "pair"), ("slip", "pair")],
                     &[("friction_coeff", "pair"), ("slip", "pair")]),
        ]),
        "attributes" => arr(attributes),
        "criteria" => arr(vec![jobj! {
            "id" => Json::from_str("foot_settled"),
            "impl" => ident("asm.gap_criterion"),
            "reads" => quantities(&[("gap", "pair")]),
            "window" => jobj! { "kind" => Json::from_str("final") },
            "agg" => Json::from_str("last"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => f(0.0005),
                    "dim" => Json::from_str("m"),
                },
            },
        }]),
        "settings" => jobj! {
            "frame" => jobj! {
                "name" => Json::from_str("tripod_frame"),
                "units" => jobj! { "length" => Json::from_str("m") },
            },
            "env_assumptions" => arr(vec![jobj! { "id" => Json::from_str("inertial") }]),
            "step_requests" => arr(vec![jobj! {
                "from" => f(0.0),
                "to" => f(1.0),
                "max_step" => f(0.1),
                "reason" => Json::from_str("调用方"),
            }]),
            "budget" => jobj! {
                "max_steps" => i(10),
                "max_substeps" => i(100),
            },
            "record_policy" => jobj! {
                "mode" => Json::from_str("full"),
                "block_size" => i(8),
            },
            "read_ledger" => jobj! { "max_entries" => i(16) },
            "seed" => i(1),
            "parallel" => jobj! { "units" => i(1) },
        },
    }
}

/// 接触场景:一个成员对 + 一个外部接触定义。
fn pair_definition(with_bounds: bool) -> Json {
    let mut definition = minimal_definition(2, 10, 100, "full");
    if let Some(items) = definition.as_obj_mut() {
        for (key, value) in items.iter_mut() {
            if key == "members" {
                if let Json::Arr(member_list) = value {
                    set_in(
                        &mut member_list[0],
                        "vars",
                        "pair_slot",
                        jobj! {
                            "dim" => Json::from_str("m"),
                            "value" => f(0.0),
                            "owner" => jobj! {
                                "pair" => arr(vec![
                                    Json::from_str("m0"),
                                    Json::from_str("m1"),
                                ]),
                                "id" => Json::from_str("face_x"),
                            },
                        },
                    );
                }
            }
        }
    }
    if let Some(items) = definition.as_obj_mut() {
        for (key, value) in items.iter_mut() {
            if key == "functions" {
                if let Json::Arr(function_list) = value {
                    function_list.push(jobj! {
                        "id" => Json::from_str("pair_writer"),
                        "impl" => ident("conf.setter_zero"),
                        "scope" => jobj! {
                            "kind" => Json::from_str("pair"),
                            "predicate" => jobj! { "op" => Json::from_str("always") },
                        },
                        "reads" => arr(Vec::new()),
                        "writes" => quantities(&[("pair_slot", "pair")]),
                        "time_scope" => Json::from_str("always"),
                    });
                }
            }
        }
    }
    if let Some(items) = definition.as_obj_mut() {
        for (key, value) in items.iter_mut() {
            if key == "settings" {
                value.set(
                    "contact",
                    jobj! {
                        "impl" => ident("conf.pair_contact"),
                        "reads" => quantities(&[("pair_slot", "pair")]),
                    },
                );
            }
        }
    }
    if with_bounds {
        if let Some(items) = definition.as_obj_mut() {
            for (key, value) in items.iter_mut() {
                if key == "members" {
                    if let Json::Arr(member_list) = value {
                        member_list[0].set(
                            "bounds",
                            jobj! {
                                "center" => arr(vec![f(0.0), f(0.0), f(0.0)]),
                                "radius" => f(0.1),
                            },
                        );
                        member_list[1].set(
                            "bounds",
                            jobj! {
                                "center" => arr(vec![f(0.0), f(0.0), f(0.0)]),
                                "radius" => f(0.1),
                            },
                        );
                    }
                }
            }
        }
    }
    definition
}

// ---- 错误明细(逐字段钉住) ----------------------------------------------------

/// **错误明细逐字段钉住**(常设检查:有错误信封的用例,整个 `error` 对象都要被期望)。
///
/// 键 = 用例 id;值 = **完整**的错误对象(分类/码/位置/原因/见证点/建议/细节)。
fn error_detail(case_id: &str) -> Option<Json> {
    let detail = match case_id {
        "contact-must-declare-reads" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("CONTACT_READS_EMPTY"),
            "location" => Json::from_str("settings/contact"),
            "reason" => Json::from_str("接触定义必须声明它读哪些量"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("接触定义是外部函数:它读什么必须写出来"),
            "detail" => Json::Null,
        },
        "load-attribute-write" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("ATTRIBUTE_WRITE"),
            "location" => Json::from_str("functions/attr_writer/writes"),
            "reason" => Json::from_str("属性只读,不能写:nominal_gap@pair"),
            "witness" => Json::Null,
            "suggestion" => Json::Null,
            "detail" => jobj! { "quantity" => Json::from_str("nominal_gap@pair") },
        },
        "load-dependency-cycle" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("DEPENDENCY_CYCLE"),
            "location" => Json::from_str("functions/cycle_b"),
            "reason" => Json::from_str("读写集成环:cycle_a → cycle_b → cycle_a"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("环是语义错误:拆掉其中一个依赖,或把两个函数合成一个"),
            "detail" => jobj! {
                "cycle" => strs(&["cycle_a", "cycle_b", "cycle_a"]),
            },
        },
        "load-dimension-mismatch" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("DIMENSION_MISMATCH"),
            "location" => Json::from_str("criteria/gap_within_tolerance/params/threshold"),
            "reason" => Json::from_str("量纲不匹配:阈值 N 与 gap@pair(m) 不相容"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("量纲只在定义层检查:请把单位改成相容的"),
            "detail" => jobj! {
                "threshold" => Json::from_str("N"),
                "quantity" => Json::from_str("gap@pair"),
                "quantity_dim" => Json::from_str("m"),
            },
        },
        "load-duplicate-member-id" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("DUPLICATE_NAME"),
            "location" => Json::from_str("members[40]"),
            "reason" => Json::from_str("成员 id 重名:plate_01"),
            "witness" => Json::Null,
            "suggestion" => Json::Null,
            "detail" => jobj! { "name" => Json::from_str("plate_01") },
        },
        "load-duplicate-pair-quantity" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("DUPLICATE_QUANTITY"),
            "location" => Json::from_str("members/m1/vars/pair_slot"),
            "reason" => Json::from_str("量 pair_slot@pair 在归属键 0+0 上重复声明"),
            "witness" => Json::Null,
            "suggestion" => Json::Null,
            "detail" => Json::Null,
        },
        "load-duplicate-writer" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("DUPLICATE_WRITER"),
            "location" => Json::from_str("functions/seat_shift2"),
            "reason" => Json::from_str("量 seat_shift@member 有两个写者:seat_shift 与 seat_shift2"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("成员变量写者唯一;要合并贡献请加一个汇合函数"),
            "detail" => jobj! {
                "quantity" => Json::from_str("seat_shift@member"),
                "writers" => strs(&["seat_shift", "seat_shift2"]),
            },
        },
        "load-layer-conflict" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("LAYER_CONFLICT"),
            "location" => Json::from_str("functions/f1"),
            "reason" => Json::from_str("同层的两个行为读写集相交:f1 与 f2 共有 x@member"),
            "witness" => Json::Null,
            "suggestion" => Json::Null,
            "detail" => jobj! {
                "pair" => strs(&["f1", "f2"]),
                "quantities" => strs(&["x@member"]),
            },
        },
        "load-member-without-pose" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("MISSING_FIELD"),
            "location" => Json::from_str("members[0]/pose"),
            "reason" => Json::from_str("成员必须有位姿(即使只是采样点)"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("位姿是必填的(anatomy §2.4 第 3 条)"),
            "detail" => Json::Null,
        },
        "load-missing-budget" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("MISSING_FIELD"),
            "location" => Json::from_str("settings/budget"),
            "reason" => Json::from_str("缺少预算:必须显式给出上限(步数/时长/调用次数)"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("预算不许有默认值"),
            "detail" => Json::Null,
        },
        "load-missing-read-ledger" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("MISSING_FIELD"),
            "location" => Json::from_str("settings/read_ledger"),
            "reason" => Json::from_str("缺少读账阈值:U-5 未决,**不许写默认值**"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("显式给出 {\"max_entries\": N}"),
            "detail" => Json::Null,
        },
        "load-missing-record-policy" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("MISSING_FIELD"),
            "location" => Json::from_str("settings/record_policy"),
            "reason" => Json::from_str("缺少记录策略:U-4 未决,**不许写默认值**"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("显式给出 {\"mode\": \"full|delta|sampled|key_events\", \"block_size\": N}"),
            "detail" => Json::Null,
        },
        "load-missing-settings-section" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("MISSING_SECTION"),
            "location" => Json::from_str("settings"),
            "reason" => Json::from_str("缺少『设置』段"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("设置段是必填的(步长请求/预算/记录策略/读账阈值)"),
            "detail" => Json::Null,
        },
        "load-no-writer" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("NO_WRITER"),
            "location" => Json::from_str("members/orphan"),
            "reason" => Json::from_str("成员变量 orphan@member 没有写者"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("成员变量必须有唯一写者;不变的量请声明成属性"),
            "detail" => jobj! { "quantity" => Json::from_str("orphan@member") },
        },
        "load-pair-without-external-id" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("MISSING_TARGET_ID"),
            "location" => Json::from_str("attributes[0]"),
            "reason" => Json::from_str("成员对的归属键必须带一个**外部给定**的标识(A20)"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("作用对象标识由外部给定且在批量内稳定;系统不现造"),
            "detail" => Json::Null,
        },
        "load-extension-not-registered" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("EXTENSION_NOT_REGISTERED"),
            "location" => Json::from_str("extension/ext.unregistered@1.0"),
            "reason" => Json::from_str("扩展 ext.unregistered@1.0 没有注册"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("扩展的发现与装载归调用方"),
            "detail" => Json::Null,
        },
        "load-predicate-mode-mismatch" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("PREDICATE_MODE_MISMATCH"),
            "location" => Json::from_str("functions/setter/scope/predicate"),
            "reason" => Json::from_str("作用域谓词读了 pair_slot@pair,与作用域类别(member)不符"),
            "witness" => Json::Null,
            "suggestion" => Json::Null,
            "detail" => jobj! {
                "quantity" => Json::from_str("pair_slot@pair"),
                "scope_kind" => Json::from_str("member"),
            },
        },
        "load-function-read-mode-mismatch" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("FUNCTION_READ_MODE_MISMATCH"),
            "location" => Json::from_str("functions/setter/reads"),
            "reason" => Json::from_str("member 作用域的函数读了 pair 级的量:pair_slot@pair"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str(
                "member 作用域拿不到 pair 级的量;要读它就把作用域改成 pair,或改读 member 级的量",
            ),
            "detail" => jobj! {
                "quantity" => Json::from_str("pair_slot@pair"),
                "scope_kind" => Json::from_str("member"),
            },
        },
        "load-predicate-read-not-declared" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("PREDICATE_READ_NOT_DECLARED"),
            "location" => Json::from_str("functions/setter/scope/predicate"),
            "reason" => Json::from_str("作用域谓词读了没声明的量:secret@member"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("谓词读的量必须写进函数的读集"),
            "detail" => jobj! { "quantity" => Json::from_str("secret@member") },
        },
        "load-undeclared-read" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("UNDECLARED_READ"),
            "location" => Json::from_str("functions/seat_shift/reads"),
            "reason" => Json::from_str("读集里有没声明的量:not_declared@member"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("读也要声明(写侧对账的另一半)"),
            "detail" => jobj! { "quantity" => Json::from_str("not_declared@member") },
        },
        "load-undeclared-write" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("UNDECLARED_WRITE"),
            "location" => Json::from_str("functions/seat_shift/writes"),
            "reason" => Json::from_str("写集里有没声明的量:not_declared@member"),
            "witness" => Json::Null,
            "suggestion" => Json::Null,
            "detail" => jobj! { "quantity" => Json::from_str("not_declared@member") },
        },
        "load-unknown-env-assumption" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("UNKNOWN_ENV_ASSUMPTION"),
            "location" => Json::from_str("members[0]/env_accept"),
            "reason" => Json::from_str("成员接受了未声明的环境假设:not_declared"),
            "witness" => Json::Null,
            "suggestion" => Json::Null,
            "detail" => jobj! {
                "env" => Json::from_str("not_declared"),
                "declared" => strs(&["inertial"]),
            },
        },
        "load-unknown-top-level-section" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("UNKNOWN_TOP_LEVEL_SECTION"),
            "location" => Json::from_str("<root>"),
            "reason" => Json::from_str("未知的顶层段:unknown_section"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("顶层只有五段:members, functions, attributes, criteria, settings;段内字段开放"),
            "detail" => jobj! {
                "unknown" => strs(&["unknown_section"]),
                "allowed" => strs(&["members", "functions", "attributes", "criteria", "settings"]),
            },
        },
        "runtime-missing-step-request" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("NO_STEP_REQUEST"),
            "location" => Json::from_str("run/advance"),
            "reason" => Json::from_str("时刻 0.0 没有覆盖它的步长请求"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("设置段里给 step_requests,或调用 advance(dt)"),
            "detail" => Json::Null,
        },
        "state-attribute-write-rejected" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("ATTRIBUTE_WRITE"),
            "location" => Json::from_str("functions/setter/writes"),
            "reason" => Json::from_str("属性只读,不能写:limit@member"),
            "witness" => Json::Null,
            "suggestion" => Json::Null,
            "detail" => jobj! { "quantity" => Json::from_str("limit@member") },
        },
        "unknown-target-structured-error" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("UNKNOWN_TARGET"),
            "location" => Json::from_str("judge/slot_ok"),
            "reason" => Json::from_str("作用对象标识不存在:no_such_target"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("作用对象标识必须外部给定(A20)"),
            "detail" => jobj! { "target" => Json::from_str("no_such_target") },
        },
        // ---- M2:批量与装载期参数覆盖 ----
        "m2-variant-id-required" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("MISSING_FIELD"),
            "location" => Json::from_str("<request>/variants[0]/id"),
            "reason" => Json::from_str("变体的 id 必须显式给"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("不许自动生成:台账的行要有稳定的名字"),
            "detail" => Json::Null,
        },
        "m2-override-unknown-quantity" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("OVERRIDE_UNKNOWN_QUANTITY"),
            "location" => Json::from_str("<request>/params"),
            "reason" => Json::from_str("没有这个量:no_such_quantity@pair"),
            "witness" => Json::Null,
            "suggestion" => Json::Null,
            "detail" => jobj! { "quantity" => Json::from_str("no_such_quantity@pair") },
        },
        "m2-override-not-attribute" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("OVERRIDE_NOT_ATTRIBUTE"),
            "location" => Json::from_str("<request>/params"),
            "reason" => Json::from_str("覆盖只能改属性值:gap@pair 是成员变量"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("参数是属性;运行期要变的量必须是成员变量(有唯一写者)"),
            "detail" => jobj! { "quantity" => Json::from_str("gap@pair") },
        },
        "m2-override-does-not-open-attribute-writes" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("ATTRIBUTE_WRITE"),
            "location" => Json::from_str("functions/setter/writes"),
            "reason" => Json::from_str("属性只读,不能写:limit@member"),
            "witness" => Json::Null,
            "suggestion" => Json::Null,
            "detail" => jobj! { "quantity" => Json::from_str("limit@member") },
        },
        "m2-override-bad-key" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("OVERRIDE_BAD_KEY"),
            "location" => Json::from_str("<request>/params"),
            "reason" => Json::from_str("覆盖键必须写成 <量名>@<归属模式>:<作用对象标识>:nominal_gap:face_01"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("例:nominal_gap@pair:face_03"),
            "detail" => jobj! { "key" => Json::from_str("nominal_gap:face_01") },
        },
        "m2-override-unknown-target" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("OVERRIDE_UNKNOWN_TARGET"),
            "location" => Json::from_str("<request>/params"),
            "reason" => Json::from_str("作用对象标识不存在:no_such_face"),
            "witness" => Json::Null,
            "suggestion" => Json::from_str("作用对象标识必须外部给定(A20)"),
            "detail" => jobj! { "target" => Json::from_str("no_such_face") },
        },
        "m2-override-bad-value" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("OVERRIDE_BAD_VALUE"),
            "location" => Json::from_str("<request>/params"),
            "reason" => Json::from_str("覆盖值与属性 nominal_gap@pair 现在的类型不相容"),
            "witness" => Json::Null,
            "suggestion" => Json::Null,
            "detail" => jobj! {
                "quantity" => Json::from_str("nominal_gap@pair"),
                "target" => Json::from_str("face_01"),
            },
        },
        "m2-duplicate-variant-id" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("DUPLICATE_NAME"),
            "location" => Json::from_str("<request>/variants[1]/id"),
            "reason" => Json::from_str("变体的 id 重复:v_a"),
            "witness" => Json::Null,
            "suggestion" => Json::Null,
            "detail" => jobj! { "id" => Json::from_str("v_a") },
        },
        "m2-batch-unknown-criterion" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("UNKNOWN_CRITERION"),
            "location" => Json::from_str("criteria/no_such_criterion"),
            "reason" => Json::from_str("没有这个判据:no_such_criterion"),
            "witness" => Json::Null,
            "suggestion" => Json::Null,
            "detail" => jobj! { "available" => strs(&["gap_within_tolerance"]) },
        },
        "runtime-bad-judge-targets" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str("BAD_REQUEST"),
            "location" => Json::from_str("<request>/judge/targets"),
            "reason" => Json::from_str("不认识的 targets 口径"),
            "witness" => Json::Null,
            "suggestion" => Json::Null,
            "detail" => Json::Null,
        },
        _ => return None,
    };
    Some(detail)
}

/// 装载期错误用例的期望。
fn load_error(code: &str) -> Json {
    jobj! {
        "status" => Json::from_str("invalid"),
        "exit_code" => i(2),
        "error" => jobj! {
            "category" => Json::from_str("definition"),
            "code" => Json::from_str(code),
        },
    }
}

/// 造一个用例(键顺序固定:`id` · `title` · `covers` · `repeat` · `request` · `expect`)。
fn case(
    case_id: &str,
    title: &str,
    request: Json,
    expect: Json,
    covers: Option<Json>,
    repeat: i64,
) -> Json {
    let mut out = jobj! {
        "id" => Json::from_str(case_id),
        "title" => Json::from_str(title),
    };
    if let Some(covers) = covers {
        out.set("covers", covers);
    }
    if repeat > 1 {
        out.set("repeat", Json::from_i64(repeat));
    }
    out.set("request", request);
    let mut expect = expect;
    if let Some(detail) = error_detail(case_id) {
        // **错误信封逐字段钉住**:整个 error 对象(位置/原因/建议/细节)都要被期望
        expect.set("error", detail);
    }
    out.set("expect", expect);
    out
}

// 全部用例(放在子目录里;`#[path]` 是因为 bin crate 的模块根是 `src/bin/`)。
#[path = "gen_cases/cases.rs"]
mod cases;

// ---- 定义上的小操作(改一处) -------------------------------------------------

/// 删掉一个键(路径里的数字段是数组下标)。
fn remove_key(value: &mut Json, path: &[&str]) {
    if path.is_empty() {
        return;
    }
    if path.len() == 1 {
        if let Json::Obj(items) = value {
            items.retain(|(key, _)| key != path[0]);
        }
        return;
    }
    let child = child_mut(value, path[0]);
    if let Some(child) = child {
        remove_key(child, &path[1..]);
    }
}

/// 设一个键(路径里的数字段是数组下标);键不存在就追加。
fn set_path(value: &mut Json, path: &[&str], new_value: Json) {
    if path.is_empty() {
        *value = new_value;
        return;
    }
    if path.len() == 1 {
        if let Json::Obj(items) = value {
            for item in items.iter_mut() {
                if item.0 == path[0] {
                    item.1 = new_value;
                    return;
                }
            }
            items.push((path[0].to_string(), new_value));
        }
        return;
    }
    let child = child_mut(value, path[0]);
    if let Some(child) = child {
        set_path(child, &path[1..], new_value);
    }
}

fn child_mut<'a>(value: &'a mut Json, key: &str) -> Option<&'a mut Json> {
    match value {
        Json::Obj(items) => items
            .iter_mut()
            .find(|(item_key, _)| item_key == key)
            .map(|(_, item)| item),
        Json::Arr(items) => key
            .parse::<usize>()
            .ok()
            .and_then(|index| items.get_mut(index)),
        _ => None,
    }
}

/// 在某个子段里设一个键(例如成员的 `vars` 段)—— Python 里是 `member["vars"][k] = v`。
fn set_in(parent: &mut Json, section: &str, key: &str, value: Json) {
    if let Some(child) = child_mut(parent, section) {
        child.set(key, value);
    }
}

/// 定义的成员段(可改)。
fn members_mut(definition: &mut Json) -> &mut Vec<Json> {
    match definition {
        Json::Obj(items) => {
            for (key, value) in items.iter_mut() {
                if key == "members" {
                    if let Json::Arr(list) = value {
                        return list;
                    }
                }
            }
        }
        _ => {}
    }
    panic!("定义里没有 members 段");
}

/// 往定义的函数段追加一个函数。
fn append_function(definition: &mut Json, function: Json) {
    match definition {
        Json::Obj(items) => {
            for (key, value) in items.iter_mut() {
                if key == "functions" {
                    if let Json::Arr(list) = value {
                        list.push(function);
                        return;
                    }
                }
            }
        }
        _ => {}
    }
    panic!("定义里没有 functions 段");
}

// ---- 写盘 -------------------------------------------------------------------

fn find_repo_root() -> PathBuf {
    if let Ok(cwd) = std::env::current_dir() {
        if let Some(root) = search_up(&cwd) {
            return root;
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            if let Some(root) = search_up(dir) {
                return root;
            }
        }
    }
    PathBuf::from(".")
}

fn search_up(start: &Path) -> Option<PathBuf> {
    let mut current = Some(start);
    while let Some(dir) = current {
        if dir.join("conformance").join("cases").is_dir() {
            return Some(dir.to_path_buf());
        }
        current = dir.parent();
    }
    None
}

fn main() -> std::process::ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut only: Option<String> = None;
    let mut index = 0;
    while index < args.len() {
        match args[index].as_str() {
            "--only" => {
                index += 1;
                if index >= args.len() {
                    eprintln!("--only 需要一个字符串");
                    return std::process::ExitCode::from(2);
                }
                only = Some(args[index].clone());
            }
            "--help" | "-h" => {
                println!("用法:gen_cases [--only <串>]");
                return std::process::ExitCode::SUCCESS;
            }
            other => {
                eprintln!("不认识的参数:{}\n用法:gen_cases [--only <串>]", other);
                return std::process::ExitCode::from(2);
            }
        }
        index += 1;
    }

    let root = find_repo_root();
    let cases_dir = root.join("conformance").join("cases");
    if let Err(err) = std::fs::create_dir_all(&cases_dir) {
        eprintln!("建不了用例目录 {}:{}", cases_dir.display(), err);
        return std::process::ExitCode::from(1);
    }

    let all = cases::build_cases();
    let mut written = 0;
    for item in all {
        let id = item
            .get("id")
            .and_then(|value| value.as_str())
            .unwrap_or("")
            .to_string();
        if let Some(filter) = &only {
            if !id.contains(filter.as_str()) {
                continue;
            }
        }
        let path = cases_dir.join(format!("{}.json", id));
        let mut text = json::to_string_pretty(&item);
        text.push('\n');
        if let Err(err) = std::fs::write(&path, text) {
            eprintln!("写不了用例 {}:{}", path.display(), err);
            return std::process::ExitCode::from(1);
        }
        written += 1;
    }
    println!("生成 {} 个用例 → {}", written, cases_dir.display());
    std::process::ExitCode::SUCCESS
}
