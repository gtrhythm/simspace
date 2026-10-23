//! M-1 拼接装配件(20 个接触面)的**定义构造器**(纯数据)。
//!
//! 场景来源:[`../../docs/CASES.md`](../../docs/CASES.md) §8 M-1(拼接装配件的构建与验证)。
//!
//! **这个竖切踩到四类东西**:成员 + 属性(几何/公差/材料)+ 函数(预紧/接触/摩擦)+ 判据,
//! 并且有**一条现成的反例**(旧框架 C2-B5:两个抓取只夹住一个却给另一个发 PASS)
//! ⇒ 一条用例同时验收"表达力"和"证据不塌缩"。
//!
//! 结构:
//!
//! ```text
//! 20 个接触面 face_01 … face_20
//!   每个面 = 一对成员(plate_XX + bolt_XX) ⇒ 成员对级量(归属键 = 成员对)
//! 函数:seat_shift(成员级) → preload(成员对级) → contact_eval(成员对级) → friction(成员对级)
//! 判据:gap_within_tolerance —— **逐接触面**一条记录 ⇒ 20 个面 = 20 条记录
//! ```
//!
//! **装配语义(基准/公差链/过盈顺序)全部在外部**:这里只有一个"名义间隙 + 公差"的
//! 最简模型;真实模型由调用方替换扩展即可,**系统不因此获得"装配"这个概念**。
//!
//! ⚠ 本模块是**纯数据** —— 与行为库(扩展)无关:行为在 [`crate::fixtures`] 里。

use crate::json::Json;
use crate::jobj;

pub const FACE_COUNT: usize = 20;

