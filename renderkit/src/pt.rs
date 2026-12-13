//! `pt` —— ★ **多弹射路径追踪**(G2 · 路径追踪光传输)。
//!
//! ## 它替代了什么
//!
//! §54 的**单弹射 GI**(`gi.rs::direct_proxy`)有两个诚实边界:
//! ① 只算**一跳**;② 命中点的直接光用**无阴影 Lambert 代理** ⇒ **间接光里不含投影**。
//! 本模块把这两条换掉:
//!
//! · **多弹射**:`--pt-bounces N`(默认 4)· 俄罗斯轮盘终止;
//! · **命中面真实采样**:命中点的直接光**带阴影测试**(射线查询,不是代理);
//! · **MIS**:面积光**显式采样(NEE)** + **BRDF 采样**的加权(推导见
//!   `docs/design/path-tracing-mis.md`)。
//!
//! ## 口径(与渲染侧纪律对齐)
//!
//! · **后处理,只改 RGB** ⇒ 深度与掩码一个字节不动 ⇒ 反查链(I5)不破;
//! · **确定性**:样本序列由 `(像素坐标, 样本号, 盐)` 的固定哈希决定 ⇒ 同输入同输出;
//!   逐像素独立 ⇒ **线程数不改结果**(可按行带切分);
//! · **旋钮门控**:`--pt-samples 0`(缺省)⇒ 一个字节都不影响(旧行为);
//! · **主命中点来自光栅化的深度/法线**(不是重投相机射线)⇒ 与帧里的几何一致。
//!
//! ## 估计量(为什么是"乘 ρ"而不是"乘 cos/pdf")
//!
//! 余弦加权采样:`pdf = cosθ/π` ⇒ `f_r·cosθ/pdf = (ρ/π)·cosθ·π/cosθ = ρ`
//! ⇒ **每个样本的贡献就是 `ρ·L_i`**(与 §54 同一记号口径)。
//!
//! ## 诚实边界(详见 `docs/design/path-tracing-mis.md` §9)
//!
//! · **只走漫反射**(Lambert)弹射 ⇒ 镜面/透射的多次散射没有(⇒ G4);
//! · **环境项是均匀的**(取光栅化的 `ambient` 标量)⇒ HDRI / 渐变不被采样(⇒ G5);
//! · **反照率用件的漆色当代理**(不吃逐像素贴图);
//! · **增量在显示域相加**(与 §54 的 GI 同一口径)⇒ 不是严格的线性域合成。

use crate::gi::{self, GiScene};
use crate::light::Tri;

// ===========================================================================
// 一、场景(几何 + 材质 + 发光体)
// ===========================================================================

/// ★ **一个发光体(= 一个光源组)**:挂在某个几何件上的面光源。
///
/// ★ 为什么要"按件分组"而不是"按三角面":MIS 的光源侧密度 `p_A` 里出现
///   `N_L · A_L`(`N_L` = 光源个数,`A_L` = 该光源的**总面积**)。
///   若按三角面当光源 ⇒ `N_L` 会随面数爆炸 ⇒ 每次 NEE 只命中极小一块 ⇒ 方差爆炸。
///   ⇒ **按件分组**:一个件 = 一个光源组 = 一个 pdf。
#[derive(Clone, Debug)]
pub struct Emitter {
    /// 光源组名(件的 part_id;出处里可查)。
    pub id: String,
    /// 该组里**发光**的三角面下标(相对 `PtScene::triangles`)。
    pub triangles: Vec<usize>,
    /// 该组的**总发光面积**(米²)。
    pub area: f64,
    /// 辐亮度(RGB;W·m⁻²·sr⁻¹)。
    pub radiance: [f64; 3],
}

/// ★ **路径追踪场景**:几何(复用 GI 的 `GiScene` + BVH)+ 逐面材质 + 发光体。
///
/// ★ **几何复用**:`PtScene` 内含一个 `GiScene` ⇒ 射线查询走**同一份** `gi.rs`
///   的 BVH 与并列裁决 ⇒ PT 与 GI 的"命中"永远是同一个命中(不会两套口径)。
#[derive(Clone, Debug)]
pub struct PtScene {
    /// 几何(三角面 + BVH);**面下标与本结构的 `albedo` / `emission` 一一对应**。
    pub geometry: GiScene,
    /// 逐面**线性反照率**(RGB 0…1)。
    pub albedo: Vec<[f64; 3]>,
    /// 逐面**辐亮度**(RGB;全 0 = 不是发光面)。
    pub emission: Vec<[f64; 3]>,
    /// ★ **G4:逐面粗糙度**(0.04…1)—— 镜面弹射要用(缺省 0.5)。
    pub roughness: Vec<f64>,
    /// ★ **G4:逐面金属度**(0…1)—— 镜面弹射要用(缺省 0)。
    pub metallic: Vec<f64>,
    /// 发光体(按件分组)。
    pub emitters: Vec<Emitter>,
    /// ★ **光源个数 `N_L`**(MIS 权重里用)。
    pub emitter_count: usize,
}

impl PtScene {
    pub fn empty() -> PtScene {
        PtScene {
            geometry: GiScene::empty(),
            albedo: Vec::new(),
            emission: Vec::new(),
            roughness: Vec::new(),
            metallic: Vec::new(),
            emitters: Vec::new(),
            emitter_count: 0,
        }
    }

    pub fn is_empty(&self) -> bool {
        self.geometry.is_empty()
    }

    /// 加一个三角面(几何 + 反照率 + 辐亮度)—— **缺省的粗糙度/金属度**。
    pub fn push(&mut self, triangle: Tri, albedo: [f64; 3], emission: [f64; 3]) {
        self.push_with_material(triangle, albedo, emission, 0.5, 0.0);
    }

    /// ★ **G4:带材质参数地加一个三角面**(粗糙度/金属度 ⇒ 镜面弹射用)。
    pub fn push_with_material(
        &mut self,
        triangle: Tri,
        albedo: [f64; 3],
        emission: [f64; 3],
        roughness: f64,
        metallic: f64,
    ) {
        // ★ GI 场景的基色字段在 PT 里不用(PT 用线性反照率)⇒ 给个中性灰占位。
        let placeholder = [
            (albedo[0].clamp(0.0, 1.0) * 255.0).round() as u8,
            (albedo[1].clamp(0.0, 1.0) * 255.0).round() as u8,
            (albedo[2].clamp(0.0, 1.0) * 255.0).round() as u8,
        ];
        self.geometry.push(triangle, placeholder);
        self.albedo.push(albedo);
        self.emission.push(emission);
        self.roughness.push(roughness.clamp(0.04, 1.0));
        self.metallic.push(metallic.clamp(0.0, 1.0));
    }

    /// 建 BVH(SAH 空间加速结构)⇒ 射线查询不再扫全部三角面。
    pub fn build_bvh(&mut self) {
        self.geometry.build_bvh();
    }

