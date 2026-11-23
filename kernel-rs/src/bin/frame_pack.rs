//! `frame_pack` —— **帧 ⇒ 存储产物**(L0 runtime wire ⇒ L1 canonical store)。
//!
//! 依据:[`../../../conformance/store-format.md`](../../../conformance/store-format.md)(存储格式规范)·
//! [ADR-0047](../../../docs/adr/0047-storage-layers-and-binary-record-format.md)(三层存储结构)·
//! [ADR-0048](../../../docs/adr/0048-frame-length-and-variable-resolution.md)(帧长与变长帧的定位)。
//!
//! ★ **本二进制只做"产物形态"的搬运**:内核语义(判定 / 时间步 / 出处口径)**一个字都不改**。
//! ★ **零第三方依赖**(ADR-0040):只用 std + 本 crate 的 [`simspace_kernel::json`] 与 [`simspace_kernel::sha256`]。
//!
//! ## 做什么
//!
//! 1. 读一个**帧目录**(契约:`manifest.json` + `raw/frame_%05d.rgb` + `raw/frame_%05d.mask`);
//! 2. 写 **L0 runtime wire**(便宜写:变长记录 + 长度前缀 · 不压缩 · 顺序落盘);
//! 3. 从盘上**读回 L0** ⇒ 规整成 **L1 canonical store**
//!    (**分块自包含**:块头 + 记录表 + 帧表 + 帧体 + schema 描述符;**全局索引**:定长条目 + 键字节区);
//! 4. `--verify` 跑 **round-trip**:存储 ⇒ 规范形态 ⇒ 与输入**逐字段**(元数据)与**逐字节**(帧体)比对。
//! 5. `--restore` 把存储**还原成帧目录**(manifest + 帧体)⇒ 可与源目录逐字段 / 逐字节对照。
//!
//! ## 不做什么
//!
//! * **不压缩**(L2 的事;本二进制只到 L1);
//! * **不 shuffle / 不重排**;
//! * **不改内核 ABI**,不碰 `src/*.rs` 的任何内核模块;
//! * **不假定帧等长**:帧长**按 manifest 的字段算**(`width × height × channels × bytes_per_channel`),
//!   **混合分辨率是常态**(ADR-0048:分辨率是相机成员的属性,换相机合法);
//! * **不做 L2**:压缩与重排不在本轮范围。
//!
//! ## 输入目录形态
//!
//! ```text
//! <in>/
//!   manifest.json        # 帧清单(format="cprime-frames/1.0 或 1.1")
//!   raw/frame_%05d.rgb   # 帧体:行优先,每像素 channels 字节,W×H
//!   raw/frame_%05d.mask  # 掩码:每像素 u16(装配件序号;0=背景),W×H
//! ```
//!
//! ## 输出目录形态(L1 canonical store)
//!
//! ```text
//! <out>/
//!   header                      # 头:format_version / schema id / 版本 / schema 哈希 / **schema 描述符本体**
//!   index/global_index.bin      # 全局索引:定长条目 + 键字节区(按 key 排序 ⇒ 可二分)
//!   chunks/chunk_00000.ssck     # 块:块头 + 记录区(元数据) + 记录表 + 帧区 + 帧表 + 串堆 + schema
//!   l0/wire.bin                 # L0 runtime wire(中间形态,留档以便复核)
//! ```
//!
//! ## 关键字段(全部小端)
//!
//! * **L0 记录** = `u32 长度前缀 ‖ 负载`;负载 = `kind(u8) ‖ 体`。
//!   `kind=1` 帧记录(`subkind`:1=rgb · 2=mask)· `kind=2` 元数据记录(`subkind`:1=清单级 · 2=帧级)。
//! * **块头** = `magic("SSCH") · format_version · chunk_index · schema_hash · 记录区/记录表位置与长度 ·
//!   record_count · 帧区/帧表位置与长度 · frame_count · 串堆位置与长度 · schema 位置与长度 · chunk_hash`。
//! * **记录表条目(定长 24B)** = `offset(u64) · len(u32) · kind(u8) · 保留(3B) · step(i64)`。
//! * **帧表条目(定长 116B)** = `frame_index(u32) · step(i64) · timestamp(f64) · frame_offset(u64) ·
//!   frame_len(u64) · rgb_len(u64) · mask_len(u64) · width(u32) · height(u32) · channels(u32) ·
//!   bytes_per_channel(u32) · camera_id(串堆 off/len) · pixel_format(串堆 off/len) · frame_hash(32B)`。
//! * **全局索引条目(定长 40B)** = `chunk_index(u32) · kind(u8) · 保留(3B) · step(i64) ·
//!   offset(u64) · len(u64) · key_off(u32) · key_len(u32)`;键字节集中在键区。
//!
//! ## 定位路径(唯一)
//!
//! **读索引 ⇒ 按 key 拿到 `(chunk_index, offset, len)` ⇒ 跳到该块文件的 `offset` 取 `len` 字节。**
//! ⇒ 取一帧**不必扫全文件**;**帧长不是寻址的依据**(ADR-0048:定长只是段内快路径)。
//!
//! ## 白名单(可逆性)
//!
//! 规范形态的字段**默认全保留**;只有**显式列入白名单**的易变字段(墙钟类)可丢。
//! 白名单**随文件走**(写进 schema 描述符);`--drop-volatile <路径>` 可追加。
//! **白名单之外一律保留** ⇒ round-trip 发现差异 ⇒ 结构化错误(块号 / 记录 / 字段)。
//!
//! ## 用法
//!
//! ```text
//! frame_pack --in <帧目录> --out <存储目录> [--frames N] [--chunk-frames N] [--drop-volatile <路径>...]
//! frame_pack --verify <存储目录> [--in <帧目录>]
//! frame_pack --restore <存储目录> --out <帧目录>
//! frame_pack --verify-chunk <块文件>
//! frame_pack --get <存储目录> --key <键> [--get-out <文件>]
//! frame_pack --help
//! ```
//!
//! ## 退出码
//!
//! * `0` 成功;
//! * `1` 输入或产物有问题(**结构化错误**:块号 / 记录 / 字段,JSON 打到 stderr);
//! * `2` 用法错或文件读不到。

use std::collections::BTreeMap;
use std::fs;
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};

use simspace_kernel::json::{self, Json};
use simspace_kernel::jobj;
use simspace_kernel::sha256::sha256;

// ---------------------------------------------------------------------------
// 常量
// ---------------------------------------------------------------------------

const L0_MAGIC: &[u8; 4] = b"SSRW";
const L0_FORMAT_VERSION: u16 = 1;
const HEADER_MAGIC: &[u8; 4] = b"SSST";
const HEADER_FORMAT_VERSION: u16 = 1;
const CHUNK_MAGIC: &[u8; 4] = b"SSCH";
const CHUNK_FORMAT_VERSION: u16 = 1;
const INDEX_MAGIC: &[u8; 4] = b"SSIX";
const INDEX_FORMAT_VERSION: u16 = 1;

// ── L2(训练分片)的常量 ──
/// L2 分片头。
const SHARD_HEADER_MAGIC: &[u8; 4] = b"SSSH";
/// L2 分片块(一个块 = 一个 L1 块压缩后的载荷)。
const SHARD_CHUNK_MAGIC: &[u8; 4] = b"SSK2";
/// L2 索引(L1 索引的投影:键不变,块号改成 L2 里的位置)。
const SHARD_INDEX_MAGIC: &[u8; 4] = b"SSI2";
const SHARD_FORMAT_VERSION: u16 = 1;
const SHARD_CHUNK_FORMAT_VERSION: u16 = 1;
/// 块头长度(字节):magic(4) · version(2) · codec(2) · 位置(8) · 种子(8) · 长度(16) · 两个哈希(64)。
const SHARD_CHUNK_HEADER_LEN: usize = 104;
/// 分片头长度(字节)。
const SHARD_HEADER_LEN: usize = 136;
/// codec id:0 = 不压缩(stored)· 1 = RLE。
const CODEC_NONE: u8 = 0;
const CODEC_RLE: u8 = 1;
const CODEC_VERSION: u8 = 1;

const SCHEMA_ID: &str = "simspace.store/frames/1.0";
const SCHEMA_VERSION: &str = "1.0";

/// 块头长度(定长)。
const CHUNK_HEADER_LEN: usize = 178;
/// 记录表条目长度(定长)。
const RECORD_ENTRY_LEN: usize = 24;
/// 帧表条目长度(定长)。
const FRAME_ENTRY_LEN: usize = 116;
/// 全局索引条目长度(定长)。
const INDEX_ENTRY_LEN: usize = 40;

/// L0 记录种类。
const KIND_FRAME: u8 = 1;
const KIND_META: u8 = 2;

/// 默认每块帧数(块太大 ⇒ 并行粒度粗;块太小 ⇒ 索引占比高;先取中间值,下一轮按实测调)。
const DEFAULT_CHUNK_FRAMES: usize = 16;

/// 内置白名单:**墙钟类**易变字段(路径相对清单根)。
/// 与 `conformance/envelope.md` §6 的易变量同一口径。
const BUILTIN_VOLATILE: &[&str] = &[
    "provenance.wall_seconds",
    "provenance.wall_clock",
    "provenance.parallelism_cost.wall_seconds",
    "provenance.parallelism_cost.wall_clock",
];

// ---------------------------------------------------------------------------
// 错误(结构化)
// ---------------------------------------------------------------------------

/// 结构化错误:块号 / 记录 / 字段 三层定位。
struct StoreError {
    category: &'static str,
    code: &'static str,
    location: String,
    reason: String,
    detail: Vec<(String, Json)>,
    suggestion: String,
}

impl StoreError {
    fn new(code: &'static str, location: &str, reason: &str, suggestion: &str) -> StoreError {
        StoreError {
            category: "store",
            code,
            location: location.to_string(),
            reason: reason.to_string(),
            detail: Vec::new(),
            suggestion: suggestion.to_string(),
        }
    }

    fn with(mut self, key: &str, value: Json) -> StoreError {
        self.detail.push((key.to_string(), value));
        self
    }

    fn to_json(&self) -> Json {
        let mut obj = Json::obj();
        obj.set("category", Json::from_str(self.category));
        obj.set("code", Json::from_str(self.code));
        obj.set("location", Json::from_str(&self.location));
        obj.set("reason", Json::from_str(&self.reason));
        let mut detail = Json::obj();
        for (key, value) in &self.detail {
            detail.set(key, value.clone());
        }
        obj.set("detail", detail);
        obj.set("suggestion", Json::from_str(&self.suggestion));
        obj
    }

    fn print(&self) {
        eprintln!("{}", json::to_string_pretty(&self.to_json()));
    }
}

type R<T> = Result<T, StoreError>;

fn usage_error(message: &str) -> ! {
    eprintln!("用法错:{message}");
    eprintln!("{}", USAGE);
    std::process::exit(2);
}

fn usage_text() -> &'static str {
    USAGE
}

const USAGE: &str = "\
用法:
  frame_pack --in <帧目录> --out <存储目录> [--frames N] [--chunk-frames N] [--drop-volatile <路径>...]
    注:--frames 取清单里的前 N 帧(子集)⇒ 存储里只有这 N 帧;要与 --verify --in 对照时请用同样的子集。
  frame_pack --verify <存储目录> [--in <帧目录>]
  frame_pack --restore <存储目录> --out <帧目录>
  frame_pack --verify-chunk <块文件>
  frame_pack --get <存储目录> --key <键> [--get-out <文件>]
  frame_pack --shard <L1 存储目录> --out <L2 分片目录> [--seed N] [--codec none|rle]
               [--shuffle|--no-shuffle] [--shard-by whole|frames] [--shard-frames N]
  frame_pack --verify-shard <L2 分片目录> [--in <L1 存储目录>]
  frame_pack --get-shard <L2 分片目录> --key <键> --out <文件>
  frame_pack --samples <L1 存储目录 或 L2 分片目录> --out <清单文件>
  frame_pack --help

做什么:
  帧目录 ⇒ L0 runtime wire(变长记录 + 长度前缀 · 不压缩)⇒ L1 canonical store
  (分块自包含 + 全局索引 + schema 随文件走 · 帧/元数据分层)
  ⇒ L2 训练分片(压缩 + 重排 + 索引):--shard。

--shard 口径:
  L1 存储 ⇒ L2 分片:每个 L1 块**压缩**成一个 L2 块(自带头:原文长度 + 载荷长度 + 两个 SHA-256)
  ⇒ **可逆**(解压回来与原 L1 块逐字节相等)· **逐块独立解压** · **可校验** · **登记 codec**。
  重排:按 sha256(种子 ‖ 块号) 升序排块 ⇒ **同种子 ⇒ 同序**;换种子 ⇒ 换序。
  索引:是 L1 索引的投影(键不变,块号换成 L2 里的位置)。
  分片目录里带 l1/header 与 l1/index/global_index.bin 的**原样副本** ⇒ 分片自包含、可还原回 L1。

--shard-by 口径:
  whole(默认):一个分片装全部块(与上一轮同 ⇒ 兼容);
  frames:每分片最多 --shard-frames N 帧(按块边界切;单块自身超过 N 帧时它独占一个分片)。
  **没有按回合切这一档** —— 本框架当前没有回合这个概念(那是应用侧的事),不造这个词。
  多个分片放在 <out>/shard_%05d/ 下;**每个分片自包含** ⇒ 单独拿走一个分片仍可按 key 取样本。

--samples 口径:
  样本清单(JSON Lines,一行一个样本;键序固定 · 按 key 排序 · 没有墙钟 ⇒ 两次导出**逐字节相同**)。
  每条带:key(取样用)· step · timestamp · width · height · channels · bytes_per_channel
  · pixel_format · camera_id · **pixel_scale_m**(该观测下 1 像素代表多少米,SP-54b · SP-57)
  · location(在哪个块 / 哪个分片 / 偏移与长度 ⇒ 训练侧能直接 seek)。
  L1 与 L2 都能导;L2 的 location 指向**分片内**(并附 l1_chunk)。

--get-shard 口径:
  <L2 分片目录> --key <键> --out <文件> ⇒ 定位键 ⇒ 只解压**那一个块** ⇒ 写出该样本的帧体;
  输出里报:读了 1 个块 · 跳过本分片其余 N 个块。

不做什么:
  不改内核 ABI · 不假定帧等长(混合分辨率是常态)· 不做有损压缩(白名单之外的字段一律保留)。

--restore 口径:
  存储 ⇒ 帧目录:manifest.json(逐字段与源相等)+ raw/frame_%05d.rgb / .mask
  (文件名取自帧条目的 rgb_file / mask_file,与源一致;帧长按帧表字段算,混合分辨率照样还原)
  白名单:默认**一个字段都没删** ⇒ 还原与源逐字段相等;
  打包时用 --drop-volatile 显式删过的路径,还原里**没有**(比对时按白名单容忍)。

输入目录:
  <in>/manifest.json + <in>/raw/frame_%05d.rgb + <in>/raw/frame_%05d.mask
  (帧长按 width × height × channels × bytes_per_channel 算;混合分辨率合法)

输出目录:
  <out>/header                    头:schema id / 版本 / schema 哈希 / **schema 描述符本体**
  <out>/index/global_index.bin    全局索引:定长条目 + 键字节区(按 key 排序 ⇒ 可二分)
  <out>/chunks/chunk_%05d.ssck    块:块头 + 记录区(元数据,先落) + 记录表 + 帧区 + 帧表 + 串堆 + schema
  <out>/l0/wire.bin               L0 runtime wire(中间形态,留档)

退出码:
  0 成功 · 1 输入或产物有问题(结构化错误打到 stderr)· 2 用法错或文件读不到";

/// 读文件失败 ⇒ 退出码 2(用法/环境层,不是产物问题)。
fn read_file_or_exit(path: &Path) -> Vec<u8> {
    match fs::read(path) {
        Ok(bytes) => bytes,
        Err(err) => {
            eprintln!("读不到文件:{}({err})", path.display());
            std::process::exit(2);
        }
    }
}

// ---------------------------------------------------------------------------
// 字节读写小工具
// ---------------------------------------------------------------------------

fn put_u8(out: &mut Vec<u8>, value: u8) {
    out.push(value);
}

fn put_u16(out: &mut Vec<u8>, value: u16) {
    out.extend_from_slice(&value.to_le_bytes());
}

fn put_u32(out: &mut Vec<u8>, value: u32) {
    out.extend_from_slice(&value.to_le_bytes());
}

fn put_u64(out: &mut Vec<u8>, value: u64) {
    out.extend_from_slice(&value.to_le_bytes());
}

fn put_i64(out: &mut Vec<u8>, value: i64) {
    out.extend_from_slice(&value.to_le_bytes());
}

fn put_f64(out: &mut Vec<u8>, value: f64) {
    out.extend_from_slice(&value.to_bits().to_le_bytes());
}

fn put_bytes(out: &mut Vec<u8>, bytes: &[u8]) {
    out.extend_from_slice(bytes);
}

fn put_str(out: &mut Vec<u8>, text: &str) {
    put_u32(out, text.len() as u32);
    put_bytes(out, text.as_bytes());
}

/// 从字节切片取定长字段(越界 ⇒ 结构化错误)。
fn take<'a>(bytes: &'a [u8], offset: usize, len: usize, what: &str) -> R<&'a [u8]> {
    if offset + len > bytes.len() {
        return Err(StoreError::new(
            "TRUNCATED",
            what,
            "字节不够:要读的字段越界",
            "文件被截断或格式不符;重跑打包",
        ));
    }
    Ok(&bytes[offset..offset + len])
}