/// 初值(整数字面量与浮点字面量在 JSON 里是**两种类型** ⇒ 这里分开)。
#[derive(Clone, Copy, Debug)]
pub enum Init {
    Num(f64),
    Int(i64),
    Text(&'static str),
}

impl Init {
    pub fn to_json(&self) -> Json {
        match self {
            Init::Num(value) => Json::from_f64(*value),
            Init::Int(value) => Json::from_i64(*value),
            Init::Text(value) => Json::from_str(value),
        }
    }
}

/// 成员对级量:(名字, 量纲, 初值)
pub const PAIR_VARS: [(&str, Option<&str>, Init); 7] = [
    ("gap", Some("m"), Init::Num(0.0)),
    ("preload_force", Some("N"), Init::Num(0.0)),
    ("contact_state", None, Init::Int(0)),
    ("contact_area", Some("m^2"), Init::Num(0.0)),
    ("normal_force", Some("N"), Init::Num(0.0)),
    ("friction_coeff", None, Init::Num(0.0)),
    ("slip", Some("m"), Init::Num(0.0)),
];

/// 成员对级属性:(名字, 量纲, 值)
pub const PAIR_ATTRS: [(&str, Option<&str>, Init); 5] = [
    ("nominal_gap", Some("m"), Init::Num(0.0)),
    ("tolerance", Some("m"), Init::Num(0.0005)),
    ("target_friction", None, Init::Num(0.3)),
    ("contact_limit", Some("m"), Init::Num(0.001)),
    ("material", None, Init::Text("steel")),
];

/// M-1 的定义参数。
#[derive(Clone, Debug)]
pub struct Options {
    pub faces: usize,
    /// 故意让某个面的名义间隙超差(用于"只有那 1 条不成立")。
    pub bad_face: Option<usize>,
    /// 追加摩擦判据(记录数 = 判据数 × 作用对象数)。
    pub extra_criterion: bool,
    /// 把判据换成"想聚合"的那个(必须被拒)。
    pub aggregate_criterion: bool,
    pub max_steps: i64,
    pub max_substeps: i64,
}

impl Default for Options {
    fn default() -> Options {
        Options {
            faces: FACE_COUNT,
            bad_face: None,
            extra_criterion: false,
            aggregate_criterion: false,
            max_steps: 10,
            max_substeps: 100,
        }
    }
}

fn dim_json(dim: Option<&str>) -> Json {
    match dim {
        Some(text) => Json::from_str(text),
        None => Json::Null,
    }
}

fn cad_source() -> Json {
    jobj! {
        "id" => Json::from_str("asm.cad"),
        "version" => Json::from_str("1.0"),
    }
}

/// 外部给定的作用对象标识(A20):face_01 … face_20。
pub fn face_ids(faces: usize) -> Vec<String> {
    (1..=faces).map(|index| format!("face_{:02}", index)).collect()
}

/// M-1 的定义。
pub fn make_definition(options: &Options) -> Json {
    let mut members: Vec<Json> = Vec::new();
    let mut attributes: Vec<Json> = Vec::new();

    for index in 1..=options.faces {
        let plate = format!("plate_{:02}", index);
        let bolt = format!("bolt_{:02}", index);
        let face = format!("face_{:02}", index);
        let x = 0.1 * index as f64;

        let pair = jobj! {
            "pair" => Json::Arr(vec![Json::from_str(&plate), Json::from_str(&bolt)]),
            "id" => Json::from_str(&face),
        };

        // 板的成员变量:seat_shift + 全部成员对级量(归属键 = 这一对)
        let mut plate_vars: Vec<(String, Json)> = vec![(
            "seat_shift".to_string(),
            jobj! {
                "dim" => Json::from_str("m"),
                "value" => Json::from_f64(0.0),
            },
        )];
        for (name, dim, value) in PAIR_VARS.iter() {
            plate_vars.push((
                name.to_string(),
                jobj! {
                    "dim" => dim_json(*dim),
                    "value" => value.to_json(),
                    "owner" => pair.clone(),
                },
            ));
        }

        members.push(jobj! {
            "id" => Json::from_str(&plate),
            "pose" => jobj! {
                "position" => Json::Arr(vec![
                    Json::from_f64(x), Json::from_f64(0.0), Json::from_f64(0.0),
                ]),
            },
            "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
            "groups" => Json::Arr(vec![Json::from_str("flange"), Json::from_str("plate")]),
            "bounds" => jobj! {
                "center" => Json::Arr(vec![
                    Json::from_f64(x), Json::from_f64(0.0), Json::from_f64(0.0),
                ]),
                "radius" => Json::from_f64(0.02),
            },
            "vars" => Json::Obj(plate_vars),
            "attrs" => jobj! {
                "stiffness" => jobj! {
                    "dim" => Json::from_str("N/m"),
                    "value" => Json::from_f64(1.0e6),
                    "source" => cad_source(),
                },
                "part_role" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_str("plate"),
                    "source" => cad_source(),
                },
            },
        });

        members.push(jobj! {
            "id" => Json::from_str(&bolt),
            "pose" => jobj! {
                "position" => Json::Arr(vec![
                    Json::from_f64(x), Json::from_f64(0.0), Json::from_f64(0.01),
                ]),
            },
            "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
            "groups" => Json::Arr(vec![Json::from_str("bolt")]),
            "bounds" => jobj! {
                "center" => Json::Arr(vec![
                    Json::from_f64(x), Json::from_f64(0.0), Json::from_f64(0.01),
                ]),
                "radius" => Json::from_f64(0.01),
            },
            "vars" => jobj! {
                "seat_shift" => jobj! {
                    "dim" => Json::from_str("m"),
                    "value" => Json::from_f64(0.0),
                },
            },
            "attrs" => jobj! {
                "stiffness" => jobj! {
                    "dim" => Json::from_str("N/m"),
                    "value" => Json::from_f64(5.0e5),
                    "source" => cad_source(),
                },
                "part_role" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_str("bolt"),
                    "source" => cad_source(),
                },
            },
        });

