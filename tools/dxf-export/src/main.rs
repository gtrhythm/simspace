//! F_dxf · 板件 2D 切割轮廓投影器(simspace-dxf-projection/1.0)—— task-9 P3-dxf。
//!
//! ★ 这是 goal-orchestration P3 系的 F_dxf 承接实现(**共享 crate**,放在 `tools/`
//!   而不是单个 app 下):从**空间真源 geom_* 属性 + catalog 板件定义**只读投影
//!   2D 切割轮廓 DXF(R12 ASCII,LINE/ARC/POLYLINE 实体,mm 单位),
//!   **一个字节不写 Space/catalog/Run**(产物只落 `--out` 指定的本工具自己的输出目录)。
//!
//! ## 覆盖范围(12 板件)
//!
//! | app | 板件 | catalog 登记处 | 旧管线对账基准 |
//! |---|---|---|---|
//! | telehand | master-backplate · remote-backplate · arm-joint-plate · motor-plate · wrist-bracket · assist-plate | `catalog/parts-made.json` group=="dxf" | `apps/telehand/media/dxf/*.dxf` |
//! | coffee-switch-actuator | clamp-base · motor-plate · rail-support-rear · rail-support-mid · rear-hook · left-edge-clip | `catalog/parts-made.json` category=="cut_metal" 且 primary_route=="laser_cut" | `apps/coffee-switch-actuator/media/dxf/*.dxf` |
//!
//! ## 声明读集(纪律 2;像函数一样声明,不多读一个量)
//!
//! | 来源 | 读什么 | 用途 |
//! |---|---|---|
//! | catalog(`--catalog`) | 板件条目:`id/name/material/qty/file(或 files)/group/category/primary_route` | 板件注册表(哪些件要投影、材料/厚度/数量) |
//! | 参数真源(`--params`,telehand) | `hand.finger_order` | 掌板孔位逐指展开的指序 |
//! | 空间真源(`--space`,coffee) | `machine.keepout_front`(dim "m") | clamp-base「前侧零落点」对账(落点必须 Y ≥ keepout) |
//! | 旧管线产物(`--old-dir`) | `*.dxf` 逐字节 | 对账基准(实体计数/坐标范围/逐字节 diff) |
//!
//! ★ **不读** vars / functions / criteria / 物理向参数 —— 判定链结构上不经过本工具。
//! ★ **诚实边界(等 G-tele-3 族缺口)**:两个 app 的 6 板件**都没有自己的空间成员**,
//!   空间 `geom_*` 不覆盖这些板件(telehand 77 成员里无 plate 成员;cs-actuator 空间
//!   无 geom_* 属性)。板件**轮廓几何**的真源是旧管线生成器里带依据注记的布局设计取值,
//!   本 crate 把它们逐条声明成 `BLUEPRINT` 常量(值与注记逐条可溯源到
//!   `apps/*/tools/gen_cad.py` 的 DESIGN / PARTS 段),catalog 登记材料/厚度/数量。
//!   这是投影层的真源现状,不是缺陷的掩盖 —— 缺口本身登记在 honest_bounds 与 docs。
//!
//! ## 对账口径(机检 p3-check.sh 的判据)
//!
//! 1. **实体计数对账**:新旧 DXF 逐实体类型(LINE/ARC/CIRCLE/POLYLINE/TEXT)计数一致;
//! 2. **坐标范围对账**:新旧 DXF 实体坐标包围盒逐轴差 ≤ 1e-6 mm;
//! 3. **逐字节 diff**:新旧 DXF SHA-256 相同 ⇒ 轮廓一致(最强);不同 ⇒ 差异报告逐件可解释;
//! 4. **只读**:跑前跑后 space/catalog SHA-256 不变;
//! 5. **幂等**:两遍投影逐字节一致;
//! 6. **selfcheck 全绿**:`docs/design/selfcheck.py`。
//!
//! ## 出处(纪律 3;口径 = kernel-rs/src/canonical.rs)
//!
//! 报告 `provenance` 段:投影器 id + 版本 · 读集 · 各输入文件的字节 SHA-256 ·
//! `report_canonical_sha256 = simspace_kernel::canonical::canonical_hash(报告体)`。
//!
//! ## 用法
//!
//! ```text
//! dxf-export --app telehand \
//!     --catalog apps/telehand/catalog/parts-made.json \
//!     --params apps/telehand/catalog/params.json \
//!     --space apps/telehand/space/telehand.json \
//!     --old-dir apps/telehand/media/dxf --out artifacts/telehand/dxf
//! dxf-export --app coffee-switch-actuator \
//!     --catalog apps/coffee-switch-actuator/catalog/parts-made.json \
//!     --space apps/coffee-switch-actuator/space/cs-actuator.json \
//!     --old-dir apps/coffee-switch-actuator/media/dxf \
//!     --out artifacts/coffee-switch-actuator/dxf
//! dxf-export ... --check-only   # 只算不写
//! ```

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use simspace_kernel::canonical::canonical_hash;
use simspace_kernel::json::{self, Json};

const SCHEMA: &str = "simspace-dxf-projection/1.0";
const PROJECTOR_ID: &str = "tools.dxf_export";
const PROJECTOR_VERSION: &str = "1.0";

/// 声明读集(纪律 2)—— 报告与 `--list-read-set` 都从这里出。
const READ_SET: &[&str] = &[
    "catalog:items[].id",
    "catalog:items[].name",
    "catalog:items[].material",
    "catalog:items[].qty",
    "catalog:items[].file", // telehand:单文件字段
    "catalog:items[].files", // coffee:文件数组字段
    "catalog:items[].group", // telehand 板件筛选用(group=="dxf")
    "catalog:items[].category", // coffee 板件筛选用(category=="cut_metal")
    "catalog:items[].primary_route", // coffee 板件筛选用(=="laser_cut")
    "params:hand.finger_order", // telehand:掌板孔位逐指展开的指序
    "space:members[id=machine].attrs.machine.keepout_front(value+dim)", // coffee:前侧零落点对账
    "old-dir:*.dxf(binary-free ASCII,对账基准,只读)",
    "blueprint: declared design-layout constants(见 BLUEPRINT 注记;与 gen_cad.py DESIGN/PARTS 逐条对齐)",
];

// ---------------------------------------------------------------------------
// 小工具
// ---------------------------------------------------------------------------

fn sha256_hex(bytes: &[u8]) -> String {
    // 独立实现(SHA-256,FIPS 180-4)—— 零第三方依赖下最省的做法;
    // 只对**输入/产物文件字节**做完整性指纹;产物出处哈希一律 canonical_hash(报告体)。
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
                .wrapping_add(FIPS_K[i])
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

/// FIPS 180-4 的 64 个轮常数(完整、顺序正确)。
const FIPS_K: [u32; 64] = [
0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5,
0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc,
0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3,
0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5,
0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

fn num(item: &Json, key: &str) -> Option<f64> {
    item.get(key).and_then(|v| v.as_f64())
}

fn str_of<'a>(item: &'a Json, key: &str) -> Option<&'a str> {
    item.get(key).and_then(|v| v.as_str())
}

