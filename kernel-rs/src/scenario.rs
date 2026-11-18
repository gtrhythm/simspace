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

// ===========================================================================
// M2-D:演练集的场景构造器(5 个场景)
// ===========================================================================
//
// 这一段是**本轮唯一的新增代码**:每个构造器 = 一个真实场景的**定义 JSON**。
// 场景来源:[`../../docs/CASES.md`](../../docs/CASES.md)(B-2 / E-4 / D-3 / N-3 / C-3),
// 配方与结论见 [`../../docs/design/expression-matrix.md`](../../docs/design/expression-matrix.md)。
//
// ⚠ **全部复用既有行为库**(`asm.*` 与 `conf.*`)⇒ **框架一行没改**;
//   这一轮要证明的是"**这套词汇够用**",不是"框架加了什么"。

/// 设置段(五段里的第五段)—— **每项都必须显式给**(U-4 / U-5 不许写默认值)。
fn settings_block(
    frame: &str,
    step_max_step: f64,
    max_steps: i64,
    max_substeps: i64,
    record_block: i64,
    read_ledger: i64,
    seed: i64,
) -> Json {
    jobj! {
        "frame" => jobj! {
            "name" => Json::from_str(frame),
            "units" => jobj! {
                "length" => Json::from_str("m"),
                "time" => Json::from_str("s"),
            },
        },
        "env_assumptions" => Json::Arr(vec![jobj! {
            "id" => Json::from_str("inertial"),
            "description" => Json::from_str("牛顿惯性系"),
        }]),
        "step_requests" => Json::Arr(vec![jobj! {
            "from" => Json::from_f64(0.0),
            "to" => Json::from_f64(1.0),
            "max_step" => Json::from_f64(step_max_step),
            "reason" => Json::from_str("调用方:一次运行的时间轴"),
        }]),
        "budget" => jobj! {
            "max_steps" => Json::from_i64(max_steps),
            "max_substeps" => Json::from_i64(max_substeps),
        },
        "record_policy" => jobj! {
            "mode" => Json::from_str("full"),
            "block_size" => Json::from_i64(record_block),
        },
        "read_ledger" => jobj! { "max_entries" => Json::from_i64(read_ledger) },
        "seed" => Json::from_i64(seed),
        "parallel" => jobj! { "units" => Json::from_i64(1) },
    }
}

// ---- B-2 带记忆的摩擦(关系级内部状态) ----------------------------------------

/// B-2 的定义参数。
#[derive(Clone, Debug)]
pub struct FrictionOptions {
    /// 摩擦副的个数(每个副 = 一对成员 + 一组**成员对级量**)。
    pub pairs: usize,
    pub max_steps: i64,
    pub max_substeps: i64,
    /// 判据"μ 不得超过设计上限"的阈值(默认 0.3)。
    pub mu_limit: f64,
    /// 判据"累计滑移在预算内"的阈值(默认 1e-5 m)。
    pub slip_budget: f64,
}

impl Default for FrictionOptions {
    fn default() -> FrictionOptions {
        FrictionOptions {
            pairs: 3,
            max_steps: 10,
            max_substeps: 100,
            mu_limit: 0.3,
            slip_budget: 1.0e-4,
        }
    }
}

/// B-2 **带记忆的摩擦**:摩擦副的 μ 随**累计滑移**变化 ⇒ 状态挂在**成员对**上。
///
/// **配方**(见表达力矩阵 B-2 行):
///
/// * 框架:成员对级量(`gap` · `preload_force` · `contact_state` · `friction_coeff` · `slip`)
///   + 扩展(`asm.preload` / `asm.contact_eval` / `asm.friction`)+ 判据(逐副一条);
/// * 外部:**无** —— 本构本身就是扩展。
///
/// ⇒ 这条场景证明的是:**关系级记忆不需要"关系级历史"这种新机制** ——
/// 归属键 = 一个成员对,量就落在那儿。
pub fn friction_memory_definition(options: &FrictionOptions) -> Json {
    let source = jobj! {
        "id" => Json::from_str("friction.scenario"),
        "version" => Json::from_str("1.0"),
    };

    let mut members: Vec<Json> = Vec::new();
    let mut attributes: Vec<Json> = Vec::new();

    for index in 1..=options.pairs {
        let shoe = format!("shoe_{:02}", index);
        let wheel = format!("wheel_{:02}", index);
        let contact = format!("contact_{:02}", index);
        let x = 0.1 * index as f64;

        // 成员对级量挂在**鞋**这一侧(声明期指定归属键;哪一侧承载只是语法)。
        let pair = jobj! {
            "pair" => Json::Arr(vec![Json::from_str(&shoe), Json::from_str(&wheel)]),
            "id" => Json::from_str(&contact),
        };

        let mut shoe_vars: Vec<(String, Json)> = vec![(
            "seat_shift".to_string(),
            jobj! {
                "dim" => Json::from_str("m"),
                "value" => Json::from_f64(0.0),
            },
        )];
        for (name, dim, value) in PAIR_VARS.iter() {
            shoe_vars.push((
                name.to_string(),
                jobj! {
                    "dim" => dim_json(*dim),
                    "value" => value.to_json(),
                    "owner" => pair.clone(),
                },
            ));
        }

        members.push(jobj! {
            "id" => Json::from_str(&shoe),
            "pose" => jobj! {
                "position" => Json::Arr(vec![
                    Json::from_f64(x), Json::from_f64(0.0), Json::from_f64(0.0),
                ]),
            },
            "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
            "groups" => Json::Arr(vec![Json::from_str("shoe"), Json::from_str("plate")]),
            "bounds" => jobj! {
                "center" => Json::Arr(vec![
                    Json::from_f64(x), Json::from_f64(0.0), Json::from_f64(0.0),
                ]),
                "radius" => Json::from_f64(0.02),
            },
            "vars" => Json::Obj(shoe_vars),
            "attrs" => jobj! {
                "stiffness" => jobj! {
                    "dim" => Json::from_str("N/m"),
                    "value" => Json::from_f64(1.0e6),
                    "source" => source.clone(),
                },
                "part_role" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_str("plate"),
                    "source" => source.clone(),
                },
            },
        });

        members.push(jobj! {
            "id" => Json::from_str(&wheel),
            "pose" => jobj! {
                "position" => Json::Arr(vec![
                    Json::from_f64(x), Json::from_f64(0.0), Json::from_f64(0.01),
                ]),
            },
            "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
            "groups" => Json::Arr(vec![Json::from_str("wheel"), Json::from_str("bolt")]),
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
                    "source" => source.clone(),
                },
                "part_role" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_str("bolt"),
                    "source" => source.clone(),
                },
            },
        });

        for (name, dim, value) in PAIR_ATTRS.iter() {
            attributes.push(jobj! {
                "name" => Json::from_str(name),
                "owner" => pair.clone(),
                "dim" => dim_json(*dim),
                "value" => value.to_json(),
                "source" => source.clone(),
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

    let criteria = vec![
        jobj! {
            "id" => Json::from_str("mu_not_over_design"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.criterion"),
                "version" => Json::from_str("1.0"),
            },
            "reads" => quantity_list(&[("friction_coeff", "pair")]),
            "window" => jobj! { "kind" => Json::from_str("full") },
            "agg" => Json::from_str("max"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => Json::from_f64(options.mu_limit),
                    "dim" => Json::Null,
                },
            },
        },
        jobj! {
            "id" => Json::from_str("slip_within_budget"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.criterion"),
                "version" => Json::from_str("1.0"),
            },
            "reads" => quantity_list(&[("slip", "pair")]),
            "window" => jobj! { "kind" => Json::from_str("final") },
            "agg" => Json::from_str("last"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => Json::from_f64(options.slip_budget),
                    "dim" => Json::from_str("m"),
                },
            },
        },
    ];

    let mut settings = settings_block(
        "friction_frame",
        0.1,
        options.max_steps,
        options.max_substeps,
        16,
        32,
        20261024,
    );
    settings.set(
        "contact",
        jobj! {
            "impl" => jobj! {
                "id" => Json::from_str("asm.contact"),
                "version" => Json::from_str("1.0"),
            },
            "reads" => quantity_list(&[("gap", "pair"), ("contact_limit", "pair")]),
        },
    );

    jobj! {
        "members" => Json::Arr(members),
        "functions" => Json::Arr(functions),
        "attributes" => Json::Arr(attributes),
        "criteria" => Json::Arr(criteria),
        "settings" => settings,
    }
}

// ---- E-4 时序判据(取值口径是定义层的选择) ------------------------------------

/// E-4 的定义参数。
#[derive(Clone, Debug)]
pub struct TemporalOptions {
    pub members: usize,
    pub max_steps: i64,
    pub max_substeps: i64,
}

impl Default for TemporalOptions {
    fn default() -> TemporalOptions {
        TemporalOptions {
            members: 2,
            max_steps: 10,
            max_substeps: 100,
        }
    }
}

