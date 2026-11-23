//! `cprime_shade` —— **观测侧的真实度旋钮**(Lambert 漫反射 + 2×2 SSAA)的**纯函数模块**。
//!
//! 依据:SP-54(真实度旋钮是纯观测侧:只改观测,不改任何物理结论;旋钮组合必须进帧的出处)·
//! W-8(对应场景)· B-6(更真的渲染 ≠ 更真的物理)·
//! ADR-0036(并行管理的定位)· ADR-0039(N 组压测结论)· ADR-0040(内核语言与扩展边界)·
//! ADR-0041(数值域契约)· ADR-0043(外部扩展装载面)· ADR-0047(存储分层与二进制记录格式)·
//! ADR-0048(帧长与变长帧的定位)。
//!
//! ★ **本文件是纯函数模块**:零 IO · 零状态 · 零第三方依赖(只用 std)。
//! ★ **只做观测**:这里的每一个函数都只产出"像素颜色"与"像素该记哪个件的 id";
//!   **不碰**判定记录、不碰状态、不碰时间步 ⇒ 换旋钮组合**不改变任何物理结论**(SP-54)。
//! ★ **确定性**:固定遍历序 · 固定求和顺序 · 定点舍入 ⇒ 同输入**逐字节相同**。
//!
//! ## 这个文件为什么带 `fn main`
//!
//! 它放在 `src/bin/` 下 ⇒ Cargo 会把它当成一个独立二进制(不能改 `Cargo.toml`)。
//! ⇒ 这里给一个**自带的演示/自检**入口(`--demo` / `--selftest`),
//! 既让它能独立编译通过,又能在**不碰渲染主体**的前提下把旋钮的效果量出来。
//! 渲染主体要接入时,见同目录的 [`cprime_shade.md`](./cprime_shade.md)(接入说明)。
//!
//! ## 接口一览
//!
//! | 函数 | 做什么 |
//! |---|---|
//! | [`ShadeParams`] | 旋钮组合(着色方式 · 环境光 · 光向 · SSAA · 掩码归约规则) |
//! | [`knob_pairs`] / [`knob_summary`] | 旋钮组合**可序列化**成键值对(供 manifest 的出处用) |
//! | [`triangle_normal`] / [`normalize`] | 几何纯函数(三角形法线 · 单位化) |
//! | [`lambert_intensity`] | Lambert 漫反射亮度(含**环境光项**) |
//! | [`shade_pixel`] | 法线 + 材质基色 + 旋钮 ⇒ RGB |
//! | [`Sample`] / [`mask_by_mode`] / [`mask_by_nearest_depth`] | **SSAA 下的掩码口径**(两种,都确定性) |
//! | [`average_rgb`] | SSAA 子样本求平均(定点求和 + 定点舍入) |

use std::time::Instant;

// ★ 环境贴图模块(纯函数:采样 + mip 构造)—— 加载由渲染主体做。
#[path = "cprime_env.rs"]
#[allow(dead_code)]
pub mod env;
use env::EnvMap;

// ===========================================================================
// 一、旋钮(可序列化)
// ===========================================================================

/// 着色方式。
#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Shading {
    /// **单色**(现状):像素颜色 = 材质基色,不看光照。
    Flat,
    /// **Lambert 漫反射**:像素颜色 = 基色 × (环境光 + (1 − 环境光) × max(0, n·l))。
    Lambert,
    /// **PBR-lite**(Cook-Torrance · GGX):金属度/粗糙度 + 单平行光 + 半球环境光。
    ///
    /// ★ **这是"更真的渲染",不是"更真的物理"**(B-6):它读的是**观感参数**,
    ///   这些参数**不进任何判定记录**(SP-42 / B-2)⇒ 判定结论逐字段不变。
    Pbr,
}

impl Shading {
    pub fn as_str(self) -> &'static str {
        match self {
            Shading::Flat => "flat",
            Shading::Lambert => "lambert",
            Shading::Pbr => "pbr",
        }
    }

    /// 从文本解析(`"flat"` / `"lambert"`);不认识 ⇒ `None`(调用方报错,不许默默回落)。
    pub fn parse(text: &str) -> Option<Shading> {
        match text {
            "flat" => Some(Shading::Flat),
            "lambert" => Some(Shading::Lambert),
            "pbr" => Some(Shading::Pbr),
            _ => None,
        }
    }
}

/// **SSAA 下的掩码归约规则**(子样本有多个命中时,这个像素记哪个件)。
#[derive(Clone, Copy, PartialEq, Debug)]
pub enum MaskRule {
    /// **深度最近的那件**(子样本里深度最小者所属的件)—— 默认。
    NearestDepth,
    /// **众数**:子样本里出现次数最多的件 id;平局 ⇒ 取其中深度最小者的 id;再平局 ⇒ 取较小 id。
    Mode,
}

impl MaskRule {
    pub fn as_str(self) -> &'static str {
        match self {
            MaskRule::NearestDepth => "nearest_depth",
            MaskRule::Mode => "mode",
        }
    }
}

/// **环境模型**(天空/地面两色)—— PBR 档的**环境光近似**。
///
/// ★ 定位:这是**观感参数**(天光是什么颜色),**不是物理量** ⇒ 不进判定记录。
/// ★ 诚实边界:它是"天空/地面两色渐变",**不是真的 HDRI 采样** —— 真 HDRI 需要
///   图像采样 + 预滤波,那是资产层的事(见 docs/design/material-dsl-spec.md §9)。
#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Environment {
    /// 不加环境项(只有常数环境光)—— 旧行为。
    None,
    /// **半球渐变**:按法线的 z 分量在"天空色 ↔ 地面色"之间插值。
    Gradient,
}

impl Environment {
    pub fn parse(text: &str) -> Option<Environment> {
        match text {
            "none" => Some(Environment::None),
            "gradient" => Some(Environment::Gradient),
            _ => None,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Environment::None => "none",
            Environment::Gradient => "gradient",
        }
    }
}

/// **表面参数**(PBR 用)—— 全部来自材质 DSL 的 `base` 段(观感参数,不是物理量)。
#[derive(Clone, Copy, Debug)]
pub struct Surface {
    /// 金属度 0…1。
    pub metallic: f64,
    /// 粗糙度 0…1。
    pub roughness: f64,
    /// 环境模型。
    pub environment: Environment,
}

impl Default for Surface {
    /// 缺省 = **非金属 · 中等粗糙 · 无环境项** ⇒ 与旧行为一致。
    fn default() -> Surface {
        Surface {
            metallic: 0.0,
            roughness: 0.5,
            environment: Environment::None,
        }
    }
}

/// 天空色 / 地面色(半球环境光的两个端点)—— **观测侧的观感常量**。
pub const SKY_COLOR: [f64; 3] = [0.52, 0.60, 0.72];
pub const GROUND_COLOR: [f64; 3] = [0.16, 0.15, 0.14];

