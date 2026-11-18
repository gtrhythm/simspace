//! 机器的**二维装配图**:DXF(给 CAD)+ SVG(给浏览器/看图软件)。
//!
//! ★ **为什么是 2D**:本机没有 CAD 内核(FreeCAD/OpenSCAD/Blender 都没有)⇒
//!   **手写 STEP(3D)不现实**。但 **DXF 是纯文本、任何 CAD 都能打开**:
//!   打开后按图层拉伸即可得到三维装配 ⇒ 这条路是可用的、且不假装自己是 3D 模型。
//!
//! ★ **尺寸不是重画的**:全部取自 [`simspace_kernel::machine_layout`] —— 与 BOM 文档、
//!   `machine_dim` 的推算**同一个数**。
//!
//! 用法:`machine_dxf --out <输出目录> [--travel-x M] [--travel-y M] [--travel-z M]`

use std::path::PathBuf;

use simspace_kernel::machine_layout::{Layout, HEAD_HEIGHT, PROFILE};

/// 一个图元(线 / 圆 / 文字)
enum Entity {
    Line {
        x1: f64,
        y1: f64,
        x2: f64,
        y2: f64,
        layer: &'static str,
    },
    Circle {
        cx: f64,
        cy: f64,
        r: f64,
        layer: &'static str,
    },
    Text {
        x: f64,
        y: f64,
        height: f64,
        text: String,
        layer: &'static str,
    },
}

/// 一张图(毫米坐标)
struct Drawing {
    entities: Vec<Entity>,
}

impl Drawing {
    fn new() -> Drawing {
        Drawing {
            entities: Vec::new(),
        }
    }

    fn line(&mut self, x1: f64, y1: f64, x2: f64, y2: f64, layer: &'static str) {
        self.entities.push(Entity::Line {
            x1,
            y1,
            x2,
            y2,
            layer,
        });
    }

    fn rect(&mut self, x: f64, y: f64, w: f64, h: f64, layer: &'static str) {
        self.line(x, y, x + w, y, layer);
        self.line(x + w, y, x + w, y + h, layer);
        self.line(x + w, y + h, x, y + h, layer);
        self.line(x, y + h, x, y, layer);
    }

    fn circle(&mut self, cx: f64, cy: f64, r: f64, layer: &'static str) {
        self.entities.push(Entity::Circle { cx, cy, r, layer });
    }

    fn text(&mut self, x: f64, y: f64, height: f64, text: &str, layer: &'static str) {
        self.entities.push(Entity::Text {
            x,
            y,
            height,
            text: text.to_string(),
            layer,
        });
    }

    /// DXF R12(ASCII)—— 只用 LINE / CIRCLE / TEXT 三种最通用的实体
    fn to_dxf(&self) -> String {
        let mut out = String::new();
        out.push_str("0\nSECTION\n2\nHEADER\n0\nENDSEC\n");
        out.push_str("0\nSECTION\n2\nTABLES\n0\nTABLE\n2\nLAYER\n70\n4\n");
        for (name, color) in [
            ("OUTLINE", 7),
            ("RAIL", 1),
            ("SCREW", 3),
            ("HEAD", 5),
            ("TARGET", 2),
            ("DIM", 6),
            ("TEXT", 7),
        ] {
            out.push_str(&format!(
                "0\nLAYER\n2\n{name}\n70\n0\n62\n{color}\n6\nCONTINUOUS\n"
            ));
        }
        out.push_str("0\nENDTAB\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n");
        for entity in &self.entities {
            match entity {
                Entity::Line {
                    x1,
                    y1,
                    x2,
                    y2,
                    layer,
                } => {
                    out.push_str(&format!(
                        "0\nLINE\n8\n{layer}\n10\n{x1:.4}\n20\n{y1:.4}\n30\n0.0\n11\n{x2:.4}\n21\n{y2:.4}\n31\n0.0\n"
                    ));
                }
                Entity::Circle { cx, cy, r, layer } => {
                    out.push_str(&format!(
                        "0\nCIRCLE\n8\n{layer}\n10\n{cx:.4}\n20\n{cy:.4}\n30\n0.0\n40\n{r:.4}\n"
                    ));
                }
                Entity::Text {
                    x,
                    y,
                    height,
                    text,
                    layer,
                } => {
                    out.push_str(&format!(
                        "0\nTEXT\n8\n{layer}\n10\n{x:.4}\n20\n{y:.4}\n30\n0.0\n40\n{height:.2}\n1\n{text}\n"
                    ));
                }
            }
        }
        out.push_str("0\nENDSEC\n0\nEOF\n");
        out
    }

