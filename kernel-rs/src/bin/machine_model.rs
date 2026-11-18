//! 机器的**三维示意装配模型**:STL(网格)+ OBJ + 等轴 SVG 预览。
//!
//! ★ **为什么不是 STEP**:本机没有 CAD 内核(FreeCAD/OpenSCAD/Blender/OpenCascade 都没有)
//!   ⇒ 手写一个几何正确的 STEP(B-Rep)不现实、也不该假装能做到。
//!   **STL / OBJ 是三角网格格式**:任何 CAD 与 3D 软件都能打开、能测量、能打印切片,
//!   而它们的语义只承诺"外形",不承诺"设计意图"—— 这正好符合本项目的纪律
//!   (**几何全部外置**:框架不背书几何正确性,见 ADR-0031/0034)。
//!
//! ★ **尺寸不是重画的**:全部取自 [`simspace_kernel::machine_layout`] —— 与 BOM 文档、
//!   `machine_dim` 的推算、DXF/SVG 装配图**同一个数**。
//!
//! 用法:`machine_model --out <输出目录> [--travel-x M] [--travel-y M] [--travel-z M]`

use std::path::PathBuf;

use simspace_kernel::machine_layout::{Layout, HEAD_HEIGHT, PROFILE};

/// 一个零件:轴对齐长方体 / 圆柱(底面圆心 + 半径 + 高)
enum Shape {
    Box {
        x0: f64,
        y0: f64,
        z0: f64,
        x1: f64,
        y1: f64,
        z1: f64,
    },
    Cyl {
        cx: f64,
        cy: f64,
        z0: f64,
        z1: f64,
        r: f64,
    },
}

/// 一个零件(名字 + 颜色 + 几何)
struct Part {
    name: &'static str,
    color: (u8, u8, u8),
    shape: Shape,
}

impl Part {
    /// 三角化(给 STL / OBJ)
    fn triangles(&self) -> Vec<[f64; 9]> {
        match &self.shape {
            Shape::Box {
                x0,
                y0,
                z0,
                x1,
                y1,
                z1,
            } => {
                // 8 个角
                let p = |i: usize| -> [f64; 3] {
                    match i {
                        0 => [*x0, *y0, *z0],
                        1 => [*x1, *y0, *z0],
                        2 => [*x1, *y1, *z0],
                        3 => [*x0, *y1, *z0],
                        4 => [*x0, *y0, *z1],
                        5 => [*x1, *y0, *z1],
                        6 => [*x1, *y1, *z1],
                        _ => [*x0, *y1, *z1],
                    }
                };
                // 6 个面(逆时针,法线朝外)
                let faces = [
                    [0, 3, 2, 1], // 底
                    [4, 5, 6, 7], // 顶
                    [0, 1, 5, 4], // 前(y0)
                    [1, 2, 6, 5], // 右(x1)
                    [2, 3, 7, 6], // 后(y1)
                    [3, 0, 4, 7], // 左(x0)
                ];
                let mut out = Vec::with_capacity(12);
                for f in faces {
                    let (a, b, c, d) = (p(f[0]), p(f[1]), p(f[2]), p(f[3]));
                    let mut quad = |a: [f64; 3], b: [f64; 3], c: [f64; 3]| {
                        out.push([
                            a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2],
                        ]);
                    };
                    quad(a, b, c);
                    quad(a, c, d);
                }
                out
            }
            Shape::Cyl { cx, cy, z0, z1, r } => {
                let n = 24usize;
                let mut out = Vec::new();
                let at = |k: usize| {
                    let a = 2.0 * std::f64::consts::PI * (k as f64) / (n as f64);
                    (*cx + r * a.cos(), *cy + r * a.sin())
                };
                for k in 0..n {
                    let (x0, y0) = at(k);
                    let (x1, y1) = at((k + 1) % n);
                    // 侧面两个三角形
                    out.push([x0, y0, *z0, x1, y1, *z0, x1, y1, *z1]);
                    out.push([x0, y0, *z0, x1, y1, *z1, x0, y0, *z1]);
                    // 顶面扇形
                    out.push([*cx, *cy, *z1, x0, y0, *z1, x1, y1, *z1]);
                    // 底面扇形
                    out.push([*cx, *cy, *z0, x1, y1, *z0, x0, y0, *z0]);
                }
                out
            }
        }
    }

    /// 线框边(给等轴 SVG)
    fn edges(&self) -> Vec<([f64; 3], [f64; 3])> {
        match &self.shape {
            Shape::Box {
                x0,
                y0,
                z0,
                x1,
                y1,
                z1,
            } => {
                let p = |i: usize| -> [f64; 3] {
                    match i {
                        0 => [*x0, *y0, *z0],
                        1 => [*x1, *y0, *z0],
                        2 => [*x1, *y1, *z0],
                        3 => [*x0, *y1, *z0],
                        4 => [*x0, *y0, *z1],
                        5 => [*x1, *y0, *z1],
                        6 => [*x1, *y1, *z1],
                        _ => [*x0, *y1, *z1],
                    }
                };
                let edges = [
                    (0, 1),
                    (1, 2),
                    (2, 3),
                    (3, 0),
                    (4, 5),
                    (5, 6),
                    (6, 7),
                    (7, 4),
                    (0, 4),
                    (1, 5),
                    (2, 6),
                    (3, 7),
                ];
                edges.iter().map(|(a, b)| (p(*a), p(*b))).collect()
            }
            Shape::Cyl { cx, cy, z0, z1, r } => {
                let n = 24usize;
                let at = |k: usize| {
                    let a = 2.0 * std::f64::consts::PI * (k as f64) / (n as f64);
                    [*cx + r * a.cos(), *cy + r * a.sin(), *z0]
                };
                let top = |k: usize| {
                    let a = 2.0 * std::f64::consts::PI * (k as f64) / (n as f64);
                    [*cx + r * a.cos(), *cy + r * a.sin(), *z1]
                };
                let mut out = Vec::new();
                for k in 0..n {
                    out.push((at(k), at((k + 1) % n)));
                    out.push((top(k), top((k + 1) % n)));
                    out.push((at(k), top(k)));
                }
                out
            }
        }
    }
}

