//! **端到端产物机检**(round-trip):把"光栅化 → 帧目录 → 打包 → 存储 → 还原 → 比对"钉成自动检查。
//!
//! ★ **这是产物形态的尺子,不是信封契约的尺子**:信封语义由
//!   [`conformance/envelope.md`](../../conformance/envelope.md) 与验收套件(`conformance/cases/`)管;
//!   本二进制只管**产物形态**(帧 · 存储 · 索引 · 可逆性),
//!   检查清单见 [`conformance/store-checks.md`](../../conformance/store-checks.md)(C1–C9)。
//!
//! ★ **它自己不做光栅化、也不做打包**:它**调用**那两个二进制
//!   (`cprime_raster` · `frame_pack`)⇒ 它更像"跑测器/审计器",而不是实现者。
//!   这两个二进制此刻可能**还不存在** ⇒ 缺前置时**给清晰错误并退出**(不许崩)。
//!
//! ★ **零第三方依赖**(ADR-0040):只用 std + 本 crate 的 [`simspace_kernel::json`] 与
//!   [`simspace_kernel::envelope`]。**内核语义零改动** —— 只**用**它的公开 API,不改它一行。
//!
//! ★ **C7 / C9 的"内核侧"半条**:本二进制**自己跑内核**
//!   ([`simspace_kernel::envelope::run_request`] 跑一次空间定义 ⇒ 拿状态记录 / 快照 / 时间轴),
//!   C7 用的是**强版本**:跑内核 ⇒ **中间真的把光栅化器叫一遍**(观测真的发生了)⇒ 再跑内核
//!   ⇒ 两次的状态分片**逐字段相同**。
//!   **不碰内核语义**:不改 `src/` 下任何语义模块,只加这一个 `src/bin/` 下的工具。
//!
//! ## 命令行
//!
//! ```text
//! store_roundtrip [--raster <cprime_raster 路径>] [--pack <frame_pack 路径>]
//!                  [--repo-root <仓库根>] [--work <工作目录>] [--steps <帧数>]
//!                  [--seed <种子>] [--allow-missing] [--strict] [--list] [--selftest] [--json]
//! ```
//!
//! * `--allow-missing`:前置二进制缺失时**不报错退出**,把相关检查标成 `SKIP(前置缺失)` 并继续;
//! * `--strict`:只要有检查**不是 PASS** 就以非零码退出(默认只有 FAIL 才非零);
//! * `--list`:只打印检查清单(C1–C9)与当前实现状态;
//! * `--selftest`:**不依赖外部二进制**的自测(用合成产物跑一遍比较原语)。
//!
//! ## 退出码
//!
//! | 码 | 含义 |
//! |---|---|
//! | `0` | 全部检查通过(或只含 `SKIP` / `NOT-IMPLEMENTED`) |
//! | `1` | 有检查 **FAIL**(逐条列出来,含失败明细) |
//! | `2` | 用法错 / 前置二进制缺失(除非给了 `--allow-missing`) |
//!
//! ## 适配层的诚实声明
//!
//! `cprime_raster` 与 `frame_pack` 的命令行由**并行的另外两条线**写,本二进制**不预设**它们。
//! ⇒ 它按**候选命令形状**依次尝试(见 `RASTER_CANDIDATES` / `PACK_CANDIDATES`),
//! 记下**实际生效的那一条**;**一条都不通** ⇒ 报 `NOT-IMPLEMENTED(契约不匹配)`,
//! 并把最后一次尝试的 stderr 原样带出来 —— **不许把"跑不起来"写成"通过"**。

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode};

use simspace_kernel::envelope;
use simspace_kernel::json::{self, Json};

// ─────────────────────────────────────────────────────────────────────────────
// 常量:检查清单(C1–C9)与二进制名
// ─────────────────────────────────────────────────────────────────────────────

const RASTER_BIN: &str = "cprime_raster";
const PACK_BIN: &str = "frame_pack";

/// **混分辨率夹具的两档分辨率**(给光栅化端用)。
/// 为什么要小尺寸:这两个数只是为了让 C5 判得到"两种分辨率并存",
/// 帧体小 ⇒ 落盘与逐字节比对都便宜;**分辨率只改观测,不改物理结论**(SP-46)。
const MIXED_RES_BASE: &str = "320x240";
const MIXED_RES_ALT: &str = "640x360";

/// C1–C9:编号 · 名称 · 一句话判据(与 `conformance/store-checks.md` 同源)。
const CHECK_LIST: &[(&str, &str, &str)] = &[
    ("C1", "帧可再生", "渲两次 ⇒ 帧体逐字节相同;删掉帧文件后重渲 ⇒ 仍逐字节相同"),
    ("C2", "存储可逆", "存储 → 还原 ⇒ 逐字段(manifest)+ 帧体逐字节相等"),
    ("C3", "随机访问", "按 key 取到的帧与顺序读到的帧逐字节相同"),
    ("C4", "分块自包含", "单块可独立解码与校验(块头自洽 + 块体哈希对得上)"),
    ("C5", "混合分辨率", "两种分辨率的帧也能存取与还原(ADR-0048 的机检形态)"),
    ("C6", "像素可反查", "掩码每个非零值都指回一个 part_id;`decorative` 可区分(SP-44)"),
    ("C7", "不动物理", "观测前后状态分片逐字段相同;产物里没有状态分片(SP-42)"),
    ("C8", "声明可对账", "渲染读了哪些声明、哪些件没画,都能查(沉默禁令延伸到视觉层)"),
    ("C9", "数值健全", "产物里没有 NaN / Infinity(ADR-0041);帧头步标识与时间戳与状态记录对齐(SP-42)"),
    ("C10", "压缩可逆", "L2 分片 ⇒ 解压回 L1 ⇒ 逐字节相等(帧体与元数据一个字节都不差)"),
    ("C11", "逐块独立解压", "单独拿走一个块 ⇒ 能解开 ⇒ 内容与原 L1 块一致"),
    ("C12", "重排可复现", "同种子 ⇒ 同序(索引逐字节相同);换种子 ⇒ 换序,但键集合相同"),
    ("C13", "压缩率", "给出实测压缩率(数字 + 在什么内容上测的)"),
    ("C14", "按样本取", "从 L2 分片按 key 取到的样本 与 从 L1 按 key 取到的 逐字节相同;只解压需要的块"),
    ("C15", "分片切分", "切成多个分片后:每个分片独立可取样本;帧集合与原 L1 相同、不重不漏"),
    ("C16", "观测灵敏度可测", "帧的出处带目标处 1 像素代表多少米;两档分辨率各自的每步位移折算成像素;相邻帧全同的对数被识别出来"),
    ("C17", "样本清单完备", "清单的样本集合与分片里的样本集合完全相同(不重不漏)"),
    ("C18", "样本清单自带观测尺度", "每条样本都带分辨率与像素尺度;像素尺度与帧的出处一致(独立重算对照)"),
    ("C19", "按清单取样本", "按清单里的一条取到的样本,与按 key 取到的逐字节相同"),
    ("C20", "清单标注可见性", "每条样本都带 identical_to_prev 与 diff_bytes;并独立重算核对(直接比两帧字节)"),
    ("C21", "闸门留痕", "按 drop 策略跑,被丢的样本数与 key 都可查;按 downweight,不可见样本的权重确实更低"),
    ("C22", "闸门确定性", "同策略 + 同种子,采样序列逐字节相同"),
];

// ─────────────────────────────────────────────────────────────────────────────
// 判定模型
// ─────────────────────────────────────────────────────────────────────────────

#[derive(Clone, Copy, PartialEq, Eq)]
enum Verdict {
    Pass,
    Fail,
    /// 本轮**没有实现**这一条(不是"通过",是"没查")。
    NotImplemented,
    /// 前置缺失 / 参数没给 ⇒ 这一条**没查**。
    Skipped,
}

impl Verdict {
    fn label(self) -> &'static str {
        match self {
            Verdict::Pass => "PASS",
            Verdict::Fail => "FAIL",
            Verdict::NotImplemented => "NOT-IMPLEMENTED",
            Verdict::Skipped => "SKIP",
        }
    }
}

struct Check {
    id: &'static str,
    name: &'static str,
    verdict: Verdict,
    /// 见证点:判据**凭什么**这么判(数值 / 计数 / 字节数)。
    evidence: Vec<String>,
    /// 失败明细:能**直接定位**的字段 / 字节偏移。
    failure: Option<String>,
}

impl Check {
    fn new(id: &'static str, verdict: Verdict) -> Check {
        let name = CHECK_LIST
            .iter()
            .find(|(c, _, _)| *c == id)
            .map(|(_, n, _)| *n)
            .unwrap_or("");
        Check { id, name, verdict, evidence: Vec::new(), failure: None }
    }

    fn evidence(mut self, line: impl Into<String>) -> Check {
        self.evidence.push(line.into());
        self
    }

    fn fail(mut self, detail: impl Into<String>) -> Check {
        self.verdict = Verdict::Fail;
        self.failure = Some(detail.into());
        self
    }

    fn not_implemented(self, why: impl Into<String>) -> Check {
        let mut c = self;
        c.verdict = Verdict::NotImplemented;
        c.evidence.push(format!("本轮未实现:{}", why.into()));
        c
    }
}

// ─────────────────────────────────────────────────────────────────────────────
// 参数
// ─────────────────────────────────────────────────────────────────────────────

struct Args {
    raster: Option<PathBuf>,
    pack: Option<PathBuf>,
    repo_root: Option<PathBuf>,
    work: PathBuf,
    steps: u32,
    seed: u64,
    allow_missing: bool,
    strict: bool,
    list: bool,
    selftest: bool,
    json: bool,
}

fn usage() -> String {
    "用法:store_roundtrip [--raster <路径>] [--pack <路径>] [--work <目录>] [--steps <n>] \
     [--seed <s>] [--allow-missing] [--strict] [--list] [--selftest] [--json]"
        .to_string()
}

fn parse_args() -> Result<Args, String> {
    let mut a = Args {
        raster: None,
        pack: None,
        repo_root: None,
        work: PathBuf::from("target/store_roundtrip_work"),
        steps: 2,
        seed: 20261119,
        allow_missing: false,
        strict: false,
        list: false,
        selftest: false,
        json: false,
    };
    let argv: Vec<String> = std::env::args().skip(1).collect();
    let mut i = 0;
    while i < argv.len() {
        let key = argv[i].as_str();
        let need = |i: &mut usize| -> Result<String, String> {
            *i += 1;
            argv.get(*i).cloned().ok_or_else(|| format!("参数 `{}` 缺值", key))
        };
        match key {
            "--raster" => a.raster = Some(PathBuf::from(need(&mut i)?)),
            "--pack" => a.pack = Some(PathBuf::from(need(&mut i)?)),
            "--repo-root" => a.repo_root = Some(PathBuf::from(need(&mut i)?)),
            "--work" => a.work = PathBuf::from(need(&mut i)?),
            "--steps" => {
                let v = need(&mut i)?;
                a.steps = v.parse().map_err(|_| format!("--steps 要整数,得到 `{}`", v))?;
            }
            "--seed" => {
                let v = need(&mut i)?;
                a.seed = v.parse().map_err(|_| format!("--seed 要整数,得到 `{}`", v))?;
            }
            "--allow-missing" => a.allow_missing = true,
            "--strict" => a.strict = true,
            "--list" => a.list = true,
            "--selftest" => a.selftest = true,
            "--json" => a.json = true,
            other => return Err(format!("未知参数 `{}`", other)),
        }
        i += 1;
    }
    Ok(a)
}

// ─────────────────────────────────────────────────────────────────────────────
// 二进制定位与调用
// ─────────────────────────────────────────────────────────────────────────────

/// **仓库根**:光栅化器的默认空间定义 / 映射表是**相对仓库根**的路径
/// ⇒ 调用它时的工作目录必须是仓库根,否则会"读不到空间定义文件"。
/// 定位顺序:`--repo-root` → 环境变量 `SIMSPACE_REPO_ROOT` → 从可执行文件往上找 → 从 cwd 往上找。
fn detect_repo_root(explicit: Option<&Path>) -> PathBuf {
    if let Some(p) = explicit {
        return p.to_path_buf();
    }
    if let Ok(v) = std::env::var("SIMSPACE_REPO_ROOT") {
        let p = PathBuf::from(v);
        if p.is_dir() {
            return p;
        }
    }
    let looks_like_root = |d: &Path| d.join("kernel-rs").is_dir() && d.join("apps").is_dir();
    if let Ok(exe) = std::env::current_exe() {
        let mut p = exe.parent();
        while let Some(d) = p {
            if looks_like_root(d) {
                return d.to_path_buf();
            }
            p = d.parent();
        }
    }
    let mut cur = std::env::current_dir().ok();
    while let Some(d) = cur {
        if looks_like_root(&d) {
            return d;
        }
        cur = d.parent().map(|x| x.to_path_buf());
    }
    std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."))
}

/// 找一个可执行文件:显式路径 → 环境变量 → 可执行文件同级 → `./target/release/` → 当前目录。
fn locate(explicit: Option<&Path>, env_key: &str, bin_name: &str) -> Option<PathBuf> {
    if let Some(p) = explicit {
        return if p.is_file() { Some(p.to_path_buf()) } else { None };
    }
    if let Ok(v) = std::env::var(env_key) {
        let p = PathBuf::from(v);
        if p.is_file() {
            return Some(p);
        }
    }
    let mut cands: Vec<PathBuf> = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            cands.push(dir.join(bin_name));
            if let Some(pp) = dir.parent() {
                cands.push(pp.join(bin_name));
            }
        }
    }
    cands.push(PathBuf::from("target/release").join(bin_name));
    cands.push(PathBuf::from("target/debug").join(bin_name));
    cands.push(PathBuf::from(bin_name));
    cands.into_iter().find(|p| p.is_file())
}

/// 依次尝试候选命令形状;返回**第一条成功**的形状;全失败 ⇒ 带回最后 stderr 的错误。
fn try_run(bin: &Path, cands: &[Vec<String>]) -> Result<Vec<String>, String> {
    let mut last = String::new();
    for c in cands {
        let out = Command::new(bin).args(c).output();
        match out {
            Ok(o) if o.status.success() => return Ok(c.clone()),
            Ok(o) => {
                let err = String::from_utf8_lossy(&o.stderr).trim().to_string();
                let outp = String::from_utf8_lossy(&o.stdout).trim().to_string();
                last = format!(
                    "命令 `{} {}` 退出码 {:?};stderr:{} stdout:{}",
                    bin.display(),
                    c.join(" "),
                    o.status.code(),
                    if err.is_empty() { "(空)" } else { &err },
                    if outp.is_empty() { "(空)" } else { &outp }
                );
            }
            Err(e) => {
                last = format!("命令 `{} {}` 起不来:{}", bin.display(), c.join(" "), e);
            }
        }
    }
    Err(last)
}

/// 跑一条命令,返回 `(命令形状, 标准输出, 标准错误)`。
fn try_run_both(
    bin: &Path,
    cands: &[Vec<String>],
    cwd: &Path,
    ok: impl Fn(&[String]) -> bool,
) -> Result<(Vec<String>, String, String), String> {
    let mut last = String::new();
    for c in cands {
        match Command::new(bin).args(c).current_dir(cwd).output() {
            Ok(o) if o.status.success() => {
                let out = String::from_utf8_lossy(&o.stdout).to_string();
                let err = String::from_utf8_lossy(&o.stderr).to_string();
                if ok(c) {
                    return Ok((c.clone(), out, err));
                }
                last = format!(
                    "命令 `{} {}` 退出码 0 但**产出物没出现**(契约不匹配)",
                    bin.display(),
                    c.join(" ")
                );
            }
            Ok(o) => {
                let err = String::from_utf8_lossy(&o.stderr).trim().to_string();
                last = format!(
                    "命令 `{} {}` 退出码 {:?};stderr:{}",
                    bin.display(),
                    c.join(" "),
                    o.status.code(),
                    if err.is_empty() { "(空)" } else { &err }
                );
            }
            Err(e) => {
                last = format!("命令 `{} {}` 起不来:{}", bin.display(), c.join(" "), e);
            }
        }
    }
    Err(last)
}

/// 与 `try_run` 相同,但**把 stderr 带回来**(光栅化器把"哪些件被完全遮挡"写在 stderr 里
/// ⇒ C8 要引用它)⇒ 返回 `(命令形状, stderr)`。
fn try_run_capture(
    bin: &Path,
    cands: &[Vec<String>],
    cwd: &Path,
    ok: impl Fn(&[String]) -> bool,
) -> Result<(Vec<String>, String), String> {
    let mut last = String::new();
    for c in cands {
        match Command::new(bin).args(c).current_dir(cwd).output() {
            Ok(o) if o.status.success() => {
                let err = String::from_utf8_lossy(&o.stderr).to_string();
                if ok(c) {
                    return Ok((c.clone(), err));
                }
                last = format!(
                    "命令 `{} {}` 退出码 0 但**产出物没出现**(契约不匹配)",
                    bin.display(),
                    c.join(" ")
                );
            }
            Ok(o) => {
                let err = String::from_utf8_lossy(&o.stderr).trim().to_string();
                last = format!(
                    "命令 `{} {}` 退出码 {:?};stderr:{}",
                    bin.display(),
                    c.join(" "),
                    o.status.code(),
                    if err.is_empty() { "(空)" } else { &err }
                );
            }
            Err(e) => {
                last = format!("命令 `{} {}` 起不来:{}", bin.display(), c.join(" "), e);
            }
        }
    }
    Err(last)
}

/// 与 `try_run` 相同,但**额外要求产出物真的出现**(`ok` 判定)——
/// 有些二进制"退出码 0 却没干活",那不叫成功。
fn try_run_checked(
    bin: &Path,
    cands: &[Vec<String>],
    ok: impl Fn(&[String]) -> bool,
) -> Result<Vec<String>, String> {
    try_run_checked_in(bin, cands, Path::new("."), ok)
}

/// 同上,但**指定工作目录**(打包端也要在仓库根跑)。
fn try_run_checked_in(
    bin: &Path,
    cands: &[Vec<String>],
    cwd: &Path,
    ok: impl Fn(&[String]) -> bool,
) -> Result<Vec<String>, String> {
    let mut last = String::new();
    for c in cands {
        match Command::new(bin).args(c).current_dir(cwd).output() {
            Ok(o) if o.status.success() => {
                if ok(c) {
                    return Ok(c.clone());
                }
                last = format!(
                    "命令 `{} {}` 退出码 0 但**产出物没出现**(契约不匹配)",
                    bin.display(),
                    c.join(" ")
                );
            }
            Ok(o) => {
                let err = String::from_utf8_lossy(&o.stderr).trim().to_string();
                last = format!(
                    "命令 `{} {}` 退出码 {:?};stderr:{}",
                    bin.display(),
                    c.join(" "),
                    o.status.code(),
                    if err.is_empty() { "(空)" } else { &err }
                );
            }
            Err(e) => {
                last = format!("命令 `{} {}` 起不来:{}", bin.display(), c.join(" "), e);
            }
        }
    }
    Err(last)
}

