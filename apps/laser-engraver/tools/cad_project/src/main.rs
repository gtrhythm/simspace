//! F_cad · laser-engraver CAD 投影器(simspace-cad-projection/1.0)—— G2 承接 · task-8 Rust 迁移。
//!
//! ★ 从 **Space 定义的 `geom_shape` / `geom_size_x/y/z` 属性 + 装载期变体覆盖**只读投影出
//!   制造级齿轮几何(逐点齿廓 CSV + 带出处报告)。**一个字节不写 Space/变体/Run**
//!   (变体覆盖走内存叠加层,不动真源树)。
//!
//! ## 声明读集(纪律 2;像函数一样声明,不多读一个量)
//!
//! `geom_shape · geom_size_x/y/z · geom_note · gear_kind · gear_teeth · gear_module ·
//!  gear_profile_shift · gear_pressure_angle_deg · gear_shaft_dia · gear_mate` + 变体覆盖。
//! 不读 vars / functions / criteria / poses —— 物理向参数不重复声明。
//!
//! ## 算式真源
//!
//! docs/design/gear-train-A-production-package.md(§1.2 · §2 D1/D2 · §3.2 · §6.1 · §6.2 边界):
//!   d = m·z · d_b = d·cosα · d_a = m(z+2+2x) · d_f = m(z−2.5+2x) · s = πm/2 + 2x·m·tanα
//!   a = m(z₁+z₂)/2(xΣ=0) · ε_α = [√(ra1²−rb1²)+√(ra2²−rb2²)−a·sinα]/(π·m·cosα)
//!   ψ(r) = π/(2z) + inv(α) − inv(α_r),α_r = acos(r_b/r) · 根切:x < x_min = 1 − z·sin²α/2
//!
//! ## 逐点机检(非循环)
//!
//! 工作齿廓点由 ψ(r) 半角式生成;复核改走**参数化渐开线构造**(x = r_b(cos t + t·sin t),
//! y = −r_b(sin t − t·cos t),镜像后做齿位旋转),两条代码路径坐标逐点对账 ≤ 1e-9 mm。
//! 齿顶弧点极径 = r_a,根弧点极径 = r_f,同机检。
//!
//! ## 出处(纪律 3;口径 = kernel-rs/src/canonical.rs)
//!
//! provenance(schema · projector · read_set · inputs 字节 SHA-256 · overrides 逐条 · params)
//! 的 canonical SHA-256 **直接调 `simspace_kernel::canonical::canonical_hash`** ——
//! 与 Python 版(G2,2026-11-26 验收)同结构同值 ⇒ hash 逐字相同。
//!
//! ## 用法
//!
//! ```text
//! cad-project --space apps/laser-engraver/space/gear-train-A.json --out artifacts/gear-design-A
//! cad-project --space ... --variant apps/laser-engraver/variants/gear-plan-b.json \
//!     --out artifacts/gear-design-A/variants/gear-plan-b
//! cad-project --space ... --check-only   # 只算不写
//! ```

use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use simspace_kernel::canonical::canonical_hash;
use simspace_kernel::json::{self, Json};
use simspace_kernel::sha256::sha256_hex;

const SCHEMA: &str = "simspace-cad-projection/1.0";
const PROJECTOR_ID: &str = "apps.laser-engraver.cad_project";
const PROJECTOR_VERSION: &str = "1.0";

/// 声明读集(纪律 2)—— provenance 从这里出。
const READ_SET: &[&str] = &[
    "geom_shape",
    "geom_size_x",
    "geom_size_y",
    "geom_size_z",
    "geom_note",
    "gear_kind",
    "gear_teeth",
    "gear_module",
    "gear_profile_shift",
    "gear_pressure_angle_deg",
    "gear_shaft_dia",
    "gear_mate",
];

// ---------------------------------------------------------------------------
// 小工具
// ---------------------------------------------------------------------------

fn file_sha256(path: &Path) -> Result<String, String> {
    let bytes = fs::read(path).map_err(|e| format!("{}:读不了:{e}", path.display()))?;
    Ok(sha256_hex(&bytes))
}

/// Python `os.path.relpath(p)` 的常用形态:相对路径原样;绝对路径若在 CWD 下则剥前缀。
fn display_path(path: &Path) -> String {
    if path.is_absolute() {
        if let Ok(cwd) = std::env::current_dir() {
            if let Ok(rel) = path.strip_prefix(&cwd) {
                return rel.to_string_lossy().into_owned();
            }
        }
    }
    path.to_string_lossy().into_owned()
}

