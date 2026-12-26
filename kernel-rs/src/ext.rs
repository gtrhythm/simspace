//! 扩展 ABI:稳定 C ABI · 一次调用处理**整个作用域** · 能力式供给 · 写侧对账。
//!
//! 头文件:[`../include/simspace_ext.h`](../include/simspace_ext.h)(**同一份头文件**
//! 能被 Rust 与 C 扩展共用)。
//!
//! 信任机制(不靠"信任人"):
//! 1. **能力式供给** —— 只把**声明过**的读槽交给扩展;未声明 ⇒ 拿不到;
//! 2. **写侧对账** —— 内核按**写掩码**核对(声明写 X 必须真写 X);
//! 3. **降级** —— 对不上的扩展不被调度(失败策略:中止 / 继续);
//! 4. **出处** —— 扩展身份与版本进记录。
//!
//! **ABI 里没有**:锁 / 等待 / 获取 / 释放 / 事务 / 聚合结论。
//!
//! ## 性能:预备好的调用(`PreparedCall`)
//!
//! 目标标识 / 成员名 / 量名 —— 这些**步内不变** ⇒ C 字符串**建一次**
//! (作用域冻结时),步内复用 ⇒ 每次调用**零分配**。
//! 读槽 / 写槽的值每步会变 ⇒ 用**取数计划**(`SlotPlan`:状态槽下标表)
//! 就地刷新,不重新分配。

use std::collections::HashMap;
use std::ffi::{c_char, c_void, CStr, CString};

use crate::definitions::{Mode, OwnerKey};
use crate::json::{self, Json};
use crate::state::{StateStore, NONE};
use crate::text::{c_ptr_eq, text_ptr, text_value, TextValue};

// ---- C ABI 的常量 ------------------------------------------------------------

pub const SIMSPACE_ABI_VERSION: u32 = 1;

pub const SIMSPACE_OK: i32 = 0;
pub const SIMSPACE_ERR_UNDECLARED_READ: i32 = 1;
pub const SIMSPACE_ERR_CROSS_TARGET_READ: i32 = 2;
pub const SIMSPACE_ERR_MODE_MISMATCH: i32 = 3;
pub const SIMSPACE_ERR_AMBIGUOUS_MEMBER: i32 = 4;
pub const SIMSPACE_ERR_NO_WINDOW_DATA: i32 = 5;
pub const SIMSPACE_ERR_UNDECLARED_WRITE: i32 = 6;
pub const SIMSPACE_ERR_CROSS_TARGET_WRITE: i32 = 7;
pub const SIMSPACE_ERR_CRASH: i32 = 8;
pub const SIMSPACE_ERR_BAD_RESULT: i32 = 9;
pub const SIMSPACE_ERR_CRITERION_ERROR: i32 = 10;
pub const SIMSPACE_ERR_BAD_CONCLUSION: i32 = 11;
pub const SIMSPACE_ERR_MISSING_WITNESS: i32 = 12;
pub const SIMSPACE_ERR_INCOMPLETE_WITNESS: i32 = 13;
pub const SIMSPACE_ERR_WITNESS_OUTSIDE: i32 = 14;
/// 扩展写出了非有限值(违约)—— ADR-0041。
pub const SIMSPACE_ERR_NON_FINITE_VALUE: i32 = 15;

pub const SIMSPACE_CALL_FUNCTION: i32 = 1;
pub const SIMSPACE_CALL_CRITERION: i32 = 2;
pub const SIMSPACE_CALL_CONTACT: i32 = 3;
pub const SIMSPACE_CALL_LOAD: i32 = 4;

pub const SIMSPACE_SLOT_F64: i32 = 1;
pub const SIMSPACE_SLOT_F64X3: i32 = 2;
pub const SIMSPACE_SLOT_I64: i32 = 3;
pub const SIMSPACE_SLOT_TEXT: i32 = 4;

// ---- ABI 结构体(repr(C),与 C 头文件逐字对应) --------------------------------

#[repr(C)]
#[derive(Clone, Copy)]
pub struct SimspaceSlot {
    pub kind: i32,
    pub width: u32,
    pub data: *mut c_void,
    pub len: u64,
}

#[repr(C)]
#[derive(Clone, Copy)]
pub struct SimspaceQuantityRef {
    pub name: *const c_char,
    pub mode: *const c_char,
}

#[repr(C)]
pub struct SimspaceCallCtx {
    pub abi_version: u32,
    pub kind: u32,
    pub time: f64,
    pub step: f64,
    pub macro_step: f64,
    pub target_count: u64,
    pub target_ids: *const *const c_char,
    pub member_a: *const *const c_char,
    pub member_b: *const *const c_char,
    pub reads: *const SimspaceQuantityRef,
    pub read_count: u64,
    pub writes: *const SimspaceQuantityRef,
    pub write_count: u64,
    pub read_slots: *mut *mut SimspaceSlot,
    pub write_slots: *mut *mut SimspaceSlot,
    pub params_json: *const c_char,
    pub resolver: *mut c_void,
}

#[repr(C)]
pub struct SimspaceOutcome {
    pub status: i32,
    pub write_mask: u64,
    pub result_json: *const c_char,
    pub message: *const c_char,
    pub error_json: *const c_char,
}

impl Default for SimspaceOutcome {
    fn default() -> Self {
        SimspaceOutcome {
            status: SIMSPACE_OK,
            write_mask: 0,
            result_json: std::ptr::null(),
            message: std::ptr::null(),
            error_json: std::ptr::null(),
        }
    }
}

pub type SimspaceExtFn =
    unsafe extern "C" fn(*const SimspaceCallCtx, *mut SimspaceOutcome) -> i32;

// ---- 内核侧的"解析器"(扩展通过能力通道访问) ---------------------------------