/// 按行程算出一台机器的全部零件(单位:米)
fn build_parts(layout: &Layout) -> Vec<Part> {
    let bed_x = layout.bed.0;
    let bed_y = layout.bed.1;
    let column_h = layout.column_height;
    let p = PROFILE;
    let parts = vec![
        // 底板(床身)
        Part {
            name: "bed",
            color: (0x9e, 0x9e, 0x9e),
            shape: Shape::Box {
                x0: 0.0,
                y0: 0.0,
                z0: 0.0,
                x1: bed_x,
                y1: bed_y,
                z1: 0.02,
            },
        },
        // 两根立柱(X 两端)
        Part {
            name: "column_left",
            color: (0x6f, 0x8f, 0xa8),
            shape: Shape::Box {
                x0: 0.0,
                y0: 0.0,
                z0: 0.02,
                x1: p,
                y1: bed_y,
                z1: 0.02 + column_h,
            },
        },
        Part {
            name: "column_right",
            color: (0x6f, 0x8f, 0xa8),
            shape: Shape::Box {
                x0: bed_x - p,
                y0: 0.0,
                z0: 0.02,
                x1: bed_x,
                y1: bed_y,
                z1: 0.02 + column_h,
            },
        },
        // Y 向导轨(装在立柱内侧)
        Part {
            name: "y_rail_left",
            color: (0x1f, 0x77, 0xb4),
            shape: Shape::Box {
                x0: p,
                y0: 0.0,
                z0: 0.02 + column_h - 0.12,
                x1: p + 0.03,
                y1: layout.rail_length,
                z1: 0.02 + column_h - 0.09,
            },
        },
        Part {
            name: "y_rail_right",
            color: (0x1f, 0x77, 0xb4),
            shape: Shape::Box {
                x0: bed_x - p - 0.03,
                y0: 0.0,
                z0: 0.02 + column_h - 0.12,
                x1: bed_x - p,
                y1: layout.rail_length,
                z1: 0.02 + column_h - 0.09,
            },
        },
        // X 横梁(随 Y 移动)
        Part {
            name: "x_beam",
            color: (0x1f, 0x77, 0xb4),
            shape: Shape::Box {
                x0: p,
                y0: bed_y / 2.0 - p / 2.0,
                z0: 0.02 + column_h - 0.12,
                x1: bed_x - p,
                y1: bed_y / 2.0 + p / 2.0,
                z1: 0.02 + column_h - 0.09,
            },
        },
        // X 导轨(装在横梁上,沿 X)
        Part {
            name: "x_rail_a",
            color: (0x1f, 0x77, 0xb4),
            shape: Shape::Box {
                x0: p,
                y0: bed_y / 2.0 - 0.035,
                z0: 0.02 + column_h - 0.09,
                x1: bed_x - p,
                y1: bed_y / 2.0 - 0.005,
                z1: 0.02 + column_h - 0.06,
            },
        },
        Part {
            name: "x_rail_b",
            color: (0x1f, 0x77, 0xb4),
            shape: Shape::Box {
                x0: p,
                y0: bed_y / 2.0 + 0.005,
                z0: 0.02 + column_h - 0.09,
                x1: bed_x - p,
                y1: bed_y / 2.0 + 0.035,
                z1: 0.02 + column_h - 0.06,
            },
        },
        // Z 立板(把滑块与头连起来)
        Part {
            name: "z_mast",
            color: (0x8a, 0x8a, 0x8a),
            shape: Shape::Box {
                x0: bed_x / 2.0 - 0.02,
                y0: bed_y / 2.0 - 0.06,
                z0: HEAD_HEIGHT + 0.15,
                x1: bed_x / 2.0 + 0.02,
                y1: bed_y / 2.0 + 0.06,
                z1: 0.02 + column_h + 0.16,
            },
        },
        // X 丝杠(沿 X,画在横梁下方)
        Part {
            name: "x_screw",
            color: (0x2c, 0xa0, 0x2c),
            shape: Shape::Box {
                x0: p,
                y0: bed_y / 2.0 - 0.004,
                z0: 0.02 + column_h - 0.16,
                x1: bed_x - p,
                y1: bed_y / 2.0 + 0.004,
                z1: 0.02 + column_h - 0.152,
            },
        },
        // Y 丝杠(沿 Y,装在立柱内侧)
        Part {
            name: "y_screw",
            color: (0x2c, 0xa0, 0x2c),
            shape: Shape::Box {
                x0: bed_x - p - 0.03,
                y0: 0.0,
                z0: 0.02 + column_h - 0.085,
                x1: bed_x - p,
                y1: layout.rail_length,
                z1: 0.02 + column_h - 0.077,
            },
        },
        // Z 组件(挂在横梁上)
        Part {
            name: "z_carriage",
            color: (0x8a, 0x8a, 0x8a),
            shape: Shape::Box {
                x0: bed_x / 2.0 - 0.05,
                y0: bed_y / 2.0 - p / 2.0,
                z0: 0.02 + column_h - 0.12,
                x1: bed_x / 2.0 + 0.05,
                y1: bed_y / 2.0 + p / 2.0,
                z1: 0.02 + column_h + 0.16,
            },
        },
        // 激光头
        Part {
            name: "laser_head",
            color: (0xd6, 0x27, 0x28),
            shape: Shape::Box {
                x0: bed_x / 2.0 - 0.045,
                y0: bed_y / 2.0 - 0.045,
                z0: HEAD_HEIGHT,
                z1: HEAD_HEIGHT + 0.15,
                x1: bed_x / 2.0 + 0.045,
                y1: bed_y / 2.0 + 0.045,
            },
        },
        // 相机(装在头上,偏 X 方向)
        Part {
            name: "camera",
            color: (0xff, 0x7f, 0x0e),
            shape: Shape::Box {
                x0: bed_x / 2.0 + 0.05,
                y0: bed_y / 2.0 - 0.03,
                z0: HEAD_HEIGHT + 0.02,
                x1: bed_x / 2.0 + 0.09,
                y1: bed_y / 2.0 + 0.03,
                z1: HEAD_HEIGHT + 0.08,
            },
        },
        // 校正投影头(固定在机架后侧,不随头动)
        Part {
            name: "projector",
            color: (0x94, 0x67, 0xbd),
            shape: Shape::Box {
                x0: bed_x / 2.0 - 0.025,
                y0: bed_y - 0.09,
                z0: 0.02 + column_h - 0.12,
                x1: bed_x / 2.0 + 0.025,
                y1: bed_y - 0.04,
                z1: 0.02 + column_h - 0.02,
            },
        },
        // A 轴旋转台
        Part {
            name: "rotary_table",
            color: (0xff, 0x7f, 0x0e),
            shape: Shape::Cyl {
                cx: bed_x / 2.0,
                cy: bed_y / 2.0,
                z0: 0.02,
                z1: 0.02 + 0.03,
                r: 0.075,
            },
        },
    ];
    parts
}