fn attr_entry<'a>(member: &'a Json, name: &str) -> Option<&'a Json> {
    member.get("attrs")?.get(name)
}

/// 生效值:变体覆盖(后写胜,且按成员匹配)优先,否则基准段属性值 —— 不 mutate 真源树。
fn eff_value<'a>(member: &'a Json, name: &str, overlays: &'a [(String, String, Json)]) -> Option<&'a Json> {
    let member_id = member.get("id").and_then(|v| v.as_str()).unwrap_or("");
    for (attr, mid, value) in overlays.iter().rev() {
        if attr == name && mid == member_id {
            return Some(value);
        }
    }
    attr_entry(member, name).and_then(|e| e.get("value"))
}

type Checks = Vec<(String, bool, String)>;

/// 检查属性存在且量纲正确(Python check_dim:只在**失败**时记一条 check)。
fn check_dim(checks: &mut Checks, member: &Json, overlays: &[(String, String, Json)],
             name: &str, dim: Option<&str>) -> Option<Json> {
    let id = member.get("id").and_then(|v| v.as_str()).unwrap_or("?").to_string();
    let _ = overlays;
    let entry = match attr_entry(member, name) {
        Some(e) => e,
        None => {
            checks.push((format!("{id}.{name} 在读集内"), false, "缺属性".into()));
            return None;
        }
    };
    let got = entry.get("dim").and_then(|d| d.as_str());
    let ok = match dim {
        Some(want) => got == Some(want),
        None => true,
    };
    if !ok {
        checks.push((format!("{id}.{name} 量纲 = {dim:?}"), false, format!("实得 {got:?}")));
        return None;
    }
    Some(entry.get("value").cloned().unwrap_or(Json::Null))
}

fn attr_f64(member: &Json, overlays: &[(String, String, Json)], name: &str, default: f64) -> f64 {
    match eff_value(member, name, overlays) {
        Some(v) => v.as_f64().unwrap_or(default),
        None => default,
    }
}

fn attr_str(member: &Json, overlays: &[(String, String, Json)], name: &str) -> Option<String> {
    eff_value(member, name, overlays).and_then(|v| v.as_str()).map(str::to_owned)
}

// ---------------------------------------------------------------------------
// 齿轮几何算式(真源:gear-train-A-production-package.md;与 Python 版逐式同序)
// ---------------------------------------------------------------------------

fn inv(a: f64) -> f64 {
    a.tan() - a
}

struct Gear {
    id: String,
    teeth: i64,
    alpha_deg: f64,
    x: f64,
    d: f64,
    d_b: f64,
    d_a: f64,
    d_f: f64,
    s: f64,
    alpha: f64,
    width_mm: f64,
    shaft_mm: f64,
    cad_da_mm: f64,
    note: String,
}

fn gear_geometry(id: &str, teeth: i64, module_m: f64, shift: f64, alpha_deg: f64,
                 width_mm: f64, shaft_mm: f64, cad_da_mm: f64, note: String) -> Gear {
    let m = module_m;
    let z = teeth as f64;
    let x = shift;
    let alpha = alpha_deg.to_radians();
    let d = m * z;                                    // 分度圆 d = m·z
    let d_b = d * alpha.cos();                        // 基圆 d_b = d·cosα
    let d_a = m * (z + 2.0 + 2.0 * x);                // 齿顶圆 d_a = m(z+2+2x)
    let d_f = m * (z - 2.5 + 2.0 * x);                // 齿根圆 d_f = m(z−2.5+2x)
    let s = std::f64::consts::PI * m / 2.0 + 2.0 * x * m * alpha.tan();
    Gear { id: id.to_string(), teeth, alpha_deg, x, d, d_b, d_a, d_f, s, alpha,
           width_mm, shaft_mm, cad_da_mm, note }
}

fn center_distance(g1: &Gear, g2: &Gear) -> f64 {
    let m = g1.d / g1.teeth as f64;
    m * (g1.teeth + g2.teeth) as f64 / 2.0
}

