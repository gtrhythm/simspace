//! `export_pose` —— **帧交接契约 FHC-1 的写出侧**(物理 → 渲染的单向交接面)。
//!
//! ## 做什么
//!
//! 跑内核 N 步(每步一份状态快照)⇒ 把**每一步**写成一个**交接面文件**
//! (`simspace-frame-handoff/1.0`)⇒ 渲染层只读这些文件,不再自己跑内核。
//!
//! ```text
//! <out>/
//!   manifest.json                 # 交接面清单(帧数 · 步号 · 哈希 · 相机 · 完整性汇总)
//!   pose/frame_%05d.json          # 每步一个交接面文件
//! ```
//!
//! ## 为什么要它(规格见 docs/design/render-handoff-and-robustness.md)
//!
//! * **方向要摆正**:改动前,渲染器(`cprime_raster --state N`)是**自己驱动物理**的;
//!   改动后,物理侧先把状态交出来,渲染器只读交接面 ⇒ "渲染不干扰物理"从**约定**变成**结构**。
//! * **单一真源**:装配件几何与状态的解析口径**只有一份** —— 本文件复用
//!   `cprime_raster.rs` 里的那一份(`#[path]` 当模块引入)⇒ 导出器与光栅化器**不会各写一份**。
//! * **不污染物理**:本程序**只读**内核产物,**不写**任何物理侧文件;
//!   判定记录不受影响(SP-42 / I4)。
//!
//! ## 不做什么
//!
//! * **不做几何**:几何仍是**盒近似**(声明在案)⇒ `geometry_ref` 写 `box://…`,不假装是真几何。
//! * **不写材质**:材质绑定仍在视觉映射表的 `materials[]` 段(legacy)⇒ 交接面里**不写** `material_ref`
//!   (不写半截的东西);迁到材质 DSL 之后再补(见 docs/design/material-dsl-spec.md §13)。
//! * **不改物理**:不跑判定、不写状态、不改时间步。
//!
//! ## 用法
//!
//! ```text
//! export_pose --space <空间定义.json> --map <视觉映射表.json> --steps <N> --out <目录>
//!             [--space-id <id>] [--state-every <N>]
//! ```
//!
//! 退出码:`0` 成功 · `1` 输入/内核有问题(未产出) · `2` 用法错。

use std::path::{Path, PathBuf};
use std::process::ExitCode;

// ★ 观测侧几何与状态的**唯一一份口径** —— 与 `cprime_raster` 同源(避免两处漂移)。
//   `#[path]` 是因为 bin crate 的模块根是 `src/bin/`;模块里的 `fn main` 是它作为独立二进制时的入口。
#[path = "cprime_raster.rs"]
#[allow(dead_code)] // 模块里的很多函数在本程序里用不到(不静默忽略,只报编译期警告)。
mod obs;

use simspace_kernel::canonical::canonical_hash;
use simspace_kernel::json::{self, Json};
use simspace_kernel::jobj;

/// 交接面格式名(契约名 —— 渲染层只认它,不认是谁写的)。
const FORMAT: &str = "simspace-frame-handoff/1.0";
/// 交接面清单格式名。
const MANIFEST_FORMAT: &str = "simspace-frame-handoff-manifest/1.0";