fn get_u32(bytes: &[u8], offset: usize) -> u32 {
    u32::from_le_bytes([bytes[offset], bytes[offset + 1], bytes[offset + 2], bytes[offset + 3]])
}

fn get_u64(bytes: &[u8], offset: usize) -> u64 {
    let mut buf = [0u8; 8];
    buf.copy_from_slice(&bytes[offset..offset + 8]);
    u64::from_le_bytes(buf)
}

fn get_i64(bytes: &[u8], offset: usize) -> i64 {
    get_u64(bytes, offset) as i64
}

fn get_f64(bytes: &[u8], offset: usize) -> f64 {
    f64::from_bits(get_u64(bytes, offset))
}

fn get_u8(bytes: &[u8], offset: usize) -> u8 {
    bytes[offset]
}

/// 读一段固定长度的字节串(u32 长度前缀)。
fn get_str(bytes: &[u8], offset: usize) -> (String, usize) {
    let len = get_u32(bytes, offset) as usize;
    let start = offset + 4;
    let text = String::from_utf8_lossy(&bytes[start..start + len]).to_string();
    (text, start + len)
}

// ---------------------------------------------------------------------------
// JSON 工具:确定性文本 + 深比较
// ---------------------------------------------------------------------------

/// **确定性** JSON 文本(键按码点升序)⇒ 同一内容永远写出同一段字节。
fn canonical_json(value: &Json) -> String {
    json::to_string_pretty_sorted(&json::normalize(value))
}

/// 规范化清单:丢掉"frames"数组(帧单独按帧级元数据落)。
fn manifest_without_frames(manifest: &Json) -> Json {
    let mut out = Json::obj();
    if let Some(items) = manifest.as_obj() {
        for (key, value) in items {
            if key == "frames" {
                continue;
            }
            out.set(key, value.clone());
        }
    }
    out
}

/// 去掉一个点分路径上的字段(只支持对象键路径;白名单里的易变字段用)。
fn drop_json_path(value: &mut Json, path: &str) -> bool {
    let parts: Vec<&str> = path.split('.').collect();
    fn drop_in(value: &mut Json, parts: &[&str]) -> bool {
        if parts.is_empty() {
            return false;
        }
        if let Some(items) = value.as_obj_mut() {
            if parts.len() == 1 {
                let before = items.len();
                items.retain(|(key, _)| key != parts[0]);
                return items.len() != before;
            }
            for (key, item) in items.iter_mut() {
                if key == parts[0] {
                    return drop_in(item, &parts[1..]);
                }
            }
        }
        false
    }
    drop_in(value, &parts)
}

/// 逐字段比较;**白名单路径跳过**。
fn json_equal(
    left: &Json,
    right: &Json,
    path: &str,
    allowlist: &[String],
    mismatch: &mut Option<(String, String, String)>,
) -> bool {
    if mismatch.is_some() {
        return false;
    }
    if allowlist.iter().any(|item| item == path) {
        return true;
    }
    match (left, right) {
        (Json::Null, Json::Null) => true,
        (Json::Bool(a), Json::Bool(b)) => a == b,
        (Json::Str(a), Json::Str(b)) => a == b,
        (Json::Int(a), Json::Int(b)) => a == b,
        (Json::Num(a), Json::Num(b)) => a == b,
        // 数值跨形态(Int / Num)按**数值**比(逐位相同才相等)。
        (a, b) if a.as_f64().is_some() && b.as_f64().is_some() => {
            let (x, y) = (a.as_f64().unwrap(), b.as_f64().unwrap());
            if x.to_bits() == y.to_bits() {
                true
            } else {
                *mismatch = Some((
                    path.to_string(),
                    format!("{x:?}"),
                    format!("{y:?}"),
                ));
                false
            }
        }
        (Json::Arr(a), Json::Arr(b)) => {
            if a.len() != b.len() {
                *mismatch = Some((
                    path.to_string(),
                    format!("数组长 {}", a.len()),
                    format!("数组长 {}", b.len()),
                ));
                return false;
            }
            for (index, (x, y)) in a.iter().zip(b.iter()).enumerate() {
                if !json_equal(
                    x,
                    y,
                    &format!("{path}[{index}]"),
                    allowlist,
                    mismatch,
                ) {
                    return false;
                }
            }
            true
        }
        (Json::Obj(a), Json::Obj(b)) => {
            let a_map: BTreeMap<&str, &Json> = a.iter().map(|(k, v)| (k.as_str(), v)).collect();
            let b_map: BTreeMap<&str, &Json> = b.iter().map(|(k, v)| (k.as_str(), v)).collect();
            // 白名单里的路径:**可有可无、可同可异** ⇒ 键缺失也不算差异。
            let allowed = |child: &str| allowlist.iter().any(|item| item == child);
            for (key, value) in &a_map {
                let child = format!("{path}.{key}");
                if allowed(&child) {
                    continue;
                }
                match b_map.get(key) {
                    None => {
                        *mismatch = Some((child, "有".to_string(), "无".to_string()));
                        return false;
                    }
                    Some(other) => {
                        if !json_equal(value, other, &child, allowlist, mismatch) {
                            return false;
                        }
                    }
                }
            }
            for key in b_map.keys() {
                let child = format!("{path}.{key}");
                if allowed(&child) {
                    continue;
                }
                if !a_map.contains_key(key) {
                    *mismatch = Some((child, "无".to_string(), "有".to_string()));
                    return false;
                }
            }
            true
        }
        _ => {
            *mismatch = Some((
                path.to_string(),
                json::to_string(left),
                json::to_string(right),
            ));
            false
        }
    }
}

// ---------------------------------------------------------------------------
// 清单模型
// ---------------------------------------------------------------------------

#[derive(Clone)]
struct FrameEntry {
    /// 帧在清单里的序号(0 起)。
    index: u32,
    /// 帧条目原文(规范化 JSON)—— 元数据层的**逐字段**比对照物。
    entry: Json,
    frame_id: String,
    step: i64,
    timestamp: f64,
    camera_id: String,
    width: u32,
    height: u32,
    channels: u32,
    bytes_per_channel: u32,
    pixel_format: String,
    rgb_len: u64,
    mask_len: u64,
}

fn json_str(value: &Json, key: &str) -> Option<String> {
    value.get(key).and_then(|item| item.as_str()).map(|s| s.to_string())
}

fn json_u32(value: &Json, key: &str) -> Option<u32> {
    value
        .get(key)
        .and_then(|item| item.as_i64())
        .map(|number| number as u32)
}

fn json_f64(value: &Json, key: &str) -> Option<f64> {
    value.get(key).and_then(|item| item.as_f64())
}

fn json_i64(value: &Json, key: &str) -> Option<i64> {
    value.get(key).and_then(|item| item.as_i64())
}

/// 掩码字节长度:每像素 u16。
fn mask_bytes(width: u32, height: u32) -> u64 {
    width as u64 * height as u64 * 2
}

/// 帧体字节长度:**按 manifest 的字段算**(不假定帧等长)。
fn rgb_bytes(width: u32, height: u32, channels: u32, bytes_per_channel: u32) -> u64 {
    width as u64 * height as u64 * channels as u64 * bytes_per_channel as u64
}

/// 解析清单 ⇒ 帧条目列表。
fn parse_manifest(manifest: &Json, limit: Option<usize>) -> R<Vec<FrameEntry>> {
    let frames = manifest
        .get("frames")
        .and_then(|item| item.as_arr())
        .ok_or_else(|| {
            StoreError::new(
                "MANIFEST_NO_FRAMES",
                "manifest.json",
                "清单里没有 frames 数组",
                "输入必须是帧清单(契约见 conformance/store-format.md 与提示词)",
            )
        })?;
    let mut out = Vec::new();
    for (index, entry) in frames.iter().enumerate() {
        if let Some(limit) = limit {
            if index >= limit {
                break;
            }
        }
        let width = json_u32(entry, "width").ok_or_else(|| missing("width"))?;
        let height = json_u32(entry, "height").ok_or_else(|| missing("height"))?;
        let channels = json_u32(entry, "channels").ok_or_else(|| missing("channels"))?;
        let bytes_per_channel =
            json_u32(entry, "bytes_per_channel").ok_or_else(|| missing("bytes_per_channel"))?;
        if width == 0 || height == 0 || channels == 0 || bytes_per_channel == 0 {
            return Err(StoreError::new(
                "MANIFEST_BAD_FRAME",
                &format!("manifest.json#frames[{index}]"),
                "帧的尺寸字段为 0",
                "帧长按 width × height × channels × bytes_per_channel 算,不许有 0",
            ));
        }
        let mask_format = json_str(entry, "mask_format").unwrap_or_else(|| "u16".to_string());
        // ★ `u16_part_index` 是**帧生产端契约里的正式名**(每像素 u16 = 装配件序号,0 = 背景);
        //   另三个别名是宽松写法,保留兼容。契约见 prompts/design/observation-frame-packaging.md。
        if !matches!(mask_format.as_str(), "u16_part_index" | "u16" | "u16le" | "u16_le") {
            return Err(StoreError::new(
                "MANIFEST_BAD_MASK_FORMAT",
                &format!("manifest.json#frames[{index}].mask_format"),
                &format!("掩码格式不认识:{mask_format}"),
                "本实现只支持 u16 掩码(每像素 2 字节,小端)",
            ));
        }
        out.push(FrameEntry {
            index: index as u32,
            entry: entry.clone(),
            frame_id: json_str(entry, "frame_id").unwrap_or_default(),
            step: json_i64(entry, "step").unwrap_or(index as i64),
            timestamp: json_f64(entry, "timestamp").unwrap_or(0.0),
            camera_id: json_str(entry, "camera_id").unwrap_or_default(),
            width,
            height,
            channels,
            bytes_per_channel,
            pixel_format: json_str(entry, "pixel_format").unwrap_or_default(),
            rgb_len: rgb_bytes(width, height, channels, bytes_per_channel),
            mask_len: mask_bytes(width, height),
        });
    }
    Ok(out)
}

fn missing(key: &str) -> StoreError {
    StoreError::new(
        "MANIFEST_MISSING_FIELD",
        &format!("manifest.json#{key}"),
        &format!("清单缺字段:{key}"),
        "帧的定位字段(w/h/channels/bytes_per_channel)缺一不可",
    )
}

/// 解析清单里引用的帧体文件路径(相对帧目录;先试 `raw/`,再试根)。
fn resolve_frame_file(input_dir: &Path, name: &str, index: u32, ext: &str) -> PathBuf {
    // 清单给了名字就用它;没给 ⇒ 按契约的常规名 `frame_%05d.<ext>` 兜底。
    let candidates: Vec<String> = if name.is_empty() {
        vec![format!("frame_{index:05}.{ext}")]
    } else {
        vec![name.to_string()]
    };
    for candidate in candidates {
        let direct = PathBuf::from(&candidate);
        if direct.is_absolute() {
            return direct;
        }
        let in_raw = input_dir.join("raw").join(&candidate);
        if in_raw.exists() {
            return in_raw;
        }
        let in_root = input_dir.join(&candidate);
        if in_root.exists() {
            return in_root;
        }
        return in_raw;
    }
    input_dir.join("raw")
}

// ---------------------------------------------------------------------------
// schema 描述符(随文件走)
// ---------------------------------------------------------------------------

/// 构造 schema 描述符(JSON)。**逐字节确定** ⇒ 同样输入 ⇒ 同样 schema 哈希。
fn build_schema(volatile: &[String], dropped: &[String], chunk_frames: usize) -> Json {
    let mut root = Json::obj();
    root.set("schema_id", Json::from_str(SCHEMA_ID));
    root.set("schema_version", Json::from_str(SCHEMA_VERSION));

    let mut format = Json::obj();
    format.set("l0_magic", Json::from_str("SSRW"));
    format.set("l1_chunk_magic", Json::from_str("SSCH"));
    format.set("l1_header_magic", Json::from_str("SSST"));
    format.set("index_magic", Json::from_str("SSIX"));
    format.set("byte_order", Json::from_str("little"));
    format.set("record_prefix", Json::from_str("u32 长度前缀(不含前缀自身)"));
    format.set("record_table_entry_len", Json::from_i64(RECORD_ENTRY_LEN as i64));
    format.set("frame_table_entry_len", Json::from_i64(FRAME_ENTRY_LEN as i64));
    format.set("index_entry_len", Json::from_i64(INDEX_ENTRY_LEN as i64));
    root.set("format", format);

    let mut kinds = Json::obj();
    kinds.set("1", Json::from_str("frame(可再生:rgb=1 · mask=2)"));
    kinds.set("2", Json::from_str("metadata(不可再生:清单级=1 · 帧级=2)"));
    root.set("record_kinds", kinds);

    let mut segments = Json::obj();
    segments.set("frames", Json::from_str("帧体区(可再生)"));
    segments.set("meta", Json::from_str("元数据区(不可再生)· 物理上先落盘"));
    root.set("segments", segments);

    // 帧表字段(定长条目里有什么)。
    let frame_fields = [
        ("frame_index", "u32"),
        ("step", "i64"),
        ("timestamp", "f64(秒)"),
        ("frame_offset", "u64(块文件内绝对偏移)"),
        ("frame_len", "u64"),
        ("rgb_len", "u64"),
        ("mask_len", "u64"),
        ("width", "u32(像素)"),
        ("height", "u32(像素)"),
        ("channels", "u32"),
        ("bytes_per_channel", "u32"),
        ("camera_id", "字符串(串堆 off/len)"),
        ("pixel_format", "字符串(串堆 off/len)"),
        ("frame_hash", "32B(SHA-256 · rgb 字节)"),
    ];
    let mut frame_list: Vec<Json> = Vec::new();
    for (name, kind) in frame_fields {
        let mut field = Json::obj();
        field.set("name", Json::from_str(name));
        field.set("type", Json::from_str(kind));
        field.set("keep", Json::Bool(true));
        frame_list.push(field);
    }
    let frame_list = Json::arr(frame_list);
    root.set("frame_table_fields", frame_list);

    // 元数据字段(记录负载 = 规范化 JSON;字段名落盘 —— 见实现说明)。
    let meta_fields = [
        ("manifest", "json(清单去掉 frames)"),
        ("frame_entry", "json(帧条目原文)"),
    ];
    let mut meta_list: Vec<Json> = Vec::new();
    for (name, kind) in meta_fields {
        let mut field = Json::obj();
        field.set("name", Json::from_str(name));
        field.set("type", Json::from_str(kind));
        field.set("keep", Json::Bool(true));
        meta_list.push(field);
    }
    let meta_list = Json::arr(meta_list);
    root.set("metadata_fields", meta_list);

    let mut volatile_list: Vec<Json> = Vec::new();
    for path in volatile {
        volatile_list.push(Json::from_str(path));
    }
    let volatile_list = Json::arr(volatile_list);
    root.set("volatile_allowlist", volatile_list);

    let mut dropped_list: Vec<Json> = Vec::new();
    for path in dropped {
        dropped_list.push(Json::from_str(path));
    }
    root.set("dropped_paths", Json::arr(dropped_list));

    let mut policy = Json::obj();
    policy.set("default_keep", Json::Bool(true));
    policy.set(
        "note",
        Json::from_str("默认全保留;只有 volatile_allowlist 里的路径可丢;白名单随文件走"),
    );
    policy.set("chunk_frames_default", Json::from_i64(chunk_frames as i64));
    root.set("policy", policy);

    root
}

fn schema_bytes(schema: &Json) -> Vec<u8> {
    canonical_json(schema).into_bytes()
}

// ---------------------------------------------------------------------------
// L0 · runtime wire
// ---------------------------------------------------------------------------

/// L0 写:变长记录 + 长度前缀 · 不压缩 · 顺序落盘。
/// **不可再生的元数据先写**,帧记录后写。
fn write_l0(path: &Path, schema_hash: &[u8; 32], manifest: &Json, frames: &[FrameEntry], input_dir: &Path) -> R<()> {
    let mut out: Vec<u8> = Vec::new();
    put_bytes(&mut out, L0_MAGIC);
    put_u16(&mut out, L0_FORMAT_VERSION);
    put_u8(&mut out, 2); // 记录种类数(frame / meta)
    put_u8(&mut out, 0); // 保留
    put_bytes(&mut out, &schema_hash[..]);
    put_str(&mut out, SCHEMA_ID);
    put_str(&mut out, SCHEMA_VERSION);

    // ---- 元数据(不可再生)先落 ----
    let store_meta = manifest_without_frames(manifest);
    let mut payload: Vec<u8> = Vec::new();
    put_u8(&mut payload, KIND_META);
    put_u8(&mut payload, 1); // subkind:清单级
    let body = canonical_json(&store_meta).into_bytes();
    put_u32(&mut payload, body.len() as u32);
    put_bytes(&mut payload, &body);
    put_u32(&mut out, payload.len() as u32);
    put_bytes(&mut out, &payload);

    for frame in frames {
        let mut payload: Vec<u8> = Vec::new();
        put_u8(&mut payload, KIND_META);
        put_u8(&mut payload, 2); // subkind:帧级
        let body = canonical_json(&frame.entry).into_bytes();
        put_u32(&mut payload, body.len() as u32);
        put_bytes(&mut payload, &body);
        put_u32(&mut out, payload.len() as u32);
        put_bytes(&mut out, &payload);
    }

    // ---- 帧记录(可再生)后落 ----
    for frame in frames {
        let rgb_name = json_str(&frame.entry, "rgb_file").unwrap_or_default();
        let mask_name = json_str(&frame.entry, "mask_file").unwrap_or_default();
        let rgb = read_frame_part(
            &resolve_frame_file(input_dir, &rgb_name, frame.index, "rgb"),
            frame.rgb_len,
            frame.index,
            "rgb",
        )?;
        let mask = read_frame_part(
            &resolve_frame_file(input_dir, &mask_name, frame.index, "mask"),
            frame.mask_len,
            frame.index,
            "mask",
        )?;
        for (subkind, bytes) in [(1u8, rgb), (2u8, mask)] {
            let mut payload: Vec<u8> = Vec::new();
            put_u8(&mut payload, KIND_FRAME);
            put_u8(&mut payload, subkind);
            put_u32(&mut payload, frame.index);
            put_bytes(&mut payload, &bytes);
            put_u32(&mut out, payload.len() as u32);
            put_bytes(&mut out, &payload);
        }
    }

    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|err| io_error(path, &err))?;
    }
    fs::write(path, &out).map_err(|err| io_error(path, &err))?;
    Ok(())
}

