//! **样本质量闸门**:读样本清单 ⇒ 按"这一帧相对上一帧有没有可见变化"判定每条样本 ⇒
//! 按策略产出**采样序列**。
//!
//! ★ **为什么要有它**(SP-58 · B-13):同一段运动,在高分辨率下每对相邻帧都不同,
//!   在低分辨率下可能只有一部分不同 —— 因为**1 像素代表多少米**差了好几倍。
//!   ⇒ 训练侧若不知道这个,就会把"**采样不足**"当成"**没有变化**"。
//!   ⇒ 清单里带了 `identical_to_prev` / `diff_bytes`(以**帧体**为准,逐字节比),
//!   这个工具把那条信息**用起来**:不可见的样本**降权**或**丢掉**。
//!
//! ★ **不许静默丢**(B-13):被丢掉的样本**数与 key 都留痕**(报告文件 + 标准输出)。
//!   "看不见"**不等于**"没有" —— 框架负责"这个信息拿得到";丢不丢、怎么加权是训练侧的选择。
//!
//! ★ **这不是训练器**:只做**数据闸门** —— 不引入任何模型 / 学习 / 优化。
//!
//! ★ **确定性**:同一份清单 + 同一策略 + 同一种子 ⇒ 输出**逐字节相同**。
//!
//! ## 用法
//!
//! ```text
//! sample_gate --samples <清单.jsonl> --out <采样序列.jsonl>
//!              [--policy keep|downweight|drop] [--threshold <字节>] [--min-weight <权重>]
//!              [--seed <种子>] [--shuffle] [--report <报告.json>]
//! ```
//!
//! | 参数 | 口径 |
//! |---|---|
//! | `--policy keep` | 全部保留,权重 1;不可见的**保留**并在 `reason` 里写明 |
//! | `--policy downweight` | 不可见的样本权重 = `--min-weight`(缺省 **0.1**),可见的 = 1 |
//! | `--policy drop` | 不可见的样本**丢掉** ⇒ 但**必须留痕**(报告里的 `dropped` 与 `dropped_keys`) |
//! | `--threshold <字节>` | 变化**小于等于**这个数 ⇒ 判"不可见"(缺省 0 ⇒ 只有逐字节完全相同才算不可见) |
//! | `--min-weight <权重>` | `downweight` 档里不可见样本的权重(缺省 0.1) |
//! | `--seed <种子>` | 只在 `--shuffle` 时用(按种子打乱采样顺序 ⇒ 同种子同序) |
//!
//! 退出码:`0` 正常 · `1` 输入有问题 · `2` 用法错。

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

use simspace_kernel::json::{self, Json};
use simspace_kernel::sha256::sha256;

const USAGE: &str = "\
用法:
  sample_gate --samples <清单.jsonl> --out <采样序列.jsonl>
              [--policy keep|downweight|drop] [--threshold <字节>] [--min-weight <权重>]
              [--seed <种子>] [--shuffle] [--report <报告.json>]

做什么:
  读样本清单 ⇒ 按 `identical_to_prev` / `diff_bytes` 判每条样本的**可见性**
  ⇒ 按策略产出采样序列(每条:key · weight · reason)。
  **被丢掉的样本一定留痕**(报告里的 dropped 与 dropped_keys + 标准输出),不许静默丢。

三种策略:
  keep       全部保留,权重 1;不可见的在 reason 里写明(不可见但保留)
  downweight 不可见的权重 = --min-weight(缺省 0.1),可见的 = 1
  drop       不可见的丢掉(留痕:报告里的 dropped / dropped_keys)

可见性口径:
  diff_bytes = null   ⇒ **不可判定**(没有可比的前帧:同一相机 + 同一分辨率下的第一条)
  diff_bytes ≤ 阈值   ⇒ **不可见**(变化太小,采样不足)
  否则                ⇒ **可见**

退出码:
  0 正常 · 1 输入有问题 · 2 用法错
";

/// 一条样本的可见性。
#[derive(Clone, Copy, PartialEq)]
enum Visible {
    /// 有可比的前帧,且变化超过门槛。
    Yes,
    /// 有可比的前帧,但变化 ≤ 门槛(采样不足 ⇒ 可能"看不见")。
    No,
    /// 没有可比的前帧(同相机 + 同分辨率下的第一条)⇒ **不可判定**。
    Unknown,
}

impl Visible {
    fn label(self) -> &'static str {
        match self {
            Visible::Yes => "可见",
            Visible::No => "不可见",
            Visible::Unknown => "不可判定",
        }
    }
}

#[derive(Clone)]
struct Sample {
    key: String,
    visible: Visible,
    diff_bytes: Option<i64>,
}

fn usage_error(message: &str) -> ! {
    eprintln!("用法错:{message}");
    eprintln!("{USAGE}");
    std::process::exit(2);
}

