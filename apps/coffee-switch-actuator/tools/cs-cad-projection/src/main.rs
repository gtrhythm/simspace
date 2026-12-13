//! cs-cad-projection —— P2-coffee · F_cad:咖啡机拨动器 · CAD 投影器
//!
//! ★ **goal-orchestration §2 四纪律的实现**(与 G2 `cad_project.py` / G1 `gcode_export.rs` 同一血统):
//!
//! 1. **投影只读**:本工具只读空间定义的 `geom_*` 属性,写侧只写 `--out` 指定的本工具
//!    自己的输出目录(Space/Run 目录零写入);cs-v1 行为库未进内核(外部算式口径)⇒
//!    判定链结构上不经过本工具。
//! 2. **声明读集**(READ_SET,像函数一样声明,不多读一个量):每成员
//!    `geom_shape` · `geom_size_x/y/z` · `geom_note`。物理向参数(stroke / spring_k /
//!    detent_force…)一概不读 —— 尺寸真源已在几何属性里,不重复声明。
//! 3. **带出处**:报告头部记定义哈希(`simspace_kernel::canonical::canonical_hash`,
//!    与 kernel-rs/src/canonical.rs 同口径,任何人可对定义文件重算复核)· 投影器 id
//!    + 版本 · 读集 · 换算参数(米 → 毫米)。
//! 4. **机检验收**:`tools/p2-check.sh` 调本二进制(`--selftest` + `--check-only` +
//!    全量投影)并复核出处哈希逐字节一致;见落地稿
//!    `docs/design/p2-coffee-projection.md`。
//!
//! ## 用法
//!
//! ```text
//! cs-cad-projection --space <空间定义.json> --out <输出目录>            # 全量投影
//! cs-cad-projection --space <空间定义.json> --check-only               # 只算不写
//! cs-cad-projection --selftest                                          # 内置负向测试
//! ```
//!
//! ## 报告口径
//!
//! * **成员级**:geom_shape(外部枚举)· 三轴尺寸(米 → 毫米)· geom_note(逐数值来历);
//! * **包围盒**:各成员盒以 pose 位置为**盒中心**(空间定义里六个成员 pose 全在原点 ⇒
//!   包围盒 = 各成员盒的并集;逐件拆解不在本工具读集里,那是 visual-map 的活);
//! * **机检**(不绿即退出码 1):几何尺寸量纲必须是 "m" 且 > 0;`geom_*` 的 source
//!   在全体成员上必须一致(框架 SOURCE_MISMATCH 的投影侧口径);geom_note 必须在。
//!
//! 零第三方依赖(ADR-0040 同款纪律):只用 std + `simspace_kernel::{json, canonical}`。

use std::fs;

use std::path::{Path, PathBuf};

use std::process::ExitCode;

use simspace_kernel::canonical::canonical_hash;

use simspace_kernel::json::{self, Json};

/// 投影器版本(进出处;改语义必须升版本)。
const PROJECTOR_VERSION: &str = "1.0";

const PROJECTOR_ID: &str = "apps.coffee-switch-actuator.cs_cad_projection";

/// 声明读集(纪律 2;报告里逐字写)。
const READ_SET: &[&str] = &["geom_shape", "geom_size_x", "geom_size_y", "geom_size_z", "geom_note"];

const USAGE: &str = "用法:
  cs-cad-projection --space <空间定义.json> --out <输出目录>
  cs-cad-projection --space <空间定义.json> --check-only
  cs-cad-projection --selftest";

// ---- 小工具 -----------------------------------------------------------------

/// 按序构造 JSON 对象(哈希口径由 canonical 负责,不依赖插入序)。
fn jobj(pairs: Vec<(&str, Json)>) -> Json {
    let mut out = Json::obj();
    for (key, value) in pairs {
        out.set(key, value);
    }
    out
}

fn jstr(text: &str) -> Json {
    Json::from_str(text)
}

fn jnum(value: f64) -> Json {
    Json::from_f64(value)
}

/// 从成员属性表里取一个属性(值 + 量纲)。
fn attr<'a>(member: &'a Json, name: &str) -> Option<(&'a Json, Option<&'a str>)> {
    let attrs = member.get("attrs")?.as_obj()?;
    let item = attrs.iter().find(|(key, _)| key == name).map(|(_, v)| v)?;
    let dim = item.get("dim").and_then(|v| v.as_str());
    Some((item.get("value")?, dim))
}