/// 写二进制 STL
fn write_stl(path: &std::path::Path, parts: &[Part]) -> std::io::Result<usize> {
    let mut tris: Vec<[f64; 9]> = Vec::new();
    for part in parts {
        tris.extend(part.triangles());
    }
    let mut buf: Vec<u8> = Vec::with_capacity(84 + tris.len() * 50);
    buf.extend_from_slice(&[0u8; 80]); // 头(不用)
    buf.extend_from_slice(&(tris.len() as u32).to_le_bytes());
    for t in &tris {
        // 法线(面法线,单位化)
        let ux = t[3] - t[0];
        let uy = t[4] - t[1];
        let uz = t[5] - t[2];
        let vx = t[6] - t[0];
        let vy = t[7] - t[1];
        let vz = t[8] - t[2];
        let nx = uy * vz - uz * vy;
        let ny = uz * vx - ux * vz;
        let nz = ux * vy - uy * vx;
        let len = (nx * nx + ny * ny + nz * nz).sqrt();
        if len > 0.0 {
            // ★ STL 的法线是 **f32**(4 字节);写成 f64 会让文件格式不合法
            buf.extend_from_slice(&((nx / len) as f32).to_le_bytes());
            buf.extend_from_slice(&((ny / len) as f32).to_le_bytes());
            buf.extend_from_slice(&((nz / len) as f32).to_le_bytes());
        } else {
            buf.extend_from_slice(&[0u8; 12]);
        }
        for k in 0..3 {
            for c in 0..3 {
                buf.extend_from_slice(&(t[k * 3 + c] as f32).to_le_bytes());
            }
        }
        buf.extend_from_slice(&[0u8; 2]); // 属性字节
    }
    std::fs::write(path, buf)?;
    Ok(tris.len())
}