fn read_manifest(path: &Path) -> Result<Vec<Sample>, String> {
    let text = fs::read_to_string(path)
        .map_err(|err| format!("读不到样本清单 {}:{err}", path.display()))?;
    let mut out = Vec::new();
    for (index, line) in text.lines().enumerate() {
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let value = json::parse(trimmed)
            .map_err(|err| format!("清单第 {} 行不是合法 JSON:{err}", index + 1))?;
        let key = value
            .get("key")
            .and_then(|v| v.as_str())
            .ok_or_else(|| format!("清单第 {} 行没有 `key`", index + 1))?
            .to_string();
        // 可见性:以清单里的 `diff_bytes` 为准(null ⇒ 没有可比的前帧)。
        let diff_bytes = value.get("diff_bytes").and_then(|v| v.as_i64());
        let identical = value
            .get("identical_to_prev")
            .and_then(|v| v.as_bool())
            .unwrap_or(false);
        let visible = match diff_bytes {
            None => Visible::Unknown,
            Some(0) if identical => Visible::No,
            Some(_) => Visible::Yes,
        };
        out.push(Sample { key, visible, diff_bytes });
    }
    Ok(out)
}

/// 同种子同序的确定性打乱(按 sha256(种子 ‖ key) 升序)。
fn shuffled(samples: &[Sample], seed: u64) -> Vec<Sample> {
    let mut keyed: Vec<(Vec<u8>, Sample)> = Vec::with_capacity(samples.len());
    for sample in samples {
        let mut buf: Vec<u8> = Vec::new();
        buf.extend_from_slice(&seed.to_le_bytes());
        buf.extend_from_slice(sample.key.as_bytes());
        keyed.push((sha256(&buf).to_vec(), sample.clone()));
    }
    keyed.sort_by(|a, b| a.0.cmp(&b.0).then(a.1.key.cmp(&b.1.key)));
    keyed.into_iter().map(|(_, s)| s).collect()
}

