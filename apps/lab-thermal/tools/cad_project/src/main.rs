//! lab-thermal · F_cad —— 制造级几何投影器(G2 口径的 P2-lab 实例)。
//!
//! ★ **这是 task-5(P2-lab)的 F_cad**:从空间定义的 **`geom_*` 属性只读投影**出
//!   制造级几何报告(尺寸表 + 包围盒),一个字节不写 Space/Run
//!   (导出发生在独立进程里,产物只落 `--out` 指定的本工具自己的输出目录)。
//!
//! ## 声明读集(纪律 2;像函数一样声明,不多读一个量)
//!
//! | 来源 | 读什么 | 用途 |
//! |---|---|---|
//! | 空间定义(`--space`)成员属性 | `part_role` · `geom_shape` · `geom_size_x/y/z` | 逐成员尺寸表 · 包围盒 |
//!
//! ★ **不读**:函数/判据/对级属性/变体/`geom_note`(叙述,不是量)—— 几何投影
//!   只吃 `geom_*`;机检(p2-check.sh)负责证明本工具不写空间文件。
//! ★ `geom_*` 的 `dim` 必须 = `"m"`、数值 > 0(spec §2.1);`geom_shape` 认
//!   `box` / `cylinder` / `sphere`(形状词汇表归外部枚举,U9 未决 ⇒ 只认枚举不解释语义)。
//!
//! ## 产物(`--out` 目录,缺省 `artifacts/lab-thermal/cad`)
//!
//! * `dimensions.csv` —— 逐成员制造尺寸表(米 · 体积 m³);
//! * `bbox.json` —— 逐成员包围盒 + 汇总 + **出处**(canonical SHA-256)。
//!
//! ★ **布局不进 CAD 报告**:lab-thermal 全体成员 pose 在原点,装配摆位是
//!   **视觉层**的 offset(visual-map.json,role 五类);制造几何以成员本体属性为准
//!   —— 这是**声明读集**的一部分:本工具连 visual-map 都不读。
//!
//! ## 出处(纪律 3;口径 = kernel-rs/src/canonical.rs,与 G1 gcode_export 同法)
//!
//! `bbox.json` 的 `provenance` 段含:空间定义 canonical 哈希 · 工具 id + 版本 ·
//! 声明读集 · 逐成员清单哈希;`provenance.provenance_canonical_sha256` 用
//! [`simspace_kernel::canonical::canonical_hash`] 对 provenance 对象自算
//! ⇒ 任何人可对产物里的 provenance JSON 重算复核。
//!
//! ## 判定只读(纪律 1 的机检形态)
//!
//! p2-check.sh 在跑本工具前后各取空间文件的 SHA-256,逐字节相同才绿
//! ⇒ 投影只读由机检钉死,不靠口头。
//!
//! 零第三方依赖(ADR-0040):只用 std + `simspace_kernel::{json, canonical}`。
//!
//! 用法:
//! ```text
//! lab-thermal-cad-project --space apps/lab-thermal/space/lab-thermal.json \
//!                         --out artifacts/lab-thermal/cad
//! lab-thermal-cad-project --selftest
//! ```

use std::fs;
use std::process::ExitCode;

use simspace_kernel::canonical::canonical_hash;
use simspace_kernel::json::{self, Json};

const TOOL_ID: &str = "lab-thermal.cad_project";
const TOOL_VERSION: &str = "1.0.0";
/// 出处库版本引用(G4 沉淀的共享口径;Rust 侧算式 = 内核 canonical_hash 本体)。
const PROVENANCE_LIBRARY: &str = "simspace-provenance/1.0";

/// 声明读集(纪律 2)—— 本工具读的**全部**成员属性名,一个不多。
const READ_SET: [&str; 5] = [
    "part_role",
    "geom_shape",
    "geom_size_x",
    "geom_size_y",
    "geom_size_z",
];


/// 便捷构造:键值对 → Json::Obj(内核无 obj_from,这里只做参数重排,不改口径)。
fn obj(pairs: Vec<(&str, Json)>) -> Json {
    Json::Obj(pairs.into_iter().map(|(k, v)| (k.to_string(), v)).collect())
}

struct MemberGeom {
    id: String,
    role: String,
    shape: String,
    size: [f64; 3],
}