fn contact_ratio(g1: &Gear, g2: &Gear, a: f64) -> f64 {
    let alpha = g1.alpha;
    let (ra1, rb1) = (g1.d_a / 2.0, g1.d_b / 2.0);
    let (ra2, rb2) = (g2.d_a / 2.0, g2.d_b / 2.0);
    let m = g1.d / g1.teeth as f64;
    let num = (ra1 * ra1 - rb1 * rb1).sqrt() + (ra2 * ra2 - rb2 * rb2).sqrt() - a * alpha.sin();
    num / (std::f64::consts::PI * m * alpha.cos())
}

/// ψ(r) = π/(2z) + inv(α) − inv(α_r),α_r = acos(r_b/r)(生产包 §6.1 自检式)。
fn half_tooth_angle(r: f64, g: &Gear) -> f64 {
    let rb = g.d_b / 2.0;
    let a_r = (rb / r).clamp(-1.0, 1.0).acos();
    std::f64::consts::PI / (2.0 * g.teeth as f64) + inv(g.alpha) - inv(a_r)
}

#[derive(Clone, Copy, PartialEq)]
enum Kind {
    Flank,
    Tip,
    Root,
}

/// 单齿特征点:(r, half_angle, kind)。
fn tooth_points(g: &Gear, n_flank: i64) -> Vec<(f64, f64, Kind)> {
    let (r_f, r_b, r_a) = (g.d_f / 2.0, g.d_b / 2.0, g.d_a / 2.0);
    let mut pts = Vec::new();
    let start = r_f.max(r_b); // r < r_b 无渐开线(根切件:生产包 §6.2 边界 1)
    for i in 0..=n_flank {    // 工作齿廓(渐开线)两片对称
        let r = start + (r_a - start) * i as f64 / n_flank as f64;
        pts.push((r, half_tooth_angle(r, g), Kind::Flank));
    }
    let psi_a = half_tooth_angle(r_a, g);
    for i in 1..5 {           // 齿顶圆弧(4 个中间点)
        let ang = -psi_a + 2.0 * psi_a * i as f64 / 5.0;
        pts.push((r_a, ang.abs(), Kind::Tip));
    }
    if r_f < start {          // 根圆弧中点(相切圆弧 ρ 近似,生产包 §6.2 边界 1)
        pts.push((r_f, 0.0, Kind::Root));
    }
    pts
}

/// 独立构造(复核用):参数化渐开线 + 整体旋转 C = π/(2z) + inv(α)。
/// 与 ψ(r) 路径不同源:这里只给半径 r,不再调 half_tooth_angle。
fn involute_flank_point(r: f64, g: &Gear) -> (f64, f64) {
    let rb = g.d_b / 2.0;
    let t = ((r / rb) * (r / rb) - 1.0).max(0.0).sqrt(); // r = r_b·√(1+t²)
    let x = rb * (t.cos() + t * t.sin());
    let y = -rb * (t.sin() - t * t.cos());               // 镜像 ⇒ 齿廓顺旋开
    let c = std::f64::consts::PI / (2.0 * g.teeth as f64) + inv(g.alpha);
    let (ca, sa) = (c.cos(), c.sin());
    (x * ca - y * sa, x * sa + y * ca)
}

#[derive(Clone, Copy)]
struct Row {
    tooth: i64,
    x_mm: f64,
    y_mm: f64,
    r_mm: f64,
    ang_deg: f64,
    kind: Kind,
    sign: f64,
}

/// 整圈齿廓行(生产包 §6.1 格式;列序 tooth_index,x_mm,y_mm,r_mm,angle_deg)。
fn profile_rows(g: &Gear) -> Vec<Row> {
    let mut rows = Vec::new();
    let pitch = 2.0 * std::f64::consts::PI / g.teeth as f64;
    for t in 0..g.teeth {
        let base = t as f64 * pitch;
        for &(r, half, kind) in &tooth_points(g, 25) {
            for &sign in &[1.0f64, -1.0f64] {
                let ang = base + sign * half;
                rows.push(Row {
                    tooth: t,
                    x_mm: r * 1000.0 * ang.cos(),
                    y_mm: r * 1000.0 * ang.sin(),
                    r_mm: r * 1000.0,
                    ang_deg: ang.to_degrees(),
                    kind,
                    sign,
                });
            }
        }
    }
    rows
}

