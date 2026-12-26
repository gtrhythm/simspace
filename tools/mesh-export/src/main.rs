//! F_mesh · 3D 网格投影器(simspace-mesh-export/1.0)—— task-11 P3-mesh。
//!
//! ★ **共享 crate**:一台投影器服务全部 app(laser-engraver / gear-train-A / telehand /
//!   coffee-switch-actuator / lab-thermal),不建 per-app crate(Lead 2026-11-27 指令)。
//!
//! ## 声明读集(纪律 2;像函数一样声明,不多读一个量)
//!
//! | 来源 | 读什么 | 用途 |
//! |---|---|---|
//! | 空间定义(`--space`) | 成员 `geom_shape` · `geom_size_x/y/z`(dim 必须 "m")· `pose.position` | 网格化尺寸与摆放 |
//!
//! ★ **不读** attrs 里的任何物理量、vars/functions/criteria、视觉映射表(visual-map 的布局
//!   offset 是视觉层概念,本投影器不碰)、STL 历史资产(对账由机检做,工具不读)。
//! ★ **只读投影**:一个字节不写空间定义;产物只落 `--out` 本工具自己的输出目录。
//!
//! ## 网格规则(形状枚举词汇表,声明式;棱柱边数与 renderkit PRISM_SIDES=24 同档)
//!
//! | geom_shape | 网格 | 顶点 | 三角形 |
//! |---|---|---|---|
//! | `box`(含 cuboid/rect) | 长方体 6 面 | 8 | 12 |
//! | `cylinder`(含 cyl) | 24 边棱柱(x=**直径**口径,同 renderkit CylinderSize::Diameter;轴=z) | 48 | 96(侧面 48 + 上下盖 48) |
//! | 其它/缺省 | 按 `box` 投影,manifest 标 `shape_assumed=true` | — | — |
//!
//! **坐标口径**:毫米;件中心 = 成员 `pose.position`(米 ⇒ mm);z 轴向上。
//! 每成员一个文件 `<member_id>.stl`(二进制 STL,80 字节头含工具与口径标识)。
//!
//! ## manifest(成员 ↔ 文件 ↔ 出处;纪律 3)
//!
//! `--out` 下一个 `manifest.json`:schema · 投影器 · 声明读集 · 输入(路径+字节 SHA-256)
//! · 逐成员(形状/尺寸 mm/pose/顶点数/三角形数/文件)· 非投影成员清单 · `honest_bounds` ·
//! `provenance.manifest_canonical_sha256 = simspace_kernel::canonical::canonical_hash(manifest 体)`。
//!
//! ## STEP(AP214)二档:本轮**诚实止损**(差距与所需工作量见 docs/design/p3-mesh-projection.md §6)
//!
//! ## 用法
//!
//! ```text
//! mesh-export --space apps/telehand/space/telehand.json --out artifacts/telehand/mesh
//! mesh-export --space apps/laser-engraver/space/gear-train-A.json \
//!     --out artifacts/laser-engraver/mesh/gear-train-A --space-id gear-train-A
//! mesh-export ... --check-only   # 只算不写
//! ```

#[path = "assembly.rs"]
mod assembly;

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use simspace_kernel::canonical::canonical_hash;
use assembly::{extrude_loop, load_asset_mesh_json, load_asset_stl, parse_dxf_loop, parse_snapshots, resolve_binding, rotate_mesh, snapshot_key, Snapshot};
use geo_kernel::{parse_csg_at, polygonize, Sdf};
use simspace_kernel::json::{self, Json};

const SCHEMA: &str = "simspace-mesh-export/1.0";
const PROJECTOR_ID: &str = "simspace.mesh_export";
const PROJECTOR_VERSION: &str = "1.0";
const STL_HEADER: &[u8] = b"simspace-mesh-export/1.0  mm  box=12tri cylinder=24-prism(96tri)";

/// 声明读集(纪律 2)。
const READ_SET: &[&str] = &[
    // 定义层(Space)
    "space:members[].attrs.geom_shape",
    "space:members[].attrs.geom_size_x",
    "space:members[].attrs.geom_size_y",
    "space:members[].attrs.geom_size_z",
    "space:members[].pose.position",
    "space:members[].attrs.geometry.mapping   (逐实体绑定族:box/cylinder/extrude-dxf/asset-stl/composite)",
    "space:members[].attrs.geometry.asset     (asset-stl:外部网格路径;装载期 SHA-256 锁字节)",
    "space:members[].attrs.geometry.placement (placement 声明读哪个量:read/op)",
    // 运行层(Run@step k;spec §2:pos_act 必读,快照缺失 ⇒ 结构化报错/显式回退)
    "run:probes.snapshots[].blocks  (--envelope;快照 k 的成员量,含 pos_act/placement 绑定量)",
    // 观测口径(visual-map)
    "map:parts[].member_id   (--assembly)",
    "map:parts[].color       (--assembly;缺省按 role 固定色=renderkit ROLE_COLORS)",
    "map:parts[].role        (--assembly)",
    // ★ 不读:pos_target@*(刀路口径,归 G1)· 物理向参数 · 判据
];

/// role 缺省色(与 renderkit obs.rs `ROLE_COLORS` **同一口径**;map 里没给 color 的 part 用它)。
const ROLE_COLORS: &[(&str, [f64; 3])] = &[
    ("structure", [0.55, 0.56, 0.58]),
    ("motion", [0.13, 0.42, 0.78]),
    ("sensing", [0.10, 0.70, 0.70]),
    ("target", [0.62, 0.40, 0.20]),
    ("decorative", [0.42, 0.42, 0.44]),
];

/// 圆柱棱柱边数(与 renderkit PRISM_SIDES=24 同档 ⇒ 两套产物可对照)。
const CYL_SIDES: usize = 24;
const CYL_TRIS: usize = CYL_SIDES * 4; // 侧面 2×n + 上下盖 2×n
const CYL_VERTS: usize = CYL_SIDES * 2;
const BOX_TRIS: usize = 12;
const BOX_VERTS: usize = 8;

fn vec3_or_attr(v: &Json, attrs: Option<&Json>) -> Option<[f64; 3]> {
    let list = v.as_arr()?;
    let mut out = [0.0; 3];
    for (i, slot) in out.iter_mut().enumerate() {
        let item = list.get(i)?;
        if let Some(x) = item.as_f64() {
            *slot = x;
        } else if let Some(name) = item.get("$attr").and_then(|a| a.as_str()) {
            let spec = attrs?.get(name)?;
            let val = spec.get("value")?.as_f64()?;
            let dim = spec.get("dim").and_then(|d| d.as_str()).unwrap_or("m");
            *slot = if dim == "m" { val * 1000.0 } else { val };
        } else {
            return None;
        }
    }
    Some(out)
}

fn part_center(part: &AssemblyPart) -> [f64; 3] {
    if part.mesh.vertices.is_empty() {
        return [0.0; 3];
    }
    let mut lo = [f64::INFINITY; 3];
    let mut hi = [f64::NEG_INFINITY; 3];
    for v in &part.mesh.vertices {
        lo[0] = lo[0].min(v.x); lo[1] = lo[1].min(v.y); lo[2] = lo[2].min(v.z);
        hi[0] = hi[0].max(v.x); hi[1] = hi[1].max(v.y); hi[2] = hi[2].max(v.z);
    }
    [
        (lo[0] + hi[0]) / 2.0,
        (lo[1] + hi[1]) / 2.0,
        (lo[2] + hi[2]) / 2.0,
    ]
}

/// 面片化:三角形网格 → (局部顶点(中心平移), 三角形环)
fn faceted_from(mesh: &Mesh, center: [f64; 3]) -> (Vec<[f64; 3]>, Vec<Vec<usize>>) {
    let vertices: Vec<[f64; 3]> = mesh
        .vertices
        .iter()
        .map(|v| [v.x - center[0], v.y - center[1], v.z - center[2]])
        .collect();
    let faces: Vec<Vec<usize>> = mesh.tris.iter().map(|t| t.to_vec()).collect();
    (vertices, faces)
}

/// 解析盒 solid(6 四边面):中心 center,全尺寸 size(x,y,z)
fn box_solid(center: [f64; 3], size: [f64; 3]) -> (Vec<[f64; 3]>, Vec<Vec<usize>>) {
    let h = [size[0] / 2.0, size[1] / 2.0, size[2] / 2.0];
    let v = |dx: f64, dy: f64, dz: f64| [center[0] + dx, center[1] + dy, center[2] + dz];
    let vertices = vec![
        v(-h[0], -h[1], -h[2]), v(h[0], -h[1], -h[2]), v(h[0], h[1], -h[2]), v(-h[0], h[1], -h[2]),
        v(-h[0], -h[1], h[2]), v(h[0], -h[1], h[2]), v(h[0], h[1], h[2]), v(-h[0], h[1], h[2]),
    ];
    let faces = vec![
        vec![0, 3, 2, 1], vec![4, 5, 6, 7],
        vec![0, 1, 5, 4], vec![2, 3, 7, 6],
        vec![1, 2, 6, 5], vec![3, 0, 4, 7],
    ];
    (vertices, faces)
}

/// 解析正 n 棱柱 solid(z 轴):r 半径(或外接),高 h,中心 center
fn cyl_solid(center: [f64; 3], radius: f64, height: f64, sides: usize) -> (Vec<[f64; 3]>, Vec<Vec<usize>>) {
    let h = height / 2.0;
    let mut vertices = Vec::with_capacity(sides * 2);
    for ring in 0..2 {
        let z = center[2] + if ring == 0 { -h } else { h };
        for i in 0..sides {
            let a = std::f64::consts::PI * 2.0 * i as f64 / sides as f64;
            vertices.push([center[0] + radius * a.cos(), center[1] + radius * a.sin(), z]);
        }
    }
    let mut faces = Vec::with_capacity(sides + 2);
    for i in 0..sides {
        let j = (i + 1) % sides;
        faces.push(vec![i, j, sides + j, sides + i]); // 侧面
    }
    faces.push((0..sides).rev().collect()); // 底盖
    faces.push((sides..sides * 2).collect()); // 顶盖
    (vertices, faces)
}

/// 2D 多边形拉伸 solid(轮廓 mm,中心 z=cz)
fn extrude_polygon(points: &[(f64, f64)], center: [f64; 3], height: f64) -> (Vec<[f64; 3]>, Vec<Vec<usize>>) {
    let n = points.len();
    let h = height / 2.0;
    let mut vertices = Vec::with_capacity(n * 2);
    for ring in 0..2 {
        let z = center[2] + if ring == 0 { -h } else { h };
        for p in points {
            vertices.push([center[0] + p.0, center[1] + p.1, z]);
        }
    }
    let mut faces = Vec::with_capacity(n + 2);
    for i in 0..n {
        let j = (i + 1) % n;
        faces.push(vec![i, j, n + j, n + i]);
    }
    faces.push((0..n).rev().collect());
    faces.push((n..n * 2).collect());
    (vertices, faces)
}

fn flatten_leaves(node: &Json, negative: bool, out: &mut Vec<(Json, bool)>, depth: usize) {
    if depth > 64 {
        return;
    }
    if node.get("op").is_some() {
        if let (Some(a), Some(b)) = (node.get("a"), node.get("b")) {
            let neg_b = if node.get("op").and_then(|v| v.as_str()) == Some("subtract") {
                !negative
            } else {
                negative
            };
            flatten_leaves(a, negative, out, depth + 1);
            flatten_leaves(b, neg_b, out, depth + 1);
        }
    } else {
        out.push((node.clone(), negative));
    }
}

/// 根候选(app 根及上级)
fn cand_roots(app_root: Option<std::path::PathBuf>) -> Vec<std::path::PathBuf> {
    let mut out = Vec::new();
    let mut cur = app_root;
    for _ in 0..4 {
        match cur.clone() {
            Some(p) => {
                out.push(p.clone());
                cur = p.parent().map(|x| x.to_path_buf());
            }
            None => break,
        }
    }
    out
}

/// 叶子 solid(局部系,中心 0;mm)
fn leaf_solid(
    leaf: &Json,
    mm: &MemberMesh,
    roots: &[std::path::PathBuf],
) -> Result<(Vec<[f64; 3]>, Vec<Vec<usize>>), String> {
    let prim = leaf.get("prim").and_then(|v| v.as_str()).unwrap_or("box");
    let get_num = |key: &str| -> Option<f64> {
        leaf.get(key).and_then(|v| v.as_f64())
    };
    let get_attr_num = |v: &Json| -> Option<f64> {
        if let Some(x) = v.as_f64() {
            return Some(x);
        }
        let name = v.get("$attr").and_then(|a| a.as_str())?;
        let spec = mm.member_attrs.as_ref()?.get(name)?;
        let val = spec.get("value")?.as_f64()?;
        let dim = spec.get("dim").and_then(|d| d.as_str()).unwrap_or("m");
        Some(if dim == "m" { val * 1000.0 } else { val })
    };
    let get_vec = |key: &str| -> [f64; 3] {
        let mut o = [0.0; 3];
        if let Some(list) = leaf.get(key).and_then(|v| v.as_arr()) {
            for (i, slot) in o.iter_mut().enumerate() {
                *slot = list
                    .get(i)
                    .and_then(get_attr_num)
                    .unwrap_or(0.0);
            }
        }
        o
    };
    match prim {
        "cylinder" => {
            let d = leaf.get("diameter").and_then(get_attr_num).unwrap_or(1.0);
            let h = leaf.get("height").and_then(get_attr_num).unwrap_or(1.0);
            let c = get_vec("center");
            Ok(cyl_solid(c, d / 2.0, h, 24))
        }
        "extrude" => {
            let h = leaf.get("height").and_then(get_attr_num).unwrap_or(1.0);
            let c = get_vec("center");
            let csv = leaf.get("profile_csv").and_then(|v| v.as_str()).unwrap_or("");
            let mut profile: Vec<(f64, f64)> = Vec::new();
            for root in roots {
                let path = root.join(csv);
                if let Ok(text) = fs::read_to_string(&path) {
                    for (li, line) in text.lines().enumerate() {
                        if li == 0 || line.trim().is_empty() {
                            continue;
                        }
                        let cols: Vec<&str> = line.split(',').collect();
                        if cols.len() >= 3 {
                            if let (Ok(x), Ok(y)) = (cols[1].parse::<f64>(), cols[2].parse::<f64>()) {
                                profile.push((x, y));
                            }
                        }
                    }
                    break;
                }
            }
            if profile.len() > 96 {
                let step_n = profile.len() as f64 / 96.0;
                profile = (0..96)
                    .map(|i| profile[((i as f64 * step_n) as usize).min(profile.len() - 1)])
                    .collect();
            }
            // ★ 去重:轮廓 CSV 里存在重复点(实测齿廓 744 点中 12 个重复)⇒ 棱柱出现
            //   **零面积侧面** ⇒ OCCT 判 BRep 几何无效(实测 gear-train-A 第 3 个 solid)。
            let mut dedup: Vec<(f64, f64)> = Vec::with_capacity(profile.len());
            for p in profile {
                if let Some(l) = dedup.last() {
                    if (p.0 - l.0).abs() < 1e-9 && (p.1 - l.1).abs() < 1e-9 {
                        continue;
                    }
                }
                dedup.push(p);
            }
            if dedup.len() > 1 {
                let a = dedup[0];
                let b = dedup[dedup.len() - 1];
                if (a.0 - b.0).abs() < 1e-9 && (a.1 - b.1).abs() < 1e-9 {
                    dedup.pop();
                }
            }
            profile = dedup;
            if profile.len() < 3 {
                return Err(format!("extrude 轮廓点 {} <3", profile.len()));
            }
            Ok(extrude_polygon(&profile, c, h))
        }
        _ => {
            // box(缺省)
            let size = [
                leaf.get("size")
                    .and_then(|v| v.as_arr())
                    .and_then(|l| get_attr_num(l.first()?))
                    .unwrap_or(mm.size_mm[0]),
                leaf.get("size")
                    .and_then(|v| v.as_arr())
                    .and_then(|l| l.get(1).and_then(get_attr_num))
                    .unwrap_or(mm.size_mm[1]),
                leaf.get("size")
                    .and_then(|v| v.as_arr())
                    .and_then(|l| l.get(2).and_then(get_attr_num))
                    .unwrap_or(mm.size_mm[2]),
            ];
            let c = get_vec("center");
            Ok(box_solid(c, size))
        }
    }
}