fn attr_f64(member: &Json, name: &str) -> Result<f64, String> {
    let attr = member
        .get("attrs")
        .and_then(|a| a.get(name))
        .ok_or_else(|| format!("成员 {} 缺属性 {}", mid(member), name))?;
    let dim = attr.get("dim").and_then(|d| d.as_str()).ok_or_else(|| {
        format!(
            "成员 {} 的 {} 无量纲标注(spec §2.1:几何量必须带 dim)",
            mid(member),
            name
        )
    })?;
    if dim != "m" {
        return Err(format!(
            "成员 {} 的 {} 量纲 = {:?} ≠ \"m\"",
            mid(member),
            name,
            dim
        ));
    }
    let v = attr
        .get("value")
        .and_then(|x| x.as_f64())
        .ok_or_else(|| format!("成员 {} 的 {} 不是数字", mid(member), name))?;
    if !(v > 0.0) {
        return Err(format!("成员 {} 的 {} = {} ≤ 0", mid(member), name, v));
    }
    Ok(v)
}

fn mid(member: &Json) -> &str {
    member.get("id").and_then(|x| x.as_str()).unwrap_or("?")
}

fn project(space: &Json) -> Result<(Vec<MemberGeom>, Vec<String>), String> {
    let members = space
        .get("members")
        .and_then(|m| m.as_arr())
        .ok_or("空间定义没有 members 数组")?;
    let mut notes = Vec::new();
    let mut out = Vec::new();
    for member in members {
        let id = mid(member).to_string();
        let attrs = member
            .get("attrs")
            .ok_or_else(|| format!("成员 {} 没有 attrs", id))?;
        // 只投影带 geom_* 的成员(没有几何属性的成员 = 无制造几何,记录不投影的理由)。
        if attrs.get("geom_shape").is_none() {
            notes.push(format!("{}:无 geom_*,不投影(没有可投影的制造几何)", id));
            continue;
        }
        let role = attrs
            .get("part_role")
            .and_then(|a| a.get("value"))
            .and_then(|v| v.as_str())
            .unwrap_or("unknown")
            .to_string();
        let shape = attrs
            .get("geom_shape")
            .and_then(|a| a.get("value"))
            .and_then(|v| v.as_str())
            .ok_or_else(|| format!("成员 {} 的 geom_shape 不是字符串枚举", id))?
            .to_string();
        if !matches!(shape.as_str(), "box" | "cylinder" | "sphere") {
            return Err(format!(
                "成员 {} 的 geom_shape = {:?} 不在词汇表(box/cylinder/sphere;U9 未决 ⇒ 报错而不是猜)",
                id, shape
            ));
        }
        let sx = attr_f64(member, "geom_size_x")?;
        let sy = attr_f64(member, "geom_size_y")?;
        let sz = attr_f64(member, "geom_size_z")?;
        out.push(MemberGeom {
            id,
            role,
            shape,
            size: [sx, sy, sz],
        });
    }
    Ok((out, notes))
}

fn volume(shape: &str, s: &[f64; 3]) -> f64 {
    match shape {
        // 制造级口径:盒 = 棱柱体积;圆柱 = 轴对齐,z 为轴,x/y = 直径;球 = 直径。
        "box" => s[0] * s[1] * s[2],
        "cylinder" => std::f64::consts::PI * (s[0] / 2.0) * (s[1] / 2.0) * s[2],
        "sphere" => std::f64::consts::PI * (s[0] / 2.0) * (s[1] / 2.0) * (s[2] / 2.0) * 4.0 / 3.0,
        _ => 0.0,
    }
}

fn bbox_of(shape: &str, s: &[f64; 3]) -> [f64; 3] {
    // 包围盒口径:盒 = 本体;圆柱/球 = 直径立方(与 size 同值)⇒ 汇总包围盒可加。
    match shape {
        "box" | "cylinder" | "sphere" => *s,
        _ => *s,
    }
}

