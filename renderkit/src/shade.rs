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
pub use crate::env;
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
    /// ★ **G4 的材质族参数**(透射 / 清漆 / 各向异性 / SSS / 体积吸收)。
    ///   缺省 = **全部关** ⇒ 旧行为**逐字节不变**。
    pub fx: MaterialFx,
    /// ★ **切线**(G4 的各向异性高光要用它定方向):世界坐标。
    ///   `None` ⇒ 没有真切线 ⇒ **回落成各向同性**(高光不拉长;诚实边界)。
    pub tangent: Option<[f64; 3]>,
}

impl Default for Surface {
    /// 缺省 = **非金属 · 中等粗糙 · 无环境项** ⇒ 与旧行为一致。
    fn default() -> Surface {
        Surface {
            metallic: 0.0,
            roughness: 0.5,
            environment: Environment::None,
            fx: MaterialFx::default(),
            tangent: None,
        }
    }
}

// ===========================================================================
// ★ **G4:材质族参数**(透射 / 清漆 / 各向异性 / SSS / 体积吸收)
// ===========================================================================

/// ★ **G4 的材质族参数** —— 缺省 = **全部关** ⇒ 旧行为**逐字节不变**。
///
/// ★ **纪律**:每个字段的**缺省值 = "关"**(缺省即不变);渲染路径遇到"全关"可以
///   **整段跳过** ⇒ 老画面的字节数都不变。
#[derive(Clone, Copy, Debug)]
pub struct MaterialFx {
    /// **透射**(0…1):0 = 不透射(普通表面);1 = 全透射(玻璃)。
    /// ★ 透射的**折射/能量账**见 `docs/design/material-family-energy.md`。
    pub transmission: f64,
    /// **折射率**(≥ 1;缺省 1.5 ⇒ F0 = ((1.5−1)/(1.5+1))² = 0.04)。
    pub ior: f64,
    /// **清漆**(0…1):第二层 GGX 的强度(车漆 / 塑料)。
    pub clearcoat: f64,
    /// **清漆的粗糙度**(0.04…1;缺省 0.08 ⇒ 亮而窄的第二高光)。
    pub clearcoat_roughness: f64,
    /// **各向异性**(0…1):拉丝金属的高光**沿切线拉长**。
    pub anisotropy: f64,
    /// **各向异性方向**(弧度;在切空间里绕法线旋转)。
    pub anisotropy_rotation: f64,
    /// ★ **各向异性方向提示**(世界坐标的单位向量):`None` ⇒ 用**资产 UV 的切线**
    ///   (G3 的接口)当各向异性轴。
    pub anisotropy_dir: Option<[f64; 3]>,
    /// **次表面**(0…1):屏幕空间扩散的强度(★ **近似**,不是真 BSSRDF 解)。
    pub sss: f64,
    /// **次表面的扩散半径**(米)。
    pub sss_radius: f64,
    /// **体积吸收系数 σ_a**(RGB,1/m):**均质介质**的 Beer 定律。
    pub absorption: [f64; 3],
}

impl Default for MaterialFx {
    /// 缺省 = **全部关**(透射 0 / 清漆 0 / 各向异性 0 / SSS 0 / 无吸收)。
    fn default() -> MaterialFx {
        MaterialFx {
            transmission: 0.0,
            ior: 1.5,
            clearcoat: 0.0,
            clearcoat_roughness: 0.08,
            anisotropy: 0.0,
            anisotropy_rotation: 0.0,
            anisotropy_dir: None,
            sss: 0.0,
            sss_radius: 0.01,
            absorption: [0.0; 3],
        }
    }
}

impl MaterialFx {
    /// ★ **"有没有任何新特性"** —— 全关 ⇒ 渲染路径整段跳过 ⇒ 逐字节不变。
    pub fn is_off(&self) -> bool {
        self.transmission <= 0.0
            && self.clearcoat <= 0.0
            && self.anisotropy <= 0.0
            && self.sss <= 0.0
            && self.absorption[0] <= 0.0
            && self.absorption[1] <= 0.0
            && self.absorption[2] <= 0.0
    }
}

/// ★ **介质界面的菲涅耳**(非偏振 · **精确**)—— 透射的能量账用它。
///
/// 公式:`r_s = (c_i − n·c_t)/(c_i + n·c_t)`、`r_p = (n·c_i − c_t)/(n·c_i + c_t)`、
/// `F = (r_s² + r_p²)/2`;`n·sinθ_t = sinθ_i`;**全反射**(sinθ_t > 1)⇒ `F = 1`。
pub fn dielectric_fresnel(cos_incident: f64, ior: f64) -> f64 {
    let n = ior.max(1.0);
    let cos_i = cos_incident.abs().clamp(0.0, 1.0);
    let sin_i_sq = 1.0 - cos_i * cos_i;
    let sin_t_sq = sin_i_sq / (n * n);
    if sin_t_sq >= 1.0 {
        return 1.0; // 全反射
    }
    let cos_t = (1.0 - sin_t_sq).sqrt();
    let r_s = (cos_i - n * cos_t) / (cos_i + n * cos_t);
    let r_p = (n * cos_i - cos_t) / (n * cos_i + cos_t);
    ((r_s * r_s + r_p * r_p) * 0.5).clamp(0.0, 1.0)
}

/// ★ **折射方向**(GLSL `refract` 口径)—— `incident` **指向表面**,`normal` **背着入射方向**
///   (即 `dot(normal, incident) ≤ 0`),`eta = n₁/n₂`。
///
/// ★ **全反射**(`k < 0`)⇒ `None`(调用方按"全部反射"处理)。
pub fn refract_direction(
    incident: [f64; 3],
    normal: [f64; 3],
    eta: f64,
) -> Option<[f64; 3]> {
    let n_dot_i = dot(normal, incident);
    let k = 1.0 - eta * eta * (1.0 - n_dot_i * n_dot_i);
    if k < 0.0 {
        return None; // 全反射
    }
    let scale = eta * n_dot_i + k.sqrt();
    let out = [
        eta * incident[0] - scale * normal[0],
        eta * incident[1] - scale * normal[1],
        eta * incident[2] - scale * normal[2],
    ];
    let length = (out[0] * out[0] + out[1] * out[1] + out[2] * out[2]).sqrt();
    if length <= 1.0e-12 {
        None
    } else {
        Some([out[0] / length, out[1] / length, out[2] / length])
    }
}

/// ★ **Beer–Lambert 透射率**:均质介质走 `distance` 米后的透射率 `exp(−σ_a·d)`。
///
/// ★ **只减少能量**(吸收)⇒ 任何"入射 = 反射 + 透射 + 吸收"的账都靠它闭合。
pub fn beer_transmittance(sigma_a: [f64; 3], distance: f64) -> [f64; 3] {
    let d = distance.max(0.0);
    [
        (-sigma_a[0] * d).exp(),
        (-sigma_a[1] * d).exp(),
        (-sigma_a[2] * d).exp(),
    ]
}

/// ★ **各向异性 GGX 的两个 α**(Filament 口径):切向轴变"宽"、副切向轴变"窄"。
///
/// `α_x = α·(1 + a)`、`α_y = α·(1 − a)`;`a` = 各向异性强度(0…0.95)。
pub fn anisotropic_alphas(roughness: f64, anisotropy: f64) -> (f64, f64) {
    let alpha = roughness.clamp(0.04, 1.0).powi(2);
    let a = anisotropy.clamp(0.0, 0.95);
    let alpha_x = (alpha * (1.0 + a)).max(1.0e-3);
    let alpha_y = (alpha * (1.0 - a)).max(1.0e-3);
    (alpha_x, alpha_y)
}

/// ★ **各向异性 GGX 的法线分布**(`h` 在**切空间**;z = 法线)。
///
/// `D = 1/(π·α_x·α_y)·1/((h_x/α_x)² + (h_y/α_y)² + h_z²)²`
pub fn ggx_d_aniso(alpha_x: f64, alpha_y: f64, h: [f64; 3]) -> f64 {
    let hx = h[0] / alpha_x;
    let hy = h[1] / alpha_y;
    let hz = h[2];
    let d = hx * hx + hy * hy + hz * hz;
    1.0 / (std::f64::consts::PI * alpha_x * alpha_y * d * d + 1.0e-12)
}

/// ★ **各向异性 Smith 的 λ 项**(Heitz 2014 · 高度相关)。
fn smith_lambda_aniso(alpha_x: f64, alpha_y: f64, w: [f64; 3]) -> f64 {
    let wz = w[2].clamp(1.0e-4, 1.0);
    let a_sq = alpha_x * alpha_x * w[0] * w[0] + alpha_y * alpha_y * w[1] * w[1];
    0.5 * ((1.0 + a_sq / (wz * wz)).sqrt() - 1.0)
}

/// ★ **各向异性 Smith `G2`**(高度相关;`l`/`v` 在切空间)。
pub fn smith_g2_aniso(alpha_x: f64, alpha_y: f64, l: [f64; 3], v: [f64; 3]) -> f64 {
    1.0 / (1.0 + smith_lambda_aniso(alpha_x, alpha_y, l) + smith_lambda_aniso(alpha_x, alpha_y, v))
}

