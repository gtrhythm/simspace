//! `gi` —— **单弹射全局光照**(L2 的"多次弹射"第一块)。
//!
//! ## 口径(与渲染侧纪律对齐)
//!
//! · **后处理,只改 RGB** ⇒ 深度与掩码一个字节不动 ⇒ 反查链(I5)与结论隔离(I4)不破;
//! · **确定性**:半球采样方向来自固定 Halton 序列 ⇒ 同输入同输出;
//! · **旋钮门控**:`--gi-samples 0`(缺省)⇒ 一个字节都不影响(旧行为);
//! · **诚实的近似**:只算**一跳**间接光;命中点的直接光用"无阴影的 Lambert 代理"
//!   (不做二次阴影测试 ⇒ 便宜;代价是间接光里不含投影,记进文档)。
//!
//! ## 估计量(为什么是"乘 albedo"而不是"乘 cos/pdf")
//!
//! 余弦加权采样:pdf = cosθ/π;贡献 = f_r·L_i·cosθ / pdf = (ρ/π)·L_i·cosθ·(π/cosθ) = **ρ·L_i**。
//! ⇒ 每个样本就是"命中点的直接光 × 自己的 albedo",平均即可。

use crate::light::Tri;

/// **GI 场景**:三角面 + 每面的**线性基色**(反弹时"被照的是什么颜色"⇒ 颜色渗透的来源)。
///
/// ★ **按件分组 + 包围球**:射线先测件级包围球,整件跳过 ⇒ 大部分射线不用扫三角形。
///   (分组 = 收集时的"件"边界;性能实测:不加 ⇒ 单帧 ~2 分钟,加 ⇒ 快一个量级以上。)
pub struct GiScene {
    pub triangles: Vec<Tri>,
    /// 与 `triangles` 一一对应的基色(0…255 显示值;用前按色彩管理解码由调用方决定)。
    pub albedos: Vec<[u8; 3]>,
    /// 三角形边的预计算(与 `triangles` 一一对应)⇒ 每条射线省两次减法与又乘。
    edges: Vec<[[f64; 3]; 2]>,
    /// ★ 平面预计算:`(法线, n·a)` ⇒ 每条射线先算 t = (d0 − n·o)/(n·dir),
    ///   越过 best_t 的三角形**连重心坐标都不用算**(实测再省 ~3×)。
    planes: Vec<([f64; 3], f64)>,
    /// 包围球:`(起始, 结束(不含), 球心, 半径平方)`;球心/半径按组内三角面顶点的包围盒。
    groups: Vec<(usize, usize, [f64; 3], f64)>,
    /// 当前组的起始下标(`begin_group` 记)。
    group_start: Option<usize>,
}

impl GiScene {
    pub fn empty() -> GiScene {
        GiScene {
            triangles: Vec::new(),
            albedos: Vec::new(),
            edges: Vec::new(),
            planes: Vec::new(),
            groups: Vec::new(),
            group_start: None,
        }
    }

    /// 记一个**组**的起点(每个"件"一个组;组内三角面连续存放)。
    pub fn begin_group(&mut self) {
        self.group_start = Some(self.triangles.len());
    }

    /// 结束当前组 ⇒ 算包围球。
    pub fn end_group(&mut self) {
        let start = match self.group_start.take() {
            Some(start) if start < self.triangles.len() => start,
            _ => return, // 空组 ⇒ 不记(免得包围球退化)
        };
        let end = self.triangles.len();
        // 包围盒 ⇒ 球心 + 半径。
        let mut min = [f64::INFINITY; 3];
        let mut max = [f64::NEG_INFINITY; 3];
        for triangle in &self.triangles[start..end] {
            for vertex in [triangle.a, triangle.b, triangle.c] {
                for axis in 0..3 {
                    min[axis] = min[axis].min(vertex[axis]);
                    max[axis] = max[axis].max(vertex[axis]);
                }
            }
        }
        let center = [
            (min[0] + max[0]) * 0.5,
            (min[1] + max[1]) * 0.5,
            (min[2] + max[2]) * 0.5,
        ];
        // 半径按"最远顶点到球心"(含 1% 余量 ⇒ 浮点别把贴边的射线漏掉)。
        let mut radius_sq = 0.0_f64;
        for triangle in &self.triangles[start..end] {
            for vertex in [triangle.a, triangle.b, triangle.c] {
                let d = [
                    vertex[0] - center[0],
                    vertex[1] - center[1],
                    vertex[2] - center[2],
                ];
                radius_sq = radius_sq.max(dot(d, d));
            }
        }
        self.groups.push((start, end, center, radius_sq * 1.02));
    }

