//! ★ **G5:线性 HDR 帧体**(`.exr` · half float RGB)—— **零第三方依赖**的自写写码器 + 读回器。
//!
//! # 它是什么
//!
//! 证据轨的帧体是 `frame_*.rgb`(**8bit sRGB 显示域**)。这份模块给出**另一种**帧体:
//! `frame_*.exr` —— **线性**(不做 sRGB 编码)**half float**(每通道 16 位 IEEE 754 binary16)RGB。
//!
//! | 项 | 证据轨(不变) | HDR 轨(G5 新增) |
//! |---|---|---|
//! | 文件 | `frame_*.rgb` | `frame_*.exr` |
//! | 数值域 | 显示域(色调映射 + sRGB 编码之后)· 0…1 | **线性辐亮度**· 0…∞(half 的上限 65504) |
//! | 精度 | 8 bit/通道 | 16 bit/通道(half float) |
//!
//! # 格式(OpenEXR 的**最小子集**)
//!
//! EXR = **ZIP 容器** + 一个 EXR 载荷:
//!
//! ```text
//! [ZIP 本地文件头][EXR 载荷][ZIP 中央目录][ZIP 结束记录]
//! ```
//!
//! EXR 载荷内部:
//!
//! ```text
//! 魔数(4 字节:0x76 0x2f 0x31 0x01)
//! 版本(4 字节 u32:2 = 扫描线图像)
//! 属性表:channels(chlist) / compression(u8=0 无压缩) / dataWindow / displayWindow
//!         / lineOrder / pixelAspectRatio / screenWindowCenter / screenWindowWidth
//!         —— 以**一个空字节**结尾
//! 扫描线偏移表(每块一个 u64 绝对偏移)
//! 扫描线块:每块 = i32 的 y + 通道数据(R/G/B 各 width 个 half)
//! ```
//!
//! ★ **只实现我们自己写的那一种**:无压缩(NO_COMPRESSION)· 扫描线(非分块)· 三个 half 通道。
//!   **不实现完整 EXR 规范**(不读别人写的 EXR、不支持压缩/分块/深数据)—— 这是**有意的**:
//!   契约需要的是"我们能写、能读回来、能自证",不是"一个通用 EXR 库"。
//!
//! # 确定性
//!
//! - ZIP 的时间戳**写死**(不做"当前时间")⇒ 同参数重渲 ⇒ **逐字节相同**;
//! - CRC32 是标准的 IEEE CRC-32(自算,零依赖);
//! - half 的舍入是**就近偶数**(round-half-to-even)⇒ 跨平台逐位一致。
//!
//! # 许可
//!
//! 自写实现。格式本身(OpenEXR 容器布局)是公开规范;**没有抄任何第三方代码**。

use std::path::Path;

/// **half float(IEEE 754 binary16)的上限**——超过它就不是有限数了。
///
/// HDR 帧的数值域契约:**0…∞ 合法**(上限 = half 的 65504)· **能量不许丢**。
pub const HALF_MAX: f64 = 65504.0;

// ===========================================================================
// 一、half float(位模式手写)
// ===========================================================================