/// 逐点机检(非循环):flank 走独立构造对账 ≤ 1e-9 mm;tip/root 极径 = r_a / r_f。
fn verify_profile(rows: &[Row], g: &Gear, checks: &mut Checks) {
    let tol = 1e-9; // mm
    let mut bad: f64 = 0.0;
    for row in rows {
        match row.kind {
            Kind::Flank => {
                let (ix, iy) = involute_flank_point(row.r_mm / 1000.0, g);
                let y0 = iy * row.sign; // 先镜像(±齿侧),再做齿位旋转
                let base = row.tooth as f64 * 2.0 * std::f64::consts::PI / g.teeth as f64;
                let bx = ix * base.cos() - y0 * base.sin();
                let by = ix * base.sin() + y0 * base.cos();
                bad = bad.max((row.x_mm - bx * 1000.0).abs())
                          .max((row.y_mm - by * 1000.0).abs());
            }
            Kind::Tip => bad = bad.max((row.r_mm - g.d_a / 2.0 * 1000.0).abs()),
            Kind::Root => bad = bad.max((row.r_mm - g.d_f / 2.0 * 1000.0).abs()),
        }
    }
    let total = rows.len();
    checks.push((format!("齿廓逐点独立构造对账({},{total} 点)", g.id),
                 bad <= tol, format!("最大偏差 {bad:.3e} mm")));
}

// ---------------------------------------------------------------------------
// JSON 组装
// ---------------------------------------------------------------------------

fn obj(pairs: Vec<(&str, Json)>) -> Json {
    let mut o = Json::obj();
    for (k, v) in pairs {
        o.set(k, v);
    }
    o
}

fn s(v: &str) -> Json {
    Json::from_str(v)
}

fn f(v: f64) -> Json {
    Json::from_f64(v)
}

// ---------------------------------------------------------------------------
// 主流程
// ---------------------------------------------------------------------------