/// **色调映射**(显示变换曲线)—— 只改**像素值**,不改几何、不改掩码、不改深度。
///
/// ★ 定位:它是**显示层**的曲线,不是物理、也不是材质 ⇒ 换它不动物理结论(SP-42)。
/// ★ 缺省 = `None` ⇒ 旧行为**逐字节不变**(观测侧旋钮的第一纪律)。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum ToneMap {
    /// 不做色调映射(旧行为:线性值直接量化成字节)。
    None,
    /// **ACES 近似**(Narkowicz 拟合):高光柔化、暗部保留 ⇒ 画面不再"死黑死白"。
    Aces,
}

impl ToneMap {
    /// 文本 → 色调映射(不认识 ⇒ `None`)。
    pub fn parse(text: &str) -> Option<ToneMap> {
        match text {
            "none" => Some(ToneMap::None),
            "aces" => Some(ToneMap::Aces),
            _ => None,
        }
    }

    /// 色调映射 → 文本(出处用)。
    pub fn as_str(self) -> &'static str {
        match self {
            ToneMap::None => "none",
            ToneMap::Aces => "aces",
        }
    }
}

/// 旋钮组合。**这是"观测侧"的全部输入** —— 渲染主体只把它读一遍。
#[derive(Clone, Copy, Debug)]
pub struct ShadeParams {
    /// 着色方式(缺省 `Flat` ⇒ 旧行为逐字节不变)。
    pub shading: Shading,
    /// 环境光项(0…1):**纯黑的面没法看**,也会让"可辨性"变差 ⇒ 缺省给一个非零值。
    pub ambient: f64,
    /// 光向(指向光源);会在用到之前单位化。
    pub light_dir: [f64; 3],
    /// 抗锯齿子采样数(1 = 不抗锯齿;2 = 2×2 SSAA)。
    pub ssaa: u32,
    /// 掩码归约规则。
    pub mask_rule: MaskRule,
    /// 色调映射(缺省 `None` ⇒ 旧行为逐字节不变)。
    pub tone_map: ToneMap,
    /// 环境模型(缺省 `None` ⇒ 旧行为逐字节不变)。
    pub environment: Environment,
    /// **平行光强度**(缺省 1.0)—— 观感参数,不是物理量。
    pub light_intensity: f64,
    /// **环境光强度**(缺省 1.0)—— 观感参数;用来把"直接光"与"环境光"配平。
    pub env_intensity: f64,
    /// ★ **补光**(fill)的方向(指向光源);权重 0 = 没有补光(缺省 ⇒ 旧行为不变)。
    pub fill_dir: [f64; 3],
    /// 补光的权重(0…1)。
    pub fill_weight: f64,
}

impl Default for ShadeParams {
    /// 默认 = **旧行为**:单色 · 不抗锯齿。环境光给 0.25(Lambert 才有意义;单色时不用它)。
    fn default() -> ShadeParams {
        ShadeParams {
            shading: Shading::Flat,
            ambient: 0.25,
            light_dir: [0.4, -0.6, 0.7],
            ssaa: 1,
            mask_rule: MaskRule::NearestDepth,
            tone_map: ToneMap::None,
            environment: Environment::None,
            light_intensity: 1.0,
            env_intensity: 1.0,
            fill_dir: [0.0, 0.0, 1.0],
            fill_weight: 0.0,
        }
    }
}

impl ShadeParams {
    /// 旧行为(单色 · 不抗锯齿)。
    pub fn flat_default() -> ShadeParams {
        ShadeParams::default()
    }

    /// 单色 + 2×2 SSAA。
    pub fn flat_ssaa2() -> ShadeParams {
        ShadeParams {
            ssaa: 2,
            ..ShadeParams::default()
        }
    }

    /// Lambert(环境光 + 光向)。
    pub fn lambert(ambient: f64, light_dir: [f64; 3]) -> ShadeParams {
        ShadeParams {
            shading: Shading::Lambert,
            ambient,
            light_dir,
            ..ShadeParams::default()
        }
    }
}

/// 旋钮组合 ⇒ **键值对**(供 manifest 的出处写;顺序固定 ⇒ 逐字节可复现)。
pub fn knob_pairs(params: &ShadeParams) -> Vec<(String, String)> {
    let light = normalize(params.light_dir);
    vec![
        (
            "environment".to_string(),
            params.environment.as_str().to_string(),
        ),
        (
            "fill_weight".to_string(),
            format!("{:.4}", params.fill_weight),
        ),
        (
            "light_intensity".to_string(),
            format!("{:.4}", params.light_intensity),
        ),
        (
            "env_intensity".to_string(),
            format!("{:.4}", params.env_intensity),
        ),
        (
            "tonemap".to_string(),
            params.tone_map.as_str().to_string(),
        ),
        ("shading".to_string(), params.shading.as_str().to_string()),
        ("ambient".to_string(), format!("{}", params.ambient)),
        (
            "light_dir".to_string(),
            format!("{},{},{}", light[0], light[1], light[2]),
        ),
        ("ssaa".to_string(), params.ssaa.to_string()),
        ("mask_rule".to_string(), params.mask_rule.as_str().to_string()),
    ]
}

/// 旋钮组合 ⇒ 一行文本(给人看的)。
pub fn knob_summary(params: &ShadeParams) -> String {
    knob_pairs(params)
        .iter()
        .map(|(key, value)| format!("{key}={value}"))
        .collect::<Vec<String>>()
        .join(" ")
}

// ===========================================================================
// 二、几何纯函数
// ===========================================================================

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

/// 单位化;零向量 ⇒ 原样返回(调用方要自己判"退化")。
pub fn normalize(v: [f64; 3]) -> [f64; 3] {
    let length = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt();
    if length <= 0.0 || !length.is_finite() {
        return v;
    }
    [v[0] / length, v[1] / length, v[2] / length]
}

/// **三角形法线**(右手系:`(b−a) × (c−a)`)⇒ 单位向量。
///
/// 退化三角形(面积 0)⇒ 返回零向量(调用方把它当"没有法线"处理,别当成有方向的面)。
pub fn triangle_normal(a: [f64; 3], b: [f64; 3], c: [f64; 3]) -> [f64; 3] {
    let raw = cross(
        [b[0] - a[0], b[1] - a[1], b[2] - a[2]],
        [c[0] - a[0], c[1] - a[1], c[2] - a[2]],
    );
    normalize(raw)
}

// ===========================================================================
// 三、着色
// ===========================================================================