// ---------------------------------------------------------------------------
// DXF R12 ASCII writer(与旧管线 gen_cad.py 的 Dxf 类逐 tag 同构)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, PartialEq)]
enum Seg {
    L(f64, f64, f64, f64),
    A(f64, f64, f64, f64, f64), // cx, cy, r, a0, a1(deg)
}

struct Dxf {
    entities: Vec<(String, String)>,
}

impl Dxf {
    fn new() -> Self {
        Dxf { entities: Vec::new() }
    }

    fn push(&mut self, tag: &str, val: String) {
        self.entities.push((tag.to_string(), val));
    }

    fn line(&mut self, layer: &str, x1: f64, y1: f64, x2: f64, y2: f64) {
        self.push("0", "LINE".into());
        self.push("8", layer.into());
        self.push("10", format!("{x1:.4}"));
        self.push("20", format!("{y1:.4}"));
        self.push("30", "0.0".into());
        self.push("11", format!("{x2:.4}"));
        self.push("21", format!("{y2:.4}"));
        self.push("31", "0.0".into());
    }

    fn circle(&mut self, layer: &str, cx: f64, cy: f64, r: f64) {
        self.push("0", "CIRCLE".into());
        self.push("8", layer.into());
        self.push("10", format!("{cx:.4}"));
        self.push("20", format!("{cy:.4}"));
        self.push("30", "0.0".into());
        self.push("40", format!("{r:.4}"));
    }

    fn arc(&mut self, layer: &str, cx: f64, cy: f64, r: f64, a0: f64, a1: f64) {
        self.push("0", "ARC".into());
        self.push("8", layer.into());
        self.push("10", format!("{cx:.4}"));
        self.push("20", format!("{cy:.4}"));
        self.push("30", "0.0".into());
        self.push("40", format!("{r:.4}"));
        self.push("50", format!("{a0:.2}"));
        self.push("51", format!("{a1:.2}"));
    }

    fn polyline(&mut self, layer: &str, pts: &[(f64, f64)], closed: bool) {
        self.push("0", "POLYLINE".into());
        self.push("8", layer.into());
        self.push("66", "1".into());
        self.push("70", if closed { "1" } else { "0" }.into());
        self.push("10", "0.0".into());
        self.push("20", "0.0".into());
        self.push("30", "0.0".into());
        for (x, y) in pts {
            self.push("0", "VERTEX".into());
            self.push("8", layer.into());
            self.push("10", format!("{x:.4}"));
            self.push("20", format!("{y:.4}"));
            self.push("30", "0.0".into());
        }
        self.push("0", "SEQEND".into());
        self.push("8", layer.into());
    }

    fn text(&mut self, layer: &str, x: f64, y: f64, h: f64, s: &str) {
        self.push("0", "TEXT".into());
        self.push("8", layer.into());
        self.push("10", format!("{x:.4}"));
        self.push("20", format!("{y:.4}"));
        self.push("30", "0.0".into());
        self.push("40", format!("{h:.3}"));
        self.push("1", s.into());
    }

    /// telehand 口径:segs 全直线 ⇒ 一条闭合 POLYLINE;含圆弧 ⇒ 逐段 LINE/ARC。
    fn contour_tele(&mut self, layer: &str, segs: &[Seg]) {
        if segs.iter().all(|s| matches!(s, Seg::L(..))) {
            let mut pts: Vec<(f64, f64)> = Vec::new();
            for s in segs {
                if let Seg::L(x, y, _, _) = *s {
                    if pts.last().map(|(px, py)| (px - x).abs() > 1e-9 || (py - y).abs() > 1e-9).unwrap_or(true) {
                        pts.push((x, y));
                    }
                }
            }
            self.polyline(layer, &pts, true);
        } else {
            for s in segs {
                match *s {
                    Seg::L(x1, y1, x2, y2) => self.line(layer, x1, y1, x2, y2),
                    Seg::A(cx, cy, r, a0, a1) => self.arc(layer, cx, cy, r, a0, a1),
                }
            }
        }
    }

    /// coffee 口径:统一输出一条闭合 POLYLINE(圆弧按弦高 ≤ 0.02 mm 细分)。
    fn contour_coffee(&mut self, layer: &str, segs: &[Seg]) {
        let mut pts: Vec<(f64, f64)> = Vec::new();
        for s in segs {
            match *s {
                Seg::L(x, y, _, _) => {
                    if pts.last().map(|(px, py)| (px - x).abs() > 1e-9 || (py - y).abs() > 1e-9).unwrap_or(true) {
                        pts.push((x, y));
                    }
                }
                Seg::A(cx, cy, r, a0, a1) => {
                    let n = arc_segments(r, a1 - a0, 0.02);
                    for i in 0..=n {
                        let a = (a0 + (a1 - a0) * i as f64 / n as f64).to_radians();
                        let p = (cx + r * a.cos(), cy + r * a.sin());
                        if pts.last().map(|(px, py)| (px - p.0).abs() > 1e-9 || (py - p.1).abs() > 1e-9).unwrap_or(true) {
                            pts.push(p);
                        }
                    }
                }
            }
        }
        // 去重复点;末尾与开头重合的点删掉(闭合由 70=1 表达)
        let mut clean: Vec<(f64, f64)> = Vec::new();
        for p in &pts {
            if clean.last().map(|q| (q.0 - p.0).abs() > 1e-7 || (q.1 - p.1).abs() > 1e-7).unwrap_or(true) {
                clean.push(*p);
            }
        }
        if clean.len() > 2
            && (clean[0].0 - clean[clean.len() - 1].0).abs() < 1e-7
            && (clean[0].1 - clean[clean.len() - 1].1).abs() < 1e-7
        {
            clean.pop();
        }
        if clean.len() >= 3 {
            self.polyline(layer, &clean, true);
        }
    }

    /// coffee 口径:圆孔输出成闭合 POLYLINE(弦高 ≤ chord),与其它轮廓一致。
    fn circle_contour(&mut self, layer: &str, cx: f64, cy: f64, r: f64) {
        let n = arc_segments(r, 360.0, 0.02);
        let pts: Vec<(f64, f64)> = (0..n)
            .map(|i| {
                let a = 2.0 * std::f64::consts::PI * i as f64 / n as f64;
                (cx + r * a.cos(), cy + r * a.sin())
            })
            .collect();
        self.polyline(layer, &pts, true);
    }

