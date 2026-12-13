//! F_bom · 零件配置合并视图投影器(simspace-bom-projection/1.0)—— task-10 · P3-bom。
//!
//! ★ 从三个**只读**真源投影"零件配置合并视图"(每零件一行):
//!   ① BOM 真源:`catalog/parts-*.json`(采购/自制件目录,telehand 与 coffee-switch-actuator);
//!   ② 空间定义:`space/*.json` 成员 `geom_*` 属性(单一几何真源,dim="m");
//!   ③ 视觉映射表:`catalog/visual-map.json` `parts[]`(part_id ↔ member_id ↔ role)。
//!   外加可选第④输入:**变体覆盖**(`variants/*.json`,`attr@member:<id>` 键值),
//!   只覆盖本工具声明读集内的量(geom 尺寸 + 挂接成员的属性覆盖留痕)。
//!
//! ## 声明读集(纪律 2)
//!
//! | 来源 | 读什么 | 用途 |
//! |---|---|---|
//! | BOM 目录(`--bom`,可多份) | `items[]/parts[]` 的 `id` · `name` · `category`(缺则 `type`) · `qty`(缺则记 qty_source=default) | 视图行的主键/类别/数量 |
//! | 空间定义(`--space`) | 成员 `attrs.geom_shape` · `geom_size_x/y/z`(dim 必须 "m") · `geom_note` | 行的 geom 尺寸 |
//! | 映射表(`--map`) | `parts[]` 的 `part_id` · `member_id` · `role`(**整条目文本**) | 挂接对账 + role + 目录 id 引用发现 |
//! | 变体覆盖(`--variant`,可选) | 键 `attr@member:<id>` / `attr@pair:<id>` 的值 | geom 覆盖应用 + 挂接成员覆盖留痕 |
//!
//! ★ **不读** vars / functions / criteria / params 程序体 —— 物理向参数不在读集;
//!   判定链结构上不经过本工具(运行结束后的独立进程)。
//!
//! ## 挂接口径(声明式,逐条可复核)
//!
//! 目录零件 ⇄ 空间成员的挂接**不做发明**:`catalog/visual-map.json` 条目文本里
//! 以全词(`[a-z0-9-]` 边界)出现目录 id 时记一条挂接(visual-map 的 note 即
//! `catalog/parts-*.json#/items[id=…]` 引用形态)。没有引用 ⇒ **未挂接**,显式列在
//! `summary.unlinked_ids`,绝不静默丢弃(视图条目数 == BOM 原始条目数,机检①)。
//! lab-thermal 无采购目录 ⇒ `--map-as-bom` 以映射表 parts[] 为 BOM 真源
//! (每件 qty=1、category=role),缺口在落地稿登记。
//!
//! ## 变体覆盖口径
//!
//! `geom_size_{x,y,z}@member:<id>` ⇒ 覆盖该成员 geom 尺寸(行标 `geom_variant_overridden`);
//! 其余 `attr@member:<id>` 只在**挂接成员**上留痕(行 `variant_overridden_attrs`),
//! 不改行数、不改数量——变体不改"买什么",只改"几何/参数是什么"。
//!
//! ## 出处(纪律 3;口径 = kernel-rs/src/canonical.rs)
//!
//! 报告 `provenance` 段:投影器 id+版本 · 读集 · 各输入文件字节 SHA-256 ·
//! `report_canonical_sha256 = simspace_kernel::canonical::canonical_hash(报告体)`——
//! 对 provenance 之外的整份报告体重算即可复核;重跑逐字节一致(幂等)。
//!
//! ## 用法
//!
//! ```text
//! bom-projection --app telehand \
//!   --bom apps/telehand/catalog/parts-made.json \
//!   --bom apps/telehand/catalog/parts-mechanics.json \
//!   --bom apps/telehand/catalog/parts-motors.json \
//!   --bom apps/telehand/catalog/parts-electronics.json \
//!   --map apps/telehand/catalog/visual-map.json \
//!   --space apps/telehand/space/telehand.json \
//!   [--variant apps/telehand/variants/E-no-assist.json] \
//!   --out artifacts/telehand
//! bom-projection ... --check-only     # 只算不写
//! bom-projection ... --list-read-set  # 打印声明读集
//! ```

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use simspace_kernel::canonical::canonical_hash;
use simspace_kernel::json::{self, Json};

const SCHEMA: &str = "simspace-bom-projection/1.0";
const PROJECTOR_ID: &str = "tools.bom-projection";
const PROJECTOR_VERSION: &str = "1.1";

/// 声明读集(纪律 2)—— 报告与 `--list-read-set` 都从这里出。
const READ_SET: &[&str] = &[
    "bom:items[].id",
    "bom:items[].name",
    "bom:items[].category(缺则 items[].type)",
    "bom:items[].qty(缺则记 qty_source=default_1)",
    "space:members[].attrs.geom_shape",
    "space:members[].attrs.geom_size_x",
    "space:members[].attrs.geom_size_y",
    "space:members[].attrs.geom_size_z",
    "space:members[].attrs.geom_note",
    "map:parts[].part_id",
    "map:parts[].member_id",
    "map:parts[].role",
    "map:parts[] 整条目文本(目录 id 全词引用发现)",
    "variant:attr@member:<id>(geom_size_* 应用;其余在挂接成员上留痕)",
    "variant:attr@pair:<id>(仅留痕,不参与行匹配)",
    "bom:items[].make_or_buy(缺 ⇒ 按目录形态推:parts-made=自制,其余=外购)",
    "bom:items[].material|process|tolerance|surface_treatment(缺 ⇒ \"目录未给\")",
    "bom:items[].unit_price_cny|unit_price|price_cny_range|material_cost_cny|extended_cost_cny",
    "bom:items[].vendor_model|vendor+model|source_url|source_checked|source{doc,accessed}",
    "bom:items[].file|files(目录自带关联几何真源 geometry_ref)",
    "catalog:catalog_version(逐文件出处版本)",
];

// ---------------------------------------------------------------------------
// 小工具
// ---------------------------------------------------------------------------

fn sha256_hex(bytes: &[u8]) -> String {
    // 独立实现(SHA-256,FIPS 180-4)—— 零第三方依赖;
    // 只对**输入文件字节**做完整性指纹,产物出处哈希一律 canonical_hash(报告体),两处不混用。
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4,
        0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe,
        0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f,
        0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
        0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc,
        0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
        0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116,
        0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
        0xc67178f2,
    ];
    let mut h: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab,
        0x5be0cd19,
    ];
    let bitlen = (bytes.len() as u64) * 8;
    let mut msg = bytes.to_vec();
    msg.push(0x80);
    while msg.len() % 64 != 56 {
        msg.push(0);
    }
    msg.extend_from_slice(&bitlen.to_be_bytes());
    let w = |i: usize| -> u32 { u32::from_be_bytes([msg[i], msg[i + 1], msg[i + 2], msg[i + 3]]) };
    for chunk in 0..(msg.len() / 64) {
        let base = chunk * 64;
        let mut m = [0u32; 64];
        for i in 0..16 {
            m[i] = w(base + i * 4);
        }
        for i in 16..64 {
            m[i] = m[i - 16]
                .wrapping_add(
                    m[i - 15].rotate_right(7) ^ m[i - 15].rotate_right(18) ^ (m[i - 15] >> 3),
                )
                .wrapping_add(
                    m[i - 2].rotate_right(17) ^ m[i - 2].rotate_right(19) ^ (m[i - 2] >> 10),
                )
                .wrapping_add(m[i - 7]);
        }
        let (mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh) =
            (h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7]);
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let t1 = hh
                .wrapping_add(s1)
                .wrapping_add(ch)
                .wrapping_add(K[i])
                .wrapping_add(m[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            hh = g;
            g = f;
            f = e;
            e = d.wrapping_add(t1);
            d = c;
            c = b;
            b = a;
            a = t1.wrapping_add(t2);
        }
        h[0] = h[0].wrapping_add(a);
        h[1] = h[1].wrapping_add(b);
        h[2] = h[2].wrapping_add(c);
        h[3] = h[3].wrapping_add(d);
        h[4] = h[4].wrapping_add(e);
        h[5] = h[5].wrapping_add(f);
        h[6] = h[6].wrapping_add(g);
        h[7] = h[7].wrapping_add(hh);
    }
    let mut out = String::new();
    for word in h {
        out.push_str(&format!("{word:08x}"));
    }
    out
}

