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
const PARALLELISM_COST: &str = "逐帧全局计算 ⇒ 并行度 = 1";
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
    /// ★ **LOD 链**(L4-a):资产 `lods[]` 段,粗细递增;缺省 None ⇒ 旧行为(永远用主网格)。
    pub mesh_lods: Option<Vec<LodLevel>>,
}

/// 几何近似模式(观测侧旋钮 · 缺省 = `Box` ⇒ 旧行为逐字节不变)。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Geometry {
    /// **盒近似**(旧行为):`geom_shape=cylinder` 的成员也画成盒子(近似已声明)。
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
// ★ **L4-b:细分 + 平滑法线**(Phong 型;位置不动 ⇒ 剪影/掩码逐字节不变)
// ===========================================================================

/// **细分 + 平滑法线**(L4-b)。
///
/// ★ 为什么位置不动:渲染器**已有逐像素法线插值**(带顶点法线的资产)⇒ 平面细分对它们
///   是恒等变换;真正缺平滑的是**没有顶点法线的件**(程序化 box/prism、无法线 LOD)——
///   它们用**面法线** ⇒ 棱边受光生硬。细分 + **焊接顶点的面积加权平均法线**(插值到子面)
///   ⇒ 棱边受光变圆润(Phong 型),**剪影一个字节都不变** ⇒ 掩码不动(13w 的口径)。
/// ★ `factor == 1` 或已带顶点法线的件 ⇒ 原样跳过(缺省 ⇒ 逐字节不变)。
fn tessellate_parts(
    parts: &mut [Part],
    geometry: Geometry,
    cylinder_size: CylinderSize,
    factor: u32,
) {
    let n = factor.max(1) as usize;
    if n <= 1 {
        return;
    }
    for part in parts.iter_mut() {
        // 已有顶点法线 ⇒ 逐像素插值已经平滑 ⇒ 细分无增益,跳过(省时间)。
        if part.mesh_vertex_normals.is_some() {
            continue;
        }
        let base = part.triangles_with(geometry, cylinder_size); // **世界坐标**
        if base.is_empty() {
            continue;
        }
        // 1) 焊接唯一顶点(按位相等 ⇒ 同一网格的共享顶点必然精确相等)⇒ 面法线累加。
        let mut weld: std::collections::HashMap<[u64; 3], usize> =
            std::collections::HashMap::new();
        let mut smooth: Vec<[f64; 3]> = Vec::new();
        let mut welded: Vec<[f64; 3]> = Vec::new();
        for triangle in &base {
            let face = face_normal(*triangle);
            let corners = [
                [triangle[0][0], triangle[0][1], triangle[0][2]],
                [triangle[1][0], triangle[1][1], triangle[1][2]],
                [triangle[2][0], triangle[2][1], triangle[2][2]],
            ];
            for vertex in corners {
                let key = [
                    vertex[0].to_bits(),
                    vertex[1].to_bits(),
                    vertex[2].to_bits(),
                ];
                let slot = *weld.entry(key).or_insert_with(|| {
                    smooth.push([0.0, 0.0, 0.0]);
                    welded.push(vertex);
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
        // 2) 细分:每个三角面切成 n² 个子面(**位置不变**),子顶点法线 = 焊接法线的
        //    重心插值(归一化;退化 ⇒ 面法线)。
        let mut out: Vec<[[f64; 3]; 3]> = Vec::new();
        let mut out_normals: Vec<[[f64; 3]; 3]> = Vec::new();
        let mut slot_of = |vertex: [f64; 3], weld: &std::collections::HashMap<[u64; 3], usize>| {
            weld[&[
                vertex[0].to_bits(),
                vertex[1].to_bits(),
                vertex[2].to_bits(),
            ]]
        };
        for triangle in &base {
            let slots = [
                slot_of(triangle[0], &weld),
                slot_of(triangle[1], &weld),
                slot_of(triangle[2], &weld),
            ];
            let face = face_normal(*triangle);
            let point = |i: usize, j: usize| -> ([f64; 3], [f64; 3]) {
                let k = n - i - j;
                let u = i as f64 / n as f64;
                let v = j as f64 / n as f64;
                let w = k as f64 / n as f64;
                let position = [
                    triangle[0][0] * u + triangle[1][0] * v + triangle[2][0] * w,
                    triangle[0][1] * u + triangle[1][1] * v + triangle[2][1] * w,
                    triangle[0][2] * u + triangle[1][2] * v + triangle[2][2] * w,
                ];
                let mut normal = [
                    smooth[slots[0]][0] * u + smooth[slots[1]][0] * v + smooth[slots[2]][0] * w,
                    smooth[slots[0]][1] * u + smooth[slots[1]][1] * v + smooth[slots[2]][1] * w,
                    smooth[slots[0]][2] * u + smooth[slots[1]][2] * v + smooth[slots[2]][2] * w,
                ];
                let length =
                    (normal[0] * normal[0] + normal[1] * normal[1] + normal[2] * normal[2]).sqrt();
                if length > 1.0e-12 {
                    normal = [normal[0] / length, normal[1] / length, normal[2] / length];
                } else {
                    normal = face;
                }
                (position, normal)
            };
            for i in 0..n {
                for j in 0..=n - i {
                    let p00 = point(i, j);
                    let p10 = point(i + 1, j);
                    let p01 = point(i, j + 1);
                    if j + 1 <= n - i {
                        out.push([p00.0, p10.0, p01.0]);
                        out_normals.push([p00.1, p10.1, p01.1]);
                    }
                    if j > 0 {
                        let pm1 = point(i + 1, j - 1);
                        out.push([p10.0, pm1.0, p00.0]);
                        out_normals.push([p10.1, pm1.1, p00.1]);
                    }
                }
            }
        }
        // 3) 写回(网格路径吃这套数据;位置存**件中心相对坐标** ⇒ 与资产口径一致)。
        let center = part.center;
        let to_relative = |triangle: &[[f64; 3]; 3]| -> [[f64; 3]; 3] {
            [
                [
                    triangle[0][0] - center[0],
                    triangle[0][1] - center[1],
                    triangle[0][2] - center[2],
                ],
                [
                    triangle[1][0] - center[0],
                    triangle[1][1] - center[1],
                    triangle[1][2] - center[2],
                ],
                [
                    triangle[2][0] - center[0],
                    triangle[2][1] - center[1],
                    triangle[2][2] - center[2],
                ],
            ]
        };
        part.mesh = Some(out.iter().map(to_relative).collect());
        part.mesh_normals = None;
        part.mesh_vertex_normals = Some(out_normals);
        part.mesh_lods = None;
        part.shape_note = Some(format!(
            "细分 ×{}(位置不变 · 平滑法线;{} → {} 个子面)",
            n,
            base.len(),
            out.len()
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
}

/// 解析一个"网格块"(顶层或 `lods[]` 成员):vertices + triangles + normals(可选)
/// ⇒ (三角面, 面法线, 顶点法线)。索引越界 ⇒ 明确报错。
fn parse_mesh_block(
    value: &Json,
    path: &Path,
    label: &str,
) -> Result<(Vec<[[f64; 3]; 3]>, Vec<[f64; 3]>, Vec<[[f64; 3]; 3]>), String> {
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
    let mut out: Vec<[[f64; 3]; 3]> = Vec::with_capacity(triangles.len());
    let mut normals: Vec<[f64; 3]> = Vec::with_capacity(triangles.len());
    let mut vertex_normals: Vec<[[f64; 3]; 3]> = Vec::with_capacity(triangles.len());
    for triangle in triangles {
        for index in triangle {
            if index >= vertices.len() {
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
    }
    if out.is_empty() {
        return Err(format!("{}:{label}:没有三角面", path.display()));
    }
    Ok((out, normals, vertex_normals))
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
    let (triangles, normals, vertex_normals) = parse_mesh_block(&value, path, "顶层")?;
    let mut lods: Vec<LodLevel> = Vec::new();
    if let Some(entries) = value.get("lods").and_then(|v| v.as_arr()) {
        for (index, entry) in entries.iter().enumerate() {
            let (t, n, vn) = parse_mesh_block(entry, path, &format!("lods[{index}]"))?;
            lods.push(LodLevel {
                triangles: t,
                normals: n,
                vertex_normals: vn,
            });
        }
    }
    Ok((id, triangles, normals, vertex_normals, lods))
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
}

/// 帧缓冲:RGB8 帧体 + 深度 + 掩码(件序号)。
struct Framebuffer {
    width: usize,
    height: usize,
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
}

impl Framebuffer {
    fn new(width: usize, height: usize) -> Framebuffer {
        Framebuffer {
            width,
            height,
            rgb: vec![255u8; width * height * 3],
            depth: vec![i64::MAX; width * height],
            mask: vec![0u16; width * height],
            world: vec![[0.0; 3]; width * height],
            capture_world: false,
            normal: vec![[0.0; 3]; width * height],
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
fn apply_gi_to_frame(
    fb: &mut Framebuffer,
    camera: &Camera,
    basis: &Basis,
    scene: &cprime_gi::GiScene,
    samples: u32,
    light_dir: [f64; 3],
    light_intensity: f64,
    ambient: f64,
    jitter: bool,
) {
    if samples == 0 || scene.is_empty() {
        return;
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
    for gy in 0..gh as i64 {
        for gx in 0..gw as i64 {
            // 格子取它左上角的全分辨率像素当代表(深度/法线/掩码都看它)。
            let x = (gx * 2).min(width - 1);
            let y = (gy * 2).min(height - 1);
            let index = (y * width + x) as usize;
            if fb.mask[index] == 0 {
                continue;
            }
            let normal = fb.normal[index];
            let depth = fb.depth[index];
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
                if let Some((_, _, hit_normal, hit_albedo)) =
                    cprime_gi::nearest_hit(origin, direction, scene)
                {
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
                let cell = (gy as usize) * gw + gx as usize;
                indirect[cell] = [sum[0] / used as f64, sum[1] / used as f64, sum[2] / used as f64];
                indirect_valid[cell] = true;
            }
        }
    }
    // ★ 放大回全分辨率并乘 ρ(本像素显示值当基色代理)⇒ 颜色渗透就是这个乘法给的。
    for y in 0..height {
        for x in 0..width {
            let index = (y * width + x) as usize;
            if fb.mask[index] == 0 {
                continue;
            }
            // 半分辨率格子的双线性(边缘用钳位)。
            let fx = (x as f64) / 2.0 - 0.5;
            let fy = (y as f64) / 2.0 - 0.5;
            let x0 = (fx.floor() as i64).clamp(0, gw as i64 - 1) as usize;
            let y0 = (fy.floor() as i64).clamp(0, gh as i64 - 1) as usize;
            let x1 = (x0 + 1).min(gw - 1);
            let y1 = (y0 + 1).min(gh - 1);
            let tx = fx - x0 as f64;
            let ty = fy - y0 as f64;
            let mut l = [0.0_f64; 3];
            for channel in 0..3 {
                let v = indirect[y0 * gw + x0][channel] * (1.0 - tx) * (1.0 - ty)
                    + indirect[y0 * gw + x1][channel] * tx * (1.0 - ty)
                    + indirect[y1 * gw + x0][channel] * (1.0 - tx) * ty
                    + indirect[y1 * gw + x1][channel] * tx * ty;
                l[channel] = v;
            }
            let _ = indirect_valid; // 无效格子的值是 0 ⇒ 自然落暗(与"没有间接光"一致)
            let offset = index * 3;
            for channel in 0..3 {
                let rho = fb.rgb[offset + channel] as f64 / 255.0;
                let added = (l[channel] * rho * 255.0).round().clamp(0.0, 255.0);
                let mixed = (fb.rgb[offset + channel] as f64 + added).min(255.0);
                fb.rgb[offset + channel] = mixed as u8;
            }
        }
    }
}

fn apply_ssao(    fb: &mut Framebuffer,
    camera: &Camera,
    basis: &Basis,
    samples: u32,
    strength: f64,
    radius_world: f64,
) {
    if samples == 0 {
        return;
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
    let mut shaded: Vec<u8> = vec![0; fb.rgb.len()];
    for y in 0..height {
        for x in 0..width {
            let index = (y * width + x) as usize;
            let normal = fb.normal[index];
            let depth = fb.depth[index];
            if depth == i64::MAX || normal == [0.0, 0.0, 0.0] {
                for channel in 0..3 {
                    shaded[index * 3 + channel] = fb.rgb[index * 3 + channel];
                }
                continue;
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
                let stored = fb.depth[(sy * width + sx) as usize];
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
            for channel in 0..3 {
                let value = (fb.rgb[index * 3 + channel] as f64 * ao).round();
                shaded[index * 3 + channel] = value.clamp(0.0, 255.0) as u8;
            }
        }
    }
    fb.rgb = shaded;
}

/// 近裁剪(相机空间 z >= NEAR_PLANE)—— Sutherland–Hodgman,单平面。
fn clip_near(poly: &[[f64; 3]]) -> Vec<[f64; 3]> {
    let mut out: Vec<[f64; 3]> = Vec::with_capacity(poly.len() + 1);
    for index in 0..poly.len() {
        let current = poly[index];
        let next = poly[(index + 1) % poly.len()];
        let current_in = current[2] >= NEAR_PLANE;
        let next_in = next[2] >= NEAR_PLANE;
        if current_in {
            out.push(current);
        }
        if current_in != next_in {
            let t = (NEAR_PLANE - current[2]) / (next[2] - current[2]);
            out.push([
                current[0] + (next[0] - current[0]) * t,
                current[1] + (next[1] - current[1]) * t,
                NEAR_PLANE,
            ]);
        }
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
    /// ★ **每米距离对应多少像素**(相机参数合成)⇒ 用它算贴图的 **LOD**。
    world_per_px_per_m: f64,
}

fn rasterize_triangle(
    fb: &mut Framebuffer,
    vertices: [Vertex; 3],
    color: [u8; 3],
    part_index: u16,
    texture: Option<&TextureContext<'_>>,
    triangle_normal: [f64; 3],
    interpolate_normals: bool,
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
    let y0 = (min_y / subpixel).max(0) as usize;
    let y1 = ((max_y / subpixel) as i64).min(fb.height as i64 - 1).max(0) as usize;
    for py in y0..=y1 {
        let sample_y = py as i64 * subpixel + subpixel / 2;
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
            let index = py * fb.width + px;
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
                            let uv = material_dsl_core::tex::box_uv(
                                world.unwrap(),
                                pixel_normal,
                                [residual.scale, residual.scale],
                            );
                            // ★ **LOD**:一个像素覆盖多少纹素 ⇒ 决定用第几层 mip
                            //   (远处用粗层 ⇒ 不再"沙沙响")。
                            let distance = norm(sub(world.unwrap(), ctx.eye));
                            let world_per_px = distance * ctx.world_per_px_per_m;
                            let texels_per_px =
                                world_per_px * residual.scale * texture.width as f64;
                            let lod = if texels_per_px > 1.0 {
                                (texels_per_px.log2().floor() as usize).min(texture.max_lod())
                            } else {
                                0
                            };
                            let detail = texture.sample_level(uv[0], uv[1], lod);
                            base = blend_detail(base, detail, &residual.mode, residual.strength);
                            // ★ 粗糙度:细节图的粗糙度(128 = 中性)⇒ 调制材质粗糙度。
                            if let Some(rough) = texture.sample_level_roughness(uv[0], uv[1], lod) {
                                surface.roughness =
                                    (surface.roughness + (rough - 0.5) * residual.roughness_strength)
                                        .clamp(0.04, 1.0);
                            }
                            // ★ 金属度:细节图的金属度(128 = 中性)⇒ 调制材质金属度(缺省强度 0 ⇒ 不改)。
                            if let Some(metal) = texture.sample_level_metallic(uv[0], uv[1], lod) {
                                surface.metallic =
                                    (surface.metallic + (metal - 0.5) * residual.metallic_strength)
                                        .clamp(0.0, 1.0);
                            }
                            // ★ 法线:切空间法线 ⇒ 用**盒投影的两条轴**当切线基。
                            if let Some(normal_map) = texture.sample_level_normal(uv[0], uv[1], lod) {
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
                        let shaded = if ctx.params.shading == cprime_shade::Shading::Pbr {
                            let view = normalize(sub(ctx.eye, world.unwrap())).unwrap_or([0.0, 0.0, 1.0]);
                            cprime_shade::shade_pixel_with(
                                base,
                                shading_normal,
                                ctx.params,
                                &surface,
                                view,
                                ctx.env,
                            )
                        } else {
                            cprime_shade::shade_pixel(base, shading_normal, ctx.params)
                        };
                        fb.rgb[offset] = shaded[0];
                        fb.rgb[offset + 1] = shaded[1];
                        fb.rgb[offset + 2] = shaded[2];
                    }
                    None => {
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
fn apply_shadow_to_frame(fb: &mut Framebuffer, setup: &ShadowSetup<'_>) {
    let width = fb.width as usize;
    for index in 0..(fb.width * fb.height) {
        if fb.mask[index] == 0 {
            continue; // 背景(没命中任何件)⇒ 不参与阴影
        }
        // ★ **确定性抖动**(setup.jitter):PCF tap 表按**像素坐标哈希**旋转
        //   ⇒ 相邻像素用不同的采样起点 ⇒ 固定图案变噪点;同一像素同一偏移 ⇒ 可复现。
        let px = (index % width) as u64;
        let py = (index / width) as u64;
        let jitter_seed = if setup.jitter {
            (px * 374761393 ^ py * 668265263 ^ 0x9E3779B97F4A7C15)
                .wrapping_add(setup.salt.get().wrapping_mul(0xD1B54A32D192ED03))
        } else {
            0
        };
        // ★ tap_offset 同样掺入 salt ⇒ 每次累积迭代换采样子集。
        let tap_offset = if setup.jitter {
            ((jitter_seed >> 13) as usize) ^ ((setup.salt.get() as usize) * 0x9E3779B9)
        } else {
            0
        };
        // ★ **法线偏移**:沿像素法线把采样点推离表面一点 ⇒ 比单纯加深度偏置更稳
        //   (深度偏置太大 ⇒ 阴影"缩边";法线偏移不会)。
        let normal = fb.normal[index];
        let offset_point = if normal == [0.0, 0.0, 0.0] {
            fb.world[index]
        } else {
            // ★ 偏移量跟着**纹素大小**走(1.5 纹素)⇒ 换分辨率/覆盖范围都不会重新出 acne。
            let texel = 2.0 * setup.light.ortho_scale / setup.light.resolution.max(1) as f64;
            // ★ **斜率相关**:表面越掠射(法线与光越平行),需要的偏移越大
            //   ⇒ 固定偏移在掠射角必然出 acne(本轮实测:台面几乎与光平行 ⇒ 满屏黑斑)。
            let n_dot_l = dot(normal, setup.light.direction).abs().max(0.05);
            let push = (texel * 1.5 / n_dot_l).max(0.0005);
            [
                fb.world[index][0] + normal[0] * push,
                fb.world[index][1] + normal[1] * push,
                fb.world[index][2] + normal[2] * push,
            ]
        };
        // ★ **面积光**:每个方向一份可见性,取平均 ⇒ 半影。
        //   单采样(缺省)时与旧的"查一张图"逐位相同。
        //   `tap_offset` ≠ 0(jitter)⇒ PCF 表按像素旋转(确定性抖动)。
        let factor = if setup.samples.len() <= 1 {
            let (light, map) = &setup.samples[0];
            cprime_light::shadow_factor_taps(offset_point, light, map, tap_offset, jitter_seed)
        } else {
            let sum: f64 = setup
                .samples
                .iter()
                .map(|(light, map)| {
                    cprime_light::shadow_factor_taps(offset_point, light, map, tap_offset, jitter_seed)
                })
                .sum();
            sum / setup.samples.len() as f64
        };
        if factor >= 1.0 {
            continue;
        }
        // ★ 阴影只压掉**直射项**,环境项保留 ⇒ 被完全挡住的面仍有环境光的亮度
        //   (不是纯黑 —— 纯黑的面没法看,也会让"可辨性"变差)。
        //   换算在渲染器侧做:`shade` 模块是上一刀的产物,本轮不改它。
        // ★ **阴影地板**:保留一点光 ⇒ 阴影区不是死黑(否则像"黑斑")。
        let effective = setup.ambient
            + (1.0 - setup.ambient) * (setup.floor + (1.0 - setup.floor) * factor);
        let offset = index * 3;
        let shaded = cprime_light::apply_shadow(
            [fb.rgb[offset], fb.rgb[offset + 1], fb.rgb[offset + 2]],
            effective,
        );
        fb.rgb[offset] = shaded[0];
        fb.rgb[offset + 1] = shaded[1];
        fb.rgb[offset + 2] = shaded[2];
    }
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
    // ★ **细节贴图表**(按 part_id 查)—— 材质声明了 `residual` 且加载到了贴图才有。
    detail_textures: &std::collections::BTreeMap<String, material_dsl_core::tex::DetailTexture>,
    // ★ **每米距离对应多少像素**(= 像素尺寸 / 焦距像素数)⇒ 算贴图 LOD 用。
    world_per_px_per_m: f64,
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
    let camera_space: Vec<[f64; 3]> = triangle.iter().map(|p| basis.to_camera(*p)).collect();
    let clipped = clip_near(&camera_space);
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
            },
            Vertex {
                x: 0,
                y: 0,
                z: 0,
                w: [0, 0, 0],
                n: [0.0, 0.0, 0.0],
            },
            Vertex {
                x: 0,
                y: 0,
                z: 0,
                w: [0, 0, 0],
                n: [0.0, 0.0, 0.0],
            },
        ];
        let mut ok = true;
        for (slot, p) in trio.iter().enumerate() {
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
            };
        }
        if !ok {
            continue;
        }
        // ★ 上色:单色时 `shade_pixel` **原样返回基色** ⇒ 旧行为逐字节不变。
        //   PBR 档在没有逐像素纹理时,用**面级**视线近似(顶点世界坐标的平均)。
        let shaded = if params.shading == cprime_shade::Shading::Pbr {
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
                })
                .unwrap_or(cprime_shade::Surface {
                    environment: params.environment,
                    ..cprime_shade::Surface::default()
                });
            cprime_shade::shade_pixel_with(color, normal, params, &surface, view, env_map)
        } else {
            cprime_shade::shade_pixel(color, normal, params)
        };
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
            },
            env: env_map,
            soiling,
            // ★ 细节层:材质声明了 `residual` **且**加载到了贴图 ⇒ 才有。
            detail: m.residual.as_ref().and_then(|residual| {
                let hit = detail_textures.get(&m.part_id);
                hit.map(|texture| (texture, residual))
            }),
            world_per_px_per_m,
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
        );
    }
}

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
) -> Framebuffer {
    let mut fb = Framebuffer::new(width, height);
    // ★ 开了阴影(或 **PBR 档**)才记命中点的世界坐标(缺省时不多花时间 ⇒ 旧行为不变)。
    fb.capture_world = shadow.is_some() || params.shading == cprime_shade::Shading::Pbr;
    // 焦距(像素)= 焦距(米) / 像素尺寸(米);主点在画面中心。
    let focal_px = camera.focal_len_m / camera.pixel_size_m;
    // ★ **每米距离对应多少像素** ⇒ 贴图 LOD 的尺度。
    // ★ **每米距离对应多少像素** = 像素尺寸 / 焦距(米)⇒ world_per_px = 距离 × 本值。
    //   (别写成 pixel_size / focal_px —— 那是"每像素多少度"的量纲,会差三个数量级。)
    let world_per_px_per_m = camera.pixel_size_m / camera.focal_len_m;
    let cx = (width as f64 - 1.0) / 2.0;
    let cy = (height as f64 - 1.0) / 2.0;
    for (index, part) in parts.iter().enumerate() {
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
            draw_world_triangle(
                &mut fb,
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
                detail_textures,
                world_per_px_per_m,
            );
        }
        // ★ 视觉细节层:细节是**宿主件的子几何** ⇒ 像素归属宿主件(掩码序号不变)、
        //   随宿主件一起动(宿主中心已是平移后的世界坐标)。
        for detail in details.iter().filter(|detail| detail.host == part.part_id) {
            let detail_color = detail.base_color();
            let detail_material = detail.material();
            for triangle in detail_triangles(detail, part.center) {
                draw_world_triangle(
                    &mut fb,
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
                    detail_textures,
                    world_per_px_per_m,
                );
            }
        }
    }
    // ★ 阴影:**只改颜色**(深度与掩码不动)⇒ 暗 ≠ 被遮住。
    if let Some(setup) = shadow {
        apply_shadow_to_frame(&mut fb, setup);
    }
    fb
}

/// **2×2 SSAA**:先渲到 2× 分辨率,再**逐输出像素归约**(颜色求平均 · 掩码按规则)。
///
/// ★ 为什么不是"边缘特殊处理":抗锯齿 = **多采几遍再归约** ⇒ 边缘像素才不是二值跳变。
/// ★ **帧体长度不变**(仍是 `width × height × channels × bytes_per_channel`)⇒ 与 ADR-0048 无关。
/// ★ 深度:帧缓冲里是**定点整数**(相机空间 z × `DEPTH_SCALE`)⇒ 归约时换算回米
///   (`as f64 / DEPTH_SCALE`)再比;**大小关系不变**(越小越近)⇒ 与模块的"深度最近"口径一致。
///   背景像素的深度是 `i64::MAX` ⇒ 换算后是个大数 ⇒ 永远不会当选"最近"。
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
) -> Framebuffer {
    let big_width = width * 2;
    let big_height = height * 2;
    // ★ **超采样必须保持同一视场**(FOV):投影的焦距以**像素**计,与分辨率无关 ⇒
    //   若在 2× 画布上用同样的焦距像素数,画面里的物体会**缩成一半**(视场被放大了一倍)。
    //   正确做法:2× 那一遍把**像素尺寸减半**(物理传感器不变)⇒ 焦距像素数翻倍 ⇒ 视场不变。
    //   ⇒ 归约之后与不超采样时**同一取景**(这在实现前是个真 bug,已修)。
    let mut big_camera = camera.clone();
    big_camera.pixel_size_m = camera.pixel_size_m / 2.0;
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
    );
    let mut fb = Framebuffer::new(width, height);
    for y in 0..height {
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
            let index = y * width + x;
            fb.mask[index] = id;
            fb.depth[index] = nearest_depth;
            // ★ **法线也要归约**(取最近深度的那个子样本的法线 ⇒ 与掩码/深度一致)。
            //   漏了这一步 ⇒ 超采样路径的法线全是 0 ⇒ SSAO 静默失效(实测踩到)。
            let mut normal = [0.0_f64; 3];
            for sample in &samples {
                if (sample.depth * DEPTH_SCALE) as i64 == nearest_depth {
                    normal = sample.normal;
                    break;
                }
            }
            fb.normal[index] = normal;
            let offset = index * 3;
            fb.rgb[offset] = averaged[0];
            fb.rgb[offset + 1] = averaged[1];
            fb.rgb[offset + 2] = averaged[2];
        }
    }
    fb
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
            jobj! {
                "frame_id" => Json::from_i64(frame.frame_id),
                "step" => Json::from_i64(frame.step),
                "timestamp" => json_f64(frame.timestamp),
                "camera_id" => Json::from_str(&camera.member_id),
                "width" => Json::from_i64(frame.width as i64),
                "height" => Json::from_i64(frame.height as i64),
                "channels" => Json::from_i64(3),
                "bytes_per_channel" => Json::from_i64(1),
                "pixel_format" => Json::from_str("rgb8"),
                "rgb_file" => Json::from_str(&frame.rgb_file),
                "mask_file" => Json::from_str(&frame.mask_file),
                "mask_format" => Json::from_str("u16_part_index"),
            }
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
            "note" => Json::from_str(RENDERER_NOTE),
            // ★ **轨声明**:这条产物属于**证据轨**(进结论链)还是**展示轨**(只给人看)。
            //   ⇒ 换后端时,消费方一眼能看出"这份产物能不能进结论"。
            "track" => Json::from_str(RENDERER_TRACK),
            // ★ **确定性声明**:本后端在同样输入下**逐字节可复现**吗?
            //   ⇒ 声明是**可被机检验证的**(两遍渲染必须逐字节相同),不是自我介绍。
            // ★ 模式是 `free` ⇒ 不再承诺逐字节可复现(声明随之变)。
            "deterministic" => Json::from_str(if render_mode == "free" {
                "free"
            } else {
                RENDERER_DETERMINISTIC
            }),
            "deterministic_claim" => Json::from_str(RENDERER_DETERMINISTIC_CLAIM),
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
}

// ===========================================================================
// 五、主程序
// ===========================================================================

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
    \x20 --jitter on|off     **确定性抖动**(缺省 off;只在 free 模式生效 ⇒ 确定性模式不变)\n\
    \x20 --accumulate <N>    离线累积(1…64;缺省 1 = 关;需要 --jitter on + free)\n\
    \x20 --lod off|auto     LOD 选档(缺省 off;auto ⇒ 网格资产带 lods[] 时按屏幕覆盖选档)\n\
    \x20 --tessellate <N>   细分 + 平滑法线(1…4;缺省 1 = 关;位置不动 ⇒ 掩码不变)\n\
    \x20 --shadow on|off        渲阴影(第二遍几何;缺省 off = 旧行为)\n\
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
    // ★ **预设档**:`--preset quality` 一键给出"好看的图"(Lambert + ACES + 2×SSAA + SSAO + 阴影 + 棱柱几何)。
    //   缺省 `legacy` ⇒ 旧行为逐字节不变。
    let mut preset_quality = false;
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
    // ★ **渲染模式**:`deterministic`(固定采样 + 有序归约 ⇒ 逐字节可复现)/ `free`
    //   (允许非确定性的采样与归约)。★ 目前 `free` 与 `deterministic` **渲出来相同**
    //   —— 它是**承诺的边界**,不是行为开关;等采样随机化进来时它才有区别。
    let mut render_mode = String::from("deterministic");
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
                    other => {
                        eprintln!("用法错:--preset 只认识 legacy / quality(得到 {other:?})");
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
                    Ok(number) if (1..=64).contains(&number) => accumulate = number,
                    _ => {
                        eprintln!("用法错:--accumulate 要是一个 1…64 的整数(1 = 关)");
                        return 2;
                    }
                },
                Err(err) => {
                    eprintln!("用法错:{err}");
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
                        eprintln!("用法错:--tonemap 只认识 none / aces");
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
                    "deterministic" | "free" => render_mode = v.to_string(),
                    other => {
                        eprintln!("用法错:--mode 只认识 deterministic / free(得到 {other:?})");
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
    // ★ **预设档**在所有旋钮解析**之后**统一应用(显式给的旋钮优先)。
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
            let (id, triangles, normals, vertex_normals, lods) = match read_mesh_asset_with_lods(file)
            {
                Ok(result) => result,
                Err(err) => {
                    eprintln!("⛔ 几何资产读不了:{err}");
                    return 1;
                }
            };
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
        let frame_basis: Basis = if orbit_active {
            let frames_total = selected.len() as f64;
            let t = if frames_total > 1.0 {
                output_index as f64 / (frames_total - 1.0)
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
            match Basis::build(&Extrinsic {
                eye,
                target: orbit_target,
                up: orbit_up,
            }) {
                Ok(basis) => basis,
                Err(err) => {
                    eprintln!("环绕外参不合法:{err}");
                    return 1;
                }
            }
        } else {
            basis.clone()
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
                    }
                }
            }
        }
        // ★ **细分 + 平滑法线**(L4-b;`--tessellate`,缺省 1 = 关 ⇒ 原样)。
        //   在 LOD 选档**之后**做 ⇒ 选了 LOD 的件用 LOD 网格细分(一致口径)。
        if tessellate_factor > 1 {
            tessellate_parts(
                &mut frame_parts_ref,
                geometry,
                cylinder_size,
                tessellate_factor,
            );
        }
        // ★ 阴影 = **第二遍几何**(从光视角渲深度图)⇒ 帧内并行度仍是 1。
        //   动态模式下件会动 ⇒ **每帧重建**光深度图。
        // ★ 拟合后的灯**同时**用于建图与查表(否则投影对不上 ⇒ 满屏 acne)。
        let mut fitted_light: Option<Light> = None;
        // ★ **面积光采样**(L2 软阴影):每个方向一张深度图;缺省 1 项 = 旧行为(逐字节)。
        let area_samples: Option<Vec<(Light, LightDepthMap)>> =
            key_light.as_ref().and_then(|light| {
                if !light.shadow {
                    return None;
                }
                let casters =
                    collect_caster_triangles(&frame_parts_ref, &details, geometry, cylinder_size);
                // ★ **光深度图按"投影体"自动收紧覆盖范围** ⇒ 纹素更小 ⇒ 阴影不 acne。
                //   ★ **装饰件(地面/背景)不投影**(它们是"布景")⇒ 覆盖范围只按主体算。
                let radius = caster_radius(&frame_parts_ref, &details);
                let mut fitted = light.clone();
                if radius > 0.0 {
                    // 至少 0.35 m(机器 + 一点地面),且不超过声明的覆盖范围。
                    fitted.ortho_scale = radius.max(0.35).min(light.ortho_scale.max(0.35));
                    // 深度偏置跟着纹素大小走(2 倍纹素)⇒ 不 acne,也不"缩边"。
                    let texel = 2.0 * fitted.ortho_scale / fitted.resolution.max(1) as f64;
                    fitted.depth_bias = light.depth_bias.max(texel * 3.0);
                }
                fitted_light = Some(fitted.clone());
                Some(
                    cprime_light::area_directions(&fitted)
                        .into_iter()
                        .map(|direction| {
                            let mut sample = fitted.clone();
                            sample.direction = direction;
                            let map = cprime_light::build_light_depth_map(&casters, &sample);
                            (sample, map)
                        })
                        .collect(),
                )
            });
        let shadow_setup: Option<ShadowSetup<'_>> =
            match (key_light.as_ref(), area_samples.as_ref()) {
                (Some(_), Some(list)) if !list.is_empty() => Some(ShadowSetup {
                    // ★ 用**拟合后的灯**(与建图同一套参数)。
                    light: fitted_light.clone().unwrap_or_else(|| list[0].0.clone()),
                    samples: list,
                    // ★ 抖动**只在 free 模式生效** ⇒ 确定性模式逐字节不变(L3-a 纪律)。
                    jitter: jitter_requested && render_mode == "free",
                    salt: std::cell::Cell::new(0),
                    ambient: shade_params.ambient,
                    floor: shadow_floor,
                }),
                _ => None,
            };
        // ★ SSAA 2:先渲 2× 再归约;`ssaa == 1` 时**原路走**(旧行为逐字节不变)。
        // ★ 帧渲染做成闭包 ⇒ **可以用不同的曝光重渲一遍**(自动曝光的两遍法)。
        let render_with = |params: &cprime_shade::ShadeParams| -> Framebuffer {
        if params.ssaa >= 2 {
            render_frame_ssaa(
                &frame_parts_ref,
                &camera,
                &frame_basis,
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
            )
        } else {
            render_frame(
                &frame_parts_ref,
                &camera,
                &frame_basis,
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
            )
        }
        };
        // ★ **离线累积**(L3-b):渲染 N 遍(抖动 salt 逐遍换段 ⇒ 噪声实现不同实现)取平均
        //   ⇒ 样本数 ×N ⇒ 方差 ↓√N。N = 1 或没有抖动 ⇒ 原样走单遍(逐字节 = 旧行为)。
        //   ★ 深度/掩码/world/normal 与采样无关 ⇒ 各遍相同 ⇒ 直接用最后一遍的。
        let render_accumulated = |params: &cprime_shade::ShadeParams| -> Framebuffer {
            let iterations = if jitter_requested
                && render_mode == "free"
                && accumulate > 1
            {
                accumulate as usize
            } else {
                1
            };
            if iterations == 1 {
                if let Some(setup) = shadow_setup.as_ref() {
                    setup.salt.set(0);
                }
                return render_with(params);
            }
            let mut total = vec![0_u64; width * height * 3];
            let mut last: Option<Framebuffer> = None;
            for iteration in 0..iterations {
                if let Some(setup) = shadow_setup.as_ref() {
                    setup.salt.set(iteration as u64);
                }
                let frame = render_with(params);
                for (index, byte) in frame.rgb.iter().enumerate() {
                    total[index] += *byte as u64;
                }
                last = Some(frame);
            }
            let mut frame = last.expect("迭代数 ≥ 2 ⇒ last 必有值");
            for (index, byte) in frame.rgb.iter_mut().enumerate() {
                *byte = ((total[index] + iterations as u64 / 2) / iterations as u64) as u8;
            }
            frame
        };
        let mut fb = render_accumulated(&shade_params);
        // ★ **自动曝光(两遍法)**:先渲一遍测**画面**的平均亮度 ⇒ 再按目标亮度定曝光 ⇒ 重渲一遍。
        //   —— 为什么不用"环境贴图平均亮度"当代理:那是**入射**亮度,不是**画面**亮度
        //     (线性光照下基色一解码,画面会暗一截 ⇒ 代理会把画面配歪 —— 本轮实测踩到)。
        //   —— 只影响**观感**(RGB)⇒ 深度与掩码在第二遍里一样 ⇒ 反查链不破。
        if auto_exposure_measure {
            // ★ 目标与测量都归一到 **0…1**(目标 0.5 = 显示域平均亮度的一半)。
            let measured = meter_luminance(&fb.rgb, &fb.mask);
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
        // ★ **SSAO 后处理**:只改 RGB(深度与掩码不动)⇒ 反查链与结论隔离都不破。
        if ssao_samples > 0 {
            // ★ 采样半径 = **世界尺度**(米):这台机器的尺度是分米级 ⇒ 2 cm 合适。
            //   (写错成"像素"或"米"混用 ⇒ 采样点飞到场景外 ⇒ AO 恒为 1 ⇒ 看起来"没生效")
            apply_ssao(&mut fb, &camera, &frame_basis, ssao_samples, 0.8, 0.02);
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
            apply_gi_to_frame(
                &mut fb,
                &camera,
                &frame_basis,
                &gi_scene,
                gi_samples,
                shade_params.light_dir,
                shade_params.light_intensity,
                shade_params.ambient,
                jitter_requested && render_mode == "free",
            );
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
            draw_carve_trail(&mut fb, &trail_points, carve_trail_z, &camera, &frame_basis);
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
        let rgb_name = format!("raw/frame_{:05}.rgb", output_index);
        let mask_name = format!("raw/frame_{:05}.mask", output_index);
        if let Err(err) = std::fs::write(out_dir.join(&rgb_name), &fb.rgb) {
            eprintln!("写不了帧体 {rgb_name}:{err}");
            return 1;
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
        frame_metas.push(FrameMeta {
            frame_id: output_index as i64,
            step: frame_step,
            timestamp: frame_timestamp,
            width,
            height,
            rgb_file: rgb_name,
            mask_file: mask_name,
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
        "parallelism_cost" => Json::from_str(PARALLELISM_COST),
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
    if !knobs_are_default {
        provenance.set("shading", Json::from_str(shade_params.shading.as_str()));
        provenance.set("ambient", Json::from_f64(shade_params.ambient));
        provenance.set("light_dir", json_vec3(used_light));
        provenance.set("ssaa", Json::from_i64(shade_params.ssaa as i64));
        provenance.set("mask_rule", Json::from_str(shade_params.mask_rule.as_str()));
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
}
