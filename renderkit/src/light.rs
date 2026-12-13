//! `cprime_light` —— **渲染光源与阴影**的**纯函数模块**(SP-56 · W-10 · B-12)。
//!
//! 依据:SP-56(渲染光源是**视觉层的观测声明**,不进空间定义:相机是机器硬件所以是成员、
//! 渲染光源不是;光的几局若真影响物理 ⇒ 那它就不是渲染光源 ⇒ 走成员 + 成员变量)·
//! W-10(场景)· B-12("看起来"与"是"不是一回事:纹理里的金属不会导电、光照里的热不会传热)·
//! SP-54(真实度旋钮是纯观测侧)· SP-54b(观测对运动的灵敏度必须可测)·
//! ADR-0036(并行管理的定位)· ADR-0039(N 组压测结论)· ADR-0040(内核语言与扩展边界)·
//! ADR-0041(数值域契约)· ADR-0043(外部扩展装载面)· ADR-0047(存储分层与二进制记录格式)·
//! ADR-0048(帧长与变长帧的定位)。
//!
//! ★ **本文件是纯函数模块**:零 IO · 零状态 · 零第三方依赖(只用 std)。
//! ★ **只做观测**:这里的每一个函数只产出"光照因子"与"像素颜色";
//!   **不碰**状态 · 判定记录 · 时间步 ⇒ 换光源**不改变任何物理结论**(SP-56)。
//! ★ **阴影 ≠ 遮挡**:阴影**只改颜色**;深度缓冲与掩码**一字不动**
//!   ⇒ 掩码仍然是"这个像素看得见的是哪个件"(SP-44 不受影响)。
//!
//! ## 这个文件为什么带 `fn main`
//!
//! 它放在 `src/bin/` 下 ⇒ Cargo 把它当成独立二进制(不能改 `Cargo.toml`)。
//! ⇒ 这里给**演示 / 自测**入口(`--demo` / `--selftest`)。

use std::time::Instant;

// ===========================================================================
// 一、几何与光源参数
// ===========================================================================

/// 一个三角形(世界坐标)。**纯数据**:渲染器把几何喂进来,本模块不碰 IO。
#[derive(Clone, Copy, Debug)]
pub struct Tri {
    pub a: [f64; 3],
    pub b: [f64; 3],
    pub c: [f64; 3],
}

impl Tri {
    pub fn new(a: [f64; 3], b: [f64; 3], c: [f64; 3]) -> Tri {
        Tri { a, b, c }
    }
}

/// **渲染光源**(视觉层的观测声明 —— 写进**视觉映射表的光源段**,不进空间定义)。
#[derive(Clone, Debug)]
pub struct Light {
    /// 灯的标识(出处里可查)。
    pub id: String,
    /// 光向(世界坐标,**指向光源**);用到之前单位化。
    pub direction: [f64; 3],
    /// 强度(0…1;乘到漫反射项上)。
    pub intensity: f64,
    /// 颜色(RGB 0…1)。
    pub color: [f64; 3],
    /// 是否渲阴影(第二遍几何 ⇒ 帧内并行度仍是 1)。
    pub shadow: bool,
    /// 光源正交投影的**覆盖半径**(米):光深度图覆盖场景中心的这个半径。
    pub ortho_scale: f64,
    /// 深度偏置(米):比较时加在遮挡体深度上,避免"自己挡自己"。
    pub depth_bias: f64,
    /// 光深度图的边长(像素)。
    pub resolution: u32,
    /// PCF 采样数:1 = 硬阴影;>1 = **Poisson 盘**采样(边缘更软、更均匀)。
    pub pcf_taps: u32,
    /// PCF 采样半径(纹素):Poisson 点的分布半径(越大 ⇒ 阴影越软)。
    pub pcf_radius: f64,
    /// ★ **面积光的角直径**(度,从场景看):0 = 点光(硬阴影,旧行为);
    ///   >0 ⇒ 按 `area_samples` 个方向采样 ⇒ 半影(遮挡体越远越软 —— 真面积光的物理)。
    pub area_angle_deg: f64,
    /// 面积光的方向采样数(1…8;1 = 旧行为)。方向取自**固定 Poisson 盘** ⇒ 逐字节可复现。
    pub area_samples: u32,
    /// ★★ **光深度图的重心坐标口径**(G8.5 定档 · G8.6 改缺省):
    ///   · `Fixed`(**缺省**)= 修正后的口径(权重按顶点归位)⇒ 深度值是对的 ⇒ 阴影的几何是对的;
    ///   · `Legacy` = 旧口径 ⇒ **只**用来复现"修复前的旧字节"(权重是**轮转**的:
    ///     w0=w_C · w1=w_A · w2=w_B ⇒ 深度插值到错的顶点上 ⇒ 阴影大面积错乱)。
    ///   ★ **为什么缺省是 `fixed`**:缺省路径必须是对的 —— 交付一个"默认把阴影渲错"的
    ///     渲染器,等于交付一个错的渲染器。G8.5 为了保全证据轨字节而"缺省保持 legacy",
    ///     那是**当时**的权宜;G8.6 的裁决是**默认必须是正确的**,并把因此受影响的
    ///     基线**显式、有据、可追溯地**刷新(见 `conformance/store-checks.md` §71)。
    ///   ★ `legacy` **保留**(不是删掉):它是"复现旧字节"的档,用于复现旧证据与做对照。
    pub weights: ShadowWeights,
}