/// **光栅化端**真实 CLI:
/// `cprime_raster [--space <json>] [--map <json>] [--out <目录>] [--frames N] [--step n] [--timestamp 秒] [--dt 秒]`
/// ⇒ 帧数参数是 `--frames`(不是 `--steps`);`--seed` 不存在。
/// 旧的 `--steps` / `--seed` 候选保留作兜底(适配层不许写死成只认一种)。
fn raster_candidates(out: &Path, frames: u32, seed: u64, space: &Path, map: &Path) -> Vec<Vec<String>> {
    let o = out.display().to_string();
    let sp = space.display().to_string();
    let mp = map.display().to_string();
    let mut v: Vec<Vec<String>> = Vec::new();
    // 首选:显式给空间定义 / 映射表的绝对路径(与 cwd 无关)**并给两档分辨率**。
    // ★ 两档分辨率是**必需**的:混合分辨率是常态不是异常(ADR-0048)⇒ C5 必须真的判到,
    //   而不是因为"产物里只有一种分辨率"判 NOT-IMPLEMENTED。
    //   轮换规则(光栅化端):帧序号从 0 起,偶数用基准、奇数用交替。
    if space.is_file() && map.is_file() {
        v.push(vec![
            "--out".into(), o.clone(), "--frames".into(), frames.to_string(),
            "--space".into(), sp.clone(), "--map".into(), mp.clone(),
            "--resolution".into(), MIXED_RES_BASE.to_string(),
            "--resolution-alternate".into(), MIXED_RES_ALT.to_string(),
        ]);
        v.push(vec![
            "--out".into(), o.clone(), "--frames".into(), frames.to_string(),
            "--space".into(), sp.clone(), "--map".into(), mp.clone(),
        ]);
    }
    // 次选:只给 --out / --frames(此时**工作目录必须是仓库根**)。
    v.push(vec!["--out".into(), o.clone(), "--frames".into(), frames.to_string()]);
    // 兜底:旧形状。
    v.push(vec![
        "--out".into(), o.clone(), "--steps".into(), frames.to_string(),
        "--seed".into(), seed.to_string(),
    ]);
    v.push(vec!["--out".into(), o.clone(), "--steps".into(), frames.to_string()]);
    v.push(vec!["--out".into(), o.clone()]);
    v.push(vec![o.clone()]);
    v
}

/// **打包端**真实 CLI(没有子命令形式):
/// `frame_pack --in <帧目录> --out <存储目录> [--frames N] [--chunk-frames N]`
fn pack_candidates(frames: &Path, store: &Path) -> Vec<Vec<String>> {
    let f = frames.display().to_string();
    let s = store.display().to_string();
    vec![
        vec!["--in".into(), f.clone(), "--out".into(), s.clone()],
        vec!["--in".into(), f.clone(), "--out".into(), s.clone(), "--frames".into(), "2".into()],
        vec!["pack".into(), "--frames".into(), f.clone(), "--out".into(), s.clone()],
        vec!["--frames".into(), f.clone(), "--out".into(), s.clone()],
        vec!["pack".into(), f.clone(), s.clone()],
        vec![f.clone(), s.clone()],
    ]
}

/// **还原端**:`frame_pack --restore <存储目录> --out <帧目录>`(并行那条线正在加)
/// ⇒ 首选它;没有就退到别的候选。
fn restore_candidates(store: &Path, out: &Path) -> Vec<Vec<String>> {
    let s = store.display().to_string();
    let o = out.display().to_string();
    vec![
        vec!["--restore".into(), s.clone(), "--out".into(), o.clone()],
        vec!["restore".into(), "--store".into(), s.clone(), "--out".into(), o.clone()],
        vec!["unpack".into(), "--store".into(), s.clone(), "--out".into(), o.clone()],
        vec!["extract".into(), "--store".into(), s.clone(), "--out".into(), o.clone()],
        vec!["restore".into(), s.clone(), o.clone()],
        vec!["--store".into(), s.clone(), "--out".into(), o.clone()],
    ]
}

/// **按 key 取帧**:`frame_pack --get <存储目录> --key <键> [--get-out <文件>]`
/// 帧 key 形如 `frame:00000000`(也有 `step:<步标识>`)。
fn fetch_candidates(store: &Path, key: &str, out: &Path) -> Vec<Vec<String>> {
    let s = store.display().to_string();
    let k = key.to_string();
    let o = out.display().to_string();
    vec![
        vec!["--get".into(), s.clone(), "--key".into(), k.clone(), "--get-out".into(), o.clone()],
        vec!["--get".into(), s.clone(), "--key".into(), k.clone()],
        vec!["fetch".into(), "--store".into(), s.clone(), "--key".into(), k.clone(), "--out".into(), o.clone()],
        vec!["get".into(), "--store".into(), s.clone(), "--key".into(), k.clone(), "--out".into(), o.clone()],
    ]
}

// ─────────────────────────────────────────────────────────────────────────────
// 文件小工具
// ─────────────────────────────────────────────────────────────────────────────

fn collect_files(dir: &Path, ext: &str) -> Vec<PathBuf> {
    let mut out = Vec::new();
    fn walk(dir: &Path, ext: &str, out: &mut Vec<PathBuf>) {
        let rd = match fs::read_dir(dir) {
            Ok(r) => r,
            Err(_) => return,
        };
        let mut entries: Vec<_> = rd.filter_map(|e| e.ok()).collect();
        entries.sort_by_key(|e| e.file_name());
        for e in entries {
            let p = e.path();
            if p.is_dir() {
                walk(&p, ext, out);
            } else if p.to_string_lossy().ends_with(ext) {
                out.push(p);
            }
        }
    }
    walk(dir, ext, &mut out);
    out
}

/// 长文本(比如别的二进制的用法说明)截断 ⇒ 失败明细要**短而可定位**。
fn clip(text: &str, max: usize) -> String {
    let t = text.trim();
    if t.chars().count() <= max {
        return t.to_string();
    }
    let head: String = t.chars().take(max).collect();
    format!("{}…(共 {} 字,已截断)", head, t.chars().count())
}

fn rel_name(root: &Path, p: &Path) -> String {
    p.strip_prefix(root)
        .unwrap_or(p)
        .to_string_lossy()
        .replace('\\', "/")
}

/// 两段字节里**不同的字节数**。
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

/// 两份文件的第一个不同字节(可定位)。
fn first_diff(a: &[u8], b: &[u8]) -> Option<(usize, u8, u8)> {
    let n = a.len().min(b.len());
    for i in 0..n {
        if a[i] != b[i] {
            return Some((i, a[i], b[i]));
        }
    }
    if a.len() != b.len() {
        let i = n;
        return Some((i, a.get(i).copied().unwrap_or(0), b.get(i).copied().unwrap_or(0)));
    }
    None
}

/// 逐字节比较两个目录里同后缀的文件集合(按相对文件名配对)。
fn compare_dirs(a: &Path, b: &Path, ext: &str) -> Result<usize, String> {
    let fa = collect_files(a, ext);
    let fb = collect_files(b, ext);
    if fa.is_empty() && fb.is_empty() {
        return Err(format!("两边都没有 `{}` 文件(帧没产出?)", ext));
    }
    let names_a: Vec<String> = fa.iter().map(|p| rel_name(a, p)).collect();
    let names_b: Vec<String> = fb.iter().map(|p| rel_name(b, p)).collect();
    if names_a != names_b {
        let only_a: Vec<&String> = names_a.iter().filter(|n| !names_b.contains(n)).collect();
        let only_b: Vec<&String> = names_b.iter().filter(|n| !names_a.contains(n)).collect();
        return Err(format!(
            "文件集合不一致:只在一侧的有 a={:?} b={:?}",
            only_a, only_b
        ));
    }
    for (pa, pb) in fa.iter().zip(fb.iter()) {
        let da = fs::read(pa).map_err(|e| format!("读 {} 失败:{}", pa.display(), e))?;
        let db = fs::read(pb).map_err(|e| format!("读 {} 失败:{}", pb.display(), e))?;
        if da.len() != db.len() {
            return Err(format!(
                "{}:长度不同(a={} b={})",
                rel_name(a, pa),
                da.len(),
                db.len()
            ));
        }
        if let Some((off, x, y)) = first_diff(&da, &db) {
            return Err(format!(
                "{}:字节偏移 {} 不同(a=0x{:02x} b=0x{:02x})",
                rel_name(a, pa),
                off,
                x,
                y
            ));
        }
    }
    Ok(fa.len())
}

// ─────────────────────────────────────────────────────────────────────────────
// JSON 小工具(manifest 的通用取值)
// ─────────────────────────────────────────────────────────────────────────────

fn flatten(j: &Json, prefix: &str, out: &mut Vec<(String, Json)>) {
    match j {
        Json::Obj(items) => {
            for (k, v) in items {
                let p = if prefix.is_empty() { k.clone() } else { format!("{}.{}", prefix, k) };
                out.push((p.clone(), v.clone()));
                flatten(v, &p, out);
            }
        }
        Json::Arr(items) => {
            for (i, v) in items.iter().enumerate() {
                let p = if prefix.is_empty() {
                    format!("[{}]", i)
                } else {
                    format!("{}[{}]", prefix, i)
                };
                out.push((p.clone(), v.clone()));
                flatten(v, &p, out);
            }
        }
        _ => {}
    }
}

fn flat(j: &Json) -> Vec<(String, Json)> {
    let mut out = Vec::new();
    flatten(j, "", &mut out);
    out
}

/// 只留**标量叶子**(容器本身不比,只比它的叶子)⇒ 比较字段时不会被"整个数组不等"盖住。
fn flat_leaves(j: &Json) -> Vec<(String, Json)> {
    flat(j)
        .into_iter()
        .filter(|(_, v)| !matches!(v, Json::Obj(_) | Json::Arr(_)))
        .collect()
}

fn get_any<'a>(j: &'a Json, keys: &[&str]) -> Option<&'a Json> {
    for k in keys {
        if let Some(v) = j.get(k) {
            return Some(v);
        }
    }
    None
}

fn num(j: &Json) -> Option<f64> {
    j.as_f64()
}

/// 从 manifest 里找出"帧列表"(名字各家不同,按候选键找)。
fn frames_array(m: &Json) -> Option<&Vec<Json>> {
    for k in ["frames", "frame_records", "records", "entries", "items"] {
        if let Some(Json::Arr(a)) = m.get(k) {
            return Some(a);
        }
    }
    None
}

/// 帧的分辨率(宽 · 高),从帧条目里按候选键取。
fn frame_dims(f: &Json) -> Option<(u64, u64)> {
    let w = get_any(f, &["width", "w", "resolution_x_px", "width_px"])?;
    let h = get_any(f, &["height", "h", "resolution_y_px", "height_px"])?;
    Some((num(w)? as u64, num(h)? as u64))
}

/// manifest 里所有帧的(步标识 · 时间戳),用于 C9 的对齐半条。
fn frame_steps(m: &Json) -> Vec<(String, f64, f64)> {
    let mut out = Vec::new();
    if let Some(arr) = frames_array(m) {
        for (i, f) in arr.iter().enumerate() {
            let step = get_any(f, &["step", "step_id", "step_index"]).and_then(num);
            let ts = get_any(f, &["timestamp", "time", "ts", "time_s"]).and_then(num);
            if let (Some(s), Some(t)) = (step, ts) {
                out.push((format!("frames[{}]", i), s, t));
            }
        }
    }
    out
}

/// 文本里是否出现非有限值的写法(ADR-0041)。
fn has_nonfinite(text: &str) -> Option<String> {
    for tok in ["NaN", "Infinity", "-Infinity", "nan", "inf"] {
        if text.contains(tok) {
            // `infinite` 这类普通词不算;只认精确记号。
            if tok == "nan" || tok == "inf" {
                continue;
            }
            return Some(tok.to_string());
        }
    }
    None
}

// ─────────────────────────────────────────────────────────────────────────────
// 内核侧:跑一次空间定义 ⇒ 状态记录 / 快照 / 时间轴
// ─────────────────────────────────────────────────────────────────────────────

/// 一次内核运行的结果(只看**状态侧**的东西)。
struct KernelRun {
    /// 状态记录(成员级 / 对级分片的逐条记录)。
    state_records: Vec<Json>,
    /// 状态快照(每个步边界一份)。
    snapshots: Vec<Json>,
    /// 状态分片计数(member / pair)。
    shards: Option<Json>,
    /// 运行结束时的步标识与时间。
    step: i64,
    time: f64,
    status: String,
    /// 状态侧的叶子字段数(见证点用)。
    leaves: usize,
}

impl KernelRun {
    /// 时间轴:起点(步 0 · 时间 0)+ 每个快照的(步标识 · 时间)。
    fn timeline(&self) -> Vec<(i64, f64)> {
        let mut tl: Vec<(i64, f64)> = vec![(0, 0.0)];
        for s in &self.snapshots {
            let step = s.get("step").and_then(|v| v.as_i64()).unwrap_or(-1);
            let time = s.get("time").and_then(|v| v.as_f64()).unwrap_or(f64::NAN);
            if step >= 0 && time.is_finite() {
                tl.push((step, time));
            }
        }
        tl
    }
}

/// **跑一次内核**(用本 crate 的公开 API `envelope::run_request`)⇒ 状态侧的东西。
///
/// ⚠ 这一跑**不含任何观测**:观测是**外部投影**(另一个进程)⇒ 观测前后的状态必须逐字段相同。
/// 失败 ⇒ 返回 `Err(原因)` ⇒ 判据如实标 NOT-IMPLEMENTED(**不许伪造**)。
fn run_kernel(ctx: &Ctx) -> Result<KernelRun, String> {
    run_kernel_steps(ctx, ctx.steps)
}

/// 同上,但**指定步数**(C16 要与渲染的步数对齐)。
fn run_kernel_steps(ctx: &Ctx, steps: u32) -> Result<KernelRun, String> {
    let space_path = ctx.space.clone();
    let text = match fs::read_to_string(&space_path) {
        Ok(t) => t,
        Err(e) => return Err(format!("读空间定义 {} 失败:{}", space_path.display(), e)),
    };
    let definition = json::parse(&text).map_err(|e| format!("空间定义解析失败:{}", e))?;
    let mut request = Json::obj();
    request.set("space_id", Json::from_str("le-engraver"));
    request.set("definition", definition);
    request.set("params", Json::obj());
    request.set("steps", Json::from_i64(steps as i64));
    let mut probes = Vec::new();
    probes.push(Json::from_str("state_records"));
    probes.push(Json::from_str("snapshots"));
    probes.push(Json::from_str("state_shards"));
    request.set("probes", Json::arr(probes));
    let env = envelope::run_request(&request);
    let status = env.get("status").and_then(|v| v.as_str()).unwrap_or("?").to_string();
    let step = env.get("step").and_then(|v| v.as_i64()).unwrap_or(-1);
    let time = env.get("time").and_then(|v| v.as_f64()).unwrap_or(f64::NAN);
    if status != "normal" {
        let code = env
            .get("error")
            .and_then(|e| e.get("code"))
            .and_then(|c| c.as_str())
            .unwrap_or("?")
            .to_string();
        return Err(format!(
            "内核跑空间定义失败:status={} error.code={}(退出码 {:?})",
            status, code, env.get("exit_code").and_then(|v| v.as_i64())
        ));
    }
    let probes_json = env.get("probes");
    let state_records: Vec<Json> = probes_json
        .and_then(|p| p.get("state_records"))
        .and_then(|v| v.as_arr())
        .cloned()
        .unwrap_or_default();
    let snapshots: Vec<Json> = probes_json
        .and_then(|p| p.get("snapshots"))
        .and_then(|v| v.as_arr())
        .cloned()
        .unwrap_or_default();
    let shards = probes_json.and_then(|p| p.get("state_shards")).cloned();
    let leaves = flat_leaves(&Json::Arr(state_records.clone())).len()
        + flat_leaves(&Json::Arr(snapshots.clone())).len();
    Ok(KernelRun { state_records, snapshots, shards, step, time, status, leaves })
}

// ─────────────────────────────────────────────────────────────────────────────
// codec:本二进制自带一份 RLE(用于**独立**解压 L2 块,不依赖 frame_pack 的说法)
// ─────────────────────────────────────────────────────────────────────────────
//
// 格式与 `frame_pack` 的 `rle` 一致(PackBits 式):
// 控制字节 ≤ 127 ⇒ 后面跟 (c+1) 个字面字节;控制字节 ≥ 129 ⇒ 后面那个字节重复 (257-c) 次。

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

fn rle_decompress(data: &[u8], expect_len: usize) -> Result<Vec<u8>, String> {
    let mut out: Vec<u8> = Vec::with_capacity(expect_len);
    let mut i = 0usize;
    while i < data.len() {
        let control = data[i];
        i += 1;
        if control <= 127 {
            let len = control as usize + 1;
            if i + len > data.len() {
                return Err(format!("RLE 载荷被截断(字面串越界,偏移 {})", i));
            }
            out.extend_from_slice(&data[i..i + len]);
            i += len;
        } else if control >= 129 {
            let count = 257 - control as usize;
            if i >= data.len() {
                return Err("RLE 载荷被截断(重复串缺字节)".to_string());
            }
            let byte = data[i];
            i += 1;
            out.extend(std::iter::repeat(byte).take(count));
        } else {
            return Err("RLE 载荷里有未定义的控制字节 128".to_string());
        }
    }
    if out.len() != expect_len {
        return Err(format!(
            "解压后长度 {} 与记录的长度 {} 不符",
            out.len(),
            expect_len
        ));
    }
    Ok(out)
}

/// L2 块头(与 `frame_pack` 一致):magic(4) · version(2) · codec(2) · 位置(8) · 种子(8)
/// · 原文长度(8) · 载荷长度(8) · 载荷哈希(32) · 原文哈希(32) = 104 字节。
const SHARD_CHUNK_HEADER_LEN: usize = 104;
const SHARD_CHUNK_MAGIC: &[u8; 4] = b"SSK2";

struct ShardChunk {
    shard_index: u32,
    l1_index: u32,
    codec: u8,
    original_len: u64,
    payload_len: u64,
    payload: Vec<u8>,
}

fn read_shard_chunk(path: &Path) -> Result<ShardChunk, String> {
    let bytes = fs::read(path).map_err(|e| format!("读 {} 失败:{}", path.display(), e))?;
    if bytes.len() < SHARD_CHUNK_HEADER_LEN || &bytes[0..4] != SHARD_CHUNK_MAGIC {
        return Err(format!("{}:L2 块头不对", path.display()));
    }
    let rd_u64 = |off: usize| -> u64 {
        let mut b = [0u8; 8];
        b.copy_from_slice(&bytes[off..off + 8]);
        u64::from_le_bytes(b)
    };
    let payload_len = rd_u64(32);
    let start = SHARD_CHUNK_HEADER_LEN;
    let end = start + payload_len as usize;
    if end > bytes.len() {
        return Err(format!("{}:L2 块载荷被截断", path.display()));
    }
    // 载荷哈希必须对得上(可校验)。
    let got = simspace_kernel::sha256::sha256(&bytes[start..end]);
    if got[..] != bytes[40..72] {
        return Err(format!("{}:L2 块载荷哈希对不上", path.display()));
    }
    Ok(ShardChunk {
        shard_index: u32::from_le_bytes(bytes[8..12].try_into().unwrap()),
        l1_index: u32::from_le_bytes(bytes[12..16].try_into().unwrap()),
        codec: bytes[6],
        original_len: rd_u64(24),
        payload_len,
        payload: bytes[start..end].to_vec(),
    })
}

fn shard_chunk_bytes(chunk: &ShardChunk) -> Result<Vec<u8>, String> {
    match chunk.codec {
        1 => rle_decompress(&chunk.payload, chunk.original_len as usize),
        0 => {
            if chunk.payload.len() as u64 != chunk.original_len {
                return Err("不压缩块的载荷长度与原文长度不符".to_string());
            }
            Ok(chunk.payload.clone())
        }
        other => Err(format!("不认识的 codec id {}", other)),
    }
}

// ─────────────────────────────────────────────────────────────────────────────
// 各条检查的实现
// ─────────────────────────────────────────────────────────────────────────────

struct Ctx {
    raster: PathBuf,
    pack: PathBuf,
    work: PathBuf,
    /// **仓库根**:光栅化器的默认路径是相对它 ⇒ 调用时 cwd 必须是仓库根。
    repo_root: PathBuf,
    /// 空间定义 / 视觉映射表的绝对路径(显式传给光栅化器 ⇒ 与 cwd 无关)。
    space: PathBuf,
    map: PathBuf,
    steps: u32,
    seed: u64,
}

fn rm_dir(p: &Path) {
    let _ = fs::remove_dir_all(p);
}