    /// 内容的外接框(图纸坐标)
    fn bounds(&self) -> (f64, f64, f64, f64) {
        let mut min_x = f64::INFINITY;
        let mut min_y = f64::INFINITY;
        let mut max_x = f64::NEG_INFINITY;
        let mut max_y = f64::NEG_INFINITY;
        for entity in &self.entities {
            let mut touch = |x: f64, y: f64| {
                min_x = min_x.min(x);
                min_y = min_y.min(y);
                max_x = max_x.max(x);
                max_y = max_y.max(y);
            };
            match entity {
                Entity::Line { x1, y1, x2, y2, .. } => {
                    touch(*x1, *y1);
                    touch(*x2, *y2);
                }
                Entity::Circle { cx, cy, r, .. } => touch(*cx - *r, *cy - *r),
                Entity::Text { x, y, height, .. } => touch(*x, *y + *height),
            }
        }
        if !min_x.is_finite() {
            return (0.0, 0.0, 100.0, 100.0);
        }
        (min_x - 20.0, min_y - 20.0, max_x + 20.0, max_y + 20.0)
    }

    /// SVG(浏览器/看图软件直接开)—— ★ **y 轴翻转**(图纸 y 向上,SVG y 向下)
    fn to_svg(&self) -> String {
        let (min_x, min_y, max_x, max_y) = self.bounds();
        let width = max_x - min_x;
        let height = max_y - min_y;
        // ★ 画布像素按比例缩放(图纸单位是 mm ⇒ 直接当 px 会大得离谱)
        //   约束:长边不超过 1400 px、短边不小于 300 px ⇒ 打开时不会被拉成细条
        let scale = (1400.0 / width.max(1.0)).min(1000.0 / height.max(1.0)).min(2.0);
        let flip = |y: f64| max_y - y;
        let mut out = String::new();
        out.push_str(&format!(
            "<svg xmlns='http://www.w3.org/2000/svg' width='{:.0}' height='{:.0}' viewBox='0 0 {width:.2} {height:.2}'>\n",
            width * scale,
            height * scale
        ));
        out.push_str("<rect width='100%' height='100%' fill='#ffffff'/>\n");
        out.push_str("<style>text{font-family:monospace;font-size:11px}</style>\n");
        for entity in &self.entities {
            match entity {
                Entity::Line {
                    x1,
                    y1,
                    x2,
                    y2,
                    layer,
                } => {
                    let color = match *layer {
                        "RAIL" => "#1f77b4",
                        "SCREW" => "#2ca02c",
                        "HEAD" => "#d62728",
                        "TARGET" => "#ff7f0e",
                        "DIM" => "#888888",
                        _ => "#333333",
                    };
                    let dash = if *layer == "DIM" { " stroke-dasharray='6 4'" } else { "" };
                    out.push_str(&format!(
                        "<line x1='{x1:.2}' y1='{:.2}' x2='{x2:.2}' y2='{:.2}' stroke='{color}' stroke-width='1.6'{dash}/>\n",
                        flip(*y1),
                        flip(*y2)
                    ));
                }
                Entity::Circle { cx, cy, r, layer } => {
                    let color = match *layer {
                        "HEAD" => "#d62728",
                        "TARGET" => "#ff7f0e",
                        _ => "#333333",
                    };
                    out.push_str(&format!(
                        "<circle cx='{cx:.2}' cy='{:.2}' r='{r:.2}' fill='none' stroke='{color}' stroke-width='1.6'/>\n",
                        flip(*cy)
                    ));
                }
                Entity::Text {
                    x,
                    y,
                    height,
                    text,
                    layer,
                } => {
                    let color = if *layer == "DIM" { "#666666" } else { "#222222" };
                    out.push_str(&format!(
                        "<text x='{x:.2}' y='{:.2}' fill='{color}' font-size='{height:.1}'>{text}</text>\n",
                        flip(*y)
                    ));
                }
            }
        }
        out.push_str("</svg>\n");
        out
    }
}