/// ★★ **光深度图的重心坐标口径**(G8.5 定档 · G8.6 改缺省)—— 见 [`Light::weights`]。
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ShadowWeights {
    /// 旧口径(**权重被轮转** ⇒ 阴影几何是错的)⇒ 只用于复现旧字节;**不是**缺省。
    Legacy,
    /// 修正后的口径(权重按顶点归位)⇒ **缺省**。
    Fixed,
}

impl Default for ShadowWeights {
    /// ★ **缺省 = `Fixed`**(G8.6 的裁决:默认必须是正确的)。
    ///   `Legacy` 保留为"复现旧字节"的档 ⇒ 显式 `--shadow-weights legacy` 仍然可用。
    fn default() -> ShadowWeights {
        ShadowWeights::Fixed
    }
}

impl ShadowWeights {
    /// 从命令行/字符串解析(不认识的口径 ⇒ 返回 `None` ⇒ 调用方报错 ⇒ 不许悄悄回落)。
    pub fn parse(text: &str) -> Option<ShadowWeights> {
        match text {
            "legacy" => Some(ShadowWeights::Legacy),
            "fixed" => Some(ShadowWeights::Fixed),
            _ => None,
        }
    }

    /// 字符串形式(写进出处/机检报告)。
    pub fn as_str(self) -> &'static str {
        match self {
            ShadowWeights::Legacy => "legacy",
            ShadowWeights::Fixed => "fixed",
        }
    }
}

impl Default for Light {
    /// 缺省 = **关闭阴影**的方向光(明暗由漫反射那档管)。
    fn default() -> Light {
        Light {
            id: "key".to_string(),
            direction: [0.4, -0.6, 0.7],
            intensity: 1.0,
            color: [1.0, 1.0, 1.0],
            shadow: false,
            ortho_scale: 1.2,
            depth_bias: 0.002,
            resolution: 256,
            pcf_taps: 1,
            pcf_radius: 1.5,
            area_angle_deg: 0.0,
            area_samples: 1,
            weights: ShadowWeights::default(),
        }
    }
}

// ===========================================================================
// 二、光空间(正交投影)
// ===========================================================================

/// 光空间基:`forward` = 从光源看向场景的方向;`right` / `up` 与它正交。
#[derive(Clone, Copy, Debug)]
pub struct LightBasis {
    pub forward: [f64; 3],
    pub right: [f64; 3],
    pub up: [f64; 3],
    /// 光空间原点(场景中心附近即可)。
    pub origin: [f64; 3],
}

pub fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

pub fn cross(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}

pub fn normalize(v: [f64; 3]) -> [f64; 3] {
    let length = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt();
    if length <= 0.0 || !length.is_finite() {
        return v;
    }
    [v[0] / length, v[1] / length, v[2] / length]
}

/// 构造光空间基(`direction` 指向光源 ⇒ 视线方向是它的反方向)。
///
/// ★ `right` 的取法:用**世界 z 轴**做参考(除非它与视线几乎平行,才换一个轴)
///   ⇒ 固定规则 ⇒ 同一光向永远得到同一个基 ⇒ 逐字节可复现。
pub fn light_basis(direction: [f64; 3], origin: [f64; 3]) -> LightBasis {
    let forward = normalize([-direction[0], -direction[1], -direction[2]]);
    let reference = if forward[2].abs() < 0.9 {
        [0.0, 0.0, 1.0]
    } else {
        [1.0, 0.0, 0.0]
    };
    let right = normalize(cross(reference, forward));
    let up = cross(forward, right);
    LightBasis {
        forward,
        right,
        up,
        origin,
    }
}

/// 世界坐标 ⇒ 光空间坐标:`x` / `y` 是光平面上的偏移(米),`z` 是**沿视线方向的距离**(米,越大越远)。
pub fn to_light_space(basis: &LightBasis, p: [f64; 3]) -> [f64; 3] {
    let d = [p[0] - basis.origin[0], p[1] - basis.origin[1], p[2] - basis.origin[2]];
    [
        dot(d, basis.right),
        dot(d, basis.up),
        dot(d, basis.forward),
    ]
}

// ===========================================================================
// 三、光深度图(第二遍几何的产物)
// ===========================================================================

/// **光深度图**:每个纹素记"从光源看过去最近的遮挡体的光空间深度"。
///
/// 值越小 = 离光源越近 = 遮挡得更靠前;没有命中 = `f64::INFINITY`。
#[derive(Clone, Debug)]
pub struct LightDepthMap {
    pub resolution: u32,
    /// 正交覆盖半径(米):与光空间 `x` / `y` 的取值范围对应。
    pub scale: f64,
    /// `resolution × resolution` 个深度值(行优先,行 = 光空间 y 从上到下)。
    pub depths: Vec<f64>,
}

impl LightDepthMap {
    pub fn empty(resolution: u32, scale: f64) -> LightDepthMap {
        LightDepthMap {
            resolution,
            scale,
            depths: vec![f64::INFINITY; (resolution as usize) * (resolution as usize)],
        }
    }

    pub fn get(&self, x: usize, y: usize) -> f64 {
        self.depths[y * self.resolution as usize + x]
    }
}

/// **第二遍几何**:从光视角把三角形渲成一张深度图(纯函数;固定遍历序 ⇒ 逐字节可复现)。
///
/// ★ 正交投影 ⇒ 深度在光平面上是**线性**的 ⇒ 不需要透视校正。