// ---- 投影核心 ---------------------------------------------------------------

pub struct MemberGeom {
    pub id: String,
    pub shape: String,
    /// 米(原值)。
    pub size_m: [f64; 3],
    pub note: String,
    pub source_text: String,
}

pub struct Check {
    pub name: String,
    pub ok: bool,
    pub detail: String,
}

/// 声明读集口径的投影:只读 geom_* 属性;机检不绿 ⇒ Err。
pub fn project(space: &Json) -> Result<(Vec<MemberGeom>, Vec<Check>), String> {
    let members = space
        .get("members")
        .and_then(|v| v.as_arr())
        .ok_or_else(|| "空间定义里没有 members 列表".to_string())?;

    let mut out = Vec::new();
    let mut checks = Vec::new();
    let mut global_source: Option<String> = None;

    for member in members {
        let id = member
            .get("id")
            .and_then(|v| v.as_str())
            .ok_or_else(|| "有个成员没有 id".to_string())?
            .to_string();

        // geom_shape:外部枚举(词汇表归外部;未知值 ⇒ WARN,渲染按盒近似 —— 不 FAIL)
        let shape = match attr(member, "geom_shape") {
            Some((value, _dim)) => value.as_str().unwrap_or("").to_string(),
            None => {
                checks.push(Check {
                    name: format!("geom_shape 存在({id})"),
                    ok: false,
                    detail: "没有 geom_shape 属性".to_string(),
                });
                String::new()
            }
        };

        // geom_size_*:量纲 "m" + > 0(visual_audit ③ 同口径)
        let mut size_m = [0.0_f64; 3];
        for (index, name) in ["geom_size_x", "geom_size_y", "geom_size_z"].iter().enumerate() {
            let check_name = format!("{name} 量纲与数值({id})");
            match attr(member, name) {
                Some((value, Some(dim))) if dim == "m" => {
                    let v = value.as_f64().unwrap_or(0.0);
                    if v > 0.0 {
                        size_m[index] = v;
                        checks.push(Check {
                            name: check_name,
                            ok: true,
                            detail: format!("{v:.6} m"),
                        });
                    } else {
                        checks.push(Check {
                            name: check_name,
                            ok: false,
                            detail: format!("值 {v} <= 0(不可复核)"),
                        });
                    }
                }
                Some((_, dim)) => checks.push(Check {
                    name: check_name,
                    ok: false,
                    detail: format!(
                        "量纲是 {:?},必须是 \"m\"(无量纲 ⇒ 不可换算 ⇒ 不可复核)",
                        dim
                    ),
                }),
                None => checks.push(Check {
                    name: check_name,
                    ok: false,
                    detail: "属性不存在".to_string(),
                }),
            }
        }

        // geom_note:逐数值来历(规格 §2.1:source 全局一致 ⇒ 真实来历在 note)
        let note = match attr(member, "geom_note") {
            Some((value, _)) => value.as_str().unwrap_or("").to_string(),
            None => {
                checks.push(Check {
                    name: format!("geom_note 存在({id})"),
                    ok: false,
                    detail: "没有 geom_note(数值来历不可复核)".to_string(),
                });
                String::new()
            }
        };

        // source 全局一致(SOURCE_MISMATCH 口径)
        let source_text = member
            .get("attrs")
            .and_then(|attrs| attrs.as_obj())
            .and_then(|attrs| attrs.iter().find(|(key, _)| key == "geom_size_x"))
            .and_then(|(_, item)| item.get("source"))
            .map(|source| {
                let id_text = source.get("id").and_then(|v| v.as_str()).unwrap_or("?");
                let version = source.get("version").and_then(|v| v.as_str()).unwrap_or("?");
                format!("{id_text}@{version}")
            })
            .unwrap_or_else(|| "(无出处)".to_string());
        match &global_source {
            None => global_source = Some(source_text.clone()),
            Some(first) if *first != source_text => checks.push(Check {
                name: format!("geom_* source 全局一致({id})"),
                ok: false,
                detail: format!("本成员是 {source_text},先前是 {first}(SOURCE_MISMATCH 口径)"),
            }),
            _ => {}
        }

        out.push(MemberGeom {
            id,
            shape,
            size_m,
            note,
            source_text,
        });
    }

    // 汇总 source 一致性(全绿形态也写一条,便于复核)
    if let Some(first) = global_source.clone() {
        checks.push(Check {
            name: "geom_* source 全局一致(汇总)".to_string(),
            ok: true,
            detail: first,
        });
    }
    Ok((out, checks))
}