/// 内核在一次调用期间持有的数据。扩展**不该**直接碰它(通过 `simspace_ctx_*` 访问)。
///
/// 缓冲用**裸指针**指着 `CallInput` 的槽缓冲 ⇒ 解析器可以在多次调用之间**复用**
/// (步内不变的部分只建一次)。
pub struct Resolver {
    pub reads: Vec<(String, String)>,
    pub writes: Vec<(String, String)>,
    pub read_kind: Vec<i32>,
    /// 读槽的数值缓冲(指向 `CallInput` 的槽)
    pub read_num: Vec<*mut f64>,
    pub read_num_len: Vec<usize>,
    /// 读槽的文本指针表(指向 `CallInput` 的槽)
    pub read_text: Vec<*const *const c_char>,
    pub read_text_len: Vec<usize>,
    /// 写槽的数值缓冲(指向 `CallInput` 的槽;扩展**就地写**)
    pub write_num: Vec<*mut f64>,
    pub write_num_len: Vec<usize>,
    pub write_text: Vec<*const *const c_char>,
    pub write_text_len: Vec<usize>,
    pub write_mask: u64,
    /// ★ **读侧对账掩码**(ADR-0061):第 i 位 = 第 i 条**声明读**被消费过。
    ///
    /// 由 `simspace_ctx_read_value` / `simspace_ctx_read_text` 置位 ⇒
    /// 扩展**只能**经 ctx API 取数 ⇒ 内核**必然**看得见它读了什么。
    /// ⇒ 与 `write_mask` 对称:**声明读 X 必须真读 X**。
    ///
    /// ★ 这是**内核侧 Rust 结构**(由 `SimspaceCallCtx.resolver` 指向)⇒
    ///   **扩展 C ABI 一字未改**。
    pub read_mask: u64,
    /// ★ **读侧「解析位」掩码**(ADR-0061):第 i 位 = 第 i 条声明读**被解析过槽**。
    ///
    /// ⇒ "用到"= **取过值**(read_mask) **或** **解析过槽**(resolve_mask)——
    ///   后者让**条件读**(只在某个分支里取值)不算"声明了没用"。
    pub resolve_mask: u64,
    /// 每个目标的**第一个**成员(C 字符串)
    pub member_a: *const CString,
    /// 每个目标的**第二个**成员(C 字符串;成员级作用域为空)
    pub member_b: *const CString,
    pub target_count: usize,
    /// 每个目标的作用对象类别
    pub target_kind: Vec<Mode>,
}

impl Resolver {
    pub fn new() -> Resolver {
        Resolver {
            reads: Vec::new(),
            writes: Vec::new(),
            read_kind: Vec::new(),
            read_num: Vec::new(),
            read_num_len: Vec::new(),
            read_text: Vec::new(),
            read_text_len: Vec::new(),
            write_num: Vec::new(),
            write_num_len: Vec::new(),
            write_text: Vec::new(),
            write_text_len: Vec::new(),
            write_mask: 0,
            read_mask: 0,
            resolve_mask: 0,
            member_a: std::ptr::null(),
            member_b: std::ptr::null(),
            target_count: 0,
            target_kind: Vec::new(),
        }
    }

    fn find_read(&self, name: &str, mode: &str) -> Option<usize> {
        self.reads
            .iter()
            .position(|(n, m)| n == name && m == mode)
    }

    fn find_write(&self, name: &str, mode: &str) -> Option<usize> {
        self.writes
            .iter()
            .position(|(n, m)| n == name && m == mode)
    }

    /// 第一个目标的成员列表(成员对 = 两个;成员级 = 一个)。
    fn first_members(&self) -> Vec<CString> {
        let mut list: Vec<CString> = Vec::new();
        if self.target_count == 0 {
            return list;
        }
        unsafe {
            let a = &*self.member_a;
            list.push(a.clone());
            let b = &*self.member_b;
            if !b.is_empty() {
                list.push(b.clone());
            }
        }
        list
    }
}

// ---- 扩展注册表 -------------------------------------------------------------

#[derive(Clone)]
pub struct Registration {
    pub id: String,
    pub version: String,
    pub kind: i32,
    pub func: SimspaceExtFn,
    /// ★ **描述面**(2026-11-23 新增):一句话说明这条条目"**能干什么**"。
    ///
    /// **兼容性**:字段**追加在末尾** ⇒ 既有字段(`id`/`version`/`kind`/`func`)的
    /// **顺序与含义一字未改**;**C ABI 没变**
    /// ([`../include/simspace_ext.h`](../include/simspace_ext.h) 的
    /// `SimspaceExtRegistration` 逐字未动)⇒ 外部 `.so` 扩展**不受影响**。
    /// ★ Rust 侧是**源码级**的破坏性变更:结构体字面量构造点必须补这个字段
    /// (本仓库内的构造点:`fixtures.rs` 与 `registry.rs`)。
    /// ⇒ 依据:`docs/design/agent-library-query-surface.md` §2(查询面)。
    pub summary: String,
}

#[derive(Clone, Default)]
pub struct Registry {
    items: HashMap<(String, String), Registration>,
}

impl Registry {
    pub fn new() -> Registry {
        Registry {
            items: HashMap::new(),
        }
    }

    pub fn register(&mut self, registration: Registration) {
        self.items.insert(
            (registration.id.clone(), registration.version.clone()),
            registration,
        );
    }

    pub fn get(&self, id: &str, version: &str) -> Option<&Registration> {
        self.items.get(&(id.to_string(), version.to_string()))
    }

    pub fn identities(&self) -> Vec<(String, String)> {
        let mut keys: Vec<(String, String)> = self.items.keys().cloned().collect();
        keys.sort();
        keys
    }

    /// 全部注册项(按 `id` 再按 `version` 排序)—— **查询面**的落点。
    ///
    /// ★ `identities()` 只给 `(id, version)`;**描述面**要在这里拿。
    pub fn entries(&self) -> Vec<&Registration> {
        let mut list: Vec<&Registration> = self.items.values().collect();
        list.sort_by(|left, right| {
            left.id
                .cmp(&right.id)
                .then_with(|| left.version.cmp(&right.version))
        });
        list
    }
}

// ---- 调用台账(按条目分账) ---------------------------------------------------
//
// ★ **为什么在这里记**:[`invoke`] 是**全部**扩展调用的**唯一咽喉**
// (函数 · 判据 · 接触 · 装载期扩展 —— 四处都走它)
// ⇒ 在这里记一笔 ⇒ **一条调用点都不漏**。
// ⇒ 依据:`docs/design/agent-library-query-surface.md` §3(调用台账)。

/// 一条库条目在本次运行里的**调用账**。
#[derive(Clone, Default)]
pub struct LedgerEntry {
    pub id: String,
    pub version: String,
    pub kind: i32,
    /// 实际调用次数(框架数出来的 ⇒ **不可伪造**)。
    pub calls: u64,
    /// 其中失败(状态码 ≠ OK)的次数。
    pub failures: u64,
}

/// **按条目分账的调用台账**。
///
/// ★ 全局状态(进程内)—— 理由:调用点分散在四个模块,而"计数"必须发生在
/// **调用发生的瞬间**(扩展自己数不了自己)。内核单线程跑 ⇒ 用 `Mutex` 兜住即可。
pub mod ledger {
    use super::LedgerEntry;
    use std::collections::BTreeMap;
    use std::sync::Mutex;

    static LEDGER: Mutex<Option<BTreeMap<(String, String), LedgerEntry>>> = Mutex::new(None);

    /// 记一笔:某条目被调用了 `ok`(状态码是不是 OK)。
    pub fn record(id: &str, version: &str, kind: i32, ok: bool) {
        let mut guard = match LEDGER.lock() {
            Ok(guard) => guard,
            Err(poisoned) => poisoned.into_inner(),
        };
        let map = guard.get_or_insert_with(BTreeMap::new);
        let entry = map
            .entry((id.to_string(), version.to_string()))
            .or_insert_with(|| LedgerEntry {
                id: id.to_string(),
                version: version.to_string(),
                kind,
                calls: 0,
                failures: 0,
            });
        entry.calls += 1;
        if !ok {
            entry.failures += 1;
        }
    }

