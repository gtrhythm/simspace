//! F_cad · telehand CAD 投影器(simspace-cad-projection-telehand/1.0)—— task-7 P2-tele。
//!
//! ★ **这是 goal-orchestration §3 的 F_cad 承接实现(telehand 版)**:从**空间定义的
//!   成员 `geom_*` 属性**只读投影出制造级几何报告(尺寸表 / 包围盒 / 装配对账),
//!   **一个字节不写 Space/变体/Run**(产物只落 `--out` 指定的本工具自己的输出目录)。
//!
//! ## 声明读集(纪律 2;像函数一样声明,不多读一个量)
//!
//! | 来源 | 读什么 | 用途 |
//! |---|---|---|
//! | 空间定义(`--space`) | 成员 `geom_shape` · `geom_size_x/y/z`(dim 必须 "m")· `geom_note` | 尺寸表 · 投影包围盒 |
//! | 视觉映射表(`--map`) | `parts[]` 的 `part_id/member_id/role/kind/anchor/offset/size`(size=null ⇒ 继承成员 geom) | 成员↔装配件对账 · 偏移口径 |
//! | 装配对账(`--checks`) | `assembly-checks.json`:`schema` · `checks[].{id,level,status,evidence_kind}` | 装配级对账状态盘点 |
//! | 实测包围盒(`--stl-dir`) | `media/stl/*.stl`(**二进制 STL,mm**)逐三角形顶点极值 | 实测包围盒(assembly-checks A01 §6 的 CAD 实测证据形态) |
//!
//! ★ **不读** vars / functions / criteria / params 程序体 —— 物理向参数不在读集;
//!   判定链结构上不经过本工具(运行结束后的独立进程)。
//!
//! ## 装配对账口径(声明式,逐条可复核)
//!
//! 实测 STL 与成员本体的配对表写死在 `PAIRS`(每条注明理由);判据是**包络近似**:
//!   `投影盒最长轴 ≥ 实测包围盒最长轴` 且 `投影盒体积 ≥ 实测包围盒体积` ⇒ PASS。
//! (盒近似是包络,不是逐轴重合;STL 建模坐标系各件不同 ⇒ 逐轴比对会假红。
//!  这条近似本身写进报告,不是藏起来。)
//!
//! ## 出处(纪律 3;口径 = kernel-rs/src/canonical.rs)
//!
//! 报告 `provenance` 段:投影器 id + 版本 · 读集 · 各输入文件的字节 SHA-256 ·
//! `report_canonical_sha256 = simspace_kernel::canonical::canonical_hash(报告体)` ——
//! 任何人可对报告体重算哈希复核(浮点定点 17 位 · 键码点升序 · 与内核同口径)。
//!
//! ## 用法
//!
//! ```text
//! cad-project-telehand --space apps/telehand/space/telehand.json \
//!     --map apps/telehand/catalog/visual-map.json \
//!     --checks apps/telehand/assembly-checks.json \
//!     --stl-dir apps/telehand/media/stl --out artifacts/telehand
//! cad-project-telehand ... --check-only   # 只算不写
//! ```

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use simspace_kernel::canonical::canonical_hash;
use simspace_kernel::json::{self, Json};

const SCHEMA: &str = "simspace-cad-projection-telehand/1.0";
const PROJECTOR_ID: &str = "apps.telehand.cad_project";
const PROJECTOR_VERSION: &str = "1.0";

/// 声明读集(纪律 2)—— 报告与 `--list-read-set` 都从这里出。
const READ_SET: &[&str] = &[
    "space:members[].attrs.geom_shape",
    "space:members[].attrs.geom_size_x",
    "space:members[].attrs.geom_size_y",
    "space:members[].attrs.geom_size_z",
    "space:members[].attrs.geom_note",
    "map:parts[].part_id",
    "map:parts[].member_id",
    "map:parts[].role",
    "map:parts[].kind",
    "map:parts[].anchor",
    "map:parts[].offset",
    "map:parts[].size",
    "checks:schema",
    "checks:checks[].id",
    "checks:checks[].level",
    "checks:checks[].status",
    "checks:checks[].evidence_kind",
    "stl-dir:*.stl(binary,实测包围盒 mm)",
];