    /// 三角面面积(米²)。
    pub fn triangle_area(index: usize, triangles: &[Tri]) -> f64 {
        let t = &triangles[index];
        let e1 = [t.b[0] - t.a[0], t.b[1] - t.a[1], t.b[2] - t.a[2]];
        let e2 = [t.c[0] - t.a[0], t.c[1] - t.a[1], t.c[2] - t.a[2]];
        let cross = [
            e1[1] * e2[2] - e1[2] * e2[1],
            e1[2] * e2[0] - e1[0] * e2[2],
            e1[0] * e2[1] - e1[1] * e2[0],
        ];
        0.5 * (cross[0] * cross[0] + cross[1] * cross[1] + cross[2] * cross[2]).sqrt()
    }

    /// 发光体总数(诊断用)。
    pub fn emitter_triangle_count(&self) -> usize {
        self.emitters.iter().map(|e| e.triangles.len()).sum()
    }
}

// ===========================================================================
// 二、参数
// ===========================================================================

/// ★ **路径追踪的参数**。
#[derive(Clone, Debug)]
pub struct PtParams {
    /// 每像素样本数(1…)。
    pub samples: u32,
    /// ★ **最大弹射数**(路径在主命中点以下最多再碰几个表面);1 = 单弹射。
    pub bounces: u32,
    /// 方向光的光向(**指向光源**;未单位化)。
    pub light_dir: [f64; 3],
    /// 方向光的强度(与光栅化的 `light_intensity` 同一口径)。
    pub light_intensity: f64,
    /// 方向光的颜色(RGB)。
    pub light_color: [f64; 3],
    /// ★ **环境辐亮度**(均匀;射线打空时返回它)。`None` = 没有环境项。
    pub environment: Option<[f64; 3]>,
    /// 俄罗斯轮盘的**最小存活概率**(下限;避免在纯黑面上永远续命)。
    pub rr_min: f64,
    /// 俄罗斯轮盘从第几跳起生效(1 = 第一跳就开;默认 2 ⇒ 第一跳必走)。
    pub rr_start: u32,
    /// ★ **G4:镜面瓣**(GGX 弹射)—— **缺省关** ⇒ 行为与 G2 **逐字节相同**。
    ///   推导见 `docs/design/path-tracing-mis.md` §5.5。
    pub specular: bool,
    /// ★ **G4:选镜面瓣的概率** `p_s`(缺省 0.5;见 §5.5.7)。
    pub specular_probability: f64,
}

impl Default for PtParams {
    fn default() -> PtParams {
        PtParams {
            samples: 1,
            bounces: 4,
            light_dir: [0.4, -0.6, 0.7],
            light_intensity: 1.0,
            light_color: [1.0, 1.0, 1.0],
            environment: None,
            rr_min: 0.05,
            rr_start: 2,
            specular: false,
            specular_probability: 0.5,
        }
    }
}

// ===========================================================================
// 三、确定性采样(固定哈希 ⇒ 同输入同输出)
// ===========================================================================

/// **splitmix64**(固定哈希)⇒ 样本序列只由种子决定 ⇒ 逐字节可复现。
fn hash_u64(mut x: u64) -> u64 {
    x = x.wrapping_add(0x9E37_79B9_7F4A_7C15);
    let mut z = x;
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    z ^ (z >> 31)
}

/// 一个确定性随机流(splitmix64 状态机)。
#[derive(Clone, Debug)]
pub struct Rng {
    state: u64,
}

impl Rng {
    /// 由 `(像素坐标, 样本号, 盐)` 播种 ⇒ **与线程无关**(逐像素独立)。
    pub fn new(pixel_x: u64, pixel_y: u64, sample: u64, salt: u64) -> Rng {
        let mut seed = hash_u64(pixel_x.wrapping_mul(0x9E37_79B9_7F4A_7C15));
        seed ^= hash_u64(pixel_y.wrapping_mul(0xC2B2_AE3D_27D4_EB4F));
        seed ^= hash_u64(sample.wrapping_mul(0x1656_67B1_9E37_79F9));
        seed ^= hash_u64(salt.wrapping_mul(0x27D4_EB2F_1656_67C5));
        Rng { state: seed }
    }

    /// 下一个 `[0,1)` 的均匀数。
    pub fn next_f64(&mut self) -> f64 {
        self.state = hash_u64(self.state);
        // 取高 53 位 ⇒ 正好落在 f64 的尾数里(精确、无偏)。
        ((self.state >> 11) as f64) * (1.0 / (1u64 << 53) as f64)
    }
}

// ===========================================================================
// 四、几何小工具
// ===========================================================================

fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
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

/// ★ **切空间基**(与 `gi.rs::hemisphere_dirs` 同一构造 ⇒ 口径一致)。
fn tangent_basis(normal: [f64; 3]) -> ([f64; 3], [f64; 3]) {
    let n = normal;
    let tangent = if n[0].abs() < 0.9 {
        normalize(cross(n, [1.0, 0.0, 0.0]))
    } else {
        normalize(cross(n, [0.0, 1.0, 0.0]))
    };
    let bitangent = cross(n, tangent);
    (tangent, bitangent)
}

/// ★ **余弦加权半球采样**(策略 B)⇒ `pdf = cosθ/π`。
pub fn cosine_sample(normal: [f64; 3], rng: &mut Rng) -> ([f64; 3], f64) {
    let u1 = rng.next_f64();
    let u2 = rng.next_f64();
    let (tangent, bitangent) = tangent_basis(normal);
    let phi = std::f64::consts::TAU * u2;
    let r = u1.sqrt();
    let local = [r * phi.cos(), r * phi.sin(), (1.0_f64 - u1).max(0.0).sqrt()];
    let direction = normalize([
        tangent[0] * local[0] + bitangent[0] * local[1] + normal[0] * local[2],
        tangent[1] * local[0] + bitangent[1] * local[1] + normal[1] * local[2],
        tangent[2] * local[0] + bitangent[2] * local[1] + normal[2] * local[2],
    ]);
    let cos_theta = dot(normal, direction).max(0.0);
    (direction, cos_theta / std::f64::consts::PI)
}

// ===========================================================================
// ★ **G4:镜面瓣**(各向同性 GGX · VNDF 采样 · lobe-aware pdf)
//   —— 推导见 `docs/design/path-tracing-mis.md` §4.4 与 §5.5
// ===========================================================================

