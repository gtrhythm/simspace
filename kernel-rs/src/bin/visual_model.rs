//! **由定义生成视觉**:空间定义 + 视觉映射表 ⇒ 三维示意装配(STL / OBJ / SVG)。
//!
//! ★ **为什么要有这条通路**:"算出来的机器"(物理侧:功能粒度的成员)与
//!   "看起来的机器"(视觉侧:装配粒度的装配件)此前是两套手工几何
//!   (见 [`machine_model.rs`](./machine_model.rs) —— 手写 16 件、**不读定义**))。
//!   本二进制把视觉侧改成**由定义生成**:成员的几何属性(带量纲)+ 一张
//!   成员↔装配件映射表 ⇒ 同一份数出图 ⇒ 视觉与物理同源、可审计。
//!
//! ★ **本文件只新增,不动内核语义**:不碰 `machine_model.rs`(手写参考实现)、
//!   不碰空间定义、不碰映射表 —— 只**读**它们、**写** `apps/laser-engraver/media/`。
//!
//! ★ **零第三方依赖**:只用 std + 本 crate 的 [`simspace_kernel::json`]
//!   (ADR-0040:内核不许引 serde 之类)。
//!
//! ## 规则(与映射表 schema 严格一致)
//!
//! | 项 | 规则 |
//! |---|---|
//! | 形状 | 目前只用长方体(盒) |
//! | 尺寸 | 映射表条目的 `size`(米)优先;`size: null` ⇒ 继承成员的 `geom_size_x/y/z`(米) |
//! | 位置 | 成员的 `pose.position` + 映射表条目的 `offset`(= 盒的最小角) |
//! | 颜色 | 映射表条目的 `color`(RGB 0–1);缺省 ⇒ 按 `role` 取**确定性**默认色(不许随机) |
//!
//! 用法:
//! ```text
//! visual_model [--space <空间定义.json>] [--map <visual-map.json>] [--out <输出目录>]
//! ```
//! 默认:`apps/laser-engraver/space/le-engraver.json` ·
//! `apps/laser-engraver/catalog/visual-map.json` · `apps/laser-engraver/media`。
//!
//! 退出码:`0` 成功 · `1` 定义/映射表有问题(未生成图)· `2` 用法错或文件读不到。

use std::path::{Path, PathBuf};

use simspace_kernel::json::{self, Json};

/// 按 `role` 给的**确定性**默认色(RGB 0–1)—— 缺 `color` 时用这里,不许随机。
const ROLE_COLORS: &[(&str, [f64; 3])] = &[
    ("structure", [0.55, 0.56, 0.58]), // 灰
    ("motion", [0.13, 0.42, 0.78]),    // 蓝
    ("sensing", [0.10, 0.70, 0.70]),   // 青
    ("target", [0.62, 0.40, 0.20]),    // 棕
    ("decorative", [0.42, 0.42, 0.44]),// 装饰件:中性灰(明确区别于物理件)
];

/// 一个属性(带量纲)。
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

/// 生成出来的一个装配件(盒)。
struct Part {
    part_id: String,
    member_id: String,
    role: String,
    size: [f64; 3],
    position: [f64; 3],
    color: [f64; 3],
    size_source: String,
    color_source: String,
}

impl Part {
    /// 盒的 8 个角(下标 0–3 = z0 面,4–7 = z1 面)。
    fn corners(&self) -> [[f64; 3]; 8] {
        let (x, y, z) = (self.position[0], self.position[1], self.position[2]);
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

    /// 三角化:盒 = 12 个三角面(法线朝外)。
    fn triangles(&self) -> Vec<[f64; 9]> {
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
            out.push([a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]]);
            out.push([a[0], a[1], a[2], c[0], c[1], c[2], d[0], d[1], d[2]]);
        }
        out
    }

    /// 线框的 12 条棱(给等轴测 SVG)。
    fn edges(&self) -> Vec<([f64; 3], [f64; 3])> {
        let p = self.corners();
        [
            (0, 1),
            (1, 2),
            (2, 3),
            (3, 0),
            (4, 5),
            (5, 6),
            (6, 7),
            (7, 4),
            (0, 4),
            (1, 5),
            (2, 6),
            (3, 7),
        ]
        .iter()
        .map(|(a, b)| (p[*a], p[*b]))
        .collect()
    }
}