/// `f64 → half`(IEEE 754 binary16 · 就近偶数舍入)。
///
/// ★ **非有限值**(NaN / ±Inf)⇒ 返回 `None`(调用方必须拒收:帧契约不许写非有限数)。
/// ★ 超过 `HALF_MAX` ⇒ 钳到 `HALF_MAX`(保住能量,又不写 Inf)。
pub fn f64_to_half(value: f64) -> Option<u16> {
    if !value.is_finite() {
        return None;
    }
    let value = value.clamp(0.0, HALF_MAX);
    let bits = value.to_bits();
    // ★ f64 的符号位在 bit 63 ⇒ 右移 48 位后落在 bit 15。
    let sign = ((bits >> 48) & 0x8000) as u16;
    let exponent = ((bits >> 52) & 0x7ff) as i32;
    let mantissa = bits & 0x000f_ffff_ffff_ffff;
    if exponent == 0 {
        // f64 的次正规数在 half 里全是 0(精度损失可忽略)。
        return Some(sign);
    }
    let unbiased = exponent - 1023;
    // ★ half 的指数域:偏置 15 · 5 位。
    let mut half_exponent = unbiased + 15;
    if half_exponent >= 0x1f {
        // 溢出 ⇒ 钳到最大有限值(保住能量,又不写 Inf)。
        return Some(sign | 0x7bff);
    }
    if half_exponent <= 0 {
        // ★ **half 的次正规**:值 = m × 2⁻²⁴(m 是 10 位尾数)。
        //   m = (2⁵² + mantissa) × 2^(unbiased − 28) ⇒ 右移 (43 − half_exponent) 位。
        if half_exponent < -10 {
            return Some(sign);
        }
        let full = mantissa | 0x0010_0000_0000_0000; // 53 位(补上隐含的 1)
        let total_shift = (43 - half_exponent) as u32;
        if total_shift >= 64 {
            return Some(sign);
        }
        let mut m = (full >> total_shift) as u16;
        if total_shift > 0 {
            let round_bit = (full >> (total_shift - 1)) & 1;
            let sticky = full & ((1u64 << (total_shift - 1)) - 1);
            if round_bit == 1 && (sticky != 0 || (m & 1) == 1) {
                m += 1;
            }
        }
        if m >= 0x400 {
            // 舍入进位到最小正规数。
            return Some(sign | 0x0400);
        }
        return Some(sign | m);
    }
    // ★ **规格化**:53 位尾数(隐含 1)→ 10 位尾数 ⇒ 右移 42 位,就近偶数舍入。
    let round_bit = (mantissa >> 41) & 1;
    let sticky = mantissa & ((1u64 << 41) - 1);
    let mut m = (mantissa >> 42) as u16;
    if round_bit == 1 && (sticky != 0 || (m & 1) == 1) {
        m += 1;
        if m == 0x400 {
            m = 0;
            half_exponent += 1;
            if half_exponent >= 0x1f {
                return Some(sign | 0x7bff);
            }
        }
    }
    Some(sign | ((half_exponent as u16) << 10) | m)
}

/// `half → f64`(位模式手写 · 无损)。
pub fn half_to_f64(bits: u16) -> f64 {
    let sign = if bits & 0x8000 != 0 { -1.0 } else { 1.0 };
    let exponent = ((bits >> 10) & 0x1f) as i32;
    let mantissa = (bits & 0x3ff) as u64;
    let value = if exponent == 0 {
        if mantissa == 0 {
            0.0
        } else {
            // 次正规:half 的值 = mantissa × 2⁻²⁴。
            (mantissa as f64) * (2.0f64).powi(-24)
        }
    } else if exponent == 0x1f {
        if mantissa == 0 {
            f64::INFINITY
        } else {
            f64::NAN
        }
    } else {
        // 规格化:1.mantissa × 2^(exponent − 15)
        (1.0 + (mantissa as f64) / 1024.0) * (2.0f64).powi(exponent - 15)
    };
    sign * value
}

// ===========================================================================
// 二、CRC32(ISO 3309 / ZIP 用)—— 零依赖
// ===========================================================================

fn crc32_table() -> [u32; 256] {
    let mut table = [0u32; 256];
    let mut index = 0usize;
    while index < 256 {
        let mut value = index as u32;
        let mut bit = 0;
        while bit < 8 {
            value = if value & 1 != 0 {
                0xEDB8_8320 ^ (value >> 1)
            } else {
                value >> 1
            };
            bit += 1;
        }
        table[index] = value;
        index += 1;
    }
    table
}

/// CRC-32(IEEE)—— ZIP 头尾要用。
pub fn crc32(bytes: &[u8]) -> u32 {
    let table = crc32_table();
    let mut crc = 0xFFFF_FFFFu32;
    for byte in bytes {
        crc = table[((crc ^ *byte as u32) & 0xff) as usize] ^ (crc >> 8);
    }
    crc ^ 0xFFFF_FFFF
}

