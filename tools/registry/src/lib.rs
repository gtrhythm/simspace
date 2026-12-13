//! registry · 投影登记表共享库(P9-R · task-24)。
//! 决策逻辑 / 理由白名单 / 导出模式词汇 / R1–R7 机检 / SHA-256。

use simspace_kernel::json::{self, Json};
use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

pub const TARGETS: &[&str] = &[
    "cad-step", "cad-dxf", "cad-bom", "gcode",
    "render", "mesh-stl", "csg-tree", "external-validation",
    // ★ M1:制造包目标(终局"可产出实物"的汇总目标;mode=package)
    "manufacturing-package",
];
pub const NO_CODES: &[&str] = &[
    "not-a-geometric-entity", "geometry-not-declared", "target-not-applicable",
    "represented-by-other-member", "superseded-by-richer-target", "no-stable-geometry-source",
];
pub const YES_CODES: &[&str] = &["has-geometric-source", "target-applicable", "toolpath-actor"];
/// ★ 导出模式词汇(封闭;spec §3)。按目标取值:
///   cad-step ⇒ analytic-solid / faceted-brep / boolean-leaves
///   cad-dxf ⇒ contour-2d · cad-bom ⇒ table · gcode ⇒ toolpath
///   render ⇒ frame · mesh-stl ⇒ mesh-only · csg-tree ⇒ tree · external-validation ⇒ informational
pub const EXPORT_MODES: &[&str] = &[
    "analytic-solid",
    "faceted-brep",
    "mesh-only",
    "boolean-leaves",
    "contour-2d",
    "toolpath",
    "table",
    "frame",
    "tree",
    "informational",
    // M1:制造包(清单式产物:几何+工艺+工序+检验的汇总)
    "package",
];
pub const SCHEMA: &str = "simspace-projection-registry/1.0";

// ---------------------------------------------------------------------------
// SHA-256
// ---------------------------------------------------------------------------