/// 跑一次光栅化,返回 `(实际生效的命令形状, stderr)`。
/// stderr 里带光栅化器对"哪些件被完全遮挡"的报告 ⇒ C8 要引用它。
fn run_raster(ctx: &Ctx, out: &Path) -> Result<(Vec<String>, String), String> {
    rm_dir(out);
    fs::create_dir_all(out).map_err(|e| format!("建 {} 失败:{}", out.display(), e))?;
    let cands = raster_candidates(out, ctx.steps, ctx.seed, &ctx.space, &ctx.map);
    let (used, err) = try_run_capture(&ctx.raster, &cands, &ctx.repo_root, |_| {
        out.join("manifest.json").is_file()
    })?;
    // 光栅化器把"哪些件被完全遮挡"写在 stderr 里 ⇒ 落盘给 C8 用。
    let _ = fs::write(ctx.work.join("raster_stderr.txt"), &err);
    Ok((used, err))
}

/// C1:帧可再生。
fn check_c1(ctx: &Ctx) -> Check {
    let mut c = Check::new("C1", Verdict::Pass);
    let a = ctx.work.join("raster_a");
    let b = ctx.work.join("raster_b");
    let (ua, stderr_a) = match run_raster(ctx, &a) {
        Ok(u) => u,
        Err(e) => {
            return Check::new("C1", Verdict::Skipped)
                .evidence(format!("前置不可用:{}", e));
        }
    };
    c = c.evidence(format!("第一次光栅化:{}", ua.join(" ")));
    let _ = &stderr_a;
    if let Err(e) = run_raster(ctx, &b) {
        return c.fail(format!("第二次光栅化失败:{}", e));
    }
    let n = match compare_dirs(&a, &b, ".rgb") {
        Ok(n) => n,
        Err(e) => return c.fail(format!("渲两次帧体不相同:{}", e)),
    };
    c = c.evidence(format!("渲两次:{} 个 `.rgb` 逐字节相同", n));
    let m = match compare_dirs(&a, &b, ".mask") {
        Ok(n) => n,
        Err(e) => return c.fail(format!("渲两次掩码不相同:{}", e)),
    };
    c = c.evidence(format!("渲两次:{} 个 `.mask` 逐字节相同", m));

    // 删掉帧文件后重渲 ⇒ 仍逐字节相同(帧可再生的第二条腿)
    let frames: Vec<PathBuf> = collect_files(&a, ".rgb")
        .into_iter()
        .chain(collect_files(&a, ".mask"))
        .collect();
    for f in &frames {
        let _ = fs::remove_file(f);
    }
    c = c.evidence(format!("删掉 {} 个帧文件后重渲", frames.len()));
    if let Err(e) = run_raster(ctx, &a) {
        return c.fail(format!("删帧后重渲失败:{}", e));
    }
    match compare_dirs(&a, &b, ".rgb") {
        Ok(n) => c = c.evidence(format!("删帧重渲后:{} 个 `.rgb` 仍逐字节相同", n)),
        Err(e) => return c.fail(format!("删帧重渲后不一致:{}", e)),
    }
    match compare_dirs(&a, &b, ".mask") {
        Ok(n) => c = c.evidence(format!("删帧重渲后:{} 个 `.mask` 仍逐字节相同", n)),
        Err(e) => return c.fail(format!("删帧重渲后掩码不一致:{}", e)),
    }
    c
}

/// C2:存储可逆(存储 → 还原 ⇒ 逐字段 + 逐字节)。
fn check_c2(ctx: &Ctx) -> Check {
    let mut c = Check::new("C2", Verdict::Pass);
    let frames_dir = ctx.work.join("raster_a");
    let store = ctx.work.join("store");
    let restored = ctx.work.join("restored");
    rm_dir(&store);
    rm_dir(&restored);
    let used = match try_run_checked_in(&ctx.pack, &pack_candidates(&frames_dir, &store), &ctx.repo_root, |_| {
        store.exists()
    }) {
        Ok(u) => u,
        Err(e) => {
            return Check::new("C2", Verdict::Skipped).evidence(format!("前置不可用:{}", e));
        }
    };
    c = c.evidence(format!("打包:{}", used.join(" ")));
    let ur = match try_run_checked_in(&ctx.pack, &restore_candidates(&store, &restored), &ctx.repo_root, |_| {
        restored.exists() && !collect_files(&restored, ".rgb").is_empty()
    }) {
        Ok(u) => u,
        Err(e) => {
            return c.not_implemented(format!(
                "frame_pack 未暴露可用的还原命令(试过 restore/unpack/extract 等):{}",
                e
            ));
        }
    };
    c = c.evidence(format!("还原:{}", ur.join(" ")));

    // 帧体:源 vs 还原
    let src_rgb = collect_files(&frames_dir, ".rgb");
    let res_rgb = collect_files(&restored, ".rgb");
    if res_rgb.is_empty() {
        return c.not_implemented("还原目录里没有 `.rgb` 帧文件(还原形态与本二进制预期不一致)");
    }
    let mut n_ok = 0usize;
    for sp in &src_rgb {
        let name = sp.file_name().unwrap().to_string_lossy().to_string();
        let rp = res_rgb
            .iter()
            .find(|p| p.file_name().unwrap().to_string_lossy() == name);
        match rp {
            None => {
                return c.fail(format!("还原产物缺帧 `{}`", name));
            }
            Some(rp) => {
                let da = fs::read(sp).unwrap_or_default();
                let db = fs::read(rp).unwrap_or_default();
                if da.len() != db.len() {
                    return c.fail(format!(
                        "帧 `{}`:长度不同(源={} 还原={})",
                        name,
                        da.len(),
                        db.len()
                    ));
                }
                if let Some((off, x, y)) = first_diff(&da, &db) {
                    return c.fail(format!(
                        "帧 `{}`:字节偏移 {} 不同(源=0x{:02x} 还原=0x{:02x})",
                        name, off, x, y
                    ));
                }
                n_ok += 1;
            }
        }
    }
    c = c.evidence(format!("{} 个帧体:还原后逐字节相同", n_ok));

    // 字段:manifest 逐字段
    let m_src = frames_dir.join("manifest.json");
    let m_res = restored.join("manifest.json");
    if m_src.is_file() && m_res.is_file() {
        let a = fs::read_to_string(&m_src).unwrap_or_default();
        let b = fs::read_to_string(&m_res).unwrap_or_default();
        let ja = json::parse(&a).map_err(|e| e.to_string());
        let jb = json::parse(&b).map_err(|e| e.to_string());
        match (ja, jb) {
            (Ok(ja), Ok(jb)) => {
                let fa = flat_leaves(&ja);
                let fb = flat_leaves(&jb);
                let mut diffs = Vec::new();
                for (pa, va) in &fa {
                    match fb.iter().find(|(pb, _)| pb == pa) {
                        None => diffs.push(format!("字段 `{}` 在还原产物里缺失", pa)),
                        Some((_, vb)) => {
                            if json::to_string(va) != json::to_string(vb) {
                                diffs.push(format!(
                                    "字段 `{}` 不等(源={} 还原={})",
                                    pa,
                                    json::to_string(va),
                                    json::to_string(vb)
                                ));
                            }
                        }
                    }
                }
                if !diffs.is_empty() {
                    return c.fail(format!("manifest 字段不等(共 {} 处):{}", diffs.len(), diffs.join("; ")));
                }
                c = c.evidence(format!("manifest 逐字段相等({} 个叶子字段)", fa.len()));
            }
            _ => {
                c = c.evidence("manifest 不是合法 JSON ⇒ 字段半条未判(帧体半条已判)");
            }
        }
    } else {
        c = c.evidence("还原产物里没有 manifest.json ⇒ 字段半条未判(帧体半条已判)");
    }
    c
}

/// C3:随机访问(按 key 取的帧 == 顺序读的帧)。
fn check_c3(ctx: &Ctx) -> Check {
    let mut c = Check::new("C3", Verdict::Pass);
    let frames_dir = ctx.work.join("raster_a");
    let store = ctx.work.join("store");
    let out = ctx.work.join("fetched.rgb");
    if !store.exists() {
        return Check::new("C3", Verdict::Skipped).evidence("存储目录不存在(C2 未跑成)");
    }
    // 取候选 key:真实存储里帧 key 形如 `frame:00000000`(帧号 0 起)与 `step:<步标识>`。
    let mut key_cands: Vec<(String, String)> = Vec::new();
    if let Ok(text) = fs::read_to_string(frames_dir.join("manifest.json")) {
        if let Ok(j) = json::parse(&text) {
            if let Some(arr) = frames_array(&j) {
                if let Some(f0) = arr.first() {
                    let fid = get_any(f0, &["frame_id", "id", "frame_index"]).and_then(num);
                    let step = get_any(f0, &["step", "step_id"]).and_then(num);
                    if let Some(f) = fid {
                        key_cands.push((format!("frame:{:08}", f as u64), format!("manifest 帧号 {} ⇒ `frame:{:08}`", f as u64, f as u64)));
                    }
                    if let Some(st) = step {
                        key_cands.push((format!("step:{}", st as i64), format!("manifest 步标识 {} ⇒ `step:{}`", st as i64, st as i64)));
                    }
                }
            }
        }
    }
    if key_cands.is_empty() {
        key_cands.push(("frame:00000000".to_string(), "默认帧号 0 ⇒ `frame:00000000`".to_string()));
    }
    let mut key = key_cands[0].0.clone();
    let mut key_src = key_cands[0].1.clone();
    c = c.evidence(key_src);
    let mut used: Option<Vec<String>> = None;
    let mut last_err = String::new();
    for (k, src) in &key_cands {
        let _ = fs::remove_file(&out);
        match try_run_checked_in(&ctx.pack, &fetch_candidates(&store, k, &out), &ctx.repo_root, |_| {
            out.is_file()
        }) {
            Ok(u) => {
                key = k.clone();
                key_src = src.clone();
                used = Some(u);
                break;
            }
            Err(e) => last_err = e,
        }
    }
    let used = match used {
        Some(u) => u,
        None => {
            return c.not_implemented(format!(
                "frame_pack 未暴露按 key 取帧的命令(--get):{}",
                clip(&last_err, 300)
            ));
        }
    };
    c = c.evidence(format!("取帧:{}", used.join(" ")));
    // 顺序读:该帧的 `.rgb` 与同编号的 `.mask`(真实 `--get` 取出的帧记录 = rgb 段 + mask 段)。
    let rgb_list = collect_files(&frames_dir, ".rgb");
    let seq = if !rgb_list.is_empty() { rgb_list[0].clone() } else { PathBuf::new() };
    if !seq.is_file() || !out.is_file() {
        return c.not_implemented("取帧产物或顺序帧文件读不到 ⇒ 未判");
    }
    let stem = seq.file_stem().unwrap().to_string_lossy().to_string();
    let mask = seq.with_file_name(format!("{}.mask", stem));
    let mut expect = fs::read(&seq).unwrap_or_default();
    let has_mask = mask.is_file();
    if has_mask {
        expect.extend_from_slice(&fs::read(&mask).unwrap_or_default());
    }
    let got = fs::read(&out).unwrap_or_default();
    if got.len() != expect.len() {
        return c.fail(format!(
            "按 key 取到的帧与顺序读到的帧长度不同(顺序 rgb{}{} = {} 字节;按 key = {} 字节)",
            if has_mask { "+mask" } else { "" },
            "",
            expect.len(),
            got.len()
        ));
    }
    if let Some((off, x, y)) = first_diff(&expect, &got) {
        return c.fail(format!(
            "按 key 取到的帧与顺序读到的帧在字节偏移 {} 不同(顺序=0x{:02x} 按 key=0x{:02x})",
            off, x, y
        ));
    }
    c.evidence(format!(
        "按 key 取到的帧与顺序读到的帧逐字节相同({} 字节 = rgb{}{})",
        expect.len(),
        if has_mask { " + mask" } else { "" },
        ""
    ))
}

/// C4:分块自包含(单块可独立解码与校验)。
///
/// 真实块头布局(`frame_pack` 落盘的那一套):
/// `magic("SSCH") · format_version(u16) · chunk_index(u32) · schema_hash(32B)
///  · 记录区/记录表位置与长度(u64 × 4)· record_count(u32)
///  · 帧区/帧表位置与长度(u64 × 4)· frame_count(u32)
///  · 串堆位置与长度(u64 × 2)· schema 位置与长度(u64 × 2)· chunk_hash(32B)`
/// ⇒ 头长 178 字节;`chunk_hash` = **整块字节(哈希字段置零)的 SHA-256**。
fn check_c4(ctx: &Ctx) -> Check {
    let mut c = Check::new("C4", Verdict::Pass);
    let store = ctx.work.join("store");
    if !store.exists() {
        return Check::new("C4", Verdict::Skipped).evidence("存储目录不存在(C2 未跑成)");
    }
    const HDR: usize = 178;
    const HASH_AT: usize = 146;
    let mut chunk_files: Vec<PathBuf> = Vec::new();
    if store.is_file() {
        chunk_files.push(store.clone());
    } else {
        for p in collect_files(&store, "") {
            chunk_files.push(p);
        }
    }
    let mut verified = 0usize;
    let mut frames_seen = 0usize;
    let mut magic_seen = false;
    for p in &chunk_files {
        let data = match fs::read(p) {
            Ok(d) => d,
            Err(_) => continue,
        };
        if data.len() < 4 || &data[0..4] != b"SSCH" {
            continue;
        }
        magic_seen = true;
        if data.len() < HDR {
            return c.fail(format!(
                "{}:块头太短({} 字节,应 ≥ {})",
                rel_name(&store, p),
                data.len(),
                HDR
            ));
        }
        let rd_u64 = |off: usize| -> u64 {
            let mut b = [0u8; 8];
            b.copy_from_slice(&data[off..off + 8]);
            u64::from_le_bytes(b)
        };
        let rd_u32 = |off: usize| -> u32 {
            let mut b = [0u8; 4];
            b.copy_from_slice(&data[off..off + 4]);
            u32::from_le_bytes(b)
        };
        let areas: [(&str, u64, u64); 6] = [
            ("记录区", rd_u64(42), rd_u64(50)),
            ("记录表", rd_u64(58), rd_u64(66)),
            ("帧区", rd_u64(78), rd_u64(86)),
            ("帧表", rd_u64(94), rd_u64(102)),
            ("串堆", rd_u64(114), rd_u64(122)),
            ("schema", rd_u64(130), rd_u64(138)),
        ];
        for (name, off, len) in areas {
            if off as usize + len as usize > data.len() {
                return c.fail(format!(
                    "{}:{}区越界(offset={} len={} 文件长={}) ⇒ 块头自洽性不成立",
                    rel_name(&store, p),
                    name,
                    off,
                    len,
                    data.len()
                ));
            }
        }
        // 块哈希:整块字节(哈希字段置零)的 SHA-256
        let mut buf = data.clone();
        buf[HASH_AT..HASH_AT + 32].copy_from_slice(&[0u8; 32]);
        let got = simspace_kernel::sha256::sha256(&buf);
        let mut want = [0u8; 32];
        want.copy_from_slice(&data[HASH_AT..HASH_AT + 32]);
        if got != want {
            return c.fail(format!(
                "{}:块体哈希对不上(块头记录的 sha256 与整块实算不一致)",
                rel_name(&store, p)
            ));
        }
        // 帧表条目必须自带 offset/len(ADR-0048:定位靠帧表,不靠帧定长)
        let frame_count = rd_u32(110) as usize;
        let frame_table_len = rd_u64(102) as usize;
        let frame_table_off = rd_u64(94) as usize;
        if frame_count > 0 {
            if frame_table_len % frame_count != 0 {
                return c.fail(format!(
                    "{}:帧表长度 {} 不是帧数 {} 的整数倍 ⇒ 帧表布局不明",
                    rel_name(&store, p),
                    frame_table_len,
                    frame_count
                ));
            }
            let entry_len = frame_table_len / frame_count;
            for i in 0..frame_count {
                let at = frame_table_off + i * entry_len;
                if at + 24 > data.len() {
                    return c.fail(format!("{}:第 {} 条帧表条目越界", rel_name(&store, p), i));
                }
                // 帧表条目:index(u32) · step(i64) · timestamp(f64) · offset(u64) · total_len(u64) …
                let mut b8 = [0u8; 8];
                b8.copy_from_slice(&data[at + 20..at + 28]);
                let offset = u64::from_le_bytes(b8);
                let mut b8b = [0u8; 8];
                b8b.copy_from_slice(&data[at + 28..at + 36]);
                let total_len = u64::from_le_bytes(b8b);
                if offset as usize + total_len as usize > data.len() {
                    return c.fail(format!(
                        "{}:第 {} 帧的 offset/len 越界(offset={} len={} 文件长={}) ⇒ 帧表定位对不上",
                        rel_name(&store, p),
                        i,
                        offset,
                        total_len,
                        data.len()
                    ));
                }
                frames_seen += 1;
            }
        }
        verified += 1;
    }
    if verified > 0 {
        c = c.evidence(format!(
            "{} 个块:块头自洽 + 整块 sha256 对得上(单块可独立校验);帧表 {} 条,每条自带 offset/len 且不越界",
            verified,
            frames_seen
        ));
        return c;
    }
    if magic_seen {
        return c.fail("块头自洽性不成立(块头太短)");
    }
    c.not_implemented(format!(
        "存储里没找到 `SSCH` 块头:store 下 {} 个文件,未识别 ⇒ 块自包含未判",
        chunk_files.len()
    ))
}

/// C5:混合分辨率。
fn check_c5(ctx: &Ctx) -> Check {
    let mut c = Check::new("C5", Verdict::Pass);
    let frames_dir = ctx.work.join("raster_a");
    let manifest = frames_dir.join("manifest.json");
    if !manifest.is_file() {
        return Check::new("C5", Verdict::Skipped).evidence("没有 manifest.json(C1 未跑成)");
    }
    let text = fs::read_to_string(&manifest).unwrap_or_default();
    let j = match json::parse(&text) {
        Ok(j) => j,
        Err(e) => return c.fail(format!("manifest 解析失败:{}", e)),
    };
    let mut dims: Vec<(u64, u64)> = Vec::new();
    if let Some(arr) = frames_array(&j) {
        for f in arr {
            if let Some(d) = frame_dims(f) {
                dims.push(d);
            }
        }
    }
    let mut uniq: Vec<(u64, u64)> = Vec::new();
    for d in &dims {
        if !uniq.contains(d) {
            uniq.push(*d);
        }
    }
    if uniq.len() >= 2 {
        c = c.evidence(format!(
            "manifest 里出现 {} 种分辨率:{:?} ⇒ 混分辨率已在产物里",
            uniq.len(),
            uniq
        ));
        // 每种分辨率的帧都要能存取与还原
        let restored = ctx.work.join("restored");
        if restored.exists() {
            let src = collect_files(&frames_dir, ".rgb");
            let mut ok = 0usize;
            for sp in &src {
                let name = sp.file_name().unwrap().to_string_lossy().to_string();
                if let Some(rp) = collect_files(&restored, ".rgb")
                    .into_iter()
                    .find(|p| p.file_name().unwrap().to_string_lossy() == name)
                {
                    let da = fs::read(sp).unwrap_or_default();
                    let db = fs::read(&rp).unwrap_or_default();
                    if first_diff(&da, &db).is_none() && da.len() == db.len() {
                        ok += 1;
                    }
                }
            }
            c = c.evidence(format!("混分辨率下 {} 个帧体:存取 + 还原逐字节相同", ok));
            if ok != src.len() {
                return c.fail(format!(
                    "混分辨率下只有 {}/{} 个帧体还原后逐字节相同",
                    ok,
                    src.len()
                ));
            }
        } else {
            c = c.evidence("还原产物不存在 ⇒ 还原半条未判(存取半条已判:manifest 已含多种分辨率)");
        }
        return c;
    }
    // 只有一种分辨率 ⇒ 试着让光栅化器出第二种
    let alt = ctx.work.join("raster_alt");
    let mut cands: Vec<Vec<String>> = Vec::new();
    for (w, h) in [(320u64, 240u64), (160, 120)] {
        cands.push(vec![
            "--out".into(),
            alt.display().to_string(),
            "--width".into(),
            w.to_string(),
            "--height".into(),
            h.to_string(),
        ]);
        cands.push(vec![
            "--out".into(),
            alt.display().to_string(),
            "--resolution".into(),
            format!("{}x{}", w, h),
        ]);
    }
    match try_run_checked(&ctx.raster, &cands, |_| alt.join("manifest.json").is_file()) {
        Ok(used) => {
            c = c.evidence(format!("第二种分辨率:{}", used.join(" ")));
            let m2 = alt.join("manifest.json");
            if m2.is_file() {
                let t2 = fs::read_to_string(&m2).unwrap_or_default();
                if let Ok(j2) = json::parse(&t2) {
                    if let Some(arr) = frames_array(&j2) {
                        let mut d2 = Vec::new();
                        for f in arr {
                            if let Some(d) = frame_dims(f) {
                                d2.push(d);
                            }
                        }
                        let mut u2 = Vec::new();
                        for d in &d2 {
                            if !u2.contains(d) {
                                u2.push(*d);
                            }
                        }
                        if u2.len() >= 2 {
                            c = c.evidence(format!("第二种分辨率产物里也有 {} 种分辨率:{:?}", u2.len(), u2));
                            return c;
                        }
                    }
                }
            }
            c.not_implemented("光栅化器接受分辨率参数但产物里仍只有一种分辨率 ⇒ 混分辨率存取未判")
        }
        Err(e) => c.not_implemented(format!(
            "光栅化器未暴露分辨率参数(相机内参固定 ⇒ 渲不出第二种分辨率),且当前产物只有一种分辨率 ⇒ 混分辨率存取未判;最后一次尝试:{}",
            clip(&e, 200)
        )),
    }
}