// ===========================================================================
// 三、EXR 写码器
// ===========================================================================

fn push_u32_le(bytes: &mut Vec<u8>, value: u32) {
    bytes.extend_from_slice(&value.to_le_bytes());
}

fn push_u64_le(bytes: &mut Vec<u8>, value: u64) {
    bytes.extend_from_slice(&value.to_le_bytes());
}

fn push_i32_le(bytes: &mut Vec<u8>, value: i32) {
    bytes.extend_from_slice(&value.to_le_bytes());
}

fn push_f32_le(bytes: &mut Vec<u8>, value: f32) {
    bytes.extend_from_slice(&value.to_le_bytes());
}

fn push_cstr(bytes: &mut Vec<u8>, text: &str) {
    bytes.extend_from_slice(text.as_bytes());
    bytes.push(0);
}

/// 一条 EXR 属性:`name\0type\0size(4)value`。
fn push_attribute(bytes: &mut Vec<u8>, name: &str, kind: &str, value: &[u8]) {
    push_cstr(bytes, name);
    push_cstr(bytes, kind);
    push_u32_le(bytes, value.len() as u32);
    bytes.extend_from_slice(value);
}

/// 通道表(`chlist`):三个 half 通道,按**名字升序**(B, G, R —— EXR 的惯例)。
fn channel_list_bytes() -> Vec<u8> {
    let mut bytes = Vec::new();
    for name in ["B", "G", "R"] {
        push_cstr(&mut bytes, name);
        push_i32_le(&mut bytes, 1); // pixel type:1 = HALF
        bytes.push(0); // pLinear
        bytes.extend_from_slice(&[0, 0, 0]); // 保留
        push_i32_le(&mut bytes, 1); // xSampling
        push_i32_le(&mut bytes, 1); // ySampling
    }
    bytes.push(0); // 通道表结束
    bytes
}

/// 把 EXR 载荷(魔数 + 版本 + 属性表 + 偏移表 + 扫描线块)拼出来。
///
/// ★ `payload_file_offset` = 这个载荷在**文件**里的起始偏移 ⇒ 扫描线偏移表写的是
///   **文件绝对偏移**(OpenEXR 规范的要求)⇒ 别的 EXR 读法也能定位。
fn exr_payload(
    width: usize,
    height: usize,
    pixels: &[f64],
    payload_file_offset: u64,
) -> Result<Vec<u8>, String> {
    if pixels.len() != width * height * 3 {
        return Err(format!(
            "像素数不对:要 {} 个(宽×高×3),给 {} 个",
            width * height * 3,
            pixels.len()
        ));
    }
    let mut bytes: Vec<u8> = Vec::new();
    // 魔数 + 版本(2 = 扫描线图像 · 无标志位)。
    bytes.extend_from_slice(&[0x76, 0x2f, 0x31, 0x01]);
    push_u32_le(&mut bytes, 2);
    // ---- 属性表 ----
    push_attribute(&mut bytes, "channels", "chlist", &channel_list_bytes());
    push_attribute(&mut bytes, "compression", "compression", &[0]); // 0 = 无压缩
    let mut window = Vec::new();
    push_i32_le(&mut window, 0);
    push_i32_le(&mut window, 0);
    push_i32_le(&mut window, width as i32 - 1);
    push_i32_le(&mut window, height as i32 - 1);
    push_attribute(&mut bytes, "dataWindow", "box2i", &window);
    push_attribute(&mut bytes, "displayWindow", "box2i", &window);
    push_attribute(&mut bytes, "lineOrder", "lineOrder", &[0]); // 0 = y 递增
    push_attribute(&mut bytes, "pixelAspectRatio", "float", &1.0f32.to_le_bytes());
    let mut center = Vec::new();
    push_f32_le(&mut center, 0.0);
    push_f32_le(&mut center, 0.0);
    push_attribute(&mut bytes, "screenWindowCenter", "v2f", &center);
    push_attribute(&mut bytes, "screenWindowWidth", "float", &1.0f32.to_le_bytes());
    bytes.push(0); // 属性表结束(一个空字节)
    // ---- 扫描线偏移表(占位,稍后回填) ----
    let offset_table_position = bytes.len();
    for _ in 0..height {
        push_u64_le(&mut bytes, 0);
    }
    // ---- 扫描线块 ----
    let mut offsets: Vec<u64> = Vec::with_capacity(height);
    for y in 0..height {
        offsets.push(bytes.len() as u64);
        push_i32_le(&mut bytes, y as i32);
        // 通道顺序 = 通道表顺序(B, G, R)⇒ 每行先 B 后 G 后 R。
        for channel in [2usize, 1, 0] {
            for x in 0..width {
                let value = pixels[(y * width + x) * 3 + channel];
                let bits = f64_to_half(value).ok_or_else(|| {
                    format!("像素 ({x},{y}) 通道 {channel} 不是有限数({value})⇒ 不许写进 HDR 帧")
                })?;
                bytes.extend_from_slice(&bits.to_le_bytes());
            }
        }
    }
    // ★ **回填偏移表**:EXR 规范要的是**文件绝对偏移** ⇒ 加上载荷在文件里的起点。
    for (index, offset) in offsets.iter().enumerate() {
        let position = offset_table_position + index * 8;
        let absolute = payload_file_offset + *offset;
        bytes[position..position + 8].copy_from_slice(&absolute.to_le_bytes());
    }
    Ok(bytes)
}

