//! **C′ 自研光栅化器 · 第一档(单色 + z 缓冲)** —— 由空间定义生成的三维示意装配的像素帧。
//!
//! ## 做什么
//!
//! 读**空间定义**(JSON)+ **视觉映射表**(JSON)+ **变体覆盖**(JSON)⇒ 解析出一组装配件
//! (几何口径**照 `visual_model.rs` 的 `resolve_parts()`**)⇒ 用**相机内参**(从空间定义的
//! `camera` 成员读)投影到像素画布 ⇒ **三角形扫描填充 + z 缓冲** ⇒ 每件按 role 取色**单色**填充
//! ⇒ 输出**帧体**(RGB8)+ **像素↔件掩码**(u16 件序号)+ **manifest.json**(帧清单与出处)。
//!
//! ## 不做什么(**不做就是不做,写在这里**)
//!
//! - **不做着色**:没有 Lambert / Blinn-Phong / PBR / 纹理 / 阴影 / 景深 / 抗锯齿 ——
//!   那些是**后面的旋钮**(见 `docs/design/c-prime-rasterizer-feasibility.md` §3),不在本轮范围。
//! - **不读也不写状态**:本二进制**只读空间定义与映射表**;产物里**没有**状态分片、**没有**判定记录
//!   (观测不改状态,SP-42)。
//! - **不碰真源**:不给成员补字段、不加系统概念;相机**外参**由**外部参数**给(见下)。
//! - **不做并行**:单线程(逐帧全局计算 ⇒ 并行度 = 1,写进出处)。
//! - **视觉细节层**(`details` 段):装配件本体是盒(粗),可以在**渲染时**给它挂子几何
//!   (喷嘴 / 鳍片 / 螺栓 / 镜头环……)⇒ **只影响观测**:不进空间定义、不被物理函数读到、
//!   换细节不改判定记录;**细节像素归属宿主件**(掩码序号不变 ⇒ SP-44 的反查不被破坏)。
//!
//! ## 依赖哪些外部文件
//!
//! | 文件 | 默认值 | 用途 |
//! |---|---|---|
//! | 空间定义 | `apps/laser-engraver/space/le-engraver.json` | 成员几何属性 + 相机内参 |
//! | 视觉映射表 | `apps/laser-engraver/catalog/visual-map.json` | 成员 ↔ 装配件 · 颜色 · role |
//! | 变体文件 | 无(可选,`--variant`) | 装载期属性覆盖(框架口径键)+ 映射表 `variants` 段的装配件级覆盖 |
//!
//! ## 相机:内参从定义读,外参从外部给
//!
//! - **内参**:全部从空间定义的 `camera` 成员读(`resolution_x_px` / `resolution_y_px` /
//!   `pixel_size_um` / `lens_focal_len`)⇒ **渲染器不私藏相机参数**(SP-43)。
//! - **分辨率**:缺省时用 `camera` 成员的 `resolution_x_px` / `resolution_y_px`;
//!   显式给了 `--resolution` / `--resolution-alternate` 时**只改观测**(不改物理、不改定义),
//!   并在 `provenance.resolution_override` 里记一笔(见 §输出契约)。
//! - **外参**:成员位姿**只有 position、没有朝向** ⇒ **朝向与目标点由命令行给**
//!   (`--eye` / `--target` / `--up`);不给时用**确定性自动取景**(见 `resolve_extrinsic`),
//!   取景结果**原样写进 manifest 的 `camera.extrinsic`**。
//!
//! ## 确定性(逐字节可复现)
//!
//! - **单线程**;遍历顺序按 `part_id` **稳定排序**。
//! - 投影用 f64;**像素内判定全用整数**:屏幕坐标放大 `SUBPIXEL` 倍后取整,深度量化成整数;
//!   深度比较用整数 ⇒ **等深时先写者胜**(遍历顺序固定 ⇒ 唯一结果)。
//! - **时间戳不用墙钟**(默认 0.0)⇒ 同一输入 ⇒ manifest 与帧体**逐字节相同**。
//!
//! ## 输出契约(帧清单 + 帧体 + 掩码)
//!
//! ```text
//! <out>/
//!   manifest.json          # 帧清单 + 出处
//!   raw/frame_%05d.rgb     # 帧体:行优先,每像素 3 字节(RGB8),W×H
//!   raw/frame_%05d.mask    # 掩码:每像素 u16 = 装配件序号(0 = 背景),W×H
//! ```
//!
//! ## 用法
//!
//! ```text
//! cprime_raster [--space <空间定义.json>] [--map <visual-map.json>] [--out <输出目录>]
//!               [--variant <变体.json>] [--space-id <id>]
//!               [--eye x,y,z] [--target x,y,z] [--up x,y,z]
//!               [--frames <N>] [--step <起始步号>] [--timestamp <起始时间戳>] [--dt <步长>]
//! ```
//!
//! 退出码:`0` 成功 · `1` 输入/映射表有问题(未产出)· `2` 用法错或文件读不到。

use std::path::{Path, PathBuf};

use simspace_kernel::json::{self, Json};
use simspace_kernel::jobj;

// ★ 观测侧的真实度旋钮(Lambert 漫反射 · 2×2 SSAA)—— **纯函数模块**
//   (零 IO · 零状态 · 零第三方依赖)。它只写**像素颜色**与**掩码**,
//   **不碰状态 / 判定记录 / 时间步** ⇒ 只改观测,不改任何物理结论(SP-54)。
//   旋钮组合进帧的出处(可查)⇒ 见下面 `provenance` 的旋钮段。
pub use crate::shade as cprime_shade;
use cprime_shade::{MaskRule, ShadeParams, Shading};

// ★ 渲染光源与阴影(SP-56:渲染光源是**视觉层的观测声明**,写进视觉映射表的光源段,
//   **不进空间定义**)—— 纯函数模块(零 IO · 零状态)。
//   阴影 = **第二遍几何**(从光视角渲深度图)⇒ 帧内并行度仍是 1。
//   ★ 阴影**只改颜色**:深度缓冲与掩码一字不动 ⇒ 画面上的暗**不是**「那个件被遮住了」。
pub use crate::light as cprime_light;
pub use crate::gi as cprime_gi;
/// ★ **G7:自适应采样**(按逐像素方差分配样本预算)。
pub use crate::adaptive as cprime_adaptive;
/// ★ **G7:降噪器**(自研联合双边滤波 · 零第三方依赖)。
pub use crate::denoise as cprime_denoise;
/// ★ **G5:线性 HDR 帧体**(EXR 写读)。
pub use crate::hdr as cprime_hdr;
/// ★ **帧内并行的小工具**(G1):分片 / 行带 / 线程数。
pub use crate::parallel as cprime_parallel;
/// ★ **G6:相机与镜头效果**(薄透镜景深 + 线性域光晕)。
pub use crate::camera_fx as cprime_camera_fx;
/// ★ **多弹射路径追踪**(G2):MIS 加权 · 命中面真实采样 · 发光体。
pub use crate::pt as cprime_pt;
use cprime_light::{Light, LightDepthMap, Tri};

// ★ 材质 DSL 的核心逻辑(校验 · lint · 断言 · 编译)—— 与 `material_dsl` CLI **共用一份**。
//   ★ 程序化纹理模块**只存在一份**:它挂在 core 下面 ⇒ 断言采样与渲染采样**必然同口径**
//     (两份实现会漂移 ⇒ 断言会骗人)。
pub use crate::material as material_dsl_core;
use material_dsl_core::tex::{Material, Texture};

/// ★ 本后端属于哪条轨:`evidence`(进结论链)/ `display`(只给人看)。
const RENDERER_TRACK: &str = "evidence";
/// ★ 本后端**声明**逐字节可复现 ⇒ 会被机检验证(两遍渲染必须相同)。
/// ★ **确定性声明**(1.1 起是**枚举**):
///   · `byte-reproducible` —— 同样输入 ⇒ **逐字节相同**(1.0 的 `true` 读作这个);
///   · `statistical`       —— 同样输入 ⇒ 统计量相同,像素可能有微小差异(有采样/降噪);
///   · `free`              —— 不作保证(1.0 的 `false` 读作这个)。
/// ★ **G1**:`statistical` 模式 = **多线程执行**(帧内按行带分片)+ 如实声明"统计量相同"。
const RENDERER_DETERMINISTIC: &str = "byte-reproducible";
/// 声明的可复现**范围**(写清楚"什么被保证了",免得被过度解读)。
const RENDERER_DETERMINISTIC_CLAIM: &str =
    "同样的空间定义 + 视觉映射表 + 交接面 + 旋钮 ⇒ 逐字节相同(无时间、无随机、无并发顺序依赖)";

/// ★ **能力声明**(1.1 新增):这个后端**支持什么**。
///   ⇒ 消费方可以按能力选后端;验收脚本会**实测**其中有可观察效果的几条
///   (声明 shadows ⇒ 开/关阴影画面必须不同)⇒ 声明不是自我介绍。
const RENDERER_CAPABILITIES: &str = r#"{
  "shading": ["flat", "lambert", "pbr"],
  "color_management": ["none", "srgb"],
  "brdf_energy": ["legacy", "split"],
  "aa": ["none", "ssaa2"],
  "tone_mapping": ["none", "reinhard", "aces"],
  "shadows": true,
  "ssao": true,
  "detail_maps": true,
  "geometry": ["box", "prism", "cylinder", "mesh"],
  "asset_formats": ["simspace-mesh/1.0", "simspace-tex/1.0", "simspace-env/1.0", "radiance-hdr", "gltf-2.0"],
  "gi": false,
  "displacement": false,
  "post": []
}"#;

const RENDERER_NAME: &str = "cprime";
const RENDERER_VERSION: &str = "1.0";
const RENDERER_NOTE: &str = "单线程 · 定点像素判定 · 先写者胜 · 逐字节可复现";
/// ★ **statistical 模式的渲染器注记**(G1):多线程分片,但口径与确定性模式**逐字节相同**。
const RENDERER_NOTE_STATISTICAL: &str =
    "多线程分片 · 定点像素判定 · 先写者胜 · 统计量相同(像素可能微小差异)";
const PARALLELISM_COST: &str = "逐帧全局计算 ⇒ 并行度 = 1";
/// ★ **statistical 模式的并行代价口径**(G1):帧内按行带分片 ⇒ 线程数只影响速度。
const PARALLELISM_COST_STATISTICAL: &str =
    "帧内按行带分片(光栅化/阴影/SSAO/GI)⇒ 并行度 = 线程数;分片不参与归约 ⇒ 线程数不改结果";
/// ★ **statistical 模式的确定性声明**(G1):统计量相同,**不承诺**逐字节。
const RENDERER_STATISTICAL_CLAIM: &str =
    "同样的空间定义 + 视觉映射表 + 交接面 + 旋钮 ⇒ 统计量相同;像素**可能**有微小差异(多线程执行 + 采样)——本实现的分片归约与线程数绑定 ⇒ 实测逐字节相同,但不作承诺";
const OCCLUSION_NOTE: &str =
    "z 缓冲(几何仍是盒近似);被完全遮挡的件该帧不可观测 ⇒ 进未覆盖槽";
/// ★ 帧契约版本 **1.1**(2026-11-23):
///   1.0 的全部字段保留 ⇒ **向后兼容**;新增 `renderer.mode` 与 `renderer.capabilities`,
///   且 `renderer.deterministic` 由**布尔**改为**枚举**(见下)。
const FORMAT: &str = "cprime-frames/1.1";
/// 掩码索引约定(写进出处 ⇒ "可反查"从口头约定变成文件里写着的事)。
const MASK_INDEX_CONVENTION: &str =
    "掩码每像素 u16 = 装配件序号;0 = 背景;序号 = manifest.parts 数组下标 + 1;见 parts[].mask_id";

/// 屏幕坐标的定点放大倍数(像素内判定全整数 ⇒ 逐字节可复现)。
const SUBPIXEL: f64 = 256.0;
/// 深度的定点放大倍数(米 → 整数;比较用整数 ⇒ 等深先写者胜)。
const DEPTH_SCALE: f64 = 1.0e6;
/// 近裁剪面(相机空间 z,米)。
const NEAR_PLANE: f64 = 1.0e-4;

// ===========================================================================
// 一、输入解析(口径照 visual_model.rs)
// ===========================================================================

/// 按 `role` 给的**确定性**默认色(RGB 0–1)—— 缺 `color` 时用这里,不许随机。
const ROLE_COLORS: &[(&str, [f64; 3])] = &[
    ("structure", [0.55, 0.56, 0.58]),
    ("motion", [0.13, 0.42, 0.78]),
    ("sensing", [0.10, 0.70, 0.70]),
    ("target", [0.62, 0.40, 0.20]),
    ("decorative", [0.42, 0.42, 0.44]),
];

/// 形状词汇表(几何形状是外部枚举 —— REQUIREMENTS §14 U9 未决)。
const KNOWN_SHAPES: &[&str] = &["box", "cuboid", "rect", "cylinder", "cyl", "sphere", "ball"];

/// 一个属性(带量纲 + 出处)。
pub struct Attr {
    pub dim: Option<String>,
    pub value: Json,
    pub source: Option<Json>,
}

/// 空间定义里的一个成员。
pub struct Member {
    pub id: String,
    pub position: [f64; 3],
    pub attrs: Vec<(String, Attr)>,
}

impl Member {
    fn attr(&self, name: &str) -> Option<&Attr> {
        self.attrs.iter().find(|(key, _)| key == name).map(|(_, v)| v)
    }
}

/// 变体里的一条属性覆盖。
#[derive(Clone)]
struct OverrideItem {
    key: String,
    name: String,
    mode: String,
    target: String,
    value: Json,
}

/// 覆盖落地的情况。
struct Applied {
    item: OverrideItem,
    status: &'static str,
    detail: String,
}

/// 映射表里的一个条目。
pub struct MapEntry {
    pub part_id: String,
    pub member_id: Option<String>,
    pub role: String,
    pub kind: String,
    pub anchor: String,
    pub size: Option<[f64; 3]>,
    pub offset: [f64; 3],
    pub color: Option<[f64; 3]>,
}

/// 映射表 `members` 段的成员级声明。
pub struct MemberDecl {
    pub member_id: String,
    pub own_part: bool,
    pub note: String,
}

/// 映射表 `variants` 段里某个变体对某个件的装配件级覆盖。
struct PartOverride {
    part_id: String,
    size_given: bool,
    size: Option<[f64; 3]>,
    offset_given: bool,
    offset: Option<[f64; 3]>,
    anchor: Option<String>,
}

/// 映射表 `variants` 段的一个变体。
struct VariantSpec {
    id: String,
    parts: Vec<PartOverride>,
}

/// 一个装配件(盒)—— 与 `visual_model.rs` 的 `Part` 同口径。
///
/// ★ 本结构与同文件里的若干解析函数是 **pub**:它们被 `export_pose.rs` 通过
///   `#[path]` 当模块复用(观测侧几何与状态的**唯一一份口径**)⇒
///   交接面生成器与光栅化器**不会各写一份** ⇒ 两者不会漂移。
#[derive(Clone)]
pub struct Part {
    pub part_id: String,
    pub member_id: String,
    pub role: String,
    pub size: [f64; 3],
    pub center: [f64; 3],
    /// 件中心相对成员位姿原点的偏移(anchor 已应用)。
    pub center_offset: [f64; 3],
    pub color: [f64; 3],
    /// 这个件的真实形状(`box` / `cylinder` / `sphere` / 其它)—— 来自成员的 `geom_shape`。
    pub shape: String,
    pub shape_note: Option<String>,
    /// ★ **本帧不画**(交接面声明为病态的件)⇒ 掩码里留它的编号但没有像素
    ///   ⇒ "这个件这一帧不可观测"由既有的未覆盖机制自然接住(不改掩码编号 ⇒ 反查链不破)。
    pub hidden: bool,
    /// ★ **真几何资产**(可选)—— 局部坐标(原点 = 件中心)的三角面。
    ///   有它 ⇒ 渲染用**真几何**;没有 ⇒ 退回盒/棱柱近似。
    ///   ⇒ **真几何与盒近似共用同一条渲染路径**(同一个三角面接口)⇒ 换几何不改管线。
    pub mesh: Option<Vec<[[f64; 3]; 3]>>,
    /// ★ **每个三角面的法线**(与 `mesh` 一一对应)——
    ///   来自资产的**顶点法线**(取三个顶点的平均并归一化)⇒ 圆角处不再"按面"硬切。
    ///   缺省(资产没给法线)⇒ 用面法线(旧行为)。
    pub mesh_normals: Option<Vec<[f64; 3]>>,
    /// ★ **每个三角面的三个顶点法线**(与 `mesh` 一一对应)——
    ///   渲染器按重心坐标**逐像素插值** ⇒ 圆角/曲面真正平滑(而不是每个三角面一个法线)。
    pub mesh_vertex_normals: Option<Vec<[[f64; 3]; 3]>>,
    /// ★ **每个三角面的三个角 UV**(G3;与 `mesh` 一一对应)——
    ///   资产给了 `uvs[]` ⇒ 细节贴图按**插值 UV** 采样(真 UV 映射);
    ///   没有 ⇒ **盒投影回落**(逐字节不变)。
    pub mesh_uvs: Option<Vec<[[f64; 2]; 3]>>,
    /// ★ **LOD 链**(L4-a):资产 `lods[]` 段,粗细递增;缺省 None ⇒ 旧行为(永远用主网格)。
    pub mesh_lods: Option<Vec<LodLevel>>,
}

/// ★ **贴图过滤设置**(G3)—— 各向异性抽样的点数。
///
/// ★ 缺省 = **1**(各向同性)= 旧口径 ⇒ **缺省即不变**。
/// ★ 只对**有 UV 的面**有意义(盒投影没有各向异性可言 —— 诚实的边界,见 §63)。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct TexFilter {
    /// 沿长轴的抽样点数(1 = 各向同性;2…16 = 各向异性)。
    pub aniso_taps: usize,
}

impl TexFilter {
    /// ★ 缺省:各向同性(旧口径)。
    pub const BILINEAR: TexFilter = TexFilter { aniso_taps: 1 };

    /// ★ 各向异性:沿长轴最多抽 `taps` 个点(钳 1…16)。
    pub fn aniso(taps: usize) -> TexFilter {
        TexFilter {
            aniso_taps: taps.clamp(1, 16),
        }
    }
}

/// 几何近似模式(观测侧旋钮 · 缺省 = `Box` ⇒ 旧行为逐字节不变)。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Geometry {    /// **盒近似**(旧行为):`geom_shape=cylinder` 的成员也画成盒子(近似已声明)。
    Box,
    /// **多面体近似**:圆柱 → N 边棱柱;球 → UV 球(法线按面 ⇒ 仍有棱面感)。
    Prism,
}

impl Geometry {
    pub fn parse(text: &str) -> Option<Geometry> {
        match text {
            "box" => Some(Geometry::Box),
            "prism" => Some(Geometry::Prism),
            _ => None,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Geometry::Box => "box",
            Geometry::Prism => "prism",
        }
    }
}

/// 圆柱尺寸的**约定**(真源**没有写明** `geom_size_x` 是直径还是半径 ⇒ 显式给)。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum CylinderSize {
    /// `geom_size_x` = **直径**(缺省)。
    Diameter,
    /// `geom_size_x` = **半径**。
    Radius,
}

impl CylinderSize {
    pub fn parse(text: &str) -> Option<CylinderSize> {
        match text {
            "diameter" => Some(CylinderSize::Diameter),
            "radius" => Some(CylinderSize::Radius),
            _ => None,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            CylinderSize::Diameter => "diameter",
            CylinderSize::Radius => "radius",
        }
    }
}

/// 棱柱近似的边数(圆柱)/ 经纬分段(球)。
const PRISM_SIDES: usize = 24;
const SPHERE_LON: usize = 16;
const SPHERE_LAT: usize = 8;

impl Part {
    /// 盒的 8 个角(下标 0–3 = z0 面,4–7 = z1 面)。
    fn corners(&self) -> [[f64; 3]; 8] {
        let (x, y, z) = (
            self.center[0] - self.size[0] / 2.0,
            self.center[1] - self.size[1] / 2.0,
            self.center[2] - self.size[2] / 2.0,
        );
        let (sx, sy, sz) = (self.size[0], self.size[1], self.size[2]);
        [
            [x, y, z],
            [x + sx, y, z],
            [x + sx, y + sy, z],
            [x, y + sy, z],
            [x, y, z + sz],
            [x + sx, y, z + sz],
            [x + sx, y + sy, z + sz],
            [x, y + sy, z + sz],
        ]
    }

    /// 三角化(按几何模式):盒 = 12 面;圆柱 = N 边棱柱;球 = UV 球。
    ///
    /// ★ 法线由**光栅化器按面**算(不是按顶点)⇒ 棱柱仍有棱面感 —— 这是**已声明的近似**。
    pub fn triangles_with(&self, geometry: Geometry, cylinder_size: CylinderSize) -> Vec<[[f64; 3]; 3]> {
        // ★ **真几何资产优先**(资产里的三角面已经带好位置 ⇒ 直接平移到件中心)。
        if let Some(mesh) = &self.mesh {
            return mesh
                .iter()
                .map(|triangle| {
                    [
                        [
                            triangle[0][0] + self.center[0],
                            triangle[0][1] + self.center[1],
                            triangle[0][2] + self.center[2],
                        ],
                        [
                            triangle[1][0] + self.center[0],
                            triangle[1][1] + self.center[1],
                            triangle[1][2] + self.center[2],
                        ],
                        [
                            triangle[2][0] + self.center[0],
                            triangle[2][1] + self.center[1],
                            triangle[2][2] + self.center[2],
                        ],
                    ]
                })
                .collect();
        }
        match (geometry, self.shape.as_str()) {
            (Geometry::Prism, "cylinder") => self.cylinder_triangles(cylinder_size),
            (Geometry::Prism, "sphere") => self.sphere_triangles(cylinder_size),
            _ => self.triangles(),
        }
    }

    /// 圆柱 → **N 边棱柱**(轴 = z;底/顶盖 + 侧壁)。
    fn cylinder_triangles(&self, cylinder_size: CylinderSize) -> Vec<[[f64; 3]; 3]> {
        let radius = match cylinder_size {
            CylinderSize::Diameter => self.size[0] / 2.0,
            CylinderSize::Radius => self.size[0],
        };
        let half = self.size[2] / 2.0;
        let (cx, cy, cz) = (self.center[0], self.center[1], self.center[2]);
        let mut ring: Vec<[f64; 3]> = Vec::with_capacity(PRISM_SIDES);
        for index in 0..PRISM_SIDES {
            let angle = index as f64 * std::f64::consts::TAU / PRISM_SIDES as f64;
            ring.push([
                cx + radius * angle.cos(),
                cy + radius * angle.sin(),
                cz - half,
            ]);
        }
        let mut out: Vec<[[f64; 3]; 3]> = Vec::with_capacity(PRISM_SIDES * 4 + 2);
        for index in 0..PRISM_SIDES {
            let next = (index + 1) % PRISM_SIDES;
            let a = ring[index];
            let b = ring[next];
            // 侧壁(两个三角形):法线朝外 ⇒ 顶点顺序与盒的"右(x1)"面一致。
            let a_top = [a[0], a[1], cz + half];
            let b_top = [b[0], b[1], cz + half];
            out.push([a, a_top, b_top]);
            out.push([a, b_top, b]);
            // 底盖(法线朝 -z)
            out.push([a, b, [cx, cy, cz - half]]);
            // 顶盖(法线朝 +z)
            out.push([a_top, [cx, cy, cz + half], b_top]);
        }
        out
    }

    /// 球 → **UV 球**(经纬网格)。
    fn sphere_triangles(&self, cylinder_size: CylinderSize) -> Vec<[[f64; 3]; 3]> {
        let radius = match cylinder_size {
            CylinderSize::Diameter => self.size[0] / 2.0,
            CylinderSize::Radius => self.size[0],
        };
        let (cx, cy, cz) = (self.center[0], self.center[1], self.center[2]);
        let mut out: Vec<[[f64; 3]; 3]> = Vec::new();
        let point = |lon: usize, lat: usize| -> [f64; 3] {
            let theta = lon as f64 * std::f64::consts::TAU / SPHERE_LON as f64;
            let phi = lat as f64 * std::f64::consts::PI / SPHERE_LAT as f64;
            [
                cx + radius * phi.sin() * theta.cos(),
                cy + radius * phi.sin() * theta.sin(),
                cz + radius * phi.cos(),
            ]
        };
        for lat in 0..SPHERE_LAT {
            for lon in 0..SPHERE_LON {
                let next_lon = (lon + 1) % SPHERE_LON;
                let a = point(lon, lat);
                let b = point(next_lon, lat);
                let c = point(next_lon, lat + 1);
                let d = point(lon, lat + 1);
                out.push([a, b, c]);
                out.push([a, c, d]);
            }
        }
        out
    }

    /// 三角化:盒 = 12 个三角面(法线朝外)—— 与 `visual_model.rs` 同一套面序。
    fn triangles(&self) -> Vec<[[f64; 3]; 3]> {
        let p = self.corners();
        let faces = [
            [0, 3, 2, 1], // 底
            [4, 5, 6, 7], // 顶
            [0, 1, 5, 4], // 前(y0)
            [1, 2, 6, 5], // 右(x1)
            [2, 3, 7, 6], // 后(y1)
            [3, 0, 4, 7], // 左(x0)
        ];
        let mut out = Vec::with_capacity(12);
        for f in faces {
            let (a, b, c, d) = (p[f[0]], p[f[1]], p[f[2]], p[f[3]]);
            out.push([a, b, c]);
            out.push([a, c, d]);
        }
        out
    }
}

fn number(value: &Json) -> Option<f64> {
    value.as_f64()
}

/// 映射表 `dynamics` 段的一条声明:**哪个状态量驱动哪个件、沿哪个世界轴**。
///
/// ★ 定位方式**不发明新的**:用状态记录里已有的**归属键**
/// (`owner` / `owner_kind` / `target_id` / `name`)定位那个量(SP-53)。
pub struct Dynamics {
    pub part_id: String,
    pub owner: String,
    pub owner_kind: String,
    pub target_id: String,
    pub name: String,
    /// 世界轴:`x` / `y` / `z`。
    pub along: String,
    /// 无量纲比例(默认 1.0)。
    pub scale: f64,
    /// **参考值**:绘制位置对应的状态值(默认 0)。
    /// 平移量 = `(值 − 参考值) × 比例` ⇒ 帧里的件从"绘制位置"出发随状态走。
    pub reference: f64,
    pub note: String,
}

/// 读映射表的 `dynamics` 段(应用侧声明;**不进内核**)。
pub fn collect_dynamics(map: &Json) -> Result<Vec<Dynamics>, String> {
    let mut out = Vec::new();
    let items = match map.get("dynamics") {
        None | Some(Json::Null) => return Ok(out),
        Some(Json::Arr(items)) => items,
        Some(_) => return Err("映射表的 dynamics 段必须是数组".to_string()),
    };
    for item in items {
        let part_id = item
            .get("part_id")
            .and_then(|v| v.as_str())
            .ok_or_else(|| "dynamics 段里有个条目没有 part_id".to_string())?
            .to_string();
        let driver = item
            .get("driver")
            .ok_or_else(|| format!("dynamics 条目 {part_id} 没有 driver"))?;
        let text = |key: &str| -> Result<String, String> {
            driver
                .get(key)
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
                .ok_or_else(|| format!("dynamics 条目 {part_id} 的 driver 缺 {key}"))
        };
        let along = item
            .get("along")
            .and_then(|v| v.as_str())
            .unwrap_or("x")
            .to_string();
        if along != "x" && along != "y" && along != "z" {
            return Err(format!(
                "dynamics 条目 {part_id} 的 along = {along:?}(只能是 x / y / z)"
            ));
        }
        let scale = match item.get("scale") {
            None | Some(Json::Null) => 1.0,
            Some(value) => number(value)
                .ok_or_else(|| format!("dynamics 条目 {part_id} 的 scale 不是数字"))?,
        };
        let reference = match item.get("reference") {
            None | Some(Json::Null) => 0.0,
            Some(value) => number(value)
                .ok_or_else(|| format!("dynamics 条目 {part_id} 的 reference 不是数字"))?,
        };
        let owner = text("owner")?;
        let owner_kind = text("owner_kind")?;
        let target_id = text("target_id")?;
        let name = text("name")?;
        out.push(Dynamics {
            part_id,
            owner,
            owner_kind,
            target_id,
            name,
            along,
            scale,
            reference,
            note: item
                .get("note")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string(),
        });
    }
    Ok(out)
}

/// 一条状态记录(归属键 + 量名 + 值)。
pub type StateRecord = (String, String, String, String, f64);

/// 从一份快照里抽出全部状态记录(归属键 / 量名 / 值)。
pub fn snapshot_records(snapshot: &Json) -> Vec<StateRecord> {
    let mut out = Vec::new();
    let blocks = snapshot
        .get("blocks")
        .and_then(|v| v.as_arr())
        .cloned()
        .unwrap_or_default();
    for block in blocks {
        let items = match block.as_arr() {
            Some(items) => items,
            None => continue,
        };
        for item in items {
            let owner = item.get("owner").and_then(|v| v.as_str()).unwrap_or("");
            let owner_kind = item.get("owner_kind").and_then(|v| v.as_str()).unwrap_or("");
            let target_id = item.get("target_id").and_then(|v| v.as_str()).unwrap_or("");
            let name = item.get("name").and_then(|v| v.as_str()).unwrap_or("");
            let value = item.get("value").and_then(|v| v.as_f64()).unwrap_or(0.0);
            out.push((
                owner.to_string(),
                owner_kind.to_string(),
                target_id.to_string(),
                name.to_string(),
                value,
            ));
        }
    }
    out
}

/// 从一份快照里读 **激光光功率**(成员级:`owner = "head"` · `name = "beam_power"`)。
///
/// ★ 这是**真实状态**里的量(光功率)⇒ 轨迹是"真的雕刻路径",不是凭空画的线。
fn snapshot_beam_power(snapshot: &Json) -> f64 {
    snapshot_records(snapshot)
        .into_iter()
        .find(|record| {
            record.1 == "member" && record.0 == "head" && record.3 == "beam_power"
        })
        .map(|record| record.4)
        .unwrap_or(0.0)
}

/// 激光头在某一步的**世界 XY**(头的件中心)⇒ 轨迹点。
fn head_trail_point(step_parts: &[Part]) -> Option<[f64; 2]> {
    let head = step_parts.iter().find(|part| part.part_id == "laser_head")?;
    Some([head.center[0], head.center[1]])
}

/// 把一段轨迹画进**帧体**(`fb.rgb`)—— ★ **只写 RGB**。
///
/// * `fb.depth` 与 `fb.mask` **一个字节都不动** ⇒ 掩码的反查(SP-44)不受影响;
/// * 只在**已有几何命中**的像素上落笔(`mask != 0`)⇒ 背景不画;
/// * 线宽 3 像素(中心 + 八邻域)· 亮橙红。
fn draw_carve_trail(
    fb: &mut Framebuffer,
    points: &[[f64; 2]],
    z: f64,
    camera: &Camera,
    basis: &Basis,
) {
    if points.len() < 2 {
        return;
    }
    let focal_px = camera.focal_len_m / camera.pixel_size_m;
    let cx = (fb.width as f64 - 1.0) / 2.0;
    let cy = (fb.height as f64 - 1.0) / 2.0;
    let color = [255u8, 96u8, 32u8];
    let project = |point: [f64; 2]| -> Option<(f64, f64)> {
        let world = [point[0], point[1], z];
        let p = basis.to_camera(world);
        if !(p[2].is_finite() && p[2] > 0.0) {
            return None;
        }
        Some((cx + focal_px * p[0] / p[2], cy - focal_px * p[1] / p[2]))
    };
    let plot = |fb: &mut Framebuffer, x: i64, y: i64| {
        for dy in -1i64..=1 {
            for dx in -1i64..=1 {
                let px = x + dx;
                let py = y + dy;
                if px < 0 || py < 0 || px >= fb.width as i64 || py >= fb.height as i64 {
                    continue;
                }
                let index = py as usize * fb.width + px as usize;
                if fb.mask[index] == 0 {
                    continue; // ★ 只在有几何命中的像素上落笔
                }
                let offset = index * 3;
                fb.rgb[offset] = color[0];
                fb.rgb[offset + 1] = color[1];
                fb.rgb[offset + 2] = color[2];
            }
        }
    };
    for window in points.windows(2) {
        let (x0, y0) = match project(window[0]) {
            Some(value) => value,
            None => continue,
        };
        let (x1, y1) = match project(window[1]) {
            Some(value) => value,
            None => continue,
        };
        let steps = ((x1 - x0).abs().max((y1 - y0).abs()).ceil() as i64).max(1);
        for index in 0..=steps {
            let t = index as f64 / steps as f64;
            let x = (x0 + (x1 - x0) * t).round() as i64;
            let y = (y0 + (y1 - y0) * t).round() as i64;
            plot(fb, x, y);
        }
    }
}

/// ★ **G5:雕刻轨迹落到线性域**(HDR 路径)—— 颜色按**色彩管理解码**后写进线性缓冲。
fn draw_carve_trail_linear(
    fb: &mut Framebuffer,
    points: &[[f64; 2]],
    z: f64,
    camera: &Camera,
    basis: &Basis,
    params: &ShadeParams,
) {
    if points.len() < 2 {
        return;
    }
    let focal_px = camera.focal_len_m / camera.pixel_size_m;
    let cx = (fb.width as f64 - 1.0) / 2.0;
    let cy = (fb.height as f64 - 1.0) / 2.0;
    let color = [255u8, 96u8, 32u8];
    // ★ 轨迹色按**色彩管理解码**成线性 ⇒ 与显示路径写出的颜色一致。
    let linear_color = [
        params.color_management.decode(color[0] as f64 / 255.0) * params.exposure,
        params.color_management.decode(color[1] as f64 / 255.0) * params.exposure,
        params.color_management.decode(color[2] as f64 / 255.0) * params.exposure,
    ];
    let project = |point: [f64; 2]| -> Option<(f64, f64)> {
        let world = [point[0], point[1], z];
        let p = basis.to_camera(world);
        if !(p[2].is_finite() && p[2] > 0.0) {
            return None;
        }
        Some((cx + focal_px * p[0] / p[2], cy - focal_px * p[1] / p[2]))
    };
    let lin = match fb.lin.as_mut() {
        Some(lin) => lin,
        None => return,
    };
    let plot = |lin: &mut [[f64; 3]], x: i64, y: i64| {
        for dy in -1i64..=1 {
            for dx in -1i64..=1 {
                let px = x + dx;
                let py = y + dy;
                if px < 0 || py < 0 || px >= fb.width as i64 || py >= fb.height as i64 {
                    continue;
                }
                let index = py as usize * fb.width + px as usize;
                if fb.mask[index] == 0 {
                    continue; // ★ 只在有几何命中的像素上落笔
                }
                lin[index] = linear_color;
            }
        }
    };
    for window in points.windows(2) {
        let (x0, y0) = match project(window[0]) {
            Some(value) => value,
            None => continue,
        };
        let (x1, y1) = match project(window[1]) {
            Some(value) => value,
            None => continue,
        };
        let steps = ((x1 - x0).abs().max((y1 - y0).abs()).ceil() as i64).max(1);
        for index in 0..=steps {
            let t = index as f64 / steps as f64;
            let x = (x0 + (x1 - x0) * t).round() as i64;
            let y = (y0 + (y1 - y0) * t).round() as i64;
            plot(lin, x, y);
        }
    }
}

/// 把设置段里的 `step_requests[].to` 拉到"覆盖本次运行的总时长"。
///
/// ★ **只在不够宽时才改** ⇒ 覆盖范围本来就够的运行(短跑)**定义一个字节都不动**
///   ⇒ 产物(帧体 + 掩码 + manifest)逐字节不变。
/// ★ 只改**覆盖范围**,不改 `max_step`(步长)⇒ 物理推进方式不变。
/// 返回 true = 确实改过。
fn widen_step_requests(definition: &mut Json, steps: i64) -> bool {
    let mut max_step = 0.001_f64;
    if let Some(requests) = definition
        .get("settings")
        .and_then(|settings| settings.get("step_requests"))
        .and_then(|requests| requests.as_arr())
    {
        if let Some(first) = requests.first() {
            if let Some(value) = first.get("max_step").and_then(|v| v.as_f64()) {
                max_step = value;
            }
        }
    }
    let horizon = steps as f64 * max_step * 1.2 + 1.0;
    let mut changed = false;
    if let Some(requests) = definition
        .get("settings")
        .and_then(|settings| settings.get("step_requests"))
        .and_then(|requests| requests.as_arr())
        .cloned()
    {
        let mut updated = requests;
        for request in updated.iter_mut() {
            let current = request.get("to").and_then(|v| v.as_f64()).unwrap_or(0.0);
            if current < horizon {
                request.set("to", Json::from_f64(horizon));
                changed = true;
            }
        }
        if changed {
            if let Some(settings) = definition.get("settings").cloned() {
                let mut settings = settings;
                settings.set("step_requests", Json::Arr(updated));
                definition.set("settings", settings);
            }
        }
    }
    changed
}

/// 按 `dynamics` 声明算出一帧里每个件的**平移量**。
///
/// 返回 (每件平移量, 声明了动力学但这一步没找到驱动记录的件)。
pub fn frame_translations(
    parts: &[Part],
    dynamics: &[Dynamics],
    records: &[StateRecord],
) -> (Vec<[f64; 3]>, Vec<String>) {
    let mut translations = vec![[0.0_f64; 3]; parts.len()];
    let mut missing: Vec<String> = Vec::new();
    for (index, part) in parts.iter().enumerate() {
        // ★ 一个件可以有多条声明(各驱动一个方向)⇒ 平移量相加。
        for entry in dynamics.iter().filter(|d| d.part_id == part.part_id) {
            let found = records.iter().find(|record| {
                record.0 == entry.owner
                    && record.1 == entry.owner_kind
                    && record.2 == entry.target_id
                    && record.3 == entry.name
            });
            let value = match found {
                Some(record) => record.4,
                None => {
                    if !missing.contains(&part.part_id) {
                        missing.push(part.part_id.clone());
                    }
                    continue;
                }
            };
            let axis = match entry.along.as_str() {
                "x" => 0,
                "y" => 1,
                _ => 2,
            };
            translations[index][axis] += (value - entry.reference) * entry.scale;
        }
    }
    (translations, missing)
}

/// 读一个 JSON 文件;缺文件/坏 JSON ⇒ 清楚的错误(不 panic)。
pub fn read_json(path: &Path, what: &str) -> Result<Json, String> {
    let text = match std::fs::read_to_string(path) {
        Ok(text) => text,
        Err(err) => {
            return Err(format!(
                "读不到{what}文件 {}:{err}",
                path.display()
            ))
        }
    };
    json::parse(&text).map_err(|err| format!("{what}文件 {} 不是合法 JSON:{err}", path.display()))
}

/// 跑内核,取**每步一份**的快照(`snapshots` 探针)—— 观测由状态驱动(SP-53)。
///
/// ★ 走的是内核**自己的**注册表(空间定义里的 `impl.id` 指向内核自带的实现);
///   内核逐位可复现 ⇒ 同一份定义跑两次 ⇒ 快照逐字段相同 ⇒ 帧也就逐字节相同。
pub fn run_kernel_snapshots(
    definition: &Json,
    steps: i64,
    judge: Option<&str>,
    dump: Option<&Path>,
) -> Result<(Vec<Json>, Json), String> {
    let mut request = Json::obj();
    request.set("space_id", Json::from_str("le-engraver"));
    request.set("definition", definition.clone());
    request.set("params", Json::obj());
    request.set("steps", Json::from_i64(steps));
    request.set(
        "probes",
        Json::arr(vec![
            Json::from_str("state_records"),
            Json::from_str("snapshots"),
            Json::from_str("state_shards"),
        ]),
    );
    // ★ 可选:带上判定(只用于"把判定记录导出来核对"⇒ SP-54 的纯观测性判据);
    //   判定是只读的 ⇒ 不改状态 ⇒ 帧体不受影响。
    if let Some(criterion) = judge {
        request.set(
            "judge",
            jobj! {
                "criterion" => Json::from_str(criterion),
                "targets" => Json::from_str("all_pairs"),
            },
        );
    }
    // ★ 快照块是**预渲染**的 `Json::Raw` ⇒ 读之前先归一化成树。
    let envelope = json::normalize(&simspace_kernel::envelope::run_request(&request));
    // ★ 诊断模式(`--dump-envelope`):先把信封写出来 —— 判定记录在里面。
    //   (带判定时内核状态可能是 invalid,但**判定记录照样有** ⇒ 照样可比。)
    if let Some(path) = dump {
        if let Err(err) = std::fs::write(path, json::to_string_pretty(&envelope)) {
            return Err(format!("写不了内核信封 {}:{err}", path.display()));
        }
    }
    let status = envelope
        .get("status")
        .and_then(|v| v.as_str())
        .unwrap_or("?")
        .to_string();
    if status != "normal" && dump.is_none() {
        let code = envelope
            .get("error")
            .and_then(|e| e.get("code"))
            .and_then(|c| c.as_str())
            .unwrap_or("?")
            .to_string();
        return Err(format!(
            "内核跑空间定义失败:status={status} error.code={code}"
        ));
    }
    let snapshots = envelope
        .get("probes")
        .and_then(|p| p.get("snapshots"))
        .and_then(|s| s.as_arr())
        .cloned()
        .unwrap_or_default();
    if snapshots.is_empty() {
        return Err("内核没给出任何快照(snapshots 探针为空)".to_string());
    }
    let envelope_for_dump = envelope.clone();
    // 调试:把每步的状态记录打出来(诊断用;不影响产物)。
    if std::env::var("CPREME_DUMP_STATE").is_ok() {
        for snapshot in &snapshots {
            eprintln!(
                "== 快照 step={:?} time={:?}",
                snapshot.get("step").and_then(|v| v.as_i64()),
                snapshot.get("time").and_then(|v| v.as_f64())
            );
            for record in snapshot_records(snapshot) {
                eprintln!(
                    "   owner={} kind={} target={} name={} value={}",
                    record.0, record.1, record.2, record.3, record.4
                );
            }
        }
    }
    Ok((snapshots, envelope_for_dump))
}

/// 把**成员级**的属性覆盖落到空间定义 JSON 上(动态模式要把覆盖带给内核)。
///
/// 只改**属性值** —— 与框架"装载期只改属性值"一致;成对(pair)属性不落(几何用不到),
/// 但会报出来(不静默)。
fn apply_overrides_to_definition(
    definition: &mut Json,
    items: &[OverrideItem],
) -> (usize, Vec<String>) {
    let mut applied = 0usize;
    let mut skipped: Vec<String> = Vec::new();
    let members = match definition {
        Json::Obj(pairs) => match pairs.iter_mut().find(|(key, _)| key == "members") {
            Some((_, Json::Arr(list))) => list,
            _ => {
                skipped.push("空间定义里没有 members 列表".to_string());
                return (0, skipped);
            }
        },
        _ => {
            skipped.push("空间定义不是对象".to_string());
            return (0, skipped);
        }
    };
    for item in items {
        if item.mode != "member" {
            skipped.push(format!(
                "`{}`:成对(pair)属性,动态模式不落(只影响几何与状态读取)",
                item.key
            ));
            continue;
        }
        let mut landed = false;
        for member in members.iter_mut() {
            if member.get("id").and_then(|v| v.as_str()) != Some(item.target.as_str()) {
                continue;
            }
            if let Json::Obj(fields) = member {
                if let Some((_, Json::Obj(attrs))) =
                    fields.iter_mut().find(|(key, _)| key == "attrs")
                {
                    for (name, spec) in attrs.iter_mut() {
                        if name != &item.name {
                            continue;
                        }
                        if let Json::Obj(spec_fields) = spec {
                            match spec_fields.iter_mut().find(|(key, _)| key == "value") {
                                Some((_, value)) => *value = item.value.clone(),
                                None => spec_fields
                                    .push(("value".to_string(), item.value.clone())),
                            }
                        }
                        landed = true;
                        break;
                    }
                }
            }
        }
        if landed {
            applied += 1;
        } else {
            skipped.push(format!(
                "`{}`:成员 {} 没有属性 {} ⇒ 未落地",
                item.key, item.target, item.name
            ));
        }
    }
    (applied, skipped)
}

/// 读视觉映射表的 **`materials` 段**(材质绑定 · 视觉层 · SP-55)。
///
/// ★ 材质绑定**只在映射表里**(与 `color` 同层)⇒ **不进空间定义、不进内核**;
///   材质参数因此**不可能**被任何物理函数读到(E3 / B-1 同族:看起来是金属 ≠ 是金属)。
pub fn collect_materials(map: &Json) -> Result<Vec<Material>, String> {
    let mut out = Vec::new();
    let items = match map.get("materials") {
        None | Some(Json::Null) => return Ok(out),
        Some(Json::Arr(items)) => items,
        Some(_) => return Err("映射表的 materials 段必须是数组".to_string()),
    };
    for item in items {
        let part_id = item
            .get("part_id")
            .and_then(|v| v.as_str())
            .ok_or_else(|| "materials 段里有个条目没有 part_id".to_string())?
            .to_string();
        let texture_text = item
            .get("texture")
            .and_then(|v| v.as_str())
            .unwrap_or("none")
            .to_string();
        let texture = Texture::parse(&texture_text).ok_or_else(|| {
            format!(
                "materials 条目 {part_id} 的 texture = {texture_text:?}(只认识 none / checker / stripe / gradient / rings)"
            )
        })?;
        let mut uv_scale = [1.0_f64; 2];
        if let Some(list) = item.get("uv_scale").and_then(|v| v.as_arr()) {
            for (index, slot) in uv_scale.iter_mut().enumerate() {
                *slot = list.get(index).and_then(number).unwrap_or(1.0);
            }
        }
        let params = item.get("params");
        let color_of = |key: &str| -> Option<[f64; 3]> {
            params
                .and_then(|p| p.get(key))
                .and_then(|v| v.as_arr())
                .map(|list| {
                    [
                        list.get(0).and_then(number).unwrap_or(0.5),
                        list.get(1).and_then(number).unwrap_or(0.5),
                        list.get(2).and_then(number).unwrap_or(0.5),
                    ]
                })
        };
        let source = item.get("source");
        out.push(Material {
            part_id,
            texture,
            uv_scale,
            color_a: Material::to_u8(color_of("color_a").unwrap_or([0.5, 0.5, 0.5])),
            color_b: Material::to_u8(color_of("color_b").unwrap_or([0.25, 0.25, 0.25])),
            source_id: source
                .and_then(|s| s.get("id"))
                .and_then(|v| v.as_str())
                .unwrap_or("procedural")
                .to_string(),
            source_version: source
                .and_then(|s| s.get("version"))
                .and_then(|v| v.as_str())
                .unwrap_or("1.0")
                .to_string(),
            metallic: 0.0,
            residual: None,
            // ★ 基色取哪儿(旧路径也读 ⇒ 两条路径一致 ⇒ 逐字节等价成立)
            color_source: item
                .get("color_source")
                .and_then(|v| v.as_str())
                .unwrap_or("material")
                .to_string(),
            roughness: 0.5,
            note: item
                .get("note")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string(),
            // ★ **旧路径(视觉映射表的 `materials[]`)没有发光声明** ⇒ 缺省不发光(旧行为)。
            emission: None,
            // ★ **G4 的材质族参数**:旧路径没有这些声明 ⇒ 全部关(旧行为逐字节不变)。
            fx: cprime_shade::MaterialFx::default(),
        });
    }
    Ok(out)
}

/// 解析后的"这次怎么上纹理"。
struct Texturing {
    /// 命令行给的纹理种类(`none` / `auto` / 具体的种类)。
    kind: String,
    /// 全局 uv 缩放(乘在绑定表的 `uv_scale` 上)。
    scale: f64,
    /// 只给这个件上纹理(`None` = 按绑定表全部)。
    only: Option<String>,
    /// 真正上了纹理的件。
    applied: Vec<String>,
    /// 每帧每件用哪个材质(`None` = 不上纹理)。
    per_part: Vec<Option<Material>>,
}

impl Texturing {
    /// 按绑定表 + 命令行旋钮,算出每个件用哪个材质。
    fn resolve(
        parts: &[Part],
        bindings: &[Material],
        kind: &str,
        scale: f64,
        only: Option<&str>,
    ) -> Texturing {
        let mut per_part: Vec<Option<Material>> = Vec::with_capacity(parts.len());
        let mut applied: Vec<String> = Vec::new();
        for part in parts {
            let binding = bindings.iter().find(|b| b.part_id == part.part_id);
            let mut material: Option<Material> = None;
            if let Some(binding) = binding {
                let allowed = match only {
                    Some(id) => id == part.part_id,
                    None => true,
                };
                // ★ **细节层独立于结构层**:材质声明了 `residual` ⇒ 即便程序化图案是"无",
                //   也走材质路径(否则细节层没有落脚点)。
                //   ★ 基色仍取**件的基色**(不是材质色)⇒ 与"无细节"的旧路径**逐字节一致**。
                if allowed && (kind != "none" || binding.residual.is_some()) {
                    let texture = if kind == "auto" {
                        binding.texture
                    } else {
                        Texture::parse(kind).unwrap_or(binding.texture)
                    };
                    // ★ 图案是"无"但有细节层 ⇒ 仍然走材质路径(细节要落脚点);
                    //   基色改成**件的基色** ⇒ 没有细节时与旧路径完全一致。
                    if texture.is_active() || binding.residual.is_some() {
                        let mut bound = binding.clone();
                        bound.texture = texture;
                        bound.uv_scale = [
                            binding.uv_scale[0] * scale,
                            binding.uv_scale[1] * scale,
                        ];
                        if bound.color_source == "part" {
                            // ★ **喷漆件**:基色取**装配件的漆色**(不是材质本色)
                            //   ⇒ 裸金属件仍是材质本色 ⇒ 画面里两类表面分得开。
                            let base = Material::to_u8(part.color);
                            bound.color_a = base;
                            bound.color_b = [
                                (base[0] as f64 * 0.6).round() as u8,
                                (base[1] as f64 * 0.6).round() as u8,
                                (base[2] as f64 * 0.6).round() as u8,
                            ];
                        } else if !texture.is_active() {
                            // ★ 图案是"无"(只上细节层)⇒ 基色取**件的基色**
                            //   ⇒ 与"没有细节层"的旧路径**逐字节一致**(细节只是叠加在它上面)。
                            let base = Material::to_u8(part.color);
                            bound.color_a = base;
                            bound.color_b = [
                                (base[0] as f64 * 0.6).round() as u8,
                                (base[1] as f64 * 0.6).round() as u8,
                                (base[2] as f64 * 0.6).round() as u8,
                            ];
                        } else if binding.color_a == [0, 0, 0] && binding.color_b == [0, 0, 0] {
                            // 绑定没给颜色 ⇒ 用件本身的颜色当基色(确定性)。
                            let base = Material::to_u8(part.color);
                            bound.color_a = base;
                            bound.color_b = [
                                (base[0] as f64 * 0.6).round() as u8,
                                (base[1] as f64 * 0.6).round() as u8,
                                (base[2] as f64 * 0.6).round() as u8,
                            ];
                        }
                        applied.push(part.part_id.clone());
                        material = Some(bound);
                    }
                }
            }
            per_part.push(material);
        }
        Texturing {
            kind: kind.to_string(),
            scale,
            only: only.map(|s| s.to_string()),
            applied,
            per_part,
        }
    }

    /// 这次有没有真的上纹理。
    fn is_active(&self) -> bool {
        !self.applied.is_empty()
    }
}

/// 读视觉映射表的 **`materials` 段**(材质绑定 · 视觉层 · SP-55)。
///
/// ★ 材质绑定**只在映射表里**(与 `color` 同层)⇒ **不进空间定义、不进内核**;
///   材质参数因此**不可能**被任何物理函数读到(E3 / B-1 同族:看起来是金属 ≠ 是金属)。
/// 视觉细节的形状种类。
#[derive(Clone, Copy, PartialEq, Eq)]
enum DetailKind {
    /// 长方体。
    Box,
    /// **多边形棱柱近似**(12 边;不是真圆柱面)。
    Cylinder,
}

/// 一条**视觉细节**(视觉映射表 `details` 段)。
///
/// ★ 细节只住在**视觉映射表** ⇒ 不进空间定义、不被任何物理函数读到(与材质/光源同一条规矩)。
/// ★ 细节像素**归属宿主件** ⇒ 掩码里不新增序号(SP-44 的反查不被破坏)。
struct Detail {
    id: String,
    host: String,
    kind: DetailKind,
    /// 盒的尺寸(xyz,米)。
    size: [f64; 3],
    /// 棱柱的半径 / 高度(米)。
    radius: f64,
    height: f64,
    /// 棱柱的轴向("x" / "y" / "z")。
    axis: String,
    /// 相对**宿主件中心**的偏移(米)。
    offset: [f64; 3],
    /// 纯色(RGB 0–1);带纹理时当 `color_a`。
    color: [f64; 3],
    /// 纹理种类(`None` = 纯色)。
    texture: Option<Texture>,
    /// 纹理缩放(同 `materials` 段口径)。
    uv_scale: f64,
    note: String,
}

impl Detail {
    /// 这个细节的材质绑定(带纹理时)—— 复用 `cprime_tex` 的采样口径。
    fn material(&self) -> Option<Material> {
        let texture = self.texture?;
        if !texture.is_active() {
            return None;
        }
        let base = Material::to_u8(self.color);
        Some(Material {
            part_id: self.id.clone(),
            texture,
            uv_scale: [self.uv_scale, self.uv_scale],
            color_a: base,
            color_b: [
                (base[0] as f64 * 0.75).round() as u8,
                (base[1] as f64 * 0.75).round() as u8,
                (base[2] as f64 * 0.75).round() as u8,
            ],
            source_id: "procedural".to_string(),
            source_version: "1.0".to_string(),
            metallic: 0.0,
            residual: None,
            color_source: "material".to_string(),
            roughness: 0.5,
            note: self.note.clone(),
            emission: None,
            // ★ **G4 的材质族参数**:细节件没有这些声明 ⇒ 全部关。
            fx: cprime_shade::MaterialFx::default(),
        })
    }

    /// 纯色(无纹理时)⇒ 0…255。
    fn base_color(&self) -> [u8; 3] {
        Material::to_u8(self.color)
    }
}

/// 读视觉映射表的 **`details` 段**(视觉细节层 · SP-57 口径)。
///
/// ★ 校验全在这里做:**任何不合法 ⇒ 清楚的错误信息**(调用方据此退出码 2)⇒ 不静默忽略。
fn collect_details(map: &Json, parts: &[Part]) -> Result<Vec<Detail>, String> {
    let section = match map.get("details") {
        None | Some(Json::Null) => return Ok(Vec::new()),
        Some(value) => value,
    };
    let items: Vec<Json> = match section {
        Json::Arr(items) => items.clone(),
        Json::Obj(_) => section
            .get("items")
            .and_then(|v| v.as_arr())
            .cloned()
            .unwrap_or_default(),
        _ => return Err("映射表的 details 段必须是对象(含 items 数组)或数组".to_string()),
    };
    let mut out: Vec<Detail> = Vec::with_capacity(items.len());
    let mut seen_ids: Vec<String> = Vec::new();
    for item in &items {
        let id = item
            .get("id")
            .and_then(|v| v.as_str())
            .ok_or_else(|| "details 里有条没有 id".to_string())?
            .to_string();
        if seen_ids.contains(&id) {
            return Err(format!("details 里的 id {id} 重复"));
        }
        seen_ids.push(id.clone());
        let host = item
            .get("host")
            .and_then(|v| v.as_str())
            .ok_or_else(|| format!("细节 {id}:没有 host"))?
            .to_string();
        let host_part = parts
            .iter()
            .find(|part| part.part_id == host)
            .ok_or_else(|| {
                format!("细节 {id}:host {host} 不在 parts 段里(细节必须挂在已存在的装配件上)")
            })?;
        let kind_text = item
            .get("kind")
            .and_then(|v| v.as_str())
            .ok_or_else(|| format!("细节 {id}:没有 kind(box / cylinder)"))?
            .to_string();
        let kind = match kind_text.as_str() {
            "box" => DetailKind::Box,
            "cylinder" => DetailKind::Cylinder,
            other => {
                return Err(format!(
                    "细节 {id}:kind = {other:?}(只认识 box / cylinder)"
                ))
            }
        };
        let mut size = [0.0_f64; 3];
        let mut radius = 0.0_f64;
        let mut height = 0.0_f64;
        let mut axis = "z".to_string();
        match kind {
            DetailKind::Box => {
                let list = item
                    .get("size")
                    .and_then(|v| v.as_arr())
                    .ok_or_else(|| format!("细节 {id}:kind=box 必须给 size(三个正数,米)"))?;
                if list.len() < 3 {
                    return Err(format!("细节 {id}:size 要三个数(xyz,米)"));
                }
                for (index, slot) in size.iter_mut().enumerate() {
                    *slot = list.get(index).and_then(number).unwrap_or(0.0);
                    if *slot <= 0.0 {
                        return Err(format!("细节 {id}:size 的第 {} 个分量必须 > 0", index + 1));
                    }
                }
            }
            DetailKind::Cylinder => {
                radius = item
                    .get("radius")
                    .and_then(number)
                    .ok_or_else(|| format!("细节 {id}:kind=cylinder 必须给 radius(米)"))?;
                height = item
                    .get("height")
                    .and_then(number)
                    .ok_or_else(|| format!("细节 {id}:kind=cylinder 必须给 height(米)"))?;
                if radius <= 0.0 {
                    return Err(format!("细节 {id}:radius = {radius} 必须 > 0"));
                }
                if height <= 0.0 {
                    return Err(format!("细节 {id}:height = {height} 必须 > 0"));
                }
                axis = item
                    .get("axis")
                    .and_then(|v| v.as_str())
                    .unwrap_or("z")
                    .to_string();
                if axis != "x" && axis != "y" && axis != "z" {
                    return Err(format!("细节 {id}:axis = {axis:?}(只认识 x / y / z)"));
                }
            }
        }
        let mut offset = [0.0_f64; 3];
        if let Some(list) = item.get("offset").and_then(|v| v.as_arr()) {
            for (index, slot) in offset.iter_mut().enumerate() {
                *slot = list.get(index).and_then(number).unwrap_or(0.0);
            }
        }
        let color = match item.get("color").and_then(|v| v.as_arr()) {
            Some(list) => {
                let mut rgb = [0.0_f64; 3];
                for (index, slot) in rgb.iter_mut().enumerate() {
                    *slot = list.get(index).and_then(number).unwrap_or(0.5);
                }
                if rgb.iter().any(|v| *v < 0.0 || *v > 1.0) {
                    return Err(format!("细节 {id}:color 的分量必须在 0–1 之间"));
                }
                rgb
            }
            // 没给颜色 ⇒ 用**宿主件的颜色**(确定性)。
            None => host_part.color,
        };
        let texture = match item.get("texture").and_then(|v| v.as_str()) {
            None => None,
            Some(text) => {
                let parsed = Texture::parse(text).ok_or_else(|| {
                    format!("细节 {id}:texture = {text:?} 不认识(只认识 none / checker / stripe / gradient / rings)")
                })?;
                if parsed == Texture::None {
                    None
                } else {
                    Some(parsed)
                }
            }
        };
        let uv_scale = match item.get("uv_scale") {
            None | Some(Json::Null) => 1.0,
            Some(value) => {
                let scale = number(value).ok_or_else(|| format!("细节 {id}:uv_scale 不是数字"))?;
                if scale <= 0.0 {
                    return Err(format!("细节 {id}:uv_scale = {scale} 必须 > 0"));
                }
                scale
            }
        };
        out.push(Detail {
            id,
            host,
            kind,
            size,
            radius,
            height,
            axis,
            offset,
            color,
            texture,
            uv_scale,
            note: item
                .get("note")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string(),
        });
    }
    Ok(out)
}

/// 细节的三角形(世界坐标)—— **位置 = 宿主件中心 + offset** ⇒ 随宿主件一起动。
///
/// * 盒 = 12 个三角面(与件同一套面序);
/// * 棱柱 = 12 边侧壁(每边 2 个三角)+ 上下盖(各 12 个三角)。
fn detail_triangles(detail: &Detail, host_center: [f64; 3]) -> Vec<[[f64; 3]; 3]> {
    let center = [
        host_center[0] + detail.offset[0],
        host_center[1] + detail.offset[1],
        host_center[2] + detail.offset[2],
    ];
    let mut out: Vec<[[f64; 3]; 3]> = Vec::new();
    match detail.kind {
        DetailKind::Box => {
            let (sx, sy, sz) = (detail.size[0], detail.size[1], detail.size[2]);
            let (x, y, z) = (
                center[0] - sx / 2.0,
                center[1] - sy / 2.0,
                center[2] - sz / 2.0,
            );
            let p = [
                [x, y, z],
                [x + sx, y, z],
                [x + sx, y + sy, z],
                [x, y + sy, z],
                [x, y, z + sz],
                [x + sx, y, z + sz],
                [x + sx, y + sy, z + sz],
                [x, y + sy, z + sz],
            ];
            let faces = [
                [0, 3, 2, 1],
                [4, 5, 6, 7],
                [0, 1, 5, 4],
                [1, 2, 6, 5],
                [2, 3, 7, 6],
                [3, 0, 4, 7],
            ];
            for f in faces {
                let (a, b, c, d) = (p[f[0]], p[f[1]], p[f[2]], p[f[3]]);
                out.push([a, b, c]);
                out.push([a, c, d]);
            }
        }
        DetailKind::Cylinder => {
            // ★ 12 边棱柱(不是真圆柱面)⇒ 顶点固定、顺序固定 ⇒ 逐字节可复现。
            const SIDES: usize = 12;
            let r = detail.radius;
            let h = detail.height / 2.0;
            let ring = |index: usize, upper: bool| -> [f64; 3] {
                let angle = (index as f64) * (std::f64::consts::TAU / SIDES as f64);
                let (c, s) = (angle.cos(), angle.sin());
                match detail.axis.as_str() {
                    "x" => [
                        center[0] + if upper { h } else { -h },
                        center[1] + r * c,
                        center[2] + r * s,
                    ],
                    "y" => [
                        center[0] + r * c,
                        center[1] + if upper { h } else { -h },
                        center[2] + r * s,
                    ],
                    _ => [
                        center[0] + r * c,
                        center[1] + r * s,
                        center[2] + if upper { h } else { -h },
                    ],
                }
            };
            for index in 0..SIDES {
                let next = (index + 1) % SIDES;
                let bottom_a = ring(index, false);
                let bottom_b = ring(next, false);
                let top_a = ring(index, true);
                let top_b = ring(next, true);
                // 侧壁(两个三角)。
                out.push([bottom_a, bottom_b, top_b]);
                out.push([bottom_a, top_b, top_a]);
            }
            // 上下盖(各 12 个三角,扇形)。
            for index in 0..SIDES {
                let next = (index + 1) % SIDES;
                out.push([center, ring(next, false), ring(index, false)]);
                out.push([center, ring(index, true), ring(next, true)]);
            }
        }
    }
    out
}

/// 从空间定义里抽出成员表。
/// 读视觉映射表的**光源段**(视觉层的观测声明 —— SP-56)。
///
/// ★ **不在空间定义里** ⇒ 换光源**只改观测** ⇒ 判定结论逐字段相同。
/// ★ 不认的 `kind` ⇒ **明确跳过并提示**(不静默 —— 沉默禁令)。
fn collect_lights(map: &Json) -> Vec<Light> {
    let mut out: Vec<Light> = Vec::new();
    let Some(items) = map.get("lights").and_then(|v| v.as_arr()) else {
        return out;
    };
    for item in items {
        let id = item
            .get("id")
            .and_then(|v| v.as_str())
            .unwrap_or("key")
            .to_string();
        let kind = item.get("kind").and_then(|v| v.as_str()).unwrap_or("directional");
        if kind != "directional" {
            eprintln!("注意:光源 {id} 的 kind={kind} 本轮不认(只做了方向光)⇒ 跳过");
            continue;
        }
        let direction = item
            .get("direction")
            .and_then(|v| v.as_arr())
            .map(|values| {
                let mut out = [0.0f64; 3];
                for (slot, value) in values.iter().take(3).enumerate() {
                    out[slot] = value.as_f64().unwrap_or(0.0);
                }
                out
            })
            .unwrap_or([0.0, -1.0, 0.0]);
        let intensity = item.get("intensity").and_then(|v| v.as_f64()).unwrap_or(1.0);
        let color = item
            .get("color")
            .and_then(|v| v.as_arr())
            .map(|values| {
                let mut out = [1.0f64; 3];
                for (slot, value) in values.iter().take(3).enumerate() {
                    out[slot] = value.as_f64().unwrap_or(1.0);
                }
                out
            })
            .unwrap_or([1.0, 1.0, 1.0]);
        let shadow = item.get("shadow").and_then(|v| v.as_bool()).unwrap_or(false);
        let ortho_scale = item.get("ortho_scale").and_then(|v| v.as_f64()).unwrap_or(1.2);
        let depth_bias = item.get("depth_bias").and_then(|v| v.as_f64()).unwrap_or(0.002);
        let resolution = item
            .get("resolution")
            .and_then(|v| v.as_i64())
            .unwrap_or(512)
            .clamp(16, 4096) as u32;
        let pcf_taps = item
            .get("pcf_taps")
            .and_then(|v| v.as_i64())
            .unwrap_or(1)
            .clamp(1, 8) as u32;
        let pcf_radius = item
            .get("pcf_radius")
            .and_then(|v| v.as_f64())
            .unwrap_or(1.5)
            .max(0.0);
        out.push(Light {
            id,
            direction,
            intensity,
            color,
            shadow,
            ortho_scale,
            depth_bias,
            resolution,
            pcf_taps,
            pcf_radius,
            area_angle_deg: item
                .get("area_angle_deg")
                .and_then(|v| v.as_f64())
                .unwrap_or(0.0)
                .max(0.0),
            weights: cprime_light::ShadowWeights::default(),
            area_samples: item
                .get("area_samples")
                .and_then(|v| v.as_i64())
                .map(|v| v.clamp(1, 8) as u32)
                .unwrap_or(1),
        });
    }
    out
}

pub fn collect_members(space: &Json) -> Result<Vec<Member>, String> {
    let members = space
        .get("members")
        .and_then(|m| m.as_arr())
        .ok_or_else(|| "空间定义里没有 members 列表".to_string())?;
    let mut out = Vec::new();
    for member in members {
        let id = member
            .get("id")
            .and_then(|v| v.as_str())
            .ok_or_else(|| "有个成员没有 id".to_string())?
            .to_string();
        let mut position = [0.0_f64; 3];
        if let Some(list) = member
            .get("pose")
            .and_then(|p| p.get("position"))
            .and_then(|p| p.as_arr())
        {
            for (index, slot) in position.iter_mut().enumerate() {
                *slot = list.get(index).and_then(number).unwrap_or(0.0);
            }
        }
        let mut attrs: Vec<(String, Attr)> = Vec::new();
        if let Some(items) = member.get("attrs").and_then(|a| a.as_obj()) {
            for (name, spec) in items {
                let dim = spec
                    .get("dim")
                    .and_then(|d| d.as_str())
                    .map(|d| d.to_string());
                let value = spec.get("value").cloned().unwrap_or(Json::Null);
                let source = spec.get("source").cloned();
                attrs.push((name.clone(), Attr { dim, value, source }));
            }
        }
        out.push(Member {
            id,
            position,
            attrs,
        });
    }
    Ok(out)
}

/// 映射表里的一个条目(解析口径照 `visual_model.rs`)。
pub fn collect_map_entries(map: &Json) -> Result<Vec<MapEntry>, String> {
    let parts = map
        .get("parts")
        .and_then(|p| p.as_arr())
        .ok_or_else(|| "映射表里没有 parts 列表".to_string())?;
    let mut out = Vec::new();
    for entry in parts {
        let part_id = entry
            .get("part_id")
            .and_then(|v| v.as_str())
            .ok_or_else(|| "映射表里有个条目没有 part_id".to_string())?
            .to_string();
        let member_id = entry
            .get("member_id")
            .and_then(|v| v.as_str())
            .map(|s| s.to_string());
        let role = entry
            .get("role")
            .and_then(|v| v.as_str())
            .unwrap_or("structure")
            .to_string();
        let kind = match entry.get("kind").and_then(|v| v.as_str()) {
            Some(text) => text.to_string(),
            None => {
                if member_id.as_deref() == Some(part_id.as_str()) {
                    "own".to_string()
                } else {
                    "assembly".to_string()
                }
            }
        };
        if kind != "own" && kind != "assembly" {
            return Err(format!(
                "条目 {part_id} 的 kind = {kind:?}(只能是 own / assembly)"
            ));
        }
        let anchor = match entry.get("anchor").and_then(|v| v.as_str()) {
            Some(text) => text.to_string(),
            None => "center".to_string(),
        };
        if anchor != "center" && anchor != "base" {
            return Err(format!(
                "条目 {part_id} 的 anchor = {anchor:?}(只能是 center / base)"
            ));
        }
        let size = match entry.get("size") {
            None | Some(Json::Null) => None,
            Some(Json::Arr(list)) => {
                let mut dims = [0.0_f64; 3];
                for (index, slot) in dims.iter_mut().enumerate() {
                    *slot = list.get(index).and_then(number).ok_or_else(|| {
                        format!("条目 {part_id} 的 size 不是三个数字(单位:米)")
                    })?;
                }
                if dims.iter().any(|v| *v <= 0.0) {
                    return Err(format!("条目 {part_id} 的 size 必须全部 > 0"));
                }
                Some(dims)
            }
            Some(_) => return Err(format!("条目 {part_id} 的 size 必须是数组或 null")),
        };
        let mut offset = [0.0_f64; 3];
        if let Some(list) = entry.get("offset").and_then(|v| v.as_arr()) {
            for (index, slot) in offset.iter_mut().enumerate() {
                *slot = list.get(index).and_then(number).unwrap_or(0.0);
            }
        }
        let color = match entry.get("color") {
            None | Some(Json::Null) => None,
            Some(Json::Arr(list)) => {
                let mut rgb = [0.0_f64; 3];
                for (index, slot) in rgb.iter_mut().enumerate() {
                    *slot = list.get(index).and_then(number).ok_or_else(|| {
                        format!("条目 {part_id} 的 color 不是三个数字(RGB 0–1)")
                    })?;
                }
                if rgb.iter().any(|v| *v < 0.0 || *v > 1.0) {
                    return Err(format!("条目 {part_id} 的 color 分量必须在 0–1 之间"));
                }
                Some(rgb)
            }
            Some(_) => return Err(format!("条目 {part_id} 的 color 必须是数组或 null")),
        };
        out.push(MapEntry {
            part_id,
            member_id,
            role,
            kind,
            anchor,
            size,
            offset,
            color,
        });
    }
    Ok(out)
}

/// 映射表 `members` 段(成员级声明)。
pub fn collect_member_decls(map: &Json) -> Vec<MemberDecl> {
    let mut out = Vec::new();
    if let Some(list) = map.get("members").and_then(|v| v.as_arr()) {
        for item in list {
            let member_id = item
                .get("member_id")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string();
            let own_part = item
                .get("own_part")
                .and_then(|v| v.as_bool())
                .unwrap_or(false);
            out.push(MemberDecl {
                member_id,
                own_part,
                note: item
                    .get("note")
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .to_string(),
            });
        }
    }
    out
}

/// 映射表 `variants` 段(装配件级覆盖)。
fn collect_variants(map: &Json) -> Vec<VariantSpec> {
    let mut out = Vec::new();
    if let Some(items) = map.get("variants").and_then(|v| v.as_obj()) {
        for (id, spec) in items {
            let mut parts = Vec::new();
            if let Some(list) = spec.get("parts").and_then(|p| p.as_obj()) {
                for (part_id, over) in list {
                    let size = match over.get("size") {
                        None | Some(Json::Null) => None,
                        Some(Json::Arr(list)) => {
                            let mut dims = [0.0_f64; 3];
                            for (index, slot) in dims.iter_mut().enumerate() {
                                *slot = list.get(index).and_then(number).unwrap_or(0.0);
                            }
                            Some(dims)
                        }
                        Some(_) => None,
                    };
                    let mut offset = None;
                    if let Some(Json::Arr(list)) = over.get("offset") {
                        let mut dims = [0.0_f64; 3];
                        for (index, slot) in dims.iter_mut().enumerate() {
                            *slot = list.get(index).and_then(number).unwrap_or(0.0);
                        }
                        offset = Some(dims);
                    }
                    let anchor = over
                        .get("anchor")
                        .and_then(|v| v.as_str())
                        .map(|s| s.to_string());
                    parts.push(PartOverride {
                        part_id: part_id.clone(),
                        size_given: over.get("size").is_some(),
                        size,
                        offset_given: over.get("offset").is_some(),
                        offset,
                        anchor,
                    });
                }
            }
            out.push(VariantSpec {
                id: id.clone(),
                parts,
            });
        }
    }
    out
}

/// 解析变体文件(属性覆盖)—— 键的拆法**照抄框架口径**
/// (`kernel-rs/src/loader.rs::parse_override_key`):`:` 取第一个,`@` 取最后一个。
fn parse_variant(path: &Path) -> Result<Vec<OverrideItem>, String> {
    let value = read_json(path, "变体")?;
    let items = value
        .get("overrides")
        .and_then(|v| v.as_obj())
        .or_else(|| value.as_obj())
        .ok_or_else(|| format!("变体文件 {} 不是一个对象", path.display()))?;
    let mut out = Vec::new();
    for (key, item) in items {
        if key.starts_with('_') {
            continue; // 说明性字段(如 `_note`)
        }
        let (spec, target) = key.split_once(':').ok_or_else(|| {
            format!(
                "变体文件 {}:键 {key} 不合法(要写成 <量名>@<归属模式>:<作用对象标识>)",
                path.display()
            )
        })?;
        let (name, mode) = spec.rsplit_once('@').ok_or_else(|| {
            format!(
                "变体文件 {}:键 {key} 不合法(要写成 <量名>@<归属模式>:<作用对象标识>)",
                path.display()
            )
        })?;
        if mode != "member" && mode != "pair" {
            return Err(format!(
                "变体文件 {}:键 {key} 的归属模式只有 member / pair",
                path.display()
            ));
        }
        out.push(OverrideItem {
            key: key.clone(),
            name: name.to_string(),
            mode: mode.to_string(),
            target: target.to_string(),
            value: item.clone(),
        });
    }
    Ok(out)
}

/// 把覆盖落到成员属性上(只改**属性值** —— 与框架"装载期只改属性值"一致)。
fn apply_overrides(members: &mut [Member], items: &[OverrideItem]) -> Vec<Applied> {
    let mut applied = Vec::new();
    for item in items {
        if item.mode != "member" {
            applied.push(Applied {
                item: item.clone(),
                status: "跳过",
                detail: "成对(pair)属性,与几何无关".to_string(),
            });
            continue;
        }
        let member = match members.iter_mut().find(|m| m.id == item.target) {
            Some(member) => member,
            None => {
                applied.push(Applied {
                    item: item.clone(),
                    status: "未落地",
                    detail: format!("没有成员 {}", item.target),
                });
                continue;
            }
        };
        let slot = match member.attrs.iter_mut().find(|(key, _)| key == &item.name) {
            Some(slot) => slot,
            None => {
                applied.push(Applied {
                    item: item.clone(),
                    status: "未落地",
                    detail: format!("成员 {} 没有属性 {}", item.target, item.name),
                });
                continue;
            }
        };
        let old_is_text = matches!(slot.1.value, Json::Str(_));
        let new_is_text = matches!(item.value, Json::Str(_));
        if old_is_text != new_is_text {
            applied.push(Applied {
                item: item.clone(),
                status: "未落地",
                detail: "类型不兼容(框架装载期会拒绝)".to_string(),
            });
            continue;
        }
        let before = json::to_string(&slot.1.value);
        slot.1.value = item.value.clone();
        applied.push(Applied {
            item: item.clone(),
            status: "已应用",
            detail: format!("{} = {before} → {}", item.name, json::to_string(&item.value)),
        });
    }
    applied
}

/// `role` → 默认色(确定性)。
fn role_color(role: &str) -> ([f64; 3], bool) {
    for (name, rgb) in ROLE_COLORS {
        if *name == role {
            return (*rgb, true);
        }
    }
    ([0.42, 0.42, 0.44], false)
}

/// 从成员里取几何尺寸(继承路径):`geom_size_x/y/z`,量纲必须是 "m",值必须 > 0。
fn inherit_size(member: &Member, part_id: &str) -> Result<([f64; 3], String), String> {
    let mut out = [0.0_f64; 3];
    for (index, name) in ["geom_size_x", "geom_size_y", "geom_size_z"].iter().enumerate() {
        let attr = member.attr(name).ok_or_else(|| {
            format!(
                "条目 {part_id}:映射表没给 size,成员 {} 也没有属性 {name}(继承不了)",
                member.id
            )
        })?;
        match attr.dim.as_deref() {
            Some("m") => {}
            Some(other) => {
                return Err(format!(
                    "条目 {part_id}:成员 {} 的 {name} 的 dim 是 {other:?},必须是 \"m\"",
                    member.id
                ))
            }
            None => {
                return Err(format!(
                    "条目 {part_id}:成员 {} 的 {name} 没有量纲(dim),必须是 \"m\"",
                    member.id
                ))
            }
        }
        let value = number(&attr.value).ok_or_else(|| {
            format!("条目 {part_id}:成员 {} 的 {name} 不是数字", member.id)
        })?;
        if value <= 0.0 {
            return Err(format!(
                "条目 {part_id}:成员 {} 的 {name} = {value} <= 0",
                member.id
            ));
        }
        out[index] = value;
    }
    let source = member
        .attr("geom_size_x")
        .and_then(|attr| attr.source.as_ref())
        .map(|source| {
            let id = source.get("id").and_then(|v| v.as_str()).unwrap_or("?");
            let version = source.get("version").and_then(|v| v.as_str()).unwrap_or("?");
            format!("成员 geom_size_*(出处 {id}@{version})")
        })
        .unwrap_or_else(|| "成员 geom_size_*".to_string());
    Ok((out, source))
}

/// 应用 `variants` 段的**装配件级覆盖**。
/// 应用顺序(规格 §2.3.2):**先**装配件级覆盖 → **再**属性覆盖 → **最后**按 anchor 定中心。
fn apply_part_overrides(
    entries: &mut [MapEntry],
    variant_id: &str,
    variants: &[VariantSpec],
) -> (Vec<String>, Vec<String>) {
    let mut notes = Vec::new();
    let mut warnings = Vec::new();
    let spec = match variants.iter().find(|v| v.id == variant_id) {
        Some(spec) => spec,
        None => {
            warnings.push(format!(
                "映射表的 variants 段里没有变体 {variant_id} ⇒ 装配件级未覆盖(只应用了属性覆盖)"
            ));
            return (notes, warnings);
        }
    };
    for over in &spec.parts {
        let entry = match entries.iter_mut().find(|e| e.part_id == over.part_id) {
            Some(entry) => entry,
            None => {
                warnings.push(format!(
                    "变体 {variant_id} 覆盖了不存在的 part_id {} ⇒ 忽略",
                    over.part_id
                ));
                continue;
            }
        };
        if over.size_given {
            entry.size = over.size;
            notes.push(format!(
                "装配件级覆盖 `{}`:size → {:?}",
                over.part_id, over.size
            ));
        } else {
            warnings.push(format!(
                "变体 {variant_id} 的 `{}` 没给 size ⇒ 沿用基准段的尺寸(可见,不许静默)",
                over.part_id
            ));
        }
        if over.offset_given {
            entry.offset = over.offset.unwrap_or([0.0, 0.0, 0.0]);
            notes.push(format!(
                "装配件级覆盖 `{}`:offset → {:?}",
                over.part_id, entry.offset
            ));
        }
        if let Some(anchor) = &over.anchor {
            entry.anchor = anchor.clone();
            notes.push(format!("装配件级覆盖 `{}`:anchor → {anchor}", over.part_id));
        }
    }
    (notes, warnings)
}

/// 把映射表 + 空间定义解析成一组装配件(口径照 `visual_model.rs::resolve_parts`)。
pub fn resolve_parts(
    members: &[Member],
    entries: &[MapEntry],
    decls: &[MemberDecl],
) -> Result<(Vec<Part>, Vec<String>), String> {
    let mut out = Vec::with_capacity(entries.len());
    let mut skipped: Vec<String> = Vec::new();
    for entry in entries {
        let member: Option<&Member> = match entry.member_id.as_deref() {
            Some(id) => Some(
                members
                    .iter()
                    .find(|m| m.id == id)
                    .ok_or_else(|| format!("条目 {}:空间定义里没有成员 {id}", entry.part_id))?,
            ),
            None => {
                if entry.role == "decorative" {
                    None
                } else {
                    return Err(format!(
                        "条目 {}:没有 member_id,且 role 不是 decorative",
                        entry.part_id
                    ));
                }
            }
        };
        let mut skip = false;
        if entry.kind == "own" {
            match member.and_then(|m| decls.iter().find(|d| d.member_id == m.id)) {
                Some(decl) if !decl.own_part => {
                    skip = true;
                    skipped.push(format!(
                        "`{}`(成员 {}):own_part=false ⇒ 不画本体件(避免与装配件几何重叠){}",
                        entry.part_id,
                        decl.member_id,
                        if decl.note.trim().is_empty() {
                            String::new()
                        } else {
                            format!(" · 声明理由:{}", decl.note)
                        }
                    ));
                }
                Some(_) => {}
                None => {
                    skipped.push(format!(
                        "`{}`:成员 {} 没有在 members 段声明 own_part ⇒ 按默认 true 画",
                        entry.part_id,
                        member.map(|m| m.id.as_str()).unwrap_or("?")
                    ));
                }
            }
        }
        if skip {
            continue;
        }
        let size = match entry.size {
            Some(size) => size,
            None => match member {
                Some(member) => inherit_size(member, &entry.part_id)?.0,
                None => {
                    return Err(format!(
                        "条目 {}:role=decorative 且没给 size ⇒ 没有尺寸可画",
                        entry.part_id
                    ))
                }
            },
        };
        let color = match entry.color {
            Some(rgb) => rgb,
            None => {
                let (rgb, _known) = role_color(&entry.role);
                rgb
            }
        };
        let base = member.map(|m| m.position).unwrap_or([0.0, 0.0, 0.0]);
        let center = if entry.anchor == "base" {
            let bottom = base[2] + entry.offset[2];
            [
                base[0] + entry.offset[0],
                base[1] + entry.offset[1],
                bottom + size[2] / 2.0,
            ]
        } else {
            [
                base[0] + entry.offset[0],
                base[1] + entry.offset[1],
                base[2] + entry.offset[2],
            ]
        };
        let center_offset = [
            center[0] - base[0],
            center[1] - base[1],
            center[2] - base[2],
        ];
        // ★ 形状:从成员的 `geom_shape` 读(观测侧只读属性 ⇒ 不进物理)。
        let declared_shape = member
            .and_then(|m| m.attr("geom_shape"))
            .map(|attr| attr.value.as_str().unwrap_or("").to_lowercase())
            .filter(|text| !text.is_empty())
            .unwrap_or_else(|| "box".to_string());
        let shape = match declared_shape.as_str() {
            "box" | "cuboid" | "rect" => "box".to_string(),
            "cylinder" | "cyl" => "cylinder".to_string(),
            "sphere" | "ball" => "sphere".to_string(),
            other => other.to_string(),
        };
        let shape_note = member.and_then(|m| {
            m.attr("geom_shape").and_then(|attr| {
                let shape = attr.value.as_str().unwrap_or("").to_lowercase();
                if shape.is_empty() || shape == "box" || shape == "cuboid" || shape == "rect" {
                    None
                } else if KNOWN_SHAPES.contains(&shape.as_str()) {
                    Some(format!(
                        "成员 {} 的 geom_shape={shape} ⇒ 渲染几何按**多面体近似**(法线按面;近似已声明)",
                        m.id
                    ))
                } else {
                    Some(format!(
                        "成员 {} 的 geom_shape={shape}(不在词汇表里)⇒ 渲染按**盒近似**",
                        m.id
                    ))
                }
            })
        });
        out.push(Part {
            hidden: false,
            mesh: None,
            mesh_normals: None,
            mesh_vertex_normals: None,
            mesh_uvs: None,
            mesh_lods: None,
            shape,
            part_id: entry.part_id.clone(),
            member_id: entry.member_id.clone().unwrap_or_else(|| "(装饰件)".to_string()),
            role: entry.role.clone(),
            size,
            center,
            center_offset,
            color,
            shape_note,
        });
    }
    // ★ 稳定排序:按 part_id ⇒ 遍历顺序与掩码序号都确定。
    out.sort_by(|a, b| a.part_id.cmp(&b.part_id));
    Ok((out, skipped))
}

// ===========================================================================
// ★ **L4-b:平滑法线生成**(Phong 型;几何零改动 ⇒ 剪影/掩码逐字节不变)
// ===========================================================================

/// **平滑法线生成**(L4-b)。
///
/// ★ 为什么不是"细分":渲染器**已有逐像素法线插值**(带顶点法线的资产)⇒ 平面细分对它们
///   是恒等变换;而细分**改变三角剖分** ⇒ 重合面(件与件贴合)的深度插值差 ULP ⇒
///   "先写者胜"翻边 ⇒ 掩码大面积换主(实测 16% 像素)⇒ 破坏"细分不改剪影"的口径。
///   ⇒ 真正起作用的是**平滑法线**:给**没有真法线的件**(程序化 box/prism、资产没给
///   `normals` 的网格——它们的顶点法线退化成了面法线)按焊接顶点的面积加权平均生成
///   顶点法线,**三角面一个都不动** ⇒ 逐像素插值自动把棱边受光变圆润,掩码逐字节不变。
/// ★ 已有真法线的件 ⇒ 跳过(逐像素插值已平滑);`--tessellate` 缺省 1 ⇒ 全部原样。
fn smooth_normals_parts(parts: &mut [Part], geometry: Geometry, cylinder_size: CylinderSize) {
    for part in parts.iter_mut() {
        // 基三角面:有网格用网格(**件中心相对坐标**);没有 ⇒ 程序化几何转成相对坐标。
        let base: Vec<[[f64; 3]; 3]> = match &part.mesh {
            Some(mesh) => mesh.clone(),
            None => part
                .triangles_with(geometry, cylinder_size)
                .iter()
                .map(|t| {
                    [
                        [t[0][0] - part.center[0], t[0][1] - part.center[1], t[0][2] - part.center[2]],
                        [t[1][0] - part.center[0], t[1][1] - part.center[1], t[1][2] - part.center[2]],
                        [t[2][0] - part.center[0], t[2][1] - part.center[1], t[2][2] - part.center[2]],
                    ]
                })
                .collect(),
        };
        if base.is_empty() {
            continue;
        }
        // ★ 已平滑 ⇒ 跳过。判据:**任一三角面的任一顶点法线 ≠ 面法线**(超过 1e-9)
        //   ⇒ 资产给了真法线 ⇒ 逐像素插值已平滑;全部贴合面法线 ⇒ 资产没给法线
        //   (回退成了面法线)⇒ 这正是要平滑的对象。
        let mut all_flat = true;
        if let Some(list) = &part.mesh_vertex_normals {
            if list.len() == base.len() {
                for (stored, triangle) in list.iter().zip(base.iter()) {
                    let face = face_normal(*triangle);
                    for corner in stored {
                        if (corner[0] - face[0]).abs() > 1.0e-9
                            || (corner[1] - face[1]).abs() > 1.0e-9
                            || (corner[2] - face[2]).abs() > 1.0e-9
                        {
                            all_flat = false;
                        }
                    }
                }
            } else {
                all_flat = false;
            }
        }
        if !all_flat {
            continue; // 已有真法线 ⇒ 逐像素插值已平滑
        }
        // 1) 焊接唯一顶点(按位相等 ⇒ 同一网格的共享顶点必然精确相等)⇒ 面法线累加。
        let mut weld: std::collections::HashMap<[u64; 3], usize> =
            std::collections::HashMap::new();
        let mut smooth: Vec<[f64; 3]> = Vec::new();
        for triangle in &base {
            let face = face_normal(*triangle);
            for vertex in triangle {
                let key = [vertex[0].to_bits(), vertex[1].to_bits(), vertex[2].to_bits()];
                let slot = *weld.entry(key).or_insert_with(|| {
                    smooth.push([0.0, 0.0, 0.0]);
                    smooth.len() - 1
                });
                smooth[slot][0] += face[0];
                smooth[slot][1] += face[1];
                smooth[slot][2] += face[2];
            }
        }
        for normal in smooth.iter_mut() {
            let length =
                (normal[0] * normal[0] + normal[1] * normal[1] + normal[2] * normal[2]).sqrt();
            if length > 1.0e-12 {
                *normal = [normal[0] / length, normal[1] / length, normal[2] / length];
            }
        }
        // 2) 每个原始三角面的三顶点法线 = 焊接平滑法线(退化 ⇒ 面法线)。
        let mut out_normals: Vec<[[f64; 3]; 3]> = Vec::with_capacity(base.len());
        let mut slot_of = |vertex: &[f64; 3]| -> usize {
            weld[&[vertex[0].to_bits(), vertex[1].to_bits(), vertex[2].to_bits()]]
        };
        for triangle in &base {
            let face = face_normal(*triangle);
            let mut three = [face, face, face];
            for (corner, vertex) in three.iter_mut().zip(triangle.iter()) {
                let slot = slot_of(vertex);
                let length = (smooth[slot][0] * smooth[slot][0]
                    + smooth[slot][1] * smooth[slot][1]
                    + smooth[slot][2] * smooth[slot][2])
                    .sqrt();
                if length > 1.0e-12 {
                    *corner = [
                        smooth[slot][0] / length,
                        smooth[slot][1] / length,
                        smooth[slot][2] / length,
                    ];
                }
            }
            out_normals.push(three);
        }
        // 3) 只写法线 ⇒ **三角面一个都不动** ⇒ 深度/掩码逐字节不变。
        //    程序化件顺手转成网格路径(同一三角面集合 ⇒ 画面一致,只是数据形态变了)。
        if part.mesh.is_none() {
            part.mesh = Some(base.clone());
        }
        part.mesh_vertex_normals = Some(out_normals.clone());
        // ★ **面法线也要换**:着色发生在光栅化**之前**(按面算)⇒ 面的法线取
        //   **三角平滑法线的平均**(= 该面朝向的平滑版)⇒ 棱边受光变圆润真正进入画面。
        let mut face_normals: Vec<[f64; 3]> = Vec::with_capacity(base.len());
        for (triangle, corners) in base.iter().zip(out_normals.iter()) {
            let mut sum = [0.0_f64; 3];
            for corner in corners {
                sum[0] += corner[0];
                sum[1] += corner[1];
                sum[2] += corner[2];
            }
            let _ = triangle;
            let length = (sum[0] * sum[0] + sum[1] * sum[1] + sum[2] * sum[2]).sqrt();
            face_normals.push(if length > 1.0e-12 {
                [sum[0] / length, sum[1] / length, sum[2] / length]
            } else {
                face_normal(*triangle)
            });
        }
        part.mesh_normals = Some(face_normals);
        part.shape_note = Some(format!(
            "平滑法线(焊接顶点面积加权平均;{} 个三角面不动 ⇒ 剪影/掩码不变)",
            base.len()
        ));
    }
}

// ===========================================================================
// ★ **L4-c:位移**(顶点沿平滑法线 × 高度图;全档唯一允许掩码变化的档)
// ===========================================================================

/// **位移**(L4-c)。
///
/// ★ 模型:有网格且有细节贴图绑定的件 ⇒ 每个焊接顶点沿**平滑法线**偏移
///   `amount × (高度 − 0.5)`,高度 = 细节贴图 albedo 亮度(盒投影采样;**代理高度图**,
///   诚实记录:不是专用 height 通道)。没有网格/贴图/残层的件 ⇒ 原样。
/// ★ 位移后**重算法线**(面法线 + 焊接顶点法线)⇒ 受光跟随新几何。
/// ★ 掩码口径:**允许变化**——位移幅值超过像素投影尺寸的件剪影会变;这是 L4 里
///   唯一允许掩码变化的档,出处里写明(amount 与来源资产 id)。判定链不经过掩码形状。
#[allow(clippy::too_many_arguments)]
fn apply_displacement(
    parts: &mut [Part],
    materials: &[Option<Material>],
    detail_textures: &std::collections::BTreeMap<String, material_dsl_core::tex::DetailTexture>,
    amount: f64,
) {
    if amount <= 0.0 {
        return;
    }
    for (index, part) in parts.iter_mut().enumerate() {
        let mesh = match &part.mesh {
            Some(mesh) if !mesh.is_empty() => mesh.clone(),
            _ => continue,
        };
        // 残层 ⇒ 细节贴图与 uv 缩放;没有 ⇒ 该件不位移。
        let residual = materials
            .get(index)
            .and_then(|material| material.as_ref())
            .and_then(|material| material.residual.clone());
        let texture = detail_textures.get(&part.part_id);
        let (residual, texture) = match (residual, texture) {
            (Some(residual), Some(texture)) => (residual, texture),
            _ => continue,
        };
        let uv_scale = [residual.scale, residual.scale];
        // 1) 焊接唯一顶点 ⇒ 平滑法线(位移方向)。
        let mut weld: std::collections::HashMap<[u64; 3], usize> =
            std::collections::HashMap::new();
        let mut welded: Vec<[f64; 3]> = Vec::with_capacity(mesh.len() * 3);
        let mut smooth: Vec<[f64; 3]> = Vec::with_capacity(mesh.len() * 3);
        // ★ **每个焊接顶点的 UV**(G3):资产给了 `uvs[]` ⇒ 用**真 UV** 取高度
        //   (接缝处的顶点取**各角 UV 的平均** —— 近似,已记进诚实边界)。
        let mut welded_uv: Vec<[f64; 2]> = Vec::with_capacity(mesh.len() * 3);
        let mut uv_weight: Vec<usize> = Vec::with_capacity(mesh.len() * 3);
        let corner_uvs = part.mesh_uvs.as_ref();
        for (tri_index, triangle) in mesh.iter().enumerate() {
            let face = face_normal(*triangle);
            let triple_uv = corner_uvs
                .and_then(|list| list.get(tri_index))
                .copied();
            for (corner, vertex) in triangle.iter().enumerate() {
                let key = [vertex[0].to_bits(), vertex[1].to_bits(), vertex[2].to_bits()];
                let slot = *weld.entry(key).or_insert_with(|| {
                    welded.push(*vertex);
                    smooth.push([0.0, 0.0, 0.0]);
                    welded_uv.push([0.0, 0.0]);
                    uv_weight.push(0);
                    smooth.len() - 1
                });
                smooth[slot][0] += face[0];
                smooth[slot][1] += face[1];
                smooth[slot][2] += face[2];
                if let Some(triple) = triple_uv {
                    welded_uv[slot][0] += triple[corner][0];
                    welded_uv[slot][1] += triple[corner][1];
                    uv_weight[slot] += 1;
                }
            }
        }
        for normal in smooth.iter_mut() {
            let length =
                (normal[0] * normal[0] + normal[1] * normal[1] + normal[2] * normal[2]).sqrt();
            if length > 1.0e-12 {
                *normal = [normal[0] / length, normal[1] / length, normal[2] / length];
            }
        }
        for (slot, uv) in welded_uv.iter_mut().enumerate() {
            if uv_weight[slot] > 0 {
                let count = uv_weight[slot] as f64;
                uv[0] /= count;
                uv[1] /= count;
            }
        }
        // 2) 每个焊接顶点:取高度 ⇒ 沿平滑法线偏移。
        //   ★ **G3:高度源** = 贴图的 **height 通道**(专用高度图);
        //     没有 height 通道 ⇒ **回落成旧的"albedo 亮度代理"**(老贴图逐字节不变)。
        //   ★ **UV 源**:资产给了 UV ⇒ 用**真 UV**;没有 ⇒ 盒投影(旧口径)。
        let use_height_channel = texture.has_height();
        let center = part.center;
        for (slot, vertex) in welded.iter_mut().enumerate() {
            let world = [vertex[0] + center[0], vertex[1] + center[1], vertex[2] + center[2]];
            let uv = match corner_uvs {
                Some(_) => welded_uv[slot],
                None => material_dsl_core::tex::box_uv(world, smooth[slot], uv_scale),
            };
            let height = if use_height_channel {
                // ★ **真高度图**(专用通道;128 = 中性 = 零位移)。
                texture.sample_level_height(uv[0], uv[1], 0).unwrap_or(0.5)
            } else {
                // ★ 旧路径:albedo 亮度代理(诚实标注:不是专用高度图)。
                let albedo = texture.sample_level(uv[0], uv[1], 0);
                (albedo[0] + albedo[1] + albedo[2]) / (3.0 * 255.0)
            };
            let offset = amount * (height - 0.5);
            *vertex = [
                vertex[0] + smooth[slot][0] * offset,
                vertex[1] + smooth[slot][1] * offset,
                vertex[2] + smooth[slot][2] * offset,
            ];
        }
        // 3) 三角面重写(索引跟随焊接表)⇒ 重算面法线与顶点法线。
        let slot_of = |vertex: &[f64; 3]| -> usize {
            weld[&[vertex[0].to_bits(), vertex[1].to_bits(), vertex[2].to_bits()]]
        };
        let mut new_mesh: Vec<[[f64; 3]; 3]> = Vec::with_capacity(mesh.len());
        let mut new_face_normals: Vec<[f64; 3]> = Vec::with_capacity(mesh.len());
        for triangle in &mesh {
            let slots = [
                slot_of(&triangle[0]),
                slot_of(&triangle[1]),
                slot_of(&triangle[2]),
            ];
            let displaced = [
                welded[slots[0]],
                welded[slots[1]],
                welded[slots[2]],
            ];
            new_face_normals.push(face_normal(displaced));
            new_mesh.push(displaced);
        }
        let mut new_vertex_normals: Vec<[[f64; 3]; 3]> = Vec::with_capacity(mesh.len());
        for triangle in &new_mesh {
            let face = face_normal(*triangle);
            let mut three = [face, face, face];
            for (corner, vertex) in three.iter_mut().zip(triangle.iter()) {
                let key = [vertex[0].to_bits(), vertex[1].to_bits(), vertex[2].to_bits()];
                if let Some(slot) = weld.get(&key) {
                    let length = (smooth[*slot][0] * smooth[*slot][0]
                        + smooth[*slot][1] * smooth[*slot][1]
                        + smooth[*slot][2] * smooth[*slot][2])
                        .sqrt();
                    if length > 1.0e-12 {
                        *corner = [
                            smooth[*slot][0] / length,
                            smooth[*slot][1] / length,
                            smooth[*slot][2] / length,
                        ];
                    }
                }
            }
            new_vertex_normals.push(three);
        }
        part.mesh = Some(new_mesh);
        part.mesh_normals = Some(new_face_normals);
        part.mesh_vertex_normals = Some(new_vertex_normals);
        part.mesh_lods = None;
        part.shape_note = Some(format!(
            "位移 {amount:.4} m(高度 = {} · 法线重算;剪影允许变 —— L4-c 口径)",
            if use_height_channel {
                format!("细节贴图专用 height 通道({})", residual.source)
            } else {
                format!("细节贴图**亮度代理**(没有 height 通道 · {})", residual.source)
            }
        ));
    }
}

// ===========================================================================
// 一·八、真几何资产(`simspace-mesh/1.0`)
// ===========================================================================

/// 读一个**真几何资产**文件 ⇒ 局部坐标的三角面。
///
/// ★ 资产是**数据**(顶点/三角面),渲染器只负责**消费** ⇒ 将来 CAD 产出同样的格式即可接入。
/// ★ 坐标:件局部坐标(原点 = 件中心),渲染时平移到件中心。
/// ★ 契约破坏 ⇒ 明确报错(不猜、不补)。
/// **一个 LOD 级**的网格数据(与主网格同构;法线可缺 ⇒ 用面法线)。
#[derive(Clone, Debug)]
pub struct LodLevel {
    pub triangles: Vec<[[f64; 3]; 3]>,
    pub normals: Vec<[f64; 3]>,
    pub vertex_normals: Vec<[[f64; 3]; 3]>,
    /// ★ **每个三角面的三个角 UV**(G3;与 `triangles` 一一对应;没有 ⇒ None)。
    pub uvs: Option<Vec<[[f64; 2]; 3]>>,
}

/// ★ **一份几何资产读出来的全部内容**(G3:多了 UV)。
#[derive(Clone, Debug)]
pub struct MeshAsset {
    /// 资产 id(如 `asset://mesh/bed`)。
    pub id: String,
    /// 三角面(件局部坐标)。
    pub triangles: Vec<[[f64; 3]; 3]>,
    /// 每三角面的法线。
    pub normals: Vec<[f64; 3]>,
    /// 每三角面的三顶点法线。
    pub vertex_normals: Vec<[[f64; 3]; 3]>,
    /// ★ 每三角面的三个角 UV(G3;没有 ⇒ None ⇒ 盒投影回落)。
    pub uvs: Option<Vec<[[f64; 2]; 3]>>,
    /// LOD 级列表(粗细递增)。
    pub lods: Vec<LodLevel>,
}

/// 解析一个"网格块"(顶层或 `lods[]` 成员):vertices + triangles + normals(可选)
/// ⇒ (三角面, 面法线, 顶点法线)。索引越界 ⇒ 明确报错。
fn parse_mesh_block(
    value: &Json,
    path: &Path,
    label: &str,
) -> Result<(Vec<[[f64; 3]; 3]>, Vec<[f64; 3]>, Vec<[[f64; 3]; 3]>), String> {
    parse_mesh_block_uv(value, path, label).map(|(triangles, normals, vertex_normals, _)| {
        (triangles, normals, vertex_normals)
    })
}

/// ★ **解析一个网格块**(G3):多读一段 **UV**。
///
/// ★ UV 的格式(可选段;**没有 ⇒ 返回 None ⇒ 盒投影回落,逐字节不变**):
/// ```jsonc
/// "uvs":        [[0.0, 0.0], [1.0, 0.0], ...],   // 顶点 UV(长度 = 顶点数)
/// "triangle_uvs": [[0, 1, 2], ...],              // 可选:每三角面的三个角 UV 下标
/// ```
/// * `uvs` 缺省 ⇒ 没有 UV;
/// * `triangle_uvs` 缺省 ⇒ 每个角用**它自己的顶点下标**取 UV(⇒ 接缝表达不了,
///   但普通展 UV 够用);
/// * `triangle_uvs` 在 ⇒ **每角独立下标**(⇒ 同一个顶点在不同三角面可以有不同的 UV ⇒ 接缝)。
fn parse_mesh_block_uv(
    value: &Json,
    path: &Path,
    label: &str,
) -> Result<
    (
        Vec<[[f64; 3]; 3]>,
        Vec<[f64; 3]>,
        Vec<[[f64; 3]; 3]>,
        Option<Vec<[[f64; 2]; 3]>>,
    ),
    String,
> {
    let vertices: Vec<[f64; 3]> = value
        .get("vertices")
        .and_then(|v| v.as_arr())
        .ok_or_else(|| format!("{}:{label}:缺 vertices", path.display()))?
        .iter()
        .map(|point| {
            let items = point.as_arr().cloned().unwrap_or_default();
            [
                items.first().and_then(|v| v.as_f64()).unwrap_or(0.0),
                items.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0),
                items.get(2).and_then(|v| v.as_f64()).unwrap_or(0.0),
            ]
        })
        .collect();
    let triangles: Vec<[usize; 3]> = value
        .get("triangles")
        .and_then(|v| v.as_arr())
        .ok_or_else(|| format!("{}:{label}:缺 triangles", path.display()))?
        .iter()
        .map(|item| {
            let items = item.as_arr().cloned().unwrap_or_default();
            [
                items.first().and_then(|v| v.as_i64()).unwrap_or(0) as usize,
                items.get(1).and_then(|v| v.as_i64()).unwrap_or(0) as usize,
                items.get(2).and_then(|v| v.as_i64()).unwrap_or(0) as usize,
            ]
        })
        .collect();
    // ★ 顶点法线(可选):有 ⇒ 每个三角面的法线取**三顶点法线的平均**并归一化。
    let source_normals: Option<Vec<[f64; 3]>> =
        value.get("normals").and_then(|v| v.as_arr()).map(|items| {
            items
                .iter()
                .map(|point| {
                    let components = point.as_arr().cloned().unwrap_or_default();
                    [
                        components.first().and_then(|v| v.as_f64()).unwrap_or(0.0),
                        components.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0),
                        components.get(2).and_then(|v| v.as_f64()).unwrap_or(0.0),
                    ]
                })
                .collect()
        });
    // ★ **顶点 UV**(G3,可选):`uvs[]` = 顶点 UV(长度应 = 顶点数)。
    let source_uvs: Option<Vec<[f64; 2]>> = value.get("uvs").and_then(|v| v.as_arr()).map(|items| {
        items
            .iter()
            .map(|point| {
                let components = point.as_arr().cloned().unwrap_or_default();
                [
                    components.first().and_then(|v| v.as_f64()).unwrap_or(0.0),
                    components.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0),
                ]
            })
            .collect()
    });
    if let Some(list) = &source_uvs {
        if list.len() != vertices.len() {
            return Err(format!(
                "{}:{label}:uvs 数 {} ≠ 顶点数 {}",
                path.display(),
                list.len(),
                vertices.len()
            ));
        }
    }
    // ★ **每三角面的角 UV 下标**(可选):给了 ⇒ 每角独立(可表达接缝);
    //   没给 ⇒ 每角用**自己的顶点下标**(普通展 UV 够用)。
    let triangle_uvs: Option<Vec<[usize; 3]>> =
        value.get("triangle_uvs").and_then(|v| v.as_arr()).map(|items| {
            items
                .iter()
                .map(|item| {
                    let components = item.as_arr().cloned().unwrap_or_default();
                    [
                        components.first().and_then(|v| v.as_i64()).unwrap_or(0) as usize,
                        components.get(1).and_then(|v| v.as_i64()).unwrap_or(0) as usize,
                        components.get(2).and_then(|v| v.as_i64()).unwrap_or(0) as usize,
                    ]
                })
                .collect()
        });
    if let Some(list) = &triangle_uvs {
        if list.len() != triangles.len() {
            return Err(format!(
                "{}:{label}:triangle_uvs 数 {} ≠ 三角面数 {}",
                path.display(),
                list.len(),
                triangles.len()
            ));
        }
    }
    let mut out: Vec<[[f64; 3]; 3]> = Vec::with_capacity(triangles.len());
    let mut normals: Vec<[f64; 3]> = Vec::with_capacity(triangles.len());
    let mut vertex_normals: Vec<[[f64; 3]; 3]> = Vec::with_capacity(triangles.len());
    let mut uvs: Option<Vec<[[f64; 2]; 3]>> = source_uvs.as_ref().map(|_| {
        Vec::with_capacity(triangles.len())
    });
    for (tri_index, triangle) in triangles.iter().enumerate() {
        for index in triangle.iter() {
            if *index >= vertices.len() {
                return Err(format!(
                    "{}:{label}:三角面引用了不存在的顶点 {index}(顶点数 {})",
                    path.display(),
                    vertices.len()
                ));
            }
        }
        let positions = [
            vertices[triangle[0]],
            vertices[triangle[1]],
            vertices[triangle[2]],
        ];
        let normal = match &source_normals {
            Some(list)
                if triangle[0] < list.len()
                    && triangle[1] < list.len()
                    && triangle[2] < list.len() =>
            {
                let sum = [
                    list[triangle[0]][0] + list[triangle[1]][0] + list[triangle[2]][0],
                    list[triangle[0]][1] + list[triangle[1]][1] + list[triangle[2]][1],
                    list[triangle[0]][2] + list[triangle[1]][2] + list[triangle[2]][2],
                ];
                let length = (sum[0] * sum[0] + sum[1] * sum[1] + sum[2] * sum[2]).sqrt();
                if length > 1.0e-12 {
                    [sum[0] / length, sum[1] / length, sum[2] / length]
                } else {
                    face_normal(positions)
                }
            }
            _ => face_normal(positions),
        };
        normals.push(normal);
        // ★ 三顶点法线(供逐像素插值);资产没给 ⇒ 用面法线(退化成"按面")。
        let three = match &source_normals {
            Some(list)
                if triangle[0] < list.len()
                    && triangle[1] < list.len()
                    && triangle[2] < list.len() =>
            {
                [list[triangle[0]], list[triangle[1]], list[triangle[2]]]
            }
            _ => [normal, normal, normal],
        };
        vertex_normals.push(three);
        out.push(positions);
        // ★ **角 UV**(G3):资产给了 `uvs[]` ⇒ 每三角面记三个角的 UV。
        if let Some(list) = &source_uvs {
            // ★ `triangle_uvs[t]` = 第 t 个三角面的三个角 UV 下标(可表达接缝);
            //   没有 ⇒ 每角用**自己的顶点下标**(普通展 UV 够用)。
            let corner_indices = triangle_uvs
                .as_ref()
                .and_then(|list| list.get(tri_index))
                .copied();
            let corners = match corner_indices {
                Some(indexes) => {
                    let mut triple = [[0.0_f64; 2]; 3];
                    for corner in 0..3 {
                        let index = indexes[corner];
                        if index >= list.len() {
                            return Err(format!(
                                "{}:{label}:triangle_uvs 引用了不存在的 UV {index}(uvs 数 {})",
                                path.display(),
                                list.len()
                            ));
                        }
                        triple[corner] = list[index];
                    }
                    triple
                }
                None => [list[triangle[0]], list[triangle[1]], list[triangle[2]]],
            };
            uvs.as_mut().unwrap().push(corners);
        }
    }
    if out.is_empty() {
        return Err(format!("{}:{label}:没有三角面", path.display()));
    }
    Ok((out, normals, vertex_normals, uvs))
}

/// 读一个**几何资产**(`simspace-mesh/1.0`)—— 返回 (id, 主网格三件套, **LOD 级列表**)。
///
/// ★ **LOD 链**(L4-a):资产可选 `lods[]` 段,每个成员与顶层同构(vertices/triangles/normals),
///   **粗细递增**(lods[0] 次细 … 最后一个最粗);顶层 = LOD 0 = 最细。
///   没有 `lods[]` ⇒ 空表(旧行为,逐字节不变)。
pub fn read_mesh_asset_with_lods(
    path: &Path,
) -> Result<(String, Vec<[[f64; 3]; 3]>, Vec<[f64; 3]>, Vec<[[f64; 3]; 3]>, Vec<LodLevel>), String>
{
    let asset = read_mesh_asset_full(path)?;
    Ok((
        asset.id,
        asset.triangles,
        asset.normals,
        asset.vertex_normals,
        asset.lods,
    ))
}

/// ★ **读一个几何资产**(G3):连 **UV** 一起读出来。
pub fn read_mesh_asset_full(path: &Path) -> Result<MeshAsset, String> {
    let value = read_json(path, "几何资产")?;
    let format = value
        .get("format")
        .and_then(|v| v.as_str())
        .ok_or_else(|| format!("{}:缺 format", path.display()))?;
    if format != "simspace-mesh/1.0" {
        return Err(format!(
            "{}:format = {format:?} ≠ simspace-mesh/1.0",
            path.display()
        ));
    }
    let id = value
        .get("id")
        .and_then(|v| v.as_str())
        .ok_or_else(|| format!("{}:缺 id", path.display()))?
        .to_string();
    let (triangles, normals, vertex_normals, uvs) = parse_mesh_block_uv(&value, path, "顶层")?;
    let mut lods: Vec<LodLevel> = Vec::new();
    if let Some(entries) = value.get("lods").and_then(|v| v.as_arr()) {
        for (index, entry) in entries.iter().enumerate() {
            let (t, n, vn, lu) = parse_mesh_block_uv(entry, path, &format!("lods[{index}]"))?;
            lods.push(LodLevel {
                triangles: t,
                normals: n,
                vertex_normals: vn,
                uvs: lu,
            });
        }
    }
    Ok(MeshAsset {
        id,
        triangles,
        normals,
        vertex_normals,
        uvs,
        lods,
    })
}

/// 读一个**几何资产**(兼容签名:不带 LOD;旧调用方零改动)。
pub fn read_mesh_asset(
    path: &Path,
) -> Result<(String, Vec<[[f64; 3]; 3]>, Vec<[f64; 3]>, Vec<[[f64; 3]; 3]>), String> {
    read_mesh_asset_with_lods(path).map(|(id, t, n, vn, _)| (id, t, n, vn))
}

/// 三角形的**面法线**(归一化)。
pub fn face_normal(triangle: [[f64; 3]; 3]) -> [f64; 3] {
    let edge1 = [
        triangle[1][0] - triangle[0][0],
        triangle[1][1] - triangle[0][1],
        triangle[1][2] - triangle[0][2],
    ];
    let edge2 = [
        triangle[2][0] - triangle[0][0],
        triangle[2][1] - triangle[0][1],
        triangle[2][2] - triangle[0][2],
    ];
    let cross = [
        edge1[1] * edge2[2] - edge1[2] * edge2[1],
        edge1[2] * edge2[0] - edge1[0] * edge2[2],
        edge1[0] * edge2[1] - edge1[1] * edge2[0],
    ];
    let length = (cross[0] * cross[0] + cross[1] * cross[1] + cross[2] * cross[2]).sqrt();
    if length <= 1.0e-12 {
        [0.0, 0.0, 1.0]
    } else {
        [cross[0] / length, cross[1] / length, cross[2] / length]
    }
}

/// 读一个**环境贴图资产**(`simspace-env/1.0`)⇒ 等距柱状网格 + mip 金字塔。
///
/// ★ 契约破坏 ⇒ 明确报错(不猜、不补、不放行)。
pub fn read_env_asset(path: &Path) -> Result<cprime_shade::env::EnvMap, String> {
    // ★ **按扩展名分派**:`.hdr` ⇒ Radiance HDR(行业标准);其余 ⇒ 自家 `simspace-env/1.0`。
    if path.extension().and_then(|value| value.to_str()) == Some("hdr") {
        let bytes = std::fs::read(path)
            .map_err(|err| format!("读不到环境贴图 {}:{err}", path.display()))?;
        return cprime_shade::env::read_radiance_hdr(&bytes)
            .map_err(|err| format!("{}:{err}", path.display()));
    }
    let value = read_json(path, "环境贴图")?;
    let format = value
        .get("format")
        .and_then(|v| v.as_str())
        .ok_or_else(|| format!("{}:缺 format", path.display()))?;
    if format != "simspace-env/1.0" {
        return Err(format!(
            "{}:format = {format:?} ≠ simspace-env/1.0",
            path.display()
        ));
    }
    let width = value
        .get("width")
        .and_then(|v| v.as_i64())
        .ok_or_else(|| format!("{}:缺 width", path.display()))? as usize;
    let height = value
        .get("height")
        .and_then(|v| v.as_i64())
        .ok_or_else(|| format!("{}:缺 height", path.display()))? as usize;
    let items = value
        .get("data")
        .and_then(|v| v.as_arr())
        .ok_or_else(|| format!("{}:缺 data", path.display()))?;
    let mut data: Vec<[f64; 3]> = Vec::with_capacity(items.len());
    for item in items {
        let components = item.as_arr().cloned().unwrap_or_default();
        data.push([
            components.first().and_then(|v| v.as_f64()).unwrap_or(0.0),
            components.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0),
            components.get(2).and_then(|v| v.as_f64()).unwrap_or(0.0),
        ]);
    }
    cprime_shade::env::EnvMap::from_grid(width, height, data)
        .map_err(|err| format!("{}:{}", path.display(), err))
}

// ===========================================================================
// 一·八·五、细节贴图(`simspace-tex/1.0`)
//
// ===========================================================================

/// 读一张**细节贴图**资产 ⇒ **共享模块**里的那一份(两个后端同一份代码)。
pub fn read_detail_texture(path: &Path) -> Result<material_dsl_core::tex::DetailTexture, String> {
    material_dsl_core::read_detail_asset(path)
}

/// 把细节层混进基色。
///
/// ★ 混合方式:`multiply`(基色 × 细节)/ `overlay`(经典 overlay)/ `add`(加 细节−中灰)。
/// ★ 细节图**中灰 = 中性** ⇒ 强度 0 时**完全不改**基色。
pub fn blend_detail(base: [u8; 3], detail: [f64; 3], mode: &str, strength: f64) -> [u8; 3] {
    let mut out = [0u8; 3];
    for channel in 0..3 {
        let base_value = base[channel] as f64 / 255.0;
        let detail_value = detail[channel].clamp(0.0, 1.0);
        let blended = match mode {
            "overlay" => {
                if detail_value < 0.5 {
                    2.0 * base_value * detail_value
                } else {
                    1.0 - 2.0 * (1.0 - base_value) * (1.0 - detail_value)
                }
            }
            "add" => base_value + (detail_value - 0.5),
            _ => base_value * detail_value, // multiply(缺省)
        };
        let mixed = base_value * (1.0 - strength) + blended * strength;
        out[channel] = (mixed * 255.0).round().clamp(0.0, 255.0) as u8;
    }
    out
}

/// **盒投影的切线基**(与 `box_uv` 同一套选轴规则)⇒ 切空间法线能正确地贴上去。
///
/// ★ u 轴 = 盒投影选的第一个世界轴,v 轴 = 第二个。
pub fn box_tangent_basis(normal: [f64; 3]) -> ([f64; 3], [f64; 3]) {
    let ax = normal[0].abs();
    let ay = normal[1].abs();
    let az = normal[2].abs();
    let (u_axis, v_axis) = if ax >= ay && ax >= az {
        (1usize, 2usize)
    } else if ay >= az {
        (0usize, 2usize)
    } else {
        (0usize, 1usize)
    };
    let mut tangent = [0.0_f64; 3];
    let mut bitangent = [0.0_f64; 3];
    tangent[u_axis] = 1.0;
    bitangent[v_axis] = 1.0;
    (tangent, bitangent)
}

/// 像素法线的**主轴** ⇒ 面下标(轴 x/y/z × 正/负 ⇒ 0…5)。
///
/// ★ 约定:面下标 = `axis * 2 + (法线朝正 ? 0 : 1)`
///   ⇒ 与演化律里的面编号一致(见 soiling_evo.rs 的 `FACES`)。
pub fn dominant_axis(normal: [f64; 3]) -> usize {
    let ax = normal[0].abs();
    let ay = normal[1].abs();
    let az = normal[2].abs();
    let (axis, value) = if ax >= ay && ax >= az {
        (0usize, normal[0])
    } else if ay >= az {
        (1usize, normal[1])
    } else {
        (2usize, normal[2])
    };
    axis * 2 + if value >= 0.0 { 0 } else { 1 }
}

/// 找到某个装配件的**细节层声明**(来自材质的 `residual` 段)。
pub fn part_residual(
    part: &Part,
    materials: &[Material],
) -> Option<material_dsl_core::tex::Residual> {
    let material = materials.iter().find(|m| m.part_id == part.part_id)?;
    material.residual.clone()
}

// 一·九、观测侧脏污场(`simspace-soiling/1.0`)
// ===========================================================================

/// 一个件在某一帧的脏污**观感后果**(只改颜色与粗糙度;不改几何、深度、掩码)。
///
/// ★ 它是**观测侧**的:演化程序在物理之外 ⇒ 判定结论不受影响(I4)。
#[derive(Clone, Copy, Debug)]
pub struct SoilingEffect {
    /// 装配件在 `parts` 里的下标。
    pub part_index: usize,
    /// ★ **面级混合比例**(6 个:轴 x/y/z × 正/负)——
    ///   渲染时按**像素法线的主轴**取 ⇒ "哪儿脏"落到面上,而不是整件一个值。
    ///   缺省 = 整件一个值(与第一版等价)。
    pub faces: Option<[f64; 6]>,
    /// 脏污颜色(线性)。
    pub color: [f64; 3],
    /// 混合比例(0…1)—— 已按通道值加权。
    pub mix: f64,
    /// 粗糙度增量。
    pub roughness_delta: f64,
}

/// 读**观测侧脏污场**目录 ⇒ 逐步的观感后果。
///
/// ★ 场文件是**自描述**的(值 + 观感后果一起写)⇒ 渲染器**不必再读演化律**
///   ⇒ 少一个要同步的文件 ⇒ 少一处"两套真相"。
/// ★ 契约破坏 ⇒ 明确报错(不猜、不补)。
pub fn read_soiling_dir(
    dir: &Path,
    part_index_of: &std::collections::BTreeMap<String, usize>,
) -> Result<Vec<(i64, Vec<SoilingEffect>)>, String> {
    let entries =
        std::fs::read_dir(dir).map_err(|err| format!("读不了脏污场目录 {}:{err}", dir.display()))?;
    let mut files: Vec<PathBuf> = entries
        .flatten()
        .map(|entry| entry.path())
        .filter(|path| {
            path.file_name()
                .and_then(|n| n.to_str())
                .map(|name| name.starts_with("step_") && name.ends_with(".json"))
                .unwrap_or(false)
        })
        .collect();
    files.sort();
    if files.is_empty() {
        return Err(format!("脏污场目录里没有 step_*.json:{}", dir.display()));
    }
    let mut out: Vec<(i64, Vec<SoilingEffect>)> = Vec::new();
    for file in files {
        let value = read_json(&file, "脏污场")?;
        let format = value
            .get("format")
            .and_then(|v| v.as_str())
            .ok_or_else(|| format!("{}:缺 format", file.display()))?;
        if format != "simspace-soiling/1.0" {
            return Err(format!(
                "{}:format = {format:?} ≠ simspace-soiling/1.0",
                file.display()
            ));
        }
        let step = value
            .get("step")
            .and_then(|v| v.as_i64())
            .ok_or_else(|| format!("{}:缺 step", file.display()))?;
        // 同一件上可能有多条通道 ⇒ 按权重合并。
        let mut merged: std::collections::BTreeMap<usize, ([f64; 3], f64, f64, Option<[f64; 6]>)> =
            std::collections::BTreeMap::new();
        if let Some(parts) = value.get("parts").and_then(|v| v.as_arr()) {
            for part in parts {
                let part_id = part
                    .get("part_id")
                    .and_then(|v| v.as_str())
                    .ok_or_else(|| format!("{}:有件没有 part_id", file.display()))?;
                let part_index = match part_index_of.get(part_id) {
                    Some(index) => *index,
                    None => continue, // 场里有、这一帧没有的件 ⇒ 忽略(不猜)
                };
                let channels = match part.get("channels").and_then(|v| v.as_obj()) {
                    Some(items) => items.clone(),
                    None => continue,
                };
                for (key, item) in channels.iter() {
                    // ★ 新格式:`channels` 里每条通道是 {value, faces, look}(自描述)。
                    let (value_number, look, faces) = match item.get("look") {
                        Some(look) => {
                            let value = item.get("value").and_then(|v| v.as_f64()).unwrap_or(0.0);
                            let faces = item.get("faces").and_then(|v| v.as_arr()).map(|list| {
                                let mut out = [0.0_f64; 6];
                                for (index, value) in list.iter().enumerate().take(6) {
                                    out[index] = value.as_f64().unwrap_or(0.0);
                                }
                                out
                            });
                            (value, Some(look.clone()), faces)
                        }
                        None => {
                            // ★ 旧格式(单值 + `<id>.look`)⇒ 兼容。
                            let value = item.as_f64().unwrap_or(0.0);
                            let look = channels
                                .iter()
                                .find(|(name, _)| name == &format!("{key}.look"))
                                .map(|(_, value)| value.clone());
                            (value, look, None)
                        }
                    };
                    let look_color = look
                        .as_ref()
                        .and_then(|look| look.get("color"))
                        .and_then(|v| v.as_arr())
                        .map(|values| {
                            [
                                values.first().and_then(|v| v.as_f64()).unwrap_or(0.2),
                                values.get(1).and_then(|v| v.as_f64()).unwrap_or(0.2),
                                values.get(2).and_then(|v| v.as_f64()).unwrap_or(0.2),
                            ]
                        })
                        .unwrap_or([0.2, 0.2, 0.2]);
                    let look_mix = look
                        .as_ref()
                        .and_then(|look| look.get("mix"))
                        .and_then(|v| v.as_f64())
                        .unwrap_or(0.5);
                    let look_roughness = look
                        .as_ref()
                        .and_then(|look| look.get("roughness_delta"))
                        .and_then(|v| v.as_f64())
                        .unwrap_or(0.0);
                    let weight = (look_mix * value_number).clamp(0.0, 1.0);
                    let entry = merged.entry(part_index).or_insert(([0.0; 3], 0.0, 0.0, None));
                    for channel in 0..3 {
                        entry.0[channel] += look_color[channel] * weight;
                    }
                    entry.1 += weight;
                    entry.2 += look_roughness * value_number;
                    // ★ 面级分布:按通道的 `faces` 存(每面一个混合比例)。
                    if let Some(faces) = faces {
                        let slot = entry.3.get_or_insert([0.0_f64; 6]);
                        for (index, value) in faces.iter().enumerate().take(6) {
                            slot[index] = (slot[index] + look_mix * value).clamp(0.0, 1.0);
                        }
                    }
                }
            }
        }
        let effects: Vec<SoilingEffect> = merged
            .into_iter()
            .map(|(part_index, (color_sum, weight, roughness_delta, faces))| {
                let color = if weight > 1.0e-9 {
                    [
                        color_sum[0] / weight,
                        color_sum[1] / weight,
                        color_sum[2] / weight,
                    ]
                } else {
                    [0.2, 0.2, 0.2]
                };
                SoilingEffect {
                    part_index,
                    faces,
                    color,
                    mix: weight.clamp(0.0, 1.0),
                    roughness_delta,
                }
            })
            .collect();
        out.push((step, effects));
    }
    Ok(out)
}

// ===========================================================================
// 二、相机:内参从定义读,外参从外部给
// ===========================================================================

/// 相机内参(全部来自空间定义的 `camera` 成员)。
#[derive(Clone)]
pub struct Camera {
    pub member_id: String,
    pub resolution_x_px: u32,
    pub resolution_y_px: u32,
    pub pixel_size_m: f64,
    pub focal_len_m: f64,
}

/// 一份**帧交接面**(FHC-1)读进来的一帧。
///
/// ★ 这是"渲染器只读交接面"的落点:渲染器**不再**自己跑内核(不再驱动物理),
///   位姿、步号、时间戳、相机外参**全部**来自交接面文件。
pub struct PoseFrame {
    /// 步号(来自交接面)。
    pub step: i64,
    /// 时间戳(秒)。
    pub time_s: f64,
    /// 每个装配件的世界位置(part_id → position)。
    pub positions: Vec<(String, [f64; 3])>,
    /// 相机外参(交接面给的 ⇒ 渲染器不私藏相机参数,SP-43)。
    pub extrinsic: Option<Extrinsic>,
    /// 完整性状态(`complete` / `partial` / `failed`)。
    pub status: String,
    /// 声明为**病态**的件(位姿含非有限量)⇒ 渲染器**不画**它们。
    pub degenerate: Vec<String>,
    /// ★ **灯光声明**(交接面带来的;`None` = 沿用视觉映射表的灯)。
    ///   机位表可以把灯光写进交接面 ⇒ 渲染器不私藏灯光参数(SP-43 / SP-56)。
    pub light: Option<Json>,
}

/// 读一个交接面文件(只读;**不猜、不补** —— 缺字段就是缺字段)。
pub fn read_pose_frame(path: &Path) -> Result<PoseFrame, String> {
    let value = read_json(path, "交接面")?;
    let format = value
        .get("format")
        .and_then(|v| v.as_str())
        .ok_or_else(|| format!("{}:缺 format", path.display()))?;
    if format != "simspace-frame-handoff/1.0" {
        return Err(format!(
            "{}:format = {format:?} ≠ simspace-frame-handoff/1.0",
            path.display()
        ));
    }
    let step = value
        .get("step")
        .and_then(|v| v.as_i64())
        .ok_or_else(|| format!("{}:缺 step", path.display()))?;
    let time_s = value.get("time_s").and_then(|v| v.as_f64()).unwrap_or(0.0);
    let status = value
        .get("completeness")
        .and_then(|c| c.get("status"))
        .and_then(|v| v.as_str())
        .unwrap_or("complete")
        .to_string();
    let mut positions: Vec<(String, [f64; 3])> = Vec::new();
    if let Some(items) = value.get("parts").and_then(|v| v.as_arr()) {
        for item in items {
            let part_id = match item.get("part_id").and_then(|v| v.as_str()) {
                Some(id) => id.to_string(),
                None => continue,
            };
            let position = item
                .get("pose")
                .and_then(|p| p.get("position"))
                .and_then(|v| v.as_arr())
                .map(|values| {
                    [
                        values.first().and_then(|v| v.as_f64()).unwrap_or(0.0),
                        values.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0),
                        values.get(2).and_then(|v| v.as_f64()).unwrap_or(0.0),
                    ]
                })
                .unwrap_or([0.0, 0.0, 0.0]);
            positions.push((part_id, position));
        }
    }
    let extrinsic = value
        .get("camera")
        .and_then(|c| c.get("extrinsics"))
        .and_then(|e| {
            let read3 = |key: &str| -> Option<[f64; 3]> {
                e.get(key)
                    .and_then(|v| v.as_arr())
                    .and_then(|values| {
                        if values.len() < 3 {
                            return None;
                        }
                        Some([
                            values[0].as_f64().unwrap_or(0.0),
                            values[1].as_f64().unwrap_or(0.0),
                            values[2].as_f64().unwrap_or(0.0),
                        ])
                    })
            };
            Some(Extrinsic {
                eye: read3("eye")?,
                target: read3("target")?,
                up: read3("up")?,
            })
        });
    let degenerate = value
        .get("completeness")
        .and_then(|c| c.get("degenerate_parts"))
        .and_then(|v| v.as_arr())
        .map(|items| {
            items
                .iter()
                .filter_map(|item| item.as_str().map(|text| text.to_string()))
                .collect()
        })
        .unwrap_or_default();
    let light = value.get("light").cloned();
    Ok(PoseFrame {
        step,
        time_s,
        positions,
        extrinsic,
        status,
        degenerate,
        light,
    })
}

/// 外参(朝向与目标点)—— **由外部参数给**(成员位姿只有 position、没有朝向)。
#[derive(Clone, Copy)]
pub struct Extrinsic {
    pub eye: [f64; 3],
    pub target: [f64; 3],
    pub up: [f64; 3],
}

/// 从空间定义的 `camera` 成员读内参(SP-43:渲染器不私藏相机参数)。
pub fn read_camera(space: &Json, members: &[Member]) -> Result<Camera, String> {
    let member = members
        .iter()
        .find(|m| m.id == "camera")
        .ok_or_else(|| "空间定义里没有 camera 成员(相机是成员,SP-43)".to_string())?;
    let num_attr = |name: &str| -> Result<f64, String> {
        let attr = member
            .attr(name)
            .ok_or_else(|| format!("camera 成员没有属性 {name}"))?;
        number(&attr.value).ok_or_else(|| format!("camera 成员的 {name} 不是数字"))
    };
    let res_x = num_attr("resolution_x_px")?;
    let res_y = num_attr("resolution_y_px")?;
    let pixel_um = num_attr("pixel_size_um")?;
    let focal = num_attr("lens_focal_len")?;
    if res_x < 1.0 || res_y < 1.0 {
        return Err(format!("camera 的分辨率不合法:{res_x}×{res_y}"));
    }
    if pixel_um <= 0.0 {
        return Err(format!("camera 的 pixel_size_um = {pixel_um} <= 0"));
    }
    if focal <= 0.0 {
        return Err(format!("camera 的 lens_focal_len = {focal} <= 0"));
    }
    let _ = space;
    Ok(Camera {
        member_id: member.id.clone(),
        resolution_x_px: res_x as u32,
        resolution_y_px: res_y as u32,
        pixel_size_m: pixel_um * 1.0e-6,
        focal_len_m: focal,
    })
}

fn sub(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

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

fn norm(a: [f64; 3]) -> f64 {
    dot(a, a).sqrt()
}

fn normalize(a: [f64; 3]) -> Result<[f64; 3], String> {
    let len = norm(a);
    if !len.is_finite() || len < 1.0e-12 {
        return Err("方向向量退化(长度为 0 或非有限)".to_string());
    }
    Ok([a[0] / len, a[1] / len, a[2] / len])
}

/// **确定性自动取景**:把整场景框进视野。
///
/// 规则(全部写死、可复现):目标点 = 全部件中心的**质心**;
/// 眼点 = 相机件中心方向上、距离足够框住场景的位置(视场由**内参**决定);
/// 上方向 = `[0,0,1]`(场景 z 向上)。命令行显式给的 `--eye/--target/--up` 优先。
/// **自动取景的 target** = 全部件中心的质心。
///
/// ★ 提成小函数:环绕(`--orbit-deg`)也要用它 ⇒ 避免两处重复实现。
pub fn auto_target(parts: &[Part]) -> [f64; 3] {
    // ★ **装饰件不参与取景**(摄影棚地面/背景板是"布景",不是"主体")
    //   ⇒ 否则一块 3 m 的地面会把相机推到十几米外,主体变得很小。
    // ★ 取景只按**主体**算:**装饰件**(布景)与**支撑件**(台子/桌子)都排除
    //   ⇒ 台子很大,若参与取景会把相机推到十几米外,主体变得很小。
    let subject: Vec<&Part> = parts
        .iter()
        .filter(|part| part.role != "decorative" && part.role != "support")
        .collect();
    let subject = if subject.is_empty() { parts.iter().collect() } else { subject };
    let mut centroid = [0.0_f64; 3];
    for part in &subject {
        for index in 0..3 {
            centroid[index] += part.center[index];
        }
    }
    for slot in centroid.iter_mut() {
        *slot /= subject.len().max(1) as f64;
    }
    centroid
}

pub fn resolve_extrinsic(
    parts: &[Part],
    camera: &Camera,
    frame_width: u32,
    frame_height: u32,
    eye: Option<[f64; 3]>,
    target: Option<[f64; 3]>,
    up: Option<[f64; 3]>,
) -> Result<Extrinsic, String> {
    if parts.is_empty() {
        return Err("没有可画的装配件 ⇒ 没有可取景的场景".to_string());
    }
    let target = match target {
        Some(target) => target,
        None => auto_target(parts),
    };
    let up = up.unwrap_or([0.0, 0.0, 1.0]);
    let eye = match eye {
        Some(eye) => eye,
        None => {
            // 相机件(若映射表里有)给出"机器上装相机的位置";用它定方向,距离自动定。
            let camera_center = parts
                .iter()
                .find(|p| p.member_id == camera.member_id)
                .map(|p| p.center);
            // 方向:从质心指向相机件;**抬高一点**(z 分量取水平距离的 0.3 倍)⇒ 默认视角略俯视。
            let dir = match camera_center {
                Some(center) => {
                    let delta = sub(center, target);
                    let horizontal = [delta[0], delta[1], 0.0];
                    let hlen = norm(horizontal);
                    if hlen < 1.0e-9 {
                        [0.0, 0.0, 1.0]
                    } else {
                        normalize([horizontal[0], horizontal[1], 0.3 * hlen])?
                    }
                }
                None => [0.0, 0.0, 1.0],
            };
            // 场景包围球半径(相对质心)。
            let mut radius = 0.0_f64;
            for part in parts {
                // ★ 装饰件与支撑件同样**不参与取景半径**(与 auto_target 一致)。
                if part.role == "decorative" || part.role == "support" {
                    continue;
                }
                let half = norm(part.size) / 2.0;
                radius = radius.max(norm(sub(part.center, target)) + half);
            }
            if radius <= 0.0 {
                radius = 1.0;
            }
            // 视场:传感器半宽 = (resolution_x/2)·pixel_size;半高同理。
            // ★ 传感器尺寸按**这一帧的分辨率**算(像素尺寸不变 ⇒ 分辨率越高视场越大)。
            let sensor_half_w = frame_width as f64 * 0.5 * camera.pixel_size_m;
            let sensor_half_h = frame_height as f64 * 0.5 * camera.pixel_size_m;
            let tan_v = (sensor_half_h / camera.focal_len_m).max(1.0e-6);
            let tan_h = (sensor_half_w / camera.focal_len_m).max(1.0e-6);
            let tan_min = tan_v.min(tan_h);
            let distance = (radius / tan_min) * 1.15;
            let distance = if distance.is_finite() && distance > 0.0 {
                distance
            } else {
                1.0
            };
            [
                target[0] + dir[0] * distance,
                target[1] + dir[1] * distance,
                target[2] + dir[2] * distance,
            ]
        }
    };
    let forward = normalize(sub(target, eye))?;
    // 视线与上方向不能平行(否则成像平面无定义)—— 提前报错,不要静默出一个坏画面。
    if norm(cross(forward, up)) < 1.0e-9 {
        return Err("up 与视线平行 ⇒ 成像平面无定义".to_string());
    }
    Ok(Extrinsic { eye, target, up })
}

/// 相机基(世界 → 相机空间)。
#[derive(Clone)]
struct Basis {
    eye: [f64; 3],
    right: [f64; 3],
    up: [f64; 3],
    forward: [f64; 3],
}

impl Basis {
    fn build(extrinsic: &Extrinsic) -> Result<Basis, String> {
        let forward = normalize(sub(extrinsic.target, extrinsic.eye))?;
        let right = normalize(cross(forward, extrinsic.up))?;
        let up = cross(right, forward);
        Ok(Basis {
            eye: extrinsic.eye,
            right,
            up,
            forward,
        })
    }

    /// 世界点 → 相机空间(x 右 · y 上 · z 前)。
    fn to_camera(&self, p: [f64; 3]) -> [f64; 3] {
        let d = sub(p, self.eye);
        [dot(d, self.right), dot(d, self.up), dot(d, self.forward)]
    }
}

// ===========================================================================
// 三、光栅化:三角形扫描填充 + z 缓冲(定点 · 单线程 · 先写者胜)
// ===========================================================================

/// 一个顶点(屏幕定点坐标 + 定点深度)。
#[derive(Clone, Copy)]
struct Vertex {
    x: i64,
    y: i64,
    z: i64,
    /// 世界坐标(定点,1 米 = 10⁶)—— 纹理采样要它(盒投影按世界坐标取 UV)。
    w: [i64; 3],
    /// **顶点法线**(世界坐标)—— 逐像素插值用(按面着色时三个顶点同法线 ⇒ 插值结果不变)。
    n: [f64; 3],
    /// ★ **顶点 UV**(G3)—— 资产给了 `uvs[]` ⇒ 逐像素插值它来采样细节贴图;
    ///   没有 ⇒ 这两个数不被读(盒投影回落)。
    uv: [f64; 2],
}

/// 帧缓冲:RGB8 帧体 + 深度 + 掩码(件序号)。
struct Framebuffer {
    width: usize,
    height: usize,
    /// ★ **本缓冲带负责的全局起始行**(G1 分带并行用;整帧缓冲 = 0)。
    ///   —— 帧缓冲只装**自己那几行** ⇒ 每个像素只有一个线程写 ⇒ 无数据竞争。
    y_offset: usize,
    rgb: Vec<u8>,
    depth: Vec<i64>,
    mask: Vec<u16>,
    /// **命中点的世界坐标**(米)—— 阴影查表要用它(SP-56)。
    /// ★ 只有开了阴影才写(否则是白算)⇒ 缺省时不多花时间。
    world: Vec<[f64; 3]>,
    /// 要不要记世界坐标。
    capture_world: bool,
    /// ★ **逐像素法线**(世界坐标)—— SSAO 要它(判断"采样点在表面上方还是下方")。
    normal: Vec<[f64; 3]>,
    /// ★ **G5:线性 HDR 缓冲** —— `Some` ⇒ HDR 模式(线性域 · 不 encode · 不量化)。
    ///
    /// ★ **语义**:每像素的**线性辐亮度**(已乘曝光)⇒ HDR 帧体写的就是它。
    /// ★ **证据轨一个字节都不动**:这个缓冲只在 `--frame-format exr` 时才分配,
    ///   显示路径(色调映射 → 编码 → 量化)**原样保留**。
    /// ★ **分带并行**:带缓冲里它是**带内**的(与 `rgb` 一样按行切)⇒ 线程数不改结果。
    lin: Option<Vec<[f64; 3]>>,
    /// ★ **G7:逐像素基色(线性)** —— AOV 的 `albedo` 通道用。
    ///   `None` ⇒ 没开 AOV ⇒ 零开销(缺省即不变)。
    albedo: Option<Vec<[f64; 3]>>,
    /// ★ **G7:自适应采样的逐像素激活掩码** —— `Some` ⇒ 只有掩码为真的像素被采样
    ///   (掩码为假的像素**不参与这一遍的着色**,省掉的就是那些像素的采样成本)。
    ///   `None` ⇒ 全激活(= 均匀采样)。
    sample_mask: Option<Vec<bool>>,
}

impl Framebuffer {
    fn new(width: usize, height: usize) -> Framebuffer {
        Framebuffer {
            width,
            height,
            y_offset: 0,
            rgb: vec![255u8; width * height * 3],
            depth: vec![i64::MAX; width * height],
            mask: vec![0u16; width * height],
            world: vec![[0.0; 3]; width * height],
            capture_world: false,
            normal: vec![[0.0; 3]; width * height],
            lin: None,
            albedo: None,
            sample_mask: None,
        }
    }

    /// ★ **G5:开线性缓冲**(HDR 模式)—— 分配与 `rgb` 同尺寸的线性缓冲。
    fn enable_linear(&mut self) {
        if self.lin.is_none() {
            self.lin = Some(vec![[0.0; 3]; self.width * self.height]);
        }
    }

    /// ★ **分带缓冲**(G1):只装全局行 `[y_offset, y_offset + height)`。
    fn new_band(width: usize, height: usize, y_offset: usize) -> Framebuffer {
        let mut fb = Framebuffer::new(width, height);
        fb.y_offset = y_offset;
        fb
    }
}

/// ★ **G6.5:一遍的产物** —— 累积只需要**显示域的字节**与**线性域的值**;
///   深度/掩码/法线/世界坐标**与采样无关**(各遍一样)⇒ 只留**最后一遍**的。
///
/// ★ **为什么要拆开**:并行时 N 遍的产物**同时存在**(峰值内存 N × 整帧)
///   ⇒ 把"用不上的 AOV"在**每一遍自己的线程里**就丢掉 ⇒ 峰值内存降到 N × (字节 + 线性值)
///   (800×600 × 8 遍:整帧 326 MB ⇒ 拆开后 92 MB)。
struct PassOutput {
    /// 显示域的字节(这一遍自己的)。
    rgb: Vec<u8>,
    /// 线性域的值(HDR / 光晕模式才有;`None` ⇒ 这一遍没有线性缓冲)。
    lin: Option<Vec<[f64; 3]>>,
    /// ★ **AOV**(深度/掩码/法线/世界坐标)—— 只有**最后一遍**带(其余遍用不上)。
    aov: Option<PassAov>,
}

/// ★ **G6.5:与采样无关的 AOV**(深度 / 掩码 / 法线 / 世界坐标)。
struct PassAov {
    width: usize,
    height: usize,
    y_offset: usize,
    depth: Vec<i64>,
    mask: Vec<u16>,
    world: Vec<[f64; 3]>,
    capture_world: bool,
    normal: Vec<[f64; 3]>,
    /// ★ **G7:逐像素基色(线性)** —— AOV 的 `albedo` 通道(`None` ⇒ 没开)。
    albedo: Option<Vec<[f64; 3]>>,
}

impl PassOutput {
    /// ★ 从一遍的帧体里取出"累积要用的部分"(**AOV 只在最后一遍保留**)。
    fn from_frame(frame: Framebuffer, keep_aov: bool) -> PassOutput {
        let Framebuffer {
            width,
            height,
            y_offset,
            rgb,
            depth,
            mask,
            world,
            capture_world,
            normal,
            lin,
            albedo,
            sample_mask: _,
        } = frame;
        PassOutput {
            rgb,
            lin,
            aov: if keep_aov {
                Some(PassAov {
                    width,
                    height,
                    y_offset,
                    depth,
                    mask,
                    world,
                    capture_world,
                    normal,
                    albedo,
                })
            } else {
                None
            },
        }
    }

    /// ★ 拼回一个完整的帧体(AOV 来自最后一遍;rgb/lin 由调用方覆写成平均值)。
    fn into_frame(self) -> Framebuffer {
        let aov = self.aov.expect("最后一遍必带 AOV");
        Framebuffer {
            width: aov.width,
            height: aov.height,
            y_offset: aov.y_offset,
            rgb: self.rgb,
            depth: aov.depth,
            mask: aov.mask,
            world: aov.world,
            capture_world: aov.capture_world,
            normal: aov.normal,
            lin: self.lin,
            albedo: aov.albedo,
            sample_mask: None,
        }
    }
}

/// **SSAO(屏幕空间环境光遮蔽)**—— 一个后处理,**只改 RGB**。
///
/// ★ 口径:深度 + 法线缓冲 ⇒ 在**屏幕空间**取一圈采样点 ⇒ 把采样点还原成世界坐标 ⇒
///   若采样点**在表面之上**且**更靠近相机**(即前面有东西挡着)⇒ 记一次遮蔽。
/// ★ **只改颜色**:深度与掩码一个字节都不动 ⇒ 反查链(I5)与结论隔离(I4)都不破。
/// ★ 确定性:采样偏移是**固定螺旋**(黄金角)⇒ 同输入同输出。
/// **单弹射 GI 后处理** —— 只改 RGB(深度与掩码不动 ⇒ 反查链不破)。
///
/// ★ 每个命中像素:沿余弦加权的固定半球方向打射线 ⇒ 命中的面把**它的直接光(无阴影代理)**
///   反弹给本像素;估计量 = ρ·L_i(余弦采样下 cos/pdf 相消,见 `gi` 模块文档)。
/// ★ **半分辨率间接光缓冲**:射线在**一半分辨率**的网格上打(间接光是低频信号 ⇒ 标准
///   做法),再双线性放大 ⇒ 射线数省 4×;直射/掩码仍是全分辨率。
/// ★ `samples == 0` ⇒ 直接返回(缺省 ⇒ 逐字节不变)。
/// ★ **GI 的间接光缓冲**(半分辨率)—— 显示路径与线性路径(G5)**共用同一份计算**。
///
/// ★ 返回 `(每格的间接辐亮度, 格宽, 格高)`;`None` ⇒ 这一遍不算 GI。
fn gi_indirect_buffer(
    fb: &Framebuffer,
    camera: &Camera,
    basis: &Basis,
    scene: &cprime_gi::GiScene,
    samples: u32,
    light_dir: [f64; 3],
    light_intensity: f64,
    ambient: f64,
    jitter: bool,
    threads: usize,
    // ★ **用 BVH 还是线性扫**(G1)—— 两条路径**逐位一致**(对拍机检守着)。
    use_bvh: bool,
) -> Option<(Vec<[f64; 3]>, usize, usize)> {
    if samples == 0 || scene.is_empty() {
        return None;
    }
    let width = fb.width as i64;
    let height = fb.height as i64;
    let cx = (fb.width as f64 - 1.0) / 2.0;
    let cy = (fb.height as f64 - 1.0) / 2.0;
    let focal_px = camera.focal_len_m / camera.pixel_size_m;
    // 屏幕坐标 → 世界坐标(与 SSAO 同一套还原)。
    let reconstruct = |x: i64, y: i64, depth: i64| -> [f64; 3] {
        let z = depth as f64 / DEPTH_SCALE;
        let px = (x as f64 - cx) * z / focal_px;
        let py = (cy - y as f64) * z / focal_px;
        [
            basis.eye[0] + basis.right[0] * px + basis.up[0] * py + basis.forward[0] * z,
            basis.eye[1] + basis.right[1] * px + basis.up[1] * py + basis.forward[1] * z,
            basis.eye[2] + basis.right[2] * px + basis.up[2] * py + basis.forward[2] * z,
        ]
    };
    let light = normalize(light_dir).unwrap_or(light_dir);
    // ★ **半分辨率间接光缓冲**(每个格子 = 一份 L̄,无 albedo 权重;掩码 = 有没有算)。
    let gw = ((width + 1) / 2).max(1) as usize;
    let gh = ((height + 1) / 2).max(1) as usize;
    let mut indirect: Vec<[f64; 3]> = vec![[0.0; 3]; gw * gh];
    let mut indirect_valid = vec![false; gw * gh];
    let texel = (2.0 * 0.35 / 256.0_f64.max(1.0) * 1.5).max(0.0005);
    // ★ **G1:分带并行** —— 每个格子只依赖它自己 ⇒ 线程数不改结果。
    {
        let row_bounds = cprime_parallel::band_bounds(gh, threads);
        let mask_ref: &[u16] = &fb.mask;
        let normal_ref: &[[f64; 3]] = &fb.normal;
        let depth_ref: &[i64] = &fb.depth;
        let indirect_parts =
            cprime_parallel::split_by_bounds(&mut indirect, &row_bounds, gw);
        let valid_parts =
            cprime_parallel::split_by_bounds(&mut indirect_valid, &row_bounds, gw);
        let mut tasks: Vec<(i64, i64, &mut [[f64; 3]], &mut [bool])> =
            Vec::with_capacity(indirect_parts.len());
        {
            let mut ind_iter = indirect_parts.into_iter();
            let mut val_iter = valid_parts.into_iter();
            for window in row_bounds.windows(2) {
                tasks.push((
                    window[0] as i64,
                    window[1] as i64,
                    ind_iter.next().expect("带数一致"),
                    val_iter.next().expect("带数一致"),
                ));
            }
        }
        cprime_parallel::run_on_items(tasks, |(gy0, gy1, ind_part, val_part)| {
            for gy in gy0..gy1 {
                for gx in 0..gw as i64 {
                    // 格子取它左上角的全分辨率像素当代表(深度/法线/掩码都看它)。
                    let x = (gx * 2).min(width - 1);
                    let y = (gy * 2).min(height - 1);
                    let index = (y * width + x) as usize;
                    if mask_ref[index] == 0 {
                        continue;
                    }
                    let normal = normal_ref[index];
                    let depth = depth_ref[index];
                    if depth == i64::MAX || normal == [0.0, 0.0, 0.0] {
                        continue;
                    }
                    let point = reconstruct(x, y, depth);
                    let origin = [
                        point[0] + normal[0] * texel,
                        point[1] + normal[1] * texel,
                        point[2] + normal[2] * texel,
                    ];
                    let mut sum = [0.0_f64; 3];
                    let mut used = 0usize;
                    // ★ **确定性抖动**(jitter):Halton 序列按格子坐标哈希换段 ⇒ 打散固定图案。
                    let offset = if jitter {
                        ((gx as u64 * 374761393 ^ gy as u64 * 668265263) >> 13) as usize
                    } else {
                        0
                    };
                    for direction in cprime_gi::hemisphere_dirs(normal, samples as usize, offset) {
                        let hit = if use_bvh {
                            cprime_gi::nearest_hit_bvh(origin, direction, scene)
                        } else {
                            cprime_gi::nearest_hit(origin, direction, scene)
                        };
                        if let Some((_, _, hit_normal, hit_albedo)) = hit {
                            let li = cprime_gi::direct_proxy(
                                hit_albedo,
                                hit_normal,
                                light,
                                light_intensity,
                                ambient,
                            );
                            sum[0] += li[0];
                            sum[1] += li[1];
                            sum[2] += li[2];
                        }
                        used += 1;
                    }
                    if used > 0 {
                        let cell = ((gy - gy0) as usize) * gw + gx as usize;
                        ind_part[cell] =
                            [sum[0] / used as f64, sum[1] / used as f64, sum[2] / used as f64];
                        val_part[cell] = true;
                    }
                }
            }
        });
    }
    Some((indirect, gw, gh))
}

/// ★ **GI 落到显示域**(旧路径)—— 逐字节不变。
///
/// ★ 反照率代理 = **本像素的显示值**(旧口径;诚实边界:那不是真反照率)。
fn apply_gi_to_frame(
    fb: &mut Framebuffer,
    indirect: &[[f64; 3]],
    gw: usize,
    gh: usize,
    threads: usize,
) {
    // ★ 放大回全分辨率并乘 ρ(本像素显示值当基色代理)⇒ 颜色渗透就是这个乘法给的。
    {
        let width = fb.width as i64;
        let row_bounds = cprime_parallel::band_bounds(fb.height, threads);
        let mask_ref: &[u16] = &fb.mask;
        let rgb_parts = cprime_parallel::split_by_bounds(&mut fb.rgb, &row_bounds, fb.width * 3);
        let mut tasks: Vec<(i64, i64, &mut [u8])> = Vec::with_capacity(rgb_parts.len());
        {
            let mut iter = rgb_parts.into_iter();
            for window in row_bounds.windows(2) {
                tasks.push((window[0] as i64, window[1] as i64, iter.next().expect("带数一致")));
            }
        }
        cprime_parallel::run_on_items(tasks, |(y0, y1, rgb)| {
            for y in y0..y1 {
                for x in 0..width {
                    let index = (y * width + x) as usize;
                    let local = (((y - y0) as usize) * fb.width + x as usize) * 3;
                    if mask_ref[index] == 0 {
                        continue;
                    }
                    // 半分辨率格子的双线性(边缘用钳位)。
                    let fx = (x as f64) / 2.0 - 0.5;
                    let fy = (y as f64) / 2.0 - 0.5;
                    let x0 = (fx.floor() as i64).clamp(0, gw as i64 - 1) as usize;
                    let y0c = (fy.floor() as i64).clamp(0, gh as i64 - 1) as usize;
                    let x1 = (x0 + 1).min(gw - 1);
                    let y1c = (y0c + 1).min(gh - 1);
                    let tx = fx - x0 as f64;
                    let ty = fy - y0c as f64;
                    let mut l = [0.0_f64; 3];
                    for channel in 0..3 {
                        let v = indirect[y0c * gw + x0][channel] * (1.0 - tx) * (1.0 - ty)
                            + indirect[y0c * gw + x1][channel] * tx * (1.0 - ty)
                            + indirect[y1c * gw + x0][channel] * (1.0 - tx) * ty
                            + indirect[y1c * gw + x1][channel] * tx * ty;
                        l[channel] = v;
                    }
                    for channel in 0..3 {
                        let rho = rgb[local + channel] as f64 / 255.0;
                        let added = (l[channel] * rho * 255.0).round().clamp(0.0, 255.0);
                        let mixed = (rgb[local + channel] as f64 + added).min(255.0);
                        rgb[local + channel] = mixed as u8;
                    }
                }
            }
        });
    }
}

/// ★ **G5:GI 落到线性域**(HDR 路径)—— 间接光在**线性域**相加。
///
/// ★ 反照率代理 = **件反照率(线性)**(显示路径用的是"本像素的显示值" ⇒ 那是显示域的近似)。
///   ⇒ HDR 路径的 GI 与显示路径**不会逐像素相同**(预期内:这正是"显示域 → 线性域"的迁移)。
fn apply_gi_to_frame_linear(
    fb: &mut Framebuffer,
    indirect: &[[f64; 3]],
    gw: usize,
    gh: usize,
    part_albedo_linear: &[[f64; 3]],
) {
    let width = fb.width as usize;
    let mask_ref: &[u16] = &fb.mask;
    let count = fb.width * fb.height;
    if let Some(lin) = fb.lin.as_mut() {
        for y in 0..fb.height {
            for x in 0..width {
                let index = y * width + x;
                let mask = mask_ref[index];
                if mask == 0 {
                    continue;
                }
                let part_index = (mask - 1) as usize;
                let albedo = match part_albedo_linear.get(part_index) {
                    Some(value) => *value,
                    None => continue,
                };
                // 半分辨率格子的双线性(边缘用钳位)—— 与显示路径同一套。
                let fx = (x as f64) / 2.0 - 0.5;
                let fy = (y as f64) / 2.0 - 0.5;
                let x0 = (fx.floor() as i64).clamp(0, gw as i64 - 1) as usize;
                let y0c = (fy.floor() as i64).clamp(0, gh as i64 - 1) as usize;
                let x1 = (x0 + 1).min(gw - 1);
                let y1c = (y0c + 1).min(gh - 1);
                let tx = fx - x0 as f64;
                let ty = fy - y0c as f64;
                for channel in 0..3 {
                    let v = indirect[y0c * gw + x0][channel] * (1.0 - tx) * (1.0 - ty)
                        + indirect[y0c * gw + x1][channel] * tx * (1.0 - ty)
                        + indirect[y1c * gw + x0][channel] * (1.0 - tx) * ty
                        + indirect[y1c * gw + x1][channel] * tx * ty;
                    lin[index][channel] += v * albedo[channel];
                }
            }
        }
    }
    let _ = count;
}

/// ★ **多弹射路径追踪后处理**(G2)—— 只改 RGB(深度与掩码不动 ⇒ 反查链不破)。
///
/// ★ **它算的是什么**:主命中点的**间接辐亮度**(多弹射 · 命中面**带阴影** · 面积光 MIS 加权)
///   + 面积光在主命中点的**直接项**(NEE + MIS)。
///   —— **不含**方向光直接项与**环境项**:光栅化已经给过 ⇒ 不重复算(推导见
///   `docs/design/path-tracing-mis.md` §7)。
/// ★ **确定性**:样本序列由 `(像素坐标, 样本号, 盐)` 的固定哈希决定 ⇒ 同输入同输出;
///   逐像素独立 ⇒ **线程数不改结果**(按行带切分,与 GI 同一套路)。
/// ★ **增量在显示域相加**(与 §54 的 GI 同一口径)⇒ 不是严格的线性域合成(诚实边界)。
/// ★ **PT 的每像素增量**(线性域)—— 显示路径与线性路径(G5)**共用同一份采样**。
///
/// ★ 返回 `宽 × 高 × 3` 的**曝光后线性增量**(辐亮度)⇒ 显示路径把它换算成字节,
///   线性路径直接相加。
fn pt_increments(
    fb: &Framebuffer,
    camera: &Camera,
    basis: &Basis,
    scene: &cprime_pt::PtScene,
    params: &cprime_pt::PtParams,
    part_albedo: &[[f64; 3]],
    // ★ **G4:逐件的粗糙度/金属度**(镜面弹射用)。
    part_roughness: &[f64],
    part_metallic: &[f64],
    exposure: f64,
    salt: u64,
    threads: usize,
) -> Vec<f64> {
    if params.samples == 0 || scene.is_empty() {
        return Vec::new();
    }
    let width = fb.width as i64;
    let height = fb.height as i64;
    let cx = (fb.width as f64 - 1.0) / 2.0;
    let cy = (fb.height as f64 - 1.0) / 2.0;
    let focal_px = camera.focal_len_m / camera.pixel_size_m;
    // 屏幕坐标 → 世界坐标(与 SSAO / GI 同一套还原)。
    let reconstruct = |x: i64, y: i64, depth: i64| -> [f64; 3] {
        let z = depth as f64 / DEPTH_SCALE;
        let px = (x as f64 - cx) * z / focal_px;
        let py = (cy - y as f64) * z / focal_px;
        [
            basis.eye[0] + basis.right[0] * px + basis.up[0] * py + basis.forward[0] * z,
            basis.eye[1] + basis.right[1] * px + basis.up[1] * py + basis.forward[1] * z,
            basis.eye[2] + basis.right[2] * px + basis.up[2] * py + basis.forward[2] * z,
        ]
    };
    let samples = params.samples as u64;
    // ★ **G5**:每像素的**线性增量**(带曝光)—— 显示路径换算成字节,线性路径直接相加。
    let mut increments: Vec<f64> = vec![0.0; fb.width * fb.height * 3];
    // ★ **G1:分带并行** —— 每个像素只依赖它自己 ⇒ 线程数不改结果。
    {
        let row_bounds = cprime_parallel::band_bounds(fb.height, threads);
        let mask_ref: &[u16] = &fb.mask;
        let normal_ref: &[[f64; 3]] = &fb.normal;
        let depth_ref: &[i64] = &fb.depth;
        let inc_parts = cprime_parallel::split_by_bounds(&mut increments, &row_bounds, fb.width * 3);
        let mut tasks: Vec<(i64, i64, &mut [f64])> = Vec::with_capacity(inc_parts.len());
        {
            let mut iter = inc_parts.into_iter();
            for window in row_bounds.windows(2) {
                tasks.push((window[0] as i64, window[1] as i64, iter.next().expect("带数一致")));
            }
        }
        cprime_parallel::run_on_items(tasks, |(y0, y1, increments)| {
            for y in y0..y1 {
                for x in 0..width {
                    let index = (y * width + x) as usize;
                    let mask = mask_ref[index];
                    if mask == 0 {
                        continue;
                    }
                    let depth = depth_ref[index];
                    let normal = normal_ref[index];
                    if depth == i64::MAX || normal == [0.0, 0.0, 0.0] {
                        continue;
                    }
                    // ★ 掩码 = 件号 + 1 ⇒ 减一才是件下标。
                    let part_index = (mask - 1) as usize;
                    let albedo = match part_albedo.get(part_index) {
                        Some(albedo) => *albedo,
                        None => continue,
                    };
                    let roughness = part_roughness.get(part_index).copied().unwrap_or(0.5);
                    let metallic = part_metallic.get(part_index).copied().unwrap_or(0.0);
                    let point = reconstruct(x, y, depth);
                    // ★ 法线翻到**朝向相机**那一侧(与 `pt::face_ray` 同一口径:
                    //   背面也要接受间接光 —— 光栅化的直接光是"背面不参与",这里不同)。
                    let to_camera = [
                        basis.eye[0] - point[0],
                        basis.eye[1] - point[1],
                        basis.eye[2] - point[2],
                    ];
                    let length = (to_camera[0] * to_camera[0]
                        + to_camera[1] * to_camera[1]
                        + to_camera[2] * to_camera[2])
                        .sqrt();
                    if length <= 0.0 {
                        continue;
                    }
                    let view = [
                        to_camera[0] / length,
                        to_camera[1] / length,
                        to_camera[2] / length,
                    ];
                    let mut shading_normal = normal;
                    let n_dot_v = shading_normal[0] * view[0]
                        + shading_normal[1] * view[1]
                        + shading_normal[2] * view[2];
                    if n_dot_v > 0.0 {
                        shading_normal = [-shading_normal[0], -shading_normal[1], -shading_normal[2]];
                    }
                    // ★ 逐样本追路径 ⇒ 取平均(逐像素独立 ⇒ 与线程数无关)。
                    let mut sum = [0.0_f64; 3];
                    for sample in 0..samples {
                        let mut rng = cprime_pt::Rng::new(x as u64, y as u64, sample, salt);
                        let value = cprime_pt::indirect_at(
                            scene,
                            params,
                            point,
                            shading_normal,
                            view,
                            albedo,
                            roughness,
                            metallic,
                            &mut rng,
                        );
                        sum[0] += value[0];
                        sum[1] += value[1];
                        sum[2] += value[2];
                    }
                    let local = (((y - y0) as usize) * fb.width + x as usize) * 3;
                    for channel in 0..3 {
                        let mean = sum[channel] / samples as f64;
                        increments[local + channel] = mean * exposure;
                    }
                }
            }
        });
    }
    increments
}

/// ★ **PT 落到显示域**(旧路径)—— 逐字节不变。
fn apply_pt_to_frame(fb: &mut Framebuffer, increments: &[f64]) {
    let count = fb.width * fb.height;
    for index in 0..count {
        for channel in 0..3 {
            let offset = index * 3 + channel;
            let added = (increments[offset] * 255.0).round();
            let value = fb.rgb[offset] as f64 + added;
            fb.rgb[offset] = value.clamp(0.0, 255.0) as u8;
        }
    }
}

/// ★ **G5:PT 落到线性域**(HDR 路径)—— 增量在**线性域**相加(显示域相加会把高光吃掉)。
fn apply_pt_to_frame_linear(fb: &mut Framebuffer, increments: &[f64]) {
    let count = fb.width * fb.height;
    if let Some(lin) = fb.lin.as_mut() {
        for index in 0..count {
            for channel in 0..3 {
                lin[index][channel] += increments[index * 3 + channel];
            }
        }
    }
}

// ===========================================================================
// ★ **G4:材质族的后处理通道**(屏幕空间折射 / 次表面扩散 / 体积吸收)
// ===========================================================================

/// ★ **G4 的逐件材质参数**(从渲染绑定里抽出来)—— 后处理通道按**件号**索引。
fn part_fx_table(materials: &[Option<Material>]) -> Vec<Option<cprime_shade::MaterialFx>> {
    materials
        .iter()
        .map(|slot| slot.as_ref().map(|material| material.fx))
        .collect()
}

/// ★ **G4:屏幕空间折射**(透射材质)—— **只改 RGB**(深度与掩码一个字节不动)。
///
/// ★ 做法(逐像素独立 ⇒ 线程数不改结果):
///   ① 视线 `v` ⇒ 入射方向 `−v`;法线翻到**朝向相机**那侧(双面);
///   ② **折射**:`refract(−v, n, 1/ior)`;**全反射** ⇒ 只剩反射(不补透射);
///   ③ 沿折射方向在**世界空间**步进 ⇒ 每步投影到屏幕 ⇒ 找**第一个"几何在它后面"的像素**
///      ⇒ 那就是"玻璃后面看到的东西"(背景);
///   ④ 透射项 = 背景色 × **Beer 吸收**(沿介质里的路程)× (1 − F)。
///
/// ★ **诚实边界**:这是**屏幕空间**折射 ⇒ 屏幕外的背景看不到 ⇒ 兜底用**环境色**;
///   介质里的路程用"步进到离开该件剪影的距离"近似(不是精确的体内行程)。
/// ★ **折射的逐像素几何**(G5:显示路径与线性路径**共用同一份计算**)。
///
/// ★ 返回 `None` ⇒ 这个像素不参与折射(背景 / 退化法线 / 全反射)。
struct RefractionProbe {
    /// 命中的**背景像素下标**(屏幕空间折射看到的东西);`None` ⇒ 没命中 ⇒ 用环境色兜底。
    probe_index: Option<usize>,
    /// 菲涅耳反射率(视图角)。
    fresnel: f64,
    /// Beer–Lambert 透过率(介质里的路程)。
    beer: [f64; 3],
    /// 兜底的环境色(没命中背景时用)。
    env_fallback: [f64; 3],
}

/// ★ **折射几何**:法线 → 折射方向 → 屏幕空间步进 → 找到"玻璃后面"的像素。
#[allow(clippy::too_many_arguments)]
fn refraction_probe(
    index: usize,
    x: i64,
    y: i64,
    width: i64,
    height: i64,
    cx: f64,
    cy: f64,
    focal_px: f64,
    depth_ref: &[i64],
    mask_ref: &[u16],
    normal_ref: &[[f64; 3]],
    world_ref: &[[f64; 3]],
    basis: &Basis,
    fx: &cprime_shade::MaterialFx,
    env: Option<&cprime_shade::env::EnvMap>,
) -> Option<RefractionProbe> {
    let depth = depth_ref[index];
    let normal = normal_ref[index];
    if depth == i64::MAX || normal == [0.0, 0.0, 0.0] {
        return None;
    }
    let world = world_ref[index];
    let to_camera = sub(basis.eye, world);
    let length = (to_camera[0] * to_camera[0] + to_camera[1] * to_camera[1] + to_camera[2] * to_camera[2])
        .sqrt();
    if length <= 0.0 {
        return None;
    }
    let view = [
        to_camera[0] / length,
        to_camera[1] / length,
        to_camera[2] / length,
    ];
    // ★ 法线翻到**朝向相机**那侧(双面)⇒ 玻璃的背面也能折射。
    //   ⚠ **实测踩到的坑**:这里的判据方向反了(写成 `dot > 0` ⇒ 把已经朝向相机的
    //   法线又翻了回去)⇒ 折射方向指向相机背后 ⇒ 步进立刻出画 ⇒ 玻璃全黑。
    let mut n = normal;
    if dot(n, view) < 0.0 {
        n = [-n[0], -n[1], -n[2]];
    }
    // ★ **折射**(从空气进介质:eta = 1/ior)。
    let eta = 1.0 / fx.ior.max(1.0);
    let refracted = match cprime_shade::refract_direction([-view[0], -view[1], -view[2]], n, eta) {
        Some(direction) => direction,
        None => return None, // 全反射 ⇒ 只剩反射
    };
    // ★ 菲涅耳(视图角)⇒ 反射的那份。
    let fresnel = cprime_shade::dielectric_fresnel(dot(n, view), fx.ior);
    // ★ 步进:找"几何在步进点后面"的第一个像素。
    let mut found: Option<usize> = None;
    let mut path_in_medium = 0.0_f64;
    let mut travelled = 0.0_f64;
    // ★ 步进参数(固定 ⇒ 确定性):**固定步长 2 mm** · 最多 384 步 · 最远 1 m。
    //   ★ 为什么用固定步长:步长决定"折射位移"的**量化精度**(步长 × 像素密度);
    //   指数增长的步长在远处会粗到几十像素 ⇒ 位移就量不出来了。
    let step_size = 0.002_f64;
    let max_steps = 384;
    let max_distance = 1.0_f64;
    for _ in 0..max_steps {
        travelled += step_size;
        if travelled > max_distance {
            break;
        }
        let probe = [
            world[0] + refracted[0] * travelled,
            world[1] + refracted[1] * travelled,
            world[2] + refracted[2] * travelled,
        ];
        let camera_point = basis.to_camera(probe);
        if camera_point[2] <= 1.0e-6 {
            break;
        }
        let screen_x = cx + focal_px * camera_point[0] / camera_point[2];
        let screen_y = cy - focal_px * camera_point[1] / camera_point[2];
        if screen_x < 0.0 || screen_y < 0.0 {
            break;
        }
        let px = screen_x as i64;
        let py = screen_y as i64;
        if px >= width || py >= height {
            break;
        }
        let probe_index = (py * width + px) as usize;
        let probe_depth = depth_ref[probe_index];
        // ★ **离开本件的剪影** ⇒ 大致就是"走出介质"的位置(Beer 路程的近似)。
        if mask_ref[probe_index] != mask_ref[index] && path_in_medium == 0.0 {
            path_in_medium = travelled;
        }
        // ★ **命中判据**:步进点已经**越过**了背景几何 ⇒ 那里就是"玻璃后面"。
        if probe_depth != i64::MAX && camera_point[2] * DEPTH_SCALE > probe_depth as f64 + 1.0 {
            found = Some(probe_index);
            break;
        }
    }
    let path = if path_in_medium > 0.0 {
        path_in_medium
    } else {
        travelled
    };
    // ★ **Beer–Lambert**:介质里的吸收(染色玻璃)。
    let beer = cprime_shade::beer_transmittance(fx.absorption, path);
    let env_fallback = match env {
        Some(map) => map.specular(refracted, 0.0),
        None => [0.0, 0.0, 0.0],
    };
    Some(RefractionProbe {
        probe_index: found,
        fresnel,
        beer,
        env_fallback,
    })
}

/// ★ **G4:屏幕空间折射**(透射材质)—— **只改 RGB**(深度与掩码一个字节不动)。
///
/// ★ 做法(逐像素独立 ⇒ 线程数不改结果):
///   ① 视线 `v` ⇒ 入射方向 `−v`;法线翻到**朝向相机**那侧(双面);
///   ② **折射**:`refract(−v, n, 1/ior)`;**全反射** ⇒ 只剩反射(不补透射);
///   ③ 沿折射方向在**世界空间**步进 ⇒ 每步投影到屏幕 ⇒ 找**第一个"几何在它后面"的像素**
///      ⇒ 那就是"玻璃后面看到的东西"(背景);
///   ④ 透射项 = 背景色 × **Beer 吸收**(沿介质里的路程)× (1 − F)。
///
/// ★ **诚实边界**:这是**屏幕空间**折射 ⇒ 屏幕外的背景看不到 ⇒ 兜底用**环境色**;
///   介质里的路程用"步进到离开该件剪影的距离"近似(不是精确的体内行程)。
///
/// ★ **G5**:`linear = true` ⇒ 同样的几何,但**在线性域合成**(背景取线性颜色)。
fn apply_refraction_to_frame(
    fb: &mut Framebuffer,
    background: &Framebuffer,
    camera: &Camera,
    basis: &Basis,
    part_fx: &[Option<cprime_shade::MaterialFx>],
    env: Option<&cprime_shade::env::EnvMap>,
    threads: usize,
    linear: bool,
) {
    // ★ 没有透射材质 ⇒ 整段跳过(缺省即不变 ⇒ 证据轨一个字节都不动)。
    let has_transmission = part_fx
        .iter()
        .any(|slot| slot.map(|fx| fx.transmission > 0.0).unwrap_or(false));
    if !has_transmission {
        return;
    }
    let width = fb.width as i64;
    let height = fb.height as i64;
    let cx = (fb.width as f64 - 1.0) / 2.0;
    let cy = (fb.height as f64 - 1.0) / 2.0;
    let focal_px = camera.focal_len_m / camera.pixel_size_m;
    let row_bounds = cprime_parallel::band_bounds(fb.height, threads);
    let mask_ref: &[u16] = &fb.mask;
    let normal_ref: &[[f64; 3]] = &fb.normal;
    let world_ref: &[[f64; 3]] = &fb.world;
    // ★ **背景帧**(没有透射件的那一遍)的深度与颜色 —— 折射要看的"玻璃后面"就是它。
    let depth_ref: &[i64] = &background.depth;
    // ★ **折射要读"别的像素"**(背景可能在别的行带里)⇒ 先给整帧拍个快照,
    //   算进另一个缓冲,最后整帧拷回(⇒ 每个像素只看快照 ⇒ 线程数不改结果)。
    if linear {
        // ★ **G5:线性域** —— 快照是线性的;透射项取背景的**线性**颜色。
        let source: Vec<[f64; 3]> = fb.lin.clone().unwrap_or_default();
        let background_lin: Vec<[f64; 3]> = background.lin.clone().unwrap_or_default();
        let mut output: Vec<[f64; 3]> = source.clone();
        let parts = cprime_parallel::split_by_bounds(&mut output, &row_bounds, fb.width);
        let mut tasks: Vec<(i64, i64, &mut [[f64; 3]])> = Vec::with_capacity(parts.len());
        {
            let mut iter = parts.into_iter();
            for window in row_bounds.windows(2) {
                tasks.push((window[0] as i64, window[1] as i64, iter.next().expect("带数一致")));
            }
        }
        cprime_parallel::run_on_items(tasks, |(y0, y1, out)| {
            for y in y0..y1 {
                for x in 0..width {
                    let index = (y * width + x) as usize;
                    let mask = mask_ref[index];
                    if mask == 0 {
                        continue;
                    }
                    let part_index = (mask - 1) as usize;
                    let fx = match part_fx.get(part_index).and_then(|slot| *slot) {
                        Some(fx) => fx,
                        None => continue,
                    };
                    if fx.transmission <= 0.0 {
                        continue;
                    }
                    let probe = match refraction_probe(
                        index,
                        x,
                        y,
                        width,
                        height,
                        cx,
                        cy,
                        focal_px,
                        depth_ref,
                        mask_ref,
                        normal_ref,
                        world_ref,
                        basis,
                        &fx,
                        env,
                    ) {
                        Some(probe) => probe,
                        None => continue,
                    };
                    let transmitted = match probe.probe_index {
                        Some(probe_index) => background_lin[probe_index],
                        None => probe.env_fallback,
                    };
                    let local = (((y - y0) as usize) * width as usize + x as usize);
                    for channel in 0..3 {
                        let value = source[local][channel]
                            + (1.0 - probe.fresnel) * probe.beer[channel] * transmitted[channel];
                        out[local][channel] = value.max(0.0);
                    }
                }
            }
        });
        if let Some(lin) = fb.lin.as_mut() {
            lin.copy_from_slice(&output);
        }
        return;
    }
    let background_ref: &[u8] = &background.rgb;
    let source: Vec<u8> = fb.rgb.clone();
    let source_ref: &[u8] = &source;
    let mut output: Vec<u8> = source.clone();
    let rgb_parts = cprime_parallel::split_by_bounds(&mut output, &row_bounds, fb.width * 3);
    let mut tasks: Vec<(i64, i64, &mut [u8])> = Vec::with_capacity(rgb_parts.len());
    {
        let mut iter = rgb_parts.into_iter();
        for window in row_bounds.windows(2) {
            tasks.push((window[0] as i64, window[1] as i64, iter.next().expect("带数一致")));
        }
    }
    cprime_parallel::run_on_items(tasks, |(y0, y1, rgb)| {
        for y in y0..y1 {
            for x in 0..width {
                let index = (y * width + x) as usize;
                let mask = mask_ref[index];
                if mask == 0 {
                    continue;
                }
                let part_index = (mask - 1) as usize;
                let fx = match part_fx.get(part_index).and_then(|slot| *slot) {
                    Some(fx) => fx,
                    None => continue,
                };
                if fx.transmission <= 0.0 {
                    continue;
                }
                let probe = match refraction_probe(
                    index,
                    x,
                    y,
                    width,
                    height,
                    cx,
                    cy,
                    focal_px,
                    depth_ref,
                    mask_ref,
                    normal_ref,
                    world_ref,
                    basis,
                    &fx,
                    env,
                ) {
                    Some(probe) => probe,
                    None => continue,
                };
                // ★ 透射项:命中屏幕里的背景 ⇒ 用它的颜色;没命中 ⇒ 用环境色兜底。
                let transmitted = match probe.probe_index {
                    Some(probe_index) => {
                        // ★ 背景帧的颜色(那里才是"玻璃后面看到的东西")。
                        let offset = probe_index * 3;
                        [
                            background_ref[offset] as f64 / 255.0,
                            background_ref[offset + 1] as f64 / 255.0,
                            background_ref[offset + 2] as f64 / 255.0,
                        ]
                    }
                    None => probe.env_fallback,
                };
                // ★ 合成:反射(已在帧里)+ 透射(1 − F)× Beer。
                //   ⚠ **写回用"带内偏移"**(`y − y0`)—— 分带并行时切片是**带内**的
                //   (用全局下标 ⇒ 越界 panic —— 实测踩到:statistical 模式直接崩)。
                let offset = index * 3;
                let local = (((y - y0) as usize) * width as usize + x as usize) * 3;
                for channel in 0..3 {
                    let value = source_ref[offset + channel] as f64 / 255.0
                        + (1.0 - probe.fresnel) * probe.beer[channel] * transmitted[channel];
                    let byte = (value * 255.0).round();
                    rgb[local + channel] = if byte <= 0.0 {
                        0
                    } else if byte >= 255.0 {
                        255
                    } else {
                        byte as u8
                    };
                }
            }
        }
    });
    // ★ 拷回整帧(折射只改 RGB ⇒ 深度与掩码不动)。
    fb.rgb.copy_from_slice(&output);
}

/// ★ **G4:次表面的屏幕空间扩散**(★ **近似**,不是真 BSSRDF 解)—— 只改 RGB。
///
/// ★ 做法:
///   ① 对"有 SSS 的件"的像素做**可分离的盒式模糊**(三遍 ⇒ 高斯近似);
///   ② 同时模糊**覆盖度**(该件在邻域里的占比)⇒ 轮廓附近覆盖度 < 1;
///   ③ 输出 = mix(原色, 模糊色, `sss 强度 × (1 − 覆盖度)`)
///      ⇒ 轮廓附近把**背景色**掺进来 ⇒ 读起来就是"边缘透光"。
///
/// ★ **诚实边界**:这是**屏幕空间**的扩散 —— ① 不是真 BSSRDF(没有多次散射的解析解);
///   ② 模糊半径按**屏幕像素**算(不是世界尺度)⇒ 换分辨率会改变观感。
fn apply_sss_to_frame(
    fb: &mut Framebuffer,
    part_fx: &[Option<cprime_shade::MaterialFx>],
    world_per_px_per_m: f64,
    threads: usize,
) {
    let has_sss = part_fx
        .iter()
        .any(|slot| slot.map(|fx| fx.sss > 0.0).unwrap_or(false));
    if !has_sss {
        return;
    }
    let width = fb.width;
    let height = fb.height;
    // ★ 逐件的扩散半径(像素)= `sss_radius`(米)÷ 每像素对应的米数。
    let mut radius_by_part: Vec<usize> = vec![0; part_fx.len()];
    let mut strength_by_part: Vec<f64> = vec![0.0; part_fx.len()];
    for (index, slot) in part_fx.iter().enumerate() {
        if let Some(fx) = slot {
            if fx.sss > 0.0 {
                let pixels = (fx.sss_radius / world_per_px_per_m.max(1.0e-9)).round() as usize;
                radius_by_part[index] = pixels.clamp(1, 32);
                strength_by_part[index] = fx.sss.clamp(0.0, 1.0);
            }
        }
    }
    // ★ 覆盖度:SSS 像素 = 1,其它 = 0。
    let mut coverage = vec![0.0_f64; width * height];
    let mut sss_pixel = vec![false; width * height];
    for index in 0..width * height {
        let mask = fb.mask[index];
        if mask == 0 {
            continue;
        }
        let part_index = (mask - 1) as usize;
        if strength_by_part.get(part_index).copied().unwrap_or(0.0) > 0.0 {
            coverage[index] = 1.0;
            sss_pixel[index] = true;
        }
    }
    if !sss_pixel.iter().any(|flag| *flag) {
        return;
    }
    // ★ **盒式模糊**(三遍 ⇒ 高斯近似);半径取"最大的那个 SSS 件"⇒ 一次算完。
    let radius = radius_by_part
        .iter()
        .copied()
        .max()
        .unwrap_or(1)
        .max(1);
    let blurred_rgb = box_blur_rgb(&fb.rgb, width, height, radius);
    let blurred_coverage = box_blur_scalar(&coverage, width, height, radius);
    let row_bounds = cprime_parallel::band_bounds(fb.height, threads);
    let mask_ref: &[u16] = &fb.mask;
    let rgb_parts = cprime_parallel::split_by_bounds(&mut fb.rgb, &row_bounds, fb.width * 3);
    let mut tasks: Vec<(i64, i64, &mut [u8])> = Vec::with_capacity(rgb_parts.len());
    {
        let mut iter = rgb_parts.into_iter();
        for window in row_bounds.windows(2) {
            tasks.push((window[0] as i64, window[1] as i64, iter.next().expect("带数一致")));
        }
    }
    let sss_ref = &sss_pixel;
    let coverage_ref = &blurred_coverage;
    let blurred_ref = &blurred_rgb;
    cprime_parallel::run_on_items(tasks, |(y0, y1, rgb)| {
        for y in y0..y1 {
            for x in 0..width {
                let index = (y as usize) * width + (x as usize);
                if !sss_ref[index] {
                    continue;
                }
                let mask = mask_ref[index];
                let part_index = (mask - 1) as usize;
                let strength = strength_by_part.get(part_index).copied().unwrap_or(0.0);
                if strength <= 0.0 {
                    continue;
                }
                // ★ 边缘因子 = 邻域里"不是本件"的比例(覆盖度的补)。
                let edge = (1.0 - coverage_ref[index]).clamp(0.0, 1.0);
                let weight = (strength * edge).clamp(0.0, 1.0);
                if weight <= 0.0 {
                    continue;
                }
                let offset = index * 3;
                // ⚠ **带内偏移**(分带并行时切片是带内的)。
                let local = (((y - y0) as usize) * width + x as usize) * 3;
                for channel in 0..3 {
                    let original = rgb[local + channel] as f64;
                    let blurred = blurred_ref[offset + channel] as f64;
                    let value = original * (1.0 - weight) + blurred * weight;
                    rgb[local + channel] = value.round().clamp(0.0, 255.0) as u8;
                }
            }
        }
    });
}

/// ★ **G5:SSS 落到线性域**(HDR 路径)—— 扩散在**线性域**做。
///
/// ★ 与显示路径的差别:① 模糊的是**线性**颜色(不是色调映射后的字节);
///   ② 混合不做量化(显示路径要落回 8bit ⇒ 必然丢精度)。
fn apply_sss_to_frame_linear(
    fb: &mut Framebuffer,
    part_fx: &[Option<cprime_shade::MaterialFx>],
    world_per_px_per_m: f64,
) {
    let has_sss = part_fx
        .iter()
        .any(|slot| slot.map(|fx| fx.sss > 0.0).unwrap_or(false));
    if !has_sss {
        return;
    }
    let width = fb.width;
    let height = fb.height;
    let mut radius_by_part: Vec<usize> = vec![0; part_fx.len()];
    let mut strength_by_part: Vec<f64> = vec![0.0; part_fx.len()];
    for (index, slot) in part_fx.iter().enumerate() {
        if let Some(fx) = slot {
            if fx.sss > 0.0 {
                let pixels = (fx.sss_radius / world_per_px_per_m.max(1.0e-9)).round() as usize;
                radius_by_part[index] = pixels.clamp(1, 32);
                strength_by_part[index] = fx.sss.clamp(0.0, 1.0);
            }
        }
    }
    let mut coverage = vec![0.0_f64; width * height];
    let mut sss_pixel = vec![false; width * height];
    for index in 0..width * height {
        let mask = fb.mask[index];
        if mask == 0 {
            continue;
        }
        let part_index = (mask - 1) as usize;
        if strength_by_part.get(part_index).copied().unwrap_or(0.0) > 0.0 {
            coverage[index] = 1.0;
            sss_pixel[index] = true;
        }
    }
    if !sss_pixel.iter().any(|flag| *flag) {
        return;
    }
    let radius = radius_by_part
        .iter()
        .copied()
        .max()
        .unwrap_or(1)
        .max(1);
    let blurred_coverage = box_blur_scalar(&coverage, width, height, radius);
    // ★ **线性颜色的盒式模糊**(与显示路径同一套核 ⇒ 观感一致)。
    let flat: Vec<f64> = match fb.lin.as_ref() {
        Some(lin) => lin.iter().flat_map(|value| value.iter().copied()).collect(),
        None => return,
    };
    let blurred = box_blur_rgb_f64(&flat, width, height, radius);
    if let Some(lin) = fb.lin.as_mut() {
        for y in 0..height {
            for x in 0..width {
                let index = y * width + x;
                if !sss_pixel[index] {
                    continue;
                }
                let part_index = (fb.mask[index] - 1) as usize;
                let strength = strength_by_part.get(part_index).copied().unwrap_or(0.0);
                if strength <= 0.0 {
                    continue;
                }
                let edge = (1.0 - blurred_coverage[index]).clamp(0.0, 1.0);
                let weight = (strength * edge).clamp(0.0, 1.0);
                if weight <= 0.0 {
                    continue;
                }
                for channel in 0..3 {
                    let original = lin[index][channel];
                    let value = original * (1.0 - weight) + blurred[index * 3 + channel] * weight;
                    lin[index][channel] = value.max(0.0);
                }
            }
        }
    }
}

/// ★ **G5:线性缓冲的盒式模糊**(SSS 用)—— 同一套模糊核,但**不量化**。
fn box_blur_rgb_f64(rgb: &[f64], width: usize, height: usize, radius: usize) -> Vec<f64> {
    let mut buffer = rgb.to_vec();
    for _ in 0..3 {
        box_blur_pass(&mut buffer, width, height, radius, true);
        box_blur_pass(&mut buffer, width, height, radius, false);
    }
    buffer
}

/// ★ **盒式模糊**(沿 x 与 y 各一遍)—— 三遍盒式 ≈ 高斯。
fn box_blur_rgb(rgb: &[u8], width: usize, height: usize, radius: usize) -> Vec<u8> {
    let mut buffer = vec![0.0_f64; width * height * 3];
    for index in 0..width * height {
        for channel in 0..3 {
            buffer[index * 3 + channel] = rgb[index * 3 + channel] as f64;
        }
    }
    for _ in 0..3 {
        box_blur_pass(&mut buffer, width, height, radius, true);
        box_blur_pass(&mut buffer, width, height, radius, false);
    }
    buffer
        .iter()
        .map(|value| value.round().clamp(0.0, 255.0) as u8)
        .collect()
}

/// ★ **盒式模糊**(标量版:覆盖度)。
fn box_blur_scalar(values: &[f64], width: usize, height: usize, radius: usize) -> Vec<f64> {
    let mut buffer = values.to_vec();
    for _ in 0..3 {
        box_blur_pass_scalar(&mut buffer, width, height, radius, true);
        box_blur_pass_scalar(&mut buffer, width, height, radius, false);
    }
    buffer
}

/// ★ 一遍盒式模糊(沿 x 或 y;`horizontal` = true ⇒ 沿 x)。
fn box_blur_pass(buffer: &mut [f64], width: usize, height: usize, radius: usize, horizontal: bool) {
    let mut out = vec![0.0_f64; buffer.len()];
    let window = (radius * 2 + 1) as f64;
    for y in 0..height {
        for x in 0..width {
            let mut sum = [0.0_f64; 3];
            for offset in -(radius as isize)..=(radius as isize) {
                let (sx, sy) = if horizontal {
                    ((x as isize + offset).clamp(0, width as isize - 1) as usize, y)
                } else {
                    (x, (y as isize + offset).clamp(0, height as isize - 1) as usize)
                };
                let index = sy * width + sx;
                for channel in 0..3 {
                    sum[channel] += buffer[index * 3 + channel];
                }
            }
            let index = y * width + x;
            for channel in 0..3 {
                out[index * 3 + channel] = sum[channel] / window;
            }
        }
    }
    buffer.copy_from_slice(&out);
}

/// ★ 一遍盒式模糊(标量;沿 x 或 y)。
fn box_blur_pass_scalar(
    buffer: &mut [f64],
    width: usize,
    height: usize,
    radius: usize,
    horizontal: bool,
) {
    let mut out = vec![0.0_f64; buffer.len()];
    let window = (radius * 2 + 1) as f64;
    for y in 0..height {
        for x in 0..width {
            let mut sum = 0.0_f64;
            for offset in -(radius as isize)..=(radius as isize) {
                let (sx, sy) = if horizontal {
                    ((x as isize + offset).clamp(0, width as isize - 1) as usize, y)
                } else {
                    (x, (y as isize + offset).clamp(0, height as isize - 1) as usize)
                };
                sum += buffer[sy * width + sx];
            }
            out[y * width + x] = sum / window;
        }
    }
    buffer.copy_from_slice(&out);
}

/// ★ **G4:均质介质的体积吸收**(Beer 定律)—— 只改 RGB。
///
/// 透射率 `exp(−σ_a·d)` ⇒ 沿视线把颜色按**距离**衰减(空气透视 / 雾)。
///
/// ★ **诚实边界**:只覆盖**均质介质**(σ_a 沿整条视线恒定)⇒
///   **完整参与介质**(散射 + 非均匀密度)留后续。
fn apply_volume_absorption_to_frame(
    fb: &mut Framebuffer,
    basis: &Basis,
    sigma_a: [f64; 3],
    threads: usize,
) {
    if sigma_a[0] <= 0.0 && sigma_a[1] <= 0.0 && sigma_a[2] <= 0.0 {
        return; // 缺省即不变
    }
    let width = fb.width;
    let row_bounds = cprime_parallel::band_bounds(fb.height, threads);
    let mask_ref: &[u16] = &fb.mask;
    let world_ref: &[[f64; 3]] = &fb.world;
    let rgb_parts = cprime_parallel::split_by_bounds(&mut fb.rgb, &row_bounds, fb.width * 3);
    let mut tasks: Vec<(i64, i64, &mut [u8])> = Vec::with_capacity(rgb_parts.len());
    {
        let mut iter = rgb_parts.into_iter();
        for window in row_bounds.windows(2) {
            tasks.push((window[0] as i64, window[1] as i64, iter.next().expect("带数一致")));
        }
    }
    cprime_parallel::run_on_items(tasks, |(y0, y1, rgb)| {
        for y in y0..y1 {
            for x in 0..width {
                let index = (y as usize) * width + (x as usize);
                if mask_ref[index] == 0 {
                    continue;
                }
                let world = world_ref[index];
                let delta = sub(world, basis.eye);
                let distance = (delta[0] * delta[0] + delta[1] * delta[1] + delta[2] * delta[2])
                    .sqrt();
                let beer = cprime_shade::beer_transmittance(sigma_a, distance);
                let offset = index * 3;
                // ⚠ **带内偏移**(分带并行时切片是带内的)。
                let local = (((y - y0) as usize) * width + x as usize) * 3;
                for channel in 0..3 {
                    let value = rgb[local + channel] as f64 * beer[channel];
                    rgb[local + channel] = value.round().clamp(0.0, 255.0) as u8;
                }
            }
        }
    });
}

/// ★ **G5:体积吸收落到线性域**(HDR 路径)—— Beer–Lambert 乘在线性辐亮度上。
///
/// ★ 显示路径乘的是**色调映射之后**的字节(雾会把暗部压死)⇒ 这里才是物理口径。
fn apply_volume_absorption_to_frame_linear(
    fb: &mut Framebuffer,
    basis: &Basis,
    sigma_a: [f64; 3],
) {
    if sigma_a[0] <= 0.0 && sigma_a[1] <= 0.0 && sigma_a[2] <= 0.0 {
        return; // 缺省即不变
    }
    let width = fb.width;
    let height = fb.height;
    let mask_ref: &[u16] = &fb.mask;
    let world_ref: &[[f64; 3]] = &fb.world;
    if let Some(lin) = fb.lin.as_mut() {
        for y in 0..height {
            for x in 0..width {
                let index = y * width + x;
                if mask_ref[index] == 0 {
                    continue;
                }
                let world = world_ref[index];
                let delta = sub(world, basis.eye);
                let distance =
                    (delta[0] * delta[0] + delta[1] * delta[1] + delta[2] * delta[2]).sqrt();
                let beer = cprime_shade::beer_transmittance(sigma_a, distance);
                for channel in 0..3 {
                    lin[index][channel] *= beer[channel];
                }
            }
        }
    }
}

/// ★ **装配路径追踪场景**(G2):几何 + 逐面反照率 + **发光体**。
///
/// ★ **几何与 GI 用同一份收集口径**(同样的件、同样的三角面)⇒ PT 与 GI 看到的机器一样。
/// ★ **发光体**:材质 DSL 的 `base.emission` 声明 ⇒ 该件变成**真实面光源**
///   (不再是"方向光的角直径"近似)⇒ 面积光可以**显式采样 + MIS 加权**。
/// ★ **一个件 = 一个光源组**:MIS 的光源侧密度里有 `N_L · A_L`(`A_L` = 该组的总面积);
///   若按三角面当光源 ⇒ 光源个数随面数爆炸 ⇒ 每次采样只命中极小一块 ⇒ 方差爆炸。
///
/// ★ 返回 `(场景, 每个件的线性反照率)` —— 后者给主命中点用(按掩码的件号索引)。
fn build_pt_scene(
    parts: &[Part],
    materials: &[Option<Material>],
    details: &[Detail],
    geometry: Geometry,
    cylinder_size: CylinderSize,
    management: cprime_shade::ColorManagement,
) -> (
    cprime_pt::PtScene,
    Vec<[f64; 3]>,
    Vec<f64>,
    Vec<f64>,
) {
    let mut scene = cprime_pt::PtScene::empty();
    let mut part_albedo: Vec<[f64; 3]> = Vec::with_capacity(parts.len());
    // ★ **G4:逐件的粗糙度/金属度** ⇒ 路径追踪的镜面弹射用。
    let mut part_roughness: Vec<f64> = Vec::with_capacity(parts.len());
    let mut part_metallic: Vec<f64> = Vec::with_capacity(parts.len());
    for (index, part) in parts.iter().enumerate() {
        // ★ 反照率 = 件的漆色(按色彩管理解码成线性)⇒ 与光栅化的光照数学同一域。
        //   (诚实的近似:不吃逐像素贴图/细节层 —— 记进诚实边界。)
        let albedo = [
            management.decode(part.color[0]),
            management.decode(part.color[1]),
            management.decode(part.color[2]),
        ];
        part_albedo.push(albedo);
        // ★ **G4**:材质的粗糙度/金属度(没有材质 ⇒ 中性值)。
        let material = materials.get(index).and_then(|slot| slot.as_ref());
        let roughness = material.map(|m| m.roughness.clamp(0.04, 1.0)).unwrap_or(0.5);
        let metallic = material.map(|m| m.metallic.clamp(0.0, 1.0)).unwrap_or(0.0);
        part_roughness.push(roughness);
        part_metallic.push(metallic);
        let emission = materials
            .get(index)
            .and_then(|slot| slot.as_ref())
            .and_then(|material| material.emission)
            .unwrap_or([0.0, 0.0, 0.0]);
        let emissive = emission[0] > 0.0 || emission[1] > 0.0 || emission[2] > 0.0;
        let mut emitter_triangles: Vec<usize> = Vec::new();
        for triangle in part.triangles_with(geometry, cylinder_size) {
            scene.push_with_material(
                Tri::new(triangle[0], triangle[1], triangle[2]),
                albedo,
                emission,
                roughness,
                metallic,
            );
            if emissive {
                emitter_triangles.push(scene.albedo.len() - 1);
            }
        }
        for detail in details.iter().filter(|detail| detail.host == part.part_id) {
            for triangle in detail_triangles(detail, part.center) {
                scene.push_with_material(
                    Tri::new(triangle[0], triangle[1], triangle[2]),
                    albedo,
                    emission,
                    roughness,
                    metallic,
                );
                if emissive {
                    emitter_triangles.push(scene.albedo.len() - 1);
                }
            }
        }
        if !emitter_triangles.is_empty() {
            let area: f64 = emitter_triangles
                .iter()
                .map(|&index| {
                    cprime_pt::PtScene::triangle_area(index, &scene.geometry.triangles)
                })
                .sum();
            scene.emitters.push(cprime_pt::Emitter {
                id: part.part_id.clone(),
                triangles: emitter_triangles,
                area,
                radiance: emission,
            });
        }
    }
    scene.emitter_count = scene.emitters.len();
    // ★ 建 BVH ⇒ 路径追踪的每条射线都走空间加速结构(G1 的红利)。
    scene.build_bvh();
    (scene, part_albedo, part_roughness, part_metallic)
}

/// ★ **SSAO 系数**(逐像素)—— 显示路径与线性路径(G5)**共用同一份计算**。
///
/// ★ 返回值 = 遮蔽后的可见度(1.0 = 不变)。抽出来是为了让 HDR 路径复用同一份采样。
fn ssao_factors(
    fb: &Framebuffer,
    camera: &Camera,
    basis: &Basis,
    samples: u32,
    strength: f64,
    radius_world: f64,
    threads: usize,
) -> Vec<f64> {
    if samples == 0 {
        return vec![1.0; fb.width * fb.height];
    }
    let width = fb.width as i64;
    let height = fb.height as i64;
    let cx = (fb.width as f64 - 1.0) / 2.0;
    let cy = (fb.height as f64 - 1.0) / 2.0;
    let focal_px = camera.focal_len_m / camera.pixel_size_m;
    // 屏幕坐标 → 世界坐标(用深度里的相机空间 z)。
    let reconstruct = |x: i64, y: i64, depth: i64| -> [f64; 3] {
        let z = depth as f64 / DEPTH_SCALE;
        let px = (x as f64 - cx) * z / focal_px;
        let py = (cy - y as f64) * z / focal_px;
        [
            basis.eye[0] + basis.right[0] * px + basis.up[0] * py + basis.forward[0] * z,
            basis.eye[1] + basis.right[1] * px + basis.up[1] * py + basis.forward[1] * z,
            basis.eye[2] + basis.right[2] * px + basis.up[2] * py + basis.forward[2] * z,
        ]
    };
    // 世界点 → 屏幕坐标(相机空间)。
    let project = |world: [f64; 3]| -> Option<(i64, i64, f64)> {
        let p = basis.to_camera(world);
        if !(p[2].is_finite() && p[2] > 0.0) {
            return None;
        }
        Some((
            (cx + focal_px * p[0] / p[2]).round() as i64,
            (cy - focal_px * p[1] / p[2]).round() as i64,
            p[2],
        ))
    };
    let golden = std::f64::consts::TAU * (3.0 - 5.0_f64.sqrt()) / 2.0; // 黄金角
    let mut factors: Vec<f64> = vec![1.0; fb.width * fb.height];
    // ★ **G1:分带并行** —— 逐像素独立(只读深度/法线)⇒ 线程数不改结果。
    let row_bounds = cprime_parallel::band_bounds(height as usize, threads);
    let depth_ref: &[i64] = &fb.depth;
    let normal_ref: &[[f64; 3]] = &fb.normal;
    let factor_parts = cprime_parallel::split_by_bounds(&mut factors, &row_bounds, width as usize);
    let mut tasks: Vec<(i64, i64, &mut [f64])> = Vec::with_capacity(factor_parts.len());
    {
        let mut iter = factor_parts.into_iter();
        for window in row_bounds.windows(2) {
            tasks.push((window[0] as i64, window[1] as i64, iter.next().expect("带数一致")));
        }
    }
    cprime_parallel::run_on_items(tasks, |(y0, y1, out)| {
    for y in y0..y1 {
        for x in 0..width {
            let index = (y * width + x) as usize;
            // ★ 带内偏移 = 全局像素号 − 带的起始行号 × 行宽(别把 x 也减掉!).
            let local = (index - (y0 as usize * width as usize)) as usize;
            let normal = normal_ref[index];
            let depth = depth_ref[index];
            if depth == i64::MAX || normal == [0.0, 0.0, 0.0] {
                continue; // 背景 ⇒ 不遮蔽(系数保持 1.0)
            }
            let point = reconstruct(x, y, depth);
            // ★ **切空间基**(围绕法线)⇒ 采样方向在**半球**里。
            let tangent = if normal[0].abs() < 0.9 {
                normalize(cross(normal, [1.0, 0.0, 0.0])).unwrap_or([1.0, 0.0, 0.0])
            } else {
                normalize(cross(normal, [0.0, 1.0, 0.0])).unwrap_or([0.0, 1.0, 0.0])
            };
            let bitangent = cross(normal, tangent);
            let mut occluded = 0u32;
            let mut counted = 0u32;
            for sample in 0..samples {
                let t = (sample as f64 + 0.5) / samples as f64;
                let angle = sample as f64 * golden;
                let radius = radius_world * t.sqrt();
                // 半球方向:法线方向 + 切平面上的偏移。
                let direction = [
                    normal[0] * (1.0 - 0.35 * t)
                        + (tangent[0] * angle.cos() + bitangent[0] * angle.sin()) * 0.35 * t,
                    normal[1] * (1.0 - 0.35 * t)
                        + (tangent[1] * angle.cos() + bitangent[1] * angle.sin()) * 0.35 * t,
                    normal[2] * (1.0 - 0.35 * t)
                        + (tangent[2] * angle.cos() + bitangent[2] * angle.sin()) * 0.35 * t,
                ];
                let direction = normalize(direction).unwrap_or([0.0, 0.0, 1.0]);
                let sample_point = [
                    point[0] + direction[0] * radius,
                    point[1] + direction[1] * radius,
                    point[2] + direction[2] * radius,
                ];
                let (sx, sy, sample_z) = match project(sample_point) {
                    Some(value) => value,
                    None => continue,
                };
                if sx < 0 || sy < 0 || sx >= width || sy >= height {
                    continue;
                }
                let stored = depth_ref[(sy * width + sx) as usize];
                if stored == i64::MAX {
                    continue; // 背景
                }
                counted += 1;
                let stored_z = stored as f64 / DEPTH_SCALE;
                // ★ 采样点的"应有深度"比**实际存着的深度**更近 ⇒ 中间有东西挡着。
                if stored_z < sample_z - 1.0e-4 {
                    occluded += 1;
                }
            }
            let occlusion = if counted > 0 {
                occluded as f64 / counted as f64
            } else {
                0.0
            };
            let ao = (1.0 - strength * occlusion).clamp(0.0, 1.0);
            // ★ `local` 是**像素**偏移(不是字节偏移)⇒ 直接用。
            out[local] = ao;
        }
    }
    });
    factors
}

/// ★ **SSAO 落到显示域**(旧路径)—— 逐字节不变。
fn apply_ssao(
    fb: &mut Framebuffer,
    camera: &Camera,
    basis: &Basis,
    samples: u32,
    strength: f64,
    radius_world: f64,
    threads: usize,
) {
    if samples == 0 {
        return;
    }
    let factors = ssao_factors(fb, camera, basis, samples, strength, radius_world, threads);
    let width = fb.width as usize;
    let mut shaded: Vec<u8> = vec![0; fb.rgb.len()];
    for index in 0..width * fb.height {
        let ao = factors[index];
        for channel in 0..3 {
            let value = (fb.rgb[index * 3 + channel] as f64 * ao).round();
            shaded[index * 3 + channel] = value.clamp(0.0, 255.0) as u8;
        }
    }
    fb.rgb = shaded;
}

/// ★ **G5:SSAO 落到线性域**(HDR 路径)—— 遮蔽乘在线性辐亮度上(能量账才对)。
fn apply_ssao_linear(
    fb: &mut Framebuffer,
    camera: &Camera,
    basis: &Basis,
    samples: u32,
    strength: f64,
    radius_world: f64,
    threads: usize,
) {
    if samples == 0 {
        return;
    }
    let factors = ssao_factors(fb, camera, basis, samples, strength, radius_world, threads);
    let count = fb.width * fb.height;
    if let Some(lin) = fb.lin.as_mut() {
        for index in 0..count {
            let ao = factors[index];
            if ao >= 1.0 {
                continue;
            }
            for channel in 0..3 {
                lin[index][channel] *= ao;
            }
        }
    }
}

/// 近裁剪(相机空间 z >= NEAR_PLANE)—— Sutherland–Hodgman,单平面。
///
/// ★ G3:同时裁 **UV**(相机空间里线性插值)⇒ 裁出来的顶点也带着自己的 UV。
fn clip_near(poly: &[[f64; 3]], uvs: &[[f64; 2]]) -> Vec<([f64; 3], [f64; 2])> {
    let mut out: Vec<([f64; 3], [f64; 2])> = Vec::with_capacity(poly.len() + 1);
    for index in 0..poly.len() {
        let current = poly[index];
        let next = poly[(index + 1) % poly.len()];
        let current_uv = uvs[index];
        let next_uv = uvs[(index + 1) % poly.len()];
        let current_in = current[2] >= NEAR_PLANE;
        let next_in = next[2] >= NEAR_PLANE;
        if current_in {
            out.push((current, current_uv));
        }
        if current_in != next_in {
            let t = (NEAR_PLANE - current[2]) / (next[2] - current[2]);
            out.push((
                [
                    current[0] + (next[0] - current[0]) * t,
                    current[1] + (next[1] - current[1]) * t,
                    NEAR_PLANE,
                ],
                [
                    current_uv[0] + (next_uv[0] - current_uv[0]) * t,
                    current_uv[1] + (next_uv[1] - current_uv[1]) * t,
                ],
            ));
        }
    }
    out
}

/// ★ **解析 UV 导数**(G3)—— `d(u,v)/d(屏幕 x)` 与 `d(u,v)/d(屏幕 y)`。
///
/// ★ **仿射(线性)映射梯度**:由三个顶点的**屏幕坐标**与 **UV** 直接解 2×2 雅可比。
///   掠射时投影后的三角形被压扁 ⇒ 梯度自动变长 ⇒ 各向异性过滤有东西可做。
/// ★ **只依赖本三角面**(不跨像素)⇒ 逐像素独立 ⇒ **线程数不改结果**。
/// ★ 诚实边界:这是**仿射**梯度(不是逐像素的透视校正梯度)⇒ 深度跨度大的面上
///   LOD 会有偏差(见 store-checks §63 的诚实边界)。
fn uv_gradient(screen: [[f64; 2]; 3], uvs: [[f64; 2]; 3]) -> ([f64; 2], [f64; 2]) {
    let dx1 = screen[1][0] - screen[0][0];
    let dy1 = screen[1][1] - screen[0][1];
    let dx2 = screen[2][0] - screen[0][0];
    let dy2 = screen[2][1] - screen[0][1];
    let det = dx1 * dy2 - dx2 * dy1;
    if det.abs() < 1.0e-12 {
        return ([0.0, 0.0], [0.0, 0.0]);
    }
    let du1 = uvs[1][0] - uvs[0][0];
    let du2 = uvs[2][0] - uvs[0][0];
    let dv1 = uvs[1][1] - uvs[0][1];
    let dv2 = uvs[2][1] - uvs[0][1];
    let dudx = (du1 * dy2 - du2 * dy1) / det;
    let dudy = (dx1 * du2 - dx2 * du1) / det;
    let dvdx = (dv1 * dy2 - dv2 * dy1) / det;
    let dvdy = (dx1 * dv2 - dx2 * dv1) / det;
    ([dudx, dvdx], [dudy, dvdy])
}

/// ★ **透视校正的 UV 插值**(G3)—— 与 `perspective_world` 同一口径(整数重心权重 + 1/z)。
fn perspective_uv(v: [Vertex; 3], weights: [i128; 3]) -> [f64; 2] {
    let mut t = [0.0_f64; 3];
    let mut sum = 0.0_f64;
    for index in 0..3 {
        let z = (v[index].z.max(1)) as f64;
        t[index] = weights[index] as f64 / z;
        sum += t[index];
    }
    if sum == 0.0 {
        return v[0].uv;
    }
    let mut out = [0.0_f64; 2];
    for axis in 0..2 {
        let mut acc = 0.0_f64;
        for index in 0..3 {
            acc += t[index] * v[index].uv[axis];
        }
        out[axis] = acc / sum;
    }
    out
}

/// 边函数(定点整数)。
fn edge(ax: i64, ay: i64, bx: i64, by: i64, px: i64, py: i64) -> i128 {
    (bx - ax) as i128 * (py - ay) as i128 - (by - ay) as i128 * (px - ax) as i128
}

/// 光栅化一个三角形(屏幕定点 + 整数深度)。
///
/// ★ 深度是**屏幕空间线性插值**的相机空间 z(**不是**透视校正)⇒ 这是一条**声明过的近似**。
/// 纹理上下文(有纹理时才建;`None` ⇒ 旧行为逐字节不变)。
/// ★ **G4:三角面的切线**(从**资产的 UV** 算出来 —— G3 留给 G4 的接口)。
///
/// ★ 做法(Mikkelsen 的解析式):`T = (edge1·dv2 − edge2·dv1) / (du1·dv2 − du2·dv1)`。
/// ★ **退化 UV**(分母 ≈ 0)⇒ `None` ⇒ 各向异性回落成各向同性(不猜方向)。
/// ★ **逐三角面**算(只依赖本三角面的顶点)⇒ 线程数**不改结果**。
fn triangle_tangent(vertices: &[Vertex; 3]) -> Option<[f64; 3]> {
    let position = |index: usize| {
        [
            vertices[index].w[0] as f64 / 1.0e6,
            vertices[index].w[1] as f64 / 1.0e6,
            vertices[index].w[2] as f64 / 1.0e6,
        ]
    };
    let edge1 = sub(position(1), position(0));
    let edge2 = sub(position(2), position(0));
    let du1 = vertices[1].uv[0] - vertices[0].uv[0];
    let dv1 = vertices[1].uv[1] - vertices[0].uv[1];
    let du2 = vertices[2].uv[0] - vertices[0].uv[0];
    let dv2 = vertices[2].uv[1] - vertices[0].uv[1];
    let denominator = du1 * dv2 - du2 * dv1;
    if denominator.abs() < 1.0e-12 {
        return None; // 退化 UV(贴图在这个面上没有方向)
    }
    let tangent = [
        (edge1[0] * dv2 - edge2[0] * dv1) / denominator,
        (edge1[1] * dv2 - edge2[1] * dv1) / denominator,
        (edge1[2] * dv2 - edge2[2] * dv1) / denominator,
    ];
    let length =
        (tangent[0] * tangent[0] + tangent[1] * tangent[1] + tangent[2] * tangent[2]).sqrt();
    if length <= 1.0e-12 {
        None
    } else {
        Some([tangent[0] / length, tangent[1] / length, tangent[2] / length])
    }
}

struct TextureContext<'a> {
    material: &'a Material,
    /// 像素所在面的法线(世界坐标)—— 盒投影用它选主轴。
    normal: [f64; 3],
    /// 着色参数(纹理色也要过一遍着色)。
    params: &'a ShadeParams,
    /// 相机位置(世界坐标)—— PBR 的**视线方向**要它(高光随视角变)。
    eye: [f64; 3],
    /// 表面参数(金属度/粗糙度/环境模型)—— 观感参数,不是物理量。
    surface: cprime_shade::Surface,
    /// 环境贴图(可选)—— **IBL-lite** 的采样源。
    env: Option<&'a cprime_shade::env::EnvMap>,
    /// **脏污**(观测侧):颜色与混合比例 —— 作用在**采样出来的纹理色**上。
    soiling: Option<([f64; 3], f64, Option<[f64; 6]>)>,
    /// ★ **细节层**(材质 DSL 的 `residual` 段):微观纹理的采样源与混合方式。
    detail: Option<(&'a material_dsl_core::tex::DetailTexture, &'a material_dsl_core::tex::Residual)>,
    /// ★ **切线**(G4 的各向异性高光用它定方向):世界坐标;`None` ⇒ 没有真切线
    ///   ⇒ 各向异性**回落成各向同性**(诚实边界)。
    tangent: Option<[f64; 3]>,
    /// ★ **每米距离对应多少像素**(相机参数合成)⇒ 用它算贴图的 **LOD**。
    world_per_px_per_m: f64,
    /// ★ **各向异性抽样的点数**(G3):1 = 各向同性(旧口径);>1 ⇒ 沿长轴抽这么多点。
    aniso_taps: usize,
}

fn rasterize_triangle(
    fb: &mut Framebuffer,
    vertices: [Vertex; 3],
    color: [u8; 3],
    part_index: u16,
    texture: Option<&TextureContext<'_>>,
    triangle_normal: [f64; 3],
    interpolate_normals: bool,
    // ★ **解析 UV 导数**(G3):`Some` ⇒ 资产给了 UV ⇒ 按**插值 UV** 采样细节贴图;
    //   `None` ⇒ **盒投影回落**(逐字节不变)。
    uv_gradient: Option<([f64; 2], [f64; 2])>,
    // ★ **G5:面级的场景线性辐亮度**(已乘曝光)—— 没有逐像素纹理时 HDR 缓冲用它。
    color_linear_exposed: [f64; 3],
    // ★ **G7:色彩管理**(算 AOV 的线性基色用)—— 只影响 AOV,不影响画面字节。
    color_management: cprime_shade::ColorManagement,
) {
    let mut v = vertices;
    let mut area = edge(v[0].x, v[0].y, v[1].x, v[1].y, v[2].x, v[2].y);
    if area == 0 {
        return; // 退化三角形
    }
    if area < 0 {
        v.swap(1, 2);
        area = -area;
    }
    let min_x = v.iter().map(|p| p.x).min().unwrap_or(0);
    let max_x = v.iter().map(|p| p.x).max().unwrap_or(0);
    let min_y = v.iter().map(|p| p.y).min().unwrap_or(0);
    let max_y = v.iter().map(|p| p.y).max().unwrap_or(0);
    let subpixel = SUBPIXEL as i64;
    let x0 = (min_x / subpixel).max(0) as usize;
    let x1 = ((max_x / subpixel) as i64).min(fb.width as i64 - 1).max(0) as usize;
    // ★ **本缓冲带负责的全局行** = `[y_offset, y_offset + height)`(整帧缓冲 = 整帧)。
    let band_start = fb.y_offset as i64;
    let band_end = band_start + fb.height as i64;
    let gy0 = (min_y / subpixel).max(0) as i64;
    let gy1 = ((max_y / subpixel) as i64).min(band_end - 1).max(0) as i64;
    // 与本带的交集(不相交 ⇒ 循环体一次都不进 ⇒ 该带不碰这个三角形)。
    let y0 = gy0.max(band_start);
    let y1 = gy1;
    for py in y0..=y1 {
        let local_py = (py - band_start) as usize;
        let sample_y = py * subpixel + subpixel / 2;
        for px in x0..=x1 {
            let sample_x = px as i64 * subpixel + subpixel / 2;
            let w0 = edge(v[1].x, v[1].y, v[2].x, v[2].y, sample_x, sample_y);
            let w1 = edge(v[2].x, v[2].y, v[0].x, v[0].y, sample_x, sample_y);
            let w2 = edge(v[0].x, v[0].y, v[1].x, v[1].y, sample_x, sample_y);
            if w0 < 0 || w1 < 0 || w2 < 0 {
                continue;
            }
            // 重心坐标权重(w0 对 v0、w1 对 v1、w2 对 v2)⇒ 整数除法截断 ⇒ 确定性。
            let depth = (w0 * v[0].z as i128 + w1 * v[1].z as i128 + w2 * v[2].z as i128) / area;
            let depth = depth as i64;
            let index = local_py * fb.width + px;
            // ★ **G7:自适应采样的激活掩码** —— 掩码为假的像素**这一遍不采样**
            //   (省掉的正是那些像素的着色成本;几何遍历还在 ⇒ 不是"整块不算")。
            if let Some(mask) = fb.sample_mask.as_ref() {
                if !mask[index] {
                    continue;
                }
            }
            // ★ 先写者胜:严格小于才写 ⇒ 等深时先遍历到的那个留下。
            if depth < fb.depth[index] {
                fb.depth[index] = depth;
                fb.mask[index] = part_index;
                let offset = index * 3;
                // ★ 世界坐标**只算一次**(纹理采样与阴影查表都要它)。
                let world = if fb.capture_world || texture.is_some() {
                    Some(perspective_world(v, [w0, w1, w2], area))
                } else {
                    None
                };
                if fb.capture_world {
                    fb.world[index] = world.unwrap_or([0.0; 3]);
                }
                // ★ **逐像素法线插值**(重心坐标):三个顶点法线相同 ⇒ 结果等于面法线
                //   ⇒ **旧路径逐字节不变**;资产给顶点法线 ⇒ 曲面真正平滑。
                let pixel_normal = if interpolate_normals {
                    let weights = [w0 as f64, w1 as f64, w2 as f64];
                    let inverse = 1.0 / area as f64;
                    let mut sum = [0.0_f64; 3];
                    for channel in 0..3 {
                        sum[channel] = (v[0].n[channel] * weights[0]
                            + v[1].n[channel] * weights[1]
                            + v[2].n[channel] * weights[2])
                            * inverse;
                    }
                    let length = (sum[0] * sum[0] + sum[1] * sum[1] + sum[2] * sum[2]).sqrt();
                    if length > 1.0e-12 {
                        [sum[0] / length, sum[1] / length, sum[2] / length]
                    } else {
                        triangle_normal
                    }
                } else {
                    triangle_normal
                };
                // ★ 记下**逐像素法线**(SSAO 要它)。
                fb.normal[index] = pixel_normal;
                match texture {
                    // ★ 有纹理:逐像素取世界坐标 ⇒ 盒投影 ⇒ 采样(只影响**颜色**;
                    //   深度与掩码归属不变 ⇒ SP-44 的反查不受影响)。
                    Some(ctx) => {
                        // ★ **细节淡出**:程序化图案没有 mip ⇒ 特征小于一个像素时必然闪烁
                        //   ⇒ 按像素足迹把高频成分淡出(与贴图 mip 同一目的)。
                        let distance = norm(sub(world.unwrap(), ctx.eye));
                        let world_per_px = (distance * ctx.world_per_px_per_m).max(1.0e-9);
                        let cell_m = 1.0 / ctx.material.uv_scale[0].max(1.0e-6);
                        let cell_px = cell_m / world_per_px;
                        let feature_px =
                            cell_px / material_dsl_core::tex::feature_density(ctx.material.texture);
                        // ★ 特征**大于**两个像素 ⇒ 完全不淡出;小于一个像素 ⇒ 淡成均色。
                        //   (第一版写反了 ⇒ 远处的图案全被抹平 ⇒ 木纹消失。)
                        let fade = ((2.0 - feature_px) / 2.0).clamp(0.0, 1.0);
                        let mut base = material_dsl_core::tex::sample_faded(
                            ctx.material,
                            world.unwrap(),
                            pixel_normal,
                            fade,
                        );
                        // ★ **脏污作用在采样色上**(不只是件基色)⇒ 有纹理绑定的件也会变脏。
                        if let Some((color, mix, faces)) = ctx.soiling {
                            // ★ **面级**:按像素法线的主轴取那一面的脏污比例。
                            let face_mix = match faces {
                                Some(faces) => {
                                    let axis = dominant_axis(pixel_normal);
                                    faces[axis]
                                }
                                None => mix,
                            };
                            for channel in 0..3 {
                                let dirty = (color[channel].clamp(0.0, 1.0) * 255.0).round() as u8;
                                let value =
                                    base[channel] as f64 * (1.0 - face_mix) + dirty as f64 * face_mix;
                                base[channel] = value.round().clamp(0.0, 255.0) as u8;
                            }
                        }
                        // ★ **细节层**:在程序化图案之上叠加微观纹理(盒投影采样)。
                        //   三个通道:albedo(混色)/ roughness(改粗糙度)/ normal(扰动法线)。
                        let mut surface = ctx.surface;
                        let mut shading_normal = pixel_normal;
                        if let Some((texture, residual)) = ctx.detail {
                            // ★ **采样源**(G3):资产给了 UV ⇒ **插值 UV**(真映射);
                            //   没有 ⇒ **盒投影**(回落;下面的 LOD 公式与旧路径逐字相同)。
                            let (uv, footprint) = match uv_gradient {
                                Some(gradient) => {
                                    let uv = perspective_uv(v, [w0, w1, w2]);
                                    let footprint = material_dsl_core::tex::Footprint::from_derivatives(
                                        gradient.0[0],
                                        gradient.0[1],
                                        gradient.1[0],
                                        gradient.1[1],
                                        texture.width,
                                        texture.height,
                                    );
                                    (uv, Some(footprint))
                                }
                                None => {
                                    let uv = material_dsl_core::tex::box_uv(
                                        world.unwrap(),
                                        pixel_normal,
                                        [residual.scale, residual.scale],
                                    );
                                    (uv, None)
                                }
                            };
                            // ★ **LOD + 各向异性抽样**(G3)。
                            let (detail, rough, metal, normal_map) = match &footprint {
                                Some(footprint) => {
                                    let sample = texture.sample_footprint(
                                        uv[0],
                                        uv[1],
                                        footprint,
                                        ctx.aniso_taps,
                                    );
                                    (sample.albedo, sample.roughness, sample.metallic, sample.normal)
                                }
                                None => {
                                    // ★ 旧路径:LOD 由"每像素覆盖多少纹素"算
                                    //   (盒投影 · **逐字节不变**)。
                                    let distance = norm(sub(world.unwrap(), ctx.eye));
                                    let world_per_px = distance * ctx.world_per_px_per_m;
                                    let texels_per_px =
                                        world_per_px * residual.scale * texture.width as f64;
                                    let lod = if texels_per_px > 1.0 {
                                        (texels_per_px.log2().floor() as usize).min(texture.max_lod())
                                    } else {
                                        0
                                    };
                                    (
                                        texture.sample_level(uv[0], uv[1], lod),
                                        texture.sample_level_roughness(uv[0], uv[1], lod),
                                        texture.sample_level_metallic(uv[0], uv[1], lod),
                                        texture.sample_level_normal(uv[0], uv[1], lod),
                                    )
                                }
                            };
                            base = blend_detail(base, detail, &residual.mode, residual.strength);
                            // ★ 粗糙度:细节图的粗糙度(128 = 中性)⇒ 调制材质粗糙度。
                            if let Some(rough) = rough {
                                surface.roughness =
                                    (surface.roughness + (rough - 0.5) * residual.roughness_strength)
                                        .clamp(0.04, 1.0);
                            }
                            // ★ 金属度:细节图的金属度(128 = 中性)⇒ 调制材质金属度(缺省强度 0 ⇒ 不改)。
                            if let Some(metal) = metal {
                                surface.metallic =
                                    (surface.metallic + (metal - 0.5) * residual.metallic_strength)
                                        .clamp(0.0, 1.0);
                            }
                            // ★ 法线:切空间法线 ⇒ 用**盒投影的两条轴**当切线基。
                            if let Some(normal_map) = normal_map {
                                if residual.normal_strength > 0.0 {
                                    let (tangent, bitangent) = box_tangent_basis(pixel_normal);
                                    shading_normal = normalize([
                                        pixel_normal[0]
                                            + (tangent[0] * normal_map[0]
                                                + bitangent[0] * normal_map[1])
                                                * residual.normal_strength,
                                        pixel_normal[1]
                                            + (tangent[1] * normal_map[0]
                                                + bitangent[1] * normal_map[1])
                                                * residual.normal_strength,
                                        pixel_normal[2]
                                            + (tangent[2] * normal_map[0]
                                                + bitangent[2] * normal_map[1])
                                                * residual.normal_strength,
                                    ])
                                    .unwrap_or(pixel_normal);
                                }
                            }
                        }
                        // ★ PBR 档:视线方向 = 从表面指向相机(逐像素)⇒ 高光随视角变。
                        // ★ **G7:AOV 的基色** —— 逐像素的**最终基色**(含细节混合 · 线性域 · 不含曝光)。
                        if let Some(albedo) = fb.albedo.as_mut() {
                            albedo[index] = [
                                color_management.decode(base[0] as f64 / 255.0),
                                color_management.decode(base[1] as f64 / 255.0),
                                color_management.decode(base[2] as f64 / 255.0),
                            ];
                        }
                        // ★ **G5:同一份光照数学算两遍输出**(显示字节 + 线性辐亮度)
                        //   ⇒ 证据轨的字节一个不变;HDR 路径多保住"高光 > 1"。
                        let (shaded, scene_linear) = if ctx.params.shading == cprime_shade::Shading::Pbr
                        {
                            let view = normalize(sub(ctx.eye, world.unwrap())).unwrap_or([0.0, 0.0, 1.0]);
                            let scene_linear = cprime_shade::shade_scene_linear(
                                base,
                                shading_normal,
                                ctx.params,
                                &surface,
                                view,
                                ctx.env,
                            );
                            (
                                cprime_shade::shade_display_u8(scene_linear, ctx.params),
                                scene_linear,
                            )
                        } else {
                            let scene_linear = cprime_shade::shade_scene_linear(
                                base,
                                shading_normal,
                                ctx.params,
                                &cprime_shade::Surface::default(),
                                [0.0, 0.0, 1.0],
                                None,
                            );
                            (
                                cprime_shade::shade_display_u8(scene_linear, ctx.params),
                                scene_linear,
                            )
                        };
                        // ★ **线性缓冲**(HDR 模式才有):写"曝光后的线性辐亮度"。
                        if let Some(lin) = fb.lin.as_mut() {
                            lin[index] =
                                cprime_shade::shade_exposed_linear(scene_linear, ctx.params);
                        }
                        fb.rgb[offset] = shaded[0];
                        fb.rgb[offset + 1] = shaded[1];
                        fb.rgb[offset + 2] = shaded[2];
                    }
                    None => {
                        // ★ **G5:线性缓冲**—— 没有逐像素纹理时用面级的那份(已乘曝光)。
                        if let Some(lin) = fb.lin.as_mut() {
                            lin[index] = color_linear_exposed;
                        }
                        // ★ **G7:AOV 的基色** —— 线性域(解码自显示域的件基色)。
                        if let Some(albedo) = fb.albedo.as_mut() {
                            albedo[index] = [
                                color_management.decode(color[0] as f64 / 255.0),
                                color_management.decode(color[1] as f64 / 255.0),
                                color_management.decode(color[2] as f64 / 255.0),
                            ];
                        }
                        fb.rgb[offset] = color[0];
                        fb.rgb[offset + 1] = color[1];
                        fb.rgb[offset + 2] = color[2];
                    }
                }
            }
        }
    }
}

/// **透视校正**的世界坐标插值(整数 ⇒ 确定性)。
///
/// 屏幕空间的重心权重 `w_i` 与三维重心权重差一个 `1/z` 因子 ⇒ 用
/// `λ_i ∝ w_i / z_i` 归一化后加权顶点世界坐标。
fn perspective_world(v: [Vertex; 3], weights: [i128; 3], area: i128) -> [f64; 3] {
    const SCALE: i128 = 1_000_000;
    let mut t = [0i128; 3];
    let mut sum = 0i128;
    for index in 0..3 {
        let z = (v[index].z.max(1)) as i128;
        t[index] = (weights[index] * SCALE) / z;
        sum += t[index];
    }
    if sum == 0 {
        return [
            v[0].w[0] as f64 / 1.0e6,
            v[0].w[1] as f64 / 1.0e6,
            v[0].w[2] as f64 / 1.0e6,
        ];
    }
    let mut out = [0.0_f64; 3];
    for axis in 0..3 {
        let mut acc = 0i128;
        for index in 0..3 {
            acc += t[index] * v[index].w[axis] as i128;
        }
        out[axis] = (acc / sum) as f64 / 1.0e6;
    }
    out
}

/// **阴影装置**:一盏投影光 + 它的光深度图(第二遍几何的产物)。
struct ShadowSetup<'a> {
    /// ★ **拟合后的灯**(覆盖范围/偏置可能与声明的灯不同)⇒
    ///   **建图与查表必须用同一个灯** ⇒ 否则投影对不上 ⇒ 满屏 acne。
    light: Light,
    /// ★ **面积光采样**:`(灯, 深度图)` 列表;缺省 1 项(方向 = 原方向)⇒ 逐字节 = 旧行为。
    samples: &'a [(Light, LightDepthMap)],
    /// ★ **确定性抖动**(L3-a):true ⇒ PCF tap 表按像素哈希旋转(**只在 free 模式置 true**)。
    jitter: bool,
    /// ★ **累积迭代号**(L3-b):`--accumulate N` 时第 i 遍设 i ⇒ 抖动逐帧换段 ⇒ 收敛;
    ///   Cell ⇒ 借用不变也能换号。缺省恒 0 = 旧行为。
    salt: std::cell::Cell<u64>,
    /// 环境光项(来自 `ShadeParams`)—— 阴影只压掉**直射项**,环境项保留。
    ambient: f64,
    /// ★ **阴影地板**(0…1):阴影里保留的光的比例。
    floor: f64,
}

/// ★ **投影者 ≠ 接收者**:只有**实体硬件**(角色 structure / motion)参与投影;
///   sensing / target / decorative 不投影。
///   理由:接收者若同时是投影者,纹素量化会让它**自己挡自己**(阴影痤疮)——
///   模块自测里"地面也投影"时两条路径一致率只有 66%,改成"地面只接收"后升到 95%。
fn part_casts_shadow(role: &str) -> bool {
    matches!(role, "structure" | "motion")
}

/// 把**投影者**的三角形收集起来(世界坐标;动态模式下件会动 ⇒ 每帧重建)。
fn collect_caster_triangles(
    parts: &[Part],
    details: &[Detail],
    geometry: Geometry,
    cylinder_size: CylinderSize,
) -> Vec<Tri> {
    let mut out = Vec::new();
    for part in parts {
        if !part_casts_shadow(&part.role) {
            continue;
        }
        for triangle in part.triangles_with(geometry, cylinder_size) {
            out.push(Tri::new(triangle[0], triangle[1], triangle[2]));
        }
        // ★ 视觉细节也投影(与宿主件同样处理)。
        for detail in details.iter().filter(|detail| detail.host == part.part_id) {
            for triangle in detail_triangles(detail, part.center) {
                out.push(Tri::new(triangle[0], triangle[1], triangle[2]));
            }
        }
    }
    out
}

/// **把阴影乘到颜色上**(逐像素)。
///
/// ★ 只改 `fb.rgb` ⇒ **深度缓冲与掩码一个字节都不动** ⇒ 阴影 ≠ 遮挡(SP-44 不受影响)。
/// ★ **G1:分带并行** —— 逐像素独立 ⇒ 线程数不改结果。
/// ★ **阴影有效系数**(逐像素)—— 显示路径与线性路径(G5)**共用同一份计算**。
///
/// ★ 返回值 = "有效系数"(1.0 = 不变)。
/// ★ 抽出来是为了让 HDR 路径复用**同一份物理计算**,而不是把整段阴影查表逻辑抄一遍
///   (抄一遍 = 两套实现漂移的风险)。
/// ★ **背景像素**与**完全可见**的像素都返回 1.0(旧路径也是"跳过不改")。
fn shadow_effective_factors(
    fb: &Framebuffer,
    setup: &ShadowSetup<'_>,
    threads: usize,
) -> Vec<f64> {
    let width = fb.width as usize;
    // ★ salt 读一次(它是 `Cell` ⇒ 不是 `Sync` ⇒ 只能读一次再分给线程)。
    let salt = setup.salt.get();
    // ★ **拆开取字段**:`ShadowSetup` 里有 `Cell`(不是 `Sync`)⇒ 整个结构不能进线程闭包。
    let ShadowSetup {
        light,
        samples,
        jitter,
        ambient,
        floor,
        ..
    } = setup;
    let mut factors = vec![1.0_f64; fb.width * fb.height];
    let row_bounds = cprime_parallel::band_bounds(fb.height, threads);
    let mask_ref: &[u16] = &fb.mask;
    let normal_ref: &[[f64; 3]] = &fb.normal;
    let world_ref: &[[f64; 3]] = &fb.world;
    let factor_parts = cprime_parallel::split_by_bounds(&mut factors, &row_bounds, width);
    let mut tasks: Vec<(usize, usize, &mut [f64])> = Vec::with_capacity(factor_parts.len());
    {
        let mut iter = factor_parts.into_iter();
        for window in row_bounds.windows(2) {
            tasks.push((
                window[0] as usize,
                window[1] as usize,
                iter.next().expect("带数一致"),
            ));
        }
    }
    cprime_parallel::run_on_items(tasks, |(y0, y1, factors)| {
        for index in (y0 * width)..(y1 * width) {
            let local = index - y0 * width;
            if mask_ref[index] == 0 {
                continue; // 背景(没命中任何件)⇒ 不参与阴影
            }
            // ★ **确定性抖动**(setup.jitter):PCF tap 表按**像素坐标哈希**旋转
            //   ⇒ 相邻像素用不同的采样起点 ⇒ 固定图案变噪点;同一像素同一偏移 ⇒ 可复现。
            let px = (index % width) as u64;
            let py = (index / width) as u64;
            let jitter_seed = if *jitter {
                (px * 374761393 ^ py * 668265263 ^ 0x9E3779B97F4A7C15)
                    .wrapping_add(salt.wrapping_mul(0xD1B54A32D192ED03))
            } else {
                0
            };
            // ★ tap_offset 同样掺入 salt ⇒ 每次累积迭代换采样子集。
            let tap_offset = if *jitter {
                ((jitter_seed >> 13) as usize) ^ ((salt as usize) * 0x9E3779B9)
            } else {
                0
            };
            // ★ **法线偏移**:沿像素法线把采样点推离表面一点 ⇒ 比单纯加深度偏置更稳
            //   (深度偏置太大 ⇒ 阴影"缩边";法线偏移不会)。
            let normal = normal_ref[index];
            let offset_point = if normal == [0.0, 0.0, 0.0] {
                world_ref[index]
            } else {
                // ★ 偏移量跟着**纹素大小**走(1.5 纹素)⇒ 换分辨率/覆盖范围都不会重新出 acne。
                let texel = 2.0 * light.ortho_scale / light.resolution.max(1) as f64;
                // ★ **斜率相关**:表面越掠射(法线与光越平行),需要的偏移越大
                //   ⇒ 固定偏移在掠射角必然出 acne(本轮实测:台面几乎与光平行 ⇒ 满屏黑斑)。
                let n_dot_l = dot(normal, light.direction).abs().max(0.05);
                let push = (texel * 1.5 / n_dot_l).max(0.0005);
                [
                    world_ref[index][0] + normal[0] * push,
                    world_ref[index][1] + normal[1] * push,
                    world_ref[index][2] + normal[2] * push,
                ]
            };
            // ★ **面积光**:每个方向一份可见性,取平均 ⇒ 半影。
            //   单采样(缺省)时与旧的"查一张图"逐位相同。
            //   `tap_offset` ≠ 0(jitter)⇒ PCF 表按像素旋转(确定性抖动)。
            let factor = if samples.len() <= 1 {
                let (light, map) = &samples[0];
                cprime_light::shadow_factor_taps(offset_point, light, map, tap_offset, jitter_seed)
            } else {
                let sum: f64 = samples
                    .iter()
                    .map(|(light, map)| {
                        cprime_light::shadow_factor_taps(
                            offset_point,
                            light,
                            map,
                            tap_offset,
                            jitter_seed,
                        )
                    })
                    .sum();
                sum / samples.len() as f64
            };
            if factor >= 1.0 {
                continue;
            }
            // ★ 阴影只压掉**直射项**,环境项保留 ⇒ 被完全挡住的面仍有环境光的亮度
            //   (不是纯黑 —— 纯黑的面没法看,也会让"可辨性"变差)。
            //   换算在渲染器侧做:`shade` 模块是上一刀的产物,本轮不改它。
            // ★ **阴影地板**:保留一点光 ⇒ 阴影区不是死黑(否则像"黑斑")。
            let effective = *ambient
                + (1.0 - *ambient) * (*floor + (1.0 - *floor) * factor);
            factors[local] = effective;
        }
    });
    factors
}

/// ★ **阴影落到显示域**(旧路径)—— 逐字节不变。
fn apply_shadow_to_frame(fb: &mut Framebuffer, setup: &ShadowSetup<'_>, threads: usize) {
    let factors = shadow_effective_factors(fb, setup, threads);
    let width = fb.width as usize;
    let row_bounds = cprime_parallel::band_bounds(fb.height, threads);
    let rgb_parts = cprime_parallel::split_by_bounds(&mut fb.rgb, &row_bounds, width * 3);
    let mut tasks: Vec<(usize, usize, &mut [u8])> = Vec::with_capacity(rgb_parts.len());
    {
        let mut iter = rgb_parts.into_iter();
        for window in row_bounds.windows(2) {
            tasks.push((window[0], window[1], iter.next().expect("带数一致")));
        }
    }
    cprime_parallel::run_on_items(tasks, |(y0, y1, rgb)| {
        for index in (y0 * width)..(y1 * width) {
            let local_offset = (index - y0 * width) * 3;
            let factor = factors[index];
            if factor >= 1.0 {
                continue;
            }
            let shaded = cprime_light::apply_shadow(
                [rgb[local_offset], rgb[local_offset + 1], rgb[local_offset + 2]],
                factor,
            );
            rgb[local_offset] = shaded[0];
            rgb[local_offset + 1] = shaded[1];
            rgb[local_offset + 2] = shaded[2];
        }
    });
}

/// ★ **G5:阴影落到线性域**(HDR 路径)—— 同一份系数,乘在线性辐亮度上。
///
/// ★ 与显示路径的差别:显示路径乘的是**色调映射之后**的字节(暗部被压扁);
///   这里乘的是**线性**值 ⇒ 阴影的能量账才是对的。
fn apply_shadow_to_frame_linear(fb: &mut Framebuffer, setup: &ShadowSetup<'_>, threads: usize) {
    let factors = shadow_effective_factors(fb, setup, threads);
    let count = fb.width * fb.height;
    if let Some(lin) = fb.lin.as_mut() {
        for index in 0..count {
            let factor = factors[index];
            if factor >= 1.0 {
                continue;
            }
            for channel in 0..3 {
                lin[index][channel] *= factor;
            }
        }
    }
}


// ===========================================================================
// ★ **G6:相机与镜头效果** —— 景深(薄透镜)与光晕(线性域)
// ===========================================================================

/// ★ **G6:景深落到显示域**(8bit 帧体)—— **只改 RGB**。
///
/// ★ **对焦面一个字节都不动**:弥散圆半径不足半像素的像素**原样拷贝**
///   (gather 原样返回 ⇒ 下面按"值没变"判定 ⇒ 连 sRGB 往返都不做 ⇒ 逐字节相同)。
/// ★ 卷积在**线性光**里做(色彩管理开 ⇒ sRGB 解码 → 卷积 → 编码)⇒ 物理上更对;
///   色彩管理关 ⇒ 在显示数值域里卷积(旧口径)。
/// ★ **深度与掩码一个字节都不动** ⇒ 反查链不破。
fn apply_dof_to_frame(
    fb: &mut Framebuffer,
    params: &cprime_camera_fx::DofParams,
    management: cprime_shade::ColorManagement,
    salt: u64,
    threads: usize,
) {
    let width = fb.width;
    let height = fb.height;
    let count = width * height;
    if count == 0 || !params.is_on() {
        return;
    }
    let mut colors: Vec<[f64; 3]> = Vec::with_capacity(count);
    for index in 0..count {
        let offset = index * 3;
        colors.push([
            management.decode(fb.rgb[offset] as f64 / 255.0),
            management.decode(fb.rgb[offset + 1] as f64 / 255.0),
            management.decode(fb.rgb[offset + 2] as f64 / 255.0),
        ]);
    }
    let out = cprime_camera_fx::gather_dof(&colors, &fb.depth, width, height, params, salt, threads);
    for index in 0..count {
        // ★ **没被动过的像素一个字节都不改**(对焦面 ⇒ 逐字节不变)。
        if out[index] == colors[index] {
            continue;
        }
        let offset = index * 3;
        let encoded = cprime_shade::quantize_color([
            management.encode(out[index][0]),
            management.encode(out[index][1]),
            management.encode(out[index][2]),
        ]);
        fb.rgb[offset] = encoded[0];
        fb.rgb[offset + 1] = encoded[1];
        fb.rgb[offset + 2] = encoded[2];
    }
}

/// ★ **G6:景深落到线性域**(HDR 帧体)—— **只改线性缓冲**。
///
/// ★ HDR 帧体写的就是线性缓冲 ⇒ 镜头糊过的线性辐亮度直接进 EXR(物理正确)。
/// ★ 掩码与深度不动。
fn apply_dof_to_frame_linear(
    fb: &mut Framebuffer,
    params: &cprime_camera_fx::DofParams,
    salt: u64,
    threads: usize,
) {
    let width = fb.width;
    let height = fb.height;
    let count = width * height;
    if count == 0 || !params.is_on() {
        return;
    }
    let (Some(lin), depth) = (fb.lin.as_ref(), &fb.depth) else {
        return;
    };
    let out = cprime_camera_fx::gather_dof(lin, depth, width, height, params, salt, threads);
    if let Some(lin) = fb.lin.as_mut() {
        *lin = out;
    }
}

/// ★ **G6:光晕** —— 线性域阈值提取 + 多尺度模糊。
///
/// ★ **阈值口径**:在线性域取"超过阈值的部分"(阈值 1.0 = **显示域会溢出的部分**)
///   —— 眩光是加性的 ⇒ 必须在线性辐亮度域做(亮度域取阈值没有物理意义)。
/// ★ **HDR 路径**:直接加在线性缓冲上(物理正确 ⇒ EXR 里就有晕)。
/// ★ **8bit 路径**:晕在线性域算好,再用**同一套显示变换**把"加晕前 / 加晕后"
///   的显示字节差值加到 RGB 上 ⇒ 只有被晕影响的像素变(掩码/深度不动)。
fn apply_bloom(
    fb: &mut Framebuffer,
    params: &cprime_camera_fx::BloomParams,
    shade_params: &cprime_shade::ShadeParams,
    hdr: bool,
    threads: usize,
) {
    let width = fb.width;
    let height = fb.height;
    let count = width * height;
    if count == 0 || !params.is_on() {
        return;
    }
    let Some(lin) = fb.lin.as_ref() else {
        eprintln!("注意:光晕需要线性缓冲(线性缓冲不在 ⇒ 本次没做光晕)");
        return;
    };
    let bloom = cprime_camera_fx::bloom_contribution(lin, width, height, params, threads);
    if hdr {
        if let Some(lin) = fb.lin.as_mut() {
            for index in 0..count {
                for channel in 0..3 {
                    lin[index][channel] += bloom[index][channel];
                }
            }
        }
        return;
    }
    // ★ **8bit 路径**:显示域增量 = D(L + 晕) − D(L)(`D` = 同一套显示变换)。
    for index in 0..count {
        let mut bloomed = lin[index];
        for channel in 0..3 {
            bloomed[channel] += bloom[index][channel];
        }
        let before = cprime_shade::shade_display_u8_from_exposed(lin[index], shade_params);
        let after = cprime_shade::shade_display_u8_from_exposed(bloomed, shade_params);
        let offset = index * 3;
        for channel in 0..3 {
            let delta = after[channel] as i32 - before[channel] as i32;
            let value = fb.rgb[offset + channel] as i32 + delta;
            fb.rgb[offset + channel] = value.clamp(0, 255) as u8;
        }
    }
}

/// ★ **G6:造"投影者 → 光深度图"**(第二遍几何)—— 返回 `(面积光采样表, 拟合后的灯)`。
///
/// ★ 抽成函数是为了让**运动模糊的子帧**能重造一份(阴影要跟着动);
///   基准状态的那份在帧循环里造一次 ⇒ 累积的 N 遍**复用**(零额外开销)。
/// ★ **逐位不变**:造的深度图与原来内联的那段**完全一样**(同样的拟合、同样的并行切分)。
fn build_area_samples(
    parts: &[Part],
    details: &[Detail],
    geometry: Geometry,
    cylinder_size: CylinderSize,
    light: Option<&Light>,
) -> (Option<Vec<(Light, LightDepthMap)>>, Option<Light>) {
    let Some(light) = light else {
        return (None, None);
    };
    if !light.shadow {
        return (None, None);
    }
    let casters = collect_caster_triangles(parts, details, geometry, cylinder_size);
    // ★ **光深度图按"投影体"自动收紧覆盖范围** ⇒ 纹素更小 ⇒ 阴影不 acne。
    //   ★ **装饰件(地面/背景)不投影**(它们是"布景")⇒ 覆盖范围只按主体算。
    let radius = caster_radius(parts, details);
    let mut fitted = light.clone();
    if radius > 0.0 {
        // 至少 0.35 m(机器 + 一点地面),且不超过声明的覆盖范围。
        fitted.ortho_scale = radius.max(0.35).min(light.ortho_scale.max(0.35));
        // 深度偏置跟着纹素大小走(2 倍纹素)⇒ 不 acne,也不"缩边"。
        let texel = 2.0 * fitted.ortho_scale / light.resolution.max(1) as f64;
        fitted.depth_bias = light.depth_bias.max(texel * 3.0);
    }
    // ★ **G1:K 张光深度图并行建**(件间独立 ⇒ 每张图互不影响 ⇒ 逐字节相同)。
    let directions = cprime_light::area_directions(&fitted);
    let tasks: Vec<[f64; 3]> = directions.into_iter().collect();
    let built = cprime_parallel::run_on_items(tasks, |direction| {
        let mut sample = fitted.clone();
        sample.direction = direction;
        let map = cprime_light::build_light_depth_map(&casters, &sample);
        (sample, map)
    });
    (Some(built), Some(fitted))
}

/// ★ **G6:两"份场景状态"的件心是否完全相同** —— 相同 ⇒ 阴影与 PT 场景可以**复用**。
///
/// ★ 运动模糊的子帧 = 另一个状态 ⇒ 不同时才**重建**(省掉重复的光深度图)。
fn same_part_centers(a: &[Part], b: &[Part]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    a.iter()
        .zip(b.iter())
        .all(|(left, right)| left.center == right.center)
}

/// ★ **G6.6:这一遍的场景状态能不能复用**基准状态**的那份阴影/PT 场景**。
///
/// ★ ★ **必须与基准状态比** —— ★ 自己跟自己比是**恒真**的 ⇒ 子帧**永远**复用基准那份
///   ⇒ 运动模糊的子帧**从不重建**阴影深度图与 PT 场景
///   ⇒ 移动件的阴影/间接光**滞后在基准状态上**(G6.5 定位 · G6.6 修)。
///
/// ★ "基准状态"= 帧循环里的那一份 parts(阴影深度图与 PT 场景就是按它建的)。
fn can_reuse_base_state(current: &[Part], base: &[Part]) -> bool {
    same_part_centers(current, base)
}

/// ★ **G6:装配路径追踪场景**(G2 的那一份)—— 抽出来是为了让**运动模糊的子帧**能重装一份。
///
/// ★ 几何会动 ⇒ PT 场景(世界坐标的三角面)必须跟着动 ⇒ 子帧要重装。
#[allow(clippy::too_many_arguments)]
fn build_pt_setup(
    parts: &[Part],
    materials: &[Option<Material>],
    details: &[Detail],
    geometry: Geometry,
    cylinder_size: CylinderSize,
    management: cprime_shade::ColorManagement,
    params: &cprime_shade::ShadeParams,
    pt_samples: u32,
    pt_bounces: u32,
    pt_specular: bool,
) -> Option<(
    cprime_pt::PtScene,
    Vec<[f64; 3]>,
    Vec<f64>,
    Vec<f64>,
    cprime_pt::PtParams,
)> {
    if pt_samples == 0 {
        return None;
    }
    let (scene, part_albedo, part_roughness, part_metallic) =
        build_pt_scene(parts, materials, details, geometry, cylinder_size, management);
    let pt_params = cprime_pt::PtParams {
        samples: pt_samples,
        bounces: pt_bounces,
        light_dir: params.light_dir,
        light_intensity: params.light_intensity,
        light_color: [1.0, 1.0, 1.0],
        // ★ 环境项:PT 的"射线打空"取**均匀**环境(= 光栅化的 ambient 标量);
        //   HDRI / 半球渐变不被 PT 采样(诚实边界)。
        environment: if params.ambient > 0.0 {
            Some([params.ambient; 3])
        } else {
            None
        },
        rr_min: 0.05,
        rr_start: 2,
        // ★ **G4:镜面弹射**(缺省关 ⇒ 与 G2 的 PT 逐字节相同)。
        specular: pt_specular,
        specular_probability: 0.5,
    };
    Some((scene, part_albedo, part_roughness, part_metallic, pt_params))
}

/// **投影体的包围半径**(米)—— 用来把光深度图的覆盖范围收紧。
///
/// ★ **装饰件不投影**(摄影棚地面/背景板是"布景")⇒ 覆盖范围只按主体算 ⇒ 纹素更小。
pub fn caster_radius(parts: &[Part], details: &[Detail]) -> f64 {
    let mut center = [0.0_f64; 3];
    let mut count = 0usize;
    for part in parts {
        if part.role == "decorative" {
            continue;
        }
        for index in 0..3 {
            center[index] += part.center[index];
        }
        count += 1;
    }
    if count == 0 {
        return 0.0;
    }
    for slot in center.iter_mut() {
        *slot /= count as f64;
    }
    let mut radius = 0.0_f64;
    for part in parts {
        if part.role == "decorative" {
            continue;
        }
        let half = norm(part.size) / 2.0;
        radius = radius.max(norm(sub(part.center, center)) + half);
    }
    for detail in details {
        // 细节很小,只把半径撑大一点点。
        let half = norm(detail.size) / 2.0;
        radius = radius.max(half);
    }
    radius
}

/// 把一帧渲出来(单线程 · 遍历顺序 = `parts` 的稳定排序)。
/// 画一个**世界坐标**的三角形(裁剪 → 投影 → 着色 → 光栅化)。
///
/// ★ 件与**视觉细节**共用这一条路径 ⇒ 细节与宿主件同样参与光照/阴影。
#[allow(clippy::too_many_arguments)]
fn draw_world_triangle(
    fb: &mut Framebuffer,
    basis: &Basis,
    focal_px: f64,
    cx: f64,
    cy: f64,
    triangle: [[f64; 3]; 3],
    color: [u8; 3],
    part_index: u16,
    params: &ShadeParams,
    material: Option<&Material>,
    env_map: Option<&cprime_shade::env::EnvMap>,
    roughness_delta: f64,
    // ★ **脏污**(观测侧):颜色 + 混合比例(作用在采样色上)。
    soiling: Option<([f64; 3], f64, Option<[f64; 6]>)>,
    // ★ 资产给的**每三角面法线**(有则用;没有则按面算)。
    mesh_normal: Option<[f64; 3]>,
    // ★ 资产给的**三顶点法线**(有则逐像素插值 ⇒ 曲面平滑)。
    mesh_vertex_normals: Option<[[f64; 3]; 3]>,
    // ★ **三顶点 UV**(G3;有 ⇒ 真 UV 映射;无 ⇒ 盒投影回落,逐字节不变)。
    mesh_uvs: Option<[[f64; 2]; 3]>,
    // ★ **细节贴图表**(按 part_id 查)—— 材质声明了 `residual` 且加载到了贴图才有。
    detail_textures: &std::collections::BTreeMap<String, material_dsl_core::tex::DetailTexture>,
    // ★ **每米距离对应多少像素**(= 像素尺寸 / 焦距像素数)⇒ 算贴图 LOD 用。
    world_per_px_per_m: f64,
    // ★ **贴图过滤**(G3):沿长轴的抽样点数(1 = 各向同性/旧口径)。
    tex_filter: TexFilter,
) {
    // ★ 法线在**世界坐标**算(`--light-dir` 也是世界坐标 ⇒ 两者同系)。
    //   三角形给的是**平移后**的世界坐标(动态模式下件会动)⇒ 用它算最不容易错。
    //   ★ 有资产法线 ⇒ 用它(圆角/曲面才能平滑);否则按面算(旧行为)。
    let normal = match mesh_normal {
        Some(value) if value.iter().all(|v| v.is_finite()) => {
            normalize(value).unwrap_or([0.0, 0.0, 1.0])
        }
        _ => cprime_shade::triangle_normal(triangle[0], triangle[1], triangle[2]),
    };
    // ★ 逐像素插值用的**三顶点法线**:资产给了就用;否则三个都用面法线
    //   ⇒ 插值结果与面法线一致 ⇒ **旧路径逐字节不变**。
    let vertex_normals = mesh_vertex_normals.unwrap_or([normal, normal, normal]);
    // ★ **三顶点 UV**(G3):没有 ⇒ 全零(不被读 ⇒ 盒投影回落)。
    let vertex_uvs = mesh_uvs.unwrap_or([[0.0, 0.0]; 3]);
    let camera_space: Vec<[f64; 3]> = triangle.iter().map(|p| basis.to_camera(*p)).collect();
    let clipped = clip_near(&camera_space, &vertex_uvs);
    if clipped.len() < 3 {
        return;
    }
    // 投影(扇形三角化)。
    for fan in 1..(clipped.len() - 1) {
        let trio = [clipped[0], clipped[fan], clipped[fan + 1]];
        let mut vertices = [
            Vertex {
                x: 0,
                y: 0,
                z: 0,
                w: [0, 0, 0],
                n: [0.0, 0.0, 0.0],
                uv: [0.0, 0.0],
            },
            Vertex {
                x: 0,
                y: 0,
                z: 0,
                w: [0, 0, 0],
                n: [0.0, 0.0, 0.0],
                uv: [0.0, 0.0],
            },
            Vertex {
                x: 0,
                y: 0,
                z: 0,
                w: [0, 0, 0],
                n: [0.0, 0.0, 0.0],
                uv: [0.0, 0.0],
            },
        ];
        let mut ok = true;
        for (slot, item) in trio.iter().enumerate() {
            let (p, corner_uv) = *item;
            // ★ 顶点法线:资产给了就用资产的(逐像素插值);否则用三角面法线。
            let vertex_normal = vertex_normals[slot];
            if !(p[2].is_finite() && p[2] > 0.0) {
                ok = false;
                break;
            }
            let u = cx + focal_px * p[0] / p[2];
            let v = cy - focal_px * p[1] / p[2];
            if !(u.is_finite() && v.is_finite()) {
                ok = false;
                break;
            }
            // ★ 世界坐标 = 相机空间坐标**变回**世界(基是正交刚体 ⇒ 逆变换就是它自己)。
            let world = [
                basis.eye[0] + basis.right[0] * p[0] + basis.up[0] * p[1] + basis.forward[0] * p[2],
                basis.eye[1] + basis.right[1] * p[0] + basis.up[1] * p[1] + basis.forward[1] * p[2],
                basis.eye[2] + basis.right[2] * p[0] + basis.up[2] * p[1] + basis.forward[2] * p[2],
            ];
            vertices[slot] = Vertex {
                x: (u * SUBPIXEL).round() as i64,
                y: (v * SUBPIXEL).round() as i64,
                z: (p[2] * DEPTH_SCALE).round() as i64,
                w: [
                    (world[0] * 1.0e6).round() as i64,
                    (world[1] * 1.0e6).round() as i64,
                    (world[2] * 1.0e6).round() as i64,
                ],
                // ★ 顶点法线:资产给了就用资产的(逐像素插值);否则用三角面法线。
                n: vertex_normal,
                // ★ 顶点 UV(G3)。
                uv: corner_uv,
            };
        }
        if !ok {
            continue;
        }
        // ★ **解析 UV 导数**(G3):只有**资产给了 UV** 才算(没有 ⇒ 盒投影回落)。
        let uv_gradient = if mesh_uvs.is_some() {
            let screen = [
                [vertices[0].x as f64 / SUBPIXEL as f64, vertices[0].y as f64 / SUBPIXEL as f64],
                [vertices[1].x as f64 / SUBPIXEL as f64, vertices[1].y as f64 / SUBPIXEL as f64],
                [vertices[2].x as f64 / SUBPIXEL as f64, vertices[2].y as f64 / SUBPIXEL as f64],
            ];
            Some(uv_gradient(screen, [vertices[0].uv, vertices[1].uv, vertices[2].uv]))
        } else {
            None
        };
        // ★ **切线**(G4):资产给了 UV ⇒ 从本三角面的 UV 解出切线(逐三角面 ⇒ 线程数不改结果)。
        let uv_tangent = if mesh_uvs.is_some() {
            triangle_tangent(&vertices)
        } else {
            None
        };
        // ★ 各向异性方向:材质显式给了方向就用它;否则用 UV 切线。
        let tangent = material.and_then(|m| m.fx.anisotropy_dir).or(uv_tangent);
        // ★ 上色:单色时 `shade_pixel` **原样返回基色** ⇒ 旧行为逐字节不变。
        //   PBR 档在没有逐像素纹理时,用**面级**视线近似(顶点世界坐标的平均)。
        // ★ **G5**:同时算出**场景线性辐亮度**(HDR 缓冲要它)⇒ 显示字节**逐字节不变**。
        let (shaded, scene_linear) = if params.shading == cprime_shade::Shading::Pbr {
            let center = [
                (vertices[0].w[0] + vertices[1].w[0] + vertices[2].w[0]) as f64 / 3.0e6,
                (vertices[0].w[1] + vertices[1].w[1] + vertices[2].w[1]) as f64 / 3.0e6,
                (vertices[0].w[2] + vertices[1].w[2] + vertices[2].w[2]) as f64 / 3.0e6,
            ];
            let view = normalize(sub(basis.eye, center)).unwrap_or([0.0, 0.0, 1.0]);
            let surface = material
                .map(|m| cprime_shade::Surface {
                    metallic: m.metallic,
                    roughness: (m.roughness + roughness_delta).clamp(0.04, 1.0),
                    environment: params.environment,
                    // ★ **G4 的材质族参数** + 切线(各向异性用)。
                    fx: m.fx,
                    tangent,
                })
                .unwrap_or(cprime_shade::Surface {
                    environment: params.environment,
                    ..cprime_shade::Surface::default()
                });
            let scene_linear =
                cprime_shade::shade_scene_linear(color, normal, params, &surface, view, env_map);
            (
                cprime_shade::shade_display_u8(scene_linear, params),
                scene_linear,
            )
        } else {
            let scene_linear = cprime_shade::shade_scene_linear(
                color,
                normal,
                params,
                &cprime_shade::Surface::default(),
                [0.0, 0.0, 1.0],
                None,
            );
            (
                cprime_shade::shade_display_u8(scene_linear, params),
                scene_linear,
            )
        };
        // ★ **G5**:面级的"曝光后线性辐亮度"(没有逐像素纹理时进 HDR 缓冲)。
        let color_linear_exposed = cprime_shade::shade_exposed_linear(scene_linear, params);
        // ★ 纹理:有绑定 ⇒ 逐像素取色(只影响颜色);没有 ⇒ 旧路径逐字节不变。
        let texture = material.map(|m| TextureContext {
            material: m,
            normal,
            params,
            eye: basis.eye,
            surface: cprime_shade::Surface {
                metallic: m.metallic,
                roughness: (m.roughness + roughness_delta).clamp(0.04, 1.0),
                environment: params.environment,
                // ★ **G4 的材质族参数** + 切线(各向异性用)。
                fx: m.fx,
                tangent,
            },
            env: env_map,
            soiling,
            // ★ 细节层:材质声明了 `residual` **且**加载到了贴图 ⇒ 才有。
            detail: m.residual.as_ref().and_then(|residual| {
                let hit = detail_textures.get(&m.part_id);
                hit.map(|texture| (texture, residual))
            }),
            world_per_px_per_m,
            // ★ **各向异性抽样的点数**(G3;1 = 各向同性/旧口径)。
            aniso_taps: tex_filter.aniso_taps,
            // ★ **切线**(G4 的各向异性高光用它定方向)。
            tangent,
        });
        // ★ 逐像素插值的开关:资产给了顶点法线 ⇒ 插;否则按面(旧行为)。
        rasterize_triangle(
            fb,
            vertices,
            shaded,
            part_index,
            texture.as_ref(),
            normal,
            mesh_vertex_normals.is_some(),
            // ★ **UV 导数**(G3):None ⇒ 盒投影回落(逐字节不变)。
            uv_gradient,
            // ★ **G5**:面级的线性辐亮度(HDR 缓冲)。
            color_linear_exposed,
            // ★ **G7**:算 AOV 的线性基色用(只影响 AOV)。
            params.color_management,
        );
    }
}

/// ★ **G7:累加器** —— 流式累加**只留它 + 统计量**(不再留每一遍的产物)。
///
/// ★ 内存账:遍数 N 时,旧做法要留 N 份整帧(800×600 × 8 遍 = 92 MB ⇒ 上千遍就吃穿);
///   现在只留:字节和(u64 × 3)· 线性和(f64 × 3)· 亮度的一阶/二阶矩(f64 × 2)· 样本数(u32)
///   ⇒ **与遍数无关**。
struct Accum {
    /// 显示域字节和(按遍号定序求和;u64 ⇒ 与顺序无关)。
    total_rgb: Vec<u64>,
    /// 线性域和(f64;**按遍号定序** ⇒ 顺序是结果的一部分)。
    total_lin: Vec<f64>,
    /// 逐像素亮度的一阶矩(统计用)。
    total_lum: Vec<f64>,
    /// 逐像素亮度的二阶矩(统计用)。
    total_sq: Vec<f64>,
    /// 逐像素**已用的样本数**(自适应时每像素不同)。
    counts: Vec<u32>,
    /// 这一轮有没有线性缓冲。
    had_linear: bool,
    /// ★ **AOV 那一遍的产物**(深度/掩码/法线/世界坐标/基色)—— 留到最后用。
    saved_aov: Option<PassAov>,
}

/// ★ **G7:渲染并累加一段遍**(流式累加的核心)。
///
/// · 一次只渲 `chunk` 遍 ⇒ **峰值内存 = 累加器 + chunk 遍**。
/// · 求和顺序 = **遍号**(故障注入时才换成完成顺序)⇒ 与线程数无关、与旧路径逐字节相同。
#[allow(clippy::too_many_arguments)]
fn accumulate_passes(
    accum: &mut Accum,
    start: usize,
    end: usize,
    chunk: usize,
    budget: Option<&Vec<u32>>,
    accumulate_threads: usize,
    fault_completion_order: bool,
    aov_pass_index: usize,
    width: usize,
    height: usize,
    params: &cprime_shade::ShadeParams,
    pass_state: &(impl Fn(usize) -> (Vec<Part>, Basis) + Sync),
    render_with: &(impl Fn(
        &[Part],
        &Basis,
        u64,
        &cprime_shade::ShadeParams,
        Option<&[bool]>,
    ) -> Framebuffer
        + Sync),
) {
    let pixel_count = width * height;
    let mut chunk_start = start;
    while chunk_start < end {
        let chunk_end = (chunk_start + chunk).min(end);
        let chunk_count = chunk_end - chunk_start;
        let base = chunk_start;
        // ---- 渲染这一段(并行 or 串行);结果**按下标(= 遍号)归位** ----
        let (mut passes, completion): (Vec<(PassOutput, Option<Vec<bool>>)>, Vec<usize>) =
            if accumulate_threads > 1 && chunk_count > 1 {
                let ordered = cprime_parallel::run_indexed_ordered(
                    chunk_count,
                    accumulate_threads,
                    |local| {
                        let iteration = base + local;
                        let (sub_parts, sub_basis) = pass_state(iteration);
                        let mask = build_sample_mask(budget, iteration, pixel_count);
                        let frame = render_with(
                            &sub_parts,
                            &sub_basis,
                            iteration as u64,
                            params,
                            mask.as_deref(),
                        );
                        (
                            PassOutput::from_frame(frame, iteration == aov_pass_index),
                            mask,
                        )
                    },
                );
                (ordered.by_index, ordered.completion)
            } else {
                let mut list: Vec<(PassOutput, Option<Vec<bool>>)> = Vec::with_capacity(chunk_count);
                for local in 0..chunk_count {
                    let iteration = base + local;
                    let (sub_parts, sub_basis) = pass_state(iteration);
                    let mask = build_sample_mask(budget, iteration, pixel_count);
                    let frame = render_with(
                        &sub_parts,
                        &sub_basis,
                        iteration as u64,
                        params,
                        mask.as_deref(),
                    );
                    list.push((
                        PassOutput::from_frame(frame, iteration == aov_pass_index),
                        mask,
                    ));
                }
                (list, (0..chunk_count).collect())
            };
        // ★ **AOV 遍**:把它的 AOV(深度/掩码/法线/世界坐标/基色)取出来留到最后。
        if aov_pass_index >= chunk_start && aov_pass_index < chunk_end {
            let local = aov_pass_index - chunk_start;
            accum.saved_aov = passes[local].0.take_aov();
        }
        // ---- 求和:★ **顺序固定为遍号**(0,1,2,…) ----
        //   ★ f64 加法**不满足结合律** ⇒ 顺序必须钉死;
        //     **不按完成顺序**、**不按"每线程一个部分和"**(那两条都会改结果)。
        //   ★ 故障注入(`CPRIME_FAULT_ACCUMULATE_ORDER=completion`)才换成完成顺序
        //     ⇒ 那是**负向测试**用的(证明顺序错了结果就会变 ⇒ 这条判据抓得住)。
        let order: Vec<usize> = if fault_completion_order {
            completion
        } else {
            (0..chunk_count).collect()
        };
        for local in order {
            let (pass, mask) = &passes[local];
            // —— 显示域字节 + 逐像素统计量 ——
            //   ★ 统计量用**显示域亮度**(0…1)⇒ **不依赖线性缓冲**
            //     (线性缓冲的存在会改变阴影落在哪个域 ⇒ 统计不该被那种副作用牵走)。
            for pixel in 0..pixel_count {
                if let Some(mask) = mask {
                    if !mask[pixel] {
                        continue;
                    }
                }
                let offset = pixel * 3;
                accum.total_rgb[offset] += pass.rgb[offset] as u64;
                accum.total_rgb[offset + 1] += pass.rgb[offset + 1] as u64;
                accum.total_rgb[offset + 2] += pass.rgb[offset + 2] as u64;
                // —— 逐像素样本数(**自适应时每像素不同**)——
                accum.counts[pixel] += 1;
                // —— 亮度的一阶/二阶矩(⇒ 方差)——
                let luma = (0.2126 * pass.rgb[offset] as f64
                    + 0.7152 * pass.rgb[offset + 1] as f64
                    + 0.0722 * pass.rgb[offset + 2] as f64)
                    / 255.0;
                accum.total_lum[pixel] += luma;
                accum.total_sq[pixel] += luma * luma;
            }
            // —— 线性域(G5)+ 逐像素统计量(G7)——
            if let Some(lin) = pass.lin.as_ref() {
                accum.had_linear = true;
                for pixel in 0..pixel_count {
                    if let Some(mask) = mask {
                        if !mask[pixel] {
                            continue;
                        }
                    }
                    let value = lin[pixel];
                    for channel in 0..3 {
                        accum.total_lin[pixel * 3 + channel] += value[channel];
                    }
                }
            }
        }
        // ★ **流式**:这一段的产物用完就丢 ⇒ 峰值内存 = 累加器 + chunk 遍。
        drop(passes);
        chunk_start = chunk_end;
    }
}

/// ★ **G7:这一遍的激活掩码**(预算 → 掩码;**纯函数** ⇒ 并行闭包里也能用)。
///
/// `budget[i]` = 像素 i 的样本预算 ⇒ 第 `iteration` 遍参与的像素 = `budget[i] > iteration`。
fn build_sample_mask(
    budget: Option<&Vec<u32>>,
    iteration: usize,
    pixel_count: usize,
) -> Option<Vec<bool>> {
    let budget = budget?;
    let mut mask = vec![false; pixel_count];
    for pixel in 0..pixel_count {
        mask[pixel] = (iteration as u32) < budget[pixel];
    }
    Some(mask)
}

/// ★ **G7:逐像素统计量 + 样本预算的摘要** —— 写进出处(让"采了多少样本"可查)。
#[derive(Clone, Copy, Debug, Default)]
pub struct G7Stats {
    /// 逐像素样本数的最小值。
    pub min_samples: u32,
    /// 逐像素样本数的最大值。
    pub max_samples: u32,
    /// 逐像素样本数的平均值。
    pub mean_samples: f64,
    /// 逐像素方差的最大值(实测)。
    pub max_variance: f64,
    /// 逐像素方差的平均值(实测)。
    pub mean_variance: f64,
    /// 自适应:**实际用的样本总数**(= Σ 逐像素预算)。
    pub adaptive_total: u64,
    /// 自适应:**同样上限下均匀采样的样本总数** ⇒ 两者直接可比。
    pub adaptive_uniform: u64,
    /// 自适应:预算的尺度(方差的 95 分位)。
    pub adaptive_scale: f64,
}

impl PassOutput {
    /// ★ **G7:取走这一遍的 AOV**(深度/掩码/法线/世界坐标/基色)——
    ///   流式累加里,AOV 那一遍的产物要**留到最后**(掩码/深度必须完整)。
    fn take_aov(&mut self) -> Option<PassAov> {
        self.aov.take()
    }
}

/// ★ **G7:渲染时的采样 / AOV 旋钮**(打包成一个结构 ⇒ 参数表不再膨胀)。
///
/// ★ **缺省即不变**:`G7Options::default()` ⇒ 没有掩码、没有基色、不是"线性为准"
///   ⇒ 证据轨的渲染路径与 G7 之前**逐字节相同**。
#[derive(Clone, Copy, Default)]
pub struct G7Options<'a> {
    /// 逐像素**激活掩码**(自适应采样用;`None` ⇒ 全激活 = 均匀采样)。
    pub sample_mask: Option<&'a [bool]>,
    /// 要不要记**逐像素基色**(AOV 的 `albedo` 通道)。
    pub capture_albedo: bool,
    /// ★ **线性为准**:线性缓冲是画面的**权威表示**
    ///   (降噪路径:阴影 / 景深 / PT 都落在线性域 ⇒ 最后由线性重编码出显示字节)。
    pub linear_authoritative: bool,
}

#[allow(clippy::too_many_arguments)]
fn render_frame(
    parts: &[Part],
    camera: &Camera,
    basis: &Basis,
    width: usize,
    height: usize,
    params: &ShadeParams,
    materials: &[Option<Material>],
    details: &[Detail],
    shadow: Option<&ShadowSetup<'_>>,
    geometry: Geometry,
    cylinder_size: CylinderSize,
    env_map: Option<&cprime_shade::env::EnvMap>,
    soiling: &[SoilingEffect],
    detail_textures: &std::collections::BTreeMap<String, material_dsl_core::tex::DetailTexture>,
    // ★ **贴图过滤**(G3):各向异性抽样点数(缺省 1 ⇒ 旧口径)。
    tex_filter: TexFilter,
    threads: usize,
    // ★ **G4:要跳过的件**(背景板那一遍)。
    skip_parts: Option<&[bool]>,
    // ★ **G5:开线性 HDR 缓冲**(HDR 模式)—— 缺省 false ⇒ 证据轨一个字节都不动。
    linear: bool,
    // ★ **G7:采样 / AOV 旋钮**。
    g7: G7Options<'_>,
) -> Framebuffer {
    let mut fb = Framebuffer::new(width, height);
    if linear {
        fb.enable_linear();
    }
    // ★ **G7:AOV 的基色缓冲**(只在要写 AOV 时分配 ⇒ 缺省零开销)。
    if g7.capture_albedo {
        fb.albedo = Some(vec![[0.0; 3]; width * height]);
    }
    // ★ 开了阴影(或 **PBR 档**)才记命中点的世界坐标(缺省时不多花时间 ⇒ 旧行为不变)。
    // ★ **G4 的通道需要世界坐标**(折射要投影、吸收要距离、SSS 要尺度)⇒ 一样要记。
    let g4_needs_world = params.volume_absorption != [0.0, 0.0, 0.0]
        || materials.iter().any(|slot| {
            slot.as_ref()
                .map(|material| material.fx.transmission > 0.0 || material.fx.sss > 0.0)
                .unwrap_or(false)
        });
    fb.capture_world =
        shadow.is_some() || params.shading == cprime_shade::Shading::Pbr || g4_needs_world;
    // 焦距(像素)= 焦距(米) / 像素尺寸(米);主点在画面中心。
    let focal_px = camera.focal_len_m / camera.pixel_size_m;
    // ★ **每米距离对应多少像素** ⇒ 贴图 LOD 的尺度。
    // ★ **每米距离对应多少像素** = 像素尺寸 / 焦距(米)⇒ world_per_px = 距离 × 本值。
    //   (别写成 pixel_size / focal_px —— 那是"每像素多少度"的量纲,会差三个数量级。)
    let world_per_px_per_m = camera.pixel_size_m / camera.focal_len_m;
    let cx = (width as f64 - 1.0) / 2.0;
    let cy = (height as f64 - 1.0) / 2.0;
    // ★ **G1:分带并行光栅化**。
    //   · 线程数 = 1 ⇒ **旧路径**(一个缓冲带 = 整帧)⇒ 逐字节不变;
    //   · 线程数 > 1 ⇒ 帧按**行带**切开,每个线程只写自己那几行
    //     (⇒ 同一个像素只有一个线程写 ⇒ 无数据竞争;每个像素的写入顺序不变
    //      ⇒ "先写者胜"的口径不变 ⇒ 结果与单线程**逐字节相同**)。
    let row_bounds = cprime_parallel::band_bounds(height, threads);
    if row_bounds.len() <= 2 {
        // ★ **G7**:整帧路径 ⇒ 掩码与基色缓冲挂在整帧上。
        if let Some(mask) = g7.sample_mask {
            fb.sample_mask = Some(mask.to_vec());
        }
        draw_scene(
            &mut fb,
            parts,
            skip_parts,
            basis,
            focal_px,
            cx,
            cy,
            params,
            materials,
            details,
            geometry,
            cylinder_size,
            env_map,
            soiling,
            detail_textures,
            world_per_px_per_m,
            tex_filter,
        );
    } else {
        let mut bands: Vec<Framebuffer> = row_bounds
            .windows(2)
            .map(|window| Framebuffer::new_band(width, window[1] - window[0], window[0]))
            .collect();
        for (index, band) in bands.iter_mut().enumerate() {
            band.capture_world = fb.capture_world;
            // ★ **G5**:带缓冲也要开线性缓冲(带内尺寸)⇒ 并回整帧时逐行拷贝。
            if linear {
                band.enable_linear();
            }
            // ★ **G7**:基色缓冲(带内尺寸)。
            if g7.capture_albedo {
                band.albedo = Some(vec![[0.0; 3]; width * band.height]);
            }
            // ★ **G7**:激活掩码按**行带**切(掩码是行主序 ⇒ 这几行是连续的一段)。
            if let Some(mask) = g7.sample_mask {
                let y0 = row_bounds[index];
                band.sample_mask = Some(mask[y0..y0 + band.height].to_vec());
            }
        }
        let parts_mut = cprime_parallel::split_each_mut(&mut bands);
        let mut tasks: Vec<(usize, &mut Framebuffer)> = Vec::with_capacity(parts_mut.len());
        {
            let mut iter = parts_mut.into_iter();
            for window in row_bounds.windows(2) {
                tasks.push((window[0], iter.next().expect("带数与切分数一致")));
            }
        }
        cprime_parallel::run_on_items(tasks, |(_y0, band)| {
            draw_scene(
                band,
                parts,
                skip_parts,
                basis,
                focal_px,
                cx,
                cy,
                params,
                materials,
                details,
                geometry,
                cylinder_size,
                env_map,
                soiling,
                detail_textures,
                world_per_px_per_m,
                tex_filter,
            );
        });
        // ★ **并回整帧**(逐行拷贝 ⇒ 逐字节相同)。
        for (index, band) in bands.iter().enumerate() {
            merge_band(&mut fb, band, row_bounds[index]);
        }
    }
    // ★ 阴影:**只改颜色**(深度与掩码不动)⇒ 暗 ≠ 被遮住。
    if let Some(setup) = shadow {
        // ★ **G5**:HDR 模式把阴影乘在线性辐亮度上(显示模式乘在字节上)。
        if fb.lin.is_some() {
            apply_shadow_to_frame_linear(&mut fb, setup, threads);
        } else {
            apply_shadow_to_frame(&mut fb, setup, threads);
        }
        // ★ **G7:线性为准**(降噪路径)⇒ 阴影**两条路都落**
        //   (线性缓冲必须是画面的完整表示 ⇒ 否则重编码会把阴影丢掉)。
        if g7.linear_authoritative && fb.lin.is_some() {
            apply_shadow_to_frame(&mut fb, setup, threads);
        }
    }
    fb
}

/// ★ **把场景画进一个缓冲带**(光栅化 + 着色)—— 件 → 三角面 → 画。
///
/// ★ 这是 `render_frame` 的**绘制部分**(抽出来是为了让分带并行与单线程走**同一份**代码)。
#[allow(clippy::too_many_arguments)]
fn draw_scene(
    fb: &mut Framebuffer,
    parts: &[Part],
    // ★ **G4:要跳过的件**(背景板那一遍 ⇒ 透射件不画 ⇒ 折射能看见它后面)。
    skip_parts: Option<&[bool]>,
    basis: &Basis,
    focal_px: f64,
    cx: f64,
    cy: f64,
    params: &ShadeParams,
    materials: &[Option<Material>],
    details: &[Detail],
    geometry: Geometry,
    cylinder_size: CylinderSize,
    env_map: Option<&cprime_shade::env::EnvMap>,
    soiling: &[SoilingEffect],
    detail_textures: &std::collections::BTreeMap<String, material_dsl_core::tex::DetailTexture>,
    world_per_px_per_m: f64,
    // ★ **贴图过滤**(G3):各向异性抽样点数(缺省 1 ⇒ 旧口径)。
    tex_filter: TexFilter,
) {
    for (index, part) in parts.iter().enumerate() {
        // ★ **G4:背景板那一遍 ⇒ 透射件不画**(否则它把自己的深度写进深度缓冲 ⇒ 折射看不见后面)。
        if let Some(skip) = skip_parts {
            if skip.get(index).copied().unwrap_or(false) {
                continue;
            }
        }
        // ★ 交接面声明为病态的件**不画**(但保留它的掩码编号 ⇒ 编号与 manifest 仍然对齐)。
        if part.hidden {
            continue;
        }
        let part_index = (index + 1) as u16;
        let material = materials.get(index).and_then(|m| m.as_ref());
        // ★ **脏污**(观测侧):按观感后果把基色往"脏色"混、按通道值调粗糙度。
        //   只改颜色与粗糙度 ⇒ 几何/深度/掩码不动 ⇒ 反查链(I5)与结论隔离(I4)都不破。
        let effect = soiling.iter().find(|effect| effect.part_index == index);
        let base_color = match effect {
            Some(effect) => [
                part.color[0] * (1.0 - effect.mix) + effect.color[0] * effect.mix,
                part.color[1] * (1.0 - effect.mix) + effect.color[1] * effect.mix,
                part.color[2] * (1.0 - effect.mix) + effect.color[2] * effect.mix,
            ],
            None => part.color,
        };
        let roughness_delta = effect.map(|effect| effect.roughness_delta).unwrap_or(0.0);
        let color = [
            (base_color[0].clamp(0.0, 1.0) * 255.0).round() as u8,
            (base_color[1].clamp(0.0, 1.0) * 255.0).round() as u8,
            (base_color[2].clamp(0.0, 1.0) * 255.0).round() as u8,
        ];
        for (tri_index, triangle) in part
            .triangles_with(geometry, cylinder_size)
            .iter()
            .enumerate()
        {
            // ★ 法线:资产给的**每三角面法线**(圆角处平滑)优先;否则用面法线。
            let mesh_normal = part
                .mesh_normals
                .as_ref()
                .and_then(|list| list.get(tri_index))
                .copied();
            // ★ 三顶点法线(逐像素插值用)。
            let mesh_vertex_normals = part
                .mesh_vertex_normals
                .as_ref()
                .and_then(|list| list.get(tri_index))
                .copied();
            // ★ **三顶点 UV**(G3):资产给了 `uvs[]` ⇒ 真 UV 映射;没有 ⇒ 盒投影回落。
            let mesh_uvs = part
                .mesh_uvs
                .as_ref()
                .and_then(|list| list.get(tri_index))
                .copied();
            draw_world_triangle(
                fb,
                basis,
                focal_px,
                cx,
                cy,
                *triangle,
                color,
                part_index,
                params,
                material,
                env_map,
                roughness_delta,
                effect.map(|effect| (effect.color, effect.mix, effect.faces)),
                mesh_normal,
                mesh_vertex_normals,
                mesh_uvs,
                detail_textures,
                world_per_px_per_m,
                tex_filter,
            );
        }
        // ★ 视觉细节层:细节是**宿主件的子几何** ⇒ 像素归属宿主件(掩码序号不变)、
        //   随宿主件一起动(宿主中心已是平移后的世界坐标)。
        for detail in details.iter().filter(|detail| detail.host == part.part_id) {
            let detail_color = detail.base_color();
            let detail_material = detail.material();
            for triangle in detail_triangles(detail, part.center) {
                draw_world_triangle(
                    fb,
                    basis,
                    focal_px,
                    cx,
                    cy,
                    triangle,
                    detail_color,
                    part_index,
                    params,
                    detail_material.as_ref(),
                    env_map,
                    roughness_delta,
                    effect.map(|effect| (effect.color, effect.mix, effect.faces)),
                    None,
                    None,
                    None,
                    detail_textures,
                    world_per_px_per_m,
                    tex_filter,
                );
            }
        }
    }
}

/// ★ **把一个缓冲带并回整帧**(逐行拷贝)⇒ 与单线程路径**逐字节相同**。
fn merge_band(target: &mut Framebuffer, band: &Framebuffer, y0: usize) {
    let width = target.width;
    for row in 0..band.height {
        let dst = (y0 + row) * width;
        let src = row * width;
        target.rgb[dst * 3..(dst + width) * 3].copy_from_slice(&band.rgb[src * 3..(src + width) * 3]);
        target.depth[dst..dst + width].copy_from_slice(&band.depth[src..src + width]);
        target.mask[dst..dst + width].copy_from_slice(&band.mask[src..src + width]);
        target.world[dst..dst + width].copy_from_slice(&band.world[src..src + width]);
        target.normal[dst..dst + width].copy_from_slice(&band.normal[src..src + width]);
        // ★ **G5:线性缓冲也并回**(HDR 模式;逐行拷贝 ⇒ 与单线程逐字节相同)。
        if let (Some(target_lin), Some(band_lin)) = (target.lin.as_mut(), band.lin.as_ref()) {
            target_lin[dst..dst + width].copy_from_slice(&band_lin[src..src + width]);
        }
        // ★ **G7:基色缓冲也并回**(AOV 的 albedo 通道)。
        if let (Some(target_albedo), Some(band_albedo)) =
            (target.albedo.as_mut(), band.albedo.as_ref())
        {
            target_albedo[dst..dst + width].copy_from_slice(&band_albedo[src..src + width]);
        }
    }
}

/// **2×2 SSAA**:先渲到 2× 分辨率,再**逐输出像素归约**(颜色求平均 · 掩码按规则)。
///
/// ★ 为什么不是"边缘特殊处理":抗锯齿 = **多采几遍再归约** ⇒ 边缘像素才不是二值跳变。
/// ★ **帧体长度不变**(仍是 `width × height × channels × bytes_per_channel`)⇒ 与 ADR-0048 无关。
/// ★ 深度:帧缓冲里是**定点整数**(相机空间 z × `DEPTH_SCALE`)⇒ 归约时换算回米
///   (`as f64 / DEPTH_SCALE`)再比;**大小关系不变**(越小越近)⇒ 与模块的"深度最近"口径一致。
///   背景像素的深度是 `i64::MAX` ⇒ 换算后是个大数 ⇒ 永远不会当选"最近"。
#[allow(clippy::too_many_arguments)]
fn render_frame_ssaa(
    parts: &[Part],
    camera: &Camera,
    basis: &Basis,
    width: usize,
    height: usize,
    params: &ShadeParams,
    materials: &[Option<Material>],
    details: &[Detail],
    shadow: Option<&ShadowSetup<'_>>,
    geometry: Geometry,
    cylinder_size: CylinderSize,
    env_map: Option<&cprime_shade::env::EnvMap>,
    soiling: &[SoilingEffect],
    detail_textures: &std::collections::BTreeMap<String, material_dsl_core::tex::DetailTexture>,
    // ★ **贴图过滤**(G3):各向异性抽样点数(缺省 1 ⇒ 旧口径)。
    tex_filter: TexFilter,
    threads: usize,
    // ★ **G4:要跳过的件**(背景板那一遍)。
    skip_parts: Option<&[bool]>,
    // ★ **G5:开线性 HDR 缓冲**(HDR 模式)。
    linear: bool,
    // ★ **G7:采样 / AOV 旋钮**。
    g7: G7Options<'_>,
) -> Framebuffer {
    let big_width = width * 2;
    let big_height = height * 2;
    // ★ **超采样必须保持同一视场**(FOV):投影的焦距以**像素**计,与分辨率无关 ⇒
    //   若在 2× 画布上用同样的焦距像素数,画面里的物体会**缩成一半**(视场被放大了一倍)。
    //   正确做法:2× 那一遍把**像素尺寸减半**(物理传感器不变)⇒ 焦距像素数翻倍 ⇒ 视场不变。
    //   ⇒ 归约之后与不超采样时**同一取景**(这在实现前是个真 bug,已修)。
    let mut big_camera = camera.clone();
    big_camera.pixel_size_m = camera.pixel_size_m / 2.0;
    // ★ **G7:激活掩码扩成 2×**(SSAA 的子样本)—— 一个输出像素的 4 个子样本同生共死。
    let big_mask: Option<Vec<bool>> = g7
        .sample_mask
        .map(|mask| expand_sample_mask_2x(mask, width, height));
    // ★ 阴影在 **2× 子样本**上算(每个子样本各自查表)⇒ 归约后边缘更自然。
    let big = render_frame(
        parts,
        &big_camera,
        basis,
        big_width,
        big_height,
        params,
        materials,
        details,
        shadow,
        geometry,
        cylinder_size,
        env_map,
        soiling,
        detail_textures,
        tex_filter,
        threads,
        skip_parts,
        linear,
        G7Options {
            sample_mask: big_mask.as_deref(),
            capture_albedo: g7.capture_albedo,
            linear_authoritative: g7.linear_authoritative,
        },
    );
    let mut fb = Framebuffer::new(width, height);
    if linear {
        fb.enable_linear();
    }
    // ★ **G7:基色缓冲**(归约后写;AOV 用)。
    if g7.capture_albedo {
        fb.albedo = Some(vec![[0.0; 3]; width * height]);
    }
    // ★ **G1:归约分带并行** —— 每个输出像素只依赖它自己的 2×2 子样本 ⇒ 线程数不改结果。
    {
        let row_bounds = cprime_parallel::band_bounds(height, threads);
        let rgb_parts = cprime_parallel::split_by_bounds(&mut fb.rgb, &row_bounds, width * 3);
        let depth_parts = cprime_parallel::split_by_bounds(&mut fb.depth, &row_bounds, width);
        let mask_parts = cprime_parallel::split_by_bounds(&mut fb.mask, &row_bounds, width);
        let normal_parts = cprime_parallel::split_by_bounds(&mut fb.normal, &row_bounds, width);
        let mut tasks: Vec<(usize, usize, &mut [u8], &mut [i64], &mut [u16], &mut [[f64; 3]])> =
            Vec::with_capacity(rgb_parts.len());
        {
            let mut rgb_iter = rgb_parts.into_iter();
            let mut depth_iter = depth_parts.into_iter();
            let mut mask_iter = mask_parts.into_iter();
            let mut normal_iter = normal_parts.into_iter();
            for window in row_bounds.windows(2) {
                tasks.push((
                    window[0],
                    window[1],
                    rgb_iter.next().expect("带数一致"),
                    depth_iter.next().expect("带数一致"),
                    mask_iter.next().expect("带数一致"),
                    normal_iter.next().expect("带数一致"),
                ));
            }
        }
        cprime_parallel::run_on_items(
            tasks,
            |(y0, y1, rgb, depth_out, mask_out, normal_out)| {
                for y in y0..y1 {
                    for x in 0..width {
                        let mut samples: Vec<cprime_shade::Sample> = Vec::with_capacity(4);
                        let mut nearest_depth = i64::MAX;
                        for dy in 0..2usize {
                            for dx in 0..2usize {
                                let index = (y * 2 + dy) * big_width + (x * 2 + dx);
                                let offset = index * 3;
                                let depth = big.depth[index];
                                if depth < nearest_depth {
                                    nearest_depth = depth;
                                }
                                samples.push(cprime_shade::Sample {
                                    id: big.mask[index],
                                    depth: depth as f64 / DEPTH_SCALE,
                                    rgb: [
                                        big.rgb[offset],
                                        big.rgb[offset + 1],
                                        big.rgb[offset + 2],
                                    ],
                                    // ★ 把子样本的**法线**也带上(归约时要用 ⇒ SSAO 才能工作)
                                    normal: big.normal[index],
                                });
                            }
                        }
                        let averaged = cprime_shade::average_rgb(&samples);
                        let id = cprime_shade::reduce_mask(&samples, params.mask_rule);
                        let local = (y - y0) * width + x;
                        mask_out[local] = id;
                        depth_out[local] = nearest_depth;
                        // ★ **法线也要归约**(取最近深度的那个子样本的法线 ⇒ 与掩码/深度一致)。
                        //   漏了这一步 ⇒ 超采样路径的法线全是 0 ⇒ SSAO 静默失效(实测踩到)。
                        let mut normal = [0.0_f64; 3];
                        for sample in &samples {
                            if (sample.depth * DEPTH_SCALE) as i64 == nearest_depth {
                                normal = sample.normal;
                                break;
                            }
                        }
                        normal_out[local] = normal;
                        let offset = local * 3;
                        rgb[offset] = averaged[0];
                        rgb[offset + 1] = averaged[1];
                        rgb[offset + 2] = averaged[2];
                    }
                }
            },
        );
    }
    // ★ **G5:线性缓冲的 SSAA 归约** —— 2×2 子样本在**线性域**求平均
    //   (显示域求平均会把高光拉低 ⇒ 那正是要消灭的截断)。
    if let (Some(lin_out), Some(big_lin)) = (fb.lin.as_mut(), big.lin.as_ref()) {
        for y in 0..height {
            for x in 0..width {
                let mut sum = [0.0_f64; 3];
                for dy in 0..2usize {
                    for dx in 0..2usize {
                        let index = (y * 2 + dy) * big_width + (x * 2 + dx);
                        let value = big_lin[index];
                        for channel in 0..3 {
                            sum[channel] += value[channel];
                        }
                    }
                }
                lin_out[y * width + x] = [sum[0] / 4.0, sum[1] / 4.0, sum[2] / 4.0];
            }
        }
    }
    // ★ **G7:基色的 SSAA 归约** —— 2×2 子样本求平均(与颜色同一口径)。
    if let (Some(albedo_out), Some(big_albedo)) = (fb.albedo.as_mut(), big.albedo.as_ref()) {
        for y in 0..height {
            for x in 0..width {
                let mut sum = [0.0_f64; 3];
                for dy in 0..2usize {
                    for dx in 0..2usize {
                        let index = (y * 2 + dy) * big_width + (x * 2 + dx);
                        let value = big_albedo[index];
                        for channel in 0..3 {
                            sum[channel] += value[channel];
                        }
                    }
                }
                albedo_out[y * width + x] = [sum[0] / 4.0, sum[1] / 4.0, sum[2] / 4.0];
            }
        }
    }
    fb
}

/// ★ **G7:把输出分辨率的激活掩码扩成 2×**(SSAA 的子样本)。
///
/// 一个输出像素的 4 个子样本**同生共死** ⇒ 掩码在子样本层面仍是"逐输出像素"的。
fn expand_sample_mask_2x(mask: &[bool], width: usize, height: usize) -> Vec<bool> {
    let mut out = vec![false; width * 2 * height * 2];
    for y in 0..height {
        for x in 0..width {
            let value = mask[y * width + x];
            for dy in 0..2usize {
                for dx in 0..2usize {
                    out[(y * 2 + dy) * (width * 2) + (x * 2 + dx)] = value;
                }
            }
        }
    }
    out
}

// ===========================================================================
// 四、产物
// ===========================================================================

/// FNV-1a 64 位(零依赖的确定性哈希)—— 用来写"定义哈希"进出处。
fn fnv1a64(bytes: &[u8]) -> u64 {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for byte in bytes {
        hash ^= *byte as u64;
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    }
    hash
}

fn hex64(value: u64) -> String {
    format!("{value:016x}")
}

fn json_f64(value: f64) -> Json {
    Json::from_f64(value)
}

fn json_vec3(v: [f64; 3]) -> Json {
    Json::arr(vec![json_f64(v[0]), json_f64(v[1]), json_f64(v[2])])
}

/// 写 manifest.json(帧清单 + 出处)。
#[allow(clippy::too_many_arguments)]
#[allow(clippy::too_many_arguments)]
fn build_manifest(
    camera: &Camera,
    extrinsic: &Extrinsic,
    parts: &[Part],
    frames: &[FrameMeta],
    visible_counts: &[Vec<usize>],
    dynamics: &[Dynamics],
    provenance: Json,
    assets_used: &[(String, PathBuf)],
    render_mode: &str,
    // ★ **G5:帧体格式** —— 决定帧表里的 `pixel_format` / `bytes_per_channel` / `rgb_file`。
    frame_format: FrameFormat,
    // ★ **G5:写进帧表的曝光**(HDR 帧体存的是"曝光后的线性值" ⇒ 消费方要知道这个数)。
    exposure: f64,
) -> Json {
    let parts_json: Vec<Json> = parts
        .iter()
        .enumerate()
        .map(|(index, part)| {
            let mask_id = (index + 1) as i64;
            let by_frame: Vec<Json> = visible_counts
                .iter()
                .map(|counts| Json::from_i64(counts.get(index).copied().unwrap_or(0) as i64))
                .collect();
            let visible = visible_counts
                .first()
                .and_then(|counts| counts.get(index).copied())
                .unwrap_or(0);
            jobj! {
                "part_id" => Json::from_str(&part.part_id),
                "member_id" => Json::from_str(&part.member_id),
                "role" => Json::from_str(&part.role),
                "color" => json_vec3(part.color),
                "size" => json_vec3(part.size),
                "offset" => json_vec3(part.center_offset),
                // ↓ 新增(SP-44 可反查):该件在掩码里的编号 + 可见像素数
                "mask_id" => Json::from_i64(mask_id),
                "visible_pixels" => Json::from_i64(visible as i64),
                "visible_pixels_by_frame" => Json::arr(by_frame),
                // ↓ 新增(SP-53):这个件的动力学声明(null = 没声明 ⇒ 按静态几何画)
                "dynamics" => {
                    let entries: Vec<Json> = dynamics
                        .iter()
                        .filter(|d| d.part_id == part.part_id)
                        .map(|entry| {
                            jobj! {
                                "driver" => jobj! {
                                    "owner" => Json::from_str(&entry.owner),
                                    "owner_kind" => Json::from_str(&entry.owner_kind),
                                    "target_id" => Json::from_str(&entry.target_id),
                                    "name" => Json::from_str(&entry.name),
                                },
                                "along" => Json::from_str(&entry.along),
                                "scale" => Json::from_f64(entry.scale),
                                "reference" => Json::from_f64(entry.reference),
                                "note" => Json::from_str(&entry.note),
                            }
                        })
                        .collect();
                    Json::arr(entries)
                }
            }
        })
        .collect();
    let frames_json: Vec<Json> = frames
        .iter()
        .map(|frame| {
            let mut entry = jobj! {
                "frame_id" => Json::from_i64(frame.frame_id),
                "step" => Json::from_i64(frame.step),
                "timestamp" => json_f64(frame.timestamp),
                "camera_id" => Json::from_str(&camera.member_id),
                "width" => Json::from_i64(frame.width as i64),
                "height" => Json::from_i64(frame.height as i64),
                "channels" => Json::from_i64(3),
                // ★ **G5**:帧体格式 ⇒ 像素格式与每通道字节数**跟着变**
                //   (证据轨仍是 `rgb8` / 1 字节 ⇒ 一个字都不动)。
                "bytes_per_channel" => Json::from_i64(match frame_format {
                    FrameFormat::Rgb8 => 1,
                    FrameFormat::Exr => 2,
                }),
                "pixel_format" => Json::from_str(match frame_format {
                    FrameFormat::Rgb8 => "rgb8",
                    FrameFormat::Exr => "rgb16f",
                }),
                "rgb_file" => Json::from_str(&frame.rgb_file),
                "mask_file" => Json::from_str(&frame.mask_file),
                "mask_format" => Json::from_str("u16_part_index"),
            };
            // ★ **G7**:只有开了 AOV 才写这一段(缺省即不变 ⇒ 证据轨清单逐字节不变)。
            if !frame.aov.is_empty() {
                entry.set("aov", Json::arr(frame.aov.clone()));
            }
            // ★ **G5**:只有 HDR 帧体才写这三个字段
            //   (缺省即不变 ⇒ 证据轨的清单**逐字节不变**)。
            if frame_format == FrameFormat::Exr {
                // ★ 帧体里存的是**线性**值(没做 sRGB 编码)⇒ 消费方必须知道。
                entry.set("color_space", Json::from_str("linear-srgb"));
                // ★ 存的是"曝光后的线性辐亮度"⇒ 曝光必须随帧走。
                entry.set("exposure", Json::from_f64(exposure));
                entry.set("container", Json::from_str("openexr-scanline-half"));
                // ★ **G7 边界②(G8 收口)**:**每个通道在哪个域** —— 显式写进帧清单。
                //   · 阴影:在 HDR 路径上乘的是**线性辐亮度**(显示路径乘在字节上)⇒ 这里声明 linear;
                //   · 降噪:吃的是线性缓冲 ⇒ linear;
                //   ⇒ 消费方**不必猜**(G8 的对拍就靠这条把"显示域相似度"与"线性域 RMSE"分开算)。
                //   ★ 只写 HDR 路径 ⇒ 8bit 路径的清单**逐字节不变**(证据轨不动)。
                entry.set("shadow_domain", Json::from_str("linear"));
                entry.set("denoise_domain", Json::from_str("linear"));
            }
            entry
        })
        .collect();
    jobj! {
        "format" => Json::from_str(FORMAT),
        // ★ **这次用到的资产 + 它们的 sha256** ⇒ 结论能追到"当时用的那些文件"。
        "assets" => Json::arr(
            assets_used
                .iter()
                .map(|(id, path)| {
                    let digest = std::fs::read(path)
                        .map(|bytes| format!("sha256:{}", simspace_kernel::sha256::sha256_hex(&bytes)))
                        .unwrap_or_else(|_| "sha256:读不到".to_string());
                    jobj! {
                        "id" => Json::from_str(id),
                        "path" => Json::from_str(&path.display().to_string()),
                        "sha256" => Json::from_str(&digest),
                    }
                })
                .collect(),
        ),
        "renderer" => jobj! {
            "name" => Json::from_str(RENDERER_NAME),
            "version" => Json::from_str(RENDERER_VERSION),
            "seed" => Json::from_i64(0),
            "note" => Json::from_str(if render_mode == "statistical" {
                RENDERER_NOTE_STATISTICAL
            } else {
                RENDERER_NOTE
            }),
            // ★ **轨声明**:这条产物属于**证据轨**(进结论链)还是**展示轨**(只给人看)。
            //   ⇒ 换后端时,消费方一眼能看出"这份产物能不能进结论"。
            "track" => Json::from_str(RENDERER_TRACK),
            // ★ **确定性声明**:本后端在同样输入下**逐字节可复现**吗?
            //   ⇒ 声明是**可被机检验证的**(两遍渲染必须逐字节相同),不是自我介绍。
            // ★ 模式是 `free` ⇒ 不再承诺逐字节可复现(声明随之变);
            //   模式是 `statistical`(G1)⇒ 承诺"统计量相同"(契约 1.1 的三档之一)。
            "deterministic" => Json::from_str(match render_mode {
                "free" => "free",
                "statistical" => "statistical",
                _ => RENDERER_DETERMINISTIC,
            }),
            "deterministic_claim" => Json::from_str(if render_mode == "statistical" {
                RENDERER_STATISTICAL_CLAIM
            } else {
                RENDERER_DETERMINISTIC_CLAIM
            }),
            // ★ **本次渲染用的模式**(1.1 新增):确定性模式 ⇒ 固定采样 + 有序归约 ⇒ 逐字节可复现。
            "mode" => Json::from_str(&render_mode),
            // ★ **能力声明**(1.1 新增)⇒ 消费方按能力选后端;验收脚本实测其中几条。
            "capabilities" => json::parse(RENDERER_CAPABILITIES)
                .unwrap_or_else(|_| Json::obj()),
        },
        "camera" => jobj! {
            "member_id" => Json::from_str(&camera.member_id),
            "resolution_x_px" => Json::from_i64(camera.resolution_x_px as i64),
            "resolution_y_px" => Json::from_i64(camera.resolution_y_px as i64),
            "pixel_size_um" => json_f64(camera.pixel_size_m * 1.0e6),
            "lens_focal_len_m" => json_f64(camera.focal_len_m),
            "extrinsic" => jobj! {
                "eye" => json_vec3(extrinsic.eye),
                "target" => json_vec3(extrinsic.target),
                "up" => json_vec3(extrinsic.up),
            },
        },
        "provenance" => provenance,
        "parts" => Json::arr(parts_json),
        "frames" => Json::arr(frames_json),
    }
}

/// 帧的元数据。
struct FrameMeta {
    frame_id: i64,
    step: i64,
    timestamp: f64,
    width: usize,
    height: usize,
    rgb_file: String,
    mask_file: String,
    /// ★ **G7:AOV 的清单条目**(空 ⇒ 这一帧没写 AOV ⇒ 证据轨的清单逐字节不变)。
    aov: Vec<Json>,
}

// ===========================================================================
// 五、主程序
// ===========================================================================

/// ★ **G5:帧体格式** —— 帧体写成什么样子。
///
/// | 档 | 文件 | 数值域 | 精度 |
/// |---|---|---|---|
/// | `rgb8`(**缺省**·证据轨) | `frame_*.rgb` | 显示域(sRGB 编码之后) | 8 bit/通道 |
/// | `exr`(G5 新增) | `frame_*.exr` | **线性**(不 encode · 只存线性 + 曝光) | 16 bit(half float) |
///
/// ★ **缺省即不变**:`rgb8` ⇒ 证据轨的帧体与清单**一个字节都不动**。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum FrameFormat {
    /// 8bit sRGB(缺省 · 证据轨)。
    Rgb8,
    /// 线性 HDR(half float RGB · EXR 容器)。
    Exr,
}

impl FrameFormat {
    /// 文本 → 帧体格式(不认识 ⇒ `None`)。
    pub fn parse(text: &str) -> Option<FrameFormat> {
        match text {
            "rgb8" | "rgb" => Some(FrameFormat::Rgb8),
            "exr" | "hdr" => Some(FrameFormat::Exr),
            _ => None,
        }
    }

    /// 帧体格式 → 文本(出处用)。
    pub fn as_str(self) -> &'static str {
        match self {
            FrameFormat::Rgb8 => "rgb8",
            FrameFormat::Exr => "exr",
        }
    }
}

/// ★ **G7:AOV 通道** —— `--aov normal,depth,albedo`。
///
/// ★ **AOV 是"新增输出"**:它**不改画面**、**不动掩码** ⇒ 证据轨缺省即不变。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum AovChannel {
    /// **世界坐标法线**(逐像素;单位向量;背景 = `[0,0,0]`)。
    Normal,
    /// **深度**(相机空间 z;**定点**:`round(z_米 × DEPTH_SCALE)`;背景 = `i64::MAX`)。
    Depth,
    /// **基色**(逐像素;**线性域**、不含曝光;背景 = `[0,0,0]`)。
    Albedo,
}

impl AovChannel {
    /// 文本 → 通道(封闭词汇表 ⇒ 拼错就报错)。
    pub fn parse(text: &str) -> Option<AovChannel> {
        match text.trim() {
            "normal" => Some(AovChannel::Normal),
            "depth" => Some(AovChannel::Depth),
            "albedo" => Some(AovChannel::Albedo),
            _ => None,
        }
    }

    /// 通道 → 文本(清单用)。
    pub fn as_str(self) -> &'static str {
        match self {
            AovChannel::Normal => "normal",
            AovChannel::Depth => "depth",
            AovChannel::Albedo => "albedo",
        }
    }
}

fn usage() -> String {
    "用法:cprime_raster [选项]\n\
     \n\
     选项(都有默认值):\n\
     \x20 --space <路径>        空间定义 JSON(默认 apps/laser-engraver/space/le-engraver.json)\n\
     \x20 --map <路径>          视觉映射表 JSON(默认 apps/laser-engraver/catalog/visual-map.json)\n\
     \x20 --out <目录>          输出目录(默认 /tmp/cprime-raster;已存在则覆盖同名文件)\n\
     \x20 --variant <路径>      变体文件(装载期属性覆盖;<量名>@<归属模式>:<成员id>)\n\
     \x20 --space-id <id>       写进出处的空间标识(默认取空间定义文件名)\n\
     \x20 --eye x,y,z           相机眼点(不给 ⇒ 确定性自动取景)\n\
     \x20 --target x,y,z        相机目标点(不给 ⇒ 场景质心)\n\
     \x20 --up x,y,z            相机上方向(默认 0,0,1)\n\
     \x20 --state <步数>        **动态模式**:跑内核 N 步 ⇒ 每步一帧(几何随状态走,SP-53)\n\
     \x20 --state-only <步号>  动态模式里只渲第 k 步(一帧)⇒ 单步重放\n\
     \x20 --key-light-dir <x,y,z>  阴影光向(缺省 = --light-dir;⚠ 不是同一个旋钮:一个算明暗、一个算遮挡)\n\
    \x20 --key-light-intensity <f>  投影光的强度(缺省 = 映射表里的值)\n\
    \x20 --key-light-angle <度>  **面积光**角直径(0…90;缺省 0 = 点光硬阴影;>0 ⇒ 半影)\n\
    \x20 --key-light-samples <N>  面积光方向采样数(1…8;缺省 1;>1 才有半影)\n\
    \x20 --gi-samples <N>    单弹射 GI 采样数(0…64;缺省 0 = 关)\n\
    \x20 --pt-samples <N>    ★ 多弹射路径追踪采样数(0…256;缺省 0 = 关;含 MIS + 命中面真实采样)\n\
    \x20 --pt-bounces <N>    ★ 路径追踪的弹射数(1…32;缺省 4;1 = 单弹射 ⇒ 做对照用)\n\
    \x20 --gi-accel bvh|linear  GI 射线的查询结构(bvh = 空间加速结构,缺省;linear = 线性扫基准;两者逐位一致)\n\
    \x20 --threads <N>       帧内线程数(0 = 自动;**只在 --mode statistical 生效**;别的模式一律单线程)\n\
    \x20 --mode <模式>      渲染模式:deterministic(缺省;固定采样 + 有序归约 ⇒ 逐字节可复现)/\n\
    \x20                   statistical(帧内多线程 + 统计量相同)/ free(不作保证)\n\
    \x20 --jitter on|off     **确定性抖动**(缺省 off;只在 free 模式生效 ⇒ 确定性模式不变)\n\
    \x20 --accumulate <N>    离线累积(1…64;缺省 1 = 关;需要 --jitter on + free)\n\
    \x20 --accumulate-threads <N> ★ 累积遍的并行度(0 = 自动;**只在 free 模式的离线累积上生效**;\n\
    \x20                   各遍彼此独立 ⇒ 并行;★ 求和顺序**按遍号定序** ⇒ 结果与线程数无关)\n\
    \x20 --frame-threads <N>  ★ free 模式的帧内行带并行度(0 = **关** = 缺省;N = N 线程;\n\
    \x20                   **只在 free 模式生效**;deterministic 恒单线程 ⇒ 分片不参与归约 ⇒ 字节不变)\n\
    \x20 --lod off|auto     LOD 选档(缺省 off;auto ⇒ 网格资产带 lods[] 时按屏幕覆盖选档)\n\
    \x20 --tessellate <N>   细分 + 平滑法线(1…4;缺省 1 = 关;位置不动 ⇒ 掩码不变)\n\
    \x20 --displace <米>     位移(0…0.05;缺省 0 = 关;**唯一允许掩码变化的档**)\n\
    \x20 --frame-format <档> ★ 帧体格式(G5:rgb8 | exr;缺省 rgb8 = 证据轨的 8bit sRGB;
\
    \x20                   exr = 线性 HDR 帧体:half float · 不做 sRGB 编码)
\
    \x20 --tex-filter <档>   贴图过滤(G3:bilinear | aniso;缺省 bilinear = 旧口径)\n\
    \x20 --aniso-taps <N>    各向异性抽样点数(G3:1…16;缺省 8)\n\
    \x20 --dof on|off        ★ **景深**(G6:薄透镜;缺省 off = 证据轨逐字节不变)\n\
    \x20 --dof-aperture <米>  光圈半径(缺省 = 焦距 /(2×光圈数);0 = 关)\n\
    \x20 --dof-fnumber <N>   光圈数 f/N(缺省 2.8)⇒ 光圈半径 = 焦距 /(2N)\n\
    \x20 --dof-focus <米>    对焦距离(缺省 = 眼 → 目标点 的距离)\n\
    \x20 --dof-samples <N>   每像素的光圈采样数(1…64;缺省 16)\n\
    \x20 --dof-blades <N>    光圈多边形边数(0 = 圆;≥3 ⇒ bokeh 是正 N 边形)\n\
    \x20 --motion-blur on|off ★ **运动模糊**(G6:两状态之间的多子帧平均;缺省 off)\n\
    \x20 --motion-blur-samples <N> 子帧数(1…64;缺省 8)\n\
    \x20 --motion-blur-shutter <f> 快门占比(0…1;缺省 1 = 整个状态间隔)\n\
    \x20 --bloom on|off      ★ **光晕**(G6:线性域阈值 + 多尺度模糊;缺省 off)\n\
    \x20 --bloom-threshold <v> 线性域阈值(缺省 0.75 = 色调映射肩部 ⇒ 只有高光发光)\n\
    \x20 --bloom-intensity <v>  强度(缺省 0.15)\n\
    \x20 --bloom-levels <N>  多尺度层数(1…8;缺省 5)\n\
    \x20 --bloom-radius <px> 每级的高斯半径(该级像素;缺省 2.0)\n\
    \x20 --shadow on|off        渲阴影(第二遍几何;缺省 off = 旧行为)\n\
    \x20 --shadow-weights legacy|fixed  光深度图的重心坐标口径(G8.5 定档·G8.6 改缺省):\n\
    \x20                        缺省 fixed(权重按顶点归位 ⇒ 阴影几何是对的)· legacy =\n\
    \x20                        旧口径(权重被轮转 ⇒ 阴影大面积错乱)⇒ 只用来复现旧字节\n\
    \x20 --dump-envelope <路径>  把动态模式那次内核跑的信封(含判定记录)导出来(诊断用)\n\
     \x20 --state-every <N>     动态模式下每 N 步出一帧(缺省 1 = 每步一帧)\n\
     \x20 --orbit-deg <度>      相机绕 target 的水平环绕总角度(缺省 0 = 不环绕)\n\
     \x20 --orbit-radius <米>   环绕半径(缺省 = |eye−target|;给了就保持方位与仰角)\n\
     \x20 --carve-trail         叠加「已雕刻路径」(真实状态:头位置 + beam_power;**只写 RGB**)\n\
     \x20 --carve-trail-max <N>  轨迹最多保留多少个点(缺省 6000)\n\
     \x20 --texture <none|auto|checker|stripe|gradient|rings>  纹理种类(缺省 none = 不上纹理)\n\
     \x20 --texture-scale <f>   纹理 uv 缩放的全局倍数(缺省 1.0)\n\
     \x20 --texture-only <part_id>  只给这一个件上纹理(便于验证「差异只出现在着色的件上」)\n\
    \x20 --shading <flat|lambert>  着色方式(缺省 flat = 单色旧行为;lambert = 漫反射 + 环境光)\n\
    \x20 --ambient <f>       Lambert 的环境光项(缺省 0.25;纯黑的面没法看)\n\
    \x20 --light-dir <x,y,z>  光向(世界坐标,指向光源;缺省 0.4,-0.6,0.7)\n\
    \x20 --ssaa <1|2>        抗锯齿子采样数(缺省 1 = 不抗锯齿;2 = 2×2 SSAA)\n\
    \x20 --resolution <WxH>    基准分辨率(默认用 camera 成员的 resolution_x_px/y_px;只改观测)\n\
     \x20 --resolution-alternate <WxH>  交替分辨率(默认 = 基准)\n\
     \x20 --frames <N>          帧数(默认 1;几何静态 ⇒ 各帧像素相同,只有步号/时间戳不同)\n\
     \x20 --step <n>            起始步号(默认 0)\n\
     \x20 --timestamp <秒>      起始时间戳(默认 0;**不用墙钟** ⇒ 逐字节可复现)\n\
     \x20 --dt <秒>             帧间时间步长(默认 0.002)\n\
     \x20 --help                打印这段说明\n\
     \n\
     两种模式:**静态模式**(不给 --state)⇒ `--frames N` 帧同一几何;**动态模式**\n\
     (给 --state N)⇒ 跑内核 N 步、每步一帧、帧的 step/time 取自那一步的快照。\n\
     动态模式下 `--frames` 不起作用(帧数 = 步数);`--state-only k` 只渲第 k 步。\n\
     分辨率轮换规则:**帧序号从 0 起 —— 偶数序号用 --resolution(基准),奇数序号用\n\
     --resolution-alternate(交替)**;没给交替档时两档相同 ⇒ 全部帧同一分辨率。\n\
     每一帧的 width/height 都按该帧实际分辨率如实写进 manifest.frames[]。\n\
     \n\
     产物字段(manifest.json):\n\
     \x20 · parts[].mask_id —— 该件在掩码里的编号(掩码 u16 值 = 该编号;0 = 背景)\n\
     \x20 · parts[].visible_pixels / visible_pixels_by_frame —— 该件各帧的可见像素数\n\
     \x20 · provenance.parts_not_drawn —— 基准帧可见像素为 0 的件(该帧不可观测 ⇒ 进未覆盖槽)\n\
     \x20 · provenance.declarations_consumed —— 渲染器实际读到的声明(声明-消费对账)\n\
     \x20 · provenance.mask_index_convention —— 掩码编号约定\n\
     \x20 · provenance.resolution_override —— 分辨率是否被显式覆盖(只改观测,不改物理结论)\n\
     \x20 · provenance.texturing / texture_scale / materials_applied —— 纹理旋钮与上了纹理的件\n\
     \x20 · provenance.state_every / camera_orbit / carve_trail —— 本轮新增的三个观测侧旋钮\n\
     \x20 · provenance.details —— 视觉细节层挂了几个细节(只在真挂了时写)\n\
     \n\
     视觉细节层:读视觉映射表的 `details` 段(不需要命令行参数)。每条细节挂在某个件上;\n\
     kind = box(长方体)/ cylinder(12 边棱柱);offset 相对宿主件中心;细节像素**归属宿主件**\n\
     (掩码序号不变);校验不通过 ⇒ 清楚报错 + 退出码 2(不静默忽略)。\n\
     \n\
     退出码:0 成功 · 1 输入/映射表有问题(未产出) · 2 用法错或文件读不到"
        .to_string()
}

/// 解析 `WxH`(例如 `320x240`)。
fn parse_resolution(text: &str, what: &str) -> Result<(u32, u32), String> {
    let (left, right) = text
        .split_once(['x', 'X'])
        .ok_or_else(|| format!("{what} 要写成 宽x高(例如 320x240),收到 {text:?}"))?;
    let width: u32 = left
        .trim()
        .parse()
        .map_err(|_| format!("{what} 的宽 {left:?} 不是正整数"))?;
    let height: u32 = right
        .trim()
        .parse()
        .map_err(|_| format!("{what} 的高 {right:?} 不是正整数"))?;
    if width < 1 || height < 1 {
        return Err(format!("{what} 的宽高必须 ≥ 1(收到 {width}x{height})"));
    }
    Ok((width, height))
}

fn parse_vec3(text: &str, what: &str) -> Result<[f64; 3], String> {
    let parts: Vec<&str> = text.split(',').map(|s| s.trim()).collect();
    if parts.len() != 3 {
        return Err(format!("{what} 要写成 x,y,z(三个数),收到 {text:?}"));
    }
    let mut out = [0.0_f64; 3];
    for (index, slot) in out.iter_mut().enumerate() {
        *slot = parts[index]
            .parse::<f64>()
            .map_err(|_| format!("{what} 的第 {} 个分量 {text:?} 不是数字", index + 1))?;
    }
    Ok(out)
}

// =============================================================================
/// 帧的**显示域测光值**(0…1)⇒ 自动曝光用。
///
/// ★ 为什么用**分位数**而不是平均:算术平均会被**大片亮天空**拉高,
///   对数平均会被**大片黑件**拉低 —— 实测两个都不稳。
///   ⇒ 用 **90 分位**(中灰以上的主体)⇒ 两头都不容易被带偏。
fn meter_luminance(rgb: &[u8], mask: &[u16]) -> f64 {
    if rgb.is_empty() {
        return 0.0;
    }
    // ★ **只测主体**(掩码 > 0 的像素):背景那片亮天空**不该决定曝光**
    //   (实测:连天空一起测 ⇒ 90 分位恒为 1.0 ⇒ 曝光被天空绑架)。
    let mut values: Vec<f64> = Vec::with_capacity(rgb.len() / 3);
    for (index, chunk) in rgb.chunks_exact(3).enumerate() {
        let is_subject = mask.get(index).map(|value| *value > 0).unwrap_or(true);
        if !is_subject {
            continue;
        }
        values.push(
            (0.2126 * chunk[0] as f64 + 0.7152 * chunk[1] as f64 + 0.0722 * chunk[2] as f64) / 255.0,
        );
    }
    if values.is_empty() {
        // ★ 一片背景(没有主体)⇒ 退回测全图
        return meter_all(rgb);
    }
    values.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let index = ((values.len() as f64) * 0.9).floor() as usize;
    values[index.min(values.len() - 1)]
}

/// ★ **G5:HDR 模式的测光**—— 量"线性值经**显示变换**之后"的亮度。
///
/// ★ 为什么这么量:自动曝光的语义是"画面亮不亮"⇒ 必须量**显示域**的值;
///   但 HDR 帧里存的是线性值 ⇒ 先走一遍显示变换(色调映射 + 编码 + 量化)再量。
/// ★ 与显示路径**同口径**(同样的色调映射、同样的 8bit 量化)⇒ 曝光决策一致。
fn meter_luminance_linear(
    fb: &Framebuffer,
    params: &cprime_shade::ShadeParams,
) -> f64 {
    let lin = match fb.lin.as_ref() {
        Some(lin) => lin,
        None => return 0.0,
    };
    let mut display: Vec<u8> = Vec::with_capacity(lin.len() * 3);
    for pixel in lin.iter() {
        // ★ 走**同一份显示链**:钳位(PBR 档)→ 色调映射 → 编码 → 量化。
        let clamped = if params.shading == cprime_shade::Shading::Pbr {
            [
                pixel[0].clamp(0.0, 1.0),
                pixel[1].clamp(0.0, 1.0),
                pixel[2].clamp(0.0, 1.0),
            ]
        } else {
            *pixel
        };
        let mapped = cprime_shade::shade_tonemap(clamped, params);
        let encoded = [
            params.color_management.encode(mapped[0]),
            params.color_management.encode(mapped[1]),
            params.color_management.encode(mapped[2]),
        ];
        let bytes = cprime_shade::quantize_color(encoded);
        display.extend_from_slice(&bytes);
    }
    meter_luminance(&display, &fb.mask)
}

/// 测**全图**的 90 分位(没有主体时的退路)。
fn meter_all(rgb: &[u8]) -> f64 {
    let mut values: Vec<f64> = Vec::with_capacity(rgb.len() / 3);
    for chunk in rgb.chunks_exact(3) {
        values.push(
            (0.2126 * chunk[0] as f64 + 0.7152 * chunk[1] as f64 + 0.0722 * chunk[2] as f64) / 255.0,
        );
    }
    if values.is_empty() {
        return 0.0;
    }
    values.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let index = ((values.len() as f64) * 0.9).floor() as usize;
    values[index.min(values.len() - 1)]
}

// ★ **调用面**:宿主程序**不经过 CLI**也能用这个引擎
// =============================================================================

/// 一次渲染的**结构化请求**。
///
/// ★ 为什么要有它:CLI 是"给人敲的";宿主程序(引擎、流水线、测试、另一个后端)
///   更想要**一个函数**:给路径、给旋钮、拿回帧。
/// ★ 诚实的边界:旋钮目前仍是 **CLI 形状**(`extra_args`)⇒ 下一步把它们结构化
///   (每个旋钮一个字段 + 一份默认值表)⇒ 那时请求对象才完全自洽。
#[derive(Clone, Debug)]
pub struct RenderRequest {
    /// 空间定义(真源)。
    pub space_path: PathBuf,
    /// 视觉映射表(观测侧口径)。
    pub map_path: PathBuf,
    /// 交接面文件(给了 ⇒ 只读它、不跑内核)。
    pub pose_path: Option<PathBuf>,
    /// 产物目录。
    pub out_dir: PathBuf,
    /// 额外旋钮(与 CLI 同名同义)。
    pub extra_args: Vec<String>,
}

impl RenderRequest {
    /// 一个"照常用法"的请求:默认空间 + 默认映射表 + 静态模式。
    pub fn standard() -> RenderRequest {
        RenderRequest {
            space_path: PathBuf::from("apps/laser-engraver/space/le-engraver.json"),
            map_path: PathBuf::from("apps/laser-engraver/catalog/visual-map.json"),
            pose_path: None,
            out_dir: PathBuf::from("/tmp/cprime-raster"),
            extra_args: Vec::new(),
        }
    }
}

/// 一次渲染的**产物**(清单 + 帧)。
#[derive(Clone, Debug)]
pub struct RenderOutput {
    /// 帧清单(契约 `cprime-frames/1.1`)。
    pub manifest: Json,
    /// 每一帧:帧体(RGB8)与掩码(u16)。
    pub frames: Vec<FrameOutput>,
}

/// 一帧的像素产物。
#[derive(Clone, Debug)]
pub struct FrameOutput {
    /// 帧名(如 `raw/frame_00000.rgb`)。
    pub rgb_name: String,
    /// 帧体(RGB8 · 行优先)。
    pub rgb: Vec<u8>,
    /// 掩码名(如 `raw/frame_00000.mask`)。
    pub mask_name: String,
    /// 掩码(u16 · 行优先;0 = 背景)。
    pub mask: Vec<u8>,
}

/// ★ **渲染一次**并把产物**拿回来**(不替宿主写文件)。
///
/// ⇒ 宿主程序(引擎 / 流水线 / 测试)可以**直接调这个函数**,
///   产物在内存里 ⇒ 想怎么存就怎么存(存帧契约、存别的引擎的格式、存数据库…)。
///
/// ★ 旋钮走 `extra_args`(CLI 同名同义)⇒ 这一层先稳住"调用面",
///   旋钮的结构化是下一步。
pub fn render(request: &RenderRequest) -> Result<RenderOutput, String> {
    let mut args: Vec<String> = Vec::new();
    args.push("--space".to_string());
    args.push(request.space_path.display().to_string());
    args.push("--map".to_string());
    args.push(request.map_path.display().to_string());
    args.push("--out".to_string());
    args.push(request.out_dir.display().to_string());
    if let Some(pose) = &request.pose_path {
        args.push("--pose".to_string());
        args.push(pose.display().to_string());
    }
    args.extend(request.extra_args.iter().cloned());

    let code = run_with_args(args);
    if code != 0 {
        return Err(format!(
            "渲染没成功(退出码 {code})⇒ 产物目录 {} 里可能有半成品",
            request.out_dir.display()
        ));
    }

    // ---- 把产物读回来 ----
    let manifest_path = request.out_dir.join("manifest.json");
    let manifest_text = std::fs::read_to_string(&manifest_path)
        .map_err(|err| format!("读不了清单 {}:{err}", manifest_path.display()))?;
    let manifest = json::parse(&manifest_text)
        .map_err(|err| format!("清单不是合法 JSON {}:{err}", manifest_path.display()))?;

    let raw_dir = request.out_dir.join("raw");
    let mut frames: Vec<FrameOutput> = Vec::new();
    if let Ok(entries) = std::fs::read_dir(&raw_dir) {
        let mut names: Vec<String> = entries
            .flatten()
            .map(|entry| entry.file_name().to_string_lossy().to_string())
            .filter(|name| name.ends_with(".rgb"))
            .collect();
        names.sort();
        for name in names {
            let mask_name = name.replace(".rgb", ".mask");
            let rgb = std::fs::read(raw_dir.join(&name))
                .map_err(|err| format!("读不了帧体 {name}:{err}"))?;
            let mask = std::fs::read(raw_dir.join(&mask_name))
                .map_err(|err| format!("读不了掩码 {mask_name}:{err}"))?;
            frames.push(FrameOutput {
                rgb_name: format!("raw/{name}"),
                rgb,
                mask_name: format!("raw/{mask_name}"),
                mask,
            });
        }
    }
    Ok(RenderOutput { manifest, frames })
}

/// ★ **CLI 的入口**(库层):参数解析 + 跑起来 ⇒ 二进制只是它的一层壳。
pub fn run_cli() -> std::process::ExitCode {
    std::process::ExitCode::from(run_with_args(std::env::args().skip(1).collect()) as u8)
}

/// ★ **引擎的入口(参数向量)**:CLI 只是它的一层壳 ⇒ 宿主程序可以直接调它。
fn run_with_args(args: Vec<String>) -> i32 {
    let mut space_path = PathBuf::from("apps/laser-engraver/space/le-engraver.json");
    let mut map_path = PathBuf::from("apps/laser-engraver/catalog/visual-map.json");
    let mut out_dir = PathBuf::from("/tmp/cprime-raster");
    let mut variant_paths: Vec<PathBuf> = Vec::new();
    let mut space_id: Option<String> = None;
    let mut eye: Option<[f64; 3]> = None;
    let mut target: Option<[f64; 3]> = None;
    let mut up: Option<[f64; 3]> = None;
    let mut state_every: i64 = 1;
    let mut orbit_deg: f64 = 0.0;
    let mut orbit_radius: Option<f64> = None;
    let mut carve_trail: bool = false;
    let mut carve_trail_max: usize = 6000;
    let mut texture_kind: String = "none".to_string();
    let mut texture_scale: f64 = 1.0;
    let mut texture_only: Option<String> = None;
    let mut state_steps: Option<i64> = None;
    let mut state_only: Option<i64> = None;
    // ★ 交接面模式:渲染器**只读**物理交出来的帧快照,不再自己跑内核(方向摆正)。
    let mut pose_path: Option<std::path::PathBuf> = None;
    let mut pose_dir: Option<std::path::PathBuf> = None;
    // ★ 材质 DSL 目录(新路径):材质从 DSL 编译来;不给就沿用视觉映射表的 `materials[]`(旧路径)。
    let mut material_dsl_dir: Option<std::path::PathBuf> = None;
    // ★ 色调映射(显示层曲线;缺省 none ⇒ 旧行为逐字节不变)。
    let mut tone_map = cprime_shade::ToneMap::None;
    // ★ 环境模型(缺省 none ⇒ 旧行为逐字节不变)—— 观感参数,不是物理量。
    let mut environment = cprime_shade::Environment::None;
    // ★ **SSAO**(屏幕空间环境光遮蔽):`--ssao <采样数>`;0 = 关(缺省 ⇒ 旧行为逐字节不变)。
    let mut ssao_samples: u32 = 0;
    // ★ **单弹射 GI**:`--gi-samples <N>`;0 = 关(缺省 ⇒ 旧行为逐字节不变)。
    let mut gi_samples: u32 = 0;
    // ★ **多弹射路径追踪**(G2):`--pt-samples <N>`;0 = 关(缺省 ⇒ 旧行为逐字节不变)。
    let mut pt_samples: u32 = 0;
    // ★ **路径追踪的弹射数**(G2):`--pt-bounces <N>`(1…32;缺省 4)⇒ 1 = 单弹射(对照组)。
    let mut pt_bounces: u32 = 4;
    // ★ **确定性抖动**(L3-a):`--jitter on` ⇒ PCF/GI 的采样表按**像素哈希**旋转
    //   (固定序列 ⇒ 仍可复现;**只在 free 模式生效** ⇒ 确定性模式逐字节不变)。
    let mut jitter_requested = false;
    // ★ **离线累积**(L3-b):`--accumulate N` ⇒ 渲 N 遍(抖动逐遍换段)取平均 ⇒ 收敛;
    //   缺省 1 = 旧行为。**需要抖动**(否则各帧相同 ⇒ 平均无意义)。
    let mut accumulate: u32 = 1;
    // ★ **LOD 选档**(L4-a):`--lod auto` ⇒ 网格资产带 `lods[]` 时按屏幕覆盖选档;
    //   缺省 off ⇒ 永远用主网格(旧行为逐字节不变)。
    let mut lod_auto = false;
    // ★ **细分 + 平滑法线**(L4-b):`--tessellate <N>`(1 = 关,缺省;≤4);
    //   位置不动 ⇒ 剪影/掩码逐字节不变;棱边受光变圆润(Phong 型)。
    let mut tessellate_factor: u32 = 1;
    // ★ **位移**(L4-c):`--displace <米>`;0 = 关(缺省 ⇒ 逐字节不变);
    //   幅值超过像素投影尺寸的件剪影会变 ⇒ 全阶梯唯一允许掩码变化的档(出处双写)。
    let mut displace_amount: f64 = 0.0;
    // ★ **G3:贴图过滤**(`--tex-filter`):缺省 `bilinear`(各向同性 = 旧口径 ⇒ 逐字节不变);
    //   `aniso` ⇒ 沿长轴多抽样(各向异性过滤)。
    //   ★ 两个旋钮**与顺序无关**:先解析两个,最后合成 `tex_filter`。
    let mut tex_filter_aniso = false;
    // ★ **G5:帧体格式**(缺省 rgb8 ⇒ 证据轨逐字节不变)。
    let mut frame_format: FrameFormat = FrameFormat::Rgb8;
    // ★ **G3:各向异性抽样点数**(`--aniso-taps`):缺省 8(钳 1…16)。
    let mut aniso_taps: usize = 8;
    // ★ **G6:相机与镜头效果** —— 三个新旋钮组,**缺省全关** ⇒ 证据轨逐字节不变。
    //   · **景深**(薄透镜):光圈半径 + 对焦距离 + 光圈多边形采样。
    let mut dof_enabled = false;
    //     光圈半径(米);`None` ⇒ 按**光圈数**从焦距算(缺省 f/2.8)。
    let mut dof_aperture: Option<f64> = None;
    //     光圈数 f/N(缺省 2.8)⇒ 光圈半径 = 焦距 /(2N)。
    let mut dof_fnumber: f64 = 2.8;
    //     对焦距离(米);`None` ⇒ **自动**(眼 → 目标点 的距离)。
    let mut dof_focus: Option<f64> = None;
    //     每像素的光圈采样数(缺省 16)。
    let mut dof_samples: usize = 16;
    //     光圈多边形的边数(0/1/2 = 圆;≥3 = 正 N 边形 ⇒ bokeh 是多边形)。
    let mut dof_blades: usize = 0;
    //   · **运动模糊**:两个状态之间按时间抖动的多子帧平均(确定性序列)。
    let mut motion_blur_enabled = false;
    //     子帧数(缺省 8)⇒ 也决定"至少渲几遍"。
    let mut motion_blur_samples: usize = 8;
    //     快门占比(缺省 1.0 = 整个状态间隔;0.5 = 间隔的后一半)。
    let mut motion_blur_shutter: f64 = 1.0;
    //   · **光晕**:线性域阈值提取 + 多尺度模糊。
    let mut bloom_enabled = false;
    //     线性域阈值(曝光后的线性辐亮度;缺省 0.75 = 色调映射的肩部 ⇒ 只有高光发光)。
    let mut bloom_threshold: f64 = 0.75;
    //     强度(缺省 0.15)⇒ 加回去的比例。
    let mut bloom_intensity: f64 = 0.15;
    //     多尺度层数(缺省 5)。
    let mut bloom_levels: usize = 5;
    //     每级的高斯半径(该级像素;缺省 2.0)。
    let mut bloom_radius: f64 = 2.0;
    // ★ **G7:AOV 输出**(`--aov normal,depth,albedo`)—— **新增输出**,不改画面。
    //   缺省空 ⇒ 一个 AOV 文件都不写(证据轨的清单逐字节不变)。
    let mut aov_channels: Vec<AovChannel> = Vec::new();
    // ★ **G7:降噪**(`--denoise off|bilateral`)—— 缺省 off ⇒ 画面一个字节都不动。
    let mut denoise_mode: cprime_denoise::DenoiseMode = cprime_denoise::DenoiseMode::Off;
    //   窗口半径(像素;缺省 2;`0` ⇒ 恒等映射 ⇒ "同管线无滤波"的对照组口径)。
    let mut denoise_radius: usize = 2;
    //   三个高斯尺度(缺省见 `DenoiseParams::default`):
    //   · 颜色项(对数亮度比)· 法线项(1 − n·n)· 深度项(相对深度差)。
    let mut denoise_sigma_color: Option<f64> = None;
    let mut denoise_sigma_normal: Option<f64> = None;
    let mut denoise_sigma_depth: Option<f64> = None;
    // ★ **G7:自适应采样**(`--adaptive-samples N`)—— 0 = 关(缺省 ⇒ 均匀采样)。
    //   N = 每个像素的**样本上限**(= 均匀采样时的遍数 ⇒ 两者可直接比)。
    let mut adaptive_samples: u32 = 0;
    //   每个像素的样本下限(缺省 4)。
    let mut adaptive_min: u32 = 4;
    //   探测遍数(用来估方差;缺省 8)。
    let mut adaptive_probe: u32 = 8;
    // ★ **预设档**:`--preset quality` 一键给出"好看的图"(Lambert + ACES + 2×SSAA + SSAO + 阴影 + 棱柱几何)。
    //   缺省 `legacy` ⇒ 旧行为逐字节不变。
    let mut preset_quality = false;
    // ★ **展示轨预设**(L5):`--preset cinematic` ⇒ 全部画质能力 + free 模式声明;
    //   证据轨(quality)**一字不动**(13l 基准安全);位移不进预设(改掩码 ⇒ 显式旋钮)。
    let mut preset_cinematic = false;
    // ★ 光强配平:直接光与环境光的比例(观感参数;缺省 1.0 ⇒ 旧行为不变)。
    let mut light_intensity = 1.0_f64;
    // ★ **色彩管理**:`--color-management srgb` ⇒ 光照数学在**线性**空间做(缺省 off ⇒ 旧行为逐字节不变)。
    // ★ **场景曝光**(线性域的整体倍率;缺省 1.0 ⇒ 旧行为逐字节不变)。
    let mut exposure: Option<f64> = None;
    // ★ 用 `Option` ⇒ **显式给的旋钮优先于预设档**(质量档只在没给时填 srgb)。
    let mut color_management: Option<cprime_shade::ColorManagement> = None;
    // ★ **BRDF 能量拆分**(`--brdf-energy split` ⇒ 漫反射按 (1−E_o)(1−E_i) 缩 +
    //   镜面一阶多重散射补偿;缺省 legacy ⇒ 旧行为逐字节不变)。
    let mut brdf_energy = cprime_shade::BrdfEnergy::Legacy;
    // ★ **G4:体积吸收**(均质介质的 σ_a,单位 1/m;缺省全 0 ⇒ 关 ⇒ 逐字节不变)。
    let mut volume_absorption = [0.0_f64; 3];
    // ★ **G4:路径追踪的镜面弹射**(缺省关 ⇒ 与 G2 的 PT 逐字节相同)。
    let mut pt_specular = false;
    // ★ **渲染模式**:`deterministic`(固定采样 + 有序归约 ⇒ 逐字节可复现)/ `free`
    //   (允许非确定性的采样与归约)。★ 目前 `free` 与 `deterministic` **渲出来相同**
    //   —— 它是**承诺的边界**,不是行为开关;等采样随机化进来时它才有区别。
    // ★ **G1 新增 `statistical`**:帧内**多线程**(按行带分片)+ 如实声明"统计量相同"。
    //   `deterministic` / `free` 一律**单线程** ⇒ 证据轨逐字节不变。
    let mut render_mode = String::from("deterministic");
    // ★ **线程数**(G1):0 = 自动(本机可用并行度);**只在 statistical 模式生效**。
    let mut threads_requested: usize = 0;
    // ★ **G6.5:累积遍的并行度** —— 0 = 自动(本机可用并行度)。
    //   ★ **只影响"离线累积"的遍间并行**(free 模式);**不改帧内并行度**(那是 `--threads` 的事)
    //   ⇒ 两个旋钮各管各的,互不干扰。
    let mut accumulate_threads_requested: usize = 0;
    // ★ **G7:流式累加的内存窗口**(几遍一次)—— 峰值内存 = 窗口 × 一遍的帧体
    //   ⇒ **与遍数无关、也与线程数无关**;并行度上限 = 窗口大小(内存与并行度在这里耦合)。
    let mut accumulate_window: usize = 16;
    // ★ **G6.6:free 模式的帧内行带并行度** —— 0 = **关**(缺省;free 模式保持单线程)· N = N 线程。
    //   ★ **只影响 free 模式**;`deterministic` **恒单线程**(即使显式给了也不生效 · 不写出处)。
    let mut frame_threads_requested: usize = 0;
    // ★ **GI 加速结构**(G1):缺省 `bvh`(SAH 空间加速结构);`linear` = 线性扫(基准/回归护栏)。
    //   两条路径**逐位一致**(对拍机检守着)⇒ 缺省即不变在**字节口径**上成立。
    let mut gi_accel_bvh = true;
    let mut env_intensity = 1.0_f64;
    // ★ **自动曝光**:按环境贴图的平均亮度反推曝光倍数 ⇒ 真 HDRI 接进来就能用。
    let mut auto_exposure = false;
    // ★ 自动曝光的**测画面**模式:渲一遍量平均亮度 ⇒ 定曝光 ⇒ 重渲。
    //   (环境贴图平均亮度只是**入射**亮度 ⇒ 当代理会把画面配歪 —— 本轮实测踩到)
    let mut auto_exposure_measure = false;
    // ★ 自动曝光的目标平均亮度(观感参数)。
    let mut auto_exposure_target = 0.18_f64;
    // ★ 真几何资产目录(可选):`--geometry-assets <目录>` ⇒ `<part_id>.mesh.json`。
    let mut geometry_assets_dir: Option<std::path::PathBuf> = None;
    // ★ 细节贴图目录(可选):`--texture-dir <目录>` ⇒ `<名字>.tex.json`。
    let mut texture_dir: Option<std::path::PathBuf> = None;
    // ★ 观测侧脏污场目录(可选):`--soiling-dir <目录>` ⇒ `step_*.json`。
    let mut soiling_dir: Option<std::path::PathBuf> = None;
    // ★ 环境贴图(可选):`--env-asset <文件>` ⇒ IBL-lite 的采样源。
    let mut env_asset_path: Option<std::path::PathBuf> = None;
    // ★ 几何近似模式(缺省 box ⇒ 旧行为逐字节不变)与圆柱尺寸约定(真源没写明 ⇒ 显式给)。
    let mut geometry = Geometry::Box;
    let mut cylinder_size = CylinderSize::Diameter;
    let mut resolution: Option<(u32, u32)> = None;
    let mut resolution_alternate: Option<(u32, u32)> = None;
    let mut frames: i64 = 1;
    let mut start_step: i64 = 0;
    let mut start_timestamp: f64 = 0.0;
    let mut dt: f64 = 0.002;
    // ★ 观测侧的真实度旋钮(SP-54):缺省 = 旧行为(单色 · 不抗锯齿)。
    let mut shading = Shading::Flat;
    let mut ambient: f64 = 0.25;
    let mut light_dir: [f64; 3] = [0.4, -0.6, 0.7];
    let mut ssaa: u32 = 1;
    let mask_rule = MaskRule::NearestDepth;
    // ★ 阴影线的旋钮(SP-56):`--shadow` 缺省 **off** ⇒ 旧行为逐字节不变。
    // ★★ **G8.5 定档 · G8.6 改缺省**:光深度图的重心坐标口径 —— 缺省 **`fixed`**
    //   (权重按顶点归位 ⇒ 阴影的几何是对的);`legacy` = 旧口径(权重被轮转 ⇒ 阴影大面积错乱)
    //   ⇒ **保留**为"复现旧字节"的档(显式 `--shadow-weights legacy` 仍可用)。
    let mut shadow_weights = cprime_light::ShadowWeights::default();
    let mut key_light_dir: Option<[f64; 3]> = None;
    let mut key_light_intensity: Option<f64> = None;
    // ★ **面积光**(L2 软阴影):角直径(度)与方向采样数;缺省 0/1 = 点光(旧行为)。
    let mut key_light_angle: Option<f64> = None;
    let mut key_light_samples: Option<u32> = None;
    let mut shadow_enabled = false;
    // ★ **阴影地板**:阴影里保留多少比例的光(0 = 全黑 · 越大越柔)
    //   ⇒ 阴影区的环境项不该被一起压掉(否则硬阴影看起来像"黑斑")。
    let mut shadow_floor = 0.0_f64;
    // ★ `--dump-envelope <路径>`:把动态模式那次内核跑的**信封**(含判定记录)导出来
    //   ⇒ 用来核对"换旋钮不改判定结论"(SP-54)。诊断用;不影响产物。
    let mut dump_envelope: Option<PathBuf> = None;

    let mut index = 0;
    while index < args.len() {
        let flag = args[index].as_str();
        let mut value = || -> Result<String, String> {
            index += 1;
            args.get(index)
                .cloned()
                .ok_or_else(|| format!("参数 {flag} 后面缺值"))
        };
        match flag {
            "--help" | "-h" => {
                println!("{}", usage());
                return 0;
            }
            "--space" => match value() {
                Ok(v) => space_path = PathBuf::from(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--map" => match value() {
                Ok(v) => map_path = PathBuf::from(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--out" => match value() {
                Ok(v) => out_dir = PathBuf::from(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--variant" => match value() {
                Ok(v) => variant_paths.push(PathBuf::from(v)),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--space-id" => match value() {
                Ok(v) => space_id = Some(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--eye" => match value().and_then(|v| parse_vec3(&v, "--eye")) {
                Ok(v) => eye = Some(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--target" => match value().and_then(|v| parse_vec3(&v, "--target")) {
                Ok(v) => target = Some(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--up" => match value().and_then(|v| parse_vec3(&v, "--up")) {
                Ok(v) => up = Some(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--state-every" => {
                match value().and_then(|v| v.parse::<i64>().map_err(|_| "解析失败".to_string())) {
                    Ok(v) => state_every = v,
                    Err(_) => {
                        eprintln!("用法错:--state-every 要一个整数");
                        return 2;
                    }
                }
            }
            "--orbit-deg" => {
                match value().and_then(|v| v.parse::<f64>().map_err(|_| "解析失败".to_string())) {
                    Ok(v) => orbit_deg = v,
                    Err(_) => {
                        eprintln!("用法错:--orbit-deg 要一个数(度)");
                        return 2;
                    }
                }
            }
            "--orbit-radius" => {
                match value().and_then(|v| v.parse::<f64>().map_err(|_| "解析失败".to_string())) {
                    Ok(v) => orbit_radius = Some(v),
                    Err(_) => {
                        eprintln!("用法错:--orbit-radius 要一个数(米)");
                        return 2;
                    }
                }
            }
            "--carve-trail" => {
                carve_trail = true;
            }
            "--carve-trail-max" => {
                match value().and_then(|v| v.parse::<usize>().map_err(|_| "解析失败".to_string())) {
                    Ok(v) => carve_trail_max = v,
                    Err(_) => {
                        eprintln!("用法错:--carve-trail-max 要一个整数");
                        return 2;
                    }
                }
            }
            "--texture" => {
                let v = match value() {
                    Ok(v) => v,
                    Err(err) => {
                        eprintln!("用法错:{err}");
                        return 2;
                    }
                };
                if v != "none" && v != "auto" && Texture::parse(&v).is_none() {
                    eprintln!(
                        "用法错:--texture 只认识 none / auto / checker / stripe / gradient / rings(不认识:{v})"
                    );
                    return 2;
                }
                texture_kind = v;
            }
            "--texture-scale" => match value().and_then(|v| v.parse::<f64>().map_err(|_| "解析失败".to_string())) {
                Ok(v) => texture_scale = v,
                Err(_) => {
                    eprintln!("用法错:--texture-scale 要一个数");
                    return 2;
                }
            },
            "--texture-only" => match value() {
                Ok(v) => texture_only = Some(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--texture-dir" => match value() {
                Ok(v) => texture_dir = Some(PathBuf::from(v)),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--soiling-dir" => match value() {
                Ok(v) => soiling_dir = Some(PathBuf::from(v)),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--env-asset" => match value() {
                Ok(v) => env_asset_path = Some(PathBuf::from(v)),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--geometry-assets" => match value() {
                Ok(v) => geometry_assets_dir = Some(PathBuf::from(v)),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--preset" => match value() {
                Ok(v) => match v.as_str() {
                    "legacy" => preset_quality = false,
                    "quality" => preset_quality = true,
                    "cinematic" => preset_cinematic = true,
                    other => {
                        eprintln!(
                            "用法错:--preset 只认识 legacy / quality / cinematic(得到 {other:?})"
                        );
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--ssao" => match value() {
                Ok(v) => match v.parse::<u32>() {
                    Ok(number) if number <= 64 => ssao_samples = number,
                    _ => {
                        eprintln!("用法错:--ssao 要是一个 0…64 的整数(0 = 关)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--gi-samples" => match value() {
                Ok(v) => match v.parse::<u32>() {
                    Ok(number) if number <= 64 => gi_samples = number,
                    _ => {
                        eprintln!("用法错:--gi-samples 要是一个 0…64 的整数(0 = 关)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--pt-samples" => match value() {
                Ok(v) => match v.parse::<u32>() {
                    Ok(number) if number <= 256 => pt_samples = number,
                    _ => {
                        eprintln!("用法错:--pt-samples 要是一个 0…256 的整数(0 = 关)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--pt-bounces" => match value() {
                Ok(v) => match v.parse::<u32>() {
                    Ok(number) if (1..=32).contains(&number) => pt_bounces = number,
                    _ => {
                        eprintln!("用法错:--pt-bounces 要是一个 1…32 的整数(1 = 单弹射)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--jitter" => match value() {
                Ok(v) => match v.as_str() {
                    "on" | "off" => jitter_requested = v == "on",
                    other => {
                        eprintln!("用法错:--jitter 只认识 on / off(得到 {other:?})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--accumulate" => match value() {
                Ok(v) => match v.parse::<u32>() {
                    // ★ **G7**:上限从 64 提到 1024 —— 高样本**参照图**(降噪的对照)要渲上百遍;
                    //   旧取值(≤ 64)的语义**一个字都没动**。
                    Ok(number) if (1..=1024).contains(&number) => accumulate = number,
                    _ => {
                        eprintln!("用法错:--accumulate 要是一个 1…1024 的整数(1 = 关)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            // ★ **G7:AOV 输出**(`--aov normal,depth,albedo`)——
            //   **新增输出**,不改画面、不动掩码;缺省空 ⇒ 一个 AOV 文件都不写。
            "--aov" => match value() {
                Ok(v) => {
                    let mut channels: Vec<AovChannel> = Vec::new();
                    for item in v.split(',') {
                        let item = item.trim();
                        if item.is_empty() {
                            continue;
                        }
                        match AovChannel::parse(item) {
                            Some(channel) => {
                                if !channels.contains(&channel) {
                                    channels.push(channel);
                                }
                            }
                            None => {
                                eprintln!(
                                    "用法错:--aov 只认识 normal / depth / albedo(得到 {item:?})"
                                );
                                return 2;
                            }
                        }
                    }
                    if channels.is_empty() {
                        eprintln!("用法错:--aov 至少要给一个通道(normal / depth / albedo)");
                        return 2;
                    }
                    aov_channels = channels;
                }
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            // ★ **G7:降噪**(`--denoise off|bilateral`)—— 缺省 off ⇒ 画面一个字节都不动。
            "--denoise" => match value() {
                Ok(v) => match cprime_denoise::DenoiseMode::parse(&v) {
                    Some(mode) => denoise_mode = mode,
                    None => {
                        eprintln!("用法错:--denoise 只认识 off / bilateral(得到 {v:?})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            // ★ **G7:降噪的窗口半径**(像素;`0` ⇒ 恒等映射 ⇒ "同管线无滤波"的对照组口径)。
            "--denoise-radius" => match value().and_then(|v| v.parse::<usize>().map_err(|_| "解析失败".to_string())) {
                Ok(v) if v <= 16 => denoise_radius = v,
                _ => {
                    eprintln!("用法错:--denoise-radius 要是一个 0…16 的整数(0 = 恒等映射)");
                    return 2;
                }
            },
            // ★ **G7:降噪的三个高斯尺度**(观感旋钮;缺省见模块文档)。
            "--denoise-sigma-color" => match value().and_then(|v| v.parse::<f64>().map_err(|_| "解析失败".to_string())) {
                Ok(v) if v > 0.0 && v <= 8.0 => denoise_sigma_color = Some(v),
                _ => {
                    eprintln!("用法错:--denoise-sigma-color 要是一个 0…8 的数(>0)");
                    return 2;
                }
            },
            "--denoise-sigma-normal" => match value().and_then(|v| v.parse::<f64>().map_err(|_| "解析失败".to_string())) {
                Ok(v) if v > 0.0 && v <= 1.0 => denoise_sigma_normal = Some(v),
                _ => {
                    eprintln!("用法错:--denoise-sigma-normal 要是一个 0…1 的数(>0)");
                    return 2;
                }
            },
            "--denoise-sigma-depth" => match value().and_then(|v| v.parse::<f64>().map_err(|_| "解析失败".to_string())) {
                Ok(v) if v > 0.0 && v <= 1.0 => denoise_sigma_depth = Some(v),
                _ => {
                    eprintln!("用法错:--denoise-sigma-depth 要是一个 0…1 的数(>0)");
                    return 2;
                }
            },
            // ★ **G7:自适应采样**(`--adaptive-samples N`)—— N = 每像素样本上限(= 均匀遍数)。
            "--adaptive-samples" => match value().and_then(|v| v.parse::<u32>().map_err(|_| "解析失败".to_string())) {
                Ok(v) if v <= 1024 => adaptive_samples = v,
                _ => {
                    eprintln!("用法错:--adaptive-samples 要是一个 0…1024 的整数(0 = 关)");
                    return 2;
                }
            },
            // ★ **G7:自适应采样的每像素样本下限**。
            "--adaptive-min" => match value().and_then(|v| v.parse::<u32>().map_err(|_| "解析失败".to_string())) {
                Ok(v) if v <= 1024 => adaptive_min = v,
                _ => {
                    eprintln!("用法错:--adaptive-min 要是一个 0…1024 的整数");
                    return 2;
                }
            },
            // ★ **G7:自适应采样的探测遍数**(用来估方差的那几遍)。
            "--adaptive-probe" => match value().and_then(|v| v.parse::<u32>().map_err(|_| "解析失败".to_string())) {
                Ok(v) if v <= 1024 => adaptive_probe = v,
                _ => {
                    eprintln!("用法错:--adaptive-probe 要是一个 0…1024 的整数");
                    return 2;
                }
            },
            "--lod" => match value() {
                Ok(v) => match v.as_str() {
                    "off" | "auto" => lod_auto = v == "auto",
                    other => {
                        eprintln!("用法错:--lod 只认识 off / auto(得到 {other:?})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--displace" => match value() {
                Ok(v) => match v.parse::<f64>() {
                    Ok(number) if (0.0..=0.05).contains(&number) => displace_amount = number,
                    _ => {
                        eprintln!("用法错:--displace 要是一个 0…0.05 的数(米;0 = 关)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            // ★ **G3:贴图过滤**(`--tex-filter bilinear|aniso`;缺省 bilinear ⇒ 旧口径)。
            //   `aniso` ⇒ 沿长轴多抽样(各向异性);只对**有 UV 的面**有意义。
            // ★ **G5:帧体格式**(缺省 rgb8 ⇒ 证据轨不变)。
            "--frame-format" => match value() {
                Ok(v) => match FrameFormat::parse(&v) {
                    Some(format) => frame_format = format,
                    None => {
                        eprintln!("用法错:--frame-format 只能是 rgb8 | exr(收到 {v:?})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            // ★ **G6:相机与镜头效果**(缺省全关 ⇒ 证据轨逐字节不变)。
            "--dof" => match value() {
                Ok(v) => match v.as_str() {
                    "on" | "off" => dof_enabled = v == "on",
                    other => {
                        eprintln!("用法错:--dof 只认识 on / off(得到 {other:?})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--dof-aperture" => match value() {
                Ok(v) => match v.parse::<f64>() {
                    Ok(number) if (0.0..=1.0).contains(&number) => dof_aperture = Some(number),
                    _ => {
                        eprintln!("用法错:--dof-aperture 要是一个 0…1 的数(米;0 = 关)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--dof-fnumber" => match value() {
                Ok(v) => match v.parse::<f64>() {
                    Ok(number) if number >= 0.1 && number <= 64.0 => dof_fnumber = number,
                    _ => {
                        eprintln!("用法错:--dof-fnumber 要是一个 0.1…64 的数(f/N)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--dof-focus" => match value() {
                Ok(v) => match v.parse::<f64>() {
                    Ok(number) if number > 0.0 => dof_focus = Some(number),
                    _ => {
                        eprintln!("用法错:--dof-focus 要是一个 > 0 的数(米)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--dof-samples" => match value() {
                Ok(v) => match v.parse::<usize>() {
                    Ok(number) if (1..=64).contains(&number) => dof_samples = number,
                    _ => {
                        eprintln!("用法错:--dof-samples 要是一个 1…64 的整数");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--dof-blades" => match value() {
                Ok(v) => match v.parse::<usize>() {
                    Ok(number) if number <= 16 => dof_blades = number,
                    _ => {
                        eprintln!("用法错:--dof-blades 要是一个 0…16 的整数(0 = 圆)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--motion-blur" => match value() {
                Ok(v) => match v.as_str() {
                    "on" | "off" => motion_blur_enabled = v == "on",
                    other => {
                        eprintln!("用法错:--motion-blur 只认识 on / off(得到 {other:?})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--motion-blur-samples" => match value() {
                Ok(v) => match v.parse::<usize>() {
                    Ok(number) if (1..=64).contains(&number) => motion_blur_samples = number,
                    _ => {
                        eprintln!("用法错:--motion-blur-samples 要是一个 1…64 的整数");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--motion-blur-shutter" => match value() {
                Ok(v) => match v.parse::<f64>() {
                    Ok(number) if (0.0..=1.0).contains(&number) => motion_blur_shutter = number,
                    _ => {
                        eprintln!("用法错:--motion-blur-shutter 要是一个 0…1 的数(快门占比)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--bloom" => match value() {
                Ok(v) => match v.as_str() {
                    "on" | "off" => bloom_enabled = v == "on",
                    other => {
                        eprintln!("用法错:--bloom 只认识 on / off(得到 {other:?})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--bloom-threshold" => match value() {
                Ok(v) => match v.parse::<f64>() {
                    Ok(number) if number >= 0.0 => bloom_threshold = number,
                    _ => {
                        eprintln!("用法错:--bloom-threshold 要是一个 ≥ 0 的数(线性域辐亮度)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--bloom-intensity" => match value() {
                Ok(v) => match v.parse::<f64>() {
                    Ok(number) if (0.0..=4.0).contains(&number) => bloom_intensity = number,
                    _ => {
                        eprintln!("用法错:--bloom-intensity 要是一个 0…4 的数");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--bloom-levels" => match value() {
                Ok(v) => match v.parse::<usize>() {
                    Ok(number) if (1..=8).contains(&number) => bloom_levels = number,
                    _ => {
                        eprintln!("用法错:--bloom-levels 要是一个 1…8 的整数");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--bloom-radius" => match value() {
                Ok(v) => match v.parse::<f64>() {
                    Ok(number) if (0.1..=16.0).contains(&number) => bloom_radius = number,
                    _ => {
                        eprintln!("用法错:--bloom-radius 要是一个 0.1…16 的数(该级像素)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--tex-filter" => match value() {
                Ok(v) => match v.as_str() {
                    "bilinear" => tex_filter_aniso = false,
                    "aniso" => tex_filter_aniso = true,
                    other => {
                        eprintln!("用法错:--tex-filter 只能是 bilinear | aniso(收到 {other:?})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            // ★ **G3:各向异性抽样点数**(`--aniso-taps 1…16`;缺省 8)。
            "--aniso-taps" => match value() {
                Ok(v) => match v.parse::<usize>() {
                    Ok(number) if (1..=16).contains(&number) => aniso_taps = number,
                    _ => {
                        eprintln!("用法错:--aniso-taps 要是一个 1…16 的整数");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--tessellate" => match value() {
                Ok(v) => match v.parse::<u32>() {
                    Ok(number) if (1..=4).contains(&number) => tessellate_factor = number,
                    _ => {
                        eprintln!("用法错:--tessellate 要是一个 1…4 的整数(1 = 关)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--light-intensity" => match value() {
                Ok(v) => match v.parse::<f64>() {
                    Ok(number) if number >= 0.0 => light_intensity = number,
                    _ => {
                        eprintln!("用法错:--light-intensity 要是一个 ≥0 的数");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--auto-exposure" => match value() {
                Ok(v) => match v.as_str() {
                    "off" => auto_exposure = false,
                    "on" => auto_exposure = true,
                    other => {
                        eprintln!("用法错:--auto-exposure 只认识 on / off(得到 {other:?})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--auto-exposure-target" => match value() {
                Ok(v) => match v.parse::<f64>() {
                    Ok(number) if number > 0.0 => auto_exposure_target = number,
                    _ => {
                        eprintln!("用法错:--auto-exposure-target 要是一个 >0 的数");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--env-intensity" => match value() {
                Ok(v) => match v.parse::<f64>() {
                    Ok(number) if number >= 0.0 => env_intensity = number,
                    _ => {
                        eprintln!("用法错:--env-intensity 要是一个 ≥0 的数");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--env" => match value() {
                Ok(v) => match cprime_shade::Environment::parse(&v) {
                    Some(item) => environment = item,
                    None => {
                        eprintln!("用法错:--env 只认识 none / gradient");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--geometry" => match value() {
                Ok(v) => match Geometry::parse(&v) {
                    Some(item) => geometry = item,
                    None => {
                        eprintln!("用法错:--geometry 只认识 box / prism");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--cylinder-size" => match value() {
                Ok(v) => match CylinderSize::parse(&v) {
                    Some(item) => cylinder_size = item,
                    None => {
                        eprintln!("用法错:--cylinder-size 只认识 diameter / radius");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--tonemap" => match value() {
                Ok(v) => match cprime_shade::ToneMap::parse(&v) {
                    Some(item) => tone_map = item,
                    None => {
                        eprintln!("用法错:--tonemap 只认识 none / aces / aces-og");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--material-dsl" => match value() {
                Ok(v) => material_dsl_dir = Some(PathBuf::from(v)),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--pose" => match value() {
                Ok(v) => pose_path = Some(PathBuf::from(v)),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--pose-dir" => match value() {
                Ok(v) => pose_dir = Some(PathBuf::from(v)),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--state" => match value().and_then(|v| v.parse::<i64>().map_err(|_| "解析失败".to_string())) {
                Ok(v) => state_steps = Some(v),
                Err(_) => {
                    eprintln!("用法错:--state 要一个整数(跑几步)");
                    return 2;
                }
            },
            "--state-only" => {
                match value().and_then(|v| v.parse::<i64>().map_err(|_| "解析失败".to_string())) {
                    Ok(v) => state_only = Some(v),
                    Err(_) => {
                        eprintln!("用法错:--state-only 要一个整数(第几步)");
                        return 2;
                    }
                }
            }
            "--resolution" => match value().and_then(|v| parse_resolution(&v, "--resolution")) {
                Ok(v) => resolution = Some(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--resolution-alternate" => {
                match value().and_then(|v| parse_resolution(&v, "--resolution-alternate")) {
                    Ok(v) => resolution_alternate = Some(v),
                    Err(err) => {
                        eprintln!("用法错:{err}");
                        return 2;
                    }
                }
            }
            "--frames" => match value().and_then(|v| v.parse::<i64>().map_err(|_| "解析失败".to_string())) {
                Ok(v) => frames = v,
                Err(_) => {
                    eprintln!("用法错:--frames 要一个整数");
                    return 2;
                }
            },
            "--step" => match value().and_then(|v| v.parse::<i64>().map_err(|_| "解析失败".to_string())) {
                Ok(v) => start_step = v,
                Err(_) => {
                    eprintln!("用法错:--step 要一个整数");
                    return 2;
                }
            },
            "--timestamp" => match value().and_then(|v| v.parse::<f64>().map_err(|_| "解析失败".to_string())) {
                Ok(v) => start_timestamp = v,
                Err(_) => {
                    eprintln!("用法错:--timestamp 要一个数");
                    return 2;
                }
            },
            "--dt" => match value().and_then(|v| v.parse::<f64>().map_err(|_| "解析失败".to_string())) {
                Ok(v) => dt = v,
                Err(_) => {
                    eprintln!("用法错:--dt 要一个数");
                    return 2;
                }
            },
            // ★ 旋钮(SP-54):只改观测,不改任何物理结论;组合进出处。
            "--dump-envelope" => match value() {
                Ok(v) => dump_envelope = Some(PathBuf::from(v)),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            // ★ 阴影线的旋钮(SP-56)。⚠ **不复用 `--light-dir`**:它已被 Lambert 漫反射占用
            //   (算"明暗");这里算的是"从哪个视角看过去被挡住了"(算"遮挡关系")。
            //   两者**默认同源**(阴影光向缺省 = 漫反射光向)⇒ 默认就是**一盏灯、两个用途**。
            "--key-light-dir" => match value().and_then(|v| parse_vec3(&v, "--key-light-dir")) {
                Ok(v) => key_light_dir = Some(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--key-light-intensity" => {
                match value().and_then(|v| v.parse::<f64>().map_err(|_| "解析失败".to_string())) {
                    Ok(v) => key_light_intensity = Some(v),
                    Err(_) => {
                        eprintln!("用法错:--key-light-intensity 要一个数");
                        return 2;
                    }
                }
            }
            "--key-light-angle" => {
                match value().and_then(|v| v.parse::<f64>().map_err(|_| "解析失败".to_string())) {
                    Ok(v) if v >= 0.0 && v < 90.0 => key_light_angle = Some(v),
                    _ => {
                        eprintln!("用法错:--key-light-angle 要一个 0…90 的数(度)");
                        return 2;
                    }
                }
            }
            "--key-light-samples" => {
                match value().and_then(|v| v.parse::<u32>().map_err(|_| "解析失败".to_string())) {
                    Ok(v) if (1..=8).contains(&v) => key_light_samples = Some(v),
                    _ => {
                        eprintln!("用法错:--key-light-samples 要一个 1…8 的整数");
                        return 2;
                    }
                }
            }
            "--auto-exposure-measure" => {
                auto_exposure_measure = true;
            }
            "--exposure" => match value() {
                Ok(v) => match v.parse::<f64>() {
                    Ok(number) if number > 0.0 => exposure = Some(number),
                    _ => {
                        eprintln!("用法错:--exposure 要是一个 >0 的数");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--color-management" => match value() {
                Ok(v) => match cprime_shade::ColorManagement::parse(&v) {
                    Some(mode) => color_management = Some(mode),
                    None => {
                        eprintln!("用法错:--color-management 只认识 none / srgb");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--pt-specular" => match value() {
                Ok(v) => match v.as_str() {
                    "on" | "off" => pt_specular = v == "on",
                    other => {
                        eprintln!("用法错:--pt-specular 只认识 on / off(得到 {other:?})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--volume-absorption" => match value() {
                Ok(v) => {
                    let parts: Vec<&str> = v.split(',').collect();
                    if parts.len() != 3 {
                        eprintln!("用法错:--volume-absorption 要三个数(RGB,每米)");
                        return 2;
                    }
                    let mut sigma = [0.0_f64; 3];
                    for (index, item) in parts.iter().enumerate() {
                        match item.trim().parse::<f64>() {
                            Ok(number) if number.is_finite() && number >= 0.0 => {
                                sigma[index] = number
                            }
                            _ => {
                                eprintln!(
                                    "用法错:--volume-absorption 的每个分量必须是一个 ≥ 0 的数(每米)"
                                );
                                return 2;
                            }
                        }
                    }
                    volume_absorption = sigma;
                }
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--brdf-energy" => match value() {
                Ok(v) => match cprime_shade::BrdfEnergy::parse(&v) {
                    Some(mode) => brdf_energy = mode,
                    None => {
                        eprintln!("用法错:--brdf-energy 只认识 legacy / split");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--mode" => match value() {
                Ok(v) => match v.as_str() {
                    "deterministic" | "free" | "statistical" => render_mode = v.to_string(),
                    other => {
                        eprintln!("用法错:--mode 只认识 deterministic / statistical / free(得到 {other:?})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            // ★ **线程数**(G1):0 = 自动;**只在 statistical 模式生效**(别的模式一律单线程)。
            "--threads" => match value().and_then(|v| v.parse::<usize>().map_err(|_| "解析失败".to_string())) {
                Ok(v) if v <= 256 => threads_requested = v,
                _ => {
                    eprintln!("用法错:--threads 要是一个 0…256 的整数(0 = 自动)");
                    return 2;
                }
            },
            // ★ **G6.5:累积遍的并行度**(离线累积的遍间并行)。
            //   ★ 各遍彼此独立 ⇒ 可并行;**求和顺序按遍号定序** ⇒ 结果与线程数无关。
            //   ★ 与 `--threads`(帧内并行)是两件事:各管各的。
            "--accumulate-threads" => match value().and_then(|v| v.parse::<usize>().map_err(|_| "解析失败".to_string())) {
                Ok(v) if v <= 256 => accumulate_threads_requested = v,
                _ => {
                    eprintln!("用法错:--accumulate-threads 要是一个 0…256 的整数(0 = 自动)");
                    return 2;
                }
            },
            // ★ **G7:流式累加的内存窗口**(几遍一次)。
            "--accumulate-window" => match value().and_then(|v| v.parse::<usize>().map_err(|_| "解析失败".to_string())) {
                Ok(v) if v <= 256 => accumulate_window = v,
                _ => {
                    eprintln!("用法错:--accumulate-window 要是一个 1…256 的整数");
                    return 2;
                }
            },
            // ★ **G6.6:free 模式的帧内行带并行度**(G1 的 `band_bounds` 那套)。
            //   ★ 0 = **关**(缺省 ⇒ free 模式与今天逐字节相同)· N = N 线程。
            //   ★ **只影响 free 模式**;`deterministic` **恒单线程**(显式给了也不生效 · 不写出处)。
            "--frame-threads" => match value().and_then(|v| v.parse::<usize>().map_err(|_| "解析失败".to_string())) {
                Ok(v) if v <= 256 => frame_threads_requested = v,
                _ => {
                    eprintln!("用法错:--frame-threads 要是一个 0…256 的整数(0 = 关)");
                    return 2;
                }
            },
            // ★ **GI 加速结构**(G1):bvh(缺省)或 linear(基准路径)。
            "--gi-accel" => match value() {
                Ok(v) => match v.as_str() {
                    "bvh" => gi_accel_bvh = true,
                    "linear" => gi_accel_bvh = false,
                    other => {
                        eprintln!("用法错:--gi-accel 只认识 bvh / linear(得到 {other:?})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--shadow-floor" => match value() {
                Ok(v) => match v.parse::<f64>() {
                    Ok(number) if (0.0..=1.0).contains(&number) => shadow_floor = number,
                    _ => {
                        eprintln!("用法错:--shadow-floor 要是一个 0…1 的数");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--shadow-weights" => match value() {
                Ok(v) => match cprime_light::ShadowWeights::parse(&v) {
                    Some(mode) => shadow_weights = mode,
                    None => {
                        eprintln!("用法错:--shadow-weights 只认识 legacy / fixed(不认识:{v})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--shadow" => match value() {
                Ok(v) => match v.as_str() {
                    "on" => shadow_enabled = true,
                    "off" => shadow_enabled = false,
                    other => {
                        eprintln!("用法错:--shadow 只认识 on / off(不认识:{other})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--shading" => match value() {
                Ok(v) => match Shading::parse(&v) {
                    Some(item) => shading = item,
                    None => {
                        eprintln!("用法错:--shading 只认识 flat / lambert(不认识:{v})");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--ambient" => {
                match value().and_then(|v| v.parse::<f64>().map_err(|_| "解析失败".to_string())) {
                    Ok(v) => ambient = v,
                    Err(_) => {
                        eprintln!("用法错:--ambient 要一个数");
                        return 2;
                    }
                }
            }
            "--light-dir" => match value().and_then(|v| parse_vec3(&v, "--light-dir")) {
                Ok(v) => light_dir = v,
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return 2;
                }
            },
            "--ssaa" => {
                match value().and_then(|v| v.parse::<u32>().map_err(|_| "解析失败".to_string())) {
                    Ok(1) => ssaa = 1,
                    Ok(2) => ssaa = 2,
                    Ok(_) => {
                        eprintln!("用法错:--ssaa 只支持 1 或 2");
                        return 2;
                    }
                    Err(_) => {
                        eprintln!("用法错:--ssaa 要一个整数");
                        return 2;
                    }
                }
            }
            other => {
                eprintln!("用法错:不认识的参数 {other}\n\n{}", usage());
                return 2;
            }
        }
        index += 1;
    }
    if frames < 1 {
        eprintln!("用法错:--frames 至少要 1");
        return 2;
    }
    // ★ **G3:合成贴图过滤设置**(`--tex-filter` 与 `--aniso-taps` **与顺序无关**)。
    let tex_filter: TexFilter = if tex_filter_aniso {
        TexFilter::aniso(aniso_taps)
    } else {
        TexFilter::BILINEAR
    };
    // ★ **G1:帧内并行度**—— **只在 `statistical` 模式开**;别的模式一律 1(单线程)。
    //   ⇒ 证据轨(`--preset quality`,缺省 deterministic)**逐字节不变**。
    //   ⇒ `--threads` 在别的模式下**被忽略**(不写出处:声明了反而撒谎)。
    // ★ **G6.6:free 模式也开帧内行带并行** —— 用**新旋钮 `--frame-threads`**:
    //   ★ **缺省 0 = 关** ⇒ free 模式的**默认行为与今天完全一样**(单线程 ·
    //     帧清单里也不会多出 "parallel" 那一条)⇒ **缺省即不变**。
    //   ★ `--threads` 的语义**一个字都没动**(它仍然只管 statistical)⇒ 两个旋钮各管各的。
    let frame_threads: usize = if render_mode == "statistical" {
        cprime_parallel::resolve_threads(threads_requested)
    } else if render_mode == "free" && frame_threads_requested > 0 {
        // ★ **只在 free 模式生效**;`deterministic` **恒单线程**(逐字节可复现的纪律不动)。
        cprime_parallel::resolve_threads(frame_threads_requested)
    } else {
        1
    };
    // ★ **预设档**在所有旋钮解析**之后**统一应用(显式给的旋钮优先)。
    if preset_cinematic {
        // ★ 展示轨 = 质量档**全量** + L1–L4 画质能力 + 离线累积;free 模式如实声明。
        preset_quality = true;
        // L1:能量拆分 BRDF(缺省 legacy ⇒ 显式打开)。
        brdf_energy = cprime_shade::BrdfEnergy::Split;
        // L4-a/b:LOD 选档 + 平滑法线(几何零改动 ⇒ 掩码不变)。
        lod_auto = true;
        tessellate_factor = 2;
        // L2:软阴影 + 单弹射 GI。
        key_light_angle.get_or_insert(12.0);
        key_light_samples = Some(5);
        gi_samples = 4;
        // L3:确定性抖动 + 离线累积(**需要 free 模式** ⇒ 本预设就是 free)。
        jitter_requested = true;
        accumulate = 8;
        render_mode = "free".to_string();
        // ★ **G6:相机与镜头效果**(展示轨才开;证据轨 quality **一个字都不动**)。
        //   · 景深:薄透镜(光圈多边形采样);对焦距离缺省 = 眼 → 目标点。
        //   · 光晕:线性域阈值 + 多尺度模糊。
        //   · 运动模糊:两个状态之间按时间抖动的多子帧平均(缺省关 ⇒ 静态场景无变化)。
        dof_enabled = true;
        // ★ **展示轨的光圈半径**:12 mm(≈ f/0.5)—— ★ **这是尺度问题,不是"随便拍一个"**:
        //   这台机器是 **12 mm 镜头 / 2.2 µm 像素 / 4.8 m 工作距离 / 景深跨度 0.38 m**
        //   ⇒ 物理正确的 f/2.8 的弥散圆只有 **0.3 px**(几乎不可见)⇒ 展示轨要用大光圈
        //   才看得出 bokeh。**出处里会如实写这个光圈半径与它的等效 f 数。**
        dof_aperture.get_or_insert(0.012);
        bloom_enabled = true;
        bloom_intensity = 0.4;
        motion_blur_enabled = true;
        eprintln!(
            "预设档 cinematic:展示轨(quality 全量 + 能量拆分 + LOD + 平滑法线 + 软阴影 + GI + 抖动累积 8 遍 + 景深/光晕/运动模糊;free 模式 · 位移不进预设 ⇒ 掩码口径与证据轨一致)"
        );
    }
    if preset_quality {
        // ★ PBR 档:才有工艺表(metallic/roughness)、环境贴图(IBL)、色彩源(漆色/本色)这些
        //   **真正用得上**的地方 ⇒ "质量档"就该是最终形态,不是中间档。
        shading = Shading::Pbr;
        tone_map = cprime_shade::ToneMap::Aces;
        ssaa = 2;
        ssao_samples = ssao_samples.max(8);
        shadow_enabled = true;
        shadow_floor = 0.35;
        // ★ 色彩管理:质量档走**正确的**色彩管线(线性光照 + sRGB 输出)。
        color_management = color_management.or(Some(cprime_shade::ColorManagement::Srgb));
        // ★ 线性管线下基色一解码,画面会暗一截 ⇒ 曝光要给一个**标定值**
        //   (本轮按示例场景实测标定;换场景要重新标)。
        exposure = exposure.or(Some(3.0));
        // ★ 自动曝光改成**测画面**(两遍法)⇒ 比"入射亮度代理"准。
        auto_exposure_measure = true;
        // ★ 自动曝光:真 HDRI 的平均亮度与显示器无关 ⇒ 由系统自己定曝光。
        //   目标 0.35(不是 0.18):影棚是**暗背景 + 亮主体**的产品照 ⇒
        //   目标偏暗 ⇒ 画面整体发闷 ⇒ 产品图要的是"主体亮"。
        auto_exposure = true;
        auto_exposure_target = 0.5;
        geometry = Geometry::Prism;
        texture_kind = "auto".to_string();
        eprintln!(
            "预设档 quality:PBR + ACES + 2×SSAA + SSAO(8) + 阴影 + 棱柱几何 + 程序化图案 + 细节贴图 + 环境贴图"
        );
    }

    // ★ **G5:帧体格式** —— `exr` ⇒ 线性 HDR 帧体(内部全程线性 · 不 encode)。
    //   缺省 `rgb8` ⇒ 证据轨的一切**一个字节都不动**。
    let hdr_frame = frame_format == FrameFormat::Exr;
    // ★ **G6:线性缓冲的分配条件** —— HDR 帧体要用它;**光晕也要用**
    //   (阈值必须在线性域取 ⇒ 必须有"曝光后的线性辐亮度")⇒ 8bit 帧体 + 光晕
    //   ⇒ 也分配线性缓冲(它只是"光晕的源",不落盘)。
    let linear_buffer = hdr_frame || bloom_enabled;
    // ★ **G7:降噪开关** —— 降噪器吃**全精度的线性缓冲** ⇒ 开了降噪就必须有线性缓冲。
    let denoise_active = denoise_mode != cprime_denoise::DenoiseMode::Off;
    let linear_buffer = linear_buffer || denoise_active;
    // ★ **G7:线性为准** —— 降噪路径里,线性缓冲是画面的**权威表示**
    //   (阴影 / 景深 / PT 都落在线性域 ⇒ 最后由线性重编码出显示字节)。
    let linear_authoritative = denoise_active;
    // ★ **G7:基色缓冲**(AOV 的 albedo 通道)—— 只在要写 AOV 时分配。
    let capture_albedo = aov_channels.contains(&AovChannel::Albedo);
    // ★ **G7:模式的纪律** —— 降噪与自适应采样**只进展示轨 / statistical 路径**;
    //   `deterministic` 一律**拒绝**(不是"忽略":忽略了就是在撒谎 ⇒ 声明会失真)。
    if render_mode == "deterministic" && (denoise_active || adaptive_samples > 0) {
        eprintln!(
            "用法错:降噪(--denoise)与自适应采样(--adaptive-samples)只在 free / statistical 模式生效;\
             deterministic 模式保持单线程逐字节 ⇒ 这两个旋钮在这里一律拒绝"
        );
        return 2;
    }
    // ★ 自适应采样需要**多遍 + 逐遍换抖动**(free 模式才有)⇒ 别的模式没有意义。
    if adaptive_samples > 0 && render_mode != "free" {
        eprintln!(
            "用法错:--adaptive-samples 只在 free 模式生效(它靠逐遍换抖动的多遍采样;\
             statistical 模式目前不开抖动 ⇒ 没有可分配的方差)"
        );
        return 2;
    }
    // ★ **G6.5:累积遍的并行度** —— 只在 **free** 模式开(离线累积的唯一入口就是 free)。
    //   ★ `deterministic` 一律 1 ⇒ 证据轨**单线程**(逐字节可复现的纪律不动);
    //   ★ `statistical` 也一律 1 —— 那一档的并行是**帧内**并行(G1 的口径)⇒ 本轮不动它。
    //   ★ 放在预设档之后 ⇒ cinematic 预设(把 render_mode 设成 free)也能吃到并行。
    let accumulate_threads: usize = if render_mode == "free" {
        cprime_parallel::resolve_threads(accumulate_threads_requested)
    } else {
        1
    };
    // ★ **G6.5:故障注入**(只给机检的**负向测试**用;**不是用户旋钮**、不写出处)。
    //   `CPRIME_FAULT_ACCUMULATE_ORDER=completion` ⇒ 累积的求和改成"**完成顺序**"(非遍号)
    //   ⇒ 用来证明"求和顺序错了 ⇒ 结果真的会变 ⇒ 判据抓得住"(不然这条判据是空转的)。
    let fault_completion_order = std::env::var("CPRIME_FAULT_ACCUMULATE_ORDER")
        .map(|value| value.trim() == "completion")
        .unwrap_or(false);
    // ★ **G6.6:故障注入**(只给机检的**负向测试**用;**不是用户旋钮**、不写出处)。
    //   `CPRIME_FAULT_REUSE_BASE_STATE=1` ⇒ 强制"**永远复用基准状态**"
    //   (= G6.5 记录的旧行为:自己跟自己比 ⇒ 恒真 ⇒ 子帧从不重建阴影/PT 场景)
    //   ⇒ 用来当"**坏样本**":证明"重建阴影/PT 场景"这条判据**抓得住**"没重建"这种回归。
    let fault_reuse_base_state = std::env::var("CPRIME_FAULT_REUSE_BASE_STATE")
        .map(|value| value.trim() == "1")
        .unwrap_or(false);
    if fault_reuse_base_state {
        eprintln!(
            "⚠ **故障注入**:场景状态**永远复用基准**(子帧不重建阴影/PT 场景)—— 这是机检的负向测试用的,不是正常路径"
        );
    }
    if fault_completion_order {
        eprintln!(
            "⚠ **故障注入**:累积的求和顺序被改成\"完成顺序\"(非遍号)—— 这是机检的负向测试用的,不是正常路径"
        );
    }
    if hdr_frame {
        eprintln!("帧体格式:exr(线性 HDR · half float · 不做 sRGB 编码)");
    }

    // ★ **G5:展示轨的色调映射换成新管线**(ACEScg RRT+ODT 拟合)。
    //   —— **证据轨不动**(`--preset quality` 仍然是 Narkowicz 的 `aces` ⇒ 逐字节不变)。
    //   —— 放在 `quality` 块**之后**:quality 块会设 `tone_map = Aces`,展示轨要覆盖它。
    if preset_cinematic {
        tone_map = cprime_shade::ToneMap::AcesOg;
        eprintln!(
            "预设档 cinematic:色调映射 = ACEScg RRT+ODT 拟合(aces-og;证据轨仍是旧的 aces ⇒ 逐字节不变)"
        );
    }

    // ★ `--state-only k` 单独给也能用 ⇒ 等价于"跑 k 步、只渲第 k 步"。
    if let Some(step) = state_only {
        if step < 1 {
            eprintln!("用法错:--state-only 至少要 1(步号从 1 起)");
            return 2;
        }
        if state_steps.is_none() {
            state_steps = Some(step);
        }
    }

    // ---- 读文件(读不到 ⇒ 退出码 2)----
    let space_bytes = match std::fs::read(&space_path) {
        Ok(bytes) => bytes,
        Err(err) => {
            eprintln!("读不到空间定义文件 {}:{err}", space_path.display());
            return 2;
        }
    };
    let map_bytes = match std::fs::read(&map_path) {
        Ok(bytes) => bytes,
        Err(err) => {
            eprintln!("读不到视觉映射表文件 {}:{err}", map_path.display());
            return 2;
        }
    };
    let space = match json::parse(&String::from_utf8_lossy(&space_bytes)) {
        Ok(value) => value,
        Err(err) => {
            eprintln!("空间定义 {} 不是合法 JSON:{err}", space_path.display());
            return 1;
        }
    };
    let map = match json::parse(&String::from_utf8_lossy(&map_bytes)) {
        Ok(value) => value,
        Err(err) => {
            eprintln!("视觉映射表 {} 不是合法 JSON:{err}", map_path.display());
            return 1;
        }
    };

    // ---- 解析(内容有问题 ⇒ 退出码 1)----
    let mut members = match collect_members(&space) {
        Ok(members) => members,
        Err(err) => {
            eprintln!("空间定义有问题:{err}");
            return 1;
        }
    };
    let mut entries = match collect_map_entries(&map) {
        Ok(entries) => entries,
        Err(err) => {
            eprintln!("视觉映射表有问题:{err}");
            return 1;
        }
    };
    let decls = collect_member_decls(&map);
    let variants = collect_variants(&map);

    // 变体:属性覆盖(框架口径)+ 映射表 variants 段的装配件级覆盖。
    let mut applied_overrides: Vec<Applied> = Vec::new();
    let mut variant_items: Vec<Vec<OverrideItem>> = Vec::new();
    let mut variant_id = String::new();
    let mut notes: Vec<String> = Vec::new();
    let mut warnings: Vec<String> = Vec::new();
    for path in &variant_paths {
        if !path.exists() {
            eprintln!("读不到变体文件 {}:不存在", path.display());
            return 2;
        }
        let items = match parse_variant(path) {
            Ok(items) => items,
            Err(err) => {
                eprintln!("变体文件有问题:{err}");
                return 1;
            }
        };
        let id = path
            .file_stem()
            .map(|s| s.to_string_lossy().to_string())
            .unwrap_or_else(|| "variant".to_string());
        let (part_notes, part_warnings) = apply_part_overrides(&mut entries, &id, &variants);
        notes.extend(part_notes);
        warnings.extend(part_warnings);
        let applied = apply_overrides(&mut members, &items);
        for item in &applied {
            if item.status != "已应用" {
                warnings.push(format!(
                    "变体 {} 的 `{}` 未落地({}):{}",
                    id, item.item.key, item.status, item.detail
                ));
            }
        }
        applied_overrides.extend(applied);
        variant_items.push(items);
        variant_id = id;
    }

    let pose_light: Option<Json> = match &pose_path {
        Some(path) => match read_json(path, "交接面") {
            Ok(value) => value.get("light").cloned(),
            Err(err) => {
                eprintln!("⛔ 交接面读不了:{err}");
                return 1;
            }
        },
        None => None,
    };

    //   ★ 关键灯 = 声明里的 `key`(没有就取第一盏);方向缺省 = **漫反射的光向**
    let mut lights = collect_lights(&map);
    // ★ **交接面带来的灯光声明优先**(机位表可以把灯光写进交接面)⇒ 渲染器不私藏灯光参数。
    let mut fill_dir_override: Option<([f64; 3], f64)> = None;
    // ★ 交接面里的 key 方向(**优先级最高**,仅次于显式的命令行旋钮)。
    let mut pose_key_dir: Option<[f64; 3]> = None;
    if let Some(light_json) = &pose_light {
        if let Some(key) = light_json.get("key") {
            if let Some(direction) = key.get("direction").and_then(|v| v.as_arr()) {
                if direction.len() >= 3 {
                    pose_key_dir = Some([
                        direction[0].as_f64().unwrap_or(0.0),
                        direction[1].as_f64().unwrap_or(0.0),
                        direction[2].as_f64().unwrap_or(0.0),
                    ]);
                    if let Some(light) = lights.iter_mut().find(|light| light.shadow) {
                        light.direction = pose_key_dir.unwrap_or(light.direction);
                    }
                }
            }
            if let Some(intensity) = key.get("intensity").and_then(|v| v.as_f64()) {
                if let Some(light) = lights.iter_mut().find(|light| light.shadow) {
                    light.intensity = intensity;
                }
            }
        }
        if let Some(fill) = light_json.get("fill") {
            if let Some(direction) = fill.get("direction").and_then(|v| v.as_arr()) {
                if direction.len() >= 3 {
                    let fill_dir = [
                        direction[0].as_f64().unwrap_or(0.0),
                        direction[1].as_f64().unwrap_or(0.0),
                        direction[2].as_f64().unwrap_or(0.0),
                    ];
                    let weight = fill
                        .get("weight")
                        .and_then(|v| v.as_f64())
                        .unwrap_or(0.35)
                        .clamp(0.0, 1.0);
                    fill_dir_override = Some((fill_dir, weight));
                }
            }
        }
    }
    let key_light_id = lights
        .iter()
        .find(|light| light.shadow)
        .map(|light| light.id.clone())
        .unwrap_or_else(|| lights.first().map(|light| light.id.clone()).unwrap_or_default());
    // ★ **补光**:视觉映射表的第二盏方向光(不投影)⇒ 暗面不再死平。
    //   没有第二盏 ⇒ 权重 0 ⇒ 旧行为不变。
    let fill_light = lights
        .iter()
        .find(|light| !light.shadow && light.id != key_light_id)
        .or_else(|| lights.iter().find(|light| light.id != key_light_id));
    let (fill_dir, fill_weight) = match fill_dir_override {
        Some((direction, weight)) => (direction, weight),
        None => match fill_light {
            Some(light) => (light.direction, (light.intensity * 0.35).clamp(0.0, 1.0)),
            None => ([0.0, 0.0, 1.0], 0.0),
        },
    };

    let mut shade_params = ShadeParams {
        // ★ 色彩管理来自旋钮(缺省 none ⇒ 旧行为逐字节不变;质量档 ⇒ srgb)。
        color_management: color_management.unwrap_or(cprime_shade::ColorManagement::None),
        // ★ 场景曝光(自动曝光会改它;缺省 1.0 ⇒ 旧行为逐字节不变)。
        exposure: exposure.unwrap_or(1.0),
        shading,
        ambient,
        light_dir,
        ssaa,
        mask_rule,
        tone_map,
        environment,
        light_intensity,
        env_intensity,
        fill_dir,
        fill_weight,
        brdf_energy,
        // ★ **G4:体积吸收**(缺省全 0 ⇒ 关 ⇒ 逐字节不变)。
        volume_absorption,
    };

    //   ⇒ 默认**一盏灯、两个用途**(明暗与遮挡同源)⇒ 不会出现"两个光语义打架"。
    let mut key_light: Option<Light> = lights
        .iter()
        .find(|light| light.id == "key")
        .cloned()
        .or_else(|| lights.first().cloned());
    // ★ **声明的灯强要被消费**:映射表/交接面里写的 `intensity` 以前**根本没进画面**
    //   (着色只用了命令行的 `--light-intensity`)⇒ "声明-消费不对账"。
    //   现在:命令行旋钮是**乘子**,声明值是**基数** ⇒ 缺省(都是 1.0)⇒ 旧行为不变。
    if let Some(light) = key_light.as_ref() {
        shade_params.light_intensity *= light.intensity;
    }
    if let Some(mut light) = key_light.take() {
        // ★ 方向优先级:**命令行旋钮** > **交接面里的灯光** > 漫反射的光向。
        //   (旧代码只认前两个里的"光向"⇒ 交接面的灯被静默丢掉 ⇒ 本轮修掉。)
        light.direction = key_light_dir
            .or(pose_key_dir)
            .unwrap_or(shade_params.light_dir);
        if let Some(intensity) = key_light_intensity {
            light.intensity = intensity;
        }
        // ★ **面积光**旋钮(命令行 > 声明):缺省 0/1 = 点光 ⇒ 旧行为。
        if let Some(angle) = key_light_angle {
            light.area_angle_deg = angle;
        }
        if let Some(samples) = key_light_samples {
            light.area_samples = samples;
        }
        // ★ `--shadow` 缺省 **off** ⇒ 旧行为逐字节不变(声明了但没开 ⇒ 要写进出处,不许沉默)。
        light.shadow = shadow_enabled;
        // ★★ **G8.5 定档 · G8.6 改缺省**:光深度图的重心坐标口径(缺省 `fixed` = 正确的;
        //   `legacy` 只用来复现旧字节)。
        light.weights = shadow_weights;
        // ★ 偏置下限保护:正交阴影图的常规做法 —— 偏置至少 1.5 个纹素
        //   (否则斜面上的纹素量化会让面**自己挡自己** ⇒ 阴影痤疮)。
        let texel = 2.0 * light.ortho_scale / light.resolution as f64;
        if light.depth_bias < texel * 1.5 {
            light.depth_bias = texel * 1.5;
        }
        key_light = Some(light);
    }
    if !lights.is_empty() {
        // ★ 声明-消费对账(沉默禁令):声明了几盏、用了没几盏 —— **说出来**,不沉默。
        let used = if shadow_enabled && key_light.is_some() { 1 } else { 0 };
        let unused: Vec<String> = lights
            .iter()
            .map(|light| light.id.clone())
            .filter(|id| {
                !(used == 1 && key_light.as_ref().map(|key| &key.id) == Some(id))
            })
            .collect();
        eprintln!(
            "光源(视觉映射表 lights 段):声明 {} 盏;本帧投影 {} 盏;未参与渲染的:{}",
            lights.len(),
            used,
            if unused.is_empty() { "无".to_string() } else { unused.join("/") }
        );
    }
    if !lights.is_empty() && key_light.is_none() {
        eprintln!("注意:视觉映射表声明了光源,但没有一盏可用的(⇒ 不投影)");
    }
    if shadow_enabled && key_light.is_none() {
        eprintln!("注意:--shadow on 但没有可用的方向光 ⇒ 不渲阴影");
    }

    // ---- 材质绑定(应用侧;映射表 `materials` 段 · SP-55)----
    // ---- 材质来源:①材质 DSL 目录(新)②视觉映射表的 `materials[]`(旧 · 兼容)----
    // ★ **这次渲染用到的资产**(路径)⇒ 写进帧清单并附 sha256
    //   ⇒ 结论能追到"当时用的那些文件"(证据链的最后一环)。
    let mut assets_used: Vec<(String, PathBuf)> = Vec::new();
    let material_bindings: Vec<material_dsl_core::tex::Material> = match &material_dsl_dir {
        Some(dir) => {
            let mut files: Vec<std::path::PathBuf> = Vec::new();
            match std::fs::read_dir(dir) {
                Ok(entries) => {
                    for entry in entries.flatten() {
                        let path = entry.path();
                        let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("");
                        if name.ends_with(".json") {
                            files.push(path);
                        }
                    }
                    files.sort();
                }
                Err(err) => {
                    eprintln!("读不了材质目录 {}:{err}", dir.display());
                    return 1;
                }
            }
            if files.is_empty() {
                eprintln!("材质目录里没有 *.material.json ⇒ 未产出");
                return 1;
            }
            for file in &files {
                assets_used.push((
                    format!(
                        "material/{}",
                        file.file_name().unwrap_or_default().to_string_lossy()
                    ),
                    file.clone(),
                ));
            }
            let mut bindings: Vec<material_dsl_core::tex::Material> = Vec::new();
            let mut issues: Vec<material_dsl_core::Issue> = Vec::new();
            for file in &files {
                let path = file.display().to_string();
                let text = match std::fs::read_to_string(file) {
                    Ok(text) => text,
                    Err(err) => {
                        eprintln!("⛔ 读不了材质文件 {path}:{err}");
                        return 1;
                    }
                };
                let value = match simspace_kernel::json::parse(&text) {
                    Ok(value) => value,
                    Err(err) => {
                        eprintln!("⛔ 材质文件不是合法 JSON({path}):{err}");
                        return 1;
                    }
                };
                let mut parse_issues: Vec<material_dsl_core::Issue> = Vec::new();
                let dsl = match material_dsl_core::parse_dsl(&value, &path, &mut parse_issues) {
                    Some(dsl) => {
                        issues.extend(parse_issues);
                        dsl
                    }
                    None => {
                        issues.extend(parse_issues);
                        continue;
                    }
                };
                material_dsl_core::lint(&dsl, &path, &mut issues);
                material_dsl_core::check_assertions(&dsl, &path, &mut issues);
                bindings.extend(material_dsl_core::compile_to_materials(
                    &dsl, &path, &mut issues,
                ));
            }
            if !issues.is_empty() {
                for issue in &issues {
                    eprintln!(
                        "[{code}] {path} · {message}",
                        code = issue.code,
                        path = issue.path,
                        message = issue.message
                    );
                }
                eprintln!("⛔ 材质 DSL 不过 ⇒ 未产出(不许带病渲染)");
                return 1;
            }
            eprintln!(
                "材质来自 DSL 目录:{} 份文件 ⇒ {} 条绑定",
                files.len(),
                bindings.len()
            );
            bindings
        }
        None => match collect_materials(&map) {
            Ok(bindings) => bindings,
            Err(err) => {
                eprintln!("视觉映射表有问题:{err}");
                return 1;
            }
        },
    };
    let (mut parts, skipped) = match resolve_parts(&members, &entries, &decls) {
        Ok(result) => result,
        Err(err) => {
            eprintln!("几何解析失败:{err}");
            return 1;
        }
    };
    if parts.is_empty() {
        eprintln!("没有可画的装配件 ⇒ 未产出");
        return 1;
    }
    // ★ **真几何资产**(可选):目录里 `<part_id>.mesh.json` ⇒ 该件改用资产里的三角面。
    //   资产是**数据** ⇒ 渲染器只消费它 ⇒ 将来 CAD 产出同样格式即可接入。
    let mut geometry_assets_used: Vec<String> = Vec::new();
    if let Some(dir) = &geometry_assets_dir {
        let entries = match std::fs::read_dir(dir) {
            Ok(entries) => entries,
            Err(err) => {
                eprintln!("读不了几何资产目录 {}:{err}", dir.display());
                return 1;
            }
        };
        let mut files: Vec<std::path::PathBuf> = entries
            .flatten()
            .map(|entry| entry.path())
            .filter(|path| {
                path.file_name()
                    .and_then(|n| n.to_str())
                    .map(|name| name.ends_with(".mesh.json"))
                    .unwrap_or(false)
            })
            .collect();
        files.sort();
        for file in &files {
            let asset = match read_mesh_asset_full(file) {
                Ok(result) => result,
                Err(err) => {
                    eprintln!("⛔ 几何资产读不了:{err}");
                    return 1;
                }
            };
            let id = asset.id.clone();
            let triangles = asset.triangles.clone();
            let normals = asset.normals.clone();
            let vertex_normals = asset.vertex_normals.clone();
            let uvs = asset.uvs.clone();
            let lods = asset.lods.clone();
            // 资产的文件名 = 装配件 id(约定:`<part_id>.mesh.json`)。
            let part_id = file
                .file_name()
                .and_then(|n| n.to_str())
                .unwrap_or("")
                .trim_end_matches(".mesh.json")
                .to_string();
            let mut applied = false;
            for part in parts.iter_mut() {
                if part.part_id == part_id {
                    part.mesh = Some(triangles.clone());
                    part.mesh_normals = Some(normals.clone());
                    part.mesh_vertex_normals = Some(vertex_normals.clone());
                    // ★ **UV**(G3):资产给了 ⇒ 细节贴图按插值 UV 采样(真 UV 映射)。
                    part.mesh_uvs = uvs.clone();
                    part.mesh_lods = if lods.is_empty() {
                        None
                    } else {
                        Some(lods.clone())
                    };
                    part.shape_note = Some(format!("按**真几何资产**渲染({id} · {} 个三角面)", triangles.len()));
                    applied = true;
                }
            }
            if !applied {
                eprintln!("注意:几何资产 {id} 没有对应的装配件({part_id})⇒ 忽略");
            } else {
                geometry_assets_used.push(id.clone());
                assets_used.push((id.clone(), file.clone()));
            }
        }
        eprintln!(
            "真几何资产:{} 份(装配件:{})",
            geometry_assets_used.len(),
            geometry_assets_used.join(", ")
        );
    }
    // ★ **细节贴图**(可选):材质 DSL 的 `residual` 段引用它们。
    //   引用解析:`asset://tex/<名字>` ⇒ `<目录>/<名字>.tex.json`。
    //   ★ 引用了却**找不到** ⇒ 报错不产出(不许静默回落成"没有细节")。
    let mut detail_textures: std::collections::BTreeMap<String, material_dsl_core::tex::DetailTexture> =
        std::collections::BTreeMap::new();
    if let Some(dir) = &texture_dir {
        for part in parts.iter() {
            let residual = match part_residual(part, &material_bindings) {
                Some(residual) => residual,
                None => continue,
            };
            let name = residual
                .source
                .rsplit('/')
                .next()
                .unwrap_or(&residual.source)
                .to_string();
            let path = dir.join(format!("{name}.tex.json"));
            if !path.is_file() {
                eprintln!(
                    "⛔ 材质引用了细节贴图 {} 但文件不存在:{}",
                    residual.source,
                    path.display()
                );
                return 1;
            }
            match read_detail_texture(&path) {
                Ok(texture) => {
                    detail_textures.insert(part.part_id.clone(), texture);
                    assets_used.push((format!("texture/{name}"), path.clone()));
                }
                Err(err) => {
                    eprintln!("⛔ 细节贴图读不了:{err}");
                    return 1;
                }
            }
        }
        eprintln!("细节贴图:{} 张", detail_textures.len());
    }

    // ★ 观测侧脏污场(可选):逐步的观感后果;读不了 ⇒ 报错不产出。
    let soiling_frames: Vec<(i64, Vec<SoilingEffect>)> = match &soiling_dir {
        Some(dir) => {
            let mut part_index_of: std::collections::BTreeMap<String, usize> =
                std::collections::BTreeMap::new();
            for (index, part) in parts.iter().enumerate() {
                part_index_of.insert(part.part_id.clone(), index);
            }
            match read_soiling_dir(dir, &part_index_of) {
                Ok(frames) => {
                    eprintln!("脏污场:{} 步(观测侧;只改颜色与粗糙度)", frames.len());
                    frames
                }
                Err(err) => {
                    eprintln!("⛔ 脏污场读不了:{err}");
                    return 1;
                }
            }
        }
        None => Vec::new(),
    };
    // ★ 环境贴图(可选):IBL-lite 的采样源;读不了 ⇒ 报错不产出(不许静默回落)。
    let env_map: Option<cprime_shade::env::EnvMap> = match &env_asset_path {
        Some(path) => match read_env_asset(path) {
            Ok(map) => {
                eprintln!(
                    "环境贴图:{} · {}×{} · mip {} 层",
                    path.display(),
                    map.width,
                    map.height,
                    map.levels()
                );
                assets_used.push((
                    format!("env/{}", path.file_name().unwrap_or_default().to_string_lossy()),
                    path.clone(),
                ));
                Some(map)
            }
            Err(err) => {
                eprintln!("⛔ 环境贴图读不了:{err}");
                return 1;
            }
        },
        None => None,
    };
    // ★ **自动曝光**:按环境贴图的**平均亮度**反推**场景曝光**(线性域的整体倍率)
    //   ⇒ 真 HDRI 接进来就能用(不用手调 `--env-intensity`)。
    //   ★ 曝光作用在**色调映射之前**、且**直射光与环境光一起**被配平
    //     (只缩放环境项会把画面配歪 —— 这是本轮实测踩到的坑)。
    //   ★ 只影响**观感** ⇒ 深度/掩码不动 ⇒ 反查链不破。
    // ★ "测画面"模式开着 ⇒ **不跑**入射亮度那套(两套曝光会互相打架 —— 本轮实测踩到)。
    if auto_exposure && !auto_exposure_measure {
        if let Some(map) = &env_map {
            let average = map.average_luminance();
            if average > 1.0e-6 {
                let exposure = (auto_exposure_target / average).clamp(1.0e-3, 1.0e3);
                shade_params.exposure *= exposure;
                eprintln!(
                    "自动曝光:平均亮度 {average:.4} ⇒ 场景曝光 ×{exposure:.3}(目标 {auto_exposure_target})"
                );
            } else {
                eprintln!("自动曝光:环境贴图几乎全黑 ⇒ 不调整");
            }
        }
    }

    // ★ 纹理旋钮解析(纯观测侧 · SP-55):绑定在映射表,旋钮在命令行。
    let texturing = Texturing::resolve(
        &parts,
        &material_bindings,
        &texture_kind,
        texture_scale,
        texture_only.as_deref(),
    );
    if texturing.is_active() {
        eprintln!(
            "纹理:{} · uv 缩放 {} · 上纹理的件:{}",
            texturing.kind,
            texturing.scale,
            texturing.applied.join(", ")
        );
    }
    // ---- 视觉细节层(应用侧;映射表 `details` 段)----
    //   ★ 细节只住在**视觉映射表** ⇒ 不进空间定义、不被物理函数读到(与材质/光源同一条规矩)。
    //   ★ 校验不通过 ⇒ 清楚的错误 + **退出码 2**(不许静默忽略)。
    let details: Vec<Detail> = match collect_details(&map, &parts) {
        Ok(details) => details,
        Err(err) => {
            eprintln!("⛔ 视觉细节层(映射表 details 段)有问题:{err}");
            return 2;
        }
    };
    if !details.is_empty() {
        eprintln!(
            "视觉细节层:{} 条细节(挂在 {} 个宿主件上 · 只影响观测 · 像素归属宿主件)",
            details.len(),
            details
                .iter()
                .map(|detail| detail.host.clone())
                .collect::<std::collections::BTreeSet<_>>()
                .len()
        );
    }

    for line in &skipped {
        eprintln!("跳过:{line}");
    }
    for line in &notes {
        eprintln!("覆盖:{line}");
    }
    for line in &warnings {
        eprintln!("注意:{line}");
    }
    for part in &parts {
        if let Some(note) = &part.shape_note {
            eprintln!("近似:{note}");
        }
    }

    // ---- 动力学声明(应用侧;映射表 `dynamics` 段)----
    let dynamics = match collect_dynamics(&map) {
        Ok(dynamics) => dynamics,
        Err(err) => {
            eprintln!("视觉映射表有问题:{err}");
            return 1;
        }
    };
    let parts_without_dynamics: Vec<String> = parts
        .iter()
        .filter(|part| !dynamics.iter().any(|d| d.part_id == part.part_id))
        .map(|part| part.part_id.clone())
        .collect();

    // ---- 相机 ----
    let camera = match read_camera(&space, &members) {
        Ok(camera) => camera,
        Err(err) => {
            eprintln!("相机读不出来:{err}");
            return 1;
        }
    };
    // ★ 分辨率:缺省 ⇒ camera 成员的内参;显式给 ⇒ 只改观测(不改定义、不动物理)。
    let base_resolution = resolution.unwrap_or((camera.resolution_x_px, camera.resolution_y_px));
    let alternate_resolution = resolution_alternate.unwrap_or(base_resolution);

    // ---- 动态模式:跑内核取每步的快照 ⇒ 每步一帧(观测由状态驱动,SP-53)----
    let mut snapshots: Vec<Json> = Vec::new();
    let mut pose_frames: Vec<PoseFrame> = Vec::new();
    let mut frame_parts: Vec<Vec<Part>> = Vec::new();
    if pose_path.is_some() && pose_dir.is_some() {
        eprintln!("用法错:--pose 与 --pose-dir 只能给一个");
        return 2;
    }
    if pose_path.is_some() || pose_dir.is_some() {
        if state_steps.is_some() {
            eprintln!("用法错:交接面模式与 --state 不能同时给(交接面模式下渲染器不跑内核)");
            return 2;
        }
        let mut files: Vec<std::path::PathBuf> = Vec::new();
        if let Some(path) = &pose_path {
            files.push(path.clone());
        }
        if let Some(dir) = &pose_dir {
            let entries = match std::fs::read_dir(dir) {
                Ok(entries) => entries,
                Err(err) => {
                    eprintln!("读不了交接面目录 {}:{err}", dir.display());
                    return 1;
                }
            };
            for entry in entries.flatten() {
                let path = entry.path();
                let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("");
                if name.ends_with(".json") && name.starts_with("frame_") {
                    files.push(path);
                }
            }
            files.sort();
        }
        if files.is_empty() {
            eprintln!("没有找到交接面文件 ⇒ 未产出");
            return 1;
        }
        for file in &files {
            match read_pose_frame(file) {
                Ok(frame) => pose_frames.push(frame),
                Err(err) => {
                    eprintln!("⛔ 交接面读不了:{err}");
                    return 1;
                }
            }
        }
        // 交接面模式:位姿**直接来自交接面**(渲染器不再推几何、不再读动力学)。
        for frame in &pose_frames {
            let mut moved = parts.clone();
            for part in moved.iter_mut() {
                // ★ 声明为病态的件**不画**(F5:数值病态 ⇒ 跳过 + 未覆盖,不静默补默认值)。
                //   它**不从列表里删掉** —— 删掉会让掩码编号错位 ⇒ 反查链断。
                if frame.degenerate.iter().any(|id| *id == part.part_id) {
                    part.hidden = true;
                    continue;
                }
                if let Some((_, position)) = frame.positions.iter().find(|(id, _)| *id == part.part_id)
                {
                    part.center = *position;
                }
            }
            frame_parts.push(moved);
        }
        eprintln!(
            "交接面模式:{} 个帧(渲染器不跑内核;位姿/相机全部来自交接面)",
            pose_frames.len()
        );
    }
    if let Some(steps) = state_steps {
        if steps < 1 {
            eprintln!("用法错:--state 至少要 1 步");
            return 2;
        }
        let mut definition = space.clone();
        let mut flat: Vec<OverrideItem> = Vec::new();
        for items in &variant_items {
            flat.extend(items.iter().cloned());
        }
        let (landed, skipped) = apply_overrides_to_definition(&mut definition, &flat);
        for line in &skipped {
            eprintln!("注意(动态模式):{line}");
        }
        eprintln!("动态模式:变体覆盖落进内核定义 {landed} 项 · 跑 {steps} 步");
        // ★ **步长请求要覆盖整条时间轴**(与 `laser_export` 同一口径):
        //   空间定义设置段里的 `step_requests[].to` 是"调用方要多大步子"的**覆盖范围**;
        //   它若小于本次运行的总时长(步数 × 步长),内核会在跑完之前就报
        //   "时刻 X 没有覆盖它的步长请求"(NO_STEP_REQUEST)⇒ 长跑必须先把覆盖范围拉宽。
        //   ★ **只在不够宽时才改** ⇒ 短跑(覆盖范围本来就够)的产物**逐字节不变**。
        if widen_step_requests(&mut definition, steps) {
            eprintln!("注意:步长请求的覆盖范围不够本次运行的总时长 ⇒ 已按调用方口径拉宽(只改覆盖范围,不改步长)");
        }
        // ★ `--dump-envelope` 时带上判定(只读)⇒ 把判定记录导出来核对 SP-54。
        let judge_criterion: Option<String> = dump_envelope.as_ref().and_then(|_| {
            definition
                .get("criteria")
                .and_then(|c| c.as_arr())
                .and_then(|items| items.first())
                .and_then(|item| item.get("id"))
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
        });
        snapshots = match run_kernel_snapshots(
            &definition,
            steps,
            judge_criterion.as_deref(),
            dump_envelope.as_deref(),
        ) {
            Ok((snapshots, _envelope)) => snapshots,
            Err(err) => {
                eprintln!("跑内核失败:{err}");
                return 1;
            }
        };
        for snapshot in &snapshots {
            let records = snapshot_records(snapshot);
            let (translations, missing) = frame_translations(&parts, &dynamics, &records);
            if !missing.is_empty() {
                eprintln!(
                    "第 {} 步:声明了动力学但这一步没找到驱动记录的件(按静态几何画):{}",
                    snapshot
                        .get("step")
                        .and_then(|v| v.as_i64())
                        .unwrap_or(-1),
                    missing.join(", ")
                );
            }
            let mut moved = parts.clone();
            for (index, part) in moved.iter_mut().enumerate() {
                part.center = [
                    part.center[0] + translations[index][0],
                    part.center[1] + translations[index][1],
                    part.center[2] + translations[index][2],
                ];
            }
            frame_parts.push(moved);
        }
    }

    // ★ 取景:动态模式按**第 0 帧**的件质心算一次并**固定**(否则"几何在动"与"相机在动"混在一起);
    //   静态模式按静态几何算。
    let framing_parts: Vec<Part> = frame_parts
        .first()
        .cloned()
        .unwrap_or_else(|| parts.clone());
    // ★ 交接面模式:相机外参**来自交接面**(渲染器不私藏相机参数,SP-43);
    //   其它模式:沿用原来的确定性自动取景。
    let pose_extrinsic = pose_frames
        .first()
        .and_then(|frame| frame.extrinsic);
    let extrinsic = match pose_extrinsic {
        Some(extrinsic) => extrinsic,
        None => match resolve_extrinsic(
        &framing_parts,
        &camera,
        base_resolution.0,
        base_resolution.1,
        eye,
        target,
        up,
    ) {
        Ok(extrinsic) => extrinsic,
        Err(err) => {
            eprintln!("相机外参不合法:{err}");
            return 1;
        }
    },
    };
    let basis = match Basis::build(&extrinsic) {
        Ok(basis) => basis,
        Err(err) => {
            eprintln!("相机基不合法:{err}(up 与视线不能平行)");
            return 1;
        }
    };
    // ★ 环绕(`--orbit-deg` / `--orbit-radius`):相机绕 target 做**水平环绕**(绕世界 z 轴)。
    //   缺省(deg = 0 且没给半径)⇒ 完全不参与 ⇒ 产物逐字节不变(口径 A)。
    let orbit_active = orbit_deg != 0.0 || orbit_radius.is_some();
    let orbit_target = extrinsic.target;
    let orbit_up = extrinsic.up;
    // 起始方位角 / 仰角比例 / 半径(从已解析的外参算 ⇒ 第一帧与不环绕时完全一致)。
    let orbit_delta = sub(extrinsic.eye, orbit_target);
    let orbit_len = norm(orbit_delta).max(1.0e-9);
    let orbit_azimuth = orbit_delta[1].atan2(orbit_delta[0]);
    let orbit_elev = (orbit_delta[2] / orbit_len).clamp(-1.0, 1.0);
    let orbit_base_radius = orbit_len;

    // ---- 出处(渲染之后才写:parts_not_drawn 依赖可见像素统计)----
    let space_identifier = space_id.unwrap_or_else(|| {
        space_path
            .file_stem()
            .map(|s| s.to_string_lossy().to_string())
            .unwrap_or_else(|| "space".to_string())
    });
    let overrides_json: Vec<Json> = applied_overrides
        .iter()
        .filter(|item| item.status == "已应用")
        .map(|item| {
            jobj! {
                "quantity" => Json::from_str(&item.item.name),
                "target" => Json::from_str(&item.item.target),
                "value" => item.item.value.clone(),
            }
        })
        .collect();
    // ---- 出图 ----
    let raw_dir = out_dir.join("raw");
    if let Err(err) = std::fs::create_dir_all(&raw_dir) {
        eprintln!("建不了输出目录 {}:{err}", raw_dir.display());
        return 1;
    }
    let mut frame_metas: Vec<FrameMeta> = Vec::new();
    // ★ **G7:逐像素统计量 + 样本预算的摘要**(每一帧一份;写进出处)。
    let mut g7_stats = G7Stats::default();
    // 每帧每件的可见像素数(⇒ manifest 的 visible_pixels / visible_pixels_by_frame)。
    let mut visible_counts: Vec<Vec<usize>> = Vec::new();
    let mut previous_hidden: Vec<String> = Vec::new();
    // ★ 雕刻轨迹的准备:轨迹点(累积)、已处理的步游标、轨迹平面的高度。
    let mut trail_points: Vec<[f64; 2]> = Vec::new();
    let mut trail_cursor: usize = 0;
    // 轨迹画在**工件顶面**高度上(激光头在工件上方 ⇒ 光斑落在工件顶面)。
    let carve_trail_z = parts
        .iter()
        .find(|part| part.part_id == "workpiece")
        .map(|part| part.center[2] + part.size[2] / 2.0)
        .unwrap_or_else(|| {
            parts
                .iter()
                .find(|part| part.part_id == "laser_head")
                .map(|part| part.center[2])
                .unwrap_or(0.0)
        });
    // ★ 两种模式:动态模式 = 每步一帧(帧数 = 快照数);静态模式 = `--frames` 帧同一状态。
    // ★ `--state-only k`:只渲第 k 步(单步重放)⇒ 取景仍按**第 0 个快照**算 ⇒
    //   与序列里的第 k 帧逐字节相同(帧的 step/time 也取自那一步的快照)。
    let all_frame_count: i64 = if state_steps.is_some() || !pose_frames.is_empty() {
        frame_parts.len() as i64
    } else {
        frames
    };
    let selected: Vec<i64> = match (state_steps.is_some() || !pose_frames.is_empty(), state_only) {
        (true, Some(step)) => {
            let index = (step - 1).clamp(0, all_frame_count - 1);
            vec![index]
        }
        // ★ `--state-every N`:动态模式下每 N 步出一帧 ⇒ 下标 0, N, 2N, …,
        //   **最后一帧永远是最后一个快照**;帧数 = ⌈步数 ÷ N⌉。
        //   N = 1 ⇒ 下标就是 0,1,2,… ⇒ 与旧行为逐字节一致。
        (true, None) if state_every > 1 => {
            let total = all_frame_count;
            let mut indexes: Vec<i64> = (0..total).step_by(state_every as usize).collect();
            if indexes.last().copied() != Some(total - 1) {
                indexes.pop();
                indexes.push(total - 1);
            }
            indexes
        }
        _ => (0..all_frame_count).collect(),
    };
    let frame_count: i64 = selected.len() as i64;
    // ★ **G2**:本帧用到的**发光体个数**(写进出处;缺省 0 ⇒ 一个字都不写)。
    let mut pt_emitter_count: usize = 0;
    for (output_index, frame) in selected.iter().enumerate() {
        let frame = *frame;
        // ★ 帧的步号/时间戳**先算出来**(脏污场按步号取;交接面模式取自交接面,
        //   动态模式取自那一步的快照(SP-53),静态模式用命令行的 `--step` / `--timestamp`)。
        let (frame_step, frame_timestamp) = if !pose_frames.is_empty() {
            match pose_frames.get(frame as usize) {
                Some(pose) => (pose.step, pose.time_s),
                None => (start_step + frame, start_timestamp + dt * frame as f64),
            }
        } else {
            match snapshots.get(frame as usize) {
                Some(snapshot) => (
                    snapshot.get("step").and_then(|v| v.as_i64()).unwrap_or(frame),
                    snapshot.get("time").and_then(|v| v.as_f64()).unwrap_or(0.0),
                ),
                None => (start_step + frame, start_timestamp + dt * frame as f64),
            }
        };
        // ★ 本帧的脏污效果(观测侧;没有这一帧的场 ⇒ 空 ⇒ 画面照旧)。
        let frame_soiling: &[SoilingEffect] = soiling_frames
            .iter()
            .find(|(step, _)| *step == frame_step)
            .map(|(_, effects)| effects.as_slice())
            .unwrap_or(&[]);
        // ★ 轮换规则:**帧序号从 0 起 —— 偶数序号用基准分辨率,奇数序号用交替分辨率**
        //   (没给 `--resolution-alternate` 时两档相同 ⇒ 全部帧同一分辨率)。
        let (frame_width, frame_height) = if frame % 2 == 0 {
            base_resolution
        } else {
            alternate_resolution
        };
        let width = frame_width as usize;
        let height = frame_height as usize;
        // ★ 环绕:第 i 帧的方位角 = 起始方位角 + D·i/(F−1) 度;**每帧重建 basis**。
        //   缺省 ⇒ 直接用同一个 basis ⇒ 逐字节不变。
        // ★ **G6**:抽成"按帧号求外参"的闭包 —— 运动模糊要**上一帧的外参**做插值。
        let orbit_extrinsic_at = |index: usize| -> Option<Extrinsic> {
            if !orbit_active {
                return None;
            }
            let frames_total = selected.len() as f64;
            let t = if frames_total > 1.0 {
                index as f64 / (frames_total - 1.0)
            } else {
                0.0
            };
            let azimuth = orbit_azimuth + orbit_deg.to_radians() * t;
            let radius = orbit_radius.unwrap_or(orbit_base_radius);
            let horizontal = radius * (1.0 - orbit_elev * orbit_elev).max(0.0).sqrt();
            let eye = [
                orbit_target[0] + horizontal * azimuth.cos(),
                orbit_target[1] + horizontal * azimuth.sin(),
                orbit_target[2] + radius * orbit_elev,
            ];
            Some(Extrinsic {
                eye,
                target: orbit_target,
                up: orbit_up,
            })
        };
        let frame_extrinsic: Extrinsic = match orbit_extrinsic_at(output_index) {
            Some(value) => value,
            None => extrinsic,
        };
        let frame_basis: Basis = match Basis::build(&frame_extrinsic) {
            Ok(value) => value,
            Err(err) => {
                eprintln!("环绕外参不合法:{err}");
                return 1;
            }
        };
        let mut frame_parts_ref: Vec<Part> = frame_parts
            .get(frame as usize)
            .cloned()
            .unwrap_or_else(|| parts.clone());
        // ★ **LOD 选档**(L4-a;`--lod auto`,缺省 off ⇒ 逐字节不变):
        //   按**每像素覆盖尺寸**(与 §25 mip 同一口径)选档:
        //   覆盖 ≥ 48 px ⇒ 主网格(最细);< 48 ⇒ lods[0];< 12 ⇒ 最粗(档数不足取最粗)。
        //   确定性:只依赖几何与相机 ⇒ 同输入同档。
        if lod_auto {
            let focal_px = camera.focal_len_m / camera.pixel_size_m;
            for part in frame_parts_ref.iter_mut() {
                if let Some(lods) = &part.mesh_lods {
                    if lods.is_empty() {
                        continue;
                    }
                    let p = frame_basis.to_camera(part.center);
                    if !(p[2].is_finite() && p[2] > 0.0) {
                        continue;
                    }
                    let radius = part.size.iter().fold(0.0_f64, |m, v| m.max(*v)) * 0.5;
                    let coverage = focal_px * radius / p[2];
                    let level = if coverage >= 48.0 {
                        None
                    } else if coverage >= 12.0 {
                        Some(0_usize)
                    } else {
                        Some(lods.len() - 1)
                    };
                    if let Some(k) = level {
                        let lod = &lods[k];
                        part.shape_note = Some(format!(
                            "按**真几何资产**渲染(LOD {} · {} 个三角面 · 覆盖 {:.0} px)",
                            k,
                            lod.triangles.len(),
                            coverage
                        ));
                        part.mesh = Some(lod.triangles.clone());
                        part.mesh_normals = Some(lod.normals.clone());
                        part.mesh_vertex_normals = Some(lod.vertex_normals.clone());
                        // ★ **UV 跟着 LOD 走**(G3):LOD 级带自己的 UV ⇒ 一起换。
                        part.mesh_uvs = lod.uvs.clone();
                    }
                }
            }
        }
        // ★ **细分 + 平滑法线**(L4-b;`--tessellate`,缺省 1 = 关 ⇒ 原样)。
        //   在 LOD 选档**之后**做 ⇒ 选了 LOD 的件用 LOD 网格细分(一致口径)。
        if tessellate_factor > 1 {
            smooth_normals_parts(&mut frame_parts_ref, geometry, cylinder_size);
        }
        // ★ **位移**(L4-c;`--displace`,缺省 0 = 关)。在平滑/LOD 之后、阴影建图之前
        //   ⇒ 阴影/着色/GI 都吃位移后的几何(一致口径);掩码允许变(出处双写)。
        if displace_amount > 0.0 {
            apply_displacement(
                &mut frame_parts_ref,
                &texturing.per_part,
                &detail_textures,
                displace_amount,
            );
        }
        // ★ **G6:景深参数**(薄透镜)—— 光圈半径 / 对焦距离 / 光圈多边形 / 采样数。
        //   ★ **光圈半径**:显式给了就用给的;没给 ⇒ 按**光圈数**从焦距算(缺省 f/2.8)。
        //   ★ **对焦距离**:没给 ⇒ **自动**(眼 → 目标点 的距离 = 主体中心)。
        //   ★ **诚实边界(尺度问题)**:这台机器是 12 mm 镜头 / 2.2 µm 像素 / 4 m 工作距离
        //     ⇒ f/2.8 的弥散圆只有 **0.3 px**(物理正确的景深几乎看不见);
        //     要看到 bokeh 必须用**极大光圈**(展示轨的缺省光圈就是按"看得见"标的)。
        let dof_params = cprime_camera_fx::DofParams {
            aperture_radius_m: if dof_enabled {
                dof_aperture.unwrap_or(camera.focal_len_m / (2.0 * dof_fnumber))
            } else {
                0.0
            },
            focus_distance_m: if dof_enabled {
                dof_focus.unwrap_or_else(|| {
                    let delta = [
                        frame_extrinsic.eye[0] - frame_extrinsic.target[0],
                        frame_extrinsic.eye[1] - frame_extrinsic.target[1],
                        frame_extrinsic.eye[2] - frame_extrinsic.target[2],
                    ];
                    norm(delta)
                })
            } else {
                0.0
            },
            focal_len_m: camera.focal_len_m,
            pixel_size_m: camera.pixel_size_m,
            blades: dof_blades,
            samples: dof_samples,
            max_radius_px: 64.0,
        };
        // ★ **G6:光晕参数** —— 阈值(线性域)+ 强度 + 多尺度层数 + 每级半径。
        let bloom_params = cprime_camera_fx::BloomParams {
            threshold: bloom_threshold,
            intensity: if bloom_enabled { bloom_intensity } else { 0.0 },
            levels: bloom_levels,
            radius_px: bloom_radius,
        };
        // ★ **G6:运动模糊的"两状态"** —— 上一状态 = **上一个被选中的帧**的状态
        //   (动态模式每步一帧 ⇒ 相邻两步;`--state-every N` ⇒ 相隔 N 步的那一段)。
        //   ★ 第一帧没有上一状态 ⇒ 运动模糊对它**不生效**(没有可插值的区间)。
        let motion_blur_previous_state: Option<i64> = if motion_blur_enabled && output_index > 0 {
            Some(selected[output_index - 1])
        } else {
            None
        };
        let motion_blur_active = motion_blur_previous_state.is_some();
        // ★ **上一状态的外参**:环绕模式下相机逐帧动 ⇒ 可插值;
        //   其它模式相机不动 ⇒ 上一状态与本状态的外参相同 ⇒ 插值是恒等。
        //   ★ **诚实边界**:交接面的**逐帧外参**目前只有第一帧被采用(既有行为,本轮不改)
        //     ⇒ 交接面模式下**没有相机运动模糊**;`--orbit` 模式下有。
        let motion_blur_previous_extrinsic: Extrinsic = output_index
            .checked_sub(1)
            .and_then(|index| orbit_extrinsic_at(index))
            .unwrap_or(frame_extrinsic);
        // ★ **上一状态的件**(动态模式:每步一份;交接面模式:每帧一份)。
        let motion_blur_previous_parts: Option<&Vec<Part>> = motion_blur_previous_state
            .and_then(|state| frame_parts.get(state as usize));
        // ★ **子帧状态**(时间 `u ∈ [0,1]`):件心线性插值 + 相机外参线性插值。
        let motion_blur_state = |u: f64| -> (Vec<Part>, Basis) {
            if u >= 1.0 {
                return (frame_parts_ref.clone(), frame_basis.clone());
            }
            let parts = match motion_blur_previous_parts {
                Some(previous) => {
                    let mut moved = frame_parts_ref.clone();
                    for (index, part) in moved.iter_mut().enumerate() {
                        if let Some(source) = previous.get(index) {
                            for axis in 0..3 {
                                part.center[axis] =
                                    source.center[axis] + (part.center[axis] - source.center[axis]) * u;
                            }
                        }
                    }
                    moved
                }
                None => frame_parts_ref.clone(),
            };
            // ★ 相机:外参线性插值(eye/target/up)⇒ 重建基。
            //   ★ **近似**:线性插值不是球面插值 ⇒ 环绕的相机走的是"弦"不是"弧"。
            let lerp3 = |a: [f64; 3], b: [f64; 3]| {
                [
                    a[0] + (b[0] - a[0]) * u,
                    a[1] + (b[1] - a[1]) * u,
                    a[2] + (b[2] - a[2]) * u,
                ]
            };
            let interpolated = Extrinsic {
                eye: lerp3(motion_blur_previous_extrinsic.eye, frame_extrinsic.eye),
                target: lerp3(motion_blur_previous_extrinsic.target, frame_extrinsic.target),
                up: lerp3(motion_blur_previous_extrinsic.up, frame_extrinsic.up),
            };
            let basis = Basis::build(&interpolated).unwrap_or_else(|_| frame_basis.clone());
            (parts, basis)
        };
        // ★ **G6:子帧的时刻**(确定性序列)—— 分层 + 抖动;**最后一层 = 基准状态**。
        let motion_blur_time = |index: usize, iterations: usize| -> f64 {
            if iterations <= 1 || index + 1 >= iterations {
                return 1.0;
            }
            let jitter = cprime_camera_fx::deterministic_jitter(index as u64, frame as u64);
            let u = (index as f64 + jitter) / iterations as f64;
            // ★ 快门占比:快门覆盖状态间隔的**后一段**(1.0 = 整段)。
            1.0 - motion_blur_shutter * (1.0 - u)
        };
        // ★ 阴影 = **第二遍几何**(从光视角渲深度图)⇒ 帧内并行度仍是 1。
        //   动态模式下件会动 ⇒ **每帧重建**光深度图。
        // ★ 拟合后的灯**同时**用于建图与查表(否则投影对不上 ⇒ 满屏 acne)。
        // ★ **G6**:基准状态的这一份造一次 ⇒ 累积的 N 遍**复用**(零额外开销);
        //   运动模糊的子帧(件心变了)⇒ 在渲染闭包里**重建**(阴影跟着动)。
        //   ★ 阴影查表装置(ShadowSetup)在渲染闭包里按遍建(盐是**参数**)⇒ 每遍的盐是对的。
        let (base_area_samples, base_fitted_light) = build_area_samples(
            &frame_parts_ref,
            &details,
            geometry,
            cylinder_size,
            key_light.as_ref(),
        );
        // ★ **G2**:路径追踪的**采样盐**(累积迭代号)—— **独立于阴影**:
        //   阴影没开时阴影的 salt 不存在 ⇒ 若共用它,累积的每一遍会拿到同一个盐
        //   ⇒ PT 的噪声**不收敛**(实测隐患)。
        // ★ **多弹射路径追踪**(G2):`--pt-samples > 0` ⇒ 装配 PT 场景(几何 + 发光体)。
        //   ★ **缺省 0 ⇒ 这一整块不执行** ⇒ 证据轨逐字节不变(缺省即不变)。
        // ★ **G6**:基准状态的那份在外面造(累积的 N 遍复用);子帧在闭包里重装(几何动了)。
        let pt_setup: Option<(
            cprime_pt::PtScene,
            Vec<[f64; 3]>,
            Vec<f64>,
            Vec<f64>,
            cprime_pt::PtParams,
        )> = build_pt_setup(
            &frame_parts_ref,
            &texturing.per_part,
            &details,
            geometry,
            cylinder_size,
            shade_params.color_management,
            &shade_params,
            pt_samples,
            pt_bounces,
            pt_specular,
        );
        if let Some((scene, _, _, _, _)) = pt_setup.as_ref() {
            pt_emitter_count = scene.emitter_count;
        }
        // ★ SSAA 2:先渲 2× 再归约;`ssaa == 1` 时**原路走**(旧行为逐字节不变)。
        // ★ 帧渲染做成闭包 ⇒ **可以用不同的曝光重渲一遍**(自动曝光的两遍法)。
        let render_with = |parts_ref: &[Part], basis: &Basis, salt: u64, params: &cprime_shade::ShadeParams, sample_mask: Option<&[bool]>| -> Framebuffer {
        // ★ **G6:这一遍渲染用的"场景状态"** —— 基准状态 = 帧循环里的那份;
        //   运动模糊的子帧 = 另一个状态(件心插值过)⇒ 阴影与 PT 场景**要跟着动**。
        // ★ **复用判据**:件心与**基准状态**完全相同 ⇒ 复用基准那份(累积的 N 遍零额外开销);
        //   不同 ⇒ **重建**(光深度图 + PT 场景)。
        // ★ ★ **G6.6 修的 bug**:原来写的是 `same_part_centers(parts_ref, parts_ref)`
        //   —— **自己跟自己比 ⇒ 恒真** ⇒ 子帧**从不重建** ⇒ 移动件的阴影/间接光
        //   **滞后在基准状态上**。现在比的是**帧循环里的那一份 parts**(基准状态)。
        let reuse_base_state = if fault_reuse_base_state {
            // ★ **G6.6:故障注入**(只给机检的**负向测试**用;不是用户旋钮、不写出处)
            //   ⇒ 强制"永远复用基准状态"= G6.5 记录的**旧行为**(拿来当"坏样本")。
            true
        } else {
            can_reuse_base_state(parts_ref, &frame_parts_ref)
        };
        let mut owned_area_samples: Option<Vec<(Light, LightDepthMap)>> = None;
        let mut owned_fitted_light: Option<Light> = None;
        let (area_samples_ref, fitted_light_ref): (
            Option<&Vec<(Light, LightDepthMap)>>,
            Option<&Light>,
        ) = if reuse_base_state {
            (base_area_samples.as_ref(), base_fitted_light.as_ref())
        } else {
            let (area, fitted) = build_area_samples(
                parts_ref,
                &details,
                geometry,
                cylinder_size,
                key_light.as_ref(),
            );
            owned_area_samples = area;
            owned_fitted_light = fitted;
            (owned_area_samples.as_ref(), owned_fitted_light.as_ref())
        };
        let shadow_setup: Option<ShadowSetup<'_>> =
            match (key_light.as_ref(), area_samples_ref) {
                (Some(_), Some(list)) if !list.is_empty() => Some(ShadowSetup {
                    light: fitted_light_ref
                        .cloned()
                        .unwrap_or_else(|| list[0].0.clone()),
                    samples: list,
                    jitter: jitter_requested && render_mode == "free",
                    salt: std::cell::Cell::new(salt),
                    ambient: params.ambient,
                    floor: shadow_floor,
                }),
                _ => None,
            };
        // ★ **G6:PT 场景** —— 几何动了就重装(间接光要跟着动)。
        let mut owned_pt_setup: Option<(
            cprime_pt::PtScene,
            Vec<[f64; 3]>,
            Vec<f64>,
            Vec<f64>,
            cprime_pt::PtParams,
        )> = None;
        let pt_setup_ref: Option<&(
            cprime_pt::PtScene,
            Vec<[f64; 3]>,
            Vec<f64>,
            Vec<f64>,
            cprime_pt::PtParams,
        )> = if reuse_base_state {
            pt_setup.as_ref()
        } else {
            owned_pt_setup = build_pt_setup(
                parts_ref,
                &texturing.per_part,
                &details,
                geometry,
                cylinder_size,
                params.color_management,
                params,
                pt_samples,
                pt_bounces,
                pt_specular,
            );
            owned_pt_setup.as_ref()
        };
        // ★ **G4:背景帧**(没有透射件的那一遍)⇒ 折射能看见"玻璃后面"的东西。
        //   只有真的有透射材质时才多渲一遍(缺省 ⇒ 一帧都不多渲 ⇒ 证据轨不变)。
        let skip_flags: Vec<bool> = texturing
            .per_part
            .iter()
            .map(|slot| {
                slot.as_ref()
                    .map(|material| material.fx.transmission > 0.0)
                    .unwrap_or(false)
            })
            .collect();
        let has_transmission = skip_flags.iter().any(|flag| *flag);
        let background = if has_transmission {
            Some(if params.ssaa >= 2 {
                render_frame_ssaa(
                    parts_ref,
                    &camera,
                    basis,
                    width,
                    height,
                    params,
                    &texturing.per_part,
                    &details,
                    shadow_setup.as_ref(),
                    geometry,
                    cylinder_size,
                    env_map.as_ref(),
                    frame_soiling,
                    &detail_textures,
                    tex_filter,
                    frame_threads,
                    Some(&skip_flags),
                    linear_buffer,
                    G7Options {
                        sample_mask,
                        capture_albedo: capture_albedo,
                        linear_authoritative: linear_authoritative,
                    },
                )
            } else {
                render_frame(
                    parts_ref,
                    &camera,
                    basis,
                    width,
                    height,
                    params,
                    &texturing.per_part,
                    &details,
                    shadow_setup.as_ref(),
                    geometry,
                    cylinder_size,
                    env_map.as_ref(),
                    frame_soiling,
                    &detail_textures,
                    tex_filter,
                    frame_threads,
                    Some(&skip_flags),
                    linear_buffer,
                    G7Options {
                        sample_mask,
                        capture_albedo: capture_albedo,
                        linear_authoritative: linear_authoritative,
                    },
                )
            })
        } else {
            None
        };
        let mut frame = if params.ssaa >= 2 {
            render_frame_ssaa(
                parts_ref,
                &camera,
                basis,
                width,
                height,
                params,
                &texturing.per_part,
                &details,
                shadow_setup.as_ref(),
                geometry,
                cylinder_size,
                env_map.as_ref(),
                frame_soiling,
                &detail_textures,
                tex_filter,
                frame_threads,
                None,
                linear_buffer,
                G7Options {
                    sample_mask,
                    capture_albedo: capture_albedo,
                    linear_authoritative: linear_authoritative,
                },
            )
        } else {
            render_frame(
                parts_ref,
                &camera,
                basis,
                width,
                height,
                params,
                &texturing.per_part,
                &details,
                shadow_setup.as_ref(),
                geometry,
                cylinder_size,
                env_map.as_ref(),
                frame_soiling,
                &detail_textures,
                tex_filter,
                frame_threads,
                None,
                linear_buffer,
                G7Options {
                    sample_mask,
                    capture_albedo: capture_albedo,
                    linear_authoritative: linear_authoritative,
                },
            )
        };
        // ★ **多弹射路径追踪**(G2):在**帧内**做 ⇒ 离线累积(`--accumulate`)会把它一起平均
        //   (⇒ 累积框架复用;每遍换盐 ⇒ 噪声实现不同、序列仍固定 ⇒ 逐字节可复现)。
        if let Some((scene, part_albedo, part_roughness, part_metallic, pt_params)) =
            pt_setup_ref.as_ref()
        {
            // ★ 盐 = 累积迭代号 ⇒ 每遍换段(噪声实现不同);确定性模式下恒为 0。
            let salt = salt;
            // ★ **G5:同一份采样,两种合成域**(显示域加字节 / 线性域加辐亮度)。
            let increments = pt_increments(
                &frame,
                &camera,
                basis,
                scene,
                pt_params,
                part_albedo,
                part_roughness,
                part_metallic,
                params.exposure,
                salt,
                frame_threads,
            );
            // ★ **G7:线性为准**(降噪路径)⇒ PT 的增量也落在线性域
            //   (线性缓冲必须是画面的完整表示 ⇒ 否则重编码会把间接光丢掉)。
            if hdr_frame || linear_authoritative {
                apply_pt_to_frame_linear(&mut frame, &increments);
            } else {
                apply_pt_to_frame(&mut frame, &increments);
            }
        }
        // ★ **G4:材质族的三个后处理通道**(缺省全关 ⇒ 一个字节都不动)。
        //   顺序:折射(玻璃)→ 次表面扩散 → 体积吸收(雾)。
        {
            let g4_fx = part_fx_table(&texturing.per_part);
            if let Some(background) = background.as_ref() {
                apply_refraction_to_frame(
                    &mut frame,
                    background,
                    &camera,
                    basis,
                    &g4_fx,
                    env_map.as_ref(),
                    frame_threads,
                    hdr_frame,
                );
            }
            if hdr_frame {
                apply_sss_to_frame_linear(
                    &mut frame,
                    &g4_fx,
                    camera.pixel_size_m / camera.focal_len_m,
                );
                apply_volume_absorption_to_frame_linear(
                    &mut frame,
                    basis,
                    params.volume_absorption,
                );
            } else {
                apply_sss_to_frame(
                    &mut frame,
                    &g4_fx,
                    camera.pixel_size_m / camera.focal_len_m,
                    frame_threads,
                );
                apply_volume_absorption_to_frame(
                    &mut frame,
                    basis,
                    params.volume_absorption,
                    frame_threads,
                );
            }
        }
        // ★ **G6:景深(薄透镜)** —— **每一遍都做** ⇒ 累积把光圈采样摊开
        //   (采样序列按 salt 换段 ⇒ 多遍平均 ⇒ 光圈多边形的噪声被积分掉)。
        if dof_params.is_on() {
            // ★ **G7:线性为准**(降噪路径)⇒ 景深也落在线性域
            //   (否则线性重编码会把景深抹掉 ⇒ 画面会"变清楚" ⇒ 不是降噪的结果)。
            if hdr_frame || linear_authoritative {
                apply_dof_to_frame_linear(&mut frame, &dof_params, salt, frame_threads);
            } else {
                apply_dof_to_frame(
                    &mut frame,
                    &dof_params,
                    params.color_management,
                    salt,
                    frame_threads,
                );
            }
        }
        frame
        };
        // ★ **离线累积**(L3-b):渲染 N 遍(抖动 salt 逐遍换段 ⇒ 噪声实现不同实现)取平均
        //   ⇒ 样本数 ×N ⇒ 方差 ↓√N。N = 1 或没有抖动 ⇒ 原样走单遍(逐字节 = 旧行为)。
        //   ★ 深度/掩码/world/normal 与采样无关 ⇒ 各遍相同 ⇒ 直接用最后一遍的。
        // ★ **G6.5:各遍彼此独立 ⇒ 可以并行**(每一遍渲自己的帧,互不干扰)。
        //   ★ **求和顺序固定为遍号**(f64 加法**不满足结合律** ⇒ 顺序必须钉死)
        //     ⇒ 并行结果与串行**逐字节相同**、与线程数**无关**。
        // ★ **G7:流式累加** —— 一次只留 `chunk` 遍的产物 ⇒ **内存不再随遍数线性增长**
        //   (只留累加器 + 统计量);`chunk` 只是"一次渲多少遍"的粒度
        //   ⇒ **加法顺序仍然是遍号** ⇒ 结果与旧路径**逐字节相同**。
        let mut render_accumulated = |params: &cprime_shade::ShadeParams| -> Framebuffer {
            // ★ **遍数**:累积的遍数(旧口径);**开了运动模糊 ⇒ 至少 `motion_blur_samples` 遍**
            //   (运动模糊的子帧**搭这趟车** ⇒ 零额外场景渲染)。
            let base_iterations = if jitter_requested
                && render_mode == "free"
                && accumulate > 1
            {
                accumulate as usize
            } else {
                1
            };
            // ★ **G7:自适应采样 ⇒ 遍数 = 每像素样本上限**(与均匀采样**可直接比**:
            //   均匀 N 遍 = 每像素 N 个样本;自适应 N = 每像素**至多** N 个样本)。
            let adaptive_on = adaptive_samples > 0 && render_mode == "free";
            let adaptive_budget = cprime_adaptive::AdaptiveParams {
                max_samples: adaptive_samples.max(1),
                min_samples: adaptive_min.clamp(1, adaptive_samples.max(1)),
                probe_passes: adaptive_probe.clamp(1, adaptive_samples.max(1)),
            };
            let base_iterations = if adaptive_on {
                adaptive_budget.max_samples as usize
            } else {
                base_iterations
            };
            let iterations = if motion_blur_active {
                base_iterations.max(motion_blur_samples.max(1))
            } else {
                base_iterations
            };
            if iterations == 1 {
                // ★ 单遍:原路走(逐字节 = 旧行为;没有统计量可算)。
                let frame = render_with(&frame_parts_ref, &frame_basis, 0, params, None);
                g7_stats = G7Stats::default();
                return frame;
            }
            // ---- 每一遍的"场景状态"(纯计算 ⇒ 无副作用;并行时各遍各算各的)----
            //   ★ G6:这一遍的时刻(= 子帧的状态)—— 最后一层固定是基准状态(u = 1)
            //     ⇒ 掩码/深度仍来自基准状态(与不开运动模糊时**逐字节相同**)。
            let pass_state = |iteration: usize| -> (Vec<Part>, Basis) {
                let u = motion_blur_time(iteration, iterations);
                motion_blur_state(u)
            };
            // ★ **G7:一次渲多少遍** = **内存窗口**。
            //   ★ 窗口**与遍数无关、与线程数无关** ⇒ 峰值内存 = 窗口 × 一遍的帧体
            //     (⇒ 上千遍也不会吃穿内存;这正是"流式累加"的意义)。
            //   ★ 并行度上限 = 窗口大小(内存与并行度在这里耦合:同时在飞的遍就是内存)。
            let chunk = accumulate_window.max(1);
            // ---- 累加器(**只留累加器 + 统计量**)----
            let pixel_count = width * height;
            let mut accum = Accum {
                total_rgb: vec![0_u64; pixel_count * 3],
                total_lin: vec![0.0_f64; pixel_count * 3],
                total_lum: vec![0.0_f64; pixel_count],
                total_sq: vec![0.0_f64; pixel_count],
                counts: vec![0_u32; pixel_count],
                had_linear: false,
                saved_aov: None,
            };
            // ★ **AOV 来自"最后一个全采样遍"**(自适应时 = 最后一个探测遍)
            //   ⇒ 掩码/深度**完整**(后面的遍可能有像素没采样 ⇒ 不能拿它们的 AOV)。
            let aov_pass_index = if adaptive_on {
                (adaptive_budget.probe_passes as usize)
                    .min(iterations)
                    .saturating_sub(1)
            } else {
                iterations - 1
            };
            // ---- 阶段一/阶段二 ----
            //   · 均匀采样:一遍区间(0..iterations),没有掩码。
            //   · 自适应:先**探测**(全采样)⇒ 由方差定预算 ⇒ 再按预算跑剩下的遍。
            let mut adaptive_total = 0_u64;
            let mut adaptive_uniform = 0_u64;
            let mut adaptive_scale = 0.0_f64;
            if adaptive_on {
                let probe = (adaptive_budget.probe_passes as usize).min(iterations);
                accumulate_passes(
                    &mut accum,
                    0,
                    probe,
                    chunk,
                    None,
                    accumulate_threads,
                    fault_completion_order,
                    aov_pass_index,
                    width,
                    height,
                    params,
                    &pass_state,
                    &render_with,
                );
                // ★ **G7:由逐像素方差分配样本预算**(规则见 `adaptive` 模块)。
                let variance = cprime_adaptive::variance_from_moments(
                    &accum.total_lum,
                    &accum.total_sq,
                    &accum.counts,
                );
                let allocated = cprime_adaptive::allocate(&variance, &accum.counts, &adaptive_budget);
                adaptive_total = allocated.total;
                adaptive_uniform = allocated.uniform_total;
                adaptive_scale = allocated.scale;
                let budget = allocated.per_pixel;
                accumulate_passes(
                    &mut accum,
                    probe,
                    iterations,
                    chunk,
                    Some(&budget),
                    accumulate_threads,
                    fault_completion_order,
                    aov_pass_index,
                    width,
                    height,
                    params,
                    &pass_state,
                    &render_with,
                );
            } else {
                accumulate_passes(
                    &mut accum,
                    0,
                    iterations,
                    chunk,
                    None,
                    accumulate_threads,
                    fault_completion_order,
                    aov_pass_index,
                    width,
                    height,
                    params,
                    &pass_state,
                    &render_with,
                );
            }
            // ---- 收尾:平均值 + AOV ----
            let aov = accum.saved_aov.take().expect("至少渲过一遍 ⇒ 必有 AOV");
            let mut frame = Framebuffer {
                width: aov.width,
                height: aov.height,
                y_offset: aov.y_offset,
                rgb: vec![0_u8; pixel_count * 3],
                depth: aov.depth,
                mask: aov.mask,
                world: aov.world,
                capture_world: aov.capture_world,
                normal: aov.normal,
                lin: None,
                albedo: aov.albedo,
                sample_mask: None,
            };
            for pixel in 0..pixel_count {
                let count = (accum.counts[pixel] as u64).max(1);
                for channel in 0..3 {
                    let offset = pixel * 3 + channel;
                    frame.rgb[offset] = ((accum.total_rgb[offset] + count / 2) / count) as u8;
                }
            }
            if accum.had_linear {
                let mut lin = vec![[0.0_f64; 3]; pixel_count];
                for pixel in 0..pixel_count {
                    let count = (accum.counts[pixel] as f64).max(1.0);
                    for channel in 0..3 {
                        lin[pixel][channel] = accum.total_lin[pixel * 3 + channel] / count;
                    }
                }
                frame.lin = Some(lin);
            }
            // ★ **G7:统计量**(逐像素样本数 + 逐像素方差)—— 写进出处。
            let variance = cprime_adaptive::variance_from_moments(
                &accum.total_lum,
                &accum.total_sq,
                &accum.counts,
            );
            let pixel_denominator = pixel_count.max(1) as f64;
            g7_stats = G7Stats {
                min_samples: accum.counts.iter().copied().min().unwrap_or(0),
                max_samples: accum.counts.iter().copied().max().unwrap_or(0),
                mean_samples: accum.counts.iter().map(|value| *value as f64).sum::<f64>()
                    / pixel_denominator,
                max_variance: variance.iter().copied().fold(0.0_f64, f64::max),
                mean_variance: variance.iter().sum::<f64>() / pixel_denominator,
                adaptive_total,
                adaptive_uniform,
                adaptive_scale,
            };
            frame
        };

        let mut fb = render_accumulated(&shade_params);
        // ★ **自动曝光(两遍法)**:先渲一遍测**画面**的平均亮度 ⇒ 再按目标亮度定曝光 ⇒ 重渲一遍。
        //   —— 为什么不用"环境贴图平均亮度"当代理:那是**入射**亮度,不是**画面**亮度
        //     (线性光照下基色一解码,画面会暗一截 ⇒ 代理会把画面配歪 —— 本轮实测踩到)。
        //   —— 只影响**观感**(RGB)⇒ 深度与掩码在第二遍里一样 ⇒ 反查链不破。
        if auto_exposure_measure {
            // ★ 目标与测量都归一到 **0…1**(目标 0.5 = 显示域平均亮度的一半)。
            // ★ **G5**:HDR 模式量的是"线性值经显示变换之后"的亮度
            //   (与显示路径同口径 ⇒ 曝光决策一致 ⇒ 往返可比)。
            let measured = if hdr_frame {
                meter_luminance_linear(&fb, &shade_params)
            } else {
                meter_luminance(&fb.rgb, &fb.mask)
            };
            if measured > 1.0e-3 {
                let correction = (auto_exposure_target / measured).clamp(0.25, 4.0);
                if (correction - 1.0).abs() > 0.02 {
                    shade_params.exposure *= correction;
                    fb = render_accumulated(&shade_params);
                    eprintln!(
                        "自动曝光(测画面):平均亮度 {measured:.4} ⇒ 曝光 ×{correction:.3}(目标 {auto_exposure_target})"
                    );
                }
            }
        }
        // ★ **G7:降噪** —— 吃**全精度的线性缓冲**(f64)⇒ 联合双边(颜色 + 法线 + 深度)。
        //   ★ **发生在累积之后**(G6.6 的纪律:累积框架本身一个字都不动);
        //     **只改 RGB**:深度/掩码/法线一个字节都不动 ⇒ 反查链不破。
        //   ★ **线性为准**:降噪之后由**线性重编码**出显示字节
        //     (阴影/景深/PT 在这条路上都落在线性域 ⇒ 画面是完整的)。
        if denoise_active {
            // ★ **故障注入**(只给机检的**负向测试**用;不是用户旋钮、不写出处):
            //   `CPRIME_FAULT_DENOISE_NO_GUIDE=1` ⇒ 降噪器**不用法线/深度**
            //   ⇒ 纯颜色双边 ⇒ 跨边界的像素被互相平均 ⇒ 边缘被抹平
            //   ⇒ 用来当"坏样本"(证明边缘/纹理保真判据抓得住)。
            let fault_no_guide = std::env::var("CPRIME_FAULT_DENOISE_NO_GUIDE")
                .map(|value| value.trim() == "1")
                .unwrap_or(false);
            let use_guides = !fault_no_guide;
            let defaults = cprime_denoise::DenoiseParams::default();
            let denoise_params = cprime_denoise::DenoiseParams {
                mode: denoise_mode,
                radius: denoise_radius,
                use_guides,
                // ★ **故障注入**:不用引导 ⇒ 等价于"不懂边缘的朴素双边"
                //   (颜色项也放宽到旧档)⇒ 边缘被抹平 ⇒ 负向测试的"坏样本"。
                sigma_color: if fault_no_guide {
                    denoise_sigma_color.unwrap_or(0.5)
                } else {
                    denoise_sigma_color.unwrap_or(defaults.sigma_color)
                },
                sigma_normal: denoise_sigma_normal.unwrap_or(defaults.sigma_normal),
                sigma_depth: denoise_sigma_depth.unwrap_or(defaults.sigma_depth),
            };
            if let Some(lin) = fb.lin.as_ref() {
                // ★ 深度:帧缓冲里是**定点整数**(相机空间 z × DEPTH_SCALE)⇒ 换算回米。
                let depths: Vec<f64> = fb
                    .depth
                    .iter()
                    .map(|value| {
                        if *value == i64::MAX {
                            cprime_denoise::BACKGROUND_DEPTH
                        } else {
                            *value as f64 / DEPTH_SCALE
                        }
                    })
                    .collect();
                let denoised = cprime_denoise::denoise_linear(
                    lin,
                    &fb.normal,
                    &depths,
                    width,
                    height,
                    &denoise_params,
                    frame_threads,
                );
                if let Some(lin) = fb.lin.as_mut() {
                    *lin = denoised;
                    // ★ **线性 → 显示字节**(同一套显示变换 ⇒ 与着色路径一致)。
                    for pixel in 0..width * height {
                        let bytes = cprime_shade::shade_display_u8_from_exposed(lin[pixel], &shade_params);
                        fb.rgb[pixel * 3] = bytes[0];
                        fb.rgb[pixel * 3 + 1] = bytes[1];
                        fb.rgb[pixel * 3 + 2] = bytes[2];
                    }
                }
            } else {
                eprintln!("注意:降噪需要线性缓冲(线性缓冲不在 ⇒ 本次没降噪)");
            }
        }
        // ★ **SSAO 后处理**:只改 RGB(深度与掩码不动)⇒ 反查链与结论隔离都不破。
        if ssao_samples > 0 {
            // ★ 采样半径 = **世界尺度**(米):这台机器的尺度是分米级 ⇒ 2 cm 合适。
            //   (写错成"像素"或"米"混用 ⇒ 采样点飞到场景外 ⇒ AO 恒为 1 ⇒ 看起来"没生效")
            if hdr_frame {
                apply_ssao_linear(&mut fb, &camera, &frame_basis, ssao_samples, 0.8, 0.02, frame_threads);
            } else {
                apply_ssao(&mut fb, &camera, &frame_basis, ssao_samples, 0.8, 0.02, frame_threads);
            }
        }
        // ★ **单弹射 GI 后处理**:只改 RGB;`--gi-samples` 0 = 关(缺省 ⇒ 不变)。
        if gi_samples > 0 {
            // ★ GI 场景 = **全部装配件**(含装饰件:地面是最大的反弹源)+ 视觉细节;
            //   基色用**件的基色**(与 color_source 无关的"本色"代理)。
            let mut gi_scene = cprime_gi::GiScene::empty();
            for part in &frame_parts_ref {
                let albedo = [
                    (part.color[0] * 255.0).round().clamp(0.0, 255.0) as u8,
                    (part.color[1] * 255.0).round().clamp(0.0, 255.0) as u8,
                    (part.color[2] * 255.0).round().clamp(0.0, 255.0) as u8,
                ];
                // ★ 一个件一个组(含它的视觉细节)⇒ 射线先测包围球,整件跳过。
                gi_scene.begin_group();
                for triangle in part.triangles_with(geometry, cylinder_size) {
                    gi_scene.push(Tri::new(triangle[0], triangle[1], triangle[2]), albedo);
                }
                for detail in details.iter().filter(|detail| detail.host == part.part_id) {
                    for triangle in detail_triangles(detail, part.center) {
                        gi_scene.push(Tri::new(triangle[0], triangle[1], triangle[2]), albedo);
                    }
                }
                gi_scene.end_group();
            }
            // ★ **G1:建 BVH**(SAH 空间加速结构)⇒ 射线查询不再扫全部三角面。
            //   BVH 与线性扫**逐位一致**(对拍机检守着)⇒ 像素不变,只变速度。
            if gi_accel_bvh {
                gi_scene.build_bvh();
            }
            // ★ **G5:同一份 GI 采样,两种合成域**。
            let indirect = gi_indirect_buffer(
                &fb,
                &camera,
                &frame_basis,
                &gi_scene,
                gi_samples,
                shade_params.light_dir,
                shade_params.light_intensity,
                shade_params.ambient,
                jitter_requested && render_mode == "free",
                frame_threads,
                gi_accel_bvh,
            );
            if let Some((indirect, gw, gh)) = indirect {
                if hdr_frame {
                    // ★ **线性域**:反照率代理 = **件反照率(线性)**。
                    let part_albedo_linear: Vec<[f64; 3]> = frame_parts_ref
                        .iter()
                        .map(|part| {
                            [
                                shade_params.color_management.decode(part.color[0].clamp(0.0, 1.0)),
                                shade_params.color_management.decode(part.color[1].clamp(0.0, 1.0)),
                                shade_params.color_management.decode(part.color[2].clamp(0.0, 1.0)),
                            ]
                        })
                        .collect();
                    apply_gi_to_frame_linear(&mut fb, &indirect, gw, gh, &part_albedo_linear);
                } else {
                    apply_gi_to_frame(&mut fb, &indirect, gw, gh, frame_threads);
                }
            }
        }
        // ★ **G6:光晕**(线性域阈值提取 + 多尺度模糊)—— **只改 RGB**。
        //   ★ 放在**所有场景光照之后**(镜头效果 ⇒ 作用在最终画面上)。
        //   ★ 掩码与深度一个字节都不动。
        if bloom_params.is_on() {
            apply_bloom(&mut fb, &bloom_params, &shade_params, hdr_frame, frame_threads);
        }
        // ★ 雕刻轨迹叠加(**只写 RGB**):来源是**真实状态**(头的实际位置 + 实际光功率)
        //   ⇒ 不是凭空画的线;`fb.depth` 与 `fb.mask` **一个字节都不动**(SP-44 的反查不受影响)。
        if carve_trail {
            // 把到当前帧为止的轨迹点补齐(按步序;只在光功率 > 0 的步记点)。
            let upto = frame as usize;
            while trail_cursor <= upto {
                if let Some(snapshot) = snapshots.get(trail_cursor) {
                    if snapshot_beam_power(snapshot) > 0.0 {
                        if let Some(step_parts) = frame_parts.get(trail_cursor) {
                            if let Some(point) = head_trail_point(step_parts) {
                                trail_points.push(point);
                                if trail_points.len() > carve_trail_max {
                                    let excess = trail_points.len() - carve_trail_max;
                                    trail_points.drain(0..excess);
                                }
                            }
                        }
                    }
                }
                trail_cursor += 1;
            }
            if hdr_frame {
                draw_carve_trail_linear(
                    &mut fb,
                    &trail_points,
                    carve_trail_z,
                    &camera,
                    &frame_basis,
                    &shade_params,
                );
            } else {
                draw_carve_trail(&mut fb, &trail_points, carve_trail_z, &camera, &frame_basis);
            }
        }
        // 遮挡报告(进 stderr **和** manifest 的 provenance.parts_not_drawn):
        // 可见像素数为 0 的件 ⇒ 该帧不可观测 ⇒ 按 SP-44 / B-3 必须写进未覆盖槽。
        {
            let mut counts = vec![0usize; parts.len()];
            for value in &fb.mask {
                if *value > 0 {
                    let index = *value as usize - 1;
                    if index < counts.len() {
                        counts[index] += 1;
                    }
                }
            }
            let hidden: Vec<String> = parts
                .iter()
                .enumerate()
                .filter(|(index, _)| counts[*index] == 0)
                .map(|(_, part)| part.part_id.clone())
                .collect();
            if !hidden.is_empty() && hidden != previous_hidden {
                eprintln!(
                    "遮挡(第 {frame} 帧):这些件可见像素为 0 ⇒ 该帧不可观测 ⇒ 应写进未覆盖槽:{}",
                    hidden.join(", ")
                );
            }
            previous_hidden = hidden;
            visible_counts.push(counts);
        }
        // ★ 诊断:把**深度缓冲**导出来(诊断用;不影响产物)——
        //   用来机检"阴影只改颜色":加阴影前后深度与掩码必须逐字节相同。
        if std::env::var("CPREME_DUMP_DEPTH").is_ok() {
            let mut depth_bytes = Vec::with_capacity(fb.depth.len() * 8);
            for value in &fb.depth {
                depth_bytes.extend_from_slice(&value.to_le_bytes());
            }
            let depth_name = format!("raw/frame_{:05}.depth", output_index);
            if let Err(err) = std::fs::write(out_dir.join(&depth_name), &depth_bytes) {
                eprintln!("写不了深度 {depth_name}:{err}");
                return 1;
            }
        }
        // ★ **G6.5:诊断:把**线性缓冲**导出来**(f64 LE · RGB 三通道)——
        //   用来机检"累积的求和顺序":**8bit 帧体是线性值的量化投影** ⇒ 求和顺序变了
        //   (f64 加法不满足结合律)也可能量化回**同样的字节** ⇒ 光看 .rgb **抓不住**顺序回归。
        //   ★ 线性缓冲是**全精度**的 ⇒ 顺序变了这里一定变 ⇒ 判据才有牙齿。
        if std::env::var("CPRIME_DUMP_LINEAR").is_ok() {
            if let Some(lin) = fb.lin.as_ref() {
                let mut linear_bytes = Vec::with_capacity(lin.len() * 3 * 8);
                for value in lin {
                    for channel in 0..3 {
                        linear_bytes.extend_from_slice(&value[channel].to_le_bytes());
                    }
                }
                let linear_name = format!("raw/frame_{:05}.linear", output_index);
                if let Err(err) = std::fs::write(out_dir.join(&linear_name), &linear_bytes) {
                    eprintln!("写不了线性缓冲 {linear_name}:{err}");
                    return 1;
                }
            }
        }
        // ★ **G5:帧体格式** —— `exr` ⇒ 线性 HDR 帧体(half float);缺省仍是 8bit sRGB。
        let rgb_name = match frame_format {
            FrameFormat::Rgb8 => format!("raw/frame_{:05}.rgb", output_index),
            FrameFormat::Exr => format!("raw/frame_{:05}.exr", output_index),
        };
        let mask_name = format!("raw/frame_{:05}.mask", output_index);
        match frame_format {
            FrameFormat::Rgb8 => {
                if let Err(err) = std::fs::write(out_dir.join(&rgb_name), &fb.rgb) {
                    eprintln!("写不了帧体 {rgb_name}:{err}");
                    return 1;
                }
            }
            FrameFormat::Exr => {
                // ★ **线性辐亮度**(带曝光 · 不 encode · 不量化)⇒ half float 写进 EXR。
                let lin = match fb.lin.as_ref() {
                    Some(lin) => lin,
                    None => {
                        eprintln!("HDR 帧体缺线性缓冲(内部错误)");
                        return 1;
                    }
                };
                let flat: Vec<f64> = lin
                    .iter()
                    .flat_map(|value| value.iter().copied())
                    .collect();
                if let Err(err) =
                    cprime_hdr::write_exr_rgb16f(&out_dir.join(&rgb_name), width, height, &flat)
                {
                    eprintln!("写不了 HDR 帧体 {rgb_name}:{err}");
                    return 1;
                }
            }
        }
        let mut mask_bytes = Vec::with_capacity(fb.mask.len() * 2);
        for value in &fb.mask {
            mask_bytes.extend_from_slice(&value.to_le_bytes());
        }
        if let Err(err) = std::fs::write(out_dir.join(&mask_name), &mask_bytes) {
            eprintln!("写不了掩码 {mask_name}:{err}");
            return 1;
        }
        // ★ 动态模式:步标识与时间戳**取自那一步的快照**(SP-53:与该步的状态记录对齐);
        //   静态模式:用命令行的 `--step` / `--timestamp`。
        // (帧的步号/时间戳已在循环开头算好 —— 脏污场要用它。)
        // ★ **G7:AOV 输出** —— **新增输出**:不改画面、不动掩码。
        //   每个通道一个文件;**格式与值域写进帧清单**(下游不许猜)。
        let mut aov_entries: Vec<Json> = Vec::new();
        for channel in &aov_channels {
            let (suffix, format, space, unit, scale, note, bytes_per_pixel) = match channel {
                AovChannel::Normal => (
                    "aov_normal",
                    "f64le_rgb",
                    "world",
                    "",
                    0.0,
                    "世界坐标单位法线(x,y,z);背景 = [0,0,0]",
                    24,
                ),
                AovChannel::Depth => (
                    "aov_depth",
                    "i64le_scalar",
                    "camera",
                    "meter",
                    DEPTH_SCALE,
                    "相机空间 z(米)× 1e6 的**定点整数**;背景 = 9223372036854775807(i64::MAX)",
                    8,
                ),
                AovChannel::Albedo => (
                    "aov_albedo",
                    "f64le_rgb",
                    "linear-srgb",
                    "",
                    0.0,
                    "逐像素**基色**(线性域 · 不含曝光);背景 = [0,0,0]",
                    24,
                ),
            };
            let file_name = format!("raw/frame_{:05}.{suffix}", output_index);
            let mut bytes: Vec<u8> = Vec::with_capacity(width * height * bytes_per_pixel);
            match channel {
                AovChannel::Normal => {
                    for value in &fb.normal {
                        for channel_value in value {
                            bytes.extend_from_slice(&channel_value.to_le_bytes());
                        }
                    }
                }
                AovChannel::Depth => {
                    for value in &fb.depth {
                        bytes.extend_from_slice(&value.to_le_bytes());
                    }
                }
                AovChannel::Albedo => {
                    for value in fb.albedo.as_ref().map(|list| list.as_slice()).unwrap_or(&[]) {
                        for channel_value in value {
                            bytes.extend_from_slice(&channel_value.to_le_bytes());
                        }
                    }
                    // ★ 没开基色缓冲(理论上不会:要写 albedo 就一定会分配)⇒ 补零。
                    let expected = width * height * 24;
                    if bytes.len() < expected {
                        bytes.resize(expected, 0);
                    }
                }
            }
            if let Err(err) = std::fs::write(out_dir.join(&file_name), &bytes) {
                eprintln!("写不了 AOV {file_name}:{err}");
                return 1;
            }
            let mut entry = jobj! {
                "channel" => Json::from_str(channel.as_str()),
                "file" => Json::from_str(&file_name),
                "format" => Json::from_str(format),
                "bytes_per_pixel" => Json::from_i64(bytes_per_pixel as i64),
                "space" => Json::from_str(space),
                "value_range" => Json::from_str(note),
            };
            if !unit.is_empty() {
                entry.set("unit", Json::from_str(unit));
            }
            if scale > 0.0 {
                entry.set("scale", Json::from_f64(scale));
            }
            aov_entries.push(entry);
        }
        frame_metas.push(FrameMeta {
            frame_id: output_index as i64,
            step: frame_step,
            timestamp: frame_timestamp,
            width,
            height,
            rgb_file: rgb_name,
            mask_file: mask_name,
            aov: aov_entries,
        });
    }

    // ---- 出处(现在写:parts_not_drawn 依赖可见像素统计)----
    let mut roles: Vec<String> = parts.iter().map(|part| part.role.clone()).collect();
    roles.sort();
    roles.dedup();
    let applied_count = applied_overrides
        .iter()
        .filter(|item| item.status == "已应用")
        .count();
    // ★ 声明-消费对账:渲染器**实际读到**的声明(沉默禁令的另一面)。
    let declarations_consumed: Vec<String> = vec![
        format!("空间定义:{} 个成员", members.len()),
        format!(
            "几何属性:{} 个成员的 geom_shape / geom_size_x / geom_size_y / geom_size_z",
            members.len()
        ),
        format!(
            "相机内参(成员 {}):resolution_x_px={} / resolution_y_px={} / pixel_size_um={} / lens_focal_len={}",
            camera.member_id,
            camera.resolution_x_px,
            camera.resolution_y_px,
            camera.pixel_size_m * 1.0e6,
            camera.focal_len_m
        ),
        format!(
            "视觉映射表:{} 条装配件条目;角色 {}",
            entries.len(),
            roles.join("/")
        ),
        format!("装配件级覆盖:{} 项", notes.len()),
        format!("属性覆盖:{} 项已应用(逐项见 overrides)", applied_count),
        format!("未画(own_part=false 而跳过):{} 件", skipped.len()),
        format!("外部参数:相机外参(eye/target/up)由命令行或确定性自动取景给定"),
    ];
    // ★ 基准帧可见像素为 0 的件 ⇒ 该帧不可观测 ⇒ 必须进未覆盖槽(SP-44 / B-3)。
    let parts_not_drawn: Vec<Json> = parts
        .iter()
        .enumerate()
        .filter(|(index, _)| {
            visible_counts
                .first()
                .and_then(|counts| counts.get(*index).copied())
                .unwrap_or(0)
                == 0
        })
        .map(|(_, part)| Json::from_str(&part.part_id))
        .collect();
    let resolution_note = match (resolution, resolution_alternate) {
        (None, None) => format!(
            "无(用 camera 成员的 resolution_x_px/resolution_y_px = {}x{})",
            camera.resolution_x_px, camera.resolution_y_px
        ),
        (Some(base), None) => format!(
            "基准 {}x{} ⇒ 覆盖 camera 成员的 resolution_x_px/y_px(只改观测,不改物理结论)",
            base.0, base.1
        ),
        (None, Some(alternate)) => format!(
            "交替档 {}x{} ⇒ 覆盖 camera 成员的 resolution_x_px/y_px(只改观测,不改物理结论)",
            alternate.0, alternate.1
        ),
        (Some(base), Some(alternate)) => format!(
            "基准 {}x{} · 交替 {}x{} ⇒ 覆盖 camera 成员的 resolution_x_px/y_px(只改观测,不改物理结论)",
            base.0, base.1, alternate.0, alternate.1
        ),
    };
    // ★ N = 1 时文本与从前**逐字节相同**(口径 A)。
    let state_source = match state_steps {
        None if !pose_frames.is_empty() => format!(
            "帧交接面(FHC-1)· {} 帧 · 渲染器**不跑内核**(位姿/相机全部来自交接面)",
            pose_frames.len()
        ),
        Some(steps) => {
            if state_every == 1 {
                format!(
                    "内核快照(snapshots 探针)· 跑 {steps} 步 · 每步一帧 · 帧的 step/time 取自该步快照"
                )
            } else {
                format!(
                    "内核快照(snapshots 探针)· 跑 {steps} 步 · 每 {state_every} 步一帧 · 帧的 step/time 取自该步快照"
                )
            }
        }
        None => "无(静态模式:几何不随状态变化)".to_string(),
    };
    // 目标处 1 像素代表多少米(SP-54b):dist × pixel_size / focal_len。
    let eye_target_dist = norm(sub(extrinsic.eye, extrinsic.target));
    let pixel_scale_m = eye_target_dist * camera.pixel_size_m / camera.focal_len_m;
    // ★ 光源的出处只在**真的投影了**时写 ⇒ 缺省(阴影 off)产物逐字节不变(口径 A)。
    let lights_used = shadow_enabled && key_light.is_some();
    let mut provenance = jobj! {
        "space_id" => Json::from_str(&space_identifier),
        "definition_hash" => Json::from_str(&format!("fnv1a64:{}", hex64(fnv1a64(&space_bytes)))),
        "variant" => Json::from_str(&variant_id),
        "overrides" => Json::arr(overrides_json),
        "parallelism_cost" => Json::from_str(if render_mode == "statistical" {
            PARALLELISM_COST_STATISTICAL
        } else {
            PARALLELISM_COST
        }),
        "occlusion" => Json::from_str(OCCLUSION_NOTE),
        // ↓ 新增(声明-消费对账 · 沉默禁令延伸到视觉层)
        "mask_index_convention" => Json::from_str(MASK_INDEX_CONVENTION),
        // ↓ 新增(SP-53):没声明动力学的件(按静态几何画 ⇒ 该帧未反映状态变化 ⇒ 进未覆盖槽)
        "parts_without_dynamics" => Json::arr(
            parts_without_dynamics
                .iter()
                .map(|part_id| Json::from_str(part_id))
                .collect(),
        ),
        // ↓ 新增(SP-53):帧的几何是不是由状态驱动
        "state_source" => Json::from_str(&state_source),
        // ↓ 新增(SP-54b):**目标处 1 像素代表多少米**(观测灵敏度的尺度)
        //   算式:1 像素 ≈ dist(eye,target) × (W/2 × pixel_size) / focal_len ÷ (W/2)
        //        = dist × pixel_size / focal_len
        //   **always 写**:它不是旋钮,是这次观测的固有属性(帧的出处必须带它)。
        "pixel_scale_m" => Json::from_f64(pixel_scale_m),
        // ↓ 新增:显式覆盖了分辨率时的记一笔(只改观测,不改定义 ⇒ SP-46)
        "resolution_override" => Json::from_str(&resolution_note),
        "parts_not_drawn" => Json::arr(parts_not_drawn),
        "declarations_consumed" => Json::arr({
            let mut items: Vec<Json> = declarations_consumed
                .iter()
                .map(|text| Json::from_str(text))
                .collect();
            // ★ 光源读了什么也进对账(SP-56):光源是**视觉层的观测声明**,
            //   **不被任何物理函数读到** ⇒ 换光源不改判定结论。
            //   只在**真的投影了**时写 ⇒ 缺省时产物逐字节不变。
            if lights_used {
                items.push(Json::from_str(&format!(
                    "光源(视觉映射表 lights 段):{} 盏;投影的:{}",
                    lights.len(),
                    1
                )));
            }
            // ★ 材质绑定读了什么也进对账(SP-55):材质参数**不被任何物理函数读到**。
            if texturing.is_active() {
                items.push(Json::from_str(&format!(
                    "材质绑定(视觉映射表 materials 段):{} 条;上了纹理的件:{}",
                    material_bindings.len(),
                    texturing.applied.join("/")
                )));
            }
            items
        }),
    };

    // ★ 视觉细节层的出处(口径 A:没配 details ⇒ 一个字都不加)。
    if !details.is_empty() {
        provenance.set(
            "details",
            Json::from_str(&format!(
                "{} 条(视觉细节层 · 只影响观测 · 像素归属宿主件)",
                details.len()
            )),
        );
    }
    // ★ 三个新旋钮的出处(口径 A:非缺省才写 ⇒ 缺省跑 manifest 逐字节不变)。
    // ★ 几何旋钮的出处:**总是写**(它们是"这一帧是怎么造出来的"的**常驻事实**,
    //   不是"这次改了什么");字节的缺省不变由旋钮的缺省值保证,与出处无关。
    provenance.set("geometry", Json::from_str(geometry.as_str()));
    if let Some(path) = &env_asset_path {
        provenance.set("env_asset", Json::from_str(&path.display().to_string()));
    }
    if !geometry_assets_used.is_empty() {
        provenance.set(
            "geometry_assets",
            Json::arr(
                geometry_assets_used
                    .iter()
                    .map(|id| Json::from_str(id))
                    .collect(),
            ),
        );
    }
    provenance.set("cylinder_size", Json::from_str(cylinder_size.as_str()));
    // ★ 圆柱尺寸约定:**真源没写明** `geom_size_x` 是直径还是半径 ⇒ 声明在案。
    provenance.set(
        "cylinder_size_convention",
        Json::from_str(&format!(
            "成员级圆柱的 geom_size_x 解释为**{}**(真源未声明 ⇒ 观测侧约定;换约定会改画面)",
            cylinder_size.as_str()
        )),
    );
    if state_every != 1 {
        provenance.set("state_every", Json::from_i64(state_every));
    }
    if orbit_active {
        provenance.set(
            "camera_orbit",
            jobj! {
                "deg" => Json::from_f64(orbit_deg),
                "radius" => Json::from_f64(orbit_radius.unwrap_or(orbit_base_radius)),
            },
        );
    }
    if carve_trail {
        provenance.set(
            "carve_trail",
            jobj! {
                "note" => Json::from_str(
                    "carve_trail:来自真实状态(头位置 + beam_power)的观测侧叠加,只改 RGB",
                ),
                "max_points" => Json::from_i64(carve_trail_max as i64),
                "points" => Json::from_i64(trail_points.len() as i64),
                "plane_z_m" => Json::from_f64(carve_trail_z),
            },
        );
    }
    // ★ 旋钮组合进出处(SP-54:哪个旋钮、什么参数 ⇒ 可查)。
    //   **口径 A**:只在组合**不是缺省**时写这五个字段 ⇒ 不带旋钮参数跑 ⇒
    //   产物(帧体 + manifest)**逐字节不变**。
    let default_light = cprime_shade::normalize([0.4, -0.6, 0.7]);
    let used_light = cprime_shade::normalize(shade_params.light_dir);
    let knobs_are_default = shade_params.shading == Shading::Flat
        && shade_params.ssaa == 1
        && shade_params.mask_rule == MaskRule::NearestDepth
        && (shade_params.ambient - 0.25).abs() < 1e-12
        && (used_light[0] - default_light[0]).abs() < 1e-12
        && (used_light[1] - default_light[1]).abs() < 1e-12
        && (used_light[2] - default_light[2]).abs() < 1e-12;
    // ★ **G3:贴图过滤进出处**(口径 A):只在**不是缺省**(`aniso`)时写
    //   ⇒ 缺省跑 ⇒ 产物逐字节不变;`--aniso-taps` 单独给(没开 aniso)⇒ 被忽略 ⇒ 也不写。
    if tex_filter_aniso {
        provenance.set(
            "texture_filter",
            Json::from_str(&format!(
                "各向异性过滤(--tex-filter aniso · 沿长轴最多 {aniso_taps} 抽;足迹由**解析 UV 导数**给出 ⇒ 线程数不改结果)"
            )),
        );
    }
    // ★ 纹理旋钮进出处(SP-55):只在**真的上了纹理**时写 ⇒ 缺省时产物逐字节不变。
    if texturing.is_active() {
        provenance.set(
            "texturing",
            Json::from_str(&format!(
                "{} · uv 缩放 {} · 绑定 {} 件(材质绑定在视觉映射表 · 只影响观测)",
                texturing.kind,
                texturing.scale,
                texturing.applied.len()
            )),
        );
        provenance.set("texture_scale", Json::from_f64(texturing.scale));
        provenance.set(
            "materials_applied",
            Json::arr(
                texturing
                    .applied
                    .iter()
                    .map(|part_id| Json::from_str(part_id))
                    .collect(),
            ),
        );
    }
    // ★ 光源进出处(SP-56:换光源 ⇒ 参数可查;判定结论逐字段相同)。
    //   **只增字段**;别人的字段一个都不动。
    // ★ 只在**真的投影了**时写 ⇒ 缺省(阴影 off)产物逐字节不变(口径 A)。
    if lights_used {
        let mut items: Vec<Json> = Vec::new();
        for light in &lights {
            let is_key = key_light
                .as_ref()
                .map(|key| key.id == light.id)
                .unwrap_or(false);
            let applied = is_key && shadow_enabled;
            let mut item = jobj! {
                "id" => Json::from_str(&light.id),
                "kind" => Json::from_str("directional"),
                "direction" => json_vec3(cprime_light::normalize(light.direction)),
                "intensity" => Json::from_f64(light.intensity),
                "color" => json_vec3(light.color),
                "shadow_declared" => Json::Bool(light.shadow),
                "shadow_applied" => Json::Bool(applied),
                "shadow_map_resolution" => Json::from_i64(light.resolution as i64),
                "depth_bias_m" => Json::from_f64(light.depth_bias),
                "ortho_scale_m" => Json::from_f64(light.ortho_scale),
                // ★ G8.5 定档 · G8.6 改缺省:光深度图的重心坐标口径(缺省 `fixed` = 正确的;
                //   `legacy` = 权重轮转 ⇒ 只用来复现旧字节)。
                //   ★ **报的是**真正用的那一份**(key light 的副本才带 CLI 的口径)——
                //   否则出处会写"legacy"而实际渲染用的是"fixed"⇒ 声明-消费不对账。
                "shadow_weights" => Json::from_str(
                    if is_key {
                        key_light.as_ref().map(|key| key.weights.as_str()).unwrap_or(light.weights.as_str())
                    } else {
                        light.weights.as_str()
                    },
                ),
            };
            if is_key && !applied {
                item.set(
                    "note",
                    Json::from_str(
                        "声明了但本帧没投影(`--shadow` 缺省 off)⇒ 影子没画(不是被遮住)",
                    ),
                );
            } else if !is_key {
                item.set(
                    "note",
                    Json::from_str("本轮只接了 key 灯(漫反射仍是单光源)⇒ 这盏灯没参与渲染"),
                );
            }
            items.push(item);
        }
        provenance.set("lights", Json::arr(items));
    }
    if lights_used {
        provenance.set(
            "render_shadow",
            Json::from_str(
                "本帧含渲染阴影(光视角深度图)· 阴影只改亮度,不改深度与掩码 ⇒ 画面上的暗不是「那个件被遮住了」",
            ),
        );
        provenance.set("shadow_enabled", Json::Bool(true));
    }
    // ★ **面积光**的出处(口径 A:缺省点光 ⇒ 一个字都不写 ⇒ 产物逐字节不变)。
    if lights_used && shadow_enabled {
        if let Some(light) = &key_light {
            if light.area_angle_deg > 0.0 {
                provenance.set(
                    "key_light_area",
                    jobj! {
                        "angle_deg" => Json::from_f64(light.area_angle_deg),
                        "samples" => Json::from_i64(light.area_samples as i64),
                        "note" => Json::from_str(
                            "面积光:每个方向一份光深度图,可见性取平均 ⇒ 半影(遮挡体越远越软)",
                        ),
                    },
                );
            }
        }
    }
    // ★ **单弹射 GI** 的出处(口径 A:缺省关 ⇒ 一个字都不写 ⇒ 产物逐字节不变)。
    if gi_samples > 0 {
        provenance.set(
            "gi",
            Json::from_str(&format!(
                "单弹射({gi_samples} 采样 · Halton 余弦加权 · 命中点直接光用无阴影 Lambert 代理 ⇒ 间接光不含投影)",
            )),
        );
    }
    // ★ **G2:多弹射路径追踪**的出处(缺省 0 ⇒ **一个字都不写** ⇒ 产物逐字节不变)。
    if pt_samples > 0 {
        let emitter_count = pt_emitter_count;
        provenance.set(
            "path_tracing",
            Json::from_str(&format!(
                "多弹射路径追踪({pt_samples} 采样 · {pt_bounces} 跳 · 俄罗斯轮盘 · 面积光显式采样 + BRDF 采样的 MIS 加权 · 命中点直接光带阴影 ⇒ 间接光含投影 · 发光体 {emitter_count} 个 · 增量在显示域相加)",
            )),
        );
    }
    // ★ **G4:体积吸收**的出处(口径 A:缺省全 0 ⇒ **一个字都不写** ⇒ 产物逐字节不变)。
    if shade_params.volume_absorption != [0.0, 0.0, 0.0] {
        provenance.set(
            "volume_absorption",
            Json::from_str(&format!(
                "均质介质的体积吸收(σ_a = {:.4},{:.4},{:.4} 每米 · Beer 定律 exp(−σ_a·d) · 只覆盖均质介质)",
                shade_params.volume_absorption[0],
                shade_params.volume_absorption[1],
                shade_params.volume_absorption[2]
            )),
        );
    }
    // ★ **G4:PT 的镜面弹射**的出处(口径 A:缺省 off ⇒ 不写)。
    if pt_specular {
        provenance.set(
            "pt_specular",
            Json::from_str(
                "路径追踪的 GGX 镜面弹射(VNDF 采样 · 混合 pdf · lobe-aware MIS;推导见 path-tracing-mis.md §5.5)",
            ),
        );
    }
    // ★ **G1:GI 加速结构**的出处(口径 A:缺省 `bvh` ⇒ 不写;显式 `linear` ⇒ 写明走的是基准路径)。
    if !gi_accel_bvh {
        provenance.set(
            "gi_accel",
            Json::from_str(
                "GI 射线查询走**线性扫**(基准路径);与 BVH 路径**逐位一致**(对拍机检守着)⇒ 只影响速度,不影响像素",
            ),
        );
    }
    // ★ **G1:帧内并行**的出处(口径 A:只有真的开了并行才写 ⇒ 缺省一个字都不写)。
    if frame_threads > 1 {
        provenance.set(
            "parallel",
            Json::from_str(&format!(
                "帧内并行 {frame_threads} 线程(按行带分片:光栅化/阴影/SSAO/GI;分片不参与归约 ⇒ 线程数不改结果){}",
                // ★ **G6.6**:说清楚是哪个旋钮开的(statistical = `--threads` · free = `--frame-threads`)。
                if render_mode == "free" {
                    "(free 模式 · `--frame-threads`)"
                } else {
                    "(statistical 模式 · `--threads`)"
                }
            )),
        );
    }
    // ★ **确定性抖动**的出处(口径 A:缺省 off ⇒ 一个字都不写 ⇒ 产物逐字节不变)。
    //   ★ 请求了但模式是 deterministic ⇒ **被忽略**(抖动只进 free)⇒ 也不写出处
    //     (产物与不开逐字节相同 ⇒ 声明了反而撒谎)。
    if jitter_requested && render_mode == "free" {
        provenance.set(
            "jitter",
            Json::from_str(
                "确定性抖动(free 模式):PCF tap 表与 GI Halton 序列按像素哈希旋转 ⇒ 固定图案变噪点(固定序列 ⇒ 仍可复现)",
            ),
        );
    }
    // ★ **离线累积**的出处(口径 A:缺省 1 ⇒ 一个字都不写 ⇒ 产物逐字节不变)。
    if accumulate > 1 && jitter_requested && render_mode == "free" {
        provenance.set(
            "accumulate",
            Json::from_str(&format!(
                "离线累积 {accumulate} 遍(抖动逐遍换段取平均 ⇒ 样本数 ×{accumulate} · 方差 ↓√{accumulate};深度/掩码与采样无关 ⇒ 反查链不破)",
            )),
        );
    }
    // ★ **G6.5:累积遍的并行**的出处(口径 A:只有真的开了并行才写 ⇒ 证据轨一个字都不写)。
    //   ★ 如实写明"**求和顺序按遍号定序**"—— 这是本轮的核心口径(顺序变了结果就变)。
    if accumulate_threads > 1 && accumulate > 1 && jitter_requested && render_mode == "free" {
        provenance.set(
            "accumulate_parallel",
            Json::from_str(&format!(
                "离线累积的遍**并行**({accumulate_threads} 线程):各遍彼此独立 ⇒ 各渲各的帧;★ 求和顺序**按遍号定序**(f64 加法不满足结合律 ⇒ 顺序必须钉死)⇒ 结果与线程数无关、与串行逐字节相同",
            )),
        );
    }
    // ★ **LOD 选档**的出处(**常驻事实**,声明选档约定;off ⇒ 一个字不写 ⇒ 逐字节不变)。
    if lod_auto
        && parts
            .iter()
            .any(|p| p.mesh_lods.as_ref().map_or(false, |l| !l.is_empty()))
    {
        provenance.set(
            "lod",
            Json::from_str(
                "按屏幕覆盖选档(覆盖 ≥48 px ⇒ 主网格;48–12 ⇒ lods[0];<12 ⇒ 最粗;档数不足取最粗)—— 只依赖几何与相机 ⇒ 确定性;换档边界处掩码允许像素级差(诚实记录)",
            ),
        );
    }
    // ★ **细分**的出处(口径 A:缺省 1 ⇒ 一个字不写 ⇒ 产物逐字节不变)。
    if tessellate_factor > 1 {
        provenance.set(
            "tessellate",
            Json::from_str(&format!(
                "细分 ×{tessellate_factor}(位置不动 ⇒ 剪影/掩码逐字节不变;焊接顶点面积加权平均法线插值到子面 ⇒ 棱边受光变圆润;已带顶点法线的件跳过)",
            )),
        );
    }
    // ★ **G6:相机与镜头效果**的出处(口径 A:缺省全关 ⇒ 一个字都不写 ⇒ 证据轨清单逐字节不变)。
    if dof_enabled {
        let aperture = dof_aperture.unwrap_or(camera.focal_len_m / (2.0 * dof_fnumber));
        let focus = dof_focus.unwrap_or_else(|| {
            let delta = [
                extrinsic.eye[0] - extrinsic.target[0],
                extrinsic.eye[1] - extrinsic.target[1],
                extrinsic.eye[2] - extrinsic.target[2],
            ];
            norm(delta)
        });
        provenance.set(
            "dof",
            Json::from_str(&format!(
                "景深(薄透镜):光圈半径 {aperture:.5} m(等效 f/{:.2})· 对焦距离 {focus:.3} m · 光圈形状 {} · 每像素 {} 个光圈采样 · 弥散圆 c = A·f·|F−z|/(z·(F−f)) · 对焦面(弥散圆 < 0.5 px)逐字节不变 · 累积每遍换采样子集",
                camera.focal_len_m / (2.0 * aperture).max(1.0e-9),
                if dof_blades >= 3 {
                    format!("正 {} 边形", dof_blades)
                } else {
                    "圆".to_string()
                },
                dof_samples
            )),
        );
    }
    if bloom_enabled {
        provenance.set(
            "bloom",
            Json::from_str(&format!(
                "光晕(遮蔽眩光):线性域阈值 {bloom_threshold} · 强度 {bloom_intensity} · {bloom_levels} 级多尺度模糊(每级高斯半径 {bloom_radius} px,权重 1/L ⇒ 直流增益 1 ⇒ 不造能量)· 阈值以上才发光 ⇒ 只有高光产生眩光",
            )),
        );
    }
    if motion_blur_enabled {
        provenance.set(
            "motion_blur",
            Json::from_str(&format!(
                "运动模糊:两个状态之间按时间抖动(分层 + 确定性抖动序列)取 {motion_blur_samples} 个子帧的平均 · 快门占比 {motion_blur_shutter} · 最后一层固定取基准状态 ⇒ 掩码/深度与基准逐字节相同 · 件心与相机外参线性插值",
            )),
        );
    }
    // ★ **预设档**的出处(常驻事实:这一帧走的哪条轨;legacy 缺省 ⇒ 不写)。
    if preset_cinematic {
        provenance.set(
            "preset",
            Json::from_str(
                "cinematic(展示轨:quality 全量 + 能量拆分 + LOD + 平滑法线 + 软阴影 + GI + 抖动累积 8 + 景深/光晕/运动模糊 + ACEScg RRT+ODT 色调映射(aces-og);free 模式;位移不进预设 ⇒ 掩码口径与证据轨一致)",
            ),
        );
    } else if preset_quality {
        provenance.set("preset", Json::from_str("quality(证据轨)"));
    }
    // ★ **G5:帧体格式**的出处(口径 A:缺省 `rgb8` ⇒ 一个字不写 ⇒ 证据轨清单逐字节不变)。
    if frame_format != FrameFormat::Rgb8 {
        provenance.set(
            "frame_format",
            Json::from_str("exr(线性 HDR 帧体:half float RGB · 不做 sRGB 编码 · 只存线性 + 曝光)"),
        );
    }
    // ★ **G5:色调映射**的出处。
    //   ★ **只写新管线**(`aces-og`)—— 旧的 `none` / `aces` 是**既有语义**
    //   (能力声明表里已经列着)⇒ 证据轨的清单**逐字节不变**。
    if tone_map == cprime_shade::ToneMap::AcesOg {
        provenance.set(
            "tone_map",
            Json::from_str(&format!(
                "{}({})",
                tone_map.as_str(),
                match tone_map {
                    cprime_shade::ToneMap::Aces => "旧的 Narkowicz 拟合 · 白点归一化(证据轨缺省语义)",
                    cprime_shade::ToneMap::AcesOg => "ACEScg RRT+ODT 拟合(学院 ACEScg 矩阵 + 公开拟合多项式)",
                    cprime_shade::ToneMap::None => "不做色调映射",
                }
            )),
        );
    }
    // ★ **位移**的出处(口径 A:缺省 0 ⇒ 一个字不写;**这一档允许掩码变化** ⇒ 双写原因)。
    if displace_amount > 0.0 {
        // ★ **逐件如实写高度源**(G3):有 **height 通道**的贴图 ⇒ 真高度;
        //   没有的 ⇒ **亮度代理**(老贴图)⇒ 两类件分开列(不许含糊)。
        let mut with_height: Vec<String> = Vec::new();
        let mut with_proxy: Vec<String> = Vec::new();
        for part in parts.iter() {
            let texture = detail_textures.get(&part.part_id);
            match texture {
                Some(texture) if texture.has_height() => with_height.push(part.part_id.clone()),
                Some(_) => with_proxy.push(part.part_id.clone()),
                None => {}
            }
        }
        let source = format!(
            "height 通道 = [{}];亮度代理(没有 height 通道的贴图) = [{}]",
            with_height.join(", "),
            with_proxy.join(", ")
        );
        provenance.set(
            "displacement",
            Json::from_str(&format!(
                "位移 {displace_amount:.4} m(高度源: {source};顶点沿平滑法线偏移,法线重算)—— **本档允许掩码变化**(位移幅值超过像素投影尺寸的件剪影会变;判定链不经过掩码形状 ⇒ 判定结论不受影响)",
            )),
        );
    }
    // ★ **平滑法线**的出处(口径 A:缺省 1 ⇒ 一个字不写 ⇒ 产物逐字节不变)。
    if tessellate_factor > 1 {
        provenance.set(
            "smooth_normals",
            Json::from_str(
                "平滑法线生成(给没有真法线的件:焊接顶点面积加权平均 ⇒ 逐像素插值 ⇒ 棱边受光变圆润;三角面零改动 ⇒ 深度/掩码逐字节不变)",
            ),
        );
    }
    if !knobs_are_default {
        provenance.set("shading", Json::from_str(shade_params.shading.as_str()));
        provenance.set("ambient", Json::from_f64(shade_params.ambient));
        provenance.set("light_dir", json_vec3(used_light));
        provenance.set("ssaa", Json::from_i64(shade_params.ssaa as i64));
        provenance.set("mask_rule", Json::from_str(shade_params.mask_rule.as_str()));
    // ★ **G7:降噪 / 自适应采样 / AOV 的出处** —— 缺省全关 ⇒ **一个字都不写**
    //   (⇒ 证据轨的清单**逐字节不变**)。
    if denoise_active || adaptive_samples > 0 || !aov_channels.is_empty() {
        let mut g7 = Json::obj();
        g7.set("denoise", Json::from_str(denoise_mode.name()));
        if denoise_active {
            g7.set("denoise_radius_px", Json::from_i64(denoise_radius as i64));
            g7.set(
                "denoise_note",
                Json::from_str(
                    "联合双边滤波(颜色 + 法线 + 深度)· 吃**曝光后的线性辐亮度**(f64)·                      只改 RGB(深度/掩码不动)· 滤波在**累积之后**·                      线性为准(阴影/景深/PT 落在线性域 ⇒ 画面由线性重编码出显示字节)",
                ),
            );
        }
        if adaptive_samples > 0 {
            g7.set("adaptive", Json::from_str("on(按逐像素方差分配样本预算)"));
            g7.set(
                "adaptive_max_samples",
                Json::from_i64(adaptive_samples as i64),
            );
            g7.set("adaptive_min_samples", Json::from_i64(adaptive_min as i64));
            g7.set("adaptive_probe_passes", Json::from_i64(adaptive_probe as i64));
            g7.set(
                "adaptive_total_samples",
                Json::from_i64(g7_stats.adaptive_total as i64),
            );
            g7.set(
                "adaptive_uniform_total_samples",
                Json::from_i64(g7_stats.adaptive_uniform as i64),
            );
            g7.set(
                "adaptive_variance_scale",
                Json::from_f64(g7_stats.adaptive_scale),
            );
        }
        if !aov_channels.is_empty() {
            let names: Vec<String> = aov_channels
                .iter()
                .map(|channel| channel.as_str().to_string())
                .collect();
            g7.set("aov", Json::from_str(&names.join(",")));
        }
        // ★ **逐像素统计量**(样本数 + 方差)—— 让"采了多少样本"可查。
        g7.set(
            "samples_per_pixel",
            jobj! {
                "min" => Json::from_i64(g7_stats.min_samples as i64),
                "max" => Json::from_i64(g7_stats.max_samples as i64),
                "mean" => Json::from_f64(g7_stats.mean_samples),
            },
        );
        g7.set(
            "pixel_variance",
            jobj! {
                "max" => Json::from_f64(g7_stats.max_variance),
                "mean" => Json::from_f64(g7_stats.mean_variance),
            },
        );
        provenance.set("g7", g7);
    }
    // ★ BRDF 能量拆分的出处(口径 A:缺省 legacy ⇒ 一个字都不写 ⇒ 产物逐字节不变)。
    if shade_params.brdf_energy != cprime_shade::BrdfEnergy::Legacy {
        provenance.set(
            "brdf_energy",
            Json::from_str(&format!(
                "{}(漫反射按 (1−E_o)(1−E_i) 缩 + 镜面一阶多重散射补偿;E 来自 VNDF 拟随机 MC 表)",
                shade_params.brdf_energy.as_str()
            )),
        );
    }
    }

    // ---- manifest ----
    let manifest = build_manifest(
        &camera,
        &extrinsic,
        &parts,
        &frame_metas,
        &visible_counts,
        &dynamics,
        provenance,
        &assets_used,
        &render_mode,
        // ★ **G5**:帧体格式 + 曝光(进帧表)。
        frame_format,
        shade_params.exposure,
    );
    let manifest_path = out_dir.join("manifest.json");
    if let Err(err) = std::fs::write(&manifest_path, json::to_string_pretty(&manifest)) {
        eprintln!("写不了 manifest {}:{err}", manifest_path.display());
        return 1;
    }

    eprintln!(
        "渲完:{} 帧 · 基准 {}x{} · 交替 {}x{} · {} 个装配件 · 外参 eye={:?} target={:?} up={:?}",
        frame_count,
        base_resolution.0,
        base_resolution.1,
        alternate_resolution.0,
        alternate_resolution.1,
        parts.len(),
        extrinsic.eye,
        extrinsic.target,
        extrinsic.up
    );
    eprintln!("产物:{}(manifest.json + raw/frame_*.rgb + raw/frame_*.mask)", out_dir.display());
    0
}

#[cfg(test)]
mod tests {
    use super::*;

    /// 造一个测试用的件。
    fn part(shape: &str, size: [f64; 3]) -> Part {
        Part {
            hidden: false,
            mesh: None,
            mesh_normals: None,
            mesh_vertex_normals: None,
            mesh_uvs: None,
            mesh_lods: None,
            part_id: "p".to_string(),
            member_id: "m".to_string(),
            role: "structure".to_string(),
            size,
            center: [0.0, 0.0, 0.0],
            center_offset: [0.0, 0.0, 0.0],
            color: [0.5, 0.5, 0.5],
            shape: shape.to_string(),
            shape_note: None,
        }
    }

    /// 盒近似 = 12 个三角面(旧行为,逐字节可复现的地基)。
    #[test]
    fn box_geometry_is_twelve_triangles() {
        let p = part("box", [0.1, 0.2, 0.3]);
        assert_eq!(p.triangles().len(), 12);
        assert_eq!(p.triangles_with(Geometry::Box, CylinderSize::Diameter).len(), 12);
    }

    /// 棱柱模式的圆柱**不再是盒子**(面数变多)。
    #[test]
    fn prism_cylinder_is_not_a_box() {
        let p = part("cylinder", [0.15, 0.15, 0.03]);
        let box_tris = p.triangles_with(Geometry::Box, CylinderSize::Diameter);
        let prism_tris = p.triangles_with(Geometry::Prism, CylinderSize::Diameter);
        assert_eq!(box_tris.len(), 12);
        assert!(prism_tris.len() > box_tris.len(), "棱柱应当比盒子面多");
    }

    /// 直径约定 vs 半径约定 ⇒ 半径不同 ⇒ 画面不同(所以约定必须显式给、必须写进出处)。
    #[test]
    fn cylinder_size_convention_changes_the_shape() {
        let p = part("cylinder", [0.15, 0.15, 0.03]);
        let by_diameter = p.triangles_with(Geometry::Prism, CylinderSize::Diameter);
        let by_radius = p.triangles_with(Geometry::Prism, CylinderSize::Radius);
        assert_ne!(by_diameter, by_radius, "两种约定必须给出不同的几何");
    }

    /// 球也走棱柱路径(不是退化成一个盒子)。
    #[test]
    fn prism_sphere_has_more_triangles_than_box() {
        let p = part("sphere", [0.1, 0.1, 0.1]);
        assert!(p.triangles_with(Geometry::Prism, CylinderSize::Diameter).len() > 12);
    }

    /// ★ **G6.6:两"份场景状态"的件心不同 ⇒ 必须判成"不能复用基准状态"**。
    ///
    /// ★ 这条测试抓的是 G6.6 修的那个 bug:**自己跟自己比 ⇒ 恒真** ⇒
    ///   运动模糊的子帧**从不重建**阴影深度图与 PT 场景
    ///   ⇒ 移动件的阴影/间接光**滞后在基准状态上**。
    #[test]
    fn reuse_base_state_is_false_when_part_centers_differ() {
        let base = vec![part("box", [0.1, 0.1, 0.1])];
        let mut moved = base.clone();
        moved[0].center = [0.05, 0.0, 0.0];
        // ★ 底层判据:两个**不同**的状态 ⇒ 不相同。
        assert!(!same_part_centers(&moved, &base));
        // ★ 决策层:件心变了 ⇒ **不能**复用基准状态(⇒ 必须重建阴影/PT 场景)。
        assert!(!can_reuse_base_state(&moved, &base));
        // ★ 反过来:完全相同 ⇒ 复用(累积的 N 遍零额外开销)。
        assert!(can_reuse_base_state(&base, &base));
        assert!(same_part_centers(&base, &base));
    }

    /// ★ **G6.6:件数不同 ⇒ 也不能复用**(状态不是同一份)。
    #[test]
    fn reuse_base_state_is_false_when_part_counts_differ() {
        let base = vec![part("box", [0.1, 0.1, 0.1])];
        let more = vec![part("box", [0.1, 0.1, 0.1]), part("box", [0.1, 0.1, 0.1])];
        assert!(!can_reuse_base_state(&more, &base));
    }
}

#[cfg(test)]
mod mesh_tests {
    use super::*;

    /// 坏格式的几何资产必须被拒(不许猜、不许放行)。
    #[test]
    fn mesh_asset_rejects_unknown_format() {
        let dir = std::env::temp_dir().join(format!("simspace-mesh-test-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("x.mesh.json");
        std::fs::write(&path, "{\"format\":\"simspace-mesh/9.9\",\"id\":\"x\",\"vertices\":[[0,0,0]],\"triangles\":[[0,0,0]]}").unwrap();
        let result = read_mesh_asset(&path);
        assert!(result.is_err(), "未知 format 必须被拒");
        std::fs::remove_dir_all(&dir).ok();
    }

    /// 三角面引用了不存在的顶点 ⇒ 必须被拒(否则会画出错位的东西)。
    #[test]
    fn mesh_asset_rejects_out_of_range_index() {
        let dir = std::env::temp_dir().join(format!("simspace-mesh-test2-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("x.mesh.json");
        std::fs::write(&path, "{\"format\":\"simspace-mesh/1.0\",\"id\":\"x\",\"vertices\":[[0,0,0]],\"triangles\":[[0,0,7]]}").unwrap();
        let result = read_mesh_asset(&path);
        assert!(result.is_err(), "越界顶点必须被拒");
        std::fs::remove_dir_all(&dir).ok();
    }

    /// 合法的资产必须能读出来(顶点数与三角面数一致)。
    #[test]
    fn mesh_asset_reads_valid_file() {
        let dir = std::env::temp_dir().join(format!("simspace-mesh-test3-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("x.mesh.json");
        std::fs::write(&path, "{\"format\":\"simspace-mesh/1.0\",\"id\":\"asset://mesh/x\",\"vertices\":[[0,0,0],[1,0,0],[0,1,0]],\"triangles\":[[0,1,2]]}").unwrap();
        let (id, triangles, _normals, _vertex_normals) = read_mesh_asset(&path).unwrap();
        assert_eq!(id, "asset://mesh/x");
        assert_eq!(triangles.len(), 1);
        std::fs::remove_dir_all(&dir).ok();
    }

    /// ★ **UV 段**(G3):资产给了 `uvs[]` ⇒ 逐三角面解析出**三个角的 UV**;
    ///   给了 `triangle_uvs[]` ⇒ 每角独立(接缝);没给 ⇒ 每角用自己的顶点下标。
    #[test]
    fn mesh_asset_reads_uvs() {
        let dir = std::env::temp_dir().join(format!("simspace-mesh-uv-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("uv.mesh.json");
        std::fs::write(
            &path,
            "{\"format\":\"simspace-mesh/1.0\",\"id\":\"asset://mesh/uv\",\
             \"vertices\":[[0,0,0],[1,0,0],[0,1,0],[1,1,0]],\"triangles\":[[0,1,2],[1,3,2]],\
             \"uvs\":[[0,0],[1,0],[0,1],[1,1]]}",
        )
        .unwrap();
        let asset = read_mesh_asset_full(&path).unwrap();
        let uvs = asset.uvs.expect("资产给了 uvs[] ⇒ 必须读出来");
        assert_eq!(uvs.len(), 2, "两个三角面 ⇒ 两组角 UV");
        assert_eq!(uvs[0][0], [0.0, 0.0]);
        assert_eq!(uvs[0][1], [1.0, 0.0]);
        assert_eq!(uvs[0][2], [0.0, 1.0]);
        // 没有 UV 的资产 ⇒ None(盒投影回落)。
        let path2 = dir.join("nouv.mesh.json");
        std::fs::write(
            &path2,
            "{\"format\":\"simspace-mesh/1.0\",\"id\":\"asset://mesh/nouv\",\
             \"vertices\":[[0,0,0],[1,0,0],[0,1,0]],\"triangles\":[[0,1,2]]}",
        )
        .unwrap();
        let asset2 = read_mesh_asset_full(&path2).unwrap();
        assert!(asset2.uvs.is_none(), "没有 uvs[] ⇒ 必须回落成 None(盒投影)");
        std::fs::remove_dir_all(&dir).ok();
    }

    /// ★ **UV 解析出错的资产必须被拒**(契约破坏不猜)。
    #[test]
    fn mesh_asset_rejects_bad_uvs() {
        let dir = std::env::temp_dir().join(format!("simspace-mesh-baduv-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        // uvs 数 ≠ 顶点数 ⇒ 明确报错。
        let path = dir.join("bad.mesh.json");
        std::fs::write(
            &path,
            "{\"format\":\"simspace-mesh/1.0\",\"id\":\"asset://mesh/bad\",\
             \"vertices\":[[0,0,0],[1,0,0],[0,1,0]],\"triangles\":[[0,1,2]],\"uvs\":[[0,0]]}",
        )
        .unwrap();
        assert!(read_mesh_asset_full(&path).is_err(), "uvs 数与顶点数不符必须报错");
        // triangle_uvs 越界 ⇒ 明确报错。
        let path2 = dir.join("bad2.mesh.json");
        std::fs::write(
            &path2,
            "{\"format\":\"simspace-mesh/1.0\",\"id\":\"asset://mesh/bad2\",\
             \"vertices\":[[0,0,0],[1,0,0],[0,1,0]],\"triangles\":[[0,1,2]],\"uvs\":[[0,0],[1,0],[0,1]],\
             \"triangle_uvs\":[[0,1,7]]}",
        )
        .unwrap();
        assert!(read_mesh_asset_full(&path2).is_err(), "triangle_uvs 越界必须报错");
        std::fs::remove_dir_all(&dir).ok();
    }

    /// ★ **解析 UV 导数**(G3):已知雅可比 ⇒ 导数必须**逐位**对得上。
    #[test]
    fn uv_gradient_matches_analytic_derivative() {
        // 屏幕三角形(0,0)(2,0)(0,2);UV = (x/2, y/2) ⇒ du/dx = 0.5、dv/dy = 0.5。
        let screen = [[0.0, 0.0], [2.0, 0.0], [0.0, 2.0]];
        let uvs = [[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]];
        let (dx, dy) = uv_gradient(screen, uvs);
        assert!((dx[0] - 0.5).abs() < 1.0e-12, "du/dx 应 = 0.5,实际 {}", dx[0]);
        assert!(dx[1].abs() < 1.0e-12, "dv/dx 应 = 0,实际 {}", dx[1]);
        assert!(dy[0].abs() < 1.0e-12, "du/dy 应 = 0,实际 {}", dy[0]);
        assert!((dy[1] - 0.5).abs() < 1.0e-12, "dv/dy 应 = 0.5,实际 {}", dy[1]);
        // 退化的三角形(面积为 0)⇒ 导数为 0(不许 NaN)。
        let flat = uv_gradient([[0.0, 0.0], [1.0, 0.0], [2.0, 0.0]], uvs);
        assert_eq!(flat.0, [0.0, 0.0]);
        assert_eq!(flat.1, [0.0, 0.0]);
    }

    /// ★ **透视校正的 UV 插值**(G3):重心权重 ⇒ 插值到三角形重心处应等于三顶点 UV 的平均。
    #[test]
    fn perspective_uv_interpolates_barycentrically() {
        let make = |uv: [f64; 2]| Vertex {
            x: 0,
            y: 0,
            z: 1_000_000,
            w: [0, 0, 0],
            n: [0.0, 0.0, 0.0],
            uv,
        };
        let vertices = [make([0.0, 0.0]), make([1.0, 0.0]), make([0.0, 1.0])];
        // 等权重(三个 z 相同 ⇒ 透视校正退化成重心平均)。
        let weights = [1i128, 1, 1];
        let uv = perspective_uv(vertices, weights);
        assert!((uv[0] - 1.0 / 3.0).abs() < 1.0e-12, "u 应 = 1/3,实际 {}", uv[0]);
        assert!((uv[1] - 1.0 / 3.0).abs() < 1.0e-12, "v 应 = 1/3,实际 {}", uv[1]);
        // 权重全在第一个顶点 ⇒ 插值到它的 UV。
        let uv = perspective_uv(vertices, [3, 0, 0]);
        assert!((uv[0] - 0.0).abs() < 1.0e-12);
        assert!((uv[1] - 0.0).abs() < 1.0e-12);
    }
}