fn main() -> ExitCode {
    let mut space_path: Option<PathBuf> = None;
    // ★ 机位表(可选):`--shots <文件> --shot <名字>` ⇒ 相机外参与灯光声明写进交接面。
    let mut shots_path: Option<PathBuf> = None;
    let mut shot_name: Option<String> = None;
    let mut map_path: Option<PathBuf> = None;
    let mut out_dir: Option<PathBuf> = None;
    let mut steps: i64 = 0;
    let mut space_id = String::from("le-engraver");
    let mut state_every: i64 = 1;

    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut index = 0usize;
    while index < args.len() {
        let key = args[index].as_str();
        let mut value = || -> Option<String> {
            index += 1;
            args.get(index).cloned()
        };
        match key {
            "--shots" => match value() {
                Some(v) => shots_path = Some(PathBuf::from(v)),
                None => return usage("--shots 后面要有路径"),
            },
            "--shot" => match value() {
                Some(v) => shot_name = Some(v),
                None => return usage("--shot 后面要有机位名"),
            },
            "--space" => match value() {
                Some(v) => space_path = Some(PathBuf::from(v)),
                None => return usage("--space 后面要有路径"),
            },
            "--map" => match value() {
                Some(v) => map_path = Some(PathBuf::from(v)),
                None => return usage("--map 后面要有路径"),
            },
            "--out" => match value() {
                Some(v) => out_dir = Some(PathBuf::from(v)),
                None => return usage("--out 后面要有路径"),
            },
            "--steps" => match value().and_then(|v| v.parse::<i64>().ok()) {
                Some(v) => steps = v,
                None => return usage("--steps 后面要有一个整数"),
            },
            "--space-id" => match value() {
                Some(v) => space_id = v,
                None => return usage("--space-id 后面要有 id"),
            },
            "--state-every" => match value().and_then(|v| v.parse::<i64>().ok()) {
                Some(v) if v >= 1 => state_every = v,
                _ => return usage("--state-every 后面要有一个 ≥1 的整数"),
            },
            other => return usage(&format!("不认识的参数 {other}")),
        }
        index += 1;
    }

    let space_path = match space_path {
        Some(path) => path,
        None => return usage("必须给 --space <空间定义.json>"),
    };
    let map_path = match map_path {
        Some(path) => path,
        None => return usage("必须给 --map <视觉映射表.json>"),
    };
    let out_dir = match out_dir {
        Some(path) => path,
        None => return usage("必须给 --out <目录>"),
    };
    if steps < 1 {
        return usage("--steps 至少要 1");
    }

    match export(
        &space_path,
        &map_path,
        &out_dir,
        steps,
        &space_id,
        state_every,
        shots_path.as_deref(),
        shot_name.as_deref(),
    ) {
        Ok(summary) => {
            println!("交接面写好了:{summary}");
            ExitCode::SUCCESS
        }
        Err(err) => {
            eprintln!("⛔ {err}");
            ExitCode::from(1)
        }
    }
}

/// 用法错 ⇒ 退出码 2。
fn usage(message: &str) -> ExitCode {
    eprintln!(
        "用法错:{message}\n\
         用法:export_pose --space <空间定义.json> --map <视觉映射表.json> \\\n\
         \x20             --steps <N> --out <目录> [--space-id <id>] [--state-every <N>]"
    );
    ExitCode::from(2)
}

/// 导出主流程。
#[allow(clippy::too_many_arguments)]
/// 读机位表里的一个机位。
fn read_shot(path: &Path, name: &str) -> Result<Json, String> {
    let value = obs::read_json(path, "机位表")?;
    let format = value.get("format").and_then(|v| v.as_str()).unwrap_or("");
    if format != "simspace-shots/1.0" {
        return Err(format!("{}:format = {format:?} ≠ simspace-shots/1.0", path.display()));
    }
    let shot = value
        .get("shots")
        .and_then(|v| v.get(name))
        .ok_or_else(|| format!("{}:没有机位 {name:?}", path.display()))?
        .clone();
    Ok(shot)
}

/// 从 JSON 读一个三维向量(缺项 ⇒ 用默认值)。
fn read_vec3(value: Option<&Json>, fallback: &[f64; 3]) -> [f64; 3] {
    match value.and_then(|v| v.as_arr()) {
        Some(items) if items.len() >= 3 => [
            items[0].as_f64().unwrap_or(fallback[0]),
            items[1].as_f64().unwrap_or(fallback[1]),
            items[2].as_f64().unwrap_or(fallback[2]),
        ],
        _ => *fallback,
    }
}