/// ★★ **重心坐标**(G8.5 修 bug 时抽出来的纯函数)⇒ 可以**直接单测**。
///
/// ★ **按顶点归位**:返回 `(w_A, w_B, w_C)` —— P = w_A·A + w_B·B + w_C·C。
///   旧写法算的是 `cross(B−A, P−A)/area` ⇒ 那其实是 **C 的权重**
///   (P=A 时为 0、P=C 时为 1)⇒ 三个权重被**轮转**了(旧: w0=w_C · w1=w_A · w2=w_B)
///   ⇒ 深度被**插值到错误的顶点上** ⇒ 光深度图里的深度是乱的 ⇒ 阴影大面积错乱
///   (G8 的跨实现对拍实测:Cornell 盒几乎整幅被判成"在阴影里")。
///   正确的重心坐标:w_A = cross(B−P, C−P)/area · w_B = cross(C−P, A−P)/area · w_C = 1−w_A−w_B。
/// ★ **这条是 `fixed` 口径的实现**(缺省)⇒ `legacy` 分支是"复现旧字节"的那一份。
///
/// ★ 点在三角形外 ⇒ 返回 `None`(调用方跳过该纹素)。
fn barycentric(
    pa: [f64; 3],
    pb: [f64; 3],
    pc: [f64; 3],
    sx: f64,
    sy: f64,
    area: f64,
) -> Option<(f64, f64, f64)> {
    let w_a = ((pb[0] - sx) * (pc[1] - sy) - (pb[1] - sy) * (pc[0] - sx)) / area;
    let w_b = ((pc[0] - sx) * (pa[1] - sy) - (pc[1] - sy) * (pa[0] - sx)) / area;
    let w_c = 1.0 - w_a - w_b;
    if w_a < 0.0 || w_b < 0.0 || w_c < 0.0 {
        return None;
    }
    Some((w_a, w_b, w_c))
}

/// ★ 只保留**最近**的遮挡体(深度更小者胜)—— 与主渲染器的"先写者胜"同一口径。
pub fn build_light_depth_map(triangles: &[Tri], light: &Light) -> LightDepthMap {
    let mut map = LightDepthMap::empty(light.resolution, light.ortho_scale);
    if light.resolution == 0 || light.ortho_scale <= 0.0 {
        return map;
    }
    let basis = light_basis(light.direction, [0.0, 0.0, 0.0]);
    let resolution = light.resolution as usize;
    let scale = light.ortho_scale;
    for triangle in triangles {
        let pa = to_light_space(&basis, triangle.a);
        let pb = to_light_space(&basis, triangle.b);
        let pc = to_light_space(&basis, triangle.c);
        let area = (pb[0] - pa[0]) * (pc[1] - pa[1]) - (pb[1] - pa[1]) * (pc[0] - pa[0]);
        if area.abs() < 1e-12 {
            continue; // 退化或与光平面平行
        }
        let min_x = pa[0].min(pb[0]).min(pc[0]).min(0.0);
        let max_x = pa[0].max(pb[0]).max(pc[0]).max(0.0);
        let min_y = pa[1].min(pb[1]).min(pc[1]).min(0.0);
        let max_y = pa[1].max(pb[1]).max(pc[1]).max(0.0);
        let to_texel = |value: f64| -> f64 { (value / scale * 0.5 + 0.5) * resolution as f64 };
        let x0 = to_texel(min_x).floor().max(0.0) as usize;
        let x1 = (to_texel(max_x).ceil() as isize)
            .min(resolution as isize - 1)
            .max(0) as usize;
        let y0 = to_texel(min_y).floor().max(0.0) as usize;
        let y1 = (to_texel(max_y).ceil() as isize)
            .min(resolution as isize - 1)
            .max(0) as usize;
        for ty in y0..=y1 {
            let sy = (ty as f64 + 0.5) / resolution as f64 * 2.0 - 1.0;
            for tx in x0..=x1 {
                let sx = (tx as f64 + 0.5) / resolution as f64 * 2.0 - 1.0;
                // ★★ **重心坐标口径**(G8.5 定档 · G8.6 改缺省):
                //   `fixed`(**缺省**)= 权重按顶点归位 ⇒ 深度值是对的 ⇒ 阴影几何是对的;
                //   `legacy` = 旧写法(权重轮转)⇒ 只用来复现修复前的旧字节(不是缺省)。
                let depth = match light.weights {
                    ShadowWeights::Legacy => {
                        let w0 = ((pb[0] - pa[0]) * (sy - pa[1]) - (pb[1] - pa[1]) * (sx - pa[0])) / area;
                        let w1 = ((pc[0] - pb[0]) * (sy - pb[1]) - (pc[1] - pb[1]) * (sx - pb[0])) / area;
                        let w2 = 1.0 - w0 - w1;
                        if w0 < 0.0 || w1 < 0.0 || w2 < 0.0 {
                            continue;
                        }
                        w0 * pa[2] + w1 * pb[2] + w2 * pc[2]
                    }
                    ShadowWeights::Fixed => {
                        let Some((w_a, w_b, w_c)) = barycentric(pa, pb, pc, sx, sy, area) else {
                            continue;
                        };
                        w_a * pa[2] + w_b * pb[2] + w_c * pc[2]
                    }
                };
                let index = ty * resolution + tx;
                if depth < map.depths[index] {
                    map.depths[index] = depth;
                }
            }
        }
    }
    map
}

// ===========================================================================
// 四、阴影因子(查询)
// ===========================================================================

/// **阴影因子**:0 = 全暗(在阴影里),1 = 全亮。
///
/// ★ 走的是**光深度图查询**(不直接扫几何)—— 理由见文件头:几何是渲染器的事,
///   本模块只负责"给定光深度图 ⇒ 这个点被挡了多少"。
/// ★ 落在光深度图**覆盖范围之外** ⇒ 返回 1(不暗)—— 明确写出来,不做隐式处理。
pub fn shadow_factor(world_pos: [f64; 3], light: &Light, depth_map: &LightDepthMap) -> f64 {
    shadow_factor_taps(world_pos, light, depth_map, 0, 0)
}