fn run() -> Result<i32, String> {
    let mut space_p: Option<PathBuf> = None;
    let mut variant_p: Option<PathBuf> = None;
    let mut out_p: Option<PathBuf> = None;
    let mut check_only = false;
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        match a.as_str() {
            "--space" => space_p = Some(PathBuf::from(args.next().ok_or("--space 缺值")?)),
            "--variant" => variant_p = Some(PathBuf::from(args.next().ok_or("--variant 缺值")?)),
            "--out" => out_p = Some(PathBuf::from(args.next().ok_or("--out 缺值")?)),
            "--check-only" => check_only = true,
            other => return Err(format!("未知参数 {other}")),
        }
    }
    let space_path = space_p.ok_or("--space 必须给")?;
    if !check_only && out_p.is_none() {
        return Err("--out 或 --check-only 必须给一个".into());
    }

    let mut checks: Checks = Vec::new();

    // ---- 读空间(只读;纪律 1)----
    let space_text = fs::read_to_string(&space_path)
        .map_err(|e| format!("{}:读不了:{e}", space_path.display()))?;
    let space = json::parse(&space_text).map_err(|e| format!("space 解析失败:{e}"))?;
    let members: Vec<Json> = space.get("members").and_then(|m| m.as_arr()).cloned().unwrap_or_default();
    checks.push(("space 可解析且含 members".into(), !members.is_empty(),
                 space_path.display().to_string()));

    // ---- 装载期变体覆盖(内存叠加层,不动真源树)----
    let mut overlays: Vec<(String, String, Json)> = Vec::new(); // (attr, member_id, value)
    let mut overrides_json: Vec<Json> = Vec::new();
    if let Some(vp) = &variant_p {
        let vtext = fs::read_to_string(vp).map_err(|e| format!("{}:读不了:{e}", vp.display()))?;
        let variant = json::parse(&vtext).map_err(|e| format!("变体解析失败:{e}"))?;
        checks.push(("变体文件可解析".into(), true, vp.display().to_string()));
        for (key, value) in variant.as_obj().cloned().unwrap_or_default() {
            if key.starts_with('_') {
                continue; // _note* 是注释,不是覆盖
            }
            let Some((attr_name, member_ref)) = key.split_once("@member:") else {
                checks.push((format!("变体键形态({key})"), false, "应为 attr@member:<id>".into()));
                continue;
            };
            let member = members.iter().find(|m| {
                m.get("id").and_then(|v| v.as_str()) == Some(member_ref)
            });
            let Some(member) = member else {
                checks.push((format!("变体键指向存在的成员({key})"), false,
                             format!("无成员 {member_ref}")));
                continue;
            };
            if attr_entry(member, attr_name).is_none() {
                checks.push((format!("变体覆盖的属性已声明({key})"), false,
                             format!("{member_ref} 缺 {attr_name}")));
                continue;
            }
            let member_id = member.get("id").and_then(|v| v.as_str()).unwrap_or("").to_string();
            let old = attr_entry(member, attr_name)
                .and_then(|e| e.get("value")).cloned().unwrap_or(Json::Null);
            // ★ 键序按码点升序写(pretty writer 只排对象,不排数组内元素;Python sort_keys 全排)
            overrides_json.push(obj(vec![
                ("attr", s(attr_name)),
                ("key", s(&key)),
                ("member", s(&member_id)),
                ("new", value.clone()),
                ("old", old),
            ]));
            overlays.push((attr_name.to_string(), member_id, value));
        }
    }

    // ---- 找齿轮成员 + 读集取值(成员序,与 Python dict 序一致)----
    #[derive(Clone)]
    struct RawGear {
        id: String,
        member: Json,
        teeth: i64,
    }
    let mut raw: Vec<RawGear> = Vec::new();
    for m in &members {
        if attr_str(m, &overlays, "gear_kind").as_deref() != Some("involute_spur") {
            continue;
        }
        let z = check_dim(&mut checks, m, &overlays, "gear_teeth", None);
        let _module_m = check_dim(&mut checks, m, &overlays, "gear_module", Some("m"));
        let _shaft = check_dim(&mut checks, m, &overlays, "gear_shaft_dia", Some("m"));
        let _shape = check_dim(&mut checks, m, &overlays, "geom_shape", None);
        let _size_x = check_dim(&mut checks, m, &overlays, "geom_size_x", Some("m"));
        let _size_z = check_dim(&mut checks, m, &overlays, "geom_size_z", Some("m"));
        let (Some(z), Some(_module_m), Some(_shaft), Some(_size_x), Some(_size_z)) =
            (z, _module_m, _shaft, _size_x, _size_z) else { continue };
        raw.push(RawGear {
            id: m.get("id").and_then(|v| v.as_str()).unwrap_or("?").to_string(),
            member: m.clone(),
            teeth: z.as_i64().unwrap_or(0),
        });
    }
    let mut gears: Vec<Gear> = Vec::new();
    for r in &raw {
        let m = &r.member;
        gears.push(gear_geometry(
            &r.id,
            r.teeth,
            attr_f64(m, &overlays, "gear_module", 0.0), // 生效值(变体覆盖优先)
            attr_f64(m, &overlays, "gear_profile_shift", 0.0),
            attr_f64(m, &overlays, "gear_pressure_angle_deg", 20.0),
            attr_f64(m, &overlays, "geom_size_z", 0.0) * 1000.0,
            attr_f64(m, &overlays, "gear_shaft_dia", 0.0) * 1000.0,
            attr_f64(m, &overlays, "geom_size_x", 0.0) * 1000.0,
            attr_str(m, &overlays, "geom_note").unwrap_or_default(),
        ));
    }

    // geom_size_x(CAD 包围盒)= d_a(算式)对账 —— 空间定义与算式互为见证
    for g in &gears {
        checks.push((format!("geom_size_x = d_a 对账({})", g.id),
                     (g.cad_da_mm - g.d_a * 1000.0).abs() < 1e-6,
                     format!("CAD {:.4} vs 算式 {:.4} mm", g.cad_da_mm, g.d_a * 1000.0)));
    }

    // ---- 齿轮副:中心距 + 重合度(Python:sorted(gears) 且 mid < mate)----
    let member_by_id = |id: &str| members.iter().find(|m| m.get("id").and_then(|v| v.as_str()) == Some(id));
    let mut sorted_ids: Vec<&str> = gears.iter().map(|g| g.id.as_str()).collect();
    sorted_ids.sort();
    let gear_by_id = |id: &str| gears.iter().find(|g| g.id == id);
    struct PairInfo {
        members: [String; 2],
        a_mm: f64,
        eps: f64,
    }
    let mut pairs: Vec<PairInfo> = Vec::new();
    for mid in &sorted_ids {
        let g = gear_by_id(mid).unwrap();
        let Some(mate) = member_by_id(mid)
            .and_then(|m| attr_str(m, &overlays, "gear_mate")) else { continue };
        if gear_by_id(&mate).is_none() || *mid >= mate.as_str() {
            continue;
        }
        let g2 = gear_by_id(&mate).unwrap();
        let a = center_distance(g, g2);
        let eps = contact_ratio(g, g2, a);
        pairs.push(PairInfo { members: [mid.to_string(), mate.clone()], a_mm: a * 1000.0, eps });
        checks.push((format!("重合度 ε_α ≥ 1({mid}×{mate})"), eps >= 1.0, format!("{eps:.6}")));
    }

    // ---- 缺陷清单(生产包 §2 D1/D2 口径;根切判据计入变位)----
    let mut defects: Vec<(String, Vec<Json>)> = Vec::new();
    for g in &gears {
        let z_min = 2.0 / g.alpha.sin().powi(2);
        let x_min = 1.0 - g.teeth as f64 * g.alpha.sin().powi(2) / 2.0;
        let mut d: Vec<Json> = Vec::new();
        if g.x < x_min {
            d.push(obj(vec![
                ("id", s("D1")),
                ("text", s(&format!("根切:z={} 且 x={} < x_min={:.4} (x=0 时 z_min={:.2} = 2/sin²α)",
                                    g.teeth, py_repr(g.x), x_min, z_min))),
            ]));
        }
        if g.d_f * 1000.0 < g.shaft_mm {
            d.push(obj(vec![
                ("id", s("D2")),
                ("text", s(&format!("齿根圆 {:.3} mm < 轴 ⌀{:.1} mm ⇒ 制造不可能",
                                    g.d_f * 1000.0, g.shaft_mm))),
            ]));
        }
        defects.push((g.id.clone(), d.clone()));
        checks.push((format!("缺陷判定已记录({})", g.id), true,
                     if d.is_empty() { "无".into() }
                     else { d.iter().map(|x| x.get("id").and_then(|v| v.as_str()).unwrap_or("?").to_string())
                             .collect::<Vec<_>>().join("; ") }));
    }

    // ---- 逐点齿廓 + 逐点机检 ----
    let mut profiles: Vec<(String, Vec<Row>)> = Vec::new();
    for g in &gears {
        let rows = profile_rows(g);
        verify_profile(&rows, g, &mut checks);
        profiles.push((g.id.clone(), rows));
    }

    // ---- 全成员几何(members_geom;生效值 = 基准 + 覆盖)----
    let mut members_geom: Vec<(&str, Json)> = Vec::new();
    for m in &members {
        let id = m.get("id").and_then(|v| v.as_str()).unwrap_or("?");
        let size = |name: &str| attr_f64(m, &overlays, name, 0.0) * 1000.0;
        let shape = attr_str(m, &overlays, "geom_shape");
        members_geom.push((id, obj(vec![
            ("geom_shape", shape.map(|x| s(&x)).unwrap_or(Json::Null)),
            ("geom_size_x_mm", f(size("geom_size_x"))),
            ("geom_size_y_mm", f(size("geom_size_y"))),
            ("geom_size_z_mm", f(size("geom_size_z"))),
        ])));
    }

    // ---- 出处(纪律 3):canonical 口径 = kernel-rs/src/canonical.rs(直接调内核)----
    // params 是「成员 id → 参数对象」(与 Python 版同构同值 ⇒ canonical hash 相同)。
    let mut params_obj = Json::obj();
    for g in &gears {
        params_obj.set(&g.id, obj(vec![
            ("gear_teeth", Json::from_i64(g.teeth)),
            ("gear_module_mm", f(g.d / g.teeth as f64 * 1000.0)),
            ("gear_profile_shift", f(g.x)),
            ("gear_pressure_angle_deg", f(g.alpha_deg)),
        ]));
    }
    let provenance = obj(vec![
        ("schema", s(SCHEMA)),
        ("projector", obj(vec![("id", s(PROJECTOR_ID)), ("version", s(PROJECTOR_VERSION))])),
        ("read_set", Json::arr(READ_SET.iter().map(|x| s(x)).collect())),
        ("inputs", obj(vec![
            ("space", obj(vec![
                ("path", s(&display_path(&space_path))),
                ("sha256", s(&file_sha256(&space_path)?)),
            ])),
            ("variant", match &variant_p {
                None => Json::Null,
                Some(vp) => obj(vec![
                    ("path", s(&display_path(vp))),
                    ("sha256", s(&file_sha256(vp)?)),
                ]),
            }),
        ])),
        ("overrides", Json::arr(overrides_json)),
        ("params", params_obj),
    ]);
    let hash = canonical_hash(&provenance);
    let provenance = {
        let mut p = provenance;
        p.set("hash", s(&hash));
        p
    };

    // ---- gears 报告段 ----
    let mut gears_json = Json::obj();
    for g in &gears {
        let defects = &defects.iter().find(|(id, _)| id == &g.id).unwrap().1;
        let mut gj = obj(vec![
            ("role_note", s(&g.note)),
            ("z", Json::from_i64(g.teeth)),
            ("module_mm", f(g.d / g.teeth as f64 * 1000.0)),
            ("profile_shift", f(g.x)),
            ("pressure_angle_deg", f(g.alpha_deg)),
            ("d_mm", f(g.d * 1000.0)),
            ("d_b_mm", f(g.d_b * 1000.0)),
            ("d_a_mm", f(g.d_a * 1000.0)),
            ("d_f_mm", f(g.d_f * 1000.0)),
            ("s_ref_mm", f(g.s * 1000.0)),
            ("face_width_mm", f(g.width_mm)),
            ("shaft_dia_mm", f(g.shaft_mm)),
            ("root_clearance_to_shaft_mm", f(g.d_f * 1000.0 - g.shaft_mm)),
            ("defects", Json::arr(defects.clone())),
            ("profile_csv", s(&format!("profiles/{}.csv", g.id))),
            ("profile_points", Json::from_i64(
                profiles.iter().find(|(id, _)| id == &g.id).map(|(_, r)| r.len()).unwrap_or(0) as i64)),
        ]);
        if let Some(p) = pairs.iter().find(|p| p.members.contains(&g.id)) {
            let mate = p.members.iter().find(|x| x != &&g.id).unwrap();
            gj.set("pair", obj(vec![
                ("mate", s(mate)),
                ("a_mm", f(p.a_mm)),
                ("eps_alpha", f(p.eps)),
            ]));
        }
        gears_json.set(&g.id, gj);
    }

    let mut members_geom_obj = Json::obj();
    for (id, gj) in members_geom {
        members_geom_obj.set(id, gj);
    }

    let report = obj(vec![
        ("provenance", provenance),
        ("members_geom", members_geom_obj),
        ("gears", gears_json),
    ]);

    // ---- 写产物 / 只算不写 ----
    if !check_only {
        let out_dir = out_p.unwrap();
        let prof_dir = out_dir.join("profiles");
        fs::create_dir_all(&prof_dir).map_err(|e| format!("{}:建不了目录:{e}", prof_dir.display()))?;
        let mut n_csv = 0usize;
        for (id, rows) in &profiles {
            let mut csv = String::from("tooth_index,x_mm,y_mm,r_mm,angle_deg\n");
            for row in rows {
                csv.push_str(&format!("{},{:.6},{:.6},{:.6},{:.6}\n",
                                      row.tooth, row.x_mm, row.y_mm, row.r_mm, row.ang_deg));
            }
            let path = prof_dir.join(format!("{id}.csv"));
            fs::write(&path, csv).map_err(|e| format!("{}:写不了:{e}", path.display()))?;
            n_csv += 1;
        }
        let report_path = out_dir.join("gear-report.json");
        fs::write(&report_path, json::to_string_pretty_sorted(&report) + "\n")
            .map_err(|e| format!("{}:写不了:{e}", report_path.display()))?;
        println!("写出 {} + profiles/({n_csv} 份 CSV)", report_path.display());
    }

    // ---- 机检结果(与 Python 版同文案)----
    let fails = checks.iter().filter(|(_, ok, _)| !ok).count();
    let w = checks.iter().map(|(n, _, _)| n.len()).max().unwrap_or(0);
    for (name, ok, detail) in &checks {
        println!("[{}] {:<w$}  {}", if *ok { "PASS" } else { "FAIL" }, name,
                 if *ok { String::new() } else { detail.clone() }, w = w);
    }
    println!("\n{}/{} 通过{}", checks.len() - fails, checks.len(),
             if fails == 0 { String::new() } else { format!(" —— {fails} 项失败") });
    Ok(if fails == 0 { 0 } else { 1 })
}

fn py_repr(v: f64) -> String {
    if v == v.trunc() && v.abs() < 1e16 {
        format!("{v:.1}")
    } else {
        format!("{v}")
    }
}

fn main() -> ExitCode {
    match run() {
        Ok(0) => ExitCode::SUCCESS,
        Ok(_) => ExitCode::from(1),
        Err(err) => {
            eprintln!("cad-project:{err}");
            ExitCode::from(2)
        }
    }
}