fn read_frame_part(path: &Path, expect_len: u64, index: u32, what: &str) -> R<Vec<u8>> {
    let bytes = fs::read(path).map_err(|err| {
        StoreError::new(
            "FRAME_FILE_MISSING",
            &format!("frame[{index}].{what}"),
            &format!("读不到帧文件:{}({err})", path.display()),
            "帧文件路径按清单的 rgb_file / mask_file 解析(先试 raw/,再试根目录)",
        )
    })?;
    if bytes.len() as u64 != expect_len {
        return Err(StoreError::new(
            "FRAME_LENGTH_MISMATCH",
            &format!("frame[{index}].{what}"),
            &format!(
                "帧文件长度与清单算出的不符:文件 {} 字节,清单算出 {} 字节",
                bytes.len(),
                expect_len
            ),
            "帧长按 width × height × channels × bytes_per_channel 算;不许用文件长度反推",
        ));
    }
    Ok(bytes)
}

fn io_error(path: &Path, err: &std::io::Error) -> StoreError {
    StoreError::new(
        "IO_ERROR",
        &path.display().to_string(),
        &format!("写文件失败:{err}"),
        "检查输出目录是否可写",
    )
}

/// L0 读回:解析记录流(帧记录带自身长度 ⇒ 变长帧也能定位)。
struct L0Record {
    kind: u8,
    subkind: u8,
    frame_index: u32,
    body: Vec<u8>,
}

fn read_l0(path: &Path) -> R<(Vec<L0Record>, Vec<u8>)> {
    let bytes = read_file_or_exit(path);
    if bytes.len() < 48 {
        return Err(StoreError::new(
            "L0_TRUNCATED",
            &path.display().to_string(),
            "L0 文件太短",
            "重跑打包",
        ));
    }
    if &bytes[0..4] != L0_MAGIC {
        return Err(StoreError::new(
            "L0_BAD_MAGIC",
            &path.display().to_string(),
            "L0 magic 不对",
            "这不是本工具写的 L0 文件",
        ));
    }
    let mut cursor = 4 + 2 + 1 + 1 + 32;
    let (schema_id, next) = get_str(&bytes, cursor);
    let (schema_version, next) = get_str(&bytes, next);
    let mut header = Vec::new();
    header.extend_from_slice(&bytes[0..4]);
    header.extend_from_slice(&bytes[4..8]);
    header.extend_from_slice(&bytes[40..72]); // schema_hash
    let mut tail = Vec::new();
    put_str(&mut tail, &schema_id);
    put_str(&mut tail, &schema_version);
    header.extend_from_slice(&tail);
    cursor = next;

    let mut records = Vec::new();
    while cursor < bytes.len() {
        if cursor + 4 > bytes.len() {
            return Err(StoreError::new(
                "L0_TRUNCATED",
                &path.display().to_string(),
                "L0 记录长度前缀越界",
                "重跑打包",
            ));
        }
        let len = get_u32(&bytes, cursor) as usize;
        cursor += 4;
        if cursor + len > bytes.len() {
            return Err(StoreError::new(
                "L0_TRUNCATED",
                &path.display().to_string(),
                "L0 记录体越界",
                "重跑打包",
            ));
        }
        let payload = &bytes[cursor..cursor + len];
        cursor += len;
        if payload.len() < 2 {
            return Err(StoreError::new(
                "L0_BAD_RECORD",
                &path.display().to_string(),
                "L0 记录太短",
                "重跑打包",
            ));
        }
        let kind = get_u8(payload, 0);
        let subkind = get_u8(payload, 1);
        let (frame_index, body) = if kind == KIND_FRAME {
            if payload.len() < 6 {
                return Err(StoreError::new(
                    "L0_BAD_RECORD",
                    &path.display().to_string(),
                    "帧记录太短",
                    "重跑打包",
                ));
            }
            (get_u32(payload, 2), payload[6..].to_vec())
        } else {
            if payload.len() < 6 {
                return Err(StoreError::new(
                    "L0_BAD_RECORD",
                    &path.display().to_string(),
                    "元数据记录太短",
                    "重跑打包",
                ));
            }
            let json_len = get_u32(payload, 2) as usize;
            if 6 + json_len > payload.len() {
                return Err(StoreError::new(
                    "L0_BAD_RECORD",
                    &path.display().to_string(),
                    "元数据记录长度不符",
                    "重跑打包",
                ));
            }
            (0, payload[6..6 + json_len].to_vec())
        };
        records.push(L0Record {
            kind,
            subkind,
            frame_index,
            body,
        });
    }
    Ok((records, header))
}

// ---------------------------------------------------------------------------
// L1 · 块
// ---------------------------------------------------------------------------

struct ChunkPlan {
    /// 块里的帧序号(全局帧序号)。
    frame_indices: Vec<u32>,
    /// 块里的元数据记录:(subkind, JSON 文本)。
    meta_records: Vec<(u8, String)>,
    /// 块里的帧体:(全局帧序号, subkind(1=rgb,2=mask), 字节)。
    frame_parts: Vec<(u32, u8, Vec<u8>)>,
}

/// 写一个块文件(自包含:块头 + 记录区 + 记录表 + 帧区 + 帧表 + 串堆 + schema)。
fn write_chunk(
    path: &Path,
    chunk_index: u32,
    schema_hash: &[u8; 32],
    schema_bytes: &[u8],
    plan: &ChunkPlan,
    frames_by_index: &BTreeMap<u32, FrameEntry>,
) -> R<Vec<(u8, u64, u64, i64)>> {
    // 记录区(元数据):**不可再生 ⇒ 物理上先落**。
    let mut body: Vec<u8> = Vec::new();
    let mut record_entries: Vec<(u64, u32, u8, i64)> = Vec::new();
    for (subkind, text) in &plan.meta_records {
        let offset = (CHUNK_HEADER_LEN + body.len()) as u64;
        let bytes = text.as_bytes();
        let mut payload: Vec<u8> = Vec::new();
        put_u8(&mut payload, KIND_META);
        put_u8(&mut payload, *subkind);
        put_u32(&mut payload, bytes.len() as u32);
        put_bytes(&mut payload, bytes);
        put_bytes(&mut body, &payload);
        let step = if *subkind == 2 {
            // 帧级元数据:步标识从 JSON 里取(取不到就是 -1)。
            json::parse(text)
                .ok()
                .and_then(|value| json_i64(&value, "step"))
                .unwrap_or(-1)
        } else {
            -1
        };
        record_entries.push((offset, payload.len() as u32, KIND_META, step));
    }
    let record_area_offset = CHUNK_HEADER_LEN as u64;
    let record_area_len = body.len() as u64;
    let record_table_offset = record_area_offset + record_area_len;

    let mut record_table: Vec<u8> = Vec::new();
    for (offset, len, kind, step) in &record_entries {
        put_u64(&mut record_table, *offset);
        put_u32(&mut record_table, *len);
        put_u8(&mut record_table, *kind);
        put_u8(&mut record_table, 0);
        put_u16(&mut record_table, 0);
        put_i64(&mut record_table, *step);
    }
    let record_table_len = record_table.len() as u64;

    // 帧区(可再生):rgb 字节 + mask 字节,按帧序号升序。
    let frame_area_offset = record_table_offset + record_table_len;
    let mut frame_area: Vec<u8> = Vec::new();
    let mut frame_entries: Vec<(u32, i64, f64, u64, u64, u64, u64, FrameEntry, String, String, [u8; 32])> =
        Vec::new();
    let mut heap: Vec<u8> = Vec::new();
    let mut heap_map: BTreeMap<String, (u32, u32)> = BTreeMap::new();
    let mut index_order: Vec<u32> = plan.frame_indices.clone();
    index_order.sort_unstable();
    for frame_index in &index_order {
        let frame = frames_by_index.get(frame_index).ok_or_else(|| {
            StoreError::new(
                "FRAME_MISSING",
                &format!("frame[{frame_index}]"),
                "块里引用了不存在的帧",
                "重跑打包",
            )
        })?;
        let offset = frame_area_offset + frame_area.len() as u64;
        let mut rgb: Vec<u8> = Vec::new();
        let mut mask: Vec<u8> = Vec::new();
        let mut rgb_len = 0u64;
        let mut mask_len = 0u64;
        for (idx, subkind, bytes) in &plan.frame_parts {
            if idx != frame_index {
                continue;
            }
            if *subkind == 1 {
                rgb_len = bytes.len() as u64;
                rgb = bytes.clone();
            } else {
                mask_len = bytes.len() as u64;
                mask = bytes.clone();
            }
        }
        if rgb_len != frame.rgb_len || mask_len != frame.mask_len {
            return Err(StoreError::new(
                "FRAME_LENGTH_MISMATCH",
                &format!("chunk={chunk_index}, frame={frame_index}"),
                "帧体长度与清单算出的不符",
                "帧长按 width × height × channels × bytes_per_channel 算",
            ));
        }
        put_bytes(&mut frame_area, &rgb);
        put_bytes(&mut frame_area, &mask);
        let hash = sha256(&rgb);
        // 串堆:相机 id 与像素格式(去重)。
        let camera = heap_entry(&mut heap, &mut heap_map, &frame.camera_id);
        let pixel_format = heap_entry(&mut heap, &mut heap_map, &frame.pixel_format);
        frame_entries.push((
            *frame_index,
            frame.step,
            frame.timestamp,
            offset,
            rgb_len + mask_len,
            rgb_len,
            mask_len,
            FrameEntry {
                index: frame.index,
                entry: frame.entry.clone(),
                frame_id: frame.frame_id.clone(),
                step: frame.step,
                timestamp: frame.timestamp,
                camera_id: frame.camera_id.clone(),
                width: frame.width,
                height: frame.height,
                channels: frame.channels,
                bytes_per_channel: frame.bytes_per_channel,
                pixel_format: frame.pixel_format.clone(),
                rgb_len: frame.rgb_len,
                mask_len: frame.mask_len,
            },
            camera,
            pixel_format,
            hash,
        ));
    }
    let frame_area_len = frame_area.len() as u64;
    let frame_table_offset = frame_area_offset + frame_area_len;
    let mut frame_table: Vec<u8> = Vec::new();
    for (index, step, timestamp, offset, total_len, rgb_len, mask_len, frame, camera, pixel_format, hash) in
        &frame_entries
    {
        put_u32(&mut frame_table, *index);
        put_i64(&mut frame_table, *step);
        put_f64(&mut frame_table, *timestamp);
        put_u64(&mut frame_table, *offset);
        put_u64(&mut frame_table, *total_len);
        put_u64(&mut frame_table, *rgb_len);
        put_u64(&mut frame_table, *mask_len);
        put_u32(&mut frame_table, frame.width);
        put_u32(&mut frame_table, frame.height);
        put_u32(&mut frame_table, frame.channels);
        put_u32(&mut frame_table, frame.bytes_per_channel);
        let (camera_off, camera_len) = heap_map.get(camera).copied().unwrap_or((0, 0));
        put_u32(&mut frame_table, camera_off);
        put_u32(&mut frame_table, camera_len);
        let (pf_off, pf_len) = heap_map.get(pixel_format).copied().unwrap_or((0, 0));
        put_u32(&mut frame_table, pf_off);
        put_u32(&mut frame_table, pf_len);
        put_bytes(&mut frame_table, &hash[..]);
    }
    let frame_table_len = frame_table.len() as u64;
    let heap_offset = frame_table_offset + frame_table_len;
    let heap_len = heap.len() as u64;
    let schema_offset = heap_offset + heap_len;

    // 拼装整块:头 + 记录区 + 记录表 + 帧区 + 帧表 + 串堆 + schema。
    let mut file: Vec<u8> = Vec::new();
    put_bytes(&mut file, CHUNK_MAGIC);
    put_u16(&mut file, CHUNK_FORMAT_VERSION);
    put_u32(&mut file, chunk_index);
    put_bytes(&mut file, &schema_hash[..]);
    put_u64(&mut file, record_area_offset);
    put_u64(&mut file, record_area_len);
    put_u64(&mut file, record_table_offset);
    put_u64(&mut file, record_table_len);
    put_u32(&mut file, record_entries.len() as u32);
    put_u64(&mut file, frame_area_offset);
    put_u64(&mut file, frame_area_len);
    put_u64(&mut file, frame_table_offset);
    put_u64(&mut file, frame_table_len);
    put_u32(&mut file, frame_entries.len() as u32);
    put_u64(&mut file, heap_offset);
    put_u64(&mut file, heap_len);
    put_u64(&mut file, schema_offset);
    put_u64(&mut file, schema_bytes.len() as u64);
    // chunk_hash 占位(随后填)。
    let hash_at = file.len();
    put_bytes(&mut file, &[0u8; 32]);
    debug_assert_eq!(hash_at + 32, CHUNK_HEADER_LEN);
    put_bytes(&mut file, &body);
    put_bytes(&mut file, &record_table);
    put_bytes(&mut file, &frame_area);
    put_bytes(&mut file, &frame_table);
    put_bytes(&mut file, &heap);
    put_bytes(&mut file, schema_bytes);

    // chunk_hash = 整块字节(哈希字段置零)的 SHA-256。
    let digest = sha256(&file);
    file[hash_at..hash_at + 32].copy_from_slice(&digest);

    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|err| io_error(path, &err))?;
    }
    fs::write(path, &file).map_err(|err| io_error(path, &err))?;

    // 交回索引条目:(kind, offset, len, step)。
    let mut entries = Vec::new();
    for (offset, len, kind, step) in &record_entries {
        entries.push((*kind, *offset, *len as u64, *step));
    }
    Ok(entries)
}

fn heap_entry(heap: &mut Vec<u8>, map: &mut BTreeMap<String, (u32, u32)>, text: &str) -> String {
    if let Some(entry) = map.get(text) {
        let _ = entry;
        return text.to_string();
    }
    let offset = heap.len() as u32;
    let len = text.len() as u32;
    put_bytes(heap, text.as_bytes());
    map.insert(text.to_string(), (offset, len));
    text.to_string()
}

// ---------------------------------------------------------------------------
// 全局索引
// ---------------------------------------------------------------------------

#[derive(Clone)]
struct IndexEntry {
    chunk_index: u32,
    kind: u8,
    step: i64,
    offset: u64,
    len: u64,
    key: String,
}

fn write_index(path: &Path, entries: &mut Vec<IndexEntry>) -> R<()> {
    write_index_magic(path, entries, INDEX_MAGIC)
}

/// 同上,但**索引头 magic 可选**(L1 用 `SSIX`,L2 用 `SSI2`)。
fn write_index_magic(path: &Path, entries: &mut Vec<IndexEntry>, magic: &[u8; 4]) -> R<()> {
    // 按 key 排序(键可重复 ⇒ 同 key 的条目相邻)⇒ 可二分。
    entries.sort_by(|a, b| a.key.cmp(&b.key).then(a.offset.cmp(&b.offset)));
    let mut key_bytes: Vec<u8> = Vec::new();
    let mut table: Vec<u8> = Vec::new();
    for entry in entries.iter() {
        let key_off = key_bytes.len() as u32;
        put_bytes(&mut key_bytes, entry.key.as_bytes());
        let key_len = entry.key.len() as u32;
        put_u32(&mut table, entry.chunk_index);
        put_u8(&mut table, entry.kind);
        put_u8(&mut table, 0);
        put_u16(&mut table, 0);
        put_i64(&mut table, entry.step);
        put_u64(&mut table, entry.offset);
        put_u64(&mut table, entry.len);
        put_u32(&mut table, key_off);
        put_u32(&mut table, key_len);
    }
    let header_len = 4 + 2 + 2 + 4 + 4 + 8 + 8 + 8;
    let mut file: Vec<u8> = Vec::new();
    put_bytes(&mut file, magic);
    put_u16(&mut file, INDEX_FORMAT_VERSION);
    put_u16(&mut file, 0); // 保留
    put_u32(&mut file, 1); // 索引版本
    put_u32(&mut file, entries.len() as u32);
    put_u64(&mut file, key_bytes.len() as u64);
    put_u64(&mut file, header_len as u64); // 条目表起点
    put_u64(&mut file, (header_len + table.len()) as u64); // 键字节区起点
    debug_assert_eq!(file.len(), header_len);
    put_bytes(&mut file, &table);
    put_bytes(&mut file, &key_bytes);
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|err| io_error(path, &err))?;
    }
    fs::write(path, &file).map_err(|err| io_error(path, &err))?;
    Ok(())
}

