//! **视觉通路机检**:对着(空间定义 + 视觉映射表)这一对文件逐条 PASS/FAIL。
//!
//! ★ **为什么要有机检**:视觉层是"由定义生成"的 ⇒ 声明与消费必须能对账
//!   (REQUIREMENTS §14 SP-44:每个可见件都能反查回成员或显式 `decorative`;
//!   C-9.5 声明-消费对账;沉默禁令 H-5 延伸到视觉层)。
//!   人眼复核清单会漏 ⇒ 这条通路要有**机器判据**。
//!
//! ★ **只新增,不动内核语义**:不碰内核、不碰空间定义、不碰映射表 —— 只读它们。
//! ★ **零第三方依赖**:只用 std + 本 crate 的 [`simspace_kernel::json`]。
//!
//! ## 七条判据
//!
//! | # | 判据 |
//! |---|---|
//! | ① | 映射表里每个 `part_id` 都能指回一个存在的成员(或显式 `role=decorative`) |
//! | ② | 成员本体件在映射表里都有条目(不漏画) |
//! | ③ | 参与渲染的成员 `geom_shape` / `geom_size_x/y/z` 齐全;尺寸的 `dim` 必须是 `"m"` 且值 > 0 |
//! | ④ | 映射表里出现的 `member_id` 都存在于空间定义(未知 id ⇒ 明确报错) |
//! | ⑤ | 同一个 `part_id` 不得出现两次;同一个成员不得既是 decorative 又是非 decorative |
//! | ⑥ | **重复声明检查**:物理函数会读的数量(对照 `le_v1.rs` / `laser.rs` 里实际被读的属性名)不得在两个成员上重复声明 |
//! | ⑦ | **颜色确定性**:同一 `part_id` 两次解析的颜色必须一致(跑两遍比一遍) |
//!
//! 用法:
//! ```text
//! visual_audit [--space <空间定义.json>] [--map <visual-map.json>] [--src <内核源码目录>]
//! ```
//! 退出码:`0` 全部通过 · `1` 有不通过(逐条列出来)· `2` 用法错或文件读不到。

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

use simspace_kernel::json::{self, Json};

/// ① ④ ⑤ 用的映射表条目。
#[derive(Clone)]
struct MapEntry {
    part_id: String,
    member_id: Option<String>,
    role: String,
    size: Option<[f64; 3]>,
    offset: [f64; 3],
    color: Option<[f64; 3]>,
}

/// 空间定义里的成员。
#[derive(Clone)]
struct Member {
    id: String,
    groups: Vec<String>,
    part_role: String,
    position: [f64; 3],
    attrs: Vec<(String, Attr)>,
}

#[derive(Clone)]
struct Attr {
    dim: Option<String>,
    value: Json,
}

impl Member {
    fn attr(&self, name: &str) -> Option<&Attr> {
        self.attrs.iter().find(|(key, _)| key == name).map(|(_, v)| v)
    }
}

/// 一条机检的结果。
struct Check {
    id: &'static str,
    title: String,
    pass: bool,
    evidence: Vec<String>,
}

fn number(value: &Json) -> Option<f64> {
    value.as_f64()
}

fn read_json(path: &Path, what: &str) -> Result<Json, String> {
    let text = std::fs::read_to_string(path).map_err(|err| {
        format!(
            "读不到{what}文件 {}:{err}\n\
             ⇒ 这条机检依赖它;如果它还没写好,请先写好再跑(不要用占位数据糊过去)",
            path.display()
        )
    })?;
    json::parse(&text).map_err(|err| format!("{what}文件 {} 不是合法 JSON:{err}", path.display()))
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
        let groups = member
            .get("groups")
            .and_then(|g| g.as_arr())
            .map(|list| {
                list.iter()
                    .filter_map(|g| g.as_str().map(|s| s.to_string()))
                    .collect()
            })
            .unwrap_or_default();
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
        let part_role = member
            .get("attrs")
            .and_then(|a| a.get("part_role"))
            .and_then(|a| a.get("value"))
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_string();
        out.push(Member {
            id,
            groups,
            part_role,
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
            size,
            offset,
            color,
        });
    }
    Ok(out)
}

