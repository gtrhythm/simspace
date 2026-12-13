//! F_assembly 追加函数模块(以 #[path] 并入 main.rs;任务-13 拆文件重写时的自洽单元)
//!
//! ★ 本文件**不是独立 crate**:由 src/main.rs 顶部 `#[path] include` 引入(同一 crate ⇒
//!   仍是"仅 std + simspace-kernel",零第三方依赖不破)。
//!
//! 内容(spec f-assembly-spec.md):
//!   · Snapshot/parse_snapshots/resolve_binding —— Run@step k 快照读集(spec §2)
//!   · load_asset_stl —— 解析链①:外部网格(字节 SHA-256 锁死)
//!   · parse_dxf_loop / extrude_loop —— 解析链②:R12 DXF 轮廓拉伸 2.5D
//!   · rotate_mesh —— 姿态(spec §2;未声明 ⇒ 轴对齐 + orientation_applied=false)

use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use super::Vec3;
use super::Mesh;
use super::sha256_hex;
use simspace_kernel::json::Json;

// ---------------------------------------------------------------------------
// Run 快照(spec §2:位姿取快照 k 的成员量;快照 k 不存在 ⇒ 结构化报错,不猜)
// ---------------------------------------------------------------------------

#[derive(Clone)]
pub struct Snapshot {
    pub step: i64,
    pub time_s: f64,
    pub quantities: BTreeMap<String, f64>,
}

pub fn snapshot_key(owner: &str, name: &str) -> String {
    format!("{name}@{owner}") // owner = "member_id" 或 "a+b"(pair)
}

pub fn parse_snapshots(envelope: &Json) -> Result<Vec<Snapshot>, String> {
    let probes = envelope
        .get("probes")
        .ok_or("Run 信封没有 probes 段(快照未请求:Run 请求需要 probes=[\"snapshots\"])")?;
    let sn = probes
        .get("snapshots")
        .and_then(|v| v.as_arr())
        .ok_or("Run 信封 probes 里没有 snapshots(运行请求没带 probes=[\"snapshots\"])")?;
    let mut out = Vec::new();
    for snap in sn {
        let step = snap.get("step").and_then(|v| v.as_i64()).unwrap_or(-1);
        let time_s = snap.get("time").and_then(|v| v.as_f64()).unwrap_or(0.0);
        let mut quantities = BTreeMap::new();
        if let Some(blocks) = snap.get("blocks").and_then(|v| v.as_arr()) {
            for block in blocks {
                if let Some(rows) = block.as_arr() {
                    for row in rows {
                        let owner = row.get("owner").and_then(|v| v.as_str()).unwrap_or("");
                        let name = row.get("name").and_then(|v| v.as_str()).unwrap_or("");
                        if let Some(val) = row.get("value").and_then(|v| v.as_f64()) {
                            quantities.insert(snapshot_key(owner, name), val);
                        }
                    }
                }
            }
        }
        out.push(Snapshot { step, time_s, quantities });
    }
    if out.is_empty() {
        return Err("Run 信封里没有任何快照".to_string());
    }
    Ok(out)
}

/// 读集键解析:`名称@member:成员id` / `名称@pair:a+b` ⇒ 快照键
pub fn resolve_binding(read: &str, snap: &Snapshot) -> Option<f64> {
    let (name, scope) = match read.split_once('@') {
        Some(x) => x,
        None => return snap.quantities.get(read).copied(),
    };
    let owner = scope
        .strip_prefix("member:")
        .or_else(|| scope.strip_prefix("pair:"))?;
    snap.quantities.get(&snapshot_key(owner, name)).copied()
}

// ---------------------------------------------------------------------------
// 外部资产:二进制 STL(字节 SHA-256 锁死;spec §3 解析链①)
// ---------------------------------------------------------------------------

/// 资产层 mesh.json(simspace-mesh/1.0)→ 网格 + SHA-256。
/// ★ 与装配路径**同一口径**(同解析器、同单位换算 m→mm、同三角索引)⇒ 单体网格轨与
///   CAD 装配轨同源(登记表 R8 跨目标同源一致性判据依赖这一点)。
pub fn load_asset_mesh_json(path: &Path) -> Result<(Mesh, String), String> {
    let text = fs::read_to_string(path).map_err(|e| format!("{}:读不到:{e}", path.display()))?;
    let sha = sha256_hex(text.as_bytes());
    let meshj = simspace_kernel::json::parse(&text)
        .map_err(|e| format!("{}:JSON 解析失败:{e}", path.display()))?;
    let raw_verts = meshj
        .get("vertices")
        .and_then(|v| v.as_arr())
        .ok_or_else(|| format!("{}:mesh.json 缺 vertices", path.display()))?;
    let mut verts: Vec<Vec3> = Vec::with_capacity(raw_verts.len());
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
        .ok_or_else(|| format!("{}:mesh.json 缺 triangles", path.display()))?;
    let mut tris: Vec<[usize; 3]> = Vec::with_capacity(raw_tris.len());
    for rt in raw_tris {
        let arr = rt.as_arr().ok_or("triangle 不是数组")?;
        let a = arr.first().and_then(|v| v.as_i64()).unwrap_or(0) as usize;
        let b = arr.get(1).and_then(|v| v.as_i64()).unwrap_or(0) as usize;
        let c = arr.get(2).and_then(|v| v.as_i64()).unwrap_or(0) as usize;
        if a < verts.len() && b < verts.len() && c < verts.len() {
            tris.push([a, b, c]);
        }
    }
    Ok((Mesh { vertices: verts, tris }, sha))
}