/// **带抖动的版本**(L3-a 确定性抖动入口):
/// · `tap_offset` ≠ 0 ⇒ Poisson 盘采样表**旋转**(采样数 < 8 时换到不同的 tap 子集);
/// · `jitter_seed` ≠ 0 ⇒ 每个 tap 的**位置**加一份由 seed 决定的亚纹素偏移(±0.5 纹素)
///   ⇒ **采样数 = 8(全集合)时也有抖动效果**(旋转对全集合是恒等变换 ⇒ 上一版踩到)。
/// ★ 两个都为 0 = 旧行为(逐字节不变);seed 由调用方按**像素坐标哈希**给出 ⇒ 确定性。
pub fn shadow_factor_taps(
    world_pos: [f64; 3],
    light: &Light,
    depth_map: &LightDepthMap,
    tap_offset: usize,
    jitter_seed: u64,
) -> f64 {
    let basis = light_basis(light.direction, [0.0, 0.0, 0.0]);
    let lp = to_light_space(&basis, world_pos);
    shadow_factor_in_light_space_taps(lp, light, depth_map, tap_offset, jitter_seed)
}

/// 同上,但输入已经是光空间坐标(省掉一次基变换;主渲染器可复用)。
pub fn shadow_factor_in_light_space(
    lp: [f64; 3],
    light: &Light,
    depth_map: &LightDepthMap,
) -> f64 {
    shadow_factor_in_light_space_taps(lp, light, depth_map, 0, 0)
}

/// 同上,但输入已经是光空间坐标(省掉一次基变换;主渲染器可复用)。
/// `tap_offset` / `jitter_seed` 的口径见 [`shadow_factor_taps`](fn.shadow_factor_taps.html)。
pub fn shadow_factor_in_light_space_taps(
    lp: [f64; 3],
    light: &Light,
    depth_map: &LightDepthMap,
    tap_offset: usize,
    jitter_seed: u64,
) -> f64 {
    if !light.shadow {
        return 1.0;
    }
    let resolution = depth_map.resolution as usize;
    if resolution == 0 {
        return 1.0;
    }
    let scale = depth_map.scale;
    if lp[0].abs() > scale || lp[1].abs() > scale {
        return 1.0; // 覆盖范围之外 ⇒ 不暗(明确约定)
    }
    let to_texel = |value: f64| -> f64 { (value / scale * 0.5 + 0.5) * resolution as f64 };
    let fx = to_texel(lp[0]);
    let fy = to_texel(lp[1]);
    let base_x = fx.floor() as isize;
    let base_y = fy.floor() as isize;
    // ★ **Poisson 盘**采样(固定 8 点)⇒ 阴影边缘均匀、更软;
    //   1 个采样点 ⇒ 硬阴影(旧行为)。
    let pattern = poisson8();
    let count = (light.pcf_taps as usize).min(pattern.len()).max(1);
    let radius = light.pcf_radius.max(0.0);
    let mut sum = 0.0f64;
    let mut used = 0usize;
    for index in 0..count {
        // ★ **确定性抖动**:tap 表按 `tap_offset` 旋转(子集换 tap)+ 每个 tap 的位置加
        //   由 `jitter_seed` 决定的亚纹素偏移(全集合时也有抖动效果)。
        //   同一像素同一 seed ⇒ 逐字节可复现;seed = 0 ⇒ 与旧行为逐位相同。
        let tap = pattern[(index + tap_offset) % pattern.len()];
        let (jx, jy) = if jitter_seed == 0 {
            (0.0_f64, 0.0_f64)
        } else {
            let h1 = (jitter_seed ^ (index as u64 + 1).wrapping_mul(2654435761)) % 1024;
            let h2 = ((jitter_seed >> 17) ^ (index as u64 + 1).wrapping_mul(40503)) % 1024;
            (h1 as f64 / 1024.0 - 0.5, h2 as f64 / 1024.0 - 0.5)
        };
        let ox = tap[0] + jx;
        let oy = tap[1] + jy;
        let tx = (base_x + (ox * radius).round() as isize)
            .clamp(0, resolution as isize - 1) as usize;
        let ty = (base_y + (oy * radius).round() as isize)
            .clamp(0, resolution as isize - 1) as usize;
        let stored = depth_map.get(tx, ty);
        if !stored.is_finite() {
            sum += 1.0; // 没有遮挡体 ⇒ 亮
        } else if lp[2] > stored + light.depth_bias {
            sum += 0.0; // 比遮挡体更远 ⇒ 在阴影里
        } else {
            sum += 1.0;
        }
        used += 1;
    }
    if used == 0 {
        1.0
    } else {
        sum / used as f64
    }
}

/// **固定的 Poisson 盘 8 点**(单位圆内)—— PCF 采样点。
///
/// ★ 固定常量 ⇒ 逐字节可复现(不随机、不依赖帧号)。
pub fn poisson8() -> [[f64; 2]; 8] {
    [
        [-0.326, -0.406],
        [-0.840, -0.074],
        [-0.696, 0.457],
        [-0.203, 0.621],
        [0.962, -0.195],
        [0.473, -0.480],
        [0.519, 0.767],
        [0.185, -0.893],
    ]
}

// ===========================================================================
// 四·五、面积光(方向采样)—— L2 软阴影的地基
// ===========================================================================