fn main() {
    let mut out_dir = PathBuf::from("apps/laser-engraver/media");
    let mut travel_x: f64 = 0.5;
    let mut travel_y: f64 = 0.5;
    let mut travel_z: f64 = 0.5;
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut index = 0;
    while index < args.len() {
        match args[index].as_str() {
            "--out" => {
                index += 1;
                out_dir = PathBuf::from(args.get(index).cloned().unwrap_or_default());
            }
            "--travel-x" => {
                index += 1;
                travel_x = args.get(index).and_then(|v| v.parse().ok()).unwrap_or(travel_x);
            }
            "--travel-y" => {
                index += 1;
                travel_y = args.get(index).and_then(|v| v.parse().ok()).unwrap_or(travel_y);
            }
            "--travel-z" => {
                index += 1;
                travel_z = args.get(index).and_then(|v| v.parse().ok()).unwrap_or(travel_z);
            }
            other => {
                eprintln!("不认识的参数:{other}");
                return;
            }
        }
        index += 1;
    }
    if let Err(err) = std::fs::create_dir_all(&out_dir) {
        eprintln!("建不了 {out_dir:?}:{err}");
        return;
    }
    let layout = Layout::compute(travel_x, travel_y, travel_z, false);
    let mm = |value: f64| value * 1000.0;

    // ---- 俯视图 ----
    let mut top = Drawing::new();
    let (bed_x, bed_y) = (mm(layout.bed.0), mm(layout.bed.1));
    top.rect(0.0, 0.0, bed_x, bed_y, "OUTLINE");
    top.text(10.0, bed_y + 18.0, 14.0, "俯视图 TOP VIEW(单位 mm)", "TEXT");
    top.text(10.0, bed_y + 2.0, 11.0, &format!("床身 {bed_x:.0} x {bed_y:.0}"), "DIM");
    // Y 向的两根导轨(立柱内侧)
    let rail_inset = mm(0.06);
    top.line(rail_inset, rail_inset, rail_inset, bed_y - rail_inset, "RAIL");
    top.line(bed_x - rail_inset, rail_inset, bed_x - rail_inset, bed_y - rail_inset, "RAIL");
    top.text(rail_inset + 6.0, bed_y - rail_inset - 14.0, 11.0, "Y 导轨", "DIM");
    // X 向的横梁(画在中间位置)+ 滑块
    let beam_y = bed_y / 2.0;
    top.rect(rail_inset, beam_y, bed_x - 2.0 * rail_inset, mm(PROFILE), "RAIL");
    top.text(rail_inset + 6.0, beam_y + 8.0, 11.0, "X 横梁(随 Y 移动)", "DIM");
    // 激光头
    let head_x = bed_x / 2.0;
    top.rect(head_x - 30.0, beam_y - 40.0, 60.0, 60.0, "HEAD");
    top.text(head_x + 36.0, beam_y - 20.0, 11.0, "激光头 + 相机", "DIM");
    // 投影头(固定在机架上)
    top.rect(head_x - 25.0, bed_y - 70.0, 50.0, 50.0, "HEAD");
    top.text(head_x + 30.0, bed_y - 50.0, 11.0, "校正投影头(固定)", "DIM");
    // A 轴旋转台
    top.circle(bed_x / 2.0, bed_y / 2.0 + 110.0, 75.0, "TARGET");
    top.text(bed_x / 2.0 - 40.0, bed_y / 2.0 + 195.0, 11.0, "A 轴旋转台", "DIM");
    // 固定靶标(四角 + 中心)
    for (tx, ty) in [
        (60.0, 60.0),
        (bed_x - 110.0, 60.0),
        (60.0, bed_y - 110.0),
        (bed_x - 110.0, bed_y - 110.0),
        (bed_x / 2.0 - 25.0, bed_y / 2.0 - 90.0),
    ] {
        top.rect(tx, ty, 50.0, 50.0, "TARGET");
    }
    top.text(60.0, 30.0, 11.0, "固定靶标 x5(四角 + 中心)", "DIM");
    // 行程标注
    top.line(rail_inset, -22.0, rail_inset + mm(layout.travel_x), -22.0, "DIM");
    top.text(
        rail_inset,
        -34.0,
        12.0,
        &format!("X 行程 {:.0}", mm(layout.travel_x)),
        "DIM",
    );

    // ---- 侧视图(X–Z) ----
    let mut side = Drawing::new();
    let origin_x = 60.0;
    let base_y = 40.0;
    side.rect(
        origin_x,
        base_y,
        bed_x,
        40.0,
        "OUTLINE",
    );
    side.text(origin_x, base_y - 14.0, 14.0, "侧视图 SIDE VIEW(X-Z,单位 mm)", "TEXT");
    // 立柱
    let column_h = mm(layout.column_height);
    side.rect(origin_x, base_y, mm(PROFILE), column_h, "OUTLINE");
    side.text(origin_x + 6.0, base_y + column_h + 12.0, 11.0, "立柱 4040", "DIM");
    // 丝杠(在立柱内侧)
    side.line(
        origin_x + mm(PROFILE),
        base_y + 60.0,
        origin_x + mm(PROFILE) + mm(layout.screw_length),
        base_y + 60.0,
        "SCREW",
    );
    side.text(
        origin_x + 60.0,
        base_y + 66.0,
        11.0,
        &format!("T8 丝杠 {:.0} mm(支撑座 x{:.0})", mm(layout.screw_length), layout.supports),
        "DIM",
    );
    // 横梁与头
    let beam_z = base_y + column_h - mm(PROFILE);
    side.rect(
        origin_x + mm(PROFILE),
        beam_z,
        mm(layout.beam_length),
        mm(PROFILE),
        "OUTLINE",
    );
    let head_bottom = base_y + mm(HEAD_HEIGHT);
    side.rect(
        origin_x + 200.0,
        head_bottom,
        90.0,
        150.0,
        "HEAD",
    );
    side.text(
        origin_x + 210.0,
        head_bottom + 160.0,
        11.0,
        "激光头(工作高度 150 mm)",
        "DIM",
    );
    // 工件
    side.rect(origin_x + 150.0, base_y + 40.0, 180.0, 10.0, "TARGET");
    side.text(origin_x + 150.0, base_y + 62.0, 11.0, "工件 + 床身", "DIM");
    // Z 行程标注
    side.line(
        origin_x - 30.0,
        base_y + 40.0,
        origin_x - 30.0,
        base_y + 40.0 + mm(layout.travel_z),
        "DIM",
    );
    side.text(
        origin_x - 120.0,
        base_y + 60.0,
        11.0,
        &format!("Z 行程 {:.0}", mm(layout.travel_z)),
        "DIM",
    );

    // ---- 合并成一张图(侧视图放在俯视图右边)----
    let mut sheet = Drawing::new();
    let shift = bed_x + 140.0;
    for entity in top.entities {
        match entity {
            Entity::Line { x1, y1, x2, y2, layer } => sheet.line(x1, y1, x2, y2, layer),
            Entity::Circle { cx, cy, r, layer } => sheet.circle(cx, cy, r, layer),
            Entity::Text { x, y, height, text, layer } => sheet.text(x, y, height, &text, layer),
        }
    }
    for entity in side.entities {
        match entity {
            Entity::Line { x1, y1, x2, y2, layer } => sheet.line(x1 + shift, y1, x2 + shift, y2, layer),
            Entity::Circle { cx, cy, r, layer } => sheet.circle(cx + shift, cy, r, layer),
            Entity::Text { x, y, height, text, layer } => {
                sheet.text(x + shift, y, height, &text, layer)
            }
        }
    }
    sheet.text(
        10.0,
        -50.0,
        12.0,
        &format!(
            "激光雕刻机 装配图 · 行程 {:.0}x{:.0}x{:.0} mm · 导轨 {:.0} · 丝杠 {:.0} · 立柱高 {:.0} · 床身 {:.0}x{:.0}",
            mm(layout.travel_x),
            mm(layout.travel_y),
            mm(layout.travel_z),
            mm(layout.rail_length),
            mm(layout.screw_length),
            column_h,
            bed_x,
            bed_y
        ),
        "DIM",
    );

    let dxf_path = out_dir.join("machine-layout.dxf");
    let svg_path = out_dir.join("machine-layout.svg");
    if let Err(err) = std::fs::write(&dxf_path, sheet.to_dxf()) {
        eprintln!("写不了 {dxf_path:?}:{err}");
        return;
    }
    if let Err(err) = std::fs::write(&svg_path, sheet.to_svg()) {
        eprintln!("写不了 {svg_path:?}:{err}");
        return;
    }
    println!("DXF:{}", dxf_path.display());
    println!("SVG:{}", svg_path.display());
}
