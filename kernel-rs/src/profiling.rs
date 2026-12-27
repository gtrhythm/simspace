//! ★ **构建期测量仪**(feature `profiling`;**默认关闭**)—— 不是系统概念、不是运行期能力:
//!   默认构建里**连计数器都不存在**(本文件除宏外全部被 `cfg` 编译掉),
//!   `phase_time!` 退化为"只执行 body" ⇒ 交付构建**零开销、输出逐字节不变**。
//!
//! ## 六个相位("物理 vs 记账"的拆账口径)
//!
//! | 相位 | 常量 | 量什么 | 属于 |
//! |---|---|---|---|
//! | ① 接触候选 | `PH_CANDIDATES` | BVH/候选对计算(`contact.rs::candidate_pairs_cached`) | 记账(结构性) |
//! | ② 接触求解 | `PH_SOLVE` | 挂载扩展逐候选求值(含 Hertz 闭式 + von Mises) | **物理** |
//! | ③ 接触事件 | `PH_EVENTS` | `contact_established/lost/unresolved` 事件流 | 记账 |
//! | ④ 接触量落账 | `PH_LEDGER` | `contact_*` 四量写回状态(`write_num_by_qid`) | 记账 |
//! | ⑤ 判据求值 | `PH_CRITERIA` | 全部 criteria 的求值(+judgement 记录) | **判定**(非物理) |
//! | ⑥ 快照渲染/落账 | `PH_SNAPSHOT` | `snapshot_blocks`(预渲染记录块) | 记账 |
//!
//! ## 怎么开
//!
//! ```bash
//! cargo build --release --manifest-path kernel-rs/Cargo.toml --features profiling
//! kernel-rs/target/release/perf_probe --phases ...   # 输出里带 [profiling] 测量跑 留痕
//! ```
//!
//! ★ 计时**只读不改**:不碰任何计算结果/事件流/信封字节(计时器只累加纳秒;
//!   默认构建下这些代码根本不编译)。perf_probe 输出里 `[profiling]` 一行是
//!   "这是测量跑"的留痕,免得有人拿测量跑当结果跑。

/// 相位常量(feature 关闭时不存在;`phase_time!` 的相位参数在关闭构建里不编译)。
#[cfg(feature = "profiling")]
pub const PH_CANDIDATES: u8 = 0;
#[cfg(feature = "profiling")]
pub const PH_SOLVE: u8 = 1;
#[cfg(feature = "profiling")]
pub const PH_EVENTS: u8 = 2;
#[cfg(feature = "profiling")]
pub const PH_LEDGER: u8 = 3;
#[cfg(feature = "profiling")]
pub const PH_CRITERIA: u8 = 4;
#[cfg(feature = "profiling")]
pub const PH_SNAPSHOT: u8 = 5;
// ★ 第三轮细分(快照块内部 + L3 框架内部)
#[cfg(feature = "profiling")]
pub const PH_SNAPSHOT_RENDER: u8 = 6;  // 快照:逐条记录的文本序列化(record_text_into)
#[cfg(feature = "profiling")]
pub const PH_CONTACT_PREPARE: u8 = 7;  // L3:槽准备(CString/Vec/CallInput/PreparedCall 构建)
#[cfg(feature = "profiling")]
pub const PH_CONTACT_INVOKE: u8 = 8;   // L3:挂载扩展 invoke(含模型读槽/写槽)
#[cfg(feature = "profiling")]
pub const PH_CONTACT_RESULT: u8 = 9;
#[cfg(feature = "profiling")]
pub const PH_SNAPSHOT_CATALOGUE: u8 = 10; // 快照:目录构建与排序(record_catalogue ×2 + pair_ids sort)
#[cfg(feature = "profiling")]
pub const PH_GLOBAL_SLOT_PREP: u8 = 11;
#[cfg(feature = "profiling")]
pub const PH_FREEZE: u8 = 12;       // 作用域冻结整体(含谓词求值与目标集比较)
#[cfg(feature = "profiling")]
pub const PH_PREDICATE: u8 = 13;    // 谓词求值(逐候选;含每次读的 to_json)
#[cfg(feature = "profiling")]
pub const PH_CONTACT_RUNTIME: u8 = 14; // record_contacts 整体(runtime 侧接触路径总账) // ★ 全局:每步槽位准备/gather(refresh + build_prepared;对账 no_l3 的 47.7%)   // L3:结果 JSON 构建 + 写值收集

#[cfg(feature = "profiling")]
pub const PHASE_NAMES: [&str; 15] = [
    "接触候选",
    "接触求解(Hertz+VM)",
    "接触事件",
    "接触量落账",
    "判据求值",
    "快照渲染/落账(整体)",
    "快照:记录序列化",
    "L3:槽准备",
    "L3:扩展invoke",
    "L3:结果JSON",
    "快照:目录构建/排序",
    "★全局槽位准备/gather(refresh+build_prepared)",
    "作用域冻结(整体)",
    "谓词求值(逐候选)",
    "record_contacts(runtime 接触路径总账)",
];

#[cfg(feature = "profiling")]
static NS: [std::sync::atomic::AtomicU64; 15] = [
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
];

#[cfg(feature = "profiling")]
pub fn record(phase: u8, d: std::time::Duration) {
    use std::sync::atomic::Ordering::Relaxed;
    static SEEN: [std::sync::atomic::AtomicBool; 15] = [
        std::sync::atomic::AtomicBool::new(false), std::sync::atomic::AtomicBool::new(false),
        std::sync::atomic::AtomicBool::new(false), std::sync::atomic::AtomicBool::new(false),
        std::sync::atomic::AtomicBool::new(false), std::sync::atomic::AtomicBool::new(false),
        std::sync::atomic::AtomicBool::new(false), std::sync::atomic::AtomicBool::new(false),
        std::sync::atomic::AtomicBool::new(false), std::sync::atomic::AtomicBool::new(false),
        std::sync::atomic::AtomicBool::new(false), std::sync::atomic::AtomicBool::new(false),
        std::sync::atomic::AtomicBool::new(false), std::sync::atomic::AtomicBool::new(false),
        std::sync::atomic::AtomicBool::new(false),
    ];
    if !SEEN[phase as usize].swap(true, std::sync::atomic::Ordering::Relaxed) {
        eprintln!("[profiling-debug] phase={phase} 首次 record");
    }
    NS[phase as usize].fetch_add(d.as_nanos() as u64, Relaxed);
}

/// 取六相累计纳秒并**清零**(perf_probe 每个 repeat 之间调用 ⇒ 各轮不串账)。
#[cfg(feature = "profiling")]
pub fn take_report() -> [u64; 15] {
    use std::sync::atomic::Ordering::Relaxed;
    let mut out = [0u64; 15];
    for (i, cell) in NS.iter().enumerate() {
        out[i] = cell.swap(0, Relaxed);
    }
    out
}

#[cfg(not(feature = "profiling"))]
pub fn take_report() -> [u64; 15] {
    [0; 14]
}

/// 计时宏:**默认构建 = 只执行 body**(宏体退化为 body 本身 ⇒ 连 Instant::now 都没有);
/// profiling 构建 = 计时 + 累加。
#[cfg(feature = "profiling")]
#[macro_export]
macro_rules! phase_time {
    ($phase:expr, $body:block) => {{
        let __p_t0 = std::time::Instant::now();
        let __p_r = $body;
        $crate::profiling::record($phase, __p_t0.elapsed());
        __p_r
    }};
}

#[cfg(not(feature = "profiling"))]
#[macro_export]
macro_rules! phase_time {
    ($phase:expr, $body:block) => {{
        $body
    }};
}