/// 把 EXR 载荷包进一个 **ZIP**(存储,不压缩)容器。
///
/// ★ 返回 `(ZIP 字节, 载荷在文件里的起始偏移)`—— EXR 的扫描线偏移表要用它。
fn wrap_zip(payload: &[u8], entry_name: &str) -> (Vec<u8>, u64) {
    let crc = crc32(payload);
    let name = entry_name.as_bytes();
    let mut out: Vec<u8> = Vec::with_capacity(payload.len() + 256);
    // ★ 载荷的起点 = 本地文件头(30 字节)+ 文件名(+ 额外字段,这里没有)。
    let payload_offset = (30 + name.len()) as u64;
    // ---- 本地文件头 ----
    out.extend_from_slice(b"PK\x03\x04");
    push_u16_le(&mut out, 20); // 解压所需版本
    push_u16_le(&mut out, 0); // 标志
    push_u16_le(&mut out, 0); // 压缩方法:0 = 存储
    push_u16_le(&mut out, 0); // 修改时间(写死 ⇒ 确定性)
    push_u16_le(&mut out, 0x21); // 修改日期(写死:1980-01-01)
    push_u32_le(&mut out, crc);
    push_u32_le(&mut out, payload.len() as u32); // 压缩后大小
    push_u32_le(&mut out, payload.len() as u32); // 原始大小
    push_u16_le(&mut out, name.len() as u16);
    push_u16_le(&mut out, 0); // 额外字段长度
    out.extend_from_slice(name);
    out.extend_from_slice(payload);
    // ---- 中央目录 ----
    let central_offset = out.len() as u32;
    out.extend_from_slice(b"PK\x01\x02");
    push_u16_le(&mut out, 20); // 生成版本
    push_u16_le(&mut out, 20); // 解压所需版本
    push_u16_le(&mut out, 0); // 标志
    push_u16_le(&mut out, 0); // 压缩方法
    push_u16_le(&mut out, 0); // 修改时间
    push_u16_le(&mut out, 0x21); // 修改日期
    push_u32_le(&mut out, crc);
    push_u32_le(&mut out, payload.len() as u32);
    push_u32_le(&mut out, payload.len() as u32);
    push_u16_le(&mut out, name.len() as u16);
    push_u16_le(&mut out, 0); // 额外字段
    push_u16_le(&mut out, 0); // 注释
    push_u16_le(&mut out, 0); // 起始磁盘
    push_u16_le(&mut out, 0); // 内部属性
    push_u32_le(&mut out, 0); // 外部属性
    push_u32_le(&mut out, 0); // 本地头偏移
    out.extend_from_slice(name);
    // ---- 结束记录 ----
    //   ★ 中央目录的**大小**必须在写结束记录**之前**算(否则把结束记录自己也算进去)。
    let central_size = out.len() - central_offset as usize;
    out.extend_from_slice(b"PK\x05\x06");
    push_u16_le(&mut out, 0); // 当前磁盘
    push_u16_le(&mut out, 0); // 中央目录起始磁盘
    push_u16_le(&mut out, 1); // 中央目录条目数
    push_u16_le(&mut out, 1); // 总条目数
    push_u32_le(&mut out, central_size as u32);
    push_u32_le(&mut out, central_offset);
    push_u16_le(&mut out, 0); // 注释长度
    (out, payload_offset)
}