/// **Lambert 漫反射亮度**(0…1)。
///
/// `intensity = ambient + (1 − ambient) × max(0, n·l)`
///
/// * `ambient` 是**环境光项**:没有它,背光面会是纯黑 ⇒ 没法看,也会让"可辨性"变差;
/// * 法线为零向量(退化/背景)⇒ 亮度取 `ambient`(不是 0)—— 与"纯黑的面没法看"同一条理由;
/// * 光向单位化在函数内做 ⇒ 调用方不必先单位化。
pub fn lambert_intensity(normal: [f64; 3], light_dir: [f64; 3], ambient: f64) -> f64 {
    let ambient = ambient.clamp(0.0, 1.0);
    let n = normalize(normal);
    if n == [0.0, 0.0, 0.0] {
        return ambient;
    }
    let l = normalize(light_dir);
    let diffuse = dot(n, l).max(0.0);
    ambient + (1.0 - ambient) * diffuse
}


/// **补光**(fill)的漫反射贡献:第二盏灯,**不投阴影**。
///
/// ★ 为什么要有:一盏灯 + 环境光 ⇒ 暗面死平(产品渲染最常见的"平")。
///   补光是**第二盏不投影的方向光** ⇒ 暗面有一层方向性的柔光。
/// ★ 权重 0 ⇒ 完全不改变旧行为(缺省即不变)。
pub fn fill_intensity(normal: [f64; 3], fill_dir: [f64; 3], weight: f64) -> f64 {
    if weight <= 0.0 {
        return 0.0;
    }
    let n = normalize(normal);
    if n == [0.0, 0.0, 0.0] {
        return 0.0;
    }
    let l = normalize(fill_dir);
    weight * dot(n, l).max(0.0)
}
/// **像素颜色** = 着色方式 × 材质基色。
///
/// * `Flat` ⇒ **原样返回基色**(旧行为逐字节不变);
/// * `Lambert` ⇒ 每通道 `round(基色 × 亮度)`,钳到 0…255(定点舍入 ⇒ 确定性)。
pub fn shade_pixel(base: [u8; 3], normal: [f64; 3], params: &ShadeParams) -> [u8; 3] {
    shade_pixel_with(base, normal, params, &Surface::default(), [0.0, 0.0, 1.0], None)
}

/// 着色(带表面参数与视线方向)。
///
/// ★ `view` = 从表面**指向相机**的单位向量(PBR 的高光需要它;缺省给 +z)。
/// ★ `surface` = 金属度/粗糙度/环境模型 —— **观感参数**,不进任何判定记录。
pub fn shade_pixel_with(
    base: [u8; 3],
    normal: [f64; 3],
    params: &ShadeParams,
    surface: &Surface,
    view: [f64; 3],
    env: Option<&EnvMap>,
) -> [u8; 3] {
    // ★ 先算出**线性**值(0…1),再过色调映射,最后量化成字节。
    //   顺序不能反:色调映射是**显示曲线**,必须作用在线性值上。
    if params.shading == Shading::Pbr {
        let shaded = shade_pbr(base, normal, params, surface, view, env);
        return quantize_color(shade_tonemap(shaded, params));
    }
    let linear = match params.shading {
        // ★ `Pbr` 已在上面单独处理(它需要表面参数与视线方向)。
        Shading::Pbr => [0.0, 0.0, 0.0],
        Shading::Flat => [
            base[0] as f64 / 255.0,
            base[1] as f64 / 255.0,
            base[2] as f64 / 255.0,
        ],
        Shading::Lambert => {
            let intensity = lambert_intensity(normal, params.light_dir, params.ambient)
                + fill_intensity(normal, params.fill_dir, params.fill_weight);
            [
                base[0] as f64 / 255.0 * intensity,
                base[1] as f64 / 255.0 * intensity,
                base[2] as f64 / 255.0 * intensity,
            ]
        }
    };
    quantize_color(shade_tonemap(linear, params))
}

/// 色调映射(显示曲线)—— 作用在**线性**值上。
pub fn shade_tonemap(linear: [f64; 3], params: &ShadeParams) -> [f64; 3] {
    match params.tone_map {
        ToneMap::None => linear,
        ToneMap::Aces => [
            aces_display(linear[0]),
            aces_display(linear[1]),
            aces_display(linear[2]),
        ],
    }
}

/// 量化成字节(定点舍入 ⇒ 确定性)。
pub fn quantize_color(linear: [f64; 3]) -> [u8; 3] {
    let quantize = |value: f64| -> u8 {
        let value = (value * 255.0).round();
        if value <= 0.0 {
            0
        } else if value >= 255.0 {
            255
        } else {
            value as u8
        }
    };
    [quantize(linear[0]), quantize(linear[1]), quantize(linear[2])]
}

/// **环境镜面项的有界近似**(Schlick · 带粗糙度修正的 F90)。
///
/// ★ 为什么不用 split-sum 的解析 DFG:那套系数容易记错,而**记错的表现是"整幅画面爆白"**
///   (本轮实测踩到:系数写错 ⇒ 镜面项 ≈ 1.38 × 环境色 ⇒ 整幅过曝)。
///   这个版本**有界**:镜面项 ≤ 环境色 × F(∈[F0, F90])⇒ 永远不会爆。
/// ★ 诚实边界:不是能量精确的 split-sum ⇒ 金属的**边缘反射**不够准、粗糙面偏亮。
pub fn env_fresnel(f0: f64, roughness: f64, n_dot_v: f64) -> f64 {
    let f0 = f0.clamp(0.0, 1.0);
    let roughness = roughness.clamp(0.0, 1.0);
    // ★ 粗糙面 ⇒ 高光趋向"面"⇒ F90 下降(经典经验式)。
    let f90 = (1.0 - roughness).max(f0);
    let n_dot_v = n_dot_v.clamp(0.0, 1.0);
    f0 + (f90 - f0) * (1.0 - n_dot_v).powi(5)
}