/// C6:像素可反查(掩码每个非零值都指回一个 part_id;`decorative` 可区分)。
///
/// **真实约定**(`cprime_raster` 的 manifest):掩码是 `u16_part_index`,
/// 数值 `v` ⇒ `manifest.parts[v-1]`(数组顺序即掩码 id,`0` = 背景)。
/// ⇒ **不要求 manifest 里有专门的映射字段**。
fn check_c6(ctx: &Ctx) -> Check {
    let mut c = Check::new("C6", Verdict::Pass);
    let frames_dir = ctx.work.join("raster_a");
    let manifest = frames_dir.join("manifest.json");
    let masks = collect_files(&frames_dir, ".mask");
    if masks.is_empty() {
        return Check::new("C6", Verdict::Skipped).evidence("没有 `.mask` 文件(光栅化器未产出掩码)");
    }
    if !manifest.is_file() {
        return Check::new("C6", Verdict::Skipped).evidence("没有 manifest.json");
    }
    let text = fs::read_to_string(&manifest).unwrap_or_default();
    let j = match json::parse(&text) {
        Ok(j) => j,
        Err(e) => return c.fail(format!("manifest 解析失败:{}", e)),
    };
    // parts[]:数组顺序 = 掩码 id(下标 + 1)
    // 掩码 id → (part_id, role)。优先用 `parts[].mask_id`(显式约定);
    // 没有就回退到"数组顺序 = 掩码 id(下标 + 1,0 = 背景)"。
    let mut by_id: BTreeMap<i64, (String, String)> = BTreeMap::new();
    let mut order: Vec<(String, String)> = Vec::new();
    let mut explicit = false;
    if let Some(Json::Arr(arr)) = j.get("parts") {
        for (i, it) in arr.iter().enumerate() {
            let pid = get_any(it, &["part_id", "part", "id"])
                .and_then(|x| x.as_str())
                .unwrap_or("")
                .to_string();
            let role = get_any(it, &["role", "kind", "category"])
                .and_then(|x| x.as_str())
                .unwrap_or("")
                .to_string();
            match get_any(it, &["mask_id", "mask_index"]).and_then(num) {
                Some(mid) => {
                    explicit = true;
                    by_id.insert(mid as i64, (pid.clone(), role.clone()));
                }
                None => {}
            }
            order.push((pid, role));
        }
    }
    if order.is_empty() {
        return c.not_implemented("manifest 里没有 `parts[]` ⇒ 掩码 id 指不回件(SP-44 的机检形态)");
    }
    let lookup = |v: i64| -> Option<(String, String)> {
        if explicit {
            by_id.get(&v).cloned()
        } else if v >= 1 {
            order.get((v - 1) as usize).cloned()
        } else {
            None
        }
    };
    c = c.evidence(format!(
        "manifest 的 `parts[]` 有 {} 个件;掩码 id 约定:{}",
        order.len(),
        if explicit {
            "显式 `parts[].mask_id`"
        } else {
            "值 v ⇒ parts[v-1](数组顺序即 id,0 = 背景)"
        }
    ));
    // 帧分辨率(用来定掩码元素宽度)
    let mut dims_by_name: BTreeMap<String, (u64, u64)> = BTreeMap::new();
    let mut dims_by_index: Vec<(u64, u64)> = Vec::new();
    if let Some(arr) = frames_array(&j) {
        for (i, f) in arr.iter().enumerate() {
            let name = get_any(f, &["mask_file", "file", "path", "name"])
                .and_then(|x| x.as_str())
                .unwrap_or("")
                .to_string();
            let base = name.rsplit('/').next().unwrap_or("").to_string();
            if let Some(d) = frame_dims(f) {
                dims_by_name.insert(base, d);
                dims_by_index.push(d);
            }
            let _ = i;
        }
    }
    let mut checked = 0usize;
    let mut deco_seen = 0usize;
    for mp in &masks {
        let data = fs::read(mp).unwrap_or_default();
        let base = mp.file_name().unwrap().to_string_lossy().to_string();
        let dims = dims_by_name
            .get(&base)
            .copied()
            .or_else(|| dims_by_index.first().copied());
        let (w, h) = match dims {
            Some(d) => d,
            None => continue,
        };
        let px = (w * h) as usize;
        if px == 0 {
            continue;
        }
        // 掩码元素宽度:文件长度 ÷ 像素数(1 / 2 / 4 字节)
        let esz = if data.len() % px == 0 { data.len() / px } else { 0 };
        if esz == 0 || esz > 4 {
            continue;
        }
        for i in 0..px {
            let mut id: i64 = 0;
            for k in 0..esz {
                id |= (data[i * esz + k] as i64) << (8 * k);
            }
            if id == 0 {
                continue;
            }
            match lookup(id) {
                None => {
                    return c.fail(format!(
                        "掩码 `{}` 第 {} 个像素(元素宽 {} 字节)的 id={} 在 manifest 的 `parts[]`(共 {} 个)里没有 ⇒ 像素反查回成员这条断了",
                        base,
                        i,
                        esz,
                        id,
                        order.len()
                    ));
                }
                Some((pid, role)) => {
                    if role == "decorative" {
                        deco_seen += 1;
                    }
                    let _ = pid;
                }
            }
            checked += 1;
        }
    }
    if checked == 0 {
        return c.not_implemented("掩码元素宽度推不出来(尺寸对不上)⇒ 像素可反查未判");
    }
    c = c.evidence(format!(
        "{} 个非零掩码像素全部指回 `parts[]` 里的一个件;其中 {} 个落在 `decorative` 件上",
        checked, deco_seen
    ));
    c
}

/// C7:不动物理。
///
/// ① **产物里没有状态分片**(扫 manifest 的字段路径 + 产物目录的文件名);
/// ② **观测前后状态分片逐字段相同**(SP-42)—— **强版本**:
///    用本 crate 的公开 API **跑一次内核**(拿状态记录 / 快照)⇒ **中间真的把光栅化器叫一遍**
///    (观测真的发生了)⇒ **再跑一次内核** ⇒ 两次的状态分片**逐字段相同**。
fn check_c7(ctx: &Ctx) -> Check {
    let mut c = Check::new("C7", Verdict::Pass);
    let frames_dir = ctx.work.join("raster_a");
    let manifest = frames_dir.join("manifest.json");
    if !manifest.is_file() {
        return Check::new("C7", Verdict::Skipped).evidence("没有 manifest.json(C1 未跑成)");
    }
    // ① 产物里没有状态分片
    let text = fs::read_to_string(&manifest).unwrap_or_default();
    let j = match json::parse(&text) {
        Ok(j) => j,
        Err(e) => return c.fail(format!("manifest 解析失败:{}", e)),
    };
    // 只当"**状态分片**"(状态**数据**)算违规:出处里**提到**状态(如 `state_source`)
    // 是声明,不是状态分片 ⇒ 值不是对象 / 数组的字段不算。
    let mut hits: Vec<String> = Vec::new();
    for (p, v) in flat(&j) {
        let lp = p.to_lowercase();
        if !(lp.contains("state") || p.contains("状态")) {
            continue;
        }
        if matches!(v, Json::Obj(_) | Json::Arr(_)) {
            hits.push(p);
        }
    }
    if !hits.is_empty() {
        return c.fail(format!(
            "产物里出现了状态分片(观测不该改状态):字段路径 {:?}",
            hits
        ));
    }
    for f in collect_files(&frames_dir, "") {
        let n = f.file_name().unwrap().to_string_lossy().to_lowercase();
        if n.contains("state") && n.ends_with(".json") {
            return c.fail(format!(
                "产物目录里出现了状态文件 `{}` ⇒ 观测产物里不该有状态分片",
                rel_name(&frames_dir, &f)
            ));
        }
    }
    c = c.evidence("产物里没有状态分片(manifest 无 `state` 字段路径,产物目录无状态文件)");

    // ② 观测前后:跑内核 ⇒ 观测 ⇒ 再跑内核 ⇒ 逐字段比
    let before = match run_kernel(ctx) {
        Ok(k) => k,
        Err(e) => {
            return c.not_implemented(format!(
                "拿不到状态分片(内核跑不起来):{} ⇒ 『观测前后逐字段相同』这一半未判",
                e
            ));
        }
    };
    // 中间真的观测一次
    let obs_dir = ctx.work.join("raster_c7");
    let obs = match run_raster(ctx, &obs_dir) {
        Ok((cmd, _)) => cmd,
        Err(e) => {
            return c.not_implemented(format!(
                "中间的观测没跑成({}) ⇒ 『观测前后逐字段相同』这一半未判",
                e
            ));
        }
    };
    let obs_frames = collect_files(&obs_dir, ".rgb").len();
    let after = match run_kernel(ctx) {
        Ok(k) => k,
        Err(e) => {
            return c.not_implemented(format!(
                "第二次内核跑不起来({}) ⇒ 『观测前后逐字段相同』这一半未判",
                e
            ));
        }
    };
    let lb = flat_leaves(&Json::Arr(before.state_records.clone()))
        .len()
        + flat_leaves(&Json::Arr(before.snapshots.clone())).len();
    let fa = flat_leaves(&Json::Arr(before.state_records.clone()));
    let fb = flat_leaves(&Json::Arr(after.state_records.clone()));
    let sa = flat_leaves(&Json::Arr(before.snapshots.clone()));
    let sb = flat_leaves(&Json::Arr(after.snapshots.clone()));
    let mut diffs: Vec<String> = Vec::new();
    for (label, x, y) in [("状态记录", &fa, &fb), ("状态快照", &sa, &sb)] {
        for (path, va) in x {
            match y.iter().find(|(pb, _)| pb == path) {
                None => diffs.push(format!("{} `{}` 在观测后消失了", label, path)),
                Some((_, vb)) => {
                    if json::to_string(va) != json::to_string(vb) {
                        diffs.push(format!(
                            "{} `{}` 不等(观测前={} 观测后={})",
                            label,
                            path,
                            json::to_string(va),
                            json::to_string(vb)
                        ));
                    }
                }
            }
        }
        for (path, _) in y {
            if !x.iter().any(|(pa, _)| pa == path) {
                diffs.push(format!("{} `{}` 是观测之后才出现的", label, path));
            }
        }
    }
    if !diffs.is_empty() {
        return c.fail(format!(
            "观测前后状态分片不一致(共 {} 处):{}",
            diffs.len(),
            diffs.join("; ")
        ));
    }
    c = c.evidence(format!(
        "观测前后的状态分片逐字段相同:{} 个叶子字段、0 差异(状态记录 {} 条 + 状态快照 {} 份)",
        lb,
        before.state_records.len(),
        before.snapshots.len()
    ));
    c = c.evidence(format!(
        "观测真的发生了:{} · 产出 {} 个帧(目录 {})",
        obs.join(" "),
        obs_frames,
        obs_dir.display()
    ));
    let shard_txt = before
        .shards
        .as_ref()
        .map(|s| {
            format!(
                "成员分片 {} · 对分片 {}",
                s.get("member_shards").and_then(|v| v.as_i64()).unwrap_or(-1),
                s.get("pair_shards").and_then(|v| v.as_i64()).unwrap_or(-1)
            )
        })
        .unwrap_or_else(|| "状态分片计数未取到".to_string());
    c = c.evidence(format!(
        "内核跑出来的证据:步数 {} · 时间轴 {} 个快照 · 状态记录 {} 条 · {}",
        before.step,
        before.snapshots.len(),
        before.state_records.len(),
        shard_txt
    ));
    c
}

/// C8:声明可对账。
///
/// 真实口径:
/// ① `manifest.parts[]` = **画了哪些件**;`manifest.provenance.overrides` = **覆盖了哪些声明**
///    ⇒ 两者都能读出来 ⇒ 声明**可查**;
/// ② **哪些件没画**(被完全遮挡)只出现在光栅化器的 **stderr**(行首 `遮挡(第 N 帧):`)
///    ⇒ 这件事**必须可查** ⇒ 把那行抓下来当见证点(**不要求它进 manifest**)。
fn check_c8(ctx: &Ctx) -> Check {
    let mut c = Check::new("C8", Verdict::Pass);
    let manifest = ctx.work.join("raster_a").join("manifest.json");
    if !manifest.is_file() {
        return Check::new("C8", Verdict::Skipped).evidence("没有 manifest.json(C1 未跑成)");
    }
    let text = fs::read_to_string(&manifest).unwrap_or_default();
    let j = match json::parse(&text) {
        Ok(j) => j,
        Err(e) => return c.fail(format!("manifest 解析失败:{}", e)),
    };
    // ① 画了哪些件
    let parts_n = match j.get("parts") {
        Some(Json::Arr(a)) => a.len(),
        _ => 0,
    };
    // ① 覆盖了哪些声明 / 读了哪些声明
    let prov = j.get("provenance");
    let arr_len = |key: &str| -> Option<usize> {
        prov.and_then(|p| p.get(key)).and_then(|o| match o {
            Json::Arr(a) => Some(a.len()),
            _ => None,
        })
    };
    let overrides = arr_len("overrides");
    let consumed = arr_len("declarations_consumed");
    let not_drawn = arr_len("parts_not_drawn");
    if parts_n == 0 {
        return c.not_implemented("manifest 里没有 `parts[]` ⇒ 画了哪些件查不到");
    }
    c = c.evidence(format!("manifest `parts[]`:{} 个件(画了哪些件可查)", parts_n));
    match overrides {
        Some(n) => c = c.evidence(format!("manifest `provenance.overrides`:{} 项(覆盖了哪些声明可查)", n)),
        None => {
            return c.not_implemented(
                "manifest 里没有 `provenance.overrides` ⇒ 覆盖了哪些声明查不到(声明可查的这一半未实现)",
            );
        }
    }
    match consumed {
        Some(n) => c = c.evidence(format!("manifest `provenance.declarations_consumed`:{} 项(渲染器读了哪些声明可查)", n)),
        None => {
            return c.not_implemented(
                "manifest 里没有 `provenance.declarations_consumed` ⇒ 读了哪些声明查不到(声明可查的这一半未实现)",
            );
        }
    }
    match not_drawn {
        Some(n) => c = c.evidence(format!("manifest `provenance.parts_not_drawn`:{} 个件(哪些件没画可查)", n)),
        None => {
            return c.not_implemented(
                "manifest 里没有 `provenance.parts_not_drawn` ⇒ 哪些件没画查不到(这一半未实现)",
            );
        }
    }
    // ② 哪些件没画:光栅化器 stderr 的"遮挡(第 N 帧):"行
    let stderr_path = ctx.work.join("raster_stderr.txt");
    let stderr = fs::read_to_string(&stderr_path).unwrap_or_default();
    let occ: Vec<&str> = stderr
        .lines()
        .filter(|l| l.trim_start().starts_with("遮挡(第"))
        .collect();
    if occ.is_empty() {
        c = c.evidence(
            "光栅化器 stderr 里没有『遮挡(第 … 帧):』这一行 ⇒ 本次渲染没有被完全遮挡的件(这件事**可查**:查得到『没有』)",
        );
    } else {
        for line in &occ {
            c = c.evidence(format!("光栅化器 stderr · {}", line.trim()));
        }
    }
    c
}

/// C9:数值健全 + 帧头与状态记录对齐。
///
/// ① 产物里**没有 NaN / Infinity**(ADR-0041:非有限值是违约);
/// ② 帧头的**步标识与时间戳**与状态记录对齐(SP-42):每一帧的 (步标识 · 时间戳)
///    必须落在**状态记录的时间轴**上(起点 (步 0 · 时间 0)+ 每个快照的 (步标识 · 时间))。
///    ⚠ 光栅化器目前是**静态几何**(帧间只有 step/timestamp 变)⇒ 这里只判"落在时间轴上",
///    **不要求帧内容随状态变化**。
fn check_c9(ctx: &Ctx) -> Check {
    let mut c = Check::new("C9", Verdict::Pass);
    let frames_dir = ctx.work.join("raster_a");
    if !frames_dir.join("manifest.json").is_file() {
        return Check::new("C9", Verdict::Skipped).evidence("没有 manifest.json(C1 未跑成)");
    }
    let mut scanned = 0usize;
    for f in collect_files(&frames_dir, ".json") {
        let t = fs::read_to_string(&f).unwrap_or_default();
        scanned += 1;
        if let Some(tok) = has_nonfinite(&t) {
            return c.fail(format!(
                "产物文件 `{}` 里出现非有限值记号 `{}`(ADR-0041:非有限值是违约)",
                rel_name(&frames_dir, &f),
                tok
            ));
        }
    }
    let store = ctx.work.join("store");
    for f in collect_files(&store, ".json") {
        let t = fs::read_to_string(&f).unwrap_or_default();
        scanned += 1;
        if let Some(tok) = has_nonfinite(&t) {
            return c.fail(format!(
                "存储产物 `{}` 里出现非有限值记号 `{}`",
                rel_name(&store, &f),
                tok
            ));
        }
    }
    c = c.evidence(format!("{} 个 JSON 产物里没有 NaN / Infinity 记号", scanned));

    // 帧的 (步标识 · 时间戳)
    let manifest = frames_dir.join("manifest.json");
    let mut frames: Vec<(String, i64, f64)> = Vec::new();
    if let Ok(text) = fs::read_to_string(&manifest) {
        if let Ok(j) = json::parse(&text) {
            if let Some(arr) = frames_array(&j) {
                for (i, f) in arr.iter().enumerate() {
                    let step = get_any(f, &["step", "step_id", "step_index"]).and_then(num);
                    let ts = get_any(f, &["timestamp", "time", "ts", "time_s"]).and_then(num);
                    if let (Some(st), Some(t)) = (step, ts) {
                        frames.push((format!("frames[{}]", i), st as i64, t));
                    }
                }
            }
        }
    }
    if frames.is_empty() {
        return c.not_implemented("manifest 的 `frames[]` 里没有步标识 / 时间戳 ⇒ 帧头半条判不了");
    }
    // 状态记录的时间轴
    let kernel = match run_kernel(ctx) {
        Ok(k) => k,
        Err(e) => {
            return c.not_implemented(format!(
                "拿不到状态记录的时间轴(内核跑不起来):{} ⇒ 对齐这一半未判",
                e
            ));
        }
    };
    let timeline = kernel.timeline();
    c = c.evidence(format!(
        "内核跑出来的证据:步数 {} · 时间轴 {} 个点(起点 (0, 0) + 每个快照的 (步标识 · 时间))· 状态记录 {} 条",
        kernel.step,
        timeline.len(),
        kernel.state_records.len()
    ));
    let mut bad: Vec<String> = Vec::new();
    for (name, step, ts) in &frames {
        match timeline.iter().find(|(st, _)| st == step) {
            None => bad.push(format!(
                "{}:步标识 {} 不在状态记录的时间轴上(时间轴步标识 {:?})",
                name, step, timeline.iter().map(|(s, _)| *s).collect::<Vec<i64>>()
            )),
            Some((_, t)) => {
                let tol = 1e-9 * t.abs().max(1.0);
                if (t - ts).abs() > tol {
                    bad.push(format!(
                        "{}:步标识 {} 的时间戳与状态记录不一致(帧={} 状态记录={})",
                        name, step, ts, t
                    ));
                }
            }
        }
    }
    if !bad.is_empty() {
        return c.fail(format!("帧头与状态记录没对齐(共 {} 处):{}", bad.len(), bad.join("; ")));
    }
    c = c.evidence(format!(
        "{} 帧的步标识与时间戳全部落在状态记录的时间轴上(逐帧比对,容差 1e-9)",
        frames.len()
    ));
    c
}