/// ★ **镜面瓣的采样**(VNDF · Heitz 2018)⇒ `(半程向量 h, 反射方向 l, p_l)`。
///
/// ★ `p_l = D(h)·G1(v)/(4·n·v)`(式 4.7)—— 与 `shade.rs` 的 E 表**同一套口径**。
pub fn sample_specular_ggx(
    alpha: f64,
    normal: [f64; 3],
    view: [f64; 3],
    rng: &mut Rng,
) -> Option<([f64; 3], [f64; 3], f64)> {
    let (tangent, bitangent) = tangent_basis(normal);
    let local_view = [dot(view, tangent), dot(view, bitangent), dot(view, normal)];
    if local_view[2] <= 0.0 {
        return None;
    }
    let local_half = crate::shade::sample_vndf_half_vector(
        alpha,
        local_view,
        rng.next_f64(),
        rng.next_f64(),
    );
    let half = normalize([
        tangent[0] * local_half[0] + bitangent[0] * local_half[1] + normal[0] * local_half[2],
        tangent[1] * local_half[0] + bitangent[1] * local_half[1] + normal[1] * local_half[2],
        tangent[2] * local_half[0] + bitangent[2] * local_half[1] + normal[2] * local_half[2],
    ]);
    let v_dot_h = dot(view, half);
    if v_dot_h <= 0.0 {
        return None;
    }
    let direction = [
        2.0 * v_dot_h * half[0] - view[0],
        2.0 * v_dot_h * half[1] - view[1],
        2.0 * v_dot_h * half[2] - view[2],
    ];
    let n_dot_l = dot(normal, direction);
    if n_dot_l <= 0.0 {
        return None;
    }
    let n_dot_v = dot(normal, view).max(1.0e-4);
    let n_dot_h = dot(normal, half).max(0.0);
    let d = crate::shade::ggx_d(alpha, n_dot_h);
    let g1_v = crate::shade::smith_g1(alpha, n_dot_v);
    let pdf_l = d * g1_v / (4.0 * n_dot_v);
    if !(pdf_l > 0.0) {
        return None;
    }
    Some((half, direction, pdf_l))
}

/// ★ **镜面瓣的 BRDF 值** `f_s(l, v)`(不含菲涅耳的形状部分;菲涅耳在别处乘)。
fn specular_shape(alpha: f64, normal: [f64; 3], half: [f64; 3], view: [f64; 3]) -> f64 {
    let n_dot_l = dot(normal, half);
    let n_dot_v = dot(normal, view).max(1.0e-4);
    let n_dot_h = dot(normal, half).max(0.0);
    let d = crate::shade::ggx_d(alpha, n_dot_h);
    let g2 = crate::shade::smith_g2(alpha, n_dot_l, n_dot_v);
    d * g2 / (4.0 * n_dot_l.max(1.0e-4) * n_dot_v)
}

/// ★ **菲涅耳(Schlick)** —— 镜面瓣的 F0 = 金属的基色 / 介质的 0.04。
fn fresnel_schlick(f0: f64, v_dot_h: f64) -> f64 {
    f0 + (1.0 - f0) * (1.0 - v_dot_h).powi(5)
}

/// ★ **着色点的 BRDF 取值** `f_r(l, v)`(漫射 + 镜面)—— NEE 与 BSDF 两条估计量都要它。
///
/// ★ 漫射部分:`ρ/π`;镜面部分:`D·G2·F/(4·n·l·n·v)`。
pub fn brdf_value(
    albedo: [f64; 3],
    normal: [f64; 3],
    view: [f64; 3],
    direction: [f64; 3],
    roughness: f64,
    metallic: f64,
) -> [f64; 3] {
    let n_dot_l = dot(normal, direction).max(0.0);
    let diffuse = albedo[0] / std::f64::consts::PI; // 三通道相同(漫射是灰的)
    let alpha = roughness.clamp(0.04, 1.0).powi(2);
    let half = normalize([view[0] + direction[0], view[1] + direction[1], view[2] + direction[2]]);
    let v_dot_h = dot(view, half).max(0.0);
    let shape = specular_shape(alpha, normal, half, view);
    let mut out = [0.0_f64; 3];
    for channel in 0..3 {
        let f0 = 0.04 + (albedo[channel] - 0.04) * metallic;
        out[channel] = diffuse + shape * fresnel_schlick(f0, v_dot_h);
    }
    out
}

/// ★ **镜面瓣在给定方向上的 pdf**(式 4.7)—— 混合 pdf 要它(漫射瓣被选中时也要算 `q_s`)。
pub fn specular_pdf(alpha: f64, normal: [f64; 3], view: [f64; 3], direction: [f64; 3]) -> f64 {
    let half = normalize([
        view[0] + direction[0],
        view[1] + direction[1],
        view[2] + direction[2],
    ]);
    let v_dot_h = dot(view, half);
    if v_dot_h <= 0.0 {
        return 0.0;
    }
    let n_dot_v = dot(normal, view).max(1.0e-4);
    let n_dot_h = dot(normal, half).max(0.0);
    let d = crate::shade::ggx_d(alpha, n_dot_h);
    let g1_v = crate::shade::smith_g1(alpha, n_dot_v);
    d * g1_v / (4.0 * n_dot_v)
}

/// ★ **混合 pdf**(式 5.7):`q = p_d·q_d + p_s·q_s`。
pub fn bsdf_mixture_pdf(pdf_diffuse: f64, pdf_specular: f64, p_specular: f64) -> f64 {
    (1.0 - p_specular) * pdf_diffuse + p_specular * pdf_specular
}

/// ★ **MIS 权重(平衡启发式)** ⇒ `w_A + w_B = 1`。
///
/// 推导见 `docs/design/path-tracing-mis.md` §5。
pub fn mis_weights(pdf_a: f64, pdf_b: f64) -> (f64, f64) {
    let a = pdf_a.max(0.0);
    let b = pdf_b.max(0.0);
    let sum = a + b;
    if !(sum > 0.0) {
        return (0.0, 0.0);
    }
    (a / sum, b / sum)
}

// ===========================================================================
// 五、光源侧(面积光)的采样与密度
// ===========================================================================

/// ★ **光源侧的方向密度 `p_A(ω)`**(式 4.4)。
///
/// `area` = 光源组的总面积;`distance` = 到命中点的距离;`cos_light` = 光源面与 `−ω` 的余弦。
pub fn light_sampling_pdf(area: f64, distance: f64, cos_light: f64, light_count: usize) -> f64 {
    if area <= 0.0 || distance <= 0.0 || cos_light <= 0.0 || light_count == 0 {
        return 0.0;
    }
    distance * distance / (light_count as f64 * area * cos_light)
}

/// ★ **光源组上取一点并算出几何量**。
struct EmitterSample {
    /// 世界坐标(在发光面上)。
    point: [f64; 3],
    /// 从着色点到取样点的距离。
    distance: f64,
    /// 光源面与 `−ω` 的余弦(取绝对值 ⇒ **双面发光**)。
    cos_light: f64,
    /// 光源面的法线。
    normal: [f64; 3],
}

