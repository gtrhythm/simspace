//! **定义漂移机检**:对着(空间定义 + 变体 + 落盘请求产物)这一组文件逐条 PASS / WARN / FAIL。
//!
//! ★ **为什么要有机检**:空间定义是唯一真源,变体是装载期覆盖,落盘的请求产物是**旧代码生成**的快照
//!   —— 三者之间的漂移**人看不出来**(0.4 与 0.363 长得一样),但会让整条流水线 invalid 或误导复核。
//!   ⇒ 这条通路要有**机器判据**。
//!
//! ★ **只新增,不动内核语义**:不碰内核、不碰空间定义、不碰变体、不碰落盘产物 —— 只读它们。
//!   (落盘产物陈旧 ⇒ 只**报**出来 + 给重生成命令;**不代劳删/改** —— 那是别人的写范围。)
//! ★ **零第三方依赖**:只用 std + 本 crate 的 `json` / `loader` / `laser` / `definitions`。
//!
//! ## 六条判据
//!
//! | # | 判据 |
//! |---|---|
//! | ① | 空间定义本身可装载(`loader::load_space`) |
//! | ② | 覆盖目标存在性预检(变体里每条覆盖的量/归属模式/作用对象都必须存在) |
//! | ③a | **导出链路**:空间定义 + 变体 ⇒ 可装载(这是真正的链路) |
//! | ③b | **参考实现链路**:`laser::laser_engraver_definition` + 变体 ⇒ 可装载(WARN:参考实现不是导出链路) |
//! | ④ | 陈旧产物检测(`run/out/*.request.json` 的 `definition` vs 当前空间定义) |
//! | ⑤ | 成员完整性(每个成员有 `part_role`;函数读集里的量存在;pair 的两端点存在) |
//! | ⑥ | 定义一致性对照(`laser::laser_engraver_definition` vs 空间定义) |
//! | ⑦ | **导出链路自证**:`laser_export` 生成的请求里的 `definition` == 空间定义 + 该变体的覆盖 |
//!
//! 用法(★ **CWD = 仓库根**,与 `visual_audit` 同一口径):
//! ```text
//! definition_check [--space <空间定义.json>] [--variants <变体目录>] [--out <落盘产物目录>]
//!                  [--run <run.sh>] [--extra-variant <变体.json>]…
//! ```
//! 退出码:`0` 无不通过 · `1` 有不通过(逐条列出来)· `2` 用法错或文件读不到。

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};

use simspace_kernel::definitions::{Mode, QuantityKey};
use simspace_kernel::units::Value as UnitValue;
use simspace_kernel::json::{self, Json};
use simspace_kernel::{fixtures, laser, loader};

/// 一条机检的结果(PASS / WARN / FAIL 三态)。
struct Check {
    id: &'static str,
    title: String,
    /// `None` = PASS;`Some(WARN)` = 有告警;`Some(FAIL)` = 有不通过。
    level: Level,
    evidence: Vec<String>,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Level {
    Pass,
    /// 事实性提示(预期内的差异,不是缺陷)。
    Info,
    Warn,
    Fail,
}

impl Level {
    fn label(self) -> &'static str {
        match self {
            Level::Pass => "PASS",
            Level::Info => "INFO",
            Level::Warn => "WARN",
            Level::Fail => "FAIL",
        }
    }
    fn worse(self, other: Level) -> Level {
        match (self, other) {
            (Level::Fail, _) | (_, Level::Fail) => Level::Fail,
            (Level::Warn, _) | (_, Level::Warn) => Level::Warn,
            (Level::Info, _) | (_, Level::Info) => Level::Info,
            _ => Level::Pass,
        }
    }
}

// ---------------------------------------------------------------- 定义模型

/// 一个成员(按 id 索引)。
#[derive(Clone, Default)]
struct DefMember {
    id: String,
    /// 属性名 → 属性值(只取 `value`,不看 `dim` / `source`)。
    attrs: BTreeMap<String, Json>,
    /// 成员变量名(只比"有没有",不比值)。
    vars: BTreeSet<String>,
}

/// 一个成员对(成对属性的归属键)。
#[derive(Clone, Default)]
struct DefPair {
    id: String,
    /// 两个端点的成员 id。
    endpoints: Vec<String>,
    attrs: BTreeMap<String, Json>,
}

/// 一份"定义"的抽象模型(空间定义 / 请求产物里的 definition / 生成器现场构造的 definition
/// 都归约到它 ⇒ 三者可以逐字段对账)。
#[derive(Clone, Default)]
struct DefModel {
    members: BTreeMap<String, DefMember>,
    pairs: BTreeMap<String, DefPair>,
    /// 函数与判据声明要读的量(函数 id + 量名 + 归属模式)。
    reads: Vec<ReadItem>,
}

#[derive(Clone)]
struct ReadItem {
    owner: String,
    name: String,
    mode: String,
}

/// 从一份定义 JSON 抽出模型。
fn collect_model(definition: &Json) -> Result<DefModel, String> {
    let mut model = DefModel::default();
    let members = definition
        .get("members")
        .and_then(|m| m.as_arr())
        .ok_or_else(|| "定义里没有 members 列表".to_string())?;
    for member in members {
        let id = member
            .get("id")
            .and_then(|v| v.as_str())
            .ok_or_else(|| "有个成员没有 id".to_string())?
            .to_string();
        let mut entry = DefMember {
            id: id.clone(),
            ..Default::default()
        };
        if let Some(items) = member.get("attrs").and_then(|a| a.as_obj()) {
            for (name, spec) in items {
                let value = spec.get("value").cloned().unwrap_or(Json::Null);
                entry.attrs.insert(name.clone(), value);
            }
        }
        if let Some(items) = member.get("vars").and_then(|a| a.as_obj()) {
            for (name, _) in items {
                entry.vars.insert(name.clone());
            }
        }
        model.members.insert(id, entry);
    }
    // 成对属性(`attributes` 段)
    if let Some(list) = definition.get("attributes").and_then(|a| a.as_arr()) {
        for item in list {
            let name = item
                .get("name")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string();
            let owner = item.get("owner");
            let id = owner
                .and_then(|o| o.get("id"))
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string();
            let endpoints: Vec<String> = owner
                .and_then(|o| o.get("pair"))
                .and_then(|p| p.as_arr())
                .map(|list| {
                    list.iter()
                        .filter_map(|v| v.as_str().map(|s| s.to_string()))
                        .collect()
                })
                .unwrap_or_default();
            let value = item.get("value").cloned().unwrap_or(Json::Null);
            let pair = model.pairs.entry(id.clone()).or_insert_with(|| DefPair {
                id: id.clone(),
                endpoints: endpoints.clone(),
                attrs: BTreeMap::new(),
            });
            if pair.endpoints.is_empty() {
                pair.endpoints = endpoints;
            }
            pair.attrs.insert(name, value);
        }
    }
    // 读集(函数 + 判据)
    for section in ["functions", "criteria"] {
        if let Some(list) = definition.get(section).and_then(|s| s.as_arr()) {
            for item in list {
                let id = item
                    .get("id")
                    .and_then(|v| v.as_str())
                    .unwrap_or(section)
                    .to_string();
                if let Some(reads) = item.get("reads").and_then(|r| r.as_arr()) {
                    for read in reads {
                        model.reads.push(ReadItem {
                            owner: id.clone(),
                            name: read
                                .get("name")
                                .and_then(|v| v.as_str())
                                .unwrap_or("")
                                .to_string(),
                            mode: read
                                .get("mode")
                                .and_then(|v| v.as_str())
                                .unwrap_or("member")
                                .to_string(),
                        });
                    }
                }
            }
        }
    }
    Ok(model)
}