    fn render(&self) -> String {
        let mut out: Vec<&str> = vec![
            "0", "SECTION", "2", "HEADER",
            "9", "$ACADVER", "1", "AC1009",
            "9", "$INSUNITS", "70", "4",
            "9", "$EXTMIN", "10", "0.0000", "20", "0.0000", "30", "0.0",
            "9", "$EXTMAX", "10", "100.0000", "20", "100.0000", "30", "0.0",
            "0", "ENDSEC",
            "0", "SECTION", "2", "TABLES",
            "0", "TABLE", "2", "LTYPE", "70", "1",
            "0", "LTYPE", "2", "CONTINUOUS", "70", "0", "3", "Solid line", "72", "65", "73", "0", "40", "0.0",
            "0", "ENDTAB",
            "0", "TABLE", "2", "LAYER", "70", "2",
            "0", "LAYER", "2", "CUT", "70", "0", "62", "1", "6", "CONTINUOUS",
            "0", "LAYER", "2", "ENGRAVE", "70", "0", "62", "3", "6", "CONTINUOUS",
            "0", "ENDTAB",
            "0", "ENDSEC",
            "0", "SECTION", "2", "ENTITIES",
        ];
        for (tag, val) in &self.entities {
            out.push(tag);
            out.push(val);
        }
        out.extend_from_slice(&["0", "ENDSEC", "0", "EOF"]);
        let mut s = out.join("\n");
        s.push('\n');
        s
    }
}

/// 圆弧细分段数(弦高/矢高 ≤ chord);与 gen_cad.py arc_segments 同构。
fn arc_segments(r: f64, sweep_deg: f64, chord: f64) -> usize {
    let sweep = sweep_deg.abs();
    if r <= 0.0 || sweep <= 0.0 {
        return 1;
    }
    let mut n = 1usize;
    while n < 720 && r * (1.0 - (sweep.to_radians() / (2.0 * n as f64)).cos()) > chord {
        n += 1;
    }
    n.max(1)
}

/// 圆角矩形轮廓(LINE + ARC);(x0,y0,x1,y1) 为对角点,r 为圆角半径。
fn rrect(x0: f64, y0: f64, x1: f64, y1: f64, r: f64) -> Vec<Seg> {
    vec![
        Seg::L(x0 + r, y0, x1 - r, y0),
        Seg::A(x1 - r, y0 + r, r, -90.0, 0.0),
        Seg::L(x1, y0 + r, x1, y1 - r),
        Seg::A(x1 - r, y1 - r, r, 0.0, 90.0),
        Seg::L(x1 - r, y1, x0 + r, y1),
        Seg::A(x0 + r, y1 - r, r, 90.0, 180.0),
        Seg::L(x0, y1 - r, x0, y0 + r),
        Seg::A(x0 + r, y0 + r, r, 180.0, 270.0),
    ]
}

fn rect(x0: f64, y0: f64, x1: f64, y1: f64) -> Vec<Seg> {
    vec![
        Seg::L(x0, y0, x1, y0),
        Seg::L(x1, y0, x1, y1),
        Seg::L(x1, y1, x0, y1),
        Seg::L(x0, y1, x0, y0),
    ]
}

/// 长圆孔(腰形孔):length = 总长,width = 宽。
fn slot(cx: f64, cy: f64, length: f64, width: f64, axis: &str) -> Vec<Seg> {
    let r = width / 2.0;
    let d = (length - width) / 2.0;
    if axis == "y" {
        let (c0, c1) = ((cx, cy - d), (cx, cy + d));
        vec![
            Seg::L(cx - r, cy - d, cx - r, cy + d),
            Seg::A(c1.0, c1.1, r, 0.0, 180.0),
            Seg::L(cx + r, cy + d, cx + r, cy - d),
            Seg::A(c0.0, c0.1, r, 180.0, 360.0),
        ]
    } else {
        let (c0, c1) = ((cx - d, cy), (cx + d, cy));
        vec![
            Seg::L(cx - d, cy - r, cx + d, cy - r),
            Seg::A(c1.0, c1.1, r, 270.0, 360.0),
            Seg::L(cx + d, cy + r, cx - d, cy + r),
            Seg::A(c0.0, c0.1, r, 90.0, 180.0),
        ]
    }
}

// ---------------------------------------------------------------------------
// BLUEPRINT:布局设计取值(声明式;每条注明依据,与 gen_cad.py DESIGN/PARTS 逐条对齐)
// ---------------------------------------------------------------------------
// ★ 这些**不是物理向参数**,是板件轮廓的布局设计取值(旧管线生成器同一批数字)。
//   它们进入声明读集的 blueprint 项;出处注记逐条可溯源到:
//   - telehand: apps/telehand/tools/gen_cad.py §2 DESIGN(2026-11-27 在案)
//   - coffee:   apps/coffee-switch-actuator/tools/gen_cad.py §1 PARTS

struct TeleBlueprint {
    thumb_dx: f64,      // DESIGN.thumb_dx = -36(拇指指根相对食指 X 偏置【布局】)
    knuckle_pitch: f64, // DESIGN.knuckle_pitch = 22(食指..小指指根间距 22 mm【布局】)
    thumb_dy: f64,      // DESIGN.thumb_dy = -16
    knuckle_y: f64,     // DESIGN.knuckle_y = 78(指根线 Y)
    shaft_dy: f64,      // DESIGN.shaft_dy = -30(输出轴相对指根线 Y 偏置)
    arm_yoke_span: f64, // DESIGN.arm_yoke_span = 34(万向节叉头跨距)
    motor_box_w: f64,   // DESIGN.motor_box_w = 92
}
const TELE: TeleBlueprint = TeleBlueprint {
    thumb_dx: -36.0,
    knuckle_pitch: 22.0,
    thumb_dy: -16.0,
    knuckle_y: 78.0,
    shaft_dy: -30.0,
    arm_yoke_span: 34.0,
    motor_box_w: 92.0,
};

// coffee PARTS.ridge / motor / motor_plate / rail(只取板件轮廓用到的键)
const COFFEE_RIDGE: (f64, f64, f64, f64, f64) = (0.0, 100.0, 45.0, 300.0, 6.0); // x0,y0,x1,y1,corner_r
const COFFEE_PADS: [(f64, f64); 2] = [(10.0, 115.0), (10.0, 200.0)]; // D19 P1/P2
const COFFEE_COLUMN_BOLTS: [(f64, f64); 4] = [(23.0, 213.0), (37.0, 213.0), (23.0, 217.0), (37.0, 217.0)];
const COFFEE_HOOK_Y0: f64 = 290.0; // PARTS.ridge.hook_y = (290,300)
const COFFEE_MOTOR: (f64, f64, f64, f64, f64) = (30.0, 63.5, 25.0, 3.0, 52.0); // x,z,bolt_span,bolt,screw_x
const COFFEE_MOTOR_PLATE: (f64, f64, f64, f64) = (0.0, 40.0, 70.0, 90.0); // x0,z0,x1,z1
const COFFEE_RAIL_X: f64 = 30.0; // PARTS.rail.x(导轨轴线 X)
const COFFEE_RAIL_Z: f64 = 63.5; // PARTS.rail.z_axis(高度栈:导轨轴 Z=63.5)

// ---------------------------------------------------------------------------
// 12 个板件的轮廓构建(与旧管线 gen_cad.py dxf_* 函数逐条同构)
// ---------------------------------------------------------------------------