/// ★ **在光源组上取一点**(面积均匀)并算出几何量。
fn sample_emitter_geometry(
    scene: &PtScene,
    emitter_index: usize,
    origin: [f64; 3],
    rng: &mut Rng,
) -> Option<EmitterSample> {
    let emitter = scene.emitters.get(emitter_index)?;
    if emitter.triangles.is_empty() || emitter.area <= 0.0 {
        return None;
    }
    // ★ 按**面积**加权选三角面(⇒ 组内均匀 ⇒ 与 `p_A` 的推导一致)。
    let mut pick = rng.next_f64() * emitter.area;
    let mut chosen = emitter.triangles[emitter.triangles.len() - 1];
    for &index in &emitter.triangles {
        let area = PtScene::triangle_area(index, &scene.geometry.triangles);
        if pick < area {
            chosen = index;
            break;
        }
        pick -= area;
    }
    let u1 = rng.next_f64();
    let u2 = rng.next_f64();
    let root = u1.sqrt();
    let b0 = 1.0 - root;
    let b1 = root * (1.0 - u2);
    let b2 = root * u2;
    let triangle = &scene.geometry.triangles[chosen];
    let point = [
        b0 * triangle.a[0] + b1 * triangle.b[0] + b2 * triangle.c[0],
        b0 * triangle.a[1] + b1 * triangle.b[1] + b2 * triangle.c[1],
        b0 * triangle.a[2] + b1 * triangle.b[2] + b2 * triangle.c[2],
    ];
    let delta = [point[0] - origin[0], point[1] - origin[1], point[2] - origin[2]];
    let distance = (delta[0] * delta[0] + delta[1] * delta[1] + delta[2] * delta[2]).sqrt();
    if distance <= 0.0 {
        return None;
    }
    let direction = [delta[0] / distance, delta[1] / distance, delta[2] / distance];
    let normal = crate::shade::triangle_normal(triangle.a, triangle.b, triangle.c);
    // ★ **双面发光** ⇒ 取绝对值(见 `path-tracing-mis.md` §9 第 9 条)。
    let cos_light = dot(normal, [-direction[0], -direction[1], -direction[2]]).abs();
    Some(EmitterSample {
        point,
        distance,
        cos_light,
        normal,
    })
}

// ===========================================================================
// 六、顶点递归(路径追踪的核心)
// ===========================================================================

/// ★ **沿法线推离表面的微小偏移**(避免阴影射线/弹射射线打到自己)。
const SURFACE_EPS: f64 = 1.0e-3;
/// ★ **阴影射线在光源前的停止余量**(米)—— 用来把"光源自己"排除在遮挡之外。
const LIGHT_EPS: f64 = 1.0e-4;

/// ★ **把法线翻到"朝向入射方向"那一侧**(两-sided 着色)。
///
/// ★ 为什么必须翻:几何件的三角面法线是**朝外**的(光栅化按"外侧"约定构造)⇒
///   **盒子的内壁**拿到的是朝外的法线 ⇒ `n·l ≤ 0` ⇒ 内壁**永远不被照亮**
///   ⇒ 弹射光在封闭空间里直接消失(实测踩到:白炉发光腔里 1 跳与 4 跳的均值**完全相同**,
///   因为第二次弹射落在内壁上、拿不到光)。
/// ★ 与光栅化的差别:光栅化的直接光按"**背面不参与直接光**"处理(§5.2);
///   PT 的**间接光**按物理来(内壁就是被照亮的)⇒ 两者在**背面**上口径不同(记进诚实边界)。
fn face_ray(normal: [f64; 3], ray_direction: [f64; 3]) -> [f64; 3] {
    if dot(normal, ray_direction) > 0.0 {
        [-normal[0], -normal[1], -normal[2]]
    } else {
        normal
    }
}

/// ★ **沿法线推离表面的偏移量**:正对时 `SURFACE_EPS`;掠射时按 `1/cos` 放大。
///
/// ★ 为什么要有 `1/cos`:掠射方向的射线几乎贴着表面走 ⇒ 浮点舍入会让它"擦"到自己
///   (假的自遮挡 ⇒ 假的阴影)。放大偏移是最省事的抗 acne 手段(光栅化的阴影建图
///   用的是同一思路:沿法线推离 1.5 纹素 ÷ n·l)。
fn surface_offset(normal: [f64; 3], direction: [f64; 3]) -> f64 {
    let cos_theta = dot(normal, direction);
    SURFACE_EPS / cos_theta.max(0.1)
}