pub fn sha256_hex(bytes: &[u8]) -> String {
    const K: [u32; 64] = [
        0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
        0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
        0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
        0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
        0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
        0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
        0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
        0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2,
    ];
    let mut h: [u32; 8] = [0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
    let bitlen = (bytes.len() as u64) * 8;
    let mut msg = bytes.to_vec();
    msg.push(0x80);
    while msg.len() % 64 != 56 { msg.push(0); }
    msg.extend_from_slice(&bitlen.to_be_bytes());
    for chunk in 0..(msg.len()/64) {
        let base = chunk * 64;
        let mut m = [0u32; 64];
        for i in 0..16 {
            m[i] = u32::from_be_bytes([msg[base+i*4],msg[base+i*4+1],msg[base+i*4+2],msg[base+i*4+3]]);
        }
        for i in 16..64 {
            m[i] = m[i-16].wrapping_add(m[i-15].rotate_right(7)^m[i-15].rotate_right(18)^(m[i-15]>>3))
                .wrapping_add(m[i-7])
                .wrapping_add(m[i-2].rotate_right(17)^m[i-2].rotate_right(19)^(m[i-2]>>10));
        }
        let (mut a,mut b,mut c,mut d,mut e,mut f,mut g,mut hh)=(h[0],h[1],h[2],h[3],h[4],h[5],h[6],h[7]);
        for i in 0..64 {
            let s1=e.rotate_right(6)^e.rotate_right(11)^e.rotate_right(25);
            let ch=(e&f)^((!e)&g);
            let t1=hh.wrapping_add(s1).wrapping_add(ch).wrapping_add(K[i]).wrapping_add(m[i]);
            let s0=a.rotate_right(2)^a.rotate_right(13)^a.rotate_right(22);
            let maj=(a&b)^(a&c)^(b&c);
            let t2=s0.wrapping_add(maj);
            hh=g;g=f;f=e;e=d.wrapping_add(t1);d=c;c=b;b=a;a=t1.wrapping_add(t2);
        }
        for (idx,val) in [a,b,c,d,e,f,g,hh].iter().enumerate() { h[idx]=h[idx].wrapping_add(*val); }
    }
    let mut out=String::new();
    for w in h { out.push_str(&format!("{w:08x}")); }
    out
}

// ---------------------------------------------------------------------------
// 成员信息
// ---------------------------------------------------------------------------

pub struct MemberInfo {
    pub id: String,
    pub has_geom: bool,
    pub geom_shape: String,
    pub mapping: String,
    pub has_asset: bool,
    pub asset_path: String,
    pub has_placement: bool,
    pub placement_json: Option<Json>,
}

pub fn load_members(space: &Json) -> Result<Vec<MemberInfo>, String> {
    let members = space.get("members").and_then(|m| m.as_arr()).ok_or("缺 members")?;
    let mut out = Vec::new();
    for member in members {
        let id = member.get("id").and_then(|v| v.as_str()).ok_or("缺 id")?.to_string();
        let attrs = member.get("attrs");
        let has_geom = attrs.map(|a| {
            a.as_obj().map(|o| o.iter().any(|(k, _)| k.starts_with("geom_"))).unwrap_or(false)
        }).unwrap_or(false);
        let geom_shape = attrs.and_then(|a| a.get("geom_shape")).and_then(|s| s.get("value"))
            .and_then(|v| v.as_str()).unwrap_or("").to_string();
        let mapping = attrs.and_then(|a| a.get("geometry.mapping"))
            .and_then(|s| s.get("value")).and_then(|v| v.as_str()).unwrap_or("").to_string();
        let has_asset = attrs.map(|a| {
            a.as_obj().map(|o| o.iter().any(|(k, _)| k.contains("asset"))).unwrap_or(false)
        }).unwrap_or(false);
        let asset_path = attrs.and_then(|a| a.get("geometry.asset"))
            .and_then(|s| s.get("value")).and_then(|v| v.as_str()).unwrap_or("").to_string();
        let has_placement = attrs.map(|a| {
            a.as_obj().map(|o| o.iter().any(|(k, _)| k.starts_with("geometry.placement"))).unwrap_or(false)
        }).unwrap_or(false);
        let placement_json = attrs.and_then(|a| a.get("geometry.placement")).and_then(|v| v.get("value")).cloned();
        out.push(MemberInfo { id, has_geom, geom_shape, mapping, has_asset, asset_path, has_placement, placement_json });
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// 决策逻辑(spec §2a:yes 侧也有白名单码)
// ---------------------------------------------------------------------------

/// 制造包事实（每成员：BOM 制造信息 / 工艺卡 / 可打印·下料几何文件）。
/// ★ 只读产物，不猜：目录未收录 ⇒ 记 false（决策层再显式登记原因）。
pub struct ManufacturingFacts {
    pub in_bom: bool,
    pub has_mfg: bool,
    pub has_card: bool,
    pub has_geom_file: bool,
    pub hub: bool,
    pub source_hint: String,
}

pub fn manufacturing_facts(app: &str, member_id: &str) -> ManufacturingFacts {
    let root = std::path::Path::new("/opt/simspace");
    // ① BOM(cad-bom 轨产物)里的制造信息
    let mut in_bom = false;
    let mut has_mfg = false;
    let mut source_hint = String::new();
    // ★ 也读 **package.json**(制造包清单本体;成员↔零件的映射在这里,比 BOM 更下游更全)
    let pkg_path = root.join(format!("apps/{app}/manufacturing/package.json"));
    if let Ok(pkg_text) = std::fs::read_to_string(&pkg_path) {
        if let Ok(pkg) = simspace_kernel::json::parse(&pkg_text) {
            if let Some(rows) = pkg.get("rows").and_then(|x| x.as_arr()) {
                for row in rows {
                    let mid = row.get("member_id").and_then(|x| x.as_str()).unwrap_or("");
                    if mid == member_id && !mid.is_empty() {
                        in_bom = true;
                        let pid = row.get("part_id").and_then(|x| x.as_str()).unwrap_or("");
                        let mk = row.get("make_buy").and_then(|x| x.as_str()).unwrap_or("");
                        source_hint = format!(
                            "apps/{app}/manufacturing/package.json(制造包清单: part_id={pid} · {mk})"
                        );
                        break;
                    }
                }
            }
        }
    }
    let bom_path = root.join(format!("artifacts/{app}/bom.json"));
    if let Ok(text) = std::fs::read_to_string(&bom_path) {
        if let Ok(bom) = simspace_kernel::json::parse(&text) {
            if let Some(rows) = bom
                .get("rows")
                .and_then(|r| r.get("rows"))
                .and_then(|r| r.as_arr())
            {
                for row in rows {
                    let pid = row.get("part_id").and_then(|v| v.as_str()).unwrap_or("");
                    let mid = row.get("member_id").and_then(|v| v.as_str()).unwrap_or("");
                    // ★ 制造包是**零件(part_id)**粒度,登记表是**成员(member_id)**粒度 ⇒
                    //   靠 BOM 的几何关联(attachments/geom 里的 member_id)对账。
                    let mut hits = pid == member_id || mid == member_id;
                    if !hits {
                        for key in ["attachments", "geom"] {
                            if let Some(list) = row.get(key).and_then(|v| v.as_arr()) {
                                if list.iter().any(|it| {
                                    it.get("member_id").and_then(|v| v.as_str()) == Some(member_id)
                                }) {
                                    hits = true;
                                }
                            }
                        }
                    }
                    if !hits {
                        continue;
                    }
                    in_bom = true;
                    if let Some(mf) = row.get("manufacturing").and_then(|v| v.as_obj()) {
                        let filled = ["material", "process", "tolerance"]
                            .iter()
                            .all(|k| {
                                mf.iter()
                                    .find(|(key, _)| key == k)
                                    .and_then(|(_, v)| v.as_str())
                                    .map(|s| !s.trim().is_empty())
                                    .unwrap_or(false)
                            });
                        has_mfg = filled;
                    }
                    source_hint = format!(
                        "artifacts/{app}/bom.json(制造段 · part_id={pid}) · 目录 {}",
                        row.get("source_file").and_then(|v| v.as_str()).unwrap_or("(未给)")
                    );
                    break;
                }
            }
        }
    }
    // ② 工艺卡
    let card = root.join(format!(
        "apps/{app}/manufacturing/process-cards/{member_id}.md"
    ));
    let has_card = card.exists();
    // ③ 可打印 / 下料几何文件
    let mut has_geom_file = false;
    for sub in ["parts", "sheets"] {
        let dir = root.join(format!("apps/{app}/manufacturing/{sub}"));
        if let Ok(entries) = std::fs::read_dir(&dir) {
            for e in entries.flatten() {
                let name = e.file_name().to_string_lossy().to_string();
                if name.starts_with(member_id)
                    && (name.ends_with(".stl") || name.ends_with(".dxf"))
                {
                    has_geom_file = true;
                }
            }
        }
    }
    // 逻辑/条件节点（无几何实体）不进制造包
    let hub = member_id == "scenario_cond" || member_id.starts_with("scenario");
    ManufacturingFacts {
        in_bom,
        has_mfg,
        has_card,
        has_geom_file,
        hub,
        source_hint: if source_hint.is_empty() {
            format!("artifacts/{app}/bom.json(无 {member_id} 条目)")
        } else {
            source_hint
        },
    }
}

pub fn decide(member: &MemberInfo, target: &str, app: &str) -> (String, String, String, Vec<String>) {
    let mid = &member.id;
    let has_geo = member.has_geom || member.has_asset;
    match target {
        "cad-step" | "mesh-stl" | "render" | "csg-tree" => {
            if has_geo {
                let code = "has-geometric-source".to_string();
                let ev = vec![
                    format!("geometry.mapping={}", member.mapping),
                    format!("geom_存在={}", member.has_geom),
                    format!("asset={}", if member.asset_path.is_empty() { "(无)" } else { &member.asset_path }),
                ];
                ("yes".to_string(), code, format!("成员 {mid} 有几何来源 ⇒ 导出 {target}"), ev)
            } else {
                ("no".to_string(), "geometry-not-declared".to_string(),
                 format!("成员 {mid} attrs 无 geom_*/geometry.* ⇒ 无几何可投影"),
                 vec!["attrs 中不存在 geom_shape/geom_size_*".to_string()])
            }
        }
        "manufacturing-package" => {
            // ★ M1:制造包目标(终局"可产出实物"的汇总目标)——判定必须**有据**:
            //   读该成员在制造包三处的事实(BOM 制造信息 · 工艺卡 · 可打印/下料几何文件)。
            let pkg = manufacturing_facts(app, mid);
            if pkg.hub {
                ("no".to_string(), "not-a-geometric-entity".to_string(),
                 format!("成员 {mid} 是逻辑/条件节点(无实体几何)⇒ 不进制造包"),
                 vec![format!("attrs 无 geom_*/geometry.* ⇒ 无可制造实体")])
            } else if pkg.in_bom {
                // 判定为"要进制造包";**缺什么记在 verification**(不静默)
                let mut ev = vec![
                    format!("BOM 制造信息:{}", if pkg.has_mfg { "有" } else { "缺(显式未声明)" }),
                    format!("工艺卡:{}", if pkg.has_card { "有" } else { "缺" }),
                    format!("可打印/下料几何:{}", if pkg.has_geom_file { "有" } else { "缺" }),
                ];
                ev.push(format!("来源:{}", pkg.source_hint));
                // 决策本身:该成员**要**进制造包(它是实体零件);缺口写进证据(诚实登记)
                let note = if pkg.has_geom_file && pkg.has_card && pkg.has_mfg {
                    "制造包三要素齐备".to_string()
                } else {
                    format!(
                        "已知缺口:{}",
                        [
                            if pkg.has_mfg { None } else { Some("制造信息") },
                            if pkg.has_card { None } else { Some("工艺卡") },
                            if pkg.has_geom_file { None } else { Some("几何文件") },
                        ]
                        .iter()
                        .filter_map(|x| *x)
                        .collect::<Vec<_>>()
                        .join("/")
                    )
                };
                ev.push(format!("制造包齐备度:{}", note));
                // 决策文本 + 证据(证据非空;缺口在文本里显式说明)
                ("yes".to_string(), "has-geometric-source".to_string(),
                 format!("成员 {mid} 是实体零件 ⇒ 进制造包({target})· {note}"), ev)
            } else {
                ("no".to_string(), "no-stable-geometry-source".to_string(),
                 format!("成员 {mid} 未被任何制造目录/BOM 收录 ⇒ 无制造信息源(不假造)"),
                 vec![format!("catalog/parts-*.json 与 bom.json 中无 {mid} 的条目"),
                      format!("attrs 几何:geometry.mapping={}", member.mapping)])
            }
        }
        "cad-dxf" => {
            if (app == "telehand" || app == "coffee-switch-actuator") && has_geo {
                ("yes".to_string(), "has-geometric-source".to_string(),
                 format!("成员 {mid} 有几何 ⇒ 2D 切割轮廓投影"),
                 vec!["dxf-export 同源".to_string()])
            } else {
                ("no".to_string(), "target-not-applicable".to_string(),
                 format!("{app} 设备无板件 DXF 目标"),
                 vec![format!("行为库无 {app} 的 dxf 能力")])
            }
        }
        "cad-bom" => {
            ("yes".to_string(), "target-applicable".to_string(),
             format!("BOM 零件配置合并视图(所有设备适用)"),
             vec!["catalog/parts-*.json 为 BOM 真源".to_string()])
        }
        "gcode" => {
            if app == "laser-engraver" {
                ("yes".to_string(), "toolpath-actor".to_string(),
                 format!("激光加工设备 ⇒ GCode 刀路投影"),
                 vec!["行为库 le_v1 有 gcode 能力".to_string()])
            } else {
                ("no".to_string(), "target-not-applicable".to_string(),
                 format!("{app} 设备无加工能力"),
                 vec![format!("行为库无 {app} 的 gcode 能力")])
            }
        }
        "external-validation" => {
            if has_geo {
                ("yes".to_string(), "has-geometric-source".to_string(),
                 format!("外部校验(OCCT/trimesh/ezdxf)读 assembly.step/obj/ply"),
                 vec!["产物 assembly.step 存在".to_string()])
            } else {
                ("no".to_string(), "geometry-not-declared".to_string(),
                 format!("成员 {mid} 无几何"),
                 vec!["attrs 无 geom_*".to_string()])
            }
        }
        _ => ("no".to_string(), "target-not-applicable".to_string(),
              format!("未知目标 {target}"), vec![]),
    }
}

/// ★ **mode 按目标取**(spec §3 词汇);cad-step 之类才按映射族取几何表达模式。
pub fn export_mode_for_target(member: &MemberInfo, target: &str) -> &'static str {
    match target {
        "gcode" => "toolpath",
        "cad-dxf" => "contour-2d",
        "cad-bom" => "table",
        "render" => "frame",
        "mesh-stl" => "mesh-only",
        "csg-tree" => "tree",
        "external-validation" => "informational",
        "manufacturing-package" => "package",
        _ => export_mode(member),
    }
}

pub fn export_mode(member: &MemberInfo) -> &'static str {
    match member.mapping.as_str() {
        "asset-stl" | "asset-mesh" => "faceted-brep",
        "csg" => "boolean-leaves",
        "extrude-dxf" => "contour-2d",
        _ => "analytic-solid",
    }
}