    pub fn push(&mut self, triangle: Tri, albedo: [u8; 3]) {
        let edges = [
            [triangle.b[0] - triangle.a[0], triangle.b[1] - triangle.a[1], triangle.b[2] - triangle.a[2]],
            [triangle.c[0] - triangle.a[0], triangle.c[1] - triangle.a[1], triangle.c[2] - triangle.a[2]],
        ];
        // 平面:法线 = e1×e2(单位化),d0 = n·a。
        let n = cross(edges[0], edges[1]);
        let length = (n[0] * n[0] + n[1] * n[1] + n[2] * n[2]).sqrt();
        let n = if length > 1.0e-12 {
            [n[0] / length, n[1] / length, n[2] / length]
        } else {
            [0.0, 0.0, 0.0]
        };
        let d0 = n[0] * triangle.a[0] + n[1] * triangle.a[1] + n[2] * triangle.a[2];
        self.triangles.push(triangle);
        self.albedos.push(albedo);
        self.edges.push(edges);
        self.planes.push((n, d0));
    }

    pub fn is_empty(&self) -> bool {
        self.triangles.is_empty()
    }
}

/// **最近命中**(Möller–Trumbore,带参数 t ⇒ 取最近的那个)。
///
/// 返回 `(t, 命中点, 面法线, 面基色)`;没命中 ⇒ `None`。
pub fn nearest_hit(
    origin: [f64; 3],
    direction: [f64; 3],
    scene: &GiScene,
) -> Option<(f64, [f64; 3], [f64; 3], [u8; 3])> {
    let mut best: Option<(f64, usize)> = None;
    // ★ 有分组 ⇒ 先测**件级包围球**(便宜),整组跳过;没分组 ⇒ 扫全部(旧构造路径)。
    let ranges: Vec<(usize, usize)> = if scene.groups.is_empty() {
        if scene.triangles.is_empty() {
            Vec::new()
        } else {
            vec![(0, scene.triangles.len())]
        }
    } else {
        Vec::with_capacity(scene.groups.len())
    };
    let mut candidate_ranges = ranges;
    for &(start, end, center, radius_sq) in &scene.groups {
        // 球剔除:射线起点到球心;若射线不与球相交、或球完全在"已命中的更近距离"之后 ⇒ 跳过。
        let oc = [
            origin[0] - center[0],
            origin[1] - center[1],
            origin[2] - center[2],
        ];
        let b = dot(oc, direction);
        let c0 = dot(oc, oc) - radius_sq;
        let disc = b * b - c0;
        if disc < 0.0 {
            continue; // 射线不经过这个球
        }
        let sqrt_disc = disc.sqrt();
        let t_near = -b - sqrt_disc;
        let t_far = -b + sqrt_disc;
        // 球完全在射线背后,或比现有命中更远 ⇒ 跳过(对逐面测试的粗剔除)。
        if t_far < 1.0e-4 {
            continue;
        }
        if let Some((bt, _)) = best {
            if t_near > bt {
                continue;
            }
        }
        candidate_ranges.push((start, end));
    }
    for (start, end) in &candidate_ranges {
        for index in *start..*end {
            // ★ 平面预剔除(tolerance 1e-9 ⇒ 浮点上几乎并列的命中不会被"换人" ⇒ 结果与
            //   纯 MT 完全一致;这是性能优化不是精度让步)。
            let (pn, pd0) = scene.planes[index];
            let denom = dot(pn, direction);
            if denom.abs() < 1.0e-12 {
                continue;
            }
            let t_plane = (pd0 - (pn[0] * origin[0] + pn[1] * origin[1] + pn[2] * origin[2])) / denom;
            if t_plane <= 1.0e-4 - 1.0e-9 || best.map(|(bt, _)| t_plane >= bt + 1.0e-9).unwrap_or(false) {
                continue;
            }
            let edge1 = scene.edges[index][0];
            let edge2 = scene.edges[index][1];
            let triangle = &scene.triangles[index];
        let p = [
            direction[1] * edge2[2] - direction[2] * edge2[1],
            direction[2] * edge2[0] - direction[0] * edge2[2],
            direction[0] * edge2[1] - direction[1] * edge2[0],
        ];
        let det = edge1[0] * p[0] + edge1[1] * p[1] + edge1[2] * p[2];
        if det.abs() < 1.0e-12 {
            continue;
        }
        let inv = 1.0 / det;
        let s = [
            origin[0] - triangle.a[0],
            origin[1] - triangle.a[1],
            origin[2] - triangle.a[2],
        ];
        let u = (s[0] * p[0] + s[1] * p[1] + s[2] * p[2]) * inv;
        if !(0.0..=1.0).contains(&u) {
            continue;
        }
        let q = [
            s[1] * edge1[2] - s[2] * edge1[1],
            s[2] * edge1[0] - s[0] * edge1[2],
            s[0] * edge1[1] - s[1] * edge1[0],
        ];
        let v = (direction[0] * q[0] + direction[1] * q[1] + direction[2] * q[2]) * inv;
        if v < 0.0 || u + v > 1.0 {
            continue;
        }
        let t = (edge2[0] * q[0] + edge2[1] * q[1] + edge2[2] * q[2]) * inv;
        if t > 1.0e-4 && best.map(|(bt, _)| t < bt).unwrap_or(true) {
            best = Some((t, index));
        }
        }
    }
    let (t, index) = best?;
    let triangle = &scene.triangles[index];
    // 面法线(几何法线,已按构造保证指向外侧的约定与收集侧一致)。
    let normal = crate::shade::triangle_normal(triangle.a, triangle.b, triangle.c);
    let point = [
        origin[0] + direction[0] * t,
        origin[1] + direction[1] * t,
        origin[2] + direction[2] * t,
    ];
    Some((t, point, normal, scene.albedos[index]))
}