/// 两个值是否"一样"(数字带容差;其余按 JSON 文本比)。
fn values_equal(a: &Json, b: &Json) -> bool {
    match (a.as_f64(), b.as_f64()) {
        (Some(x), Some(y)) => {
            let scale = x.abs().max(y.abs()).max(1.0);
            (x - y).abs() <= 1e-12 * scale
        }
        _ => json::to_string(a) == json::to_string(b),
    }
}

/// 值的可读文本。
fn value_text(value: &Json) -> String {
    match value.as_f64() {
        Some(v) => format!("{v:e}"),
        None => json::to_string(value),
    }
}

/// 内核的 `units::Value` 的可读文本。
fn unit_value_text(value: &UnitValue) -> String {
    match value {
        UnitValue::Num(v) => format!("{v:e}"),
        UnitValue::Int(v) => format!("{v}"),
        UnitValue::Text(v) => v.clone(),
        UnitValue::List(items) => format!("{items:?}"),
    }
}

/// 两份模型的逐字段差异。
#[derive(Default)]
struct Diff {
    conflicts: Vec<String>,
    only_old: Vec<String>,
    only_new: Vec<String>,
}

/// 逐字段对账两份模型。
/// * `old` = 旧产物(请求文件里的 `definition`)· `new` = 当前真源(空间定义)。
fn compare_models(old: &DefModel, new: &DefModel) -> Diff {
    let mut diff = Diff::default();
    for (id, old_member) in &old.members {
        let new_member = match new.members.get(id) {
            Some(member) => member,
            None => {
                // 整个成员在当前定义里没了 ⇒ 逐个属性列出来(便于定位)
                if old_member.attrs.is_empty() {
                    diff.only_old.push(format!("成员 `{id}`(整个成员在当前定义里没了)"));
                } else {
                    for name in old_member.attrs.keys() {
                        diff.only_old.push(format!("成员 `{id}` 的属性 `{name}`(所属成员在当前定义里没了)"));
                    }
                }
                continue;
            }
        };
        for (name, old_value) in &old_member.attrs {
            match new_member.attrs.get(name) {
                Some(new_value) => {
                    if !values_equal(old_value, new_value) {
                        let diff_text = match (old_value.as_f64(), new_value.as_f64()) {
                            (Some(x), Some(y)) => format!("(差 {:+.6e})", y - x),
                            _ => String::new(),
                        };
                        diff.conflicts.push(format!(
                            "成员 `{id}` 的属性 `{name}`:旧产物 {} · 当前 {} {}",
                            value_text(old_value),
                            value_text(new_value),
                            diff_text
                        ));
                    }
                }
                None => diff.only_old.push(format!("成员 `{id}` 的属性 `{name}`")),
            }
        }
        for name in new_member.attrs.keys() {
            if !old_member.attrs.contains_key(name) {
                diff.only_new.push(format!("成员 `{id}` 的属性 `{name}`"));
            }
        }
        for name in &old_member.vars {
            if !new_member.vars.contains(name) {
                diff.only_old.push(format!("成员 `{id}` 的成员变量 `{name}`"));
            }
        }
        for name in &new_member.vars {
            if !old_member.vars.contains(name) {
                diff.only_new.push(format!("成员 `{id}` 的成员变量 `{name}`"));
            }
        }
    }
    for (id, new_member) in &new.members {
        if !old.members.contains_key(id) {
            // 新增成员 ⇒ 逐个属性列出来(便于定位)
            if new_member.attrs.is_empty() {
                diff.only_new.push(format!("成员 `{id}`(当前定义里新增的成员)"));
            } else {
                for name in new_member.attrs.keys() {
                    diff.only_new.push(format!("成员 `{id}` 的属性 `{name}`(当前定义里新增的成员)"));
                }
            }
        }
    }
    for (id, old_pair) in &old.pairs {
        let new_pair = match new.pairs.get(id) {
            Some(pair) => pair,
            None => {
                diff.only_old.push(format!("成员对 `{id}`(在当前定义里没了)"));
                continue;
            }
        };
        for (name, old_value) in &old_pair.attrs {
            match new_pair.attrs.get(name) {
                Some(new_value) => {
                    if !values_equal(old_value, new_value) {
                        diff.conflicts.push(format!(
                            "成员对 `{id}` 的属性 `{name}`:旧产物 {} · 当前 {}",
                            value_text(old_value),
                            value_text(new_value)
                        ));
                    }
                }
                None => diff.only_old.push(format!("成员对 `{id}` 的属性 `{name}`")),
            }
        }
        for name in new_pair.attrs.keys() {
            if !old_pair.attrs.contains_key(name) {
                diff.only_new.push(format!("成员对 `{id}` 的属性 `{name}`"));
            }
        }
    }
    for id in new.pairs.keys() {
        if !old.pairs.contains_key(id) {
            diff.only_new.push(format!("成员对 `{id}`(当前定义里新增的成员对)"));
        }
    }
    diff
}

// ---------------------------------------------------------------- 变体

/// 变体里的一条覆盖。
#[derive(Clone)]
struct OverrideItem {
    key: String,
    name: String,
    mode: String,
    target: String,
    value: Json,
}

/// 变体文件(可能是一张覆盖表,也可能是**批量清单**)。
struct VariantFile {
    path: PathBuf,
    /// 覆盖集合(批量文件 ⇒ 每个元素一个集合)。
    sets: Vec<(String, Vec<OverrideItem>)>,
}