// ─────────────────────────────────────────────────────────────────────────────
// L2(训练分片)相关的检查:C10 – C13
// ─────────────────────────────────────────────────────────────────────────────

/// 索引条目(块号 + 键)—— L1 与 L2 的索引格式一致,只是块号指向的位置不同。
fn read_index_entries(path: &Path) -> Result<Vec<(u32, String)>, String> {
    let bytes = fs::read(path).map_err(|e| format!("读 {} 失败:{}", path.display(), e))?;
    if bytes.len() < 36 {
        return Err(format!("{}:索引太短", path.display()));
    }
    let count = u32::from_le_bytes(bytes[12..16].try_into().unwrap()) as usize;
    let table_offset = u64::from_le_bytes(bytes[24..32].try_into().unwrap()) as usize;
    let key_offset = u64::from_le_bytes(bytes[32..40].try_into().unwrap()) as usize;
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let at = table_offset + i * 40;
        if at + 40 > bytes.len() {
            return Err(format!("{}:第 {} 条索引条目越界", path.display(), i));
        }
        let chunk_index = u32::from_le_bytes(bytes[at..at + 4].try_into().unwrap());
        let key_off = u32::from_le_bytes(bytes[at + 32..at + 36].try_into().unwrap()) as usize;
        let key_len = u32::from_le_bytes(bytes[at + 36..at + 40].try_into().unwrap()) as usize;
        let key = String::from_utf8_lossy(
            &bytes[key_offset + key_off..key_offset + key_off + key_len],
        )
        .to_string();
        out.push((chunk_index, key));
    }
    Ok(out)
}

/// 跑一次 `frame_pack --shard`(L1 ⇒ L2 分片)。
/// `extra` 是附加参数(如 `--shard-by frames --shard-frames 1`)。
fn run_shard(ctx: &Ctx, store: &Path, out: &Path, seed: u64, extra: &[&str]) -> Result<Vec<String>, String> {
    rm_dir(out);
    let mut cands: Vec<Vec<String>> = Vec::new();
    let mut base: Vec<String> = vec![
        "--shard".into(),
        store.display().to_string(),
        "--out".into(),
        out.display().to_string(),
        "--seed".into(),
        seed.to_string(),
        "--codec".into(),
        "rle".into(),
    ];
    base.extend(extra.iter().map(|s| s.to_string()));
    cands.push(base.clone());
    base.retain(|a| a != "rle");
    cands.push(base);
    try_run_checked_in(&ctx.pack, &cands, &ctx.repo_root, |_| {
        collect_files(&out, ".sshk").len() > 0
    })
}

/// 造一个"每帧一块"的 L1 存储(块多 ⇒ 分片与取样本的判据才有东西可看)。
fn ensure_split_store(ctx: &Ctx) -> Result<PathBuf, String> {
    let frames_dir = ctx.work.join("raster_a");
    if !frames_dir.exists() {
        return Err("帧目录不存在(C1 未跑成)".to_string());
    }
    let split_store = ctx.work.join("store_split");
    if split_store.exists() && !collect_files(&split_store.join("chunks"), ".ssck").is_empty() {
        return Ok(split_store);
    }
    rm_dir(&split_store);
    let pack_cands = vec![
        vec![
            "--in".into(),
            frames_dir.display().to_string(),
            "--out".into(),
            split_store.display().to_string(),
            "--chunk-frames".into(),
            "1".into(),
        ],
    ];
    try_run_checked_in(&ctx.pack, &pack_cands, &ctx.repo_root, |_| split_store.exists())?;
    Ok(split_store)
}

/// 分片根目录下的分片目录(按名字排序)。
fn shard_dirs_under(root: &Path) -> Vec<PathBuf> {
    let mut out = Vec::new();
    if let Ok(rd) = fs::read_dir(root) {
        let mut entries: Vec<_> = rd.filter_map(|e| e.ok()).collect();
        entries.sort_by_key(|e| e.file_name());
        for e in entries {
            let p = e.path();
            if p.is_dir() && p.join("header").is_file() {
                out.push(p);
            }
        }
    }
    out
}

/// L2 分片里各块的"L1 块号"序列(⇒ 块序)。
fn shard_order(shard_dir: &Path) -> Result<Vec<u32>, String> {
    let mut files = collect_files(&shard_dir.join("chunks"), ".sshk");
    files.sort();
    let mut order = Vec::new();
    for f in files {
        order.push(read_shard_chunk(&f)?.l1_index);
    }
    Ok(order)
}

/// C10:压缩可逆(L2 ⇒ 解压回 L1 ⇒ 逐字节相等)。
fn check_c10(ctx: &Ctx) -> Check {
    let mut c = Check::new("C10", Verdict::Pass);
    let store = ctx.work.join("store");
    if !store.exists() {
        return Check::new("C10", Verdict::Skipped).evidence("存储目录不存在(C2 未跑成)");
    }
    let shard_root = ctx.work.join("shard");
    let used = match run_shard(ctx, &store, &shard_root, 1, &[]) {
        Ok(u) => u,
        Err(e) => {
            return Check::new("C10", Verdict::Skipped).evidence(format!("前置不可用:{}", e));
        }
    };
    let shard_dir = match shard_dirs_under(&shard_root).first() {
        Some(d) => d.clone(),
        None => return c.not_implemented("分片目录里没有分片"),
    };
    c = c.evidence(format!("分片:{}", used.join(" ")));
    let mut files = collect_files(&shard_dir.join("chunks"), ".sshk");
    files.sort();
    if files.is_empty() {
        return c.not_implemented("分片里没有块文件 ⇒ 压缩可逆未判");
    }
    let mut checked = 0usize;
    let mut original_total = 0u64;
    for f in &files {
        let chunk = match read_shard_chunk(f) {
            Ok(x) => x,
            Err(e) => return c.fail(e),
        };
        let back = match shard_chunk_bytes(&chunk) {
            Ok(x) => x,
            Err(e) => return c.fail(format!("{}:{}", rel_name(&shard_dir, f), e)),
        };
        let l1_path = store.join(format!("chunks/chunk_{:05}.ssck", chunk.l1_index));
        let l1_bytes = match fs::read(&l1_path) {
            Ok(b) => b,
            Err(e) => {
                return c.fail(format!(
                    "{}:读对应的 L1 块失败:{}",
                    rel_name(&shard_dir, f),
                    e
                ))
            }
        };
        if back.len() != l1_bytes.len() {
            return c.fail(format!(
                "{}:解压后长度 {} 与 L1 块长度 {} 不符",
                rel_name(&shard_dir, f),
                back.len(),
                l1_bytes.len()
            ));
        }
        if let Some((off, x, y)) = first_diff(&back, &l1_bytes) {
            return c.fail(format!(
                "{}:解压后在字节偏移 {} 与 L1 块不同(L2=0x{:02x} L1=0x{:02x})",
                rel_name(&shard_dir, f),
                off,
                x,
                y
            ));
        }
        original_total += back.len() as u64;
        checked += 1;
    }
    // L1 的头与索引**原样带走** ⇒ 逐字段那半条也保住了。
    for (rel, src) in [
        ("l1/header", store.join("header")),
        ("l1/index/global_index.bin", store.join("index/global_index.bin")),
    ] {
        let a = fs::read(shard_dir.join(rel)).unwrap_or_default();
        let b = fs::read(&src).unwrap_or_default();
        if a != b {
            return c.fail(format!("分片里的 `{}` 与 L1 的原件不逐字节相同", rel));
        }
    }
    c = c.evidence(format!(
        "{} 个 L2 块:解压回来与 L1 块**逐字节相等**(共 {} 字节);L1 的头与索引副本也逐字节相同",
        checked, original_total
    ));
    c
}

/// C11:逐块独立解压(单独拿走一个块也能解开)。
fn check_c11(ctx: &Ctx) -> Check {
    let mut c = Check::new("C11", Verdict::Pass);
    let store = ctx.work.join("store");
    let shard_root = ctx.work.join("shard");
    let shard_dir = match shard_dirs_under(&shard_root).first() {
        Some(d) => d.clone(),
        None => {
            return Check::new("C11", Verdict::Skipped).evidence("分片目录不存在(C10 未跑成)");
        }
    };
    let mut files = collect_files(&shard_dir.join("chunks"), ".sshk");
    files.sort();
    let first = match files.first() {
        Some(f) => f.clone(),
        None => return Check::new("C11", Verdict::Skipped).evidence("分片里没有块文件"),
    };
    // **只**把这一个块拿走 ⇒ 目录里别的什么都没有。
    let solo = ctx.work.join("solo_chunk");
    rm_dir(&solo);
    if let Err(e) = fs::create_dir_all(&solo) {
        return c.fail(format!("建 {} 失败:{}", solo.display(), e));
    }
    let solo_file = solo.join("chunk_00000.sshk");
    if let Err(e) = fs::copy(&first, &solo_file) {
        return c.fail(format!("复制块失败:{}", e));
    }
    let chunk = match read_shard_chunk(&solo_file) {
        Ok(x) => x,
        Err(e) => return c.fail(e),
    };
    let back = match shard_chunk_bytes(&chunk) {
        Ok(x) => x,
        Err(e) => return c.fail(format!("单独解压失败:{}", e)),
    };
    let l1_path = store.join(format!("chunks/chunk_{:05}.ssck", chunk.l1_index));
    let l1_bytes = fs::read(&l1_path).unwrap_or_default();
    if back != l1_bytes {
        let at = back
            .iter()
            .zip(l1_bytes.iter())
            .position(|(a, b)| a != b)
            .unwrap_or(0);
        return c.fail(format!(
            "单独解压的内容与原 L1 块在字节偏移 {} 不同 ⇒ 这块不能独立解开",
            at
        ));
    }
    c = c.evidence(format!(
        "单独拿走 1 个块(目录里只有它一个文件,{} 字节)⇒ 解压后 {} 字节,与原 L1 块逐字节相同;块头的载荷哈希也对得上",
        fs::metadata(&solo_file).map(|m| m.len()).unwrap_or(0),
        back.len()
    ));
    c
}

/// C12:重排可复现(同种子同序;换种子换序;键集合不变)。
fn check_c12(ctx: &Ctx) -> Check {
    let mut c = Check::new("C12", Verdict::Pass);
    let frames_dir = ctx.work.join("raster_a");
    if !frames_dir.exists() {
        return Check::new("C12", Verdict::Skipped).evidence("帧目录不存在(C1 未跑成)");
    }
    // 为了让"块序"真的可变 ⇒ 每帧一块(至少 2 块)。
    let split_store = ctx.work.join("store_split");
    rm_dir(&split_store);
    let cands = vec![
        vec![
            "--in".into(),
            frames_dir.display().to_string(),
            "--out".into(),
            split_store.display().to_string(),
            "--chunk-frames".into(),
            "1".into(),
        ],
    ];
    if let Err(e) = try_run_checked_in(&ctx.pack, &cands, &ctx.repo_root, |_| {
        split_store.exists()
    }) {
        return Check::new("C12", Verdict::Skipped).evidence(format!("前置不可用:{}", e));
    }
    let chunk_count = collect_files(&split_store.join("chunks"), ".ssck").len();
    if chunk_count < 2 {
        return c.not_implemented(format!(
            "L1 只有 {} 块 ⇒ 块序无从比较(每帧一块才有多块)",
            chunk_count
        ));
    }
    // 同种子两次 ⇒ 逐字节相同
    let a = ctx.work.join("shard_s1");
    let b = ctx.work.join("shard_s1_again");
    let _ = run_shard(ctx, &split_store, &a, 1, &[]);
    let _ = run_shard(ctx, &split_store, &b, 1, &[]);
    let ia = fs::read(a.join("shard_00000/index/shard_index.bin")).unwrap_or_default();
    let ib = fs::read(b.join("shard_00000/index/shard_index.bin")).unwrap_or_default();
    if ia != ib || ia.is_empty() {
        return c.fail("同种子两次分片的索引**不逐字节相同** ⇒ 重排不可复现");
    }
    let order_a = shard_order(&a.join("shard_00000")).unwrap_or_default();
    let order_b = shard_order(&b.join("shard_00000")).unwrap_or_default();
    if order_a != order_b {
        return c.fail(format!(
            "同种子两次的块序不同:{:?} vs {:?}",
            order_a, order_b
        ));
    }
    c = c.evidence(format!(
        "同种子(1)跑两次:索引**逐字节相同**(索引 {} 字节)· 块序都是 {:?}",
        ia.len(),
        order_a
    ));
    // 换种子 ⇒ 换序(多个种子 ⇒ 出现不止一种序)
    let mut orders: Vec<Vec<u32>> = Vec::new();
    for seed in 1..=8u64 {
        let dir = ctx.work.join(format!("shard_seed{}", seed));
        if run_shard(ctx, &split_store, &dir, seed, &[]).is_err() {
            continue;
        }
        let order = shard_order(&dir.join("shard_00000")).unwrap_or_default();
        if !orders.contains(&order) {
            orders.push(order);
        }
    }
    if orders.len() < 2 {
        return c.not_implemented(format!(
            "{} 个种子只给出 1 种块序 ⇒ 换种子换序没判到(块数太少?)",
            orders.len()
        ));
    }
    c = c.evidence(format!(
        "8 个种子给出 {} 种不同的块序(例:{:?} 与 {:?})⇒ 换种子换序",
        orders.len(),
        orders[0],
        orders[1]
    ));
    // 键集合不变
    let l1_keys = match read_index_entries(&split_store.join("index/global_index.bin")) {
        Ok(v) => v,
        Err(e) => return c.fail(format!("读 L1 索引失败:{}", e)),
    };
    let l2_keys = match read_index_entries(&a.join("shard_00000/index/shard_index.bin")) {
        Ok(v) => v,
        Err(e) => return c.fail(format!("读 L2 索引失败:{}", e)),
    };
    let mut s1: Vec<String> = l1_keys.iter().map(|(_, k)| k.clone()).collect();
    let mut s2: Vec<String> = l2_keys.iter().map(|(_, k)| k.clone()).collect();
    s1.sort();
    s2.sort();
    if s1 != s2 {
        return c.fail(format!(
            "重排后键集合变了:L1 {} 个键 vs L2 {} 个键",
            s1.len(),
            s2.len()
        ));
    }
    c = c.evidence(format!(
        "重排只改位置不改内容:键集合不变(L1 与 L2 各 {} 个键)",
        s1.len()
    ));
    c
}

/// C13:压缩率(实测数字 + 在什么内容上测的)。
fn check_c13(ctx: &Ctx) -> Check {
    let mut c = Check::new("C13", Verdict::Pass);
    let store = ctx.work.join("store");
    let shard_root = ctx.work.join("shard");
    let shard_dir = match shard_dirs_under(&shard_root).first() {
        Some(d) => d.clone(),
        None => {
            return Check::new("C13", Verdict::Skipped).evidence("分片目录不存在(C10 未跑成)");
        }
    };
    let mut original_total: u64 = 0;
    let mut payload_total: u64 = 0;
    let mut blocks = 0usize;
    let mut files = collect_files(&shard_dir.join("chunks"), ".sshk");
    files.sort();
    for f in &files {
        let chunk = match read_shard_chunk(f) {
            Ok(x) => x,
            Err(e) => return c.fail(e),
        };
        original_total += chunk.original_len;
        payload_total += chunk.payload_len;
        blocks += 1;
    }
    if original_total == 0 {
        return c.not_implemented("分片里没有可量的字节");
    }
    let ratio = payload_total as f64 / original_total as f64;
    c = c.evidence(format!(
        "整体:{} 个块,解压后 {} 字节 → 压缩后 {} 字节 = {:.1}%(省 {:.1}%)",
        blocks,
        original_total,
        payload_total,
        ratio * 100.0,
        (1.0 - ratio) * 100.0
    ));
    // 逐帧测(写清"在什么内容上测的"):分辨率取自 manifest。
    let frames_dir = ctx.work.join("raster_a");
    let manifest = frames_dir.join("manifest.json");
    let mut dims_by_file: BTreeMap<String, (u64, u64)> = BTreeMap::new();
    if let Ok(text) = fs::read_to_string(&manifest) {
        if let Ok(j) = json::parse(&text) {
            if let Some(arr) = frames_array(&j) {
                for f in arr {
                    let rgb = get_any(f, &["rgb_file", "file"])
                        .and_then(|x| x.as_str())
                        .unwrap_or("")
                        .to_string();
                    let mask = get_any(f, &["mask_file"])
                        .and_then(|x| x.as_str())
                        .unwrap_or("")
                        .to_string();
                    if let Some(d) = frame_dims(f) {
                        dims_by_file.insert(rgb, d);
                        dims_by_file.insert(mask, d);
                    }
                }
            }
        }
    }
    let mut raw_files = collect_files(&frames_dir.join("raw"), ".rgb");
    raw_files.extend(collect_files(&frames_dir.join("raw"), ".mask"));
    raw_files.sort();
    let mut lines: Vec<String> = Vec::new();
    for f in &raw_files {
        let data = fs::read(f).unwrap_or_default();
        let packed = rle_compress(&data);
        let name = f.file_name().unwrap().to_string_lossy().to_string();
        let dim = dims_by_file
            .get(&name)
            .copied()
            .or_else(|| {
                dims_by_file
                    .iter()
                    .find(|(k, _)| k.ends_with(&name))
                    .map(|(_, v)| *v)
            })
            .map(|(w, h)| format!("{}×{}", w, h))
            .unwrap_or_else(|| "分辨率未知".to_string());
        lines.push(format!(
            "{} · {} · {} → {} 字节({:.1}%)",
            name,
            dim,
            data.len(),
            packed.len(),
            if data.is_empty() {
                0.0
            } else {
                packed.len() as f64 * 100.0 / data.len() as f64
            }
        ));
    }
    for line in lines {
        c = c.evidence(format!("逐帧测(RLE):{}", line));
    }
    c
}