fn main() -> std::process::ExitCode {
    let mut samples_path: Option<PathBuf> = None;
    let mut out_path: Option<PathBuf> = None;
    let mut report_path: Option<PathBuf> = None;
    let mut policy = String::from("downweight");
    let mut threshold: i64 = 0;
    let mut min_weight: f64 = 0.1;
    let mut seed: u64 = 0;
    let mut do_shuffle = false;

    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.iter().any(|a| a == "--help" || a == "-h") {
        println!("{USAGE}");
        return std::process::ExitCode::SUCCESS;
    }
    let mut index = 0usize;
    while index < args.len() {
        let arg = args[index].as_str();
        let mut next = |name: &str| -> String {
            index += 1;
            match args.get(index) {
                Some(value) => value.clone(),
                None => usage_error(&format!("{name} 缺参数")),
            }
        };
        match arg {
            "--samples" => samples_path = Some(PathBuf::from(next("--samples"))),
            "--out" => out_path = Some(PathBuf::from(next("--out"))),
            "--report" => report_path = Some(PathBuf::from(next("--report"))),
            "--policy" => policy = next("--policy"),
            "--threshold" => {
                let text = next("--threshold");
                threshold = text
                    .parse::<i64>()
                    .unwrap_or_else(|_| usage_error("--threshold 要一个非负整数"));
            }
            "--min-weight" => {
                let text = next("--min-weight");
                min_weight = text
                    .parse::<f64>()
                    .unwrap_or_else(|_| usage_error("--min-weight 要一个数"));
            }
            "--seed" => {
                let text = next("--seed");
                seed = text
                    .parse::<u64>()
                    .unwrap_or_else(|_| usage_error("--seed 要一个非负整数"));
            }
            "--shuffle" => do_shuffle = true,
            other => usage_error(&format!("不认识的参数:{other}")),
        }
        index += 1;
    }
    if !matches!(policy.as_str(), "keep" | "downweight" | "drop") {
        usage_error("--policy 只认 keep / downweight / drop");
    }
    let samples_path = match samples_path {
        Some(path) => path,
        None => usage_error("需要 --samples <清单.jsonl>"),
    };
    let out_path = match out_path {
        Some(path) => path,
        None => usage_error("需要 --out <采样序列.jsonl>"),
    };

    let mut samples = match read_manifest(&samples_path) {
        Ok(list) => list,
        Err(err) => {
            eprintln!("⛔ {err}");
            return std::process::ExitCode::from(1);
        }
    };
    // 门槛:变化 ≤ 阈值 ⇒ 不可见。
    let threshold = threshold.max(0);
    for sample in &mut samples {
        if let Some(diff) = sample.diff_bytes {
            if diff <= threshold {
                sample.visible = Visible::No;
            }
        }
    }
    if do_shuffle {
        samples = shuffled(&samples, seed);
    }

    let mut kept: Vec<Json> = Vec::new();
    let mut dropped_keys: Vec<String> = Vec::new();
    let mut n_visible = 0usize;
    let mut n_invisible = 0usize;
    let mut n_unknown = 0usize;
    for sample in &samples {
        match sample.visible {
            Visible::Yes => n_visible += 1,
            Visible::No => n_invisible += 1,
            Visible::Unknown => n_unknown += 1,
        }
        let (keep, weight, reason) = match (sample.visible, policy.as_str()) {
            (Visible::No, "drop") => {
                dropped_keys.push(sample.key.clone());
                continue;
            }
            (Visible::Yes, _) => (
                true,
                1.0,
                format!(
                    "可见:与上一帧(同相机 · 同分辨率)差 {} 字节 ⇒ 保留,权重 1",
                    sample.diff_bytes.unwrap_or(0)
                ),
            ),
            (Visible::No, "downweight") => (
                true,
                min_weight,
                format!(
                    "不可见:与上一帧差 {} 字节(≤ 门槛 {threshold})⇒ 采样不足,**降权**到 {min_weight}(不是丢弃:看不见不等于没有)",
                    sample.diff_bytes.unwrap_or(0)
                ),
            ),
            (Visible::No, _) => (
                true,
                1.0,
                format!(
                    "不可见:与上一帧差 {} 字节(≤ 门槛 {threshold})⇒ **保留**并写明(看不见不等于没有)",
                    sample.diff_bytes.unwrap_or(0)
                ),
            ),
            (Visible::Unknown, _) => (
                true,
                1.0,
                String::from("不可判定:没有可比的前帧(同相机 · 同分辨率下的第一条)⇒ 保留,权重 1"),
            ),
        };
        let _ = keep;
        let mut item = Json::obj();
        item.set("key", Json::from_str(&sample.key));
        item.set(
            "visible",
            match sample.visible {
                Visible::Yes => Json::Bool(true),
                Visible::No => Json::Bool(false),
                Visible::Unknown => Json::Null,
            },
        );
        item.set(
            "diff_bytes",
            match sample.diff_bytes {
                Some(v) => Json::from_i64(v),
                None => Json::Null,
            },
        );
        item.set("weight", Json::from_f64(weight));
        item.set("reason", Json::from_str(&reason));
        kept.push(item);
    }

    let mut text = String::new();
    for item in &kept {
        text.push_str(&json::to_string(item));
        text.push('\n');
    }
    if let Some(parent) = out_path.parent() {
        if !parent.as_os_str().is_empty() {
            if let Err(err) = fs::create_dir_all(parent) {
                eprintln!("⛔ 建 {} 失败:{err}", parent.display());
                return std::process::ExitCode::from(1);
            }
        }
    }
    if let Err(err) = fs::write(&out_path, text.as_bytes()) {
        eprintln!("⛔ 写 {} 失败:{err}", out_path.display());
        return std::process::ExitCode::from(1);
    }

    // 报告:被丢的样本**数与 key**都在里面(不许静默丢)。
    let mut report = Json::obj();
    report.set("tool", Json::from_str("sample_gate"));
    report.set("policy", Json::from_str(&policy));
    report.set("threshold", Json::from_i64(threshold));
    report.set("min_weight", Json::from_f64(min_weight));
    report.set("seed", Json::from_i64(seed as i64));
    report.set("shuffle", Json::Bool(do_shuffle));
    report.set("total", Json::from_i64(samples.len() as i64));
    report.set("kept", Json::from_i64(kept.len() as i64));
    report.set("dropped", Json::from_i64(dropped_keys.len() as i64));
    report.set(
        "dropped_keys",
        Json::arr(dropped_keys.iter().map(|k| Json::from_str(k)).collect()),
    );
    let mut classes = BTreeMap::new();
    classes.insert("visible", n_visible);
    classes.insert("invisible", n_invisible);
    classes.insert("unknown", n_unknown);
    let mut class_json = Json::obj();
    class_json.set("visible", Json::from_i64(n_visible as i64));
    class_json.set("invisible", Json::from_i64(n_invisible as i64));
    class_json.set("unknown", Json::from_i64(n_unknown as i64));
    report.set("classes", class_json);
    let report_text = json::to_string_pretty(&report);
    if let Some(path) = &report_path {
        if let Some(parent) = path.parent() {
            if !parent.as_os_str().is_empty() {
                let _ = fs::create_dir_all(parent);
            }
        }
        if let Err(err) = fs::write(path, format!("{report_text}\n")) {
            eprintln!("⛔ 写报告 {} 失败:{err}", path.display());
            return std::process::ExitCode::from(1);
        }
    }

    println!(
        "闸门:策略 {} · 门槛 {} 字节 · 最小权重 {} · 种子 {} · 打乱 {}",
        policy,
        threshold,
        min_weight,
        seed,
        if do_shuffle { "开" } else { "关" }
    );
    println!(
        "样本 {} 条:可见 {} · 不可见 {} · 不可判定 {}",
        samples.len(),
        n_visible,
        n_invisible,
        n_unknown
    );
    println!(
        "产出:保留 {} 条 ⇒ 采样序列 {} · **丢掉 {} 条**(留痕:报告里的 dropped / dropped_keys)",
        kept.len(),
        out_path.display(),
        dropped_keys.len()
    );
    if !dropped_keys.is_empty() {
        println!("被丢掉的样本 key:{}", dropped_keys.join(" · "));
    }
    match &report_path {
        Some(path) => println!("报告:{}", path.display()),
        None => println!("报告(未指定 --report,故打到标准输出):\n{report_text}"),
    }
    std::process::ExitCode::SUCCESS
}