/// E-4 **时序判据**:同一份状态,**"只看终态"与"全程最坏"是判据自己的选择**。
///
/// **配方**:框架 —— 判据的 `window`(final / full / interval)+ `agg`(last / max / …)
/// 在**定义层**选定,证书第三槽里回写**实际用到的窗口**;外部 —— 无。
///
/// ⇒ 这条场景证明的是:**取法不是求值器的隐含行为,而是写在定义里的一个选择**
/// (声明的判定语义 == 求值的语义)。
pub fn temporal_criterion_definition(options: &TemporalOptions) -> Json {
    let source = jobj! {
        "id" => Json::from_str("temporal.scenario"),
        "version" => Json::from_str("1.0"),
    };

    let mut members: Vec<Json> = Vec::new();
    for index in 0..options.members {
        members.push(jobj! {
            "id" => Json::from_str(&format!("m{}", index)),
            "pose" => jobj! {
                "position" => Json::Arr(vec![
                    Json::from_f64(index as f64), Json::from_f64(0.0), Json::from_f64(0.0),
                ]),
            },
            "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
            "vars" => jobj! {
                "connected" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_i64(1),
                },
            },
            "attrs" => jobj! {
                "label" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_str("temporal"),
                    "source" => source.clone(),
                },
            },
        });
    }

    let functions = vec![jobj! {
        "id" => Json::from_str("beat"),
        "impl" => jobj! {
            "id" => Json::from_str("conf.toggle"),
            "version" => Json::from_str("1.0"),
        },
        "scope" => jobj! {
            "kind" => Json::from_str("member"),
            "predicate" => jobj! { "op" => Json::from_str("always") },
        },
        "reads" => quantity_list(&[("connected", "member")]),
        "writes" => quantity_list(&[("connected", "member")]),
        "time_scope" => Json::from_str("always"),
        "failure_policy" => Json::from_str("abort"),
    }];

    let criteria = vec![
        jobj! {
            "id" => Json::from_str("final_view"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.criterion"),
                "version" => Json::from_str("1.0"),
            },
            "reads" => quantity_list(&[("connected", "member")]),
            "window" => jobj! { "kind" => Json::from_str("final") },
            "agg" => Json::from_str("last"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => Json::from_f64(0.0),
                    "dim" => Json::Null,
                },
            },
        },
        jobj! {
            "id" => Json::from_str("worst_view"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.criterion"),
                "version" => Json::from_str("1.0"),
            },
            "reads" => quantity_list(&[("connected", "member")]),
            "window" => jobj! { "kind" => Json::from_str("full") },
            "agg" => Json::from_str("max"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => Json::from_f64(0.0),
                    "dim" => Json::Null,
                },
            },
        },
    ];

    jobj! {
        "members" => Json::Arr(members),
        "functions" => Json::Arr(functions),
        "attributes" => Json::Arr(Vec::new()),
        "criteria" => Json::Arr(criteria),
        "settings" => settings_block(
            "temporal_frame",
            0.1,
            options.max_steps,
            options.max_substeps,
            8,
            16,
            20261024,
        ),
    }
}

// ---- D-3 多速率(靠 step_req + 子步,不靠新机制) --------------------------------

/// D-3 的定义参数。
#[derive(Clone, Debug)]
pub struct MultiRateOptions {
    pub members: usize,
    /// 快过程要求的子步上限(与宏步之比 = 多速率的"倍率")。
    pub fast_max_step: f64,
    /// 宏步(慢过程的节拍)。
    pub macro_max_step: f64,
    pub max_steps: i64,
    pub max_substeps: i64,
}

impl Default for MultiRateOptions {
    fn default() -> MultiRateOptions {
        MultiRateOptions {
            members: 2,
            fast_max_step: 0.005,
            macro_max_step: 0.1,
            max_steps: 10,
            max_substeps: 100,
        }
    }
}

/// D-3 **多速率**:快过程与慢过程同场,靠**步长请求 + 子步**分开。
///
/// **配方**:框架 —— 每个函数可以带一个 `step_req`(步长**上限**);内核把
/// "宏步 / 子步 / 子步数"合成为一份**步长方案**(可见于 `step_plan` 探针);
/// 判据各自带**窗口**(快过程只看自己那一段)。外部 —— 两套动力学(本演示里是夹具)。
///
/// ⇒ 这条场景证明的是:**多速率不需要"速率分区"这种新机制** ——
/// 步长需求是**函数自己声明的**,内核按需求细分。
pub fn multirate_definition(options: &MultiRateOptions) -> Json {
    let source = jobj! {
        "id" => Json::from_str("multirate.scenario"),
        "version" => Json::from_str("1.0"),
    };

    let mut members: Vec<Json> = Vec::new();
    for index in 0..options.members {
        members.push(jobj! {
            "id" => Json::from_str(&format!("m{}", index)),
            "pose" => jobj! {
                "position" => Json::Arr(vec![
                    Json::from_f64(index as f64), Json::from_f64(0.0), Json::from_f64(0.0),
                ]),
            },
            "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
            "vars" => jobj! {
                "fast_state" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_f64(0.0),
                },
                "slow_state" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_f64(0.0),
                },
            },
            "attrs" => jobj! {
                "label" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_str("multirate"),
                    "source" => source.clone(),
                },
            },
        });
    }

    let functions = vec![
        jobj! {
            "id" => Json::from_str("fast"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.setter"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("member"),
                "predicate" => jobj! { "op" => Json::from_str("always") },
            },
            "reads" => arr_empty(),
            "writes" => quantity_list(&[("fast_state", "member")]),
            "time_scope" => Json::from_str("always"),
            "step_req" => jobj! {
                "from" => Json::from_f64(0.0),
                "to" => Json::from_f64(1.0),
                "max_step" => Json::from_f64(options.fast_max_step),
                "reason" => Json::from_str("快过程要求更细的子步"),
            },
            "failure_policy" => Json::from_str("abort"),
        },
        jobj! {
            "id" => Json::from_str("slow"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.setter"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("member"),
                "predicate" => jobj! { "op" => Json::from_str("always") },
            },
            "reads" => arr_empty(),
            "writes" => quantity_list(&[("slow_state", "member")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
    ];

    let criteria = vec![
        jobj! {
            "id" => Json::from_str("fast_window_ok"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.criterion"),
                "version" => Json::from_str("1.0"),
            },
            "reads" => quantity_list(&[("fast_state", "member")]),
            "window" => jobj! {
                "kind" => Json::from_str("interval"),
                "from" => Json::from_f64(0.0),
                "to" => Json::from_f64(0.15),
            },
            "agg" => Json::from_str("max"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => Json::from_f64(1.0),
                    "dim" => Json::Null,
                },
            },
        },
        jobj! {
            "id" => Json::from_str("run_window_ok"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.criterion"),
                "version" => Json::from_str("1.0"),
            },
            "reads" => quantity_list(&[("fast_state", "member")]),
            "window" => jobj! { "kind" => Json::from_str("full") },
            "agg" => Json::from_str("max"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => Json::from_f64(1.0),
                    "dim" => Json::Null,
                },
            },
        },
    ];

    jobj! {
        "members" => Json::Arr(members),
        "functions" => Json::Arr(functions),
        "attributes" => Json::Arr(Vec::new()),
        "criteria" => Json::Arr(criteria),
        "settings" => settings_block(
            "multirate_frame",
            options.macro_max_step,
            options.max_steps,
            options.max_substeps,
            8,
            16,
            20261024,
        ),
    }
}

// ---- N-3 拓扑重连(关系"重新出现"是运行期事实) --------------------------------

/// N-3 的定义参数。
#[derive(Clone, Debug)]
pub struct ReconnectOptions {
    pub pairs: usize,
    pub max_steps: i64,
    pub max_substeps: i64,
}

impl Default for ReconnectOptions {
    fn default() -> ReconnectOptions {
        ReconnectOptions {
            pairs: 2,
            max_steps: 10,
            max_substeps: 100,
        }
    }
}