        let nominal = if options.bad_face == Some(index) {
            Init::Num(0.002)
        } else {
            Init::Num(0.0)
        };
        for (name, dim, value) in PAIR_ATTRS.iter() {
            let value = if *name == "nominal_gap" { nominal } else { *value };
            attributes.push(jobj! {
                "name" => Json::from_str(name),
                "owner" => pair.clone(),
                "dim" => dim_json(*dim),
                "value" => value.to_json(),
                "source" => cad_source(),
            });
        }
    }

    let functions = vec![
        jobj! {
            "id" => Json::from_str("seat_shift"),
            "impl" => jobj! {
                "id" => Json::from_str("asm.seat_shift"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("member"),
                "predicate" => jobj! { "op" => Json::from_str("always") },
            },
            "reads" => quantity_list(&[("stiffness", "member")]),
            "writes" => quantity_list(&[("seat_shift", "member")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
        jobj! {
            "id" => Json::from_str("preload"),
            "impl" => jobj! {
                "id" => Json::from_str("asm.preload"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("pair"),
                "predicate" => jobj! { "op" => Json::from_str("always") },
            },
            "reads" => quantity_list(&[
                ("nominal_gap", "pair"),
                ("stiffness", "member"),
                ("seat_shift", "member"),
                ("part_role", "member"),
            ]),
            "writes" => quantity_list(&[("gap", "pair"), ("preload_force", "pair")]),
            "time_scope" => Json::from_str("always"),
            "step_req" => jobj! {
                "from" => Json::from_f64(0.0),
                "to" => Json::from_f64(1.0),
                "max_step" => Json::from_f64(0.01),
                "reason" => Json::from_str("预紧需要更细的子步"),
            },
            "failure_policy" => Json::from_str("abort"),
        },
        jobj! {
            "id" => Json::from_str("contact_eval"),
            "impl" => jobj! {
                "id" => Json::from_str("asm.contact_eval"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("pair"),
                "predicate" => jobj! { "op" => Json::from_str("always") },
            },
            "reads" => quantity_list(&[
                ("gap", "pair"),
                ("preload_force", "pair"),
                ("contact_limit", "pair"),
            ]),
            "writes" => quantity_list(&[
                ("contact_state", "pair"),
                ("contact_area", "pair"),
                ("normal_force", "pair"),
            ]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
        jobj! {
            "id" => Json::from_str("friction"),
            "impl" => jobj! {
                "id" => Json::from_str("asm.friction"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("pair"),
                "predicate" => jobj! { "op" => Json::from_str("always") },
            },
            "reads" => quantity_list(&[
                ("contact_state", "pair"),
                ("target_friction", "pair"),
                ("slip", "pair"),
            ]),
            "writes" => quantity_list(&[("friction_coeff", "pair"), ("slip", "pair")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
    ];

    let criterion_impl = if options.aggregate_criterion {
        "asm.aggregate_criterion"
    } else {
        "asm.gap_criterion"
    };
    let mut criteria = vec![jobj! {
        "id" => Json::from_str("gap_within_tolerance"),
        "impl" => jobj! {
            "id" => Json::from_str(criterion_impl),
            "version" => Json::from_str("1.0"),
        },
        "reads" => quantity_list(&[("gap", "pair")]),
        "window" => jobj! { "kind" => Json::from_str("final") },
        "agg" => Json::from_str("max"),
        "params" => jobj! {
            "threshold" => jobj! {
                "value" => Json::from_f64(0.0005),
                "dim" => Json::from_str("m"),
            },
        },
    }];
    if options.extra_criterion {
        criteria.push(jobj! {
            "id" => Json::from_str("friction_within_design"),
            "impl" => jobj! {
                "id" => Json::from_str("asm.gap_criterion"),
                "version" => Json::from_str("1.0"),
            },
            "reads" => quantity_list(&[("friction_coeff", "pair")]),
            "window" => jobj! { "kind" => Json::from_str("final") },
            "agg" => Json::from_str("max"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => Json::from_f64(0.3),
                    "dim" => Json::Null,
                },
            },
        });
    }

    jobj! {
        "members" => Json::Arr(members),
        "functions" => Json::Arr(functions),
        "attributes" => Json::Arr(attributes),
        "criteria" => Json::Arr(criteria),
        "settings" => jobj! {
            "frame" => jobj! {
                "name" => Json::from_str("assembly_frame"),
                "units" => jobj! {
                    "length" => Json::from_str("m"),
                    "time" => Json::from_str("s"),
                    "mass" => Json::from_str("kg"),
                },
            },
            "env_assumptions" => Json::Arr(vec![jobj! {
                "id" => Json::from_str("inertial"),
                "description" => Json::from_str("牛顿惯性系"),
            }]),
            "step_requests" => Json::Arr(vec![jobj! {
                "from" => Json::from_f64(0.0),
                "to" => Json::from_f64(1.0),
                "max_step" => Json::from_f64(0.1),
                "reason" => Json::from_str("调用方:装配检查"),
            }]),
            "budget" => jobj! {
                "max_steps" => Json::from_i64(options.max_steps),
                "max_substeps" => Json::from_i64(options.max_substeps),
            },
            "record_policy" => jobj! {
                "mode" => Json::from_str("full"),
                "block_size" => Json::from_i64(16),
            },
            "read_ledger" => jobj! { "max_entries" => Json::from_i64(32) },
            "seed" => Json::from_i64(20261022),
            "parallel" => jobj! { "units" => Json::from_i64(1) },
            "contact" => jobj! {
                "impl" => jobj! {
                    "id" => Json::from_str("asm.contact"),
                    "version" => Json::from_str("1.0"),
                },
                "reads" => quantity_list(&[("gap", "pair"), ("contact_limit", "pair")]),
            },
        },
    }
}

/// 读集 / 写集:`[{"name": ..., "mode": ...}]`。
pub fn quantity_list(items: &[(&str, &str)]) -> Json {
    Json::Arr(
        items
            .iter()
            .map(|(name, mode)| {
                jobj! {
                    "name" => Json::from_str(name),
                    "mode" => Json::from_str(mode),
                }
            })
            .collect(),
    )
}