/// ★ **顶点求值**:返回从 `x` 朝父节点方向离开的辐亮度(线性)。
///
/// · `depth` = 还能再碰几个表面(0 = 只算直接项);
/// · `include_directional` = 是否含**方向光**直接项(主命中点为 `false` ⇒ 不与光栅化重复);
/// · `include_environment` = 是否含**环境**逃逸项(主命中点为 `false` ⇒ 光栅化已给)。
fn vertex(
    scene: &PtScene,
    params: &PtParams,
    p: [f64; 3],
    n: [f64; 3],
    // ★ **G4:视线方向**(镜面瓣要它;缺省路径不用 ⇒ 逐字节不变)。
    view: [f64; 3],
    albedo: [f64; 3],
    // ★ **G4:该点的粗糙度/金属度**(镜面瓣要它)。
    roughness: f64,
    metallic: f64,
    depth: u32,
    include_directional: bool,
    include_environment: bool,
    rng: &mut Rng,
) -> [f64; 3] {
    let mut out = [0.0_f64; 3];
    let max_component = albedo[0].max(albedo[1]).max(albedo[2]);

    // ---- (1) 方向光(delta 光;MIS 权重恒为 1)----
    if include_directional && params.light_intensity > 0.0 {
        let light_dir = normalize(params.light_dir);
        let n_dot_l = dot(n, light_dir);
        if n_dot_l > 0.0 {
            let offset = surface_offset(n, light_dir);
            let origin = [
                p[0] + n[0] * offset,
                p[1] + n[1] * offset,
                p[2] + n[2] * offset,
            ];
            if !gi::any_hit(origin, light_dir, &scene.geometry, f64::INFINITY) {
                let factor = n_dot_l * params.light_intensity / std::f64::consts::PI;
                for channel in 0..3 {
                    out[channel] += albedo[channel] * factor * params.light_color[channel];
                }
            }
        }
    }

    // ---- (2) 面积光的**显式采样**(NEE;带 MIS 权重)----
    if scene.emitter_count > 0 {
        let emitter_index = (rng.next_f64() * scene.emitter_count as f64) as usize;
        let emitter_index = emitter_index.min(scene.emitter_count - 1);
        if let Some(sample) = sample_emitter_geometry(scene, emitter_index, p, rng) {
            let delta = [
                sample.point[0] - p[0],
                sample.point[1] - p[1],
                sample.point[2] - p[2],
            ];
            let direction = [
                delta[0] / sample.distance,
                delta[1] / sample.distance,
                delta[2] / sample.distance,
            ];
            let n_dot_l = dot(n, direction);
            let denom = dot(direction, sample.normal);
            if n_dot_l > 0.0 && sample.cos_light > 1.0e-6 && denom.abs() > 1.0e-9 {
                let offset = surface_offset(n, direction);
                let origin = [
                    p[0] + n[0] * offset,
                    p[1] + n[1] * offset,
                    p[2] + n[2] * offset,
                ];
                // ★ 阴影射线的**停止距离**:光线在**光源面**上的交点参数 − 余量。
                //   (直接用"到取样点的距离"会把**光源自己**算成遮挡 ⇒ 发光体照不亮任何东西
                //    —— 实测踩到:发光体测试直接返回 0。)
                let t_plane = sample.distance - offset * dot(n, sample.normal) / denom;
                let max_t = t_plane - LIGHT_EPS;
                let visible = max_t > 0.0 && !gi::any_hit(origin, direction, &scene.geometry, max_t);
                if visible {
                    let emitter = &scene.emitters[emitter_index];
                    let pdf_a = light_sampling_pdf(
                        emitter.area,
                        sample.distance,
                        sample.cos_light,
                        scene.emitter_count,
                    );
                    let pdf_b = n_dot_l / std::f64::consts::PI;
                    let (weight_a, _weight_b) = mis_weights(pdf_a, pdf_b);
                    if pdf_a > 0.0 && weight_a > 0.0 {
                        let scale = n_dot_l * weight_a / pdf_a;
                        // ★ **G4**:镜面瓣打开时,NEE 估的是**完整 BRDF**(两瓣之和)
                        //   ⇒ 与 BSDF 那条构成**同一积分**的 MIS 配对(推导 §5.5.4)。
                        let specular_brdf = if params.specular {
                            Some(brdf_value(
                                albedo,
                                n,
                                view,
                                direction,
                                roughness,
                                metallic,
                            ))
                        } else {
                            None
                        };
                        for channel in 0..3 {
                            match specular_brdf {
                                Some(value) => {
                                    out[channel] += value[channel] * scale * emitter.radiance[channel];
                                }
                                None => {
                                    out[channel] += albedo[channel]
                                        * scale
                                        * emitter.radiance[channel]
                                        / std::f64::consts::PI;
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    if depth == 0 {
        return out;
    }

    // ---- (3) BRDF 采样:要么命中发光体(MIS 权重 w_B),要么继续路径----
    // ★ **G4:混合 pdf**(漫射 + 镜面)⇒ 推导见 `path-tracing-mis.md` §5.5。
    //   `factor` = `f_r·(n·ω)/q`(= 漫射口径下的 `ρ`)⇒ 两条估计量共用它。
    let alpha = roughness.clamp(0.04, 1.0).powi(2);
    let (direction, pdf_b, factor) = if params.specular {
        let p_specular = params.specular_probability.clamp(0.0, 1.0);
        let choose_specular = rng.next_f64() < p_specular;
        let sampled = if choose_specular {
            sample_specular_ggx(alpha, n, view, rng).map(|(half, dir, pdf_s)| {
                let cos_theta = dot(n, dir).max(0.0);
                let q = bsdf_mixture_pdf(cos_theta / std::f64::consts::PI, pdf_s, p_specular);
                let value = brdf_value(albedo, n, view, dir, roughness, metallic);
                let factor = [
                    value[0] * cos_theta / q.max(1.0e-12),
                    value[1] * cos_theta / q.max(1.0e-12),
                    value[2] * cos_theta / q.max(1.0e-12),
                ];
                (dir, q, factor)
            })
        } else {
            None
        };
        match sampled {
            Some(result) => result,
            None => {
                // ★ 采样失败(全反射/退化)⇒ 退回**余弦采样**(漫射瓣)。
                let (dir, pdf_d) = cosine_sample(n, rng);
                let cos_theta = dot(n, dir).max(0.0);
                let pdf_s = specular_pdf(alpha, n, view, dir);
                let q = bsdf_mixture_pdf(pdf_d, pdf_s, p_specular);
                let value = brdf_value(albedo, n, view, dir, roughness, metallic);
                let factor = [
                    value[0] * cos_theta / q.max(1.0e-12),
                    value[1] * cos_theta / q.max(1.0e-12),
                    value[2] * cos_theta / q.max(1.0e-12),
                ];
                (dir, q, factor)
            }
        }
    } else {
        let (dir, pdf_d) = cosine_sample(n, rng);
        (dir, pdf_d, albedo)
    };
    let offset = surface_offset(n, direction);
    let origin = [
        p[0] + n[0] * offset,
        p[1] + n[1] * offset,
        p[2] + n[2] * offset,
    ];
    match gi::nearest_hit_bvh_index(origin, direction, &scene.geometry) {
        None => {
            // ★ 射线打空 ⇒ 环境项(主命中点不估 ⇒ 光栅化已经给过)。
            if include_environment {
                if let Some(environment) = params.environment {
                    for channel in 0..3 {
                        out[channel] += albedo[channel] * environment[channel];
                    }
                }
            }
        }
        Some((t_hit, index)) => {
            let emission = scene.emission[index];
            if emission[0] > 0.0 || emission[1] > 0.0 || emission[2] > 0.0 {
                // ★ **BSDF 射线命中发光体** ⇒ 这是**直接光**的一部分(MIS 权重 w_B)。
                let triangle = &scene.geometry.triangles[index];
                let normal = crate::shade::triangle_normal(triangle.a, triangle.b, triangle.c);
                // ★ 距离必须是**着色点到命中点**的距离(不是"起点到着色点"的偏移!)
                //   —— 写错成后者 ⇒ p_A 变成 1e-6 量级 ⇒ w_B ≈ 1 ⇒ **每个顶点都把
                //   发光体的全部辐亮度算进来** ⇒ 能量凭空多(实测踩到:白炉 4 跳均值 1.08 > 1)。
                let hit_point = [
                    origin[0] + direction[0] * t_hit,
                    origin[1] + direction[1] * t_hit,
                    origin[2] + direction[2] * t_hit,
                ];
                let delta = [
                    hit_point[0] - p[0],
                    hit_point[1] - p[1],
                    hit_point[2] - p[2],
                ];
                let distance =
                    (delta[0] * delta[0] + delta[1] * delta[1] + delta[2] * delta[2]).sqrt();
                let cos_light = dot(normal, [-direction[0], -direction[1], -direction[2]]).abs();
                // 找到这个发光三角面属于哪个光源组(拿它的总面积与光源个数)。
                let mut group_area = 0.0;
                for emitter in &scene.emitters {
                    if emitter.triangles.contains(&index) {
                        group_area = emitter.area;
                        break;
                    }
                }
                let pdf_a = light_sampling_pdf(
                    group_area,
                    distance,
                    cos_light,
                    scene.emitter_count,
                );
                let (_weight_a, weight_b) = mis_weights(pdf_a, pdf_b);
                for channel in 0..3 {
                    out[channel] += factor[channel] * emission[channel] * weight_b;
                }
                return out;
            }
            // ★ 命中普通面 ⇒ 继续路径(**不加 MIS 权重**:它估的是另一个积分)。
            let next_albedo = scene.albedo[index];
            // ★ **G4:该面的粗糙度/金属度**(镜面瓣用)。
            let next_roughness = scene.roughness.get(index).copied().unwrap_or(0.5);
            let next_metallic = scene.metallic.get(index).copied().unwrap_or(0.0);
            let next_normal = {
                let triangle = &scene.geometry.triangles[index];
                // ★ 法线翻到朝向入射方向那一侧(内壁也要能被照亮 —— 见 `face_ray`)。
                face_ray(
                    crate::shade::triangle_normal(triangle.a, triangle.b, triangle.c),
                    direction,
                )
            };
            // ★ **俄罗斯轮盘**:从第 `rr_start` 跳起;存活概率 `q = max(反照率)`。
            let mut continuation = 1.0;
            if params.bounces.saturating_sub(depth) >= params.rr_start {
                let q = max_component.clamp(params.rr_min, 1.0);
                if rng.next_f64() >= q {
                    return out; // 路径终止(贡献 0)
                }
                continuation = 1.0 / q;
            }
            let next = vertex(
                scene,
                params,
                [
                    origin[0] + direction[0] * t_hit,
                    origin[1] + direction[1] * t_hit,
                    origin[2] + direction[2] * t_hit,
                ],
                next_normal,
                // ★ 下一跳的视线方向 = 回去的方向(镜面瓣要它)。
                [-direction[0], -direction[1], -direction[2]],
                next_albedo,
                next_roughness,
                next_metallic,
                depth - 1,
                true,
                true,
                rng,
            );
            for channel in 0..3 {
                out[channel] += factor[channel] * continuation * next[channel];
            }
        }
    }
    out
}

/// ★ **主命中点的间接辐亮度**(线性)—— 渲染器调这个。
///
/// ★ **不含**方向光直接项与**环境项**(光栅化已经给过 ⇒ 不重复算);
///   **含**面积光直接项(NEE + MIS)与**多弹射间接光**(带阴影)。
pub fn indirect_at(
    scene: &PtScene,
    params: &PtParams,
    p: [f64; 3],
    n: [f64; 3],
    view: [f64; 3],
    albedo: [f64; 3],
    roughness: f64,
    metallic: f64,
    rng: &mut Rng,
) -> [f64; 3] {
    if scene.is_empty() {
        return [0.0; 3];
    }
    // ★ **一次顶点求值就够**:
    //   `vertex(..., depth = bounces, ...)` 内部已经把
    //   「面积光直接项(NEE + MIS)」+「多弹射间接光」一次算完
    //   ⇒ **不能**再单独调一次 `depth = 0`(那会把面积光直接项算两遍 —— 实测踩过)。
    //   `include_directional = false` / `include_environment = false`
    //   ⇒ 方向光直接项与环境项**不与光栅化重复计算**(见 `path-tracing-mis.md` §7)。
    vertex(
        scene,
        params,
        p,
        n,
        view,
        albedo,
        roughness,
        metallic,
        params.bounces,
        false,
        false,
        rng,
    )
}

// ===========================================================================
// 七、单元测试(白炉 / MIS / 确定性)
// ===========================================================================

#[cfg(test)]
mod tests {
    use super::*;

    /// 一个**闭合的白盒**(6 个面 · 12 个三角面)⇒ 射线打不出去 ⇒ 白炉。
    fn white_box(scene: &mut PtScene, half: f64) {
        let v = [
            [-half, -half, -half],
            [half, -half, -half],
            [half, half, -half],
            [-half, half, -half],
            [-half, -half, half],
            [half, -half, half],
            [half, half, half],
            [-half, half, half],
        ];
        let faces = [
            [0, 3, 2],
            [0, 2, 1], // -z
            [4, 5, 6],
            [4, 6, 7], // +z
            [0, 1, 5],
            [0, 5, 4], // -y
            [3, 7, 6],
            [3, 6, 2], // +y
            [0, 4, 7],
            [0, 7, 3], // -x
            [1, 2, 6],
            [1, 6, 5], // +x
        ];
        for f in faces {
            scene.push(
                Tri::new(v[f[0]], v[f[1]], v[f[2]]),
                [1.0, 1.0, 1.0],
                [0.0, 0.0, 0.0],
            );
        }
        scene.build_bvh();
    }

    /// ★ **白炉 · 开腔**:一个**开口的白盒**(5 个面)· 墙全白(ρ=1)· 环境辐亮度 1。
    ///
    /// ★ 为什么是"开口"而不是全封闭:全封闭时**没有光进得来** ⇒ 反射辐亮度恒为 0
    ///   (那不是白炉,是黑洞)。开口 ⇒ 环境光进得来 ⇒ 盒内辐亮度场是"最大值原理"的解
    ///   ⇒ **≤ 环境辐亮度 1**(能量不许凭空多)⇒ 这正是要断言的东西。
    fn white_cavity(scene: &mut PtScene, half: f64) {
        let v = [
            [-half, -half, -half],
            [half, -half, -half],
            [half, half, -half],
            [-half, half, -half],
            [-half, -half, half],
            [half, -half, half],
            [half, half, half],
            [-half, half, half],
        ];
        // ★ **-z 面留空**(开口)⇒ 其余四面 + 底面 = 5 个面。
        let faces = [
            [4, 5, 6],
            [4, 6, 7], // +z(顶)
            [0, 1, 5],
            [0, 5, 4], // -y
            [3, 7, 6],
            [3, 6, 2], // +y
            [1, 2, 6],
            [1, 6, 5], // +x
            [0, 4, 7],
            [0, 7, 3], // -x
        ];
        for f in faces {
            scene.push(
                Tri::new(v[f[0]], v[f[1]], v[f[2]]),
                [1.0, 1.0, 1.0],
                [0.0, 0.0, 0.0],
            );
        }
        scene.build_bvh();
    }

    /// ★ **白炉 · 凸面**:一个白色立方体(全封闭)· 环境辐亮度 1。
    ///
    /// ★ 凸 ⇒ 从表面点出发**任何方向都出得去**(不会打到自己)⇒
    ///   估计量 = ρ·L_env = **精确的 1**(没有蒙特卡洛误差)⇒ "白表面 → 1"的可判据。
    fn white_cube(scene: &mut PtScene, half: f64) {
        let v = [
            [-half, -half, -half],
            [half, -half, -half],
            [half, half, -half],
            [-half, half, -half],
            [-half, -half, half],
            [half, -half, half],
            [half, half, half],
            [-half, half, half],
        ];
        let faces = [
            [0, 3, 2],
            [0, 2, 1],
            [4, 5, 6],
            [4, 6, 7],
            [0, 1, 5],
            [0, 5, 4],
            [3, 7, 6],
            [3, 6, 2],
            [0, 4, 7],
            [0, 7, 3],
            [1, 2, 6],
            [1, 6, 5],
        ];
        for f in faces {
            scene.push(
                Tri::new(v[f[0]], v[f[1]], v[f[2]]),
                [1.0, 1.0, 1.0],
                [0.0, 0.0, 0.0],
            );
        }
        scene.build_bvh();
    }

    /// ★ **白炉 · 发光腔**:一个**全封闭的白盒**,顶面是**发光体**(辐亮度 1)。
    ///
    /// ★ 为什么是"全封闭 + 发光体"而不是"开口 + 均匀环境":
    ///   均匀环境是**全方位**的 ⇒ 封顶的墙也会直接看到它 ⇒ 盒内立刻到平衡 ⇒ 测不出"多弹射"。
    ///   封顶 + 顶面发光 ⇒ 光只能从**顶面**进来 ⇒ 弹射数 ↑ ⇒ 能量 ↑ ⇒ 平衡值 ≤ 1
    ///   (最大值原理:墙的辐亮度 ≤ 1)⇒ **能量守恒**与**多弹射增益**两条都能测。
    fn white_emitter_cavity(scene: &mut PtScene, half: f64) {
        let v = [
            [-half, -half, -half],
            [half, -half, -half],
            [half, half, -half],
            [-half, half, -half],
            [-half, -half, half],
            [half, -half, half],
            [half, half, half],
            [-half, half, half],
        ];
        let faces = [
            [0, 3, 2],
            [0, 2, 1], // -z
            [4, 5, 6],
            [4, 6, 7], // +z(顶)
            [0, 1, 5],
            [0, 5, 4], // -y
            [3, 7, 6],
            [3, 6, 2], // +y
            [0, 4, 7],
            [0, 7, 3], // -x
            [1, 2, 6],
            [1, 6, 5], // +x
        ];
        let mut emitter_triangles = Vec::new();
        for (index, f) in faces.iter().enumerate() {
            let emissive = index == 2 || index == 3; // 顶面 = 发光体
            let emission = if emissive { [1.0, 1.0, 1.0] } else { [0.0, 0.0, 0.0] };
            scene.push(
                Tri::new(v[f[0]], v[f[1]], v[f[2]]),
                [1.0, 1.0, 1.0],
                emission,
            );
            if emissive {
                emitter_triangles.push(scene.albedo.len() - 1);
            }
        }
        let area: f64 = emitter_triangles
            .iter()
            .map(|&index| PtScene::triangle_area(index, &scene.geometry.triangles))
            .sum();
        scene.emitters.push(Emitter {
            id: "furnace-top".to_string(),
            triangles: emitter_triangles,
            area,
            radiance: [1.0, 1.0, 1.0],
        });
        scene.emitter_count = scene.emitters.len();
        scene.build_bvh();
    }

    /// ★ **白炉均值**:在指定点求顶点值,取样本均值。
    fn furnace_mean(
        scene: &PtScene,
        bounces: u32,
        samples: u32,
        point: [f64; 3],
        normal: [f64; 3],
        environment: Option<[f64; 3]>,
    ) -> f64 {
        let params = PtParams {
            samples,
            bounces,
            light_intensity: 0.0, // 白炉里没有方向光
            environment,
            ..PtParams::default()
        };
        let mut total = 0.0;
        for sample in 0..samples {
            let mut rng = Rng::new(0, 0, sample as u64, 0);
            let value = vertex(
                scene,
                &params,
                point,
                normal,
                [1.0, 1.0, 1.0],
                [1.0, 1.0, 1.0],
                0.5,
                0.0,
                bounces,
                true,
                true,
                &mut rng,
            );
            total += value[0];
        }
        total / samples as f64
    }

    /// ★ **G4:镜面瓣的能量不超 1**(白炉)—— 混合 pdf 的估计量守恒。
    ///
    /// ★ 判据:白炉里**开镜面瓣** ⇒ 反射辐亮度的均值 **≤ 1**(容差来自 MC 噪声)。
    /// ★ 同时断言"镜面瓣**真的生效**"(开与关的结果不同)—— 否则这条判据是空的。
    #[test]
    fn specular_lobe_is_conservative() {
        // ★ 用**发光腔**(不是纯环境):凸面白盒里"射线打空 ⇒ 环境"那一项与瓣无关
        //   ⇒ 镜面瓣在那种场景里看不出差别 ⇒ 必须有发光体才测得到。
        let mut scene = PtScene::empty();
        white_emitter_cavity(&mut scene, 1.0);
        scene.emitter_count = scene.emitters.len();
        scene.build_bvh();
        let params = PtParams {
            samples: 64,
            bounces: 3,
            light_intensity: 0.0,
            environment: None,
            specular: true,
            specular_probability: 0.5,
            ..PtParams::default()
        };
        let point = [0.0, 0.0, -0.999];
        let normal = [0.0, 0.0, 1.0];
        let mut total = 0.0;
        let mut total_off = 0.0;
        let params_off = PtParams {
            specular: false,
            ..params
        };
        for sample in 0..64u32 {
            let mut rng = Rng::new(0, 0, sample as u64, 0);
            let value = vertex(
                &scene,
                &params,
                point,
                normal,
                [0.0, 0.0, 1.0],
                [1.0, 1.0, 1.0],
                0.3,
                0.0,
                3,
                true,
                true,
                &mut rng,
            );
            total += value[0];
            let mut rng = Rng::new(0, 0, sample as u64, 0);
            let value = vertex(
                &scene,
                &params_off,
                point,
                normal,
                [0.0, 0.0, 1.0],
                [1.0, 1.0, 1.0],
                0.3,
                0.0,
                3,
                true,
                true,
                &mut rng,
            );
            total_off += value[0];
        }
        let mean = total / 64.0;
        let mean_off = total_off / 64.0;
        assert!(
            mean <= 1.05,
            "开镜面瓣后白炉的反射辐亮度超过 1:{mean}(应当 ≤ 1 + MC 容差)"
        );
        println!("镜面瓣白炉:开 {mean:.4} · 关 {mean_off:.4}");
        assert!(
            (mean - mean_off).abs() > 1.0e-6,
            "开/关镜面瓣的结果相同 ⇒ 镜面弹射没生效"
        );
    }

    /// ★ **白炉(凸面):白表面 → 1** —— 凸面看出去全是环境 ⇒ 反射辐亮度精确等于 1。
    ///
    /// ★ 这条是"能量守恒"的**上界**判据:反射出去的辐亮度**恰好等于**进来的。
    #[test]
    fn white_furnace_white_surface_returns_exactly_one() {
        let mut scene = PtScene::empty();
        white_cube(&mut scene, 1.0);
        for bounces in [1u32, 2, 4, 8] {
            let mean = furnace_mean(
                &scene,
                bounces,
                64,
                [0.0, 0.0, 1.0],
                [0.0, 0.0, 1.0],
                Some([1.0, 1.0, 1.0]),
            );
            assert!(
                (mean - 1.0).abs() < 1.0e-9,
                "白炉 {bounces} 跳:均值 {mean:.12} 应当精确等于 1(白表面 ⇒ 能量守恒)"
            );
        }
    }

    /// ★ **白炉(发光腔):多跳能量 ≤ 1** —— 盒内辐亮度场 ≤ 发光体的辐亮度(最大值原理)。
    #[test]
    fn white_furnace_cavity_energy_never_exceeds_one() {
        let mut scene = PtScene::empty();
        white_emitter_cavity(&mut scene, 1.0);
        for bounces in [1u32, 2, 4, 8, 16] {
            let mean = furnace_mean(
                &scene,
                bounces,
                4000,
                [0.0, 0.0, -0.999],
                [0.0, 0.0, 1.0],
                None,
            );
            assert!(
                mean <= 1.0 + 0.05,
                "白炉发光腔 {bounces} 跳的均值 {mean:.4} > 1(能量凭空多)"
            );
        }
    }

    /// ★ **白炉(发光腔):跳数 ↑ ⇒ 能量 ↑**(多弹射真的把更多能量带到位)。
    #[test]
    fn white_furnace_cavity_gains_energy_with_bounces() {
        let mut scene = PtScene::empty();
        white_emitter_cavity(&mut scene, 1.0);
        let one = furnace_mean(&scene, 1, 8000, [0.0, 0.0, -0.999], [0.0, 0.0, 1.0], None);
        let four = furnace_mean(&scene, 4, 8000, [0.0, 0.0, -0.999], [0.0, 0.0, 1.0], None);
        let sixteen = furnace_mean(&scene, 16, 8000, [0.0, 0.0, -0.999], [0.0, 0.0, 1.0], None);
        assert!(
            four > one,
            "4 跳的均值 {four:.4} 应当高于 1 跳的 {one:.4}(多弹射 ⇒ 更多能量到位)"
        );
        assert!(
            sixteen > four,
            "16 跳的均值 {sixteen:.4} 应当高于 4 跳的 {four:.4}"
        );
    }

    /// ★ **MIS 权重:和恒为 1**(无偏性的前提,推导 §5.2)。
    ///
    /// ★ **例外**:`p_A = p_B = 0` ⇒ 权重无定义(0/0)⇒ 本实现给 `(0, 0)`;
    ///   这种方向**两种策略都打不中** ⇒ 对估计量的贡献本来就是 0 ⇒ 不影响无偏性。
    #[test]
    fn mis_weights_sum_to_one() {
        for pdf_a in [0.0_f64, 0.1, 1.0, 7.5, 1.0e6] {
            for pdf_b in [0.0_f64, 0.2, 3.0, 1.0e-3, 1.0e6] {
                let (wa, wb) = mis_weights(pdf_a, pdf_b);
                if pdf_a == 0.0 && pdf_b == 0.0 {
                    assert_eq!((wa, wb), (0.0, 0.0), "两个 pdf 都是 0 ⇒ 权重无定义");
                    continue;
                }
                assert!(
                    (wa + wb - 1.0).abs() < 1.0e-12,
                    "p_A={pdf_a} · p_B={pdf_b} ⇒ w_A+w_B={} (应当是 1)",
                    wa + wb
                );
                assert!((0.0..=1.0).contains(&wa) && (0.0..=1.0).contains(&wb));
            }
        }
    }

    /// ★ **确定性**:同样的种子 ⇒ 同样的样本序列;不同种子 ⇒ 不同。
    #[test]
    fn rng_is_deterministic_and_pixel_independent() {
        let mut a = Rng::new(10, 20, 3, 0);
        let mut b = Rng::new(10, 20, 3, 0);
        for _ in 0..16 {
            assert_eq!(a.next_f64(), b.next_f64(), "同种子 ⇒ 同序列");
        }
        let mut c = Rng::new(11, 20, 3, 0);
        let mut d = Rng::new(10, 20, 3, 0);
        assert_ne!(c.next_f64(), d.next_f64(), "不同像素 ⇒ 不同序列");
    }

    /// ★ **余弦采样**:方向在上半球、pdf 与 `cosθ/π` 一致。
    #[test]
    fn cosine_sample_stays_in_hemisphere() {
        let normal = [0.0, 0.0, 1.0];
        let mut rng = Rng::new(1, 2, 3, 0);
        for _ in 0..64 {
            let (direction, pdf) = cosine_sample(normal, &mut rng);
            let cos_theta = dot(normal, direction);
            assert!(cos_theta >= -1.0e-12, "方向必须在上半球(cosθ={cos_theta})");
            assert!((pdf - cos_theta.max(0.0) / std::f64::consts::PI).abs() < 1.0e-12);
        }
    }

    /// ★ **遮挡查询与最近命中一致**:被挡 ⇒ 最近命中距离 < max_t;没被挡 ⇒ 没有命中。
    #[test]
    fn any_hit_agrees_with_nearest_hit() {
        let mut scene = PtScene::empty();
        white_box(&mut scene, 1.0);
        let origin = [0.0, 0.0, 0.0];
        for direction in [
            [0.0, 0.0, 1.0],
            [0.6, 0.0, 0.8],
            [-0.3, 0.5, 0.81],
            [1.0, 0.0, 0.0],
        ] {
            let normalized = normalize(direction);
            let hit = gi::nearest_hit_bvh_index(origin, normalized, &scene.geometry);
            let blocked = gi::any_hit(origin, normalized, &scene.geometry, f64::INFINITY);
            assert_eq!(hit.is_some(), blocked, "遮挡查询与最近命中必须一致");
            if let Some((t, _)) = hit {
                assert!(
                    !gi::any_hit(origin, normalized, &scene.geometry, t * 0.5),
                    "max_t 小于命中距离 ⇒ 不该判为被挡"
                );
            }
        }
    }

    /// ★ **发光体:能挂到几何件上,并且真的照亮别的面**(NEE + MIS 的最小闭环)。
    #[test]
    fn emitter_lights_neighbouring_surface() {
        // 一个 2×2×2 的白盒;把 +z 那个面改成发光体(辐亮度 1)。
        let mut scene = PtScene::empty();
        let v = [
            [-1.0, -1.0, -1.0],
            [1.0, -1.0, -1.0],
            [1.0, 1.0, -1.0],
            [-1.0, 1.0, -1.0],
            [-1.0, -1.0, 1.0],
            [1.0, -1.0, 1.0],
            [1.0, 1.0, 1.0],
            [-1.0, 1.0, 1.0],
        ];
        let faces = [
            [0, 3, 2],
            [0, 2, 1],
            [4, 5, 6],
            [4, 6, 7],
            [0, 1, 5],
            [0, 5, 4],
            [3, 7, 6],
            [3, 6, 2],
            [0, 4, 7],
            [0, 7, 3],
            [1, 2, 6],
            [1, 6, 5],
        ];
        let mut emitter_triangles = Vec::new();
        for (index, f) in faces.iter().enumerate() {
            let emissive = index == 2 || index == 3; // +z 面
            let emission = if emissive { [1.0, 1.0, 1.0] } else { [0.0, 0.0, 0.0] };
            scene.push(
                Tri::new(v[f[0]], v[f[1]], v[f[2]]),
                [0.8, 0.8, 0.8],
                emission,
            );
            if emissive {
                emitter_triangles.push(scene.albedo.len() - 1);
            }
        }
        let area: f64 = emitter_triangles
            .iter()
            .map(|&index| PtScene::triangle_area(index, &scene.geometry.triangles))
            .sum();
        scene.emitters.push(Emitter {
            id: "top".to_string(),
            triangles: emitter_triangles,
            area,
            radiance: [1.0, 1.0, 1.0],
        });
        scene.emitter_count = scene.emitters.len();
        scene.build_bvh();

        // 底面中心往上看 ⇒ 应当看到顶面的发光体 ⇒ 辐亮度 > 0。
        let params = PtParams {
            light_intensity: 0.0,
            environment: None,
            ..PtParams::default()
        };
        let mut rng = Rng::new(0, 0, 0, 0);
        let value = vertex(
            &scene,
            &params,
            [0.0, 0.0, -0.999],
            [0.0, 0.0, 1.0],
            [0.8, 0.8, 0.8],
            [1.0, 1.0, 1.0],
            0.5,
            0.0,
            0,
            false,
            false,
            &mut rng,
        );
        assert!(
            value[0] > 0.0,
            "发光体应当照亮底面(得到 {})",
            value[0]
        );
    }
}