/// **固定 Halton 序列**(base 2 / 3)—— 确定性低差异序列(不用随机数 ⇒ 可复现)。
fn halton(index: usize, base: u32) -> f64 {
    let mut f = 1.0_f64;
    let mut result = 0.0_f64;
    let mut i = index as u32 + 1; // 1 起(0 会全 0)
    while i > 0 {
        f /= base as f64;
        result += f * (i % base) as f64;
        i /= base;
    }
    result
}

/// **余弦加权半球方向**(切空间;确定性)。
///
/// ★ `offset` ≠ 0 ⇒ Halton 序列整体前移 ⇒ 每个像素用序列的不同段(**确定性抖动**入口;
///   0 = 旧行为)。同一像素同一偏移 ⇒ 仍逐字节可复现。
pub fn hemisphere_dirs(normal: [f64; 3], samples: usize, offset: usize) -> Vec<[f64; 3]> {
    // 切空间基(与 SSAO 同一套构造:法线接近 z 轴时换 x 轴构造切线)。
    let n = normal;
    let tangent = if n[0].abs() < 0.9 {
        let t = cross(n, [1.0, 0.0, 0.0]);
        normalize(t)
    } else {
        let t = cross(n, [0.0, 1.0, 0.0]);
        normalize(t)
    };
    let bitangent = cross(n, tangent);
    (0..samples)
        .map(|k| {
            let u1 = halton(k + offset, 2);
            let u2 = halton(k + offset, 3);
            // 余弦加权:φ = 2π·u2,cosθ = √(1−u1),sinθ = √(u1)。
            let phi = std::f64::consts::TAU * u2;
            let r = u1.sqrt();
            let local = [r * phi.cos(), r * phi.sin(), (1.0_f64 - u1).max(0.0).sqrt()];
            normalize([
                tangent[0] * local[0] + bitangent[0] * local[1] + n[0] * local[2],
                tangent[1] * local[0] + bitangent[1] * local[1] + n[1] * local[2],
                tangent[2] * local[0] + bitangent[2] * local[1] + n[2] * local[2],
            ])
        })
        .collect()
}