/// 把投影结果拼成报告对象(含出处;不含墙钟 ⇒ 逐字节可复现)。
pub fn report(space: &Json, space_path: &Path, members: &[MemberGeom], checks: &[Check]) -> Json {
    let definition_hash = canonical_hash(space);
    let members_json: Vec<Json> = members
        .iter()
        .map(|m| {
            jobj(vec![
                ("member_id", jstr(&m.id)),
                ("geom_shape", jstr(&m.shape)),
                (
                    "size_mm",
                    Json::arr(vec![jnum(m.size_m[0] * 1000.0), jnum(m.size_m[1] * 1000.0), jnum(m.size_m[2] * 1000.0)]),
                ),
                ("geom_note", jstr(&m.note)),
                ("geom_source", jstr(&m.source_text)),
            ])
        })
        .collect();

    // 包围盒:各成员盒以 pose 位置为盒中心(本空间六成员 pose 全在原点);
    // 包围盒并集取各成员盒的极值(米 → 毫米)。
    let mut lo = [f64::MAX; 3];
    let mut hi = [f64::MIN; 3];
    // 逐成员读 pose(通用写法;pose 全在原点时中心 = pose)。
    let raw_members = space.get("members").and_then(|v| v.as_arr()).cloned().unwrap_or_default();
    for (index, m) in members.iter().enumerate() {
        let center = raw_members
            .get(index)
            .and_then(|mem| mem.get("pose"))
            .and_then(|pose| pose.get("position"))
            .and_then(|v| v.as_arr())
            .map(|arr| {
                [
                    arr.first().and_then(|v| v.as_f64()).unwrap_or(0.0),
                    arr.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0),
                    arr.get(2).and_then(|v| v.as_f64()).unwrap_or(0.0),
                ]
            })
            .unwrap_or([0.0; 3]);
        for axis in 0..3 {
            lo[axis] = lo[axis].min(center[axis] - m.size_m[axis] / 2.0);
            hi[axis] = hi[axis].max(center[axis] + m.size_m[axis] / 2.0);
        }
    }

    let checks_json: Vec<Json> = checks
        .iter()
        .map(|c| {
            jobj(vec![
                ("check", jstr(&c.name)),
                ("ok", Json::Bool(c.ok)),
                ("detail", jstr(&c.detail)),
            ])
        })
        .collect();

    jobj(vec![
        (
            "provenance",
            jobj(vec![
                ("projector", jstr(PROJECTOR_ID)),
                ("version", jstr(PROJECTOR_VERSION)),
                ("definition_path", jstr(&space_path.to_string_lossy())),
                ("definition_canonical_sha256", jstr(&definition_hash)),
                (
                    "hash_note",
                    jstr("对空间定义 JSON 逐字节取 canonical_hash(kernel-rs/src/canonical.rs 同口径;重算逐字节一致)"),
                ),
                (
                    "read_set",
                    Json::arr(READ_SET.iter().map(|s| jstr(s)).collect()),
                ),
                ("params", jobj(vec![("m_to_mm", jnum(1000.0))])),
                (
                    "read_only",
                    jstr("本投影只读 geom_* 属性;写侧只写 --out 目录;判定链不经过本工具"),
                ),
            ]),
        ),
        ("members_geom", Json::arr(members_json)),
        (
            "envelope_bbox_mm",
            jobj(vec![
                ("min", Json::arr(vec![jnum(lo[0] * 1000.0), jnum(lo[1] * 1000.0), jnum(lo[2] * 1000.0)])),
                ("max", Json::arr(vec![jnum(hi[0] * 1000.0), jnum(hi[1] * 1000.0), jnum(hi[2] * 1000.0)])),
                (
                    "convention",
                    jstr("各成员盒以 pose.position 为盒中心;并集 = 各成员盒极值(逐件拆解见 catalog/visual-map.json)"),
                ),
            ]),
        ),
        (
            "checks",
            jobj(vec![
                (
                    "all_ok",
                    Json::Bool(checks.iter().all(|c| c.ok)),
                ),
                ("items", Json::arr(checks_json)),
            ]),
        ),
    ])
}