/// ★ **面积光的方向采样**(确定性):把方向光看成一个角直径 `area_angle_deg` 的圆盘光源,
///   在垂直于光向的平面里取 `area_samples` 个固定偏移(Poisson 盘前 K 个点)⇒
///   每个偏移一个光向 ⇒ 分别建深度图、分别测可见性、取平均 ⇒ **半影**。
///
/// ★ 角度 ≤ 0 或采样 ≤ 1 ⇒ 只返回原方向(逐字节 = 旧行为)。
///   固定常量偏移 ⇒ 同版本同结果(确定性模式承诺不破)。
pub fn area_directions(light: &Light) -> Vec<[f64; 3]> {
    let angle = light.area_angle_deg.max(0.0);
    let samples = (light.area_samples as usize).min(poisson8().len()).max(1);
    if angle <= 0.0 || samples <= 1 {
        return vec![normalize(light.direction)];
    }
    let dir = normalize(light.direction);
    let basis = light_basis(dir, [0.0, 0.0, 0.0]);
    let spread = (angle.to_radians() * 0.5).sin();
    let pattern = poisson8();
    (0..samples)
        .map(|index| {
            let (ox, oy) = (pattern[index][0], pattern[index][1]);
            normalize([
                dir[0] + (basis.right[0] * ox + basis.up[0] * oy) * spread,
                dir[1] + (basis.right[1] * ox + basis.up[1] * oy) * spread,
                dir[2] + (basis.right[2] * ox + basis.up[2] * oy) * spread,
            ])
        })
        .collect()
}

// ===========================================================================
// 五、对照实现(直接扫几何)
// ===========================================================================

/// **直接扫几何**:从点 `p` 沿 `direction`(指向光源)打一条射线,看有没有被挡住。
///
/// ★ 这是**对照实现**:主渲染器不用它(那要每像素扫一遍几何 ⇒ 太贵);
///   它存在的意义是**自证**:"光深度图查询"与"精确射线求交"给出同一个答案。
/// ★ 用的求交是 Möller–Trumbore(纯函数、闭式、确定性)。
pub fn occluded_by_geometry(p: [f64; 3], direction: [f64; 3], triangles: &[Tri]) -> bool {
    let d = normalize(direction);
    for triangle in triangles {
        if ray_hits_triangle(p, d, triangle) {
            return true;
        }
    }
    false
}

/// Möller–Trumbore:射线与三角形是否相交(只判"有没有",不求参数)。
fn ray_hits_triangle(origin: [f64; 3], direction: [f64; 3], triangle: &Tri) -> bool {
    let edge1 = [
        triangle.b[0] - triangle.a[0],
        triangle.b[1] - triangle.a[1],
        triangle.b[2] - triangle.a[2],
    ];
    let edge2 = [
        triangle.c[0] - triangle.a[0],
        triangle.c[1] - triangle.a[1],
        triangle.c[2] - triangle.a[2],
    ];
    let h = cross(direction, edge2);
    let det = dot(edge1, h);
    if det.abs() < 1e-12 {
        return false; // 平行
    }
    let inv_det = 1.0 / det;
    let s = [
        origin[0] - triangle.a[0],
        origin[1] - triangle.a[1],
        origin[2] - triangle.a[2],
    ];
    let u = dot(s, h) * inv_det;
    if u < 0.0 || u > 1.0 {
        return false;
    }
    let q = cross(s, edge1);
    let v = dot(direction, q) * inv_det;
    if v < 0.0 || u + v > 1.0 {
        return false;
    }
    let t = dot(edge2, q) * inv_det;
    t > 1e-9 // 交点在射线前方
}

// ===========================================================================
// 六、上色(阴影只改颜色)
// ===========================================================================

/// **把阴影因子乘到颜色上**。
///
/// ★ 只吃 RGB ⇒ **深度缓冲与掩码不可能被改** ⇒ 阴影 ≠ 遮挡(SP-44 不受影响)。
pub fn apply_shadow(rgb: [u8; 3], factor: f64) -> [u8; 3] {
    let factor = factor.clamp(0.0, 1.0);
    let scale = |channel: u8| -> u8 {
        let value = (channel as f64 * factor).round();
        if value <= 0.0 {
            0
        } else if value >= 255.0 {
            255
        } else {
            value as u8
        }
    };
    [scale(rgb[0]), scale(rgb[1]), scale(rgb[2])]
}

/// 光源颜色 × 强度 × 阴影因子 ⇒ 落到基色上。
///
/// 口径:**阴影只乘直射项**(直射被挡 ⇒ 只剩环境光)—— 这里给的是"直射项的系数";
/// 环境光由漫反射那档负责 ⇒ 阴影不会把面压成纯黑。
pub fn direct_light_factor(light: &Light, shadow_factor: f64) -> f64 {
    light.intensity.clamp(0.0, 1.0) * shadow_factor.clamp(0.0, 1.0)
}

// ===========================================================================
// 七、出处(旋钮组合可序列化)
// ===========================================================================

/// 光源参数 ⇒ 键值对(供 manifest 的出处写;顺序固定 ⇒ 逐字节可复现)。
pub fn knob_pairs(light: &Light) -> Vec<(String, String)> {
    let direction = normalize(light.direction);
    vec![
        ("light_id".to_string(), light.id.clone()),
        ("light_direction".to_string(), format!("{},{},{}", direction[0], direction[1], direction[2])),
        ("light_intensity".to_string(), format!("{}", light.intensity)),
        (
            "light_color".to_string(),
            format!("{},{},{}", light.color[0], light.color[1], light.color[2]),
        ),
        ("light_shadow".to_string(), light.shadow.to_string()),
        ("shadow_map_resolution".to_string(), light.resolution.to_string()),
        ("shadow_bias_m".to_string(), format!("{}", light.depth_bias)),
        ("shadow_ortho_scale_m".to_string(), format!("{}", light.ortho_scale)),
    ]
}