/// 成员本体 ↔ 实测 STL 配对表(每条带理由;配对是**对账声明**,不是发现)。
const PAIRS: &[(&str, &[&str])] = &[
    ("master_shaft_thumb", &["shaft-drum-thumb.stl"]),
    ("master_shaft_index", &["shaft-drum-index.stl"]),
    ("master_shaft_middle", &["shaft-drum-middle.stl"]),
    ("master_shaft_ring", &["shaft-drum-ring.stl"]),
    ("master_shaft_pinky", &["shaft-drum-pinky.stl"]),
    // 指套三节链:取体积最大的那节做包络对账(三节都在壳体盒内 ⇒ 包络成立即全链成立)
    ("hand_finger_thumb", &["sleeve-proximal-thumb.stl", "sleeve-middle-thumb.stl", "sleeve-distal-thumb.stl"]),
    ("hand_finger_index", &["sleeve-proximal-index.stl", "sleeve-middle-index.stl", "sleeve-distal-index.stl"]),
    ("hand_finger_middle", &["sleeve-proximal-middle.stl", "sleeve-middle-middle.stl", "sleeve-distal-middle.stl"]),
    ("hand_finger_ring", &["sleeve-proximal-ring.stl", "sleeve-middle-ring.stl", "sleeve-distal-ring.stl"]),
    ("hand_finger_pinky", &["sleeve-proximal-pinky.stl", "sleeve-middle-pinky.stl", "sleeve-distal-pinky.stl"]),
    ("pad_thumb", &["finger-pad-soft.stl", "finger-pad-hard.stl"]),
    ("pad_index", &["finger-pad-soft.stl", "finger-pad-hard.stl"]),
    ("pad_middle", &["finger-pad-soft.stl", "finger-pad-hard.stl"]),
    ("pad_ring", &["finger-pad-soft.stl", "finger-pad-hard.stl"]),
    ("pad_pinky", &["finger-pad-soft.stl", "finger-pad-hard.stl"]),
    ("clutch", &["clutch-housing.stl"]),
    ("arm_guide_1", &["guide-pulley-bracket.stl"]),
    ("arm_guide_2", &["guide-pulley-bracket.stl"]),
    ("arm_guide_3", &["guide-pulley-bracket.stl"]),
    ("arm_guide_4", &["guide-pulley-bracket.stl"]),
    ("arm_guide_5", &["guide-pulley-bracket.stl"]),
    ("arm_tensioner_1", &["arm-tensioner-seat.stl"]),
    ("arm_tensioner_2", &["arm-tensioner-seat.stl"]),
    ("arm_tensioner_3", &["arm-tensioner-seat.stl"]),
    ("arm_tensioner_4", &["arm-tensioner-seat.stl"]),
    ("arm_tensioner_5", &["arm-tensioner-seat.stl"]),
    ("arm_joint_1", &["joint-yoke.stl"]),
    ("arm_joint_2", &["joint-yoke.stl"]),
    ("arm_joint_3", &["joint-yoke.stl"]),
    ("arm_joint_4", &["joint-yoke.stl"]),
    ("remote_link_thumb", &["remote-link-prox-thumb.stl"]),
    ("remote_link_index", &["remote-link-prox-index.stl"]),
    ("remote_link_middle", &["remote-link-prox-middle.stl"]),
    ("remote_link_ring", &["remote-link-prox-ring.stl"]),
    ("remote_link_pinky", &["remote-link-prox-pinky.stl"]),
    ("camera_wrist", &["camera-mount-wrist.stl"]),
    ("camera_palm", &["camera-mount-palm.stl"]),
];

// ---------------------------------------------------------------------------
// 小工具
// ---------------------------------------------------------------------------

fn sha256_hex(bytes: &[u8]) -> String {
    // 独立实现(SHA-256 仅 ~60 行,FIPS 180-4)—— 零第三方依赖下最省的做法;
    // 与内核 canonical_hash 的哈希口径解耦:这里只对**输入文件字节**做完整性指纹,
    // 产物出处哈希一律 canonical_hash(报告体),两处不混用。
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4,
        0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe,
        0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f,
        0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
        0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc,
        0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
        0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116,
        0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
        0xc67178f2,
    ];
    let mut h: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab,
        0x5be0cd19,
    ];
    let bitlen = (bytes.len() as u64) * 8;
    let mut msg = bytes.to_vec();
    msg.push(0x80);
    while msg.len() % 64 != 56 {
        msg.push(0);
    }
    msg.extend_from_slice(&bitlen.to_be_bytes());
    // i 是**字节偏移**(调用方传 base + word*4)
    let w = |i: usize| -> u32 {
        u32::from_be_bytes([msg[i], msg[i + 1], msg[i + 2], msg[i + 3]])
    };
    for chunk in 0..(msg.len() / 64) {
        let base = chunk * 64;
        let mut m = [0u32; 64];
        for i in 0..16 {
            m[i] = w(base + i * 4);
        }
        for i in 16..64 {
            m[i] = m[i - 16]
                .wrapping_add(
                    m[i - 15].rotate_right(7) ^ m[i - 15].rotate_right(18) ^ (m[i - 15] >> 3),
                )
                .wrapping_add(
                    m[i - 2].rotate_right(17) ^ m[i - 2].rotate_right(19) ^ (m[i - 2] >> 10),
                )
                .wrapping_add(m[i - 7]);
        }
        let (mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh) =
            (h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7]);
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let t1 = hh
                .wrapping_add(s1)
                .wrapping_add(ch)
                .wrapping_add(K[i])
                .wrapping_add(m[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            hh = g;
            g = f;
            f = e;
            e = d.wrapping_add(t1);
            d = c;
            c = b;
            b = a;
            a = t1.wrapping_add(t2);
        }
        h[0] = h[0].wrapping_add(a);
        h[1] = h[1].wrapping_add(b);
        h[2] = h[2].wrapping_add(c);
        h[3] = h[3].wrapping_add(d);
        h[4] = h[4].wrapping_add(e);
        h[5] = h[5].wrapping_add(f);
        h[6] = h[6].wrapping_add(g);
        h[7] = h[7].wrapping_add(hh);
    }
    let mut out = String::new();
    for word in h {
        out.push_str(&format!("{word:08x}"));
    }
    out
}

