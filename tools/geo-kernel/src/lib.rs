//! geo-kernel · 几何函数接口库(P6-L1 · task-17)。
//!
//! ## 词汇(spec f-assembly-spec §9:封闭,表达力来自组合)
//!
//! 原语:`box` · `cylinder`(轴=z) · `sphere`
//! 运算:`union` · `subtract` · `intersect`(SDF 闭式:min / max(a,−b) / max)
//!
//! ## 求值管线
//!
//! ```text
//! CSG 表达式树(JSON) → SDF 树 → 网格域(各原语包围域并集 + 边距)
//!   → marching tetrahedra 等值面(固定 6-tet 剖分,查表确定性;顶点去重 BTreeMap 定序)
//!   → 三角网格(局部坐标系,mm;原点 = 成员中心)
//! ```
//!
//! ★ **确定性口径**(依赖政策 E1–E6 同族):网格剖分用固定 6-tet 模板(查表极小可全量机检,
//!   与 marching cubes 同族——规格命名 MC,实现选 MT 并在落地稿声明理由);顶点去重键 =
//!   规范化边(角点索引按 (min,max) 排序)入 **BTreeMap**(键序遍历,无哈希序);插值参数
//!   由 SDF 值线性求出 ⇒ 同分辨率同输入逐字节可复现。
//! ★ 网格是**确定性近似**:误差随分辨率量化(p6-check 体积/表面积收敛机检)。

pub mod world;
use simspace_kernel::json::Json;
use std::collections::BTreeMap;

/// SDF 树(闭式组合;中心/尺寸单位 mm,成员本地质系,原点 = 成员中心)。
#[derive(Clone, Debug)]
pub enum Sdf {
    Box { center: [f64; 3], half: [f64; 3] },
    Cylinder { center: [f64; 3], radius: f64, half_height: f64 },
    Sphere { center: [f64; 3], radius: f64 },
    /// 2D 轮廓(点列,mm,闭合;绕向不限)沿 z 拉伸 —— 渐开线齿廓(L2:直接喂 G2 CSV)
    Extrude { points: Vec<(f64, f64)>, center_z: f64, half_height: f64 },
    /// 外部网格(二进制 STL 三角形,mm)转 SDF:最近三角形距离 + 内外判定(winding 数)
    AssetMesh { tris: Vec<[[f64; 3]; 3]>, label: String },
    Union(Box<Sdf>, Box<Sdf>),
    Subtract(Box<Sdf>, Box<Sdf>), // a − b
    Intersect(Box<Sdf>, Box<Sdf>),
}