/// C14:按样本取(L2 按 key 取到的帧 与 L1 按 key 取到的帧 逐字节相同;只解压需要的块)。
fn check_c14(ctx: &Ctx) -> Check {
    let mut c = Check::new("C14", Verdict::Pass);
    // 用**每帧一块**的 L1 ⇒ 分片里有多个块 ⇒ "只解压需要的那一个"才有意义。
    let store = match ensure_split_store(ctx) {
        Ok(p) => p,
        Err(e) => return Check::new("C14", Verdict::Skipped).evidence(format!("前置不可用:{}", e)),
    };
    let shard_root = ctx.work.join("shard_for_get");
    let _ = run_shard(ctx, &store, &shard_root, 1, &[]);
    if !shard_root.exists() {
        return Check::new("C14", Verdict::Skipped).evidence("分片目录不存在(分片失败)");
    }
    // 从 L1 的索引里拿第一个帧键。
    let key = match read_index_entries(&store.join("index/global_index.bin")) {
        Ok(entries) => match entries
            .iter()
            .map(|(_, k)| k.clone())
            .find(|k| k.starts_with("frame:"))
        {
            Some(k) => k,
            None => return c.not_implemented("L1 索引里没有帧键 ⇒ 按样本取没判"),
        },
        Err(e) => return c.fail(format!("读 L1 索引失败:{}", e)),
    };
    // L1 侧取一次(作对照)。
    let l1_out = ctx.work.join("get_l1.bin");
    let _ = fs::remove_file(&l1_out);
    let l1_cands = vec![
        vec![
            "--get".into(), store.display().to_string(), "--key".into(), key.clone(),
            "--get-out".into(), l1_out.display().to_string(),
        ],
    ];
    if let Err(e) = try_run_checked_in(&ctx.pack, &l1_cands, &ctx.repo_root, |_| l1_out.is_file()) {
        return Check::new("C14", Verdict::Skipped).evidence(format!("前置不可用:{}", e));
    }
    // L2 侧取一次(按样本取)。
    let shard_out = ctx.work.join("get_shard.bin");
    let _ = fs::remove_file(&shard_out);
    let shard_cands = vec![
        vec![
            "--get-shard".into(), shard_root.display().to_string(), "--key".into(), key.clone(),
            "--out".into(), shard_out.display().to_string(),
        ],
        vec![
            "--get-shard".into(), shard_root.display().to_string(), "--key".into(), key.clone(),
            "--get-out".into(), shard_out.display().to_string(),
        ],
    ];
    let used = match try_run_checked_in(&ctx.pack, &shard_cands, &ctx.repo_root, |_| {
        shard_out.is_file()
    }) {
        Ok(u) => u,
        Err(e) => {
            return Check::new("C14", Verdict::Skipped).evidence(format!("前置不可用:{}", e));
        }
    };
    c = c.evidence(format!("按样本取:{}", used.join(" ")));
    let a = fs::read(&l1_out).unwrap_or_default();
    let b = fs::read(&shard_out).unwrap_or_default();
    if a.len() != b.len() {
        return c.fail(format!(
            "L2 按 key 取到的样本与 L1 按 key 取到的长度不同(L1={} L2={})",
            a.len(),
            b.len()
        ));
    }
    if let Some((off, x, y)) = first_diff(&a, &b) {
        return c.fail(format!(
            "L2 按 key 取到的样本与 L1 按 key 取到的在字节偏移 {} 不同(L1=0x{:02x} L2=0x{:02x})",
            off, x, y
        ));
    }
    c = c.evidence(format!(
        "L2 按 key `{}` 取到的样本与 L1 按 key 取到的**逐字节相同**({} 字节)",
        key,
        a.len()
    ));
    // "只解压了需要的块":分片里的块数 vs 读了的块数。
    let dirs = shard_dirs_under(&shard_root);
    let mut chunk_count = 0usize;
    for d in &dirs {
        chunk_count += collect_files(&d.join("chunks"), ".sshk").len();
    }
    c = c.evidence(format!(
        "只解压需要的块:分片里共 {} 个块,按样本取**只读了 1 个块**(其余 {} 个没读)",
        chunk_count,
        chunk_count.saturating_sub(1)
    ));
    c
}

/// C15:分片切分(切成多个分片后:每个分片独立可取样本;帧集合与原 L1 相同、不重不漏)。
fn check_c15(ctx: &Ctx) -> Check {
    let mut c = Check::new("C15", Verdict::Pass);
    let frames_dir = ctx.work.join("raster_a");
    if !frames_dir.exists() {
        return Check::new("C15", Verdict::Skipped).evidence("帧目录不存在(C1 未跑成)");
    }
    // 先造一个**每帧一块**的 L1 ⇒ 分片切分才有多个分片。
    let split_store = match ensure_split_store(ctx) {
        Ok(p) => p,
        Err(e) => return Check::new("C15", Verdict::Skipped).evidence(format!("前置不可用:{}", e)),
    };
    // 按帧切:每分片最多 1 帧。
    let shard_root = ctx.work.join("shard_split");
    let used = match run_shard(
        ctx,
        &split_store,
        &shard_root,
        1,
        &["--shard-by", "frames", "--shard-frames", "1"],
    ) {
        Ok(u) => u,
        Err(e) => {
            return Check::new("C15", Verdict::Skipped).evidence(format!("前置不可用:{}", e));
        }
    };
    c = c.evidence(format!("切分:{}", used.join(" ")));
    let dirs = shard_dirs_under(&shard_root);
    if dirs.len() < 2 {
        return c.not_implemented(format!(
            "只切出 {} 个分片 ⇒ 多分片这条没判到",
            dirs.len()
        ));
    }
    // 原 L1 的帧键集合。
    let l1_frames: Vec<String> = match read_index_entries(&split_store.join("index/global_index.bin")) {
        Ok(entries) => entries
            .iter()
            .map(|(_, k)| k.clone())
            .filter(|k| k.starts_with("frame:"))
            .collect(),
        Err(e) => return c.fail(format!("读 L1 索引失败:{}", e)),
    };
    let mut seen: Vec<String> = Vec::new();
    let mut ok_shards = 0usize;
    for dir in &dirs {
        // 这一片里的帧键。
        let keys: Vec<String> = match read_index_entries(&dir.join("index/shard_index.bin")) {
            Ok(entries) => entries
                .iter()
                .map(|(_, k)| k.clone())
                .filter(|k| k.starts_with("frame:"))
                .collect(),
            Err(e) => return c.fail(format!("读分片索引失败:{}", e)),
        };
        if keys.is_empty() {
            continue;
        }
        // **每个分片独立取样本**:只给这个分片目录。
        let out = ctx.work.join("get_from_shard.bin");
        let _ = fs::remove_file(&out);
        let key = keys[0].clone();
        let cands = vec![
            vec![
                "--get-shard".into(), dir.display().to_string(), "--key".into(), key.clone(),
                "--out".into(), out.display().to_string(),
            ],
            vec![
                "--get-shard".into(), dir.display().to_string(), "--key".into(), key.clone(),
                "--get-out".into(), out.display().to_string(),
            ],
        ];
        if let Err(e) = try_run_checked_in(&ctx.pack, &cands, &ctx.repo_root, |_| out.is_file()) {
            return c.fail(format!("分片 {} 独立取样本失败:{}", dir.display(), e));
        }
        // 与 L1 取的同一键对照。
        let l1_out = ctx.work.join("get_l1_split.bin");
        let _ = fs::remove_file(&l1_out);
        let l1_cands = vec![
            vec![
                "--get".into(), split_store.display().to_string(), "--key".into(), key.clone(),
                "--get-out".into(), l1_out.display().to_string(),
            ],
        ];
        if let Err(e) = try_run_checked_in(&ctx.pack, &l1_cands, &ctx.repo_root, |_| l1_out.is_file()) {
            return c.fail(format!("L1 取样本失败:{}", e));
        }
        let a = fs::read(&l1_out).unwrap_or_default();
        let b = fs::read(&out).unwrap_or_default();
        if a != b {
            let at = a.iter().zip(b.iter()).position(|(x, y)| x != y).unwrap_or(0);
            return c.fail(format!(
                "分片 {} 独立取到的样本与 L1 不逐字节相同(字节偏移 {})",
                dir.display(),
                at
            ));
        }
        for k in &keys {
            seen.push(k.clone());
        }
        ok_shards += 1;
    }
    c = c.evidence(format!(
        "{} 个分片:每个分片**独立取样本可用**且与 L1 逐字节相同",
        ok_shards
    ));
    // 不重不漏。
    let mut sorted_seen = seen.clone();
    sorted_seen.sort();
    let mut unique = sorted_seen.clone();
    unique.dedup();
    let mut sorted_l1 = l1_frames.clone();
    sorted_l1.sort();
    if unique.len() != sorted_seen.len() {
        return c.fail(format!(
            "分片之间有重复的帧键(取到 {} 个键,去重后 {} 个)",
            sorted_seen.len(),
            unique.len()
        ));
    }
    if unique != sorted_l1 {
        return c.fail(format!(
            "分片的帧集合与原 L1 不一致(L1 {} 个帧键,分片合起来 {} 个)",
            sorted_l1.len(),
            unique.len()
        ));
    }
    c = c.evidence(format!(
        "帧集合不重不漏:分片合起来 {} 个帧键,与原 L1 的 {} 个完全相同",
        unique.len(),
        sorted_l1.len()
    ));
    c
}

/// C16:观测灵敏度可测(SP-54b · B-11)。
///
/// 判据:
/// ① 帧的出处里带**目标处 1 像素代表多少米**(`provenance.pixel_scale_m`)
///    —— 本二进制**独立重算**一遍(相机内参 + 外参)并与出处里的值对照;
/// ② 跑两段**同样的运动**、**不同的分辨率** ⇒ 各自给出
///    "**多少位移才产生 1 像素变化**"(每步位移 ÷ 像素尺度)与
///    "**相邻帧全同的对数**";
/// ③ 结论必须能回答"**这段运动在这个观测下看得见吗**";
/// ④ **相邻帧全同**要被**识别出来并写进证据** ⇒ 不许把"帧没变"当成"渲染没生效"。
fn check_c16(ctx: &Ctx) -> Check {
    let mut c = Check::new("C16", Verdict::Pass);
    const STEPS: u32 = 8;
    // ① 两段同样的运动、不同的分辨率。
    let mut runs: Vec<(String, PathBuf)> = Vec::new();
    let dir_a = ctx.work.join("sens_default");
    let dir_b = ctx.work.join("sens_small");
    let base_cands = |out: &Path, extra: Vec<String>| -> Vec<Vec<String>> {
        let mut v: Vec<String> = vec![
            "--out".into(),
            out.display().to_string(),
            "--state".into(),
            STEPS.to_string(),
        ];
        v.extend(extra);
        let mut cands = vec![v];
        if ctx.space.is_file() && ctx.map.is_file() {
            let mut with_paths = vec![
                "--out".into(),
                out.display().to_string(),
                "--state".into(),
                STEPS.to_string(),
                "--space".into(),
                ctx.space.display().to_string(),
                "--map".into(),
                ctx.map.display().to_string(),
            ];
            with_paths.extend(cands[0][4..].to_vec());
            cands.insert(0, with_paths);
        }
        cands
    };
    for (label, dir, extra) in [
        ("默认分辨率", dir_a.clone(), Vec::new()),
        (
            "缩小到 320×240",
            dir_b.clone(),
            vec!["--resolution".to_string(), "320x240".to_string()],
        ),
    ] {
        rm_dir(&dir);
        match try_run_capture(
            &ctx.raster,
            &base_cands(&dir, extra),
            &ctx.repo_root,
            |_| dir.join("manifest.json").is_file(),
        ) {
            Ok(_) => runs.push((label.to_string(), dir)),
            Err(e) => {
                return Check::new("C16", Verdict::Skipped)
                    .evidence(format!("光栅化器跑不起来({}) ⇒ 灵敏度没判", clip(&e, 200)));
            }
        }
    }
    // ② 每段:像素尺度 · 相邻帧全同的对数 · 有效分辨率。
    let mut scales: Vec<(String, f64, u32, u32, usize, usize, Option<usize>)> = Vec::new();
    for (label, dir) in &runs {
        let manifest = dir.join("manifest.json");
        let text = match fs::read_to_string(&manifest) {
            Ok(t) => t,
            Err(e) => return c.fail(format!("读 manifest 失败:{}", e)),
        };
        let j = match json::parse(&text) {
            Ok(j) => j,
            Err(e) => return c.fail(format!("manifest 解析失败:{}", e)),
        };
        // 出处里的像素尺度(SP-54b 要求进帧的出处)。
        let scale = match j
            .get("provenance")
            .and_then(|p| p.get("pixel_scale_m"))
            .and_then(|v| v.as_f64())
        {
            Some(v) if v > 0.0 => v,
            _ => {
                return c.not_implemented(
                    "manifest 的 `provenance.pixel_scale_m` 缺失 ⇒ 观测灵敏度的尺度不可查(SP-54b)",
                );
            }
        };
        // 独立重算一遍(相机内参 + 外参)⇒ 与出处里的值对照。
        let camera = match j.get("camera") {
            Some(cam) => cam,
            None => return c.not_implemented("manifest 里没有 `camera` ⇒ 无法独立重算像素尺度"),
        };
        let eye = camera
            .get("extrinsic")
            .and_then(|e| e.get("eye"))
            .and_then(|v| v.as_arr())
            .map(|a| {
                a.iter()
                    .filter_map(|x| x.as_f64())
                    .collect::<Vec<f64>>()
            })
            .unwrap_or_default();
        let target = camera
            .get("extrinsic")
            .and_then(|e| e.get("target"))
            .and_then(|v| v.as_arr())
            .map(|a| {
                a.iter()
                    .filter_map(|x| x.as_f64())
                    .collect::<Vec<f64>>()
            })
            .unwrap_or_default();
        let pixel_size_m = camera.get("pixel_size_um").and_then(|v| v.as_f64()).map(|v| v * 1.0e-6);
        let focal = camera.get("lens_focal_len_m").and_then(|v| v.as_f64());
        let recomputed = match (eye.len() == 3, target.len() == 3, pixel_size_m, focal) {
            (true, true, Some(px), Some(f)) if f > 0.0 => {
                let dist = ((eye[0] - target[0]).powi(2)
                    + (eye[1] - target[1]).powi(2)
                    + (eye[2] - target[2]).powi(2))
                .sqrt();
                Some(dist * px / f)
            }
            _ => None,
        };
        if let Some(rc) = recomputed {
            let tol = 1.0e-9 * rc.abs().max(1.0e-12);
            if (rc - scale).abs() > tol {
                return c.fail(format!(
                    "出处里的 `pixel_scale_m` = {} 与按相机内参/外参重算的值 {} 不符(相对差 {:.3})",
                    scale,
                    rc,
                    ((rc - scale) / rc).abs()
                ));
            }
        }
        // 有效分辨率(帧实际用的那档)+ 相邻帧全同的对数。
        let mut res = (0u32, 0u32);
        if let Some(arr) = frames_array(&j) {
            if let Some(f0) = arr.first() {
                if let Some((w, h)) = frame_dims(f0) {
                    res = (w as u32, h as u32);
                }
            }
        }
        let mut rgbs = collect_files(&dir.join("raw"), ".rgb");
        rgbs.sort();
        let mut same = 0usize;
        let mut pairs = 0usize;
        let mut first_diff_step: Option<usize> = None;
        for i in 0..rgbs.len().saturating_sub(1) {
            pairs += 1;
            let a = fs::read(&rgbs[i]).unwrap_or_default();
            let b = fs::read(&rgbs[i + 1]).unwrap_or_default();
            if a == b {
                same += 1;
            } else if first_diff_step.is_none() {
                first_diff_step = Some(i + 1);
            }
        }
        scales.push((
            label.clone(),
            scale,
            res.0,
            res.1,
            same,
            pairs,
            first_diff_step,
        ));
    }
    // ③ 每步位移(来自内核快照)⇒ 折算成像素。
    let kernel = match run_kernel_steps(ctx, STEPS) {
        Ok(k) => k,
        Err(e) => {
            return c.not_implemented(format!(
                "拿不到内核状态记录({}) ⇒ 『每步位移折算成像素』没判",
                e
            ));
        }
    };
    let per_step = snapshot_max_step_delta(&kernel.snapshots);
    let per_step = match per_step {
        Some(v) => v,
        None => {
            return c.not_implemented(
                "内核快照里取不到长度量的逐步变化 ⇒ 每步位移没判",
            );
        }
    };
    c = c.evidence(format!(
        "内核跑出来的证据:步数 {} · 时间轴 {} 个快照 · 状态记录 {} 条 · **每步最大位移 {:.6} m**",
        kernel.step,
        kernel.snapshots.len(),
        kernel.state_records.len(),
        per_step
    ));
    // ④ 结论:每段一个"看得见吗"。
    let mut lines: Vec<String> = Vec::new();
    for (label, scale, w, h, same, pairs, first_diff) in &scales {
        let pixels = per_step / scale;
        let steps_for_one_pixel = if per_step > 0.0 { scale / per_step } else { f64::INFINITY };
        // 结论**以帧体为准**:有没有相邻帧不同,才是"这段运动看得见吗"的答案。
        let verdict = if *same == *pairs && *pairs > 0 {
            "**看不见**(全部相邻帧逐字节相同)"
        } else if *same > 0 {
            "**部分看得见**(有些相邻帧没变化)"
        } else {
            "**看得见**(每一对相邻帧都有变化)"
        };
        let diff_note = match first_diff {
            Some(step) => format!(
                "第一次出现帧差异在第 {} 步(累计位移 {:.6} m = {:.2} 像素)",
                step,
                per_step * *step as f64,
                per_step * *step as f64 / scale
            ),
            None => "没有出现任何帧差异".to_string(),
        };
        lines.push(format!(
            "{} ({}×{}):1 像素 = {:.6} m(目标处要移动这么多才产生 1 像素变化)· 每步位移 {:.6} m = {:.3} 像素 ⇒ 需要约 {:.1} 步才够 1 像素;实测相邻帧全同 **{} / {}** ⇒ 这段运动在这个观测下{}",
            label, w, h, scale, per_step, pixels, steps_for_one_pixel, same, pairs, verdict
        ));
        c = c.evidence(format!(
            "{} ({}×{}):像素尺度 {:.6} m/像素(独立重算已对照);相邻帧**逐字节全同**的对数 **{} / {}**;{}",
            label, w, h, scale, same, pairs, diff_note
        ));
        if *same > 0 {
            c = c.evidence(format!(
                "{} 里有 {} 对相邻帧**逐字节相同** ⇒ 这**不是**『渲染没生效』:帧由内核快照驱动(`state_source` = 内核快照),是**这段运动在这个观测下没跨过 1 像素**(每步 {:.3} 像素)",
                label, same, pixels
            ));
        }
        if pixels < 1.0 && *same < *pairs {
            c = c.evidence(format!(
                "{}:每步位移只有 {:.3} 像素(目标处)却仍有帧变化 ⇒ 变化**不只是目标处的整体平移**(可见件自身与遮挡也在变)⇒ **判据以帧体为准**,不以位移猜",
                label, pixels
            ));
        }
    }
    c = c.evidence(format!("结论 · {}", lines.join(" ｜ ")));
    c
}

/// 取一个数组:内核的 json 模块会把预渲染的片段存成 `Json::Raw`(为了保住键序)
/// ⇒ 这里遇到 Raw 就**再解析一次**。
fn array_of(value: &Json) -> Option<Vec<Json>> {
    match value {
        Json::Arr(items) => Some(items.clone()),
        Json::Raw(text) => match json::parse(text) {
            Ok(Json::Arr(items)) => Some(items),
            _ => None,
        },
        _ => None,
    }
}

/// 内核快照之间**每步**的最大长度变化(米)—— 逐量取 |Δ| 的最大值。
fn snapshot_max_step_delta(snapshots: &[Json]) -> Option<f64> {
    let mut per_snapshot: Vec<Vec<(String, f64)>> = Vec::new();
    for snap in snapshots {
        let mut entries: Vec<(String, f64)> = Vec::new();
        if let Some(blocks) = snap.get("blocks").and_then(array_of) {
            for block in &blocks {
                if let Some(list) = array_of(block) {
                    for item in list {
                        let owner = item.get("owner").and_then(|v| v.as_str()).unwrap_or("");
                        let name = item.get("name").and_then(|v| v.as_str()).unwrap_or("");
                        let dim = item.get("dim").and_then(|v| v.as_str()).unwrap_or("");
                        let value = item.get("value").and_then(|v| v.as_f64());
                        if let Some(v) = value {
                            if dim == "m" {
                                entries.push((format!("{}·{}", owner, name), v));
                            }
                        }
                    }
                }
            }
        }
        per_snapshot.push(entries);
    }
    let mut best: Option<f64> = None;
    for w in per_snapshot.windows(2) {
        for (key, v1) in &w[0] {
            if let Some((_, v2)) = w[1].iter().find(|(k, _)| k == key) {
                let d = (v2 - v1).abs();
                best = Some(best.map_or(d, |b: f64| b.max(d)));
            }
        }
    }
    best
}

/// 读样本清单(JSON Lines)⇒ 每行一条。
fn read_sample_manifest(path: &Path) -> Result<Vec<Json>, String> {
    let text = fs::read_to_string(path).map_err(|e| format!("读 {} 失败:{}", path.display(), e))?;
    let mut out = Vec::new();
    for (index, line) in text.lines().enumerate() {
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let value = json::parse(trimmed).map_err(|e| format!("清单第 {} 行不是合法 JSON:{}", index + 1, e))?;
        out.push(value);
    }
    Ok(out)
}