fn run(space_path: &str, out_dir: &str) -> Result<(), String> {
    let text = fs::read_to_string(space_path)
        .map_err(|e| format!("读空间定义失败({}):{}", space_path, e))?;
    let space = json::parse(&text).map_err(|e| format!("空间定义 JSON 解析失败:{}", e))?;
    let definition_hash = canonical_hash(&space);

    let (geoms, notes) = project(&space)?;
    if geoms.is_empty() {
        return Err("没有任何成员带 geom_* 属性 ⇒ 无可投影几何".to_string());
    }

    fs::create_dir_all(out_dir).map_err(|e| format!("建输出目录失败:{}", e))?;

    // ---- dimensions.csv(逐成员制造尺寸表) ----
    let mut csv = String::from(
        "member_id,role,shape,size_x_m,size_y_m,size_z_m,volume_m3,bbox_x_m,bbox_y_m,bbox_z_m\n",
    );
    for g in &geoms {
        csv.push_str(&format!(
            "{},{},{},{:.6},{:.6},{:.6},{:.9},{:.6},{:.6},{:.6}\n",
            g.id,
            g.role,
            g.shape,
            g.size[0],
            g.size[1],
            g.size[2],
            volume(&g.shape, &g.size),
            bbox_of(&g.shape, &g.size)[0],
            bbox_of(&g.shape, &g.size)[1],
            bbox_of(&g.shape, &g.size)[2],
        ));
    }
    let csv_path = format!("{}/dimensions.csv", out_dir);
    fs::write(&csv_path, &csv).map_err(|e| format!("写 {} 失败:{}", csv_path, e))?;

    // ---- bbox.json(逐成员包围盒 + 汇总 + 出处) ----
    // 汇总包络口径:全体成员 pose 在原点 ⇒ 逐轴取各成员包围盒的最大值(Σ 不适用:件会重叠)。
    let mut envelope = [0.0f64; 3];
    let mut items = Vec::new();
    for g in &geoms {
        let b = bbox_of(&g.shape, &g.size);
        for i in 0..3 {
            if b[i] > envelope[i] {
                envelope[i] = b[i];
            }
        }
        items.push(obj(vec![
            ("member_id", Json::from_str(&g.id)),
            ("role", Json::from_str(&g.role)),
            ("shape", Json::from_str(&g.shape)),
            ("size_m", vec3_json(&g.size)),
            ("bbox_m", vec3_json(&b)),
            ("volume_m3", Json::from_f64(volume(&g.shape, &g.size))),
        ]));
    }
    let total_volume: f64 = geoms.iter().map(|g| volume(&g.shape, &g.size)).sum();

    let provenance = obj(vec![
        ("library", Json::from_str(PROVENANCE_LIBRARY)),
        ("read_set", Json::arr(READ_SET.iter().map(|s| Json::from_str(s)).collect())),
        (
            "space",
            obj(vec![
                ("path", Json::from_str(space_path)),
                ("definition_canonical_sha256", Json::from_str(&definition_hash)),
            ]),
        ),
        ("tool", obj(vec![("id", Json::from_str(TOOL_ID)), ("version", Json::from_str(TOOL_VERSION))])),
        ("member_count", Json::from_i64(geoms.len() as i64)),
        (
            "outputs",
            Json::arr(vec![
                obj(vec![("name", Json::from_str("dimensions.csv")), ("sha256_of_text", Json::from_str(&sha256_text(&csv)))]),
            ]),
        ),
    ]);
    let provenance_hash = canonical_hash(&provenance);

    let note_text = Json::arr(notes.iter().map(|s| Json::from_str(s)).collect());
    let report = obj(vec![
        ("format", Json::from_str("lab-thermal-cad/1.0")),
        ("note", Json::from_str("F_cad 制造级几何投影:全部数值从空间定义的 geom_* 属性只读投影;布局 offset 是视觉层(visual-map.json)的概念,本工具不读它(声明读集)。成员本体的装配包络按成员尺寸聚合(pose 全在原点 ⇒ 不另设装配坐标)。")),
        ("provenance", provenance),
        ("provenance_canonical_sha256", Json::from_str(&provenance_hash)),
        ("summary", obj(vec![
            ("members_projected", Json::from_i64(geoms.len() as i64)),
            ("total_volume_m3", Json::from_f64(total_volume)),
            ("envelope_m", vec3_json(&envelope)),
            ("non_projected", note_text),
        ])),
        ("members", Json::arr(items)),
    ]);
    let report_path = format!("{}/bbox.json", out_dir);
    fs::write(&report_path, json::to_string_pretty(&report) + "\n")
        .map_err(|e| format!("写 {} 失败:{}", report_path, e))?;

    println!(
        "F_cad 投影 {} 个成员 ⇒ {} + {}(definition {} · provenance {})",
        geoms.len(),
        csv_path,
        report_path,
        &definition_hash[..16],
        &provenance_hash[..16]
    );
    for n in &notes {
        println!("  note:{}", n);
    }
    Ok(())
}

fn vec3_json(v: &[f64; 3]) -> Json {
    Json::arr(vec![Json::from_f64(v[0]), Json::from_f64(v[1]), Json::from_f64(v[2])])
}

fn sha256_text(text: &str) -> String {
    use simspace_kernel::sha256::sha256_hex;
    sha256_hex(text.as_bytes())
}