/// N-3 **拓扑重连**:关系**消失之后又重新出现**。
///
/// **配方**:框架 —— 关系 = 一个**成员对**;成员对级量 `connected` 是这个关系**自己的状态**;
/// 一个**成员对作用域**的函数用谓词(`connected@pair == 1`)决定自己作用在哪些关系上;
/// 作用域**步初冻结** ⇒ 关系消失后**下一步**才生效,重新出现也一样。
/// 外部 —— 接触力学(这里是夹具:`conf.toggle` 翻转关系的状态)。
///
/// ⇒ 这条场景证明的是:**"关系重新出现"不需要新机制** ——
/// 它就是"作用域集合每步重算"这件事的**运行期事实**。
pub fn reconnect_definition(options: &ReconnectOptions) -> Json {
    let source = jobj! {
        "id" => Json::from_str("reconnect.scenario"),
        "version" => Json::from_str("1.0"),
    };

    let mut members: Vec<Json> = Vec::new();
    for index in 1..=options.pairs {
        let gripper = format!("gripper_{:02}", index);
        let part = format!("part_{:02}", index);
        let grip = format!("grip_{:02}", index);
        let x = 0.1 * index as f64;

        let pair = jobj! {
            "pair" => Json::Arr(vec![Json::from_str(&gripper), Json::from_str(&part)]),
            "id" => Json::from_str(&grip),
        };

        // 关系自己的两个量:connected(关系在不在)与 held(这次有没有被抓住)。
        members.push(jobj! {
            "id" => Json::from_str(&gripper),
            "pose" => jobj! {
                "position" => Json::Arr(vec![
                    Json::from_f64(x), Json::from_f64(0.0), Json::from_f64(0.0),
                ]),
            },
            "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
            "groups" => Json::Arr(vec![Json::from_str("gripper")]),
            "bounds" => jobj! {
                "center" => Json::Arr(vec![
                    Json::from_f64(x), Json::from_f64(0.0), Json::from_f64(0.0),
                ]),
                "radius" => Json::from_f64(0.02),
            },
            "vars" => jobj! {
                "connected" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_i64(1),
                    "owner" => pair.clone(),
                },
                "held" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_f64(0.0),
                    "owner" => pair.clone(),
                },
            },
            "attrs" => jobj! {
                "label" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_str("gripper"),
                    "source" => source.clone(),
                },
            },
        });

        members.push(jobj! {
            "id" => Json::from_str(&part),
            "pose" => jobj! {
                "position" => Json::Arr(vec![
                    Json::from_f64(x), Json::from_f64(0.0), Json::from_f64(0.01),
                ]),
            },
            "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
            "groups" => Json::Arr(vec![Json::from_str("part")]),
            "bounds" => jobj! {
                "center" => Json::Arr(vec![
                    Json::from_f64(x), Json::from_f64(0.0), Json::from_f64(0.01),
                ]),
                "radius" => Json::from_f64(0.01),
            },
            "vars" => Json::Obj(Vec::new()),
            "attrs" => jobj! {
                "label" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_str("part"),
                    "source" => source.clone(),
                },
            },
        });
    }

    let functions = vec![
        jobj! {
            "id" => Json::from_str("grip"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.toggle"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("pair"),
                "predicate" => jobj! { "op" => Json::from_str("always") },
            },
            "reads" => quantity_list(&[("connected", "pair")]),
            "writes" => quantity_list(&[("connected", "pair")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
        jobj! {
            "id" => Json::from_str("hold"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.setter"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("pair"),
                "predicate" => jobj! {
                    "op" => Json::from_str("eq"),
                    "read" => jobj! {
                        "name" => Json::from_str("connected"),
                        "mode" => Json::from_str("pair"),
                    },
                    "value" => Json::from_i64(1),
                },
            },
            "reads" => quantity_list(&[("connected", "pair")]),
            "writes" => quantity_list(&[("held", "pair")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
    ];

    let criteria = vec![jobj! {
        "id" => Json::from_str("relation_released"),
        "impl" => jobj! {
            "id" => Json::from_str("conf.criterion"),
            "version" => Json::from_str("1.0"),
        },
        "reads" => quantity_list(&[("connected", "pair")]),
        "window" => jobj! { "kind" => Json::from_str("full") },
        "agg" => Json::from_str("min"),
        "params" => jobj! {
            "threshold" => jobj! {
                "value" => Json::from_f64(0.0),
                "dim" => Json::Null,
            },
        },
    }];

    jobj! {
        "members" => Json::Arr(members),
        "functions" => Json::Arr(functions),
        "attributes" => Json::Arr(Vec::new()),
        "criteria" => Json::Arr(criteria),
        "settings" => settings_block(
            "reconnect_frame",
            0.1,
            options.max_steps,
            options.max_substeps,
            8,
            16,
            20261024,
        ),
    }
}

// ---- C-3 混合方法(B 档:框架不越界) ------------------------------------------

/// C-3 的定义参数。
#[derive(Clone, Debug)]
pub struct HybridOptions {
    /// 剖面数(刚体 / 质点 / 有限元各一组)。
    pub profiles: usize,
    pub max_steps: i64,
    pub max_substeps: i64,
    /// 跨剖面耦合那个扩展**声明写却不写**(模拟外部那部分出错)。
    pub coupling_fails: bool,
}

impl Default for HybridOptions {
    fn default() -> HybridOptions {
        HybridOptions {
            profiles: 1,
            max_steps: 10,
            max_substeps: 100,
            coupling_fails: true,
        }
    }
}

/// C-3 **混合方法**:刚体 + 质点 + 有限元单元**同场**。
///
/// **配方**:框架 —— 成员按**方法分组**(`groups`),每组一个扩展;**跨剖面的耦合是外部的**
/// (它要跨自由度读数据 ⇒ 归外部)。外部 —— 三种求解器 + 跨剖面耦合器。
///
/// ⇒ 这条场景证明的是(B 档边界):**框架不越界** ——
/// 外部那部分出错时,系统给的是**结构化错误**,**不是**静默通过。
pub fn hybrid_methods_definition(options: &HybridOptions) -> Json {
    let source = jobj! {
        "id" => Json::from_str("hybrid.scenario"),
        "version" => Json::from_str("1.0"),
    };

    let mut members: Vec<Json> = Vec::new();
    for index in 1..=options.profiles {
        let x = 0.1 * index as f64;

        // 剖面一:刚体(两个成员 = 一个接触界面)
        members.push(jobj! {
            "id" => Json::from_str(&format!("body_{:02}", index)),
            "pose" => jobj! {
                "position" => Json::Arr(vec![
                    Json::from_f64(x), Json::from_f64(0.0), Json::from_f64(0.0),
                ]),
            },
            "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
            "groups" => Json::Arr(vec![Json::from_str("rigid_body"), Json::from_str("profile")]),
            "vars" => jobj! {
                "rigid_state" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_f64(0.0),
                },
                "coupled_state" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_f64(0.0),
                },
            },
            "attrs" => jobj! {
                "label" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_str("rigid_body"),
                    "source" => source.clone(),
                },
            },
        });

        // 剖面二:质点
        members.push(jobj! {
            "id" => Json::from_str(&format!("mass_{:02}", index)),
            "pose" => jobj! {
                "position" => Json::Arr(vec![
                    Json::from_f64(x), Json::from_f64(0.0), Json::from_f64(0.02),
                ]),
            },
            "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
            "groups" => Json::Arr(vec![Json::from_str("point_mass"), Json::from_str("profile")]),
            "vars" => jobj! {
                "mass_state" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_f64(0.0),
                },
            },
            "attrs" => jobj! {
                "label" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_str("point_mass"),
                    "source" => source.clone(),
                },
            },
        });

        // 剖面三:有限元单元(两个成员 = 一对单元)
        for side in 1..=2 {
            let mut vars: Vec<(String, Json)> = Vec::new();
            if side == 1 {
                // 成员对级量**只声明一次**(归属键 = 这一对单元)
                vars.push((
                    "fe_state".to_string(),
                    jobj! {
                        "dim" => Json::Null,
                        "value" => Json::from_f64(0.0),
                        "owner" => jobj! {
                            "pair" => Json::Arr(vec![
                                Json::from_str(&format!("elem_{:02}_01", index)),
                                Json::from_str(&format!("elem_{:02}_02", index)),
                            ]),
                            "id" => Json::from_str(&format!("elem_pair_{:02}", index)),
                        },
                    },
                ));
            }
            members.push(jobj! {
                "id" => Json::from_str(&format!("elem_{:02}_{:02}", index, side)),
                "pose" => jobj! {
                    "position" => Json::Arr(vec![
                        Json::from_f64(x + 0.01 * side as f64),
                        Json::from_f64(0.0),
                        Json::from_f64(0.0),
                    ]),
                },
                "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
                "groups" => Json::Arr(vec![Json::from_str("fe_element"), Json::from_str("profile")]),
                "vars" => Json::Obj(vars),
                "attrs" => jobj! {
                    "label" => jobj! {
                        "dim" => Json::Null,
                        "value" => Json::from_str("fe_element"),
                        "source" => source.clone(),
                    },
                },
            });
        }
    }

    let coupling_impl = if options.coupling_fails {
        "conf.declared_no_write"
    } else {
        "conf.setter"
    };

    let functions = vec![
        jobj! {
            "id" => Json::from_str("rigid_dynamics"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.setter"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("member"),
                "predicate" => jobj! {
                    "op" => Json::from_str("in_group"),
                    "group" => Json::from_str("rigid_body"),
                },
            },
            "reads" => arr_empty(),
            "writes" => quantity_list(&[("rigid_state", "member")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
        jobj! {
            "id" => Json::from_str("mass_dynamics"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.setter"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("member"),
                "predicate" => jobj! {
                    "op" => Json::from_str("in_group"),
                    "group" => Json::from_str("point_mass"),
                },
            },
            "reads" => arr_empty(),
            "writes" => quantity_list(&[("mass_state", "member")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
        jobj! {
            "id" => Json::from_str("fe_dynamics"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.setter"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("pair"),
                "predicate" => jobj! { "op" => Json::from_str("always") },
            },
            "reads" => arr_empty(),
            "writes" => quantity_list(&[("fe_state", "pair")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
        jobj! {
            "id" => Json::from_str("coupling"),
            "impl" => jobj! {
                "id" => Json::from_str(coupling_impl),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("member"),
                "predicate" => jobj! {
                    "op" => Json::from_str("in_group"),
                    "group" => Json::from_str("rigid_body"),
                },
            },
            "reads" => arr_empty(),
            "writes" => quantity_list(&[("coupled_state", "member")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
    ];

    let criteria = vec![jobj! {
        "id" => Json::from_str("profile_ran"),
        "impl" => jobj! {
            "id" => Json::from_str("conf.criterion"),
            "version" => Json::from_str("1.0"),
        },
        "reads" => quantity_list(&[("rigid_state", "member")]),
        "window" => jobj! { "kind" => Json::from_str("final") },
        "agg" => Json::from_str("last"),
        "params" => jobj! {
            "threshold" => jobj! {
                "value" => Json::from_f64(1.0),
                "dim" => Json::Null,
            },
        },
    }];

    jobj! {
        "members" => Json::Arr(members),
        "functions" => Json::Arr(functions),
        "attributes" => Json::Arr(Vec::new()),
        "criteria" => Json::Arr(criteria),
        "settings" => settings_block(
            "hybrid_frame",
            0.1,
            options.max_steps,
            options.max_substeps,
            8,
            16,
            20261024,
        ),
    }
}

/// 空的读集。
fn arr_empty() -> Json {
    Json::Arr(Vec::new())
}

// ===========================================================================
// 走查手册轮:两个主线场景的定义构造器
// ===========================================================================
//
// ⚠ **框架一行没改** —— 这一段只是**两份新的定义 JSON**。
// 行为库是**外置的**:主线 B 需要的新行为在 `conf.fan_curve` / `conf.channel` /
// `conf.air_flow` / `conf.fan_force` / `conf.min_criterion`(规格见
// [`../../conformance/fixtures.md`](../../conformance/fixtures.md) §7)。

// ---- 主线 A:拼接装配件(逐面:该接触的接触了 · 有受力 · 有摩擦) ------------------

/// **主线 A** 的定义:**复用 M-1 的行为库,一行没改**。
///
/// 与 `m1-20-faces-20-records` 的差别在**钉住什么**:
/// 那条钉住"记录条数 = 判据数 × 作用对象数";这条钉住
/// "**该接触的都接触了 + 有受力 + 有摩擦**能不能**逐面**看见"
/// —— 靠 `state_records` 探针(逐面的 `contact_state` / `normal_force` /
/// `friction_coeff` / `slip` 与**归属键 = 成员对**)。
///
/// 追加的 `friction_within_design` 判据**本轮不判定** ⇒ 它会出现在**第四槽**
/// 的"未求值的判据"里(这正是第四槽的用处)。
pub fn assembly_bolted_plates_definition() -> Json {
    make_definition(&Options {
        faces: FACE_COUNT,
        bad_face: None,
        extra_criterion: true,
        aggregate_criterion: false,
        max_steps: 10,
        max_substeps: 100,
    })
}

// ---- 主线 B:散热器 + 风扇(粗 / 细两粒度) --------------------------------------

/// 风扇转速(1/s)—— 30 rev/s = 1800 rpm。
pub const RADIATOR_RPM: f64 = 30.0;

/// 散热器的定义参数。
#[derive(Clone, Debug)]
pub struct RadiatorOptions {
    /// `true` = 细粒度(带流场:一维平流 + 抽风力);`false` = 粗粒度(风扇当整体 + 风道阻力)。
    pub fine: bool,
    pub max_steps: i64,
    pub max_substeps: i64,
}

impl Default for RadiatorOptions {
    fn default() -> RadiatorOptions {
        RadiatorOptions {
            fine: true,
            max_steps: 10,
            max_substeps: 100,
        }
    }
}

/// 散热器的**定义**。
///
/// 结构(两个变体共用同一套"对象与关系",只是**粒度**不同):
///
/// ```text
/// 成员:fan_01(风扇) · core_01(芯)
/// 成员对:air_path_01 = (fan_01, core_01)   ← 风道 = 一对成员
/// 粗粒度:fan_curve → channel                ⇒ 判据:总风量达标
/// 细粒度:fan_curve → channel → air_flow → fan_force ⇒ 判据:温升在限值内
/// ```
///
/// * **粗粒度**:风扇 = **一个成员**(曲线系数在夹具里)· 风道 = **一对成员**;
///   状态量 2 个成员级 + 2 个成员对级。
/// * **细粒度**:多一个**流场**(风速 + 温升)与**叶片受力**;
///   状态量 2 个成员级 + 5 个成员对级。
///
/// ⇒ 这就是 §8.3 那张对照表里的"对象数 · 状态量 · 函数链 · 证据细度 · 代价"。
pub fn radiator_definition(options: &RadiatorOptions) -> Json {
    let source = jobj! {
        "id" => Json::from_str("radiator.scenario"),
        "version" => Json::from_str("1.0"),
    };

    // 成员对的作用对象标识(**外部给定**,系统不现造)。
    let pair = jobj! {
        "pair" => Json::Arr(vec![
            Json::from_str("fan_01"),
            Json::from_str("core_01"),
        ]),
        "id" => Json::from_str("air_path_01"),
    };

    // 成员对级量(声明在风扇这一侧;哪一侧承载只是语法)。
    let mut pair_vars: Vec<(String, Json)> = vec![
        ("path_dp".to_string(), jobj! {
            "dim" => Json::from_str("Pa"),
            "value" => Json::from_f64(0.0),
            "owner" => pair.clone(),
        }),
        ("path_flow".to_string(), jobj! {
            "dim" => Json::from_str("m^3/s"),
            "value" => Json::from_f64(0.0),
            "owner" => pair.clone(),
        }),
    ];
    if options.fine {
        pair_vars.push(("v".to_string(), jobj! {
            "dim" => Json::from_str("m/s"),
            "value" => Json::from_f64(0.0),
            "owner" => pair.clone(),
        }));
        pair_vars.push(("temp_rise".to_string(), jobj! {
            "dim" => Json::from_str("K"),
            "value" => Json::from_f64(0.0),
            "owner" => pair.clone(),
        }));
        pair_vars.push(("blade_load".to_string(), jobj! {
            "dim" => Json::from_str("N"),
            "value" => Json::from_f64(0.0),
            "owner" => pair.clone(),
        }));
    }

    let core_member = jobj! {
        "id" => Json::from_str("core_01"),
        "pose" => jobj! {
            "position" => Json::Arr(vec![
                Json::from_f64(0.12), Json::from_f64(0.0), Json::from_f64(0.0),
            ]),
        },
        "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
        "groups" => Json::Arr(vec![Json::from_str("core")]),
        "attrs" => jobj! {
            "part_role" => jobj! {
                "dim" => Json::Null,
                "value" => Json::from_str("core"),
                "source" => source.clone(),
            },
        },
    };

    // 成员对级量挂在风扇这一侧(声明期指定归属键)。
    let mut fan_vars: Vec<(String, Json)> = vec![
        ("fan_flow".to_string(), jobj! {
            "dim" => Json::from_str("m^3/s"),
            "value" => Json::from_f64(0.0),
        }),
        ("fan_dp".to_string(), jobj! {
            "dim" => Json::from_str("Pa"),
            "value" => Json::from_f64(0.0),
        }),
    ];
    fan_vars.extend(pair_vars);

    let fan_member = jobj! {
        "id" => Json::from_str("fan_01"),
        "pose" => jobj! {
            "position" => Json::Arr(vec![
                Json::from_f64(0.0), Json::from_f64(0.0), Json::from_f64(0.0),
            ]),
        },
        "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
        "groups" => Json::Arr(vec![Json::from_str("fan")]),
        "vars" => Json::Obj(fan_vars),
        "attrs" => jobj! {
            "rpm" => jobj! {
                "dim" => Json::from_str("s^-1"),
                "value" => Json::from_f64(RADIATOR_RPM),
                "source" => source.clone(),
            },
            "part_role" => jobj! {
                "dim" => Json::Null,
                "value" => Json::from_str("fan"),
                "source" => source.clone(),
            },
        },
    };
    let members = vec![fan_member, core_member];

    // 风道的属性(只读)—— 数值见 conformance/fixtures.md §7。
    let mut attributes: Vec<Json> = vec![jobj! {
        "name" => Json::from_str("channel_R"),
        "owner" => pair.clone(),
        "dim" => Json::from_str("Pa*s/m^3"),
        "value" => Json::from_f64(60.0),
        "source" => source.clone(),
    }];
    if options.fine {
        let extras: Vec<(&str, Option<&str>, f64)> = vec![
            ("path_area", Some("m^2"), 0.02),
            ("path_length", Some("m"), 0.2),
            ("air_dt", Some("s"), 0.01),
            ("core_heat", Some("W"), 400.0),
            ("rho", Some("kg/m^3"), 1.2),
            ("cp", Some("J/(kg*K)"), 1005.0),
            ("cd", None, 1.2),
            ("blade_area", Some("m^2"), 0.05),
        ];
        for (name, dim, value) in extras {
            attributes.push(jobj! {
                "name" => Json::from_str(name),
                "owner" => pair.clone(),
                "dim" => dim_json(dim),
                "value" => Json::from_f64(value),
                "source" => source.clone(),
            });
        }
    }

    // 函数链(顺序由**读写集**决定,不是写在这里的顺序)。
    let mut functions = vec![
        jobj! {
            "id" => Json::from_str("fan_curve"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.fan_curve"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("member"),
                "predicate" => jobj! {
                    "op" => Json::from_str("in_group"),
                    "group" => Json::from_str("fan"),
                },
            },
            "reads" => quantity_list(&[("rpm", "member")]),
            "writes" => quantity_list(&[("fan_flow", "member"), ("fan_dp", "member")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
        jobj! {
            "id" => Json::from_str("channel"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.channel"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("pair"),
                "predicate" => jobj! { "op" => Json::from_str("always") },
            },
            "reads" => quantity_list(&[
                ("fan_dp", "member"),
                ("part_role", "member"),
                ("channel_R", "pair"),
            ]),
            "writes" => quantity_list(&[("path_dp", "pair"), ("path_flow", "pair")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
    ];
    if options.fine {
        functions.push(jobj! {
            "id" => Json::from_str("air_flow"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.air_flow"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("pair"),
                "predicate" => jobj! { "op" => Json::from_str("always") },
            },
            "reads" => quantity_list(&[
                ("path_flow", "pair"),
                ("v", "pair"),
                ("temp_rise", "pair"),
                ("air_dt", "pair"),
                ("path_length", "pair"),
                ("path_area", "pair"),
                ("core_heat", "pair"),
                ("rho", "pair"),
                ("cp", "pair"),
            ]),
            "writes" => quantity_list(&[("v", "pair"), ("temp_rise", "pair")]),
            "time_scope" => Json::from_str("always"),
            "step_req" => jobj! {
                "from" => Json::from_f64(0.0),
                "to" => Json::from_f64(1.0),
                "max_step" => Json::from_f64(0.01),
                "reason" => Json::from_str("平流需要更细的子步"),
            },
            "failure_policy" => Json::from_str("abort"),
        });
        functions.push(jobj! {
            "id" => Json::from_str("fan_force"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.fan_force"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => jobj! {
                "kind" => Json::from_str("pair"),
                "predicate" => jobj! { "op" => Json::from_str("always") },
            },
            "reads" => quantity_list(&[
                ("v", "pair"),
                ("cd", "pair"),
                ("rho", "pair"),
                ("blade_area", "pair"),
            ]),
            "writes" => quantity_list(&[("blade_load", "pair")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        });
    }

    // 判据(本轮**只判定一个**;另一个出现在第四槽的"未求值的判据"里)。
    let mut criteria = vec![jobj! {
        "id" => Json::from_str("airflow_ok"),
        "impl" => jobj! {
            "id" => Json::from_str("conf.min_criterion"),
            "version" => Json::from_str("1.0"),
        },
        "reads" => quantity_list(&[("path_flow", "pair")]),
        "window" => jobj! { "kind" => Json::from_str("final") },
        "agg" => Json::from_str("last"),
        "params" => jobj! {
            "threshold" => jobj! {
                "value" => Json::from_f64(0.25),
                "dim" => Json::from_str("m^3/s"),
            },
        },
    }];
    if options.fine {
        criteria.push(jobj! {
            "id" => Json::from_str("temp_rise_ok"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.criterion"),
                "version" => Json::from_str("1.0"),
            },
            "reads" => quantity_list(&[("temp_rise", "pair")]),
            "window" => jobj! { "kind" => Json::from_str("final") },
            "agg" => Json::from_str("last"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => Json::from_f64(2.0),
                    "dim" => Json::from_str("K"),
                },
            },
        });
        criteria.push(jobj! {
            "id" => Json::from_str("thrust_ok"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.criterion"),
                "version" => Json::from_str("1.0"),
            },
            "reads" => quantity_list(&[("blade_load", "pair")]),
            "window" => jobj! { "kind" => Json::from_str("final") },
            "agg" => Json::from_str("last"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => Json::from_f64(20.0),
                    "dim" => Json::from_str("N"),
                },
            },
        });
    }

    let mut settings = settings_block(
        "radiator_frame",
        0.1,
        options.max_steps,
        options.max_substeps,
        16,
        32,
        20261024,
    );
    settings.set("frame", jobj! {
        "name" => Json::from_str("radiator_frame"),
        "units" => jobj! {
            "length" => Json::from_str("m"),
            "time" => Json::from_str("s"),
            "mass" => Json::from_str("kg"),
        },
    });

    jobj! {
        "members" => Json::Arr(members),
        "functions" => Json::Arr(functions),
        "attributes" => Json::Arr(attributes),
        "criteria" => Json::Arr(criteria),
        "settings" => settings,
    }
}

// ---- 主线 B · 变体三:邻座互热(非局部 —— 配方①) -------------------------------

/// 三块邻座散热芯的工作温度(K)—— **属性**(只读;工况给定,不是被算出来的量)。
pub const NEIGHBOR_CORE_TEMPS: [f64; 3] = [340.0, 360.0, 320.0];

/// 邻座耦合强度(无量纲)—— **属性**(只读)。
pub const NEIGHBOR_COUPLING: f64 = 0.5;

/// 邻座互热的判定上限(W)—— 判据 `cross_heat_within_limit` 的阈值。
pub const NEIGHBOR_HEAT_LIMIT: f64 = 25.0;

/// 散热芯在 x 轴上的间距(m)—— **只是位姿**;框架**不看**它(邻居关系是**声明**的)。
pub const NEIGHBOR_CORE_PITCH: f64 = 0.12;

/// 主线 B **变体三**的定义:**非局部**(多块芯之间的相互影响)。
///
/// ```text
/// 成员:core_01 · core_02 · core_03            ← 三块邻座散热芯
/// 成员对(★ 声明期落成的邻居关系):
///   nbr_01 = (core_01, core_02)                ← "core_01 与 core_02 相邻"
///   nbr_02 = (core_02, core_03)                ← "core_02 与 core_03 相邻"
/// 属性:core_temp@member(340 / 360 / 320 K)· coupling@pair(0.5)
/// 状态量:cross_heat@pair(W)· cross_heat_total@pair(W)
/// 函数链:cross_heat(conf.cross_heat)
/// 判据:cross_heat_within_limit(cross_heat ≤ 25 W)
/// ```
///
/// ⇒ 这就是**配方①**([`../../docs/USAGE.md`](../../docs/USAGE.md) §8.1):
/// **"附近"在装载期被落成声明的关系对** —— 关系集**静态**(不是运行期事实),
/// 规模 **O(N·k)**(声明数随邻居数增长),代价是"运动中的接触**延迟一步**"。
///
/// ⚠ **框架一行没改**:这一段只是**一份新的定义 JSON** + **一个外部行为**
/// (`conf.cross_heat`,规格见 [`../../conformance/fixtures.md`](../../conformance/fixtures.md) §7.8)。
///
/// ⚠ **为什么 `core_temp` 是属性而不是变量**:它在本变体里**不变**(工况给定)
/// ⇒ 属性是"不变的描述量"、**只读**、**不需要写者** ⇒ 少一个夹具。
pub fn radiator_neighbor_definition() -> Json {
    let source = jobj! {
        "id" => Json::from_str("radiator_neighbor.scenario"),
        "version" => Json::from_str("1.0"),
    };

    // ★ **声明期落成的邻居关系**:每一对 = 一个成员对 + **外部给定**的作用对象标识。
    //   (框架**不现造**标识 —— 那是 A20。)
    let pairs: [(&str, &str, &str); 2] = [
        ("core_01", "core_02", "nbr_01"),
        ("core_02", "core_03", "nbr_02"),
    ];

    let mut members: Vec<Json> = Vec::new();
    let mut attributes: Vec<Json> = Vec::new();

    for (index, name) in ["core_01", "core_02", "core_03"].iter().enumerate() {
        let mut member = jobj! {
            "id" => Json::from_str(name),
            "pose" => jobj! {
                "position" => Json::Arr(vec![
                    Json::from_f64(NEIGHBOR_CORE_PITCH * (index as f64 + 1.0)),
                    Json::from_f64(0.0),
                    Json::from_f64(0.0),
                ]),
            },
            "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
            "groups" => Json::Arr(vec![Json::from_str("core")]),
            "attrs" => jobj! {
                "core_temp" => jobj! {
                    "dim" => Json::from_str("K"),
                    "value" => Json::from_f64(NEIGHBOR_CORE_TEMPS[index]),
                    "source" => source.clone(),
                },
            },
        };
        // 成员对级量挂在**这一对的第一块芯**上(声明期指定归属键;哪一侧承载只是语法)。
        if let Some((left, right, id)) = pairs.get(index) {
            let owner = jobj! {
                "pair" => Json::Arr(vec![
                    Json::from_str(left),
                    Json::from_str(right),
                ]),
                "id" => Json::from_str(id),
            };
            let vars: Vec<(String, Json)> = vec![
                ("cross_heat".to_string(), jobj! {
                    "dim" => Json::from_str("W"),
                    "value" => Json::from_f64(0.0),
                    "owner" => owner.clone(),
                }),
                ("cross_heat_total".to_string(), jobj! {
                    "dim" => Json::from_str("W"),
                    "value" => Json::from_f64(0.0),
                    "owner" => owner.clone(),
                }),
            ];
            member.set("vars", Json::Obj(vars));
        }
        members.push(member);
    }

    // 成员对级属性:**每个邻居对一份**耦合强度(无量纲)。
    for (left, right, id) in pairs.iter() {
        attributes.push(jobj! {
            "name" => Json::from_str("coupling"),
            "owner" => jobj! {
                "pair" => Json::Arr(vec![
                    Json::from_str(left),
                    Json::from_str(right),
                ]),
                "id" => Json::from_str(id),
            },
            "dim" => Json::Null,
            "value" => Json::from_f64(NEIGHBOR_COUPLING),
            "source" => source.clone(),
        });
    }

    // 函数链:一条 —— **跨成员的影响落在声明的关系对上**。
    let functions = vec![jobj! {
        "id" => Json::from_str("cross_heat"),
        "impl" => jobj! {
            "id" => Json::from_str("conf.cross_heat"),
            "version" => Json::from_str("1.0"),
        },
        "scope" => jobj! {
            "kind" => Json::from_str("pair"),
            "predicate" => jobj! { "op" => Json::from_str("always") },
        },
        "reads" => quantity_list(&[
            ("core_temp", "member"),
            ("coupling", "pair"),
            ("cross_heat_total", "pair"),
        ]),
        "writes" => quantity_list(&[("cross_heat", "pair"), ("cross_heat_total", "pair")]),
        "time_scope" => Json::from_str("always"),
        "failure_policy" => Json::from_str("abort"),
    }];

    // 判据:**一个作用对象一条**(框架不聚合)⇒ 两个邻居对 = 两条记录。
    let criteria = vec![jobj! {
        "id" => Json::from_str("cross_heat_within_limit"),
        "impl" => jobj! {
            "id" => Json::from_str("conf.criterion"),
            "version" => Json::from_str("1.0"),
        },
        "reads" => quantity_list(&[("cross_heat", "pair")]),
        "window" => jobj! { "kind" => Json::from_str("final") },
        "agg" => Json::from_str("last"),
        "params" => jobj! {
            "threshold" => jobj! {
                "value" => Json::from_f64(NEIGHBOR_HEAT_LIMIT),
                "dim" => Json::from_str("W"),
            },
        },
    }];

    let settings = settings_block(
        "radiator_neighbor_frame",
        0.1,
        10,
        100,
        16,
        32,
        20261025,
    );

    jobj! {
        "members" => Json::Arr(members),
        "functions" => Json::Arr(functions),
        "attributes" => Json::Arr(attributes),
        "criteria" => Json::Arr(criteria),
        "settings" => settings,
    }
}


// ---- 文本槽"两片布局"的位置保持(ADR-0044 §子类 B)------------------------------

/// 文本槽"两片布局"**保持位置**的场景(ADR-0044 §子类 B 的正例)。
///
/// **场景**:成员对作用域的函数读**成员级文本**量(`part_role`)——
/// 槽是"两片"(先所有目标的第一个成员,再第二个成员)。
/// ★ **只让第二个成员有 `part_role`** ⇒ 第一个成员的位置**缺席**。
///
/// **旧行为**(缺陷):文本缓冲被**压缩** ⇒ 第二个成员的值挪到**第一个**位置
/// ⇒ 扩展以为"第一半是板" ⇒ 取了第一个成员的刚度/就位量 ⇒ 见证点是**错的**。
///
/// **新行为**:缺席位**留在原位**(指针为 NULL)⇒ 扩展读到"不匹配" ⇒
/// 正确地认出"板是第二半" ⇒ 见证点 `preload_force = 3e6 × 0.001 = 3000`。
pub fn text_slot_two_slice_definition() -> Json {
    let source = jobj! {
        "id" => Json::from_str("text_slot.scenario"),
        "version" => Json::from_str("1.0"),
    };

    // m1:**没有** `part_role` ⇒ 第一半**缺席**(这是本用例的全部意义)
    let m1 = jobj! {
        "id" => Json::from_str("m1"),
        "pose" => jobj! {
            "position" => Json::Arr(vec![
                Json::from_f64(0.0),
                Json::from_f64(0.0),
                Json::from_f64(0.0),
            ]),
        },
        "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
        "groups" => Json::Arr(vec![Json::from_str("g")]),
        "vars" => jobj! {
            "gap" => jobj! {
                "dim" => Json::from_str("m"),
                "value" => Json::from_f64(0.0),
                "owner" => jobj! {
                    "pair" => Json::Arr(vec![
                        Json::from_str("m1"),
                        Json::from_str("m2"),
                    ]),
                    "id" => Json::from_str("p1"),
                },
            },
            "preload_force" => jobj! {
                "dim" => Json::from_str("N"),
                "value" => Json::from_f64(0.0),
                "owner" => jobj! {
                    "pair" => Json::Arr(vec![
                        Json::from_str("m1"),
                        Json::from_str("m2"),
                    ]),
                    "id" => Json::from_str("p1"),
                },
            },
        },
        "attrs" => jobj! {
            "stiffness" => jobj! {
                "dim" => Json::from_str("N/m"),
                "value" => Json::from_f64(1.0e6),
                "source" => source.clone(),
            },
            "seat_shift" => jobj! {
                "dim" => Json::from_str("m"),
                "value" => Json::from_f64(0.0),
                "source" => source.clone(),
            },
        },
    };

    // m2:**有** `part_role = "plate"` ⇒ 第二半有值
    let m2 = jobj! {
        "id" => Json::from_str("m2"),
        "pose" => jobj! {
            "position" => Json::Arr(vec![
                Json::from_f64(1.0),
                Json::from_f64(0.0),
                Json::from_f64(0.0),
            ]),
        },
        "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
        "groups" => Json::Arr(vec![Json::from_str("g")]),
        "vars" => Json::Arr(Vec::new()),
        "attrs" => jobj! {
            "part_role" => jobj! {
                "dim" => Json::Null,
                "value" => Json::from_str("plate"),
                "source" => source.clone(),
            },
            "stiffness" => jobj! {
                "dim" => Json::from_str("N/m"),
                "value" => Json::from_f64(3.0e6),
                "source" => source.clone(),
            },
            "seat_shift" => jobj! {
                "dim" => Json::from_str("m"),
                "value" => Json::from_f64(0.001),
                "source" => source.clone(),
            },
        },
    };

    let functions = Json::Arr(vec![jobj! {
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
        "writes" => quantity_list(&[
            ("gap", "pair"),
            ("preload_force", "pair"),
        ]),
        "time_scope" => Json::from_str("always"),
        "failure_policy" => Json::from_str("abort"),
    }]);

    let attributes = Json::Arr(vec![jobj! {
        "name" => Json::from_str("nominal_gap"),
        "owner" => jobj! {
            "pair" => Json::Arr(vec![
                Json::from_str("m1"),
                Json::from_str("m2"),
            ]),
            "id" => Json::from_str("p1"),
        },
        "dim" => Json::from_str("m"),
        "value" => Json::from_f64(0.0),
        "source" => source.clone(),
    }]);

    let criteria = Json::Arr(vec![jobj! {
        "id" => Json::from_str("force_ok"),
        "impl" => jobj! {
            "id" => Json::from_str("conf.criterion"),
            "version" => Json::from_str("1.0"),
        },
        "reads" => quantity_list(&[("preload_force", "pair")]),
        "window" => jobj! { "kind" => Json::from_str("final") },
        "agg" => Json::from_str("last"),
        "params" => jobj! {
            "threshold" => jobj! {
                "value" => Json::from_f64(2999.0),
                "dim" => Json::from_str("N"),
            },
        },
    }]);

    let settings = settings_block("text_slot_frame", 0.1, 10, 100, 16, 16, 20261101);

    jobj! {
        "members" => Json::Arr(vec![m1, m2]),
        "functions" => functions,
        "attributes" => attributes,
        "criteria" => criteria,
        "settings" => settings,
    }
}

// ---- 声明式公式:三条真材质律(X2)----------------------------------------------

/// 声明式公式的场景(**三条真材质律**,ADR-0034 §2"材料…作为里面的**函数**来存在")。
///
/// | 材质律 | 公式 | 量纲 | 算例 |
/// |---|---|---|---|
/// | ① 滤材压降 | `k * (v / v_ref) ^ n` | `Pa` | `30 × (0.9/0.6)^1.7` |
/// | ② 风机自由风量 | `phi * u_tip * A` | `m^3/s` | `0.35 × 12 × 0.01` |
/// | ③ 区域总压降 | `filter_dp + zeta * 0.5 * rho * v * v` | `Pa` | `59.769 + 1.2 × ½ × 1.2 × 0.9²` |
///
/// **一条流路**(一对成员)+ 三个函数 ⇒ **三条材质律各自是一个函数**。
/// ★ 输入全是**成员对级属性**(只读)· 输出是**成员对级变量**(公式写)⇒
///   **写者唯一**这条不变量照旧成立。
pub fn formula_material_laws_definition() -> Json {
    let source = jobj! {
        "id" => Json::from_str("formula.scenario"),
        "version" => Json::from_str("1.0"),
    };
    let pair = jobj! {
        "pair" => Json::Arr(vec![
            Json::from_str("flow_in"),
            Json::from_str("flow_out"),
        ]),
        "id" => Json::from_str("lane_01"),
    };

    // 成员对级**变量**(公式的输出;写者唯一 ⇒ 三个公式各写一个)。
    let mut vars: Vec<(String, Json)> = vec![
        ("filter_dp".to_string(), jobj! {
            "dim" => Json::from_str("Pa"),
            "value" => Json::from_f64(0.0),
            "owner" => pair.clone(),
        }),
        ("fan_free_flow".to_string(), jobj! {
            "dim" => Json::from_str("m^3/s"),
            "value" => Json::from_f64(0.0),
            "owner" => pair.clone(),
        }),
        ("region_dp".to_string(), jobj! {
            "dim" => Json::from_str("Pa"),
            "value" => Json::from_f64(0.0),
            "owner" => pair.clone(),
        }),
    ];

    // 两个成员:第一个承载成员对级量(哪一侧承载只是语法)。
    let mut members: Vec<Json> = Vec::new();
    for (position, (name, x)) in [("flow_in", 0.0), ("flow_out", 0.1)].iter().enumerate() {
        let member_vars: Vec<(String, Json)> = if position == 0 {
            vars.clone()
        } else {
            Vec::new()
        };
        members.push(jobj! {
            "id" => Json::from_str(name),
            "pose" => jobj! {
                "position" => Json::Arr(vec![
                    Json::from_f64(*x),
                    Json::from_f64(0.0),
                    Json::from_f64(0.0),
                ]),
            },
            "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
            "groups" => Json::Arr(vec![Json::from_str("lane")]),
            "vars" => Json::Obj(member_vars),
            "attrs" => Json::obj(),
        });
    }

    // 成员对级**属性**(材质律的输入;只读)。
    let attributes = Json::Arr(vec![
        jobj! {
            "name" => Json::from_str("face_velocity"),
            "owner" => pair.clone(),
            "dim" => Json::from_str("m/s"),
            "value" => Json::from_f64(0.9),
            "source" => source.clone(),
        },
        jobj! {
            "name" => Json::from_str("v_ref"),
            "owner" => pair.clone(),
            "dim" => Json::from_str("m/s"),
            "value" => Json::from_f64(0.6),
            "source" => source.clone(),
        },
        jobj! {
            "name" => Json::from_str("filter_k"),
            "owner" => pair.clone(),
            "dim" => Json::from_str("Pa"),
            "value" => Json::from_f64(30.0),
            "source" => source.clone(),
        },
        jobj! {
            "name" => Json::from_str("u_tip"),
            "owner" => pair.clone(),
            "dim" => Json::from_str("m/s"),
            "value" => Json::from_f64(12.0),
            "source" => source.clone(),
        },
        jobj! {
            "name" => Json::from_str("blade_area"),
            "owner" => pair.clone(),
            "dim" => Json::from_str("m^2"),
            "value" => Json::from_f64(0.01),
            "source" => source.clone(),
        },
        jobj! {
            "name" => Json::from_str("rho"),
            "owner" => pair.clone(),
            "dim" => Json::from_str("kg/m^3"),
            "value" => Json::from_f64(1.2),
            "source" => source.clone(),
        },
    ]);

    let scope = jobj! {
        "kind" => Json::from_str("pair"),
        "predicate" => jobj! { "op" => Json::from_str("always") },
    };

    // ---- 三条材质律 = 三个函数(实现都是 `conf.formula`) ----
    let functions = Json::Arr(vec![
        // ① 滤材压降 Δp = k · (v / v_ref) ^ n
        jobj! {
            "id" => Json::from_str("filter_dp_law"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.formula"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => scope.clone(),
            "reads" => quantity_list(&[
                ("face_velocity", "pair"),
                ("v_ref", "pair"),
                ("filter_k", "pair"),
            ]),
            "writes" => quantity_list(&[("filter_dp", "pair")]),
            "params" => jobj! {
                "formula" => Json::from_str("k * (v / v_ref) ^ n"),
                "constants" => jobj! {
                    "n" => jobj! {
                        "value" => Json::from_f64(1.7),
                        "dim" => Json::Null,
                    },
                },
                "inputs" => jobj! {
                    "v" => jobj! {
                        "quantity" => Json::from_str("face_velocity"),
                        "mode" => Json::from_str("pair"),
                        "dim" => Json::from_str("m/s"),
                    },
                    "v_ref" => jobj! {
                        "quantity" => Json::from_str("v_ref"),
                        "mode" => Json::from_str("pair"),
                        "dim" => Json::from_str("m/s"),
                    },
                    "k" => jobj! {
                        "quantity" => Json::from_str("filter_k"),
                        "mode" => Json::from_str("pair"),
                        "dim" => Json::from_str("Pa"),
                    },
                },
                "output" => jobj! {
                    "quantity" => Json::from_str("filter_dp"),
                    "mode" => Json::from_str("pair"),
                    "dim" => Json::from_str("Pa"),
                },
            },
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
        // ② 风机自由风量 Q = φ · u_tip · A
        jobj! {
            "id" => Json::from_str("fan_free_flow_law"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.formula"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => scope.clone(),
            "reads" => quantity_list(&[
                ("u_tip", "pair"),
                ("blade_area", "pair"),
            ]),
            "writes" => quantity_list(&[("fan_free_flow", "pair")]),
            "params" => jobj! {
                "formula" => Json::from_str("phi * u_tip * A"),
                "constants" => jobj! {
                    "phi" => jobj! {
                        "value" => Json::from_f64(0.35),
                        "dim" => Json::Null,
                    },
                },
                "inputs" => jobj! {
                    "u_tip" => jobj! {
                        "quantity" => Json::from_str("u_tip"),
                        "mode" => Json::from_str("pair"),
                        "dim" => Json::from_str("m/s"),
                    },
                    "A" => jobj! {
                        "quantity" => Json::from_str("blade_area"),
                        "mode" => Json::from_str("pair"),
                        "dim" => Json::from_str("m^2"),
                    },
                },
                "output" => jobj! {
                    "quantity" => Json::from_str("fan_free_flow"),
                    "mode" => Json::from_str("pair"),
                    "dim" => Json::from_str("m^3/s"),
                },
            },
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
        // ③ 区域收敛 Δp = ζ · ½ · ρ · v²
        jobj! {
            "id" => Json::from_str("region_dp_law"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.formula"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => scope.clone(),
            "reads" => quantity_list(&[
                ("filter_dp", "pair"),
                ("face_velocity", "pair"),
                ("rho", "pair"),
            ]),
            "writes" => quantity_list(&[("region_dp", "pair")]),
            "params" => jobj! {
                "formula" => Json::from_str("filter_dp + zeta * 0.5 * rho * v * v"),
                "constants" => jobj! {
                    "zeta" => jobj! {
                        "value" => Json::from_f64(1.2),
                        "dim" => Json::Null,
                    },
                },
                "inputs" => jobj! {
                    "filter_dp" => jobj! {
                        "quantity" => Json::from_str("filter_dp"),
                        "mode" => Json::from_str("pair"),
                        "dim" => Json::from_str("Pa"),
                    },
                    "rho" => jobj! {
                        "quantity" => Json::from_str("rho"),
                        "mode" => Json::from_str("pair"),
                        "dim" => Json::from_str("kg/m^3"),
                    },
                    "v" => jobj! {
                        "quantity" => Json::from_str("face_velocity"),
                        "mode" => Json::from_str("pair"),
                        "dim" => Json::from_str("m/s"),
                    },
                },
                "output" => jobj! {
                    "quantity" => Json::from_str("region_dp"),
                    "mode" => Json::from_str("pair"),
                    "dim" => Json::from_str("Pa"),
                },
            },
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
    ]);

    // ---- 判据:三条材质律的结果各判一条 ----
    let mut criteria: Vec<Json> = Vec::new();
    for (id, quantity, threshold, dim, impl_id) in [
        ("filter_dp_ok", "filter_dp", 100.0, "Pa", "conf.criterion"),
        ("fan_free_flow_ok", "fan_free_flow", 0.01, "m^3/s", "conf.min_criterion"),
        ("region_dp_ok", "region_dp", 100.0, "Pa", "conf.criterion"),
    ] {
        criteria.push(jobj! {
            "id" => Json::from_str(id),
            "impl" => jobj! {
                "id" => Json::from_str(impl_id),
                "version" => Json::from_str("1.0"),
            },
            "reads" => quantity_list(&[(quantity, "pair")]),
            "window" => jobj! { "kind" => Json::from_str("final") },
            "agg" => Json::from_str("last"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => Json::from_f64(threshold),
                    "dim" => Json::from_str(dim),
                },
            },
        });
    }

    let settings = settings_block("formula_frame", 0.1, 10, 100, 16, 16, 20261101);

    jobj! {
        "members" => Json::Arr(members),
        "functions" => functions,
        "attributes" => attributes,
        "criteria" => Json::Arr(criteria),
        "settings" => settings,
    }
}

/// **同一个场景、两个实现**:`conf.channel` 与 `conf.formula` 算同一条风道流量律。
///
/// ★ 这是 X2 的**验收证据**(不是新场景):把 `conf.channel` 那条
/// "流量 = 压差 / 线性阻力"写成一条**公式**,两者的见证点必须**逐位一致**
/// ⇒ 证明"材质律写成公式"**不多也不少**。
///
/// | 实现 | 读集 | 写集 |
/// |---|---|---|
/// | `conf.channel` | `fan_dp@member` · `channel_R@pair` | `path_dp@pair` · `path_flow@pair` |
/// | `conf.formula` | `path_dp@pair` · `channel_R@pair` | `path_flow_formula@pair` |
///
/// (公式那一层读 `path_dp` ⇒ 两层 ⇒ 不触发 `LAYER_CONFLICT`。)
pub fn formula_channel_equivalent_definition() -> Json {
    let source = jobj! {
        "id" => Json::from_str("formula_channel.scenario"),
        "version" => Json::from_str("1.0"),
    };
    let pair = jobj! {
        "pair" => Json::Arr(vec![
            Json::from_str("fan_01"),
            Json::from_str("core_01"),
        ]),
        "id" => Json::from_str("air_path_01"),
    };

    // 成员对级变量:`conf.channel` 写两个,公式写一个。
    let pair_vars: Vec<(String, Json)> = vec![
        ("path_dp".to_string(), jobj! {
            "dim" => Json::from_str("Pa"),
            "value" => Json::from_f64(0.0),
            "owner" => pair.clone(),
        }),
        ("path_flow".to_string(), jobj! {
            "dim" => Json::from_str("m^3/s"),
            "value" => Json::from_f64(0.0),
            "owner" => pair.clone(),
        }),
        ("path_flow_formula".to_string(), jobj! {
            "dim" => Json::from_str("m^3/s"),
            "value" => Json::from_f64(0.0),
            "owner" => pair.clone(),
        }),
    ];

    // 风扇那一侧:成员级变量 `fan_dp` / `fan_flow` + 转速 + 角色。
    let mut fan_vars: Vec<(String, Json)> = vec![
        ("fan_flow".to_string(), jobj! {
            "dim" => Json::from_str("m^3/s"),
            "value" => Json::from_f64(0.0),
        }),
        ("fan_dp".to_string(), jobj! {
            "dim" => Json::from_str("Pa"),
            "value" => Json::from_f64(0.0),
        }),
    ];
    fan_vars.extend(pair_vars.clone());

    let fan_member = jobj! {
        "id" => Json::from_str("fan_01"),
        "pose" => jobj! {
            "position" => Json::Arr(vec![
                Json::from_f64(0.0),
                Json::from_f64(0.0),
                Json::from_f64(0.0),
            ]),
        },
        "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
        "groups" => Json::Arr(vec![Json::from_str("fan")]),
        "vars" => Json::Obj(fan_vars),
        "attrs" => jobj! {
            "rpm" => jobj! {
                "dim" => Json::from_str("s^-1"),
                "value" => Json::from_f64(30.0),
                "source" => source.clone(),
            },
            "part_role" => jobj! {
                "dim" => Json::Null,
                "value" => Json::from_str("fan"),
                "source" => source.clone(),
            },
        },
    };

    let core_member = jobj! {
        "id" => Json::from_str("core_01"),
        "pose" => jobj! {
            "position" => Json::Arr(vec![
                Json::from_f64(0.12),
                Json::from_f64(0.0),
                Json::from_f64(0.0),
            ]),
        },
        "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
        "groups" => Json::Arr(vec![Json::from_str("core")]),
        "vars" => Json::obj(),
        "attrs" => jobj! {
            "part_role" => jobj! {
                "dim" => Json::Null,
                "value" => Json::from_str("core"),
                "source" => source.clone(),
            },
        },
    };

    let attributes = Json::Arr(vec![jobj! {
        "name" => Json::from_str("channel_R"),
        "owner" => pair.clone(),
        "dim" => Json::from_str("Pa*s/m^3"),
        "value" => Json::from_f64(60.0),
        "source" => source.clone(),
    }]);

    let pair_scope = jobj! {
        "kind" => Json::from_str("pair"),
        "predicate" => jobj! { "op" => Json::from_str("always") },
    };
    let member_scope = jobj! {
        "kind" => Json::from_str("member"),
        "predicate" => jobj! {
            "op" => Json::from_str("in_group"),
            "group" => Json::from_str("fan"),
        },
    };

    let functions = Json::Arr(vec![
        // 风扇曲线(给 `fan_dp` 一个值)—— 与散热器那条一样。
        jobj! {
            "id" => Json::from_str("fan_curve"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.fan_curve"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => member_scope.clone(),
            "reads" => quantity_list(&[("rpm", "member")]),
            "writes" => quantity_list(&[("fan_flow", "member"), ("fan_dp", "member")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
        // 实现一:通用函数 `conf.channel`。
        jobj! {
            "id" => Json::from_str("channel_impl"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.channel"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => pair_scope.clone(),
            "reads" => quantity_list(&[("fan_dp", "member"), ("part_role", "member"), ("channel_R", "pair")]),
            "writes" => quantity_list(&[("path_dp", "pair"), ("path_flow", "pair")]),
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
        // 实现二:**同一条律,写成一条公式**。
        jobj! {
            "id" => Json::from_str("channel_formula_impl"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.formula"),
                "version" => Json::from_str("1.0"),
            },
            "scope" => pair_scope.clone(),
            "reads" => quantity_list(&[("path_dp", "pair"), ("channel_R", "pair")]),
            "writes" => quantity_list(&[("path_flow_formula", "pair")]),
            "params" => jobj! {
                "formula" => Json::from_str("dp / R"),
                "inputs" => jobj! {
                    "dp" => jobj! {
                        "quantity" => Json::from_str("path_dp"),
                        "mode" => Json::from_str("pair"),
                        "dim" => Json::from_str("Pa"),
                    },
                    "R" => jobj! {
                        "quantity" => Json::from_str("channel_R"),
                        "mode" => Json::from_str("pair"),
                        "dim" => Json::from_str("Pa*s/m^3"),
                    },
                },
                "output" => jobj! {
                    "quantity" => Json::from_str("path_flow_formula"),
                    "mode" => Json::from_str("pair"),
                    "dim" => Json::from_str("m^3/s"),
                },
            },
            "time_scope" => Json::from_str("always"),
            "failure_policy" => Json::from_str("abort"),
        },
    ]);

    // 两条判据:同一个阈值 ⇒ 见证点应该**逐位相同**。
    let criteria = Json::Arr(vec![
        jobj! {
            "id" => Json::from_str("channel_impl_ok"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.criterion"),
                "version" => Json::from_str("1.0"),
            },
            "reads" => quantity_list(&[("path_flow", "pair")]),
            "window" => jobj! { "kind" => Json::from_str("final") },
            "agg" => Json::from_str("last"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => Json::from_f64(1.0),
                    "dim" => Json::from_str("m^3/s"),
                },
            },
        },
        jobj! {
            "id" => Json::from_str("channel_formula_ok"),
            "impl" => jobj! {
                "id" => Json::from_str("conf.criterion"),
                "version" => Json::from_str("1.0"),
            },
            "reads" => quantity_list(&[("path_flow_formula", "pair")]),
            "window" => jobj! { "kind" => Json::from_str("final") },
            "agg" => Json::from_str("last"),
            "params" => jobj! {
                "threshold" => jobj! {
                    "value" => Json::from_f64(1.0),
                    "dim" => Json::from_str("m^3/s"),
                },
            },
        },
    ]);

    let settings = settings_block("formula_channel_frame", 0.1, 10, 100, 16, 16, 20261101);

    jobj! {
        "members" => Json::Arr(vec![fan_member, core_member]),
        "functions" => functions,
        "attributes" => attributes,
        "criteria" => criteria,
        "settings" => settings,
    }
}

/// **同一个场景、换一个实现**:把 [`formula_material_laws_definition`] 的
/// 滤材压降那条律换成 `conf.formula_rounded`(结果四舍五入到 3 位小数)。
///
/// ★ 用来证明"**换实现只改 `impl.id` 一行**"(X2 的验收):
/// 见证点随之改变(`59.76905579745004` ⇒ `59.769`),
/// 而信封的 `provenance.extensions` **看得出用的是哪个实现**。
pub fn formula_rounded_material_laws_definition() -> Json {
    let mut definition = formula_material_laws_definition();
    if let Json::Obj(items) = &mut definition {
        for (key, value) in items.iter_mut() {
            if key != "functions" {
                continue;
            }
            if let Json::Arr(functions) = value {
                for function in functions.iter_mut() {
                    let id = function.get("id").and_then(|value| value.as_str()).unwrap_or("");
                    if id != "filter_dp_law" {
                        continue;
                    }
                    function.set(
                        "impl",
                        jobj! {
                            "id" => Json::from_str("conf.formula_rounded"),
                            "version" => Json::from_str("1.0"),
                        },
                    );
                }
            }
        }
    }
    definition
}
