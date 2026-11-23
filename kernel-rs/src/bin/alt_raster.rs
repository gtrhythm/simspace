//! **替代渲染后端 `alt_raster`** —— 一个**刻意朴素**、与 C′ **明显不同**的渲染后端。
//!
//! ## 这份程序是干什么的
//!
//! **它不是"更好的渲染器"** —— 它是一个**证伪工具**:
//! 换一个**完全不同的渲染后端**(投影方式、遮挡算法、着色模型、分辨率全都不一样),
//! **存储层与判定结论都不变**(SP-59 · W-13)⇒ 证明"渲染是外部程序、不是系统概念"。
//!
//! ★ **诚实边界(B-14)**:这条证明的是**框架边界**,**不**证明"接商业引擎没问题"。
//!
//! ## 它刻意与 C′ 差在哪
//!
//! | # | 维度 | C′(`cprime_raster`) | 本后端(`alt_raster`) |
//! |---|---|---|---|
//! | 1 | **投影** | 针孔透视(焦距 ÷ 像素尺寸) | **正交投影**(去掉视线方向的分量) |
//! | 2 | **遮挡** | **z 缓冲**(逐像素深度 + 先写者胜) | **画家算法**(件按中心深度从远到近画,**不测深度**)⇒ 遮挡**是错的** |
//! | 3 | **着色** | 单色 / Lambert(法线 × 光向) | **高度渐变单色**(按件中心的 z 位置调亮度)⇒ 与光照无关 |
//! | 4 | **材质 / 光照 / 动力学** | 读映射表的 `materials` / `lights` / `dynamics` 段 | **一段都不读** ⇒ 连材质都不支持、件也不会随状态动 |
//! | 5 | **分辨率** | 缺省取相机的 1600×1200 | **固定 320×240**(可改) |
//! | 6 | **像素内算术** | 定点整数(深度 / 重心坐标) | **f64 浮点**(扫描线)⇒ 实现路径本来就不同 |
//!
//! ## 目录契约(与 C′ **完全一致** ⇒ 存储层认的是契约,不是谁渲的)
//!
//! ```text
//! <out>/
//!   manifest.json          # 帧清单(字段名与 C′ 一致)
//!   raw/frame_%05d.rgb     # 帧体:行优先,每像素 3 字节(RGB8),W×H
//!   raw/frame_%05d.mask    # 掩码:每像素 u16 = 装配件序号(0 = 背景),W×H
//! ```
//!
//! `manifest.format` 是 **`cprime-frames/1.1`** —— 那是**契约名**(不是后端名);
//! **后端身份在 `renderer.name`**(这里是 `alt_raster`)⇒ "换了后端"在产物里**可查**(SP-59)。
//!
//! ## 确定性
//!
//! 单线程;遍历顺序按 `part_id` 稳定排序;画家算法的绘制顺序由**深度排序 + `part_id`** 决定;
//! **时间戳不用墙钟**(动态模式下取自内核快照)⇒ **同一输入 ⇒ 逐字节相同**。
//!
//! ## 用法
//!
//! ```text
//! alt_raster [--space <空间定义.json>] [--map <视觉映射表.json>] [--out <输出目录>]
//!             [--frames <N>] [--resolution <WxH>] [--eye x,y,z] [--target x,y,z] [--up x,y,z]
//!             [--state <步数>] [--dump-envelope <路径>]
//! ```
//!
//! 退出码:`0` 成功 · `1` 输入/映射表有问题(未产出)· `2` 用法错或文件读不到。

use std::path::{Path, PathBuf};

use simspace_kernel::json::{self, Json};
use simspace_kernel::jobj;

/// 后端自报身份(进 `manifest.renderer`)—— 换了后端**可查**(SP-59)。
const RENDERER_NAME: &str = "alt_raster";
const RENDERER_VERSION: &str = "1.0";
const RENDERER_NOTE: &str =
    "刻意朴素的后端:正交投影 · 画家算法(不做 z 缓冲)· 高度渐变单色 · 不读材质/光照/动力学";
/// **契约名**(不是后端名)—— 存储层只认这个。
/// ★ 帧契约 **1.1**(与另外两个后端同一份 ⇒ 存储层通用)。
///   ★ 它仍然是"**形状合规、算法故意错**"的证伪工具(遮挡是错的)⇒ 抓的是**像素/判定**的错。
const FORMAT: &str = "cprime-frames/1.1";
const MASK_INDEX_CONVENTION: &str =
    "掩码每像素 u16 = 装配件序号;0 = 背景;序号 = manifest.parts 数组下标 + 1;见 parts[].mask_id";
const PARALLELISM_COST: &str = "逐帧全局计算 ⇒ 并行度 = 1";
const OCCLUSION_NOTE: &str =
    "画家算法(不做 z 缓冲)⇒ 遮挡是错的 ⇒ 被挡的件该帧不可观测 ⇒ 进未覆盖槽";

/// 缺省分辨率(与 C′ 的 1600×1200 **故意不同**)。
const DEFAULT_WIDTH: u32 = 320;
const DEFAULT_HEIGHT: u32 = 240;
/// 画面留边(像素)。
const MARGIN: f64 = 8.0;