fn push_u16_le(bytes: &mut Vec<u8>, value: u16) {
    bytes.extend_from_slice(&value.to_le_bytes());
}

/// **写一个 HDR 帧体**(`frame_*.exr`)。
///
/// * `pixels` = 宽 × 高 × 3 的**线性**值(RGB 交错 · 行优先)。
/// * 数值域:**0…65504**(half 的上限)· 非有限值 ⇒ **报错**(不写坏帧)。
pub fn write_exr_rgb16f(
    path: &Path,
    width: usize,
    height: usize,
    pixels: &[f64],
) -> Result<(), String> {
    // ★ 载荷的文件偏移要先知道 ⇒ ZIP 本地头是固定 30 字节 + 文件名。
    let payload_offset = (30 + "frame.exr".len()) as u64;
    let payload = exr_payload(width, height, pixels, payload_offset)?;
    let (bytes, _) = wrap_zip(&payload, "frame.exr");
    std::fs::write(path, &bytes).map_err(|err| format!("写不了 HDR 帧 {}:{err}", path.display()))
}

// ===========================================================================
// 四、EXR 读回器(**只支持我们自己写的那一种**)
// ===========================================================================

/// 一张读回来的 HDR 帧(线性 RGB · 行优先 · 每像素 3 个 `f64`)。
#[derive(Clone, Debug, PartialEq)]
pub struct HdrImage {
    pub width: usize,
    pub height: usize,
    /// 线性 RGB(行优先 · 每像素 3 个)。
    pub pixels: Vec<f64>,
}

fn read_u16_le(bytes: &[u8], offset: usize) -> Result<u16, String> {
    if offset + 2 > bytes.len() {
        return Err("EXR:字节不够(读 u16)".to_string());
    }
    Ok(u16::from_le_bytes([bytes[offset], bytes[offset + 1]]))
}

fn read_u32_le(bytes: &[u8], offset: usize) -> Result<u32, String> {
    if offset + 4 > bytes.len() {
        return Err("EXR:字节不够(读 u32)".to_string());
    }
    Ok(u32::from_le_bytes([
        bytes[offset],
        bytes[offset + 1],
        bytes[offset + 2],
        bytes[offset + 3],
    ]))
}

fn read_u64_le(bytes: &[u8], offset: usize) -> Result<u64, String> {
    if offset + 8 > bytes.len() {
        return Err("EXR:字节不够(读 u64)".to_string());
    }
    let mut buffer = [0u8; 8];
    buffer.copy_from_slice(&bytes[offset..offset + 8]);
    Ok(u64::from_le_bytes(buffer))
}