fn number(value: &Json) -> Option<f64> {
    value.as_f64()
}

/// 读一个 JSON 文件;缺文件/坏 JSON ⇒ 清楚的错误(不 panic)。
fn read_json(path: &Path, what: &str) -> Result<Json, String> {
    let text = match std::fs::read_to_string(path) {
        Ok(text) => text,
        Err(err) => {
            return Err(format!(
                "读不到{what}文件 {}:{err}\n\
                 ⇒ 这条通路依赖它;如果它还没写好,请先写好再跑(不要用占位数据糊过去)",
                path.display()
            ))
        }
    };
    json::parse(&text).map_err(|err| format!("{what}文件 {} 不是合法 JSON:{err}", path.display()))
}

/// 从空间定义里抽出成员表。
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
                let dim = spec
                    .get("dim")
                    .and_then(|d| d.as_str())
                    .map(|d| d.to_string());
                let value = spec.get("value").cloned().unwrap_or(Json::Null);
                attrs.push((name.clone(), Attr { dim, value }));
            }
        }
        out.push(Member { id, position, attrs });
    }
    Ok(out)
}

/// 映射表里的一个条目。
struct MapEntry {
    part_id: String,
    member_id: Option<String>,
    role: String,
    size: Option<[f64; 3]>,
    offset: [f64; 3],
    color: Option<[f64; 3]>,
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
            size,
            offset,
            color,
        });
    }
    Ok(out)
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
fn inherit_size(member: &Member, part_id: &str) -> Result<[f64; 3], String> {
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
    Ok(out)
}