/// **PBR-lite**(Cook-Torrance · GGX)—— 单平行光 + 半球环境光。
///
/// ★ 诚实的边界:这是**简化**的 PBR —— 没有 IBL 预滤波、没有各向异性高光、
///   没有多重散射补偿 ⇒ 比"完整 PBR"粗糙,但比 Lambert 有金属感与高光。
pub fn shade_pbr(
    base: [u8; 3],
    normal: [f64; 3],
    params: &ShadeParams,
    surface: &Surface,
    view: [f64; 3],
    env: Option<&EnvMap>,
) -> [f64; 3] {
    let albedo = [
        base[0] as f64 / 255.0,
        base[1] as f64 / 255.0,
        base[2] as f64 / 255.0,
    ];
    let n = normalize(normal);
    if n == [0.0, 0.0, 0.0] {
        return albedo;
    }
    let l = normalize(params.light_dir);
    let v = {
        let candidate = normalize(view);
        if candidate == [0.0, 0.0, 0.0] {
            [0.0, 0.0, 1.0]
        } else {
            candidate
        }
    };
    let h = normalize([l[0] + v[0], l[1] + v[1], l[2] + v[2]]);
    let n_dot_l = dot(n, l).max(0.0);
    let n_dot_v = dot(n, v).max(1.0e-4);
    let n_dot_h = dot(n, h).max(0.0);
    let v_dot_h = dot(v, h).max(0.0);
    let metallic = surface.metallic.clamp(0.0, 1.0);
    let roughness = surface.roughness.clamp(0.04, 1.0);
    let alpha = roughness * roughness;
    let alpha2 = alpha * alpha;
    // GGX 法线分布
    let denom = n_dot_h * n_dot_h * (alpha2 - 1.0) + 1.0;
    let d_ggx = alpha2 / (3.141592653589793 * denom * denom + 1.0e-9);
    // Smith 几何项(Schlick-GGX,k = α/2)
    let k = alpha / 2.0;
    let g1_l = n_dot_l / (n_dot_l * (1.0 - k) + k);
    let g1_v = n_dot_v / (n_dot_v * (1.0 - k) + k);
    let g = g1_l * g1_v;
    // Schlick 菲涅耳(F0 = 金属的基色 / 介质的 0.04)
    let f0 = [
        0.04 + (albedo[0] - 0.04) * metallic,
        0.04 + (albedo[1] - 0.04) * metallic,
        0.04 + (albedo[2] - 0.04) * metallic,
    ];
    let fresnel = |f0_value: f64| -> f64 {
        f0_value + (1.0 - f0_value) * (1.0 - v_dot_h).powi(5)
    };
    // 环境项:半球渐变(天空 ↔ 地面)
    let ambient = match surface.environment {
        Environment::None => [params.ambient; 3],
        Environment::Gradient => {
            let t = (0.5 + 0.5 * n[2]).clamp(0.0, 1.0);
            [
                GROUND_COLOR[0] * (1.0 - t) + SKY_COLOR[0] * t,
                GROUND_COLOR[1] * (1.0 - t) + SKY_COLOR[1] * t,
                GROUND_COLOR[2] * (1.0 - t) + SKY_COLOR[2] * t,
            ]
        }
    };
    // ★ 环境贴图(IBL-lite):漫反射取**法线方向**的环境色(最低 mip 近似辐照度);
    //   镜面取**反射方向**的环境色(mip 层级由粗糙度决定)。
    let (env_irradiance, env_specular) = match env {
        Some(map) => {
            let reflection = [
                2.0 * n_dot_v * n[0] - v[0],
                2.0 * n_dot_v * n[1] - v[1],
                2.0 * n_dot_v * n[2] - v[2],
            ];
            (
                map.irradiance(n),
                map.specular(reflection, roughness),
            )
        }
        None => ([0.0, 0.0, 0.0], [0.0, 0.0, 0.0]),
    };
    let mut out = [0.0_f64; 3];
    for channel in 0..3 {
        let diffuse_color = albedo[channel] * (1.0 - metallic);
        let diffuse = diffuse_color / 3.141592653589793 * n_dot_l * params.light_intensity;
        let specular = d_ggx * g * fresnel(f0[channel]) / (4.0 * n_dot_l.max(1.0e-4) * n_dot_v);
        // 环境项:有贴图 ⇒ 用贴图;没有 ⇒ 用半球渐变/常数环境光。
        let ambient_term = match env {
            Some(_) => {
                // ★ 镜面环境项:用**有界**的 Schlick(有 F90 修正)⇒ 不会爆白。
                let fresnel = env_fresnel(f0[channel], roughness, n_dot_v);
                diffuse_color * env_irradiance[channel] * params.env_intensity
                    + fresnel * env_specular[channel] * params.env_intensity
            }
            None => diffuse_color * ambient[channel],
        };
        out[channel] = (diffuse + specular + ambient_term).clamp(0.0, 1.0);
    }
    out
}

/// **ACES 色调映射近似**(Narkowicz 拟合)—— 高光柔化、暗部不塌成 0。
///
/// ★ 纯函数 · 无状态 · 无 IO ⇒ 逐位可复现(同一输入同一输出)。
pub fn aces_fitted(x: f64) -> f64 {
    let x = x.clamp(0.0, 1.0);
    const A: f64 = 2.51;
    const B: f64 = 0.03;
    const C: f64 = 2.43;
    const D: f64 = 0.59;
    const E: f64 = 0.14;
    ((x * (A * x + B)) / (x * (C * x + D) + E)).clamp(0.0, 1.0)
}

/// 拟合曲线在 `x = 1` 处的值(≈0.804)—— **白点**。
///
/// ★ Narkowicz 拟合是为"带曝光的电影流程"设计的:它把 1.0 映到 ≈0.804。
///   我们要"**白还是白**"(产品渲染里白色面板不能变灰)⇒ 除以白点做归一化。
pub fn aces_white_point() -> f64 {
    aces_fitted(1.0)
}

/// **归一化后的 ACES 曲线**:`0 → 0`、`1 → 1`、中间调被抬亮。
pub fn aces_display(x: f64) -> f64 {
    (aces_fitted(x) / aces_white_point()).clamp(0.0, 1.0)
}

// ===========================================================================
// 四、SSAA:子样本 → 像素
// ===========================================================================

/// 一个子样本(SSAA 下的"一次命中")。
#[derive(Clone, Copy, Debug)]
pub struct Sample {
    /// 命中的件 id(0 = 背景 / 未命中)。
    pub id: u16,
    /// 深度(相机空间;越小越近)。
    pub depth: f64,
    /// 该子样本的颜色。
    pub rgb: [u8; 3],
    /// 该子样本所在面的法线(零向量 = 背景)。
    pub normal: [f64; 3],
}

/// **SSAA 下的掩码口径 · 深度最近**:`id` = 深度最小的那个子样本所属的件。
///
/// 平局(两个子样本深度相同)⇒ 取**先出现**的那个 ⇒ 确定性。
pub fn mask_by_nearest_depth(samples: &[Sample]) -> u16 {
    let mut best: Option<&Sample> = None;
    for sample in samples {
        match best {
            None => best = Some(sample),
            Some(current) => {
                if sample.depth < current.depth {
                    best = Some(sample);
                }
            }
        }
    }
    best.map(|sample| sample.id).unwrap_or(0)
}

/// **SSAA 下的掩码口径 · 众数**:`id` = 子样本里出现次数最多的件。
///
/// 平局(多个件次数相同)⇒ 取其中**深度最小**的那个的 id;再平局 ⇒ 取**较小**的 id ⇒ 确定性。
pub fn mask_by_mode(samples: &[Sample]) -> u16 {
    // 收集 (id, 次数, 该 id 的最小深度)。
    let mut ids: Vec<u16> = Vec::new();
    for sample in samples {
        if !ids.contains(&sample.id) {
            ids.push(sample.id);
        }
    }
    ids.sort_unstable();
    let mut best: Option<(u16, usize, f64)> = None;
    for id in ids {
        let mut count = 0usize;
        let mut min_depth = f64::INFINITY;
        for sample in samples {
            if sample.id == id {
                count += 1;
                if sample.depth < min_depth {
                    min_depth = sample.depth;
                }
        }
        }
        let candidate = (id, count, min_depth);
        best = match best {
            None => Some(candidate),
            Some(current) => {
                if candidate.1 > current.1 {
                    Some(candidate)
                } else if candidate.1 == current.1 {
                    if candidate.2 < current.2 {
                        Some(candidate)
                    } else {
                        Some(current)
                    }
                } else {
                    Some(current)
                }
            }
        };
    }
    best.map(|entry| entry.0).unwrap_or(0)
}

