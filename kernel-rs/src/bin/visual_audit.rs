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
//! ## 判据一览
//!
//! 下表列的是**前七条**(早期的视觉绑定判据);映射表后来又加了变体段、动力学段、
//! **材质段(`materials`,SP-55)** 与 **光源段(`lights`,SP-56)** ⇒ 判据随之增补,
//! **完整的条数与文本以运行时输出为准**(每条判据都带自己的证据)。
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
//! | ⑭ | **材质段与光源段**:`materials[].part_id` 必须存在且不重复;`lights[].id` 不重复;不认识的 `light` 的 `kind` ⇒ 显式提示(WARN,不判 FAIL) |
//! | ⑮ | **动力学段**:`dynamics[].part_id` 必须存在;`driver` 四项齐全;同一个件 + 同一个 driver + 同一个轴重复 ⇒ 真歧义(同一个件的多条绑定合法) |
//!
//! 用法:
//! ```text
//! visual_audit [--space <空间定义.json>] [--map <visual-map.json>] [--src <内核源码目录>]
//! ```
//! 退出码:`0` 全部通过 · `1` 有不通过(逐条列出来)· `2` 用法错或文件读不到。

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

use simspace_kernel::json::{self, Json};

/// 成对(pair)级属性 —— 空间定义的顶层 `attributes` 段。
#[derive(Clone)]
struct PairAttr {
    owner_id: String,
    name: String,
    value: Json,
    source: Option<Json>,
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

/// 形状词汇表(几何形状是外部枚举 —— REQUIREMENTS §14 U9 未决,这里只认常见几个)。
const KNOWN_SHAPES: &[&str] = &["box", "cuboid", "rect", "cylinder", "cyl", "sphere", "ball"];

/// ① ④ ⑤ 用的映射表条目。
#[derive(Clone)]
struct MapEntry {
    part_id: String,
    member_id: Option<String>,
    role: String,
    /// `own`(成员自己的本体)/ `assembly`(装配件)。
    kind: String,
    /// `center`(offset = 件中心)/ `base`(offset = 件底面)。
    anchor: String,
    size: Option<[f64; 3]>,
    offset: [f64; 3],
    color: Option<[f64; 3]>,
}

/// 映射表 `members` 段的成员级声明。
#[derive(Clone)]
struct MemberDecl {
    member_id: String,
    own_part: bool,
    note: String,
}

/// `variants` 段里某个变体对某个件的装配件级覆盖。
#[derive(Clone)]
struct PartOverride {
    part_id: String,
    /// `size` 键**出现过**吗?(出现过但为 null ⇒ 沿用成员 geom_size_*;没出现 ⇒ 沿用基准段的值)
    size_given: bool,
    size: Option<[f64; 3]>,
    offset_given: bool,
    offset: Option<[f64; 3]>,
    anchor: Option<String>,
}

/// `variants` 段的一个变体。
#[derive(Clone)]
struct VariantSpec {
    id: String,
    note: String,
    parts: Vec<PartOverride>,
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
    /// 出处(框架硬约束 SOURCE_MISMATCH:同名量在不同成员上的 source 必须一致)。
    source: Option<Json>,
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
                        source: spec.get("source").cloned(),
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

/// 抽出顶层 `attributes`(成对属性)。
fn collect_pair_attrs(space: &Json) -> Vec<PairAttr> {
    let mut out = Vec::new();
    if let Some(list) = space.get("attributes").and_then(|a| a.as_arr()) {
        for item in list {
            let name = item.get("name").and_then(|v| v.as_str()).unwrap_or("").to_string();
            let owner_id = item
                .get("owner")
                .and_then(|o| o.get("id"))
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string();
            out.push(PairAttr {
                owner_id,
                name,
                value: item.get("value").cloned().unwrap_or(Json::Null),
                source: item.get("source").cloned(),
            });
        }
    }
    out
}

/// 映射表 `members` 段(成员级声明)。
fn collect_member_decls(map: &Json) -> Vec<MemberDecl> {
    let mut out = Vec::new();
    if let Some(list) = map.get("members").and_then(|m| m.as_arr()) {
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
                    let size_given = over.get("size").is_some();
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
                    let offset_given = over.get("offset").is_some();
                    let mut offset = None;
                    if let Some(Json::Arr(list)) = over.get("offset") {
                        let mut dims = [0.0_f64; 3];
                        for (index, slot) in dims.iter_mut().enumerate() {
                            *slot = list.get(index).and_then(number).unwrap_or(0.0);
                        }
                        offset = Some(dims);
                    }
                    parts.push(PartOverride {
                        part_id: part_id.clone(),
                        size_given,
                        size,
                        offset_given,
                        offset,
                        anchor: over
                            .get("anchor")
                            .and_then(|v| v.as_str())
                            .map(|s| s.to_string()),
                    });
                }
            }
            out.push(VariantSpec {
                id: id.clone(),
                note: spec
                    .get("note")
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .to_string(),
                parts,
            });
        }
    }
    out
}

/// 解析变体文件(属性覆盖)。
///
/// ★ 键的拆法**照抄框架口径**(`kernel-rs/src/loader.rs::parse_override_key`):
///   `:` 取**第一个**;`@` 取**最后一个**;归属模式只有 `member` / `pair`。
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

