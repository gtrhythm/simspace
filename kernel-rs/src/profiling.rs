//! ★ **构建期测量仪**(feature `profiling`;**默认关闭**)—— 不是系统概念、不是运行期能力:
//!   默认构建里**连计数器都不存在**(`phase_time!` 退化为"只执行 body"⇒ 零开销、零字节)。
//!
//! ## 十六相位("物理 vs 记账"拆账口径;第三轮加细分)
//!
//! | # | 常量 | 量什么 | 属于 |
//! |---|---|---|---|
//! | 0 | PH_CANDIDATES | BVH/候选对计算 | 记账(结构性) |
//! | 1 | PH_SOLVE | 挂载扩展逐候选求值(Hertz 闭式 + von Mises) | **物理** |
//! | 2 | PH_EVENTS | contact_established/lost/unresolved 事件流 | 记账 |
//! | 3 | PH_LEDGER | contact_* 四量写回状态 | 记账 |
//! | 4 | PH_CRITERIA | criteria 求值(**信封构建 judge;不在 advance 窗口**) | 判定 |
//! | 5 | PH_SNAPSHOT | 快照整体(snapshot_blocks + 块→Raw) | 记账 |
//! | 6 | PH_SNAPSHOT_RENDER | 逐条记录的文本序列化(record_text_into) | 记账 |
//! | 7 | PH_CONTACT_PREPARE | L3:读槽收集/CString/CallInput 构建 | 记账 |
//! | 8 | PH_CONTACT_INVOKE | L3:挂载扩展 invoke | 记账 |
//! | 9 | PH_CONTACT_RESULT | L3:结果 JSON 构建 + 写值收集 | 记账 |
//! | 10 | PH_SNAPSHOT_CATALOGUE | 快照:目录构建与排序 | 记账 |
//! | 11 | PH_SNAPSHOT_ASSEMBLE | 快照:块组装(遍历骨架:查表/changed/拼接/wrap_block) | 记账 |
//! | 12 | PH_GLOBAL_SLOT_PREP | ★全局:每步槽位准备/gather(refresh + build_prepared) | 记账 |
//! | 13 | PH_FREEZE | 作用域冻结(整体,含谓词求值与目标集比较) | 记账 |
//! | 14 | PH_PREDICATE | 谓词求值(逐候选) | 记账 |
//! | 15 | PH_CONTACT_RUNTIME | record_contacts(runtime 接触路径总账) | 记账 |
//!
//! ## 怎么开
//! ```bash
//! cargo build --release --manifest-path kernel-rs/Cargo.toml --features profiling
//! kernel-rs/target/release/perf_probe --phases ...   # 首行 [profiling] 测量跑 留痕
//! ```
//! ★ 计时**只读不改**:不碰计算结果/事件流/信封字节;默认构建下这些代码不编译。

pub const PH_CANDIDATES: u8 = 0;
pub const PH_SOLVE: u8 = 1;
pub const PH_EVENTS: u8 = 2;
pub const PH_LEDGER: u8 = 3;
pub const PH_CRITERIA: u8 = 4;
pub const PH_SNAPSHOT: u8 = 5;
pub const PH_SNAPSHOT_RENDER: u8 = 6;
pub const PH_CONTACT_PREPARE: u8 = 7;
pub const PH_CONTACT_INVOKE: u8 = 8;
pub const PH_CONTACT_RESULT: u8 = 9;
pub const PH_SNAPSHOT_CATALOGUE: u8 = 10;
pub const PH_SNAPSHOT_ASSEMBLE: u8 = 11;
pub const PH_GLOBAL_SLOT_PREP: u8 = 12;
pub const PH_FREEZE: u8 = 13;
pub const PH_PREDICATE: u8 = 14;
pub const PH_CONTACT_RUNTIME: u8 = 15;

pub const PHASE_NAMES: [&str; 16] = [
    "接触候选",
    "接触求解(Hertz+VM)",
    "接触事件",
    "接触量落账",
    "判据求值(信封构建 judge)",
    "快照渲染/落账(整体)",
    "快照:记录序列化",
    "L3:槽准备",
    "L3:扩展invoke",
    "L3:结果JSON",
    "快照:目录构建/排序",
    "快照:块组装(遍历骨架)",
    "★全局槽位准备/gather(refresh+build_prepared)",
    "作用域冻结(整体)",
    "谓词求值(逐候选)",
    "record_contacts(runtime 接触路径总账)",
];