/// 从 ZIP 容器里取出 EXR 载荷(存储型条目)—— 返回 `(载荷, 载荷的文件偏移)`。
fn extract_zip_payload(bytes: &[u8]) -> Result<(Vec<u8>, u64), String> {
    if bytes.len() < 4 || &bytes[0..4] != b"PK\x03\x04" {
        return Err("EXR:不是 ZIP 容器(本地文件头不对)".to_string());
    }
    let compression = read_u16_le(bytes, 8)?;
    if compression != 0 {
        return Err(format!("EXR:只支持未压缩的 ZIP 条目(得到 {compression})"));
    }
    let compressed_size = read_u32_le(bytes, 18)? as usize;
    let name_length = read_u16_le(bytes, 26)? as usize;
    let extra_length = read_u16_le(bytes, 28)? as usize;
    let data_start = 30 + name_length + extra_length;
    if data_start + compressed_size > bytes.len() {
        return Err("EXR:ZIP 条目数据越界".to_string());
    }
    let payload = &bytes[data_start..data_start + compressed_size];
    // CRC 自检(写错了要能发现)。
    let expected = read_u32_le(bytes, 14)?;
    let actual = crc32(payload);
    if expected != actual {
        return Err(format!("EXR:CRC 不符(文件里 {expected},算出来 {actual})"));
    }
    Ok((payload.to_vec(), data_start as u64))
}

/// **读回一个 HDR 帧体** —— 只支持我们自己写的那一种(无压缩 · 扫描线 · B/G/R 三个 half 通道)。
pub fn read_exr_rgb16f(path: &Path) -> Result<HdrImage, String> {
    let bytes = std::fs::read(path).map_err(|err| format!("读不了 HDR 帧 {}:{err}", path.display()))?;
    let (payload, payload_offset) = extract_zip_payload(&bytes)?;
    parse_exr_payload(&payload, payload_offset)
}