pub fn load_asset_stl(path: &Path) -> Result<(Mesh, String), String> {
    let bytes = fs::read(path).map_err(|e| format!("{}:读不到:{e}", path.display()))?;
    let sha = sha256_hex(&bytes);
    if bytes.len() < 84 {
        return Err(format!("{}:不是二进制 STL", path.display()));
    }
    let n = u32::from_le_bytes([bytes[80], bytes[81], bytes[82], bytes[83]]) as usize;
    if bytes.len() != 84 + n * 50 {
        return Err(format!("{}:二进制 STL 长度不符", path.display()));
    }
    // 三角形汤 → 顶点去重;包围盒中心 ⇒ 资产平移到"件中心 = 成员 pose"(placement 规则,manifest 声明)
    let mut mn = [f64::INFINITY; 3];
    let mut mx = [f64::NEG_INFINITY; 3];
    let mut uniq: Vec<Vec3> = Vec::new();
    let mut index_of: std::collections::HashMap<String, usize> = std::collections::HashMap::new();
    let mut tris = Vec::with_capacity(n);
    let mut tri = [0usize; 3];
    for i in 0..n {
        let off = 84 + i * 50 + 12;
        for v in 0..3usize {
            let base = off + v * 12;
            let x = f32::from_le_bytes(bytes[base..base + 4].try_into().unwrap()) as f64;
            let y = f32::from_le_bytes(bytes[base + 4..base + 8].try_into().unwrap()) as f64;
            let z = f32::from_le_bytes(bytes[base + 8..base + 12].try_into().unwrap()) as f64;
            for (k, val) in [x, y, z].iter().enumerate() {
                mn[k] = mn[k].min(*val);
                mx[k] = mx[k].max(*val);
            }
            let key = format!("{:.4}|{:.4}|{:.4}", x, y, z);
            let idx = match index_of.get(&key) {
                Some(i) => *i,
                None => {
                    uniq.push(Vec3 { x, y, z });
                    index_of.insert(key, uniq.len() - 1);
                    uniq.len() - 1
                }
            };
            tri[v] = idx;
        }
        tris.push(tri);
    }
    let center = [(mn[0] + mx[0]) / 2.0, (mn[1] + mx[1]) / 2.0, (mn[2] + mx[2]) / 2.0];
    let vertices: Vec<Vec3> = uniq
        .iter()
        .map(|p| Vec3 { x: p.x - center[0], y: p.y - center[1], z: p.z - center[2] })
        .collect();
    Ok((Mesh { vertices, tris }, sha))
}

// ---------------------------------------------------------------------------
// DXF(R12 ASCII)轮廓拉伸(spec §3 解析链②;与 tools/dxf-export 同源产物)
// ---------------------------------------------------------------------------