/// 光源参数 ⇒ 一行文本(给人看的)。
pub fn knob_summary(light: &Light) -> String {
    knob_pairs(light)
        .iter()
        .map(|(key, value)| format!("{key}={value}"))
        .collect::<Vec<String>>()
        .join(" ")
}

// ===========================================================================
// 八、演示与自检(独立二进制入口)
// ===========================================================================
//
// ↓↓↓ 以下只服务于"独立编译 + 自证";渲染主体接入时**不需要**这一段 ↓↓↓

/// 演示场景:一块**地面** + 一个**立方体**(投影落在地面上)+ 一堵**挡板**(制造第二层阴影)。
///
/// ★ 返回两样东西:**接收者**(全部几何)与**投影者**(立方体 + 挡板)。
///   地面**只接收、不投影** —— 这正是渲染器的常规做法,也避免"自己挡自己"的
///   阴影痤疮(地面既是接收者又是投影者时,纹素量化会让大片地面被误判成阴影)。
fn demo_scene() -> (Vec<Tri>, Vec<Tri>) {
    let mut out = Vec::new();
    fn quad(out: &mut Vec<Tri>, a: [f64; 3], b: [f64; 3], c: [f64; 3], d: [f64; 3]) {
        out.push(Tri::new(a, b, c));
        out.push(Tri::new(a, c, d));
    }
    // 地面(z = 0,大平面)
    quad(
        &mut out,
        [-2.0, -2.0, 0.0],
        [2.0, -2.0, 0.0],
        [2.0, 2.0, 0.0],
        [-2.0, 2.0, 0.0],
    );
    // 立方体(边长 0.6,坐在地面上)
    let lo = [-0.3, -0.3, 0.0];
    let hi = [0.3, 0.3, 0.6];
    let p = [
        [lo[0], lo[1], lo[2]],
        [hi[0], lo[1], lo[2]],
        [hi[0], hi[1], lo[2]],
        [lo[0], hi[1], lo[2]],
        [lo[0], lo[1], hi[2]],
        [hi[0], lo[1], hi[2]],
        [hi[0], hi[1], hi[2]],
        [lo[0], hi[1], hi[2]],
    ];
    let faces = [
        (0, 3, 2, 1),
        (4, 5, 6, 7),
        (0, 1, 5, 4),
        (1, 2, 6, 5),
        (2, 3, 7, 6),
        (3, 0, 4, 7),
    ];
    for (i0, i1, i2, i3) in faces {
        out.push(Tri::new(p[i0], p[i1], p[i2]));
        out.push(Tri::new(p[i0], p[i2], p[i3]));
    }
    // 挡板(立在 x = 0.9 处,竖直)⇒ 从光源看过去会挡住地面的一部分
    quad(
        &mut out,
        [0.9, -0.8, 0.0],
        [0.9, 0.8, 0.0],
        [0.9, 0.8, 0.9],
        [0.9, -0.8, 0.9],
    );
    // 投影者 = 立方体 + 挡板(**不含地面**)。
    let casters: Vec<Tri> = out.iter().skip(6).copied().collect();
    (out, casters)
}

/// 地面上的一批采样点(用来量"有多少点在阴影里")。
fn demo_sample_points() -> Vec<[f64; 3]> {
    let mut out = Vec::new();
    let mut x = -1.4;
    while x <= 1.4 {
        let mut y = -1.4;
        while y <= 1.4 {
            out.push([x, y, 0.0]);
            y += 0.2;
        }
        x += 0.2;
    }
    out
}

fn demo() {
    let (triangles, casters) = demo_scene();
    let points = demo_sample_points();

    println!("=== 光源参数(视觉层的观测声明;不进空间定义) ===");
    let light_a = Light {
        id: "key-a".to_string(),
        direction: [0.4, -0.6, 0.7],
        shadow: true,
        resolution: 512,
        ..Light::default()
    };
    let light_b = Light {
        id: "key-b".to_string(),
        direction: [-0.5, -0.7, 0.5],
        shadow: true,
        resolution: 512,
        ..Light::default()
    };
    println!("  A: {}", knob_summary(&light_a));
    println!("  B: {}", knob_summary(&light_b));

    println!("\n=== 第二遍几何:渲两张光深度图 ===");
    let start = Instant::now();
    let map_a = build_light_depth_map(&casters, &light_a);
    let elapsed_a = start.elapsed().as_secs_f64();
    let start = Instant::now();
    let map_b = build_light_depth_map(&casters, &light_b);
    let elapsed_b = start.elapsed().as_secs_f64();
    println!("  A: {} 个纹素 · 耗时 {elapsed_a:.4}s", map_a.depths.len());
    println!("  B: {} 个纹素 · 耗时 {elapsed_b:.4}s", map_b.depths.len());
    println!(
        "  两个光向 ⇒ 深度图不同 = {}",
        map_a.depths != map_b.depths
    );

    println!("\n=== 阴影因子 vs 直接射线求交(两条路径对照) ===");
    for (label, light, map) in [("A", &light_a, &map_a), ("B", &light_b, &map_b)] {
        let mut shadowed_by_map = 0usize;
        let mut shadowed_by_ray = 0usize;
        let mut agree = 0usize;
        for point in &points {
            let factor = shadow_factor(*point, light, map);
            let by_map = factor < 0.5;
            let by_ray = occluded_by_geometry(*point, light.direction, &casters);
            if by_map {
                shadowed_by_map += 1;
            }
            if by_ray {
                shadowed_by_ray += 1;
            }
            if by_map == by_ray {
                agree += 1;
            }
        }
        println!(
            "  光 {label}: 采样点 {} 个 · 深度图判阴影 {} 个 · 射线判阴影 {} 个 · 两者一致 {} 个({:.1}%)",
            points.len(),
            shadowed_by_map,
            shadowed_by_ray,
            agree,
            100.0 * agree as f64 / points.len() as f64
        );
    }

    println!("\n=== 阴影只改颜色 ===");
    let mut rgb = vec![200u8; 16];
    let depth = vec![7i64; 16];
    let mask = vec![3u16; 16];
    let depth_before = depth.clone();
    let mask_before = mask.clone();
    for (index, pixel) in rgb.chunks_exact_mut(3).enumerate() {
        let factor = if index % 2 == 0 { 0.25 } else { 1.0 };
        let shaded = apply_shadow([pixel[0], pixel[1], pixel[2]], factor);
        pixel.copy_from_slice(&shaded);
    }
    println!(
        "  颜色变了 = {} · 深度逐字节相同 = {} · 掩码逐字节相同 = {}",
        rgb.iter().zip([200u8; 16].iter()).filter(|(a, b)| a != b).count() > 0,
        depth == depth_before,
        mask == mask_before
    );

    println!("\n=== 确定性 ===");
    let map_a2 = build_light_depth_map(&triangles, &light_a);
    let map_a3 = build_light_depth_map(&triangles, &light_a);
    println!(
        "  同参数渲两次光深度图逐字节相同 = {}",
        map_a2.depths == map_a3.depths
    );
    let p = [0.1, -0.2, 0.0];
    println!(
        "  同一采样点的阴影因子两次相同 = {}",
        shadow_factor(p, &light_a, &map_a) == shadow_factor(p, &light_a, &map_a2)
    );
}