fn tele_parts(fingers: &[String]) -> Vec<(String, Dxf)> {
    let mut out = Vec::new();
    // 派生布局(KNUCKLE_X / SHAFT_X / SHAFT_Y —— 与 gen_cad.py 同一推导,常数来自 BLUEPRINT)
    let kx = |f: &str| -> f64 {
        match f {
            "thumb" => TELE.thumb_dx,
            "index" => 0.0,
            "middle" => TELE.knuckle_pitch,
            "ring" => 2.0 * TELE.knuckle_pitch,
            _ => 3.0 * TELE.knuckle_pitch,
        }
    };
    let ky = |f: &str| -> f64 { TELE.knuckle_y + if f == "thumb" { TELE.thumb_dy } else { 0.0 } };
    let shaft_y = |f: &str| -> f64 { ky(f) + TELE.shaft_dy };
    // 远端布局 REMOTE_BASE_X/Y(【布局】设计取值,gen_cad.py 同批常数)
    let rbx = |f: &str| -> f64 {
        match f {
            "thumb" => -22.0,
            "index" => 0.0,
            "middle" => 22.0,
            "ring" => 44.0,
            _ => 66.0,
        }
    };
    let rby = |f: &str| -> f64 { if f == "thumb" { 30.0 } else { 40.0 } };

    // D01 master-backplate(穿戴端掌板铝背板 132×92)
    let mut d = Dxf::new();
    d.contour_tele("CUT", &rrect(-52.0, -14.0, 80.0, 78.0, 8.0));
    for f in fingers {
        let (cx, cy) = (kx(f), shaft_y(f));
        d.circle("CUT", cx, cy, 6.4);
        for sy in [-1.0, 1.0] {
            d.circle("CUT", cx, cy + sy * 9.0, 2.3);
        }
    }
    d.contour_tele("CUT", &slot(-30.0, -8.0, 12.0, 6.2, "x"));
    d.contour_tele("CUT", &slot(34.0, -8.0, 12.0, 6.2, "x"));
    d.text("ENGRAVE", -50.0, 70.0, 4.0, "MASTER BACKPLATE 6061 t3  132x92");
    d.text("ENGRAVE", -50.0, 66.0, 3.0, "5x shaft tower d6.4 at X=-36/0/22/44/66");
    d.text("ENGRAVE", -50.0, 62.0, 3.0, "scale 1:1  unit=mm  CUT=black ENGRAVE=engrave");
    out.push(("master-backplate".into(), d));

    // D02 remote-backplate(远端掌板铝背板 108×66)
    let mut d = Dxf::new();
    d.contour_tele("CUT", &rrect(-34.0, -10.0, 74.0, 56.0, 7.0));
    for f in fingers {
        let (bx, by) = (rbx(f), rby(f));
        d.circle("CUT", bx, by, 2.8);
        d.circle("ENGRAVE", bx, by, 5.4);
    }
    d.text("ENGRAVE", -32.0, 50.0, 4.0, "REMOTE BACKPLATE 6061 t3  108x66");
    d.text("ENGRAVE", -32.0, 46.0, 3.0, "finger bases X=-22/0/22/44/66  d2.8");
    out.push(("remote-backplate".into(), d));

    // D03 arm-joint-plate(万向节叉板,2 片/节点)
    let mut d = Dxf::new();
    let span = TELE.arm_yoke_span;
    d.contour_tele("CUT", &rrect(0.0, 0.0, span, 16.0, 3.0));
    d.circle("CUT", 6.0, 8.0, 2.1);
    d.circle("CUT", span - 6.0, 8.0, 2.1);
    d.circle("CUT", 6.0, 8.0, 8.0);
    d.text("ENGRAVE", 1.0, -6.0, 3.0, "U-JOINT PLATE 6061 t3  2pcs/node");
    out.push(("arm-joint-plate".into(), d));

    // D04 motor-plate(远端电机安装板,5×N20 mount)
    let mut d = Dxf::new();
    let w = TELE.motor_box_w;
    d.contour_tele("CUT", &rrect(-w / 2.0, 0.0, w / 2.0, 34.0, 5.0));
    for f in fingers {
        let mx = rbx(f);
        d.circle("CUT", mx, 8.0, 11.5);
        d.circle("CUT", mx, 8.0, 3.2);
        d.circle("CUT", mx, 26.0, 2.1);
    }
    d.text("ENGRAVE", -w / 2.0 + 2.0, 28.0, 3.0, "MOTOR PLATE 6061 t3  5x N20 mount");
    out.push(("motor-plate".into(), d));

    // D05 wrist-bracket(腕带铝支架)
    let mut d = Dxf::new();
    d.contour_tele("CUT", &rrect(-30.0, -16.0, 40.0, 16.0, 5.0));
    d.contour_tele("CUT", &slot(-22.0, 0.0, 14.0, 6.2, "x"));
    d.contour_tele("CUT", &slot(30.0, 0.0, 14.0, 6.2, "x"));
    d.circle("CUT", 4.0, 0.0, 3.2);
    d.text("ENGRAVE", -28.0, 11.0, 3.0, "WRIST BRACKET 6061 t3");
    out.push(("wrist-bracket".into(), d));

    // D06 assist-plate(助力模块安装板 34×118)
    let mut d = Dxf::new();
    d.contour_tele("CUT", &rrect(-17.0, 0.0, 17.0, 118.0, 6.0));
    d.circle("CUT", 0.0, 12.0, 5.6);
    d.contour_tele("CUT", &slot(0.0, 60.0, 16.0, 6.2, "y"));
    d.text("ENGRAVE", -16.0, 112.0, 3.5, "ASSIST PLATE 6061 t3  34x118");
    out.push(("assist-plate".into(), d));

    out
}