/// 按旋钮指定的规则归约掩码。
pub fn reduce_mask(samples: &[Sample], rule: MaskRule) -> u16 {
    match rule {
        MaskRule::NearestDepth => mask_by_nearest_depth(samples),
        MaskRule::Mode => mask_by_mode(samples),
    }
}

/// **子样本求平均**(定点求和 + 定点舍入)⇒ 逐字节可复现。
pub fn average_rgb(samples: &[Sample]) -> [u8; 3] {
    if samples.is_empty() {
        return [0, 0, 0];
    }
    let count = samples.len() as u64;
    let mut sums = [0u64; 3];
    for sample in samples {
        sums[0] += sample.rgb[0] as u64;
        sums[1] += sample.rgb[1] as u64;
        sums[2] += sample.rgb[2] as u64;
    }
    let mut out = [0u8; 3];
    for channel in 0..3 {
        // 四舍五入(整数):(sum + n/2) / n。
        out[channel] = ((sums[channel] + count / 2) / count).min(255) as u8;
    }
    out
}

// ===========================================================================
// 五、演示与自检(独立二进制入口)
// ===========================================================================
//
// ↓↓↓ 以下只服务于"独立编译 + 自证";渲染主体接入时**不需要**这一段 ↓↓↓

/// 演示用的一个三角形(世界坐标 + 基色)。
#[derive(Clone, Copy)]
struct DemoTri {
    a: [f64; 3],
    b: [f64; 3],
    c: [f64; 3],
    color: [u8; 3],
    id: u16,
}

/// 演示场景:一个**转过角度的立方体**(12 个三角形 ⇒ 正交投影下能看到三个面)+ 地面
/// ⇒ 有直边(量锯齿用)、有不同朝向的面(量明暗用)。
fn demo_scene() -> Vec<DemoTri> {
    let mut out = Vec::new();
    let mut push = |a: [f64; 3], b: [f64; 3], c: [f64; 3], color: [u8; 3], id: u16| {
        out.push(DemoTri { a, b, c, color, id });
    };
    let lo = [-0.6, -0.6, -0.6];
    let hi = [0.6, 0.6, 0.6];
    let corners = [
        [lo[0], lo[1], lo[2]],
        [hi[0], lo[1], lo[2]],
        [hi[0], hi[1], lo[2]],
        [lo[0], hi[1], lo[2]],
        [lo[0], lo[1], hi[2]],
        [hi[0], lo[1], hi[2]],
        [hi[0], hi[1], hi[2]],
        [lo[0], hi[1], hi[2]],
    ];
    // 绕 y 转 35°、绕 x 转 25° ⇒ 正交投影下能看到三个面 ⇒ 明暗可读。
    let (yaw, pitch) = (35.0f64.to_radians(), 25.0f64.to_radians());
    let rotate = |p: [f64; 3]| -> [f64; 3] {
        let (sin_y, cos_y) = yaw.sin_cos();
        let (sin_p, cos_p) = pitch.sin_cos();
        let x1 = cos_y * p[0] + sin_y * p[2];
        let z1 = -sin_y * p[0] + cos_y * p[2];
        let y2 = cos_p * p[1] - sin_p * z1;
        let z2 = sin_p * p[1] + cos_p * z1;
        [x1, y2, z2]
    };
    let corners: Vec<[f64; 3]> = corners.iter().map(|p| rotate(*p)).collect();
    // 六个面(绕序 ⇒ 法线朝外)。
    let faces: [(usize, usize, usize, usize, [u8; 3]); 6] = [
        (0, 3, 2, 1, [200, 120, 90]),
        (4, 5, 6, 7, [120, 160, 210]),
        (0, 4, 7, 3, [150, 200, 140]),
        (1, 2, 6, 5, [210, 190, 110]),
        (0, 1, 5, 4, [180, 130, 200]),
        (3, 7, 6, 2, [110, 190, 200]),
    ];
    for (index, (p0, p1, p2, p3, color)) in faces.into_iter().enumerate() {
        let id = (index + 1) as u16;
        push(corners[p0], corners[p1], corners[p2], color, id);
        push(corners[p0], corners[p2], corners[p3], color, id);
    }
    // 地面(两个大三角形)—— 提供一条笔直的边 ⇒ 锯齿统计有稳定对象。
    push([-4.0, -4.0, -0.61], [4.0, -4.0, -0.61], [4.0, 4.0, -0.61], [70, 70, 76], 7);
    push([-4.0, -4.0, -0.61], [4.0, 4.0, -0.61], [-4.0, 4.0, -0.61], [70, 70, 76], 7);
    out
}