impl Sdf {
    /// 符号距离:< 0 在材料内。
    pub fn eval(&self, p: [f64; 3]) -> f64 {
        match self {
            Sdf::Box { center, half } => {
                // 精确 box SDF(外正内负)
                let q = [
                    (p[0] - center[0]).abs() - half[0],
                    (p[1] - center[1]).abs() - half[1],
                    (p[2] - center[2]).abs() - half[2],
                ];
                let outside = [
                    q[0].max(0.0),
                    q[1].max(0.0),
                    q[2].max(0.0),
                ];
                let out_len = (outside[0] * outside[0]
                    + outside[1] * outside[1]
                    + outside[2] * outside[2])
                .sqrt();
                out_len + q[0].max(q[1].max(q[2])).min(0.0)
            }
            Sdf::Cylinder { center, radius, half_height } => {
                let dx = p[0] - center[0];
                let dy = p[1] - center[1];
                let dz = (p[2] - center[2]).abs() - half_height;
                let radial = (dx * dx + dy * dy).sqrt() - radius;
                let out_len = (radial.max(0.0).powi(2) + dz.max(0.0).powi(2)).sqrt();
                out_len + radial.max(dz).min(0.0)
            }
            Sdf::Sphere { center, radius } => {
                let d = [
                    p[0] - center[0],
                    p[1] - center[1],
                    p[2] - center[2],
                ];
                (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt() - radius
            }
            Sdf::Extrude { points, center_z, half_height } => {
                // 2D 轮廓符号距离:边界最近距离 × 内外号(交叉数),再按 z 拉伸距离
                let d2 = polygon_sdf2d(points, p[0], p[1]);
                let dz = (p[2] - center_z).abs() - half_height;
                let out_len = (d2.max(0.0).powi(2) + dz.max(0.0).powi(2)).sqrt();
                out_len + d2.max(dz).min(0.0)
            }
            Sdf::AssetMesh { tris, .. } => {
                // 最近三角形距离 + 内外判定(射线交叉计数;近似 SDF:距离精确,符号拓扑级)
                mesh_sdf(tris, p)
            }
            Sdf::Union(a, b) => a.eval(p).min(b.eval(p)),
            Sdf::Subtract(a, b) => a.eval(p).max(-b.eval(p)),
            Sdf::Intersect(a, b) => a.eval(p).max(b.eval(p)),
        }
    }

    /// 声明域(各原语包围域并集 + 10% 边距)——网格化采样窗口。
    pub fn domain(&self) -> ([f64; 3], [f64; 3]) {
        fn prim_bound(s: &Sdf) -> ([f64; 3], [f64; 3]) {
            match s {
                Sdf::Box { center, half } => (
                    [center[0] - half[0], center[1] - half[1], center[2] - half[2]],
                    [center[0] + half[0], center[1] + half[1], center[2] + half[2]],
                ),
                Sdf::Cylinder { center, radius, half_height } => (
                    [center[0] - radius, center[1] - radius, center[2] - half_height],
                    [center[0] + radius, center[1] + radius, center[2] + half_height],
                ),
                Sdf::Sphere { center, radius } => (
                    [center[0] - radius, center[1] - radius, center[2] - radius],
                    [center[0] + radius, center[1] + radius, center[2] + radius],
                ),
                Sdf::Extrude { points, center_z, half_height } => {
                    let mut lo = [f64::INFINITY; 2];
                    let mut hi = [f64::NEG_INFINITY; 2];
                    for (x, y) in points {
                        lo[0] = lo[0].min(*x); hi[0] = hi[0].max(*x);
                        lo[1] = lo[1].min(*y); hi[1] = hi[1].max(*y);
                    }
                    (
                        [lo[0], lo[1], center_z - half_height],
                        [hi[0], hi[1], center_z + half_height],
                    )
                }
                Sdf::AssetMesh { tris, .. } => {
                    let mut lo = [f64::INFINITY; 3];
                    let mut hi = [f64::NEG_INFINITY; 3];
                    for t in tris {
                        for v in t {
                            for k in 0..3 {
                                lo[k] = lo[k].min(v[k]); hi[k] = hi[k].max(v[k]);
                            }
                        }
                    }
                    (lo, hi)
                }
                Sdf::Union(a, b) | Sdf::Intersect(a, b) => {
                    let (a0, a1) = prim_bound(a);
                    let (b0, b1) = prim_bound(b);
                    let lo = [a0[0].min(b0[0]), a0[1].min(b0[1]), a0[2].min(b0[2])];
                    let hi = [a1[0].max(b1[0]), a1[1].max(b1[1]), a1[2].max(b1[2])];
                    (lo, hi)
                }
                // subtract 的结果域 = 被减件的域(挖掉的部分不扩域)
                Sdf::Subtract(a, _) => prim_bound(a),
            }
        }
        let (lo, hi) = prim_bound(self);
        let mx = (hi[0] - lo[0])
            .max(hi[1] - lo[1])
            .max(hi[2] - lo[2]);
        let margin = mx * 0.02 + 0.5;
        (
            [lo[0] - margin, lo[1] - margin, lo[2] - margin],
            [hi[0] + margin, hi[1] + margin, hi[2] + margin],
        )
    }
}

// ---------------------------------------------------------------------------
// CSG 表达式树(JSON)→ Sdf
//   {"prim":"box","center":[mm],"size":[mm]}            (size = 全尺寸)
//   {"prim":"cylinder","center":[mm],"diameter":mm,"height":mm}
//   {"prim":"sphere","center":[mm],"diameter":mm}
//   {"op":"union"|"subtract"|"intersect","a":…,"b":…}
// ★ 参数可引用带量纲属性:{"$attr":"geom_size_x"} ⇒ 解析为该属性值(米 ⇒ mm ×1000)。
// ---------------------------------------------------------------------------

fn num_or_attr(v: &Json, attrs: Option<&Json>) -> Option<f64> {
    if let Some(x) = v.as_f64() {
        return Some(x);
    }
    // $member:跨成员量 —— {"$member":"axis_x:pos_target"} ⇒ attrs 顶层 "_members" 映射
    if let Some(key) = v.get("$member").and_then(|x| x.as_str()) {
        let a = attrs?;
        let members = a.get("_members")?;
        let val = members.get(key)?.as_f64()?;
        return Some(val);
    }
    // $variant:变体覆盖后的量 —— {"$variant":"D"} ⇒ attrs 顶层 "_variant" 映射(毫米,已带量纲解析)
    if let Some(key) = v.get("$variant").and_then(|x| x.as_str()) {
        let a = attrs?;
        let variants = a.get("_variant")?;
        let val = variants.get(key)?.as_f64()?;
        return Some(val);
    }
    if let Some(name) = v.get("$attr").and_then(|x| x.as_str()) {
        let a = attrs?;
        let spec = a.get(name)?;
        let val = spec.get("value")?.as_f64()?;
        let dim = spec.get("dim").and_then(|d| d.as_str()).unwrap_or("m");
        return Some(if dim == "m" { val * 1000.0 } else { val });
    }
    None
}

fn vec3_or_attr(v: &Json, attrs: Option<&Json>) -> Option<[f64; 3]> {
    let list = v.as_arr()?;
    let mut out = [0.0; 3];
    for (i, slot) in out.iter_mut().enumerate() {
        *slot = num_or_attr(list.get(i)?, attrs)?;
    }
    Some(out)
}

/// 解析 CSG 树。`member_center` = 是否把坐标视为**以成员中心为原点的局部坐标**(是 ⇒ 原样;本库不挪位)。
pub fn parse_csg(node: &Json, attrs: Option<&Json>) -> Result<Sdf, String> {
    parse_csg_at(node, attrs, std::path::Path::new("."))
}

/// 同上;`app_root` 用于解析 profile_csv / asset 相对路径(相对 app 目录)。
pub fn parse_csg_at(node: &Json, attrs: Option<&Json>, app_root: &std::path::Path) -> Result<Sdf, String> {
    if let Some(prim) = node.get("prim").and_then(|v| v.as_str()) {
        let center = match node.get("center") {
            Some(c) => vec3_or_attr(c, attrs).ok_or("center 不是三个数/属性引用")?,
            None => [0.0; 3],
        };
        return match prim {
            "extrude" => {
                // 轮廓:profile_csv(相对 app 根;CSV 列 tooth_index,x_mm,y_mm,…)或 profile:[[x,y]…]
                let half_height = num_or_attr(
                    node.get("height").ok_or("extrude 缺 height")?,
                    attrs,
                )
                .ok_or("extrude height 不是数/属性引用")? / 2.0;
                let center_z = match node.get("center") {
                    Some(c) => vec3_or_attr(c, attrs).map(|c| c[2]).unwrap_or(0.0),
                    None => 0.0,
                };
                let points: Vec<(f64, f64)> = if let Some(csv) =
                    node.get("profile_csv").and_then(|v| v.as_str())
                {
                    let path = app_root.join(csv);
                    let text = std::fs::read_to_string(&path)
                        .map_err(|e| format!("extrude:{}:读不到:{e}", path.display()))?;
                    let mut pts = Vec::new();
                    for (li, line) in text.lines().enumerate() {
                        if li == 0 || line.trim().is_empty() {
                            continue; // 表头
                        }
                        let cols: Vec<&str> = line.split(',').collect();
                        if cols.len() < 3 {
                            continue;
                        }
                        // x_mm,y_mm(第 2/3 列;解析失败跳过)
                        if let (Ok(x), Ok(y)) =
                            (cols[1].parse::<f64>(), cols[2].parse::<f64>())
                        {
                            pts.push((x, y));
                        }
                    }
                    if pts.len() < 3 {
                        return Err(format!(
                            "extrude:{csv}:轮廓点 {} 个(<3,CSV 列序应为 tooth_index,x_mm,y_mm,…)",
                            pts.len()
                        ));
                    }
                    pts
                } else if let Some(list) = node.get("profile").and_then(|v| v.as_arr()) {
                    let mut pts = Vec::new();
                    for item in list {
                        let pair = item
                            .as_arr()
                            .ok_or("profile 项必须是 [x,y]")?;
                        pts.push((
                            pair.first().and_then(|v| v.as_f64()).unwrap_or(0.0),
                            pair.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0),
                        ));
                    }
                    if pts.len() < 3 {
                        return Err("extrude profile 点 <3".to_string());
                    }
                    pts
                } else {
                    return Err("extrude 缺 profile_csv / profile".to_string());
                };
                Ok(Sdf::Extrude { points, center_z, half_height })
            }
            "asset-mesh" => {
                // L2:外部网格并入 SDF 域(最近三角形距离+内外判定;近似,声明口径)
                let asset = node
                    .get("asset")
                    .and_then(|v| v.as_str())
                    .ok_or("asset-mesh 缺 asset 路径")?;
                let path = app_root.join(asset);
                let bytes = std::fs::read(&path)
                    .map_err(|e| format!("asset-mesh:{}:读不到:{e}", path.display()))?;
                if bytes.len() < 84 || bytes.len() != 84 + 50 * u32::from_le_bytes([bytes[80], bytes[81], bytes[82], bytes[83]]) as usize {
                    return Err(format!("asset-mesh:{}:不是合法二进制 STL", path.display()));
                }
                let n = u32::from_le_bytes([bytes[80], bytes[81], bytes[82], bytes[83]]) as usize;
                let mut tris = Vec::with_capacity(n);
                let mut off = 84usize;
                for _ in 0..n {
                    off += 12; // 法线
                    let mut t = [[0.0; 3]; 3];
                    for v in 0..3usize {
                        for k in 0..3 {
                            let s = off + v * 12 + k * 4;
                            t[v][k] = f32::from_le_bytes(bytes[s..s + 4].try_into().unwrap()) as f64;
                        }
                    }
                    tris.push(t);
                    off += 36 + 2;
                }
                Ok(Sdf::AssetMesh { tris, label: asset.to_string() })
            }
            "box" => {
                let size =
                    vec3_or_attr(node.get("size").ok_or("box 缺 size")?, attrs)
                        .ok_or("box size 不是三个数/属性引用")?;
                if size.iter().any(|v| *v <= 0.0) {
                    return Err("box size 必须全 > 0".to_string());
                }
                Ok(Sdf::Box { center, half: [size[0] / 2.0, size[1] / 2.0, size[2] / 2.0] })
            }
            "cylinder" => {
                let d = num_or_attr(
                    node.get("diameter").ok_or("cylinder 缺 diameter")?,
                    attrs,
                )
                .ok_or("cylinder diameter 不是数/属性引用")?;
                let h = num_or_attr(
                    node.get("height").ok_or("cylinder 缺 height")?,
                    attrs,
                )
                .ok_or("cylinder height 不是数/属性引用")?;
                if d <= 0.0 || h <= 0.0 {
                    return Err("cylinder diameter/height 必须 > 0".to_string());
                }
                Ok(Sdf::Cylinder { center, radius: d / 2.0, half_height: h / 2.0 })
            }
            "sphere" => {
                let d = num_or_attr(
                    node.get("diameter").ok_or("sphere 缺 diameter")?,
                    attrs,
                )
                .ok_or("sphere diameter 不是数/属性引用")?;
                if d <= 0.0 {
                    return Err("sphere diameter 必须 > 0".to_string());
                }
                Ok(Sdf::Sphere { center, radius: d / 2.0 })
            }
            other => Err(format!("未知原语 {other:?}(封闭词汇:box/cylinder/sphere)")),
        };
    }
    if let Some(op) = node.get("op").and_then(|v| v.as_str()) {
        let a = node.get("a").ok_or("布尔运算缺 a")?;
        let b = node.get("b").ok_or("布尔运算缺 b")?;
        let (sa, sb) = (parse_csg(a, attrs)?, parse_csg(b, attrs)?);
        return match op {
            "union" => Ok(Sdf::Union(Box::new(sa), Box::new(sb))),
            "subtract" => Ok(Sdf::Subtract(Box::new(sa), Box::new(sb))),
            "intersect" => Ok(Sdf::Intersect(Box::new(sa), Box::new(sb))),
            other => Err(format!("未知运算 {other:?}(封闭词汇:union/subtract/intersect)")),
        };
    }
    Err("CSG 节点既无 prim 也无 op(表达式树不合法)".to_string())
}