// ---------------------------------------------------------------- 颜色解析

/// 按 `role` 给的**确定性**默认色(与 `visual_model.rs` 同一张表 —— 视觉侧唯一的默认值口径)。
const ROLE_COLORS: &[(&str, [f64; 3])] = &[
    ("structure", [0.55, 0.56, 0.58]),
    ("motion", [0.13, 0.42, 0.78]),
    ("sensing", [0.10, 0.70, 0.70]),
    ("target", [0.62, 0.40, 0.20]),
    ("decorative", [0.42, 0.42, 0.44]),
];

fn role_color(role: &str) -> [f64; 3] {
    for (name, rgb) in ROLE_COLORS {
        if *name == role {
            return *rgb;
        }
    }
    [0.42, 0.42, 0.44]
}

/// 解析某个条目的颜色(纯函数 ⇒ 可跑两遍比一致性)。
fn resolve_color(entry: &MapEntry) -> [f64; 3] {
    match entry.color {
        Some(rgb) => rgb,
        None => role_color(&entry.role),
    }
}

// ---------------------------------------------------------------- ⑥ 源码扫描

/// 从内核源码里抽出"物理函数实际会读的属性名"。
///
/// 做法:扫 `le_v1.rs` / `laser.rs` 里 `read_slot(&view, "名字")` 与
/// `find_read("名字")` 的字面量 —— 即**函数真正读的名字**(不是猜的清单)。
fn scan_read_attributes(src_dir: &Path) -> Result<Vec<String>, String> {
    let mut names: Vec<String> = Vec::new();
    for file in ["le_v1.rs", "laser.rs"] {
        let path = src_dir.join(file);
        let text = std::fs::read_to_string(&path).map_err(|err| {
            format!(
                "读不到内核源码 {}:{err}\n\
                 ⇒ 判据⑥(重复声明检查)要对照真实被读的属性名,请用 --src 指到 kernel-rs/src",
                path.display()
            )
        })?;
        let bytes = text.as_bytes();
        let mut index = 0usize;
        while index < bytes.len() {
            if bytes[index] == b'"' {
                let start = index + 1;
                let mut end = start;
                while end < bytes.len() && bytes[end] != b'"' {
                    if bytes[end] == b'\\' {
                        end += 1;
                    }
                    end += 1;
                }
                if end >= bytes.len() {
                    break;
                }
                let literal = &text[start..end];
                // 看这个字面量前面是不是 `read_slot(` / `find_read(`
                let head_start = start.saturating_sub(40);
                let head = &text[head_start..start];
                if head.contains("read_slot(") || head.contains("find_read(") {
                    if !literal.is_empty() && !names.iter().any(|n| n == literal) {
                        names.push(literal.to_string());
                    }
                }
                index = end + 1;
            } else {
                index += 1;
            }
        }
    }
    names.sort();
    Ok(names)
}