/// 把映射表 + 空间定义解析成一组装配件(纯函数 ⇒ 可被"跑两遍比颜色"那种检查复用)。
fn resolve_parts(
    members: &[Member],
    entries: &[MapEntry],
) -> Result<Vec<Part>, String> {
    let mut out = Vec::with_capacity(entries.len());
    for entry in entries {
        let member = match entry.member_id.as_deref() {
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
        let member: Option<&Member> = member;
        let (size, size_source) = match entry.size {
            Some(size) => (size, "映射表 size".to_string()),
            None => match member {
                Some(member) => (inherit_size(member, &entry.part_id)?, "成员 geom_size_*".to_string()),
                None => {
                    return Err(format!(
                        "条目 {}:role=decorative 且没给 size ⇒ 没有尺寸可画",
                        entry.part_id
                    ))
                }
            },
        };
        let (color, color_source) = match entry.color {
            Some(rgb) => (rgb, "映射表 color".to_string()),
            None => {
                let (rgb, known) = role_color(&entry.role);
                let note = if known { "" } else { "(未知 role ⇒ 中性灰)" };
                (
                    rgb,
                    format!("role={} 的默认色{note}", entry.role),
                )
            }
        };
        let base = member.map(|m| m.position).unwrap_or([0.0, 0.0, 0.0]);
        let position = [
            base[0] + entry.offset[0],
            base[1] + entry.offset[1],
            base[2] + entry.offset[2],
        ];
        out.push(Part {
            part_id: entry.part_id.clone(),
            member_id: entry.member_id.clone().unwrap_or_else(|| "(装饰件)".to_string()),
            role: entry.role.clone(),
            size,
            position,
            color,
            size_source,
            color_source,
        });
    }
    Ok(out)
}

/// 写二进制 STL(★ 法线必须是 f32 —— 写成 f64 文件格式就非法了)。
fn write_stl(path: &Path, parts: &[Part]) -> std::io::Result<usize> {
    let mut tris: Vec<[f64; 9]> = Vec::new();
    for part in parts {
        tris.extend(part.triangles());
    }
    let mut buf: Vec<u8> = Vec::with_capacity(84 + tris.len() * 50);
    buf.extend_from_slice(&[0u8; 80]); // 头(不用)
    buf.extend_from_slice(&(tris.len() as u32).to_le_bytes());
    for t in &tris {
        let ux = t[3] - t[0];
        let uy = t[4] - t[1];
        let uz = t[5] - t[2];
        let vx = t[6] - t[0];
        let vy = t[7] - t[1];
        let vz = t[8] - t[2];
        let nx = uy * vz - uz * vy;
        let ny = uz * vx - ux * vz;
        let nz = ux * vy - uy * vx;
        let len = (nx * nx + ny * ny + nz * nz).sqrt();
        if len > 0.0 {
            buf.extend_from_slice(&((nx / len) as f32).to_le_bytes());
            buf.extend_from_slice(&((ny / len) as f32).to_le_bytes());
            buf.extend_from_slice(&((nz / len) as f32).to_le_bytes());
        } else {
            buf.extend_from_slice(&[0u8; 12]);
        }
        for k in 0..3 {
            for c in 0..3 {
                buf.extend_from_slice(&(t[k * 3 + c] as f32).to_le_bytes());
            }
        }
        buf.extend_from_slice(&[0u8; 2]); // 属性字节
    }
    std::fs::write(path, buf)?;
    Ok(tris.len())
}

/// 写 OBJ(每个三角形三个顶点,不共享)。
fn write_obj(path: &Path, parts: &[Part]) -> std::io::Result<usize> {
    let mut out = String::new();
    out.push_str("# 激光雕刻机 · **由定义生成**的示意装配模型(单位:米)\n");
    out.push_str("# 由 kernel-rs/src/bin/visual_model.rs 生成\n");
    out.push_str("# 输入:空间定义(成员几何属性)+ 视觉映射表(成员↔装配件)\n");
    let mut faces = 0usize;
    for part in parts {
        out.push_str(&format!(
            "o {} # member={} role={} size={:.6}x{:.6}x{:.6} pos={:.6},{:.6},{:.6} color={:.3},{:.3},{:.3}\n",
            part.part_id,
            part.member_id,
            part.role,
            part.size[0],
            part.size[1],
            part.size[2],
            part.position[0],
            part.position[1],
            part.position[2],
            part.color[0],
            part.color[1],
            part.color[2]
        ));
        for t in part.triangles() {
            for k in 0..3 {
                out.push_str(&format!(
                    "v {:.6} {:.6} {:.6}\n",
                    t[k * 3],
                    t[k * 3 + 1],
                    t[k * 3 + 2]
                ));
            }
            faces += 1;
            out.push_str(&format!("f {} {} {}\n", faces * 3 - 2, faces * 3 - 1, faces * 3));
        }
    }
    std::fs::write(path, out)?;
    Ok(faces)
}

/// 等轴测 SVG 预览(线框)。
///
/// ★ **坑(ROADMAP T-5 记档)**:① viewBox 原点与等轴测 z 映射要正确
///   (z 越大越靠上);② 出图后**先量尺寸** —— 长宽比 > 200:1 的图片会把模型接口卡死
///   ⇒ 这里固定画布 1400×950,并在写盘前检查内容长宽比,退化就拒绝出图。
fn write_iso_svg(path: &Path, parts: &[Part], subtitle: &str) -> std::io::Result<(u32, u32)> {
    const CANVAS_W: f64 = 1400.0;
    const CANVAS_H: f64 = 950.0;
    let cos30 = 0.866_025_4_f64;
    let sin30 = 0.5_f64;
    let project = |x: f64, y: f64, z: f64| -> (f64, f64) { ((x - y) * cos30, (x + y) * sin30 - z) };
    let mut min_x = f64::INFINITY;
    let mut max_x = f64::NEG_INFINITY;
    let mut min_y = f64::INFINITY;
    let mut max_y = f64::NEG_INFINITY;
    for part in parts {
        for (a, b) in part.edges() {
            for p in [a, b] {
                let (sx, sy) = project(p[0], p[1], p[2]);
                min_x = min_x.min(sx);
                max_x = max_x.max(sx);
                min_y = min_y.min(sy);
                max_y = max_y.max(sy);
            }
        }
    }
    if !min_x.is_finite() || !min_y.is_finite() {
        return Ok((CANVAS_W as u32, CANVAS_H as u32));
    }
    let (w, h) = (max_x - min_x, max_y - min_y);
    // ★ 先量尺寸:内容长宽比 > 200:1 ⇒ 退化(会卡死模型接口)⇒ 拒绝出图。
    let ratio = (w / h.max(1e-9)).max(h / w.max(1e-9));
    if ratio > 200.0 {
        return Err(std::io::Error::other(format!(
            "模型退化:等轴测内容长宽比 {ratio:.1}:1 > 200:1 ⇒ 拒绝出图(这种图会把模型接口卡死)"
        )));
    }
    let scale = (CANVAS_W / w.max(1e-6)).min(CANVAS_H / h.max(1e-6));
    let off_x = (CANVAS_W - w * scale) / 2.0;
    let off_y = (CANVAS_H - h * scale) / 2.0;
    let map = |x: f64, y: f64, z: f64| -> (f64, f64) {
        let (sx, sy) = project(x, y, z);
        // ★ sy 越小越高(z 越大 sy 越小)⇒ 屏幕上 y = (sy - min_y) * scale
        (off_x + (sx - min_x) * scale, off_y + (sy - min_y) * scale)
    };
    let mut out = String::new();
    out.push_str(&format!(
        "<svg xmlns='http://www.w3.org/2000/svg' width='{CANVAS_W:.0}' height='{CANVAS_H:.0}' viewBox='0 0 {CANVAS_W:.0} {CANVAS_H:.0}'>\n"
    ));
    out.push_str("<rect width='100%' height='100%' fill='#ffffff'/>\n");
    out.push_str("<style>text{font-family:monospace;font-size:15px}</style>\n");
    for part in parts {
        let color = rgb_hex(part.color);
        for (a, b) in part.edges() {
            let (x1, y1) = map(a[0], a[1], a[2]);
            let (x2, y2) = map(b[0], b[1], b[2]);
            out.push_str(&format!(
                "<line x1='{x1:.1}' y1='{y1:.1}' x2='{x2:.1}' y2='{y2:.1}' stroke='{color}' stroke-width='1.4'><title>{}</title></line>\n",
                part.part_id
            ));
        }
    }
    // 图例(按 role 分色)
    let mut legend: Vec<(&str, [f64; 3])> = ROLE_COLORS.to_vec();
    legend.sort_by(|a, b| a.0.cmp(b.0));
    for (index, (name, color)) in legend.iter().enumerate() {
        let y = 30.0 + index as f64 * 24.0;
        let hex = rgb_hex(*color);
        out.push_str(&format!(
            "<rect x='30' y='{:.0}' width='16' height='16' fill='{hex}'/>\n<text x='54' y='{:.0}' fill='#222'>{name}</text>\n",
            y - 12.0,
            y
        ));
    }
    out.push_str(&format!(
        "<text x='30' y='{}' fill='#222'>{}</text>\n",
        CANVAS_H - 30.0,
        subtitle.replace('&', "&amp;")
    ));
    out.push_str("</svg>\n");
    std::fs::write(path, out)?;
    Ok((CANVAS_W as u32, CANVAS_H as u32))
}

fn rgb_hex(color: [f64; 3]) -> String {
    let channel = |value: f64| -> u8 {
        let scaled = (value.clamp(0.0, 1.0) * 255.0).round() as u8;
        scaled
    };
    format!("#{:02x}{:02x}{:02x}", channel(color[0]), channel(color[1]), channel(color[2]))
}

fn main() -> std::process::ExitCode {
    let mut space_path = PathBuf::from("apps/laser-engraver/space/le-engraver.json");
    let mut map_path = PathBuf::from("apps/laser-engraver/catalog/visual-map.json");
    let mut out_dir = PathBuf::from("apps/laser-engraver/media");
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut index = 0;
    while index < args.len() {
        match args[index].as_str() {
            "--space" => {
                index += 1;
                space_path = PathBuf::from(args.get(index).cloned().unwrap_or_default());
            }
            "--map" => {
                index += 1;
                map_path = PathBuf::from(args.get(index).cloned().unwrap_or_default());
            }
            "--out" => {
                index += 1;
                out_dir = PathBuf::from(args.get(index).cloned().unwrap_or_default());
            }
            other => {
                eprintln!("不认识的参数:{other}");
                eprintln!(
                    "用法:visual_model [--space <空间定义.json>] [--map <visual-map.json>] [--out <输出目录>]"
                );
                return std::process::ExitCode::from(2);
            }
        }
        index += 1;
    }

    let space = match read_json(&space_path, "空间定义") {
        Ok(value) => value,
        Err(err) => {
            eprintln!("⛔ {err}");
            return std::process::ExitCode::from(2);
        }
    };
    let map = match read_json(&map_path, "视觉映射表") {
        Ok(value) => value,
        Err(err) => {
            eprintln!("⛔ {err}");
            return std::process::ExitCode::from(2);
        }
    };
    let members = match collect_members(&space) {
        Ok(list) => list,
        Err(err) => {
            eprintln!("⛔ 空间定义有问题:{err}");
            return std::process::ExitCode::from(1);
        }
    };
    let entries = match collect_map_entries(&map) {
        Ok(list) => list,
        Err(err) => {
            eprintln!("⛔ 映射表有问题:{err}");
            return std::process::ExitCode::from(1);
        }
    };
    let parts = match resolve_parts(&members, &entries) {
        Ok(list) => list,
        Err(err) => {
            eprintln!("⛔ 解析失败:{err}");
            return std::process::ExitCode::from(1);
        }
    };
    if parts.is_empty() {
        eprintln!("⛔ 映射表里没有可画的装配件");
        return std::process::ExitCode::from(1);
    }
    if let Err(err) = std::fs::create_dir_all(&out_dir) {
        eprintln!("⛔ 建不了输出目录 {}:{err}", out_dir.display());
        return std::process::ExitCode::from(2);
    }

    // ---- 清单(人工复核用) ----
    let map_version = map
        .get("map_version")
        .and_then(|v| v.as_str())
        .unwrap_or("(未写 map_version)");
    println!("# 视觉模型清单(由定义生成)");
    println!("> 空间定义:{}", space_path.display());
    println!("> 映射表:{} (map_version={map_version})", map_path.display());
    println!("> 成员 {} 个 · 装配件 {} 个 · 单位:米", members.len(), parts.len());
    println!();
    println!("| part_id | member_id | role | 尺寸 x×y×z (mm) | 位置 x,y,z (mm) | 尺寸来源 | 颜色来源 | 面数 |");
    println!("|---|---|---|---|---|---|---|---|");
    let mut total_faces = 0usize;
    for part in &parts {
        let faces = part.triangles().len();
        total_faces += faces;
        println!(
            "| `{}` | `{}` | {} | {:.1} × {:.1} × {:.1} | {:.1}, {:.1}, {:.1} | {} | {} | {faces} |",
            part.part_id,
            part.member_id,
            part.role,
            part.size[0] * 1000.0,
            part.size[1] * 1000.0,
            part.size[2] * 1000.0,
            part.position[0] * 1000.0,
            part.position[1] * 1000.0,
            part.position[2] * 1000.0,
            part.size_source,
            part.color_source,
        );
    }
    println!();
    println!("总面数(三角):{total_faces}");

    // ---- 写产物 ----
    let stl_path = out_dir.join("visual-model.stl");
    let obj_path = out_dir.join("visual-model.obj");
    let svg_path = out_dir.join("visual-model.svg");
    match write_stl(&stl_path, &parts) {
        Ok(tris) => println!("STL:{}({tris} 个三角面)", stl_path.display()),
        Err(err) => {
            eprintln!("⛔ 写不了 {}:{err}", stl_path.display());
            return std::process::ExitCode::from(2);
        }
    }
    match write_obj(&obj_path, &parts) {
        Ok(faces) => println!("OBJ:{}({faces} 个面)", obj_path.display()),
        Err(err) => {
            eprintln!("⛔ 写不了 {}:{err}", obj_path.display());
            return std::process::ExitCode::from(2);
        }
    }
    let subtitle = format!(
        "由定义生成的示意装配(等轴测) · 装配件 {} 个 · map_version={map_version} · 单位:米",
        parts.len()
    );
    match write_iso_svg(&svg_path, &parts, &subtitle) {
        Ok((width, height)) => {
            // ★ 出图后先量尺寸(ROADMAP 记的坑)。
            let ratio = width as f64 / height as f64;
            println!("SVG:{}({width}×{height} px,长宽比 {ratio:.2}:1)", svg_path.display());
            if ratio > 200.0 || (1.0 / ratio) > 200.0 {
                eprintln!("⛔ SVG 长宽比 {ratio:.2}:1 > 200:1 ⇒ 这种图会把模型接口卡死,别提交");
                return std::process::ExitCode::from(1);
            }
        }
        Err(err) => {
            eprintln!("⛔ 写不了 {}:{err}", svg_path.display());
            return std::process::ExitCode::from(1);
        }
    }
    std::process::ExitCode::SUCCESS
}