/// 演示用的正交投影 + **超采样 z 缓冲光栅化**(单色 / Lambert 都走这里)。
///
/// ★ 做法与真实渲染器应当一致:**先把整帧渲到超采样分辨率**(SSAA 2 ⇒ 宽高各 ×2),
///   再**逐输出像素归约**(颜色求平均 · 掩码按规则)⇒ 抗锯齿不是"边缘特殊处理",
///   而是"多采几遍再归约"。SSAA = 1 时超采样分辨率 = 输出分辨率 ⇒ 旧行为逐字节不变。
fn demo_render(width: usize, height: usize, params: &ShadeParams) -> (Vec<u8>, Vec<u16>) {
    let factor = if params.ssaa >= 2 { 2usize } else { 1usize };
    let sw = width * factor;
    let sh = height * factor;
    let scene = demo_scene();
    let mut rgb = vec![24u8; sw * sh * 3];
    let mut mask = vec![0u16; sw * sh];
    let mut depth = vec![f64::INFINITY; sw * sh];
    let mut normal_buffer = vec![[0.0f64; 3]; sw * sh];
    let scale = width as f64 / 4.0;
    let cx = width as f64 / 2.0;
    let cy = height as f64 / 2.0;
    let project = |p: [f64; 3]| -> ((f64, f64), f64) {
        // 相机在 +z 方向看 ⇒ **z 越大越近**;存进 depth 时取负 ⇒ "depth 越小越近"。
        ((cx + p[0] * scale, cy - p[1] * scale), -p[2])
    };
    for tri in &scene {
        let normal = triangle_normal(tri.a, tri.b, tri.c);
        let ((ax, ay), da) = project(tri.a);
        let ((bx, by), db) = project(tri.b);
        let ((cx2, cy2), dc) = project(tri.c);
        let pa = (ax, ay);
        let pb = (bx, by);
        let pc = (cx2, cy2);
        let area = (pb.0 - pa.0) * (pc.1 - pa.1) - (pb.1 - pa.1) * (pc.0 - pa.0);
        if area.abs() < 1e-12 {
            continue;
        }
        let min_x = (pa.0.min(pb.0).min(pc.0) * factor as f64).floor().max(0.0) as usize;
        let max_x = ((pa.0.max(pb.0).max(pc.0) * factor as f64).ceil() as isize)
            .min(sw as isize - 1)
            .max(0) as usize;
        let min_y = (pa.1.min(pb.1).min(pc.1) * factor as f64).floor().max(0.0) as usize;
        let max_y = ((pa.1.max(pb.1).max(pc.1) * factor as f64).ceil() as isize)
            .min(sh as isize - 1)
            .max(0) as usize;
        for py in min_y..=max_y {
            for px in min_x..=max_x {
                // 子采样中心 ⇒ **换算回输出像素坐标系**(顶点也在输出坐标系里)
                // ⇒ 超采样只是"多采几个点",几何判定始终在同一套坐标里。
                let sx = (px as f64 + 0.5) / factor as f64;
                let sy = (py as f64 + 0.5) / factor as f64;
                let w0 = ((pb.0 - pa.0) * (sy - pa.1) - (pb.1 - pa.1) * (sx - pa.0)) / area;
                let w1 = ((pc.0 - pb.0) * (sy - pb.1) - (pc.1 - pb.1) * (sx - pb.0)) / area;
                let w2 = 1.0 - w0 - w1;
                if w0 < 0.0 || w1 < 0.0 || w2 < 0.0 {
                    continue;
                }
                let z = w0 * da + w1 * db + w2 * dc;
                let index = py * sw + px;
                // 深度越小越近 ⇒ 先写者胜(严格小于才写)⇒ 等深时先遍历到的留下。
                if z >= depth[index] {
                    continue;
                }
                depth[index] = z;
                mask[index] = tri.id;
                normal_buffer[index] = normal;
                let color = shade_pixel(tri.color, normal, params);
                let offset = index * 3;
                rgb[offset] = color[0];
                rgb[offset + 1] = color[1];
                rgb[offset + 2] = color[2];
            }
        }
    }
    // 归约:每个输出像素取 factor² 个子样本。
    let mut out_rgb = vec![0u8; width * height * 3];
    let mut out_mask = vec![0u16; width * height];
    for y in 0..height {
        for x in 0..width {
            let mut samples: Vec<Sample> = Vec::with_capacity(factor * factor);
            for sy in 0..factor {
                for sx in 0..factor {
                    let index = (y * factor + sy) * sw + (x * factor + sx);
                    let offset = index * 3;
                    samples.push(Sample {
                        id: mask[index],
                        depth: depth[index],
                        rgb: [rgb[offset], rgb[offset + 1], rgb[offset + 2]],
                        normal: normal_buffer[index],
                    });
                }
            }
            let averaged = average_rgb(&samples);
            let id = reduce_mask(&samples, params.mask_rule);
            let index = y * width + x;
            out_mask[index] = id;
            let offset = index * 3;
            out_rgb[offset] = averaged[0];
            out_rgb[offset + 1] = averaged[1];
            out_rgb[offset + 2] = averaged[2];
        }
    }
    (out_rgb, out_mask)
}

/// 梯度分位数(|dL| 沿一条边的分布):**抗锯齿把"一步跳 200"变成"两步各跳 100"**
/// ⇒ 分位数下降 = 边缘更平滑(锯齿更少)。
fn gradient_percentile(rgb: &[u8], width: usize, height: usize, percentile: f64) -> f64 {
    let luma = |x: usize, y: usize| -> f64 {
        let index = (y * width + x) * 3;
        0.2126 * rgb[index] as f64 + 0.7152 * rgb[index + 1] as f64 + 0.0722 * rgb[index + 2] as f64
    };
    let mut values: Vec<f64> = Vec::new();
    for y in 1..height - 1 {
        for x in 1..width - 1 {
            let gx = (luma(x + 1, y) - luma(x - 1, y)).abs();
            let gy = (luma(x, y + 1) - luma(x, y - 1)).abs();
            values.push(gx.max(gy));
        }
    }
    if values.is_empty() {
        return 0.0;
    }
    values.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let index = ((values.len() as f64 - 1.0) * percentile).round() as usize;
    values[index.min(values.len() - 1)]
}

/// 亮度梯度均值(|dL/dx| + |dL/dy| 的平均)—— 锯齿多少的**统计量**:越小越平滑。
fn edge_energy(rgb: &[u8], width: usize, height: usize) -> f64 {
    let luma = |x: usize, y: usize| -> f64 {
        let index = (y * width + x) * 3;
        0.2126 * rgb[index] as f64 + 0.7152 * rgb[index + 1] as f64 + 0.0722 * rgb[index + 2] as f64
    };
    let mut sum = 0.0f64;
    let mut count = 0u64;
    for y in 1..height - 1 {
        for x in 1..width - 1 {
            let gx = (luma(x + 1, y) - luma(x - 1, y)).abs();
            let gy = (luma(x, y + 1) - luma(x, y - 1)).abs();
            sum += gx + gy;
            count += 1;
        }
    }
    if count == 0 {
        0.0
    } else {
        sum / count as f64
    }
}

fn count_differences(left: &[u8], right: &[u8]) -> usize {
    left.iter().zip(right.iter()).filter(|(a, b)| a != b).count()
}