/// 把覆盖落到属性上(只改**属性值** —— 与框架"装载期只改属性值"一致)。
fn apply_overrides(
    members: &mut [Member],
    pairs: &mut [PairAttr],
    items: &[OverrideItem],
) -> Vec<Applied> {
    let mut applied = Vec::new();
    for item in items {
        if item.mode == "pair" {
            match pairs
                .iter_mut()
                .find(|p| p.owner_id == item.target && p.name == item.name)
            {
                Some(slot) => {
                    let old_is_text = matches!(slot.value, Json::Str(_));
                    let new_is_text = matches!(item.value, Json::Str(_));
                    if old_is_text != new_is_text {
                        applied.push(Applied {
                            item: item.clone(),
                            status: "未落地",
                            detail: "类型不兼容(框架装载期会拒绝)".to_string(),
                        });
                        continue;
                    }
                    let before = json::to_string(&slot.value);
                    slot.value = item.value.clone();
                    applied.push(Applied {
                        item: item.clone(),
                        status: "已应用",
                        detail: format!("{} = {before} → {}", item.name, json::to_string(&item.value)),
                    });
                }
                None => applied.push(Applied {
                    item: item.clone(),
                    status: "未落地",
                    detail: format!("没有成对 {} 的属性 {}", item.target, item.name),
                }),
            }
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
        // ★ kind:own = 成员自己的本体;assembly = 装配件(同一成员不得兼有)。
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
        // ★ anchor:center(默认,offset = 件中心)/ base(offset = 件底面)。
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
        // ★ 按**字符边界**扫(不能用字节切片 —— 源码里有中文,按字节切会 panic:
        //   "start byte index is not a char boundary")。
        let chars: Vec<(usize, char)> = text.char_indices().collect();
        let mut index = 0usize;
        while index < chars.len() {
            if chars[index].1 != '"' {
                index += 1;
                continue;
            }
            // 找这个字面量的结束引号
            let mut end = index + 1;
            let mut literal = String::new();
            let mut closed = false;
            while end < chars.len() {
                let ch = chars[end].1;
                if ch == '\\' && end + 1 < chars.len() {
                    literal.push(chars[end + 1].1);
                    end += 2;
                    continue;
                }
                if ch == '"' {
                    closed = true;
                    break;
                }
                literal.push(ch);
                end += 1;
            }
            if !closed {
                break;
            }
            // 看这个字面量前面是不是 `read_slot(` / `find_read(`
            let head_start = index.saturating_sub(40);
            let head: String = chars[head_start..index].iter().map(|(_, c)| *c).collect();
            if (head.contains("read_slot(") || head.contains("find_read("))
                && !literal.is_empty()
                && !names.iter().any(|n| n == &literal)
            {
                names.push(literal);
            }
            index = end + 1;
        }
    }
    names.sort();
    Ok(names)
}

fn main() -> std::process::ExitCode {
    let mut space_path = PathBuf::from("apps/laser-engraver/space/le-engraver.json");
    let mut map_path = PathBuf::from("apps/laser-engraver/catalog/visual-map.json");
    let mut src_dir = PathBuf::from("kernel-rs/src");
    let mut variant_paths: Vec<PathBuf> = Vec::new();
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
            "--variant" => {
                index += 1;
                variant_paths.push(PathBuf::from(args.get(index).cloned().unwrap_or_default()));
            }
            other => {
                eprintln!("不认识的参数:{other}");
                eprintln!(
                    "用法:visual_audit [--space <空间定义.json>] [--map <visual-map.json>] [--src <内核源码目录>] [--variant <变体.json>]"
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
    let mut members = match collect_members(&space) {
        Ok(list) => list,
        Err(err) => {
            eprintln!("⛔ 空间定义有问题:{err}");
            return std::process::ExitCode::from(2);
        }
    };
    let mut pairs = collect_pair_attrs(&space);
    // ---- 变体(属性覆盖):先落地,再机检(几何/行程都要看覆盖后的值) ----
    let mut applied: Vec<Applied> = Vec::new();
    let mut variant_tags: Vec<String> = Vec::new();
    for path in &variant_paths {
        let items = match parse_variant(path) {
            Ok(list) => list,
            Err(err) => {
                eprintln!("⛔ {err}");
                return std::process::ExitCode::from(2);
            }
        };
        variant_tags.push(
            path.file_stem()
                .and_then(|s| s.to_str())
                .unwrap_or("variant")
                .to_string(),
        );
        applied.extend(apply_overrides(&mut members, &mut pairs, &items));
    }
    let mut entries = match collect_map_entries(&map) {
        Ok(list) => list,
        Err(err) => {
            eprintln!("⛔ 映射表有问题:{err}");
            return std::process::ExitCode::from(2);
        }
    };
    let decls = collect_member_decls(&map);
    let variants = collect_variants(&map);
    // 装配件级覆盖:被选中的变体先落到条目上(顺序:装配件级 → 属性覆盖 → anchor)。
    let mut part_notes: Vec<String> = Vec::new();
    for tag in &variant_tags {
        if let Some(spec) = variants.iter().find(|v| &v.id == tag) {
            for over in &spec.parts {
                if let Some(entry) = entries.iter_mut().find(|e| e.part_id == over.part_id) {
                    if over.size_given {
                        entry.size = over.size;
                    }
                    if over.offset_given {
                        entry.offset = over.offset.unwrap_or([0.0, 0.0, 0.0]);
                    }
                    if let Some(anchor) = &over.anchor {
                        entry.anchor = anchor.clone();
                    }
                    part_notes.push(format!(
                        "变体 {tag} 覆盖 `{}`:size={:?} offset={:?} anchor={}",
                        over.part_id,
                        over.size.map(|s| format!("{s:?}")),
                        over.offset.map(|s| format!("{s:?}")),
                        entry.anchor
                    ));
                }
            }
        }
    }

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
                // 无视觉件的成员必须**显式声明**并写明理由(不许静默不画)。
                let declared = decls.iter().find(|d| d.member_id == member.id);
                match declared {
                    Some(decl) if !decl.own_part && !decl.note.trim().is_empty() => {
                        evidence.push(format!(
                            "成员 `{}`:无视觉件,但 members 段显式声明了 own_part=false 并写明理由({})⇒ 允许",
                            member.id, decl.note
                        ));
                    }
                    Some(decl) => {
                        pass = false;
                        evidence.push(format!(
                            "⛔ 成员 `{}`:无视觉件,却声明 own_part={}(own_part=true 必须有本体件;own_part=false 必须写理由)",
                            member.id, decl.own_part
                        ));
                    }
                    None => {
                        pass = false;
                        evidence.push(format!(
                            "⛔ 成员 `{}`(part_role={})在映射表里**没有条目**,也没在 members 段声明(不许静默不画)",
                            member.id, member.part_role
                        ));
                    }
                }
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
        let mut approximations: Vec<String> = Vec::new();
        let mut pass = true;
        // ★ **成员自带尺寸 ⇒ 成员级 geom_* 不是渲染来源 ⇒ 免查**(2026-12-26)
        //   判据的意图是「**画得出来**」⇒ 若该成员的**每个**条目都自带 size,
        //   渲染器直接用条目尺寸(例:人手参照体 wearer_hand —— 它的 17 件在映射表里
        //   各带尺寸,而成员级**故意**没有包络盒)⇒ ⇒ 此时要求成员级 geom_* 齐全
        //   就是**规则过严**(不是缺陷)⇒ ⇒ 这里按「意图」收窄,不是放宽判据。
        let mut members_with_own_size: std::collections::BTreeSet<String> =
            std::collections::BTreeSet::new();
        {
            let mut ids: Vec<String> = entries
                .iter()
                .filter_map(|e| e.member_id.clone())
                .collect();
            ids.sort();
            ids.dedup();
            for id in ids {
                let own: Vec<&MapEntry> = entries
                    .iter()
                    .filter(|e| e.member_id.as_deref() == Some(id.as_str()))
                    .collect();
                if !own.is_empty() && own.iter().all(|e| e.size.is_some()) {
                    members_with_own_size.insert(id);
                }
            }
        }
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
            if members_with_own_size.contains(id) {
                evidence.push(format!(
                    "`{}` → 成员 `{id}`:该成员的条目都自带 size ⇒ 成员级 geom_* 不是渲染来源 ⇒ 免查",
                    entry.part_id
                ));
                continue;
            }
            let mut problems: Vec<String> = Vec::new();
            // geom_shape
            match member.attr("geom_shape") {
                None => problems.push("缺 geom_shape".to_string()),
                Some(attr) => {
                    let shape = attr.value.as_str().unwrap_or("").to_lowercase();
                    if shape.is_empty() {
                        problems.push("geom_shape 是空的".to_string());
                    } else if !KNOWN_SHAPES.contains(&shape.as_str()) {
                        problems.push(format!(
                            "geom_shape = {shape:?}(不在形状词汇表里:{KNOWN_SHAPES:?})"
                        ));
                    } else if shape != "box" && shape != "cuboid" && shape != "rect" {
                        // 形状已知但渲染器只出盒 ⇒ **近似必须显式**(不是沉默)。
                        approximations.push(format!(
                            "成员 `{id}` 的 geom_shape = {shape}(渲染按盒近似)"
                        ));
                        if attr.dim.is_some() {
                            problems.push(format!(
                                "geom_shape 的 dim = {:?}(形状应当无量纲 ⇒ dim 必须是 null)",
                                attr.dim
                            ));
                        } else {
                            evidence.push(format!(
                                "`{}` → 成员 `{id}`:geom_shape={shape}(无量纲;渲染按盒近似)",
                                entry.part_id
                            ));
                        }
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
        for line in &approximations {
            evidence.push(format!("⚠ {line}"));
        }
        if !approximations.is_empty() {
            evidence.push(format!(
                "注:近似已显式声明(渲染器只出长方体);渲染清单与 SVG 脚注里也会写明 ⇒ 不算沉默"
            ));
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

    // ---- ⑧ 出处一致性(SOURCE_MISMATCH 口径:同名量在全体所有者上的 source 必须一致) ----
    {
        let mut evidence = Vec::new();
        let mut pass = true;
        // (量名, 归属模式) → 出处
        let mut sources: BTreeMap<(String, String), Vec<(String, Json)>> = BTreeMap::new();
        for member in &members {
            for (name, attr) in &member.attrs {
                if let Some(source) = &attr.source {
                    sources
                        .entry((name.clone(), "member".to_string()))
                        .or_default()
                        .push((format!("成员 {}", member.id), source.clone()));
                }
            }
        }
        for pair in &pairs {
            if let Some(source) = &pair.source {
                sources
                    .entry((pair.name.clone(), "pair".to_string()))
                    .or_default()
                    .push((format!("成对 {}", pair.owner_id), source.clone()));
            }
        }
        let mut checked = 0usize;
        for ((name, mode), owners) in &sources {
            if owners.len() < 2 {
                continue;
            }
            checked += 1;
            let first = &owners[0].1;
            let same = owners.iter().all(|(_, source)| source == first);
            let where_ = owners
                .iter()
                .map(|(who, source)| format!("{who}={}", json::to_string(source)))
                .collect::<Vec<String>>()
                .join(" · ");
            if same {
                evidence.push(format!(
                    "`{name}`({mode}):{} 个所有者出处一致 ✓ {where_}",
                    owners.len()
                ));
            } else {
                pass = false;
                evidence.push(format!(
                    "⛔ `{name}`({mode})被声明了**两个来源** ⇒ 框架装载期会报 SOURCE_MISMATCH:{where_}"
                ));
            }
        }
        evidence.push(format!(
            "口径:框架硬约束 SOURCE_MISMATCH —— 同一个(量名,归属模式)在全体所有者上的 source 必须一致;             一致 ⇒ PASS(不要把它判成 FAIL)"
        ));
        evidence.push(format!("共核对 {checked} 个被多处声明的量"));
        checks.push(Check {
            id: "⑧",
            title: "出处一致性:同名量在全体所有者上的 source 必须一致".to_string(),
            pass,
            evidence,
        });
    }

    // ---- ⑨ 几何体量 vs 物理行程(不一致要报出来,不能静默) ----
    {
        let mut evidence = Vec::new();
        let mut pass = true;
        let mut warnings = 0usize;
        // 轴成员 → 该轴方向上的几何体量
        let axis_extent: &[(&str, &str)] = &[
            ("axis_x", "geom_size_x"),
            ("axis_y", "geom_size_y"),
            ("axis_z", "geom_size_z"),
        ];
        for (member_id, size_name) in axis_extent {
            let member = match members.iter().find(|m| m.id == *member_id) {
                Some(member) => member,
                None => continue,
            };
            let travel = member
                .attr("travel")
                .and_then(|a| number(&a.value))
                .unwrap_or(f64::NAN);
            let extent = member
                .attr(size_name)
                .and_then(|a| number(&a.value))
                .unwrap_or(f64::NAN);
            if !travel.is_finite() || !extent.is_finite() {
                evidence.push(format!(
                    "⚠ 成员 `{member_id}`:读不到 travel / {size_name} ⇒ 无法核对"
                ));
                warnings += 1;
                continue;
            }
            let diff = extent - travel;
            if diff < -1e-9 {
                pass = false;
                evidence.push(format!(
                    "⛔ 成员 `{member_id}`:几何体量 {size_name} = {:.1} mm **小于**物理行程 travel = {:.1} mm                      ⇒ 物理上不可能(几何体装不下行程)",
                    extent * 1000.0,
                    travel * 1000.0
                ));
            } else if diff.abs() > 1e-6 {
                warnings += 1;
                evidence.push(format!(
                    "⚠ 成员 `{member_id}`:几何体量 {size_name} = {:.1} mm 与物理行程 travel = {:.1} mm                      **量级不一致**(差 {:+.1} mm)⇒ 视觉与物理描述的可能不是同一台机器",
                    extent * 1000.0,
                    travel * 1000.0,
                    diff * 1000.0
                ));
            } else {
                evidence.push(format!(
                    "成员 `{member_id}`:几何体量 {size_name} = {:.1} mm = 物理行程 travel = {:.1} mm ✓",
                    extent * 1000.0,
                    travel * 1000.0
                ));
            }
        }
        evidence.push(format!(
            "口径:几何体量来自 machine_layout(3D 装配机),travel 来自 laser-engraver.parts(物理机);             不一致 ⇒ 报 WARN 并给出数值差(不静默放过),但**不判 FAIL**(除非几何体量小于行程 —— 物理上不可能)"
        ));
        evidence.push(format!("共 {warnings} 处量级不一致"));
        checks.push(Check {
            id: "⑨",
            title: "几何体量与物理行程是否一致(不一致 ⇒ WARN + 数值差)".to_string(),
            pass,
            evidence,
        });
    }

    // ---- ⑩ 变体覆盖是否真的落地(不许静默无效) ----
    if !applied.is_empty() {
        let mut evidence = Vec::new();
        let mut pass = true;
        for item in &applied {
            match item.status {
                "已应用" => evidence.push(format!("✓ `{}`:{}", item.item.key, item.detail)),
                "跳过" => evidence.push(format!(
                    "- `{}`:{} ⇒ 与几何无关(成对属性)",
                    item.item.key, item.detail
                )),
                _ => {
                    pass = false;
                    evidence.push(format!("⛔ `{}`:{}", item.item.key, item.detail));
                }
            }
        }
        evidence.push(format!(
            "口径:覆盖只改**属性值**(框架口径:装载期生成新的具体定义);覆盖没落地 ⇒ 静默无效 ⇒ 判 FAIL"
        ));
        checks.push(Check {
            id: "⑩",
            title: "变体覆盖真的落到属性上了".to_string(),
            pass,
            evidence,
        });
    }

    // ---- ⑪ own_part 规则:同一成员不得兼有 own 与 assembly;声明必须与实际条目一致 ----
    {
        let mut evidence: Vec<String> = Vec::new();
        let mut pass = true;
        if decls.is_empty() {
            pass = false;
            evidence.push(String::from("⛔ 映射表没有 `members` 段(每个成员都要声明 own_part)"));
        }
        // 声明里出现但空间定义里没有的成员
        for decl in &decls {
            if !members.iter().any(|m| m.id == decl.member_id) {
                pass = false;
                evidence.push(format!(
                    "⛔ members 段声明了成员 `{}`,但空间定义里没有它",
                    decl.member_id
                ));
            }
        }
        // 每个成员都要在 members 段里出现
        for member in &members {
            if !decls.iter().any(|d| d.member_id == member.id) {
                pass = false;
                evidence.push(format!(
                    "⛔ 成员 `{}` 没有在 members 段里声明 own_part(每个成员都要声明)",
                    member.id
                ));
            }
        }
        for member in &members {
            let own: Vec<&MapEntry> = entries
                .iter()
                .filter(|e| e.member_id.as_deref() == Some(member.id.as_str()) && e.kind == "own")
                .collect();
            let assembly: Vec<&MapEntry> = entries
                .iter()
                .filter(|e| {
                    e.member_id.as_deref() == Some(member.id.as_str()) && e.kind == "assembly"
                })
                .collect();
            let decl = decls.iter().find(|d| d.member_id == member.id);
            // 同一成员不得兼有 own 与 assembly(几何重叠)
            if !own.is_empty() && !assembly.is_empty() {
                pass = false;
                evidence.push(format!(
                    "⛔ 成员 `{}` 既有 kind=own 的件({})又有 kind=assembly 的件({})⇒ 几何重叠",
                    member.id,
                    own.iter().map(|e| e.part_id.as_str()).collect::<Vec<&str>>().join("/"),
                    assembly
                        .iter()
                        .map(|e| e.part_id.as_str())
                        .collect::<Vec<&str>>()
                        .join("/")
                ));
            }
            match decl {
                Some(decl) if decl.own_part => {
                    if own.len() != 1 {
                        pass = false;
                        evidence.push(format!(
                            "⛔ 成员 `{}` 声明 own_part=true,但有 {} 条 kind=own 的件(必须恰好一条)",
                            member.id,
                            own.len()
                        ));
                    } else if !assembly.is_empty() {
                        pass = false;
                        evidence.push(format!(
                            "⛔ 成员 `{}` 声明 own_part=true,却有 kind=assembly 的件(几何重叠)",
                            member.id
                        ));
                    } else {
                        evidence.push(format!(
                            "成员 `{}`:own_part=true ⇒ 本体件 `{}` 单独画 ✓",
                            member.id, own[0].part_id
                        ));
                    }
                }
                Some(decl) => {
                    if !own.is_empty() {
                        pass = false;
                        evidence.push(format!(
                            "⛔ 成员 `{}` 声明 own_part=false,却有 kind=own 的件({})⇒ 不许画(会与装配件重叠)",
                            member.id,
                            own.iter().map(|e| e.part_id.as_str()).collect::<Vec<&str>>().join("/")
                        ));
                    } else {
                        evidence.push(format!(
                            "成员 `{}`:own_part=false ⇒ 不画本体件(装配件 {} 件{}{})",
                            member.id,
                            assembly.len(),
                            if decl.note.trim().is_empty() {
                                String::new()
                            } else {
                                format!(" · 理由:{}", decl.note)
                            },
                            if assembly.is_empty() {
                                ",无视觉件(已写明理由)"
                            } else {
                                ""
                            }
                        ));
                    }
                }
                None => {}
            }
        }
        checks.push(Check {
            id: "⑪",
            title: "own_part 规则:同一成员不得兼有 own 与 assembly;声明必须与实际条目一致".to_string(),
            pass,
            evidence,
        });
    }

    // ---- ⑫ 变体段:part_id 必须存在;没给 size ⇒ 报 WARN(不许静默) ----
    {
        let mut evidence: Vec<String> = Vec::new();
        let mut pass = true;
        if variants.is_empty() {
            evidence.push(String::from("映射表没有 `variants` 段(装配件级几何不随档位变 ⇒ 已知缺口:大件档视觉件与成员几何对不上)"));
        }
        for variant in &variants {
            evidence.push(format!(
                "变体 `{}`:{} 个件的装配件级覆盖{}",
                variant.id,
                variant.parts.len(),
                if variant.note.is_empty() {
                    String::new()
                } else {
                    format!("({})", variant.note)
                }
            ));
            for over in &variant.parts {
                match entries.iter().find(|e| e.part_id == over.part_id) {
                    None => {
                        pass = false;
                        evidence.push(format!(
                            "⛔ 变体 `{}` 覆盖了不存在的 part_id `{}`",
                            variant.id, over.part_id
                        ));
                    }
                    Some(entry) => {
                        if !over.size_given {
                            evidence.push(format!(
                                "⚠ 变体 `{}` 的 `{}` **没给 size** ⇒ 该件在变体下沿用基准尺寸({:?})",
                                variant.id,
                                over.part_id,
                                entry.size.map(|s| format!("{s:?}"))
                            ));
                        } else if over.size.is_none() {
                            evidence.push(format!(
                                "变体 `{}` 的 `{}`:size 显式为 null ⇒ 沿用成员 geom_size_* ✓",
                                variant.id, over.part_id
                            ));
                        } else {
                            evidence.push(format!(
                                "变体 `{}` 的 `{}`:size = {:?} ✓",
                                variant.id, over.part_id, over.size
                            ));
                        }
                    }
                }
            }
            // 反向:parts 段里的件是否都在变体里出现过
            for entry in &entries {
                if !variant.parts.iter().any(|o| o.part_id == entry.part_id) {
                    evidence.push(format!(
                        "⚠ 变体 `{}` 里**没有**件 `{}` ⇒ 该件在变体下沿用基准段的值",
                        variant.id, entry.part_id
                    ));
                }
            }
        }
        checks.push(Check {
            id: "⑫",
            title: "变体段:part_id 必须存在;没给 size ⇒ 报 WARN(不许静默)".to_string(),
            pass,
            evidence,
        });
    }

    // ---- ⑬ 变体段与 members/anchor 的口径一致性 ----
    {
        let mut evidence: Vec<String> = Vec::new();
        let mut pass = true;
        evidence.push(
            String::from("口径:变体里的 offset 与基准段**同一套 anchor 语义**(anchor=base ⇒ offset 是件底面偏移;             anchor=center ⇒ 件中心偏移);变体若换 anchor ⇒ 偏移数值的含义就变了 ⇒ 必须报出来"),
        );
        for variant in &variants {
            for over in &variant.parts {
                let entry = match entries.iter().find(|e| e.part_id == over.part_id) {
                    Some(entry) => entry,
                    None => continue, // ⑫ 已报
                };
                let effective = over.anchor.clone().unwrap_or_else(|| entry.anchor.clone());
                if effective != "center" && effective != "base" {
                    pass = false;
                    evidence.push(format!(
                        "⛔ 变体 `{}` 的 `{}`:anchor = {effective:?}(只能是 center / base)",
                        variant.id, over.part_id
                    ));
                    continue;
                }
                let base_anchor = entry.anchor.clone();
                if let Some(anchor) = &over.anchor {
                    if *anchor != base_anchor {
                        evidence.push(format!(
                            "⚠ 变体 `{}` 的 `{}`:anchor 从 {base_anchor} 变成 {anchor} ⇒ 同一件两套口径",
                            variant.id, over.part_id
                        ));
                    }
                }
                if over.offset_given {
                    let offset = over.offset.unwrap_or([0.0, 0.0, 0.0]);
                    if effective == "base" {
                        evidence.push(format!(
                            "变体 `{}` 的 `{}`:anchor=base ⇒ offset {:?} 是**底面**相对成员 z=0 平面的偏移(底面 z = {:.1} mm)",
                            variant.id,
                            over.part_id,
                            format!("{offset:?}"),
                            offset[2] * 1000.0
                        ));
                        if offset[2] < 0.0 {
                            evidence.push(format!(
                                "⚠ 变体 `{}` 的 `{}`:底面 z = {:.1} mm < 0 ⇒ 穿到成员 z=0 平面以下",
                                variant.id, over.part_id, offset[2] * 1000.0
                            ));
                        }
                    } else {
                        evidence.push(format!(
                            "变体 `{}` 的 `{}`:anchor=center ⇒ offset {:?} 是**中心**相对成员原点的偏移",
                            variant.id, over.part_id, format!("{offset:?}")
                        ));
                    }
                }
            }
        }
        // 所选变体下的最终生效尺寸(人工核对用)
        if !variant_tags.is_empty() {
            evidence.push(String::new());
            evidence.push(format!(
                "所选变体 {} 下的生效尺寸(装配件级覆盖 → 属性覆盖 → anchor 定中心):",
                variant_tags.join(" + ")
            ));
            for entry in &entries {
                let size = match entry.size {
                    Some(size) => format!("{:.0}×{:.0}×{:.0} mm", size[0]*1000.0, size[1]*1000.0, size[2]*1000.0),
                    None => "继承成员 geom_size_*".to_string(),
                };
                evidence.push(format!(
                    "  `{}`(kind={} anchor={}):size {size},offset {:?}",
                    entry.part_id, entry.kind, entry.anchor, format!("{:?}", entry.offset)
                ));
            }
        }
        checks.push(Check {
            id: "⑬",
            title: "变体段与 members/anchor 的口径一致性".to_string(),
            pass,
            evidence,
        });
    }

    // ---- ⑭ 材质段与光源段:材质绑定的 part_id 必须存在且不重复;光源 id 不重复;不认识的 kind ⇒ 显式提示 ----
    //
    // 动机:映射表后来多了 `materials`(材质绑定,SP-55)与 `lights`(观测光源,SP-56)两段。
    //   **没被机检盯着的条目等于没写** ⇒ 绑定表里写错的 part_id 以前**不会被查出来**
    //   (基准档当时仍全绿,但那是"没查"不是"查过了")。
    // 口径(与既有判据同族):
    //   ① `materials[].part_id` 必须出现在 `parts[]` 里 ⇒ 未知 part_id ⇒ **FAIL**(指出是哪个、写在哪一条);
    //   ② `materials[]` 里同一个 `part_id` **不得出现两次**(重复 ⇒ FAIL:材质绑定有歧义);
    //   ③ `lights[]` 的 `id` **不得重复**(重复 ⇒ FAIL);
    //   ④ `lights[].kind` 不认识 ⇒ **显式跳过并提示(WARN)** —— 不判 FAIL(那是应用侧的将来事)。
    {
        let mut evidence: Vec<String> = Vec::new();
        let mut pass = true;
        // ---- 材质段 ----
        match map.get("materials").and_then(|v| v.as_arr()) {
            None => {
                evidence.push(String::from(
                    "映射表没有 `materials` 段 ⇒ 没有材质绑定可查(不是通过,是没有这一段)",
                ));
            }
            Some(materials) => {
                evidence.push(format!(
                    "映射表 `materials` 段:{} 条材质绑定;每条都必须指向 `parts[]` 里真实存在的件",
                    materials.len()
                ));
                let mut seen: BTreeMap<String, usize> = BTreeMap::new();
                for (index, material) in materials.iter().enumerate() {
                    let part_id = material
                        .get("part_id")
                        .and_then(|v| v.as_str())
                        .unwrap_or("");
                    if part_id.is_empty() {
                        pass = false;
                        evidence.push(format!(
                            "⛔ `materials` 第 {} 条**没有 part_id** ⇒ 这条材质绑定挂不到任何件上",
                            index + 1
                        ));
                        continue;
                    }
                    if !entries.iter().any(|e| e.part_id == part_id) {
                        pass = false;
                        evidence.push(format!(
                            "⛔ `materials` 第 {} 条绑定了**不存在的 part_id** `{}`(parts 段里没有这个件)",
                            index + 1,
                            part_id
                        ));
                    }
                    match seen.get(part_id) {
                        Some(first) => {
                            pass = false;
                            evidence.push(format!(
                                "⛔ `materials` 里 part_id `{}` **出现了两次**(第 {} 条与第 {} 条)⇒ 材质绑定有歧义",
                                part_id, first, index + 1
                            ));
                        }
                        None => {
                            seen.insert(part_id.to_string(), index + 1);
                        }
                    }
                }
                // 反向:哪些件没有材质绑定(只是提示,不判 FAIL —— 没绑材质是合法的)。
                let unbound: Vec<&str> = entries
                    .iter()
                    .map(|e| e.part_id.as_str())
                    .filter(|pid| !seen.contains_key(*pid))
                    .collect();
                if !unbound.is_empty() {
                    evidence.push(format!(
                        "⚠ `parts` 里有 {} 个件没有材质绑定(合法:没绑就是沿用单色):{}",
                        unbound.len(),
                        unbound.join(" · ")
                    ));
                }
            }
        }
        // ---- 光源段 ----
        match map.get("lights").and_then(|v| v.as_arr()) {
            None => {
                evidence.push(String::from(
                    "映射表没有 `lights` 段 ⇒ 没有光源声明可查(不是通过,是没有这一段)",
                ));
            }
            Some(lights) => {
                evidence.push(format!(
                    "映射表 `lights` 段:{} 个光源;id 不得重复;不认识的 kind ⇒ 显式跳过并提示",
                    lights.len()
                ));
                // ★ **已实现**的光源 kind 只有 `directional`(渲染器的 `collect_lights` 只认它,
                //   别的 kind 是"本轮不认 ⇒ 明确跳过并提示")⇒ 这里与渲染器**同一份口径**;
                //   已知集合登记在 conformance/fixtures.md(§ 视觉映射表的已知词汇)。
                let known_kinds = ["directional"];
                let mut ids: BTreeMap<String, usize> = BTreeMap::new();
                for (index, light) in lights.iter().enumerate() {
                    let id = light.get("id").and_then(|v| v.as_str()).unwrap_or("");
                    if id.is_empty() {
                        evidence.push(format!(
                            "⚠ `lights` 第 {} 条**没有 id** ⇒ 只能按位置认它",
                            index + 1
                        ));
                    } else {
                        match ids.get(id) {
                            Some(first) => {
                                pass = false;
                                evidence.push(format!(
                                    "⛔ `lights` 里 id `{}` **出现了两次**(第 {} 条与第 {} 条)⇒ 光源身份有歧义",
                                    id, first, index + 1
                                ));
                            }
                            None => {
                                ids.insert(id.to_string(), index + 1);
                            }
                        }
                    }
                    let kind = light.get("kind").and_then(|v| v.as_str()).unwrap_or("");
                    if !known_kinds.contains(&kind) {
                        evidence.push(format!(
                            "⚠ `lights` 第 {} 条(`{}`)的 kind `{}` **本轮不认**(渲染器只做了方向光)⇒ **显式跳过**(不判 FAIL:那是应用侧的将来事)",
                            index + 1,
                            if id.is_empty() { "无 id" } else { id },
                            kind
                        ));
                    }
                }
            }
        }
        checks.push(Check {
            id: "⑭",
            title: "材质段与光源段:materials[].part_id 必须存在且不重复;lights[].id 不重复;不认识的 light kind ⇒ 显式提示(WARN,不判 FAIL)".to_string(),
            pass,
            evidence,
        });
    }

    // ---- ⑮ 动力学段:part_id 必须存在;driver 四项齐全;同件同 driver 同轴重复 ⇒ 真歧义 ----
    //
    // 动机:与 ⑭ 同族 —— 映射表的 `dynamics` 段(SP-53)的 `part_id` 以前**没人查**
    //   ⇒ 写错了查不出来("没被机检盯着的条目等于没写")。
    // 口径(**与 ⑭ 分开**,因为语义不同):
    //   ① `dynamics[].part_id` 必须出现在 `parts[]` 里 ⇒ 未知 ⇒ **FAIL**(指出是哪个、哪一条);
    //   ② `dynamics[].driver` 的四项(`owner` / `owner_kind` / `target_id` / `name`)必须齐全 ⇒ 缺项 ⇒ **FAIL**;
    //   ③ **同一个件可以有多条动力学绑定**(例如一个件被 x/y/z 三个轴各驱动一次)⇒ **重复本身合法**;
    //      但 **同一个件 + 同一个 driver 归属键 + 同一个 `along`** ⇒ 真歧义 ⇒ **FAIL**。
    {
        let mut evidence: Vec<String> = Vec::new();
        let mut pass = true;
        match map.get("dynamics").and_then(|v| v.as_arr()) {
            None => {
                evidence.push(String::from(
                    "映射表没有 `dynamics` 段 ⇒ 没有动力学绑定可查(不是通过,是没有这一段)",
                ));
            }
            Some(dynamics) => {
                evidence.push(format!(
                    "映射表 `dynamics` 段:{} 条动力学绑定;每条都必须指向 `parts[]` 里真实存在的件,且 driver 四项齐全",
                    dynamics.len()
                ));
                // 同一个(件 + driver + 轴)只能出现一次。
                let mut seen: BTreeMap<String, usize> = BTreeMap::new();
                for (index, dynamic) in dynamics.iter().enumerate() {
                    let part_id = dynamic
                        .get("part_id")
                        .and_then(|v| v.as_str())
                        .unwrap_or("");
                    if part_id.is_empty() {
                        pass = false;
                        evidence.push(format!(
                            "⛔ `dynamics` 第 {} 条**没有 part_id** ⇒ 这条动力学绑定挂不到任何件上",
                            index + 1
                        ));
                        continue;
                    }
                    if !entries.iter().any(|e| e.part_id == part_id) {
                        pass = false;
                        evidence.push(format!(
                            "⛔ `dynamics` 第 {} 条绑定了**不存在的 part_id** `{}`(parts 段里没有这个件)",
                            index + 1,
                            part_id
                        ));
                    }
                    // driver 四项齐全
                    let driver = dynamic.get("driver");
                    let mut driver_fields: Vec<String> = Vec::new();
                    let mut missing: Vec<&str> = Vec::new();
                    for field in ["owner", "owner_kind", "target_id", "name"] {
                        let text = driver
                            .and_then(|d| d.get(field))
                            .and_then(|v| v.as_str())
                            .unwrap_or("");
                        if text.is_empty() {
                            missing.push(field);
                        } else {
                            driver_fields.push(text.to_string());
                        }
                    }
                    if !missing.is_empty() {
                        pass = false;
                        evidence.push(format!(
                            "⛔ `dynamics` 第 {} 条(part_id `{}`)的 driver **缺项**:{} ⇒ 归属键不完整,这条绑定没法落地",
                            index + 1,
                            part_id,
                            missing.join(" / ")
                        ));
                        continue;
                    }
                    let along = dynamic.get("along").and_then(|v| v.as_str()).unwrap_or("");
                    let signature = format!("{}|{}|{}", part_id, driver_fields.join("|"), along);
                    match seen.get(&signature) {
                        Some(first) => {
                            pass = false;
                            evidence.push(format!(
                                "⛔ `dynamics` 里 **件 `{}` + 同一个 driver 归属键 + 同一个轴 `{}`** 出现了两次(第 {} 条与第 {} 条)⇒ 真歧义",
                                part_id,
                                if along.is_empty() { "(没写 along)" } else { along },
                                first,
                                index + 1
                            ));
                        }
                        None => {
                            seen.insert(signature, index + 1);
                        }
                    }
                }
                // 同件多条(不同轴)⇒ 合法,明确说出来,免得下轮误判。
                let mut per_part: BTreeMap<String, Vec<String>> = BTreeMap::new();
                for dynamic in dynamics {
                    let part_id = dynamic
                        .get("part_id")
                        .and_then(|v| v.as_str())
                        .unwrap_or("");
                    let along = dynamic.get("along").and_then(|v| v.as_str()).unwrap_or("");
                    let slot = per_part.entry(part_id.to_string()).or_default();
                    if !along.is_empty() && !slot.contains(&along.to_string()) {
                        slot.push(along.to_string());
                    }
                }
                for (part_id, axes) in &per_part {
                    if axes.len() > 1 {
                        evidence.push(format!(
                            "✓ 件 `{}` 有 {} 条动力学绑定(轴:{})⇒ **合法**:一个件可以被多个轴各驱动一次",
                            part_id,
                            axes.len(),
                            axes.join(" / ")
                        ));
                    }
                }
            }
        }
        checks.push(Check {
            id: "⑮",
            title: "动力学段:part_id 必须存在;driver 四项齐全;同一个件 + 同一个 driver + 同一个轴重复 ⇒ 真歧义(同一个件的多条绑定合法)".to_string(),
            pass,
            evidence,
        });
    }

    // ---- 输出 ----
    println!("# 视觉通路机检(空间定义 + 视觉映射表)");
    println!("> 空间定义:{}", space_path.display());
    println!("> 映射表:{}", map_path.display());
    println!("> 成员 {} 个 · 映射条目 {} 个", members.len(), entries.len());
    println!(
        "> 变体:{}",
        if variant_tags.is_empty() {
            "无(基准)".to_string()
        } else {
            variant_tags.join(" + ")
        }
    );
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