struct IndexFile {
    entries: Vec<IndexEntry>,
}

fn read_index(path: &Path) -> R<IndexFile> {
    read_index_magic(path, INDEX_MAGIC)
}

/// 同上,但**索引头 magic 可选**。
fn read_index_magic(path: &Path, magic: &[u8; 4]) -> R<IndexFile> {
    let bytes = read_file_or_exit(path);
    if bytes.len() < 36 || &bytes[0..4] != magic {
        return Err(StoreError::new(
            "INDEX_BAD_MAGIC",
            &path.display().to_string(),
            "全局索引头不对",
            "这不是本工具写的存储目录",
        ));
    }
    let count = get_u32(&bytes, 12) as usize;
    let table_offset = get_u64(&bytes, 24) as usize;
    let key_offset = get_u64(&bytes, 32) as usize;
    let mut entries = Vec::with_capacity(count);
    for index in 0..count {
        let at = table_offset + index * INDEX_ENTRY_LEN;
        let chunk_index = get_u32(&bytes, at);
        let kind = get_u8(&bytes, at + 4);
        let step = get_i64(&bytes, at + 8);
        let offset = get_u64(&bytes, at + 16);
        let len = get_u64(&bytes, at + 24);
        let key_off = get_u32(&bytes, at + 32) as usize;
        let key_len = get_u32(&bytes, at + 36) as usize;
        let key = String::from_utf8_lossy(&bytes[key_offset + key_off..key_offset + key_off + key_len])
            .to_string();
        entries.push(IndexEntry {
            chunk_index,
            kind,
            step,
            offset,
            len,
            key,
        });
    }
    Ok(IndexFile { entries })
}

/// 二分找 key 的**全部**条目(同 key 相邻)。
fn index_lookup<'a>(index: &'a IndexFile, key: &str) -> Vec<&'a IndexEntry> {
    let mut out = Vec::new();
    for entry in &index.entries {
        if entry.key == key {
            out.push(entry);
        }
    }
    out
}

// ---------------------------------------------------------------------------
// 头
// ---------------------------------------------------------------------------

fn write_header(
    path: &Path,
    schema_hash: &[u8; 32],
    schema: &[u8],
    chunk_count: u32,
    frame_count: u32,
    record_count: u32,
) -> R<()> {
    let mut file: Vec<u8> = Vec::new();
    put_bytes(&mut file, HEADER_MAGIC);
    put_u16(&mut file, HEADER_FORMAT_VERSION);
    put_str(&mut file, SCHEMA_ID);
    put_str(&mut file, SCHEMA_VERSION);
    put_bytes(&mut file, &schema_hash[..]);
    put_u32(&mut file, schema.len() as u32);
    put_bytes(&mut file, schema);
    put_u32(&mut file, chunk_count);
    put_u32(&mut file, frame_count);
    put_u32(&mut file, record_count);
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|err| io_error(path, &err))?;
    }
    fs::write(path, &file).map_err(|err| io_error(path, &err))?;
    Ok(())
}

struct Header {
    schema_hash: [u8; 32],
    schema: Vec<u8>,
    chunk_count: u32,
    /// 帧总数(读出来备查;本轮用于打印)。
    #[allow(dead_code)]
    frame_count: u32,
    record_count: u32,
}

fn read_header(path: &Path) -> R<Header> {
    let bytes = read_file_or_exit(path);
    if bytes.len() < 4 + 2 || &bytes[0..4] != HEADER_MAGIC {
        return Err(StoreError::new(
            "HEADER_BAD_MAGIC",
            &path.display().to_string(),
            "存储头不对",
            "这不是本工具写的存储目录",
        ));
    }
    let mut cursor = 6;
    let (_schema_id, next) = get_str(&bytes, cursor);
    let (_schema_version, next) = get_str(&bytes, next);
    cursor = next;
    let mut schema_hash = [0u8; 32];
    schema_hash.copy_from_slice(&bytes[cursor..cursor + 32]);
    cursor += 32;
    let schema_len = get_u32(&bytes, cursor) as usize;
    cursor += 4;
    let schema = bytes[cursor..cursor + schema_len].to_vec();
    cursor += schema_len;
    let chunk_count = get_u32(&bytes, cursor);
    let frame_count = get_u32(&bytes, cursor + 4);
    let record_count = get_u32(&bytes, cursor + 8);
    Ok(Header {
        schema_hash,
        schema,
        chunk_count,
        frame_count,
        record_count,
    })
}

// ---------------------------------------------------------------------------
// 块读(自包含)
// ---------------------------------------------------------------------------

struct FrameRow {
    index: u32,
    step: i64,
    timestamp: f64,
    offset: u64,
    total_len: u64,
    rgb_len: u64,
    mask_len: u64,
    width: u32,
    height: u32,
    channels: u32,
    bytes_per_channel: u32,
    camera_id: String,
    pixel_format: String,
    hash: [u8; 32],
}

struct ChunkView {
    chunk_index: u32,
    bytes: Vec<u8>,
    records: Vec<(u64, u32, u8, i64)>,
    frames: Vec<FrameRow>,
    schema: Vec<u8>,
    heap: Vec<u8>,
}

fn read_chunk(path: &Path, check_hash: bool) -> R<ChunkView> {
    let bytes = read_file_or_exit(path);
    parse_chunk_bytes(bytes, check_hash, path.display().to_string())
}

/// 同上,但**直接给字节**(L2 的块要先解压 ⇒ 解压出来的字节也走这条)。
fn parse_chunk_bytes(bytes: Vec<u8>, check_hash: bool, what: String) -> R<ChunkView> {
    if bytes.len() < CHUNK_HEADER_LEN || &bytes[0..4] != CHUNK_MAGIC {
        return Err(StoreError::new(
            "CHUNK_BAD_MAGIC",
            &what,
            "块头不对",
            "这不是本工具写的块文件",
        ));
    }
    let chunk_index = get_u32(&bytes, 6);
    if check_hash {
        let mut copy = bytes.clone();
        let hash_at = CHUNK_HEADER_LEN - 32;
        for byte in copy[hash_at..hash_at + 32].iter_mut() {
            *byte = 0;
        }
        let expect = sha256(&copy);
        if expect[..] != bytes[hash_at..hash_at + 32] {
            return Err(StoreError::new(
                "CHUNK_HASH_MISMATCH",
                &format!("chunk={chunk_index} @ {what}"),
                "块哈希不符(文件被改动或损坏)",
                "重跑打包;或从备份恢复",
            ));
        }
    }
    let record_area_offset = get_u64(&bytes, 42);
    let record_area_len = get_u64(&bytes, 50);
    let record_table_offset = get_u64(&bytes, 58);
    let _record_table_len = get_u64(&bytes, 66);
    let record_count = get_u32(&bytes, 74);
    let frame_area_offset = get_u64(&bytes, 78);
    let frame_area_len = get_u64(&bytes, 86);
    let frame_table_offset = get_u64(&bytes, 94);
    let _frame_table_len = get_u64(&bytes, 102);
    let frame_count = get_u32(&bytes, 110);
    let heap_offset = get_u64(&bytes, 114);
    let heap_len = get_u64(&bytes, 122);
    let schema_offset = get_u64(&bytes, 130);
    let schema_len = get_u64(&bytes, 138);

    let mut records = Vec::new();
    for index in 0..record_count as usize {
        let at = record_table_offset as usize + index * RECORD_ENTRY_LEN;
        let entry = take(&bytes, at, RECORD_ENTRY_LEN, "记录表")?;
        records.push((
            get_u64(entry, 0),
            get_u32(entry, 8),
            get_u8(entry, 12),
            get_i64(entry, 16),
        ));
    }
    let heap = bytes[heap_offset as usize..(heap_offset + heap_len) as usize].to_vec();
    let mut frames = Vec::new();
    for index in 0..frame_count as usize {
        let at = frame_table_offset as usize + index * FRAME_ENTRY_LEN;
        let entry = take(&bytes, at, FRAME_ENTRY_LEN, "帧表")?;
        let camera_off = get_u32(entry, 68) as usize;
        let camera_len = get_u32(entry, 72) as usize;
        let pf_off = get_u32(entry, 76) as usize;
        let pf_len = get_u32(entry, 80) as usize;
        let mut hash = [0u8; 32];
        hash.copy_from_slice(&entry[84..116]);
        frames.push(FrameRow {
            index: get_u32(entry, 0),
            step: get_i64(entry, 4),
            timestamp: get_f64(entry, 12),
            offset: get_u64(entry, 20),
            total_len: get_u64(entry, 28),
            rgb_len: get_u64(entry, 36),
            mask_len: get_u64(entry, 44),
            width: get_u32(entry, 52),
            height: get_u32(entry, 56),
            channels: get_u32(entry, 60),
            bytes_per_channel: get_u32(entry, 64),
            camera_id: String::from_utf8_lossy(&heap[camera_off..camera_off + camera_len]).to_string(),
            pixel_format: String::from_utf8_lossy(&heap[pf_off..pf_off + pf_len]).to_string(),
            hash,
        });
    }
    let schema = bytes[schema_offset as usize..(schema_offset + schema_len) as usize].to_vec();
    let _ = (record_area_offset, record_area_len, frame_area_offset, frame_area_len);
    Ok(ChunkView {
        chunk_index,
        bytes,
        records,
        frames,
        schema,
        heap,
    })
}

fn chunk_path(store_dir: &Path, chunk_index: u32) -> PathBuf {
    store_dir
        .join("chunks")
        .join(format!("chunk_{chunk_index:05}.ssck"))
}

// ---------------------------------------------------------------------------
// 打包主流程
// ---------------------------------------------------------------------------

fn pack(
    input_dir: &Path,
    out_dir: &Path,
    frame_limit: Option<usize>,
    chunk_frames: usize,
    extra_volatile: &[String],
) -> R<()> {
    let manifest_path = input_dir.join("manifest.json");
    let manifest_text = String::from_utf8_lossy(&read_file_or_exit(&manifest_path)).to_string();
    let manifest = json::parse(&manifest_text).map_err(|err| {
        StoreError::new(
            "MANIFEST_BAD_JSON",
            &manifest_path.display().to_string(),
            &format!("清单不是合法 JSON:{err}"),
            "清单是帧清单(契约:manifest.json)",
        )
    })?;
    if let Some(format) = json_str(&manifest, "format") {
        if !format.starts_with("cprime-frames/") {
            return Err(StoreError::new(
                "MANIFEST_BAD_FORMAT",
                "manifest.json#format",
                &format!("清单 format 不认识:{format}"),
                "只接受 cprime-frames/1.0 或 1.1",
            ));
        }
    }
    let frames = parse_manifest(&manifest, frame_limit)?;

    // 白名单:内置易变路径 + 显式追加。
    let mut volatile: Vec<String> = BUILTIN_VOLATILE.iter().map(|s| s.to_string()).collect();
    for path in extra_volatile {
        if !volatile.contains(path) {
            volatile.push(path.clone());
        }
    }

    // **默认一个字段都不删** —— 白名单是**比对口径**(这些路径可有可无、可同可异),
    // 不是删除许可。真的删字段 = 不可逆(还原补不回来)⇒ 只有 `--drop-volatile`
    // 显式点名的路径才从存储副本里去掉。
    let mut stored_manifest = manifest.clone();
    for path in extra_volatile {
        drop_json_path(&mut stored_manifest, path);
    }

    let schema = build_schema(&volatile, extra_volatile, chunk_frames);
    let schema_bytes = schema_bytes(&schema);
    let schema_hash = sha256(&schema_bytes);

    // ---- L0:顺序落盘(变长记录 + 长度前缀;元数据先、帧后) ----
    let l0_path = out_dir.join("l0").join("wire.bin");
    write_l0(&l0_path, &schema_hash, &stored_manifest, &frames, input_dir)?;

    // ---- 从盘上读回 L0 ⇒ 规整成 L1 ----
    let (records, _) = read_l0(&l0_path)?;

    let mut store_meta: Option<String> = None;
    let mut frame_meta: BTreeMap<u32, String> = BTreeMap::new();
    let mut frame_parts: BTreeMap<u32, Vec<(u8, Vec<u8>)>> = BTreeMap::new();
    for record in &records {
        match (record.kind, record.subkind) {
            (KIND_META, 1) => {
                let text = String::from_utf8_lossy(&record.body).to_string();
                store_meta = Some(text);
            }
            (KIND_META, 2) => {
                let text = String::from_utf8_lossy(&record.body).to_string();
                let value = json::parse(&text).map_err(|err| {
                    StoreError::new(
                        "META_BAD_JSON",
                        "l0/wire.bin",
                        &format!("帧级元数据不是合法 JSON:{err}"),
                        "重跑打包",
                    )
                })?;
                let index = json_u32(&value, "frame_index")
                    .or_else(|| value.as_arr().map(|_| 0u32))
                    .unwrap_or(0);
                frame_meta.insert(index, text);
            }
            (KIND_FRAME, subkind) => {
                frame_parts
                    .entry(record.frame_index)
                    .or_default()
                    .push((subkind, record.body.clone()));
            }
            _ => {}
        }
    }

    // 帧级元数据的序号:从 JSON 里的 frame_id 找不到就用清单顺序对齐。
    // (L0 帧记录自带 frame_index;元数据按写入顺序 ⇒ 用顺序对齐。)
    let mut ordered_meta: Vec<String> = Vec::new();
    let meta_by_order: Vec<String> = {
        let mut out = Vec::new();
        for record in &records {
            if record.kind == KIND_META && record.subkind == 2 {
                out.push(String::from_utf8_lossy(&record.body).to_string());
            }
        }
        out
    };
    let _ = &mut ordered_meta;
    ordered_meta = meta_by_order;

    let frames_by_index: BTreeMap<u32, FrameEntry> =
        frames.iter().map(|frame| (frame.index, frame.clone())).collect::<BTreeMap<u32, FrameEntry>>();

    // ---- 分块 ----
    let chunk_count = if frames.is_empty() { 1 } else { frames.len().div_ceil(chunk_frames) };
    let mut index_entries: Vec<IndexEntry> = Vec::new();
    let mut total_records = 0u32;
    for chunk_index in 0..chunk_count {
        let start = chunk_index * chunk_frames;
        let end = ((chunk_index + 1) * chunk_frames).min(frames.len());
        let slice: Vec<FrameEntry> = frames[start..end].to_vec();
        let mut plan = ChunkPlan {
            frame_indices: Vec::new(),
            meta_records: Vec::new(),
            frame_parts: Vec::new(),
        };
        if chunk_index == 0 {
            let meta = store_meta.clone().ok_or_else(|| {
                StoreError::new(
                    "L0_NO_STORE_META",
                    "l0/wire.bin",
                    "L0 里没有清单级元数据",
                    "重跑打包",
                )
            })?;
            plan.meta_records.push((1, meta));
        }
        for (offset, frame) in slice.iter().enumerate() {
            let meta_index = start + offset;
            let meta = ordered_meta.get(meta_index).cloned().ok_or_else(|| {
                StoreError::new(
                    "L0_NO_FRAME_META",
                    &format!("frame[{meta_index}]"),
                    "L0 里没有这一帧的元数据记录",
                    "重跑打包",
                )
            })?;
            plan.meta_records.push((2, meta));
            plan.frame_indices.push(frame.index);
        }
        for frame in &slice {
            if let Some(parts) = frame_parts.get(&frame.index) {
                for (subkind, bytes) in parts {
                    plan.frame_parts.push((frame.index, *subkind, bytes.clone()));
                }
            }
        }
        let path = chunk_path(out_dir, chunk_index as u32);
        let entries = write_chunk(
            &path,
            chunk_index as u32,
            &schema_hash,
            &schema_bytes,
            &plan,
            &frames_by_index,
        )?;
        total_records += entries.len() as u32;
        // 索引条目:元数据记录 + 帧体 + 帧表行。
        for (kind, offset, len, step) in entries {
            let key = match kind {
                KIND_META => format!("meta:{:08}", step),
                _ => format!("record:{:08}", step),
            };
            index_entries.push(IndexEntry {
                chunk_index: chunk_index as u32,
                kind,
                step,
                offset,
                len,
                key,
            });
        }
        // 帧的索引条目(帧体位置来自帧表)。
        let view = read_chunk(&path, false)?;
        for row in &view.frames {
            index_entries.push(IndexEntry {
                chunk_index: chunk_index as u32,
                kind: KIND_FRAME,
                step: row.step,
                offset: row.offset,
                len: row.total_len,
                key: format!("frame:{:08}", row.index),
            });
            index_entries.push(IndexEntry {
                chunk_index: chunk_index as u32,
                kind: KIND_FRAME,
                step: row.step,
                offset: row.offset,
                len: row.total_len,
                key: format!("step:{}", row.step),
            });
        }
        index_entries.push(IndexEntry {
            chunk_index: chunk_index as u32,
            kind: 3,
            step: -1,
            offset: 0,
            len: CHUNK_HEADER_LEN as u64,
            key: format!("chunk:{:05}", chunk_index),
        });
    }

    write_index(&out_dir.join("index").join("global_index.bin"), &mut index_entries)?;
    write_header(
        &out_dir.join("header"),
        &schema_hash,
        &schema_bytes,
        chunk_count as u32,
        frames.len() as u32,
        total_records,
    )?;

    println!(
        "打包完成:帧 {} · 块 {} · 记录 {} · 存储 {}",
        frames.len(),
        chunk_count,
        total_records,
        out_dir.display()
    );
    Ok(())
}