    /// 台账快照(按 `id` 再按 `version` 排序 ⇒ 可复核)。
    pub fn snapshot() -> Vec<LedgerEntry> {
        let guard = match LEDGER.lock() {
            Ok(guard) => guard,
            Err(poisoned) => poisoned.into_inner(),
        };
        match guard.as_ref() {
            None => Vec::new(),
            Some(map) => map.values().cloned().collect(),
        }
    }

    /// 清空(一次运行开始前调)。
    pub fn reset() {
        let mut guard = match LEDGER.lock() {
            Ok(guard) => guard,
            Err(poisoned) => poisoned.into_inner(),
        };
        *guard = None;
    }
}

// ---- 能力通道(扩展调用的 C 函数) --------------------------------------------

unsafe fn resolver_of<'a>(ctx: *const SimspaceCallCtx) -> Option<&'a mut Resolver> {
    if ctx.is_null() {
        return None;
    }
    let raw = (*ctx).resolver;
    if raw.is_null() {
        return None;
    }
    Some(&mut *(raw as *mut Resolver))
}

/// 要一片读数据(按**名字**要 ⇒ 内核检查声明与归属)。
///
/// 成功:返回 `SIMSPACE_OK` 并把数据填进 `out`;失败:返回错误码。
#[no_mangle]
pub unsafe extern "C" fn simspace_ctx_request_read(
    ctx: *const SimspaceCallCtx,
    name: *const c_char,
    mode: *const c_char,
    member: *const c_char,
    other_target: *const c_char,
    out: *mut SimspaceSlot,
) -> i32 {
    let resolver = match resolver_of(ctx) {
        Some(resolver) => resolver,
        None => return SIMSPACE_ERR_NO_WINDOW_DATA,
    };
    if name.is_null() || mode.is_null() || out.is_null() {
        return SIMSPACE_ERR_UNDECLARED_READ;
    }
    let name_str = match CStr::from_ptr(name).to_str() {
        Ok(text) => text,
        Err(_) => return SIMSPACE_ERR_UNDECLARED_READ,
    };
    let mode_str = match CStr::from_ptr(mode).to_str() {
        Ok(text) => text,
        Err(_) => return SIMSPACE_ERR_UNDECLARED_READ,
    };
    let member_str = if member.is_null() {
        None
    } else {
        match CStr::from_ptr(member).to_str() {
            Ok(text) => Some(text.to_string()),
            Err(_) => return SIMSPACE_ERR_UNDECLARED_READ,
        }
    };

    // 1) 能力式供给:没声明 ⇒ 拿不到
    let index = match resolver.find_read(name_str, mode_str) {
        Some(index) => index,
        None => return SIMSPACE_ERR_UNDECLARED_READ,
    };
    let scope_mode = Mode::parse(mode_str).unwrap_or(Mode::Member);
    let target_kind = resolver.target_kind.first().copied().unwrap_or(Mode::Member);

    // 2) 越权读别的作用对象(比对**归属键**,不是外部标识 —— 归属键才是"同一个对象")
    if !other_target.is_null() {
        let wanted = CStr::from_ptr(other_target).to_string_lossy().into_owned();
        let members = resolver.first_members();
        let scope_owner = if members.len() >= 2 {
            format!(
                "{}+{}",
                members[0].to_string_lossy(),
                members[1].to_string_lossy()
            )
        } else {
            members
                .first()
                .map(|m| m.to_string_lossy().into_owned())
                .unwrap_or_default()
        };
        if scope_owner != wanted {
            return SIMSPACE_ERR_CROSS_TARGET_READ;
        }
    }

    // 3) 归属检查(与 Python 参考实现同序)
    if scope_mode == Mode::Pair {
        if target_kind != Mode::Pair {
            return SIMSPACE_ERR_MODE_MISMATCH;
        }
    } else if target_kind == Mode::Member {
        let members = resolver.first_members();
        let bound = members.first().map(|m| m.to_string_lossy().into_owned());
        if let Some(requested) = &member_str {
            if Some(requested.clone()) != bound {
                return SIMSPACE_ERR_CROSS_TARGET_READ;
            }
        }
    } else {
        let members = resolver.first_members();
        let requested = match &member_str {
            Some(text) => text.clone(),
            None => return SIMSPACE_ERR_AMBIGUOUS_MEMBER,
        };
        if !members.iter().any(|m| m.to_string_lossy() == requested) {
            return SIMSPACE_ERR_CROSS_TARGET_READ;
        }
    }

    // 4) 把数据交出去
    let kind = resolver.read_kind[index];
    if kind == SIMSPACE_SLOT_TEXT {
        (*out).kind = SIMSPACE_SLOT_TEXT;
        (*out).width = 1;
        (*out).data = resolver.read_text[index] as *mut c_void;
        (*out).len = resolver.read_text_len[index] as u64;
    } else {
        (*out).kind = kind;
        (*out).width = 1;
        (*out).data = resolver.read_num[index] as *mut c_void;
        (*out).len = resolver.read_num_len[index] as u64;
    }
    SIMSPACE_OK
}