fn f(v: f64) -> Json {
    Json::from_f64(v)
}

fn role_color(role: &str) -> [f64; 3] {
    for (name, rgb) in ROLE_COLORS {
        if *name == role {
            return *rgb;
        }
    }
    ROLE_COLORS[0].1
}

// ---------------------------------------------------------------------------
// SHA-256(只做输入文件完整性指纹;产物出处一律 canonical_hash,两者不混用)
// ---------------------------------------------------------------------------

pub fn sha256_hex(bytes: &[u8]) -> String {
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
    for chunk in 0..(msg.len() / 64) {
        let base = chunk * 64;
        let mut m = [0u32; 64];
        for i in 0..16 {
            m[i] = u32::from_be_bytes([
                msg[base + i * 4],
                msg[base + i * 4 + 1],
                msg[base + i * 4 + 2],
                msg[base + i * 4 + 3],
            ]);
        }
        for i in 16..64 {
            m[i] = m[i - 16]
                .wrapping_add(m[i - 15].rotate_right(7) ^ m[i - 15].rotate_right(18) ^ (m[i - 15] >> 3))
                .wrapping_add(m[i - 7])
                .wrapping_add(m[i - 2].rotate_right(17) ^ m[i - 2].rotate_right(19) ^ (m[i - 2] >> 10));
        }
        let (mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh) =
            (h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7]);
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let t1 = hh.wrapping_add(s1).wrapping_add(ch).wrapping_add(K[i]).wrapping_add(m[i]);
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
        for (idx, val) in [a, b, c, d, e, f, g, hh].iter().enumerate() {
            h[idx] = h[idx].wrapping_add(*val);
        }
    }
    let mut out = String::new();
    for word in h {
        out.push_str(&format!("{word:08x}"));
    }
    out
}

// ---------------------------------------------------------------------------
// 网格(mm;件中心 = pose.position)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy)]
pub struct Vec3 {
    pub x: f64,
    pub y: f64,
    pub z: f64,
}

impl Vec3 {
    fn sub(self, o: Vec3) -> Vec3 {
        Vec3 { x: self.x - o.x, y: self.y - o.y, z: self.z - o.z }
    }
    fn cross(self, o: Vec3) -> Vec3 {
        Vec3 {
            x: self.y * o.z - self.z * o.y,
            y: self.z * o.x - self.x * o.z,
            z: self.x * o.y - self.y * o.x,
        }
    }
    fn normalize(self) -> Vec3 {
        let n = (self.x * self.x + self.y * self.y + self.z * self.z).sqrt();
        if n < 1.0e-12 {
            return Vec3 { x: 0.0, y: 0.0, z: 1.0 };
        }
        Vec3 { x: self.x / n, y: self.y / n, z: self.z / n }
    }
}

#[derive(Clone)]
pub struct Mesh {
    pub vertices: Vec<Vec3>,
    /// 三个顶点索引(外向法线;写入时逐面计算)
    pub tris: Vec<[usize; 3]>,
}

fn box_mesh(cx: f64, cy: f64, cz: f64, sx: f64, sy: f64, sz: f64) -> Mesh {
    let hx = sx / 2.0;
    let hy = sy / 2.0;
    let hz = sz / 2.0;
    let v = |dx: f64, dy: f64, dz: f64| Vec3 { x: cx + dx, y: cy + dy, z: cz + dz };
    let vertices = vec![
        v(-hx, -hy, -hz), v(hx, -hy, -hz), v(hx, hy, -hz), v(-hx, hy, -hz), // 底环 0-3
        v(-hx, -hy, hz),  v(hx, -hy, hz),  v(hx, hy, hz),  v(-hx, hy, hz),  // 顶环 4-7
    ];
    let tris = vec![
        [0, 2, 1], [0, 3, 2], // 底(z-)
        [4, 5, 6], [4, 6, 7], // 顶(z+)
        [0, 1, 5], [0, 5, 4], // y-
        [2, 3, 7], [2, 7, 6], // y+
        [1, 2, 6], [1, 6, 5], // x+
        [3, 0, 4], [3, 4, 7], // x-
    ];
    Mesh { vertices, tris }
}

fn cylinder_mesh(cx: f64, cy: f64, cz: f64, diameter: f64, height: f64) -> Mesh {
    let r = diameter / 2.0;
    let z0 = cz - height / 2.0;
    let z1 = cz + height / 2.0;
    let mut vertices = Vec::with_capacity(CYL_VERTS);
    for ring in 0..2 {
        let z = if ring == 0 { z0 } else { z1 };
        for i in 0..CYL_SIDES {
            let a = 2.0 * std::f64::consts::PI * (i as f64) / (CYL_SIDES as f64);
            vertices.push(Vec3 { x: cx + r * a.cos(), y: cy + r * a.sin(), z });
        }
    }
    let mut tris = Vec::with_capacity(CYL_TRIS);
    for i in 0..CYL_SIDES {
        let j = (i + 1) % CYL_SIDES;
        tris.push([i, j, CYL_SIDES + j]); // 侧面
        tris.push([i, CYL_SIDES + j, CYL_SIDES + i]); // 侧面
        tris.push([0, j, i]); // 底盖(z-,从中心 0 号点扇出;法线向下)
        tris.push([CYL_SIDES, CYL_SIDES + i, CYL_SIDES + j]); // 顶盖
    }
    Mesh { vertices, tris }
}

fn write_binary_stl(path: &Path, mesh: &Mesh) -> Result<(), String> {
    let mut buf: Vec<u8> = Vec::with_capacity(84 + mesh.tris.len() * 50);
    let mut header = [0u8; 80];
    header[..STL_HEADER.len()].copy_from_slice(STL_HEADER);
    buf.extend_from_slice(&header);
    buf.extend_from_slice(&(mesh.tris.len() as u32).to_le_bytes());
    for t in &mesh.tris {
        let a = mesh.vertices[t[0]];
        let b = mesh.vertices[t[1]];
        let c = mesh.vertices[t[2]];
        let normal = (b.sub(a)).cross(c.sub(a)).normalize();
        for val in [normal.x, normal.y, normal.z, a.x, a.y, a.z, b.x, b.y, b.z, c.x, c.y, c.z] {
            buf.extend_from_slice(&(val as f32).to_le_bytes());
        }
        buf.push(0);
        buf.push(0);
    }
    fs::write(path, buf).map_err(|e| format!("{}:写不了:{e}", path.display()))
}

// ---------------------------------------------------------------------------
// 装配写入器:OBJ + MTL + 二进制 PLY(face r/g/b)
// ---------------------------------------------------------------------------

struct AssemblyPartRef<'a> {
    member_id: &'a str,
    mesh: &'a Mesh,
}

pub struct AssemblyPart {
    pub member_id: String,
    pub mesh: Mesh,
    pub geometry_source: String,
    pub position_source: String,
    pub orientation_applied: bool,
    pub hidden: bool,
    pub triangles: usize,
    pub vertices: usize,
    pub tree_json: Option<Json>,
}

fn write_assembly(dir: &Path, parts: &[AssemblyPart], colors: &[([f64; 3], bool)]) -> Result<(), String> {
    // ---- MTL:每成员一个 material ----
    let mut mtl = String::from("# simspace-mesh-export/1.0 assembly materials\n");
    for (p, c) in parts.iter().zip(colors.iter()) {
        mtl.push_str(&format!(
            "newmtl mtl_{}\nKa {} {} {}\nKd {} {} {}\nKs 0 0 0\n\n",
            p.member_id, c.0[0], c.0[1], c.0[2], c.0[0], c.0[1], c.0[2]
        ));
    }
    fs::write(dir.join("assembly.mtl"), mtl).map_err(|e| format!("assembly.mtl:写不了:{e}"))?;

    // ---- OBJ:合并全部成员网格(顶点已在装配坐标;隐藏成员不写)----
    let mut obj = String::from("# simspace-mesh-export/1.0 assembly\nmtllib assembly.mtl\n");
    let mut base = 1usize; // OBJ 索引 1-based
    let mut ply_parts: Vec<AssemblyPartRef> = Vec::new();
    for (p, c) in parts.iter().zip(colors.iter()) {
        if p.hidden {
            continue;
        }
        obj.push_str(&format!("o {}\n", p.member_id));
        obj.push_str(&format!("usemtl mtl_{}\n", p.member_id));
        let _ = c;
        for v in &p.mesh.vertices {
            obj.push_str(&format!("v {:.6} {:.6} {:.6}\n", v.x, v.y, v.z));
        }
        for t in &p.mesh.tris {
            obj.push_str(&format!("f {} {} {}\n", base + t[0], base + t[1], base + t[2]));
        }
        base += p.mesh.vertices.len();
        ply_parts.push(AssemblyPartRef { member_id: &p.member_id, mesh: &p.mesh });
    }
    fs::write(dir.join("assembly.obj"), obj).map_err(|e| format!("assembly.obj:写不了:{e}"))?;

    // ---- 二进制 PLY:顶点坐标 + face 三角形索引 + face r/g/b ----
    let total_verts: usize = ply_parts.iter().map(|p| p.mesh.vertices.len()).sum();
    let total_tris: usize = ply_parts.iter().map(|p| p.mesh.tris.len()).sum();
    let mut ply: Vec<u8> = Vec::new();
    let header = format!(
        "ply\nformat binary_little_endian 1.0\ncomment simspace-mesh-export/1.0 assembly\nelement vertex {}\nproperty float x\nproperty float y\nproperty float z\nelement face {}\nproperty list uchar int vertex_indices\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n",
        total_verts, total_tris
    );
    ply.extend_from_slice(header.as_bytes());
    for p in &ply_parts {
        for v in &p.mesh.vertices {
            for val in [v.x, v.y, v.z] {
                ply.extend_from_slice(&(val as f32).to_le_bytes());
            }
        }
    }
    let mut vbase = 0usize;
    for (pi, p) in ply_parts.iter().enumerate() {
        let rgb = colors[pi].0;
        let (r, g, b) = (
            (rgb[0] * 255.0).round() as u8,
            (rgb[1] * 255.0).round() as u8,
            (rgb[2] * 255.0).round() as u8,
        );
        for t in &p.mesh.tris {
            ply.push(3); // list 长度
            for idx in t {
                ply.extend_from_slice(&((vbase + idx) as u32).to_le_bytes());
            }
            ply.push(r);
            ply.push(g);
            ply.push(b);
        }
        vbase += p.mesh.vertices.len();
    }
    fs::write(dir.join("assembly.ply"), ply).map_err(|e| format!("assembly.ply:写不了:{e}"))?;
    Ok(())
}

// ---------------------------------------------------------------------------
// 读空间(只读)→ 成员网格清单
// ---------------------------------------------------------------------------

#[derive(Clone)]
struct MemberMesh {
    id: String,
    shape: String,
    shape_assumed: bool,
    size_mm: [f64; 3],
    pose_mm: [f64; 3],
    file: String,
    vertices: usize,
    triangles: usize,
    mesh: Mesh,
    // 逐实体绑定(spec §6;缺省 = 包络兜底,显式登记)
    mapping: String,
    asset: Option<String>,
    placement_read: Option<String>,
    placement_op: Option<String>,
    // 挂接树(spec §8;None = 未挂接 ⇒ 布局绝对位,显式登记)
    tree_parent: Option<String>,
    tree_frame: Option<String>,
    tree_offset_mm: Option<[f64; 3]>,
    // CSG 表达式树(mapping=csg)与成员 attrs(参数 $attr 引用解析)
    csg_node: Option<Json>,
    member_attrs: Option<Json>,
    // asset-mesh:mesh.json 路径(相对 app 根;SHA-256 由 mesh-export 装载期校验)
    asset_mesh_path: Option<String>,
    // ★ 实际几何来源(资产出处)——单体网格轨与 CAD 装配轨必须同源(R8)
    geometry_source: String,
    // 实测包围盒(mm)(资产件的真几何;包络件=声明尺寸)
    bbox_mm: [f64; 3],
}

/// ★ **挂接声明**(几何有无都要记):父件 / 配合面 / 偏移(mm) / 读哪个量 / 怎么转。
///   ★ 挂接树里的父件**可以没有几何**(例如人手参照体 `wearer_hand`
///   —— 它的 17 件在 visual-map 里,不是一个可投影的体)⇒ ⇒ 它只当**坐标系**用
///   (提供位置与累计角)⇒ ⇒ **戴在它下面的件随它动**。
#[derive(Clone, Default)]
struct PlacementDecl {
    parent: Option<String>,
    frame: Option<String>,
    offset_mm: Option<[f64; 3]>,
    read: Option<String>,
    op: Option<String>,
}