// ---------------------------------------------------------------------------
// marching tetrahedra(固定 6-tet 剖分;确定性)
// ---------------------------------------------------------------------------

pub struct Mesh {
    /// 顶点(mm,局部坐标系)
    pub vertices: Vec<[f64; 3]>,
    /// 三角形(顶点索引)
    pub tris: Vec<[usize; 3]>,
}

/// 每立方体的 6 个四面体(角点索引;剖分方向固定 ⇒ 全局一致,无二义面)
// 角点约定:0=000 · 1=100 · 2=010 · 3=110 · 4=001 · 5=101 · 6=011 · 7=111
// 剖分 = 6 个四面体共享主对角线 000–111(标准分解;面 diagonal 全局一致 ⇒ 相邻立方体无缝)
const CUBE_TETS: [[usize; 4]; 6] = [
    [0, 1, 3, 7],
    [0, 3, 2, 7],
    [0, 2, 6, 7],
    [0, 6, 4, 7],
    [0, 4, 5, 7],
    [0, 5, 1, 7],
];

/// 2D 多边形符号距离:到最近边的距离;交叉数定内外号(内负外正)
pub fn polygon_sdf2d(points: &[(f64, f64)], px: f64, py: f64) -> f64 {
    let n = points.len();
    let mut best = f64::INFINITY;
    let mut crossings = 0u32;
    for i in 0..n {
        let a = points[i];
        let b = points[(i + 1) % n];
        // 最近距离(线段)
        let ex = b.0 - a.0;
        let ey = b.1 - a.1;
        let wx = px - a.0;
        let wy = py - a.1;
        let len2 = ex * ex + ey * ey;
        let t = if len2 < 1.0e-12 {
            0.0
        } else {
            ((wx * ex + wy * ey) / len2).clamp(0.0, 1.0)
        };
        let dx = px - (a.0 + ex * t);
        let dy = py - (a.1 + ey * t);
        let d = (dx * dx + dy * dy).sqrt();
        if d < best {
            best = d;
        }
        // 交叉数(射线 +x)
        if (a.1 > py) != (b.1 > py) {
            let x_int = a.0 + (py - a.1) * (b.0 - a.0) / (b.1 - a.1);
            if px < x_int {
                crossings += 1;
            }
        }
    }
    let inside = crossings % 2 == 1;
    if inside { -best } else { best }
}

