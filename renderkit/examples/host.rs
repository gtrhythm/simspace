//! **宿主示例** —— 证明渲染引擎**可以被独立调用**(不必起子进程、不必走 CLI)。
//!
//! ```bash
//! cd kernel-rs && cargo run --release --example host
//! ```
//!
//! 它做三件事:
//! 1. 用 [`renderkit::RenderRequest`] 组一个请求;
//! 2. 调 [`renderkit::render`] ⇒ 拿到**清单 + 帧**(在内存里);
//! 3. 把它写成**别人的格式**(这里故意写成 `.raw` 与一段自述文本)
//!    ⇒ 说明"引擎给的是数据,怎么存是宿主的事"。
//!
//! ★ 这正是"可独立调用的组件"的意思:
//!   **引擎不产出"产物目录",它产出帧;存储与分发是宿主的事。**

use std::path::PathBuf;

fn main() -> Result<(), String> {
    // ---- 一个请求:只读交接面(渲染器**不跑内核**)⇒ 纯观测 ----
    let pose = std::env::args()
        .nth(1)
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("/tmp/pose/pose/frame_00001.json"));
    let mut request = renderkit::obs::RenderRequest::standard();
    request.pose_path = Some(pose);
    request.out_dir = PathBuf::from("/tmp/renderkit-host");
    request.extra_args = vec![
        "--preset".to_string(),
        "quality".to_string(),
        "--resolution".to_string(),
        "640x480".to_string(),
    ];

    println!("· 调 renderkit::render(…)");
    let output = renderkit::render(&request)?;

    println!(
        "· 拿到 {} 帧 · 清单 format = {}",
        output.frames.len(),
        output.manifest.get("format").and_then(|v| v.as_str()).unwrap_or("?")
    );
    for frame in &output.frames {
        println!(
            "    {} ({} 字节) · {} ({} 字节)",
            frame.rgb_name,
            frame.rgb.len(),
            frame.mask_name,
            frame.mask.len()
        );
    }

    // ---- 宿主自己决定怎么存(这里只是演示) ----
    std::fs::create_dir_all("/tmp/renderkit-host").map_err(|err| err.to_string())?;
    for frame in &output.frames {
        std::fs::write(
            format!("/tmp/renderkit-host/{}", frame.rgb_name),
            &frame.rgb,
        )
        .map_err(|err| err.to_string())?;
    }
    println!("· 宿主自己写到了 /tmp/renderkit-host/(引擎不管存储)");
    Ok(())
}