fn f(v: f64) -> Json {
    Json::from_f64(v)
}

fn num(item: &Json, key: &str) -> Option<f64> {
    item.get(key).and_then(|v| v.as_f64())
}

fn str_attr<'a>(item: &'a Json, key: &str) -> Option<&'a str> {
    item.get(key).and_then(|v| v.as_str())
}

// ---------------------------------------------------------------------------
// 读空间:成员 geom_*(只读)
// ---------------------------------------------------------------------------

struct MemberGeom {
    id: String,
    shape: Option<String>,
    size_mm: Option<[f64; 3]>,
    note: Option<String>,
    dim_ok: bool,
    positive: bool,
}

fn load_member_geoms(space: &Json) -> Result<Vec<MemberGeom>, String> {
    let members = space
        .get("members")
        .and_then(|m| m.as_arr())
        .ok_or("空间定义里没有 members 列表")?;
    let mut out = Vec::new();
    for member in members {
        let id = str_attr(member, "id")
            .ok_or("有个成员没有 id")?
            .to_string();
        let attrs = member.get("attrs");
        let geom_attr = |name: &str| -> Option<&Json> {
            attrs.and_then(|a| a.get(name)).and_then(|spec| spec.get("value"))
        };
        let dim_of = |name: &str| -> Option<&str> {
            attrs
                .and_then(|a| a.get(name))
                .and_then(|spec| spec.get("dim"))
                .and_then(|d| d.as_str())
        };
        let shape = geom_attr("geom_shape").and_then(|v| v.as_str()).map(String::from);
        let sx = geom_attr("geom_size_x").and_then(|v| v.as_f64());
        let sy = geom_attr("geom_size_y").and_then(|v| v.as_f64());
        let sz = geom_attr("geom_size_z").and_then(|v| v.as_f64());
        let note = geom_attr("geom_note").and_then(|v| v.as_str()).map(String::from);
        let (size_mm, dim_ok, positive) = match (sx, sy, sz) {
            (Some(sx), Some(sy), Some(sz)) => {
                let dim_ok = ["geom_size_x", "geom_size_y", "geom_size_z"]
                    .iter()
                    .all(|n| dim_of(n) == Some("m"));
                (Some([sx * 1000.0, sy * 1000.0, sz * 1000.0]), dim_ok, sx > 0.0 && sy > 0.0 && sz > 0.0)
            }
            _ => (None, true, true),
        };
        out.push(MemberGeom { id, shape, size_mm, note, dim_ok, positive });
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// 读映射表:parts[](只读;size=null ⇒ 继承成员 geom)
// ---------------------------------------------------------------------------

struct MapPart {
    part_id: String,
    member_id: String,
    role: String,
    kind: String,
    anchor: String,
    offset_m: [f64; 3],
    size_m: Option<[f64; 3]>,
}

fn load_map_parts(map: &Json) -> Result<Vec<MapPart>, String> {
    let parts = map
        .get("parts")
        .and_then(|p| p.as_arr())
        .ok_or("映射表里没有 parts 列表")?;
    let mut out = Vec::new();
    for entry in parts {
        let part_id = str_attr(entry, "part_id")
            .ok_or("映射表里有个条目没有 part_id")?
            .to_string();
        let member_id = str_attr(entry, "member_id")
            .ok_or_else(|| format!("条目 {part_id}:没有 member_id"))?
            .to_string();
        let role = str_attr(entry, "role").unwrap_or("structure").to_string();
        let kind = str_attr(entry, "kind").unwrap_or("assembly").to_string();
        let anchor = str_attr(entry, "anchor").unwrap_or("center").to_string();
        let mut offset_m = [0.0; 3];
        if let Some(list) = entry.get("offset").and_then(|v| v.as_arr()) {
            for (i, slot) in offset_m.iter_mut().enumerate() {
                *slot = list.get(i).and_then(|v| v.as_f64()).unwrap_or(0.0);
            }
        }
        let size_m = match entry.get("size") {
            None | Some(Json::Null) => None,
            Some(Json::Arr(list)) => {
                let mut dims = [0.0; 3];
                for (i, slot) in dims.iter_mut().enumerate() {
                    *slot = list
                        .get(i)
                        .and_then(|v| v.as_f64())
                        .ok_or_else(|| format!("条目 {part_id}:size 不是三个数字"))?;
                }
                Some(dims)
            }
            Some(_) => return Err(format!("条目 {part_id}:size 必须是数组或 null")),
        };
        out.push(MapPart { part_id, member_id, role, kind, anchor, offset_m, size_m });
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// 读装配对账清单 assembly-checks.json(只读)
// ---------------------------------------------------------------------------

fn load_checks(checks: &Json) -> Result<(String, Json), String> {
    let schema = str_attr(checks, "schema")
        .ok_or("assembly-checks 没有 schema")?
        .to_string();
    let list = checks
        .get("checks")
        .and_then(|c| c.as_arr())
        .ok_or("assembly-checks 没有 checks 列表")?;
    let mut by_status: BTreeMap<String, u64> = BTreeMap::new();
    let mut cad_selfcert: Vec<Json> = Vec::new();
    for item in list {
        let status = str_attr(item, "status").unwrap_or("?").to_string();
        *by_status.entry(status).or_insert(0) += 1;
        if str_attr(item, "evidence_kind") == Some("cad-selfcert") {
            let mut entry = Json::obj();
            entry.set("id", Json::from_str(str_attr(item, "id").unwrap_or("?")));
            entry.set("level", Json::from_str(str_attr(item, "level").unwrap_or("?")));
            entry.set("status", Json::from_str(str_attr(item, "status").unwrap_or("?")));
            cad_selfcert.push(entry);
        }
    }
    let mut summary = Json::obj();
    summary.set("total", Json::from_i64(list.len() as i64));
    for (status, count) in &by_status {
        summary.set(status, Json::from_i64(*count as i64));
    }
    summary.set(
        "note",
        Json::from_str("status 口径:pass/done 算完成;todo/todo-physical 都不算(清单自己的 status_vocabulary)"),
    );
    Ok((schema, summary))
}

// ---------------------------------------------------------------------------
// 二进制 STL 实测包围盒(mm)
// ---------------------------------------------------------------------------

struct StlBox {
    file: String,
    triangles: u64,
    bbox_mm: [f64; 6], // min_x,min_y,min_z,max_x,max_y,max_z
    size_mm: [f64; 3],
}

fn stl_bbox(path: &Path) -> Result<StlBox, String> {
    let bytes = fs::read(path).map_err(|e| format!("{}:读不到:{e}", path.display()))?;
    if bytes.len() < 84 {
        return Err(format!("{}:不是二进制 STL(不足 84 字节头)", path.display()));
    }
    let n = u32::from_le_bytes([bytes[80], bytes[81], bytes[82], bytes[83]]) as u64;
    let expect = 84 + n * 50;
    if (bytes.len() as u64) < expect {
        return Err(format!(
            "{}:二进制 STL 长度不符(头说 {n} 面,需要 {expect} 字节,实际 {})",
            path.display(),
            bytes.len()
        ));
    }
    let mut min = [f64::INFINITY; 3];
    let mut max = [f64::NEG_INFINITY; 3];
    for t in 0..n {
        let base = 84 + t * 50 + 12; // 跳过法线
        for v in 0..3u64 {
            let off = (base + v * 12) as usize;
            for k in 0..3 {
                let start = off + k * 4;
                let val = f32::from_le_bytes([
                    bytes[start],
                    bytes[start + 1],
                    bytes[start + 2],
                    bytes[start + 3],
                ]) as f64;
                min[k] = min[k].min(val);
                max[k] = max[k].max(val);
            }
        }
    }
    let mut size = [0.0; 3];
    for k in 0..3 {
        size[k] = max[k] - min[k];
    }
    Ok(StlBox {
        file: path.file_name().unwrap().to_string_lossy().to_string(),
        triangles: n,
        bbox_mm: [min[0], min[1], min[2], max[0], max[1], max[2]],
        size_mm: size,
    })
}

// ---------------------------------------------------------------------------
// 对账:包络近似(声明式)
// ---------------------------------------------------------------------------

fn envelope_check(proj_mm: &[f64; 3], meas_mm: &[f64; 3]) -> (bool, String) {
    let proj_longest = proj_mm.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
    let meas_longest = meas_mm.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
    let proj_vol = proj_mm[0] * proj_mm[1] * proj_mm[2];
    let meas_vol = meas_mm[0] * meas_mm[1] * meas_mm[2];
    let ok = proj_longest + 1.0e-9 >= meas_longest && proj_vol + 1.0e-9 >= meas_vol;
    let detail = format!(
        "投影盒 {:.1}×{:.1}×{:.1}(最长轴 {:.1} · 体积 {:.0} mm³) vs 实测 {:.1}×{:.1}×{:.1}(最长轴 {:.1} · 体积 {:.0} mm³)",
        proj_mm[0], proj_mm[1], proj_mm[2], proj_longest, proj_vol,
        meas_mm[0], meas_mm[1], meas_mm[2], meas_longest, meas_vol
    );
    (ok, detail)
}

// ---------------------------------------------------------------------------
// 主流程
// ---------------------------------------------------------------------------

fn run() -> Result<i32, String> {
    let mut args = std::env::args().skip(1);
    let mut space_path = None;
    let mut map_path = None;
    let mut checks_path = None;
    let mut stl_dir = None;
    let mut out_dir = None;
    let mut check_only = false;
    let mut list_read_set = false;
    while let Some(a) = args.next() {
        match a.as_str() {
            "--space" => space_path = Some(PathBuf::from(args.next().ok_or("--space 后面要有路径")?)),
            "--map" => map_path = Some(PathBuf::from(args.next().ok_or("--map 后面要有路径")?)),
            "--checks" => checks_path = Some(PathBuf::from(args.next().ok_or("--checks 后面要有路径")?)),
            "--stl-dir" => stl_dir = Some(PathBuf::from(args.next().ok_or("--stl-dir 后面要有路径")?)),
            "--out" => out_dir = Some(PathBuf::from(args.next().ok_or("--out 后面要有路径")?)),
            "--check-only" => check_only = true,
            "--list-read-set" => list_read_set = true,
            other => return Err(format!("不认识的参数:{other}(--space/--map/--checks/--stl-dir/--out/--check-only/--list-read-set)")),
        }
    }
    if list_read_set {
        for item in READ_SET {
            println!("{item}");
        }
        return Ok(0);
    }
    let space_path = space_path.ok_or("缺 --space")?;
    let map_path = map_path.ok_or("缺 --map")?;
    let checks_path = checks_path.ok_or("缺 --checks")?;
    let stl_dir = stl_dir.ok_or("缺 --stl-dir")?;
    // --check-only 只算不写 ⇒ 不需要 --out
    let out_dir = match (&out_dir, check_only) {
        (Some(p), _) => p.clone(),
        (None, false) => return Err("缺 --out".to_string()),
        (None, true) => std::path::PathBuf::new(),
    };

    // ---- 读输入(只读)----
    let space_text = fs::read_to_string(&space_path)
        .map_err(|e| format!("{}:读不到:{e}", space_path.display()))?;
    let space = json::parse(&space_text).map_err(|e| format!("{}:JSON 解析失败:{e}", space_path.display()))?;
    let map_text = fs::read_to_string(&map_path)
        .map_err(|e| format!("{}:读不到:{e}", map_path.display()))?;
    let map = json::parse(&map_text).map_err(|e| format!("{}:JSON 解析失败:{e}", map_path.display()))?;
    let checks_text = fs::read_to_string(&checks_path)
        .map_err(|e| format!("{}:读不到:{e}", checks_path.display()))?;
    let checks = json::parse(&checks_text).map_err(|e| format!("{}:JSON 解析失败:{e}", checks_path.display()))?;

    let sha_space = sha256_hex(space_text.as_bytes());
    let sha_map = sha256_hex(map_text.as_bytes());
    let sha_checks = sha256_hex(checks_text.as_bytes());

    // ---- ① 成员 geom_* 尺寸表 ----
    let geoms = load_member_geoms(&space)?;
    let geom_by_id: BTreeMap<&str, &MemberGeom> =
        geoms.iter().map(|g| (g.id.as_str(), g)).collect();
    let mut size_table: Vec<Json> = Vec::new();
    let mut dim_fail: Vec<String> = Vec::new();
    for g in &geoms {
        if let Some(size) = &g.size_mm {
            if !g.dim_ok || !g.positive {
                dim_fail.push(format!(
                    "{}:geom_size dim 必须是 \"m\" 且 > 0(dim_ok={} positive={})",
                    g.id, g.dim_ok, g.positive
                ));
            }
            let mut row = Json::obj();
            row.set("member_id", Json::from_str(&g.id));
            row.set(
                "shape",
                Json::from_str(g.shape.as_deref().unwrap_or("(缺省 box)")),
            );
            row.set("size_x_mm", f(size[0]));
            row.set("size_y_mm", f(size[1]));
            row.set("size_z_mm", f(size[2]));
            row.set(
                "note",
                Json::from_str(g.note.as_deref().unwrap_or("(无 geom_note)")),
            );
            size_table.push(row);
        }
    }
    let mut size_table_v = Json::obj();
    size_table_v.set("rows", Json::arr(size_table.clone()));
    size_table_v.set("_count", Json::from_i64(size_table.len() as i64));

    // ---- ② 投影包围盒(geom + 偏移口径)----
    let parts = load_map_parts(&map)?;
    let mut bbox_table: Vec<Json> = Vec::new();
    let mut unknown_member: Vec<String> = Vec::new();
    for p in &parts {
        let g = match geom_by_id.get(p.member_id.as_str()) {
            Some(g) => *g,
            None => {
                unknown_member.push(format!("{} → {}", p.part_id, p.member_id));
                continue;
            }
        };
        // size=null ⇒ 继承成员 geom(映射表不存第二份尺寸)
        let size_mm = match (&p.size_m, &g.size_mm) {
            (Some(s), _) => [s[0] * 1000.0, s[1] * 1000.0, s[2] * 1000.0],
            (None, Some(gsize)) => *gsize,
            (None, None) => {
                dim_fail.push(format!("{} → {}:size=null 且成员没有 geom_size_*", p.part_id, p.member_id));
                continue;
            }
        };
        let anchor_lift = if p.anchor == "base" { size_mm[2] / 2.0 } else { 0.0 };
        // 成员位姿全为原点 ⇒ 件中心 = offset(anchor 已应用);空间偏移不反作用于物理
        let cx = p.offset_m[0] * 1000.0;
        let cy = p.offset_m[1] * 1000.0;
        let cz = p.offset_m[2] * 1000.0 + anchor_lift;
        let mut row = Json::obj();
        row.set("part_id", Json::from_str(&p.part_id));
        row.set("member_id", Json::from_str(&p.member_id));
        row.set("role", Json::from_str(&p.role));
        row.set("kind", Json::from_str(&p.kind));
        row.set("anchor", Json::from_str(&p.anchor));
        row.set("center_mm", Json::arr(vec![f(cx), f(cy), f(cz)]));
        row.set("size_mm", Json::arr(vec![f(size_mm[0]), f(size_mm[1]), f(size_mm[2])]));
        let mut min = [0.0; 3];
        let mut max = [0.0; 3];
        for k in 0..3 {
            min[k] = [cx, cy, cz][k] - size_mm[k] / 2.0;
            max[k] = [cx, cy, cz][k] + size_mm[k] / 2.0;
        }
        row.set(
            "bbox_mm",
            Json::arr(vec![
                f(min[0]), f(min[1]), f(min[2]), f(max[0]), f(max[1]), f(max[2]),
            ]),
        );
        bbox_table.push(row);
    }
    let mut bbox_table_v = Json::obj();
    bbox_table_v.set("rows", Json::arr(bbox_table.clone()));
    bbox_table_v.set("_count", Json::from_i64(bbox_table.len() as i64));
    for u in &unknown_member {
        dim_fail.push(format!("映射表条目指向不存在的成员:{u}"));
    }

    // ---- ③ 装配对账:实测 STL 包围盒 vs 成员本体(包络近似)----
    let mut stls: Vec<StlBox> = Vec::new();
    let mut dir = fs::read_dir(&stl_dir).map_err(|e| format!("{}:读不到:{e}", stl_dir.display()))?;
    let mut names: Vec<PathBuf> = Vec::new();
    while let Some(entry) = dir.next() {
        let path = entry.map_err(|e| format!("{e}"))?.path();
        if path.extension().and_then(|e| e.to_str()) == Some("stl") {
            names.push(path);
        }
    }
    names.sort();
    for path in &names {
        stls.push(stl_bbox(path)?);
    }
    let stl_by_name: BTreeMap<&str, &StlBox> =
        stls.iter().map(|s| (s.file.as_str(), s)).collect();

    let mut reconcile: Vec<Json> = Vec::new();
    let mut reconcile_fail = 0u64;
    for (member_id, files) in PAIRS {
        let g = match geom_by_id.get(*member_id) {
            Some(g) => *g,
            None => {
                reconcile_fail += 1;
                let mut row = Json::obj();
                row.set("member_id", Json::from_str(member_id));
                row.set("status", Json::from_str("FAIL"));
                row.set("detail", Json::from_str("成员没有 geom_size_*(无法投影)"));
                reconcile.push(row);
                continue;
            }
        };
        let proj = match &g.size_mm {
            Some(s) => s,
            None => {
                reconcile_fail += 1;
                let mut row = Json::obj();
                row.set("member_id", Json::from_str(member_id));
                row.set("status", Json::from_str("FAIL"));
                row.set("detail", Json::from_str("成员没有 geom_size_*(无法投影)"));
                reconcile.push(row);
                continue;
            }
        };
        // 多文件 ⇒ 取体积最大的那件做包络(整链都在盒内 ⇒ 包络成立即全链成立)
        let mut best: Option<&StlBox> = None;
        for fname in *files {
            if let Some(s) = stl_by_name.get(*fname).copied() {
                let better = match best {
                    None => true,
                    Some(b) => {
                        let v1 = s.size_mm[0] * s.size_mm[1] * s.size_mm[2];
                        let v0 = b.size_mm[0] * b.size_mm[1] * b.size_mm[2];
                        v1 > v0
                    }
                };
                if better {
                    best = Some(s);
                }
            }
        }
        let mut row = Json::obj();
        row.set("member_id", Json::from_str(member_id));
        match best {
            Some(s) => {
                let (ok, detail) = envelope_check(proj, &s.size_mm);
                row.set("stl", Json::from_str(&s.file));
                row.set("triangles", Json::from_i64(s.triangles as i64));
                row.set("measured_bbox_mm", Json::arr(vec![
                    f(s.bbox_mm[0]), f(s.bbox_mm[1]), f(s.bbox_mm[2]),
                    f(s.bbox_mm[3]), f(s.bbox_mm[4]), f(s.bbox_mm[5]),
                ]));
                row.set("detail", Json::from_str(&detail));
                row.set("status", Json::from_str(if ok { "PASS" } else { "FAIL" }));
                if !ok {
                    reconcile_fail += 1;
                }
            }
            None => {
                reconcile_fail += 1;
                row.set("status", Json::from_str("FAIL"));
                row.set("detail", Json::from_str("配对的 STL 文件不存在(--stl-dir 里找不到)"));
            }
        }
        reconcile.push(row);
    }
    let mut reconcile_v = Json::obj();
    reconcile_v.set("rows", Json::arr(reconcile.clone()));
    reconcile_v.set("_fail", Json::from_i64(reconcile_fail as i64));
    reconcile_v.set(
        "_rule",
        Json::from_str("包络近似:投影盒最长轴 ≥ 实测最长轴 且 投影盒体积 ≥ 实测体积(盒近似是包络,不是逐轴重合;STL 建模坐标系各件不同 ⇒ 逐轴比对会假红;近似本身在此声明)"),
    );

    // ---- ④ 装配级清单盘点 ----
    let (schema, checks_summary) = load_checks(&checks)?;
    let mut checks_v = Json::obj();
    checks_v.set("schema", Json::from_str(&schema));
    checks_v.set("summary", checks_summary);
    checks_v.set(
        "stl_inventory_count",
        Json::from_i64(stls.len() as i64),
    );

    // ---- 汇总报告 + 出处(纪律 3)----
    let mut report = Json::obj();
    report.set("schema", Json::from_str(SCHEMA));
    let mut proj = Json::obj();
    proj.set("id", Json::from_str(PROJECTOR_ID));
    proj.set("version", Json::from_str(PROJECTOR_VERSION));
    report.set("projector", proj);
    let mut rs = Json::obj();
    rs.set("items", Json::arr(READ_SET.iter().map(|s| Json::from_str(s)).collect()));
    rs.set("_note", Json::from_str("纪律 2:声明读集;物理向参数(vars/functions/criteria)不在读集"));
    report.set("read_set", rs);
    let mut inputs = Json::obj();
    inputs.set("space", Json::from_str(&space_path.to_string_lossy()));
    inputs.set("space_sha256", Json::from_str(&sha_space));
    inputs.set("map", Json::from_str(&map_path.to_string_lossy()));
    inputs.set("map_sha256", Json::from_str(&sha_map));
    inputs.set("checks", Json::from_str(&checks_path.to_string_lossy()));
    inputs.set("checks_sha256", Json::from_str(&sha_checks));
    inputs.set("stl_dir", Json::from_str(&stl_dir.to_string_lossy()));
    inputs.set("stl_files", Json::from_i64(stls.len() as i64));
    report.set("inputs", inputs);
    report.set("size_table", size_table_v);
    report.set("projected_bboxes", bbox_table_v);
    report.set("reconciliation", reconcile_v);
    report.set("assembly_checks", checks_v);
    report.set("dim_violations", Json::arr(dim_fail.iter().map(|s| Json::from_str(s)).collect()));
    report.set(
        "honest_bounds",
        Json::from_str("① 盒近似:所有 geom_shape 都是 box,圆柱/异形件按包络盒投影;② 对账判据是包络近似(最长轴+体积),不逐轴锁死;③ 实测包围盒来自 media/stl 的 CAD 网格(gen_cad.py 产物,assembly-checks A01 §6 的证据形态),不是量具实测;④ 69 个 STL 中未被 PAIRS 引用的件(掌板/塔座/腕带/理线卡等)属于跨成员装配件或无对应成员的历史件,列在 inventory 不参与对账 —— 规格 §3.3 的登记项;⑤ 索/弹簧等柔性件不做包围盒对账。"),
    );

    // ---- 退出判定:量纲违例或对账 FAIL ⇒ 1 ----
    let ok = dim_fail.is_empty() && reconcile_fail == 0;
    report.set("status", Json::from_str(if ok { "PASS" } else { "FAIL" }));
    // provenance 最后放,canonical_hash 只盖报告体(不含 provenance 自身)
    let report_hash = canonical_hash(&report);
    let mut provenance = Json::obj();
    provenance.set("simspace_provenance", Json::from_str("canonical-hash-v1(kernel-rs/src/canonical.rs 口径)"));
    provenance.set("report_canonical_sha256", Json::from_str(&report_hash));
    provenance.set("projector", Json::from_str(&format!("{PROJECTOR_ID}/{PROJECTOR_VERSION}")));
    provenance.set("note", Json::from_str("对 provenance 之外的整份报告体重算 simspace_kernel::canonical::canonical_hash 即可复核"));
    report.set("provenance", provenance);

    let rendered = json::to_string_pretty_sorted(&report);
    if check_only {
        println!("--check-only:只算不写;status={} · 对账 FAIL {} 条 · 量纲违例 {} 条", report.get("status").and_then(|s| s.as_str()).unwrap_or("?"), reconcile_fail, dim_fail.len());
    } else {
        fs::create_dir_all(&out_dir).map_err(|e| format!("{}:建不了目录:{e}", out_dir.display()))?;
        let report_path = out_dir.join("cad-report.json");
        fs::write(&report_path, rendered + "\n")
            .map_err(|e| format!("{}:写不了:{e}", report_path.display()))?;
        // 尺寸表 CSV(制造级尺寸表,毫米)
        let mut csv = String::from("member_id,shape,size_x_mm,size_y_mm,size_z_mm,note\n");
        for row in &size_table {
            let g = |k: &str| row.get(k).map(|v| v.as_f64().unwrap_or(0.0)).unwrap_or(0.0);
            let s = |k: &str| row.get(k).and_then(|v| v.as_str()).unwrap_or("").replace(',', ";");
            csv.push_str(&format!(
                "{},{},{},{},{},{}\n",
                row.get("member_id").and_then(|v| v.as_str()).unwrap_or(""),
                row.get("shape").and_then(|v| v.as_str()).unwrap_or(""),
                g("size_x_mm"), g("size_y_mm"), g("size_z_mm"), s("note")
            ));
        }
        let csv_path = out_dir.join("sizes.csv");
        fs::write(&csv_path, csv).map_err(|e| format!("{}:写不了:{e}", csv_path.display()))?;
        println!(
            "cad-project-telehand:{} · 成员尺寸 {} 条 · 投影包围盒 {} 件 · 对账 {} 组(FAIL {reconcile_fail}) · 量纲违例 {} 条 · 出处 {}",
            report.get("status").and_then(|s| s.as_str()).unwrap_or("?"),
            size_table.len(), bbox_table.len(), reconcile.len(), dim_fail.len(), &report_hash[..12]
        );
        println!("产物:{} · {}", report_path.display(), csv_path.display());
    }
    Ok(if ok { 0 } else { 1 })
}

fn main() -> ExitCode {
    match run() {
        Ok(0) => ExitCode::SUCCESS,
        Ok(_) => ExitCode::from(1),
        Err(err) => {
            eprintln!("cad-project-telehand:{err}");
            ExitCode::from(2)
        }
    }
}