fn selftest() {
    // 1) 光空间基:正交且单位长。
    let basis = light_basis([0.0, 0.0, 1.0], [0.0, 0.0, 0.0]);
    assert!((dot(basis.forward, basis.right)).abs() < 1e-12, "forward·right 应为 0");
    assert!((dot(basis.forward, basis.up)).abs() < 1e-12, "forward·up 应为 0");
    assert!((dot(basis.right, basis.up)).abs() < 1e-12, "right·up 应为 0");
    // 2) 关闭阴影 ⇒ 因子恒为 1。
    let off = Light {
        shadow: false,
        ..Light::default()
    };
    assert_eq!(shadow_factor([0.0, 0.0, 0.0], &off, &LightDepthMap::empty(8, 1.0)), 1.0);
    // 3) 深度图:被挡住的点因子为 0;没被挡的为 1。
    let (triangles, casters) = demo_scene();
    let light = Light {
        direction: [0.4, -0.6, 0.7],
        shadow: true,
        resolution: 256,
        ..Light::default()
    };
    let map = build_light_depth_map(&casters, &light);
    // 立方体正下方(在立方体里)⇒ 被自己挡住。
    let inside = shadow_factor([0.0, 0.0, 0.3], &light, &map);
    assert!(inside < 0.5, "立方体里的点应在阴影里:{inside}");
    // 远处地面点 ⇒ 不在阴影里(这个场景里)。
    let far = shadow_factor([-1.3, -1.3, 0.0], &light, &map);
    assert!(far > 0.5, "远处的地面点不该在阴影里:{far}");
    // 4) 两条路径一致(在采样点上大部分一致)。
    let points = demo_sample_points();
    let mut agree = 0usize;
    for point in &points {
        let by_map = shadow_factor(*point, &light, &map) < 0.5;
        let by_ray = occluded_by_geometry(*point, light.direction, &casters);
        if by_map == by_ray {
            agree += 1;
        }
    }
    assert!(agree * 10 >= points.len() * 9, "两条路径一致率太低:{agree}/{}", points.len());
    // 5) 阴影只改颜色:深度与掩码不受影响(函数签名上就不接受它们)。
    assert_eq!(apply_shadow([200, 100, 50], 1.0), [200, 100, 50]);
    assert_eq!(apply_shadow([200, 100, 50], 0.0), [0, 0, 0]);
    assert_eq!(apply_shadow([200, 100, 50], 0.5), [100, 50, 25]);
    // 6) 出处键值对:顺序固定。
    let pairs = knob_pairs(&light);
    assert_eq!(pairs[0].0, "light_id");
    assert_eq!(pairs[4].1, "true");
    // 7) 确定性:两次建图相同。
    let map2 = build_light_depth_map(&casters, &light);
    assert_eq!(map.depths, map2.depths, "两次建图应逐字节相同");
    println!("selftest: 全部断言通过");
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut demo_mode = false;
    let mut selftest_mode = false;
    for arg in &args {
        match arg.as_str() {
            "--demo" => demo_mode = true,
            "--selftest" => selftest_mode = true,
            "--help" | "-h" => {
                println!(
                    "cprime_light —— 渲染光源与阴影的纯函数模块(SP-56 · W-10 · B-12)\n\
                     \n\
                     用法:\n  \
                       cprime_light --demo      演示:两张光深度图 · 两条路径对照 · 阴影只改颜色 · 确定性\n  \
                       cprime_light --selftest  纯函数断言\n\
                     \n\
                     纯函数接口:Light · Tri · light_basis · to_light_space · build_light_depth_map ·\n\
                     \
                     shadow_factor · shadow_factor_in_light_space · occluded_by_geometry · apply_shadow ·\n\
                     \
                     direct_light_factor · knob_pairs · knob_summary。\n\
                     \n\
                     接入方式见同目录 cprime_light.md。"
                );
                return;
            }
            other => {
                eprintln!("用法错:不认识的参数:{other}");
                std::process::exit(2);
            }
        }
    }
    if selftest_mode {
        selftest();
    }
    if demo_mode || args.is_empty() {
        demo();
    }
}