fn coffee_parts() -> Vec<(String, Dxf)> {
    let mut out = Vec::new();

    // ① clamp-base(夹持脊底板 45×200)
    let (x0, y0, x1, y1, cr) = COFFEE_RIDGE;
    let mut d = Dxf::new();
    d.contour_coffee("CUT", &rrect(x0, y0, x1, y1, cr));
    for (i, (px, py)) in COFFEE_PADS.iter().enumerate() {
        d.circle_contour("CUT", *px, *py, 14.0 / 2.0);
        d.contour_coffee("CUT", &slot(*px, *py, 12.0, 6.0, "y"));
        d.circle("ENGRAVE", *px, *py, 14.0 / 2.0 + 1.0);
        d.text("ENGRAVE", px + 9.0, py - 2.0, 2.5, &format!("P{} O14x3", i + 1));
    }
    for (bx, by) in COFFEE_COLUMN_BOLTS {
        d.circle_contour("CUT", bx, by, 2.3);
    }
    for bx in [10.0, 35.0] {
        d.contour_coffee("CUT", &slot(bx, COFFEE_HOOK_Y0 + 4.0, 12.0, 6.2, "x"));
    }
    for by in [140.0, 170.0] {
        d.contour_coffee("CUT", &slot(3.0, by, 12.0, 6.2, "y"));
    }
    d.text("ENGRAVE", 2.0, 96.0, 4.0, "CLAMP BASE 6061-T6 t3  45x200");
    d.text("ENGRAVE", 2.0, 92.0, 3.0, "landings P1(10,115) P2(10,200) P3 hook(Y>=294)");
    d.text("ENGRAVE", 2.0, 88.0, 3.0, "CUT=black  ENGRAVE=engrave  scale 1:1  unit=mm");
    out.push(("clamp-base".into(), d));

    // ⑲ motor-plate(电机安装板 70×50,X-Z 平面)
    let (mx0, mz0, mx1, mz1) = COFFEE_MOTOR_PLATE;
    let (mx, mz, bolt_span, _bolt, screw_x) = COFFEE_MOTOR;
    let mut d = Dxf::new();
    d.contour_coffee("CUT", &rrect(mx0, mz0, mx1, mz1, 5.0));
    for sx in [-1.0, 1.0] {
        d.circle_contour("CUT", mx + sx * bolt_span / 2.0, mz, 3.0 / 2.0 + 0.2);
    }
    d.circle_contour("CUT", mx, mz, 6.0);
    for sx in [-1.0, 1.0] {
        for sz in [-1.0, 1.0] {
            d.circle_contour("CUT", screw_x + sx * 11.5, mz + sz * 11.5, 2.2);
        }
    }
    d.circle_contour("CUT", 8.0, 84.0, 4.0);
    for sz in [48.0, 82.0] {
        d.contour_coffee("CUT", &slot(30.0, sz, 12.0, 6.2, "x"));
    }
    d.text("ENGRAVE", 2.0, 42.0, 4.0, "MOTOR PLATE 6061 t3  70x50");
    d.text("ENGRAVE", 2.0, 38.0, 3.0, "motor 37D face 2xM3@25  screw BK15 4xM4@23");
    d.text("ENGRAVE", 2.0, 34.0, 3.0, "plate plane Y=222..225  unit=mm");
    out.push(("motor-plate".into(), d));

    // ⑨b rail-support-rear(导轨支撑座·后)
    let mut d = Dxf::new();
    d.contour_coffee("CUT", &rrect(16.0, 54.0, 44.0, 88.0, 4.0));
    d.contour_coffee("CUT", &slot(26.0, 79.0, 18.0, 6.2, "y"));
    d.contour_coffee("CUT", &slot(35.0, 79.0, 10.0, 6.2, "x"));
    d.circle_contour("CUT", COFFEE_RAIL_X, COFFEE_RAIL_Z, 4.1);
    d.line("CUT", COFFEE_RAIL_X, COFFEE_RAIL_Z + 4.0, COFFEE_RAIL_X, 72.0);
    d.circle_contour("CUT", COFFEE_RAIL_X - 7.5, COFFEE_RAIL_Z + 1.0, 1.7);
    d.text("ENGRAVE", 17.0, 52.0, 3.0, "RAIL SUPPORT REAR  t3  Y=215");
    d.text("ENGRAVE", 17.0, 49.0, 2.5, "vertical slot 18x6 = Z +/-5   horizontal 10x6 = X +/-2");
    out.push(("rail-support-rear".into(), d));

    // ⑨c rail-support-mid(导轨支撑座·中,U 形吊架)
    let mut d = Dxf::new();
    d.contour_coffee("CUT", &rect(17.0, 63.0, 43.0, 68.0));
    for (a, b) in [(17.0, 29.5), (30.5, 43.0)] {
        d.contour_coffee("CUT", &rect(a, 52.0, b, 63.0));
    }
    d.contour_coffee("CUT", &slot(25.0, COFFEE_RAIL_Z, 18.0, 8.6, "y"));
    d.contour_coffee("CUT", &slot(35.0, COFFEE_RAIL_Z, 18.0, 8.6, "y"));
    d.contour_coffee("CUT", &slot(22.0, 65.5, 12.0, 6.2, "x"));
    d.contour_coffee("CUT", &slot(38.0, 65.5, 12.0, 6.2, "x"));
    d.text("ENGRAVE", 17.0, 49.0, 3.0, "RAIL SUPPORT MID (U)  t3  Y=120");
    d.text("ENGRAVE", 17.0, 46.0, 2.5, "vertical slot 18x8.6 = Z +/-5");
    out.push(("rail-support-mid".into(), d));

    // ①b rear-hook(后缘挂钩,两片折弯)
    let mut d = Dxf::new();
    d.contour_coffee("CUT", &rrect(5.0, 0.0, 40.0, 16.0, 3.0));
    for bx in [10.0, 35.0] {
        d.contour_coffee("CUT", &slot(bx, 4.0, 12.0, 5.2, "x"));
    }
    d.contour_coffee("CUT", &rrect(5.0, 0.0, 40.0, 10.0, 3.0));
    for bx in [10.0, 35.0] {
        d.contour_coffee("CUT", &slot(bx, 5.0, 12.0, 5.2, "x"));
    }
    d.text("ENGRAVE", 5.0, -4.0, 3.0, "REAR HOOK 6061 t2  (web + flange, bend 90deg)");
    d.text("ENGRAVE", 5.0, -8.0, 2.5, "hook into machine rear hem  PU 2mm pad");
    out.push(("rear-hook".into(), d));

    // ①c left-edge-clip(左缘挂扣,两片折弯)
    let mut d = Dxf::new();
    d.contour_coffee("CUT", &rrect(0.0, 130.0, 20.0, 180.0, 4.0));
    for by in [140.0, 170.0] {
        d.contour_coffee("CUT", &slot(14.0, by, 12.0, 5.2, "y"));
    }
    d.contour_coffee("CUT", &rrect(0.0, 0.0, 2.0, 12.0, 1.0));
    d.text("ENGRAVE", 21.0, 150.0, 3.0, "LEFT EDGE CLIP t2 (plate + web, bend 90deg)");
    out.push(("left-edge-clip".into(), d));

    out
}

// ---------------------------------------------------------------------------
// DXF 实体盘点(对新旧两侧用同一口径:实体计数 + 坐标范围)
// ---------------------------------------------------------------------------

/// 坐标范围对账口径:只按实体几何字段(10/20/11/21)对账 —— POLYLINE 头部的
/// 10/20/30 伪点(0,0)不计;TEXT 的插入点计入(新旧两侧同一口径)。
fn coord_range(text: &str) -> Result<([f64; 2], [f64; 2], BTreeMap<String, u64>), String> {
    let lines: Vec<&str> = text.lines().collect();
    let mut min = [f64::INFINITY; 2];
    let mut max = [f64::NEG_INFINITY; 2];
    let mut counts: BTreeMap<String, u64> = BTreeMap::new();
    let mut cur = String::new();
    let mut i = 0;
    while i + 1 < lines.len() {
        let tag = lines[i].trim_end();
        let val = lines[i + 1].trim_end();
        if tag == "0" {
            if !cur.is_empty() {
                *counts.entry(cur.clone()).or_insert(0) += 1;
            }
            cur = val.to_string();
        } else if matches!(tag, "10" | "20" | "11" | "21")
            && matches!(cur.as_str(), "LINE" | "ARC" | "CIRCLE" | "TEXT" | "VERTEX")
        {
            let v: f64 = val
                .parse()
                .map_err(|_e| format!("坐标字段解析失败:{tag}={val}"))?;
            let axis = if tag == "10" || tag == "11" { 0 } else { 1 };
            min[axis] = min[axis].min(v);
            max[axis] = max[axis].max(v);
        }
        i += 2;
    }
    if !cur.is_empty() {
        *counts.entry(cur).or_insert(0) += 1;
    }
    Ok((min, max, counts))
}