// ---------------------------------------------------------------------------
// 校验(round-trip)
// ---------------------------------------------------------------------------

fn verify(store_dir: &Path, input_dir: Option<&Path>) -> R<()> {
    let header = read_header(&store_dir.join("header"))?;
    let schema_text = String::from_utf8_lossy(&header.schema).to_string();
    let schema = json::parse(&schema_text).map_err(|err| {
        StoreError::new(
            "SCHEMA_BAD_JSON",
            "header",
            &format!("schema 描述符不是合法 JSON:{err}"),
            "重跑打包",
        )
    })?;
    // schema 哈希必须与头里写的一致(schema 随文件走 ⇒ 哈希可验)。
    let expect_hash = sha256(&header.schema);
    if expect_hash[..] != header.schema_hash[..] {
        return Err(StoreError::new(
            "SCHEMA_HASH_MISMATCH",
            "header",
            "schema 哈希与描述符本体不符",
            "存储头被改动过;重跑打包",
        ));
    }
    let volatile: Vec<String> = schema
        .get("volatile_allowlist")
        .and_then(|item| item.as_arr())
        .map(|items| {
            items
                .iter()
                .filter_map(|item| item.as_str().map(|s| s.to_string()))
                .collect()
        })
        .unwrap_or_default();

    let index = read_index(&store_dir.join("index").join("global_index.bin"))?;

    // ---- 逐块校验 + 解码 ----
    let mut store_meta: Option<Json> = None;
    // 帧级元数据:**按记录顺序**(= 清单里的帧顺序)⇒ 还原时顺序不变。
    let mut frame_entries: Vec<Json> = Vec::new();
    let mut frame_bodies: BTreeMap<u32, (Vec<u8>, Vec<u8>)> = BTreeMap::new();
    let mut checked_frames = 0usize;
    for chunk_index in 0..header.chunk_count {
        let path = chunk_path(store_dir, chunk_index);
        let view = read_chunk(&path, true)?;
        // 块自带的 schema 必须与头一致。
        if view.schema != header.schema {
            return Err(StoreError::new(
                "CHUNK_SCHEMA_MISMATCH",
                &format!("chunk={chunk_index}"),
                "块里带的 schema 与存储头不一致",
                "不同 schema 的块不得拼进同一个存储",
            ));
        }
        // 记录:解码 → 重新编码 → 逐字节相等(记录级 round-trip)。
        for (record_index, (offset, len, kind, step)) in view.records.iter().enumerate() {
            let at = *offset as usize;
            let payload = take(
                &view.bytes,
                at,
                *len as usize,
                &format!("chunk={chunk_index}"),
            )?;
            if payload.len() < 6 {
                return Err(StoreError::new(
                    "RECORD_TOO_SHORT",
                    &format!("chunk={chunk_index}, record={record_index}"),
                    "记录太短",
                    "重跑打包",
                ));
            }
            let record_kind = get_u8(payload, 0);
            let subkind = get_u8(payload, 1);
            if record_kind != *kind {
                return Err(StoreError::new(
                    "RECORD_KIND_MISMATCH",
                    &format!("chunk={chunk_index}, record={record_index}"),
                    "记录表里的 kind 与记录体不符",
                    "重跑打包",
                ));
            }
            if record_kind == KIND_META {
                let json_len = get_u32(payload, 2) as usize;
                if 6 + json_len != payload.len() {
                    return Err(StoreError::new(
                        "RECORD_LENGTH_MISMATCH",
                        &format!("chunk={chunk_index}, record={record_index}"),
                        "记录长度与负载不符",
                        "重跑打包",
                    ));
                }
                let text = String::from_utf8_lossy(&payload[6..6 + json_len]).to_string();
                let value = json::parse(&text).map_err(|err| {
                    StoreError::new(
                        "META_BAD_JSON",
                        &format!("chunk={chunk_index}, record={record_index}"),
                        &format!("元数据不是合法 JSON:{err}"),
                        "重跑打包",
                    )
                })?;
                // 记录级 round-trip:重新编码必须逐字节相同。
                let mut re: Vec<u8> = Vec::new();
                put_u8(&mut re, record_kind);
                put_u8(&mut re, subkind);
                put_u32(&mut re, json_len as u32);
                put_bytes(&mut re, payload[6..6 + json_len].as_ref());
                if re != payload {
                    return Err(StoreError::new(
                        "ROUND_TRIP_MISMATCH",
                        &format!("chunk={chunk_index}, record={record_index}, path=$.meta"),
                        "记录重新编码后与存下的字节不等",
                        "编码/解码不对称;重跑打包",
                    ));
                }
                if subkind == 1 {
                    store_meta = Some(value);
                } else {
                    let _ = step;
                    frame_entries.push(value);
                }
            }
        }
        // 帧:按帧表取字节 → 长度必须与清单口径一致 → 哈希必须相符。
        for (frame_row_index, row) in view.frames.iter().enumerate() {
            let at = row.offset as usize;
            let bytes = take(
                &view.bytes,
                at,
                row.total_len as usize,
                &format!("chunk={chunk_index}, frame={frame_row_index}"),
            )?;
            let rgb_len = row.rgb_len as usize;
            let mask_len = row.mask_len as usize;
            if bytes.len() != rgb_len + mask_len {
                return Err(StoreError::new(
                    "FRAME_LENGTH_MISMATCH",
                    &format!("chunk={chunk_index}, frame={frame_row_index}"),
                    "帧体长度与帧表不符",
                    "重跑打包",
                ));
            }
            let expect_len = rgb_bytes(
                row.width,
                row.height,
                row.channels,
                row.bytes_per_channel,
            );
            if expect_len != row.rgb_len {
                return Err(StoreError::new(
                    "FRAME_LENGTH_MISMATCH",
                    &format!("chunk={chunk_index}, frame={frame_row_index}, path=$.frame.len"),
                    &format!(
                        "帧体长度与 width × height × channels × bytes_per_channel 算出的不符:表里 {},算出 {}",
                        row.rgb_len, expect_len
                    ),
                    "帧长按 manifest 的字段算;不许用文件长度反推",
                ));
            }
            let hash = sha256(&bytes[..rgb_len]);
            if hash[..] != row.hash[..] {
                return Err(StoreError::new(
                    "FRAME_HASH_MISMATCH",
                    &format!("chunk={chunk_index}, frame={frame_row_index}, path=$.frame"),
                    "帧哈希不符(帧体被改动)",
                    "重跑打包;或从备份恢复",
                ));
            }
            frame_bodies.insert(
                row.index,
                (bytes[..rgb_len].to_vec(), bytes[rgb_len..rgb_len + mask_len].to_vec()),
            );
            checked_frames += 1;
        }
    }

    // ---- 还原规范形态:清单 = 清单级元数据 + 帧级元数据 ----
    let store_meta = store_meta.ok_or_else(|| {
        StoreError::new(
            "STORE_NO_META",
            "chunks/*",
            "存储里没有清单级元数据",
            "重跑打包",
        )
    })?;
    let mut rebuilt = store_meta.clone();
    rebuilt.set("frames", Json::arr(frame_entries.clone()));

    // ---- 与输入比对(逐字段) ----
    if let Some(input_dir) = input_dir {
        let manifest_path = input_dir.join("manifest.json");
        let text = String::from_utf8_lossy(&read_file_or_exit(&manifest_path)).to_string();
        let input = json::parse(&text).map_err(|err| {
            StoreError::new(
                "MANIFEST_BAD_JSON",
                &manifest_path.display().to_string(),
                &format!("清单不是合法 JSON:{err}"),
                "检查输入帧目录",
            )
        })?;
        // 比较时的路径以 "$." 开头 ⇒ 白名单路径统一加上前缀。
        let volatile_cmp: Vec<String> = volatile
            .iter()
            .map(|path| {
                if path.starts_with('$') {
                    path.clone()
                } else {
                    format!("$.{path}")
                }
            })
            .collect();
        let mut mismatch = None;
        let ok = json_equal(&input, &rebuilt, "$", &volatile_cmp, &mut mismatch);
        if !ok {
            let (path, expected, actual) = mismatch.unwrap_or(("$".to_string(), "?".into(), "?".into()));
            return Err(StoreError::new(
                "ROUND_TRIP_MISMATCH",
                &format!("path={path}"),
                &format!("存储还原的规范形态与输入不等:输入 {expected},还原 {actual}"),
                "白名单之外的字段必须逐字段相等;检查是不是丢了字段",
            )
            .with("path", Json::from_str(&path))
            .with("expected", Json::from_str(&expected))
            .with("actual", Json::from_str(&actual)));
        }
        // 帧体逐字节。
        let input_frames = input
            .get("frames")
            .and_then(|item| item.as_arr())
            .cloned()
            .unwrap_or_default();
        for (position, entry) in input_frames.iter().enumerate() {
            let index = position as u32;
            let (rgb, mask) = frame_bodies.get(&index).ok_or_else(|| {
                StoreError::new(
                    "ROUND_TRIP_MISSING_FIELD",
                    &format!("frame[{index}]"),
                    "存储里没有这一帧",
                    "重跑打包",
                )
            })?;
            let rgb_name = json_str(entry, "rgb_file").unwrap_or_default();
            let mask_name = json_str(entry, "mask_file").unwrap_or_default();
            let expect_rgb = read_frame_part(
                &resolve_frame_file(input_dir, &rgb_name, index, "rgb"),
                rgb.len() as u64,
                index,
                "rgb",
            )?;
            let expect_mask = read_frame_part(
                &resolve_frame_file(input_dir, &mask_name, index, "mask"),
                mask.len() as u64,
                index,
                "mask",
            )?;
            if expect_rgb != *rgb {
                return Err(StoreError::new(
                    "ROUND_TRIP_MISMATCH",
                    &format!("frame[{index}], path=$.frames[{position}].rgb"),
                    "帧体与输入逐字节不等",
                    "帧体必须逐字节相等;检查拷贝/编码路径",
                )
                .with("chunk", Json::from_i64(-1)));
            }
            if expect_mask != *mask {
                return Err(StoreError::new(
                    "ROUND_TRIP_MISMATCH",
                    &format!("frame[{index}], path=$.frames[{position}].mask"),
                    "掩码与输入逐字节不等",
                    "掩码必须逐字节相等",
                ));
            }
        }
        println!(
            "round-trip 通过:元数据逐字段相等 · 帧体逐字节相等 · 帧 {} · 块 {}",
            input_frames.len(),
            header.chunk_count
        );
    } else {
        println!(
            "存储自检通过:块 {} · 记录 {} · 帧 {} · 索引条目 {} · schema 哈希一致",
            header.chunk_count,
            header.record_count,
            checked_frames,
            index.entries.len()
        );
    }
    Ok(())
}

/// 单独校验一个块文件(**分块自包含**的证据)。
fn verify_chunk(path: &Path) -> R<()> {
    let view = read_chunk(path, true)?;
    let schema_hash = sha256(&view.schema);
    let mut ok_frames = 0usize;
    for row in &view.frames {
        let at = row.offset as usize;
        let bytes = take(&view.bytes, at, row.total_len as usize, "帧体")?;
        let rgb_len = row.rgb_len as usize;
        let hash = sha256(&bytes[..rgb_len]);
        if hash[..] != row.hash[..] {
            return Err(StoreError::new(
                "FRAME_HASH_MISMATCH",
                &format!("chunk={}, frame={}", view.chunk_index, row.index),
                "帧哈希不符",
                "块被改动过",
            ));
        }
        ok_frames += 1;
    }
    println!(
        "块自检通过:chunk={} · 记录 {} · 帧 {} · schema 哈希 {} · 帧哈希全对",
        view.chunk_index,
        view.records.len(),
        ok_frames,
        simspace_kernel::sha256::sha256_hex(&schema_hash)
    );
    Ok(())
}

/// 按 key 取一帧(**随机访问**:索引 ⇒ 定位 ⇒ 只读那一段)。
fn get_frame(store_dir: &Path, key: &str, out_path: Option<&Path>) -> R<()> {
    let index_path = store_dir.join("index").join("global_index.bin");
    let index_bytes = fs::metadata(&index_path).map(|meta| meta.len()).unwrap_or(0);
    let store_header = read_header(&store_dir.join("header"))?;
    let index = read_index(&index_path)?;
    let entries = index_lookup(&index, key);
    if entries.is_empty() {
        return Err(StoreError::new(
            "INDEX_KEY_NOT_FOUND",
            &format!("key={key}"),
            "索引里没有这个 key",
            "可用 key:frame:000000NN · step:<步标识> · chunk:<块号>",
        ));
    }
    let entry = entries[0];
    let path = chunk_path(store_dir, entry.chunk_index);
    // 只读需要的字节(不扫全文件):块头 + 那一段帧体。
    let mut file = fs::File::open(&path).map_err(|err| {
        StoreError::new(
            "IO_ERROR",
            &path.display().to_string(),
            &format!("打不开块文件:{err}"),
            "检查存储目录",
        )
    })?;
    let mut chunk_head = vec![0u8; CHUNK_HEADER_LEN];
    file.seek(SeekFrom::Start(0)).ok();
    file.read_exact(&mut chunk_head).map_err(|err| {
        StoreError::new(
            "IO_ERROR",
            &path.display().to_string(),
            &format!("读块头失败:{err}"),
            "检查存储目录",
        )
    })?;
    let mut body = vec![0u8; entry.len as usize];
    file.seek(SeekFrom::Start(entry.offset)).ok();
    file.read_exact(&mut body).map_err(|err| {
        StoreError::new(
            "IO_ERROR",
            &path.display().to_string(),
            &format!("读帧体失败:{err}"),
            "检查存储目录",
        )
    })?;
    if let Some(out_path) = out_path {
        fs::write(out_path, &body).map_err(|err| io_error(out_path, &err))?;
    }
    println!(
        "取到:key={} · chunk={} · offset={} · len={} · sha256={}",
        key,
        entry.chunk_index,
        entry.offset,
        entry.len,
        simspace_kernel::sha256::sha256_hex(&body)
    );
    println!(
        "读了:索引 {} 字节(索引不是数据)+ 块头 {} 字节 + 帧体 {} 字节 = {} 字节;\n跳过:其它 {} 个块、目标块里其它 {} 帧的字节(未顺序扫全文件)",
        index_bytes,
        CHUNK_HEADER_LEN,
        entry.len,
        index_bytes + CHUNK_HEADER_LEN as u64 + entry.len,
        store_header.chunk_count.saturating_sub(1),
        (get_u32(&chunk_head, 110) as u64).saturating_sub(1)
    );
    Ok(())
}


// ---------------------------------------------------------------------------
// 还原(store ⇒ 帧目录)
// ---------------------------------------------------------------------------