pub fn parse_dxf_loop(path: &Path) -> Result<Vec<(f64, f64)>, String> {
    let text = fs::read_to_string(path).map_err(|e| format!("{}:读不到:{e}", path.display()))?;
    let lines: Vec<&str> = text.lines().map(|l| l.trim_end_matches('\r')).collect();
    let mut pts: Vec<(f64, f64)> = Vec::new();
    let mut segs: Vec<((f64, f64), (f64, f64))> = Vec::new();
    let mut i = 0usize;
    let get = |i: usize| lines.get(i).copied().unwrap_or("");
    while i + 1 < lines.len() {
        if get(i) == "0" {
            let ent = get(i + 1);
            if ent == "LINE" {
                let (mut x1, mut y1, mut x2, mut y2) = (0.0, 0.0, 0.0, 0.0);
                let mut j = i + 2;
                while j + 1 < lines.len() && get(j) != "0" {
                    match get(j) {
                        "10" => x1 = get(j + 1).parse().unwrap_or(0.0),
                        "20" => y1 = get(j + 1).parse().unwrap_or(0.0),
                        "11" => x2 = get(j + 1).parse().unwrap_or(0.0),
                        "21" => y2 = get(j + 1).parse().unwrap_or(0.0),
                        _ => {}
                    }
                    j += 2;
                }
                segs.push(((x1, y1), (x2, y2)));
                i = j;
                continue;
            } else if ent == "POLYLINE" {
                let mut loop_pts: Vec<(f64, f64)> = Vec::new();
                let mut j = i + 2;
                while j + 1 < lines.len() {
                    if get(j) == "0" && get(j + 1) == "VERTEX" {
                        let (mut x, mut y) = (0.0, 0.0);
                        let mut k = j + 2;
                        while k + 1 < lines.len() && get(k) != "0" {
                            match get(k) {
                                "10" => x = get(k + 1).parse().unwrap_or(0.0),
                                "20" => y = get(k + 1).parse().unwrap_or(0.0),
                                _ => {}
                            }
                            k += 2;
                        }
                        loop_pts.push((x, y));
                        j = k;
                        continue;
                    } else if get(j) == "0" && get(j + 1) == "SEQEND" {
                        j += 2;
                        break;
                    }
                    j += 2;
                }
                if loop_pts.len() >= 3 {
                    for w in 0..loop_pts.len() {
                        let a = loop_pts[w];
                        let b = loop_pts[(w + 1) % loop_pts.len()];
                        segs.push((a, b));
                    }
                }
                i = j;
                continue;
            }
        }
        i += 1;
    }
    if segs.is_empty() {
        return Err(format!("{}:DXF 里没有 LINE/POLYLINE 轮廓实体", path.display()));
    }
    // 线段链成环
    let mut used = vec![false; segs.len()];
    pts.push(segs[0].0);
    pts.push(segs[0].1);
    used[0] = true;
    let eq = |a: (f64, f64), b: (f64, f64)| (a.0 - b.0).abs() < 1.0e-6 && (a.1 - b.1).abs() < 2.0e-6;
    loop {
        let tail = *pts.last().unwrap();
        let mut found = false;
        for (k, s) in segs.iter().enumerate() {
            if used[k] {
                continue;
            }
            if eq(s.0, tail) {
                pts.push(s.1);
                used[k] = true;
                found = true;
                break;
            }
            if eq(s.1, tail) {
                pts.push(s.0);
                used[k] = true;
                found = true;
                break;
            }
        }
        if !found {
            break;
        }
    }
    if pts.len() >= 2 && eq(pts[0], *pts.last().unwrap()) {
        pts.pop();
    }
    if pts.len() < 3 {
        return Err(format!("{}:DXF 轮廓未闭合(只得 {} 点)", path.display(), pts.len()));
    }
    Ok(pts)
}

/// 多边形拉伸 2.5D:底/顶盖(中心点扇形三角化)+ 侧壁;高度 h,中心 z=cz;位置 = 成员 pose
pub fn extrude_loop(loop_pts: &[(f64, f64)], cx: f64, cy: f64, cz: f64, h: f64) -> Mesh {
    let n = loop_pts.len();
    let hz = h / 2.0;
    let z0 = cz - hz;
    let z1 = cz + hz;
    let area: f64 = (0..n)
        .map(|i| {
            let a = loop_pts[i];
            let b = loop_pts[(i + 1) % n];
            a.0 * b.1 - b.0 * a.1
        })
        .sum::<f64>()
        / 2.0;
    let mut vertices = Vec::with_capacity(n * 2 + 2);
    for p in loop_pts {
        vertices.push(Vec3 { x: cx + p.0, y: cy + p.1, z: z0 });
    }
    for p in loop_pts {
        vertices.push(Vec3 { x: cx + p.0, y: cy + p.1, z: z1 });
    }
    let c0 = n;
    let c1 = n * 2 + 1;
    vertices.push(Vec3 { x: cx, y: cy, z: z0 });
    vertices.push(Vec3 { x: cx, y: cy, z: z1 });
    let mut tris = Vec::with_capacity(n * 2 + n * 2);
    let flip = area < 0.0;
    for i in 0..n {
        let j = (i + 1) % n;
        tris.push([i, j, n + j]);
        tris.push([i, n + j, n + i]);
        if flip {
            tris.push([c0, i, j]);
            tris.push([c1, n + j, n + i]);
        } else {
            tris.push([c0, j, i]);
            tris.push([c1, n + i, n + j]);
        }
    }
    Mesh { vertices, tris }
}

// ---------------------------------------------------------------------------
// 姿态:绕成员位姿中心的轴旋转(spec §2)
// ---------------------------------------------------------------------------

pub fn rotate_mesh(mesh: &mut Mesh, axis: &str, deg: f64, cx: f64, cy: f64, cz: f64) {
    let rad = deg * std::f64::consts::PI / 180.0;
    let (s, c) = (rad.sin(), rad.cos());
    for v in mesh.vertices.iter_mut() {
        let (x, y, z) = (v.x - cx, v.y - cy, v.z - cz);
        let (nx, ny, nz) = match axis {
            "x" => (x, y * c - z * s, y * s + z * c),
            "y" => (x * c + z * s, y, -x * s + z * c),
            _ => (x * c - y * s, x * s + y * c, z),
        };
        v.x = nx + cx;
        v.y = ny + cy;
        v.z = nz + cz;
    }
}