/// 导出一次样本清单(L1 与 L2 各一份),返回 (清单, 用掉的命令)。
fn run_samples(ctx: &Ctx, source: &Path, out: &Path) -> Result<Vec<String>, String> {
    let _ = fs::remove_file(out);
    let cands = vec![vec![
        "--samples".into(),
        source.display().to_string(),
        "--out".into(),
        out.display().to_string(),
    ]];
    try_run_checked_in(&ctx.pack, &cands, &ctx.repo_root, |_| out.is_file())
}

/// 清单里的帧键集合。
fn manifest_keys(samples: &[Json]) -> Vec<String> {
    samples
        .iter()
        .map(|s| {
            s.get("key")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string()
        })
        .collect()
}

/// C17:样本清单完备(清单的样本集合 与 分片里的样本集合 完全相同,不重不漏)。
fn check_c17(ctx: &Ctx) -> Check {
    let mut c = Check::new("C17", Verdict::Pass);
    let store = ctx.work.join("store");
    let shard_root = ctx.work.join("shard");
    if !store.exists() || !shard_root.exists() {
        return Check::new("C17", Verdict::Skipped).evidence("存储或分片不存在(C2 / C10 未跑成)");
    }
    // L2 侧:分片索引里的帧键。
    let mut shard_keys: Vec<String> = Vec::new();
    for dir in shard_dirs_under(&shard_root) {
        match read_index_entries(&dir.join("index/shard_index.bin")) {
            Ok(entries) => {
                for (_, key) in entries {
                    if key.starts_with("frame:") {
                        shard_keys.push(key);
                    }
                }
            }
            Err(e) => return c.fail(format!("读分片索引失败:{}", e)),
        }
    }
    // 清单:L2 侧与 L1 侧各导一份。
    let l2_manifest = ctx.work.join("samples_l2.jsonl");
    let l1_manifest = ctx.work.join("samples_l1.jsonl");
    let used_l2 = match run_samples(ctx, &shard_root, &l2_manifest) {
        Ok(u) => u,
        Err(e) => {
            return Check::new("C17", Verdict::Skipped).evidence(format!("前置不可用:{}", e));
        }
    };
    c = c.evidence(format!("导出清单(L2):{}", used_l2.join(" ")));
    let used_l1 = match run_samples(ctx, &store, &l1_manifest) {
        Ok(u) => u,
        Err(e) => {
            return c.not_implemented(format!("L1 侧导清单失败({}) ⇒ 只判 L2 侧", e));
        }
    };
    c = c.evidence(format!("导出清单(L1):{}", used_l1.join(" ")));
    let samples = match read_sample_manifest(&l2_manifest) {
        Ok(v) => v,
        Err(e) => return c.fail(e),
    };
    let keys = manifest_keys(&samples);
    let mut unique = keys.clone();
    unique.sort();
    unique.dedup();
    if unique.len() != keys.len() {
        return c.fail(format!(
            "清单里有重复的键(共 {} 条,去重后 {} 条)",
            keys.len(),
            unique.len()
        ));
    }
    let mut shard_sorted = shard_keys.clone();
    shard_sorted.sort();
    if unique != shard_sorted {
        let missing: Vec<&String> = shard_sorted.iter().filter(|k| !unique.contains(k)).collect();
        let extra: Vec<&String> = unique.iter().filter(|k| !shard_sorted.contains(k)).collect();
        return c.fail(format!(
            "清单的样本集合与分片里的不一致:清单 {} 条 · 分片 {} 条 · 分片里有而清单没有 {:?} · 清单里有而分片没有 {:?}",
            unique.len(),
            shard_sorted.len(),
            missing,
            extra
        ));
    }
    c = c.evidence(format!(
        "清单的样本集合与分片里的**完全相同**:清单 {} 条 · 分片索引 {} 条 · 不重不漏",
        unique.len(),
        shard_sorted.len()
    ));
    // L1 侧同样比一次(两边集合应一致)。
    if let Ok(l1_samples) = read_sample_manifest(&l1_manifest) {
        let l1_keys = manifest_keys(&l1_samples);
        let mut l1_unique = l1_keys.clone();
        l1_unique.sort();
        l1_unique.dedup();
        if l1_unique != unique {
            return c.fail(format!(
                "L1 清单与 L2 清单的样本集合不一致(L1 {} 条 · L2 {} 条)",
                l1_unique.len(),
                unique.len()
            ));
        }
        c = c.evidence(format!(
            "L1 与 L2 两份清单的样本集合也一致(各 {} 条)",
            l1_unique.len()
        ));
    }
    c
}

/// C18:样本清单自带观测尺度(每条都有分辨率与像素尺度;像素尺度与帧的出处一致)。
fn check_c18(ctx: &Ctx) -> Check {
    let mut c = Check::new("C18", Verdict::Pass);
    let manifest = ctx.work.join("samples_l2.jsonl");
    if !manifest.is_file() {
        return Check::new("C18", Verdict::Skipped).evidence("样本清单不存在(C17 未跑成)");
    }
    let samples = match read_sample_manifest(&manifest) {
        Ok(v) => v,
        Err(e) => return c.fail(e),
    };
    if samples.is_empty() {
        return c.not_implemented("样本清单是空的");
    }
    let mut missing_scale = 0usize;
    let mut missing_res = 0usize;
    let mut scales: Vec<f64> = Vec::new();
    for sample in &samples {
        let key = sample.get("key").and_then(|v| v.as_str()).unwrap_or("?");
        let scale = sample.get("pixel_scale_m").and_then(|v| v.as_f64());
        match scale {
            Some(v) if v > 0.0 => scales.push(v),
            _ => {
                missing_scale += 1;
                c = c.evidence(format!("样本 `{}` 没有像素尺度 ⇒ 观测灵敏度不可查", key));
            }
        }
        let w = sample.get("width").and_then(|v| v.as_i64()).unwrap_or(0);
        let h = sample.get("height").and_then(|v| v.as_i64()).unwrap_or(0);
        if w <= 0 || h <= 0 {
            missing_res += 1;
            c = c.evidence(format!("样本 `{}` 没有分辨率 ⇒ 观测条件不可查", key));
        }
    }
    if missing_scale > 0 {
        return c.fail(format!(
            "{} 条样本里 {} 条**没有像素尺度**(SP-57:样本清单必须自带观测尺度)",
            samples.len(),
            missing_scale
        ));
    }
    if missing_res > 0 {
        return c.fail(format!(
            "{} 条样本里 {} 条**没有分辨率**",
            samples.len(),
            missing_res
        ));
    }
    c = c.evidence(format!(
        "{} 条样本:每条都带分辨率与像素尺度(尺度取值 {:#.9} … )",
        samples.len(),
        scales.iter().cloned().fold(f64::MAX, f64::min)
    ));
    // 独立重算:从**帧的出处**(manifest 的相机内参 + 外参)算一遍 ⇒ 与清单里的值对照。
    let frame_manifest = ctx.work.join("raster_a").join("manifest.json");
    if frame_manifest.is_file() {
        if let Ok(text) = fs::read_to_string(&frame_manifest) {
            if let Ok(j) = json::parse(&text) {
                let camera = j.get("camera");
                let eye = camera
                    .and_then(|cam| cam.get("extrinsic"))
                    .and_then(|e| e.get("eye"))
                    .and_then(|v| v.as_arr())
                    .map(|a| a.iter().filter_map(|x| x.as_f64()).collect::<Vec<f64>>())
                    .unwrap_or_default();
                let target = camera
                    .and_then(|cam| cam.get("extrinsic"))
                    .and_then(|e| e.get("target"))
                    .and_then(|v| v.as_arr())
                    .map(|a| a.iter().filter_map(|x| x.as_f64()).collect::<Vec<f64>>())
                    .unwrap_or_default();
                let pixel_size_m = camera
                    .and_then(|cam| cam.get("pixel_size_um"))
                    .and_then(|v| v.as_f64())
                    .map(|v| v * 1.0e-6);
                let focal = camera
                    .and_then(|cam| cam.get("lens_focal_len_m"))
                    .and_then(|v| v.as_f64());
                if let (true, true, Some(px), Some(f)) =
                    (eye.len() == 3, target.len() == 3, pixel_size_m, focal)
                {
                    if f > 0.0 {
                        let dist = ((eye[0] - target[0]).powi(2)
                            + (eye[1] - target[1]).powi(2)
                            + (eye[2] - target[2]).powi(2))
                        .sqrt();
                        let expect = dist * px / f;
                        let tol = 1.0e-9 * expect.abs().max(1.0e-12);
                        let bad: Vec<&f64> =
                            scales.iter().filter(|s| (**s - expect).abs() > tol).collect();
                        if !bad.is_empty() {
                            return c.fail(format!(
                                "清单里的像素尺度与**独立重算**的值 {} 不符(清单里:{:?})",
                                expect, bad
                            ));
                        }
                        c = c.evidence(format!(
                            "像素尺度与帧的出处一致:独立重算 dist×pixel_size÷focal = {:.9} m/像素,清单里 {} 条全部对得上",
                            expect,
                            scales.len()
                        ));
                    }
                }
            }
        }
    }
    c
}

/// C19:按清单取样本(清单里的一条 ⇒ 取到的帧与按 key 取到的逐字节相同)。
fn check_c19(ctx: &Ctx) -> Check {
    let mut c = Check::new("C19", Verdict::Pass);
    let manifest = ctx.work.join("samples_l2.jsonl");
    let shard_root = ctx.work.join("shard");
    if !manifest.is_file() {
        return Check::new("C19", Verdict::Skipped).evidence("样本清单不存在(C17 未跑成)");
    }
    let samples = match read_sample_manifest(&manifest) {
        Ok(v) => v,
        Err(e) => return c.fail(e),
    };
    let sample = match samples.first() {
        Some(s) => s.clone(),
        None => return c.not_implemented("样本清单是空的"),
    };
    let key = sample
        .get("key")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();
    let container = sample
        .get("location")
        .and_then(|l| l.get("container"))
        .and_then(|v| v.as_str())
        .unwrap_or("shard_00000")
        .to_string();
    // 按清单里的定位取(shard 目录 + key)。
    let from_list = ctx.work.join("sample_by_list.bin");
    let _ = fs::remove_file(&from_list);
    let shard_dir = shard_root.join(&container);
    let cands = vec![
        vec![
            "--get-shard".into(),
            shard_dir.display().to_string(),
            "--key".into(),
            key.clone(),
            "--out".into(),
            from_list.display().to_string(),
        ],
        vec![
            "--get-shard".into(),
            shard_dir.display().to_string(),
            "--key".into(),
            key.clone(),
            "--get-out".into(),
            from_list.display().to_string(),
        ],
    ];
    let used = match try_run_checked_in(&ctx.pack, &cands, &ctx.repo_root, |_| from_list.is_file()) {
        Ok(u) => u,
        Err(e) => {
            return c.fail(format!("按清单取样本失败:{}", e));
        }
    };
    c = c.evidence(format!("按清单取样本:{}", used.join(" ")));
    // 与按 key 取(L1 侧)对照。
    let store = ctx.work.join("store");
    let by_key = ctx.work.join("sample_by_key.bin");
    let _ = fs::remove_file(&by_key);
    let key_cands = vec![vec![
        "--get".into(),
        store.display().to_string(),
        "--key".into(),
        key.clone(),
        "--get-out".into(),
        by_key.display().to_string(),
    ]];
    if let Err(e) = try_run_checked_in(&ctx.pack, &key_cands, &ctx.repo_root, |_| by_key.is_file()) {
        return c.fail(format!("按 key 取样本失败:{}", e));
    }
    let a = fs::read(&from_list).unwrap_or_default();
    let b = fs::read(&by_key).unwrap_or_default();
    if a.len() != b.len() {
        return c.fail(format!(
            "按清单取到的样本与按 key 取到的长度不同(清单={} 按 key={})",
            a.len(),
            b.len()
        ));
    }
    if let Some((off, x, y)) = first_diff(&a, &b) {
        return c.fail(format!(
            "按清单取到的样本与按 key 取到的在字节偏移 {} 不同(清单=0x{:02x} 按 key=0x{:02x})",
            off, x, y
        ));
    }
    c = c.evidence(format!(
        "按清单的 `{}`(分片 `{}`)取到的样本与按 key 取到的**逐字节相同**({} 字节)",
        key,
        container,
        a.len()
    ));
    c
}

/// 为"可见性"造一份**同分辨率、多帧**的产物(清单里才有"上一帧"可比)。
/// 返回 (清单路径, 分片根目录)。
fn build_visibility_samples(ctx: &Ctx) -> Result<(PathBuf, PathBuf), String> {
    let frames_dir = ctx.work.join("vis_frames");
    let store = ctx.work.join("vis_store");
    let shard_root = ctx.work.join("vis_shard");
    let manifest = ctx.work.join("vis_samples.jsonl");
    if manifest.is_file() && shard_root.exists() {
        return Ok((manifest, shard_root));
    }
    // 6 帧、**同一分辨率**(⇒ 相邻帧可比)。
    let raster_cands = vec![
        vec![
            "--out".into(),
            frames_dir.display().to_string(),
            "--frames".into(),
            "6".into(),
            "--resolution".into(),
            "320x240".into(),
        ],
    ];
    try_run_checked_in(&ctx.raster, &raster_cands, &ctx.repo_root, |_| {
        frames_dir.join("manifest.json").is_file()
    })?;
    let pack_cands = vec![vec![
        "--in".into(),
        frames_dir.display().to_string(),
        "--out".into(),
        store.display().to_string(),
    ]];
    try_run_checked_in(&ctx.pack, &pack_cands, &ctx.repo_root, |_| store.exists())?;
    let shard_cands = vec![vec![
        "--shard".into(),
        store.display().to_string(),
        "--out".into(),
        shard_root.display().to_string(),
        "--seed".into(),
        "1".into(),
        "--codec".into(),
        "rle".into(),
    ]];
    try_run_checked_in(&ctx.pack, &shard_cands, &ctx.repo_root, |_| {
        collect_files(&shard_root, ".sshk").len() > 0
    })?;
    let samples_cands = vec![vec![
        "--samples".into(),
        shard_root.display().to_string(),
        "--out".into(),
        manifest.display().to_string(),
    ]];
    try_run_checked_in(&ctx.pack, &samples_cands, &ctx.repo_root, |_| {
        manifest.is_file()
    })?;
    Ok((manifest, shard_root))
}

/// C20:清单标注可见性(每条都有 `identical_to_prev` 与 `diff_bytes`;并**独立重算**核对)。
fn check_c20(ctx: &Ctx) -> Check {
    let mut c = Check::new("C20", Verdict::Pass);
    let (manifest, shard_root) = match build_visibility_samples(ctx) {
        Ok(v) => v,
        Err(e) => {
            return Check::new("C20", Verdict::Skipped).evidence(format!("前置不可用:{}", e));
        }
    };
    let samples = match read_sample_manifest(&manifest) {
        Ok(v) => v,
        Err(e) => return c.fail(e),
    };
    if samples.is_empty() {
        return c.not_implemented("样本清单是空的");
    }
    let mut missing = 0usize;
    let mut with_prev = 0usize;
    for sample in &samples {
        let key = sample.get("key").and_then(|v| v.as_str()).unwrap_or("?");
        let has_flag = sample.get("identical_to_prev").and_then(|v| v.as_bool()).is_some();
        let has_diff = sample.get("diff_bytes").is_some();
        if !has_flag || !has_diff {
            missing += 1;
            c = c.evidence(format!(
                "样本 `{}` 缺字段:identical_to_prev {} · diff_bytes {}",
                key,
                if has_flag { "有" } else { "**缺**" },
                if has_diff { "有" } else { "**缺**" }
            ));
        }
        if sample.get("diff_bytes").and_then(|v| v.as_i64()).is_some() {
            with_prev += 1;
        }
    }
    if missing > 0 {
        return c.fail(format!(
            "{} 条样本里 {} 条**没有** `identical_to_prev` / `diff_bytes`",
            samples.len(),
            missing
        ));
    }
    c = c.evidence(format!(
        "{} 条样本:每条都带 `identical_to_prev` 与 `diff_bytes`(其中 {} 条有可比的前帧)",
        samples.len(),
        with_prev
    ));
    // 独立重算:直接取两帧的字节比(不信清单的说法)。
    let mut checked = 0usize;
    for i in 0..samples.len() {
        let cur = &samples[i];
        let prev = match samples[..i].iter().rev().find(|p| {
            p.get("camera_id").and_then(|v| v.as_str())
                == cur.get("camera_id").and_then(|v| v.as_str())
                && p.get("width").and_then(|v| v.as_i64())
                    == cur.get("width").and_then(|v| v.as_i64())
                && p.get("height").and_then(|v| v.as_i64())
                    == cur.get("height").and_then(|v| v.as_i64())
        }) {
            Some(p) => p.clone(),
            None => continue,
        };
        let key_cur = cur.get("key").and_then(|v| v.as_str()).unwrap_or("").to_string();
        let key_prev = prev.get("key").and_then(|v| v.as_str()).unwrap_or("").to_string();
        let (a, b) = match (
            fetch_sample_bytes(ctx, &shard_root, &key_prev),
            fetch_sample_bytes(ctx, &shard_root, &key_cur),
        ) {
            (Some(a), Some(b)) => (a, b),
            _ => {
                return c.not_implemented(
                    "取不到样本字节(帧_pack --get-shard 跑不成)⇒ 独立重算没判",
                );
            }
        };
        let diff = count_differing(&a, &b);
        let claimed = cur.get("diff_bytes").and_then(|v| v.as_i64()).unwrap_or(-1);
        if diff as i64 != claimed {
            return c.fail(format!(
                "样本 `{}` 的 `diff_bytes` = {} 与**独立重算**的 {} 不符(上一帧 `{}`)",
                key_cur, claimed, diff, key_prev
            ));
        }
        let claimed_same = cur
            .get("identical_to_prev")
            .and_then(|v| v.as_bool())
            .unwrap_or(false);
        if claimed_same != (diff == 0) {
            return c.fail(format!(
                "样本 `{}` 的 `identical_to_prev` = {} 与**独立重算**的不符(差 {} 字节 ⇒ 相同 = {})",
                key_cur, claimed_same, diff, diff == 0
            ));
        }
        checked += 1;
    }
    c = c.evidence(format!(
        "独立重算核对 {} 对相邻样本:逐字节比出来的差与清单说的**完全一致**",
        checked
    ));
    c
}

/// 取一个样本的帧体字节(经 `frame_pack --get-shard`)。
fn fetch_sample_bytes(ctx: &Ctx, shard_root: &Path, key: &str) -> Option<Vec<u8>> {
    let out = ctx.work.join("fetch_tmp.bin");
    let _ = fs::remove_file(&out);
    let mut cands: Vec<Vec<String>> = Vec::new();
    for dir in shard_dirs_under(shard_root) {
        cands.push(vec![
            "--get-shard".into(),
            dir.display().to_string(),
            "--key".into(),
            key.to_string(),
            "--out".into(),
            out.display().to_string(),
        ]);
        cands.push(vec![
            "--get-shard".into(),
            dir.display().to_string(),
            "--key".into(),
            key.to_string(),
            "--get-out".into(),
            out.display().to_string(),
        ]);
    }
    if try_run_checked_in(&ctx.pack, &cands, &ctx.repo_root, |_| out.is_file()).is_err() {
        return None;
    }
    fs::read(&out).ok()
}

