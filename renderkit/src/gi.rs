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

/// ★ **近平面容差**:射线起点离命中点太近 ⇒ 视为没命中(与光栅化的近裁剪同一口径)。
const EPS_T_MIN: f64 = 1.0e-4;
/// ★ **并列容差**:浮点上几乎并列的命中**不许换人**(否则画面逐位漂移;实测踩到过)。
///   —— 这个容差同时是"顺序无关性"的依据:被它跳过的三角形一定**更远** ⇒ 谁先被看到不影响结果。
const EPS_TIE: f64 = 1.0e-9;
/// ★ **退化判据**:法线与射线几乎平行 ⇒ 平面求交没有意义。
const EPS_DEGENERATE: f64 = 1.0e-12;

/// **GI 场景**:三角面 + 每面的**线性基色**(反弹时"被照的是什么颜色"⇒ 颜色渗透的来源)。
///
/// ★ **按件分组 + 包围球**:射线先测件级包围球,整件跳过 ⇒ 大部分射线不用扫三角形。
///   (分组 = 收集时的"件"边界;性能实测:不加 ⇒ 单帧 ~2 分钟,加 ⇒ 快一个量级以上。)
/// ★ **BVH**(G1):`build_bvh()` 之后射线走**空间加速结构**(SAH 划分)⇒ 与线性扫**逐位一致**
///   (见 `nearest_hit_bvh` 的口径说明),但三角面多一个量级时快得多。
/// ★ G2:路径追踪器(`pt.rs`)把几何整份搬进自己的结构 ⇒ 这里给一份**可克隆/可打印**的实现
///   (只加 derive ⇒ 不改任何行为)。
#[derive(Clone, Debug)]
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
    /// ★ **BVH**(G1):建了就走加速结构;没建就走线性扫(旧路径)。
    bvh: Option<Bvh>,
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
            bvh: None,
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
        // ★ 加了面 ⇒ 旧的 BVH 作废(必须重建,否则查到的是老几何)。
        self.bvh = None;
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

    /// ★ **建 BVH**(SAH 划分)—— 建完射线查询走**空间加速结构**。
    ///
    /// · 与线性扫**逐位一致**(口径见 `nearest_hit_bvh`);
    /// · `push()` 之后必须重建(加面会让旧树作废);
    /// · 建树是**确定性**的(同样的三角面 ⇒ 同样的树)⇒ 可复现。
    pub fn build_bvh(&mut self) {
        self.bvh = Some(Bvh::build(&self.triangles));
    }

    /// 有没有 BVH(诊断用)。
    pub fn has_bvh(&self) -> bool {
        self.bvh.is_some()
    }

    /// BVH 的节点数(诊断用:看它有没有真的把场景切小)。
    pub fn bvh_nodes(&self) -> usize {
        self.bvh.as_ref().map(|bvh| bvh.nodes.len()).unwrap_or(0)
    }
}

/// **最近命中**(Möller–Trumbore,带参数 t ⇒ 取最近的那个)—— ★ **线性扫(基准实现)**。
///
/// 返回 `(t, 命中点, 面法线, 面基色)`;没命中 ⇒ `None`。
///
/// ★ 它是**基准**:BVH 版本(`nearest_hit_bvh`)必须与它**逐位一致**(G1 的对拍机检守着)。
pub fn nearest_hit(
    origin: [f64; 3],
    direction: [f64; 3],
    scene: &GiScene,
) -> Option<(f64, [f64; 3], [f64; 3], [u8; 3])> {
    match nearest_hit_index(origin, direction, scene) {
        Some((t, index)) => {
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
        None => None,
    }
}

/// ★ **最近命中 · 只给命中面下标**(G2 路径追踪器要用)—— 与 `nearest_hit` **同一份代码**。
///
/// ★ 为什么要一个"只给下标"的入口:路径追踪要在命中面查**材质/发光体**(按面索引),
///   而 `nearest_hit` 只把基色打包出来 ⇒ 多一层转换就多一处可能漂的口径。
///   ⇒ 这里把**遍历与裁决**抽成 `nearest_hit_index`,`nearest_hit` 与
///   `nearest_hit_bvh` 都由它派生 ⇒ 三条路径的口径不可能漂。
pub fn nearest_hit_index(
    origin: [f64; 3],
    direction: [f64; 3],
    scene: &GiScene,
) -> Option<(f64, usize)> {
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
        if t_far < EPS_T_MIN {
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
            best = test_triangle(scene, index, origin, direction, best);
        }
    }
    best
}

