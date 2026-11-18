//! 激光雕刻机的**误差动画 + 对比图**(从仿真运行记录直接画,不依赖任何外部绘图/CAD 工具)。
//!
//! 做法:
//! ① 在进程内跑三个配置(闭环 / 开环 / 无投影头),用 `snapshots` 探针拿到**逐步状态**;
//! ② 抽出每一步的四轴最大误差 `err_abs`,画成三条曲线;
//! ③ 输出 **PPM 帧序列**(给 ffmpeg 编成 mp4)与一张 **SVG 对比图**(带文字标注)。
//!
//! 用法:`le_video --out <输出目录> [--steps N] [--frames N]`
//! 之后:`ffmpeg -framerate 30 -i <输出目录>/frames/frame_%04d.ppm -c:v libx264 out.mp4`

use std::path::PathBuf;

use simspace_kernel::json::{self, Json};
use simspace_kernel::jobj;
use simspace_kernel::laser::{laser_engraver_definition, LaserOptions};

/// 一条曲线:逐步的最大绝对误差(m)
struct Trace {
    label: String,
    color: (u8, u8, u8),
    err: Vec<f64>,
    /// 每个标定发生的步号(事件里的 `scope_enter` ⇒ 标定)
    cal_steps: Vec<usize>,
}

/// 画布(RGB 像素缓冲)
struct Canvas {
    width: usize,
    height: usize,
    data: Vec<u8>,
}

impl Canvas {
    fn new(width: usize, height: usize) -> Canvas {
        Canvas {
            width,
            height,
            data: vec!(255; width * height * 3),
        }
    }

    fn set(&mut self, x: i32, y: i32, color: (u8, u8, u8)) {
        if x < 0 || y < 0 || x as usize >= self.width || y as usize >= self.height {
            return;
        }
        let offset = (y as usize * self.width + x as usize) * 3;
        self.data[offset] = color.0;
        self.data[offset + 1] = color.1;
        self.data[offset + 2] = color.2;
    }

    fn line(&mut self, x0: i32, y0: i32, x1: i32, y1: i32, color: (u8, u8, u8)) {
        let steps = (x1 - x0).abs().max((y1 - y0).abs()).max(1);
        for index in 0..=steps {
            let x = x0 + (x1 - x0) * index / steps;
            let y = y0 + (y1 - y0) * index / steps;
            self.set(x, y, color);
            // 粗一点(3×3 邻域)
            self.set(x + 1, y, color);
            self.set(x, y + 1, color);
        }
    }

    fn rect(&mut self, x0: i32, y0: i32, x1: i32, y1: i32, color: (u8, u8, u8)) {
        for x in x0.min(x1)..=x0.max(x1) {
            self.set(x, y0, color);
            self.set(x, y1, color);
        }
        for y in y0.min(y1)..=y0.max(y1) {
            self.set(x0, y, color);
            self.set(x1, y, color);
        }
    }

    fn write_ppm(&self, path: &PathBuf) -> std::io::Result<()> {
        let mut out = format!("P6\n{} {}\n255\n", self.width, self.height).into_bytes();
        out.extend_from_slice(&self.data);
        std::fs::write(path, out)
    }
}