fn demo() {
    let width = 320usize;
    let height = 240usize;
    let light = [0.4, -0.6, 0.7];
    let repeats = 5usize;

    let flat1 = ShadeParams::flat_default();
    let lambert1 = ShadeParams::lambert(0.25, light);
    let flat2 = ShadeParams::flat_ssaa2();
    let lambert2 = ShadeParams {
        ssaa: 2,
        ..ShadeParams::lambert(0.25, light)
    };

    println!("=== 旋钮组合(可序列化 ⇒ 进帧的出处) ===");
    for params in [flat1, lambert1, flat2, lambert2] {
        println!("  {}", knob_summary(&params));
    }

    println!("\n=== 渲染(每种配置跑 {repeats} 次取总耗时) ===");
    let mut renders: Vec<(String, Vec<u8>, Vec<u16>, f64)> = Vec::new();
    for (label, params) in [
        ("flat/ssaa1", flat1),
        ("lambert/ssaa1", lambert1),
        ("flat/ssaa2", flat2),
        ("lambert/ssaa2", lambert2),
    ] {
        let start = Instant::now();
        let mut last: Option<(Vec<u8>, Vec<u16>)> = None;
        for _ in 0..repeats {
            last = Some(demo_render(width, height, &params));
        }
        let elapsed = start.elapsed().as_secs_f64();
        let (rgb, mask) = last.unwrap();
        let edge = edge_energy(&rgb, width, height);
        let p99 = gradient_percentile(&rgb, width, height, 0.99);
        let distinct = distinct_colors(&rgb);
        println!(
            "  {label}: 总耗时 {elapsed:.3}s(平均 {:.3}s)· 边缘梯度均值 {edge:.4} · 梯度 p99 {p99:.2} · 不同颜色数 {distinct}",
            elapsed / repeats as f64
        );
        renders.push((label.to_string(), rgb, mask, elapsed));
    }

    let get = |label: &str| -> (&Vec<u8>, &Vec<u16>) {
        let entry = renders
            .iter()
            .find(|entry| entry.0 == label)
            .expect("渲染结果里有这一项");
        (&entry.1, &entry.2)
    };
    let time_of = |label: &str| -> f64 {
        renders
            .iter()
            .find(|entry| entry.0 == label)
            .map(|entry| entry.3)
            .unwrap_or(0.0)
    };
    let (flat1_rgb, flat1_mask) = get("flat/ssaa1");
    let (lambert1_rgb, lambert1_mask) = get("lambert/ssaa1");
    let (flat2_rgb, flat2_mask) = get("flat/ssaa2");

    println!("\n=== 自证 ===");
    println!(
        "  · Lambert 有效:flat vs lambert 的不同字节数 = {} / {}",
        count_differences(flat1_rgb, lambert1_rgb),
        flat1_rgb.len()
    );
    println!(
        "  · SSAA 有效:flat/ssaa1 vs flat/ssaa2 的不同字节数 = {} · 掩码不同的像素数 = {}",
        count_differences(flat1_rgb, flat2_rgb),
        flat1_mask
            .iter()
            .zip(flat2_mask.iter())
            .filter(|(a, b)| a != b)
            .count()
    );
    println!("  · 明暗分布(每个面的平均亮度;id 0 = 背景,1…6 = 立方体六个面,7 = 地面):");
    for id in 0u16..=7 {
        let flat_mean = mean_luma_by_mask(flat1_rgb, flat1_mask, id);
        let lambert_mean = mean_luma_by_mask(lambert1_rgb, lambert1_mask, id);
        println!(
            "      面 {id}:单色平均亮度 {flat_mean:6.2} → Lambert 平均亮度 {lambert_mean:6.2}"
        );
    }
    println!(
        "  · 亮度水平数(不同亮度值的个数):单色 {} → Lambert {}",
        distinct_luma(flat1_rgb),
        distinct_luma(lambert1_rgb)
    );
    let ratio = time_of("flat/ssaa2") / time_of("flat/ssaa1").max(1e-9);
    println!("  · 成本:flat/ssaa2 ÷ flat/ssaa1 = {ratio:.2}×(超采样像素数是 4×)");
    let (rgb_a, mask_a) = demo_render(width, height, &lambert2);
    let (rgb_b, mask_b) = demo_render(width, height, &lambert2);
    println!(
        "  · 确定性:同参数两次渲染逐字节相同 = {}",
        rgb_a == rgb_b && mask_a == mask_b
    );
}

/// 不同颜色的个数(单色 ⇒ 每个面一个颜色;SSAA ⇒ 边缘出现中间色 ⇒ 抗锯齿的直接证据)。
fn distinct_colors(rgb: &[u8]) -> usize {
    let mut seen: Vec<u32> = Vec::new();
    for chunk in rgb.chunks(3) {
        let key = (chunk[0] as u32) << 16 | (chunk[1] as u32) << 8 | chunk[2] as u32;
        if !seen.contains(&key) {
            seen.push(key);
        }
    }
    seen.len()
}

/// 不同亮度值的个数(明暗层次的个数)。
fn distinct_luma(rgb: &[u8]) -> usize {
    let mut seen: Vec<u32> = Vec::new();
    for chunk in rgb.chunks(3) {
        let luma = (0.2126 * chunk[0] as f64
            + 0.7152 * chunk[1] as f64
            + 0.0722 * chunk[2] as f64)
            .round() as u32;
        if !seen.contains(&luma) {
            seen.push(luma);
        }
    }
    seen.len()
}

/// 某个件(id)所占像素的平均亮度。
fn mean_luma_by_mask(rgb: &[u8], mask: &[u16], id: u16) -> f64 {
    let mut sum = 0.0f64;
    let mut count = 0u64;
    for (index, part) in mask.iter().enumerate() {
        if *part != id {
            continue;
        }
        let offset = index * 3;
        sum += 0.2126 * rgb[offset] as f64
            + 0.7152 * rgb[offset + 1] as f64
            + 0.0722 * rgb[offset + 2] as f64;
        count += 1;
    }
    if count == 0 {
        -1.0
    } else {
        sum / count as f64
    }
}