fn export(
    space_path: &Path,
    map_path: &Path,
    out_dir: &Path,
    steps: i64,
    space_id: &str,
    state_every: i64,
    shots_path: Option<&Path>,
    shot_name: Option<&str>,
) -> Result<String, String> {
    let definition = obs::read_json(space_path, "空间定义")?;
    let map = obs::read_json(map_path, "视觉映射表")?;

    let members = obs::collect_members(&definition)?;
    let entries = obs::collect_map_entries(&map)?;
    let decls = obs::collect_member_decls(&map);
    let dynamics = obs::collect_dynamics(&map)?;
    let (parts, _skipped) = obs::resolve_parts(&members, &entries, &decls)?;
    if parts.is_empty() {
        return Err("没有可写的装配件 ⇒ 未产出".to_string());
    }
    let camera = obs::read_camera(&definition, &members)?;

    // ---- 跑内核,取每步一份快照(只读;不改物理)----
    let (snapshots, _envelope) = obs::run_kernel_snapshots(&definition, steps, None, None)?;
    let definition_hash = format!("sha256:{}", canonical_hash(&definition));

    let pose_dir = out_dir.join("pose");
    std::fs::create_dir_all(&pose_dir)
        .map_err(|err| format!("建不了目录 {}:{err}", pose_dir.display()))?;

    let mut frames: Vec<Json> = Vec::new();
    // (step, time_s, 帧 JSON(相机段稍后填), 件位置) —— 先算完再统一写(取景口径要看第 0 帧)。
    let mut pending_frames: Vec<(i64, f64, Json, Vec<(String, [f64; 3])>)> = Vec::new();
    let mut partial_steps: Vec<i64> = Vec::new();
    let mut degenerate_steps: Vec<i64> = Vec::new();

    for (index, snapshot) in snapshots.iter().enumerate() {
        if index as i64 % state_every != 0 {
            continue;
        }
        let step = snapshot.get("step").and_then(|v| v.as_i64()).unwrap_or(index as i64);
        let time_s = snapshot.get("time").and_then(|v| v.as_f64()).unwrap_or(0.0);
        let records = obs::snapshot_records(snapshot);
        let (translations, missing) = obs::frame_translations(&parts, &dynamics, &records);

        let mut missing_parts: Vec<Json> = Vec::new();
        let mut degenerate_parts: Vec<Json> = Vec::new();
        let mut parts_json: Vec<Json> = Vec::new();
        // ★ 取景口径与光栅化器一致:**按第 0 帧的件质心**算一次并固定。
        let mut frame_positions: Vec<(String, [f64; 3])> = Vec::new();

        for (part_index, part) in parts.iter().enumerate() {
            let translation = translations[part_index];
            let position = [
                part.center[0] + translation[0],
                part.center[1] + translation[1],
                part.center[2] + translation[2],
            ];
            let finite = position.iter().all(|v| v.is_finite());
            if !finite {
                // ★ **非有限量写不进交接面**(JSON 不许 NaN/Inf)⇒ 该件**不进 parts[]**,
                //   改由 `completeness.degenerate_parts` 声明(渲染器据此不画它)。
                //   —— 这不是"丢数据",是**把"这一件不可观测"显式化**(F5 / 未覆盖槽)。
                degenerate_parts.push(Json::from_str(&part.part_id));
                continue;
            }
            let mut notes: Vec<Json> = Vec::new();
            if let Some(note) = &part.shape_note {
                notes.push(Json::from_str(note));
            }
            let mut entry = Json::obj();
            entry.set("part_id", Json::from_str(&part.part_id));
            entry.set("member_id", Json::from_str(&part.member_id));
            entry.set(
                "geometry_ref",
                Json::from_str(&format!("box://{space_id}#{}", part.part_id)),
            );
            entry.set(
                "pose",
                jobj! {
                    "position" => Json::arr(vec![
                        Json::from_f64(position[0]),
                        Json::from_f64(position[1]),
                        Json::from_f64(position[2]),
                    ]),
                    "orientation" => Json::arr(vec![
                        Json::from_f64(1.0),
                        Json::from_f64(0.0),
                        Json::from_f64(0.0),
                        Json::from_f64(0.0),
                    ]),
                },
            );
            entry.set("visible", Json::Bool(finite));
            frame_positions.push((part.part_id.clone(), position));
            entry.set("decorative", Json::Bool(part.role == "decorative"));
            if !notes.is_empty() {
                entry.set("notes", Json::arr(notes));
            }
            parts_json.push(entry);
        }
        for id in &missing {
            missing_parts.push(Json::from_str(id));
        }

        let status = if !missing_parts.is_empty() || !degenerate_parts.is_empty() {
            if !missing_parts.is_empty() {
                partial_steps.push(step);
            } else {
                degenerate_steps.push(step);
            }
            "partial"
        } else {
            "complete"
        };

        let mut completeness = Json::obj();
        completeness.set("status", Json::from_str(status));
        completeness.set("missing_parts", Json::arr(missing_parts));
        completeness.set("degenerate_parts", Json::arr(degenerate_parts));
        completeness.set("notes", Json::arr(Vec::new()));

        let mut frame = Json::obj();
        frame.set("format", Json::from_str(FORMAT));
        frame.set("step", Json::from_i64(step));
        frame.set("time_s", Json::from_f64(time_s));
        frame.set("space_id", Json::from_str(space_id));
        frame.set("definition_hash", Json::from_str(&definition_hash));
        frame.set(
            "state_hash",
            Json::from_str(&format!("sha256:{}", canonical_hash(snapshot))),
        );
        frame.set("completeness", completeness);
        frame.set("parts", Json::arr(parts_json));

        pending_frames.push((step, time_s, frame, frame_positions));
    }

    if pending_frames.is_empty() {
        return Err("没导出任何交接面(快照为空?)".to_string());
    }

    // ---- 相机外参:按**第 0 帧**的件质心取景(口径与光栅化器一致)⇒ 写进交接面 ----
    let first_positions = &pending_frames[0].3;
    let mut framing_parts: Vec<obs::Part> = Vec::new();
    for part in &parts {
        let mut moved = part.clone();
        if let Some((_, position)) = first_positions.iter().find(|(id, _)| *id == part.part_id) {
            moved.center = *position;
        }
        framing_parts.push(moved);
    }
    // ★ 机位表:相机外参与灯光声明**写进交接面**(观测声明,不是渲染器的私货)。
    let shot = match (shots_path, shot_name) {
        (Some(path), Some(name)) => Some(read_shot(path, name)?),
        _ => None,
    };
    let extrinsic = obs::resolve_extrinsic(
        &framing_parts,
        &camera,
        camera.resolution_x_px,
        camera.resolution_y_px,
        None,
        None,
        None,
    )?;

    let mut camera_json = Json::obj();
    camera_json.set("member_id", Json::from_str(&camera.member_id));
    camera_json.set(
        "intrinsics",
        jobj! {
            "resolution_x_px" => Json::from_i64(camera.resolution_x_px as i64),
            "resolution_y_px" => Json::from_i64(camera.resolution_y_px as i64),
            "pixel_size_um" => Json::from_f64(camera.pixel_size_m * 1.0e6),
            "lens_focal_len_m" => Json::from_f64(camera.focal_len_m),
        },
    );
    // ★ **相对机位**:`relative_to = "subject"` ⇒ 机位按**主体质心 + 偏移**算
    //   ⇒ 换一台尺寸不同的机器,机位表照样能用(可迁移)。
    let subject_center = {
        let mut sum = [0.0_f64; 3];
        let mut count = 0usize;
        for part in &framing_parts {
            if part.role == "decorative" {
                continue;
            }
            for index in 0..3 {
                sum[index] += part.center[index];
            }
            count += 1;
        }
        if count == 0 {
            extrinsic.target
        } else {
            [sum[0] / count as f64, sum[1] / count as f64, sum[2] / count as f64]
        }
    };
    let extrinsic = match &shot {
        Some(shot) => {
            let camera = shot.get("camera");
            let relative = camera
                .and_then(|c| c.get("relative_to"))
                .and_then(|v| v.as_str())
                .unwrap_or("");
            if relative == "subject" {
                let eye_offset = read_vec3(camera.and_then(|c| c.get("eye_offset")), &[0.0, 0.0, 0.0]);
                let target_offset =
                    read_vec3(camera.and_then(|c| c.get("target_offset")), &[0.0, 0.0, 0.0]);
                obs::Extrinsic {
                    eye: [
                        subject_center[0] + eye_offset[0],
                        subject_center[1] + eye_offset[1],
                        subject_center[2] + eye_offset[2],
                    ],
                    target: [
                        subject_center[0] + target_offset[0],
                        subject_center[1] + target_offset[1],
                        subject_center[2] + target_offset[2],
                    ],
                    up: read_vec3(camera.and_then(|c| c.get("up")), &extrinsic.up),
                }
            } else {
                obs::Extrinsic {
                    eye: read_vec3(camera.and_then(|c| c.get("eye")), &extrinsic.eye),
                    target: read_vec3(camera.and_then(|c| c.get("target")), &extrinsic.target),
                    up: read_vec3(camera.and_then(|c| c.get("up")), &extrinsic.up),
                }
            }
        }
        None => extrinsic,
    };
    camera_json.set(
        "extrinsics",
        jobj! {
            "eye" => Json::arr(extrinsic.eye.iter().map(|v| Json::from_f64(*v)).collect()),
            "target" => Json::arr(extrinsic.target.iter().map(|v| Json::from_f64(*v)).collect()),
            "up" => Json::arr(extrinsic.up.iter().map(|v| Json::from_f64(*v)).collect()),
        },
    );

    for (step, time_s, mut frame, _positions) in pending_frames {
        frame.set("camera", camera_json.clone());
        // ★ 灯光声明(若机位给了)⇒ 渲染器用**交接面里的**灯光,不用自己的。
        if let Some(shot) = &shot {
            if let Some(light) = shot.get("light") {
                frame.set("light", light.clone());
            }
            if let Some(name) = shot_name {
                frame.set("shot", Json::from_str(name));
            }
        }
        let file_name = format!("frame_{step:05}.json");
        let path = pose_dir.join(&file_name);
        std::fs::write(&path, json::to_string_pretty(&frame))
            .map_err(|err| format!("写不了 {}:{err}", path.display()))?;

        let mut entry = Json::obj();
        entry.set("step", Json::from_i64(step));
        entry.set("time_s", Json::from_f64(time_s));
        entry.set("file", Json::from_str(&format!("pose/{file_name}")));
        entry.set(
            "status",
            frame
                .get("completeness")
                .and_then(|c| c.get("status"))
                .cloned()
                .unwrap_or(Json::from_str("complete")),
        );
        entry.set(
            "state_hash",
            frame
                .get("state_hash")
                .cloned()
                .unwrap_or(Json::from_str("")),
        );
        frames.push(entry);
    }

    let frame_count = frames.len();
    let mut manifest = Json::obj();
    manifest.set("format", Json::from_str(MANIFEST_FORMAT));
    manifest.set("space_id", Json::from_str(space_id));
    manifest.set("definition_hash", Json::from_str(&definition_hash));
    manifest.set("handoff_format", Json::from_str(FORMAT));
    manifest.set("generated_by", Json::from_str("export_pose/1.0"));
    manifest.set("frames", Json::arr(frames));
    let mut summary = Json::obj();
    summary.set("partial_steps", Json::from_i64(partial_steps.len() as i64));
    summary.set("degenerate_steps", Json::from_i64(degenerate_steps.len() as i64));
    manifest.set("completeness_summary", summary);
    let manifest_path = out_dir.join("manifest.json");
    std::fs::write(&manifest_path, json::to_string_pretty(&manifest))
        .map_err(|err| format!("写不了 {}:{err}", manifest_path.display()))?;

    Ok(format!(
        "{} 个交接面(目录 {})· 不完整步 {} · 病态步 {}",
        frame_count,
        out_dir.display(),
        partial_steps.len(),
        degenerate_steps.len()
    ))
}