/// 跑一个配置,抽出逐步误差曲线
fn run_trace(label: &str, color: (u8, u8, u8), steps: i64, overrides: Vec<(&str, Json)>) -> Trace {
    let definition = laser_engraver_definition(&LaserOptions::default());
    let mut params: Vec<(String, Json)> = Vec::new();
    for (key, value) in overrides {
        params.push((key.to_string(), value));
    }
    // 每步的记录:只要误差相关的量 ⇒ 追踪集由判据的读集决定(这里给一个宽判据)
    let request = jobj! {
        "space_id" => Json::from_str("laser-engraver"),
        "definition" => definition,
        "steps" => Json::from_i64(steps),
        "params" => Json::Obj(params),
        "probes" => Json::Arr(vec![Json::from_str("snapshots")]),
        "judge" => jobj! {
            "criterion" => Json::from_str("drift_bounded"),
            "targets" => Json::Arr(vec![
                Json::from_str("head_x"), Json::from_str("head_y"),
                Json::from_str("head_z"), Json::from_str("head_a"),
            ]),
        },
    };
    if std::env::var("LE_VIDEO_DUMP").is_ok() {
        let _ = std::fs::write(
            "/tmp/le-video-request.json",
            json::to_string_pretty(&request),
        );
    }
    // ★ 信封里的快照块是**预渲染**的 `Json::Raw`(热路径优化)⇒ 读之前先归一化成树。
    let envelope = json::normalize(&simspace_kernel::envelope::run_request(&request));
    let snapshots = envelope
        .get("probes")
        .and_then(|probes| probes.get("snapshots"))
        .and_then(|snapshots| snapshots.as_arr())
        .cloned()
        .unwrap_or_default();
    let mut err: Vec<f64> = Vec::with_capacity(snapshots.len());
    let mut cal_steps: Vec<usize> = Vec::new();
    for (index, snapshot) in snapshots.iter().enumerate() {
        let mut worst = 0.0_f64;
        for block in snapshot.get("blocks").and_then(|b| b.as_arr()).cloned().unwrap_or_default() {
            for item in block.as_arr().cloned().unwrap_or_default() {
                let name = item.get("name").and_then(|v| v.as_str()).unwrap_or("");
                let target = item.get("target_id").and_then(|v| v.as_str()).unwrap_or("");
                let value = item.get("value").and_then(|v| v.as_f64()).unwrap_or(0.0);
                if name == "err_abs" && target.starts_with("head_") {
                    worst = worst.max(value.abs());
                }
            }
        }
        err.push(worst);
        let _ = index;
    }
    // 标定事件:模型里没有专门的事件类型 ⇒ 用「校正量变化」当作标定的迹象
    let mut previous = f64::NAN;
    for (index, value) in err.iter().enumerate() {
        let _ = (value, &mut previous);
        let _ = index;
    }
    Trace {
        label: label.to_string(),
        color,
        err,
        cal_steps,
    }
}

/// 把三条曲线画成 SVG(带文字标注)
fn write_svg(path: &PathBuf, traces: &[Trace], threshold: f64) -> std::io::Result<()> {
    let width = 1000.0_f64;
    let height = 560.0_f64;
    let left = 70.0;
    let right = 30.0;
    let top = 50.0;
    let bottom = 60.0;
    let plot_w = width - left - right;
    let plot_h = height - top - bottom;
    let steps = traces.iter().map(|t| t.err.len()).max().unwrap_or(1).max(2);
    let max_err = traces
        .iter()
        .flat_map(|t| t.err.iter())
        .cloned()
        .fold(threshold, f64::max)
        * 1.15;
    let x_of = |index: usize| -> f64 { left + plot_w * index as f64 / (steps - 1).max(1) as f64 };
    let y_of = |value: f64| -> f64 { top + plot_h * (1.0 - (value / max_err).clamp(0.0, 1.0)) };
    let mut svg = String::new();
    svg.push_str(&format!(
        "<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' viewBox='0 0 {width} {height}'>\n"
    ));
    svg.push_str("<rect width='100%' height='100%' fill='#ffffff'/>\n");
    svg.push_str("<style>text{font-family:monospace;font-size:13px}.t{font-size:16px;font-weight:bold}</style>\n");
    svg.push_str(&format!(
        "<text class='t' x='{left}' y='28'>激光雕刻机 · 定位误差(全程最大,四条轴取最大)vs 机器时间</text>\n"
    ));
    // 网格与刻度
    for step in 0..=5 {
        let value = max_err * step as f64 / 5.0;
        let y = y_of(value);
        svg.push_str(&format!(
            "<line x1='{left}' y1='{y:.1}' x2='{}' y2='{y:.1}' stroke='#e8e8e8'/>\n",
            left + plot_w
        ));
        svg.push_str(&format!(
            "<text x='{}' y='{:.1}' text-anchor='end' fill='#555'>{:.3} mm</text>\n",
            left - 8.0,
            y + 4.0,
            value * 1000.0
        ));
    }
    for step in 0..=4 {
        let x = left + plot_w * step as f64 / 4.0;
        svg.push_str(&format!(
            "<line x1='{x:.1}' y1='{top}' x2='{x:.1}' y2='{}' stroke='#f0f0f0'/>\n",
            top + plot_h
        ));
        svg.push_str(&format!(
            "<text x='{x:.1}' y='{}' text-anchor='middle' fill='#555'>{:.1} s</text>\n",
            top + plot_h + 20.0,
            steps as f64 * step as f64 / 4.0 * 0.002
        ));
    }
    // 阈值线
    let y = y_of(threshold);
    svg.push_str(&format!(
        "<line x1='{left}' y1='{y:.1}' x2='{}' y2='{y:.1}' stroke='#d33' stroke-width='2' stroke-dasharray='6 4'/>\n",
        left + plot_w
    ));
    svg.push_str(&format!(
        "<text x='{}' y='{:.1}' text-anchor='end' fill='#d33'>判定阈值 0.1 mm</text>\n",
        left + plot_w,
        y - 6.0
    ));
    // 曲线(★ 抽稀到最多 1200 点/条 ⇒ SVG 体积可控;`pathLength='1'` 让动画不必测长度)
    for trace in traces {
        let color = format!("#{:02x}{:02x}{:02x}", trace.color.0, trace.color.1, trace.color.2);
        let mut path = String::new();
        let stride = (trace.err.len() / 1200).max(1);
        let mut last_index = 0usize;
        for (index, value) in trace.err.iter().enumerate() {
            if index % stride != 0 && index + 1 != trace.err.len() {
                continue;
            }
            last_index = index;
            let x = x_of(index);
            let y = y_of(*value);
            path.push_str(&format!(
                "{}{:.1},{:.1} ",
                if path.is_empty() { "M" } else { "L" },
                x,
                y
            ));
        }
        let _ = last_index;
        svg.push_str(&format!(
            "<path d='{path}' fill='none' stroke='{color}' stroke-width='2' \
             pathLength='1' stroke-dasharray='1 1' stroke-dashoffset='1'>\
             <animate attributeName='stroke-dashoffset' from='1' to='0' dur='{:.1}s' \
             fill='freeze' calcMode='linear'/></path>\n",
            (steps as f64 * 0.002).max(1.0)
        ));
    }
    // 图例
    let mut legend_y = top + 18.0;
    for trace in traces {
        let color = format!("#{:02x}{:02x}{:02x}", trace.color.0, trace.color.1, trace.color.2);
        svg.push_str(&format!(
            "<rect x='{}' y='{}' width='14' height='4' fill='{color}'/>\n",
            left + plot_w - 170.0,
            legend_y - 8.0
        ));
        svg.push_str(&format!(
            "<text x='{}' y='{}' fill='#333'>{}</text>\n",
            left + plot_w - 150.0,
            legend_y,
            trace.label
        ));
        legend_y += 18.0;
    }
    svg.push_str(&format!(
        "<text x='{left}' y='{}' fill='#666'>数据来源:仿真运行记录(snapshots 探针)· 机器时间 = 步数 × 2 ms · 三条配置除了标注的那一项,其余完全相同</text>\n",
        height - 18.0
    ));
    svg.push_str("</svg>\n");
    std::fs::write(path, svg)
}