fn main() -> std::process::ExitCode {
    let mut space_path = PathBuf::from("apps/laser-engraver/space/le-engraver.json");
    let mut map_path = PathBuf::from("apps/laser-engraver/catalog/visual-map.json");
    let mut src_dir = PathBuf::from("kernel-rs/src");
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
            "--src" => {
                index += 1;
                src_dir = PathBuf::from(args.get(index).cloned().unwrap_or_default());
            }
            other => {
                eprintln!("不认识的参数:{other}");
                eprintln!(
                    "用法:visual_audit [--space <空间定义.json>] [--map <visual-map.json>] [--src <内核源码目录>]"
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
            return std::process::ExitCode::from(2);
        }
    };
    let entries = match collect_map_entries(&map) {
        Ok(list) => list,
        Err(err) => {
            eprintln!("⛔ 映射表有问题:{err}");
            return std::process::ExitCode::from(2);
        }
    };

    let mut checks: Vec<Check> = Vec::new();

    // ---- ④ 映射表里的 member_id 都存在 ----
    {
        let mut evidence = Vec::new();
        let mut pass = true;
        for entry in &entries {
            match entry.member_id.as_deref() {
                None => {
                    evidence.push(format!(
                        "`{}`:无 member_id(role={})",
                        entry.part_id, entry.role
                    ));
                }
                Some(id) => {
                    if let Some(member) = members.iter().find(|m| m.id == id) {
                        let position = [
                            member.position[0] + entry.offset[0],
                            member.position[1] + entry.offset[1],
                            member.position[2] + entry.offset[2],
                        ];
                        evidence.push(format!(
                            "`{}` → 成员 `{id}` 存在(位姿 {:.1},{:.1},{:.1} mm + offset ⇒ 盒最小角 {:.1},{:.1},{:.1} mm)",
                            entry.part_id,
                            member.position[0] * 1000.0,
                            member.position[1] * 1000.0,
                            member.position[2] * 1000.0,
                            position[0] * 1000.0,
                            position[1] * 1000.0,
                            position[2] * 1000.0,
                        ));
                    } else {
                        pass = false;
                        evidence.push(format!(
                            "⛔ `{}` → 成员 `{id}` **在空间定义里不存在**",
                            entry.part_id
                        ));
                    }
                }
            }
        }
        checks.push(Check {
            id: "④",
            title: "映射表里出现的 member_id 都存在于空间定义".to_string(),
            pass,
            evidence,
        });
    }

    // ---- ① 每个 part_id 能指回成员(或显式 decorative) ----
    {
        let mut evidence = Vec::new();
        let mut pass = true;
        for entry in &entries {
            let known = entry
                .member_id
                .as_deref()
                .map(|id| members.iter().any(|m| m.id == id))
                .unwrap_or(false);
            if known {
                evidence.push(format!(
                    "`{}` → 成员 `{}`(role={})",
                    entry.part_id,
                    entry.member_id.clone().unwrap_or_default(),
                    entry.role
                ));
            } else if entry.role == "decorative" {
                evidence.push(format!(
                    "`{}` → 无成员,但显式标了 role=decorative(允许画,不进物理结论)",
                    entry.part_id
                ));
            } else {
                pass = false;
                evidence.push(format!(
                    "⛔ `{}` 既指不回任何成员,也没显式标 role=decorative",
                    entry.part_id
                ));
            }
        }
        checks.push(Check {
            id: "①",
            title: "每个 part_id 都能指回一个存在的成员(或显式 role=decorative)".to_string(),
            pass,
            evidence,
        });
    }

    // ---- ② 成员本体件在映射表里都有条目(不漏画) ----
    {
        let mut evidence = Vec::new();
        let mut pass = true;
        for member in &members {
            let hits: Vec<&MapEntry> = entries
                .iter()
                .filter(|e| e.member_id.as_deref() == Some(member.id.as_str()))
                .collect();
            if hits.is_empty() {
                pass = false;
                evidence.push(format!(
                    "⛔ 成员 `{}`(part_role={})在映射表里**没有条目**(漏画)",
                    member.id, member.part_role
                ));
            } else {
                let ids: Vec<String> = hits.iter().map(|e| format!("`{}`", e.part_id)).collect();
                evidence.push(format!(
                    "成员 `{}`(group={}) → {} 个装配件:{}",
                    member.id,
                    if member.groups.is_empty() {
                        "(无)".to_string()
                    } else {
                        member.groups.join("/")
                    },
                    hits.len(),
                    ids.join(" · ")
                ));
            }
        }
        let decorative_only: Vec<&MapEntry> = entries
            .iter()
            .filter(|e| e.role == "decorative" && e.member_id.is_some())
            .collect();
        if !decorative_only.is_empty() {
            evidence.push(format!(
                "注:{} 个条目标了 decorative 但仍挂了 member_id(装饰件不该挂成员)",
                decorative_only.len()
            ));
        }
        checks.push(Check {
            id: "②",
            title: "成员本体件在映射表里都有条目(不漏画)".to_string(),
            pass,
            evidence,
        });
    }

    // ---- ③ 参与渲染的成员:几何属性齐全 + 量纲 + 值 > 0 ----
    {
        let mut evidence = Vec::new();
        let mut pass = true;
        for entry in &entries {
            let id = match entry.member_id.as_deref() {
                Some(id) => id,
                None => {
                    // 装饰件:不参与物理渲染,但也要有尺寸(否则画不出来)。
                    if entry.size.is_none() {
                        pass = false;
                        evidence.push(format!(
                            "⛔ 装饰件 `{}` 没有 size(也没法从成员继承)⇒ 画不出来",
                            entry.part_id
                        ));
                    } else {
                        evidence.push(format!(
                            "装饰件 `{}`:size={:?}(不查成员属性)",
                            entry.part_id,
                            entry.size.unwrap()
                        ));
                    }
                    continue;
                }
            };
            let member = match members.iter().find(|m| m.id == id) {
                Some(member) => member,
                None => continue, // ④ 已经报了
            };
            let mut problems: Vec<String> = Vec::new();
            // geom_shape
            match member.attr("geom_shape") {
                None => problems.push("缺 geom_shape".to_string()),
                Some(attr) => {
                    let shape = attr.value.as_str().unwrap_or("").to_lowercase();
                    if shape.is_empty() {
                        problems.push("geom_shape 是空的".to_string());
                    } else if shape != "box" && shape != "cuboid" && shape != "rect" {
                        problems.push(format!(
                            "geom_shape = {shape:?}(目前只支持 box/cuboid)"
                        ));
                    } else if attr.dim.is_some() {
                        problems.push(format!(
                            "geom_shape 的 dim = {:?}(形状应当无量纲 ⇒ dim 必须是 null)",
                            attr.dim
                        ));
                    } else {
                        evidence.push(format!(
                            "`{}` → 成员 `{id}`:geom_shape={shape}(无量纲)",
                            entry.part_id
                        ));
                    }
                }
            }
            // geom_size_x/y/z
            for name in ["geom_size_x", "geom_size_y", "geom_size_z"] {
                match member.attr(name) {
                    None => problems.push(format!("缺 {name}")),
                    Some(attr) => {
                        match attr.dim.as_deref() {
                            Some("m") => {}
                            Some(other) => problems.push(format!("{name} 的 dim = {other:?}(必须是 \"m\")")),
                            None => problems.push(format!("{name} 没有量纲(dim 必须是 \"m\")")),
                        }
                        match number(&attr.value) {
                            None => problems.push(format!("{name} 不是数字")),
                            Some(value) if value <= 0.0 => {
                                problems.push(format!("{name} = {value} ≤ 0"))
                            }
                            Some(value) => {
                                if attr.dim.as_deref() == Some("m") && value > 0.0 {
                                    evidence.push(format!(
                                        "`{}` → 成员 `{id}`:{name} = {value} m(dim=m ✓)",
                                        entry.part_id
                                    ));
                                }
                            }
                        }
                    }
                }
            }
            if !problems.is_empty() {
                pass = false;
                evidence.push(format!(
                    "⛔ `{}` → 成员 `{id}`:{}",
                    entry.part_id,
                    problems.join(";")
                ));
            }
        }
        checks.push(Check {
            id: "③",
            title: "参与渲染的成员几何属性齐全(dim 必须是 \"m\",值 > 0)".to_string(),
            pass,
            evidence,
        });
    }

    // ---- ⑤ part_id 不重复;成员不得既 decorative 又非 decorative ----
    {
        let mut evidence = Vec::new();
        let mut pass = true;
        let mut seen: BTreeMap<String, usize> = BTreeMap::new();
        for entry in &entries {
            let count = seen.entry(entry.part_id.clone()).or_insert(0);
            *count += 1;
        }
        for (part_id, count) in &seen {
            if *count > 1 {
                pass = false;
                evidence.push(format!("⛔ part_id `{part_id}` 出现了 {count} 次(同一个件不能画两遍)"));
            } else {
                evidence.push(format!("part_id `{part_id}` 唯一"));
            }
        }
        // 同一成员既是 decorative 又是非 decorative
        let mut roles_by_member: BTreeMap<String, Vec<String>> = BTreeMap::new();
        for entry in &entries {
            if let Some(id) = entry.member_id.as_deref() {
                roles_by_member
                    .entry(id.to_string())
                    .or_default()
                    .push(entry.role.clone());
            }
        }
        for (id, roles) in &roles_by_member {
            let decorative = roles.iter().filter(|r| *r == "decorative").count();
            let plain = roles.len() - decorative;
            if decorative > 0 && plain > 0 {
                pass = false;
                evidence.push(format!(
                    "⛔ 成员 `{id}` 既是 decorative({decorative} 条)又是非 decorative({plain} 条)\
                     ⇒ 这件到底算不算物理参与,说不清"
                ));
            } else {
                evidence.push(format!(
                    "成员 `{id}`:{} 条条目,角色 {}{}",
                    roles.len(),
                    if decorative > 0 {
                        "全为 decorative(装饰件,不进物理结论)"
                    } else {
                        "全为物理件"
                    },
                    if roles.len() > 1 {
                        format!("(装配件粒度更细:{})", roles.join("/"))
                    } else {
                        String::new()
                    }
                ));
            }
        }
        checks.push(Check {
            id: "⑤",
            title: "part_id 不重复;成员不同时是 decorative 与非 decorative".to_string(),
            pass,
            evidence,
        });
    }

    // ---- ⑥ 重复声明检查(对照源码里真正被读的属性名) ----
    {
        let mut evidence = Vec::new();
        let mut pass = true;
        match scan_read_attributes(&src_dir) {
            Err(err) => {
                pass = false;
                evidence.push(format!("⛔ {err}"));
            }
            Ok(read_names) => {
                evidence.push(format!(
                    "被物理函数读取的属性名共 {} 个(扫自 {} 的 read_slot/find_read 字面量)",
                    read_names.len(),
                    src_dir.display()
                ));
                // 属性名 → 声明它的成员
                let mut declarers: BTreeMap<String, Vec<&Member>> = BTreeMap::new();
                for member in &members {
                    for (name, _) in &member.attrs {
                        declarers.entry(name.clone()).or_default().push(member);
                    }
                }
                let mut dup_reported = 0usize;
                for name in &read_names {
                    let holders = match declarers.get(name) {
                        Some(list) if !list.is_empty() => list,
                        _ => {
                            evidence.push(format!(
                                "`{name}`:不是属性(成员变量 / 未在定义里声明)⇒ 不参与重复声明检查"
                            ));
                            continue;
                        }
                    };
                    let value_of = |member: &Member| -> String {
                        member
                            .attr(name)
                            .map(|a| match number(&a.value) {
                                Some(v) => format!("{v:e}"),
                                None => json::to_string(&a.value),
                            })
                            .unwrap_or_default()
                    };
                    if holders.len() == 1 {
                        evidence.push(format!(
                            "`{name}`:唯一声明(成员 `{}` = {})",
                            holders[0].id,
                            value_of(holders[0])
                        ));
                        continue;
                    }
                    dup_reported += 1;
                    let roles: Vec<&str> = holders.iter().map(|m| m.part_role.as_str()).collect();
                    let same_role = !roles.iter().any(|r| r.is_empty())
                        && roles.iter().all(|r| *r == roles[0]);
                    let values: Vec<String> = holders.iter().map(|m| value_of(m)).collect();
                    let same_value = values.iter().all(|v| *v == values[0]);
                    let where_ = holders
                        .iter()
                        .map(|m| format!("{}={}", m.id, value_of(m)))
                        .collect::<Vec<String>>()
                        .join(", ");
                    if same_role {
                        evidence.push(format!(
                            "`{name}`:声明在 {} 个同型成员上(part_role={} ⇒ 各自一份,合法):{where_}",
                            holders.len(),
                            roles[0]
                        ));
                    } else if !same_value {
                        evidence.push(format!(
                            "`{name}`:声明在 {} 个不同型成员上,但取值不同(实例参数,合法):{where_}",
                            holders.len()
                        ));
                    } else {
                        pass = false;
                        evidence.push(format!(
                            "⛔ `{name}`:全局量在 {} 个成员上**重复声明且取值相同** ⇒ \
                             物理函数读哪一份说不清:{where_}",
                            holders.len()
                        ));
                    }
                }
                evidence.push(format!(
                    "共 {} 个属性名在多个成员上声明(其中 {} 个被物理函数读到,见上)",
                    declarers
                        .iter()
                        .filter(|(_, list)| list.len() > 1)
                        .count(),
                    dup_reported
                ));
            }
        }
        checks.push(Check {
            id: "⑥",
            title: "被物理函数读取的数量不得在两个成员上重复声明".to_string(),
            pass,
            evidence,
        });
    }

    // ---- ⑦ 颜色确定性:跑两遍比一遍 ----
    {
        let mut evidence = Vec::new();
        let mut pass = true;
        let first: Vec<([f64; 3], String)> = entries
            .iter()
            .map(|e| (resolve_color(e), e.part_id.clone()))
            .collect();
        let second: Vec<([f64; 3], String)> = entries
            .iter()
            .map(|e| (resolve_color(e), e.part_id.clone()))
            .collect();
        if first.len() != second.len() {
            pass = false;
            evidence.push("⛔ 两遍解析出的条目数不一样".to_string());
        }
        for (index, (a, b)) in first.iter().zip(second.iter()).enumerate() {
            if a.1 != b.1 || a.0 != b.0 {
                pass = false;
                evidence.push(format!(
                    "⛔ 第 {} 条 `{}` 两遍颜色不一致:{:?} vs {:?}",
                    index + 1,
                    a.1,
                    a.0,
                    b.0
                ));
            } else {
                let explicit = entries[index].color.is_some();
                evidence.push(format!(
                    "`{}`:{:?} · {}",
                    a.1,
                    a.0,
                    if explicit {
                        "映射表 color"
                    } else {
                        "按 role 取默认色(确定性表)"
                    }
                ));
            }
        }
        checks.push(Check {
            id: "⑦",
            title: "颜色确定性:同一 part_id 两次解析的颜色一致".to_string(),
            pass,
            evidence,
        });
    }

    // ---- 输出 ----
    println!("# 视觉通路机检(空间定义 + 视觉映射表)");
    println!("> 空间定义:{}", space_path.display());
    println!("> 映射表:{}", map_path.display());
    println!("> 成员 {} 个 · 映射条目 {} 个", members.len(), entries.len());
    println!();
    for check in &checks {
        println!(
            "## {} {} —— {}",
            check.id,
            if check.pass { "PASS" } else { "FAIL" },
            check.title
        );
        for line in &check.evidence {
            println!("  - {line}");
        }
        println!();
    }
    let failed: Vec<&Check> = checks.iter().filter(|c| !c.pass).collect();
    println!("| 判据 | 结果 |");
    println!("|---|---|");
    for check in &checks {
        println!(
            "| {} {} | {} |",
            check.id,
            check.title,
            if check.pass { "PASS" } else { "**FAIL**" }
        );
    }
    println!();
    println!(
        "结论:{} —— 通过 {} / {}",
        if failed.is_empty() { "全部通过" } else { "有不通过" },
        checks.len() - failed.len(),
        checks.len()
    );
    if failed.is_empty() {
        std::process::ExitCode::SUCCESS
    } else {
        std::process::ExitCode::from(1)
    }
}