/// ★ **逐三角面的命中测试**(线性扫与 BVH **共用同一份** ⇒ 两条路径的口径不可能漂)。
///
/// · 先做**平面预剔除**(容差 `EPS_TIE` ⇒ 浮点上几乎并列的命中不会被"换人");
/// · 再算重心坐标(Möller–Trumbore);
/// · ★ **并列时的裁决**:`t < best_t` 严格小于才换人;**完全相等**时取**下标更小**的那个
///   —— 这一条让结果**与遍历顺序无关** ⇒ 线性扫与 BVH 必然给出同一个命中。
///   (线性扫按下标递增遍历 ⇒ 老行为本来就是"下标小者胜" ⇒ 旧路径逐字节不变。)
fn test_triangle(
    scene: &GiScene,
    index: usize,
    origin: [f64; 3],
    direction: [f64; 3],
    best: Option<(f64, usize)>,
) -> Option<(f64, usize)> {
    // ★ 平面预剔除(tolerance 1e-9 ⇒ 浮点上几乎并列的命中不会被"换人" ⇒ 结果与
    //   纯 MT 完全一致;这是性能优化不是精度让步)。
    let (pn, pd0) = scene.planes[index];
    let denom = dot(pn, direction);
    if denom.abs() < EPS_DEGENERATE {
        return best;
    }
    let t_plane = (pd0 - (pn[0] * origin[0] + pn[1] * origin[1] + pn[2] * origin[2])) / denom;
    if t_plane <= EPS_T_MIN - EPS_TIE {
        return best;
    }
    if best.map(|(bt, _)| t_plane >= bt + EPS_TIE).unwrap_or(false) {
        return best;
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
    if det.abs() < EPS_DEGENERATE {
        return best;
    }
    let inv = 1.0 / det;
    let s = [
        origin[0] - triangle.a[0],
        origin[1] - triangle.a[1],
        origin[2] - triangle.a[2],
    ];
    let u = (s[0] * p[0] + s[1] * p[1] + s[2] * p[2]) * inv;
    if !(0.0..=1.0).contains(&u) {
        return best;
    }
    let q = [
        s[1] * edge1[2] - s[2] * edge1[1],
        s[2] * edge1[0] - s[0] * edge1[2],
        s[0] * edge1[1] - s[1] * edge1[0],
    ];
    let v = (direction[0] * q[0] + direction[1] * q[1] + direction[2] * q[2]) * inv;
    if v < 0.0 || u + v > 1.0 {
        return best;
    }
    let t = (edge2[0] * q[0] + edge2[1] * q[1] + edge2[2] * q[2]) * inv;
    if t > EPS_T_MIN {
        let wins = match best {
            None => true,
            // ★ 并列(t 完全相等)⇒ 取**下标更小**的 ⇒ 与遍历顺序无关。
            Some((bt, bi)) => t < bt || (t == bt && index < bi),
        };
        if wins {
            return Some((t, index));
        }
    }
    best
}

// ===========================================================================
// BVH(G1):空间加速结构 —— 与线性扫**逐位一致**
// ===========================================================================

/// ★ **BVH 节点**(二叉 · 扁平数组)。
///
/// · 叶节点:`count > 0` ⇒ 三角形在 `order[first … first+count]`;
/// · 内部节点:`count == 0` ⇒ `first` = 左孩子下标,`right` = 右孩子下标。
#[derive(Clone, Debug)]
struct BvhNode {
    min: [f64; 3],
    max: [f64; 3],
    first: u32,
    count: u32,
    right: u32,
}

/// ★ **BVH**(SAH 划分 · 扁平数组 · 零依赖)。
///
/// ## 为什么它与线性扫**逐位一致**
///
/// 1. **逐面测试是同一份代码**(`test_triangle`)⇒ 口径不可能漂;
/// 2. **并列裁决与顺序无关**:`t` 完全相等时取**下标更小**者(线性扫本来就是这样);
/// 3. **剔除是保守的**:平面预剔除跳过的三角形一定**更远**(容差 `EPS_TIE` ⇒ 比 best_t 还远
///    1e-9 以上)⇒ 真正的最近命中永远不会被跳过;
/// 4. **BVH 的节点剔除也是保守的**:只有"整节点都在 best_t 之后 1e-9 以外"才跳过
///    (节点的 AABB 含全部子面 ⇒ 命中点必在 AABB 内 ⇒ 跳过 ⇒ 必更远)。
#[derive(Clone, Debug)]
pub struct Bvh {
    nodes: Vec<BvhNode>,
    /// 三角形下标(按叶顺序排)—— 叶节点指向这里。
    order: Vec<u32>,
    /// ★ **根节点下标**:建树是"先子后父"(子节点先入数组)⇒ 根**不在 0 号**。
    root: u32,
}

/// ★ **叶节点最大三角面数**(SAH 的终止条件)。
const BVH_MAX_LEAF: usize = 4;
/// ★ **SAH 的分箱数**(每个轴 16 箱)。
const BVH_BINS: usize = 16;
/// ★ **建树的最大深度**(防退化数据把递归栈撑爆)。
const BVH_MAX_DEPTH: u32 = 32;
/// ★ **节点 AABB 的外扩量**(米)—— 覆盖浮点舍入 ⇒ 不会把"刚好贴边"的命中剔除掉。
const BVH_EPS: f64 = 1.0e-9;

impl Bvh {
    /// ★ **建树**(SAH · 分箱):每层在**三个轴**上各分 16 箱,取 SAH 代价最小的划分;
    /// 代价不比"整块当叶"更划算 ⇒ 退回**中位划分**(保证递归一定收敛)。
    fn build(triangles: &[Tri]) -> Bvh {
        let count = triangles.len();
        if count == 0 {
            return Bvh {
                nodes: Vec::new(),
                order: Vec::new(),
                root: 0,
            };
        }
        // 每面的包围盒与质心。
        let mut bounds: Vec<([f64; 3], [f64; 3])> = Vec::with_capacity(count);
        let mut centroids: Vec<[f64; 3]> = Vec::with_capacity(count);
        for triangle in triangles {
            let mut min = [f64::INFINITY; 3];
            let mut max = [f64::NEG_INFINITY; 3];
            for vertex in [triangle.a, triangle.b, triangle.c] {
                for axis in 0..3 {
                    min[axis] = min[axis].min(vertex[axis]);
                    max[axis] = max[axis].max(vertex[axis]);
                }
            }
            bounds.push((min, max));
            centroids.push([
                (min[0] + max[0]) * 0.5,
                (min[1] + max[1]) * 0.5,
                (min[2] + max[2]) * 0.5,
            ]);
        }
        let mut order: Vec<u32> = (0..count as u32).collect();
        let mut nodes: Vec<BvhNode> = Vec::new();
        let root = build_node(&mut nodes, &mut order, &bounds, &centroids, 0, count, 0);
        Bvh { nodes, order, root }
    }
}

/// 建一个节点(递归):返回它在 `nodes` 里的下标。
fn build_node(
    nodes: &mut Vec<BvhNode>,
    order: &mut [u32],
    bounds: &[([f64; 3], [f64; 3])],
    centroids: &[[f64; 3]],
    start: usize,
    end: usize,
    depth: u32,
) -> u32 {
    // 本节点的 AABB = 子树里所有面的包围盒之并(外扩 `BVH_EPS`)。
    let mut min = [f64::INFINITY; 3];
    let mut max = [f64::NEG_INFINITY; 3];
    for &index in &order[start..end] {
        let (lo, hi) = bounds[index as usize];
        for axis in 0..3 {
            min[axis] = min[axis].min(lo[axis]);
            max[axis] = max[axis].max(hi[axis]);
        }
    }
    for axis in 0..3 {
        min[axis] -= BVH_EPS;
        max[axis] += BVH_EPS;
    }
    let leaf = end - start <= BVH_MAX_LEAF || depth >= BVH_MAX_DEPTH;
    if leaf {
        let index = nodes.len() as u32;
        nodes.push(BvhNode {
            min,
            max,
            first: start as u32,
            count: (end - start) as u32,
            right: 0,
        });
        return index;
    }
    // ★ **SAH**:三个轴各分 16 箱 ⇒ 取代价最小的那一刀。
    let (axis, split_value, sah_cost) = best_sah_split(&order[start..end], centroids, bounds);
    let leaf_cost = (end - start) as f64;
    let split = if sah_cost >= leaf_cost {
        // SAH 不划算(或退化)⇒ 中位划分(保证两边都非空 ⇒ 递归收敛)。
        let mut values: Vec<f64> = order[start..end]
            .iter()
            .map(|&index| centroids[index as usize][axis])
            .collect();
        values.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        values[values.len() / 2]
    } else {
        split_value
    };
    // ★ **稳定划分**(`partition` 是稳定的 ⇒ 同样的输入 ⇒ 同样的树 ⇒ 可复现)。
    let slice = &mut order[start..end];
    let (mut left, mut right): (Vec<u32>, Vec<u32>) = slice
        .iter()
        .copied()
        .partition(|&index| centroids[index as usize][axis] < split);
    if left.is_empty() || right.is_empty() {
        // 退化(质心重合)⇒ 按下标中位切(保底:两边一定非空)。
        let mid = slice.len() / 2;
        left = slice[..mid].to_vec();
        right = slice[mid..].to_vec();
    }
    let left_len = left.len();
    let mut merged: Vec<u32> = Vec::with_capacity(slice.len());
    merged.extend_from_slice(&left);
    merged.extend_from_slice(&right);
    slice.copy_from_slice(&merged);
    let left_index = build_node(nodes, order, bounds, centroids, start, start + left_len, depth + 1);
    let right_index = build_node(nodes, order, bounds, centroids, start + left_len, end, depth + 1);
    let index = nodes.len() as u32;
    nodes.push(BvhNode {
        min,
        max,
        first: left_index,
        count: 0,
        right: right_index,
    });
    index
}

/// ★ **SAH 选刀**:三个轴各分 `BVH_BINS` 箱 ⇒ 返回 `(轴, 分割值, 代价)`。
///
/// 代价 = `左表面积 × 左面数 + 右表面积 × 右面数`(越小越好)。
fn best_sah_split(
    indices: &[u32],
    centroids: &[[f64; 3]],
    bounds: &[([f64; 3], [f64; 3])],
) -> (usize, f64, f64) {
    let mut best = (0usize, 0.0f64, f64::INFINITY);
    for axis in 0..3 {
        // 质心在该轴上的范围。
        let mut lo = f64::INFINITY;
        let mut hi = f64::NEG_INFINITY;
        for &index in indices {
            let value = centroids[index as usize][axis];
            lo = lo.min(value);
            hi = hi.max(value);
        }
        if !(hi > lo) {
            continue; // 该轴退化 ⇒ 换轴
        }
        let scale = (BVH_BINS as f64) / (hi - lo);
        let mut bin_min = vec![[f64::INFINITY; 3]; BVH_BINS];
        let mut bin_max = vec![[f64::NEG_INFINITY; 3]; BVH_BINS];
        let mut bin_count = vec![0usize; BVH_BINS];
        for &index in indices {
            let slot = (((centroids[index as usize][axis] - lo) * scale) as usize).min(BVH_BINS - 1);
            let (bmin, bmax) = bounds[index as usize];
            for axis2 in 0..3 {
                bin_min[slot][axis2] = bin_min[slot][axis2].min(bmin[axis2]);
                bin_max[slot][axis2] = bin_max[slot][axis2].max(bmax[axis2]);
            }
            bin_count[slot] += 1;
        }
        // 前缀扫:左边的累计包围盒与面数;后缀扫:右边的。
        let mut left_area = vec![0.0f64; BVH_BINS];
        let mut left_count = vec![0usize; BVH_BINS];
        let mut acc_min = [f64::INFINITY; 3];
        let mut acc_max = [f64::NEG_INFINITY; 3];
        let mut acc_count = 0usize;
        for slot in 0..BVH_BINS {
            for axis2 in 0..3 {
                acc_min[axis2] = acc_min[axis2].min(bin_min[slot][axis2]);
                acc_max[axis2] = acc_max[axis2].max(bin_max[slot][axis2]);
            }
            acc_count += bin_count[slot];
            left_count[slot] = acc_count;
            left_area[slot] = if acc_count == 0 {
                0.0
            } else {
                surface_area(&acc_min, &acc_max)
            };
        }
        let mut acc_min = [f64::INFINITY; 3];
        let mut acc_max = [f64::NEG_INFINITY; 3];
        let mut acc_count = 0usize;
        for slot in (0..BVH_BINS).rev() {
            for axis2 in 0..3 {
                acc_min[axis2] = acc_min[axis2].min(bin_min[slot][axis2]);
                acc_max[axis2] = acc_max[axis2].max(bin_max[slot][axis2]);
            }
            acc_count += bin_count[slot];
            if acc_count == 0 || left_count[slot] == 0 {
                continue;
            }
            let right_area = surface_area(&acc_min, &acc_max);
            let cost = left_area[slot] * left_count[slot] as f64
                + right_area * acc_count as f64;
            if cost < best.2 {
                let split_value = lo + (slot + 1) as f64 / scale;
                best = (axis, split_value, cost);
            }
        }
    }
    if best.2.is_finite() {
        best
    } else {
        (0, 0.0, f64::INFINITY)
    }
}

/// AABB 的表面积(SAH 代价用)。
fn surface_area(min: &[f64; 3], max: &[f64; 3]) -> f64 {
    let dx = (max[0] - min[0]).max(0.0);
    let dy = (max[1] - min[1]).max(0.0);
    let dz = (max[2] - min[2]).max(0.0);
    2.0 * (dx * dy + dy * dz + dz * dx)
}

/// ★ **射线与 AABB 求交**(板法):`(t_enter, t_exit)`;`None` = 不相交。
fn ray_aabb(
    origin: [f64; 3],
    direction: [f64; 3],
    min: [f64; 3],
    max: [f64; 3],
) -> Option<(f64, f64)> {
    let mut t_enter = f64::NEG_INFINITY;
    let mut t_exit = f64::INFINITY;
    for axis in 0..3 {
        let o = origin[axis];
        let d = direction[axis];
        if d == 0.0 {
            // 与该轴平行 ⇒ 要么整条射线都在板内,要么不碰。
            if o < min[axis] || o > max[axis] {
                return None;
            }
            continue;
        }
        let inv = 1.0 / d;
        let mut t0 = (min[axis] - o) * inv;
        let mut t1 = (max[axis] - o) * inv;
        if t0 > t1 {
            std::mem::swap(&mut t0, &mut t1);
        }
        if t0 > t_enter {
            t_enter = t0;
        }
        if t1 < t_exit {
            t_exit = t1;
        }
        if t_enter > t_exit {
            return None;
        }
    }
    Some((t_enter, t_exit))
}

/// ★ **最近命中(BVH 版)** —— 与线性扫 `nearest_hit` **逐位一致**。
///
/// · 场景没建 BVH ⇒ 自动退回线性扫(行为一致,只是慢);
/// · 遍历顺序与线性扫不同 ⇒ **并列裁决**(`test_triangle` 里"下标小者胜")保证结果一致。
pub fn nearest_hit_bvh(
    origin: [f64; 3],
    direction: [f64; 3],
    scene: &GiScene,
) -> Option<(f64, [f64; 3], [f64; 3], [u8; 3])> {
    match nearest_hit_bvh_index(origin, direction, scene) {
        Some((t, index)) => {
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
        None => None,
    }
}

/// ★ **最近命中(BVH 版)· 只给命中面下标**(G2 路径追踪器要用)。
///
/// · 与线性扫 `nearest_hit_index` **逐位一致**(同一份 `test_triangle` + 同一个并列裁决);
/// · 场景没建 BVH ⇒ 自动退回线性扫(行为一致,只是慢)。
pub fn nearest_hit_bvh_index(
    origin: [f64; 3],
    direction: [f64; 3],
    scene: &GiScene,
) -> Option<(f64, usize)> {
    let bvh = match scene.bvh.as_ref() {
        Some(bvh) => bvh,
        None => return nearest_hit_index(origin, direction, scene),
    };
    if bvh.nodes.is_empty() {
        return nearest_hit_index(origin, direction, scene);
    }
    let mut best: Option<(f64, usize)> = None;
    // ★ **定长栈**(不分配!):深度 ≤ `BVH_MAX_DEPTH` ⇒ DFS 栈最多"深度+1"项。
    //   栈里存 `(节点下标, 进入该节点的 t)` ⇒ 每个节点的板法测试**只做一次**。
    let mut stack: [(u32, f64); 64] = [(0, 0.0); 64];
    let mut stack_len = 0usize;
    // 根节点的进入距离(算不出来 ⇒ 整棵树都碰不到 ⇒ 直接没命中)。
    let root_enter = match ray_aabb(origin, direction, bvh.nodes[bvh.root as usize].min, bvh.nodes[bvh.root as usize].max) {
        Some((t_enter, _)) => t_enter,
        None => return None,
    };
    stack[stack_len] = (bvh.root, root_enter);
    stack_len += 1;
    while stack_len > 0 {
        stack_len -= 1;
        let (node_index, t_enter) = stack[stack_len];
        // ★ **保守剔除**:整节点都在 best_t 之后(还留 1e-9 容差)⇒ 跳过。
        if let Some((bt, _)) = best {
            if t_enter > bt + EPS_TIE {
                continue;
            }
        }
        let node = &bvh.nodes[node_index as usize];
        if node.count > 0 {
            let start = node.first as usize;
            let end = start + node.count as usize;
            for slot in start..end {
                let index = bvh.order[slot] as usize;
                best = test_triangle(scene, index, origin, direction, best);
            }
        } else {
            // ★ **前后排序**:先访问**近**的子树 ⇒ `best_t` 早早收紧 ⇒ 远端能被剪掉。
            //   (不排序的话整棵树都会被走一遍 ⇒ 比线性扫还慢 —— 实测踩到。)
            let left = node.first;
            let right = node.right;
            let t_left = ray_aabb(
                origin,
                direction,
                bvh.nodes[left as usize].min,
                bvh.nodes[left as usize].max,
            )
            .map(|(t_enter, _)| t_enter);
            let t_right = ray_aabb(
                origin,
                direction,
                bvh.nodes[right as usize].min,
                bvh.nodes[right as usize].max,
            )
            .map(|(t_enter, _)| t_enter);
            // ★ 栈容量自检(深度上界 32 ⇒ 栈最多 33 项 ⇒ 64 足够)。
            debug_assert!(stack_len + 2 <= stack.len(), "BVH 栈溢出(树太深?)");
            if stack_len + 2 > stack.len() {
                break;
            }
            match (t_left, t_right) {
                // ★ 两个子节点都碰不到 ⇒ 这一支没有命中 ⇒ **继续别的分支**
                //   (写成 `break` 会把栈里剩下的分支全丢掉 ⇒ 漏命中 —— 实测踩到)。
                (None, None) => continue,
                (Some(a), None) => {
                    stack[stack_len] = (left, a);
                    stack_len += 1;
                }
                (None, Some(b)) => {
                    stack[stack_len] = (right, b);
                    stack_len += 1;
                }
                (Some(a), Some(b)) => {
                    // 先压远的 ⇒ 后压的先弹(栈是后进先出)⇒ 弹出的是近的。
                    if a <= b {
                        stack[stack_len] = (right, b);
                        stack[stack_len + 1] = (left, a);
                    } else {
                        stack[stack_len] = (left, a);
                        stack[stack_len + 1] = (right, b);
                    }
                    stack_len += 2;
                }
            }
        }
    }
    best
}

/// ★ **遮挡查询(any-hit)** —— G2 路径追踪器的**阴影射线**用。
///
/// ★ 语义:**从 `origin` 沿 `direction` 走,有没有在 `max_t` 之内撞到东西**。
///   · `origin` 必须已经**沿法线推离表面**(调用方的责任)——否则会撞到自己;
///   · 命中判据与 `test_triangle` **完全一致**(同一份 Möller–Trumbore + 同一个近裁剪容差)
///     ⇒ "阴影"与"GI 命中"不可能给出两套口径。
/// ★ 场景没建 BVH ⇒ 退回线性扫(慢一点,结果一致)。
pub fn any_hit(
    origin: [f64; 3],
    direction: [f64; 3],
    scene: &GiScene,
    max_t: f64,
) -> bool {
    let bvh = match scene.bvh.as_ref() {
        Some(bvh) => bvh,
        None => return any_hit_linear(origin, direction, scene, max_t),
    };
    if bvh.nodes.is_empty() {
        return any_hit_linear(origin, direction, scene, max_t);
    }
    let mut stack: [(u32, f64); 64] = [(0, 0.0); 64];
    let mut stack_len = 0usize;
    let root_enter = match ray_aabb(origin, direction, bvh.nodes[bvh.root as usize].min, bvh.nodes[bvh.root as usize].max) {
        Some((t_enter, _)) => t_enter,
        None => return false,
    };
    stack[stack_len] = (bvh.root, root_enter);
    stack_len += 1;
    while stack_len > 0 {
        stack_len -= 1;
        let (node_index, t_enter) = stack[stack_len];
        // ★ 整节点都在 max_t 之后 ⇒ 不可能挡路(保守剔除)。
        if t_enter > max_t {
            continue;
        }
        let node = &bvh.nodes[node_index as usize];
        if node.count > 0 {
            let start = node.first as usize;
            let end = start + node.count as usize;
            for slot in start..end {
                let index = bvh.order[slot] as usize;
                // ★ 用**同一份** `test_triangle`(best = None ⇒ 只判"有没有打中")。
                if let Some((t, _)) = test_triangle(scene, index, origin, direction, None) {
                    if t < max_t {
                        return true;
                    }
                }
            }
        } else {
            let left = node.first;
            let right = node.right;
            let t_left = ray_aabb(
                origin,
                direction,
                bvh.nodes[left as usize].min,
                bvh.nodes[left as usize].max,
            )
            .map(|(t_enter, _)| t_enter);
            let t_right = ray_aabb(
                origin,
                direction,
                bvh.nodes[right as usize].min,
                bvh.nodes[right as usize].max,
            )
            .map(|(t_enter, _)| t_enter);
            debug_assert!(stack_len + 2 <= stack.len(), "BVH 栈溢出(树太深?)");
            if stack_len + 2 > stack.len() {
                break;
            }
            match (t_left, t_right) {
                (None, None) => continue,
                (Some(a), None) => {
                    stack[stack_len] = (left, a);
                    stack_len += 1;
                }
                (None, Some(b)) => {
                    stack[stack_len] = (right, b);
                    stack_len += 1;
                }
                (Some(a), Some(b)) => {
                    if a <= b {
                        stack[stack_len] = (right, b);
                        stack[stack_len + 1] = (left, a);
                    } else {
                        stack[stack_len] = (left, a);
                        stack[stack_len + 1] = (right, b);
                    }
                    stack_len += 2;
                }
            }
        }
    }
    false
}

/// **遮挡查询(线性扫版)** —— `any_hit` 没建 BVH 时的退路。
fn any_hit_linear(
    origin: [f64; 3],
    direction: [f64; 3],
    scene: &GiScene,
    max_t: f64,
) -> bool {
    for index in 0..scene.triangles.len() {
        if let Some((t, _)) = test_triangle(scene, index, origin, direction, None) {
            if t < max_t {
                return true;
            }
        }
    }
    false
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

    // ---------------------------------------------------------------------
    // ★ G1:BVH vs 线性扫的**逐位对拍**
    // ---------------------------------------------------------------------

    /// 造一个**确定性的**伪随机场景(固定 LCG ⇒ 每次跑都一样)。
    fn pseudo_scene(count: usize, seed: u64) -> GiScene {
        let mut scene = GiScene::empty();
        let mut state = seed;
        let mut next = || {
            // 固定 LCG(不是 rand crate)⇒ 完全可复现。
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
            ((state >> 33) as f64 / (1u64 << 31) as f64) - 0.5
        };
        for index in 0..count {
            let cx = next() * 2.0;
            let cy = next() * 2.0;
            let cz = next() * 2.0;
            let size = 0.05 + next().abs() * 0.3;
            let triangle = Tri::new(
                [cx, cy, cz],
                [cx + size, cy + size * 0.3, cz - size * 0.2],
                [cx - size * 0.4, cy + size, cz + size * 0.5],
            );
            let albedo = [
                (index % 256) as u8,
                ((index * 7) % 256) as u8,
                ((index * 13) % 256) as u8,
            ];
            // 十个面一组(模拟"按件分组"的旧路径)。
            if index % 10 == 0 {
                scene.begin_group();
            }
            scene.push(triangle, albedo);
            if index % 10 == 9 {
                scene.end_group();
            }
        }
        scene.end_group();
        scene
    }

    /// ★ **BVH 与线性扫逐位一致**:命中点/参数/法线/基色**全等**(不是"差不多")。
    #[test]
    fn bvh_matches_linear_scan_bit_for_bit() {
        /// 逐位比较两个三分量向量(NaN 也要能比)。
        fn same_vec(a: [f64; 3], b: [f64; 3]) -> bool {
            a[0].to_bits() == b[0].to_bits()
                && a[1].to_bits() == b[1].to_bits()
                && a[2].to_bits() == b[2].to_bits()
        }
        let mut scene = pseudo_scene(400, 0x5EED_1234);
        scene.build_bvh();
        assert!(scene.has_bvh());
        let mut state = 0xABCD_0001u64;
        let mut checked = 0usize;
        for _ in 0..4000 {
            state = state
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            let sx = ((state >> 33) as f64 / (1u64 << 31) as f64) - 0.5;
            state = state
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            let sy = ((state >> 33) as f64 / (1u64 << 31) as f64) - 0.5;
            state = state
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            let sz = ((state >> 33) as f64 / (1u64 << 31) as f64) - 0.5;
            let origin = [sx * 3.0, sy * 3.0, sz * 3.0];
            // 方向也用固定序列(归一化 ⇒ 线性扫的包围球剔除公式才成立)。
            let raw = [sx * 2.0 + 0.01, sy * 2.0 - 0.02, sz * 2.0 + 0.03];
            let length = (raw[0] * raw[0] + raw[1] * raw[1] + raw[2] * raw[2]).sqrt();
            let direction = [raw[0] / length, raw[1] / length, raw[2] / length];
            let linear = nearest_hit(origin, direction, &scene);
            let bvh = nearest_hit_bvh(origin, direction, &scene);
            match (linear, bvh) {
                (None, None) => {}
                (Some(left), Some(right)) => {
                    assert_eq!(left.0.to_bits(), right.0.to_bits(), "参数 t 必须逐位相同");
                    assert!(same_vec(left.1, right.1), "命中点必须逐位相同");
                    assert!(same_vec(left.2, right.2), "法线必须逐位相同");
                    assert_eq!(left.3, right.3, "基色必须相同");
                    checked += 1;
                }
                _ => panic!("BVH 与线性扫命中与否不一致: linear={linear:?} bvh={bvh:?}"),
            }
        }
        assert!(checked > 100, "应当命中不少射线(场景太小 ⇒ 对拍没意义)");
    }

    /// ★ **并列命中**:两个面完全共面 ⇒ 两条路径都必须取**下标更小**的那个。
    #[test]
    fn bvh_breaks_ties_by_index() {
        let mut scene = GiScene::empty();
        scene.push(Tri::new([0.0, 0.0, 1.0], [1.0, 0.0, 1.0], [0.0, 1.0, 1.0]), [255, 0, 0]);
        scene.push(Tri::new([0.0, 0.0, 1.0], [1.0, 0.0, 1.0], [0.0, 1.0, 1.0]), [0, 255, 0]);
        scene.build_bvh();
        let origin = [0.3, 0.3, 0.0];
        let direction = [0.0, 0.0, 1.0];
        let linear = nearest_hit(origin, direction, &scene).unwrap();
        let bvh = nearest_hit_bvh(origin, direction, &scene).unwrap();
        assert_eq!(linear.3, [255, 0, 0], "线性扫取下标小的");
        assert_eq!(bvh.3, [255, 0, 0], "BVH 也必须取下标小的(与顺序无关)");
        assert_eq!(linear.0.to_bits(), bvh.0.to_bits());
    }

    /// ★ **建树是确定性的**:同样的三角面 ⇒ 同样的树(节点数与分割都一样)。
    #[test]
    fn bvh_build_is_deterministic() {
        let mut a = pseudo_scene(300, 0x1234_5678);
        let mut b = pseudo_scene(300, 0x1234_5678);
        a.build_bvh();
        b.build_bvh();
        assert_eq!(a.bvh_nodes(), b.bvh_nodes());
        assert!(a.bvh_nodes() > 1, "400 个面应当切出多个节点");
    }



    /// ★ **盒状场景**(像真场景:轴对齐的盒 ⇒ 相邻面共边)上的对拍。
    ///
    /// ★ **方向必须归一化**:线性扫的包围球剔除公式假定 |d| = 1
    ///   (GI 的半球方向本来就是单位化的 ⇒ 真路径不受影响)。
    #[test]
    fn bvh_matches_linear_scan_on_box_scene() {
        fn box_triangles(center: [f64; 3], size: [f64; 3]) -> Vec<Tri> {
            let hx = size[0] * 0.5;
            let hy = size[1] * 0.5;
            let hz = size[2] * 0.5;
            let mut out = Vec::new();
            let v = [
                [center[0] - hx, center[1] - hy, center[2] - hz],
                [center[0] + hx, center[1] - hy, center[2] - hz],
                [center[0] + hx, center[1] + hy, center[2] - hz],
                [center[0] - hx, center[1] + hy, center[2] - hz],
                [center[0] - hx, center[1] - hy, center[2] + hz],
                [center[0] + hx, center[1] - hy, center[2] + hz],
                [center[0] + hx, center[1] + hy, center[2] + hz],
                [center[0] - hx, center[1] + hy, center[2] + hz],
            ];
            let faces = [
                [0, 3, 2], [0, 2, 1], // -z
                [4, 5, 6], [4, 6, 7], // +z
                [0, 1, 5], [0, 5, 4], // -y
                [3, 7, 6], [3, 6, 2], // +y
                [0, 4, 7], [0, 7, 3], // -x
                [1, 2, 6], [1, 6, 5], // +x
            ];
            for f in faces {
                out.push(Tri::new(v[f[0]], v[f[1]], v[f[2]]));
            }
            out
        }
        let mut scene = GiScene::empty();
        let mut state = 0x1234_5678u64;
        let mut next = |state: &mut u64| -> f64 {
            *state = state.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
            ((*state >> 33) as f64 / (1u64 << 31) as f64) - 0.5
        };
        for part in 0..20 {
            let cx = next(&mut state) * 2.0;
            let cy = next(&mut state) * 2.0;
            let cz = next(&mut state) * 2.0;
            let size = [0.2 + next(&mut state).abs(), 0.2 + next(&mut state).abs(), 0.2 + next(&mut state).abs()];
            scene.begin_group();
            for tri in box_triangles([cx, cy, cz], size) {
                scene.push(tri, [10, 20, 30]);
            }
            scene.end_group();
        }
        scene.build_bvh();
        let mut mismatches = 0usize;
        for _ in 0..200000 {
            let ox = next(&mut state) * 3.0;
            let oy = next(&mut state) * 3.0;
            let oz = next(&mut state) * 3.0;
            let dx = next(&mut state) * 2.0 + 0.001;
            let dy = next(&mut state) * 2.0 - 0.002;
            let dz = next(&mut state) * 2.0 + 0.003;
            let origin = [ox, oy, oz];
            // ★ 方向必须**归一化**:线性扫的包围球剔除公式假定 |d| = 1
            //   (GI 的半球方向本来就是单位化的 ⇒ 真路径不受影响)。
            let length = (dx * dx + dy * dy + dz * dz).sqrt();
            let direction = [dx / length, dy / length, dz / length];
            let linear = nearest_hit(origin, direction, &scene);
            let bvh = nearest_hit_bvh(origin, direction, &scene);
            let same = match (linear, bvh) {
                (None, None) => true,
                (Some(a), Some(b)) => {
                    a.0.to_bits() == b.0.to_bits() && a.3 == b.3
                }
                _ => false,
            };
            if !same {
                mismatches += 1;
            }
        }
        println!("mismatches={mismatches}");
        assert_eq!(mismatches, 0);
    }

    /// ★ **负向测试(单元级)**:BVH 的**遍历顺序与线性扫不同**(叶序被重排)⇒
    ///   "命中参数并列时谁赢"**必须**由**下标**裁决,而不是"谁先被遍历到"。
    ///
    /// ★ 这一条把"为什么必须有并列裁决"钉在测试里 —— 免得以后有人把它当冗余删掉
    ///   (删了之后:BVH 与线性扫在共面并列处会给出**不同的面** ⇒ 对拍失配)。
    #[test]
    fn bvh_traversal_order_differs_from_index_order() {
        let mut scene = pseudo_scene(200, 0x0BAD_C0DE);
        scene.build_bvh();
        let bvh = scene.bvh.as_ref().expect("已建 BVH");
        let index_order: Vec<u32> = (0..scene.triangles.len() as u32).collect();
        assert_ne!(
            bvh.order, index_order,
            "BVH 应当重排三角面 ⇒ 遍历顺序与线性扫(下标序)不同 ⇒ 并列裁决是承重的"
        );
    }
}