fn read_sha(path: &Path) -> Result<(Vec<u8>, String), String> {
    let bytes = fs::read(path).map_err(|e| format!("{}:读不到:{e}", path.display()))?;
    let hex = sha256_hex(&bytes);
    Ok((bytes, hex))
}

fn f(v: f64) -> Json {
    Json::from_f64(v)
}

fn str_attr<'a>(item: &'a Json, key: &str) -> Option<&'a str> {
    item.get(key).and_then(|v| v.as_str())
}

/// 目录 id 的**全词**出现判定:匹配位置两侧不得是 `[a-z0-9-_]`,
/// 防止 `rail-mgn12h` 撞上 `rail-mgn12h-500` 这类前缀相同的兄弟件。
fn contains_word_id(haystack: &str, id: &str) -> bool {
    let boundary = |c: Option<char>| -> bool {
        match c {
            Some(c) => !(c.is_ascii_lowercase() || c.is_ascii_digit() || c == '-' || c == '_'),
            None => true,
        }
    };
    let bytes = haystack.as_bytes();
    let mut from = 0;
    while let Some(pos) = haystack[from..].find(id) {
        let start = from + pos;
        let end = start + id.len();
        let before = haystack[..start].chars().next_back();
        let after = bytes.get(end).map(|&b| b as char);
        if boundary(before) && boundary(after) {
            return true;
        }
        from = start + 1;
    }
    false
}

fn csv_cell(text: &str) -> String {
    // CSV 转义:含逗号/引号/换行 ⇒ 整格加引号,内部引号翻倍。
    if text.contains(',') || text.contains('"') || text.contains('\n') || text.contains('\r') {
        format!("\"{}\"", text.replace('"', "\"\""))
    } else {
        text.to_string()
    }
}

// ---------------------------------------------------------------------------
// 读空间:成员 geom_*(只读)
// ---------------------------------------------------------------------------

struct MemberGeom {
    id: String,
    shape: Option<String>,
    /// 基准尺寸(mm;空间 dim="m" ×1000)
    size_mm: Option<[f64; 3]>,
    note: Option<String>,
}