fn cross(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}

fn normalize(v: [f64; 3]) -> [f64; 3] {
    let length = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt();
    if length <= 0.0 || !length.is_finite() {
        return v;
    }
    [v[0] / length, v[1] / length, v[2] / length]
}

/// **命中点的直接光代理**(无阴影 Lambert:直射 + 环境光)。
///
/// ★ 无阴影 ⇒ 便宜(不再打射线);间接光因此**不含投影** —— 诚实近似,不是完整解。
pub fn direct_proxy(
    albedo: [u8; 3],
    normal: [f64; 3],
    light_dir: [f64; 3],
    light_intensity: f64,
    ambient: f64,
) -> [f64; 3] {
    let n_dot_l = dot(normal, light_dir).max(0.0);
    [
        albedo[0] as f64 / 255.0 * (n_dot_l * light_intensity + ambient),
        albedo[1] as f64 / 255.0 * (n_dot_l * light_intensity + ambient),
        albedo[2] as f64 / 255.0 * (n_dot_l * light_intensity + ambient),
    ]
}

fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn nearest_hit_finds_closest_triangle() {
        let mut scene = GiScene::empty();
        // 远面(z=2)先给,近面(z=1)后给 ⇒ 最近命中必须取 z=1。
        scene.push(Tri::new([0.0, 0.0, 2.0], [1.0, 0.0, 2.0], [0.0, 1.0, 2.0]), [255, 0, 0]);
        scene.push(Tri::new([0.0, 0.0, 1.0], [1.0, 0.0, 1.0], [0.0, 1.0, 1.0]), [0, 255, 0]);
        let (t, _, _, albedo) = nearest_hit([0.3, 0.3, 0.0], [0.0, 0.0, 1.0], &scene).unwrap();
        assert!((t - 1.0).abs() < 1.0e-9, "应命中 z=1,t={t}");
        assert_eq!(albedo, [0, 255, 0]);
        // 背着打 ⇒ 没命中。
        assert!(nearest_hit([0.3, 0.3, 2.0], [0.0, 0.0, 1.0], &scene).is_none());
    }

    #[test]
    fn hemisphere_dirs_are_deterministic_and_above_surface() {
        let dirs_a = hemisphere_dirs([0.0, 0.0, 1.0], 8, 0);
        let dirs_b = hemisphere_dirs([0.0, 0.0, 1.0], 8, 0);
        assert_eq!(dirs_a, dirs_b, "固定序列 ⇒ 两次调用相同");
        assert_eq!(dirs_a.len(), 8);
        for d in &dirs_a {
            assert!(d[2] >= -1.0e-9, "余弦加权 ⇒ z ≥ 0(半球)");
            assert!((dot(*d, *d) - 1.0).abs() < 1.0e-9, "应单位化");
        }
    }

    /// ★ **确定性抖动**:偏移 ≠ 0 ⇒ 序列换段(方向确实变了),但仍单位化、仍在半球、可复现。
    #[test]
    fn hemisphere_offset_shifts_sample_set() {
        let base = hemisphere_dirs([0.0, 0.0, 1.0], 8, 0);
        let shifted = hemisphere_dirs([0.0, 0.0, 1.0], 8, 17);
        assert_ne!(base, shifted, "偏移应当换掉采样段(打散固定图案)");
        for d in &shifted {
            assert!(d[2] >= -1.0e-9);
            assert!((dot(*d, *d) - 1.0).abs() < 1.0e-9);
        }
        assert_eq!(shifted, hemisphere_dirs([0.0, 0.0, 1.0], 8, 17), "同一偏移可复现");
    }
}