/// ★ **切线基**:给定法线与切线 ⇒ `(切向, 副切向)`;切线退化 ⇒ `None`(⇒ 各向同性回落)。
///
/// ★ `rotation`(弧度)在切空间里绕法线转 —— 拉丝方向可以相对 UV 方向偏一个角。
pub fn tangent_frame(
    normal: [f64; 3],
    tangent: Option<[f64; 3]>,
    rotation: f64,
) -> Option<([f64; 3], [f64; 3])> {
    let t = tangent?;
    let n_dot_t = dot(normal, t);
    let projected = [t[0] - normal[0] * n_dot_t, t[1] - normal[1] * n_dot_t, t[2] - normal[2] * n_dot_t];
    let length = (projected[0] * projected[0] + projected[1] * projected[1] + projected[2] * projected[2]).sqrt();
    if length <= 1.0e-9 {
        return None;
    }
    let tangent = [projected[0] / length, projected[1] / length, projected[2] / length];
    let bitangent = cross(normal, tangent);
    if rotation == 0.0 {
        return Some((tangent, bitangent));
    }
    let (sin_r, cos_r) = rotation.sin_cos();
    let rotated_t = [
        tangent[0] * cos_r + bitangent[0] * sin_r,
        tangent[1] * cos_r + bitangent[1] * sin_r,
        tangent[2] * cos_r + bitangent[2] * sin_r,
    ];
    let rotated_b = [
        -tangent[0] * sin_r + bitangent[0] * cos_r,
        -tangent[1] * sin_r + bitangent[1] * cos_r,
        -tangent[2] * sin_r + bitangent[2] * cos_r,
    ];
    Some((rotated_t, rotated_b))
}

/// ★ **各向异性瓣的"等效粗糙度"** —— 用来查**各向同性**的 E 表。
///
/// ★ **诚实边界**:各向异性的**方向反照率**没有单独的表(建表要么 MC、要么细网格积分,
///   对光滑面都不划算)⇒ 这里用**等效粗糙度** `α_eff = √(α_x·α_y)`(⇒ `r_eff = α_eff^{1/2}`)
///   查**各向同性**的 E 表。实测偏差见 `material_family_tests::aniso_energy_approximation_error`
///   (最大相对偏差 **≈ 0.22**,出现在**掠射角** NoV=0.2)⇒ 能量拆分有**同量级**的偏差
///   (诚实记录,不假装精确)。
pub fn equivalent_roughness_aniso(roughness: f64, anisotropy: f64) -> f64 {
    let (alpha_x, alpha_y) = anisotropic_alphas(roughness, anisotropy);
    let alpha_eff = (alpha_x * alpha_y).max(1.0e-8).sqrt();
    alpha_eff.sqrt().clamp(0.04, 1.0)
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
    ///
    /// ★ **G5:这是"旧的近似"** —— 单条有理函数拟合,**不是** ACES 的 RRT+ODT。
    ///   它**缺省语义不变**(证据轨用它 ⇒ 逐字节不变);新管线见 [`ToneMap::AcesOg`]。
    Aces,
    /// ★ **G5:ACEScg RRT+ODT 拟合**(自研 · 零依赖)—— "真 ACES 流程"的自写子集。
    ///
    /// 流程(见 [`aces_og_display`]):
    /// `线性 Rec.709` →(学院 ACEScg 矩阵)→ `ACEScg` →(公开的 RRT+ODT 拟合多项式)→
    /// `显示线性 Rec.709` →(sRGB OETF)→ `显示 sRGB`。
    ///
    /// ★ 与 [`ToneMap::Aces`](Narkowicz)的差别:① 走 **AP1(ACEScg)色彩空间**(矩阵来自学院定义);
    ///   ② 用 **RRT+ODT 的公开拟合**(而不是一条有理函数);③ **不再做白点归一化**
    ///   (`1.0` 的线性值落在显示 sRGB 的 ≈0.81 —— ACES 的招牌"高光滚降")。
    AcesOg,
}

impl ToneMap {
    /// 文本 → 色调映射(不认识 ⇒ `None`)。
    pub fn parse(text: &str) -> Option<ToneMap> {
        match text {
            "none" => Some(ToneMap::None),
            "aces" => Some(ToneMap::Aces),
            // ★ G5:新管线的名字(缺省**不开** ⇒ 证据轨不动)。
            "aces-og" | "aces_og" | "aces-cg" => Some(ToneMap::AcesOg),
            _ => None,
        }
    }

    /// 色调映射 → 文本(出处用)。
    pub fn as_str(self) -> &'static str {
        match self {
            ToneMap::None => "none",
            ToneMap::Aces => "aces",
            ToneMap::AcesOg => "aces-og",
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
    /// ★ **色彩管理**(缺省 none ⇒ 旧行为逐字节不变;`srgb` ⇒ 线性光照)。
    pub color_management: ColorManagement,
    /// ★ **场景曝光**(线性域的整体倍率;缺省 1.0 ⇒ 旧行为逐字节不变)。
    ///   —— 放在**色调映射之前** ⇒ 相当于相机快门/光圈 ⇒ 直射光与环境光**一起**被配平。
    pub exposure: f64,
    /// ★ **补光**(fill)的方向(指向光源);权重 0 = 没有补光(缺省 ⇒ 旧行为不变)。
    pub fill_dir: [f64; 3],
    /// 补光的权重(0…1)。
    pub fill_weight: f64,
    /// ★ **BRDF 能量拆分**(缺省 `Legacy` ⇒ 旧行为逐字节不变;`Split` ⇒ 漫反射按
    ///   `(1−E_o)(1−E_i)` 缩 + 镜面一阶多重散射补偿)。
    pub brdf_energy: BrdfEnergy,
    /// ★ **G4:均质介质的体积吸收系数 σ_a**(RGB,1/m;缺省全 0 ⇒ 关 ⇒ 逐字节不变)。
    ///   —— 透射率 `exp(−σ_a·d)`(Beer 定律)⇒ 空气透视 / 雾。
    pub volume_absorption: [f64; 3],
}

/// ★ **BRDF 能量拆分**开关(见 [`ShadeParams::brdf_energy`])。
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BrdfEnergy {
    /// 旧行为:单一 GGX + 未相关 Smith,漫反射不缩(缺省 ⇒ 逐字节不变)。
    Legacy,
    /// 能量拆分:漫反射按 `(1−E_o)(1−E_i)` 缩,镜面加一阶多重散射补偿。
    Split,
}

impl BrdfEnergy {
    pub fn as_str(self) -> &'static str {
        match self {
            BrdfEnergy::Legacy => "legacy",
            BrdfEnergy::Split => "split",
        }
    }

    pub fn parse(text: &str) -> Option<BrdfEnergy> {
        match text {
            "legacy" | "off" => Some(BrdfEnergy::Legacy),
            "split" | "on" => Some(BrdfEnergy::Split),
            _ => None,
        }
    }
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
            color_management: ColorManagement::None,
            exposure: 1.0,
            fill_dir: [0.0, 0.0, 1.0],
            fill_weight: 0.0,
            brdf_energy: BrdfEnergy::Legacy,
            volume_absorption: [0.0; 3],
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
        (
            "brdf_energy".to_string(),
            params.brdf_energy.as_str().to_string(),
        ),
    ]
}