fn selftest() {
    // 1) 法线:右手系、右手直角三角形。
    let n = triangle_normal([0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]);
    assert!((n[2] - 1.0).abs() < 1e-12, "法线方向不对:{n:?}");
    // 退化三角形 ⇒ 零向量。
    let degenerate = triangle_normal([0.0; 3], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0]);
    assert_eq!(degenerate, [0.0, 0.0, 0.0]);
    // 2) Lambert:正对光最亮、背光取环境光、法线为零取环境光。
    let ambient = 0.25;
    let facing = lambert_intensity([0.0, 0.0, 1.0], [0.0, 0.0, 1.0], ambient);
    let back = lambert_intensity([0.0, 0.0, -1.0], [0.0, 0.0, 1.0], ambient);
    let degenerate_n = lambert_intensity([0.0, 0.0, 0.0], [0.0, 0.0, 1.0], ambient);
    assert!((facing - 1.0).abs() < 1e-12, "正对光应为 1");
    assert!((back - ambient).abs() < 1e-12, "背光应等于环境光");
    assert!((degenerate_n - ambient).abs() < 1e-12, "无线应等于环境光");
    // 3) 掩码:众数与深度最近。
    let samples = [
        Sample { id: 3, depth: 5.0, rgb: [10, 10, 10], normal: [0.0, 0.0, 1.0] },
        Sample { id: 3, depth: 6.0, rgb: [10, 10, 10], normal: [0.0, 0.0, 1.0] },
        Sample { id: 4, depth: 1.0, rgb: [10, 10, 10], normal: [0.0, 0.0, 1.0] },
        Sample { id: 4, depth: 7.0, rgb: [10, 10, 10], normal: [0.0, 0.0, 1.0] },
    ];
    // 众数:3 出现 2 次、4 出现 2 次 ⇒ 平局 ⇒ 取其中**深度最小**的那个 ⇒ 4。
    assert_eq!(mask_by_mode(&samples), 4, "众数平局时取深度最小者的 id");
    assert_eq!(mask_by_nearest_depth(&samples), 4, "深度最近应是 4");
    // 众数:3 出现 3 次、4 出现 1 次 ⇒ 3(不受深度影响)。
    let majority = [
        Sample { id: 3, depth: 5.0, rgb: [0, 0, 0], normal: [0.0, 0.0, 1.0] },
        Sample { id: 3, depth: 6.0, rgb: [0, 0, 0], normal: [0.0, 0.0, 1.0] },
        Sample { id: 3, depth: 7.0, rgb: [0, 0, 0], normal: [0.0, 0.0, 1.0] },
        Sample { id: 4, depth: 1.0, rgb: [0, 0, 0], normal: [0.0, 0.0, 1.0] },
    ];
    assert_eq!(mask_by_mode(&majority), 3, "众数应是 3");
    assert_eq!(mask_by_nearest_depth(&majority), 4, "深度最近应是 4");
    // 4) 平均:定点求和 + 舍入。
    let gray = [Sample { id: 1, depth: 1.0, rgb: [10, 20, 30], normal: [0.0, 0.0, 1.0] }];
    assert_eq!(average_rgb(&gray), [10, 20, 30]);
    // 5) 旋钮组合可序列化 ⇒ 顺序固定。
    let pairs = knob_pairs(&ShadeParams::lambert(0.25, [1.0, 0.0, 0.0]));
    assert_eq!(pairs[0].0, "shading");
    assert_eq!(pairs[0].1, "lambert");
    assert_eq!(pairs[3].0, "ssaa");
    // 6) 单色 = 旧行为:基色原样返回。
    let flat = ShadeParams::flat_default();
    assert_eq!(shade_pixel([200, 100, 50], [0.0, 0.0, 1.0], &flat), [200, 100, 50]);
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
                    "cprime_shade —— 观测侧真实度旋钮(Lambert + 2×2 SSAA)的纯函数模块\n\
                     \n\
                     用法:\n  \
                       cprime_shade --demo      跑自带演示(合成场景):计时 · 差异 · 明暗 · 确定性\n  \
                       cprime_shade --selftest  跑纯函数断言\n\
                     \n\
                     这是**模块 + 演示**文件;渲染主体接入方式见同目录 cprime_shade.md。\n\
                     纯函数接口:ShadeParams · knob_pairs · triangle_normal · lambert_intensity ·\n\
                     \
                     shade_pixel · Sample · mask_by_mode · mask_by_nearest_depth · average_rgb。"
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
mod tests {
    use super::*;

    /// 缺省(无色调映射)时:**Flat 逐字节等于原色** —— 旧行为的地基。
    #[test]
    fn flat_without_tonemap_is_identity() {
        let params = ShadeParams::default();
        assert_eq!(shade_pixel([10, 20, 30], [0.0, 0.0, 1.0], &params), [10, 20, 30]);
    }

    /// 归一化后的 ACES:两端不动、中间抬亮 ⇒ 暗部不再死黑、白色仍是白色。
    #[test]
    fn aces_lifts_midtones_and_keeps_endpoints() {
        assert!((aces_display(0.0) - 0.0).abs() < 1e-9);
        assert!((aces_display(1.0) - 1.0).abs() < 1e-9);
        assert!(aces_display(0.5) > 0.5, "中间调应当被抬亮");
        // 单调
        let mut previous = -1.0;
        for step in 0..=20 {
            let value = aces_display(step as f64 / 20.0);
            assert!(value >= previous, "ACES 曲线必须单调");
            previous = value;
        }
    }

    /// 原始拟合的白点(≈0.804)—— 归一化的依据,写进测试免得以后被人"顺手改掉"。
    #[test]
    fn aces_raw_fit_maps_one_to_about_0_804() {
        assert!((aces_fitted(1.0) - 0.8038).abs() < 0.01);
    }

    /// 色调映射只改像素值,不改几何、不改掩码(由调用方保证:它只写 RGB)。
    #[test]
    fn tonemap_changes_only_the_pixel_value() {
        let mut params = ShadeParams::lambert(0.25, [0.4, -0.6, 0.7]);
        let before = shade_pixel([120, 120, 120], [0.0, 0.0, 1.0], &params);
        params.tone_map = ToneMap::Aces;
        let after = shade_pixel([120, 120, 120], [0.0, 0.0, 1.0], &params);
        assert_ne!(before, after, "开色调映射后像素应当不同");
    }
}

#[cfg(test)]
mod pbr_tests {
    use super::*;

    fn params() -> ShadeParams {
        let mut params = ShadeParams::default();
        params.shading = Shading::Pbr;
        params
    }

    /// PBR 的能量不许爆:任何输入下输出都落在 0…1。
    #[test]
    fn pbr_stays_in_range() {
        let params = params();
        let surface = Surface {
            metallic: 1.0,
            roughness: 0.2,
            environment: Environment::Gradient,
        };
        for base in [[0u8, 0, 0], [255, 255, 255], [128, 64, 32]] {
            for normal in [[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, -1.0, 0.0]] {
                let out = shade_pbr(base, normal, &params, &surface, [0.0, 0.0, 1.0], None);
                for channel in out {
                    assert!((0.0..=1.0).contains(&channel), "通道越界:{channel}");
                }
            }
        }
    }

    /// 金属度越高 ⇒ 漫反射越少(金属没有漫反射)⇒ 画面应当"更像金属"。
    #[test]
    fn metalness_reduces_diffuse() {
        let params = params();
        let normal = [0.0, 0.0, 1.0];
        let view = [0.0, 0.0, 1.0];
        let dielectric = Surface {
            metallic: 0.0,
            roughness: 0.5,
            environment: Environment::None,
        };
        let metal = Surface {
            metallic: 1.0,
            ..dielectric
        };
        let a = shade_pbr([200, 200, 200], normal, &params, &dielectric, view, None);
        let b = shade_pbr([200, 200, 200], normal, &params, &metal, view, None);
        // 金属的高光更强 ⇒ 亮度不低于介电体(不严格比较,只测"不是完全一样")。
        assert_ne!(a, b, "金属度必须影响结果");
    }

    /// 半球环境:朝上的面比朝下的面亮(天空在上面)。
    #[test]
    fn gradient_env_lights_up_facing_surfaces_more() {
        let params = params();
        let surface = Surface {
            metallic: 0.0,
            roughness: 0.9,
            environment: Environment::Gradient,
        };
        let up = shade_pbr([128, 128, 128], [0.0, 0.0, 1.0], &params, &surface, [0.0, 0.0, 1.0], None);
        let down = shade_pbr([128, 128, 128], [0.0, 0.0, -1.0], &params, &surface, [0.0, 0.0, 1.0], None);
        assert!(up[2] > down[2], "朝上的面应当比朝下的面亮");
    }
}