// ===========================================================================
// 一、输入解析(与 C′ 同一套几何口径,但只读 parts / camera)
// ===========================================================================

struct Attr {
    dim: Option<String>,
    value: Json,
}

/// 空间定义里的一个成员。
struct Member {
    id: String,
    position: [f64; 3],
    attrs: Vec<(String, Attr)>,
}

impl Member {
    fn attr(&self, name: &str) -> Option<&Attr> {
        self.attrs.iter().find(|(key, _)| key == name).map(|(_, v)| v)
    }
}

/// 映射表里的一个条目(只取几何与颜色;**不读** materials / lights / dynamics)。
struct MapEntry {
    part_id: String,
    member_id: Option<String>,
    role: String,
    kind: String,
    anchor: String,
    size: Option<[f64; 3]>,
    offset: [f64; 3],
    color: Option<[f64; 3]>,
}

/// 映射表 `members` 段的成员级声明。
struct MemberDecl {
    member_id: String,
    own_part: bool,
}

/// 一个装配件(盒)。
struct Part {
    part_id: String,
    member_id: String,
    role: String,
    size: [f64; 3],
    center: [f64; 3],
    center_offset: [f64; 3],
    color: [f64; 3],
}

impl Part {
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

    /// 盒 = 12 个三角面(与 C′ 同一套面序,免得"几何不同"混进对比里)。
    fn triangles(&self) -> Vec<[[f64; 3]; 3]> {
        let p = self.corners();
        let faces = [
            [0, 3, 2, 1],
            [4, 5, 6, 7],
            [0, 1, 5, 4],
            [1, 2, 6, 5],
            [2, 3, 7, 6],
            [3, 0, 4, 7],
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

fn collect_members(space: &Json) -> Result<Vec<Member>, String> {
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
                attrs.push((
                    name.clone(),
                    Attr {
                        dim: spec.get("dim").and_then(|d| d.as_str()).map(|d| d.to_string()),
                        value: spec.get("value").cloned().unwrap_or(Json::Null),
                    },
                ));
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

fn collect_map_entries(map: &Json) -> Result<Vec<MapEntry>, String> {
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
        let anchor = entry
            .get("anchor")
            .and_then(|v| v.as_str())
            .unwrap_or("center")
            .to_string();
        let size = match entry.get("size") {
            None | Some(Json::Null) => None,
            Some(Json::Arr(list)) => {
                let mut dims = [0.0_f64; 3];
                for (index, slot) in dims.iter_mut().enumerate() {
                    *slot = list.get(index).and_then(number).ok_or_else(|| {
                        format!("条目 {part_id} 的 size 不是三个数字(单位:米)")
                    })?;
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

fn collect_member_decls(map: &Json) -> Vec<MemberDecl> {
    let mut out = Vec::new();
    if let Some(list) = map.get("members").and_then(|v| v.as_arr()) {
        for item in list {
            out.push(MemberDecl {
                member_id: item
                    .get("member_id")
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .to_string(),
                own_part: item
                    .get("own_part")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false),
            });
        }
    }
    out
}

/// 从成员继承几何尺寸(`geom_size_x/y/z`,量纲必须是 "m")。
fn inherit_size(member: &Member, part_id: &str) -> Result<[f64; 3], String> {
    let mut out = [0.0_f64; 3];
    for (index, name) in ["geom_size_x", "geom_size_y", "geom_size_z"].iter().enumerate() {
        let attr = member
            .attr(name)
            .ok_or_else(|| format!("条目 {part_id}:成员 {} 没有属性 {name}", member.id))?;
        match attr.dim.as_deref() {
            Some("m") => {}
            other => {
                return Err(format!(
                    "条目 {part_id}:成员 {} 的 {name} 的 dim 是 {other:?},必须是 \"m\"",
                    member.id
                ))
            }
        }
        let value = number(&attr.value)
            .ok_or_else(|| format!("条目 {part_id}:成员 {} 的 {name} 不是数字", member.id))?;
        if value <= 0.0 {
            return Err(format!("条目 {part_id}:成员 {} 的 {name} <= 0", member.id));
        }
        out[index] = value;
    }
    Ok(out)
}

/// 解析成装配件(与 C′ 的 `resolve_parts` 同一口径)。
fn resolve_parts(
    members: &[Member],
    entries: &[MapEntry],
    decls: &[MemberDecl],
) -> Result<Vec<Part>, String> {
    let mut out = Vec::new();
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
        if entry.kind == "own" {
            if let Some(member) = member {
                if let Some(decl) = decls.iter().find(|d| d.member_id == member.id) {
                    if !decl.own_part {
                        continue; // 本体件不画(与 C′ 同口径)
                    }
                }
            }
        }
        let size = match entry.size {
            Some(size) => size,
            None => match member {
                Some(member) => inherit_size(member, &entry.part_id)?,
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
                // role 默认色(确定性)—— 与 C′ 的 ROLE_COLORS 同一套。
                match entry.role.as_str() {
                    "structure" => [0.55, 0.56, 0.58],
                    "motion" => [0.13, 0.42, 0.78],
                    "sensing" => [0.10, 0.70, 0.70],
                    "target" => [0.62, 0.40, 0.20],
                    _ => [0.42, 0.42, 0.44],
                }
            }
        };
        let base = member.map(|m| m.position).unwrap_or([0.0, 0.0, 0.0]);
        let center = if entry.anchor == "base" {
            [
                base[0] + entry.offset[0],
                base[1] + entry.offset[1],
                base[2] + entry.offset[2] + size[2] / 2.0,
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
        out.push(Part {
            part_id: entry.part_id.clone(),
            member_id: entry.member_id.clone().unwrap_or_else(|| "(装饰件)".to_string()),
            role: entry.role.clone(),
            size,
            center,
            center_offset,
            color,
        });
    }
    // ★ 稳定排序(与 C′ 同口径)⇒ 掩码序号可对照。
    out.sort_by(|a, b| a.part_id.cmp(&b.part_id));
    Ok(out)
}

/// 相机内参(从空间定义的 `camera` 成员读)。
struct Camera {
    member_id: String,
    resolution_x_px: u32,
    resolution_y_px: u32,
    pixel_size_um: f64,
    focal_len_m: f64,
}

// ===========================================================================
// 二、正交投影 + 画家算法
// ===========================================================================

/// 视图基(世界 → 视图)。
struct Basis {
    eye: [f64; 3],
    right: [f64; 3],
    up: [f64; 3],
    forward: [f64; 3],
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
        return Err("方向向量退化".to_string());
    }
    Ok([a[0] / len, a[1] / len, a[2] / len])
}

impl Basis {
    fn build(extrinsic_eye: [f64; 3], target: [f64; 3], up: [f64; 3]) -> Result<Basis, String> {
        let forward = normalize(sub(target, extrinsic_eye))?;
        let right = normalize(cross(forward, up))?;
        let true_up = cross(right, forward);
        Ok(Basis {
            eye: extrinsic_eye,
            right,
            up: true_up,
            forward,
        })
    }

    /// 世界点 → 视图坐标(x 右 · y 上 · z 向前)。
    fn to_view(&self, p: [f64; 3]) -> [f64; 3] {
        let d = sub(p, self.eye);
        [dot(d, self.right), dot(d, self.up), dot(d, self.forward)]
    }
}

/// 正交投影的取景(自动框住整场景)。
struct OrthoView {
    center_u: f64,
    center_v: f64,
    scale: f64, // 像素 / 米
}

fn fit_ortho(parts: &[Part], basis: &Basis, width: u32, height: u32) -> OrthoView {
    let mut min_u = f64::INFINITY;
    let mut max_u = f64::NEG_INFINITY;
    let mut min_v = f64::INFINITY;
    let mut max_v = f64::NEG_INFINITY;
    for part in parts {
        for corner in part.corners() {
            let view = basis.to_view(corner);
            min_u = min_u.min(view[0]);
            max_u = max_u.max(view[0]);
            min_v = min_v.min(view[1]);
            max_v = max_v.max(view[1]);
        }
    }
    if !min_u.is_finite() {
        return OrthoView {
            center_u: 0.0,
            center_v: 0.0,
            scale: 1.0,
        };
    }
    let span_u = (max_u - min_u).max(1.0e-6);
    let span_v = (max_v - min_v).max(1.0e-6);
    let usable_w = (width as f64 - 2.0 * MARGIN).max(1.0);
    let usable_h = (height as f64 - 2.0 * MARGIN).max(1.0);
    let scale = (usable_w / span_u).min(usable_h / span_v);
    OrthoView {
        center_u: (min_u + max_u) / 2.0,
        center_v: (min_v + max_v) / 2.0,
        scale,
    }
}

/// 帧缓冲(RGB + 掩码;**没有深度缓冲** —— 画家算法不测深度)。
struct Frame {
    width: u32,
    height: u32,
    rgb: Vec<u8>,
    mask: Vec<u16>,
}

/// 边函数(f64 —— 刻意与 C′ 的定点路径不同)。
fn edge(ax: f64, ay: f64, bx: f64, by: f64, px: f64, py: f64) -> f64 {
    (bx - ax) * (py - ay) - (by - ay) * (px - ax)
}

/// 填一个三角形(**覆盖**写 —— 画家算法:后画的盖住先画的)。
fn fill_triangle(frame: &mut Frame, tri: [[f64; 2]; 3], color: [u8; 3], part_index: u16) {
    let mut v = tri;
    let area = edge(v[0][0], v[0][1], v[1][0], v[1][1], v[2][0], v[2][1]);
    if area == 0.0 {
        return;
    }
    if area < 0.0 {
        // 翻转顶点顺序 ⇒ 面积符号统一(大小不用,只判符号)。
        v.swap(1, 2);
    }
    let min_x = v.iter().map(|p| p[0]).fold(f64::INFINITY, f64::min);
    let max_x = v.iter().map(|p| p[0]).fold(f64::NEG_INFINITY, f64::max);
    let min_y = v.iter().map(|p| p[1]).fold(f64::INFINITY, f64::min);
    let max_y = v.iter().map(|p| p[1]).fold(f64::NEG_INFINITY, f64::max);
    let x0 = (min_x.floor() as i64).max(0);
    let x1 = ((max_x.floor() as i64).min(frame.width as i64 - 1)).max(0);
    let y0 = (min_y.floor() as i64).max(0);
    let y1 = ((max_y.floor() as i64).min(frame.height as i64 - 1)).max(0);
    for py in y0..=y1 {
        for px in x0..=x1 {
            let sx = px as f64 + 0.5;
            let sy = py as f64 + 0.5;
            let w0 = edge(v[1][0], v[1][1], v[2][0], v[2][1], sx, sy);
            let w1 = edge(v[2][0], v[2][1], v[0][0], v[0][1], sx, sy);
            let w2 = edge(v[0][0], v[0][1], v[1][0], v[1][1], sx, sy);
            if w0 < 0.0 || w1 < 0.0 || w2 < 0.0 {
                continue;
            }
            let index = py as usize * frame.width as usize + px as usize;
            frame.rgb[index * 3] = color[0];
            frame.rgb[index * 3 + 1] = color[1];
            frame.rgb[index * 3 + 2] = color[2];
            frame.mask[index] = part_index;
        }
    }
}

/// 渲一帧:**正交投影 + 画家算法 + 高度渐变单色**。
fn render_frame(parts: &[Part], basis: &Basis, view: &OrthoView, width: u32, height: u32) -> Frame {
    let mut frame = Frame {
        width,
        height,
        rgb: vec![255u8; width as usize * height as usize * 3],
        mask: vec![0u16; width as usize * height as usize],
    };
    // 画家算法:件按**中心深度**从远到近画(近的盖住远的)⇒ 遮挡是错的(声明过)。
    let mut order: Vec<usize> = (0..parts.len()).collect();
    let depths: Vec<f64> = parts
        .iter()
        .map(|part| basis.to_view(part.center)[2])
        .collect();
    order.sort_by(|a, b| {
        depths[*b]
            .partial_cmp(&depths[*a])
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| parts[*a].part_id.cmp(&parts[*b].part_id))
    });
    // 高度渐变:按件中心的 z 位置调亮度(与光照无关 ⇒ 与 C′ 的 Lambert 明显不同)。
    let mut min_z = f64::INFINITY;
    let mut max_z = f64::NEG_INFINITY;
    for part in parts {
        min_z = min_z.min(part.center[2]);
        max_z = max_z.max(part.center[2]);
    }
    let span_z = (max_z - min_z).max(1.0e-9);
    for index in order {
        let part = &parts[index];
        let part_index = (index + 1) as u16;
        let t = ((part.center[2] - min_z) / span_z).clamp(0.0, 1.0);
        let brightness = 0.55 + 0.45 * t;
        let color = [
            (part.color[0].clamp(0.0, 1.0) * 255.0 * brightness).round() as u8,
            (part.color[1].clamp(0.0, 1.0) * 255.0 * brightness).round() as u8,
            (part.color[2].clamp(0.0, 1.0) * 255.0 * brightness).round() as u8,
        ];
        for triangle in part.triangles() {
            let mut screen = [[0.0_f64; 2]; 3];
            for (slot, corner) in triangle.iter().enumerate() {
                let view_point = basis.to_view(*corner);
                screen[slot] = [
                    (width as f64) / 2.0 + (view_point[0] - view.center_u) * view.scale,
                    (height as f64) / 2.0 - (view_point[1] - view.center_v) * view.scale,
                ];
            }
            fill_triangle(&mut frame, screen, color, part_index);
        }
    }
    frame
}

// ===========================================================================
// 三、内核(只用于取判定记录;几何**不**随状态动)
// ===========================================================================

/// 跑内核(照 `store_roundtrip.rs::run_kernel()` 的做法)⇒ 判定记录在里面。
fn run_kernel(
    definition: &Json,
    steps: i64,
    judge: Option<&str>,
    dump: Option<&Path>,
) -> Result<Vec<Json>, String> {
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
    if let Some(criterion) = judge {
        request.set(
            "judge",
            jobj! {
                "criterion" => Json::from_str(criterion),
                "targets" => Json::from_str("all_pairs"),
            },
        );
    }
    let envelope = json::normalize(&simspace_kernel::envelope::run_request(&request));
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
    if status != "normal" {
        // 带判定时内核状态可能是 invalid,但**判定记录照样有** ⇒ 照样可比。
        if judge.is_none() {
            let code = envelope
                .get("error")
                .and_then(|e| e.get("code"))
                .and_then(|c| c.as_str())
                .unwrap_or("?")
                .to_string();
            return Err(format!("内核跑空间定义失败:status={status} error.code={code}"));
        }
    }
    let snapshots = envelope
        .get("probes")
        .and_then(|p| p.get("snapshots"))
        .and_then(|s| s.as_arr())
        .cloned()
        .unwrap_or_default();
    Ok(snapshots)
}

// ===========================================================================
// 四、产物
// ===========================================================================

fn json_f64(value: f64) -> Json {
    Json::from_f64(value)
}

fn json_vec3(v: [f64; 3]) -> Json {
    Json::arr(vec![json_f64(v[0]), json_f64(v[1]), json_f64(v[2])])
}

fn fnv1a64(bytes: &[u8]) -> u64 {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for byte in bytes {
        hash ^= *byte as u64;
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    }
    hash
}

fn usage() -> String {
    "用法:alt_raster [选项]\n\
     \n\
     选项(都有默认值):\n\
     \x20 --space <路径>        空间定义 JSON(默认 apps/laser-engraver/space/le-engraver.json)\n\
     \x20 --map <路径>          视觉映射表 JSON(默认 apps/laser-engraver/catalog/visual-map.json)\n\
     \x20 --out <目录>          输出目录(默认 /tmp/alt-raster)\n\
     \x20 --resolution <WxH>    分辨率(缺省 320x240 —— 与 C′ 的 1600x1200 **故意不同**)\n\
     \x20 --frames <N>          帧数(缺省 1;几何静态 ⇒ 各帧像素相同)\n\
     \x20 --eye x,y,z           眼点(不给 ⇒ 确定性自动取景)\n\
     \x20 --target x,y,z        目标点(不给 ⇒ 场景质心)\n\
     \x20 --up x,y,z            上方向(缺省 0,0,1)\n\
     \x20 --state <步数>        跑内核 N 步(只用于取状态记录与判定记录;**几何不随状态动**)\n\
     \x20 --dump-envelope <路径> 把内核信封(含判定记录)导出来(与 C′ 同名同义)\n\
     \x20 --help                打印这段说明\n\
     \n\
     产物契约与 C′ 完全一致:manifest.json + raw/frame_%05d.rgb + raw/frame_%05d.mask。\n\
     退出码:0 成功 · 1 输入/映射表有问题(未产出) · 2 用法错或文件读不到"
        .to_string()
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

fn parse_resolution(text: &str) -> Result<(u32, u32), String> {
    let (left, right) = text
        .split_once(['x', 'X'])
        .ok_or_else(|| format!("--resolution 要写成 宽x高(例如 320x240),收到 {text:?}"))?;
    let width: u32 = left
        .trim()
        .parse()
        .map_err(|_| format!("--resolution 的宽 {left:?} 不是正整数"))?;
    let height: u32 = right
        .trim()
        .parse()
        .map_err(|_| format!("--resolution 的高 {right:?} 不是正整数"))?;
    if width < 1 || height < 1 {
        return Err(format!("--resolution 的宽高必须 ≥ 1(收到 {width}x{height})"));
    }
    Ok((width, height))
}

fn main() -> std::process::ExitCode {
    let mut space_path = PathBuf::from("apps/laser-engraver/space/le-engraver.json");
    let mut map_path = PathBuf::from("apps/laser-engraver/catalog/visual-map.json");
    let mut out_dir = PathBuf::from("/tmp/alt-raster");
    let mut resolution = (DEFAULT_WIDTH, DEFAULT_HEIGHT);
    let mut frames: i64 = 1;
    let mut eye: Option<[f64; 3]> = None;
    let mut target: Option<[f64; 3]> = None;
    let mut up: Option<[f64; 3]> = None;
    let mut state_steps: Option<i64> = None;
    let mut dump_envelope: Option<PathBuf> = None;

    let args: Vec<String> = std::env::args().skip(1).collect();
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
                return std::process::ExitCode::from(0);
            }
            "--space" => match value() {
                Ok(v) => space_path = PathBuf::from(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return std::process::ExitCode::from(2);
                }
            },
            "--map" => match value() {
                Ok(v) => map_path = PathBuf::from(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return std::process::ExitCode::from(2);
                }
            },
            "--out" => match value() {
                Ok(v) => out_dir = PathBuf::from(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return std::process::ExitCode::from(2);
                }
            },
            "--resolution" => match value().and_then(|v| parse_resolution(&v)) {
                Ok(v) => resolution = v,
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return std::process::ExitCode::from(2);
                }
            },
            "--frames" => match value().and_then(|v| v.parse::<i64>().map_err(|_| "解析失败".to_string())) {
                Ok(v) => frames = v,
                Err(_) => {
                    eprintln!("用法错:--frames 要一个整数");
                    return std::process::ExitCode::from(2);
                }
            },
            "--eye" => match value().and_then(|v| parse_vec3(&v, "--eye")) {
                Ok(v) => eye = Some(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return std::process::ExitCode::from(2);
                }
            },
            "--target" => match value().and_then(|v| parse_vec3(&v, "--target")) {
                Ok(v) => target = Some(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return std::process::ExitCode::from(2);
                }
            },
            "--up" => match value().and_then(|v| parse_vec3(&v, "--up")) {
                Ok(v) => up = Some(v),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return std::process::ExitCode::from(2);
                }
            },
            "--state" => match value().and_then(|v| v.parse::<i64>().map_err(|_| "解析失败".to_string())) {
                Ok(v) => state_steps = Some(v),
                Err(_) => {
                    eprintln!("用法错:--state 要一个整数");
                    return std::process::ExitCode::from(2);
                }
            },
            "--dump-envelope" => match value() {
                Ok(v) => dump_envelope = Some(PathBuf::from(v)),
                Err(err) => {
                    eprintln!("用法错:{err}");
                    return std::process::ExitCode::from(2);
                }
            },
            other => {
                eprintln!("用法错:不认识的参数 {other}\n\n{}", usage());
                return std::process::ExitCode::from(2);
            }
        }
        index += 1;
    }
    if frames < 1 {
        eprintln!("用法错:--frames 至少要 1");
        return std::process::ExitCode::from(2);
    }

    // ---- 读文件(读不到 ⇒ 退出码 2)----
    let space_bytes = match std::fs::read(&space_path) {
        Ok(bytes) => bytes,
        Err(err) => {
            eprintln!("读不到空间定义文件 {}:{err}", space_path.display());
            return std::process::ExitCode::from(2);
        }
    };
    let map_bytes = match std::fs::read(&map_path) {
        Ok(bytes) => bytes,
        Err(err) => {
            eprintln!("读不到视觉映射表文件 {}:{err}", map_path.display());
            return std::process::ExitCode::from(2);
        }
    };
    let space = match json::parse(&String::from_utf8_lossy(&space_bytes)) {
        Ok(value) => value,
        Err(err) => {
            eprintln!("空间定义 {} 不是合法 JSON:{err}", space_path.display());
            return std::process::ExitCode::from(1);
        }
    };
    let map = match json::parse(&String::from_utf8_lossy(&map_bytes)) {
        Ok(value) => value,
        Err(err) => {
            eprintln!("视觉映射表 {} 不是合法 JSON:{err}", map_path.display());
            return std::process::ExitCode::from(1);
        }
    };

    // ---- 解析(内容有问题 ⇒ 退出码 1)----
    let members = match collect_members(&space) {
        Ok(members) => members,
        Err(err) => {
            eprintln!("空间定义有问题:{err}");
            return std::process::ExitCode::from(1);
        }
    };
    let entries = match collect_map_entries(&map) {
        Ok(entries) => entries,
        Err(err) => {
            eprintln!("视觉映射表有问题:{err}");
            return std::process::ExitCode::from(1);
        }
    };
    let decls = collect_member_decls(&map);
    let parts = match resolve_parts(&members, &entries, &decls) {
        Ok(parts) => parts,
        Err(err) => {
            eprintln!("几何解析失败:{err}");
            return std::process::ExitCode::from(1);
        }
    };
    if parts.is_empty() {
        eprintln!("没有可画的装配件 ⇒ 未产出");
        return std::process::ExitCode::from(1);
    }

    // ---- 相机内参(从 `camera` 成员读)----
    let camera_member = match members.iter().find(|m| m.id == "camera") {
        Some(member) => member,
        None => {
            eprintln!("空间定义里没有 camera 成员(相机是成员,SP-43)");
            return std::process::ExitCode::from(1);
        }
    };
    let num_attr = |name: &str| -> Result<f64, String> {
        let attr = camera_member
            .attr(name)
            .ok_or_else(|| format!("camera 成员没有属性 {name}"))?;
        number(&attr.value).ok_or_else(|| format!("camera 成员的 {name} 不是数字"))
    };
    let camera = match (|| -> Result<Camera, String> {
        let res_x = num_attr("resolution_x_px")?;
        let res_y = num_attr("resolution_y_px")?;
        let pixel_um = num_attr("pixel_size_um")?;
        let focal = num_attr("lens_focal_len")?;
        if res_x < 1.0 || res_y < 1.0 || pixel_um <= 0.0 || focal <= 0.0 {
            return Err("camera 内参不合法".to_string());
        }
        Ok(Camera {
            member_id: camera_member.id.clone(),
            resolution_x_px: res_x as u32,
            resolution_y_px: res_y as u32,
            pixel_size_um: pixel_um,
            focal_len_m: focal,
        })
    })() {
        Ok(camera) => camera,
        Err(err) => {
            eprintln!("相机读不出来:{err}");
            return std::process::ExitCode::from(1);
        }
    };

    // ---- 取景(确定性自动取景)----
    let mut centroid = [0.0_f64; 3];
    for part in &parts {
        for index in 0..3 {
            centroid[index] += part.center[index];
        }
    }
    for slot in centroid.iter_mut() {
        *slot /= parts.len() as f64;
    }
    let target_point = target.unwrap_or(centroid);
    let up_vector = up.unwrap_or([0.0, 0.0, 1.0]);
    let eye_point = match eye {
        Some(eye) => eye,
        None => {
            // 固定方位(与 C′ 的自动取景**故意不同**)+ 按场景尺度定距离。
            let dir = normalize([0.6, -0.8, 0.5]).unwrap_or([0.0, 0.0, 1.0]);
            let mut radius = 0.0_f64;
            for part in &parts {
                radius = radius.max(norm(sub(part.center, target_point)) + norm(part.size) / 2.0);
            }
            let distance = (radius * 2.5).max(0.5);
            [
                target_point[0] + dir[0] * distance,
                target_point[1] + dir[1] * distance,
                target_point[2] + dir[2] * distance,
            ]
        }
    };
    let basis = match Basis::build(eye_point, target_point, up_vector) {
        Ok(basis) => basis,
        Err(err) => {
            eprintln!("取景不合法:{err}(up 与视线不能平行)");
            return std::process::ExitCode::from(1);
        }
    };

    // ---- 动态模式:跑内核(只为拿状态记录与判定记录;几何**不**随状态动)----
    let mut snapshots: Vec<Json> = Vec::new();
    if let Some(steps) = state_steps {
        let judge_criterion: Option<String> = dump_envelope.as_ref().and_then(|_| {
            space
                .get("criteria")
                .and_then(|c| c.as_arr())
                .and_then(|items| items.first())
                .and_then(|item| item.get("id"))
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
        });
        snapshots = match run_kernel(
            &space,
            steps,
            judge_criterion.as_deref(),
            dump_envelope.as_deref(),
        ) {
            Ok(snapshots) => snapshots,
            Err(err) => {
                eprintln!("跑内核失败:{err}");
                return std::process::ExitCode::from(1);
            }
        };
    }

    // ---- 出图 ----
    let width = resolution.0;
    let height = resolution.1;
    let raw_dir = out_dir.join("raw");
    if let Err(err) = std::fs::create_dir_all(&raw_dir) {
        eprintln!("建不了输出目录 {}:{err}", raw_dir.display());
        return std::process::ExitCode::from(1);
    }
    let view = fit_ortho(&parts, &basis, width, height);
    let frame_count = if snapshots.is_empty() {
        frames
    } else {
        snapshots.len() as i64
    };
    let mut frame_entries: Vec<Json> = Vec::new();
    let mut visible_counts: Vec<usize> = vec![0; parts.len()];
    for frame in 0..frame_count {
        let image = render_frame(&parts, &basis, &view, width, height);
        let rgb_name = format!("raw/frame_{:05}.rgb", frame);
        let mask_name = format!("raw/frame_{:05}.mask", frame);
        if let Err(err) = std::fs::write(out_dir.join(&rgb_name), &image.rgb) {
            eprintln!("写不了帧体 {rgb_name}:{err}");
            return std::process::ExitCode::from(1);
        }
        let mut mask_bytes = Vec::with_capacity(image.mask.len() * 2);
        for value in &image.mask {
            mask_bytes.extend_from_slice(&value.to_le_bytes());
        }
        if let Err(err) = std::fs::write(out_dir.join(&mask_name), &mask_bytes) {
            eprintln!("写不了掩码 {mask_name}:{err}");
            return std::process::ExitCode::from(1);
        }
        for (index, value) in image.mask.iter().enumerate() {
            if *value > 0 {
                let slot = *value as usize - 1;
                if slot < visible_counts.len() {
                    visible_counts[slot] += 1;
                }
            }
            let _ = index;
        }
        // ★ 步标识与时间戳:动态模式取自那一步的快照;静态模式用 0(不用墙钟)。
        let (step, timestamp) = match snapshots.get(frame as usize) {
            Some(snapshot) => (
                snapshot.get("step").and_then(|v| v.as_i64()).unwrap_or(frame),
                snapshot.get("time").and_then(|v| v.as_f64()).unwrap_or(0.0),
            ),
            None => (frame, 0.0),
        };
        frame_entries.push(jobj! {
            "frame_id" => Json::from_i64(frame),
            "step" => Json::from_i64(step),
            "timestamp" => json_f64(timestamp),
            "camera_id" => Json::from_str(&camera.member_id),
            "width" => Json::from_i64(width as i64),
            "height" => Json::from_i64(height as i64),
            "channels" => Json::from_i64(3),
            "bytes_per_channel" => Json::from_i64(1),
            "pixel_format" => Json::from_str("rgb8"),
            "rgb_file" => Json::from_str(&rgb_name),
            "mask_file" => Json::from_str(&mask_name),
            "mask_format" => Json::from_str("u16_part_index"),
        });
    }

    // ---- 清单 ----
    let parts_json: Vec<Json> = parts
        .iter()
        .enumerate()
        .map(|(index, part)| {
            jobj! {
                "part_id" => Json::from_str(&part.part_id),
                "member_id" => Json::from_str(&part.member_id),
                "role" => Json::from_str(&part.role),
                "color" => json_vec3(part.color),
                "size" => json_vec3(part.size),
                "offset" => json_vec3(part.center_offset),
                "mask_id" => Json::from_i64((index + 1) as i64),
                "visible_pixels" => Json::from_i64(visible_counts[index] as i64),
                "visible_pixels_by_frame" => Json::arr(vec![Json::from_i64(
                    visible_counts[index] as i64
                )]),
            }
        })
        .collect();
    let hidden: Vec<Json> = parts
        .iter()
        .enumerate()
        .filter(|(index, _)| visible_counts[*index] == 0)
        .map(|(_, part)| Json::from_str(&part.part_id))
        .collect();
    // 目标处 1 像素代表多少米(正交投影:1 像素 = 1 / scale 米)。
    let pixel_scale_m = 1.0 / view.scale;
    let provenance = jobj! {
        "space_id" => Json::from_str(
            space_path
                .file_stem()
                .map(|s| s.to_string_lossy().to_string())
                .unwrap_or_else(|| "space".to_string())
                .as_str(),
        ),
        "definition_hash" => Json::from_str(&format!("fnv1a64:{:016x}", fnv1a64(&space_bytes))),
        "variant" => Json::from_str(""),
        "overrides" => Json::arr(Vec::new()),
        "parallelism_cost" => Json::from_str(PARALLELISM_COST),
        "occlusion" => Json::from_str(OCCLUSION_NOTE),
        "mask_index_convention" => Json::from_str(MASK_INDEX_CONVENTION),
        "parts_not_drawn" => Json::arr(hidden),
        "declarations_consumed" => Json::arr(vec![
            Json::from_str(&format!("空间定义:{} 个成员", members.len())),
            Json::from_str("相机内参(成员 camera):resolution_x_px / resolution_y_px / pixel_size_um / lens_focal_len"),
            Json::from_str(&format!("视觉映射表:{} 条装配件条目(只读几何与颜色)", entries.len())),
            Json::from_str("★ 本后端**不读** materials / lights / dynamics 段 ⇒ 没有材质、没有光照、件不随状态动"),
        ]),
        "state_source" => Json::from_str(&match state_steps {
            Some(steps) => format!("内核快照(snapshots 探针)· 跑 {steps} 步 · 帧的 step/time 取自该步快照(几何不随状态动)"),
            None => "无(静态模式:几何不随状态变化)".to_string(),
        }),
        "pixel_scale_m" => json_f64(pixel_scale_m),
        "resolution_override" => Json::from_str(&format!(
            "{width}x{height}(本后端固定用自己的分辨率;与 camera 成员的 resolution_x_px/y_px 无关)"
        )),
    };
    let manifest = jobj! {
        "format" => Json::from_str(FORMAT),
        "renderer" => jobj! {
            "name" => Json::from_str(RENDERER_NAME),
            "version" => Json::from_str(RENDERER_VERSION),
            "seed" => Json::from_i64(0),
            "note" => Json::from_str(RENDERER_NOTE),
            // ★ 轨/确定性/模式/能力(1.1)⇒ 存储层与调用方看到的字段与另两个后端同形。
            "track" => Json::from_str("display"),
            "deterministic" => Json::from_str("free"),
            "deterministic_claim" => Json::from_str("画家算法 + f64 浮点 ⇒ 不承诺逐字节可复现"),
            "mode" => Json::from_str("free"),
            "capabilities" => jobj! {
                "shading" => Json::arr(vec![Json::from_str("flat")]),
                "aa" => Json::arr(vec![Json::from_str("none")]),
                "tone_mapping" => Json::arr(vec![Json::from_str("none")]),
                "shadows" => Json::Bool(false),
                "ssao" => Json::Bool(false),
                "detail_maps" => Json::Bool(false),
                "geometry" => Json::arr(vec![Json::from_str("box")]),
                "asset_formats" => Json::arr(Vec::new()),
                "gi" => Json::Bool(false),
                "displacement" => Json::Bool(false),
                "post" => Json::arr(Vec::new()),
            },
        },
        "camera" => jobj! {
            "member_id" => Json::from_str(&camera.member_id),
            "resolution_x_px" => Json::from_i64(camera.resolution_x_px as i64),
            "resolution_y_px" => Json::from_i64(camera.resolution_y_px as i64),
            "pixel_size_um" => json_f64(camera.pixel_size_um),
            "lens_focal_len_m" => json_f64(camera.focal_len_m),
            "extrinsic" => jobj! {
                "eye" => json_vec3(eye_point),
                "target" => json_vec3(target_point),
                "up" => json_vec3(up_vector),
            },
        },
        "provenance" => provenance,
        "parts" => Json::arr(parts_json),
        "frames" => Json::arr(frame_entries),
    };
    let manifest_path = out_dir.join("manifest.json");
    if let Err(err) = std::fs::write(&manifest_path, json::to_string_pretty(&manifest)) {
        eprintln!("写不了 manifest {}:{err}", manifest_path.display());
        return std::process::ExitCode::from(1);
    }
    eprintln!(
        "渲完:{} 帧 · {}x{} · {} 个装配件 · 正交投影 + 画家算法(不做 z 缓冲)",
        frame_count, width, height, parts.len()
    );
    eprintln!("产物:{}(manifest.json + raw/frame_*.rgb + raw/frame_*.mask)", out_dir.display());
    std::process::ExitCode::from(0)
}