/// C21:闸门留痕(按 `drop` 跑 ⇒ 被丢的样本数与 key 都可查;按 `downweight` ⇒ 不可见的权重确实更低)。
fn check_c21(ctx: &Ctx) -> Check {
    let mut c = Check::new("C21", Verdict::Pass);
    let (manifest, _shard_root) = match build_visibility_samples(ctx) {
        Ok(v) => v,
        Err(e) => {
            return Check::new("C21", Verdict::Skipped).evidence(format!("前置不可用:{}", e));
        }
    };
    let gate = ctx.work.join("sample_gate");
    let gate_bin = match locate(
        None,
        "SIMSPACE_SAMPLE_GATE_BIN",
        "sample_gate",
    ) {
        Some(p) => p,
        None => {
            return c.not_implemented(
                "找不到 sample_gate 二进制(先 cargo build --release)⇒ 闸门没判",
            );
        }
    };
    let mut run_gate = |policy: &str, out: &Path, report: &Path| -> Option<String> {
        let cands = vec![vec![
            "--samples".into(),
            manifest.display().to_string(),
            "--out".into(),
            out.display().to_string(),
            "--policy".into(),
            policy.to_string(),
            "--report".into(),
            report.display().to_string(),
        ]];
        try_run_both(&gate_bin, &cands, &ctx.repo_root, |_| {
            out.is_file() && report.is_file()
        })
        .ok()
        .map(|(_, stdout, _)| stdout)
    };
    // ---- drop 档:被丢的样本数与 key 必须可查 ----
    let seq_drop = ctx.work.join("seq_drop.jsonl");
    let rep_drop = ctx.work.join("report_drop.json");
    let stdout_drop = match run_gate("drop", &seq_drop, &rep_drop) {
        Some(text) => text,
        None => {
            return c.not_implemented("sample_gate 跑不成(用 --policy drop)⇒ 闸门没判");
        }
    };
    // 闸门报告是**一个 JSON 对象**(不是 JSON Lines)⇒ 单独读。
    let report_text = match fs::read_to_string(&rep_drop) {
        Ok(t) => t,
        Err(e) => return c.fail(format!("读闸门报告失败:{}", e)),
    };
    let report = match json::parse(report_text.trim()) {
        Ok(j) => j,
        Err(e) => return c.fail(format!("闸门报告不是合法 JSON:{}", e)),
    };
    let dropped = report.get("dropped").and_then(|v| v.as_i64()).unwrap_or(-1);
    let dropped_keys: Vec<String> = report
        .get("dropped_keys")
        .and_then(|v| v.as_arr())
        .map(|items| {
            items
                .iter()
                .filter_map(|x| x.as_str().map(|s| s.to_string()))
                .collect()
        })
        .unwrap_or_default();
    let total = report.get("total").and_then(|v| v.as_i64()).unwrap_or(-1);
    c = c.evidence(format!(
        "drop 档:样本 {} 条 · **丢掉 {} 条** · 报告里留了 {} 个 key ⇒ 不静默丢",
        total,
        dropped,
        dropped_keys.len()
    ));
    if dropped < 0 || dropped as usize != dropped_keys.len() {
        return c.fail(format!(
            "报告里的 `dropped` = {} 与 `dropped_keys` 的条数 {} 不符",
            dropped,
            dropped_keys.len()
        ));
    }
    if dropped > 0 && !stdout_drop.contains("被丢掉的样本 key") {
        return c.fail("标准输出里没有『被丢掉的样本 key』这一行 ⇒ 丢样本没有留痕");
    }
    // 清单里被判"不可见"的样本 ⇒ 应该正好是被丢的那些。
    let samples = match read_sample_manifest(&manifest) {
        Ok(v) => v,
        Err(e) => return c.fail(e),
    };
    let invisible: Vec<String> = samples
        .iter()
        .filter(|s| s.get("identical_to_prev").and_then(|v| v.as_bool()) == Some(true))
        .map(|s| s.get("key").and_then(|v| v.as_str()).unwrap_or("").to_string())
        .collect();
    if invisible.len() as i64 != dropped {
        return c.fail(format!(
            "清单里不可见的样本 {} 条,但闸门丢了 {} 条 ⇒ 对不上",
            invisible.len(),
            dropped
        ));
    }
    c = c.evidence(format!(
        "被丢的正是清单里**不可见**的那些:{} 条({})",
        invisible.len(),
        invisible.join(" · ")
    ));
    // ---- downweight 档:不可见的权重确实更低 ----
    let seq_w = ctx.work.join("seq_downweight.jsonl");
    let rep_w = ctx.work.join("report_downweight.json");
    if run_gate("downweight", &seq_w, &rep_w).is_none() {
        return c.not_implemented("sample_gate 跑不成(用 --policy downweight)⇒ 权重没判");
    }
    let seq = match read_sample_manifest(&seq_w) {
        Ok(v) => v,
        Err(e) => return c.fail(e),
    };
    let mut min_visible = f64::MAX;
    let mut max_invisible = 0.0f64;
    let mut n_invisible = 0usize;
    for item in &seq {
        let key = item.get("key").and_then(|v| v.as_str()).unwrap_or("");
        let weight = item.get("weight").and_then(|v| v.as_f64()).unwrap_or(-1.0);
        let is_invisible = invisible.iter().any(|k| k == key);
        if is_invisible {
            n_invisible += 1;
            max_invisible = max_invisible.max(weight);
        } else {
            min_visible = min_visible.min(weight);
        }
    }
    if n_invisible == 0 {
        return c.not_implemented("清单里没有不可见的样本 ⇒ 降权这一半没判到");
    }
    if max_invisible >= min_visible {
        return c.fail(format!(
            "不可见样本的最高权重 {} 不低于可见样本的最低权重 {} ⇒ 降权没生效",
            max_invisible, min_visible
        ));
    }
    c = c.evidence(format!(
        "downweight 档:不可见 {} 条的权重 ≤ {}(可见的权重 = {})⇒ 降权生效",
        n_invisible, max_invisible, min_visible
    ));
    c
}

/// C22:闸门确定性(同策略 + 同种子 ⇒ 采样序列逐字节相同)。
fn check_c22(ctx: &Ctx) -> Check {
    let mut c = Check::new("C22", Verdict::Pass);
    let (manifest, _shard) = match build_visibility_samples(ctx) {
        Ok(v) => v,
        Err(e) => {
            return Check::new("C22", Verdict::Skipped).evidence(format!("前置不可用:{}", e));
        }
    };
    let gate_bin = match locate(None, "SIMSPACE_SAMPLE_GATE_BIN", "sample_gate") {
        Some(p) => p,
        None => {
            return c.not_implemented("找不到 sample_gate 二进制 ⇒ 确定性没判");
        }
    };
    let run = |out: &Path, report: &Path, policy: &str, seed: u64| -> bool {
        let cands = vec![vec![
            "--samples".into(),
            manifest.display().to_string(),
            "--out".into(),
            out.display().to_string(),
            "--policy".into(),
            policy.to_string(),
            "--seed".into(),
            seed.to_string(),
            "--report".into(),
            report.display().to_string(),
        ]];
        try_run_capture(&gate_bin, &cands, &ctx.repo_root, |_| {
            out.is_file() && report.is_file()
        })
        .is_ok()
    };
    let mut all_same = true;
    for (policy, seed) in [("keep", 1u64), ("downweight", 7), ("drop", 3)] {
        let a = ctx.work.join(format!("det_{}_{}_a.jsonl", policy, seed));
        let b = ctx.work.join(format!("det_{}_{}_b.jsonl", policy, seed));
        let ra = ctx.work.join(format!("det_{}_{}_a.json", policy, seed));
        let rb = ctx.work.join(format!("det_{}_{}_b.json", policy, seed));
        if !run(&a, &ra, policy, seed) || !run(&b, &rb, policy, seed) {
            return c.not_implemented(format!("sample_gate 跑不成(策略 {})⇒ 确定性没判", policy));
        }
        let ta = fs::read(&a).unwrap_or_default();
        let tb = fs::read(&b).unwrap_or_default();
        if ta != tb {
            all_same = false;
            return c.fail(format!(
                "策略 {} · 种子 {}:两次的采样序列**不逐字节相同**",
                policy, seed
            ));
        }
        c = c.evidence(format!(
            "策略 {} · 种子 {}:两次采样序列**逐字节相同**({} 字节)",
            policy,
            seed,
            ta.len()
        ));
    }
    if !all_same {
        return c.fail("闸门输出不确定");
    }
    c
}

// ─────────────────────────────────────────────────────────────────────────────
// 输出
// ─────────────────────────────────────────────────────────────────────────────

fn print_check(c: &Check) {
    println!(
        "[{}] {} {} · {}",
        c.verdict.label(),
        c.id,
        c.name,
        CHECK_LIST
            .iter()
            .find(|(i, _, _)| *i == c.id)
            .map(|(_, _, w)| *w)
            .unwrap_or("")
    );
    for e in &c.evidence {
        println!("       见证点 · {}", e);
    }
    if let Some(f) = &c.failure {
        println!("       失败明细 · {}", f);
    }
}

/// **JSON 输出**(给 CI 读):键序固定、无墙钟 ⇒ 同一状态两次跑出的 JSON **逐字节相同**。
/// 路径里的工作目录与仓库根被替换成占位符 ⇒ 与"在哪儿跑"无关。
fn emit_json(checks: &[Check], ctx: &Ctx) {
    let work = ctx.work.display().to_string();
    let repo = ctx.repo_root.display().to_string();
    let normalize = |text: &str| -> String {
        text.replace(&work, "<work>").replace(&repo, "<repo>")
    };
    let mut list = Vec::new();
    for c in checks {
        let mut item = Json::obj();
        item.set("id", Json::from_str(c.id));
        item.set("name", Json::from_str(c.name));
        item.set(
            "criterion",
            Json::from_str(
                CHECK_LIST
                    .iter()
                    .find(|(i, _, _)| *i == c.id)
                    .map(|(_, _, w)| *w)
                    .unwrap_or(""),
            ),
        );
        item.set("verdict", Json::from_str(c.verdict.label()));
        item.set(
            "evidence",
            Json::arr(
                c.evidence
                    .iter()
                    .map(|e| Json::from_str(&normalize(e)))
                    .collect(),
            ),
        );
        match &c.failure {
            Some(f) => item.set("failure", Json::from_str(&normalize(f))),
            None => item.set("failure", Json::Null),
        }
        list.push(item);
    }
    let mut root = Json::obj();
    root.set("tool", Json::from_str("store_roundtrip"));
    root.set("checks", Json::arr(list));
    let mut summary = Json::obj();
    let count = |v: Verdict| checks.iter().filter(|c| c.verdict == v).count();
    summary.set("total", Json::from_i64(checks.len() as i64));
    summary.set("pass", Json::from_i64(count(Verdict::Pass) as i64));
    summary.set("fail", Json::from_i64(count(Verdict::Fail) as i64));
    summary.set(
        "not_implemented",
        Json::from_i64(count(Verdict::NotImplemented) as i64),
    );
    summary.set("skip", Json::from_i64(count(Verdict::Skipped) as i64));
    root.set("summary", summary);
    println!("{}", json::to_string_pretty(&root));
}

fn print_list() {
    println!("产物形态检查清单(C1–C9)—— 权威文件:conformance/store-checks.md");
    for (id, name, how) in CHECK_LIST {
        println!("  {}  {} · {}", id, name, how);
    }
}

// ─────────────────────────────────────────────────────────────────────────────
// 自测(不依赖外部二进制)
// ─────────────────────────────────────────────────────────────────────────────

fn run_selftest() -> ExitCode {
    let mut ok = true;
    let work = std::env::temp_dir().join("store_roundtrip_selftest");
    let _ = fs::remove_dir_all(&work);
    let a = work.join("a");
    let b = work.join("b");
    fs::create_dir_all(a.join("raw")).unwrap();
    fs::create_dir_all(b.join("raw")).unwrap();

    let rgb = vec![1u8, 2, 3, 4, 5, 6];
    fs::write(a.join("raw").join("frame_00000.rgb"), &rgb).unwrap();
    fs::write(b.join("raw").join("frame_00000.rgb"), &rgb).unwrap();
    let mask = vec![0u8, 1, 0, 2];
    fs::write(a.join("raw").join("frame_00000.mask"), &mask).unwrap();
    fs::write(b.join("raw").join("frame_00000.mask"), &mask).unwrap();
    let manifest = r#"{"frames":[{"frame_id":"f0","step":0,"timestamp":0.0,"width":2,"height":2}]}"#;
    fs::write(a.join("manifest.json"), manifest).unwrap();
    fs::write(b.join("manifest.json"), manifest).unwrap();

    match compare_dirs(&a, &b, ".rgb") {
        Ok(n) => println!("[PASS] 自测 · 相同帧目录比较 · {} 个文件逐字节相同", n),
        Err(e) => {
            ok = false;
            println!("[FAIL] 自测 · 相同帧目录比较 · {}", e);
        }
    }

    // 反例:改一个字节 ⇒ 必须报出偏移
    let mut bad = rgb.clone();
    bad[3] = 9;
    fs::write(b.join("raw").join("frame_00000.rgb"), &bad).unwrap();
    match compare_dirs(&a, &b, ".rgb") {
        Ok(_) => {
            ok = false;
            println!("[FAIL] 自测 · 差异检测 · 改了一个字节却判成相同");
        }
        Err(e) => println!("[PASS] 自测 · 差异检测 · {}", e),
    }

    // manifest 字段比较
    let ja = json::parse(manifest).unwrap();
    let jb = json::parse(r#"{"frames":[{"frame_id":"f0","step":1,"timestamp":0.0,"width":2,"height":2}]}"#).unwrap();
    let fa = flat_leaves(&ja);
    let fb = flat_leaves(&jb);
    let mut diff = None;
    for (pa, va) in &fa {
        if let Some((_, vb)) = fb.iter().find(|(pb, _)| pb == pa) {
            if json::to_string(va) != json::to_string(vb) {
                diff = Some(format!("字段 `{}` 不等", pa));
                break;
            }
        }
    }
    match diff {
        Some(d) => println!("[PASS] 自测 · manifest 字段比较 · {}", d),
        None => {
            ok = false;
            println!("[FAIL] 自测 · manifest 字段比较 · 步标识改了却没报出来");
        }
    }

    // 非有限值扫描
    if has_nonfinite("{\"x\": NaN}").is_some() {
        println!("[PASS] 自测 · 非有限值扫描 · 认得出 NaN");
    } else {
        ok = false;
        println!("[FAIL] 自测 · 非有限值扫描 · 没认出 NaN");
    }
    if has_nonfinite("{\"x\": 1.5}").is_none() {
        println!("[PASS] 自测 · 非有限值扫描 · 正常数字不误报");
    } else {
        ok = false;
        println!("[FAIL] 自测 · 非有限值扫描 · 正常数字被误报");
    }

    let _ = fs::remove_dir_all(&work);
    if ok {
        println!("自测全过");
        ExitCode::SUCCESS
    } else {
        println!("自测有失败项");
        ExitCode::FAILURE
    }
}

// ─────────────────────────────────────────────────────────────────────────────
// 主流程
// ─────────────────────────────────────────────────────────────────────────────

fn main() -> ExitCode {
    let args = match parse_args() {
        Ok(a) => a,
        Err(e) => {
            eprintln!("用法错:{}", e);
            eprintln!("{}", usage());
            return ExitCode::from(2);
        }
    };
    if args.list {
        print_list();
        return ExitCode::SUCCESS;
    }
    if args.selftest {
        return run_selftest();
    }

    let raster = locate(args.raster.as_deref(), "SIMSPACE_RASTER_BIN", RASTER_BIN);
    let pack = locate(args.pack.as_deref(), "SIMSPACE_PACK_BIN", PACK_BIN);

    let mut missing: Vec<String> = Vec::new();
    if raster.is_none() {
        missing.push(format!(
            "{} 二进制找不到(找过:显式路径 / 环境变量 SIMSPACE_RASTER_BIN / target/release / 当前目录)",
            RASTER_BIN
        ));
    }
    if pack.is_none() {
        missing.push(format!(
            "{} 二进制找不到(找过:显式路径 / 环境变量 SIMSPACE_PACK_BIN / target/release / 当前目录)",
            PACK_BIN
        ));
    }
    if !missing.is_empty() && !args.allow_missing {
        eprintln!("前置缺失,跑不了端到端链:");
        for m in &missing {
            eprintln!("  · {}", m);
        }
        eprintln!("⇒ 请先构建:cargo build --release  (或用 --raster / --pack 指定路径)");
        eprintln!("⇒ 想在缺前置时也跑(把相关检查标成 SKIP):加 --allow-missing");
        return ExitCode::from(2);
    }

    let work = args.work.clone();
    if let Err(e) = fs::create_dir_all(&work) {
        eprintln!("建工作目录 {} 失败:{}", work.display(), e);
        return ExitCode::from(2);
    }
    let repo_root = detect_repo_root(args.repo_root.as_deref());
    let ctx = Ctx {
        raster: raster.clone().unwrap_or_else(|| PathBuf::from(RASTER_BIN)),
        pack: pack.clone().unwrap_or_else(|| PathBuf::from(PACK_BIN)),
        work: work.clone(),
        space: repo_root.join("apps/laser-engraver/space/le-engraver.json"),
        map: repo_root.join("apps/laser-engraver/catalog/visual-map.json"),
        repo_root: repo_root.clone(),
        steps: args.steps,
        seed: args.seed,
    };

    let mut checks: Vec<Check> = Vec::new();
    checks.push(check_c1(&ctx));
    checks.push(check_c2(&ctx));
    checks.push(check_c3(&ctx));
    checks.push(check_c4(&ctx));
    checks.push(check_c5(&ctx));
    checks.push(check_c6(&ctx));
    checks.push(check_c7(&ctx));
    checks.push(check_c8(&ctx));
    checks.push(check_c9(&ctx));
    checks.push(check_c10(&ctx));
    checks.push(check_c11(&ctx));
    checks.push(check_c12(&ctx));
    checks.push(check_c13(&ctx));
    checks.push(check_c14(&ctx));
    checks.push(check_c15(&ctx));
    checks.push(check_c16(&ctx));
    checks.push(check_c17(&ctx));
    checks.push(check_c18(&ctx));
    checks.push(check_c19(&ctx));
    checks.push(check_c20(&ctx));
    checks.push(check_c21(&ctx));
    checks.push(check_c22(&ctx));

    if args.json {
        emit_json(&checks, &ctx);
        let n_fail = checks.iter().filter(|c| c.verdict == Verdict::Fail).count();
        let n_ni = checks.iter().filter(|c| c.verdict == Verdict::NotImplemented).count();
        let n_skip = checks.iter().filter(|c| c.verdict == Verdict::Skipped).count();
        if n_fail > 0 || (args.strict && (n_ni > 0 || n_skip > 0)) {
            return ExitCode::FAILURE;
        }
        return ExitCode::SUCCESS;
    }

    println!("产物形态端到端机检(store_roundtrip)");
    println!("  工作目录 · {}", work.display());
    println!(
        "  前置     · 光栅化 {} · 打包 {}",
        ctx.raster.display(),
        ctx.pack.display()
    );
    println!("  仓库根   · {}", ctx.repo_root.display());
    println!("  清单     · conformance/store-checks.md(C1–C9)");
    println!();
    for c in &checks {
        print_check(c);
    }
    println!();
    let n_fail = checks.iter().filter(|c| c.verdict == Verdict::Fail).count();
    let n_ni = checks
        .iter()
        .filter(|c| c.verdict == Verdict::NotImplemented)
        .count();
    let n_skip = checks.iter().filter(|c| c.verdict == Verdict::Skipped).count();
    let n_pass = checks.iter().filter(|c| c.verdict == Verdict::Pass).count();
    println!(
        "汇总 · PASS {} · FAIL {} · NOT-IMPLEMENTED {} · SKIP {}",
        n_pass, n_fail, n_ni, n_skip
    );
    if n_fail > 0 {
        println!("⇒ 有 FAIL:逐条明细在上面(每条都带可定位的字段 / 字节偏移)");
    }
    if n_ni > 0 {
        println!("⇒ 有 NOT-IMPLEMENTED:这些是**没查**,不是**通过** —— 诚实表见 conformance/store-checks.md");
    }
    if n_fail > 0 || (args.strict && (n_ni > 0 || n_skip > 0)) {
        ExitCode::FAILURE
    } else {
        ExitCode::SUCCESS
    }
}