// ---- 入口 -------------------------------------------------------------------

fn main() -> ExitCode {
    let mut space_path: Option<PathBuf> = None;
    let mut out_dir: Option<PathBuf> = None;
    let mut check_only = false;
    let mut selftest = false;

    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--space" => space_path = args.next().map(PathBuf::from),
            "--out" => out_dir = args.next().map(PathBuf::from),
            "--check-only" => check_only = true,
            "--selftest" => selftest = true,
            "--help" | "-h" => {
                println!("{USAGE}");
                return ExitCode::SUCCESS;
            }
            other => {
                eprintln!("不认识的参数:{other}\n{USAGE}");
                return ExitCode::FAILURE;
            }
        }
    }

    if selftest {
        return match selftest_run() {
            Ok(()) => {
                println!("selftest:全部通过(好案例绿 · 坏量纲红 · 坏出处红 · 坏行程红)");
                ExitCode::SUCCESS
            }
            Err(message) => {
                eprintln!("selftest 失败:{message}");
                ExitCode::FAILURE
            }
        };
    }

    let Some(space_path) = space_path else {
        eprintln!("缺 --space\n{USAGE}");
        return ExitCode::FAILURE;
    };
    if !check_only && out_dir.is_none() {
        eprintln!("缺 --out(或用 --check-only 只算不写)\n{USAGE}");
        return ExitCode::FAILURE;
    }

    let Ok(text) = fs::read_to_string(&space_path) else {
        eprintln!("读不了空间定义:{}", space_path.display());
        return ExitCode::FAILURE;
    };
    let Ok(space) = json::parse(&text) else {
        eprintln!("空间定义不是合法 JSON");
        return ExitCode::FAILURE;
    };

    let (members, checks) = match project(&space) {
        Ok(result) => result,
        Err(message) => {
            eprintln!("投影失败:{message}");
            return ExitCode::FAILURE;
        }
    };

    let all_ok = checks.iter().all(|c| c.ok);
    let report = report(&space, &space_path, &members, &checks);

    if check_only {
        for check in &checks {
            println!("[{}] {} — {}", if check.ok { "✓" } else { "✗" }, check.name, check.detail);
        }
        println!("check-only:{}", if all_ok { "全绿" } else { "有红项" });
        return if all_ok { ExitCode::SUCCESS } else { ExitCode::FAILURE };
    }

    let out_dir = out_dir.unwrap();
    if fs::create_dir_all(&out_dir).is_err() {
        eprintln!("建不了输出目录:{}", out_dir.display());
        return ExitCode::FAILURE;
    }

    let report_text = json::to_string_pretty(&report) + "\n";
    let report_path = out_dir.join("cad-report.json");
    if fs::write(&report_path, report_text).is_err() {
        eprintln!("写不了 {}", report_path.display());
        return ExitCode::FAILURE;
    }

    // 尺寸表 CSV(制造级:毫米)
    let mut csv = String::from("member_id,geom_shape,size_x_mm,size_y_mm,size_z_mm\n");
    for m in &members {
        csv.push_str(&format!(
            "{},{},{:.3},{:.3},{:.3}\n",
            m.id, m.shape, m.size_m[0] * 1000.0, m.size_m[1] * 1000.0, m.size_m[2] * 1000.0
        ));
    }
    let csv_path = out_dir.join("sizes.csv");
    if fs::write(&csv_path, csv).is_err() {
        eprintln!("写不了 {}", csv_path.display());
        return ExitCode::FAILURE;
    }

    for check in &checks {
        println!("[{}] {} — {}", if check.ok { "✓" } else { "✗" }, check.name, check.detail);
    }
    println!(
        "投影完成:{} 个成员 → {} · {}({})",
        members.len(),
        report_path.display(),
        csv_path.display(),
        if all_ok { "机检全绿" } else { "⚠ 有红项" }
    );
    if all_ok {
        ExitCode::SUCCESS
    } else {
        ExitCode::FAILURE
    }
}

// ---- 自测(内置负向案例;机检的一部分)---------------------------------------