fn load_member_meshes(
    space: &Json,
    app_root: &std::path::Path,
) -> Result<(Vec<MemberMesh>, Vec<String>, Vec<String>, BTreeMap<String, PlacementDecl>), String> {
    let members = space
        .get("members")
        .and_then(|m| m.as_arr())
        .ok_or("空间定义里没有 members 列表")?;
    let mut out = Vec::new();
    let mut skipped = Vec::new();
    let mut all_ids = Vec::new();
    // ★ 挂接读/转映射(几何有无都记)—— 见函数注释
    let mut placements: BTreeMap<String, PlacementDecl> = BTreeMap::new();
    for member in members {
        let id = member
            .get("id")
            .and_then(|v| v.as_str())
            .ok_or("有个成员没有 id")?
            .to_string();
        all_ids.push(id.clone());
        let attrs = member.get("attrs");
        let attr_s = |name: &str| -> Option<String> {
            attrs
                .and_then(|a| a.get(name))
                .and_then(|spec| spec.get("value"))
                .and_then(|v| v.as_str())
                .map(String::from)
        };
        let val = |name: &str| -> Option<f64> {
            attrs
                .and_then(|a| a.get(name))
                .and_then(|s| s.get("value"))
                .and_then(|v| v.as_f64())
        };
        let dim = |name: &str| -> Option<&str> {
            attrs
                .and_then(|a| a.get(name))
                .and_then(|s| s.get("dim"))
                .and_then(|v| v.as_str())
        };
        // ★ 挂接声明:**几何有无都要解析**(父件可以没有几何 ⇒ 只当坐标系)
        let (tree_parent, tree_frame, tree_offset_mm) =
            match attrs.and_then(|a| a.get("geometry.placement")).and_then(|v| v.get("value")) {
                Some(obj) => {
                    let parent = obj.get("parent").and_then(|v| v.as_str()).map(String::from);
                    let frame = obj.get("frame").and_then(|v| v.as_str()).map(String::from);
                    let offset = match obj.get("offset").and_then(|v| v.as_arr()) {
                        Some(list) => {
                            let mut o = [0.0; 3];
                            for (i, slot) in o.iter_mut().enumerate() {
                                *slot = list.get(i).and_then(|v| v.as_f64()).unwrap_or(0.0) * 1000.0;
                            }
                            Some(o)
                        }
                        None => Some([0.0; 3]),
                    };
                    match parent {
                        Some(p) => (Some(p), frame, offset),
                        None => {
                            return Err(format!(
                                "{id}:geometry.placement 缺 parent(挂接树绑定必须声明父件;独立 offset 声明已由 §8 取代)"
                            ))
                        }
                    }
                }
                None => (None, None, None),
            };
        placements.insert(
            id.clone(),
            PlacementDecl {
                parent: tree_parent.clone(),
                frame: tree_frame.clone(),
                offset_mm: tree_offset_mm,
                read: attr_s("geometry.placement.read"),
                op: attr_s("geometry.placement.op"),
            },
        );
        let (sx, sy, sz) = match (val("geom_size_x"), val("geom_size_y"), val("geom_size_z")) {
            (Some(a), Some(b), Some(c)) => (a, b, c),
            _ => {
                skipped.push(format!("{id}(没有 geom_size_x/y/z ⇒ 无几何可投影)"));
                continue;
            }
        };
        for n in ["geom_size_x", "geom_size_y", "geom_size_z"] {
            if dim(n) != Some("m") {
                return Err(format!("{id}:{n} 的 dim 必须是 \"m\"(spec §2.1;无量纲几何不可复核)"));
            }
        }
        if sx <= 0.0 || sy <= 0.0 || sz <= 0.0 {
            return Err(format!("{id}:geom_size_* 必须全 > 0"));
        }
        let shape_text = attrs
            .and_then(|a| a.get("geom_shape"))
            .and_then(|s| s.get("value"))
            .and_then(|v| v.as_str())
            .unwrap_or("box")
            .to_string();
        let (shape, assumed) = match shape_text.as_str() {
            "box" | "cuboid" | "rect" => ("box", false),
            "cylinder" | "cyl" => ("cylinder", false),
            other => (other, true), // 未知形状 ⇒ 盒近似,manifest 显式声明
        };
        let mut pose_mm = [0.0; 3];
        if let Some(list) = member
            .get("pose")
            .and_then(|p| p.get("position"))
            .and_then(|p| p.as_arr())
        {
            for (i, slot) in pose_mm.iter_mut().enumerate() {
                *slot = list.get(i).and_then(|v| v.as_f64()).unwrap_or(0.0) * 1000.0;
            }
        }
        let size_mm = [sx * 1000.0, sy * 1000.0, sz * 1000.0];
        // ★ 映射族感知(P8-A/R8):asset-mesh / asset-stl 的成员必须用**真几何**,
        //   否则单体网格轨与装配轨(CAD)会给出**同一零件两套几何**(实测:STL 12 三角包络盒
        //   vs CAD 真资产 256–972 面)⇒ 登记表 R8 跨目标同源一致性报红。
        let mapping_decl = attr_s("geometry.mapping").unwrap_or_else(|| shape.to_string());
        let asset_mesh: Option<(Mesh, String)> = match mapping_decl.as_str() {
            "asset-mesh" => {
                let mp = attr_s("geometry.asset_mesh").unwrap_or_default();
                if mp.is_empty() {
                    return Err(format!("{id}:mapping=asset-mesh 但没有 geometry.asset_mesh"));
                }
                let path = app_root.join(&mp);
                Some(load_asset_mesh_json(&path).map_err(|e| format!("{id}:{e}"))?)
            }
            "asset-stl" => {
                let asset = attr_s("geometry.asset").unwrap_or_default();
                if asset.is_empty() {
                    return Err(format!("{id}:mapping=asset-stl 但没有 geometry.asset"));
                }
                let path = app_root.join(&asset);
                let (mesh, sha) = load_asset_stl(&path).map_err(|e| format!("{id}:{e}"))?;
                Some((mesh, sha))
            }
            _ => None,
        };
        let (mesh, geometry_source) = if let Some((am, sha)) = asset_mesh {
            // 资产是**局部几何**(中心=0);单体网格以件局部系写出(装配轨再按挂接树平移)
            let src = if mapping_decl == "asset-mesh" {
                format!("asset-mesh({}; sha256={sha})", attr_s("geometry.asset_mesh").unwrap_or_default())
            } else {
                format!("asset-stl({}; sha256={sha})", attr_s("geometry.asset").unwrap_or_default())
            };
            (am, src)
        } else if !assumed && shape == "cylinder" {
            let src = format!("envelope({shape})");
            (cylinder_mesh(pose_mm[0], pose_mm[1], pose_mm[2], size_mm[0], size_mm[2]), src)
        } else {
            let src = format!("envelope({shape})");
            (box_mesh(pose_mm[0], pose_mm[1], pose_mm[2], size_mm[0], size_mm[1], size_mm[2]), src)
        };
        let mapping = attr_s("geometry.mapping").unwrap_or_else(|| shape.to_string());
        // 挂接树绑定(spec §8):geometry.placement = {parent, frame, offset(米)}
        //   ★ **已在上面解析过**(几何有无都要)⇒ 这里复用,不重复解析。
        // 装载期校验(spec §6:mapping 不在封闭枚举 ⇒ 报错)
        const KNOWN_MAPPINGS: &[&str] =
        // ★ P8-A:新增族 "asset-mesh"(资产层 mesh.json —— 与渲染同源的几何唯一真源)
        &[
            "box",
            "cylinder",
            "extrude-dxf",
            "asset-stl",
            "asset-mesh",
            "composite",
            "csg",
        ];
        if !KNOWN_MAPPINGS.contains(&mapping.as_str()) {
            return Err(format!(
                "{id}:geometry.mapping = {mapping:?} 不在封闭枚举 {KNOWN_MAPPINGS:?}(新增族 = 改投影器 + 机检,不许临时加)"
            ));
        }
        if mapping == "asset-stl" && attr_s("geometry.asset").is_none() {
            return Err(format!("{id}:geometry.mapping=asset-stl 但没有 geometry.asset"));
        }
        if mapping == "extrude-dxf" && attr_s("geometry.asset").is_none() {
            return Err(format!("{id}:geometry.mapping=extrude-dxf 但没有 geometry.asset"));
        }
        // 实测包围盒(资产件=真几何;包络件=声明尺寸)
        let mut bbox_mm = [0.0f64; 3];
        {
            let mut mn = [f64::INFINITY; 3];
            let mut mx = [f64::NEG_INFINITY; 3];
            for v in &mesh.vertices {
                for k in 0..3 {
                    let c = match k { 0 => v.x, 1 => v.y, _ => v.z };
                    mn[k] = mn[k].min(c);
                    mx[k] = mx[k].max(c);
                }
            }
            for k in 0..3 {
                bbox_mm[k] = if mn[k].is_finite() { mx[k] - mn[k] } else { 0.0 };
            }
        }
        out.push(MemberMesh {
            id,
            shape: shape.to_string(),
            shape_assumed: assumed,
            size_mm,
            pose_mm,
            file: format!("{}.stl", member.get("id").and_then(|v| v.as_str()).unwrap_or("?")),
            vertices: mesh.vertices.len(),
            triangles: mesh.tris.len(),
            mesh,
            mapping: mapping_decl.clone(),
            asset: attr_s("geometry.asset"),
            placement_read: attr_s("geometry.placement.read"),
            placement_op: attr_s("geometry.placement.op"),
            tree_parent,
            tree_frame,
            tree_offset_mm,
            csg_node: attrs
                .and_then(|a| a.get("geometry.csg"))
                .and_then(|v| v.get("value"))
                .cloned(),
            member_attrs: attrs.cloned(),
            geometry_source: geometry_source.clone(),
            bbox_mm,
            asset_mesh_path: attrs
                .and_then(|a| a.get("geometry.asset_mesh"))
                .and_then(|v| v.get("value"))
                .and_then(|v| v.as_str())
                .map(String::from),
        });
    }
    Ok((out, skipped, all_ids, placements))
}

// ---------------------------------------------------------------------------
// 主流程
// ---------------------------------------------------------------------------