/// 网格 SDF:点到最近三角形距离;符号 = 射线交叉奇偶(沿 +x;近似,开放网格符号不可靠 ⇒ 文档声明)
pub fn mesh_sdf(tris: &[[[f64; 3]; 3]], p: [f64; 3]) -> f64 {
    // 固定微小 z 抖动(确定性 ε):避免射线起点恰落在网格三角剖分的对角线/顶点上
    //   ⇒ 奇偶计数的简并破缺(E1–E6 同族的"固定偏移"口径,非随机)
    let p = [p[0], p[1], p[2] + 1.3e-5];
    let mut best = f64::INFINITY;
    let mut crossings = 0u32;
    for t in tris {
        let (a, b, c) = (t[0], t[1], t[2]);
        // 最近距离:面投影(重心在三角形内)否则三边线段最近
        let ab = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
        let ac = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
        let ap = [p[0] - a[0], p[1] - a[1], p[2] - a[2]];
        let n = [
            ab[1] * ac[2] - ab[2] * ac[1],
            ab[2] * ac[0] - ab[0] * ac[2],
            ab[0] * ac[1] - ab[1] * ac[0],
        ];
        let nlen = (n[0] * n[0] + n[1] * n[1] + n[2] * n[2]).sqrt().max(1e-12);
        let nn = [n[0] / nlen, n[1] / nlen, n[2] / nlen];
        let dist_plane =
            (ap[0] * nn[0] + ap[1] * nn[1] + ap[2] * nn[2]).abs();
        let proj = [
            p[0] - nn[0] * (ap[0] * nn[0] + ap[1] * nn[1] + ap[2] * nn[2]),
            p[1] - nn[1] * (ap[0] * nn[0] + ap[1] * nn[1] + ap[2] * nn[2]),
            p[2] - nn[2] * (ap[0] * nn[0] + ap[1] * nn[1] + ap[2] * nn[2]),
        ];
        let s1 = ((b[0] - a[0]) * (proj[1] - a[1]) - (b[1] - a[1]) * (proj[0] - a[0])) <= 0.0;
        let s2 = ((c[0] - b[0]) * (proj[1] - b[1]) - (c[1] - b[1]) * (proj[0] - b[0])) <= 0.0;
        let s3 = ((a[0] - c[0]) * (proj[1] - c[1]) - (a[1] - c[1]) * (proj[0] - c[0])) <= 0.0;
        let in_tri = (s1 && s2 && s3) || (!s1 && !s2 && !s3);
        let d = if in_tri {
            dist_plane
        } else {
            let mut m = f64::INFINITY;
            for (u, w) in [(a, b), (b, c), (c, a)] {
                let ex = w[0] - u[0];
                let ey = w[1] - u[1];
                let ez = w[2] - u[2];
                let wx = p[0] - u[0];
                let wy = p[1] - u[1];
                let wz = p[2] - u[2];
                let l2 = ex * ex + ey * ey + ez * ez;
                let t = if l2 < 1e-12 {
                    0.0
                } else {
                    ((wx * ex + wy * ey + wz * ez) / l2).clamp(0.0, 1.0)
                };
                let dx = p[0] - (u[0] + ex * t);
                let dy = p[1] - (u[1] + ey * t);
                let dz = p[2] - (u[2] + ez * t);
                m = m.min((dx * dx + dy * dy + dz * dz).sqrt());
            }
            m
        };
        if d < best {
            best = d;
        }
        // 交叉计数:沿 +x 射线,yz 平面投影 —— **按三角形计**(投影三角形包含射线 (y,z)
        //   ⇒ 该三角形覆盖射线一次;共享边不重复计)
        let a2 = (a[1], a[2]);
        let b2 = (b[1], b[2]);
        let c2 = (c[1], c[2]);
        let p2 = (p[1], p[2]);
        let s1 = ((b2.0 - a2.0) * (p2.1 - a2.1) - (b2.1 - a2.1) * (p2.0 - a2.0)) <= 0.0;
        let s2 = ((c2.0 - b2.0) * (p2.1 - b2.1) - (c2.1 - b2.1) * (p2.0 - b2.0)) <= 0.0;
        let s3 = ((a2.0 - c2.0) * (p2.1 - c2.1) - (a2.1 - c2.1) * (p2.0 - c2.0)) <= 0.0;
        if (s1 && s2 && s3) || (!s1 && !s2 && !s3) {
            // 射线正向判定:交点 x = p.x + t_hit,t_hit = −(ap·nn)/nn.x ⇒ 只计 t_hit > 0 的命中
            let sdp = ap[0] * nn[0] + ap[1] * nn[1] + ap[2] * nn[2];
            let t_hit = if nn[0].abs() > 1e-12 { -sdp / nn[0] } else { f64::INFINITY };
            if t_hit > 1.0e-9 {
                crossings += 1;
            }
        }
    }
    let inside = crossings % 2 == 1;
    if inside { -best } else { best }
}