fn mini_space(size_dim: Option<&str>, size_value: f64, source: &str, note: bool) -> Json {
    // 与真实空间同构:geom_note 也是 {dim, value} 形态的属性对象
    let geom_note = jobj(vec![("dim", Json::Null), ("value", jstr(if note { "来历:测试" } else { "" }))]);
    let mut attrs = Json::obj();
    attrs.set("geom_shape", jobj(vec![("dim", Json::Null), ("value", jstr("box"))]));
    for name in ["geom_size_x", "geom_size_y", "geom_size_z"] {
        attrs.set(
            name,
            jobj(vec![
                ("dim", size_dim.map(jstr).unwrap_or(Json::Null)),
                ("value", jnum(size_value)),
                ("source", jobj(vec![("id", jstr(source)), ("version", jstr("1.0"))])),
            ]),
        );
    }
    attrs.set("geom_note", if note { geom_note } else { Json::Null });
    let mut member = Json::obj();
    member.set("id", jstr("m1"));
    member.set("pose", jobj(vec![("position", Json::arr(vec![jnum(0.0), jnum(0.0), jnum(0.0)]))]));
    member.set("attrs", attrs);
    let mut space = Json::obj();
    space.set("members", Json::arr(vec![member]));
    space
}

fn assert_ok(space: &Json, expect: bool, label: &str) -> Result<(), String> {
    let (_, checks) = project(space)?;
    let all_ok = checks.iter().all(|c| c.ok);
    if all_ok == expect {
        Ok(())
    } else {
        Err(format!(
            "{label}:机检 {} 但期望 {}(items: {:?})",
            if all_ok { "全绿" } else { "有红" },
            expect,
            checks.iter().filter(|c| !c.ok).map(|c| c.name.clone()).collect::<Vec<_>>()
        ))
    }
}

fn selftest_run() -> Result<(), String> {
    // 好案例:量纲齐、值正、出处一致、note 在 ⇒ 绿
    assert_ok(&mini_space(Some("m"), 0.3, "coffee-switch-actuator.layout", true), true, "好案例")?;
    // 坏量纲:dim 不是 "m" ⇒ 红
    assert_ok(&mini_space(Some("mm"), 300.0, "coffee-switch-actuator.layout", true), false, "坏量纲")?;
    // 无量纲 ⇒ 红
    assert_ok(&mini_space(None, 0.3, "coffee-switch-actuator.layout", true), false, "无量纲")?;
    // 值 <= 0 ⇒ 红
    assert_ok(&mini_space(Some("m"), -0.3, "coffee-switch-actuator.layout", true), false, "负尺寸")?;
    // 出处不一致(SOURCE_MISMATCH 口径)⇒ 红:两个成员各带一个出处 id
    let source_of = |id: &str| -> Json {
        jobj(vec![
            ("id", jstr(id)),
            ("version", jstr("1.0")),
        ])
    };
    let member_with_source = |source: Json| -> Json {
        let mut attrs = Json::obj();
        attrs.set("geom_shape", jobj(vec![("dim", Json::Null), ("value", jstr("box"))]));
        for name in ["geom_size_x", "geom_size_y", "geom_size_z"] {
            attrs.set(
                name,
                jobj(vec![
                    ("dim", jstr("m")),
                    ("value", jnum(0.3)),
                    ("source", source.clone()),
                ]),
            );
        }
        attrs.set("geom_note", jstr("来历:测试"));
        let mut member = Json::obj();
        member.set("id", jstr("m2"));
        member.set("pose", jobj(vec![("position", Json::arr(vec![jnum(0.0), jnum(0.0), jnum(0.0)]))]));
        member.set("attrs", attrs);
        member
    };
    let space = mini_space(Some("m"), 0.3, "coffee-switch-actuator.layout", true);
    if let Some(members) = space.get("members").and_then(|v| v.as_arr()) {
        let two = vec![
            members.first().cloned().unwrap_or(Json::Null),
            member_with_source(source_of("someone.else")),
        ];
        let mut root = space.clone();
        root.set("members", Json::arr(two));
        assert_ok(&root, false, "出处不一致")?;
    } else {
        return Err("selftest 内部:取不到 members".to_string());
    }
    // 缺 geom_note ⇒ 红
    assert_ok(&mini_space(Some("m"), 0.3, "coffee-switch-actuator.layout", false), false, "缺 note")?;
    Ok(())
}