/// **从存储还原成帧目录**:帧体按帧表的 `rgb_len` / `mask_len` 取(帧长可变 —— ADR-0048),
/// 元数据按记录顺序还原成 manifest。
///
/// 口径:
/// * `manifest.json` = 清单级元数据 + 帧级元数据(逐字段与源相等);
/// * 帧文件名**取自帧条目里的 `rgb_file` / `mask_file`**(与源一致);缺名字 ⇒ 按
///   `frame_%05d.rgb` / `frame_%05d.mask` 兜底;
/// * **白名单里的易变路径**:默认一个都没删(⇒ 还原与源逐字段相等);
///   若打包时用 `--drop-volatile` 显式删过 ⇒ 那些路径在还原里**没有**(比对时按白名单容忍)。
fn restore(store_dir: &Path, out_dir: &Path) -> R<()> {
    let header = read_header(&store_dir.join("header"))?;
    let schema_text = String::from_utf8_lossy(&header.schema).to_string();
    let schema = json::parse(&schema_text).map_err(|err| {
        StoreError::new(
            "SCHEMA_BAD_JSON",
            "header",
            &format!("schema 描述符不是合法 JSON:{err}"),
            "重跑打包",
        )
    })?;
    let volatile: Vec<String> = schema
        .get("volatile_allowlist")
        .and_then(|item| item.as_arr())
        .map(|items| {
            items
                .iter()
                .filter_map(|item| item.as_str().map(|s| s.to_string()))
                .collect()
        })
        .unwrap_or_default();
    let dropped: Vec<String> = schema
        .get("dropped_paths")
        .and_then(|item| item.as_arr())
        .map(|items| {
            items
                .iter()
                .filter_map(|item| item.as_str().map(|s| s.to_string()))
                .collect()
        })
        .unwrap_or_default();

    let mut store_meta: Option<Json> = None;
    let mut frame_entries: Vec<Json> = Vec::new();
    let mut frame_bodies: BTreeMap<u32, (Vec<u8>, Vec<u8>)> = BTreeMap::new();

    for chunk_index in 0..header.chunk_count {
        let path = chunk_path(store_dir, chunk_index);
        let view = read_chunk(&path, true)?;
        for (record_index, (offset, len, kind, _step)) in view.records.iter().enumerate() {
            let at = *offset as usize;
            let payload = take(
                &view.bytes,
                at,
                *len as usize,
                &format!("chunk={chunk_index}"),
            )?;
            if *kind != KIND_META || payload.len() < 6 {
                return Err(StoreError::new(
                    "RECORD_BAD",
                    &format!("chunk={chunk_index}, record={record_index}"),
                    "记录不是元数据记录或太短",
                    "重跑打包",
                ));
            }
            let subkind = get_u8(payload, 1);
            let json_len = get_u32(payload, 2) as usize;
            if 6 + json_len > payload.len() {
                return Err(StoreError::new(
                    "RECORD_LENGTH_MISMATCH",
                    &format!("chunk={chunk_index}, record={record_index}"),
                    "记录长度与负载不符",
                    "重跑打包",
                ));
            }
            let text = String::from_utf8_lossy(&payload[6..6 + json_len]).to_string();
            let value = json::parse(&text).map_err(|err| {
                StoreError::new(
                    "META_BAD_JSON",
                    &format!("chunk={chunk_index}, record={record_index}"),
                    &format!("元数据不是合法 JSON:{err}"),
                    "重跑打包",
                )
            })?;
            if subkind == 1 {
                store_meta = Some(value);
            } else {
                frame_entries.push(value);
            }
        }
        for (frame_row_index, row) in view.frames.iter().enumerate() {
            let at = row.offset as usize;
            let bytes = take(
                &view.bytes,
                at,
                row.total_len as usize,
                &format!("chunk={chunk_index}, frame={frame_row_index}"),
            )?;
            let rgb_len = row.rgb_len as usize;
            let mask_len = row.mask_len as usize;
            if bytes.len() != rgb_len + mask_len {
                return Err(StoreError::new(
                    "FRAME_LENGTH_MISMATCH",
                    &format!("chunk={chunk_index}, frame={frame_row_index}"),
                    "帧体长度与帧表不符",
                    "重跑打包",
                ));
            }
            // 帧长按**帧表里的字段**算(不许假定帧等长 —— ADR-0048)。
            let expect = rgb_bytes(
                row.width,
                row.height,
                row.channels,
                row.bytes_per_channel,
            );
            if expect != row.rgb_len {
                return Err(StoreError::new(
                    "FRAME_LENGTH_MISMATCH",
                    &format!("chunk={chunk_index}, frame={frame_row_index}, path=$.frame.len"),
                    &format!("帧体长度与帧头字段算出的不符:表里 {},算出 {}", row.rgb_len, expect),
                    "帧长按 width × height × channels × bytes_per_channel 算",
                ));
            }
            let hash = sha256(&bytes[..rgb_len]);
            if hash[..] != row.hash[..] {
                return Err(StoreError::new(
                    "FRAME_HASH_MISMATCH",
                    &format!("chunk={chunk_index}, frame={frame_row_index}, path=$.frame"),
                    "帧哈希不符(帧体被改动)",
                    "重跑打包;或从备份恢复",
                ));
            }
            frame_bodies.insert(
                row.index,
                (
                    bytes[..rgb_len].to_vec(),
                    bytes[rgb_len..rgb_len + mask_len].to_vec(),
                ),
            );
        }
    }

    let store_meta = store_meta.ok_or_else(|| {
        StoreError::new(
            "STORE_NO_META",
            "chunks/*",
            "存储里没有清单级元数据",
            "重跑打包",
        )
    })?;

    // 还原 manifest = 清单级元数据 + 帧级元数据(顺序不变)。
    let mut manifest = store_meta;
    manifest.set("frames", Json::arr(frame_entries.clone()));

    // 写帧体:文件名取自帧条目(与源一致);缺名字 ⇒ 按序号兜底。
    let raw_dir = out_dir.join("raw");
    fs::create_dir_all(&raw_dir).map_err(|err| io_error(&raw_dir, &err))?;
    let mut written = 0usize;
    for (position, entry) in frame_entries.iter().enumerate() {
        let index = position as u32;
        let (rgb, mask) = frame_bodies.get(&index).ok_or_else(|| {
            StoreError::new(
                "FRAME_MISSING",
                &format!("frame[{index}]"),
                "存储里没有这一帧的帧体",
                "重跑打包",
            )
        })?;
        let rgb_name = json_str(entry, "rgb_file").unwrap_or_default();
        let mask_name = json_str(entry, "mask_file").unwrap_or_default();
        // 文件名取自帧条目(与源一致)。名字**自带目录**(生产端写的是 "raw/frame_00000.rgb")
        // ⇒ 按它相对帧目录的位置写;不带目录 ⇒ 落在 <out>/raw/ 下。
        let rgb_target = if rgb_name.is_empty() {
            format!("raw/frame_{index:05}.rgb")
        } else {
            rgb_name.clone()
        };
        let mask_target = if mask_name.is_empty() {
            format!("raw/frame_{index:05}.mask")
        } else {
            mask_name.clone()
        };
        // 名字不带目录 ⇒ 落在 <out>/raw/ 下;带目录 ⇒ 按它相对帧目录的位置写。
        let rgb_path = if rgb_target.contains('/') {
            out_dir.join(&rgb_target)
        } else {
            raw_dir.join(&rgb_target)
        };
        let mask_path = if mask_target.contains('/') {
            out_dir.join(&mask_target)
        } else {
            raw_dir.join(&mask_target)
        };
        if let Some(parent) = rgb_path.parent() {
            fs::create_dir_all(parent).map_err(|err| io_error(parent, &err))?;
        }
        if let Some(parent) = mask_path.parent() {
            fs::create_dir_all(parent).map_err(|err| io_error(parent, &err))?;
        }
        fs::write(&rgb_path, rgb).map_err(|err| io_error(&rgb_path, &err))?;
        fs::write(&mask_path, mask).map_err(|err| io_error(&mask_path, &err))?;
        written += 1;
    }

    // manifest:规范化 JSON(键按码点升序)⇒ 同一存储还原两次 ⇒ 逐字节相同。
    let manifest_path = out_dir.join("manifest.json");
    if let Some(parent) = manifest_path.parent() {
        fs::create_dir_all(parent).map_err(|err| io_error(parent, &err))?;
    }
    fs::write(&manifest_path, canonical_json(&manifest).into_bytes())
        .map_err(|err| io_error(&manifest_path, &err))?;

    println!(
        "还原完成:帧 {} · 帧目录 {} · manifest 路径 {}",
        written,
        out_dir.display(),
        manifest_path.display()
    );
    if !dropped.is_empty() {
        println!(
            "注意:打包时用 --drop-volatile 删掉了这些路径 ⇒ 还原的 manifest 里没有它们(比对时按白名单容忍):{}",
            dropped.join(", ")
        );
    }
    let _ = volatile;
    Ok(())
}

// ---------------------------------------------------------------------------
// L2 · 训练分片(压缩 + 重排 + 索引)
// ---------------------------------------------------------------------------
//
// ★ **可逆**:L2 块 = **压缩后的 L1 块字节** ⇒ 解压回来**逐字节**等于原 L1 块
//   ⇒ 帧体、元数据、块哈希全部原样保留(**不许**为了压缩率丢字段)。
// ★ **逐块独立解压**:每个 L2 块自带头 + 自己的载荷 ⇒ 单独拿走一个块就能解开。
// ★ **可校验**:块头记 payload 与原文两个 SHA-256;分片头记整片哈希。
// ★ **登记 codec**:用了哪个压缩算法写在块头与分片头里(codec id + 版本 + 名字)。
// ★ **零第三方依赖**(ADR-0040):压缩器是自己写的,没有 zstd / lz4 / flate2。
// ★ **切分策略**:`whole`(一个分片装全部)与 `frames`(每分片最多 N 帧)。
//   **没有"按回合切"这一档** —— 本框架当前没有"回合"这个概念(那是应用侧的事),
//   不造这个词;要按回合切,应用侧自己按步标识分组再喂进来。

/// codec 的登记信息(id · 版本 · 名字 · 一句话说明)。
fn codec_info(codec: u8) -> Option<(&'static str, u8, &'static str)> {
    match codec {
        CODEC_NONE => Some(("none", CODEC_VERSION, "不压缩(原样存)")),
        CODEC_RLE => Some(("rle", CODEC_VERSION, "行程编码(PackBits 式:字面串 + 重复串)")),
        _ => None,
    }
}

fn codec_by_name(name: &str) -> Option<u8> {
    match name {
        "none" | "stored" => Some(CODEC_NONE),
        "rle" => Some(CODEC_RLE),
        _ => None,
    }
}

/// **分片切分策略**。
#[derive(Clone, Copy, PartialEq)]
enum ShardBy {
    /// 一个分片装全部块(与上一轮同 ⇒ 兼容)。
    Whole,
    /// 每分片最多 N 帧(按块边界切;单块自身超过 N 帧时它独占一个分片)。
    Frames,
}

fn shard_by_name(name: &str) -> Option<ShardBy> {
    match name {
        "whole" => Some(ShardBy::Whole),
        "frames" => Some(ShardBy::Frames),
        _ => None,
    }
}

/// **RLE 压缩**(PackBits 式):控制字节 ≤ 127 ⇒ 后面跟 (c+1) 个字面字节;
/// 控制字节 ≥ 129 ⇒ 后面那个字节重复 (257 - c) 次;128 不用。
/// ⇒ **可逆**:解压就是反过来读;任何字节串都能编码(不会"压不动就失败")。
fn rle_compress(data: &[u8]) -> Vec<u8> {
    let mut out: Vec<u8> = Vec::with_capacity(data.len() / 2 + 16);
    let mut i = 0usize;
    while i < data.len() {
        let mut run = 1usize;
        while i + run < data.len() && data[i + run] == data[i] && run < 128 {
            run += 1;
        }
        if run >= 3 {
            out.push((257 - run) as u8);
            out.push(data[i]);
            i += run;
            continue;
        }
        let start = i;
        let mut lit = 0usize;
        while i < data.len() && lit < 128 {
            if i + 2 < data.len() && data[i] == data[i + 1] && data[i + 1] == data[i + 2] {
                break;
            }
            i += 1;
            lit += 1;
        }
        out.push((lit - 1) as u8);
        out.extend_from_slice(&data[start..start + lit]);
    }
    out
}

/// RLE 解压(与 `rle_compress` 严格配对)。
fn rle_decompress(data: &[u8], expect_len: usize) -> R<Vec<u8>> {
    let mut out: Vec<u8> = Vec::with_capacity(expect_len);
    let mut i = 0usize;
    while i < data.len() {
        let control = data[i];
        i += 1;
        if control <= 127 {
            let len = control as usize + 1;
            if i + len > data.len() {
                return Err(StoreError::new(
                    "CODEC_TRUNCATED",
                    "rle",
                    "RLE 载荷被截断(字面串长度越界)",
                    "分片文件损坏;重跑打包",
                ));
            }
            out.extend_from_slice(&data[i..i + len]);
            i += len;
        } else if control >= 129 {
            let count = 257 - control as usize;
            if i >= data.len() {
                return Err(StoreError::new(
                    "CODEC_TRUNCATED",
                    "rle",
                    "RLE 载荷被截断(重复串缺字节)",
                    "分片文件损坏;重跑打包",
                ));
            }
            let byte = data[i];
            i += 1;
            out.extend(std::iter::repeat(byte).take(count));
        } else {
            return Err(StoreError::new(
                "CODEC_BAD_CONTROL",
                "rle",
                "RLE 载荷里有未定义的控制字节 128",
                "分片文件损坏;重跑打包",
            ));
        }
    }
    if out.len() != expect_len {
        return Err(StoreError::new(
            "CODEC_LENGTH_MISMATCH",
            "rle",
            &format!("解压后长度 {} 与记录的长度 {} 不符", out.len(), expect_len),
            "分片文件损坏;重跑打包",
        ));
    }
    Ok(out)
}

fn compress(codec: u8, data: &[u8]) -> Vec<u8> {
    match codec {
        CODEC_RLE => rle_compress(data),
        _ => data.to_vec(),
    }
}

fn decompress(codec: u8, data: &[u8], expect_len: usize) -> R<Vec<u8>> {
    match codec {
        CODEC_RLE => rle_decompress(data, expect_len),
        _ => {
            if data.len() != expect_len {
                return Err(StoreError::new(
                    "CODEC_LENGTH_MISMATCH",
                    "none",
                    &format!("长度 {} 与记录的长度 {} 不符", data.len(), expect_len),
                    "分片文件损坏;重跑打包",
                ));
            }
            Ok(data.to_vec())
        }
    }
}

/// **重排用的确定性伪随机序**:按 sha256(种子 ‖ 块号) 升序排 ⇒ 同种子 ⇒ 同序;换种子 ⇒ 换序。
fn shuffle_order(seed: u64, count: u32) -> Vec<u32> {
    let mut keyed: Vec<(u64, u32)> = Vec::with_capacity(count as usize);
    for index in 0..count {
        let mut buf: Vec<u8> = Vec::with_capacity(12);
        put_u64(&mut buf, seed);
        put_u32(&mut buf, index);
        let digest = sha256(&buf);
        let mut key = [0u8; 8];
        key.copy_from_slice(&digest[0..8]);
        keyed.push((u64::from_le_bytes(key), index));
    }
    keyed.sort_by(|a, b| a.0.cmp(&b.0).then(a.1.cmp(&b.1)));
    keyed.into_iter().map(|(_, index)| index).collect()
}

/// L2 分片头。
struct ShardHeader {
    codec: u8,
    seed: u64,
    chunk_count: u32,
    frame_count: u32,
    record_count: u32,
    shuffle: bool,
    shard_frames: u32,
    shard_index: u32,
    shard_total: u32,
    shard_by: u8,
    l1_total_bytes: u64,
    shard_total_bytes: u64,
    shard_hash: [u8; 32],
}

fn write_shard_header(
    path: &Path,
    codec: u8,
    seed: u64,
    chunk_count: u32,
    frame_count: u32,
    record_count: u32,
    shuffle: bool,
    shard_frames: u32,
    shard_index: u32,
    shard_total: u32,
    shard_by: ShardBy,
    l1_total_bytes: u64,
    shard_total_bytes: u64,
    shard_hash: &[u8; 32],
    l1_schema_hash: &[u8; 32],
) -> R<()> {
    let mut file: Vec<u8> = Vec::new();
    put_bytes(&mut file, SHARD_HEADER_MAGIC);
    put_u16(&mut file, SHARD_FORMAT_VERSION);
    put_u8(&mut file, codec);
    put_u8(&mut file, CODEC_VERSION);
    put_u64(&mut file, seed);
    put_u32(&mut file, chunk_count);
    put_u32(&mut file, frame_count);
    put_u32(&mut file, record_count);
    put_u8(&mut file, if shuffle { 1 } else { 0 });
    put_u8(&mut file, 0);
    put_u16(&mut file, 0);
    put_u32(&mut file, shard_frames);
    put_u32(&mut file, shard_index);
    put_u32(&mut file, shard_total);
    put_u8(&mut file, match shard_by {
        ShardBy::Whole => 0,
        ShardBy::Frames => 1,
    });
    put_u8(&mut file, 0);
    put_u16(&mut file, 0);
    put_bytes(&mut file, l1_schema_hash);
    put_u64(&mut file, l1_total_bytes);
    put_u64(&mut file, shard_total_bytes);
    put_u64(&mut file, 0);
    put_bytes(&mut file, shard_hash);
    debug_assert_eq!(file.len(), SHARD_HEADER_LEN);
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|err| io_error(path, &err))?;
    }
    fs::write(path, &file).map_err(|err| io_error(path, &err))?;
    Ok(())
}

fn read_shard_header(path: &Path) -> R<ShardHeader> {
    let bytes = read_file_or_exit(path);
    if bytes.len() < SHARD_HEADER_LEN || &bytes[0..4] != SHARD_HEADER_MAGIC {
        return Err(StoreError::new(
            "SHARD_BAD_MAGIC",
            &path.display().to_string(),
            "分片头不对",
            "这不是本工具写的 L2 分片目录",
        ));
    }
    let codec = get_u8(&bytes, 6);
    if codec_info(codec).is_none() {
        return Err(StoreError::new(
            "SHARD_UNKNOWN_CODEC",
            &path.display().to_string(),
            &format!("分片头里的 codec id {} 不认识", codec),
            "用本工具重跑 --shard",
        ));
    }
    let mut shard_hash = [0u8; 32];
    shard_hash.copy_from_slice(&bytes[SHARD_HEADER_LEN - 32..SHARD_HEADER_LEN]);
    Ok(ShardHeader {
        codec,
        seed: get_u64(&bytes, 8),
        chunk_count: get_u32(&bytes, 16),
        frame_count: get_u32(&bytes, 20),
        record_count: get_u32(&bytes, 24),
        shuffle: get_u8(&bytes, 28) == 1,
        shard_frames: get_u32(&bytes, 32),
        shard_index: get_u32(&bytes, 36),
        shard_total: get_u32(&bytes, 40),
        shard_by: get_u8(&bytes, 44),
        l1_total_bytes: get_u64(&bytes, 80),
        shard_total_bytes: get_u64(&bytes, 88),
        shard_hash,
    })
}

/// L2 块文件:头 + 压缩载荷。
fn write_shard_chunk(
    path: &Path,
    shard_index: u32,
    l1_index: u32,
    seed: u64,
    codec: u8,
    original: &[u8],
    payload: &[u8],
) -> R<()> {
    let mut file: Vec<u8> = Vec::new();
    put_bytes(&mut file, SHARD_CHUNK_MAGIC);
    put_u16(&mut file, SHARD_CHUNK_FORMAT_VERSION);
    put_u8(&mut file, codec);
    put_u8(&mut file, CODEC_VERSION);
    put_u32(&mut file, shard_index);
    put_u32(&mut file, l1_index);
    put_u64(&mut file, seed);
    put_u64(&mut file, original.len() as u64);
    put_u64(&mut file, payload.len() as u64);
    put_bytes(&mut file, &sha256(payload));
    put_bytes(&mut file, &sha256(original));
    debug_assert_eq!(file.len(), SHARD_CHUNK_HEADER_LEN);
    put_bytes(&mut file, payload);
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|err| io_error(path, &err))?;
    }
    fs::write(path, &file).map_err(|err| io_error(path, &err))?;
    Ok(())
}