/// 写 OBJ(每个三角形三个顶点,不共享)
fn write_obj(path: &std::path::Path, parts: &[Part]) -> std::io::Result<usize> {
    let mut out = String::new();
    out.push_str("# 激光雕刻机 · 示意装配模型(单位:米)\n");
    out.push_str("# 由 kernel-rs/src/bin/machine_model.rs 生成;尺寸来自 machine_layout\n");
    let mut faces = 0usize;
    for part in parts {
        out.push_str(&format!("o {}\n", part.name));
        for t in part.triangles() {
            for k in 0..3 {
                out.push_str(&format!(
                    "v {:.6} {:.6} {:.6}\n",
                    t[k * 3],
                    t[k * 3 + 1],
                    t[k * 3 + 2]
                ));
            }
            faces += 1;
            out.push_str(&format!("f {} {} {}\n", faces * 3 - 2, faces * 3 - 1, faces * 3));
        }
    }
    std::fs::write(path, out)?;
    Ok(faces)
}

/// 等轴测 SVG 预览(线框)
fn write_iso_svg(path: &std::path::Path, parts: &[Part], layout: &Layout) -> std::io::Result<()> {
    let cos30 = 0.866_025_4_f64;
    let sin30 = 0.5_f64;
    let project = |x: f64, y: f64, z: f64| -> (f64, f64) {
        ((x - y) * cos30, (x + y) * sin30 - z)
    };
    // 先算范围
    let mut min_x = f64::INFINITY;
    let mut max_x = f64::NEG_INFINITY;
    let mut min_y = f64::INFINITY;
    let mut max_y = f64::NEG_INFINITY;
    for part in parts {
        for (a, b) in part.edges() {
            for p in [a, b] {
                let (sx, sy) = project(p[0], p[1], p[2]);
                min_x = min_x.min(sx);
                max_x = max_x.max(sx);
                min_y = min_y.min(sy);
                max_y = max_y.max(sy);
            }
        }
    }
    let pad = 0.06;
    let (w, h) = (max_x - min_x, max_y - min_y);
    let scale = (1400.0 / w.max(1e-6)).min(950.0 / h.max(1e-6));
    let off_x = (1400.0 - w * scale) / 2.0;
    let off_y = (950.0 - h * scale) / 2.0;
    let map = |x: f64, y: f64, z: f64| -> (f64, f64) {
        let (sx, sy) = project(x, y, z);
        // ★ sy 越小越高(z 越大 sy 越小)⇒ 屏幕上 y = (sy - min_y) * scale
        (off_x + (sx - min_x) * scale, off_y + (sy - min_y) * scale)
    };
    let mut out = String::new();
    out.push_str("<svg xmlns='http://www.w3.org/2000/svg' width='1400' height='950' viewBox='0 0 1400 950'>\n");
    out.push_str("<rect width='100%' height='100%' fill='#ffffff'/>\n");
    out.push_str("<style>text{font-family:monospace;font-size:15px}</style>\n");
    for part in parts {
        let color = format!("#{:02x}{:02x}{:02x}", part.color.0, part.color.1, part.color.2);
        for (a, b) in part.edges() {
            let (x1, y1) = map(a[0], a[1], a[2]);
            let (x2, y2) = map(b[0], b[1], b[2]);
            out.push_str(&format!(
                "<line x1='{x1:.1}' y1='{y1:.1}' x2='{x2:.1}' y2='{y2:.1}' stroke='{color}' stroke-width='1.4'/>\n"
            ));
        }
    }
    // 标注
    let legend = [
        ("床身 / 立柱", (0x6f, 0x8f, 0xa8)),
        ("导轨 / 横梁", (0x1f, 0x77, 0xb4)),
        ("丝杠", (0x2c, 0xa0, 0x2c)),
        ("激光头", (0xd6, 0x27, 0x28)),
        ("相机 / 旋转台", (0xff, 0x7f, 0x0e)),
        ("校正投影头(固定)", (0x94, 0x67, 0xbd)),
    ];
    for (index, (name, color)) in legend.iter().enumerate() {
        let y = 30.0 + index as f64 * 24.0;
        let hex = format!("#{:02x}{:02x}{:02x}", color.0, color.1, color.2);
        out.push_str(&format!(
            "<rect x='30' y='{:.0}' width='16' height='16' fill='{hex}'/>\n<text x='54' y='{:.0}' fill='#222'>{name}</text>\n",
            y - 12.0,
            y
        ));
    }
    out.push_str(&format!(
        "<text x='30' y='920' fill='#222'>激光雕刻机 · 示意装配(等轴测) · 行程 {:.0}×{:.0}×{:.0} mm · 立柱高 {:.0} mm · 导轨 {:.0} mm · 丝杠 {:.0} mm</text>\n",
        layout.travel_x * 1000.0,
        layout.travel_y * 1000.0,
        layout.travel_z * 1000.0,
        layout.column_height * 1000.0,
        layout.rail_length * 1000.0,
        layout.screw_length * 1000.0
    ));
    out.push_str("</svg>\n");
    std::fs::write(path, out)?;
    Ok(())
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
    let parts = build_parts(&layout);

    let stl_path = out_dir.join("machine-model.stl");
    let obj_path = out_dir.join("machine-model.obj");
    let svg_path = out_dir.join("machine-model.svg");
    match write_stl(&stl_path, &parts) {
        Ok(tris) => println!("STL:{} ({tris} 个三角面)", stl_path.display()),
        Err(err) => {
            eprintln!("写不了 {stl_path:?}:{err}");
            return;
        }
    }
    match write_obj(&obj_path, &parts) {
        Ok(faces) => println!("OBJ:{} ({faces} 个面)", obj_path.display()),
        Err(err) => {
            eprintln!("写不了 {obj_path:?}:{err}");
            return;
        }
    }
    if let Err(err) = write_iso_svg(&svg_path, &parts, &layout) {
        eprintln!("写不了 {svg_path:?}:{err}");
        return;
    }
    println!("SVG:{}", svg_path.display());
}
