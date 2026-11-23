//! **外部扩展的装载面**:把 `.so` 里的注册项收进注册表(ADR-0043)。
//!
//! ★ **这个模块把"扩展的发现与装载"从"归调用方"收进内核** ——
//! 调用方不必再**各抄一遍**装配顺序(以前只有 `fea/ext/host` 一份)。
//!
//! ## 加载面(沿用 `fea/ext/host` 已验证的做法)
//!
//! ```text
//! dlopen(<dir>/*.so) → dlsym("simspace_ext_registrations") → 注册项数组(以 id == NULL 结尾)
//! ```
//!
//! ## 边界(ADR-0043 §决策)
//!
//! * **默认行为逐字不变** —— 不传注册表时,信封与改前**逐字节相同**。
//! * **纯增** —— 注册表是**追加**的:内核自带的注册项**一个不少**。
//! * **零第三方依赖**(ADR-0040)⇒ `dlopen`/`dlsym` 直接用 libc(不引 crate)。
//!
//! ## 扩展 ABI 的注册面
//!
//! 与 [`../include/simspace_ext.h`](../include/simspace_ext.h) 末尾的
//! `simspace_ext_registration` **逐字对应**。

use std::ffi::{c_char, c_int, c_void, CStr, CString};
use std::path::{Path, PathBuf};

use crate::ext::{Registration, Registry};

/// 外部扩展自己导出的符号:一个指向 `simspace_ext_registration` 数组的指针。
type GetRegistrations = unsafe extern "C" fn() -> *const RegistrationEntry;

/// 外部扩展的注册项(与 `simspace_ext.h` 的 `simspace_ext_registration` 逐字对应)。
#[repr(C)]
#[derive(Clone, Copy)]
pub struct RegistrationEntry {
    pub id: *const c_char,
    pub version: *const c_char,
    pub kind: i32,
    pub func: crate::ext::SimspaceExtFn,
}

extern "C" {
    /// dlopen/dlsym —— 用 libc 的,不引第三方 crate(内核纪律:零第三方依赖)。
    fn dlopen(filename: *const c_char, flag: c_int) -> *mut c_void;
    fn dlsym(handle: *mut c_void, symbol: *const c_char) -> *mut c_void;
    fn dlerror() -> *const c_char;
    fn dlclose(handle: *mut c_void) -> c_int;
}

const RTLD_NOW: c_int = 2;
const RTLD_LOCAL: c_int = 0;

/// 外部扩展导出的注册数组的符号名(约定)。
pub const REGISTRATIONS_SYMBOL: &str = "simspace_ext_registrations";

/// 装一个外部扩展(`.so`)⇒ 把它声明的注册项加进注册表。
///
/// 返回**它注册了多少个**。
pub fn load_external_extension(
    registry: &mut Registry,
    so_path: &Path,
) -> Result<usize, String> {
    let path = CString::new(so_path.to_string_lossy().as_bytes())
        .map_err(|_| format!("路径里有 NUL:{}", so_path.display()))?;
    let handle = unsafe { dlopen(path.as_ptr(), RTLD_NOW | RTLD_LOCAL) };
    if handle.is_null() {
        let msg = unsafe {
            let error = dlerror();
            if error.is_null() {
                String::new()
            } else {
                CStr::from_ptr(error).to_string_lossy().into_owned()
            }
        };
        return Err(format!("装不了 {}:{}", so_path.display(), msg));
    }
    let symbol = CString::new(REGISTRATIONS_SYMBOL).unwrap();
    let raw = unsafe { dlsym(handle, symbol.as_ptr()) };
    if raw.is_null() {
        unsafe { dlclose(handle) };
        return Err(format!(
            "{} 里没有 {} 符号",
            so_path.display(),
            REGISTRATIONS_SYMBOL
        ));
    }
    let get: GetRegistrations = unsafe { std::mem::transmute(raw) };
    let list = unsafe { get() };
    if list.is_null() {
        unsafe { dlclose(handle) };
        return Err(format!("{} 的注册表是空的", so_path.display()));
    }
    let mut count = 0usize;
    // 扩展自己给数组长度(约定:以 id == NULL 结尾)
    unsafe {
        let mut index = 0usize;
        loop {
            let item = *list.add(index);
            if item.id.is_null() {
                break;
            }
            registry.register(Registration {
                id: CStr::from_ptr(item.id).to_string_lossy().into_owned(),
                version: CStr::from_ptr(item.version).to_string_lossy().into_owned(),
                kind: item.kind,
                func: item.func,
                // ★ 外部 `.so` 扩展**今天没有描述面**(C ABI 的注册结构里没有这一项
                //   ⇒ 加它就是**改 C ABI** ⇒ 不做)⇒ 描述面留空。
                //   ⇒ 依据:`docs/design/agent-library-query-surface.md` §2.3。
                summary: String::new(),
            });
            count += 1;
            index += 1;
        }
    }
    Ok(count)
}

/// 一个目录里的 `.so` 扩展(按**文件名排序** ⇒ 装载顺序可复核)。
pub fn external_extensions(dir: &Path) -> Vec<PathBuf> {
    let mut files: Vec<PathBuf> = Vec::new();
    if let Ok(entries) = std::fs::read_dir(dir) {
        for entry in entries.flatten() {
            let path = entry.path();
            if path.extension().and_then(|value| value.to_str()) == Some("so") {
                files.push(path);
            }
        }
    }
    files.sort();
    files
}

/// 内核自带的注册表 **+** 外部扩展 ⇒ 合并成一份。
///
/// ★ **纯增**:内核自带的注册项**一个不少**;外部扩展**追加**。
/// 返回`(注册表, 装了哪些)`。
pub fn build_registry_with_externals(dir: &Path) -> Result<(Registry, Vec<String>), String> {
    let mut registry = crate::fixtures::make_registry();
    let mut loaded: Vec<String> = Vec::new();
    for so in external_extensions(dir) {
        let count = load_external_extension(&mut registry, &so)?;
        loaded.push(format!("{} ({} 个注册项)", so.display(), count));
    }
    Ok((registry, loaded))
}