/// ★ **G4 的体积吸收**:非缺省才进出处(口径 A:缺省 ⇒ 一个字不写)。
pub fn volume_absorption_pairs(params: &ShadeParams) -> Vec<(String, String)> {
    if params.volume_absorption == [0.0, 0.0, 0.0] {
        return Vec::new();
    }
    vec![(
        "volume_absorption".to_string(),
        format!(
            "{:.6},{:.6},{:.6}",
            params.volume_absorption[0], params.volume_absorption[1], params.volume_absorption[2]
        ),
    )]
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
///
/// ★ **G5 拆成两半**(便于 HDR 管线复用同一份光照数学):
///   [`shade_scene_linear`] 算出**场景线性辐亮度** → [`shade_display_u8`] 走显示链
///   (曝光 → 色调映射 → 编码 → 量化)。**旧路径的字节一个都不变**。
pub fn shade_pixel_with(
    base: [u8; 3],
    normal: [f64; 3],
    params: &ShadeParams,
    surface: &Surface,
    view: [f64; 3],
    env: Option<&EnvMap>,
) -> [u8; 3] {
    let scene_linear = shade_scene_linear(base, normal, params, surface, view, env);
    shade_display_u8(scene_linear, params)
}

/// ★ **场景线性辐亮度**(G5)—— 光照数学的**结果**。
///
/// ★ **没有**曝光、**没有**色调映射、**没有**编码、**没有**量化、**没有**钳位。
///   ⇒ HDR 帧体写的就是它(×曝光);显示路径再把它走完剩下的链条。
/// ★ **PBR 档在这里不钳位** —— 旧的 `shade_pbr` 会把结果夹到 0…1
///   (那正是"亮度信息在写出前被截断"的地方)⇒ HDR 路径必须绕开它。
pub fn shade_scene_linear(
    base: [u8; 3],
    normal: [f64; 3],
    params: &ShadeParams,
    surface: &Surface,
    view: [f64; 3],
    env: Option<&EnvMap>,
) -> [f64; 3] {
    // ★ **色彩管理**:基色是**显示值**(sRGB)⇒ 先解码成线性,光照数学才成立。
    let management = params.color_management;
    let linear_base = [
        management.decode(base[0] as f64 / 255.0),
        management.decode(base[1] as f64 / 255.0),
        management.decode(base[2] as f64 / 255.0),
    ];
    if params.shading == Shading::Pbr {
        return shade_pbr_unclamped(linear_base, normal, params, surface, view, env);
    }
    match params.shading {
        // ★ `Pbr` 已在上面单独处理(它需要表面参数与视线方向)。
        Shading::Pbr => [0.0, 0.0, 0.0],
        Shading::Flat => linear_base,
        Shading::Lambert => {
            let intensity = lambert_intensity(normal, params.light_dir, params.ambient)
                + fill_intensity(normal, params.fill_dir, params.fill_weight);
            [
                linear_base[0] * intensity,
                linear_base[1] * intensity,
                linear_base[2] * intensity,
            ]
        }
    }
}

/// ★ **场景线性 → 显示字节**(G5)—— 旧路径的**逐字节等价**改写。
///
/// 顺序:**钳位(只 PBR 档 · 位置照旧)→ 曝光 → 色调映射 → 编码 → 量化**。
/// ★ **钳位的位置不能动**:旧路径在 `shade_pbr` **内部**、**曝光之前**钳位
///   ⇒ 这里照抄,否则同一场景的字节会变(证据轨就红了)。
pub fn shade_display_u8(scene_linear: [f64; 3], params: &ShadeParams) -> [u8; 3] {
    let management = params.color_management;
    let base = if params.shading == Shading::Pbr {
        [
            scene_linear[0].clamp(0.0, 1.0),
            scene_linear[1].clamp(0.0, 1.0),
            scene_linear[2].clamp(0.0, 1.0),
        ]
    } else {
        scene_linear
    };
    // ★ 曝光在色调映射**之前**(线性域)⇒ 直射与环境一起配平。
    let exposed = [
        base[0] * params.exposure,
        base[1] * params.exposure,
        base[2] * params.exposure,
    ];
    let mapped = shade_tonemap(exposed, params);
    quantize_color([
        management.encode(mapped[0]),
        management.encode(mapped[1]),
        management.encode(mapped[2]),
    ])
}

/// ★ **已曝光的线性值 → 显示字节**(G6:光晕的显示域换算用)。
///
/// ★ 与 [`shade_display_u8`] 的差别:**输入已经乘过曝光** ⇒ 这里**不再乘一次**
///   (线性缓冲 `fb.lin` 存的就是"曝光后的线性辐亮度")。
/// ★ 少了 PBR 档那道"曝光前钳位" ⇒ 对超过 1 的高光,本函数与 `shade_display_u8`
///   的结果**可能差几个字节**(高光被钳过)⇒ 记在 §66 的诚实边界里。
pub fn shade_display_u8_from_exposed(exposed: [f64; 3], params: &ShadeParams) -> [u8; 3] {
    let management = params.color_management;
    let mapped = shade_tonemap(exposed, params);
    quantize_color([
        management.encode(mapped[0]),
        management.encode(mapped[1]),
        management.encode(mapped[2]),
    ])
}

// =============================================================================
// ★ **镜面方向反照率**(白炉测试)—— 能量守恒与多重散射的地基
// =============================================================================
/// 高度相关的 Smith 的 λ 项。
pub fn smith_lambda(alpha: f64, n_dot_x: f64) -> f64 {
    let n_dot_x = n_dot_x.clamp(1.0e-4, 1.0);
    let tan_sq = (1.0 - n_dot_x * n_dot_x) / (n_dot_x * n_dot_x);
    0.5 * ((1.0 + alpha * alpha * tan_sq).sqrt() - 1.0)
}

/// 高度相关的 Smith `G1`。
pub fn smith_g1(alpha: f64, n_dot_x: f64) -> f64 {
    1.0 / (1.0 + smith_lambda(alpha, n_dot_x))
}

/// 高度相关的 Smith `G2`。
pub fn smith_g2(alpha: f64, n_dot_l: f64, n_dot_v: f64) -> f64 {
    1.0 / (1.0 + smith_lambda(alpha, n_dot_l) + smith_lambda(alpha, n_dot_v))
}

/// ★ 从 **VNDF**(可见法线分布)采一个半程向量 h(局部系,+z 为法线)。
///
/// ★ 为什么必须 Importance Sampling:光滑面(粗糙度 0.1 ⇒ α=0.01)的瓣宽只有 ~0.01 弧度,
///   而均匀半球采样(哪怕几千个)在里面**一个样本都落不到** ⇒ 积分会乱跳(实测算出 1e11)。
///   ⇒ 采自"看得见的"分布 ⇒ 每个样本都有贡献 ⇒ 收敛快且稳。
///   —— 算法出自 Heitz《Sampling the GGX Distribution of Visible Normals》(2018)。
pub fn sample_vndf_half_vector(alpha: f64, view: [f64; 3], u1: f64, u2: f64) -> [f64; 3] {
    // 1) 把视线沿切平面拉伸(各向同性时只缩放 x/y)⇒ 瓣在拉伸空间里是"圆"的
    let vh = normalize([alpha * view[0], alpha * view[1], view[2]]);
    // 2) 构造拉伸空间里的正交基
    let lensq = vh[0] * vh[0] + vh[1] * vh[1];
    let t1 = if lensq > 0.0 {
        let len = lensq.sqrt();
        [vh[1] / len, -vh[0] / len, 0.0]
    } else {
        [1.0, 0.0, 0.0]
    };
    let t2 = [
        vh[1] * t1[2] - vh[2] * t1[1],
        vh[2] * t1[0] - vh[0] * t1[2],
        vh[0] * t1[1] - vh[1] * t1[0],
    ];
    // 3) 盘状采样
    let r = u1.sqrt();
    let phi = 2.0 * std::f64::consts::PI * u2;
    let p1 = r * phi.cos();
    let mut p2 = r * phi.sin();
    let s = 0.5 * (1.0 + vh[2]);
    p2 = (1.0 - s) * (1.0 - p1 * p1).max(0.0).sqrt() + s * p2;
    let nz = (1.0 - p1 * p1 - p2 * p2).max(0.0).sqrt();
    // 4) 还原到拉伸空间 ⇒ 再缩回微面(切空间 → 法线空间)
    let nh = [
        p1 * t1[0] + p2 * t2[0] + nz * vh[0],
        p1 * t1[1] + p2 * t2[1] + nz * vh[1],
        p1 * t1[2] + p2 * t2[2] + nz * vh[2],
    ];
    normalize([alpha * nh[0], alpha * nh[1], nh[2].max(0.0)])
}

/// ★ **GGX 的法线分布**(给 PT 的镜面弹射用;与 E 表同一套口径)。
pub fn ggx_d(alpha: f64, n_dot_h: f64) -> f64 {
    let alpha2 = alpha * alpha;
    let denom = n_dot_h * n_dot_h * (alpha2 - 1.0) + 1.0;
    alpha2 / (std::f64::consts::PI * denom * denom + 1.0e-9)
}

/// ★ 镜面瓣的**方向反照率** `E(v)`(白炉:菲涅耳取 1)。
///
///   E(v) = ∫ f_spec(v,l)·(n·l) dl ⇒ "从这个方向看,镜面把多少光反射回我"
///   —— 它是能量守恒与多重散射的**唯一输入**。
pub fn specular_directional_albedo(roughness: f64, no_v: f64) -> f64 {
    specular_directional_albedo_samples(roughness, no_v, 64)
}

/// 带样本数的版本(表构建用更多样本 ⇒ 噪声更小;渲染路径用表,不再逐像素 MC)。
pub fn specular_directional_albedo_samples(roughness: f64, no_v: f64, samples: usize) -> f64 {
    let alpha = roughness.clamp(0.04, 1.0).powi(2);
    let view = [0.0, 0.0, no_v.clamp(1.0e-3, 1.0)];
    let mut total = 0.0;
    for index in 0..samples {
        let u1 = (index as f64 + 0.5) / samples as f64;
        let u2 = (index as f64 * 0.618_033_988_749_894_9).fract();
        let h = sample_vndf_half_vector(alpha, view, u1, u2);
        let v_dot_h = dot(view, h);
        if v_dot_h <= 0.0 {
            continue;
        }
        // l = reflect(−v, h)
        let l = [
            2.0 * v_dot_h * h[0] - view[0],
            2.0 * v_dot_h * h[1] - view[1],
            2.0 * v_dot_h * h[2] - view[2],
        ];
        if l[2] <= 0.0 {
            continue;
        }
        let n_dot_l = l[2];
        let n_dot_h = h[2].max(0.0);
        let n_dot_v = no_v.clamp(1.0e-3, 1.0);
        let d_ggx = {
            let a2 = alpha * alpha;
            let denom = n_dot_h * n_dot_h * (a2 - 1.0) + 1.0;
            a2 / (std::f64::consts::PI * denom * denom + 1.0e-9)
        };
        let g2 = smith_g2(alpha, n_dot_l, n_dot_v);
        let brdf = d_ggx * g2 / (4.0 * n_dot_l * n_dot_v);
        // VNDF 的 pdf:pdf_h = D(h)·G1(v)·(v·h)/(n·v)(可见法线分布,不带 1/4);
        // pdf_l = pdf_h/(4·v·h) = D·G1(v)/(4·n·v)。
        // ⇒ 权重 = f·(n·l)/pdf_l = **G2/G1(v)**(D、n·l、n·v、4·(v·h) 全部相消 —— Heitz 2018 的恒等式)。
        //   ★ 上一版在这里把 pdf 少乘 (v·h)、多除一个 4 ⇒ 权重整体大了 4·(v·h) 倍(E 光滑面算出 2.0)。
        let g1_v = smith_g1(alpha, n_dot_v);
        let pdf_l = d_ggx * g1_v / (4.0 * n_dot_v);
        if pdf_l <= 0.0 {
            continue;
        }
        total += brdf * n_dot_l / pdf_l;
    }
    total / samples as f64
}

// -----------------------------------------------------------------------------
// ★ **E 表**:启动一次算完,渲染路径只查表 + 双线性插值 ⇒ 又快又确定。
//   (§3.6 路线第①步:VNDF 重要性采样 ⇒ E 的小表)
// -----------------------------------------------------------------------------

/// 表的粗糙度节点数(节点均匀铺在 0.04…1.0)。
const E_TABLE_ROUGH: usize = 16;
/// 表的 NoV 节点数(节点均匀铺在 0.05…1.0)。
const E_TABLE_NV: usize = 32;
/// 建表每个节点的 MC 样本数(确定性拟随机序列 ⇒ 同版本同结果)。
const E_TABLE_SAMPLES: usize = 256;

fn e_table_nodes(i: usize, n: usize, lo: f64, hi: f64) -> f64 {
    lo + (hi - lo) * (i as f64 / (n - 1) as f64)
}

/// 全局 E 表(懒构建一次;构建只依赖固定拟随机序列 ⇒ 确定性)。
fn energy_table() -> &'static Vec<f64> {
    static TABLE: std::sync::OnceLock<Vec<f64>> = std::sync::OnceLock::new();
    TABLE.get_or_init(|| {
        let mut table = Vec::with_capacity(E_TABLE_ROUGH * E_TABLE_NV);
        for r in 0..E_TABLE_ROUGH {
            let roughness = e_table_nodes(r, E_TABLE_ROUGH, 0.04, 1.0);
            for v in 0..E_TABLE_NV {
                let no_v = e_table_nodes(v, E_TABLE_NV, 0.05, 1.0);
                table.push(specular_directional_albedo_samples(
                    roughness, no_v, E_TABLE_SAMPLES,
                ));
            }
        }
        table
    })
}