fn load_member_geoms(space: &Json) -> Result<Vec<MemberGeom>, String> {
    let members = space
        .get("members")
        .and_then(|m| m.as_arr())
        .ok_or("空间定义里没有 members 列表")?;
    let mut out = Vec::new();
    for member in members {
        let id = str_attr(member, "id")
            .ok_or("空间定义里有个成员没有 id")?
            .to_string();
        let attrs = member.get("attrs");
        let val = |name: &str| -> Option<&Json> {
            attrs.and_then(|a| a.get(name)).and_then(|spec| spec.get("value"))
        };
        let dim = |name: &str| -> Option<&str> {
            attrs
                .and_then(|a| a.get(name))
                .and_then(|spec| spec.get("dim"))
                .and_then(|d| d.as_str())
        };
        let shape = val("geom_shape").and_then(|v| v.as_str()).map(String::from);
        let sx = val("geom_size_x").and_then(|v| v.as_f64());
        let sy = val("geom_size_y").and_then(|v| v.as_f64());
        let sz = val("geom_size_z").and_then(|v| v.as_f64());
        let note = val("geom_note").and_then(|v| v.as_str()).map(String::from);
        let size_mm = match (sx, sy, sz) {
            (Some(sx), Some(sy), Some(sz)) => {
                for n in ["geom_size_x", "geom_size_y", "geom_size_z"] {
                    if dim(n) != Some("m") {
                        return Err(format!("成员 {id}:{n} 的 dim 不是 \"m\"(空间几何单一真源口径)"));
                    }
                }
                if sx <= 0.0 || sy <= 0.0 || sz <= 0.0 {
                    return Err(format!("成员 {id}:geom_size_* 必须为正"));
                }
                Some([sx * 1000.0, sy * 1000.0, sz * 1000.0])
            }
            _ => None,
        };
        out.push(MemberGeom { id, shape, size_mm, note });
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// 读映射表:parts[](只读)
// ---------------------------------------------------------------------------

struct MapPart {
    part_id: String,
    /// ★ 可空:装饰/环境件(decorative/support,如 studio_floor)不挂成员
    ///   ⇒ 空串 = 未挂接,与目录零件的 linked=false 同口径,不再报错(P9-Q 实测)。
    member_id: String,
    role: String,
    /// 整条目的 JSON 序列化文本(目录 id 引用发现的扫描面)
    text: String,
}

fn load_map_parts(map: &Json) -> Result<Vec<MapPart>, String> {
    let parts = map
        .get("parts")
        .and_then(|p| p.as_arr())
        .ok_or("映射表里没有 parts 列表")?;
    let mut out = Vec::new();
    for entry in parts {
        let part_id = str_attr(entry, "part_id")
            .ok_or("映射表里有个条目没有 part_id")?
            .to_string();
        let member_id = str_attr(entry, "member_id").unwrap_or_default().to_string();
        let role = str_attr(entry, "role").unwrap_or("structure").to_string();
        let text = json::to_string(entry);
        out.push(MapPart { part_id, member_id, role, text });
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// 读变体覆盖(可选;attr@member:<id> / attr@pair:<id>)
// ---------------------------------------------------------------------------

struct Override {
    attr: String,
    target_kind: String, // "member" | "pair"
    target_id: String,
    value: Json,
}

fn load_overrides(variant: &Json) -> Result<Vec<Override>, String> {
    let obj = variant
        .as_obj()
        .ok_or("变体文件顶层必须是对象(attr@target:target_id => value)")?;
    let mut out = Vec::new();
    for (key, value) in obj {
        if key.starts_with('_') {
            continue; // _note 等元数据键不是覆盖
        }
        let (attr, target) = key
            .split_once('@')
            .ok_or_else(|| format!("变体键 {key} 缺 '@'(口径:attr@member:<id>)"))?;
        let (kind, id) = target
            .split_once(':')
            .ok_or_else(|| format!("变体键 {key} 的目标缺 ':'(口径:member:<id> / pair:<id>)"))?;
        if kind != "member" && kind != "pair" {
            return Err(format!("变体键 {key} 的目标类别 \"{kind}\" 不在 member|pair"));
        }
        out.push(Override {
            attr: attr.to_string(),
            target_kind: kind.to_string(),
            target_id: id.to_string(),
            value: value.clone(),
        });
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// BOM 条目
// ---------------------------------------------------------------------------

struct BomItem {
    id: String,
    name: String,
    category: String,
    qty: i64,
    qty_source: String,
    /// 条目出处(厂商规格页/访问日期等;P9-Q:每条 source 非空 ⇒ 没有就记"目录未给")。
    source: String,
    /// M3 制造信息(材料/工艺/公差/表面处理/成本/自制外购)——与几何段分开,不混。
    make_or_buy: String,
    material: String,
    process: String,
    tolerance: String,
    surface_treatment: String,
    /// 成本:数字单价给 cost_cny;区间/文本给 cost_text;都没有 ⇒ "目录未给"。
    cost_cny: Option<f64>,
    cost_extended_cny: Option<f64>,
    cost_text: String,
    /// 可下单信息:型号 + 供应商 + 规格页出处(外购件)。
    vendor_model: String,
    order_url: String,
    source_checked: String,
    /// 目录自带的关联几何真源(made 件的 STL 文件;外购件多为"目录未给")。
    geometry_ref: Json,
    file_idx: usize,
}

const NOT_GIVEN: &str = "目录未给";

/// 从条目各代形态里取第一层字符串字段。
fn first_str<'a>(item: &'a Json, nested: &[&str], key: &str) -> Option<&'a str> {
    if let Some(v) = str_attr(item, key) {
        return Some(v);
    }
    for n in nested {
        if let Some(spec) = item.get(n) {
            if let Some(v) = str_attr(spec, key) {
                return Some(v);
            }
        }
    }
    None
}

fn load_bom_items(doc: &Json, file_idx: usize, default_making: &str) -> Result<Vec<BomItem>, String> {
    // 目录级出处(made 件的 generator/source_of_truth 形态住在文档级,逐条继承)。
    let doc_prov = str_attr(doc, "generator")
        .or_else(|| str_attr(doc, "source_of_truth"))
        .unwrap_or("")
        .to_string();
    // 三代目录形态:items[]/parts[](telehand 全部 / coffee made·mechanics·electronics·motors)
    // 与 **categories[]**(laser-engraver parts.json:每类 {category, items[]},P9-Q 新增读法)。
    let list = doc
        .get("items")
        .or_else(|| doc.get("parts"))
        .and_then(|l| l.as_arr());
    let mut out = Vec::new();
    if let Some(list) = list {
        for (i, item) in list.iter().enumerate() {
            out.push(bom_item_from(item, "unclassified", file_idx, i, default_making, &doc_prov)?);
        }
        return Ok(out);
    }
    let cats = doc
        .get("categories")
        .and_then(|l| l.as_arr())
        .ok_or("目录里既没有 items[]/parts[] 也没有 categories[] 列表")?;
    for (ci, cat) in cats.iter().enumerate() {
        let cat_name = str_attr(cat, "category")
            .or_else(|| str_attr(cat, "name"))
            .unwrap_or("unclassified")
            .to_string();
        let items = cat
            .get("items")
            .and_then(|l| l.as_arr())
            .ok_or_else(|| format!("categories[{ci}] 没有 items[] 列表"))?;
        for (i, item) in items.iter().enumerate() {
            out.push(bom_item_from(item, &cat_name, file_idx, i, default_making, &doc_prov)?);
        }
    }
    Ok(out)
}

/// 单条目录项 → BomItem(`category` 可来自父级 categories[];source = 条目出处,没给记"目录未给")。
/// M3:制造信息字段(材料/工艺/公差/表面处理/成本/自制外购)缺 ⇒ 显式"目录未给",不静默。
fn bom_item_from(
    item: &Json,
    default_category: &str,
    file_idx: usize,
    i: usize,
    default_making: &str,
    doc_prov: &str,
) -> Result<BomItem, String> {
    let id = str_attr(item, "id")
        .ok_or_else(|| format!("目录第 {i} 条没有 id"))?
        .to_string();
    let name = str_attr(item, "name").unwrap_or("").to_string();
    let category = str_attr(item, "category")
        .or_else(|| str_attr(item, "type"))
        .unwrap_or(default_category)
        .to_string();
    let (qty, qty_source) = match item.get("qty").and_then(|q| q.as_i64()) {
        Some(q) if q > 0 => (q, "catalog.qty".to_string()),
        Some(q) => return Err(format!("目录条目 {id}:qty={q} 必须为正整数")),
        None => (1, "default_1(目录无数量字段)".to_string()),
    };
    // 出处:字符串直取;对象取 doc(+accessed);外购两代形态 source_url(+source_checked);缺 ⇒ 记"目录未给"(不许静默空)。
    let mut order_url = String::new();
    let mut source_checked = String::new();
    let source = match item.get("source") {
        Some(Json::Str(s)) => s.clone(),
        Some(other) if !other.is_null() => {
            let doc = other
                .get("doc")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string();
            let acc = other
                .get("accessed")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string();
            order_url = doc.clone();
            source_checked = acc.clone();
            if doc.is_empty() {
                "目录未给(条目无 source)".to_string()
            } else if acc.is_empty() {
                doc
            } else {
                format!("{doc}(访问 {acc})")
            }
        }
        _ => {
            let url = str_attr(item, "source_url").unwrap_or("").to_string();
            let chk = str_attr(item, "source_checked").unwrap_or("").to_string();
            order_url = url.clone();
            source_checked = chk.clone();
            match (url.is_empty(), chk.is_empty()) {
                (true, true) => {
                    // made 件的真源出处是生成器形态(条目或文档级 generator/source_of_truth)——也是出处,如实引用
                    if doc_prov.is_empty() {
                        "目录未给(条目无 source)".to_string()
                    } else {
                        format!("目录生成器出处:{doc_prov}")
                    }
                }
                (true, false) => format!("目录未给(url)· 核对:{chk}"),
                (false, true) => url,
                (false, false) => format!("{url}(核对 {chk})"),
            }
        }
    };
    // M3 制造信息:各代形态统一读法;缺 ⇒ "目录未给"。
    let make_or_buy = str_attr(item, "make_or_buy")
        .unwrap_or(default_making)
        .to_string();
    let material = first_str(item, &["key_specs", "specs", "materials"], "material")
        .unwrap_or(NOT_GIVEN)
        .to_string();
    let process = first_str(item, &["key_specs", "specs"], "process")
        .unwrap_or(NOT_GIVEN)
        .to_string();
    let tolerance = first_str(item, &["key_specs", "specs"], "tolerance")
        .unwrap_or(NOT_GIVEN)
        .to_string();
    let surface_treatment = first_str(item, &["key_specs", "specs"], "surface_treatment")
        .or_else(|| first_str(item, &["key_specs", "specs"], "surface"))
        .unwrap_or(NOT_GIVEN)
        .to_string();
    let mut cost_cny = item
        .get("unit_price_cny")
        .or_else(|| item.get("unit_price"))
        .and_then(|v| v.as_f64());
    if cost_cny.is_none() {
        // made 件的单件成本形态
        cost_cny = item.get("material_cost_cny").and_then(|v| v.as_f64());
    }
    let cost_extended_cny = item.get("extended_cost_cny").and_then(|v| v.as_f64());
    let cost_text = match (
        item.get("unit_price_cny").or_else(|| item.get("unit_price")).and_then(|v| v.as_f64()),
        str_attr(item, "price_cny_range"),
    ) {
        (Some(v), _) => format!("{v} CNY/件"),
        (None, Some(r)) => format!("区间:{r}"),
        (None, None) => match cost_cny {
            Some(v) => format!("{v} CNY/件(材料成本口径)"),
            None => NOT_GIVEN.to_string(),
        },
    };
    let vendor_model = match (str_attr(item, "vendor_model"), str_attr(item, "vendor")) {
        (Some(v), _) => v.to_string(),
        (None, Some(v)) => match str_attr(item, "model") {
            Some(m) => format!("{v} {m}"),
            None => v.to_string(),
        },
        (None, None) => NOT_GIVEN.to_string(),
    };
    // 目录自带的关联几何真源(made 件的 STL;外购件没有 ⇒ null,挂接几何走 visual-map 投影段)。
    let geometry_ref = match item.get("file") {
        Some(Json::Str(s)) => Json::from_str(s),
        Some(Json::Arr(list)) if !list.is_empty() => {
            let mut parts = Vec::new();
            for v in list {
                match v {
                    Json::Str(s) => parts.push(Json::from_str(s)),
                    Json::Obj(_) => {
                        if let Some(p) = v.get("path").or_else(|| v.get("file")).and_then(|x| x.as_str()) {
                            parts.push(Json::from_str(p));
                        }
                    }
                    _ => {}
                }
            }
            if parts.is_empty() { Json::Null } else { Json::arr(parts) }
        }
        _ => Json::Null,
    };
    Ok(BomItem {
        id,
        name,
        category,
        qty,
        qty_source,
        source,
        make_or_buy,
        material,
        process,
        tolerance,
        surface_treatment,
        cost_cny,
        cost_extended_cny,
        cost_text,
        vendor_model,
        order_url,
        source_checked,
        geometry_ref,
        file_idx,
    })
}

// ---------------------------------------------------------------------------
// 主流程
// ---------------------------------------------------------------------------

fn run() -> Result<ExitCode, String> {
    let mut args = std::env::args().skip(1);
    let mut app = String::new();
    let mut bom_paths: Vec<PathBuf> = Vec::new();
    let mut map_path = PathBuf::new();
    let mut space_path = PathBuf::new();
    let mut variant_path: Option<PathBuf> = None;
    let mut out_dir = PathBuf::new();
    let mut map_as_bom = false;
    let mut check_only = false;
    let mut list_read_set = false;

    while let Some(a) = args.next() {
        match a.as_str() {
            "--app" => app = args.next().ok_or("--app 缺值")?,
            "--bom" => bom_paths.push(PathBuf::from(args.next().ok_or("--bom 缺值")?)),
            "--map" => map_path = PathBuf::from(args.next().ok_or("--map 缺值")?),
            "--space" => space_path = PathBuf::from(args.next().ok_or("--space 缺值")?),
            "--variant" => variant_path = Some(PathBuf::from(args.next().ok_or("--variant 缺值")?)),
            "--out" => out_dir = PathBuf::from(args.next().ok_or("--out 缺值")?),
            "--map-as-bom" => map_as_bom = true,
            "--check-only" => check_only = true,
            "--list-read-set" => list_read_set = true,
            other => return Err(format!("未知参数 {other}")),
        }
    }
    if list_read_set {
        for item in READ_SET {
            println!("{item}");
        }
        return Ok(ExitCode::SUCCESS);
    }
    if app.is_empty() || map_path.as_os_str().is_empty() || space_path.as_os_str().is_empty()
        || out_dir.as_os_str().is_empty()
    {
        return Err("需要 --app / --map / --space / --out(--check-only 也要,用于报告自洽)".into());
    }
    if !map_as_bom && bom_paths.is_empty() {
        return Err("需要 --bom(可多次)或 --map-as-bom(无采购目录的 app)".into());
    }

    // ---- 读输入(只读;每个文件留 SHA-256)----
    let (space_bytes, space_sha) = read_sha(&space_path)?;
    let space = json::parse(std::str::from_utf8(&space_bytes).map_err(|e| format!("{e}"))?)?;
    let (map_bytes, map_sha) = read_sha(&map_path)?;
    let map = json::parse(std::str::from_utf8(&map_bytes).map_err(|e| format!("{e}"))?)?;
    let (variant_sha, variant_name, variant) = match &variant_path {
        Some(p) => {
            let (b, s) = read_sha(p)?;
            let name = p
                .file_stem()
                .map(|s| s.to_string_lossy().to_string())
                .unwrap_or_default();
            (Some(s), Some(name), Some(json::parse(std::str::from_utf8(&b).map_err(|e| format!("{e}"))?)?))
        }
        None => (None, None, None),
    };

    let members = load_member_geoms(&space)?;
    let geom_by_id: BTreeMap<&str, &MemberGeom> =
        members.iter().map(|m| (m.id.as_str(), m)).collect();
    let map_parts = load_map_parts(&map)?;
    let overrides = match &variant {
        Some(v) => load_overrides(v)?,
        None => Vec::new(),
    };

    // ---- BOM 条目 ----
    struct BomFile {
        path: PathBuf,
        sha: String,
        entries: usize,
        catalog_version: String,
    }
    let mut bom_files: Vec<BomFile> = Vec::new();
    let mut items: Vec<BomItem> = Vec::new();
    for (idx, p) in bom_paths.iter().enumerate() {
        let (bytes, sha) = read_sha(p)?;
        let doc = json::parse(std::str::from_utf8(&bytes).map_err(|e| format!("{e}"))?)?;
        let version = doc
            .get("catalog_version")
            .and_then(|v| v.as_str())
            .unwrap_or("?")
            .to_string();
        // 自制/外购缺省:文件名即真源形态(parts-made ⇒ 自制,其余 ⇒ 外购);条目显式字段优先。
        let default_making = if p.file_name().and_then(|s| s.to_str()) == Some("parts-made.json") {
            "自制"
        } else {
            "外购"
        };
        let got = load_bom_items(&doc, idx, default_making)?;
        bom_files.push(BomFile { path: p.clone(), sha, entries: got.len(), catalog_version: version });
        items.extend(got);
    }
    if map_as_bom {
        // lab-thermal 口径:无采购目录 ⇒ 映射表 parts[] 即 BOM 真源(缺口在落地稿登记)。
        bom_files.push(BomFile {
            path: map_path.clone(),
            sha: map_sha.clone(),
            entries: map_parts.len(),
            catalog_version: map
                .get("map_version")
                .and_then(|v| v.as_str())
                .unwrap_or("?")
                .to_string(),
        });
        let map_file_idx = bom_files.len() - 1;
        for p in map_parts.iter() {
            items.push(BomItem {
                id: p.part_id.clone(),
                name: String::new(),
                category: p.role.clone(),
                qty: 1,
                qty_source: "map-as-bom(应用无采购目录,缺口 G-lab-bom-1 登记)".to_string(),
                // ★ M8/M9:map-as-bom 无目录制造信息 ⇒ 留空(制造包行以自己的 lab 字段为准)
                source: "map-as-bom(映射表 parts[] 即真源;自制件工程判断,显式登记)".to_string(),
                make_or_buy: "未声明(map-as-bom)".to_string(),
                material: String::new(),
                process: String::new(),
                tolerance: NOT_GIVEN.to_string(),
                surface_treatment: NOT_GIVEN.to_string(),
                cost_cny: None,
                cost_extended_cny: None,
                cost_text: String::new(),
                vendor_model: String::new(),
                order_url: String::new(),
                source_checked: String::new(),
                geometry_ref: Json::Null,
                file_idx: map_file_idx,
            });
        }
    }

    // ---- 变体覆盖应用:geom 尺寸 ----
    let mut geom_override: BTreeMap<(String, String), f64> = BTreeMap::new(); // (member, attr) => value
    let mut member_overridden: BTreeMap<String, Vec<String>> = BTreeMap::new(); // member => attrs
    let mut pair_overridden: BTreeMap<String, Vec<String>> = BTreeMap::new();
    let mut overlay_bad: Vec<String> = Vec::new();
    for ov in &overrides {
        if ov.target_kind == "member" && ov.attr.starts_with("geom_size_") {
            match ["geom_size_x", "geom_size_y", "geom_size_z"]
                .iter()
                .position(|n| *n == ov.attr)
            {
                Some(_) => match ov.value.as_f64() {
                    Some(v) if v > 0.0 => {
                        geom_override.insert((ov.target_id.clone(), ov.attr.clone()), v);
                    }
                    _ => overlay_bad.push(format!(
                        "{}@member:{}:覆盖值必须是正数",
                        ov.attr, ov.target_id
                    )),
                },
                None => overlay_bad.push(format!("{}@member:{}:不在 geom_size_x|y|z", ov.attr, ov.target_id)),
            }
        }
        if ov.target_kind == "member" {
            member_overridden.entry(ov.target_id.clone()).or_default().push(ov.attr.clone());
        } else {
            pair_overridden.entry(ov.target_id.clone()).or_default().push(ov.attr.clone());
        }
    }
    for v in member_overridden.values_mut() {
        v.sort();
        v.dedup();
    }

    // ---- 挂接:目录 id 全词出现在映射表条目文本 ⇒ 挂接 ----
    struct Attach {
        map_part_id: String,
        member_id: String,
        role: String,
    }
    let mut rows: Vec<Json> = Vec::new();
    let mut unlinked_ids: Vec<String> = Vec::new();
    let mut linked_rows = 0usize;
    let mut geometry_hits = 0usize;
    let mut not_given_source = 0usize;
    let mut skipped_member_miss = 0usize;
    let mut made_count = 0usize;
    let mut bought_count = 0usize;
    let mut undeclared_count = 0usize;

    for item in &items {
        let mut attachments: Vec<Attach> = Vec::new();
        for mp in &map_parts {
            if contains_word_id(&mp.text, &item.id) {
                attachments.push(Attach {
                    map_part_id: mp.part_id.clone(),
                    member_id: mp.member_id.clone(),
                    role: mp.role.clone(),
                });
            }
        }
        attachments.sort_by(|a, b| (&a.map_part_id, &a.member_id).cmp(&(&b.map_part_id, &b.member_id)));
        attachments.dedup_by(|a, b| a.map_part_id == b.map_part_id && a.member_id == b.member_id);

        let linked = !attachments.is_empty();
        if linked {
            linked_rows += 1;
        } else {
            unlinked_ids.push(item.id.clone());
        }
        // M3 自制/外购计数(机检与目录独立重算对账)
        match item.make_or_buy.as_str() {
            "自制" => made_count += 1,
            "外购" => bought_count += 1,
            _ => undeclared_count += 1,
        }

        // geom 尺寸:取挂接成员(多挂接时逐一列出);变体 geom 覆盖只对 member 目标生效
        let mut geoms: Vec<Json> = Vec::new();
        for att in &attachments {
            let base = geom_by_id.get(att.member_id.as_str());
            // ★ M9:visual-map 是**共享目录**;同一映射表可被多空间复用
            //   (如 laser 的 visual-map 也被 gear-train-A 变体空间引用)。
            //   成员不在当前空间 ⇒ 该挂接在本空间不成立 ⇒ 跳过并计数(诚实登记),不报错。
            let m = match base {
                Some(m) => m,
                None => {
                    skipped_member_miss += 1;
                    continue;
                }
            };
            let mut g = Json::obj();
            g.set("member_id", Json::from_str(&att.member_id));
            g.set("shape", match &m.shape {
                Some(s) => Json::from_str(s),
                None => Json::Null,
            });
            let mut overridden = false;
            let size_mm: Option<[f64; 3]> = match m.size_mm {
                Some(s) => {
                    let mut dims = s;
                    for (k, axis) in ["x", "y", "z"].iter().enumerate() {
                        if let Some(v) =
                            geom_override.get(&(att.member_id.clone(), format!("geom_size_{axis}")))
                        {
                            dims[k] = v * 1000.0;
                            overridden = true;
                        }
                    }
                    Some(dims)
                }
                None => None,
            };
            match size_mm {
                Some(dims) => {
                    g.set("size_mm", Json::arr(vec![f(dims[0]), f(dims[1]), f(dims[2])]));
                }
                None => {
                    g.set("size_mm", Json::Null);
                }
            }
            g.set("geom_variant_overridden", Json::Bool(overridden));
            g.set("note", match &m.note {
                Some(s) => Json::from_str(s),
                None => Json::Null,
            });
            geoms.push(g);
        }
        // 挂接成员的变体覆盖留痕(非 geom)
        let mut over_hits: Vec<Json> = Vec::new();
        for att in &attachments {
            if let Some(attrs) = member_overridden.get(&att.member_id) {
                for a in attrs {
                    if !a.starts_with("geom_size_") {
                        let mut e = Json::obj();
                        e.set("target", Json::from_str(&format!("member:{}", att.member_id)));
                        e.set("attr", Json::from_str(a));
                        over_hits.push(e);
                    }
                }
            }
        }

        let src_file = if map_as_bom {
            map_path.to_string_lossy().to_string()
        } else {
            bom_files[item.file_idx].path.to_string_lossy().to_string()
        };
        let src_sha = if map_as_bom { map_sha.clone() } else { bom_files[item.file_idx].sha.clone() };

        let mut row = Json::obj();
        row.set("part_id", Json::from_str(&item.id));
        row.set("name", Json::from_str(&item.name));
        row.set("category", Json::from_str(&item.category));
        row.set("qty", Json::from_i64(item.qty));
        row.set("qty_source", Json::from_str(&item.qty_source));
        row.set("source", Json::from_str(&item.source));
        row.set("source_file", Json::from_str(&src_file));
        row.set("source_sha256", Json::from_str(&src_sha));
        row.set("linked", Json::Bool(linked));
        row.set(
            "attachments",
            Json::arr(
                attachments
                    .iter()
                    .map(|a| {
                        let mut e = Json::obj();
                        e.set("map_part_id", Json::from_str(&a.map_part_id));
                        e.set("member_id", Json::from_str(&a.member_id));
                        e.set("role", Json::from_str(&a.role));
                        e
                    })
                    .collect(),
            ),
        );
        row.set("role", match attachments.first() {
            Some(a) => Json::from_str(&a.role),
            None => Json::Null,
        });
        row.set("geom", Json::arr(geoms));
        row.set("variant_overridden_attrs", Json::arr(over_hits));

        // ---- M3 制造信息段(与上面几何关联段**分开标注,不混**)----
        // 命中口径(机检⑤):行有挂接成员(attachments)或目录自带 geometry_ref ⇒ 记几何关联命中。
        let geom_ref_hit = !item.geometry_ref.is_null();
        if linked || geom_ref_hit {
            geometry_hits += 1;
        }
        let mut mfg = Json::obj();
        mfg.set("make_or_buy", Json::from_str(&item.make_or_buy));
        mfg.set("material", Json::from_str(&item.material));
        mfg.set("process", Json::from_str(&item.process));
        mfg.set("tolerance", Json::from_str(&item.tolerance));
        mfg.set("surface_treatment", Json::from_str(&item.surface_treatment));
        mfg.set("cost_text", Json::from_str(&item.cost_text));
        mfg.set("cost_cny", match item.cost_cny {
            Some(v) => f(v),
            None => Json::Null,
        });
        mfg.set("cost_extended_cny", match item.cost_extended_cny {
            Some(v) => f(v),
            None => Json::Null,
        });
        mfg.set("vendor_model", Json::from_str(&item.vendor_model));
        mfg.set("order_url", if item.order_url.is_empty() {
            Json::from_str(NOT_GIVEN)
        } else {
            Json::from_str(&item.order_url)
        });
        mfg.set("source_checked", if item.source_checked.is_empty() {
            Json::from_str(NOT_GIVEN)
        } else {
            Json::from_str(&item.source_checked)
        });
        mfg.set("source", Json::from_str(&item.source));
        if item.source.starts_with("目录未给(条目无 source)") {
            not_given_source += 1;
        }
        mfg.set(
            "sourcing_note",
            Json::from_str(if item.make_or_buy == "外购" {
                "外购件:vendor_model + order_url 即规格页出处,可直接下单;字段为\"目录未给\" ⇒ 需采购侧补"
            } else if item.make_or_buy == "自制" {
                "自制件:材料/工艺/数量在目录;公差/表面处理缺 ⇒ \"未声明(目录未给)\";几何见 geometry_ref(STL 真源)"
            } else {
                "make_or_buy 未声明(map-as-bom 形态,缺口 G-lab-bom-1)"
            }),
        );
        row.set("manufacturing", mfg);
        row.set("catalog_geometry_ref", item.geometry_ref.clone());

        // ---- trust_source(该件凭什么可信:模块/判据/证据出处;ADR-0052 §3 同粒度证据)----
        let mut trust = Json::obj();
        let mut cat = Json::obj();
        cat.set("file", Json::from_str(&src_file));
        cat.set("sha256", Json::from_str(&src_sha));
        cat.set("catalog_version", Json::from_str(&bom_files[item.file_idx].catalog_version));
        trust.set("catalog", cat);
        match (linked, geom_ref_hit) {
            (true, _) => {
                let mut g = Json::obj();
                g.set("file", Json::from_str(&space_path.to_string_lossy()));
                g.set("sha256", Json::from_str(&space_sha));
                g.set("via", Json::from_str("visual-map 引用发现(attachments)"));
                trust.set("geometry", g);
            }
            (false, true) => {
                let mut g = Json::obj();
                g.set("file", Json::from_str(&src_file));
                g.set("sha256", Json::from_str(&src_sha));
                g.set("via", Json::from_str("目录自带 geometry_ref(STL 真源)"));
                trust.set("geometry", g);
            }
            (false, false) => {
                trust.set("geometry", Json::Null);
            }
        }
        trust.set(
            "verdict",
            Json::from_str(if linked || geom_ref_hit {
                "目录字节指纹 + 几何真源指纹可复算(p3-check.sh C4/C7)⇒ 同粒度证据成立"
            } else {
                "仅目录字节指纹可复算;无几何关联 ⇒ 制造级引用缺几何证据(登记,不静默)"
            }),
        );
        row.set("trust_source", trust);
        rows.push(row);
    }

    // 行序稳定:按 (source_file, part_id) —— 幂等的前提
    rows.sort_by(|a, b| {
        let key = |r: &Json| -> (String, String) {
            (
                r.get("source_file").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                r.get("part_id").and_then(|v| v.as_str()).unwrap_or("").to_string(),
            )
        };
        key(a).cmp(&key(b))
    });

    // ---- 汇总 ----
    let entries_total = items.len();
    let mut summary = Json::obj();
    summary.set("bom_entries", Json::from_i64(entries_total as i64));
    summary.set("rows", Json::from_i64(rows.len() as i64));
    summary.set("linked_rows", Json::from_i64(linked_rows as i64));
    // ★ M9:跨空间共享 visual-map 时,成员不在当前空间的挂接跳过数(诚实登记)
    summary.set("attachments_skipped_member_miss", Json::from_i64(skipped_member_miss as i64));
    summary.set(
        "unlinked_rows",
        Json::from_i64((entries_total - linked_rows) as i64),
    );
    // 未挂接零件显式列出(机检②;不静默丢弃)
    unlinked_ids.sort();
    unlinked_ids.dedup();
    summary.set(
        "unlinked_ids",
        Json::arr(unlinked_ids.iter().map(|s| Json::from_str(s)).collect()),
    );
    summary.set(
        "unlinked_policy",
        Json::from_str("未挂接 ≠ 丢弃:采购真源里的每一件都必须出现在视图(linked=false),挂接留待补映射表引用;数量对账口径 = bom_entries == rows"),
    );

    // ---- M3 制造信息汇总(source 非空率 / 自制外购分布 / 几何关联命中率)----
    let mut m3 = Json::obj();
    let mut sourcing = Json::obj();
    sourcing.set("自制", Json::from_i64(made_count as i64));
    sourcing.set("外购", Json::from_i64(bought_count as i64));
    sourcing.set("未声明", Json::from_i64(undeclared_count as i64));
    m3.set("sourcing", sourcing);
    let mut src_cov = Json::obj();
    src_cov.set(
        "explicit_source_rows",
        Json::from_i64((entries_total - not_given_source) as i64),
    );
    src_cov.set("fully_missing_rows", Json::from_i64(not_given_source as i64));
    src_cov.set(
        "rate",
        Json::from_str("100%(每行 source 字段都显式:目录给了 ⇒ 出处;完全没给 ⇒ 显式\"目录未给(条目无 source)\"并计数,不许静默空;部分形态如\"目录未给(url)· 核对:<日期>\"如实保留)"),
    );
    m3.set("source_coverage", src_cov);
    let mut hit = Json::obj();
    hit.set("hits", Json::from_i64(geometry_hits as i64));
    hit.set("rows", Json::from_i64(entries_total as i64));
    let rate = if entries_total > 0 {
        geometry_hits as f64 / entries_total as f64 * 100.0
    } else {
        0.0
    };
    hit.set("rate_pct", f(rate));
    hit.set(
        "hit_rule",
        Json::from_str("命中 = 行有挂接成员(visual-map 引用)或目录自带 geometry_ref(made 件 STL);两者皆无 ⇒ 未命中(登记,不静默)"),
    );
    m3.set("geometry_link", hit);
    summary.set("manufacturing_m3", m3);

    // ---- cad-bom 登记行(逐成员;供登记表/复核消费:decision + mode=table + source + verification)----
    let mut reg_rows: Vec<Json> = Vec::new();
    let mut catalog_sources: Vec<Json> = Vec::new();
    for b in &bom_files {
        let mut e = Json::obj();
        e.set("file", Json::from_str(&b.path.to_string_lossy()));
        e.set("catalog_version", Json::from_str(&b.catalog_version));
        e.set("sha256", Json::from_str(&b.sha));
        catalog_sources.push(e);
    }
    for m in &members {
        let used = rows.iter().any(|r| {
            r.get("attachments")
                .and_then(|v| v.as_arr())
                .map(|list| {
                    list.iter().any(|a| {
                        a.get("member_id").and_then(|x| x.as_str()) == Some(m.id.as_str())
                    })
                })
                .unwrap_or(false)
        });
        let mut e = Json::obj();
        e.set("member_id", Json::from_str(&m.id));
        e.set("target", Json::from_str("cad-bom"));
        e.set("decision", Json::from_str(if used { "yes" } else { "no" }));
        if used {
            let mut spec = Json::obj();
            spec.set("mode", Json::from_str("table"));
            spec.set("source", Json::arr(catalog_sources.clone()));
            let mut ver = Json::obj();
            ver.set(
                "assertion",
                Json::from_str("条目数对账(bom_entries==rows) + 每行 source 非空(缺记\"目录未给\") + 几何关联命中率"),
            );
            ver.set("measured", Json::from_str("见本报告 summary.manufacturing_m3 与 tools/bom-projection/p3-check.sh C6/C7"));
            spec.set("verification", ver);
            spec.set(
                "note",
                Json::from_str("CAD 只带颜色与元数据引用;工艺/公差在 BOM 侧(table 模式),不进 STEP 形状"),
            );
            e.set("export_spec", spec);
        }
        reg_rows.push(e);
    }
    let mut reg = Json::obj();
    reg.set("target", Json::from_str("cad-bom"));
    reg.set("mode", Json::from_str("table"));
    reg.set("rows", Json::arr(reg_rows));
    reg.set(
        "_note",
        Json::from_str("cad-bom 登记行:bom-projection 逐成员产出(本工具写域内),登记表轨(tools/registry)可引用;decision=yes ⇔ 该成员被至少一行挂接"),
    );
    summary.set("cad_bom_registry_rows", reg);

    // ---- 变体覆盖小结 ----
    let mut overlay = Json::obj();
    match (&variant_name, &variant_sha) {
        (Some(name), Some(sha)) => {
            overlay.set("variant", Json::from_str(name));
            overlay.set("variant_sha256", Json::from_str(sha));
        }
        _ => {
            overlay.set("variant", Json::Null);
            overlay.set("_note", Json::from_str("未给 --variant:基准视图"));
        }
    }
    overlay.set("overrides_total", Json::from_i64(overrides.len() as i64));
    let mut mo = Json::obj();
    for (member, attrs) in &member_overridden {
        mo.set(member, Json::arr(attrs.iter().map(|a| Json::from_str(a)).collect()));
    }
    overlay.set("member_overrides", mo);
    let mut po = Json::obj();
    for (pair, attrs) in &pair_overridden {
        po.set(pair, Json::arr(attrs.iter().map(|a| Json::from_str(a)).collect()));
    }
    overlay.set("pair_overrides", po);
    let mut geom_ov: Vec<Json> = Vec::new();
    for ((member, attr), v) in &geom_override {
        let mut e = Json::obj();
        e.set("member", Json::from_str(member));
        e.set("attr", Json::from_str(attr));
        e.set("value_m", f(*v));
        geom_ov.push(e);
    }
    overlay.set("geom_overrides_applied", Json::arr(geom_ov));
    overlay.set("overlay_violations", Json::arr(overlay_bad.iter().map(|s| Json::from_str(s)).collect()));

    // ---- 输入出处 ----
    let mut inputs = Json::obj();
    let mut bf = Vec::new();
    for b in &bom_files {
        let mut e = Json::obj();
        e.set("path", Json::from_str(&b.path.to_string_lossy()));
        e.set("sha256", Json::from_str(&b.sha));
        e.set("entries", Json::from_i64(b.entries as i64));
        bf.push(e);
    }
    inputs.set("bom_files", Json::arr(bf));
    inputs.set("space", Json::from_str(&space_path.to_string_lossy()));
    inputs.set("space_sha256", Json::from_str(&space_sha));
    inputs.set("map", Json::from_str(&map_path.to_string_lossy()));
    inputs.set("map_sha256", Json::from_str(&map_sha));
    match (&variant_path, &variant_sha) {
        (Some(p), Some(sha)) => {
            inputs.set("variant", Json::from_str(&p.to_string_lossy()));
            inputs.set("variant_sha256", Json::from_str(sha));
        }
        _ => {
            inputs.set("variant", Json::Null);
        }
    }

    // ---- 报告体 ----
    let mut report = Json::obj();
    report.set("schema", Json::from_str(SCHEMA));
    report.set("app", Json::from_str(&app));
    let mut proj = Json::obj();
    proj.set("id", Json::from_str(PROJECTOR_ID));
    proj.set("version", Json::from_str(PROJECTOR_VERSION));
    report.set("projector", proj);
    let mut rs = Json::obj();
    rs.set("items", Json::arr(READ_SET.iter().map(|s| Json::from_str(s)).collect()));
    rs.set("_note", Json::from_str("纪律 2:声明读集;物理向参数(vars/functions/criteria/params 程序体)不在读集"));
    report.set("read_set", rs);
    report.set("inputs", inputs);
    report.set("variant_overlay", overlay);
    let mut rows_v = Json::obj();
    rows_v.set("rows", Json::arr(rows.clone()));
    rows_v.set("_count", Json::from_i64(rows.len() as i64));
    report.set("rows", rows_v);
    report.set("summary", summary);
    report.set("honest_bounds", Json::from_str("① 挂接是引用发现不是发明:目录 id 全词出现在 visual-map 条目文本才挂接,目录 id 与映射表 part_id 本身不要求相等;② 未挂接零件显式列出(linked=false),数量对账 = bom_entries == rows,合并不丢;③ 变体只覆盖读集内的量(geom 尺寸应用,其余在挂接成员留痕),不改行数与数量;④ 目录无 qty 字段的件按 1 记并标 qty_source=default_1,不发明数量;⑤ lab-thermal 无采购目录,--map-as-bom 以映射表 parts[] 为 BOM 真源,缺口 G-lab-bom-1 登记;⑥ geom 尺寸是空间成员包络盒(mm,dim=m),不是逐件 CAD 实测;⑦ M3 制造信息段(manufacturing)与几何关联段(attachments/geom/catalog_geometry_ref)分开标注不混;缺字段显式\"目录未给\"计数,不静默;⑧ 公差只有标称值:真制造要公差带/配合链,未建模(M3→M7 边界);⑨ 外购件 order_url/vendor_model 可下单程度以目录为准,\"目录未给\"即需采购侧补;⑩ CAD(STEP)只带颜色与元数据引用,工艺/公差在 BOM 侧(cad-bom 行 note 如实声明)。"));

    // ---- 退出判定 ----
    let ok = rows.len() == entries_total && overlay_bad.is_empty();
    report.set("status", Json::from_str(if ok { "PASS" } else { "FAIL" }));

    // provenance 最后放,canonical_hash 只盖报告体(不含 provenance 自身)
    let report_hash = canonical_hash(&report);
    let mut provenance = Json::obj();
    provenance.set(
        "simspace_provenance",
        Json::from_str("canonical-hash-v1(kernel-rs/src/canonical.rs 口径)"),
    );
    provenance.set("report_canonical_sha256", Json::from_str(&report_hash));
    provenance.set(
        "projector",
        Json::from_str(&format!("{PROJECTOR_ID}/{PROJECTOR_VERSION}")),
    );
    provenance.set(
        "note",
        Json::from_str("对 provenance 之外的整份报告体重算 simspace_kernel::canonical::canonical_hash 即可复核;重跑逐字节一致(幂等)"),
    );
    report.set("provenance", provenance);

    let rendered = json::to_string_pretty_sorted(&report);
    if check_only {
        println!(
            "--check-only:只算不写;status={} · 行 {}/{} · 未挂接 {} · 出处 {}",
            report.get("status").and_then(|s| s.as_str()).unwrap_or("?"),
            rows.len(),
            entries_total,
            unlinked_ids.len(),
            &report_hash[..12],
        );
    } else {
        fs::create_dir_all(&out_dir).map_err(|e| format!("{}:建不了目录:{e}", out_dir.display()))?;
        let json_path = out_dir.join("bom.json");
        fs::write(&json_path, rendered + "\n")
            .map_err(|e| format!("{}:写不了:{e}", json_path.display()))?;
        // CSV(同源同序;逗号/引号转义)
        let mut csv = String::from(
            "part_id,name,category,qty,qty_source,linked,map_part_id,member_id,role,geom_shape,size_x_mm,size_y_mm,size_z_mm,geom_variant_overridden,variant_overridden_attrs,source_file,source_sha256,make_or_buy,material,process,tolerance,surface_treatment,cost,cost_extended_cny,vendor_model,order_url,source_checked,source,catalog_geometry_ref\n",
        );
        let mfg = |row: &Json, k: &str| -> String {
            match row.get("manufacturing").and_then(|v| v.get(k)) {
                Some(Json::Str(s)) => s.clone(),
                Some(Json::Num(n)) => format!("{n}"),
                Some(Json::Int(i)) => format!("{i}"),
                _ => String::new(),
            }
        };
        for row in &rows {
            let s = |k: &str| row.get(k).and_then(|v| v.as_str()).unwrap_or("");
            let i = |k: &str| row.get(k).and_then(|v| v.as_i64()).unwrap_or(0);
            let geoms = row.get("geom").and_then(|v| v.as_arr()).cloned().unwrap_or_default();
            let tail = format!(
                ",{},{},{},{},{},{},{},{},{},{},{},{}\n",
                csv_cell(&mfg(row, "make_or_buy")),
                csv_cell(&mfg(row, "material")),
                csv_cell(&mfg(row, "process")),
                csv_cell(&mfg(row, "tolerance")),
                csv_cell(&mfg(row, "surface_treatment")),
                csv_cell(&mfg(row, "cost_text")),
                csv_cell(&mfg(row, "cost_extended_cny")),
                csv_cell(&mfg(row, "vendor_model")),
                csv_cell(&mfg(row, "order_url")),
                csv_cell(&mfg(row, "source_checked")),
                csv_cell(&mfg(row, "source")),
                csv_cell(&row
                    .get("catalog_geometry_ref")
                    .map(|v| json::to_string(v))
                    .unwrap_or_default()),
            );
            if geoms.is_empty() {
                csv.push_str(&format!(
                    "{},{},{},{},{},false,,,,,,,,,{},{},{}",
                    csv_cell(s("part_id")),
                    csv_cell(s("name")),
                    csv_cell(s("category")),
                    i("qty"),
                    csv_cell(s("qty_source")),
                    csv_cell(s("source_file")),
                    csv_cell(s("source_sha256")),
                    tail,
                ));
                continue;
            }
            // 一行多挂接 ⇒ 每个挂接成员一行 CSV(part_id 重复,不丢)
            for g in &geoms {
                let gs = |k: &str| g.get(k).and_then(|v| v.as_str()).unwrap_or("").to_string();
                let size = g
                    .get("size_mm")
                    .and_then(|v| v.as_arr())
                    .map(|a| {
                        [
                            a.first().and_then(|v| v.as_f64()).unwrap_or(0.0),
                            a.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0),
                            a.get(2).and_then(|v| v.as_f64()).unwrap_or(0.0),
                        ]
                    })
                    .unwrap_or([0.0; 3]);
                let atts = row
                    .get("attachments")
                    .and_then(|v| v.as_arr())
                    .cloned()
                    .unwrap_or_default();
                let map_part = atts
                    .iter()
                    .find(|a| {
                        a.get("member_id").and_then(|v| v.as_str()) == Some(gs("member_id").as_str())
                    })
                    .and_then(|a| a.get("map_part_id"))
                    .and_then(|v| v.as_str())
                    .unwrap_or("");
                let over = row
                    .get("variant_overridden_attrs")
                    .and_then(|v| v.as_arr())
                    .map(|list| {
                        list.iter()
                            .filter_map(|e| e.get("attr"))
                            .filter_map(|v| v.as_str())
                            .collect::<Vec<_>>()
                            .join("|")
                    })
                    .unwrap_or_default();
                csv.push_str(&format!(
                    "{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{}{}",
                    csv_cell(s("part_id")),
                    csv_cell(s("name")),
                    csv_cell(s("category")),
                    i("qty"),
                    csv_cell(s("qty_source")),
                    s("linked"),
                    csv_cell(map_part),
                    csv_cell(&gs("member_id")),
                    csv_cell(s("role")),
                    csv_cell(&gs("shape")),
                    format!("{:.3}", size[0]),
                    format!("{:.3}", size[1]),
                    format!("{:.3}", size[2]),
                    if g.get("geom_variant_overridden").and_then(|v| v.as_bool()).unwrap_or(false) { "true" } else { "false" },
                    csv_cell(&over),
                    csv_cell(s("source_file")),
                    csv_cell(s("source_sha256")),
                    tail,
                ));
            }
        }
        let csv_path = out_dir.join("bom.csv");
        fs::write(&csv_path, csv).map_err(|e| format!("{}:写不了:{e}", csv_path.display()))?;
        println!(
            "bom-projection:{} · app={} · 行 {}/{} · 挂接 {} · 未挂接 {} · 自制 {} 外购 {} 未声明 {} · source\"目录未给\" {} 行 · 几何关联命中 {}/{} · 变体覆盖 {} 条(geom 应用 {}) · 出处 {}",
            report.get("status").and_then(|s| s.as_str()).unwrap_or("?"),
            app,
            rows.len(),
            entries_total,
            linked_rows,
            unlinked_ids.len(),
            made_count,
            bought_count,
            undeclared_count,
            not_given_source,
            geometry_hits,
            entries_total,
            overrides.len(),
            geom_override.len(),
            &report_hash[..12],
        );
        println!("产物:{} · {}", json_path.display(), csv_path.display());
    }
    Ok(if ok { ExitCode::SUCCESS } else { ExitCode::FAILURE })
}

fn main() -> ExitCode {
    match run() {
        Ok(code) => code,
        Err(e) => {
            eprintln!("bom-projection:FAIL:{e}");
            ExitCode::FAILURE
        }
    }
}