#[cfg(test)]
mod area_tests {
    use super::*;

    /// ★ **面积光方向采样**:缺省(角度 0 / 采样 1)⇒ 单方向 = 原方向(旧行为);
    ///   >0 ⇒ K 个单位向量、各不相同、都落在以原方向为轴的锥里、逐次调用相同(确定性)。
    #[test]
    fn area_directions_contract() {
        let mut light = Light::default();
        light.direction = [0.4, -0.6, 0.7];
        // 缺省 ⇒ 单方向,且就是原方向(单位化后)。
        let one = area_directions(&light);
        assert_eq!(one.len(), 1);
        assert_eq!(one[0], normalize(light.direction));
        // 角度 > 0 ⇒ 多方向。
        light.area_angle_deg = 12.0;
        light.area_samples = 5;
        let many = area_directions(&light);
        assert_eq!(many.len(), 5);
        let cos_axis = dot(normalize(light.direction), normalize(light.direction));
        let cos_limit = (12.0_f64.to_radians() * 0.5).cos() - 1.0e-9;
        for (index, d) in many.iter().enumerate() {
            // 单位化
            assert!((dot(*d, *d) - 1.0).abs() < 1.0e-9, "方向 {index} 未单位化");
            // 与轴的夹角 ≤ 半角(Poisson 点在单位盘内 ⇒ 锥角不超过半角)
            let cos = dot(*d, normalize(light.direction));
            assert!(
                cos >= cos_limit.min(cos_axis),
                "方向 {index} 超出锥角:cos={cos}"
            );
        }
        // 各不相同
        for (a, d) in many.iter().enumerate() {
            for (b, e) in many.iter().enumerate() {
                if a < b {
                    assert!(dot(*d, *e) < 1.0 - 1.0e-9, "方向 {a} 与 {b} 相同 ⇒ 采样浪费");
                }
            }
        }
        // 确定性:再调一次逐位相同。
        let again = area_directions(&light);
        assert_eq!(many, again);
    }

    /// ★★ **G8.5 回归测试**:重心坐标必须**按顶点归位**。
    /// 旧实现把权重**轮转**了(w0=w_C · w1=w_A · w2=w_B)⇒ 光深度图里的深度
    /// 插值到了错误的顶点上 ⇒ 阴影大面积错乱(G8 的跨实现对拍实测:
    /// Cornell 盒几乎整幅被判成"在阴影里")。
    #[test]
    fn barycentric_weights_are_assigned_to_the_right_vertex() {
        // 一个**倾斜**的三角形(三个顶点的深度各不相同 ⇒ 权重轮转一定会露出来)。
        let pa = [0.0, 0.0, 0.2];
        let pb = [1.0, 0.0, 0.5];
        let pc = [0.0, 1.0, 0.9];
        let area = (pb[0] - pa[0]) * (pc[1] - pa[1]) - (pb[1] - pa[1]) * (pc[0] - pa[0]);
        // ★ 顶点本身:权重必须是 (1,0,0) / (0,1,0) / (0,0,1)。
        let at_a = barycentric(pa, pb, pc, pa[0], pa[1], area).expect("A 在三角形内");
        assert!((at_a.0 - 1.0).abs() < 1.0e-12, "A 的权重应是 1,得到 {at_a:?}");
        assert!(at_a.1.abs() < 1.0e-12 && at_a.2.abs() < 1.0e-12, "A 的其它权重应为 0:{at_a:?}");
        let at_b = barycentric(pa, pb, pc, pb[0], pb[1], area).expect("B 在三角形内");
        assert!((at_b.1 - 1.0).abs() < 1.0e-12, "B 的权重应是 1,得到 {at_b:?}");
        assert!(at_b.0.abs() < 1.0e-12 && at_b.2.abs() < 1.0e-12, "B 的其它权重应为 0:{at_b:?}");
        let at_c = barycentric(pa, pb, pc, pc[0], pc[1], area).expect("C 在三角形内");
        assert!((at_c.2 - 1.0).abs() < 1.0e-12, "C 的权重应是 1,得到 {at_c:?}");
        assert!(at_c.0.abs() < 1.0e-12 && at_c.1.abs() < 1.0e-12, "C 的其它权重应为 0:{at_c:?}");
        // ★ 重心 ⇒ 插值出的点必须等于原点。
        let (sx, sy) = (0.25, 0.35);
        let w = barycentric(pa, pb, pc, sx, sy, area).expect("内点");
        assert!((w.0 + w.1 + w.2 - 1.0).abs() < 1.0e-12, "权重和应为 1:{w:?}");
        let px = w.0 * pa[0] + w.1 * pb[0] + w.2 * pc[0];
        let py = w.0 * pa[1] + w.1 * pb[1] + w.2 * pc[1];
        assert!((px - sx).abs() < 1.0e-12 && (py - sy).abs() < 1.0e-12, "反解的点不对");
        // ★ 深度插值必须落在**该点自身**的深度上(权重轮转的话这里会错)。
        let depth = w.0 * pa[2] + w.1 * pb[2] + w.2 * pc[2];
        let plane = 0.2 + (sx - 0.0) * (0.5 - 0.2) + (sy - 0.0) * (0.9 - 0.2);
        assert!((depth - plane).abs() < 1.0e-12, "深度插值错位:{depth} vs {plane}");
        // ★ 三角形外的点 ⇒ None。
        assert!(barycentric(pa, pb, pc, 2.0, 2.0, area).is_none(), "外点不该有权重");
    }
}