/// CUT 层最小 Y(圆弧/圆按圆心−r 取保守口径);供 coffee 的前侧零落点对账。
fn cut_min_y(text: &str) -> Result<f64, String> {
    let lines: Vec<&str> = text.lines().collect();
    let mut cur = String::new();
    let mut layer = String::new();
    let mut pending_r = 0.0;
    let mut min_y = f64::INFINITY;
    let mut seen: Vec<(String, String)> = Vec::new();
    fn flush(seen: &[(String, String)], layer: &str, cur: &str, pending_r: f64, min_y: &mut f64) {
        if layer != "CUT" {
            return;
        }
        let mut r_here = pending_r;
        for (t, v) in seen {
            if t == "40" {
                r_here = v.parse().unwrap_or(0.0);
            }
            if t == "20" {
                if let Ok(y) = v.parse::<f64>() {
                    if matches!(cur, "LINE" | "ARC" | "CIRCLE" | "VERTEX") {
                        let pad = if cur == "LINE" || cur == "VERTEX" { 0.0 } else { r_here };
                        *min_y = min_y.min(y - pad);
                    }
                }
            }
        }
    }
    let mut i = 0;
    while i + 1 < lines.len() {
        let tag = lines[i].trim_end();
        let val = lines[i + 1].trim_end();
        if tag == "0" {
            flush(&seen, &layer, &cur, pending_r, &mut min_y);
            seen.clear();
            pending_r = 0.0;
            cur = val.to_string();
        } else {
            if tag == "8" {
                layer = val.to_string();
            }
            if tag == "40" {
                pending_r = val.parse().unwrap_or(0.0);
            }
            seen.push((tag.to_string(), val.to_string()));
        }
        i += 2;
    }
    flush(&seen, &layer, &cur, pending_r, &mut min_y);
    Ok(min_y)
}

// ---------------------------------------------------------------------------
// catalog / params / space 读入(只读;读集见 READ_SET)
// ---------------------------------------------------------------------------

struct PlateEntry {
    id: String,
    name: String,
    material: String,
    qty: i64,
}

fn load_plates(catalog: &Json, app: &str) -> Result<Vec<PlateEntry>, String> {
    let items = catalog
        .get("items")
        .and_then(|v| v.as_arr())
        .ok_or("catalog 里没有 items 列表")?;
    let mut out = Vec::new();
    for it in items {
        let id = str_of(it, "id").unwrap_or("");
        let want = match app {
            "telehand" => str_of(it, "group") == Some("dxf"),
            "coffee-switch-actuator" => {
                str_of(it, "category") == Some("cut_metal")
                    && str_of(it, "primary_route") == Some("laser_cut")
            }
            other => return Err(format!("未知 app:{other}(telehand / coffee-switch-actuator)")),
        };
        if want {
            out.push(PlateEntry {
                id: id.to_string(),
                name: str_of(it, "name").unwrap_or("").to_string(),
                material: str_of(it, "material").unwrap_or("").to_string(),
                qty: num(it, "qty").unwrap_or(1.0) as i64,
            });
        }
    }
    Ok(out)
}

fn finger_order(params: &Json) -> Result<Vec<String>, String> {
    let arr = params
        .get("hand")
        .and_then(|h| h.get("finger_order"))
        .and_then(|v| v.as_arr())
        .ok_or("params 里没有 hand.finger_order")?;
    let mut out = Vec::new();
    for v in arr {
        out.push(v.as_str().ok_or("finger_order 里有非字符串")?.to_string());
    }
    if out.len() != 5 {
        return Err(format!("finger_order 应为 5 指,实际 {}", out.len()));
    }
    Ok(out)
}

fn keepout_front_mm(space: &Json) -> Result<f64, String> {
    let members = space
        .get("members")
        .and_then(|v| v.as_arr())
        .ok_or("空间定义里没有 members 列表")?;
    for m in members {
        if str_of(m, "id") == Some("machine") {
            if let Some(spec) = m.get("attrs").and_then(|a| a.get("keepout_front")) {
                let dim = spec.get("dim").and_then(|d| d.as_str()).unwrap_or("");
                if dim != "m" {
                    return Err(format!("keepout_front dim 应为 \"m\",实际 {dim:?}"));
                }
                let v = spec.get("value").and_then(|x| x.as_f64()).ok_or("keepout_front 无数值")?;
                return Ok(v * 1000.0);
            }
        }
    }
    Err("空间里没有 machine.keepout_front(coffee 前侧零落点对账需要它)".to_string())
}

// ---------------------------------------------------------------------------
// 主流程
// ---------------------------------------------------------------------------