/// 读一个 L2 块 ⇒ (L2 位置, L1 块号, codec, 种子, 解压后的字节)。
fn read_shard_chunk(path: &Path) -> R<(u32, u32, u8, u64, Vec<u8>)> {
    let bytes = read_file_or_exit(path);
    if bytes.len() < SHARD_CHUNK_HEADER_LEN || &bytes[0..4] != SHARD_CHUNK_MAGIC {
        return Err(StoreError::new(
            "SHARD_CHUNK_BAD_MAGIC",
            &path.display().to_string(),
            "L2 块头不对",
            "这不是本工具写的 L2 分片",
        ));
    }
    let shard_index = get_u32(&bytes, 8);
    let l1_index = get_u32(&bytes, 12);
    let seed = get_u64(&bytes, 16);
    let original_len = get_u64(&bytes, 24);
    let payload_len = get_u64(&bytes, 32);
    let codec = get_u8(&bytes, 6);
    if codec_info(codec).is_none() {
        return Err(StoreError::new(
            "SHARD_UNKNOWN_CODEC",
            &path.display().to_string(),
            &format!("L2 块里的 codec id {} 不认识", codec),
            "用本工具重跑 --shard",
        ));
    }
    let mut payload_hash = [0u8; 32];
    payload_hash.copy_from_slice(&bytes[40..72]);
    let mut original_hash = [0u8; 32];
    original_hash.copy_from_slice(&bytes[72..104]);
    let start = SHARD_CHUNK_HEADER_LEN;
    let end = start + payload_len as usize;
    if end > bytes.len() {
        return Err(StoreError::new(
            "SHARD_CHUNK_TRUNCATED",
            &path.display().to_string(),
            "L2 块载荷被截断",
            "分片文件损坏;重跑 --shard",
        ));
    }
    let payload = &bytes[start..end];
    if sha256(payload)[..] != payload_hash[..] {
        return Err(StoreError::new(
            "SHARD_PAYLOAD_HASH_MISMATCH",
            &path.display().to_string(),
            "L2 块的载荷哈希对不上",
            "分片文件损坏;重跑 --shard",
        ));
    }
    let original = decompress(codec, payload, original_len as usize)?;
    if sha256(&original)[..] != original_hash[..] {
        return Err(StoreError::new(
            "SHARD_ORIGINAL_HASH_MISMATCH",
            &path.display().to_string(),
            "解压回来的内容与块头记的哈希对不上",
            "分片文件损坏;重跑 --shard",
        ));
    }
    Ok((shard_index, l1_index, codec, seed, original))
}

/// 一个分片里的块数(从分片头数)。
fn shard_chunk_path(shard_dir: &Path, position: u32) -> PathBuf {
    shard_dir.join(format!("chunks/chunk_{:05}.sshk", position))
}

/// L1 存储 ⇒ L2 分片(压缩 + 重排 + 索引 + 切分)。
fn shard(
    l1_dir: &Path,
    out_dir: &Path,
    seed: u64,
    codec: u8,
    shuffle: bool,
    by: ShardBy,
    shard_frames: usize,
) -> R<()> {
    if codec_info(codec).is_none() {
        usage_error(&format!("不认识的 codec id {codec}"));
    }
    let header = read_header(&l1_dir.join("header"))?;
    let index = read_index(&l1_dir.join("index/global_index.bin"))?;
    // 每个块里有几帧(块头的 frame_count)。
    let mut chunk_frames: Vec<u32> = Vec::with_capacity(header.chunk_count as usize);
    for chunk_index in 0..header.chunk_count {
        let bytes = read_file_or_exit(&chunk_path(l1_dir, chunk_index));
        chunk_frames.push(get_u32(&bytes, 110));
    }
    // 切分:按块边界分组。
    let groups: Vec<Vec<u32>> = match by {
        ShardBy::Whole => vec![(0..header.chunk_count).collect()],
        ShardBy::Frames => {
            let mut groups: Vec<Vec<u32>> = Vec::new();
            let mut current: Vec<u32> = Vec::new();
            let mut current_frames: usize = 0;
            for chunk_index in 0..header.chunk_count {
                let frames = chunk_frames[chunk_index as usize] as usize;
                if !current.is_empty() && current_frames + frames > shard_frames {
                    groups.push(std::mem::take(&mut current));
                    current_frames = 0;
                }
                current.push(chunk_index);
                current_frames += frames;
            }
            if !current.is_empty() {
                groups.push(current);
            }
            groups
        }
    };
    let mut total_l1: u64 = 0;
    let mut total_shard: u64 = 0;
    let mut total_frames: u32 = 0;
    for (group_index, group) in groups.iter().enumerate() {
        let shard_dir = out_dir.join(format!("shard_{:05}", group_index));
        // 每个分片用**自己的种子**(同种子 ⇒ 同序;分片之间也各自可复现)。
        let shard_seed = seed.wrapping_add(group_index as u64);
        // 注意:重排给的是**组内位置**,L1 块号要再经 group[] 映射(否则组外的块会被读进来)。
        let order = if shuffle {
            shuffle_order(shard_seed, group.len() as u32)
        } else {
            (0..group.len() as u32).collect()
        };
        let mut l1_to_shard: BTreeMap<u32, u32> = BTreeMap::new();
        let mut shard_total: u64 = 0;
        let mut l1_total: u64 = 0;
        let mut hash_input: Vec<u8> = Vec::new();
        let mut frames_in_shard: u32 = 0;
        for (position, group_position) in order.iter().enumerate() {
            let l1_chunk_index = group[*group_position as usize];
            let l1_path = chunk_path(l1_dir, l1_chunk_index);
            let original = read_file_or_exit(&l1_path);
            let payload = compress(codec, &original);
            write_shard_chunk(
                &shard_chunk_path(&shard_dir, position as u32),
                position as u32,
                l1_chunk_index,
                shard_seed,
                codec,
                &original,
                &payload,
            )?;
            l1_to_shard.insert(l1_chunk_index, position as u32);
            frames_in_shard += chunk_frames[l1_chunk_index as usize];
            l1_total += original.len() as u64;
            shard_total += payload.len() as u64 + SHARD_CHUNK_HEADER_LEN as u64;
            hash_input.extend_from_slice(&payload);
        }
        // 分片索引 = 这一片所含的 L1 索引条目(块号换成 L2 位置)。
        let mut entries: Vec<IndexEntry> = Vec::new();
        let mut l1_entries: Vec<IndexEntry> = Vec::new();
        for entry in &index.entries {
            if !l1_to_shard.contains_key(&entry.chunk_index) {
                continue;
            }
            l1_entries.push(entry.clone());
            entries.push(IndexEntry {
                chunk_index: l1_to_shard.get(&entry.chunk_index).copied().unwrap_or(0),
                kind: entry.kind,
                step: entry.step,
                offset: entry.offset,
                len: entry.len,
                key: entry.key.clone(),
            });
        }
        let index_path = shard_dir.join("index/shard_index.bin");
        write_index_magic(&index_path, &mut entries, SHARD_INDEX_MAGIC)?;
        hash_input.extend_from_slice(&read_file_or_exit(&index_path));
        let shard_hash = sha256(&hash_input);
        // L1 侧的头与**这一片的索引**(原样)⇒ 分片自包含、可还原回 L1。
        let l1_copy = shard_dir.join("l1");
        fs::create_dir_all(l1_copy.join("index")).map_err(|err| io_error(&l1_copy, &err))?;
        fs::copy(l1_dir.join("header"), l1_copy.join("header"))
            .map_err(|err| io_error(&l1_copy.join("header"), &err))?;
        let mut l1_index_entries = l1_entries;
        write_index_magic(
            &l1_copy.join("index/global_index.bin"),
            &mut l1_index_entries,
            INDEX_MAGIC,
        )?;
        write_shard_header(
            &shard_dir.join("header"),
            codec,
            shard_seed,
            group.len() as u32,
            frames_in_shard,
            header.record_count,
            shuffle,
            frames_in_shard,
            group_index as u32,
            groups.len() as u32,
            by,
            l1_total,
            shard_total,
            &shard_hash,
            &header.schema_hash,
        )?;
        total_l1 += l1_total;
        total_shard += shard_total;
        total_frames += frames_in_shard;
        let ratio = if l1_total == 0 {
            0.0
        } else {
            (shard_total as f64) / (l1_total as f64)
        };
        println!(
            "分片 {}:块 {} · 帧 {} · codec {} · 种子 {} · 重排 {} · 体积 {} → {} 字节(比值 {:.4})· 目录 {}",
            group_index,
            group.len(),
            frames_in_shard,
            codec_info(codec).map(|c| c.0).unwrap_or("?"),
            shard_seed,
            if shuffle { "开" } else { "关" },
            l1_total,
            shard_total,
            ratio,
            shard_dir.display()
        );
    }
    let ratio = if total_l1 == 0 {
        0.0
    } else {
        (total_shard as f64) / (total_l1 as f64)
    };
    println!(
        "分片完成:{} 个分片 · 帧 {} · 切分策略 {} · 种子 {} · 总体 {} → {} 字节(压到原来的 {:.1}%)· 目录 {}",
        groups.len(),
        total_frames,
        match by {
            ShardBy::Whole => "whole",
            ShardBy::Frames => "frames",
        },
        seed,
        total_l1,
        total_shard,
        ratio * 100.0,
        out_dir.display()
    );
    Ok(())
}

/// 找出某个目录下的分片目录(给 `--out` 目录或单个分片目录都能用)。
fn shard_dirs(dir: &Path) -> Vec<PathBuf> {
    let mut out: Vec<PathBuf> = Vec::new();
    if let Ok(rd) = fs::read_dir(dir) {
        let mut entries: Vec<_> = rd.filter_map(|e| e.ok()).collect();
        entries.sort_by_key(|e| e.file_name());
        for e in entries {
            let p = e.path();
            if p.is_dir() && p.join("header").is_file() && p.join("index/shard_index.bin").is_file() {
                out.push(p);
            }
        }
    }
    if out.is_empty() && dir.join("header").is_file() {
        out.push(dir.to_path_buf());
    }
    out
}

/// L2 分片自检:逐块解压 + 校验;给了 L1 目录就**逐字节对照**。
fn verify_shard(shard_root: &Path, l1_dir: Option<&Path>) -> R<()> {
    let dirs = shard_dirs(shard_root);
    if dirs.is_empty() {
        return Err(StoreError::new(
            "SHARD_NO_SHARD",
            &shard_root.display().to_string(),
            "这里没有分片(既没有分片目录,自己也不是分片)",
            "先跑 --shard",
        ));
    }
    let mut total_original: u64 = 0;
    let mut total_payload: u64 = 0;
    let mut total_chunks = 0u32;
    let mut total_frames = 0u32;
    for dir in &dirs {
        let header = read_shard_header(&dir.join("header"))?;
        let codec_name = codec_info(header.codec).map(|c| c.0).unwrap_or("?");
        let mut hash_input: Vec<u8> = Vec::new();
        for position in 0..header.chunk_count {
            let path = shard_chunk_path(dir, position);
            let (shard_index, l1_index, _codec, _seed, original) = read_shard_chunk(&path)?;
            if shard_index != position {
                return Err(StoreError::new(
                    "SHARD_CHUNK_INDEX_MISMATCH",
                    &path.display().to_string(),
                    &format!("块头记的 L2 位置 {} 与文件名不符", shard_index),
                    "分片文件损坏;重跑 --shard",
                ));
            }
            let bytes = read_file_or_exit(&path);
            let payload_len = get_u64(&bytes, 32);
            total_original += original.len() as u64;
            total_payload += payload_len;
            total_chunks += 1;
            hash_input.extend_from_slice(&bytes[SHARD_CHUNK_HEADER_LEN..]);
            if let Some(l1) = l1_dir {
                let l1_path = chunk_path(l1, l1_index);
                let l1_bytes = read_file_or_exit(&l1_path);
                if l1_bytes != original {
                    let at = l1_bytes
                        .iter()
                        .zip(original.iter())
                        .position(|(a, b)| a != b)
                        .unwrap_or(0);
                    return Err(StoreError::new(
                        "SHARD_ROUNDTRIP_MISMATCH",
                        &l1_path.display().to_string(),
                        &format!("解压回来的内容与 L1 块在字节偏移 {} 不同", at),
                        "重跑 --shard",
                    ));
                }
            }
        }
        let shard_index_file = read_index_magic(&dir.join("index/shard_index.bin"), SHARD_INDEX_MAGIC)?;
        if let Some(l1) = l1_dir {
            let l1_index = read_index(&l1.join("index/global_index.bin"))?;
            let mut l1_keys: Vec<String> = l1_index.entries.iter().map(|e| e.key.clone()).collect();
            let mut shard_keys: Vec<String> =
                shard_index_file.entries.iter().map(|e| e.key.clone()).collect();
            l1_keys.sort();
            shard_keys.sort();
            if !shard_keys.iter().all(|k| l1_keys.contains(k)) {
                return Err(StoreError::new(
                    "SHARD_INDEX_KEY_MISMATCH",
                    &dir.join("index/shard_index.bin").display().to_string(),
                    "分片索引里有 L1 索引没有的键",
                    "重跑 --shard",
                ));
            }
        }
        hash_input.extend_from_slice(&read_file_or_exit(&dir.join("index/shard_index.bin")));
        if sha256(&hash_input)[..] != header.shard_hash[..] {
            return Err(StoreError::new(
                "SHARD_HASH_MISMATCH",
                &dir.join("header").display().to_string(),
                "分片哈希对不上(块或索引被改动)",
                "重跑 --shard",
            ));
        }
        total_frames += header.frame_count;
        println!(
            "分片自检通过:{} · 块 {} · 帧 {} · codec {} · 种子 {} · 重排 {}",
            dir.display(),
            header.chunk_count,
            header.frame_count,
            codec_name,
            header.seed,
            if header.shuffle { "开" } else { "关" }
        );
    }
    let ratio = if total_original == 0 {
        0.0
    } else {
        (total_payload as f64) / (total_original as f64)
    };
    println!(
        "合计:分片 {} · 块 {} · 帧 {} · 解压后 {} 字节 · 压缩后 {} 字节 · 比值 {:.4}(压到原来的 {:.1}%)",
        dirs.len(),
        total_chunks,
        total_frames,
        total_original,
        total_payload,
        ratio,
        ratio * 100.0
    );
    if l1_dir.is_some() {
        println!("对照:每个块解压后与 L1 块**逐字节相等**;分片索引的键都在 L1 索引里");
    }
    Ok(())
}

/// **训练侧按样本取**:定位 key ⇒ 找到它所在的 L2 块 ⇒ **只解压那一个块** ⇒ 写出该样本的帧体。
fn get_shard(shard_root: &Path, key: &str, out_path: Option<&Path>) -> R<()> {
    let dirs = shard_dirs(shard_root);
    if dirs.is_empty() {
        return Err(StoreError::new(
            "SHARD_NO_SHARD",
            &shard_root.display().to_string(),
            "这里没有分片",
            "先跑 --shard",
        ));
    }
    let mut found: Option<(PathBuf, IndexEntry, u32)> = None;
    let mut scanned = 0usize;
    for dir in &dirs {
        let index = read_index_magic(&dir.join("index/shard_index.bin"), SHARD_INDEX_MAGIC)?;
        scanned += index.entries.len();
        if let Some(entry) = index.entries.iter().find(|e| e.key == key) {
            let header = read_shard_header(&dir.join("header"))?;
            found = Some((dir.clone(), entry.clone(), header.chunk_count));
            break;
        }
    }
    let (dir, entry, chunk_count) = found.ok_or_else(|| {
        StoreError::new(
            "SHARD_KEY_NOT_FOUND",
            &shard_root.display().to_string(),
            &format!("分片里没有这个键:{key}"),
            "看索引里的可用键",
        )
    })?;
    // **只解压需要的这一个块**。
    let path = shard_chunk_path(&dir, entry.chunk_index);
    let (_shard_index, _l1_index, _codec, _seed, original) = read_shard_chunk(&path)?;
    let at = entry.offset as usize;
    let end = at + entry.len as usize;
    if end > original.len() {
        return Err(StoreError::new(
            "SHARD_ENTRY_OUT_OF_RANGE",
            &dir.display().to_string(),
            &format!("键 {key} 的位置越界(offset={} len={})", entry.offset, entry.len),
            "分片文件损坏;重跑 --shard",
        ));
    }
    let bytes = &original[at..end];
    match out_path {
        Some(path) => {
            if let Some(parent) = path.parent() {
                if !parent.as_os_str().is_empty() {
                    fs::create_dir_all(parent).map_err(|err| io_error(parent, &err))?;
                }
            }
            fs::write(path, bytes).map_err(|err| io_error(path, &err))?;
            println!(
                "取到:key={key} · 分片 {} · 块 {} · **读了 1 个块**(跳过本分片其余 {} 个块)· 字节 {} · 写出 {}",
                dir.display(),
                entry.chunk_index,
                chunk_count.saturating_sub(1),
                bytes.len(),
                path.display()
            );
            println!(
                "读了:索引 {} 字节(索引不是数据)+ 块头 {} 字节 + 样本 {} 字节 = {} 字节",
                scanned * 40,
                SHARD_CHUNK_HEADER_LEN,
                bytes.len(),
                SHARD_CHUNK_HEADER_LEN + bytes.len()
            );
        }
        None => {
            println!(
                "取到:key={key} · 分片 {} · 块 {} · **读了 1 个块**(跳过本分片其余 {} 个块)· 字节 {}",
                dir.display(),
                entry.chunk_index,
                chunk_count.saturating_sub(1),
                bytes.len()
            );
        }
    }
    Ok(())
}