/// 网格 SDF:点到最近三角形距离;符号 = 射线交叉奇偶(沿 +x;近似,开放网格符号不可靠 ⇒ 文档声明)

fn mesh_pts(vertices: &[[f64; 3]], t: &[usize; 3]) -> [[f64; 3]; 3] {
    [vertices[t[0]], vertices[t[1]], vertices[t[2]]]
}
fn face_normal(pts: &[[f64; 3]; 3]) -> [f64; 3] {
    let ab = [pts[1][0] - pts[0][0], pts[1][1] - pts[0][1], pts[1][2] - pts[0][2]];
    let ac = [pts[2][0] - pts[0][0], pts[2][1] - pts[0][1], pts[2][2] - pts[0][2]];
    [
        ab[1] * ac[2] - ab[2] * ac[1],
        ab[2] * ac[0] - ab[0] * ac[2],
        ab[0] * ac[1] - ab[1] * ac[0],
    ]
}
fn face_center(pts: &[[f64; 3]; 3]) -> [f64; 3] {
    [
        (pts[0][0] + pts[1][0] + pts[2][0]) / 3.0,
        (pts[0][1] + pts[1][1] + pts[2][1]) / 3.0,
        (pts[0][2] + pts[1][2] + pts[2][2]) / 3.0,
    ]
}
fn sdf_grad(sdf: &Sdf, p: [f64; 3]) -> [f64; 3] {
    let e = 1.0e-4;
    [
        (sdf.eval([p[0] + e, p[1], p[2]]) - sdf.eval([p[0] - e, p[1], p[2]])) / (2.0 * e),
        (sdf.eval([p[0], p[1] + e, p[2]]) - sdf.eval([p[0], p[1] - e, p[2]])) / (2.0 * e),
        (sdf.eval([p[0], p[1], p[2] + e]) - sdf.eval([p[0], p[1], p[2] - e])) / (2.0 * e),
    ]
}