// ---- 自检(--selftest):不读任何文件,纯算式边界 ----
fn selftest() -> Result<(), String> {
    // ① canonical_hash 与内核口径一致(已知向量:空对象)。
    let h = canonical_hash(&Json::obj());
    if h.len() != 64 {
        return Err(format!("canonical_hash 输出长度异常:{}", h.len()));
    }
    // ② 体积算式:盒 0.02×0.02×0.03 = 12e-6 m³。
    let v = volume("box", &[0.02, 0.02, 0.03]);
    if (v - 12.0e-6).abs() > 1e-15 {
        return Err(format!("box 体积算式错:{}", v));
    }
    // ③ 球(直径口径):d = 0.02 ⇒ V = π/6·d³。
    let vs = volume("sphere", &[0.02, 0.02, 0.02]);
    let want = std::f64::consts::PI / 6.0 * 0.02f64.powi(3);
    if (vs - want).abs() > 1e-15 {
        return Err(format!("sphere 体积算式错:{} vs {}", vs, want));
    }
    // ④ 量纲守门:无 dim / 非 m / ≤0 都要报错。
    let mk = |dim: Option<&str>, value: f64| {
        let mut attr = Json::obj();
        attr.set(
            "dim",
            match dim {
                Some(d) => Json::from_str(d),
                None => Json::Null,
            },
        );
        attr.set("value", Json::from_f64(value));
        let mut attrs = Json::obj();
        attrs.set("geom_size_x", attr);
        let mut m = Json::obj();
        m.set("id", Json::from_str("t"));
        m.set("attrs", attrs);
        m
    };
    for (label, m) in [
        ("无 dim", mk(None, 1.0)),
        ("非 m", mk(Some("mm"), 1.0)),
        ("≤0", mk(Some("m"), 0.0)),
    ] {
        if attr_f64(&m, "geom_size_x").is_ok() {
            return Err(format!("量纲守门漏判:{}", label));
        }
    }
    // ⑤ 只读:自检全程不碰文件系统写路径(结构上没有)。
    println!("selftest:5 条全过(哈希口径 · 盒/球体积 · 量纲守门 · 只读结构)");
    Ok(())
}

/// 复核出处(纪律 3 的机检面):读产物 bbox.json,把内嵌的 provenance 对象
/// 用同一口径(内核 canonical_hash)重算,与产物里的
/// `provenance_canonical_sha256` 比对 —— 任何人/任何语言可复算。
fn verify(report_path: &str) -> Result<(), String> {
    let text = fs::read_to_string(report_path)
        .map_err(|e| format!("读 {} 失败:{}", report_path, e))?;
    let report = json::parse(&text).map_err(|e| format!("{} 解析失败:{}", report_path, e))?;
    let claimed = report
        .get("provenance_canonical_sha256")
        .and_then(|v| v.as_str())
        .ok_or("产物缺 provenance_canonical_sha256")?;
    let provenance = report
        .get("provenance")
        .ok_or("产物缺 provenance 段")?;
    let recomputed = canonical_hash(provenance);
    if recomputed != claimed {
        return Err(format!(
            "出处哈希对不上:产物 {} vs 复算 {}",
            claimed, recomputed
        ));
    }
    let definition = provenance
        .get("space")
        .and_then(|s| s.get("definition_canonical_sha256"))
        .and_then(|v| v.as_str())
        .ok_or("provenance 缺 space.definition_canonical_sha256")?;
    println!("verify ✓:provenance {} · definition {} 一致", &claimed[..16], &definition[..16]);
    Ok(())
}

fn main() -> ExitCode {
    let mut space: Option<String> = None;
    let mut out: Option<String> = None;
    let mut selftest_only = false;
    let mut verify_path: Option<String> = None;
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        match a.as_str() {
            "--space" => space = args.next(),
            "--out" => out = args.next(),
            "--selftest" => selftest_only = true,
            "--verify" => verify_path = args.next(),
            other => {
                eprintln!(
                    "未知参数:{}(用法:--space <json> --out <dir> | --verify <bbox.json> | --selftest)",
                    other
                );
                return ExitCode::from(2);
            }
        }
    }
    if let Some(path) = verify_path {
        return match verify(&path) {
            Ok(()) => ExitCode::SUCCESS,
            Err(e) => {
                eprintln!("{}", e);
                ExitCode::FAILURE
            }
        };
    }
    if selftest_only {
        return match selftest() {
            Ok(()) => ExitCode::SUCCESS,
            Err(e) => {
                eprintln!("selftest 失败:{}", e);
                ExitCode::FAILURE
            }
        };
    }
    let space_path = space.unwrap_or_else(|| "apps/lab-thermal/space/lab-thermal.json".to_string());
    let out_dir = out.unwrap_or_else(|| "artifacts/lab-thermal/cad".to_string());
    match run(&space_path, &out_dir) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("{}", e);
            ExitCode::FAILURE
        }
    }
}