// ---------------------------------------------------------------------------
// 样本清单导出(训练侧)
// ---------------------------------------------------------------------------
//
// ★ **为什么要有它**(SP-57):训练侧要按样本取,还要知道"**这个样本是在什么观测条件下拍的**"。
//   同一段运动,在 1600×1200 下每对相邻帧都不同,在 320×240 下只有一部分不同
//   —— 因为**1 像素代表多少米**差了好几倍(SP-54b 的 `pixel_scale_m`)。
//   ⇒ 清单里**每条样本都带分辨率与像素尺度** ⇒ "采样不足"不会被模型学成"没有变化"(B-11 同族)。
// ★ **确定性**:键序固定 · 按 key 排序 · 没有墙钟 ⇒ 同一状态导出两次**逐字节相同**。
// ★ **格式**:JSON Lines(一行一个样本)。

/// 块里的**清单级元数据**(subkind = 1)⇒ 里面有 `provenance`(含 `pixel_scale_m`)。
fn chunk_store_meta(view: &ChunkView) -> Option<Json> {
    for (offset, len, kind, _step) in &view.records {
        if *kind != KIND_META || (*len as usize) < 6 {
            continue;
        }
        let at = *offset as usize;
        if at + *len as usize > view.bytes.len() {
            continue;
        }
        let payload = &view.bytes[at..at + *len as usize];
        let subkind = get_u8(payload, 1);
        let json_len = get_u32(payload, 2) as usize;
        if subkind != 1 || 6 + json_len > payload.len() {
            continue;
        }
        let text = String::from_utf8_lossy(&payload[6..6 + json_len]).to_string();
        if let Ok(value) = json::parse(&text) {
            return Some(value);
        }
    }
    None
}

/// 两段字节里**不同的字节数**(以帧体为准)。
fn count_differing(a: &[u8], b: &[u8]) -> usize {
    let n = a.len().min(b.len());
    let mut count = a.len().abs_diff(b.len());
    for i in 0..n {
        if a[i] != b[i] {
            count += 1;
        }
    }
    count
}

/// 一条样本(一行 JSON)。
fn sample_json(
    row: &FrameRow,
    scale: Option<f64>,
    kind: &str,
    container: &str,
    chunk: u32,
    l1_chunk: Option<u32>,
) -> Json {
    let mut location = jobj! {
        "kind" => Json::from_str(kind),
        "container" => Json::from_str(container),
        "chunk" => Json::from_i64(chunk as i64),
        "offset" => Json::from_i64(row.offset as i64),
        "len" => Json::from_i64(row.total_len as i64),
        "rgb_len" => Json::from_i64(row.rgb_len as i64),
        "mask_len" => Json::from_i64(row.mask_len as i64),
    };
    if let Some(l1) = l1_chunk {
        location.set("l1_chunk", Json::from_i64(l1 as i64));
    }
    jobj! {
        // 取样用的键(与 --get / --get-shard 一致)
        "key" => Json::from_str(&format!("frame:{:08}", row.index)),
        "frame_index" => Json::from_i64(row.index as i64),
        "step" => Json::from_i64(row.step),
        "timestamp" => Json::from_f64(row.timestamp),
        "width" => Json::from_i64(row.width as i64),
        "height" => Json::from_i64(row.height as i64),
        "channels" => Json::from_i64(row.channels as i64),
        "bytes_per_channel" => Json::from_i64(row.bytes_per_channel as i64),
        "pixel_format" => Json::from_str(&row.pixel_format),
        "camera_id" => Json::from_str(&row.camera_id),
        // ★ 观测尺度(SP-57):这一条样本是在什么观测条件下拍的
        "pixel_scale_m" => match scale {
            Some(v) => Json::from_f64(v),
            None => Json::Null,
        },
        "location" => location,
    }
}

/// 一条样本(算可见性之前的底稿)。
struct SampleRow {
    /// 清单条目(不含可见性字段)。
    base: Json,
    camera_id: String,
    width: u32,
    height: u32,
    /// 帧体的两段:rgb 段与 mask 段。
    rgb: Vec<u8>,
    mask: Vec<u8>,
}

/// 导出样本清单(L1 存储或 L2 分片目录都能导)。
fn export_samples(dir: &Path, out_file: &Path) -> R<()> {
    let mut rows: Vec<SampleRow> = Vec::new();
    let mut scale: Option<f64> = None;
    let is_l1 = dir.join("chunks").is_dir() && dir.join("index/global_index.bin").is_file();
    if is_l1 {
        let header = read_header(&dir.join("header"))?;
        for chunk_index in 0..header.chunk_count {
            let view = read_chunk(&chunk_path(dir, chunk_index), true)?;
            if scale.is_none() {
                if let Some(meta) = chunk_store_meta(&view) {
                    scale = meta
                        .get("provenance")
                        .and_then(|p| p.get("pixel_scale_m"))
                        .and_then(|v| v.as_f64());
                }
            }
            for row in &view.frames {
                let at = row.offset as usize;
                let total = row.total_len as usize;
                if at + total > view.bytes.len() {
                    return Err(StoreError::new(
                        "FRAME_OUT_OF_RANGE",
                        &format!("chunk={chunk_index}, frame={}", row.index),
                        "帧表里的 offset/len 越界",
                        "重跑打包",
                    ));
                }
                let rgb_len = row.rgb_len as usize;
                let bytes = &view.bytes[at..at + total];
                rows.push(SampleRow {
                    base: sample_json(row, scale, "l1", ".", chunk_index, None),
                    camera_id: row.camera_id.clone(),
                    width: row.width,
                    height: row.height,
                    rgb: bytes[..rgb_len].to_vec(),
                    mask: bytes[rgb_len..].to_vec(),
                });
            }
        }
    } else {
        let dirs = shard_dirs(dir);
        if dirs.is_empty() {
            return Err(StoreError::new(
                "SAMPLES_NO_STORE",
                &dir.display().to_string(),
                "这里既不是 L1 存储也不是 L2 分片目录",
                "先跑 --in/--out 或 --shard",
            ));
        }
        for shard_dir in dirs {
            let header = read_shard_header(&shard_dir.join("header"))?;
            for position in 0..header.chunk_count {
                let path = shard_chunk_path(&shard_dir, position);
                let (_shard_index, l1_index, _codec, _seed, original) = read_shard_chunk(&path)?;
                let view = parse_chunk_bytes(original, false, path.display().to_string())?;
                if scale.is_none() {
                    if let Some(meta) = chunk_store_meta(&view) {
                        scale = meta
                            .get("provenance")
                            .and_then(|p| p.get("pixel_scale_m"))
                            .and_then(|v| v.as_f64());
                    }
                }
                for row in &view.frames {
                    // container 写成**相对分片根目录**的名字 ⇒ 清单与"在哪儿"无关(可移植)。
                    let container = shard_dir
                        .strip_prefix(dir)
                        .map(|p| p.to_string_lossy().replace('\\', "/"))
                        .unwrap_or_else(|_| shard_dir.file_name().unwrap().to_string_lossy().to_string());
                    let at = row.offset as usize;
                    let total = row.total_len as usize;
                    if at + total > view.bytes.len() {
                        return Err(StoreError::new(
                            "FRAME_OUT_OF_RANGE",
                            &format!("shard chunk={position}, frame={}", row.index),
                            "帧表里的 offset/len 越界",
                            "重跑 --shard",
                        ));
                    }
                    let rgb_len = row.rgb_len as usize;
                    let bytes = &view.bytes[at..at + total];
                    rows.push(SampleRow {
                        base: sample_json(row, scale, "l2", &container, position, Some(l1_index)),
                        camera_id: row.camera_id.clone(),
                        width: row.width,
                        height: row.height,
                        rgb: bytes[..rgb_len].to_vec(),
                        mask: bytes[rgb_len..].to_vec(),
                    });
                }
            }
        }
    }
    // 按 key 排序 ⇒ 确定性(相邻关系由排序决定 ⇒ 稳定)。
    rows.sort_by(|a, b| {
        let ka = a.base.get("key").and_then(|v| v.as_str()).unwrap_or("");
        let kb = b.base.get("key").and_then(|v| v.as_str()).unwrap_or("");
        ka.cmp(kb)
    });
    // ★ **可见性**(SP-58):以**帧体**为准(逐字节比)⇒ **不以位移猜**(C16 的教训)。
    //   "上一个样本" = 排序后**同一相机 + 同一分辨率**的前一个;没有 ⇒ `identical_to_prev = false`
    //   且 `diff_bytes = null`(= "没有可比的前帧",**不是** "与前一帧相同")。
    let mut previous: BTreeMap<(String, u32, u32), (Vec<u8>, Vec<u8>)> = BTreeMap::new();
    let mut samples: Vec<Json> = Vec::with_capacity(rows.len());
    for row in &rows {
        let group = (row.camera_id.clone(), row.width, row.height);
        let mut sample = row.base.clone();
        match previous.get(&group) {
            None => {
                sample.set("identical_to_prev", Json::Bool(false));
                sample.set("diff_bytes", Json::Null);
                sample.set("diff_bytes_rgb", Json::Null);
                sample.set("diff_bytes_mask", Json::Null);
            }
            Some((prev_rgb, prev_mask)) => {
                let diff_rgb = count_differing(prev_rgb, &row.rgb);
                let diff_mask = count_differing(prev_mask, &row.mask);
                let total = diff_rgb + diff_mask;
                sample.set("identical_to_prev", Json::Bool(total == 0));
                sample.set("diff_bytes", Json::from_i64(total as i64));
                sample.set("diff_bytes_rgb", Json::from_i64(diff_rgb as i64));
                sample.set("diff_bytes_mask", Json::from_i64(diff_mask as i64));
            }
        }
        previous.insert(group, (row.rgb.clone(), row.mask.clone()));
        samples.push(sample);
    }
    let mut text = String::new();
    for sample in &samples {
        text.push_str(&json::to_string(sample));
        text.push('\n');
    }
    if let Some(parent) = out_file.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent).map_err(|err| io_error(parent, &err))?;
        }
    }
    fs::write(out_file, text.as_bytes()).map_err(|err| io_error(out_file, &err))?;
    let identical_count = samples
        .iter()
        .filter(|s| s.get("identical_to_prev").and_then(|v| v.as_bool()) == Some(true))
        .count();
    println!(
        "样本清单:{} 条 · 来源 {} · 观测尺度 {} · 与前一帧逐字节相同 {} 条 · 清单 {}",
        samples.len(),
        if is_l1 { "L1 存储" } else { "L2 分片" },
        match scale {
            Some(v) => format!("{:.9} m/像素", v),
            None => "**缺失**(清单里的 pixel_scale_m 为 null)".to_string(),
        },
        identical_count,
        out_file.display()
    );
    Ok(())
}

// ---------------------------------------------------------------------------
// CLI
// ---------------------------------------------------------------------------

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() {
        usage_error("没有参数");
    }
    if args.iter().any(|a| a == "--help" || a == "-h") {
        println!("{}", usage_text());
        return;
    }

    let mut input_dir: Option<PathBuf> = None;
    let mut out_dir: Option<PathBuf> = None;
    let mut verify_dir: Option<PathBuf> = None;
    let mut verify_chunk_path: Option<PathBuf> = None;
    let mut restore_dir: Option<PathBuf> = None;
    let mut get_dir: Option<PathBuf> = None;
    let mut get_key: Option<String> = None;
    let mut get_out: Option<PathBuf> = None;
    let mut frames: Option<usize> = None;
    let mut shard_dir: Option<PathBuf> = None;
    let mut verify_shard_dir: Option<PathBuf> = None;
    let mut seed: u64 = 0;
    let mut codec: u8 = CODEC_RLE;
    let mut shuffle: bool = true;
    let mut shard_by: ShardBy = ShardBy::Whole;
    let mut shard_frames: usize = 1024;
    let mut get_shard_dir: Option<PathBuf> = None;
    let mut samples_dir: Option<PathBuf> = None;
    let mut chunk_frames: usize = DEFAULT_CHUNK_FRAMES;
    let mut volatile: Vec<String> = Vec::new();

    let mut index = 0usize;
    while index < args.len() {
        let arg = args[index].as_str();
        let mut next = |name: &str| -> String {
            index += 1;
            if index >= args.len() {
                usage_error(&format!("{name} 缺参数"));
            }
            args[index].clone()
        };
        match arg {
            "--in" => input_dir = Some(PathBuf::from(next("--in"))),
            "--out" => out_dir = Some(PathBuf::from(next("--out"))),
            "--verify" => verify_dir = Some(PathBuf::from(next("--verify"))),
            "--verify-chunk" => verify_chunk_path = Some(PathBuf::from(next("--verify-chunk"))),
            "--restore" => restore_dir = Some(PathBuf::from(next("--restore"))),
            "--get" => get_dir = Some(PathBuf::from(next("--get"))),
            "--key" => get_key = Some(next("--key")),
            "--get-out" => get_out = Some(PathBuf::from(next("--get-out"))),
            "--frames" => {
                let text = next("--frames");
                frames = Some(text.parse::<usize>().unwrap_or_else(|_| {
                    usage_error("--frames 要一个非负整数");
                }));
            }
            "--chunk-frames" => {
                let text = next("--chunk-frames");
                chunk_frames = text.parse::<usize>().unwrap_or_else(|_| {
                    usage_error("--chunk-frames 要一个正整数");
                });
                if chunk_frames == 0 {
                    usage_error("--chunk-frames 必须是正整数");
                }
            }
            "--drop-volatile" => volatile.push(next("--drop-volatile")),
            "--shard" => shard_dir = Some(PathBuf::from(next("--shard"))),
            "--verify-shard" => verify_shard_dir = Some(PathBuf::from(next("--verify-shard"))),
            "--seed" => {
                let text = next("--seed");
                seed = text.parse::<u64>().unwrap_or_else(|_| {
                    usage_error("--seed 要一个非负整数");
                });
            }
            "--codec" => {
                let text = next("--codec");
                codec = codec_by_name(&text).unwrap_or_else(|| {
                    usage_error("--codec 只认 none / rle");
                });
            }
            "--shuffle" => shuffle = true,
            "--shard-by" => {
                let text = next("--shard-by");
                shard_by = shard_by_name(&text).unwrap_or_else(|| {
                    usage_error("--shard-by 只认 whole / frames");
                });
            }
            "--shard-frames" => {
                let text = next("--shard-frames");
                shard_frames = text.parse::<usize>().unwrap_or_else(|_| {
                    usage_error("--shard-frames 要一个正整数");
                });
                if shard_frames == 0 {
                    usage_error("--shard-frames 必须是正整数");
                }
            }
            "--get-shard" => get_shard_dir = Some(PathBuf::from(next("--get-shard"))),
            "--samples" => samples_dir = Some(PathBuf::from(next("--samples"))),
            "--no-shuffle" => shuffle = false,
            other => usage_error(&format!("不认识的参数:{other}")),
        }
        index += 1;
    }

    let result: R<()> = if let Some(dir) = samples_dir {
        let output = out_dir
            .clone()
            .or_else(|| get_out.clone())
            .unwrap_or_else(|| usage_error("--samples 需要 --out <清单文件>"));
        export_samples(&dir, &output)
    } else if let Some(dir) = get_shard_dir {
        let key = get_key.clone().unwrap_or_else(|| usage_error("--get-shard 需要 --key <键>"));
        let target = out_dir
            .clone()
            .or_else(|| get_out.clone())
            .unwrap_or_else(|| usage_error("--get-shard 需要 --out <文件>"));
        get_shard(&dir, &key, Some(&target))
    } else if let Some(dir) = verify_shard_dir {
        verify_shard(&dir, input_dir.as_deref())
    } else if let Some(dir) = shard_dir {
        let output = out_dir.clone().unwrap_or_else(|| usage_error("--shard 需要 --out <分片目录>"));
        shard(&dir, &output, seed, codec, shuffle, shard_by, shard_frames)
    } else if let Some(dir) = restore_dir {
        let output = out_dir.clone().unwrap_or_else(|| usage_error("--restore 需要 --out <帧目录>"));
        restore(&dir, &output)
    } else if let Some(path) = verify_chunk_path {
        verify_chunk(&path)
    } else if let Some(dir) = verify_dir {
        verify(&dir, input_dir.as_deref())
    } else if let (Some(dir), Some(key)) = (get_dir, get_key) {
        get_frame(&dir, &key, get_out.as_deref())
    } else if let (Some(input), Some(output)) = (input_dir, out_dir) {
        pack(&input, &output, frames, chunk_frames, &volatile)
    } else {
        usage_error(
            "要么 --in/--out,要么 --verify,要么 --restore/--out,要么 --verify-chunk,要么 --get/--key,要么 --shard/--out,要么 --verify-shard,要么 --get-shard/--key/--out,要么 --samples/--out",
        );
    };

    match result {
        Ok(()) => {}
        Err(err) => {
            err.print();
            std::process::exit(1);
        }
    }
}