/// 网格化:`resolution` = 最长轴的采样段数(观测旋钮)。
pub fn polygonize(sdf: &Sdf, resolution: u32) -> Result<Mesh, String> {
    if resolution < 4 || resolution > 4096 {
        return Err(format!(
            "resolution = {resolution} 超出 [4, 4096](观测旋钮;分辨率换精度)"
        ));
    }
    let (lo, hi) = sdf.domain();
    let ext = [
        (hi[0] - lo[0]).max(1.0e-9),
        (hi[1] - lo[1]).max(1.0e-9),
        (hi[2] - lo[2]).max(1.0e-9),
    ];
    let max_axis = ext[0].max(ext[1]).max(ext[2]);
    let n0 = ((ext[0] / max_axis) * resolution as f64).round().max(1.0) as usize;
    let n1 = ((ext[1] / max_axis) * resolution as f64).round().max(1.0) as usize;
    let n2 = ((ext[2] / max_axis) * resolution as f64).round().max(1.0) as usize;
    let (nx, ny, nz) = (n0, n1, n2);
    let cell = [ext[0] / nx as f64, ext[1] / ny as f64, ext[2] / nz as f64];
    let idx = |x: usize, y: usize, z: usize| (z * (ny + 1) + y) * (nx + 1) + x;
    let mut values = vec![0.0f64; (nx + 1) * (ny + 1) * (nz + 1)];
    for z in 0..=nz {
        for y in 0..=ny {
            for x in 0..=nx {
                let p = [
                    lo[0] + x as f64 * cell[0],
                    lo[1] + y as f64 * cell[1],
                    lo[2] + z as f64 * cell[2],
                ];
                values[idx(x, y, z)] = sdf.eval(p);
            }
        }
    }
    let inside = |i: usize| values[i] < 0.0;
    // Surface Nets(对偶顶点;固定 12 边遍历,确定性):
    //   ① 每个符号变化的 cell ⇒ 一个顶点 = 12 条 cell 边的等值点均值(局部坐标)
    //   ② 每条符号变化的网格边 ⇒ 其周围 4 个 cell 的顶点连成 quad(2 tri;方向按符号定)
    let cell_vertex: Vec<Option<[f64; 3]>> = {
        let mut v = vec![None; nx * ny * nz];
        for z in 0..nz {
            for y in 0..ny {
                for x in 0..nx {
                    let c000 = idx(x, y, z);
                    let c100 = idx(x + 1, y, z);
                    let c010 = idx(x, y + 1, z);
                    let c110 = idx(x + 1, y + 1, z);
                    let c001 = idx(x, y, z + 1);
                    let c101 = idx(x + 1, y, z + 1);
                    let c011 = idx(x, y + 1, z + 1);
                    let c111 = idx(x + 1, y + 1, z + 1);
                    let cs = [c000, c100, c010, c110, c001, c101, c011, c111];
                    let sign_change = (0..8).any(|k| inside(cs[k]) != inside(cs[0]));
                    if !sign_change {
                        continue;
                    }
                    // 12 条 cell 边的等值点均值
                    let edges = [
                        [c000, c100], [c000, c010], [c000, c001],
                        [c100, c110], [c100, c101],
                        [c010, c110], [c010, c011],
                        [c110, c111],
                        [c001, c101], [c001, c011],
                        [c101, c111],
                        [c011, c111],
                    ];
                    let mut acc = [0.0; 3];
                    let mut n = 0.0;
                    let base = [
                        lo[0] + x as f64 * cell[0],
                        lo[1] + y as f64 * cell[1],
                        lo[2] + z as f64 * cell[2],
                    ];
                    for e in &edges {
                        let (a, b) = (e[0], e[1]);
                        if inside(a) != inside(b) {
                            let pa = corner_pos_grid(a, nx, ny, nz, lo, cell);
                            let pb = corner_pos_grid(b, nx, ny, nz, lo, cell);
                            let (da, db) = (values[a], values[b]);
                            let t = if (db - da).abs() < 1e-12 {
                                0.5
                            } else {
                                (-da / (db - da)).clamp(0.0, 1.0)
                            };
                            for k in 0..3 {
                                acc[k] += pa[k] + (pb[k] - pa[k]) * t - base[k];
                            }
                            n += 1.0;
                        }
                    }
                    if n > 0.0 {
                        v[z * ny * nx + y * nx + x] = Some([
                            base[0] + acc[0] / n,
                            base[1] + acc[1] / n,
                            base[2] + acc[2] / n,
                        ]);
                    }
                }
            }
        }
        v
    };
    let cv = |x: usize, y: usize, z: usize| -> Option<[f64; 3]> {
        if x >= nx || y >= ny || z >= nz {
            return None;
        }
        cell_vertex[z * ny * nx + y * nx + x]
    };
    let mut cell_vi = vec![usize::MAX; nx * ny * nz];
    let mut vi = 0usize;
    for z in 0..nz {
        for y in 0..ny {
            for x in 0..nx {
                if cv(x, y, z).is_some() {
                    cell_vi[z * ny * nx + y * nx + x] = vi;
                    vi += 1;
                }
            }
        }
    }
    let mut vertices: Vec<[f64; 3]> = Vec::new();
    let mut tris: Vec<[usize; 3]> = Vec::new();
    for z in 0..nz {
        for y in 0..ny {
            for x in 0..nx {
                if let Some(p) = cv(x, y, z) {
                    vertices.push(p);
                }
            }
        }
    }
    // 直接建立 cell → 顶点索引表(与上面同序)
    let mut cell_vi = vec![usize::MAX; nx * ny * nz];
    let mut n = 0usize;
    for z in 0..nz {
        for y in 0..ny {
            for x in 0..nx {
                if cv(x, y, z).is_some() {
                    cell_vi[z * ny * nx + y * nx + x] = n;
                    n += 1;
                }
            }
        }
    }
    // 符号变化的网格边 ⇒ 4 相邻 cell 的 quad
    let emit = |quad: [usize; 4], _material_low: bool, tris: &mut Vec<[usize; 3]>| {
        // 方向:用 SDF 梯度(指向材料外)统一校正每个 quad 的绕向
        //   (逐轴的符号规则会因 quad 环序随轴而变 ⇒ 一半面反向 ⇒ 签名体积抵消)
        let mut f1 = [quad[0], quad[1], quad[2]];
        let mut f2 = [quad[0], quad[2], quad[3]];
        let c = [
            (vertices[f1[0]][0] + vertices[f2[1]][0]) / 2.0,
            (vertices[f1[0]][1] + vertices[f2[1]][1]) / 2.0,
            (vertices[f1[0]][2] + vertices[f2[1]][2]) / 2.0,
        ];
        let n = face_normal(&[vertices[f1[0]], vertices[f1[1]], vertices[f1[2]]]);
        let g = sdf_grad(sdf, c);
        if n[0] * g[0] + n[1] * g[1] + n[2] * g[2] < 0.0 {
            f1.swap(1, 2);
            f2.swap(1, 2);
        }
        tris.push(f1);
        tris.push(f2);
    };
    let mut dbg = [0usize; 6]; // [x_emit,x_skip,y_emit,y_skip,z_emit,z_skip]
    // x 方向边:(x→x+1, y, z);四 cell:(x,y,z),(x,y-1,z),(x,y,z-1),(x,y-1,z-1) 的环绕序
    for z in 0..=nz {
        for y in 0..=ny {
            for x in 0..nx {
                let a = idx(x, y, z);
                let b = idx(x + 1, y, z);
                if inside(a) == inside(b) {
                    continue;
                }
                let material_low = inside(a);
                let mut q = [usize::MAX; 4];
                let mut ok = true;
                for (slot, (cy, cz)) in [
                    (0usize, (y, z)),
                    (1usize, (y.wrapping_sub(1), z)),
                    (2usize, (y.wrapping_sub(1), z.wrapping_sub(1))),
                    (3usize, (y, z.wrapping_sub(1))),
                ]
                .iter()
                {
                    if *cy == usize::MAX || *cz == usize::MAX || *cy >= ny || *cz >= nz {
                        ok = false;
                        break;
                    }
                    match cv(x, *cy, *cz) {
                        Some(_) => {
                            q[*slot] = cell_vi[*cz * ny * nx + *cy * nx + x];
                        }
                        None => {
                            ok = false;
                            break;
                        }
                    }
                }
                if ok {
                    dbg[0]+=1;
                    emit(q, material_low, &mut tris);
                } else {
                    dbg[1]+=1;
                }
            }
        }
    }
    // y 方向边:(x, y→y+1, z);四 cell:(x,y,z),(x-1,y,z),(x,y,z-1),(x-1,y,z-1)
    for z in 0..=nz {
        for y in 0..ny {
            for x in 0..=nx {
                let a = idx(x, y, z);
                let b = idx(x, y + 1, z);
                if inside(a) == inside(b) {
                    continue;
                }
                let material_low = inside(a);
                let mut q = [usize::MAX; 4];
                let mut ok = true;
                for (slot, (cx, cz)) in [
                    (0usize, (x, z)),
                    (1usize, (x.wrapping_sub(1), z)),
                    (2usize, (x.wrapping_sub(1), z.wrapping_sub(1))),
                    (3usize, (x, z.wrapping_sub(1))),
                ]
                .iter()
                {
                    if *cx == usize::MAX || *cz == usize::MAX || *cx >= nx || *cz >= nz {
                        ok = false;
                        break;
                    }
                    match cv(*cx, y, *cz) {
                        Some(_) => {
                            q[*slot] = cell_vi[*cz * ny * nx + y * nx + *cx];
                        }
                        None => {
                            ok = false;
                            break;
                        }
                    }
                }
                if ok {
                    dbg[2]+=1;
                    emit(q, material_low, &mut tris);
                } else {
                    dbg[3]+=1;
                }
            }
        }
    }
    // z 方向边:(x, y, z→z+1);四 cell:(x,y,z),(x,y-1,z),(x-1,y,z),(x-1,y-1,z)
    for z in 0..nz {
        for y in 0..=ny {
            for x in 0..=nx {
                let a = idx(x, y, z);
                let b = idx(x, y, z + 1);
                if inside(a) == inside(b) {
                    continue;
                }
                let material_low = inside(a);
                let mut q = [usize::MAX; 4];
                let mut ok = true;
                for (slot, (cx, cy)) in [
                    (0usize, (x, y)),
                    (1usize, (x.wrapping_sub(1), y)),
                    (2usize, (x.wrapping_sub(1), y.wrapping_sub(1))),
                    (3usize, (x, y.wrapping_sub(1))),
                ]
                .iter()
                {
                    if *cx == usize::MAX || *cy == usize::MAX || *cx >= nx || *cy >= ny {
                        ok = false;
                        break;
                    }
                    match cv(*cx, *cy, z) {
                        Some(_) => {
                            q[*slot] = cell_vi[z * ny * nx + *cy * nx + *cx];
                        }
                        None => {
                            ok = false;
                            break;
                        }
                    }
                }
                if ok {
                    dbg[4]+=1;
                    emit(q, material_low, &mut tris);
                } else {
                    dbg[5]+=1;
                }
            }
        }
    }
    if std::env::var("GEO_DEBUG").is_ok() {
        eprintln!(
            "debug dirs emit x={} y={} z={} · skip x={} y={} z={}",
            dbg[0], dbg[2], dbg[4], dbg[1], dbg[3], dbg[5]
        );
        eprintln!(
            "debug: nx,ny,nz=({nx},{ny},{nz}) · tris={} · verts={}",
            tris.len(),
            vertices.len()
        );
    }
    // 空等值面 = 合法结果(P13 布尔量化:干涉体积 0 是有效语义,不是错误)
    Ok(Mesh { vertices, tris })
}