fn run() -> Result<i32, String> {
    let mut args = std::env::args().skip(1);
    let mut app = None;
    let mut catalog_path = None;
    let mut params_path = None;
    let mut space_path = None;
    let mut old_dir = None;
    let mut out_dir = None;
    let mut check_only = false;
    let mut list_read_set = false;
    while let Some(a) = args.next() {
        match a.as_str() {
            "--app" => app = Some(args.next().ok_or("--app 后面要有值")?),
            "--catalog" => catalog_path = Some(PathBuf::from(args.next().ok_or("--catalog 后面要有路径")?)),
            "--params" => params_path = Some(PathBuf::from(args.next().ok_or("--params 后面要有路径")?)),
            "--space" => space_path = Some(PathBuf::from(args.next().ok_or("--space 后面要有路径")?)),
            "--old-dir" => old_dir = Some(PathBuf::from(args.next().ok_or("--old-dir 后面要有路径")?)),
            "--out" => out_dir = Some(PathBuf::from(args.next().ok_or("--out 后面要有路径")?)),
            "--check-only" => check_only = true,
            "--list-read-set" => list_read_set = true,
            other => {
                return Err(format!(
                    "不认识的参数:{other}(--app/--catalog/--params/--space/--old-dir/--out/--check-only/--list-read-set)"
                ))
            }
        }
    }
    if list_read_set {
        for item in READ_SET {
            println!("{item}");
        }
        return Ok(0);
    }
    let app = app.ok_or("缺 --app(telehand / coffee-switch-actuator)")?;
    let catalog_path = catalog_path.ok_or("缺 --catalog")?;
    let space_path = space_path.ok_or("缺 --space")?;
    let old_dir = old_dir.ok_or("缺 --old-dir")?;
    let out_dir = match (&out_dir, check_only) {
        (Some(p), _) => p.clone(),
        (None, false) => return Err("缺 --out".to_string()),
        (None, true) => PathBuf::new(),
    };
    let is_tele = app == "telehand";
    let is_coffee = app == "coffee-switch-actuator";
    if !is_tele && !is_coffee {
        return Err(format!("未知 app:{app}(telehand / coffee-switch-actuator)"));
    }

    // ---- 读输入(只读)----
    let read_json = |p: &Path| -> Result<(String, Json), String> {
        let text = fs::read_to_string(p).map_err(|e| format!("{}:读不到:{e}", p.display()))?;
        let j = json::parse(&text).map_err(|e| format!("{}:JSON 解析失败:{e}", p.display()))?;
        Ok((text, j))
    };
    let (catalog_text, catalog) = read_json(&catalog_path)?;
    let sha_catalog = sha256_hex(catalog_text.as_bytes());
    let (space_text, space) = read_json(&space_path)?;
    let sha_space = sha256_hex(space_text.as_bytes());
    let (sha_params, fingers) = if is_tele {
        let params_path = params_path.clone().ok_or("telehand 需要 --params(hand.finger_order)")?;
        let (t, j) = read_json(&params_path)?;
        (sha256_hex(t.as_bytes()), finger_order(&j)?)
    } else {
        (String::from("-"), Vec::new())
    };
    let keepout_mm = if is_coffee {
        keepout_front_mm(&space)?
    } else {
        f64::NAN
    };

    // ---- 投影(纯函数:BLUEPRINT + catalog 板件注册表 ⇒ DXF 文本)----
    let parts = if is_tele { tele_parts(&fingers) } else { coffee_parts() };
    let plates = load_plates(&catalog, &app)?;

    // catalog 注册表 ⇔ 投影蓝图 双向对账(件数与 id 一致才继续)
    let mut reg_fail: Vec<String> = Vec::new();
    if plates.len() != parts.len() {
        reg_fail.push(format!(
            "catalog 板件 {} 件 vs 投影蓝图 {} 件,数量不一致",
            plates.len(),
            parts.len()
        ));
    }
    let plate_by_stem: BTreeMap<String, &PlateEntry> = plates
        .iter()
        .map(|p| {
            // telehand id = made-<stem>;coffee id = made-<stem>(连字符同形)
            let stem = p.id.trim_start_matches("made-").to_string();
            (stem, p)
        })
        .collect();
    for (stem, _) in &parts {
        if !plate_by_stem.contains_key(stem) {
            reg_fail.push(format!("投影蓝图里的 {stem} 在 catalog 里没有登记"));
        }
    }

    // ---- 逐件:生成 · 盘点 · 与旧管线对账 ----
    let mut rows: Vec<Json> = Vec::new();
    let mut diff_fail = 0u64;
    let mut keepout_fail = 0u64;
    let mut outputs: Vec<(PathBuf, String)> = Vec::new();
    for (stem, d) in &parts {
        let new_text = d.render();
        let (nmin, nmax, ncounts) = coord_range(&new_text)?;
        let old_path = old_dir.join(format!("{stem}.dxf"));
        let old_text = fs::read_to_string(&old_path)
            .map_err(|e| format!("{}:读不到(旧管线对账基准缺失):{e}", old_path.display()))?;
        let (omin, omax, ocounts) = coord_range(&old_text)?;
        let byte_identical = sha256_hex(new_text.as_bytes()) == sha256_hex(old_text.as_bytes());

        // 实体计数对账(按同一口径;telehand 的 LINE/ARC 分段轮廓 vs coffee 的 POLYLINE
        // 细分轮廓,**新旧两侧口径相同**(同一 writer 家族),所以计数应当逐类型一致)
        let mut counts_match = true;
        let mut count_detail: Vec<Json> = Vec::new();
        let mut keys: Vec<&String> = ncounts.keys().chain(ocounts.keys()).collect();
        keys.sort();
        keys.dedup();
        for k in keys {
            let a = ncounts.get(k).copied().unwrap_or(0);
            let b = ocounts.get(k).copied().unwrap_or(0);
            if a != b {
                counts_match = false;
            }
            let mut row = Json::obj();
            row.set("entity", Json::from_str(k));
            row.set("new", Json::from_i64(a as i64));
            row.set("old", Json::from_i64(b as i64));
            count_detail.push(row);
        }

        // 坐标范围对账(实体字段口径;不含半径扩边 —— 两侧同口径,半径差异会体现为计数差异)
        let tol = 1.0e-6; // mm
        let mut bbox_match = true;
        for k in 0..2 {
            if (nmin[k] - omin[k]).abs() > tol || (nmax[k] - omax[k]).abs() > tol {
                bbox_match = false;
            }
        }
        let bbox_detail = format!(
            "new X[{:.4},{:.4}] Y[{:.4},{:.4}] vs old X[{:.4},{:.4}] Y[{:.4},{:.4}] (tol {tol} mm)",
            nmin[0], nmax[0], nmin[1], nmax[1], omin[0], omax[0], omin[1], omax[1]
        );

        // coffee:clamp-base 前侧零落点对账(空间真源 machine.keepout_front;只看 CUT 层)
        if is_coffee && stem == "clamp-base" {
            let cmin = cut_min_y(&new_text)?;
            if cmin + 1.0e-9 < keepout_mm {
                keepout_fail += 1;
                reg_fail.push(format!(
                    "clamp-base 有 CUT 落点 Y={:.4} < keepout_front {:.1} mm(布局稿 §6)",
                    cmin, keepout_mm
                ));
            }
        }

        let ok = counts_match && bbox_match && byte_identical;
        if !ok {
            diff_fail += 1;
        }

        let mut row = Json::obj();
        row.set("part_id", Json::from_str(stem));
        row.set("catalog_item", Json::from_str(&plate_by_stem.get(stem).map(|p| p.id.clone()).unwrap_or_default()));
        row.set("material", Json::from_str(&plate_by_stem.get(stem).map(|p| p.material.clone()).unwrap_or_default()));
        row.set("qty", Json::from_i64(plate_by_stem.get(stem).map(|p| p.qty).unwrap_or(0)));
        row.set("output", Json::from_str(&format!("{stem}.dxf")));
        row.set("entity_counts", {
            let mut v = Json::obj();
            for r in &count_detail {
                let ent = r.get("entity").and_then(|e| e.as_str()).unwrap_or("?").to_string();
                v.set(&ent, Json::from_i64(r.get("new").and_then(|x| x.as_f64()).unwrap_or(0.0) as i64));
            }
            v.set("_total_entities", Json::from_i64(ncounts.values().sum::<u64>() as i64));
            v
        });
        row.set("counts_match", Json::from_str(if counts_match { "PASS" } else { "FAIL" }));
        row.set("coord_range_mm", Json::arr(vec![
            Json::from_f64(nmin[0]), Json::from_f64(nmin[1]), Json::from_f64(nmax[0]), Json::from_f64(nmax[1]),
        ]));
        row.set("coord_range_check", Json::from_str(if bbox_match { "PASS" } else { "FAIL" }));
        row.set("coord_range_detail", Json::from_str(&bbox_detail));
        row.set("byte_identical_vs_old", Json::from_str(if byte_identical { "PASS(逐字节一致)" } else { "DIFF(见差异报告)" }));
        row.set("old_sha256", Json::from_str(&sha256_hex(old_text.as_bytes())));
        row.set("new_sha256", Json::from_str(&sha256_hex(new_text.as_bytes())));
        row.set("status", Json::from_str(if ok { "PASS" } else { "FAIL" }));
        rows.push(row);

        outputs.push((out_dir.join(format!("{stem}.dxf")), new_text));
    }

    // ---- 汇总报告 + 出处(纪律 3)----
    let ok = reg_fail.is_empty() && diff_fail == 0 && keepout_fail == 0;
    let mut report = Json::obj();
    report.set("schema", Json::from_str(SCHEMA));
    report.set("app", Json::from_str(&app));
    let mut proj = Json::obj();
    proj.set("id", Json::from_str(PROJECTOR_ID));
    proj.set("version", Json::from_str(PROJECTOR_VERSION));
    report.set("projector", proj);
    let mut rs = Json::obj();
    rs.set("items", Json::arr(READ_SET.iter().map(|s| Json::from_str(s)).collect()));
    rs.set("_note", Json::from_str("纪律 2:声明读集;物理向参数(vars/functions/criteria)不在读集;旧 DXF 是对账基准,不是真源"));
    report.set("read_set", rs);
    let mut inputs = Json::obj();
    inputs.set("catalog", Json::from_str(&catalog_path.to_string_lossy()));
    inputs.set("catalog_sha256", Json::from_str(&sha_catalog));
    if is_tele {
        inputs.set("params", Json::from_str(&params_path.clone().map(|p| p.to_string_lossy().to_string()).unwrap_or_default()));
        inputs.set("params_sha256", Json::from_str(&sha_params));
    }
    inputs.set("space", Json::from_str(&space_path.to_string_lossy()));
    inputs.set("space_sha256", Json::from_str(&sha_space));
    inputs.set("old_dir", Json::from_str(&old_dir.to_string_lossy()));
    if is_coffee {
        inputs.set("space_keepout_front_mm", Json::from_f64(keepout_mm));
    }
    report.set("inputs", inputs);
    let mut reg = Json::obj();
    reg.set("plates", Json::arr(plates.iter().map(|p| {
        let mut r = Json::obj();
        r.set("id", Json::from_str(&p.id));
        r.set("name", Json::from_str(&p.name));
        r.set("material", Json::from_str(&p.material));
        r.set("qty", Json::from_i64(p.qty));
        r
    }).collect()));
    reg.set("_count", Json::from_i64(plates.len() as i64));
    report.set("plate_registry", reg);
    let mut pv = Json::obj();
    pv.set("rows", Json::arr(rows.clone()));
    pv.set("_fail", Json::from_i64(diff_fail as i64));
    pv.set("_rule", Json::from_str("对账口径:① 逐实体类型计数一致;② 实体字段坐标范围逐轴差 ≤ 1e-6 mm;③ 新旧逐字节 SHA-256 相同 ⇒ 轮廓一致(最强)。旧 DXF 的 $EXTMIN/$EXTMAX 是占位 0..100,不作范围真源。"));
    report.set("reconciliation", pv);
    report.set("registry_violations", Json::arr(reg_fail.iter().map(|s| Json::from_str(s)).collect()));
    report.set(
        "honest_bounds",
        Json::from_str("① 板件真源现状:两个 app 的 6 板件都没有自己的空间成员,空间 geom_* 不覆盖(G-tele-3 族缺口,登记在案);轮廓真源 = 旧管线生成器里带依据注记的布局设计取值(BLUEPRINT 常量,逐条可溯源到 apps/*/tools/gen_cad.py 的 DESIGN/PARTS 段),catalog 登记材料/厚度/数量;② 旧 DXF 是对账基准不是真源:对账判据 = 实体计数 + 实体字段坐标范围(≤1e-6 mm)+ 逐字节 SHA-256;③ coffee 的圆弧轮廓按弦高 ≤0.02 mm 细分成交闭合 POLYLINE(旧管线同口径),telehand 的圆弧轮廓走 LINE/ARC 实体(旧管线同口径),两侧口径不同是有意的,分别与各自旧产物一致;④ 尺寸链:掌板孔位由 params.hand.finger_order × BLUEPRINT 布局常数逐指展开,换指序/改布局常数 ⇒ 产物必变、出处哈希必不同;⑤ 折弯件(rear-hook/left-edge-clip)投影的是折弯前的平面下料轮廓,折弯角是工艺量,不在投影读集。"),
    );

    report.set("status", Json::from_str(if ok { "PASS" } else { "FAIL" }));
    // provenance 最后放,canonical_hash 只盖报告体(不含 provenance 自身)
    let report_hash = canonical_hash(&report);
    let mut provenance = Json::obj();
    provenance.set("simspace_provenance", Json::from_str("canonical-hash-v1(kernel-rs/src/canonical.rs 口径)"));
    provenance.set("report_canonical_sha256", Json::from_str(&report_hash));
    provenance.set("projector", Json::from_str(&format!("{PROJECTOR_ID}/{PROJECTOR_VERSION}")));
    provenance.set("note", Json::from_str("对 provenance 之外的整份报告体重算 simspace_kernel::canonical::canonical_hash 即可复核"));
    report.set("provenance", provenance);

    let rendered = json::to_string_pretty_sorted(&report);
    if check_only {
        println!(
            "--check-only:只算不写;status={} · 对账 FAIL {diff_fail} 件 · 注册表违例 {} 条",
            report.get("status").and_then(|s| s.as_str()).unwrap_or("?"),
            reg_fail.len()
        );
    } else {
        fs::create_dir_all(&out_dir).map_err(|e| format!("{}:建不了目录:{e}", out_dir.display()))?;
        let report_path = out_dir.join("dxf-projection.json");
        // ★ 报告带出处;DXF 产物逐件落盘(同目录)。先写报告再写 DXF,顺序固定 ⇒ 幂等。
        fs::write(&report_path, rendered + "\n")
            .map_err(|e| format!("{}:写不了:{e}", report_path.display()))?;
        for (path, text) in &outputs {
            fs::write(path, text).map_err(|e| format!("{}:写不了:{e}", path.display()))?;
        }
        println!(
            "dxf-export:{app} · status={} · 板件 {} 件 · 对账 FAIL {diff_fail} · 出处 {}",
            report.get("status").and_then(|s| s.as_str()).unwrap_or("?"),
            parts.len(),
            &report_hash[..12]
        );
        println!("产物:{} + {} 个 DXF", report_path.display(), outputs.len());
    }
    Ok(if ok { 0 } else { 1 })
}

fn main() -> ExitCode {
    match run() {
        Ok(0) => ExitCode::SUCCESS,
        Ok(_) => ExitCode::from(1),
        Err(err) => {
            eprintln!("dxf-export:{err}");
            ExitCode::from(2)
        }
    }
}