/// 要写一个**没在写集里声明**的量(内核按声明核对)。
#[no_mangle]
pub unsafe extern "C" fn simspace_ctx_request_write(
    ctx: *const SimspaceCallCtx,
    name: *const c_char,
    mode: *const c_char,
    target_index: u64,
    value: f64,
) -> i32 {
    let resolver = match resolver_of(ctx) {
        Some(resolver) => resolver,
        None => return SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    if name.is_null() || mode.is_null() {
        return SIMSPACE_ERR_UNDECLARED_WRITE;
    }
    let name_str = match CStr::from_ptr(name).to_str() {
        Ok(text) => text,
        Err(_) => return SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let mode_str = match CStr::from_ptr(mode).to_str() {
        Ok(text) => text,
        Err(_) => return SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let index = match resolver.find_write(name_str, mode_str) {
        Some(index) => index,
        None => return SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    if target_index >= resolver.write_num_len[index] as u64 {
        return SIMSPACE_ERR_CROSS_TARGET_WRITE;
    }
    *resolver.write_num[index].add(target_index as usize) = value;
    resolver.write_mask |= 1u64 << index;
    SIMSPACE_OK
}

/// 读一个已声明读槽的值(按槽下标)。
#[no_mangle]
pub unsafe extern "C" fn simspace_ctx_read_value(
    ctx: *const SimspaceCallCtx,
    read_index: u64,
    target_index: u64,
    out: *mut f64,
) -> i32 {
    let resolver = match resolver_of(ctx) {
        Some(resolver) => resolver,
        None => return SIMSPACE_ERR_NO_WINDOW_DATA,
    };
    if read_index as usize >= resolver.read_num.len() {
        return SIMSPACE_ERR_NO_WINDOW_DATA;
    }
    if target_index as usize >= resolver.read_num_len[read_index as usize] {
        return SIMSPACE_ERR_NO_WINDOW_DATA;
    }
    // ★ 读侧对账(ADR-0061):这一条**声明读**被消费了 ⇒ 置位。
    resolver.read_mask |= 1u64 << read_index;
    *out = *resolver.read_num[read_index as usize].add(target_index as usize);
    SIMSPACE_OK
}

/// 读一个已声明读槽的文本(按槽下标)。
/// 读一个已声明读槽的文本(按槽下标)。
///
/// ★ **缺席 ≠ 空串**(ADR-0044 §子类 B):该位置**没有值**时返回
/// `SIMSPACE_ERR_NO_WINDOW_DATA`(**不**填 `out`)⇒ 扩展得到"读不到",
/// 而不是把一个空串当成真值。
#[no_mangle]
pub unsafe extern "C" fn simspace_ctx_read_text(
    ctx: *const SimspaceCallCtx,
    read_index: u64,
    target_index: u64,
    out: *mut *const c_char,
) -> i32 {
    let resolver = match resolver_of(ctx) {
        Some(resolver) => resolver,
        None => return SIMSPACE_ERR_NO_WINDOW_DATA,
    };
    if read_index as usize >= resolver.read_text.len() {
        return SIMSPACE_ERR_NO_WINDOW_DATA;
    }
    if target_index as usize >= resolver.read_text_len[read_index as usize] {
        return SIMSPACE_ERR_NO_WINDOW_DATA;
    }
    // ★ 读侧对账(ADR-0061):**即使该位置"没有值"也算已消费** ——
    //   扩展已经就这个读槽做了分支判断(ADR-0044「缺席 ≠ 空串」)⇒ 它**用上了**这个读。
    resolver.read_mask |= 1u64 << read_index;
    let ptr = *resolver.read_text[read_index as usize].add(target_index as usize);
    if ptr.is_null() {
        // 该位置**没有值** ⇒ "读不到"(不是空串)
        return SIMSPACE_ERR_NO_WINDOW_DATA;
    }
    *out = ptr;
    SIMSPACE_OK
}

/// 写一个已声明写槽的值(按槽下标);写掩码由内核维护。
#[no_mangle]
pub unsafe extern "C" fn simspace_ctx_write_value(
    ctx: *const SimspaceCallCtx,
    write_index: u64,
    target_index: u64,
    value: f64,
) -> i32 {
    let resolver = match resolver_of(ctx) {
        Some(resolver) => resolver,
        None => return SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    if write_index as usize >= resolver.write_num.len() {
        return SIMSPACE_ERR_UNDECLARED_WRITE;
    }
    if target_index as usize >= resolver.write_num_len[write_index as usize] {
        return SIMSPACE_ERR_CROSS_TARGET_WRITE;
    }
    *resolver.write_num[write_index as usize].add(target_index as usize) = value;
    resolver.write_mask |= 1u64 << write_index;
    SIMSPACE_OK
}

/// 参数的 JSON 文本(判据用)。
#[no_mangle]
pub unsafe extern "C" fn simspace_ctx_params(ctx: *const SimspaceCallCtx) -> *const c_char {
    if ctx.is_null() {
        return std::ptr::null();
    }
    (*ctx).params_json
}

// ---- 给扩展用的安全包装(Rust 侧) --------------------------------------------

/// 扩展看到的上下文(安全封装)。
pub struct ExtView<'a> {
    ctx: &'a SimspaceCallCtx,
}

impl<'a> ExtView<'a> {
    pub fn new(ctx: &'a SimspaceCallCtx) -> ExtView<'a> {
        ExtView { ctx }
    }

    pub fn target_count(&self) -> usize {
        self.ctx.target_count as usize
    }

    pub fn kind(&self) -> i32 {
        self.ctx.kind as i32
    }

    pub fn time(&self) -> f64 {
        self.ctx.time
    }

    pub fn step(&self) -> f64 {
        self.ctx.step
    }

    pub fn macro_step(&self) -> f64 {
        self.ctx.macro_step
    }

    pub fn target_id(&self, index: usize) -> String {
        unsafe {
            let ptr = *self.ctx.target_ids.add(index);
            if ptr.is_null() {
                String::new()
            } else {
                CStr::from_ptr(ptr).to_string_lossy().into_owned()
            }
        }
    }

    pub fn member(&self, target: usize, which: usize) -> Option<String> {
        unsafe {
            let table = if which == 0 {
                self.ctx.member_a
            } else {
                self.ctx.member_b
            };
            if table.is_null() {
                return None;
            }
            let ptr = *table.add(target);
            if ptr.is_null() {
                None
            } else {
                Some(CStr::from_ptr(ptr).to_string_lossy().into_owned())
            }
        }
    }

    /// 读槽的个数
    pub fn read_count(&self) -> usize {
        self.ctx.read_count as usize
    }

    pub fn write_count(&self) -> usize {
        self.ctx.write_count as usize
    }

    /// 读槽的名字/模式
    pub fn read_ref(&self, index: usize) -> (String, String) {
        unsafe {
            let item = &*self.ctx.reads.add(index);
            (
                CStr::from_ptr(item.name).to_string_lossy().into_owned(),
                CStr::from_ptr(item.mode).to_string_lossy().into_owned(),
            )
        }
    }

    pub fn write_ref(&self, index: usize) -> (String, String) {
        unsafe {
            let item = &*self.ctx.writes.add(index);
            (
                CStr::from_ptr(item.name).to_string_lossy().into_owned(),
                CStr::from_ptr(item.mode).to_string_lossy().into_owned(),
            )
        }
    }

    /// 找读槽的下标(按名字)—— **不分配**。
    ///
    /// ★ **读侧对账**(ADR-0061):找到 ⇒ 置「**解析位**」——
    ///   扩展**声明了要用**这个量(哪怕取值在分支里)⇒ 算"用到"。
    ///   这让**条件读**不会被误判成"声明了没用"(见 ADR-0061 后果 ②)。
    pub fn find_read(&self, name: &str) -> Option<usize> {
        let found = (0..self.read_count()).find(|i| {
            unsafe {
                let item = &*self.ctx.reads.add(*i);
                c_ptr_eq(item.name, name)
            }
        });
        if let Some(index) = found {
            // ★ 解析位:这是**内核侧**状态 ⇒ 不改 C ABI。
            if let Some(resolver) = unsafe { resolver_of(self.ctx) } {
                resolver.resolve_mask |= 1u64 << index;
            }
        }
        found
    }

    /// 找写槽的下标(按名字)—— **不分配**。
    pub fn find_write(&self, name: &str) -> Option<usize> {
        (0..self.write_count()).find(|i| {
            unsafe {
                let item = &*self.ctx.writes.add(*i);
                c_ptr_eq(item.name, name)
            }
        })
    }

    pub fn read_value(&self, read_index: usize, target: usize) -> Result<f64, i32> {
        let mut out = 0.0f64;
        let code = unsafe {
            simspace_ctx_read_value(self.ctx, read_index as u64, target as u64, &mut out)
        };
        if code == SIMSPACE_OK {
            Ok(out)
        } else {
            Err(code)
        }
    }

    pub fn read_text(&self, read_index: usize, target: usize) -> Result<String, i32> {
        let mut ptr: *const c_char = std::ptr::null();
        let code =
            unsafe { simspace_ctx_read_text(self.ctx, read_index as u64, target as u64, &mut ptr) };
        if code == SIMSPACE_OK {
            Ok(unsafe { CStr::from_ptr(ptr) }.to_string_lossy().into_owned())
        } else {
            Err(code)
        }
    }

    /// 读一个文本槽并**直接比对**—— **零分配**(热路径)。
    ///
    /// ★ 该位置**没有值** ⇒ 返回 `Ok(false)`(**不匹配**)——
    /// "缺席"与"值就是空串"必须可辨(ADR-0044 §子类 B)。
    pub fn read_text_equals(
        &self,
        read_index: usize,
        target: usize,
        text: &str,
    ) -> Result<bool, i32> {
        let mut ptr: *const c_char = std::ptr::null();
        let code =
            unsafe { simspace_ctx_read_text(self.ctx, read_index as u64, target as u64, &mut ptr) };
        if code == SIMSPACE_OK {
            Ok(c_ptr_eq(ptr, text))
        } else if code == SIMSPACE_ERR_NO_WINDOW_DATA {
            // 缺席 ⇒ **不匹配**(不是错误,也不是"空串相等")
            Ok(false)
        } else {
            Err(code)
        }
    }

    pub fn write_value(&self, write_index: usize, target: usize, value: f64) -> Result<(), i32> {
        let code = unsafe {
            simspace_ctx_write_value(self.ctx, write_index as u64, target as u64, value)
        };
        if code == SIMSPACE_OK {
            Ok(())
        } else {
            Err(code)
        }
    }

    /// 能力通道:要一片读数据(按名字)。
    pub fn request_read(
        &self,
        name: &str,
        mode: &str,
        member: Option<&str>,
        other_target: Option<&str>,
    ) -> Result<ExtSlot, i32> {
        let name_c = CString::new(name).map_err(|_| SIMSPACE_ERR_UNDECLARED_READ)?;
        let mode_c = CString::new(mode).map_err(|_| SIMSPACE_ERR_UNDECLARED_READ)?;
        let member_c = match member {
            Some(text) => Some(CString::new(text).map_err(|_| SIMSPACE_ERR_UNDECLARED_READ)?),
            None => None,
        };
        let other_c = match other_target {
            Some(text) => Some(CString::new(text).map_err(|_| SIMSPACE_ERR_UNDECLARED_READ)?),
            None => None,
        };
        let mut slot = SimspaceSlot {
            kind: 0,
            width: 0,
            data: std::ptr::null_mut(),
            len: 0,
        };
        let code = unsafe {
            simspace_ctx_request_read(
                self.ctx,
                name_c.as_ptr(),
                mode_c.as_ptr(),
                member_c
                    .as_ref()
                    .map(|c| c.as_ptr())
                    .unwrap_or(std::ptr::null()),
                other_c
                    .as_ref()
                    .map(|c| c.as_ptr())
                    .unwrap_or(std::ptr::null()),
                &mut slot,
            )
        };
        if code != SIMSPACE_OK {
            return Err(code);
        }
        Ok(ExtSlot {
            kind: slot.kind,
            len: slot.len as usize,
            data: slot.data,
        })
    }

    /// 能力通道:要写一个没声明的量。
    pub fn request_write(
        &self,
        name: &str,
        mode: &str,
        target: usize,
        value: f64,
    ) -> Result<(), i32> {
        let name_c = CString::new(name).map_err(|_| SIMSPACE_ERR_UNDECLARED_WRITE)?;
        let mode_c = CString::new(mode).map_err(|_| SIMSPACE_ERR_UNDECLARED_WRITE)?;
        let code = unsafe {
            simspace_ctx_request_write(
                self.ctx,
                name_c.as_ptr(),
                mode_c.as_ptr(),
                target as u64,
                value,
            )
        };
        if code == SIMSPACE_OK {
            Ok(())
        } else {
            Err(code)
        }
    }

    /// 作用域归属键的文本形式(成员对 = "a+b")。
    pub fn owner_text(&self) -> String {
        let first = self.member(0, 0).unwrap_or_default();
        match self.member(0, 1) {
            Some(second) if !second.is_empty() => format!("{}+{}", first, second),
            _ => first,
        }
    }

    /// 读槽的量文本(name@mode)。
    pub fn read_text_of(&self, index: usize) -> String {
        let (name, mode) = self.read_ref(index);
        format!("{}@{}", name, mode)
    }

    pub fn params(&self) -> Result<Json, i32> {
        let raw = unsafe { simspace_ctx_params(self.ctx) };
        if raw.is_null() {
            return Ok(Json::obj());
        }
        let text = unsafe { CStr::from_ptr(raw) }.to_string_lossy().into_owned();
        json::parse(&text).map_err(|_| SIMSPACE_ERR_BAD_RESULT)
    }
}

/// 一片读数据(扩展拿到的是**内核的缓冲**,只读)。
pub struct ExtSlot {
    pub kind: i32,
    pub len: usize,
    pub data: *mut c_void,
}

impl ExtSlot {
    pub fn value(&self, index: usize) -> f64 {
        unsafe {
            if self.kind == SIMSPACE_SLOT_TEXT {
                return 0.0;
            }
            let ptr = self.data as *const f64;
            *ptr.add(index)
        }
    }

    pub fn text(&self, index: usize) -> String {
        unsafe {
            if self.kind != SIMSPACE_SLOT_TEXT {
                return String::new();
            }
            let ptr = self.data as *const *const c_char;
            let item = *ptr.add(index);
            if item.is_null() {
                String::new()
            } else {
                CStr::from_ptr(item).to_string_lossy().into_owned()
            }
        }
    }
}

/// 调用一次扩展(内核侧)。返回 `(状态码, 结果 JSON, 写掩码)`。
pub struct CallResult {
    pub status: i32,
    pub result: Option<Json>,
    pub write_mask: u64,
    /// ★ **读侧对账掩码**(ADR-0061):第 i 位 = 第 i 条声明读**被取过值**。
    pub read_mask: u64,
    /// ★ **读侧「解析位」掩码**(ADR-0061):第 i 位 = 第 i 条声明读**被解析过槽**。
    pub resolve_mask: u64,
    pub message: Option<String>,
    /// 扩展给出的结构化错误(可选)
    pub error: Option<Json>,
    /// 扩展的返回值**不是合法 JSON**时的解析错误(ADR-0041:非有限值 ⇒ 拒收)。
    pub result_parse_error: Option<String>,
}

/// 一个槽的数据(内核侧)。
pub enum SlotData {
    /// 数值槽(SoA 连续数组)
    Num(Vec<f64>),
    /// 文本槽(值 + C 字符串指针表)
    Text {
        values: Vec<TextValue>,
        ptrs: Vec<*const c_char>,
    },
}

impl SlotData {
    /// 文本槽(从字符串建;自动算指针表)。
    pub fn text(values: Vec<String>) -> SlotData {
        let arcs: Vec<TextValue> = values.iter().map(|v| text_value(v)).collect();
        let ptrs: Vec<*const c_char> = arcs.iter().map(text_ptr).collect();
        SlotData::Text {
            values: arcs,
            ptrs,
        }
    }

    pub fn len(&self) -> usize {
        match self {
            SlotData::Num(values) => values.len(),
            SlotData::Text { values, .. } => values.len(),
        }
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    pub fn kind(&self) -> i32 {
        match self {
            SlotData::Num(_) => SIMSPACE_SLOT_F64,
            SlotData::Text { .. } => SIMSPACE_SLOT_TEXT,
        }
    }
}

/// 槽的**取数计划**(作用域冻结时算一次)。
///
/// * `indices` —— 状态槽下标(按布局顺序);`NONE` = 该位置没有值;
/// * `text` —— 这个槽是不是文本槽。
///
/// 布局(与参考实现同一条约定):
/// * 归属模式与作用域类别**相同** ⇒ 每个目标一个值;
/// * 作用域是成员对、量是成员级 ⇒ **两片**(先这对的第一个成员,再第二个);
/// * 其余 ⇒ 全 0(数值槽)。
pub struct SlotPlan {
    pub qid: usize,
    pub indices: Vec<u32>,
    pub text: bool,
    /// ★ P2:这个槽读的是**冻结属性**(装载期定值、运行期三重不可写)⇒
    ///   `PreparedCall::new` 的首次 gather **照常填**(值就在那儿),
    ///   但 `refresh()` **跳过**(每步重搬常量 = 白搬;telehand 属性位占 93.6%,
    ///   工单 §1.4)。属性仍在读集里 ⇒ ADR-0061 读侧对账不受影响(只改搬运,不改声明)。
    pub static_slot: bool,
}

impl SlotPlan {
    /// 位置数(两片布局 ⇒ 两倍)。
    pub fn positions(&self) -> usize {
        self.indices.len()
    }
}

/// 一次调用的**规格**(内核准备)。
pub struct CallSpec {
    pub kind: i32,
    pub target_ids: Vec<CString>,
    /// 每个目标的第一个成员(C 字符串)
    pub member_a: Vec<CString>,
    /// 每个目标的第二个成员(C 字符串;成员级作用域为空)
    pub member_b: Vec<CString>,
    pub target_kinds: Vec<Mode>,
    pub reads: Vec<(String, String)>,
    pub writes: Vec<(String, String)>,
    pub read_plans: Vec<SlotPlan>,
    pub write_plans: Vec<SlotPlan>,
    pub params: Option<String>,
}

/// 预备好的调用:作用域冻结时建一次;步内复用 ⇒ **每次调用零分配**。
///
/// 步内不变的东西(目标标识 / 成员名 / 量名 / 指针表)**建一次**;
/// 每步会变的东西(读槽与写槽的值)**就地刷新**。
pub struct PreparedCall {
    input: CallInput,
    resolver: Resolver,
    read_plans: Vec<SlotPlan>,
    write_plans: Vec<SlotPlan>,
    read_names: Vec<CString>,
    read_modes: Vec<CString>,
    write_names: Vec<CString>,
    write_modes: Vec<CString>,
    read_refs: Vec<SimspaceQuantityRef>,
    write_refs: Vec<SimspaceQuantityRef>,
    target_id_ptrs: Vec<*const c_char>,
    member_a_ptrs: Vec<*const c_char>,
    member_b_ptrs: Vec<*const c_char>,
    read_slots: Vec<SimspaceSlot>,
    write_slots: Vec<SimspaceSlot>,
    read_slot_ptrs: Vec<*mut SimspaceSlot>,
    write_slot_ptrs: Vec<*mut SimspaceSlot>,
    params_c: Option<CString>,
}

/// 一次调用的输入(内核准备);扩展只看 `ctx`。
pub struct CallInput {
    pub kind: i32,
    pub time: f64,
    pub step: f64,
    pub macro_step: f64,
    pub target_ids: Vec<CString>,
    pub member_a: Vec<CString>,
    pub member_b: Vec<CString>,
    pub target_kinds: Vec<Mode>,
    pub reads: Vec<(String, String)>,
    pub writes: Vec<(String, String)>,
    pub read_slots: Vec<SlotData>,
    pub write_slots: Vec<SlotData>,
    pub params: Option<String>,
}

impl PreparedCall {
    /// 按规格建一次预备好的调用;`state` 用来做第一次取数(把缓冲填到最终长度)。
    pub fn new(spec: CallSpec, state: &StateStore) -> PreparedCall {
        let read_slots: Vec<SlotData> = spec
            .read_plans
            .iter()
            .map(|plan| {
                if plan.text {
                    // ★ 文本槽**保持位置**(ADR-0044 §子类 B):缓冲区按**位置数**开,
                    //   不是按"有值的个数"开 ⇒ 缺席的位置**留在原位**。
                    //   (压缩会让后面的成员整体前移 ⇒ 扩展读到**别人的值**。)
                    let positions = plan.positions();
                    SlotData::Text {
                        values: vec![crate::text::empty_text(); positions],
                        ptrs: vec![std::ptr::null(); positions],
                    }
                } else {
                    SlotData::Num(vec![0.0; plan.positions()])
                }
            })
            .collect();
        let write_slots: Vec<SlotData> = spec
            .write_plans
            .iter()
            .map(|plan| {
                if plan.text {
                    let positions = plan.positions();
                    SlotData::Text {
                        values: vec![crate::text::empty_text(); positions],
                        ptrs: vec![std::ptr::null(); positions],
                    }
                } else {
                    SlotData::Num(vec![0.0; plan.positions()])
                }
            })
            .collect();
        let mut call = PreparedCall {
            input: CallInput {
                kind: spec.kind,
                time: 0.0,
                step: 0.0,
                macro_step: 0.0,
                target_ids: spec.target_ids,
                member_a: spec.member_a,
                member_b: spec.member_b,
                target_kinds: spec.target_kinds,
                reads: spec.reads,
                writes: spec.writes,
                read_slots,
                write_slots,
                params: spec.params,
            },
            resolver: Resolver::new(),
            read_plans: spec.read_plans,
            write_plans: spec.write_plans,
            read_names: Vec::new(),
            read_modes: Vec::new(),
            write_names: Vec::new(),
            write_modes: Vec::new(),
            read_refs: Vec::new(),
            write_refs: Vec::new(),
            target_id_ptrs: Vec::new(),
            member_a_ptrs: Vec::new(),
            member_b_ptrs: Vec::new(),
            read_slots: Vec::new(),
            write_slots: Vec::new(),
            read_slot_ptrs: Vec::new(),
            write_slot_ptrs: Vec::new(),
            params_c: None,
        };
        call.link();
        // ★ P2:首次 gather **必须全量填**(含 static_slot)—— 这是"装载期参数覆盖之后"
        //   的那一次,冻结属性的值就在这儿进槽;此后的 `refresh()` 才跳过 static 槽。
        //   (若这里也走 refresh,static 槽永远停留在 0 ⇒ 扩展读属性读到 0 ⇒ 判定全变。)
        for index in 0..call.read_plans.len() {
            gather(state, &call.read_plans[index], &mut call.input.read_slots[index]);
        }
        for index in 0..call.write_plans.len() {
            gather(state, &call.write_plans[index], &mut call.input.write_slots[index]);
        }
        call
    }

    /// 从一个现成的输入建(装载期 / 判据 / 接触 —— 一次性的调用)。
    pub fn from_input(input: CallInput) -> PreparedCall {
        let mut call = PreparedCall {
            input,
            resolver: Resolver::new(),
            read_plans: Vec::new(),
            write_plans: Vec::new(),
            read_names: Vec::new(),
            read_modes: Vec::new(),
            write_names: Vec::new(),
            write_modes: Vec::new(),
            read_refs: Vec::new(),
            write_refs: Vec::new(),
            target_id_ptrs: Vec::new(),
            member_a_ptrs: Vec::new(),
            member_b_ptrs: Vec::new(),
            read_slots: Vec::new(),
            write_slots: Vec::new(),
            read_slot_ptrs: Vec::new(),
            write_slot_ptrs: Vec::new(),
            params_c: None,
        };
        call.link();
        call
    }

    /// 建好"步内不变"的那一半:C 字符串 · 指针表 · 解析器。
    fn link(&mut self) {
        self.read_names = self
            .input
            .reads
            .iter()
            .map(|(name, _)| CString::new(name.as_str()).unwrap_or_default())
            .collect();
        self.read_modes = self
            .input
            .reads
            .iter()
            .map(|(_, mode)| CString::new(mode.as_str()).unwrap_or_default())
            .collect();
        self.write_names = self
            .input
            .writes
            .iter()
            .map(|(name, _)| CString::new(name.as_str()).unwrap_or_default())
            .collect();
        self.write_modes = self
            .input
            .writes
            .iter()
            .map(|(_, mode)| CString::new(mode.as_str()).unwrap_or_default())
            .collect();
        self.read_refs = self
            .read_names
            .iter()
            .zip(self.read_modes.iter())
            .map(|(name, mode)| SimspaceQuantityRef {
                name: name.as_ptr(),
                mode: mode.as_ptr(),
            })
            .collect();
        self.write_refs = self
            .write_names
            .iter()
            .zip(self.write_modes.iter())
            .map(|(name, mode)| SimspaceQuantityRef {
                name: name.as_ptr(),
                mode: mode.as_ptr(),
            })
            .collect();

        self.target_id_ptrs = self.input.target_ids.iter().map(|c| c.as_ptr()).collect();
        self.member_a_ptrs = self.input.member_a.iter().map(|c| c.as_ptr()).collect();
        self.member_b_ptrs = self.input.member_b.iter().map(|c| c.as_ptr()).collect();

        // 槽的视图(指针指着输入里的缓冲)
        self.read_slots = self
            .input
            .read_slots
            .iter()
            .map(|slot| match slot {
                SlotData::Num(values) => SimspaceSlot {
                    kind: SIMSPACE_SLOT_F64,
                    width: 1,
                    data: values.as_ptr() as *mut c_void,
                    len: values.len() as u64,
                },
                SlotData::Text { ptrs, .. } => SimspaceSlot {
                    kind: SIMSPACE_SLOT_TEXT,
                    width: 1,
                    data: ptrs.as_ptr() as *mut c_void,
                    len: ptrs.len() as u64,
                },
            })
            .collect();
        self.write_slots = self
            .input
            .write_slots
            .iter()
            .map(|slot| match slot {
                SlotData::Num(values) => SimspaceSlot {
                    kind: SIMSPACE_SLOT_F64,
                    width: 1,
                    data: values.as_ptr() as *mut c_void,
                    len: values.len() as u64,
                },
                SlotData::Text { ptrs, .. } => SimspaceSlot {
                    kind: SIMSPACE_SLOT_F64,
                    width: 1,
                    data: ptrs.as_ptr() as *mut c_void,
                    len: 0,
                },
            })
            .collect();
        self.read_slot_ptrs = self.read_slots.iter_mut().map(|s| s as *mut _).collect();
        self.write_slot_ptrs = self.write_slots.iter_mut().map(|s| s as *mut _).collect();

        // 解析器:读槽 / 写槽的缓冲(**唯一真源**;槽指针指着它)
        self.resolver.reads = self.input.reads.clone();
        self.resolver.writes = self.input.writes.clone();
        self.resolver.member_a = self.input.member_a.as_ptr();
        self.resolver.member_b = self.input.member_b.as_ptr();
        self.resolver.target_count = self.input.target_ids.len();
        self.resolver.target_kind = self.input.target_kinds.clone();
        for slot in &self.input.read_slots {
            match slot {
                SlotData::Num(values) => {
                    self.resolver.read_kind.push(SIMSPACE_SLOT_F64);
                    self.resolver.read_num.push(values.as_ptr() as *mut f64);
                    self.resolver.read_num_len.push(values.len());
                    self.resolver.read_text.push(std::ptr::null());
                    self.resolver.read_text_len.push(0);
                }
                SlotData::Text { ptrs, .. } => {
                    self.resolver.read_kind.push(SIMSPACE_SLOT_TEXT);
                    self.resolver.read_num.push(std::ptr::null_mut());
                    self.resolver.read_num_len.push(0);
                    self.resolver.read_text.push(ptrs.as_ptr());
                    self.resolver.read_text_len.push(ptrs.len());
                }
            }
        }
        for slot in &self.input.write_slots {
            match slot {
                SlotData::Num(values) => {
                    self.resolver.write_num.push(values.as_ptr() as *mut f64);
                    self.resolver.write_num_len.push(values.len());
                    self.resolver.write_text.push(std::ptr::null());
                    self.resolver.write_text_len.push(0);
                }
                SlotData::Text { ptrs, .. } => {
                    self.resolver.write_num.push(std::ptr::null_mut());
                    self.resolver.write_num_len.push(0);
                    self.resolver.write_text.push(ptrs.as_ptr());
                    self.resolver.write_text_len.push(ptrs.len());
                }
            }
        }

        self.params_c = self
            .input
            .params
            .as_ref()
            .map(|text| CString::new(text.as_str()).unwrap_or_default());
    }

    /// 按当前状态刷新读槽与写槽(**就地改写;零分配**)。
    pub fn refresh(&mut self, state: &StateStore) {
        for index in 0..self.read_plans.len() {
            let plan = &self.read_plans[index];
            // ★ P2:冻结属性槽在 `new()` 的首次 gather 已填好(装载期参数覆盖之后),
            //   运行期值不变 ⇒ 每步重搬是白搬 ⇒ 跳过。**只改搬运,不改声明/读集。**
            if plan.static_slot {
                continue;
            }
            gather(state, plan, &mut self.input.read_slots[index]);
        }
        for index in 0..self.write_plans.len() {
            let plan = &self.write_plans[index];
            gather(state, plan, &mut self.input.write_slots[index]);
        }
    }

    /// 设置这一次调用的时间信息。
    pub fn set_time(&mut self, time: f64, step: f64, macro_step: f64) {
        self.input.time = time;
        self.input.step = step;
        self.input.macro_step = macro_step;
    }

    /// 写槽的数值(扩展写完之后;文本写槽 ⇒ 空)。
    pub fn write_values(&self, index: usize) -> &[f64] {
        match &self.input.write_slots[index] {
            SlotData::Num(values) => values.as_slice(),
            SlotData::Text { .. } => &[],
        }
    }

    /// 读槽的数值(供内核自检用)。
    pub fn read_values(&self, index: usize) -> &[f64] {
        match &self.input.read_slots[index] {
            SlotData::Num(values) => values.as_slice(),
            SlotData::Text { .. } => &[],
        }
    }

    /// 目标个数。
    pub fn target_count(&self) -> usize {
        self.input.target_ids.len()
    }
}

/// 按计划取数(就地改写槽缓冲)。
fn gather(state: &StateStore, plan: &SlotPlan, slot: &mut SlotData) {
    match slot {
        SlotData::Num(values) => {
            let source = state.nums(plan.qid);
            for (index, &slot_index) in plan.indices.iter().enumerate() {
                values[index] = if slot_index == NONE {
                    0.0
                } else {
                    source[slot_index as usize]
                };
            }
        }
        SlotData::Text { values, ptrs } => {
            let source = state.texts(plan.qid);
            // ★ **保持位置**(ADR-0044 §子类 B):每个位置都写自己的那一个。
            //   缺席的位置(ptr = NULL)**留在原位**,不压缩 ⇒ 下标不错位。
            for (index, &slot_index) in plan.indices.iter().enumerate() {
                if slot_index == NONE {
                    // 缺席 ⇒ 指针留 NULL(⇒ 读它得到"不匹配",不是空串当真值)
                    values[index] = crate::text::empty_text();
                    ptrs[index] = std::ptr::null();
                } else {
                    let item = &source[slot_index as usize];
                    values[index] = item.clone();
                    ptrs[index] = text_ptr(item);
                }
            }
        }
    }
}

/// 调用一次扩展(内核侧)。返回 `(状态码, 结果 JSON, 写掩码)`。
pub fn invoke(registration: &Registration, call: &mut PreparedCall) -> CallResult {
    call.resolver.write_mask = 0;
    call.resolver.read_mask = 0;
    call.resolver.resolve_mask = 0;
    let mut outcome = SimspaceOutcome::default();
    let resolver_ptr: *mut Resolver = &mut call.resolver;
    let ctx = SimspaceCallCtx {
        abi_version: SIMSPACE_ABI_VERSION,
        kind: call.input.kind as u32,
        time: call.input.time,
        step: call.input.step,
        macro_step: call.input.macro_step,
        target_count: call.input.target_ids.len() as u64,
        target_ids: call.target_id_ptrs.as_ptr(),
        member_a: call.member_a_ptrs.as_ptr(),
        member_b: call.member_b_ptrs.as_ptr(),
        reads: call.read_refs.as_ptr(),
        read_count: call.read_refs.len() as u64,
        writes: call.write_refs.as_ptr(),
        write_count: call.write_refs.len() as u64,
        read_slots: call.read_slot_ptrs.as_mut_ptr(),
        write_slots: call.write_slot_ptrs.as_mut_ptr(),
        params_json: call
            .params_c
            .as_ref()
            .map(|c| c.as_ptr())
            .unwrap_or(std::ptr::null()),
        resolver: resolver_ptr as *mut c_void,
    };
    let status = unsafe { (registration.func)(&ctx as *const SimspaceCallCtx, &mut outcome) };

    // ★ **调用台账**:这里是**全部**扩展调用的唯一咽喉 ⇒ 记一笔就够。
    //   (声明台账在 `provenance.extensions`;**实际调用**只有这里数得出来。)
    ledger::record(
        &registration.id,
        &registration.version,
        registration.kind,
        status == SIMSPACE_OK,
    );

    let message = unsafe {
        if outcome.message.is_null() {
            None
        } else {
            Some(CStr::from_ptr(outcome.message).to_string_lossy().into_owned())
        }
    };
    let result = unsafe {
        if outcome.result_json.is_null() {
            (None, None)
        } else {
            let text = CStr::from_ptr(outcome.result_json).to_string_lossy().into_owned();
            match json::parse(&text) {
                Ok(value) => (Some(value), None),
                // 返回值不是合法 JSON(比如扩展写了裸的 `NaN`)⇒ 记下**为什么**。
                Err(err) => (None, Some(err)),
            }
        }
    };
    let error = unsafe {
        if outcome.error_json.is_null() {
            None
        } else {
            let text = CStr::from_ptr(outcome.error_json).to_string_lossy().into_owned();
            json::parse(&text).ok()
        }
    };
    let write_mask = unsafe { (*resolver_ptr).write_mask } | outcome.write_mask;
    // ★ **读侧对账**(ADR-0061):读**只能**经 ctx API ⇒ 内核**必然**看得见。
    //   ⇒ 与写侧对称:声明读集 − 实际消费集 = 未消费集(运行期由 `runtime.rs` 对账)。
    let read_mask = unsafe { (*resolver_ptr).read_mask };
    // ★ 「解析位」:扩展**找过**这个读槽 ⇒ 算"声明了要用"(条件读不算空头支票)。
    let resolve_mask = unsafe { (*resolver_ptr).resolve_mask };

    CallResult {
        status,
        result: result.0,
        result_parse_error: result.1,
        write_mask,
        read_mask,
        resolve_mask,
        message,
        error,
    }
}

/// 写侧对账:声明写 X 必须真写 X(按写掩码核对)。
pub fn reconcile(
    declared: &[String],
    write_mask: u64,
    write_count: usize,
) -> Result<(), (String, Vec<String>)> {
    let mut missing: Vec<String> = Vec::new();
    for index in 0..write_count {
        if write_mask & (1u64 << index) == 0 {
            missing.push(declared[index].clone());
        }
    }
    if missing.is_empty() {
        Ok(())
    } else {
        Err((format!("WRITE_NOT_PERFORMED"), missing))
    }
}

/// 归属键的成员(用于能力通道的成员表)。
pub fn owner_members(space_members: &[String], owner: &OwnerKey) -> Vec<String> {
    match owner.mode {
        Mode::Member => vec![space_members[owner.index as usize].clone()],
        Mode::Pair => vec![
            space_members[owner.index as usize].clone(),
            space_members[owner.index as usize].clone(),
        ],
    }
}