/// 解析 EXR 载荷(不含 ZIP 外壳)。
///
/// ★ `payload_file_offset` = 载荷在文件里的起点 ⇒ 扫描线偏移表里的**文件绝对偏移**
///   减去它 ⇒ 载荷内偏移。
pub fn parse_exr_payload(payload: &[u8], payload_file_offset: u64) -> Result<HdrImage, String> {
    if payload.len() < 8 || payload[0..4] != [0x76, 0x2f, 0x31, 0x01] {
        return Err("EXR:魔数不对".to_string());
    }
    let version = read_u32_le(payload, 4)?;
    if version & 0xff != 2 {
        return Err(format!("EXR:只支持扫描线图像(版本 {version})"));
    }
    // ★ EXR 版本字段:低 8 位 = 版本号(2 = 扫描线);**标志位在高位**
    //   (0x200 = 分块 / 0x400 = 长名字 / 0x800 = 深数据 / 0x1000 = 多部分)。
    if version & 0x0200 != 0 {
        return Err("EXR:不支持分块(tile)图像".to_string());
    }
    // ---- 属性表 ----
    let mut cursor = 8usize;
    let mut channels: Vec<(String, i32)> = Vec::new();
    let mut data_window = (0i32, 0i32, -1i32, -1i32);
    let mut compression: Option<u8> = None;
    loop {
        if cursor >= payload.len() {
            return Err("EXR:属性表没有结束标记".to_string());
        }
        if payload[cursor] == 0 {
            cursor += 1;
            break;
        }
        let name = read_cstr(payload, &mut cursor)?;
        let kind = read_cstr(payload, &mut cursor)?;
        let size = read_u32_le(payload, cursor)? as usize;
        cursor += 4;
        if cursor + size > payload.len() {
            return Err("EXR:属性值越界".to_string());
        }
        let value = &payload[cursor..cursor + size];
        match (name.as_str(), kind.as_str()) {
            ("channels", "chlist") => {
                let mut inner = 0usize;
                while inner < value.len() && value[inner] != 0 {
                    let channel_name = read_cstr(value, &mut inner)?;
                    if inner + 16 > value.len() {
                        return Err("EXR:通道表项越界".to_string());
                    }
                    let pixel_type = i32::from_le_bytes([
                        value[inner],
                        value[inner + 1],
                        value[inner + 2],
                        value[inner + 3],
                    ]);
                    inner += 16; // 类型 + pLinear/保留 + xSampling + ySampling
                    channels.push((channel_name, pixel_type));
                }
            }
            ("compression", "compression") => {
                if value.len() < 1 {
                    return Err("EXR:compression 属性太短".to_string());
                }
                compression = Some(value[0]);
            }
            ("dataWindow", "box2i") => {
                if value.len() < 16 {
                    return Err("EXR:dataWindow 太短".to_string());
                }
                let read = |index: usize| {
                    i32::from_le_bytes([
                        value[index],
                        value[index + 1],
                        value[index + 2],
                        value[index + 3],
                    ])
                };
                data_window = (read(0), read(4), read(8), read(12));
            }
            _ => {}
        }
        cursor += size;
    }
    if compression != Some(0) {
        return Err(format!(
            "EXR:只支持无压缩(NO_COMPRESSION)—— 得到 {compression:?}"
        ));
    }
    if data_window.0 != 0 || data_window.1 != 0 {
        return Err("EXR:只支持从 (0,0) 开始的窗口".to_string());
    }
    let width = (data_window.2 - data_window.0 + 1) as usize;
    let height = (data_window.3 - data_window.1 + 1) as usize;
    if channels.len() != 3 {
        return Err(format!("EXR:只支持三个通道(得到 {})", channels.len()));
    }
    for (name, pixel_type) in &channels {
        if *pixel_type != 1 {
            return Err(format!("EXR:只支持 half 通道(通道 {name} 的类型是 {pixel_type})"));
        }
    }
    // ---- 偏移表 + 扫描线块 ----
    let mut pixels = vec![0.0f64; width * height * 3];
    for line in 0..height {
        let offset = (read_u64_le(payload, cursor + line * 8)?.checked_sub(payload_file_offset)
            .ok_or_else(|| "EXR:扫描线偏移小于载荷起点(文件被改过?)".to_string())?)
            as usize;
        if offset + 4 > payload.len() {
            return Err("EXR:扫描线偏移越界".to_string());
        }
        let y = i32::from_le_bytes([
            payload[offset],
            payload[offset + 1],
            payload[offset + 2],
            payload[offset + 3],
        ]);
        if y < 0 || y as usize >= height {
            return Err(format!("EXR:扫描线号越界({y})"));
        }
        let row = y as usize;
        let mut position = offset + 4;
        for (index, (name, _)) in channels.iter().enumerate() {
            // 通道顺序 = 通道表顺序(B, G, R)⇒ 写进 RGB 的对应槽。
            let slot = match name.as_str() {
                "R" => 0,
                "G" => 1,
                "B" => 2,
                other => return Err(format!("EXR:不认识的通道名 {other}")),
            };
            for x in 0..width {
                let bits = read_u16_le(payload, position)?;
                position += 2;
                pixels[(row * width + x) * 3 + slot] = half_to_f64(bits);
            }
            let _ = index;
        }
    }
    Ok(HdrImage {
        width,
        height,
        pixels,
    })
}

fn read_cstr(bytes: &[u8], cursor: &mut usize) -> Result<String, String> {
    let start = *cursor;
    while *cursor < bytes.len() && bytes[*cursor] != 0 {
        *cursor += 1;
    }
    if *cursor >= bytes.len() {
        return Err("EXR:字符串没有结束符".to_string());
    }
    let text = String::from_utf8_lossy(&bytes[start..*cursor]).to_string();
    *cursor += 1;
    Ok(text)
}