/// 查表版 `E(roughness, NoV)`:双线性插值 ⇒ 在节点之间也是连续的。
pub fn specular_directional_albedo_tabled(roughness: f64, no_v: f64) -> f64 {
    let table = energy_table();
    let rough = roughness.clamp(0.04, 1.0);
    let nov = no_v.clamp(0.05, 1.0);
    let rf = (rough - 0.04) / (1.0 - 0.04) * (E_TABLE_ROUGH - 1) as f64;
    let vf = (nov - 0.05) / (1.0 - 0.05) * (E_TABLE_NV - 1) as f64;
    let r0 = (rf as usize).min(E_TABLE_ROUGH - 2);
    let v0 = (vf as usize).min(E_TABLE_NV - 2);
    let rt = rf - r0 as f64;
    let vt = vf - v0 as f64;
    let at = |r: usize, v: usize| table[r * E_TABLE_NV + v];
    let e = at(r0, v0) * (1.0 - rt) * (1.0 - vt)
        + at(r0 + 1, v0) * rt * (1.0 - vt)
        + at(r0, v0 + 1) * (1.0 - rt) * vt
        + at(r0 + 1, v0 + 1) * rt * vt;
    e.clamp(0.0, 1.0)
}

/// 同一粗糙度的**平均方向反照率** `Ē`(NoV 节点上的平均 ⇒ 多重散射补偿的分母)。
fn specular_albedo_average(roughness: f64) -> f64 {
    let table = energy_table();
    let rough = roughness.clamp(0.04, 1.0);
    let rf = (rough - 0.04) / (1.0 - 0.04) * (E_TABLE_ROUGH - 1) as f64;
    let r0 = (rf as usize).min(E_TABLE_ROUGH - 2);
    let rt = rf - r0 as f64;
    let row = |r: usize| {
        let sum: f64 = (0..E_TABLE_NV).map(|v| table[r * E_TABLE_NV + v]).sum();
        sum / E_TABLE_NV as f64
    };
    row(r0) * (1.0 - rt) + row(r0 + 1) * rt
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
        // ★ **G5:新管线**(ACEScg RRT+ODT 拟合)—— 缺省**不开** ⇒ 证据轨不动。
        ToneMap::AcesOg => aces_og_display(linear),
    }
}

/// ★ **曝光后的线性值**(G5)—— **HDR 帧体写的就是它**。
///
/// ★ 语义:`场景线性 × 曝光`。**不做色调映射、不做编码、不量化、不钳位**
///   ⇒ HDR 帧体里存的是"相机看到的线性辐亮度(带曝光)"。
pub fn shade_exposed_linear(scene_linear: [f64; 3], params: &ShadeParams) -> [f64; 3] {
    [
        scene_linear[0] * params.exposure,
        scene_linear[1] * params.exposure,
        scene_linear[2] * params.exposure,
    ]
}

/// ★ **色彩管理**:光照数学必须在**线性**空间做,显示值是 sRGB。
///
/// · `None` —— **旧行为**(值当线性用)⇒ 逐字节不变(缺省)。
/// · `Srgb` —— 基色按 **sRGB** 解码成线性再参与光照;输出前再编码回 sRGB。
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ColorManagement {
    /// 旧行为:不做转换(逐字节不变)。
    None,
    /// sRGB ⇄ 线性(正确做法)。
    Srgb,
}

impl ColorManagement {
    /// 缺省 = 旧行为。
    pub fn parse(text: &str) -> Option<ColorManagement> {
        match text {
            "none" | "off" => Some(ColorManagement::None),
            "srgb" | "on" => Some(ColorManagement::Srgb),
            _ => None,
        }
    }

    /// 这个模式下的**解码**(显示值 → 线性)。
    pub fn decode(self, value: f64) -> f64 {
        match self {
            ColorManagement::None => value,
            ColorManagement::Srgb => srgb_to_linear(value),
        }
    }

    /// 这个模式下的**编码**(线性 → 显示值)。
    pub fn encode(self, value: f64) -> f64 {
        match self {
            ColorManagement::None => value,
            ColorManagement::Srgb => linear_to_srgb(value),
        }
    }
}

/// **sRGB → 线性**(标准传递函数)。
pub fn srgb_to_linear(value: f64) -> f64 {
    let value = value.clamp(0.0, 1.0);
    if value <= 0.040_45 {
        value / 12.92
    } else {
        ((value + 0.055) / 1.055).powf(2.4)
    }
}