fn run() -> Result<i32, String> {
    let mut args = std::env::args().skip(1);
    let mut space_path: Option<PathBuf> = None;
    let mut out_dir: Option<PathBuf> = None;
    let mut space_id: Option<String> = None;
    let mut map_path: Option<PathBuf> = None;
    let mut assembly_dir: Option<PathBuf> = None;
    let mut envelope_path: Option<PathBuf> = None;
    let mut step_req: Option<i64> = None;
    // ★ 多姿态(动态 CAD):按抽样帧导出 N 份**位姿表** ⇒ 上层可逐份出 STEP / 合成动画文档
    let mut pose_count: usize = 1;
    let mut pose_stride: usize = 1;
    let mut poses_out: Option<std::path::PathBuf> = None;
    let mut hides: Vec<String> = Vec::new();
    let mut onlys: Vec<String> = Vec::new();
    let mut explode: Option<f64> = None;
    let mut resolution: u32 = 48;
    let mut check_only = false;
    let mut list_read_set = false;
    while let Some(a) = args.next() {
        match a.as_str() {
            "--space" => space_path = Some(PathBuf::from(args.next().ok_or("--space 后面要有路径")?)),
            "--out" => out_dir = Some(PathBuf::from(args.next().ok_or("--out 后面要有路径")?)),
            "--space-id" => space_id = Some(args.next().ok_or("--space-id 后面要有 id")?),
            "--map" => map_path = Some(PathBuf::from(args.next().ok_or("--map 后面要有路径")?)),
            "--envelope" => {
                envelope_path = Some(PathBuf::from(args.next().ok_or("--envelope 后面要有路径")?))
            }
            "--step" => step_req = args.next().and_then(|v| v.parse::<i64>().ok()),
            "--poses" => pose_count = args.next().and_then(|v| v.parse::<usize>().ok()).unwrap_or(1),
            "--pose-stride" => pose_stride = args.next().and_then(|v| v.parse::<usize>().ok()).unwrap_or(1),
            "--poses-out" => poses_out = Some(std::path::PathBuf::from(args.next().ok_or("--poses-out 后面要有路径")?)),
            "--hide" => hides.push(args.next().ok_or("--hide 后面要有成员 id")?),
            "--only" => onlys.push(args.next().ok_or("--only 后面要有成员 id")?),
            "--explode" => explode = args.next().and_then(|v| v.parse::<f64>().ok()),
            "--resolution" => {
                resolution = args
                    .next()
                    .and_then(|v| v.parse::<u32>().ok())
                    .ok_or_else(|| "--resolution 后面要有整数".to_string())?
            }
            "--assembly-out" => {
                assembly_dir = Some(PathBuf::from(args.next().ok_or("--assembly-out 后面要有路径")?))
            }
            "--check-only" => check_only = true,
            "--list-read-set" => list_read_set = true,
            other => {
                return Err(format!(
                    "不认识的参数:{other}(--space/--out/--space-id/--map/--assembly-out/--envelope/--step/--hide/--only/--explode/--resolution/--check-only/--list-read-set)"
                ))
            }
        }
    }
    if list_read_set {
        for item in READ_SET {
            println!("{item}");
        }
        return Ok(0);
    }
    let space_path = space_path.ok_or("缺 --space")?;
    let out_dir = match (&out_dir, check_only) {
        (Some(p), _) => p.clone(),
        (None, false) => return Err("缺 --out".to_string()),
        (None, true) => PathBuf::new(),
    };
    if map_path.is_some() && assembly_dir.is_none() {
        return Err("--map 与 --assembly-out 要一起给(装配模式需要知道往哪写 assembly.*)".to_string());
    }

    // ---- 读输入(只读)----
    let space_text = fs::read_to_string(&space_path)
        .map_err(|e| format!("{}:读不到:{e}", space_path.display()))?;
    let space = json::parse(&space_text)
        .map_err(|e| format!("{}:JSON 解析失败:{e}", space_path.display()))?;
    // app 根 = 空间文件的 ../..(apps/<app>/space/<x>.json ⇒ apps/<app>)
    let app_root_for_members = space_path
        .parent()
        .and_then(|x| x.parent())
        .map(|x| x.to_path_buf())
        .unwrap_or_else(|| std::path::PathBuf::from("."));
    let (members, skipped, all_ids, placements) = load_member_meshes(&space, &app_root_for_members)?;

    // ---- 装配模式:读 visual-map 的 member_id/color/role(--map 只读)----
    let mut map_sha: Option<String> = None;
    let mut layout: std::collections::HashMap<String, [f64; 3]> = std::collections::HashMap::new();
    let mut base_anchor: std::collections::HashMap<String, bool> = std::collections::HashMap::new();
    let mut fits: Vec<Json> = Vec::new();
    let colors: Vec<([f64; 3], bool)> = match &map_path {
        Some(mp) => {
            let map_text = fs::read_to_string(mp).map_err(|e| format!("{}:读不到:{e}", mp.display()))?;
            let map = json::parse(&map_text)
                .map_err(|e| format!("{}:JSON 解析失败:{e}", mp.display()))?;
            map_sha = Some(sha256_hex(map_text.as_bytes()));
            let parts = map
                .get("parts")
                .and_then(|p| p.as_arr())
                .ok_or("映射表里没有 parts 列表")?;
            // 布局(视觉层声明;渲染帧同口径 ⇒ 装配与渲染可互相对照,spec §7):
            // 成员基准位 = 第一条匹配 part 的 offset(anchor 语义同 renderkit:base ⇒ z 抬半高)
            for p in parts {
                let mid = p.get("member_id").and_then(|v| v.as_str()).unwrap_or("");
                if layout.contains_key(mid) {
                    continue;
                }
                let mut off = [0.0f64; 3];
                if let Some(list) = p.get("offset").and_then(|v| v.as_arr()) {
                    for (i, slot) in off.iter_mut().enumerate() {
                        *slot = list.get(i).and_then(|v| v.as_f64()).unwrap_or(0.0) * 1000.0;
                    }
                }
                if p.get("anchor").and_then(|v| v.as_str()) == Some("base") {
                    // base:offset 是件底面偏移 ⇒ 件中心 = offset + size_z/2(size 从成员 geom 取,稍后回填)
                    base_anchor.insert(mid.to_string(), true);
                }
                layout.insert(mid.to_string(), off);
            }
            // 逐成员取色:第一条匹配 member_id 的 part;part 无 color ⇒ role 固定色(renderkit 同口径);
            // 成员不在 map ⇒ 结构缺省色 + 显式标记(不静默)
            if let Some(fl) = map.get("fits").and_then(|v| v.as_arr()) {
                fits = fl.clone();
            }
            let mut out_colors: Vec<([f64; 3], bool)> = Vec::with_capacity(members.len());
            for m in &members {
                let mut picked: Option<([f64; 3], bool)> = None; // (rgb, explicit)
                for p in parts {
                    if p.get("member_id").and_then(|v| v.as_str()) == Some(m.id.as_str()) {
                        let explicit = match p.get("color").and_then(|v| v.as_arr()) {
                            Some(list) if list.len() >= 3 => {
                                let get = |i: usize| list.get(i).and_then(|v| v.as_f64()).unwrap_or([0.55, 0.56, 0.58][i]);
                                Some([get(0), get(1), get(2)])
                            }
                            _ => None,
                        };
                        let role = p.get("role").and_then(|v| v.as_str()).unwrap_or("structure");
                        picked = Some(match explicit {
                            Some(rgb) => (rgb, true),
                            None => (role_color(role), false),
                        });
                        break; // 第一条匹配即取(声明式:同成员多 part 取 map 顺序第一条)
                    }
                }
                out_colors.push(picked.unwrap_or((role_color("structure"), false)));
            }
            out_colors
        }
        None => Vec::new(),
    };

    // ---- manifest 体(出处先算,provenance 后放)----
    let id_label =
        space_id.clone().unwrap_or_else(|| space_path.file_stem().map(|s| s.to_string_lossy().to_string()).unwrap_or_default());
    let mut rows: Vec<Json> = Vec::new();
    for m in &members {
        let mut row = Json::obj();
        row.set("member_id", Json::from_str(&m.id));
        row.set("file", Json::from_str(&m.file));
        row.set("shape", Json::from_str(&m.shape));
        row.set("shape_assumed", Json::from_str(if m.shape_assumed { "true" } else { "false" }));
        row.set(
            "size_mm",
            Json::arr(vec![
                Json::from_f64(m.size_mm[0]),
                Json::from_f64(m.size_mm[1]),
                Json::from_f64(m.size_mm[2]),
            ]),
        );
        row.set(
            "pose_mm",
            Json::arr(vec![
                Json::from_f64(m.pose_mm[0]),
                Json::from_f64(m.pose_mm[1]),
                Json::from_f64(m.pose_mm[2]),
            ]),
        );
        row.set("vertices", Json::from_i64(m.vertices as i64));
        row.set("triangles", Json::from_i64(m.triangles as i64));
        // ★ expected 按**实际来源**给:资产件=资产本身的三角数;包络件=原语规则
        row.set(
            "expected_triangles",
            Json::from_i64(if m.geometry_source.starts_with("asset") {
                m.triangles as i64
            } else if m.shape == "cylinder" {
                CYL_TRIS as i64
            } else {
                BOX_TRIS as i64
            }),
        );
        row.set("geometry_source", Json::from_str(&m.geometry_source));
        row.set(
            "bbox_mm",
            Json::arr(vec![
                Json::from_f64(m.bbox_mm[0]),
                Json::from_f64(m.bbox_mm[1]),
                Json::from_f64(m.bbox_mm[2]),
            ]),
        );
        rows.push(row);
    }
    let mut members_v = Json::obj();
    members_v.set("rows", Json::arr(rows));
    members_v.set("_count", Json::from_i64(members.len() as i64));
    let mut skipped_v = Json::obj();
    skipped_v.set("rows", Json::arr(skipped.iter().map(|s| Json::from_str(s)).collect()));
    skipped_v.set("_count", Json::from_i64(skipped.len() as i64));

    let mut manifest = Json::obj();
    manifest.set("schema", Json::from_str(SCHEMA));
    manifest.set("space_id", Json::from_str(&id_label));
    let mut proj = Json::obj();
    proj.set("id", Json::from_str(PROJECTOR_ID));
    proj.set("version", Json::from_str(PROJECTOR_VERSION));
    manifest.set("projector", proj);
    let mut rs = Json::obj();
    rs.set("items", Json::arr(READ_SET.iter().map(|s| Json::from_str(s)).collect()));
    rs.set("_note", Json::from_str("纪律 2:声明读集;物理量/视觉映射表/历史资产不在读集"));
    manifest.set("read_set", rs);
    let mut inputs = Json::obj();
    inputs.set("space", Json::from_str(&space_path.to_string_lossy()));
    inputs.set("space_sha256", Json::from_str(&sha256_hex(space_text.as_bytes())));
    manifest.set("inputs", inputs);
    manifest.set(
        "mesh_rule",
        Json::from_str("box=12tri/8vert;cylinder=24棱柱 96tri/48vert(边数与 renderkit PRISM_SIDES=24 同档);cylinder 的 geom_size_x 口径=直径(同 renderkit CylinderSize::Diameter),轴=z;未知形状按盒近似并标 shape_assumed"),
    );
    manifest.set("coordinate_note", Json::from_str("mm;件中心 = 成员 pose.position(米⇒mm);z 轴向上;成员本体网格,不含视觉映射表布局 offset"));
    manifest.set("members", members_v);
    manifest.set("non_projected", skipped_v);
    manifest.set(
        "honest_bounds",
        Json::from_str("① 盒/棱柱近似:geom_shape 词汇表只有 box/cylinder ⇒ 齿轮/异形件按包络棱柱投影(不是真齿廓——真齿廓见 G2 的逐点 CSV 投影);② 圆柱按 24 边棱柱 ⇒ 直径方向内接(包络直径 = d/cos(π/24) ≈ 1.0071d,机检按 declared 容差对账);③ STEP(AP214)本轮止损,未交付(见 p3-mesh-projection.md §6);④ 非投影成员 = 没有 geom_* 属性的成员(控制/标量成员),逐个列出"),
    );
    // ---- 装配导出段(--map 时;出处盖在 manifest 体里)----
    // spec §1:装配 = F_assembly(Space 几何资产, Run@step k, visual-map, 旋钮)
    let mut snapshot: Option<Snapshot> = None;
    let mut envelope_sha: Option<String> = None;
    let mut all_snaps: Option<Vec<Snapshot>> = None;
    if let Some(ep) = &envelope_path {
        let env_text =
            fs::read_to_string(ep).map_err(|e| format!("{}:读不到:{e}", ep.display()))?;
        let envelope = json::parse(&env_text)
            .map_err(|e| format!("{}:JSON 解析失败:{e}", ep.display()))?;
        envelope_sha = Some(sha256_hex(env_text.as_bytes()));
        let snaps = parse_snapshots(&envelope)?;
        all_snaps = Some(snaps.clone());
        let picked = match step_req {
            Some(k) => snaps
                .iter()
                .find(|x| x.step == k)
                .ok_or_else(|| {
                    format!(
                        "快照 k 不存在:请求 --step {k},可用快照 {}..{}(spec §5:不猜)",
                        snaps[0].step,
                        snaps.last().unwrap().step
                    )
                })?,
            None => snaps.last().unwrap(),
        };
        snapshot = Some(Snapshot {
            step: picked.step,
            time_s: picked.time_s,
            quantities: picked.quantities.clone(),
        });
    }

    // 解析链 + 姿态 + 旋钮 ⇒ 装配件清单
    let mut parts: Vec<AssemblyPart> = Vec::new();
    let mut uncovered: Vec<String> = Vec::new();
    let mut app_root = space_path.parent().and_then(|x| x.parent()).map(|x| x.to_path_buf());
    if app_root.is_none() {
        app_root = Some(PathBuf::from("."));
    }
    let env_members = &members;
    let mut envelope_count = 0usize;

    // ---- 挂接树(spec §8):装载期校验(单亲唯一/环/根唯一/父存在)----
    // 声明树 = 带 geometry.placement 的成员;求值 placement(x) = placement(parent) ∘ Rigid[frame,offset]
    let mut tree_edges: std::collections::BTreeMap<String, (String, Option<String>, [f64; 3])> =
        std::collections::BTreeMap::new(); // child -> (parent, frame, offset_mm)
    // ★ 树边从**挂接声明表**建(几何有无都算)⇒ ⇒ 没有几何的坐标系成员
    //   (例如人手参照体 wearer_hand)也能当父件 ⇒ ⇒ 戴在它下面的件随它动。
    for (id, decl) in &placements {
        if let Some(p) = &decl.parent {
            if !all_ids.contains(p) {
                return Err(format!(
                    "挂接树装载失败:{} 的 parent {} 不存在(装载期校验,spec §8)",
                    id, p
                ));
            }
            tree_edges.insert(
                id.clone(),
                (p.clone(), decl.frame.clone(), decl.offset_mm.unwrap_or([0.0; 3])),
            );
        }
    }
    if !tree_edges.is_empty() {
        // 单亲唯一:一个 child 只能有一个 placement 属性 ⇒ 结构上保证;校验 parent 不是自环
        for (child, (parent, _, _)) in &tree_edges {
            if child == parent {
                return Err(format!("挂接树装载失败:自环 {child} → {parent}"));
            }
        }
        // 环检测(DFS)
        fn visit(
            node: &str,
            edges: &std::collections::BTreeMap<String, (String, Option<String>, [f64; 3])>,
            seen: &mut std::collections::BTreeMap<String, bool>,
            stack: &mut Vec<String>,
            path: &mut Vec<String>,
        ) -> Result<(), String> {
            match seen.get(node) {
                Some(true) => return Ok(()),
                Some(false) => {
                    path.push(node.to_string());
                    return Err(format!(
                        "挂接树装载失败:挂接环 {}",
                        path.join(" → ")
                    ));
                }
                None => {}
            }
            seen.insert(node.to_string(), false);
            stack.push(node.to_string());
            if let Some((parent, _, _)) = edges.get(node) {
                path.push(node.to_string());
                visit(parent, edges, seen, stack, path)?;
                path.pop();
            }
            seen.insert(node.to_string(), true);
            stack.pop();
            Ok(())
        }
        let mut seen = std::collections::BTreeMap::new();
        for child in tree_edges.keys() {
            let mut stack = Vec::new();
            let mut path = Vec::new();
            visit(child, &tree_edges, &mut seen, &mut stack, &mut path)?;
        }
        // 根唯一:树内所有链最终**退出到同一个非树成员**(该成员即根,绝对位)
        let mut exits: std::collections::BTreeSet<&str> = std::collections::BTreeSet::new();
        for (_c, (parent, _, _)) in &tree_edges {
            if !tree_edges.contains_key(parent) {
                exits.insert(parent.as_str());
            }
        }
        if exits.len() > 1 {
            return Err(format!(
                "挂接树装载失败:多根(根唯一性,spec §8):{:?}",
                exits
            ));
        }
        if exits.is_empty() {
            return Err("挂接树装载失败:无根(全环)".to_string());
        }
    }

    let mut world_centers: std::collections::BTreeMap<String, ([f64; 3], f64, String)> =
        std::collections::BTreeMap::new();
    if !tree_edges.is_empty() {
        // 递归求值(spec §8):placement(x) = placement(parent) ∘ Rigid[frame,offset]
        //   world_center(x) = world_center(parent) + R_parent(axis, 累计角) · offset(x)
        //   累计角 = 父累计角 + 本级关节量(placement.read;Run@k)
        fn solve(
            id: &str,
            edges: &std::collections::BTreeMap<String, (String, Option<String>, [f64; 3])>,
            layout: &std::collections::HashMap<String, [f64; 3]>,
            members: &[MemberMesh],
            placements: &std::collections::BTreeMap<String, PlacementDecl>,
            snapshot: &Option<Snapshot>,
            depth: usize,
        ) -> Result<([f64; 3], f64, String), String> {
            if depth > 256 {
                return Err("挂接树深度超限(可能存在环)".to_string());
            }
            // 根(不在树内)⇒ 绝对位:布局/定义 pose;不需要成员几何
            if !edges.contains_key(id) {
                let base = layout
                    .get(id)
                    .copied()
                    .or_else(|| members.iter().find(|x| x.id == id).map(|x| x.pose_mm))
                    .unwrap_or([0.0; 3]);
                return Ok((base, 0.0, "z".to_string()));
            }
            // ★ 挂接树里的节点**可以没有几何**(例如人手参照体 wearer_hand:
            //   它的 17 件在 visual-map 里,不是一个可投影的体)⇒ ⇒ 它只当**坐标系**
            //   (提供位置与累计角)⇒ ⇒ 戴在它下面的件随它动。
            let decl = placements
                .get(id)
                .cloned()
                .ok_or_else(|| format!("挂接树:{id} 不是空间里的成员"))?;
            let (read_bind, op_bind) = (decl.read, decl.op);
            // ★ 操作有两类:**rotate-***(关节角,度)与 **translate-***(关节位移,米)
            //   ⇒ translate 类**不产生累计角**,只把本级 offset 沿指定轴平移(米⇒毫米)。
            //   (此前 translate-* 会回落成绕 z 旋转 ⇒ 轴的平移在 CAD 里不生效 ⇒ 已修)
            let (_jr, joint_val, joint_axis) = match (&read_bind, &op_bind, snapshot) {
                (Some(read), Some(op), Some(snap)) => match resolve_binding(read, snap) {
                    Some(v) => {
                        let axis = op
                            .strip_prefix("rotate-")
                            .or_else(|| op.strip_prefix("translate-"))
                            .unwrap_or("z")
                            .to_string();
                        (true, v, axis)
                    }
                    None => (false, 0.0, "z".to_string()),
                },
                _ => (false, 0.0, "z".to_string()),
            };
            let op_kind = op_bind
                .as_deref()
                .map(|o| {
                    if o.starts_with("translate-") {
                        1
                    } else if o.starts_with("rotate-") {
                        0
                    } else {
                        -1
                    }
                })
                .unwrap_or(0);
            let joint_deg = if op_kind == 1 { 0.0 } else { joint_val };
            let translate_mm = if op_kind == 1 { joint_val * 1000.0 } else { 0.0 };
            if let Some((parent, _frame, offset)) = edges.get(id) {
                let (pc, prot, prot_axis) =
                    solve(parent, edges, layout, members, placements, &snapshot, depth + 1)?;
                // 父累计旋转作用于本级的 offset 向量(绕父中心,父的转轴)
                let rad = prot * std::f64::consts::PI / 180.0;
                let (s, c) = (rad.sin(), rad.cos());
                // ★ 本级平移量(translate-*)先加到 offset 上,再一起被父旋转带走
                let mut off: [f64; 3] = *offset;
                match joint_axis.as_str() {
                    "x" => off[0] += translate_mm,
                    "y" => off[1] += translate_mm,
                    "z" => off[2] += translate_mm,
                    _ => {}
                }
                let rotated = match prot_axis.as_str() {
                    "x" => [off[0], off[1] * c - off[2] * s, off[1] * s + off[2] * c],
                    "y" => [off[0] * c + off[2] * s, off[1], -off[0] * s + off[2] * c],
                    _ => [off[0] * c - off[1] * s, off[0] * s + off[1] * c, off[2]],
                };
                let world = [pc[0] + rotated[0], pc[1] + rotated[1], pc[2] + rotated[2]];
                Ok((world, prot + joint_deg, joint_axis))
            } else {
                let mut base: [f64; 3] = layout
                    .get(id)
                    .copied()
                    .or_else(|| members.iter().find(|x| x.id == id).map(|x| x.pose_mm))
                    .unwrap_or([0.0; 3]);
                match joint_axis.as_str() {
                    "x" => base[0] += translate_mm,
                    "y" => base[1] += translate_mm,
                    "z" => base[2] += translate_mm,
                    _ => {}
                }
                Ok((base, joint_deg, joint_axis))
            }
        }
        // ★ 求值覆盖**所有**挂接树节点(含没有几何的坐标系成员,例如人手参照体)
        for id in tree_edges.keys() {
            let (wc, rot, ax) =
                solve(id, &tree_edges, &layout, env_members, &placements, &snapshot, 0)
                    .map_err(|e| format!("{e}"))?;
            world_centers.insert(id.clone(), (wc, rot, ax));
        }
        // ★ **多姿态**(动态 CAD):按抽样帧重算位姿 ⇒ 每帧一份**位姿表**
        //   ⇒ 上层(tools/validate/step_assembly.py)可逐份出 STEP,或合成一个动画文档。
        //   ★ 位姿只依赖快照 ⇒ 与几何/装配树无关 ⇒ 复用同一棵树,不重算几何。
        if let (Some(dir), Some(snaps)) = (poses_out.as_ref(), all_snaps.as_ref()) {
            if pose_count > 1 && !snaps.is_empty() {
                std::fs::create_dir_all(dir).map_err(|e| format!("{}:建不了目录:{e}", dir.display()))?;
                let stride = pose_stride.max(1);
                let take = pose_count.min(snaps.len());
                let max_idx = snaps.len() - 1;
                let mut picked_idx: Vec<usize> = Vec::new();
                for i in 0..take {
                    // ★ **下标必须钳位**：`take` 只限了**个数**，`i * stride` 的**下标**没限
                    //   ⇒ 位姿数 × 步幅 > 可用帧数时会**越界 panic**(2026-12-13 实测：
                    //   6 姿态 × 8000 步幅 = 32000 > 29999 ⇒ 崩)。
                    //   ⇒ 钳到末帧(末帧本来就要留)⇒ 越界时退化成"多帧落在末帧"而不是崩。
                    let idx = (i * stride).min(max_idx);
                    if picked_idx.last().copied() != Some(idx) {
                        picked_idx.push(idx);
                    }
                }
                if picked_idx.last().copied().unwrap_or(0) != max_idx {
                    picked_idx.push(max_idx); // 末帧必留
                }
                for (k, idx) in picked_idx.iter().enumerate() {
                    let snap = &snaps[*idx];
                    let mut centers = std::collections::BTreeMap::new();
                    for id in tree_edges.keys() {
                        let (wc, rot, ax) =
                            solve(id, &tree_edges, &layout, env_members, &placements, &Some(snap.clone()), 0)
                                .map_err(|e| format!("{e}"))?;
                        centers.insert(id.clone(), (wc, rot, ax));
                    }
                    let mut rows = Vec::new();
                    for (id, (wc, rot, ax)) in &centers {
                        let mut row = Json::obj();
                        row.set("member_id", Json::from_str(id));
                        row.set("world_center_mm", Json::arr(wc.iter().map(|v| Json::from_f64(*v)).collect()));
                        row.set("accumulated_rot_deg", Json::from_f64(*rot));
                        row.set("joint_axis", Json::from_str(ax));
                        rows.push(row);
                    }
                    let mut out = Json::obj();
                    out.set("schema", Json::from_str("simspace-pose-set/1.0"));
                    out.set("pose_index", Json::from_i64(k as i64));
                    out.set("step", Json::from_i64(snap.step));
                    out.set("time_s", Json::from_f64(snap.time_s));
                    out.set("rows", Json::Arr(rows));
                    let path = dir.join(format!("pose_{:05}.json", k));
                    std::fs::write(&path, json::to_string_pretty(&out))
                        .map_err(|e| format!("{}:写不了:{e}", path.display()))?;
                }
                eprintln!("  多姿态:写了 {} 份位姿表 ⇒ {}", picked_idx.len(), dir.display());
            }
        }
    }
    for m in env_members {
        // 基准位:挂接树成员 = 复合 world center;其余 = visual-map 布局/空间 pose
        let mut eff: MemberMesh = m.clone();
        if let Some((wc, _, _)) = world_centers.get(m.id.as_str()) {
            eff.pose_mm = *wc;
        } else if let Some(off) = layout.get(m.id.as_str()) {
            eff.pose_mm = *off;
        }
        let m = &eff;
        // 旋钮
        if !onlys.is_empty() && !onlys.contains(&m.id) {
            continue;
        }
        if hides.contains(&m.id) {
            parts.push(AssemblyPart {
                member_id: m.id.clone(),
                mesh: Mesh { vertices: vec![], tris: vec![] },
                geometry_source: String::new(),
                position_source: String::new(),
                orientation_applied: false,
                hidden: true,
                triangles: 0,
                vertices: 0,
                tree_json: None,
            });
            continue;
        }
        // 几何解析链(spec §3)
        let (mut mesh, geometry_source, asset_sha) = match (m.mapping.as_str(), &m.asset) {
            ("asset-stl", Some(asset)) => {
                let path = app_root.as_ref().unwrap().join(asset);
                let (mut amesh, sha) = load_asset_stl(&path)?;
                // 资产是**局部几何**(中心=0)⇒ 平移到成员基准位(树成员=复合 world center;其余=布局/pose)
                for v in amesh.vertices.iter_mut() {
                    v.x += m.pose_mm[0];
                    v.y += m.pose_mm[1];
                    v.z += m.pose_mm[2];
                }
                (amesh, format!("asset({asset}; sha256={sha})"), sha)
            }
            // ★ P8-A:资产层(mesh.json)——**与渲染同源的几何**(渲染读同一份 assets/meshes/*)
            ("asset-mesh", _) => {
                let mp = m.asset_mesh_path.as_deref().unwrap_or("");
                if mp.is_empty() {
                    return Err(format!("{}:mapping=asset-mesh 但没有 geometry.asset_mesh 路径", m.id));
                }
                let path = app_root.as_ref().unwrap().join(mp);
                let text = fs::read_to_string(&path)
                    .map_err(|e| format!("{}:asset-mesh {} 读不到:{e}", m.id, path.display()))?;
                let sha = sha256_hex(text.as_bytes());
                // 清单核对:资产清单里必须登记该文件的 sha256(出处 + license 的载体)
                let manifest_path = app_root.as_ref().unwrap().join("assets/manifest.json");
                if let Ok(manifest_text) = fs::read_to_string(&manifest_path) {
                    if !manifest_text.contains(&sha) {
                        return Err(format!(
                            "{}:mesh.json SHA-256 不匹配(实际 {sha} 不在 assets/manifest.json 中;资产可能已被改动)",
                            m.id
                        ));
                    }
                }
                let meshj = simspace_kernel::json::parse(&text)
                    .map_err(|e| format!("{}:mesh.json 解析失败:{e}", m.id))?;
                let raw_verts = meshj
                    .get("vertices")
                    .and_then(|v| v.as_arr())
                    .ok_or_else(|| format!("{}:mesh.json 缺 vertices", m.id))?;
                let mut verts = Vec::with_capacity(raw_verts.len());
                for rv in raw_verts {
                    let arr = rv.as_arr().ok_or("vertex 不是数组")?;
                    let x = arr.first().and_then(|v| v.as_f64()).unwrap_or(0.0) * 1000.0;
                    let y = arr.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0) * 1000.0;
                    let z = arr.get(2).and_then(|v| v.as_f64()).unwrap_or(0.0) * 1000.0;
                    verts.push(Vec3 { x, y, z });
                }
                let raw_tris = meshj
                    .get("triangles")
                    .and_then(|v| v.as_arr())
                    .ok_or_else(|| format!("{}:mesh.json 缺 triangles", m.id))?;
                let mut tris = Vec::with_capacity(raw_tris.len());
                for rt in raw_tris {
                    let arr = rt.as_arr().ok_or("triangle 不是数组")?;
                    let a = arr.first().and_then(|v| v.as_i64()).unwrap_or(0) as usize;
                    let b = arr.get(1).and_then(|v| v.as_i64()).unwrap_or(0) as usize;
                    let c = arr.get(2).and_then(|v| v.as_i64()).unwrap_or(0) as usize;
                    if a < verts.len() && b < verts.len() && c < verts.len() {
                        tris.push([a, b, c]);
                    }
                }
                // 资产是**局部几何**(中心=0)⇒ 平移到成员基准位(与 asset-stl 同口径)
                for v in verts.iter_mut() {
                    v.x += m.pose_mm[0];
                    v.y += m.pose_mm[1];
                    v.z += m.pose_mm[2];
                }
                (
                    Mesh { vertices: verts, tris },
                    format!("asset-mesh({mp}; sha256={sha})"),
                    sha,
                )
            }
            ("extrude-dxf", Some(asset)) => {
                let path = app_root.as_ref().unwrap().join(asset);
                let loop_pts = parse_dxf_loop(&path)?;
                (
                    extrude_loop(&loop_pts, m.pose_mm[0], m.pose_mm[1], m.pose_mm[2], m.size_mm[2]),
                    format!("dxf-extrude({asset}; 轮廓 {} 点; 与 tools/dxf-export 同源)", loop_pts.len()),
                    String::new(),
                )
            }
            ("csg", _) => {
                // P6-L1:CSG 表达式树(SDF 原语/布尔)→ geo-kernel 求值 → 等值面网格(局部系,mm)
                //   → 平移到成员基准位;--resolution 是观测旋钮(分辨率换精度,判定链不受影响)
                let node = m.csg_node.clone().ok_or_else(|| {
                    format!("{}:geometry.mapping=csg 但没有 geometry.csg 表达式树", m.id)
                })?;
                let node_text = json::to_string(&node);
                // 解析根候选:app 根及其上级(支持 artifacts/… 仓库根相对路径)
                let mut sdf: Option<Sdf> = None;
                let mut parsed = false;
                let mut root_err = String::new();
                let mut cand = app_root.clone().unwrap_or_default();
                for _ in 0..4 {
                    match parse_csg_at(&node, m.member_attrs.as_ref(), &cand) {
                        Ok(sd) => {
                            sdf = Some(sd);
                            parsed = true;
                            break;
                        }
                        Err(e) => {
                            root_err = e;
                            cand = match cand.parent() {
                                Some(pp) => pp.to_path_buf(),
                                None => break,
                            };
                        }
                    }
                }
                let sdf = sdf.ok_or_else(|| format!("{}:CSG 表达式不合法:{root_err}", m.id))?;
                let cmesh = polygonize(&sdf, resolution).map_err(|e| format!("{}:{e}", m.id))?;
                // geo-kernel 网格(局部系,mm)→ 平移到成员基准位 → 本 crate 的 Mesh 类型
                let mesh = Mesh {
                    vertices: cmesh
                        .vertices
                        .iter()
                        .map(|v| Vec3 {
                            x: v[0] + m.pose_mm[0],
                            y: v[1] + m.pose_mm[1],
                            z: v[2] + m.pose_mm[2],
                        })
                        .collect(),
                    tris: cmesh.tris.clone(),
                };
                (
                    mesh,
                    format!(
                        "csg{}(geo-kernel SDF;resolution={resolution};Σ参数引用带量纲属性{})",
                        if node_text.contains("\"extrude\"") { "-extrude" } else { "" },
                        if node_text.contains("\"extrude\"") { ";extrude 喂 G2 真齿廓 CSV" } else { "" }
                    ),
                    String::new(),
                )
            }
            ("composite", _) => {
                uncovered.push(format!(
                    "{}:mapping=composite(子装配族已实现声明接口,但 visual-map 未声明装配分组 ⇒ 无子成员可递归;归并按单体处理)",
                    m.id
                ));
                (
                    m.mesh.clone(),
                    format!("envelope({} 包络;composite 无分组声明)", m.shape),
                    String::new(),
                )
            }
            ("cylinder", _) => (
                cylinder_mesh(m.pose_mm[0], m.pose_mm[1], m.pose_mm[2], m.size_mm[0], m.size_mm[2]),
                "envelope(24 棱柱)".to_string(),
                String::new(),
            ),
            _ => (
                box_mesh(m.pose_mm[0], m.pose_mm[1], m.pose_mm[2], m.size_mm[0], m.size_mm[1], m.size_mm[2]),
                "envelope(box)".to_string(),
                String::new(),
            ),
        };
        if geometry_source.starts_with("envelope") {
            envelope_count += 1;
        }
        // 位姿:挂接树成员 = 复合求值(world center + 累计旋转;父位姿来自 Run@k)
        //       非树成员:Run 快照有 pos_act@member ⇒ 实际量;否则定义 pose/布局(显式标记,不冒充)
        let is_tree = world_centers.contains_key(&m.id);
        let mut position_source = if is_tree {
            let (wc, rot, ax) = world_centers.get(&m.id).unwrap();
            let pinfo = m
                .tree_parent
                .as_deref()
                .map(|p| format!("parent={p}"))
                .unwrap_or_default();
            format!(
                "tree-composition(placement ∘ Rigid;{pinfo};offset={:?} mm ⇒ world {:?} mm · 累计旋转 {rot:.2}°/{ax})",
                m.tree_offset_mm, wc
            )
        } else {
            match &snapshot {
                Some(snap) => format!("definition-pose(step {};该成员无 pos_act 量;spec §2 显式回退)", snap.step),
                None => "definition-pose(未给 --envelope;spec §2 显式回退)".to_string(),
            }
        };
        if let Some(snap) = &snapshot {
            if let Some(act) = snap
                .quantities
                .get(&snapshot_key(&m.id, "pos_act"))
                .or_else(|| snap.quantities.get(&snapshot_key(&m.id, "pos_act_x")))
            {
                // pos_act 是**沿轴标量**(框架量表的成员量):按绑定的平移轴平移;无绑定轴 ⇒ x
                let axis = m
                    .placement_op
                    .as_deref()
                    .and_then(|o| o.strip_prefix("translate-"))
                    .unwrap_or("x");
                let cur = match axis {
                    "y" => m.pose_mm[1],
                    "z" => m.pose_mm[2],
                    _ => m.pose_mm[0],
                };
                let delta = (act * 1000.0) - cur;
                let (dx, dy, dz) = match axis {
                    "y" => (0.0, delta, 0.0),
                    "z" => (0.0, 0.0, delta),
                    _ => (delta, 0.0, 0.0),
                };
                for v in mesh.vertices.iter_mut() {
                    v.x += dx;
                    v.y += dy;
                    v.z += dz;
                }
                position_source = format!(
                    "run-snapshot(step {} · pos_act@{} = {act} m ⇒ 位移 {delta:.3} mm)",
                    snapshot.as_ref().unwrap().step,
                    m.id
                );
            }
        }
        // 挂接树成员:父累计旋转作用于本体几何(绕自身中心;spec §8 保距复合)
        let mut tree_row: Option<Json> = None;
        if is_tree {
            let (wc, rot, ax) = world_centers.get(&m.id).unwrap();
            if *rot != 0.0 {
                rotate_mesh(&mut mesh, ax, *rot, m.pose_mm[0], m.pose_mm[1], m.pose_mm[2]);
            }
            position_source = format!(
                "{position_source} · tree rotate-{ax}({rot:.2}° 累计)"
            );
            let mut trow = Json::obj();
            trow.set("parent", Json::from_str(m.tree_parent.as_deref().unwrap_or("")));
            trow.set("frame", Json::from_str(m.tree_frame.as_deref().unwrap_or("(未声明)")));
            trow.set(
                "offset_mm",
                Json::arr(vec![f(m.tree_offset_mm.unwrap()[0]), f(m.tree_offset_mm.unwrap()[1]), f(m.tree_offset_mm.unwrap()[2])]),
            );
            trow.set("world_center_mm", Json::arr(vec![f(wc[0]), f(wc[1]), f(wc[2])]));
            trow.set("accumulated_rotation_deg", f(*rot));
            trow.set("rotation_axis", Json::from_str(ax));
            tree_row = Some(trow);
        }
        // 姿态:placement 绑定读 Run 快照量(spec §2;未声明/量缺失 ⇒ 轴对齐 + orientation_applied=false)
        let mut orientation_applied = false;
        if let (Some(read), Some(op)) = (&m.placement_read, &m.placement_op) {
            let _tree_skip = is_tree; // 树成员的本级关节量已在累计旋转里应用
            let axis = op
                .strip_prefix("rotate-")
                .or_else(|| op.strip_prefix("translate-"))
                .unwrap_or("z");
            let is_rotate = op.starts_with("rotate-");
            let is_translate = op.starts_with("translate-");
            match &snapshot {
                Some(snap) => match resolve_binding(read, snap) {
                    Some(val) => {
                        if is_rotate {
                            rotate_mesh(&mut mesh, axis, val, m.pose_mm[0], m.pose_mm[1], m.pose_mm[2]);
                            orientation_applied = true;
                            position_source = format!(
                                "{position_source} · placement {read} = {val} ⇒ rotate-{axis}({val:.2}°)"
                            );
                        } else if is_translate {
                            // 语义:**沿轴绝对设置**(pos_act 是实际位置量,不是增量):成员中心 → val(m ⇒ mm)
                            let cur = match axis {
                                "y" => m.pose_mm[1],
                                "z" => m.pose_mm[2],
                                _ => m.pose_mm[0],
                            };
                            let delta = val * 1000.0 - cur;
                            let (dx, dy, dz) = match axis {
                                "y" => (0.0, delta, 0.0),
                                "z" => (0.0, 0.0, delta),
                                _ => (delta, 0.0, 0.0),
                            };
                            for v in mesh.vertices.iter_mut() {
                                v.x += dx;
                                v.y += dy;
                                v.z += dz;
                            }
                            position_source = format!(
                                "{position_source} · placement {read} = {val} ⇒ translate-{axis}(中心 → {val:.4} m,位移 {delta:.3} mm)"
                            );
                        }
                    }
                    None => {
                        uncovered.push(format!(
                            "{}:placement 绑定 {read} 在快照 k 里没有值 ⇒ 轴对齐(orientation_applied=false;spec §5)",
                            m.id
                        ));
                    }
                },
                None => {
                    uncovered.push(format!(
                        "{}:placement 绑定 {read} 但未给 --envelope ⇒ 轴对齐(orientation_applied=false)",
                        m.id
                    ));
                }
            }
        }
        parts.push(AssemblyPart {
            member_id: m.id.clone(),
            mesh,
            geometry_source,
            position_source,
            orientation_applied,
            hidden: false,
            triangles: 0,
            vertices: 0,
            tree_json: tree_row,
        });
    }
    for part in parts.iter_mut() {
        part.triangles = part.mesh.tris.len();
        part.vertices = part.mesh.vertices.len();
    }
    // ---- N7 v2 配合对账(布尔求交体积量化;spec §9 L2)----
    // 每成员构造 SDF(局部系:envelope=精确原语;csg=表达式树;asset-stl=最近三角形+内外;其余=包络盒)
    // 求交体积 = 在两件包围域交集内采样 |max(sdfA_local, sdfB_local)|<0 的格点 × cell 体积
    // PASS:体积 ≤ tol³(声明线性公差的量纲化);FAIL:量化 mm³ 进 uncovered(裁决权归运行层)
    fn world_bbox_of(sdf: &Sdf, center: [f64; 3]) -> [f64; 6] {
        let (lo, hi) = sdf.domain();
        [
            lo[0] + center[0], lo[1] + center[1], lo[2] + center[2],
            hi[0] + center[0], hi[1] + center[1], hi[2] + center[2],
        ]
    }
    let mut fits_reconciliation: Vec<Json> = Vec::new();
    if !fits.is_empty() && assembly_dir.is_some() {
        let mk_sdf = |m: &MemberMesh| -> Result<Sdf, String> {
            match (m.mapping.as_str(), &m.asset) {
                ("csg", _) => {
                    let node = m.csg_node.clone().ok_or_else(|| {
                        format!("{}:csg 成员缺 geometry.csg", m.id)
                    })?;
                    let mut sdf: Option<Sdf> = None;
                    let mut parsed = false;
                    let mut last_err = String::new();
                    let mut cand = app_root.clone().unwrap_or_default();
                    for _ in 0..4 {
                        match parse_csg_at(&node, m.member_attrs.as_ref(), &cand) {
                            Ok(sd) => {
                                sdf = Some(sd);
                                parsed = true;
                                break;
                            }
                            Err(e) => {
                                last_err = e;
                                cand = match cand.parent() {
                                    Some(pp) => pp.to_path_buf(),
                                    None => break,
                                };
                            }
                        }
                    }
                    if !parsed {
                        return Err(format!("{}:{last_err}", m.id));
                    }
                    Ok(sdf.unwrap())
                }
                ("asset-stl", Some(asset)) => {
                    let path = app_root.as_ref().unwrap().join(asset);
                    let bytes = fs::read(&path)
                        .map_err(|e| format!("{}:读不到:{e}", path.display()))?;
                    if bytes.len() < 84 {
                        return Err(format!("{}:不是二进制 STL", path.display()));
                    }
                    let n = u32::from_le_bytes([bytes[80], bytes[81], bytes[82], bytes[83]]) as usize;
                    let mut tris = Vec::with_capacity(n);
                    let mut off = 84usize;
                    for _ in 0..n {
                        off += 12;
                        let mut t = [[0.0; 3]; 3];
                        for v in 0..3usize {
                            for k in 0..3 {
                                let st = off + v * 12 + k * 4;
                                t[v][k] =
                                    f32::from_le_bytes(bytes[st..st + 4].try_into().unwrap()) as f64;
                            }
                        }
                        tris.push(t);
                        off += 36 + 2;
                    }
                    Ok(Sdf::AssetMesh { tris, label: asset.clone() })
                }
                ("cylinder", _) => Ok(Sdf::Cylinder {
                    center: [0.0; 3],
                    radius: m.size_mm[0] / 2.0,
                    half_height: m.size_mm[2] / 2.0,
                }),
                _ => Ok(Sdf::Box { center: [0.0; 3], half: [m.size_mm[0] / 2.0, m.size_mm[1] / 2.0, m.size_mm[2] / 2.0] }),
            }
        };
        let sdf_of = |mid: &str,
                      parts: &[AssemblyPart],
                      members: &[MemberMesh],
                      mk: &dyn Fn(&MemberMesh) -> Result<Sdf, String>|
         -> Result<(Sdf, [f64; 3]), String> {
            let part = parts.iter().find(|p| p.member_id == mid && !p.hidden);
            let m = members.iter().find(|x| x.id == mid);
            let (sdf, center) = match (part, m) {
                (Some(p), Some(mm)) => {
                    let c = if p.mesh.vertices.is_empty() {
                        mm.pose_mm
                    } else {
                        let mut lo = [f64::INFINITY; 3];
                        let mut hi = [f64::NEG_INFINITY; 3];
                        for v in &p.mesh.vertices {
                            lo[0] = lo[0].min(v.x); lo[1] = lo[1].min(v.y); lo[2] = lo[2].min(v.z);
                            hi[0] = hi[0].max(v.x); hi[1] = hi[1].max(v.y); hi[2] = hi[2].max(v.z);
                        }
                        [
                            (lo[0] + hi[0]) / 2.0,
                            (lo[1] + hi[1]) / 2.0,
                            (lo[2] + hi[2]) / 2.0,
                        ]
                    };
                    (mk(mm)?, c)
                }
                _ => return Err(format!("配合成员 {mid} 不在装配里或被隐藏")),
            };
            Ok((sdf, center))
        };
        for fit in &fits {
            let fa = fit.get("a").and_then(|v| v.as_str()).unwrap_or("");
            let fb = fit.get("b").and_then(|v| v.as_str()).unwrap_or("");
            let ftype = fit.get("type").and_then(|v| v.as_str()).unwrap_or("");
            let tol = fit.get("tolerance_mm").and_then(|v| v.as_f64()).unwrap_or(1.0);
            let mut row = Json::obj();
            row.set("type", Json::from_str(ftype));
            row.set("a", Json::from_str(fa));
            row.set("b", Json::from_str(fb));
            row.set("tolerance_mm", f(tol));
            let built = (|| -> Result<(Sdf, Sdf, [f64; 3], [f64; 3]), String> {
                let (sa, ca) = sdf_of(fa, &parts, env_members, &mk_sdf)?;
                let (sb, cb) = sdf_of(fb, &parts, env_members, &mk_sdf)?;
                Ok((sa, sb, ca, cb))
            })();
            match built {
                Err(e) => {
                    row.set("status", Json::from_str("SKIP"));
                    row.set("detail", Json::from_str(&e));
                    fits_reconciliation.push(row);
                    continue;
                }
                Ok((sa, sb, ca, cb)) => {
                    // 求交域 = 两件世界包围盒交集;采样密度按最短轴 ≥24
                    let ba = world_bbox_of(&sa, ca);
                    let bb = world_bbox_of(&sb, cb);
                    let ilo = [
                        ba[0].max(bb[0]),
                        ba[1].max(bb[1]),
                        ba[2].max(bb[2]),
                    ];
                    let ihi = [
                        ba[3].min(bb[3]),
                        ba[4].min(bb[4]),
                        ba[5].min(bb[5]),
                    ];
                    let empty = ihi[0] < ilo[0] || ihi[1] < ilo[1] || ihi[2] < ilo[2];
                    let mut vol = 0.0;
                    if !empty {
                        let ext = [
                            (ihi[0] - ilo[0]).max(1e-9),
                            (ihi[1] - ilo[1]).max(1e-9),
                            (ihi[2] - ilo[2]).max(1e-9),
                        ];
                        let mx = ext[0].max(ext[1]).max(ext[2]);
                        let r = 24u32;
                        let n0 = ((ext[0] / mx) * r as f64).round().max(1.0) as usize;
                        let n1 = ((ext[1] / mx) * r as f64).round().max(1.0) as usize;
                        let n2 = ((ext[2] / mx) * r as f64).round().max(1.0) as usize;
                        let cv = [
                            ext[0] / n0 as f64,
                            ext[1] / n1 as f64,
                            ext[2] / n2 as f64,
                        ];
                        let mut inside_cnt = 0u64;
                        for kz in 0..n2 {
                            for ky in 0..n1 {
                                for kx in 0..n0 {
                                    let pw = [
                                        ilo[0] + (kx as f64 + 0.5) * cv[0],
                                        ilo[1] + (ky as f64 + 0.5) * cv[1],
                                        ilo[2] + (kz as f64 + 0.5) * cv[2],
                                    ];
                                    let la = [pw[0] - ca[0], pw[1] - ca[1], pw[2] - ca[2]];
                                    let lb = [pw[0] - cb[0], pw[1] - cb[1], pw[2] - cb[2]];
                                    if sa.eval(la).max(sb.eval(lb)) < 0.0 {
                                        inside_cnt += 1;
                                    }
                                }
                            }
                        }
                        vol = inside_cnt as f64 * cv[0] * cv[1] * cv[2];
                    }
                    let allowed = tol * tol * tol;
                    let status = if vol <= allowed { "PASS" } else { "FAIL" };
                    row.set("intersection_volume_mm3", f(vol));
                    row.set("allowed_volume_mm3", f(allowed));
                    row.set("status", Json::from_str(status));
                    row.set(
                        "rule",
                        Json::from_str("布尔求交体积(两成员 SDF 在求交域采样)≤ tol³ mm³ ⇒ PASS;否则 FAIL + uncovered(量化;干涉裁决权归运行层)"),
                    );
                    if status == "FAIL" {
                        uncovered.push(format!(
                            "N7-v2 配合 {ftype} {fa}/{fb}:求交体积 {vol:.3} mm³ > 容差体量 {allowed:.3} mm³(盒近似包络的真实重叠;干涉裁决归运行层)"
                        ));
                    }
                    fits_reconciliation.push(row);
                }
            }
        }
        // 旧的有界性对账(逐边 bbox)保留为 N7-legacy 参考:此处不再重复;uncovered 由 v2 承担
    }

    // ---- N7 配合一致性对账(spec §4:有声明才对账;只对账位姿有界性,干涉裁决归运行层)----
    if !fits.is_empty() && assembly_dir.is_some() {
        let bbox_of = |p: &AssemblyPart| -> Option<[f64; 6]> {
            if p.hidden || p.mesh.vertices.is_empty() {
                return None;
            }
            let mut lo = [f64::INFINITY; 3];
            let mut hi = [f64::NEG_INFINITY; 3];
            for v in &p.mesh.vertices {
                lo[0] = lo[0].min(v.x); lo[1] = lo[1].min(v.y); lo[2] = lo[2].min(v.z);
                hi[0] = hi[0].max(v.x); hi[1] = hi[1].max(v.y); hi[2] = hi[2].max(v.z);
            }
            Some([lo[0], lo[1], lo[2], hi[0], hi[1], hi[2]])
        };
        for fit in &fits {
            let fa = fit.get("a").and_then(|v| v.as_str()).unwrap_or("");
            let fb = fit.get("b").and_then(|v| v.as_str()).unwrap_or("");
            let ftype = fit.get("type").and_then(|v| v.as_str()).unwrap_or("");
            let tol = fit.get("tolerance_mm").and_then(|v| v.as_f64()).unwrap_or(1.0);
            let pa = parts.iter().find(|p| p.member_id == fa);
            let pb = parts.iter().find(|p| p.member_id == fb);
            let (ba, bbx) = match (pa, pb) {
                (Some(a), Some(b)) => match (bbox_of(a), bbox_of(b)) {
                    (Some(x), Some(y)) => (x, y),
                    _ => continue,
                },
                _ => continue,
            };
            let ok = match ftype {
                "face-contact" => {
                    let xy_ok = ba[0] >= bbx[0] - tol
                        && ba[3] <= bbx[3] + tol
                        && ba[1] >= bbx[1] - tol
                        && ba[4] <= bbx[4] + tol;
                    let z_gap = (ba[2] - bbx[5]).abs().min((bbx[2] - ba[5]).abs());
                    xy_ok && z_gap <= tol
                }
                // shaft-in-bore:轴件包围盒 ⊆ 孔件包围盒 ∪ 装配容差
                _ => (0..3).all(|k| ba[k] >= bbx[k] - tol && ba[k + 3] <= bbx[k + 3] + tol),
            };
            if !ok {
                uncovered.push(format!(
                    "N7 配合 {ftype} {fa}/{fb}:位姿有界性不满足(盒近似口径;干涉的裁决权归运行层判据,本条仅对账不裁决)"
                ));
            }
        }
    }

    // --explode:从装配包围盒中心沿径向平移(观测旋钮,不改语义;组合记出处)
    let mut explode_info = String::new();
    if let Some(dist) = explode {
        if dist != 0.0 && !parts.is_empty() {
            let mut lo = [f64::INFINITY; 3];
            let mut hi = [f64::NEG_INFINITY; 3];
            for p in &parts {
                for v in &p.mesh.vertices {
                    lo[0] = lo[0].min(v.x); lo[1] = lo[1].min(v.y); lo[2] = lo[2].min(v.z);
                    hi[0] = hi[0].max(v.x); hi[1] = hi[1].max(v.y); hi[2] = hi[2].max(v.z);
                }
            }
            let c = [(lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, (lo[2] + hi[2]) / 2.0];
            for p in parts.iter_mut() {
                if p.mesh.vertices.is_empty() {
                    continue;
                }
                let mut ctr = [0.0; 3];
                for v in &p.mesh.vertices {
                    ctr[0] += v.x; ctr[1] += v.y; ctr[2] += v.z;
                }
                for k in 0..3 {
                    ctr[k] /= p.mesh.vertices.len() as f64;
                }
                let mut d = [ctr[0] - c[0], ctr[1] - c[1], ctr[2] - c[2]];
                let n = (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt();
                if n < 1.0e-9 {
                    d = [0.0, 0.0, 1.0];
                } else {
                    d = [d[0] / n, d[1] / n, d[2] / n];
                }
                for v in p.mesh.vertices.iter_mut() {
                    v.x += d[0] * dist;
                    v.y += d[1] * dist;
                    v.z += d[2] * dist;
                }
            }
            explode_info = format!("explode={dist} mm(径向拆解;观测旋钮)");
        }
    }
    let knobs_json = {
        let mut k = Json::obj();
        k.set("hide", Json::arr(hides.iter().map(|x| Json::from_str(x)).collect()));
        k.set("only", Json::arr(onlys.iter().map(|x| Json::from_str(x)).collect()));
        k.set("explode_mm", Json::from_f64(explode.unwrap_or(0.0)));
        k.set("resolution", Json::from_i64(resolution as i64));
        k.set("note", Json::from_str("观测旋钮:不改语义,只改呈现;组合记出处"));
        k
    };

    if let (Some(adir), Some(mp)) = (&assembly_dir, &map_path) {
        let mut arows: Vec<Json> = Vec::new();
        let mut ob = [f64::INFINITY; 3];
        let mut ub = [f64::NEG_INFINITY; 3];
        for (part, (mc, _mcexp)) in parts.iter().zip(members.iter().map(|m| {
            let idx = members.iter().position(|x| x.id == m.id).unwrap();
            (colors[idx], true)
        })) {
            let _ = mc;
            let _ = _mcexp;
        }
        for part in &parts {
            let midx = members.iter().position(|x| x.id == part.member_id).unwrap_or(0);
            let c = colors.get(midx).copied().unwrap_or(([0.55, 0.56, 0.58], false));
            if !part.hidden {
                for v in &part.mesh.vertices {
                    ob[0] = ob[0].min(v.x); ob[1] = ob[1].min(v.y); ob[2] = ob[2].min(v.z);
                    ub[0] = ub[0].max(v.x); ub[1] = ub[1].max(v.y); ub[2] = ub[2].max(v.z);
                }
            }
            let mut row = Json::obj();
            row.set("member_id", Json::from_str(&part.member_id));
            row.set("material", Json::from_str(&format!("mtl_{}", part.member_id)));
            row.set("color_rgb", Json::arr(vec![f(c.0[0]), f(c.0[1]), f(c.0[2])]));
            row.set("color_source", Json::from_str(if c.1 { "visual-map part color" } else { "role default(renderkit ROLE_COLORS 同口径)" }));
            row.set("triangles", Json::from_i64(part.triangles as i64));
            // size/pose(装配基准位口径 = 布局中心(visual-map offset;渲染帧同口径)或空间 pose;
            //   N2/N7 机检用:装配 bbox 并集 / 配合位姿有界性)
            let mm = members.iter().find(|x| x.id == part.member_id);
            if let Some(mm) = mm {
                let center = layout.get(mm.id.as_str()).copied().unwrap_or(mm.pose_mm);
                row.set("size_mm", Json::arr(vec![f(mm.size_mm[0]), f(mm.size_mm[1]), f(mm.size_mm[2])]));
                row.set("pose_mm", Json::arr(vec![f(center[0]), f(center[1]), f(center[2])]));
            }
            row.set("geometry_source", Json::from_str(&part.geometry_source));
            // 解析后实际包围盒(含资产/拉伸/姿态/位移后的最终坐标;N2 机检基准)
            if !part.hidden && !part.mesh.vertices.is_empty() {
                let mut rlo = [f64::INFINITY; 3];
                let mut rhi = [f64::NEG_INFINITY; 3];
                for v in &part.mesh.vertices {
                    rlo[0] = rlo[0].min(v.x); rlo[1] = rlo[1].min(v.y); rlo[2] = rlo[2].min(v.z);
                    rhi[0] = rhi[0].max(v.x); rhi[1] = rhi[1].max(v.y); rhi[2] = rhi[2].max(v.z);
                }
                row.set(
                    "resolved_bbox_mm",
                    Json::arr(vec![f(rlo[0]), f(rlo[1]), f(rlo[2]), f(rhi[0]), f(rhi[1]), f(rhi[2])]),
                );
            }
            if let Some(mm) = members.iter().find(|x| x.id == part.member_id) {
                if let Some(op) = &mm.placement_op {
                    row.set("placement_op", Json::from_str(op));
                }
                if let Some(rd) = &mm.placement_read {
                    row.set("placement_read", Json::from_str(rd));
                }
            }
            if let Some(trow) = &part.tree_json {
                row.set("tree", trow.clone());
            }
            row.set("position_source", Json::from_str(&part.position_source));
            row.set("orientation_applied", Json::from_str(if part.orientation_applied { "true" } else { "false" }));
            row.set("hidden", Json::from_str(if part.hidden { "true" } else { "false" }));
            arows.push(row);
        }
        let mut asec = Json::obj();
        asec.set("note", Json::from_str("整机装配带色模型 = F_assembly(Space 几何资产, Run@step k, visual-map, 旋钮):逐实体绑定解析(asset-stl/extrude-dxf/包络)+ Run 快照位姿/姿态 + 颜色;OBJ+MTL 一等,二进制 PLY(face r/g/b)备份"));
        asec.set("map", Json::from_str(&mp.to_string_lossy()));
        asec.set("map_sha256", Json::from_str(map_sha.as_deref().unwrap_or("(未读)")));
        match (&envelope_path, &envelope_sha) {
            (Some(ep), Some(sha)) => {
                asec.set("envelope", Json::from_str(&ep.to_string_lossy()));
                asec.set("envelope_sha256", Json::from_str(sha));
            }
            _ => {
                asec.set("envelope", Json::from_str("(未给 --envelope ⇒ 位姿=定义 pose,见 uncovered)"));
            }
        }
        match &snapshot {
            Some(snap) => {
                asec.set("step", Json::from_i64(snap.step));
                asec.set("time_s", Json::from_f64(snap.time_s));
            }
            None => {
                asec.set("step", Json::from_str("(无 Run)"));
            }
        }
        asec.set("knobs", knobs_json);
        asec.set("files", Json::arr(vec![
            Json::from_str("assembly.obj"), Json::from_str("assembly.mtl"), Json::from_str("assembly.ply"),
        ]));
        asec.set("bbox_mm", Json::arr(vec![f(ob[0]), f(ob[1]), f(ob[2]), f(ub[0]), f(ub[1]), f(ub[2])]));
        asec.set(
            "bbox_rule",
            Json::from_str("装配包围盒 = Σ 各成员**解析结果**三角形的极值并集(含 Run 快照位移/姿态/旋钮后的最终坐标;机检 N2/N2b 复核)"),
        );
        let total_tris: i64 = parts.iter().map(|p| p.triangles as i64).sum();
        asec.set("triangles_total", Json::from_i64(total_tris));
        let geo_counts: std::collections::BTreeMap<&str, usize> = {
            let mut m0: std::collections::BTreeMap<&str, usize> = std::collections::BTreeMap::new();
            for p in &parts {
                let key = p.geometry_source.split('(').next().unwrap_or("envelope");
                *m0.entry(key).or_insert(0) += 1;
            }
            m0
        };
        let mut geo = Json::obj();
        for (k, v) in &geo_counts {
            geo.set(k, Json::from_i64(*v as i64));
        }
        geo.set("_rule", Json::from_str("geometry_source 计数;envelope 数只能收敛不能扩张(N-geo):基线 = 本仓库首轮 117 全包络"));
        asec.set("geometry_sources", geo);
        asec.set("uncovered", Json::arr(uncovered.iter().map(|x| Json::from_str(x)).collect()));

        // ---- P7-L4b:资产级全装配 STEP(全部成员 solids;解析面+面片化 FACETED_BREP;逐成员颜色)----
        //        csg-tree.json = 装配索引(member_count/solid_count/逐成员 solids 映射)
        if let Some(adir) = &assembly_dir {
            fs::create_dir_all(adir).map_err(|e| format!("{}:建不了目录:{e}", adir.display()))?;
            let mut step_solids: Vec<geo_kernel::SolidOut> = Vec::new();
            let mut index_rows: Vec<Json> = Vec::new();
            let mut n_env = 0usize;
            let mut n_asset = 0usize;
            let mut n_csg = 0usize;
            let mut n_degenerate = 0usize;
            let roots = cand_roots(app_root.clone());
            for part in &parts {
                if part.hidden {
                    continue;
                }
                let mm = match env_members.iter().find(|x| x.id == part.member_id) {
                    Some(x) => x,
                    None => continue,
                };
                let cidx = env_members
                    .iter()
                    .position(|x| x.id == part.member_id)
                    .and_then(|i| colors.get(i).copied())
                    .unwrap_or(([0.55, 0.56, 0.58], false));
                let color = cidx.0;
                let center = part_center(part);
                // ★ M8c 修复:装配 STEP 必须**世界烘焙**(约定见本文件尾部注释与
                //   tools/validate/step_assembly.py 的「世界→局部」回退)。此前资产/兜底
                //   分支写的是局部顶点 ⇒ 整机堆在原点(交付缺陷,用户实测)。
                let (wc, _wr, _wa) = world_centers
                    .get(&part.member_id)
                    .cloned()
                    .unwrap_or((mm.pose_mm, 0.0, "z".to_string()));
                let is_csg = part.geometry_source.starts_with("csg");
                let is_asset = part.geometry_source.starts_with("asset");
                let _ = is_asset;
                // CSG(rot=0):叶子各成一个解析 solid;rot≠0 ⇒ 单面片化 solid 回退
                let mut member_solids: Vec<(String, Vec<[f64; 3]>, Vec<Vec<usize>>, bool, bool)> = Vec::new();
                if is_csg {
                    let (wc, rot, _ax) = world_centers
                        .get(&part.member_id)
                        .cloned()
                        .unwrap_or((mm.pose_mm, 0.0, "z".to_string()));
                    if rot.abs() > 1e-12 {
                        let (v, f) = faceted_from(&part.mesh, center);
                        member_solids.push((
                            part.member_id.clone(),
                            v,
                            f,
                            true,
                            false,
                        ));
                        uncovered.push(format!(
                            "{}:挂接累计旋转 ≠0 ⇒ 单面片化 solid 回退(解析叶子棱柱旋转组合归后续)",
                            part.member_id
                        ));
                    } else {
                        let tree_node = mm
                            .csg_node
                            .clone()
                            .ok_or_else(|| format!("{}:csg 缺树", mm.id))?;
                        let mut leaf_list: Vec<(Json, bool)> = Vec::new();
                        flatten_leaves(&tree_node, false, &mut leaf_list, 0);
                        // ★ **每个叶子各成一个 solid**:CSG 的布尔语义由 csg-tree.json 承担
                        //   (L3 口径:STEP = 叶子交换形态);把多个叶子并进同一个壳会得到
                        //   **非流形壳** ⇒ OCCT 判 BRep 无效(实测 gear-train-A 第 3 个 solid:
                        //   124 面 = 96 侧 + 2 端 + 26 柱面 并成一个壳)。
                        for (li, leaf_pair) in leaf_list.iter().enumerate() {
                            let (lv, lf) = leaf_solid(&leaf_pair.0, mm, &roots)?;
                            let mut all_v: Vec<[f64; 3]> = Vec::with_capacity(lv.len());
                            for vtx in &lv {
                                all_v.push([vtx[0] + wc[0], vtx[1] + wc[1], vtx[2] + wc[2]]);
                            }
                            let mut all_f: Vec<Vec<usize>> = Vec::with_capacity(lf.len());
                            for ring in &lf {
                                // ★ 剔除零面积面(退化侧面/端面)——否则 OCCT 判 BRep 无效;
                                //   剔除数量逐成员登记(诚实,不静默丢)。
                                if ring.len() >= 3 {
                                    let (a, b, c0) =
                                        (all_v[ring[0]], all_v[ring[1]], all_v[ring[2]]);
                                    let ab = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
                                    let ac = [c0[0] - a[0], c0[1] - a[1], c0[2] - a[2]];
                                    let area2 = (ab[1] * ac[2] - ab[2] * ac[1]).abs()
                                        + (ab[2] * ac[0] - ab[0] * ac[2]).abs()
                                        + (ab[0] * ac[1] - ab[1] * ac[0]).abs();
                                    if area2 < 1e-9 {
                                        n_degenerate += 1;
                                        continue;
                                    }
                                }
                                all_f.push(ring.clone());
                            }
                            let leaf_name = if leaf_list.len() > 1 {
                                format!("{}_leaf{li}", part.member_id)
                            } else {
                                part.member_id.clone()
                            };
                            // ★ **离散多边形轮廓 ⇒ 面片化(FACETED_BREP)**:采样轮廓(如 96 点
                            //   渐开线齿廓)本质是**面片近似**,用解析 n 边形端盖表达会得到
                            //   OCCT 判无效的面(实测:面 105/113 无效,ShapeFix 也修不了)。
                            //   盒/棱柱等真解析件仍走 MANIFOLD_SOLID_BREP+ADVANCED_FACE。
                            let poly = leaf_pair
                                .0
                                .get("prim")
                                .and_then(|v| v.as_str())
                                .map(|p| p == "extrude")
                                .unwrap_or(false);
                            member_solids.push((leaf_name, all_v, all_f, poly, true));
                        }
                    }
                } else if is_asset {
                    let (mut v, mut f) = faceted_from(&part.mesh, center);
                    // ★ 世界烘焙:资产网格是局部几何(中心=0)⇒ 平移到世界中心(与 CSG 分支同口径)
                    for vtx in v.iter_mut() {
                        vtx[0] += wc[0];
                        vtx[1] += wc[1];
                        vtx[2] += wc[2];
                    }
                    // 退化三角形剔除(与 geo-kernel 同口径:面积≈0 或顶点重合)
                    let mut kept: Vec<Vec<usize>> = Vec::new();
                    let mut skipped = 0usize;
                    for face in &f {
                        if face.len() != 3 {
                            continue;
                        }
                        let (a, b, c) = (v[face[0]], v[face[1]], v[face[2]]);
                        let ab = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
                        let ac = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
                        let cr = [
                            ab[1] * ac[2] - ab[2] * ac[1],
                            ab[2] * ac[0] - ab[0] * ac[2],
                            ab[0] * ac[1] - ab[1] * ac[0],
                        ];
                        let a2 = (cr[0] * cr[0] + cr[1] * cr[1] + cr[2] * cr[2]).sqrt();
                        if a2 < 1.0e-6 || a == b || b == c || a == c {
                            skipped += 1;
                            continue;
                        }
                        kept.push(face.clone());
                    }
                    f = kept;
                    if f.is_empty() {
                        uncovered.push(format!(
                            "{}:面片化网格全部为退化三角形 ⇒ 无可导出 solid(源资产网格缺陷,已登记)",
                            part.member_id
                        ));
                    } else {
                        if skipped > 0 {
                            uncovered.push(format!(
                                "{}:剔除退化三角形 {} 个(源资产网格事实,已登记)",
                                part.member_id, skipped
                            ));
                        }
                        // 拓扑质量(源网格事实):水密 ⇒ FACETED_BREP;开放/非流形 ⇒ OPEN_SHELL 壳模型
                        let mut ec: std::collections::BTreeMap<(usize, usize), usize> =
                            std::collections::BTreeMap::new();
                        for face in &f {
                            let k = face.len();
                            for i in 0..k {
                                let u = face[i];
                                let w = face[(i + 1) % k];
                                let key = if u < w { (u, w) } else { (w, u) };
                                *ec.entry(key).or_insert(0) += 1;
                            }
                        }
                        let boundary = ec.values().filter(|c| **c == 1).count();
                        let nonmanifold = ec.values().filter(|c| **c > 2).count();
                        if boundary > 0 || nonmanifold > 0 {
                            uncovered.push(format!(
                                "{}:源网格拓扑缺陷(边界边 {boundary} · 非流形边 {nonmanifold}) ⇒ 以开放壳模型导出(如实呈现,不冒充实体)",
                                part.member_id
                            ));
                        }
                        member_solids.push((part.member_id.clone(), v, f, true, boundary == 0 && nonmanifold == 0));
                    }
                } else if mm.mapping == "cylinder" {
                    let wc_center = [center[0] + wc[0], center[1] + wc[1], center[2] + wc[2]];
                    let (v, f) = cyl_solid(wc_center, mm.size_mm[0] / 2.0, mm.size_mm[2], 24);
                    member_solids.push((part.member_id.clone(), v, f, false, true));
                } else {
                    let wc_center = [center[0] + wc[0], center[1] + wc[1], center[2] + wc[2]];
                    let (v, f) = box_solid(wc_center, mm.size_mm);
                    member_solids.push((part.member_id.clone(), v, f, false, true));
                }
                // 归类计数 + solids 元数据
                let mut solids_meta: Vec<Json> = Vec::new();
                let mut merged_faces = 0usize;
                let mut any_faceted = false;
                for (name, vertices, sfaces, sfaceted, swatertight) in &member_solids {
                    merged_faces += sfaces.len();
                    any_faceted |= *sfaceted;
                    let mut sm = Json::obj();
                    sm.set("name", Json::from_str(name));
                    sm.set("faces", Json::from_i64(sfaces.len() as i64));
                    sm.set("faceted", Json::from_str(if *sfaceted { "true" } else { "false" }));
                    sm.set(
                        "solid_kind",
                        Json::from_str(if *sfaceted {
                            if *swatertight { "FACETED_BREP(闭合)" } else { "SHELL_BASED_SURFACE_MODEL(开放壳)" }
                        } else {
                            "MANIFOLD_SOLID_BREP(解析)"
                        }),
                    );
                    solids_meta.push(sm);
                    step_solids.push(geo_kernel::SolidOut {
                        name: name.clone(),
                        color,
                        vertices: vertices.clone(),
                        faces: sfaces.clone(),
                        faceted: *sfaceted,
                        watertight: *swatertight,
                    });
                }
                if is_csg {
                    n_csg += member_solids.len();
                } else if is_asset {
                    n_asset += 1;
                } else {
                    n_env += 1;
                    uncovered.push(format!(
                        "{}:无真几何资产 ⇒ 包络兜底(L4:envelope 只剩真无形件;外购标称/参数化件)",
                        part.member_id
                    ));
                }
                let mut row = Json::obj();
                row.set("member_id", Json::from_str(&part.member_id));
                row.set("geometry_source", Json::from_str(&part.geometry_source));
                row.set(
                    "color_rgb",
                    Json::arr(vec![f(color[0]), f(color[1]), f(color[2])]),
                );
                row.set("solid_count", Json::from_i64(member_solids.len() as i64));
                row.set("solid_faces", Json::from_i64(merged_faces as i64));
                row.set("faceted", Json::from_str(if any_faceted { "true" } else { "false" }));
                row.set("solids", Json::arr(solids_meta));
                if let Some(a) = &mm.asset {
                    row.set("asset", Json::from_str(a));
                }
                // ---- M5 · 挂接树逐成员**局部变换**(task-41;spec f-assembly-spec §8)----
                //   parent 链 · frame 语义 · offset(米,父本地质系) · 求值后的世界位(毫米)
                //   · 累计旋转(度+轴;Run@k 关节量复合)。CAD 装配导出(OCCT step_assembly.py)
                //   用它把世界烘焙的几何**回退成局部几何 + 层级 Location** ⇒ 父动子随。
                if let Some((parent, pframe, poffset)) = tree_edges.get(&mm.id) {
                    let (wc, rot, ax) = world_centers
                        .get(&mm.id)
                        .cloned()
                        .unwrap_or((mm.pose_mm, 0.0, "z".to_string()));
                    let mut pl = Json::obj();
                    pl.set("parent", Json::from_str(parent));
                    pl.set(
                        "frame",
                        match pframe {
                            Some(x) => Json::from_str(x),
                            None => Json::from_str("base"),
                        },
                    );
                    pl.set("offset_m", Json::arr(
                        poffset.iter().map(|v| Json::from_f64(v / 1000.0)).collect(),
                    ));
                    pl.set("world_center_mm", Json::arr(
                        wc.iter().map(|v| Json::from_f64(*v)).collect(),
                    ));
                    pl.set("accumulated_rot_deg", Json::from_f64(rot));
                    pl.set("joint_axis", Json::from_str(&ax));
                    row.set("placement", pl);
                }
                index_rows.push(row);
            }
            // ★ **没有几何的坐标系成员**(例如人手参照体 wearer_hand)也要进装配索引:
            //   它是挂接树里的**父节点**⇒ 不进索引 ⇒ 下游(Python step_assembly.py)
            //   会把它当成**第二个根**⇒ 报「挂接树必须单根」⇒ ⇒ 这里补一行(0 solid)。
            for (id, decl) in &placements {
                if env_members.iter().any(|m| m.id == *id) {
                    continue;
                }
                if let Some((parent, pframe, poffset)) = tree_edges.get(id) {
                    let (wc, rot, ax) = world_centers
                        .get(id)
                        .cloned()
                        .unwrap_or(([0.0; 3], 0.0, "z".to_string()));
                    let mut row = Json::obj();
                    row.set("member_id", Json::from_str(id));
                    row.set("geometry_source", Json::from_str("none(坐标系节点:该成员无几何,只提供挂接坐标系)"));
                    row.set("solid_count", Json::from_i64(0));
                    row.set("faceted", Json::from_str("false"));
                    row.set("solids", Json::arr(vec![]));
                    let mut pl = Json::obj();
                    pl.set("parent", Json::from_str(parent));
                    pl.set(
                        "frame",
                        match pframe {
                            Some(x) => Json::from_str(x),
                            None => Json::from_str("base"),
                        },
                    );
                    pl.set(
                        "offset_m",
                        Json::arr(poffset.iter().map(|v| Json::from_f64(v / 1000.0)).collect()),
                    );
                    pl.set(
                        "world_center_mm",
                        Json::arr(wc.iter().map(|v| Json::from_f64(*v)).collect()),
                    );
                    pl.set("accumulated_rot_deg", Json::from_f64(rot));
                    pl.set("joint_axis", Json::from_str(&ax));
                    row.set("placement", pl);
                    let _ = decl;
                    index_rows.push(row);
                }
            }
            let mut tree = Json::obj();
            tree.set("schema", Json::from_str("simspace-assembly-index/1.0"));
            tree.set("assembly_member_count", Json::from_i64(
                index_rows.len() as i64,
            ));
            tree.set("assembly_solid_count", Json::from_i64(step_solids.len() as i64));
            tree.set("degenerate_triangles_skipped", Json::from_i64(n_degenerate as i64));
            tree.set(
                "note",
                Json::from_str("装配索引(P7-L4b):member_count/solid_count 并记(CSG 成员按叶子拆 solid);面片化资产 = FACETED_BREP;解析件 = MANIFOLD_SOLID_BREP;颜色逐成员(AP214 STYLED_ITEM/COLOUR_RGB)"),
            );
            tree.set("members", Json::arr(index_rows.clone()));
            tree.set("geometry_sources", {
                let mut g = Json::obj();
                g.set("envelope", Json::from_i64(n_env as i64));
                g.set("asset", Json::from_i64(n_asset as i64));
                g.set("csg", Json::from_i64(n_csg as i64));
                g.set("_rule", Json::from_str("envelope 只剩真无形件(L4;覆盖机检 N10 只减不增;逐成员 uncovered 在 assembly.uncovered)"));
                g
            });
            let th = canonical_hash(&tree);
            let mut prov = Json::obj();
            prov.set("assembly_index_canonical_sha256", Json::from_str(&th));
            prov.set("projector", Json::from_str("simspace.mesh_export/1.0"));
            tree.set("provenance", prov);
            let tree_path = adir.join("csg-tree.json");
            fs::write(&tree_path, json::to_string_pretty_sorted(&tree) + "\n")
                .map_err(|e| format!("{}:写不了:{e}", tree_path.display()))?;
            let (step_text, _infos, degenerate_skipped) =
                geo_kernel::write_step(&step_solids, &id_label);
            let step_path = adir.join("assembly.step");
            fs::write(&step_path, &step_text)
                .map_err(|e| format!("{}:写不了:{e}", step_path.display()))?;
            eprintln!(
                "L4 装配 CAD:成员 {} · solid {} · envelope {n_env} · asset {n_asset} · csg 叶 {n_csg} ⇒ {} · {}",
                parts.len(),
                step_solids.len(),
                tree_path.display(),
                step_path.display()
            );
        }

        if !fits_reconciliation.is_empty() {
            let mut fr = Json::obj();
            fr.set("rows", Json::arr(fits_reconciliation.clone()));
            fr.set("_note", Json::from_str("N7-v2:布尔求交体积对账(SDF 采样;替代盒近似)"));
            asec.set("fits_reconciliation", fr);
        }
        asec.set("rows", Json::arr(arows));
        manifest.set("assembly", asec);
    }

    let ok = !members.is_empty();
    manifest.set("status", Json::from_str(if ok { "PASS" } else { "FAIL" }));
    let manifest_hash = canonical_hash(&manifest);
    let mut provenance = Json::obj();
    provenance.set("simspace_provenance", Json::from_str("canonical-hash-v1(kernel-rs/src/canonical.rs 口径)"));
    provenance.set("manifest_canonical_sha256", Json::from_str(&manifest_hash));
    provenance.set("projector", Json::from_str(&format!("{PROJECTOR_ID}/{PROJECTOR_VERSION}")));
    provenance.set("note", Json::from_str("对 provenance 之外的整份 manifest 体重算 simspace_kernel::canonical::canonical_hash 即可复核"));
    manifest.set("provenance", provenance);

    // ---- 写产物 ----
    if check_only {
        println!(
            "--check-only:只算不写;status={} · 成员网格 {} · 非投影 {} · 出处 {}",
            manifest.get("status").and_then(|s| s.as_str()).unwrap_or("?"),
            members.len(),
            skipped.len(),
            &manifest_hash[..12]
        );
    } else {
        fs::create_dir_all(&out_dir).map_err(|e| format!("{}:建不了目录:{e}", out_dir.display()))?;
        for m in &members {
            write_binary_stl(&out_dir.join(&m.file), &m.mesh)?;
        }
        let manifest_path = out_dir.join("manifest.json");
        fs::write(&manifest_path, json::to_string_pretty_sorted(&manifest) + "\n")
            .map_err(|e| format!("{}:写不了:{e}", manifest_path.display()))?;
        let mut extra = String::new();
        if let (Some(adir), Some(_)) = (&assembly_dir, &map_path) {
            fs::create_dir_all(adir).map_err(|e| format!("{}:建不了目录:{e}", adir.display()))?;
            // 颜色与 part 对齐(manifest rows 同序)
            let part_colors: Vec<([f64; 3], bool)> = parts
                .iter()
                .map(|part| {
                    members
                        .iter()
                        .position(|x| x.id == part.member_id)
                        .and_then(|i| colors.get(i).copied())
                        .unwrap_or(([0.55, 0.56, 0.58], false))
                })
                .collect();
            write_assembly(adir, &parts, &part_colors)?;
            extra = format!(
                " + assembly.obj/.mtl/.ply(装配 {} tri)",
                parts.iter().map(|p| p.triangles).sum::<usize>()
            );
        }
        println!(
            "mesh-export:{} · 成员网格 {} 个(STL,mm) · 非投影 {} · 出处 {}{}",
            manifest.get("status").and_then(|s| s.as_str()).unwrap_or("?"),
            members.len(),
            skipped.len(),
            &manifest_hash[..12],
            extra
        );
        println!("产物:{}(+{} 个 .stl)", manifest_path.display(), members.len());
    }
    Ok(if ok { 0 } else { 1 })
}

fn main() -> ExitCode {
    match run() {
        Ok(0) => ExitCode::SUCCESS,
        Ok(_) => ExitCode::from(1),
        Err(err) => {
            eprintln!("mesh-export:{err}");
            ExitCode::from(2)
        }
    }
}