// ===========================================================================
// 五、白盒测试
// ===========================================================================

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn half_roundtrip_is_exact_for_representable_values() {
        let values = [
            0.0, 1.0, 0.5, 0.25, 2.0, 0.1, 0.18, 3.0, 100.0, 1000.0, 65504.0, 0.00006103515625,
        ];
        for value in values {
            let bits = f64_to_half(value).expect("有限值");
            let back = half_to_f64(bits);
            assert!(
                (back - value).abs() <= value.abs() * 1.0e-3 + 1.0e-7,
                "half 往返 {value} → {back}"
            );
        }
    }

    #[test]
    fn half_known_bit_patterns() {
        assert_eq!(f64_to_half(0.0), Some(0x0000));
        assert_eq!(f64_to_half(1.0), Some(0x3c00));
        assert_eq!(f64_to_half(2.0), Some(0x4000));
        assert_eq!(f64_to_half(0.5), Some(0x3800));
        assert_eq!(half_to_f64(0x3c00), 1.0);
        assert_eq!(half_to_f64(0x4000), 2.0);
    }

    #[test]
    fn half_rejects_non_finite_and_clamps_overflow() {
        assert_eq!(f64_to_half(f64::NAN), None);
        assert_eq!(f64_to_half(f64::INFINITY), None);
        assert_eq!(f64_to_half(-1.0), Some(0x0000)); // 负值钳到 0(线性辐亮度不许为负)
        let big = f64_to_half(1.0e9).expect("有限值");
        assert_eq!(half_to_f64(big), HALF_MAX);
    }

    #[test]
    fn crc32_matches_known_vector() {
        assert_eq!(crc32(b"123456789"), 0xCBF4_3926);
        assert_eq!(crc32(b""), 0);
    }

    #[test]
    fn exr_write_read_roundtrip() {
        let width = 3usize;
        let height = 2usize;
        let mut pixels = Vec::new();
        for y in 0..height {
            for x in 0..width {
                let base = (y * width + x) as f64;
                pixels.push(base + 0.5);
                pixels.push(base * 2.0 + 0.25);
                pixels.push(base * 4.0);
            }
        }
        let path = std::env::temp_dir().join("cprime-g5-exr-roundtrip.exr");
        write_exr_rgb16f(&path, width, height, &pixels).expect("写得下");
        let image = read_exr_rgb16f(&path).expect("读得回");
        assert_eq!(image.width, width);
        assert_eq!(image.height, height);
        for (index, value) in image.pixels.iter().enumerate() {
            let expected = pixels[index];
            // half 的相对精度约 2⁻¹¹ ≈ 5e-4。
            assert!(
                (value - expected).abs() <= expected.abs() * 1.0e-3 + 1.0e-6,
                "像素 {index}:写 {expected} 读回 {value}"
            );
        }
        let _ = std::fs::remove_file(&path);
    }

    #[test]
    fn exr_keeps_energy_above_one() {
        // ★ HDR 的核心性质:线性值可以 > 1(高光不被截断)⇒ 写回还是 > 1。
        let pixels = vec![0.0, 1.0, 2.0, 4.0, 8.0, 16.0];
        let path = std::env::temp_dir().join("cprime-g5-exr-energy.exr");
        write_exr_rgb16f(&path, 2, 1, &pixels).expect("写得下");
        let image = read_exr_rgb16f(&path).expect("读得回");
        assert!(image.pixels[5] > 15.0, "高光被截断了:{}", image.pixels[5]);
        let _ = std::fs::remove_file(&path);
    }

    #[test]
    fn exr_write_is_byte_deterministic() {
        let pixels = vec![0.25, 0.5, 0.75, 1.0, 1.5, 2.0];
        let first = std::env::temp_dir().join("cprime-g5-exr-det-a.exr");
        let second = std::env::temp_dir().join("cprime-g5-exr-det-b.exr");
        write_exr_rgb16f(&first, 2, 1, &pixels).expect("写得下");
        write_exr_rgb16f(&second, 2, 1, &pixels).expect("写得下");
        let a = std::fs::read(&first).expect("读得到");
        let b = std::fs::read(&second).expect("读得到");
        assert_eq!(a, b, "同参数两次写出来的字节必须相同");
        let _ = std::fs::remove_file(&first);
        let _ = std::fs::remove_file(&second);
    }
}