/// 解析变体文件:`_` 开头的键是**说明文字**,必须跳过。
fn parse_variant(path: &Path) -> Result<VariantFile, String> {
    let value = read_json(path, "变体")?;
    let mut sets: Vec<(String, Vec<OverrideItem>)> = Vec::new();
    if let Some(list) = value.as_arr() {
        // 批量清单:`[{"id": "...", "params": {…}}, …]`
        for (index, item) in list.iter().enumerate() {
            let id = item
                .get("id")
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
                .unwrap_or_else(|| format!("#{index}"));
            let params = item
                .get("params")
                .cloned()
                .unwrap_or_else(|| item.clone());
            sets.push((id, collect_overrides(path, &params)?));
        }
    } else {
        sets.push((
            path.file_stem()
                .and_then(|s| s.to_str())
                .unwrap_or("variant")
                .to_string(),
            collect_overrides(path, &value)?,
        ));
    }
    Ok(VariantFile { path: path.to_path_buf(), sets })
}

/// 从一个覆盖对象里抽出覆盖项(跳过 `_` 开头的说明键)。
fn collect_overrides(path: &Path, value: &Json) -> Result<Vec<OverrideItem>, String> {
    let items = value
        .get("overrides")
        .and_then(|v| v.as_obj())
        .or_else(|| value.as_obj())
        .ok_or_else(|| format!("变体文件 {} 不是一个对象", path.display()))?;
    let mut out = Vec::new();
    for (key, item) in items {
        if key.starts_with('_') {
            continue; // 说明文字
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

/// 覆盖项 → 覆盖对象(`Json::Obj`),供 `loader::apply_overrides` 用。
fn overrides_to_json(items: &[OverrideItem]) -> Json {
    Json::Obj(
        items
            .iter()
            .map(|item| (item.key.clone(), item.value.clone()))
            .collect(),
    )
}

// ---------------------------------------------------------------- 小工具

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

/// 目录里的 `*.json`(排序 ⇒ 报错顺序稳定)。
fn json_files(dir: &Path) -> Result<Vec<PathBuf>, String> {
    let mut out = Vec::new();
    let entries = std::fs::read_dir(dir).map_err(|err| {
        format!(
            "读不到目录 {}:{err}\n\
             ⇒ 这条机检依赖它;先确认路径(默认相对**仓库根**,与 visual_audit 同一口径)",
            dir.display()
        )
    })?;
    for entry in entries {
        let entry = entry.map_err(|err| format!("读目录 {} 出错:{err}", dir.display()))?;
        let path = entry.path();
        if path.extension().and_then(|s| s.to_str()) == Some("json") {
            out.push(path);
        }
    }
    out.sort();
    Ok(out)
}

/// 从 `run.sh` 里抽出"变体叠加组合"(每行里连续出现的 `$V/xxx.json` 是一组)。
fn parse_run_combos(run_sh: &Path, variants_dir: &Path) -> Result<Vec<(String, Vec<PathBuf>)>, String> {
    let text = std::fs::read_to_string(run_sh).map_err(|err| {
        format!(
            "读不到 {}{err}\n\
             ⇒ 判据③要按 run.sh 实际用的叠加组合过一遍装载期检查",
            run_sh.display()
        )
    })?;
    let mut out: Vec<(String, Vec<PathBuf>)> = Vec::new();
    for line in text.lines() {
        let trimmed = line.trim();
        if trimmed.starts_with('#') {
            continue;
        }
        let mut group: Vec<PathBuf> = Vec::new();
        for token in trimmed.split_whitespace() {
            let name = match token.strip_prefix("\"$V/").and_then(|t| t.strip_suffix("\"")) {
                Some(name) => name,
                None => continue,
            };
            group.push(variants_dir.join(name));
        }
        if !group.is_empty() {
            let label = trimmed
                .split_whitespace()
                .take(2)
                .collect::<Vec<&str>>()
                .join(" ");
            out.push((label, group));
        }
    }
    Ok(out)
}

/// 把请求里的 `params`(键形如 `<量名>@<归属模式>:<对象>`)转成覆盖项。
fn params_to_items(params: &[(String, Json)], where_: &str) -> Vec<OverrideItem> {
    let mut out = Vec::new();
    for (key, value) in params {
        let (spec, target) = match key.split_once(':') {
            Some((spec, target)) => (spec, target),
            None => continue,
        };
        let (name, mode) = match spec.rsplit_once('@') {
            Some((name, mode)) => (name, mode),
            None => continue,
        };
        out.push(OverrideItem {
            key: key.clone(),
            name: name.to_string(),
            mode: mode.to_string(),
            target: target.to_string(),
            value: value.clone(),
        });
    }
    let _ = where_;
    out
}

/// 把一组覆盖套到**模型**上(覆盖只改属性值 ⇒ 只改 attrs 里的值)。
fn apply_items_to_model(model: &mut DefModel, items: &[OverrideItem]) {
    for item in items {
        if item.mode == "pair" {
            if let Some(pair) = model.pairs.get_mut(&item.target) {
                pair.attrs.insert(item.name.clone(), item.value.clone());
            }
            continue;
        }
        if let Some(member) = model.members.get_mut(&item.target) {
            member.attrs.insert(item.name.clone(), item.value.clone());
        }
    }
}

/// 临时文件路径(在系统临时目录 ⇒ **不落在仓库里**)。
fn temp_path(tag: &str) -> PathBuf {
    let safe: String = tag
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() || c == '-' || c == '_' { c } else { '_' })
        .collect();
    std::env::temp_dir().join(format!(
        "simspace-definition-check-{}-{}.json",
        std::process::id(),
        safe
    ))
}

// ---------------------------------------------------------------- main

fn main() -> std::process::ExitCode {
    let mut space_path = PathBuf::from("apps/laser-engraver/space/le-engraver.json");
    let mut variants_dir = PathBuf::from("apps/laser-engraver/variants");
    let mut out_dir = PathBuf::from("apps/laser-engraver/run/out");
    let mut run_sh = PathBuf::from("apps/laser-engraver/run/run.sh");
    let mut export_bin_path = PathBuf::from("kernel-rs/target/release/laser_export");
    let mut extra_variants: Vec<PathBuf> = Vec::new();
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut index = 0;
    while index < args.len() {
        match args[index].as_str() {
            "--space" => {
                index += 1;
                space_path = PathBuf::from(args.get(index).cloned().unwrap_or_default());
            }
            "--variants" => {
                index += 1;
                variants_dir = PathBuf::from(args.get(index).cloned().unwrap_or_default());
            }
            "--out" => {
                index += 1;
                out_dir = PathBuf::from(args.get(index).cloned().unwrap_or_default());
            }
            "--run" => {
                index += 1;
                run_sh = PathBuf::from(args.get(index).cloned().unwrap_or_default());
            }
            "--export-bin" => {
                index += 1;
                export_bin_path = PathBuf::from(args.get(index).cloned().unwrap_or_default());
            }
            "--extra-variant" => {
                index += 1;
                extra_variants.push(PathBuf::from(args.get(index).cloned().unwrap_or_default()));
            }
            other => {
                eprintln!("不认识的参数:{other}");
                eprintln!(
                    "用法:definition_check [--space <空间定义.json>] [--variants <变体目录>] \
                     [--out <落盘产物目录>] [--run <run.sh>] [--export-bin <laser_export>] \
                     [--extra-variant <变体.json>]…"
                );
                return std::process::ExitCode::from(2);
            }
        }
        index += 1;
    }

    // ---- 读空间定义 ----
    let space_json = match read_json(&space_path, "空间定义") {
        Ok(value) => value,
        Err(err) => {
            eprintln!("⛔ {err}");
            return std::process::ExitCode::from(2);
        }
    };
    let space_model = match collect_model(&space_json) {
        Ok(model) => model,
        Err(err) => {
            eprintln!("⛔ 空间定义有问题:{err}");
            return std::process::ExitCode::from(2);
        }
    };

    // ---- 读变体 ----
    let mut variant_files: Vec<VariantFile> = Vec::new();
    let mut variant_paths: Vec<PathBuf> = match json_files(&variants_dir) {
        Ok(list) => list,
        Err(err) => {
            eprintln!("⛔ {err}");
            return std::process::ExitCode::from(2);
        }
    };
    variant_paths.extend(extra_variants.iter().cloned());
    for path in &variant_paths {
        match parse_variant(path) {
            Ok(file) => variant_files.push(file),
            Err(err) => {
                eprintln!("⛔ {err}");
                return std::process::ExitCode::from(2);
            }
        }
    }

    // ---- 装载期基准(空间定义本身) ----
    let registry = fixtures::make_registry();
    let space = match loader::load_space(&space_json, &registry, "laser-engraver") {
        Ok(space) => space,
        Err(err) => {
            eprintln!("⛔ 空间定义装载失败:{err}");
            return std::process::ExitCode::from(2);
        }
    };

    let mut checks: Vec<Check> = Vec::new();

    // ---- ① 空间定义本身可装载 ----
    {
        let mut evidence = Vec::new();
        let mut level = Level::Pass;
        evidence.push(format!(
            "装载器:loader::load_space(registry = fixtures::make_registry())"
        ));
        evidence.push(format!(
            "装载成功:成员 {} 个 · 量 {} 个 · 函数 {} 个 · 判据 {} 个 · 成员对 {} 个",
            space.members.len(),
            space.quantities.len(),
            space.functions.len(),
            space.criteria.len(),
            space.pair_order.len()
        ));
        // 每个成员点名(装载失败时能定位到成员/量)
        for member in &space.members {
            evidence.push(format!(
                "成员 `{}`:groups={:?} · 变量 {} 个 · 属性 {} 个",
                member.id,
                member.groups,
                space
                    .quantities
                    .iter()
                    .filter(|q| q.owners.iter().any(|o| {
                        o.mode == Mode::Member && space.member_name(o.index) == member.id
                    }))
                    .count(),
                space
                    .quantities
                    .iter()
                    .filter(|q| {
                        q.is_attribute
                            && q.owners.iter().any(|o| {
                                o.mode == Mode::Member && space.member_name(o.index) == member.id
                            })
                    })
                    .count()
            ));
        }
        checks.push(Check {
            id: "①",
            title: "空间定义本身可装载(loader::load_space)".to_string(),
            level,
            evidence,
        });
    }

    // ---- ② 覆盖目标存在性预检 ----
    {
        let mut evidence = Vec::new();
        let mut level = Level::Pass;
        let mut checked = 0usize;
        for file in &variant_files {
            for (set_name, items) in &file.sets {
                for item in items {
                    checked += 1;
                    let where_ = format!("{} [{}]", file.path.display(), set_name);
                    // 键的拆法照抄框架口径(`loader::parse_override_key`)
                    let parsed = loader::parse_override_key(&item.key, &where_);
                    let (name, mode, target) = match parsed {
                        Ok((name, mode, target)) => (name, mode, target),
                        Err(err) => {
                            level = level.worse(Level::Fail);
                            evidence.push(format!("⛔ {}:键 `{}` 解析失败:{err}", where_, item.key));
                            continue;
                        }
                    };
                    // 量存在吗?
                    let name_id = match space.names.lookup(&name) {
                        Some(id) => id,
                        None => {
                            level = level.worse(Level::Fail);
                            evidence.push(format!(
                                "⛔ {}:`{}` ⇒ **没有这个量** `{name}@{mode}`(期望:量 `{name}` 存在,且归属模式是 {mode})\
                                 ⇒ 装载期会报 OVERRIDE_UNKNOWN_QUANTITY",
                                where_, item.key, mode = mode.as_str()
                            ));
                            continue;
                        }
                    };
                    let qkey = QuantityKey { name: name_id, mode };
                    let qid = match space.quantity_index.get(&qkey) {
                        Some(qid) => *qid,
                        None => {
                            level = level.worse(Level::Fail);
                            evidence.push(format!(
                                "⛔ {}:`{}` ⇒ 没有这个量 `{name}@{mode}`(该量名存在,但没有 {mode} 级的归属)\
                                 ⇒ 装载期会报 OVERRIDE_UNKNOWN_QUANTITY",
                                where_, item.key, mode = mode.as_str()
                            ));
                            continue;
                        }
                    };
                    let quantity = &space.quantities[qid as usize];
                    if !quantity.is_attribute {
                        level = level.worse(Level::Fail);
                        evidence.push(format!(
                            "⛔ {}:`{}` ⇒ `{name}@{mode}` 是成员变量(不是属性)⇒ 覆盖只能改属性值",
                            where_,
                            item.key,
                            mode = mode.as_str()
                        ));
                        continue;
                    }
                    // 作用对象存在吗?归属模式对得上吗?
                    let owner = match space.target_by_id(&target) {
                        Some(owner) => owner,
                        None => {
                            level = level.worse(Level::Fail);
                            evidence.push(format!(
                                "⛔ {}:`{}` ⇒ 作用对象 `{target}` **不存在**(期望:成员或成员对存在)",
                                where_, item.key
                            ));
                            continue;
                        }
                    };
                    if owner.mode != mode {
                        level = level.worse(Level::Fail);
                        evidence.push(format!(
                            "⛔ {}:`{}` ⇒ 作用对象 `{target}` 是 {} 级的,不是 {mode} 级的",
                            where_,
                            item.key,
                            owner.mode.as_str(),
                            mode = mode.as_str()
                        ));
                        continue;
                    }
                    // 这个对象上**确实有**这个属性吗?
                    let uid = space.owner_uid(&owner);
                    if !quantity.attribute_values.contains_key(&uid) {
                        level = level.worse(Level::Fail);
                        evidence.push(format!(
                            "⛔ {}:`{}` ⇒ 作用对象 `{target}` 上**没有**这个属性 `{name}`\
                             ⇒ 期望:成员 `{target}` 声明 `{name}`(或该成员对声明 `{name}`)",
                            where_, item.key
                        ));
                        continue;
                    }
                    evidence.push(format!(
                        "✓ {}:`{}` ⇒ 量 `{name}@{mode}` 存在 · 作用对象 `{target}` 存在且**恰好持有**这个属性(值 → {})",
                        where_,
                        item.key,
                        unit_value_text(&quantity.attribute_values[&uid]),
                        mode = mode.as_str()
                    ));
                }
            }
        }
        evidence.push(format!(
            "口径:`_` 开头的键是说明文字(已跳过);检查了 {checked} 条覆盖(跨 {} 个变体文件)",
            variant_files.len()
        ));
        checks.push(Check {
            id: "②",
            title: "覆盖目标存在性预检(变体里的每个量/归属模式/作用对象都必须存在)".to_string(),
            level,
            evidence,
        });
    }

    // ---- ③a 导出链路:空间定义 + 变体 ⇒ 可装载 ----
    //   ★ 这才是**真正的链路**:`laser_export --space <空间定义> --variant <变体>`
    //     读的就是空间定义 ⇒ 变体装不上 ⇒ 导出阶段就 invalid ⇒ 判 FAIL。
    {
        let mut evidence = Vec::new();
        let mut level = Level::Pass;
        evidence.push(format!(
            "口径:空间定义({})= **唯一真源**;导出链路 = `laser_export --space <空间定义> --variant <变体>` ⇒ 这里装不上就是导出阶段 invalid ⇒ 判 FAIL",
            space_path.display()
        ));
        // 逐个变体
        for file in &variant_files {
            for (set_name, items) in &file.sets {
                let where_ = format!("{} [{}]", file.path.display(), set_name);
                match loader::apply_overrides(&space, &overrides_to_json(items), &where_) {
                    Ok(_) => evidence.push(format!(
                        "✓ 变体 `{set_name}`({}):{} 条覆盖叠加后可装载 ✓",
                        file.path.display(),
                        items.len()
                    )),
                    Err(err) => {
                        level = level.worse(Level::Fail);
                        evidence.push(format!(
                            "⛔ 变体 `{set_name}`({}) 叠加后**装载失败** ⇒ 导出阶段就 invalid:{err}",
                            file.path.display()
                        ));
                    }
                }
            }
        }
        // run.sh 实际用的叠加组合
        match parse_run_combos(&run_sh, &variants_dir) {
            Ok(combos) => {
                for (label, paths) in combos {
                    let mut merged: Vec<OverrideItem> = Vec::new();
                    let mut missing = Vec::new();
                    for path in &paths {
                        match parse_variant(path) {
                            Ok(file) => {
                                for (_, items) in &file.sets {
                                    merged.extend(items.iter().cloned());
                                }
                            }
                            Err(err) => missing.push(err),
                        }
                    }
                    if !missing.is_empty() {
                        level = level.worse(Level::Fail);
                        evidence.push(format!("⛔ 组合 `{label}`:{}", missing.join(";")));
                        continue;
                    }
                    let where_ = format!("run.sh 组合 `{label}`");
                    match loader::apply_overrides(&space, &overrides_to_json(&merged), &where_) {
                        Ok(_) => evidence.push(format!(
                            "✓ run.sh 组合 `{label}`:{} 条覆盖叠加后可装载 ✓",
                            merged.len()
                        )),
                        Err(err) => {
                            level = level.worse(Level::Fail);
                            evidence.push(format!(
                                "⛔ run.sh 组合 `{label}` 叠加后**装载失败** ⇒ 这一条场景会 invalid:{err}"
                            ));
                        }
                    }
                }
            }
            Err(err) => {
                level = level.worse(Level::Fail);
                evidence.push(format!("⛔ {err}"));
            }
        }
        checks.push(Check {
            id: "③a",
            title: "导出链路:空间定义 + 变体 ⇒ 可装载(失败判 FAIL)".to_string(),
            level,
            evidence,
        });
    }

    // ---- ③b 参考实现链路:laser::laser_engraver_definition + 变体 ⇒ 可装载 ----
    //   ★ 参考实现**不是**导出链路:它供 gen_cases / le_video / parts_audit / machine_dim 用。
    //     它尚未长出 geom_* / camera ⇒ 几何类覆盖在它上面会失败 —— 这是**预期**,不是导出链路故障 ⇒ 判 WARN。
    {
        let mut evidence = Vec::new();
        let mut level = Level::Pass;
        evidence.push(String::from(
            "口径:参考实现(`laser::laser_engraver_definition`)供 gen_cases / le_video / parts_audit / machine_dim 使用;\
             **导出链路已不走它**(导出只认空间定义)⇒ 它装不上**不是**导出链路故障 ⇒ 这里只判 WARN。\
             它尚未长出 geom_*/camera ⇒ 几何类覆盖在它上面会失败,这是预期",
        ));
        let reference_json = laser::laser_engraver_definition(&laser::LaserOptions::default());
        match loader::load_space(&reference_json, &registry, "laser-engraver") {
            Ok(reference_space) => {
                for file in &variant_files {
                    for (set_name, items) in &file.sets {
                        let where_ = format!(
                            "{} [{}](参考实现)",
                            file.path.display(),
                            set_name
                        );
                        match loader::apply_overrides(
                            &reference_space,
                            &overrides_to_json(items),
                            &where_,
                        ) {
                            Ok(_) => evidence.push(format!(
                                "✓ 变体 `{set_name}`({}):在参考实现上也可装载 ✓",
                                file.path.display()
                            )),
                            Err(err) => {
                                level = level.worse(Level::Warn);
                                evidence.push(format!(
                                    "⚠ 变体 `{set_name}`({})在**参考实现**上装载失败(参考实现不是导出链路 ⇒ 这里只判 WARN;                                     几何类覆盖失败是预期内(参考实现还没有 geom_*/camera);真源链路是否失败看 ③a):{err}",
                                    file.path.display()
                                ));
                            }
                        }
                    }
                }
            }
            Err(err) => {
                level = level.worse(Level::Warn);
                evidence.push(format!("⚠ 参考实现装载失败(参考实现是导出链路的旁路,不影响导出):{err}"));
            }
        }
        checks.push(Check {
            id: "③b",
            title: "参考实现链路:laser::laser_engraver_definition + 变体 ⇒ 可装载(失败判 WARN,不是导出链路故障)".to_string(),
            level,
            evidence,
        });
    }

    // ---- ④ 陈旧产物检测 ----
    {
        let mut evidence = Vec::new();
        let mut level = Level::Pass;
        let mut files_checked = 0usize;
        let mut fields_checked = 0usize;
        let mut conflict_total = 0usize;
        let mut warn_total = 0usize;
        let files = match json_files(&out_dir) {
            Ok(list) => list,
            Err(err) => {
                level = level.worse(Level::Fail);
                evidence.push(format!("⛔ {err}"));
                Vec::new()
            }
        };
        // ★ **只扫请求文件**(`*.request.json`)：同目录里还有**信封**(`*.envelope.json`)
        //   ⇒ 它们本来就没有 `definition` 键 ⇒ 以前这项会**必然 FAIL**(而没人跑它 ⇒ 没人看见)。
        let files: Vec<PathBuf> = files
            .into_iter()
            .filter(|p| p.to_string_lossy().ends_with(".request.json"))
            .collect();
        for path in &files {
            let request = match read_json(path, "请求产物") {
                Ok(value) => value,
                Err(err) => {
                    level = level.worse(Level::Fail);
                    evidence.push(format!("⛔ {err}"));
                    continue;
                }
            };
            let definition = match request.get("definition") {
                Some(definition) => definition,
                None => {
                    level = level.worse(Level::Fail);
                    evidence.push(format!("⛔ {}:请求里没有 `definition`", path.display()));
                    continue;
                }
            };
            let old_model = match collect_model(definition) {
                Ok(model) => model,
                Err(err) => {
                    level = level.worse(Level::Fail);
                    evidence.push(format!("⛔ {}:{err}", path.display()));
                    continue;
                }
            };
            files_checked += 1;
            let diff = compare_models(&old_model, &space_model);
            fields_checked += old_model.members.len() + old_model.pairs.len();
            let file_name = path
                .file_name()
                .and_then(|s| s.to_str())
                .unwrap_or("?")
                .to_string();
            if diff.conflicts.is_empty() && diff.only_old.is_empty() && diff.only_new.is_empty() {
                evidence.push(format!("✓ {file_name}:与当前空间定义逐字段一致 ✓"));
                continue;
            }
            for line in &diff.conflicts {
                conflict_total += 1;
                level = level.worse(Level::Fail);
                evidence.push(format!("⛔ {file_name}:{line}"));
            }
            if !diff.only_old.is_empty() {
                warn_total += diff.only_old.len();
                level = level.worse(Level::Warn);
                evidence.push(format!(
                    "⚠ {file_name}:只在**旧产物**里有的量(现在删了/改名了):{}",
                    diff.only_old.join(" · ")
                ));
            }
            if !diff.only_new.is_empty() {
                warn_total += diff.only_new.len();
                level = level.worse(Level::Warn);
                evidence.push(format!(
                    "⚠ {file_name}:只在**当前定义**里有的量({} 项)⇒ 这个旧产物**还没按当前定义重新生成**:{}",
                    diff.only_new.len(),
                    diff.only_new.join(" · ")
                ));
            }
        }
        evidence.push(format!(
            "口径:请求文件里的 `definition` = 导出时的空间定义(未参数化;变体覆盖另放在 `params` 里)             ⇒ 与当前空间定义逐字段比;值冲突 ⇒ FAIL(旧产物会误导复核);             只在旧产物里有的量 / 只在当前定义里有的量 ⇒ WARN(还没重新生成)"
        ));
        evidence.push(format!(
            "共比对 {files_checked} 个请求文件 · {fields_checked} 个成员/成员对 · 值冲突 {conflict_total} 项 · 只在一侧 {warn_total} 项"
        ));
        checks.push(Check {
            id: "④",
            title: "陈旧产物检测(run/out/*.request.json vs 当前空间定义)".to_string(),
            level,
            evidence,
        });
    }

    // ---- ⑤ 成员完整性 ----
    {
        let mut evidence = Vec::new();
        let mut level = Level::Pass;
        // 5a:每个成员都有 part_role
        for (id, member) in &space_model.members {
            match member.attrs.get("part_role") {
                Some(role) => evidence.push(format!(
                    "成员 `{id}`:part_role = {} ✓",
                    value_text(role)
                )),
                None => {
                    level = level.worse(Level::Fail);
                    evidence.push(format!(
                        "⛔ 成员 `{id}`:**没有 `part_role`**(说不清它是哪一类)"
                    ));
                }
            }
        }
        // 5b:函数/判据读集里的量必须存在
        for read in &space_model.reads {
            let mode = if read.mode == "pair" {
                Mode::Pair
            } else {
                Mode::Member
            };
            let name_id = space.names.lookup(&read.name);
            let qid = name_id.and_then(|id| space.quantity_index.get(&QuantityKey { name: id, mode }));
            match qid {
                Some(qid) => {
                    let quantity = &space.quantities[*qid as usize];
                    let owners: Vec<String> = quantity
                        .owners
                        .iter()
                        .map(|owner| space.target_id_of(owner))
                        .collect();
                    if owners.is_empty() {
                        level = level.worse(Level::Fail);
                        evidence.push(format!(
                            "⛔ `{}` 读 `{name}@{mode}`(读集里的量必须存在)⇒ 该量**没有任何归属对象**",
                            read.owner,
                            name = read.name,
                            mode = mode.as_str()
                        ));
                    } else {
                        evidence.push(format!(
                            "✓ `{}` 读 `{name}@{mode}`:存在 · 归属对象 {} 个({})",
                            read.owner,
                            owners.len(),
                            owners.join("/"),
                            name = read.name,
                            mode = mode.as_str()
                        ));
                    }
                }
                None => {
                    level = level.worse(Level::Fail);
                    evidence.push(format!(
                        "⛔ `{}` 读 `{name}@{mode}` ⇒ **空间定义里没有这个量**(读了没声明)",
                        read.owner,
                        name = read.name,
                        mode = mode.as_str()
                    ));
                }
            }
        }
        // 5c:pair 级量的两个端点都存在
        for (id, pair) in &space_model.pairs {
            if pair.endpoints.len() != 2 {
                level = level.worse(Level::Fail);
                evidence.push(format!(
                    "⛔ 成员对 `{id}`:端点数 = {}(必须是两个)",
                    pair.endpoints.len()
                ));
                continue;
            }
            let mut missing = Vec::new();
            for endpoint in &pair.endpoints {
                if !space_model.members.contains_key(endpoint) {
                    missing.push(endpoint.clone());
                }
            }
            if missing.is_empty() {
                evidence.push(format!(
                    "✓ 成员对 `{id}`:两端点 {} 都存在 ✓",
                    pair.endpoints.join(" + ")
                ));
            } else {
                level = level.worse(Level::Fail);
                evidence.push(format!(
                    "⛔ 成员对 `{id}`:端点 {} **不存在**",
                    missing.join(" + ")
                ));
            }
        }
        checks.push(Check {
            id: "⑤",
            title: "成员完整性(每个成员有 part_role;读集里的量存在;pair 两端点存在)".to_string(),
            level,
            evidence,
        });
    }

    // ---- ⑥ 定义一致性对照(参考实现 vs 空间定义) ----
    {
        let mut evidence = Vec::new();
        let mut level = Level::Pass;
        let reference = laser::laser_engraver_definition(&laser::LaserOptions::default());
        let reference_model = match collect_model(&reference) {
            Ok(model) => model,
            Err(err) => {
                level = level.worse(Level::Fail);
                evidence.push(format!("⛔ 参考实现定义有问题:{err}"));
                DefModel::default()
            }
        };
        if !reference_model.members.is_empty() {
            let diff = compare_models(&reference_model, &space_model);
            for line in &diff.conflicts {
                level = level.worse(Level::Fail);
                evidence.push(format!("⛔ {line}"));
            }
            if !diff.only_new.is_empty() {
                // ★ 只在空间定义里有的量 ⇒ **INFO**(预期内:几何 geom_* / camera 等视觉层量,
                //   参考实现还没长出来;导出链路以空间定义为真源 ⇒ 不是缺陷)。
                level = level.worse(Level::Info);
                evidence.push(format!(
                    "ℹ 只在**空间定义**里有的量({} 项)—— 预期内(几何 geom_*/相机等视觉层量,参考实现还没有)⇒ INFO,不是缺陷",
                    diff.only_new.len()
                ));
                for line in &diff.only_new {
                    evidence.push(format!("    · {line}"));
                }
            }
            if !diff.only_old.is_empty() {
                // ★ 只在参考实现里有的量 ⇒ 真源可能**漏了** ⇒ 报 WARN(不是 INFO)。
                level = level.worse(Level::Warn);
                evidence.push(format!(
                    "⚠ 只在**参考实现**里有的量({} 项)—— 真源(空间定义)可能漏了这些量 ⇒ 报出来",
                    diff.only_old.len()
                ));
                for line in &diff.only_old {
                    evidence.push(format!("    · {line}"));
                }
            }
            evidence.push(format!(
                "口径:两边都有但值不同 ⇒ FAIL(真漂移);只在空间定义有 ⇒ INFO(预期内);只在参考实现有 ⇒ WARN(真源可能漏了);\
                 共 {} 项值冲突 · {} 项只在空间定义里 · {} 项只在参考实现里",
                diff.conflicts.len(),
                diff.only_new.len(),
                diff.only_old.len()
            ));
        }
        checks.push(Check {
            id: "⑥",
            title: "定义一致性对照(laser::laser_engraver_definition vs 空间定义)".to_string(),
            level,
            evidence,
        });
    }

    // ---- ⑦ 导出链路自证:laser_export 生成的请求 == 空间定义 + 该变体的覆盖 ----
    {
        let mut evidence = Vec::new();
        let mut level = Level::Pass;
        let export_bin = export_bin_path.clone();
        if !export_bin.exists() {
            level = level.worse(Level::Warn);
            evidence.push(format!(
                "⚠ 找不到导出工具 {} ⇒ 这一条没法自证;先编:cargo build --release --manifest-path kernel-rs/Cargo.toml",
                export_bin.display()
            ));
        } else {
            evidence.push(format!("导出工具:{}", export_bin.display()));
            for file in &variant_files {
                for (set_name, items) in &file.sets {
                    // 期望 = 空间定义 + 该变体的覆盖(覆盖只改属性值)
                    let mut expected = space_model.clone();
                    apply_items_to_model(&mut expected, items);
                    // 导出工具只吃**对象**形式的变体文件 ⇒ 批量文件(power-scan.json)按元素拆开
                    let tmp_variant = temp_path(&format!("variant-{}", set_name));
                    let tmp_request = temp_path(&format!("request-{}", set_name));
                    if let Err(err) = std::fs::write(
                        &tmp_variant,
                        json::to_string_pretty(&overrides_to_json(items)),
                    ) {
                        level = level.worse(Level::Fail);
                        evidence.push(format!(
                            "⛔ 变体 `{set_name}`:写不了临时变体文件 {}:{err}",
                            tmp_variant.display()
                        ));
                        continue;
                    }
                    let output = std::process::Command::new(&export_bin)
                        .arg("--space")
                        .arg(&space_path)
                        .arg("--variant")
                        .arg(&tmp_variant)
                        .arg("--out")
                        .arg(&tmp_request)
                        .arg("--steps")
                        .arg("30")
                        .output();
                    let output = match output {
                        Ok(output) => output,
                        Err(err) => {
                            level = level.worse(Level::Fail);
                            evidence.push(format!(
                                "⛔ 变体 `{set_name}`:跑不动导出工具 {}:{err}",
                                export_bin.display()
                            ));
                            let _ = std::fs::remove_file(&tmp_variant);
                            continue;
                        }
                    };
                    if !output.status.success() {
                        level = level.worse(Level::Fail);
                        evidence.push(format!(
                            "⛔ 变体 `{set_name}`:导出工具**失败**(退出码 {:?})⇒ 导出链路就断了:{}",
                            output.status.code(),
                            String::from_utf8_lossy(&output.stderr).trim()
                        ));
                        let _ = std::fs::remove_file(&tmp_variant);
                        let _ = std::fs::remove_file(&tmp_request);
                        continue;
                    }
                    let request = match read_json(&tmp_request, "临时请求") {
                        Ok(value) => value,
                        Err(err) => {
                            level = level.worse(Level::Fail);
                            evidence.push(format!("⛔ 变体 `{set_name}`:{err}"));
                            let _ = std::fs::remove_file(&tmp_variant);
                            let _ = std::fs::remove_file(&tmp_request);
                            continue;
                        }
                    };
                    let produced_base = match request.get("definition") {
                        Some(definition) => match collect_model(definition) {
                            Ok(model) => model,
                            Err(err) => {
                                level = level.worse(Level::Fail);
                                evidence.push(format!(
                                    "⛔ 变体 `{set_name}`:请求里的 definition 有问题:{err}"
                                ));
                                let _ = std::fs::remove_file(&tmp_variant);
                                let _ = std::fs::remove_file(&tmp_request);
                                continue;
                            }
                        },
                        None => {
                            level = level.worse(Level::Fail);
                            evidence.push(format!("⛔ 变体 `{set_name}`:请求里没有 `definition`"));
                            let _ = std::fs::remove_file(&tmp_variant);
                            let _ = std::fs::remove_file(&tmp_request);
                            continue;
                        }
                    };
                    // ⑦-1:导出工具**不许改动定义本身**(CLI 覆盖除外;我们这里不传 CLI 覆盖)
                    let base_diff = compare_models(&space_model, &produced_base);
                    if base_diff.conflicts.is_empty()
                        && base_diff.only_old.is_empty()
                        && base_diff.only_new.is_empty()
                    {
                        evidence.push(format!(
                            "✓ 变体 `{set_name}`:请求里的 `definition` 与空间定义**逐字段一致**(导出工具没偷偷改定义)✓"
                        ));
                    } else {
                        level = level.worse(Level::Fail);
                        evidence.push(format!(
                            "⛔ 变体 `{set_name}`:请求里的 `definition` 与空间定义**不一致** ⇒ 导出工具改动了定义"
                        ));
                        for line in base_diff
                            .conflicts
                            .iter()
                            .chain(base_diff.only_old.iter())
                            .chain(base_diff.only_new.iter())
                            .take(20)
                        {
                            evidence.push(format!("    ⛔ {line}"));
                        }
                    }
                    // ⑦-2:请求里的 `params` 必须正好是本变体的覆盖(一个不多一个不少)
                    let request_params = request
                        .get("params")
                        .and_then(|p| p.as_obj())
                        .cloned()
                        .unwrap_or_default();
                    let mut params_problems: Vec<String> = Vec::new();
                    for item in items {
                        match request_params.iter().find(|(key, _)| *key == item.key) {
                            Some((_, value)) => {
                                if !values_equal(value, &item.value) {
                                    params_problems.push(format!(
                                        "`{}`:变体里 {} · 请求里 {}",
                                        item.key,
                                        value_text(&item.value),
                                        value_text(value)
                                    ));
                                }
                            }
                            None => params_problems.push(format!("`{}`:请求里**丢了**这条覆盖", item.key)),
                        }
                    }
                    for (key, value) in &request_params {
                        if !items.iter().any(|item| item.key == *key) {
                            params_problems.push(format!(
                                "`{key}`:请求里**多出**一条覆盖(值 {})",
                                value_text(value)
                            ));
                        }
                    }
                    if params_problems.is_empty() {
                        evidence.push(format!(
                            "✓ 变体 `{set_name}`:请求里的 `params` 与变体的 {} 条覆盖**一一对应** ✓",
                            items.len()
                        ));
                    } else {
                        level = level.worse(Level::Fail);
                        evidence.push(format!(
                            "⛔ 变体 `{set_name}`:请求里的 `params` 与变体对不上:"
                        ));
                        for line in params_problems.iter().take(20) {
                            evidence.push(format!("    ⛔ {line}"));
                        }
                    }
                    // ⑦-3:生效值(定义 + params)必须等于「空间定义 + 该变体的覆盖」
                    let mut produced_effective = produced_base.clone();
                    apply_items_to_model(
                        &mut produced_effective,
                        &params_to_items(&request_params, "请求 params"),
                    );
                    let diff = compare_models(&expected, &produced_effective);
                    if diff.conflicts.is_empty()
                        && diff.only_old.is_empty()
                        && diff.only_new.is_empty()
                    {
                        evidence.push(format!(
                            "✓ 变体 `{set_name}`:生效值(定义 + params)与「空间定义 + 该变体的覆盖」**逐字段一致** ✓"
                        ));
                    } else {
                        level = level.worse(Level::Fail);
                        evidence.push(format!(
                            "⛔ 变体 `{set_name}`:生效值(定义 + params)与「空间定义 + 该变体的覆盖」**不一致**"
                        ));
                        for line in diff
                            .conflicts
                            .iter()
                            .chain(diff.only_old.iter())
                            .chain(diff.only_new.iter())
                            .take(20)
                        {
                            evidence.push(format!("    ⛔ {line}"));
                        }
                        let extra = diff.conflicts.len() + diff.only_old.len() + diff.only_new.len();
                        if extra > 60 {
                            evidence.push(format!("    (共 {extra} 项差异,上面只列了前 60 项)"));
                        }
                    }
                    let _ = std::fs::remove_file(&tmp_variant);
                    let _ = std::fs::remove_file(&tmp_request);
                }
            }
            evidence.push(String::from(
                "口径:① 请求里的 `definition` 必须与空间定义逐字段一致(导出工具不改定义);\
                 ② 请求里的 `params` 必须与变体的覆盖一一对应;\
                 ③ 生效值(定义 + params)必须等于「空间定义 + 该变体的覆盖」⇒ 任一不成立 ⇒ FAIL",
            ));
        }
        checks.push(Check {
            id: "⑦",
            title: "导出链路自证(laser_export 生成的请求 == 空间定义 + 该变体的覆盖)".to_string(),
            level,
            evidence,
        });
    }

    // ---- 输出 ----
    println!("# 定义漂移机检(空间定义 + 变体 + 落盘请求产物)");
    println!("> 空间定义:{}", space_path.display());
    println!("> 变体目录:{}", variants_dir.display());
    println!("> 落盘产物:{}", out_dir.display());
    println!(
        "> 成员 {} 个 · 成员对 {} 个 · 变体文件 {} 个",
        space_model.members.len(),
        space_model.pairs.len(),
        variant_files.len()
    );
    println!();
    for check in &checks {
        println!("## {} {} —— {}", check.id, check.level.label(), check.title);
        for line in &check.evidence {
            println!("  - {line}");
        }
        println!();
    }
    println!("| 判据 | 结果 |");
    println!("|---|---|");
    for check in &checks {
        println!(
            "| {} {} | {} |",
            check.id,
            check.title,
            match check.level {
                Level::Pass => "PASS",
                Level::Info => "INFO",
                Level::Warn => "WARN",
                Level::Fail => "**FAIL**",
            }
        );
    }
    println!();
    let count = |level: Level| checks.iter().filter(|c| c.level == level).count();
    let failed = count(Level::Fail);
    let warned = count(Level::Warn);
    let infos = count(Level::Info);
    let passed = count(Level::Pass);
    println!(
        "结论:{} —— 通过 {} / INFO {} / 告警 {} / 不通过 {}",
        if failed == 0 { "无不通过" } else { "有不通过" },
        passed,
        infos,
        warned,
        failed
    );
    if failed == 0 {
        std::process::ExitCode::SUCCESS
    } else {
        std::process::ExitCode::from(1)
    }
}