fn corner_pos_grid(
    i: usize,
    nx: usize,
    ny: usize,
    nz: usize,
    lo: [f64; 3],
    cell: [f64; 3],
) -> [f64; 3] {
    let _ = nz;
    let x = i % (nx + 1);
    let y = (i / (nx + 1)) % (ny + 1);
    let z = i / ((nx + 1) * (ny + 1));
    [
        lo[0] + x as f64 * cell[0],
        lo[1] + y as f64 * cell[1],
        lo[2] + z as f64 * cell[2],
    ]
}

pub mod step;
pub use step::{write_step, SolidInfo, SolidOut};

pub fn volume_and_area(mesh: &Mesh) -> (f64, f64) {
    let mut vol = 0.0;
    let mut area = 0.0;
    for t in &mesh.tris {
        let a = mesh.vertices[t[0]];
        let b = mesh.vertices[t[1]];
        let c = mesh.vertices[t[2]];
        let ab = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
        let ac = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
        let cr = [
            ab[1] * ac[2] - ab[2] * ac[1],
            ab[2] * ac[0] - ab[0] * ac[2],
            ab[0] * ac[1] - ab[1] * ac[0],
        ];
        area += 0.5 * (cr[0] * cr[0] + cr[1] * cr[1] + cr[2] * cr[2]).sqrt();
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1])
            + a[1] * (b[2] * c[0] - b[0] * c[2])
            + a[2] * (b[0] * c[1] - b[1] * c[0]))
            / 6.0;
    }
    (vol.abs(), area)
}