#[cfg(feature = "profiling")]
static NS: [std::sync::atomic::AtomicU64; 16] = [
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
    std::sync::atomic::AtomicU64::new(0),
];

#[cfg(feature = "profiling")]
static ATTEMPTED: [std::sync::atomic::AtomicU64; 16] = [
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
    std::sync::atomic::AtomicU64::new(0),
];

#[cfg(feature = "profiling")]
static RENDER_BYTES: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
#[cfg(feature = "profiling")]
static RENDER_CALLS: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);

#[cfg(feature = "profiling")]
pub fn record(phase: u8, d: std::time::Duration) {
    use std::sync::atomic::Ordering::Relaxed;
    NS[phase as usize].fetch_add(d.as_nanos() as u64, Relaxed);
}

/// ★ 仪表自检:进入计时区即记一次 attempt ⇒ **"恒 0"(有 attempt、无时长)与
///   "未采集"(无 attempt)从此可区分** —— 恒 0 看起来像"这段不要钱",
///   那是本轮最危险的错觉(Lead 复核纪律)。
#[cfg(feature = "profiling")]
pub fn attempt(phase: u8) {
    use std::sync::atomic::Ordering::Relaxed;
    ATTEMPTED[phase as usize].fetch_add(1, Relaxed);
}

/// 快照序列化的字节数/调用数(渲染细分:格式化 vs 组装的对账输入)。
#[cfg(feature = "profiling")]
pub fn record_render_stats(bytes: u64, calls: u64) {
    use std::sync::atomic::Ordering::Relaxed;
    RENDER_BYTES.fetch_add(bytes, Relaxed);
    RENDER_CALLS.fetch_add(calls, Relaxed);
}

#[cfg(feature = "profiling")]
pub fn render_stats() -> (u64, u64) {
    use std::sync::atomic::Ordering::Relaxed;
    (RENDER_BYTES.load(Relaxed), RENDER_CALLS.load(Relaxed))
}

#[cfg(feature = "profiling")]
pub fn attempts() -> [u64; 16] {
    use std::sync::atomic::Ordering::Relaxed;
    let mut out = [0u64; 16];
    for (i, cell) in ATTEMPTED.iter().enumerate() {
        out[i] = cell.load(Relaxed);
    }
    out
}

#[cfg(feature = "profiling")]
pub fn reset_attempts() {
    use std::sync::atomic::Ordering::Relaxed;
    for cell in ATTEMPTED.iter() {
        cell.store(0, Relaxed);
    }
}

#[cfg(not(feature = "profiling"))]
pub fn attempts() -> [u64; 16] {
    [u64::MAX; 16]
}

#[cfg(not(feature = "profiling"))]
pub fn record(_phase: u8, _d: std::time::Duration) {}

#[cfg(not(feature = "profiling"))]
pub fn record_render_stats(_bytes: u64, _calls: u64) {}

#[cfg(not(feature = "profiling"))]
pub fn reset_attempts() {}

/// 必须被采到的相位(装载无关、每步必走):快照族 + 冻结/谓词/全局槽位准备。
/// 接触族(0,1,2,3,7,8,9,15)与判据(4,信封构建)是**负载相关** ⇒ 不进必须集。
#[cfg(feature = "profiling")]
pub const REQUIRED_PHASES: [u8; 7] = [5, 6, 10, 11, 12, 13, 14];

#[cfg(not(feature = "profiling"))]
pub const REQUIRED_PHASES: [u8; 0] = [];

/// 取各相位累计纳秒并**清零**(perf_probe 每个 repeat 之间调用 ⇒ 各轮不串账)。
#[cfg(feature = "profiling")]
pub fn take_report() -> [u64; 16] {
    use std::sync::atomic::Ordering::Relaxed;
    let mut out = [0u64; 16];
    for (i, cell) in NS.iter().enumerate() {
        out[i] = cell.swap(0, Relaxed);
    }
    out
}

#[cfg(not(feature = "profiling"))]
pub fn take_report() -> [u64; 16] {
    [0; 16]
}

/// 计时宏:默认构建 = 只执行 body;profiling 构建 = 计时 + 累加。
#[cfg(feature = "profiling")]
#[macro_export]
macro_rules! phase_time {
    ($phase:expr, $body:block) => {{
        $crate::profiling::attempt($phase);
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