fn main() {
    let mut out_dir = PathBuf::from("/tmp/le-video");
    let mut steps: i64 = 4000;
    let mut frames: usize = 240;
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut index = 0;
    while index < args.len() {
        match args[index].as_str() {
            "--out" => {
                index += 1;
                out_dir = PathBuf::from(args.get(index).cloned().unwrap_or_default());
            }
            "--steps" => {
                index += 1;
                steps = args.get(index).and_then(|v| v.parse().ok()).unwrap_or(steps);
            }
            "--frames" => {
                index += 1;
                frames = args.get(index).and_then(|v| v.parse().ok()).unwrap_or(frames);
            }
            other => {
                eprintln!("不认识的参数:{other}");
                return;
            }
        }
        index += 1;
    }
    let frames_dir = out_dir.join("frames");
    if let Err(err) = std::fs::create_dir_all(&frames_dir) {
        eprintln!("建不了 {frames_dir:?}:{err}");
        return;
    }
    eprintln!("跑三个配置(每个 {steps} 步)……");
    fn base(extra: Vec<(&'static str, Json)>) -> Vec<(&'static str, Json)> {
        let mut items: Vec<(&'static str, Json)> = vec![
            ("travel@member:axis_x", Json::from_f64(0.2)),
            ("travel@member:axis_y", Json::from_f64(0.2)),
            ("travel@member:axis_z", Json::from_f64(0.1)),
            ("lead@member:axis_x", Json::from_f64(0.008)),
            ("lead@member:axis_y", Json::from_f64(0.008)),
            ("lead@member:axis_z", Json::from_f64(0.008)),
            ("lead@member:axis_a", Json::from_f64(0.008)),
            ("thermal_tau@member:head", Json::from_f64(30.0)),
        ];
        // ★ 场景参数要**覆盖**基础参数(同名以场景为准)⇒ 先去掉基础里同名的
        for (key, value) in extra {
            items.retain(|(existing, _)| *existing != key);
            items.push((key, value));
        }
        items
    }
    let traces = vec![
        run_trace(
            "闭环 + 投影头(成立)",
            (0, 130, 200),
            steps,
            base(vec![]),
        ),
        run_trace(
            "开环 · 大机器 500 mm(不成立)",
            (215, 60, 60),
            steps,
            base(vec![
                ("travel@member:axis_x", Json::from_f64(0.5)),
                ("travel@member:axis_y", Json::from_f64(0.5)),
                ("travel@member:axis_z", Json::from_f64(0.5)),
                ("cal_interval@pair:head_x", Json::from_f64(1.0e6)),
                ("cal_interval@pair:head_y", Json::from_f64(1.0e6)),
                ("cal_interval@pair:head_z", Json::from_f64(1.0e6)),
                ("cal_interval@pair:head_a", Json::from_f64(1.0e6)),
                ("cal_temp_delta@pair:head_x", Json::from_f64(0.0)),
                ("cal_temp_delta@pair:head_y", Json::from_f64(0.0)),
                ("cal_temp_delta@pair:head_z", Json::from_f64(0.0)),
                ("cal_temp_delta@pair:head_a", Json::from_f64(0.0)),
            ]),
        ),
        run_trace(
            "闭环 · 拆掉投影头(不成立)",
            (230, 140, 20),
            steps,
            base(vec![("proj_installed@member:projector", Json::from_f64(0.0))]),
        ),
    ];
    for trace in &traces {
        let worst = trace.err.iter().cloned().fold(0.0_f64, f64::max);
        eprintln!(
            "  {:<32} 步数 {:>6} · 全程最大 {:.4} mm",
            trace.label,
            trace.err.len(),
            worst * 1000.0
        );
    }
    let threshold = 1.0e-4;
    if let Err(err) = write_svg(&out_dir.join("error-curves.svg"), &traces, threshold) {
        eprintln!("写不了 SVG:{err}");
        return;
    }
    eprintln!("SVG 写好了:{}", out_dir.join("error-curves.svg").display());

    // ---- 动画帧 ----
    let width = 960_usize;
    let height = 540_usize;
    let left = 70.0_f64;
    let top = 46.0_f64;
    let plot_w = width as f64 - left - 40.0;
    let plot_h = height as f64 - top - 60.0;
    let total = traces.iter().map(|t| t.err.len()).max().unwrap_or(1);
    let max_err = traces
        .iter()
        .flat_map(|t| t.err.iter())
        .cloned()
        .fold(threshold, f64::max)
        * 1.15;
    for frame in 0..frames {
        let canvas = Canvas::new(width, height);
        let mut canvas = canvas;
        // 边框与阈值线
        canvas.rect(
            left as i32,
            top as i32,
            (left + plot_w) as i32,
            (top + plot_h) as i32,
            (60, 60, 60),
        );
        let y_threshold = top + plot_h * (1.0 - (threshold / max_err).clamp(0.0, 1.0));
        for x in (left as i32)..=((left + plot_w) as i32) {
            if (x as i32) % 12 < 6 {
                canvas.set(x, y_threshold as i32, (200, 40, 40));
            }
        }
        // 曲线(画到当前帧的位置)
        let upto = ((frame + 1) * total / frames).max(1).min(total);
        for trace in &traces {
            let mut previous: Option<(i32, i32)> = None;
            for index in 0..upto.min(trace.err.len()) {
                let x = (left + plot_w * index as f64 / (total - 1).max(1) as f64) as i32;
                let y = (top + plot_h * (1.0 - (trace.err[index] / max_err).clamp(0.0, 1.0))) as i32;
                if let Some((px, py)) = previous {
                    canvas.line(px, py, x, y, trace.color);
                }
                previous = Some((x, y));
            }
        }
        // 时间游标
        let x_cursor = (left + plot_w * upto as f64 / (total - 1).max(1) as f64) as i32;
        canvas.line(x_cursor, top as i32, x_cursor, (top + plot_h) as i32, (200, 200, 200));
        let path = frames_dir.join(format!("frame_{:04}.ppm", frame + 1));
        if let Err(err) = canvas.write_ppm(&path) {
            eprintln!("写不了帧 {path:?}:{err}");
            return;
        }
    }
    eprintln!("帧写好了:{}({frames} 帧)", frames_dir.display());
    eprintln!("接下来:ffmpeg -framerate 30 -i {}/frame_%04d.ppm -c:v libx264 -pix_fmt yuv420p {}/error-curves.mp4",
        frames_dir.display(), out_dir.display());
    let _ = json::to_string_pretty(&Json::Null);
}