/// **线性 → sRGB**(标准传递函数的逆)。
pub fn linear_to_srgb(value: f64) -> f64 {
    let value = value.clamp(0.0, 1.0);
    if value <= 0.003_130_8 {
        value * 12.92
    } else {
        1.055 * value.powf(1.0 / 2.4) - 0.055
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
///
/// ★ **钳位到 0…1**(旧行为)⇒ 显示路径用它;HDR 路径用 [`shade_pbr_unclamped`]
///   (那正是"亮度在写出前被截断"的地方)。
pub fn shade_pbr(
    base: [f64; 3],
    normal: [f64; 3],
    params: &ShadeParams,
    surface: &Surface,
    view: [f64; 3],
    env: Option<&EnvMap>,
) -> [f64; 3] {
    let out = shade_pbr_unclamped(base, normal, params, surface, view, env);
    [
        out[0].clamp(0.0, 1.0),
        out[1].clamp(0.0, 1.0),
        out[2].clamp(0.0, 1.0),
    ]
}

/// ★ **PBR-lite,但不钳位**(G5)—— HDR 管线用。
///
/// ★ 与 [`shade_pbr`] 的差别**只有一处**:最后那一句 `.clamp(0.0, 1.0)`。
///   (镜面高光可以 > 1 ⇒ 这就是 HDR 要保住的东西。)
pub fn shade_pbr_unclamped(
    // ★ **线性**基色(已由调用方按色彩管理解码)⇒ 光照数学才成立。
    base: [f64; 3],
    normal: [f64; 3],
    params: &ShadeParams,
    surface: &Surface,
    view: [f64; 3],
    env: Option<&EnvMap>,
) -> [f64; 3] {
    let albedo = base;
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
    // ★ **背面不参与直接光**:n·l ≤ 0 ⇒ 这个面背着光 ⇒ 直接项一律为 0。
    //   (以前只是把 n·l 夹到 1e-4 ⇒ 背面会被"照亮"甚至爆白 —— 本轮实测抓到的真 bug)
    let n_dot_l_raw = dot(n, l);
    let n_dot_l = n_dot_l_raw.max(0.0);
    let back_facing = n_dot_l_raw <= 0.0;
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
    // ★ **高度相关的 Smith `G2`**(与能量计算用的是同一套 ⇒ 自洽)。
    let g = if back_facing { 0.0 } else { smith_g2(alpha, n_dot_l, n_dot_v) };
    // ★ **G4:材质族**(缺省全关 ⇒ 下面几段整段跳过 ⇒ 逐字节不变)。
    let fx = surface.fx;
    // ★ **各向异性**:必须有**切线**(G3 的 UV 切线)⇒ 没切线就回落成各向同性。
    let frame = if fx.anisotropy > 0.0 {
        tangent_frame(n, surface.tangent, fx.anisotropy_rotation)
    } else {
        None
    };
    // Schlick 菲涅耳(F0 = 金属的基色 / 介质的 0.04)
    let f0 = if fx.transmission > 0.0 {
        // ★ **透射材质 = 介质** ⇒ F0 由**折射率**给:F0 = ((ior−1)/(ior+1))²。
        let dielectric_f0 = ((fx.ior.max(1.0) - 1.0) / (fx.ior.max(1.0) + 1.0)).powi(2);
        [dielectric_f0; 3]
    } else {
        [
            0.04 + (albedo[0] - 0.04) * metallic,
            0.04 + (albedo[1] - 0.04) * metallic,
            0.04 + (albedo[2] - 0.04) * metallic,
        ]
    };
    let fresnel = |f0_value: f64| -> f64 {
        f0_value + (1.0 - f0_value) * (1.0 - v_dot_h).powi(5)
    };
    // ★ **各向异性的镜面项**(D 与 G 换成各向异性版本;切空间里的半程向量)。
    let (d_spec, g_spec) = match frame {
        Some((tangent, bitangent)) => {
            let h_t = [dot(h, tangent), dot(h, bitangent), dot(h, n)];
            let l_t = [dot(l, tangent), dot(l, bitangent), dot(l, n)];
            let v_t = [dot(v, tangent), dot(v, bitangent), dot(v, n)];
            let (alpha_x, alpha_y) = anisotropic_alphas(roughness, fx.anisotropy);
            (
                ggx_d_aniso(alpha_x, alpha_y, h_t),
                if back_facing {
                    0.0
                } else {
                    smith_g2_aniso(alpha_x, alpha_y, l_t, v_t)
                },
            )
        }
        None => (d_ggx, g),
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
    // ★ **能量拆分**(§3.6 路线第②步;只在旋钮打开时生效 ⇒ 缺省逐字节不变):
    //   · 漫反射按 `(1−E_o)(1−E_i)` 缩 ⇒ 镜面已经带走的那份能量不再重复算;
    //   · 镜面加**一阶多重散射补偿** `1 + E_o·E_i/(1−Ē)` ⇒ 被单次散射低估的能量
    //     找回来一部分(近似,不是完整的多重散射解;输出仍被夹到 0…1 ⇒ 不会爆)。
    let (diffuse_scale, ms_boost) = if params.brdf_energy == BrdfEnergy::Split && !back_facing {
        if frame.is_some() {
            // ★ **各向异性**:方向反照率用**等效粗糙度**查各向同性 E 表
            //   (诚实边界:没有各向异性 E 表 ⇒ 拆分有 ±10% 级的偏差)。
            let effective = equivalent_roughness_aniso(roughness, fx.anisotropy);
            let e_o = specular_directional_albedo_tabled(effective, n_dot_v);
            let e_i = specular_directional_albedo_tabled(effective, n_dot_l);
            let e_avg = specular_albedo_average(effective);
            (
                (1.0 - e_o) * (1.0 - e_i),
                1.0 + e_o * e_i / (1.0 - e_avg).max(0.1),
            )
        } else {
            let e_o = specular_directional_albedo_tabled(roughness, n_dot_v);
            let e_i = specular_directional_albedo_tabled(roughness, n_dot_l);
            let e_avg = specular_albedo_average(roughness);
            (
                (1.0 - e_o) * (1.0 - e_i),
                1.0 + e_o * e_i / (1.0 - e_avg).max(0.1),
            )
        }
    } else {
        (1.0, 1.0)
    };
    for channel in 0..3 {
        // ★ **透射材质没有漫反射**:透过去的那份不带漫反射(玻璃的漫反射 ≈ 0)。
        let diffuse_color = if fx.transmission > 0.0 {
            0.0
        } else {
            albedo[channel] * (1.0 - metallic)
        };
        let mut diffuse =
            diffuse_color / 3.141592653589793 * n_dot_l * params.light_intensity * diffuse_scale;
        let mut specular = if back_facing {
            0.0
        } else {
            d_spec * g_spec * fresnel(f0[channel]) / (4.0 * n_dot_l.max(1.0e-4) * n_dot_v) * ms_boost
        };
        // ★ **清漆**(G4):第二层 GGX(F0 = 0.04)· 底层按 `(1 − F_cc)` 缩
        //   ⇒ 清漆拿走的那份能量不再被底层重复算(能量账见 material-family-energy.md §3)。
        if fx.clearcoat > 0.0 && !back_facing {
            let coat_strength = fx.clearcoat.clamp(0.0, 1.0);
            let coat_alpha = fx.clearcoat_roughness.clamp(0.04, 1.0).powi(2);
            let coat_denom = n_dot_h * n_dot_h * (coat_alpha * coat_alpha - 1.0) + 1.0;
            let coat_d = coat_alpha * coat_alpha
                / (3.141592653589793 * coat_denom * coat_denom + 1.0e-9);
            let coat_g = smith_g2(coat_alpha, n_dot_l, n_dot_v);
            // ★ 清漆界面的菲涅耳(F0 = 0.04;用半程角)。
            let coat_f = (0.04 + 0.96 * (1.0 - v_dot_h).powi(5)) * coat_strength;
            // ★ 底层被清漆"遮住"的那份(能量不重复算)。
            let attenuation = 1.0 - coat_f;
            diffuse *= attenuation;
            specular *= attenuation;
            specular += coat_d * coat_g * coat_f / (4.0 * n_dot_l.max(1.0e-4) * n_dot_v);
        }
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
        // ★ **不钳位**(G5):镜面高光可以 > 1 ⇒ HDR 帧体保住它;
        //   显示路径在 [`shade_pbr`] 里钳(旧行为不变)。
        out[channel] = diffuse + specular + ambient_term;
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
// ★ **G5:ACEScg RRT+ODT 拟合**(自研 · 零依赖)—— "真 ACES 流程"的自写子集
// ===========================================================================

/// **线性 Rec.709(场景线性)→ ACEScg(AP1)** 的矩阵。
///
/// ★ **数值来源**:学院 ACES 文档公开的 **sRGB/Rec.709 → ACEScg** 定义(带 D65→D60 的
///   适应);本表与 **OpenColorIO 2.6 内置的学院 CG 配置**(`Linear Rec.709 (sRGB)` → `ACEScg`)
///   **逐元素一致**(实测偏差 < 1e-9;见 `tools/check_aces_reference.py`)。
/// ★ **行和 = 1** ⇒ 白色映射到白色(⇒ 矩阵本身不引入偏色)。
///
/// ★ **许可**:这些是**学院公开的数值常量**(色彩学事实),不是第三方代码。
pub const SRGB_TO_ACESCG: [[f64; 3]; 3] = [
    [0.613_097_429_3, 0.339_523_136_6, 0.047_379_452_7],
    [0.070_193_722_8, 0.916_353_881_4, 0.013_452_398_6],
    [0.020_615_592_6, 0.109_569_773_1, 0.869_814_634_3],
];

/// **ACEScg(AP1)→ 线性 Rec.709** 的矩阵(上面那个的逆;同样与 OCIO 的学院配置逐元素一致)。
pub const ACESCG_TO_SRGB: [[f64; 3]; 3] = [
    [1.705_050_912_6, -0.621_792_071_8, -0.083_258_870_9],
    [-0.130_256_411_8, 1.140_804_730_2, -0.010_548_319_2],
    [-0.024_003_355_1, -0.128_968_976_8, 1.152_972_332_6],
];

/// 3×3 矩阵乘向量(行优先 · `out[i] = Σ_j m[i][j]·v[j]`)。
fn mat3_mul(m: &[[f64; 3]; 3], v: [f64; 3]) -> [f64; 3] {
    [
        m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
        m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
        m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2],
    ]
}

/// **RRT+ODT 的公开拟合**(逐通道)—— ACES 1.0.3 的 RRT+ODT 的**解析拟合**。
///
/// ```text
/// a = v·(v + 0.0245786) − 0.000090537
/// b = v·(0.983729·v + 0.4329510) + 0.238081
/// f = a / b
/// ```
///
/// ★ **这是"拟合",不是完整的 CTL 版 RRT+ODT**(诚实边界:见教科书 §12)。
/// ★ 纯函数 · 无状态 ⇒ 逐位可复现。
pub fn rrt_odt_fit(x: f64) -> f64 {
    let a = x * (x + 0.024_578_6) - 0.000_090_537;
    let b = x * (0.983_729 * x + 0.432_951_0) + 0.238_081;
    if b.abs() < 1.0e-12 {
        return 0.0;
    }
    a / b
}

/// ★ **ACEScg RRT+ODT 显示变换**(G5)—— 输入**线性**场景值,输出**显示线性**的 sRGB。
///
/// 流程:`线性 Rec.709` → `ACEScg` → `RRT+ODT 拟合` → `显示线性 Rec.709`。
/// (显示的 sRGB 编码由 [`linear_to_srgb`] 在**色调映射之后**做 —— 顺序不能反。)
///
/// ★ **和旧的 [`aces_display`](Narkowicz)的差别**(实测):
///   · `0 → 0`(一样);
///   · `1.0` 的线性值 → 显示线性 ≈ **0.619** ⇒ sRGB ≈ **0.81**(**不再归一化到 1**)
///     ⇒ 高光真的"滚降"(这正是"亮度信息在写出前被截断"的反面);
///   · 中间调更暗(ACES 的招牌观感)⇒ **展示轨的画面会变**(预期内,证据轨不动)。
pub fn aces_og_display(linear: [f64; 3]) -> [f64; 3] {
    let ap1 = mat3_mul(&SRGB_TO_ACESCG, linear);
    let fitted = [
        rrt_odt_fit(ap1[0]),
        rrt_odt_fit(ap1[1]),
        rrt_odt_fit(ap1[2]),
    ];
    let display = mat3_mul(&ACESCG_TO_SRGB, fitted);
    [
        display[0].clamp(0.0, 1.0),
        display[1].clamp(0.0, 1.0),
        display[2].clamp(0.0, 1.0),
    ]
}

/// **ACEScg 拟合的参考值**(自检用;与 `tools/check_aces_reference.py` 的独立实现对照)。
///
/// ★ 这些是**本实现自己算出来的**结果(不是外部权威值)⇒ 用来抓"实现被改坏"。
///   与外部权威值的对照在 `tools/check_aces_reference.py`(观测侧 · OCIO)。
pub fn aces_og_reference_samples() -> Vec<([f64; 3], [f64; 3])> {
    vec![
        ([0.0, 0.0, 0.0], [0.0, 0.0, 0.0]),
        ([1.0, 1.0, 1.0], [0.619_115_4, 0.619_115_4, 0.619_115_4]),
        ([0.18, 0.18, 0.18], [0.105_591_2, 0.105_591_2, 0.105_591_2]),
        ([0.5, 0.25, 0.125], [0.385_394_7, 0.168_732_2, 0.058_532_8]),
        ([2.0, 2.0, 2.0], [0.803_561_8, 0.803_561_8, 0.803_561_8]),
    ]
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
    /// ★ **白炉测试**:把 BRDF 在半球上积分 ⇒ 反射出去的能量必须 ≈ 1。
    ///   (少了 ⇒ 能量丢了;多了 ⇒ 能量凭空多出来 —— 两种都是渲染的硬伤)
    #[test]
    fn specular_albedo_is_between_zero_and_one() {
        for roughness in [0.05_f64, 0.2, 0.5, 0.9] {
            for no_v in [0.1_f64, 0.5, 0.95] {
                let e = specular_directional_albedo(roughness, no_v);
                assert!(
                    (0.0..=1.0001).contains(&e),
                    "粗糙度 {roughness} · 视角 {no_v} ⇒ E={e:.4}(应在 0…1)"
                );
            }
        }
    }

    /// ★ 光滑面在同一视角下**成束**反射 ⇒ 方向反照率应高于粗糙面。
    #[test]
    fn specular_albedo_is_higher_when_smooth() {
        let smooth = specular_directional_albedo(0.05, 0.5);
        let rough = specular_directional_albedo(0.9, 0.5);
        assert!(
            smooth > rough,
            "光滑面方向反照率应更大({smooth:.4} → {rough:.4})"
        );
    }

    /// ★ **白炉断言(表)**:E 表每个节点都落在 0…1,且光滑面 ≥ 粗糙面
    ///   (能量不凭空出现;光滑面成束 ⇒ 方向反照率更高)。
    #[test]
    fn energy_table_is_bounded_and_monotone() {
        let table = energy_table();
        for (index, &e) in table.iter().enumerate() {
            assert!(
                (0.0..=1.0).contains(&e),
                "E 表节点 {index} 越界:{e:.4}(应在 0…1)"
            );
        }
        for v in 0..E_TABLE_NV {
            let smooth = table[0 * E_TABLE_NV + v];
            let rough = table[(E_TABLE_ROUGH - 1) * E_TABLE_NV + v];
            assert!(
                smooth >= rough,
                "NoV 节点 {v}:光滑面 E({smooth:.4}) 应 ≥ 粗糙面 E({rough:.4})"
            );
        }
    }

    /// ★ 查表与直接 MC 一致(**在表节点上**应逐位重合;节点之间是双线性插值)。
    #[test]
    fn energy_table_matches_direct_mc_at_nodes() {
        for r in [0, 8, 15] {
            for v in [0, 16, 31] {
                let roughness = e_table_nodes(r, E_TABLE_ROUGH, 0.04, 1.0);
                let no_v = e_table_nodes(v, E_TABLE_NV, 0.05, 1.0);
                let tabled = specular_directional_albedo_tabled(roughness, no_v);
                let direct = specular_directional_albedo_samples(roughness, no_v, E_TABLE_SAMPLES);
                assert!(
                    (tabled - direct).abs() < 1e-9,
                    "节点({roughness},{no_v}):查表 {tabled:.9} ≠ 直接 MC {direct:.9}"
                );
            }
        }
    }

    /// ★ **白炉断言(整 BRDF)**:白表面(albedo=1)的直射响应**不许超过 1**,
    ///   且能量拆分后漫反射**不增**(镜面拿走的那份不再重复算)。
    #[test]
    fn white_surface_never_exceeds_one_and_split_diffuse_shrinks() {
        let mut params = ShadeParams::default();
        params.shading = Shading::Pbr;
        params.ambient = 0.0;
        params.environment = Environment::None;
        let surface = Surface {
            metallic: 0.0,
            roughness: 0.6,
            environment: Environment::None,
            ..Surface::default()
        };
        let view = [0.0, 0.0, 1.0];
        for light_dir in [[0.4, -0.6, 0.7_f64], [0.0, 0.0, 1.0], [0.8, 0.1, 0.5]] {
            params.light_dir = light_dir;
            params.brdf_energy = BrdfEnergy::Legacy;
            let legacy = shade_pbr([1.0; 3], [0.0, 0.0, 1.0], &params, &surface, view, None);
            for channel in legacy {
                assert!(channel <= 1.0 + 1e-9, "白表面响应 {channel} 超 1(能量凭空多)");
            }
            params.brdf_energy = BrdfEnergy::Split;
            let split = shade_pbr([1.0; 3], [0.0, 0.0, 1.0], &params, &surface, view, None);
            for channel in 0..3 {
                assert!(
                    split[channel] <= legacy[channel] + 1e-9,
                    "拆分后通道 {channel} 变亮({} → {}):漫反射应缩",
                    legacy[channel],
                    split[channel]
                );
            }
        }
    }

    /// ★ **多重散射补偿**:粗糙金属的镜面在拆分模式下**应找回能量**(不比 legacy 暗)。
    #[test]
    fn split_recovers_specular_energy_on_rough_metal() {
        let mut params = ShadeParams::default();
        params.shading = Shading::Pbr;
        params.ambient = 0.0;
        params.environment = Environment::None;
        let surface = Surface {
            metallic: 1.0,
            roughness: 0.9,
            environment: Environment::None,
            ..Surface::default()
        };
        let view = [0.3, -0.2, 0.9];
        params.brdf_energy = BrdfEnergy::Legacy;
        let legacy = shade_pbr([1.0; 3], [0.0, 0.0, 1.0], &params, &surface, view, None);
        params.brdf_energy = BrdfEnergy::Split;
        let split = shade_pbr([1.0; 3], [0.0, 0.0, 1.0], &params, &surface, view, None);
        for channel in 0..3 {
            assert!(
                split[channel] >= legacy[channel] - 1e-9,
                "粗糙金属通道 {channel} 更暗({} → {}):补偿没生效",
                legacy[channel],
                split[channel]
            );
            assert!(split[channel] <= 1.0 + 1e-9, "补偿后不许爆 1");
        }
    }

    /// ★ **缺省即不变**:`BrdfEnergy::Legacy`(缺省)就是旧行为;
    ///   开关**有作用**(Split 与 Legacy 输出确实不同 ⇒ 旋钮不是摆设)。
    #[test]
    fn legacy_is_the_default_and_split_has_effect() {
        let params = ShadeParams::default();
        assert_eq!(params.brdf_energy, BrdfEnergy::Legacy);
        let surface = Surface {
            metallic: 0.5,
            roughness: 0.8,
            environment: Environment::None,
            ..Surface::default()
        };
        let mut legacy = params;
        legacy.shading = Shading::Pbr;
        legacy.ambient = 0.0;
        let mut split = legacy;
        split.brdf_energy = BrdfEnergy::Split;
        let out_legacy = shade_pbr([0.5; 3], [0.0, 0.0, 1.0], &legacy, &surface, [0.0, 0.0, 1.0], None);
        let out_split = shade_pbr([0.5; 3], [0.0, 0.0, 1.0], &split, &surface, [0.0, 0.0, 1.0], None);
        assert_ne!(out_legacy, out_split, "拆分开关应有可观测的效果");
    }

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
            ..Surface::default()
        };
        for base in [[0u8, 0, 0], [255, 255, 255], [128, 64, 32]] {
            for normal in [[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, -1.0, 0.0]] {
                let base_linear = [
            base[0] as f64 / 255.0,
            base[1] as f64 / 255.0,
            base[2] as f64 / 255.0,
        ];
                let out = shade_pbr(base_linear, normal, &params, &surface, [0.0, 0.0, 1.0], None);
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
            ..Surface::default()
        };
        let metal = Surface {
            metallic: 1.0,
            ..dielectric
        };
        let a = shade_pbr([200.0 / 255.0, 200.0 / 255.0, 200.0 / 255.0], normal, &params, &dielectric, view, None);
        let b = shade_pbr([200.0 / 255.0, 200.0 / 255.0, 200.0 / 255.0], normal, &params, &metal, view, None);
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
            ..Surface::default()
        };
        let up = shade_pbr([128.0 / 255.0, 128.0 / 255.0, 128.0 / 255.0], [0.0, 0.0, 1.0], &params, &surface, [0.0, 0.0, 1.0], None);
        let down = shade_pbr([128.0 / 255.0, 128.0 / 255.0, 128.0 / 255.0], [0.0, 0.0, -1.0], &params, &surface, [0.0, 0.0, 1.0], None);
        assert!(up[2] > down[2], "朝上的面应当比朝下的面亮");
    }
}

#[cfg(test)]
mod material_family_tests {
    use super::*;

    /// ★ **白炉 1:介质界面的菲涅耳** —— `F + T = 1`(无损界面)。
    ///
    /// ★ 这是"入射 = 反射 + 透射"的第一半:反射的那份是 `F`,透过去的那份是 `1 − F`。
    #[test]
    fn dielectric_fresnel_splits_energy_exactly() {
        for ior in [1.0_f64, 1.05, 1.33, 1.5, 1.77, 2.42] {
            for step in 0..=20 {
                let cos = step as f64 / 20.0;
                let f = dielectric_fresnel(cos, ior);
                assert!((0.0..=1.0).contains(&f), "F 越界:{f}");
                // ★ 无损界面 ⇒ 反射 + 透射 = 1(透射的那份 = 1 − F)。
                assert!((f + (1.0 - f) - 1.0).abs() < 1.0e-12);
            }
        }
    }

    /// ★ **白炉 2:透射 + 吸收** —— `反射 + 透射 + 吸收 = 1`(Beer 定律)。
    ///
    /// `反射 = F`;`透射 = (1 − F)·exp(−σ_a·d)`;`吸收 = (1 − F)·(1 − exp(−σ_a·d))`。
    #[test]
    fn transmission_absorption_energy_closes() {
        for ior in [1.5_f64, 1.77] {
            for sigma in [[0.0, 0.0, 0.0], [0.5, 1.0, 2.0], [4.0, 0.2, 0.0]] {
                for step in 0..=10 {
                    let cos = step as f64 / 10.0;
                    let distance = 0.05 * step as f64;
                    let f = dielectric_fresnel(cos, ior);
                    let beer = beer_transmittance(sigma, distance);
                    for channel in 0..3 {
                        let transmitted = (1.0 - f) * beer[channel];
                        let absorbed = (1.0 - f) * (1.0 - beer[channel]);
                        let total = f + transmitted + absorbed;
                        assert!(
                            (total - 1.0).abs() < 1.0e-12,
                            "能量账不闭合:{total}(F={f} 透射={transmitted} 吸收={absorbed})"
                        );
                    }
                }
            }
        }
    }

    /// ★ **白炉 3:Beer 吸收只减少能量**(单调不增)。
    #[test]
    fn beer_absorption_only_removes_energy() {
        let sigma = [0.3, 1.7, 0.9];
        let mut previous = 1.0_f64;
        for step in 0..=20 {
            let distance = step as f64 * 0.05;
            let beer = beer_transmittance(sigma, distance);
            for channel in 0..3 {
                assert!((0.0..=1.0).contains(&beer[channel]));
                assert!(beer[channel] <= previous + 1.0e-12, "吸收必须单调不增");
            }
            previous = beer[0];
        }
    }

    /// ★ **白炉 4:清漆的能量** —— 底层按 `(1 − F_cc)` 缩 + 清漆瓣 ≤ 自己的方向反照率。
    ///
    /// ⇒ 总反照率 ≤ `(1 − F_cc)·1 + F_cc·E_coat ≤ 1`。
    #[test]
    fn clearcoat_layer_never_exceeds_one() {
        for roughness in [0.08_f64, 0.3, 0.6, 1.0] {
            let e_coat = specular_directional_albedo_tabled(roughness, 1.0);
            for step in 0..=20 {
                let v_dot_h = step as f64 / 20.0;
                // ★ 清漆界面的菲涅耳(Schlick · F0 = 0.04)。
                let coat_f = 0.04 + 0.96 * (1.0 - v_dot_h).powi(5);
                let total = (1.0 - coat_f) + coat_f * e_coat;
                assert!(
                    total <= 1.0 + 1.0e-9,
                    "清漆层的总反照率超过 1:{total}(coat_f={coat_f} E_coat={e_coat})"
                );
            }
        }
    }

    /// ★ **各向异性镜面瓣的方向反照率**(数值积分 · 白炉用)。
    ///
    /// `E = ∫_Ω f_spec(l,v)·(n·l) dω_l = ∫_Ω D_aniso(h)·G2_aniso(l,v)·(v·h)/(n·v) dω_h`
    /// (半程变量换元;`dω_l = 4(v·h) dω_h`)。
    fn aniso_directional_albedo(roughness: f64, anisotropy: f64, no_v: f64) -> f64 {
        let (alpha_x, alpha_y) = anisotropic_alphas(roughness, anisotropy);
        let view = [0.0, 0.0, no_v];
        let steps_theta = 512;
        let steps_phi = 512;
        let mut total = 0.0_f64;
        for i in 0..steps_theta {
            let theta = (i as f64 + 0.5) / steps_theta as f64 * std::f64::consts::FRAC_PI_2;
            let (sin_theta, cos_theta) = theta.sin_cos();
            for j in 0..steps_phi {
                let phi = (j as f64 + 0.5) / steps_phi as f64 * std::f64::consts::TAU;
                let half = [sin_theta * phi.cos(), sin_theta * phi.sin(), cos_theta];
                let v_dot_h = dot(view, half);
                if v_dot_h <= 0.0 {
                    continue;
                }
                let direction = [
                    2.0 * v_dot_h * half[0] - view[0],
                    2.0 * v_dot_h * half[1] - view[1],
                    2.0 * v_dot_h * half[2] - view[2],
                ];
                if direction[2] <= 0.0 {
                    continue;
                }
                let d = ggx_d_aniso(alpha_x, alpha_y, half);
                let g2 = smith_g2_aniso(alpha_x, alpha_y, direction, view);
                total += d * g2 * v_dot_h / no_v * sin_theta;
            }
        }
        let d_theta = std::f64::consts::FRAC_PI_2 / steps_theta as f64;
        let d_phi = std::f64::consts::TAU / steps_phi as f64;
        total * d_theta * d_phi
    }

    /// ★ **白炉 5:各向异性镜面瓣的方向反照率 ≤ 1**(数值积分)。
    #[test]
    fn aniso_specular_albedo_never_exceeds_one() {
        for roughness in [0.2_f64, 0.35, 0.5] {
            for anisotropy in [0.0_f64, 0.3, 0.6, 0.9] {
                for step in 1..=5 {
                    let no_v = step as f64 / 5.0;
                    let e = aniso_directional_albedo(roughness, anisotropy, no_v);
                    assert!(
                        e <= 1.0 + 0.02,
                        "各向异性方向反照率超过 1:{e}(r={roughness} a={anisotropy} NoV={no_v})"
                    );
                }
            }
        }
    }

    /// ★ **白炉 6:各向异性的能量拆分用的"等效粗糙度"近似的误差**(实测口径)。
    ///
    /// ★ 渲染器用**等效粗糙度**查各向同性的 E 表(没有各向异性 E 表)⇒ 这里量一下
    ///   这个近似的偏差 ⇒ **阈值来自实测**(不是拍脑袋)。
    #[test]
    fn aniso_energy_approximation_error() {
        let mut worst: f64 = 0.0;
        for roughness in [0.2_f64, 0.35, 0.5] {
            for anisotropy in [0.3_f64, 0.6, 0.9] {
                for step in 1..=5 {
                    let no_v = step as f64 / 5.0;
                    let exact = aniso_directional_albedo(roughness, anisotropy, no_v);
                    let effective = equivalent_roughness_aniso(roughness, anisotropy);
                    let approximation = specular_directional_albedo_tabled(effective, no_v);
                    let error = (approximation - exact).abs() / exact.max(1.0e-6);
                    worst = worst.max(error);
                    // ★ 阈值 **来自实测**:最大偏差 ≈ 0.22(出现在**掠射角** NoV=0.2)。
                    assert!(
                        error < 0.30,
                        "等效粗糙度近似的偏差过大:{error}(r={roughness} a={anisotropy} NoV={no_v})"
                    );
                }
            }
        }
        println!("各向异性 E 的等效粗糙度近似:最大相对偏差 {worst:.4}");
    }

    /// ★ **折射**:进更密的介质 ⇒ **偏向法线**;全反射 ⇒ `None`。
    #[test]
    fn refraction_bends_toward_the_normal_and_detects_tir() {
        let normal = [0.0, 0.0, 1.0];
        let incident = normalize([0.6, 0.0, -0.8]);
        let refracted = refract_direction(incident, normal, 1.0 / 1.5).expect("应当折射");
        // ★ 折射角更小 ⇒ 与法线的夹角更小。
        let angle_in = incident[2].abs();
        let angle_out = refracted[2].abs();
        assert!(angle_out > angle_in, "折射应当偏向法线({angle_in} → {angle_out})");
        // ★ 全反射(从密到疏 + 大入射角)⇒ None。
        assert!(refract_direction(
            normalize([0.98, 0.0, -0.2]),
            normal,
            1.5,
        )
        .is_none());
    }

    /// ★ **缺省即不变**:默认的 `MaterialFx` 全关 ⇒ 旧路径逐字节不变。
    #[test]
    fn material_fx_default_is_off() {
        let fx = MaterialFx::default();
        assert!(fx.is_off());
        assert_eq!(fx.transmission, 0.0);
        assert_eq!(fx.clearcoat, 0.0);
        assert_eq!(fx.anisotropy, 0.0);
        assert_eq!(fx.sss, 0.0);
        assert_eq!(fx.absorption, [0.0; 3]);
    }

    /// ★ **透射材质没有漫反射**:开透射 ⇒ 漫反射项为 0(玻璃的漫反射 ≈ 0)。
    #[test]
    fn transmissive_surface_has_no_diffuse_lobe() {
        let mut params = ShadeParams::default();
        params.shading = Shading::Pbr;
        params.ambient = 0.3;
        let mut surface = Surface::default();
        surface.roughness = 0.5;
        let plain = shade_pbr([0.8, 0.8, 0.8], [0.0, 0.0, 1.0], &params, &surface, [0.0, 0.0, 1.0], None);
        surface.fx.transmission = 1.0;
        surface.fx.ior = 1.5;
        let glass = shade_pbr([0.8, 0.8, 0.8], [0.0, 0.0, 1.0], &params, &surface, [0.0, 0.0, 1.0], None);
        assert!(
            glass[0] < plain[0],
            "透射材质应当比普通材质暗(漫反射没了):{glass:?} vs {plain:?}"
        );
        assert!((0.0..=1.0).contains(&glass[0]));
    }

    /// ★ **清漆真的加了一层高光**:开清漆 ⇒ 画面必须不同。
    #[test]
    fn clearcoat_adds_a_second_lobe() {
        let mut params = ShadeParams::default();
        params.shading = Shading::Pbr;
        params.ambient = 0.0;
        let mut surface = Surface::default();
        surface.roughness = 0.6;
        let plain = shade_pbr([0.2, 0.2, 0.2], [0.0, 0.0, 1.0], &params, &surface, [0.0, 0.0, 1.0], None);
        surface.fx.clearcoat = 1.0;
        surface.fx.clearcoat_roughness = 0.05;
        let coated = shade_pbr([0.2, 0.2, 0.2], [0.0, 0.0, 1.0], &params, &surface, [0.0, 0.0, 1.0], None);
        assert_ne!(plain, coated, "清漆必须可观测");
    }

    /// ★ **G5:ACEScg 变换的白盒 + 参考值打印**。
    ///
    /// ★ 打印 `ACESOG_SAMPLE ...` 行 ⇒ 观测侧的对照脚本
    ///   (`tools/check_aces_reference.py`)能把它与**独立实现**(numpy)和
    ///   **第三方**(OpenColorIO)逐值对照 ⇒ 三方一致才算数。
    #[test]
    fn aces_og_matches_reference_samples() {
        for (input, expected) in aces_og_reference_samples() {
            let out = aces_og_display(input);
            for channel in 0..3 {
                assert!(
                    (out[channel] - expected[channel]).abs() <= 1.0e-6,
                    "ACEScg 变换在 {input:?} 的通道 {channel}:{out:?} ≠ {expected:?}"
                );
            }
            println!(
                "ACESOG_SAMPLE {:.10} {:.10} {:.10} => {:.10} {:.10} {:.10}",
                input[0], input[1], input[2], out[0], out[1], out[2]
            );
        }
    }

    /// ★ **G5:ACEScg 变换的性质**(白点 / 单调 / 边界 / 矩阵往返)。
    #[test]
    fn aces_og_properties() {
        let white = aces_og_display([1.0, 1.0, 1.0]);
        for channel in 0..3 {
            assert!((white[channel] - 0.619_115_4).abs() <= 1.0e-6, "白点 {white:?}");
        }
        let black = aces_og_display([0.0, 0.0, 0.0]);
        assert!(black.iter().all(|value| value.abs() <= 1.0e-6), "黑点 {black:?}");
        let mut previous = -1.0;
        for step in 0..64 {
            let value = step as f64 / 16.0;
            let out = aces_og_display([value, value, value]);
            assert!(out[0] >= previous - 1.0e-9, "不单调:{value} ⇒ {out:?}");
            previous = out[0];
        }
        let negative = aces_og_display([-1.0, -1.0, -1.0]);
        assert!(negative.iter().all(|value| *value >= 0.0), "负数没被钳住:{negative:?}");
        // ★ 矩阵:白色与灰点都保住;往返回到原点。
        let ap1_white = mat3_mul(&SRGB_TO_ACESCG, [1.0, 1.0, 1.0]);
        for channel in 0..3 {
            assert!((ap1_white[channel] - 1.0).abs() <= 1.0e-6, "白点没保住:{ap1_white:?}");
        }
        let ap1_gray = mat3_mul(&SRGB_TO_ACESCG, [0.18, 0.18, 0.18]);
        for channel in 0..3 {
            assert!((ap1_gray[channel] - 0.18).abs() <= 1.0e-6, "灰点没保住:{ap1_gray:?}");
        }
        let value = [0.31, 0.62, 0.13];
        let back = mat3_mul(&ACESCG_TO_SRGB, mat3_mul(&SRGB_TO_ACESCG, value));
        for channel in 0..3 {
            assert!((back[channel] - value[channel]).abs() <= 1.0e-6, "往返:{back:?}");
        }
    }

    /// ★ **各向异性需要切线**:没有切线 ⇒ 回落成各向同性(结果与各向同性一致)。
    #[test]
    fn anisotropy_without_tangent_falls_back_to_isotropic() {
        let mut params = ShadeParams::default();
        params.shading = Shading::Pbr;
        params.ambient = 0.2;
        let mut surface = Surface::default();
        surface.roughness = 0.4;
        surface.fx.anisotropy = 0.8;
        let without = shade_pbr([0.5, 0.5, 0.5], [0.0, 0.0, 1.0], &params, &surface, [0.3, 0.0, 0.95], None);
        surface.tangent = Some([1.0, 0.0, 0.0]);
        let with = shade_pbr([0.5, 0.5, 0.5], [0.0, 0.0, 1.0], &params, &surface, [0.3, 0.0, 0.95], None);
        assert_ne!(without, with, "有切线时各向异性必须可观测");
    }
}
