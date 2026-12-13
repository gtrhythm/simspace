//! `cprime_studio` —— **第二个渲染后端**(展示轨):**光线追踪**。
//!
//! ## 为什么要有第二个后端
//!
//! 框架的目标里有一条是"**后端可换**"⇒ 它不能只是一句设计,而必须有**第二个真后端**
//! 才能把断言 A17（*换渲染后端 ⇒ 判定记录逐字段相同*）**第一次真的跑一遍**。
//!
//! | | `cprime`(证据轨) | `cprime_studio`(展示轨) |
//! |---|---|---|
//! | 算法 | **光栅化** + z 缓冲 + 先写者胜 | **光线追踪**(最近命中) |
//! | 遮挡 | z 缓冲 | 首次命中即遮挡 |
//! | 抗锯齿 | 2×2 SSAA(可选) | 逐像素**多采样**(默认 4×4) |
//! | 阴影 | 第二遍几何的深度图 | **阴影射线**(硬阴影) |
//! | 光照 | Lambert / PBR-lite / IBL-lite | env 贴图 + 一盏平行光 |
//! | 速度 | 毫秒~秒 | 秒~分钟(**只出静帧**) |
//! | 确定性 | 逐字节可复现 | 固定采样序列 ⇒ 逐字节可复现 |
//!
//! ★ **两个后端共用同一份交接面(FHC-1)与同一套帧契约**
//!   (`manifest.json` + `raw/frame_%05d.rgb` + `raw/frame_%05d.mask`)⇒
//!   **存储层不用改**、**反查链不用改**。
//!
//! ★ **它是"可删的"**:删掉这个二进制,C′ 照跑、判定照出 ⇒ 机检里有这一项
//!   （见 [`tools/check_backends.sh`](../../tools/check_backends.sh) 的 C-9 项）。
//!
//! ## 用法
//!
//! ```text
//! cprime_studio --space <空间定义.json> --map <视觉映射表.json> --pose <交接面.json>
//!                --out <目录> [--material-dsl <目录>] [--geometry-assets <目录>]
//!                [--env-asset <文件>] [--resolution WxH] [--samples N]
//! ```
//!
//! 退出码:`0` 成功 · `1` 输入有问题(未产出) · `2` 用法错。

use std::path::{Path, PathBuf};

use simspace_kernel::json::{self, Json};

// ★ 观测侧几何与状态的**唯一一份口径**(与光栅化器同源)。
// ★ 观测侧口径与渲染实现**住在库里** ⇒ 这里直接用,不再复制一份源码。
use renderkit::obs;

// ★ 材质 DSL 与环境贴图**直接用光栅化器里的那一份实例**
//   (`obs::material_dsl_core` / `obs::cprime_shade`)⇒ **同一个类型、同一份代码**
//   ⇒ 不存在"两份实现漂移"的问题(踩过:两份模块 ⇒ 类型不同 ⇒ 编译不过)。
use obs::material_dsl_core::compile_to_materials;
use obs::material_dsl_core::tex::Material;
use obs::{CylinderSize, Geometry, Part};

/// 后端身份(写进帧的出处 ⇒ "换了后端"在产物里可查)。
/// ★ 展示轨后端:产物**只给人看**,不进结论链。
const RENDERER_TRACK: &str = "display";
/// ★ **确定性声明**(1.1 起是枚举):展示轨用 `free` —— 不承诺逐字节可复现。
const RENDERER_DETERMINISTIC: &str = "free";
/// ★ **能力声明**(展示轨后端的能力):与证据轨**不同** ⇒ 消费方能按能力选后端。
const RENDERER_CAPABILITIES: &str = r#"{
  "shading": ["pbr"],
  "color_management": ["none", "srgb"],
  "aa": ["multisample"],
  "tone_mapping": ["aces"],
  "shadows": true,
  "ssao": false,
  "detail_maps": true,
  "geometry": ["box", "prism", "cylinder", "mesh"],
  "asset_formats": ["simspace-mesh/1.0", "simspace-tex/1.0", "simspace-env/1.0", "radiance-hdr"],
  "gi": false,
  "displacement": false,
  "brdf_energy": ["legacy"],
  "post": []
}"#;
/// ★ 声明逐字节可复现(光追采样是**固定**的 ⇒ 同样输入同样输出)⇒ 会被机检验证。
const RENDERER_DETERMINISTIC_BOOL: bool = true;
/// 声明的可复现范围。
const RENDERER_DETERMINISTIC_CLAIM: &str =
    "同样的空间定义 + 视觉映射表 + 交接面 + 旋钮 ⇒ 逐字节相同(固定采样,无随机)";

const RENDERER_NAME: &str = "cprime_studio";
const RENDERER_VERSION: &str = "1.0";
/// 帧契约名(与 C′ 相同 ⇒ 存储层通用)。
/// ★ 帧契约 **1.1**(与证据轨同一份;新增 mode / capabilities,deterministic 改枚举)。
const FORMAT: &str = "cprime-frames/1.1";

/// 一个光源(平行光)。
struct Light {
    direction: [f64; 3],
    intensity: [f64; 3],
}

fn main() -> std::process::ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut space_path: Option<PathBuf> = None;
    let mut map_path: Option<PathBuf> = None;
    let mut pose_path: Option<PathBuf> = None;
    let mut out_dir: Option<PathBuf> = None;
    let mut material_dsl_dir: Option<PathBuf> = None;
    // ★ **细节贴图目录**(材质 DSL 的 `residual` 段引用它们)⇒ 两个后端吃同一套材质。
    let mut texture_dir: Option<PathBuf> = None;
    let mut geometry_assets_dir: Option<PathBuf> = None;
    let mut env_asset_path: Option<PathBuf> = None;
    let mut resolution: Option<(u32, u32)> = None;
    let mut samples: u32 = 4;
    // ★ 判定信封导出:让**两个后端跑同一条流水线** ⇒ A17 能被真的比对
    //   (判定记录由内核产出;两个后端各自跑一次 ⇒ 判定必须一致)。
    let mut state_steps: Option<i64> = None;
    let mut dump_envelope: Option<PathBuf> = None;

    let mut index = 0usize;
    while index < args.len() {
        let key = args[index].clone();
        let mut value = || -> Option<String> {
            index += 1;
            args.get(index).cloned()
        };
        match key.as_str() {
            "--space" => space_path = value().map(PathBuf::from),
            "--map" => map_path = value().map(PathBuf::from),
            "--pose" => pose_path = value().map(PathBuf::from),
            "--out" => out_dir = value().map(PathBuf::from),
            "--material-dsl" => material_dsl_dir = value().map(PathBuf::from),
            "--texture-dir" => texture_dir = value().map(PathBuf::from),
            "--geometry-assets" => geometry_assets_dir = value().map(PathBuf::from),
            "--env-asset" => env_asset_path = value().map(PathBuf::from),
            "--samples" => samples = value().and_then(|v| v.parse::<u32>().ok()).unwrap_or(4).max(1),
            "--state" => state_steps = value().and_then(|v| v.parse::<i64>().ok()),
            "--dump-envelope" => dump_envelope = value().map(PathBuf::from),
            "--resolution" => {
                let text = value().unwrap_or_default();
                let parts: Vec<&str> = text.split(['x', 'X']).collect();
                if parts.len() != 2 {
                    eprintln!("用法错:--resolution 要写成 WxH");
                    return std::process::ExitCode::from(2);
                }
                match (parts[0].parse::<u32>(), parts[1].parse::<u32>()) {
                    (Ok(w), Ok(h)) if w > 0 && h > 0 => resolution = Some((w, h)),
                    _ => {
                        eprintln!("用法错:--resolution 要写成 WxH(两个正整数)");
                        return std::process::ExitCode::from(2);
                    }
                }
            }
            other => {
                eprintln!("用法错:不认识的参数 {other}");
                return std::process::ExitCode::from(2);
            }
        }
        index += 1;
    }

    let space_path = match space_path {
        Some(path) => path,
        None => return usage("--space 后面要有路径"),
    };
    let map_path = match map_path {
        Some(path) => path,
        None => return usage("--map 后面要有路径"),
    };
    let pose_path = match pose_path {
        Some(path) => path,
        None => return usage("--pose 后面要有路径"),
    };
    let out_dir = match out_dir {
        Some(path) => path,
        None => return usage("--out 后面要有路径"),
    };

    match render(
        &space_path,
        &map_path,
        &pose_path,
        &out_dir,
        material_dsl_dir.as_deref(),
        texture_dir.as_deref(),
        geometry_assets_dir.as_deref(),
        env_asset_path.as_deref(),
        resolution,
        samples,
        state_steps,
        dump_envelope.as_deref(),
    ) {
        Ok(summary) => {
            println!("{summary}");
            std::process::ExitCode::SUCCESS
        }
        Err(err) => {
            eprintln!("⛔ {err}");
            std::process::ExitCode::from(1)
        }
    }
}

fn usage(message: &str) -> std::process::ExitCode {
    eprintln!(
        "用法错:{message}\n\
         用法:cprime_studio --space <空间定义.json> --map <视觉映射表.json> \\\n\
         \x20               --pose <交接面.json> --out <目录> [--material-dsl <目录>] \\\n\
         \x20               [--geometry-assets <目录>] [--env-asset <文件>] \\\n\
         \x20               [--resolution WxH] [--samples N]"
    );
    std::process::ExitCode::from(2)
}

/// 一个相机。
struct Camera {
    width: u32,
    height: u32,
    focal_px: f64,
    eye: [f64; 3],
    right: [f64; 3],
    up: [f64; 3],
    forward: [f64; 3],
}

/// 一次命中。
struct Hit {
    t: f64,
    part_index: usize,
    normal: [f64; 3],
}

/// 渲染主流程。
#[allow(clippy::too_many_arguments)]
fn render(
    space_path: &Path,
    map_path: &Path,
    pose_path: &Path,
    out_dir: &Path,
    material_dsl_dir: Option<&Path>,
    texture_dir: Option<&Path>,
    geometry_assets_dir: Option<&Path>,
    env_asset_path: Option<&Path>,
    resolution: Option<(u32, u32)>,
    samples: u32,
    state_steps: Option<i64>,
    dump_envelope: Option<&Path>,
) -> Result<String, String> {
    let definition = read_json(space_path, "空间定义")?;
    let map = read_json(map_path, "视觉映射表")?;
    let pose = read_json(pose_path, "交接面")?;

    // ---- 装配件(尺寸/颜色来自空间定义 + 映射表)----
    let members = obs::collect_members(&definition)?;
    let entries = obs::collect_map_entries(&map)?;
    let decls = obs::collect_member_decls(&map);
    let (mut parts, _skipped) = obs::resolve_parts(&members, &entries, &decls)?;
    if parts.is_empty() {
        return Err("没有可画的装配件 ⇒ 未产出".to_string());
    }

    // ---- 材质绑定(旧 `materials[]` 或材质 DSL)----
    let material_bindings: Vec<Material> = match material_dsl_dir {
        Some(dir) => {
            let mut files: Vec<PathBuf> = std::fs::read_dir(dir)
                .map_err(|err| format!("读不了材质目录 {}:{err}", dir.display()))?
                .flatten()
                .map(|entry| entry.path())
                .filter(|path| {
                    path.file_name()
                        .and_then(|n| n.to_str())
                        .map(|name| name.ends_with(".json"))
                        .unwrap_or(false)
                })
                .collect();
            files.sort();
            let mut bindings: Vec<Material> = Vec::new();
            let mut issues: Vec<obs::material_dsl_core::Issue> = Vec::new();
            for file in &files {
                let path = file.display().to_string();
                let text = std::fs::read_to_string(file)
                    .map_err(|err| format!("读不了材质文件 {path}:{err}"))?;
                let value = json::parse(&text)
                    .map_err(|err| format!("材质文件不是合法 JSON({path}):{err}"))?;
                let mut parse_issues: Vec<obs::material_dsl_core::Issue> = Vec::new();
                let dsl = match obs::material_dsl_core::parse_dsl(&value, &path, &mut parse_issues) {
                    Some(dsl) => {
                        issues.extend(parse_issues);
                        dsl
                    }
                    None => {
                        issues.extend(parse_issues);
                        continue;
                    }
                };
                obs::material_dsl_core::lint(&dsl, &path, &mut issues);
                bindings.extend(obs::material_dsl_core::compile_to_materials(
                    &dsl, &path, &mut issues,
                ));
            }
            if !issues.is_empty() {
                for issue in &issues {
                    eprintln!(
                        "[{code}] {path} · {message}",
                        code = issue.code,
                        path = issue.path,
                        message = issue.message
                    );
                }
                return Err("材质 DSL 不过 ⇒ 未产出".to_string());
            }
            bindings
        }
        None => obs::collect_materials(&map)?,
    };

    // ---- 细节贴图(可选):材质 DSL 的 `residual` 段引用它们 ⇒ **两个后端吃同一套材质** ----
    let mut detail_textures: std::collections::BTreeMap<String, obs::material_dsl_core::tex::DetailTexture> =
        std::collections::BTreeMap::new();
    if let Some(dir) = texture_dir {
        for material in &material_bindings {
            let residual = match &material.residual {
                Some(residual) => residual,
                None => continue,
            };
            let name = residual
                .source
                .rsplit('/')
                .next()
                .unwrap_or(&residual.source)
                .to_string();
            let path = dir.join(format!("{name}.tex.json"));
            if !path.is_file() {
                return Err(format!(
                    "材质引用了细节贴图 {} 但文件不存在:{}",
                    residual.source,
                    path.display()
                ));
            }
            let texture = obs::material_dsl_core::read_detail_asset(&path)
                .map_err(|err| format!("细节贴图读不了:{err}"))?;
            detail_textures.insert(material.part_id.clone(), texture);
        }
    }

    // ---- 真几何资产(可选)----
    if let Some(dir) = geometry_assets_dir {
        let entries = std::fs::read_dir(dir)
            .map_err(|err| format!("读不了几何资产目录 {}:{err}", dir.display()))?;
        let mut files: Vec<PathBuf> = entries
            .flatten()
            .map(|entry| entry.path())
            .filter(|path| {
                path.file_name()
                    .and_then(|n| n.to_str())
                    .map(|name| name.ends_with(".mesh.json"))
                    .unwrap_or(false)
            })
            .collect();
        files.sort();
        for file in &files {
            let (id, triangles, normals, vertex_normals) = obs::read_mesh_asset(file)?;
            let part_id = file
                .file_name()
                .and_then(|n| n.to_str())
                .unwrap_or("")
                .trim_end_matches(".mesh.json")
                .to_string();
            for part in parts.iter_mut() {
                if part.part_id == part_id {
                    part.mesh = Some(triangles.clone());
                    part.mesh_normals = Some(normals.clone());
                    part.mesh_vertex_normals = Some(vertex_normals.clone());
                    part.shape_note = Some(format!("按**真几何资产**渲染({id})"));
                }
            }
        }
    }

    // ---- 判定信封(可选):跑内核 + 判定 ⇒ 把信封写出去 ----
    //   ★ 目的:让**两个后端跑同一条流水线** ⇒ 判定记录能被逐字段比对(A17)。
    if let (Some(steps), Some(path)) = (state_steps, dump_envelope) {
        let mut request = Json::obj();
        request.set("space_id", Json::from_str("le-engraver"));
        request.set("definition", definition.clone());
        request.set("params", Json::obj());
        request.set("steps", Json::from_i64(steps));
        request.set(
            "probes",
            Json::arr(vec![
                Json::from_str("state_records"),
                Json::from_str("snapshots"),
                Json::from_str("state_shards"),
            ]),
        );
        if let Some(criterion) = definition
            .get("criteria")
            .and_then(|c| c.as_arr())
            .and_then(|items| items.first())
            .and_then(|item| item.get("id"))
            .and_then(|v| v.as_str())
        {
            request.set(
                "judge",
                simspace_kernel::jobj! {
                    "criterion" => Json::from_str(criterion),
                    "targets" => Json::from_str("all_pairs"),
                },
            );
        }
        let envelope = json::normalize(&simspace_kernel::envelope::run_request(&request));
        std::fs::write(path, json::to_string_pretty(&envelope))
            .map_err(|err| format!("写不了信封 {}:{err}", path.display()))?;
    }

    // ---- 交接面:位姿与相机 ----
    let step = pose.get("step").and_then(|v| v.as_i64()).unwrap_or(0);
    let time_s = pose.get("time_s").and_then(|v| v.as_f64()).unwrap_or(0.0);
    let camera_json = pose
        .get("camera")
        .ok_or_else(|| "交接面里缺 camera".to_string())?;
    let intrinsics = camera_json
        .get("intrinsics")
        .ok_or_else(|| "交接面里缺 camera.intrinsics".to_string())?;
    let extrinsics = camera_json
        .get("extrinsics")
        .ok_or_else(|| "交接面里缺 camera.extrinsics".to_string())?;
    let width = resolution.map(|r| r.0).unwrap_or_else(|| {
        intrinsics
            .get("resolution_x_px")
            .and_then(|v| v.as_i64())
            .unwrap_or(800) as u32
    });
    let height = resolution.map(|r| r.1).unwrap_or_else(|| {
        intrinsics
            .get("resolution_y_px")
            .and_then(|v| v.as_i64())
            .unwrap_or(600) as u32
    });
    let pixel_size_m = intrinsics
        .get("pixel_size_um")
        .and_then(|v| v.as_f64())
        .unwrap_or(2.2)
        * 1.0e-6;
    let focal_len_m = intrinsics
        .get("lens_focal_len_m")
        .and_then(|v| v.as_f64())
        .unwrap_or(0.012);
    let read3 = |key: &str| -> Result<[f64; 3], String> {
        let values = extrinsics
            .get(key)
            .and_then(|v| v.as_arr())
            .ok_or_else(|| format!("camera.extrinsics 缺 {key}"))?;
        if values.len() < 3 {
            return Err(format!("camera.extrinsics.{key} 要三个数"));
        }
        Ok([
            values[0].as_f64().unwrap_or(0.0),
            values[1].as_f64().unwrap_or(0.0),
            values[2].as_f64().unwrap_or(0.0),
        ])
    };
    let eye = read3("eye")?;
    let target = read3("target")?;
    let up = read3("up")?;
    let forward = normalize(sub(target, eye));
    let right = normalize(cross(forward, up));
    let up = cross(right, forward);
    let camera = Camera {
        width,
        height,
        focal_px: focal_len_m / pixel_size_m,
        eye,
        right,
        up,
        forward,
    };

    // ---- 交接面里的位姿 → 件中心 ----
    let pose_positions: Vec<(String, [f64; 3])> = pose
        .get("parts")
        .and_then(|v| v.as_arr())
        .map(|items| {
            items
                .iter()
                .filter_map(|item| {
                    let part_id = item.get("part_id").and_then(|v| v.as_str())?.to_string();
                    let values = item.get("pose")?.get("position")?.as_arr()?.clone();
                    if values.len() < 3 {
                        return None;
                    }
                    Some((
                        part_id,
                        [
                            values[0].as_f64().unwrap_or(0.0),
                            values[1].as_f64().unwrap_or(0.0),
                            values[2].as_f64().unwrap_or(0.0),
                        ],
                    ))
                })
                .collect()
        })
        .unwrap_or_default();
    for part in parts.iter_mut() {
        if let Some((_, position)) = pose_positions.iter().find(|(id, _)| *id == part.part_id) {
            part.center = *position;
        }
    }

    // ---- 三角面(世界坐标)----
    let mut triangles: Vec<([f64; 3], [f64; 3], [f64; 3], usize, [f64; 3])> = Vec::new();
    for (index, part) in parts.iter().enumerate() {
        for (tri_index, triangle) in part
            .triangles_with(Geometry::Prism, CylinderSize::Diameter)
            .iter()
            .enumerate()
        {
            // ★ 法线:资产给的**每三角面法线**(圆角处平滑)优先;否则用面法线。
            let normal = part
                .mesh_normals
                .as_ref()
                .and_then(|list| list.get(tri_index))
                .copied()
                .unwrap_or_else(|| obs::face_normal(*triangle));
            triangles.push((triangle[0], triangle[1], triangle[2], index, normal));
        }
    }
    if triangles.is_empty() {
        return Err("没有三角面 ⇒ 未产出".to_string());
    }

    // ---- 环境贴图(可选)----
    let env_map = match env_asset_path {
        Some(path) => Some(
            obs::read_env_asset(path)
                .map_err(|err| format!("环境贴图读不了:{err}"))?,
        ),
        None => None,
    };
    let light = Light {
        direction: normalize([0.4, -0.6, 0.7]),
        intensity: [1.0, 0.98, 0.94],
    };

    // ---- 渲染 ----
    let mut rgb: Vec<u8> = vec![0; (width as usize) * (height as usize) * 3];
    let mut mask: Vec<u16> = vec![0; (width as usize) * (height as usize)];
    let cx = (width as f64 - 1.0) / 2.0;
    let cy = (height as f64 - 1.0) / 2.0;
    let sub = samples as f64;
    for py in 0..height {
        for px in 0..width {
            let mut acc = [0.0_f64; 3];
            let mut best_mask: u16 = 0;
            let mut best_depth = f64::INFINITY;
            for sy in 0..samples {
                for sx in 0..samples {
                    let offset_x = (sx as f64 + 0.5) / sub - 0.5;
                    let offset_y = (sy as f64 + 0.5) / sub - 0.5;
                    let u = (px as f64 + 0.5 + offset_x - cx) / camera.focal_px;
                    let v = -(py as f64 + 0.5 + offset_y - cy) / camera.focal_px;
                    let direction = normalize([
                        camera.forward[0] + camera.right[0] * u + camera.up[0] * v,
                        camera.forward[1] + camera.right[1] * u + camera.up[1] * v,
                        camera.forward[2] + camera.right[2] * u + camera.up[2] * v,
                    ]);
                    let hit = intersect(&triangles, camera.eye, direction);
                    match hit {
                        Some(hit) => {
                            if hit.t < best_depth {
                                best_depth = hit.t;
                                best_mask = (hit.part_index + 1) as u16;
                            }
                            let color = shade_hit(
                                &parts,
                                &material_bindings,
                                hit.part_index,
                                hit.normal,
                                hit.t,
                                &camera,
                                direction,
                                &light,
                                env_map.as_ref(),
                                &triangles,
                            
                                &detail_textures,);
                            for channel in 0..3 {
                                acc[channel] += color[channel];
                            }
                        }
                        None => {
                            // 背景:环境贴图(有的话)或白底
                            let background = match &env_map {
                                Some(map) => map.sample(direction, map.levels() - 1),
                                None => [1.0, 1.0, 1.0],
                            };
                            for channel in 0..3 {
                                acc[channel] += background[channel];
                            }
                        }
                    }
                }
            }
            let count = (samples * samples) as f64;
            let index = (py as usize) * (width as usize) + (px as usize);
            for channel in 0..3 {
                // ★ 与 C′ 用**同一条色调映射**(ACES 归一化)⇒ 两个后端的亮度可比。
                let linear = acc[channel] / count;
                let mapped = obs::cprime_shade::aces_display(linear);
                let value = (mapped * 255.0).round().clamp(0.0, 255.0);
                rgb[index * 3 + channel] = value as u8;
            }
            mask[index] = best_mask;
        }
    }

    // ---- 产物(与 C′ 同一套契约)----
    let raw_dir = out_dir.join("raw");
    std::fs::create_dir_all(&raw_dir).map_err(|err| format!("建不了目录 {}:{err}", raw_dir.display()))?;
    let frame_name = format!("frame_{:05}", 0);
    std::fs::write(raw_dir.join(format!("{frame_name}.rgb")), &rgb)
        .map_err(|err| format!("写不了帧体:{err}"))?;
    let mut mask_bytes: Vec<u8> = Vec::with_capacity(mask.len() * 2);
    for value in &mask {
        mask_bytes.extend_from_slice(&value.to_le_bytes());
    }
    std::fs::write(raw_dir.join(format!("{frame_name}.mask")), &mask_bytes)
        .map_err(|err| format!("写不了掩码:{err}"))?;

    let mut renderer = Json::obj();
    renderer.set("name", Json::from_str(RENDERER_NAME));
    renderer.set("version", Json::from_str(RENDERER_VERSION));
    // ★ **轨声明 + 确定性声明**(与证据轨后端同一套口径)⇒ 消费方能一眼看懂这份产物。
    renderer.set("track", Json::from_str(RENDERER_TRACK));
    renderer.set("deterministic", Json::from_str(RENDERER_DETERMINISTIC));
    // ★ **本次渲染用的模式**与**能力声明**(1.1 新增)。
    renderer.set("mode", Json::from_str("free"));
    renderer.set(
        "capabilities",
        simspace_kernel::json::parse(RENDERER_CAPABILITIES).unwrap_or_else(|_| Json::obj()),
    );
    renderer.set("deterministic_claim", Json::from_str(RENDERER_DETERMINISTIC_CLAIM));
    renderer.set("seed", Json::from_i64(0));
    renderer.set(
        "note",
        Json::from_str("光线追踪(最近命中)· 逐像素多采样 · 固定采样序列 ⇒ 逐字节可复现"),
    );
    let mut camera_out = Json::obj();
    camera_out.set("member_id", Json::from_str("camera"));
    // ★ **相机字段与 C′ 的清单同形**(平铺)⇒ 存储层不用知道是谁渲的。
    camera_out.set("resolution_x_px", Json::from_i64(width as i64));
    camera_out.set("resolution_y_px", Json::from_i64(height as i64));
    camera_out.set("pixel_size_um", Json::from_f64(pixel_size_m * 1.0e6));
    camera_out.set("lens_focal_len_m", Json::from_f64(focal_len_m));
    camera_out.set(
        "intrinsics",
        simspace_kernel::jobj! {
            "resolution_x_px" => Json::from_i64(width as i64),
            "resolution_y_px" => Json::from_i64(height as i64),
            "pixel_size_um" => Json::from_f64(pixel_size_m * 1.0e6),
            "lens_focal_len_m" => Json::from_f64(focal_len_m),
        },
    );
    camera_out.set(
        "extrinsics",
        simspace_kernel::jobj! {
            "eye" => Json::arr(eye.iter().map(|v| Json::from_f64(*v)).collect()),
            "target" => Json::arr(target.iter().map(|v| Json::from_f64(*v)).collect()),
            "up" => Json::arr(up.iter().map(|v| Json::from_f64(*v)).collect()),
        },
    );
    let mut provenance = Json::obj();
    provenance.set("space_id", Json::from_str(""));
    provenance.set("renderer_note", Json::from_str("展示轨后端:读同一份交接面,出同一套帧契约"));
    provenance.set("samples", Json::from_i64(samples as i64));
    provenance.set(
        "parallelism_cost",
        Json::from_str("逐像素采样(可并行,但本实现单线程 ⇒ 并行度 = 1)"),
    );
    let mut frame_meta = Json::obj();
    frame_meta.set("frame_id", Json::from_i64(0));
    frame_meta.set("step", Json::from_i64(step));
    frame_meta.set("timestamp", Json::from_f64(time_s));
    frame_meta.set("width", Json::from_i64(width as i64));
    frame_meta.set("height", Json::from_i64(height as i64));
    frame_meta.set("rgb_file", Json::from_str(&format!("raw/{frame_name}.rgb")));
    frame_meta.set("mask_file", Json::from_str(&format!("raw/{frame_name}.mask")));

    // ★ **件表**(带 `mask_id`)⇒ 掩码里的件序号能反查回件(**反查链**)。
    //   与 C′ 的清单同形 ⇒ 存储层与反查工具不用知道是谁渲的。
    let parts_json: Vec<Json> = parts
        .iter()
        .enumerate()
        .map(|(index, part)| {
            simspace_kernel::jobj! {
                "part_id" => Json::from_str(&part.part_id),
                "member_id" => Json::from_str(&part.member_id),
                "role" => Json::from_str(&part.role),
                "color" => Json::arr(part.color.iter().map(|v| Json::from_f64(*v)).collect()),
                "size" => Json::arr(part.size.iter().map(|v| Json::from_f64(*v)).collect()),
                "mask_id" => Json::from_i64((index + 1) as i64),
            }
        })
        .collect();

    let mut manifest = Json::obj();
    manifest.set("format", Json::from_str(FORMAT));
    manifest.set("renderer", renderer);
    manifest.set("camera", camera_out);
    manifest.set("provenance", provenance);
    manifest.set("parts", Json::arr(parts_json));
    manifest.set("frames", Json::arr(vec![frame_meta]));
    std::fs::write(out_dir.join("manifest.json"), json::to_string_pretty(&manifest))
        .map_err(|err| format!("写不了 manifest.json:{err}"))?;

    Ok(format!(
        "渲染完(光线追踪后端):1 帧 · {width}×{height} · 每像素 {samples}×{samples} 采样 · {} 个三角面",
        triangles.len()
    ))
}

/// 命中点的着色:env 贴图 + 一盏平行光(带阴影射线)。
#[allow(clippy::too_many_arguments)]
fn shade_hit(
    parts: &[Part],
    materials: &[Material],
    part_index: usize,
    normal: [f64; 3],
    hit_t: f64,
    camera: &Camera,
    direction: [f64; 3],
    light: &Light,
    env_map: Option<&obs::cprime_shade::env::EnvMap>,
    triangles: &[([f64; 3], [f64; 3], [f64; 3], usize, [f64; 3])],
    detail_textures: &std::collections::BTreeMap<String, obs::material_dsl_core::tex::DetailTexture>,
) -> [f64; 3] {
    let part = &parts[part_index];
    let material = materials.iter().find(|m| m.part_id == part.part_id);
    let base = match material {
        Some(material) => [
            material.color_a[0] as f64 / 255.0,
            material.color_a[1] as f64 / 255.0,
            material.color_a[2] as f64 / 255.0,
        ],
        None => part.color,
    };
    let metallic = material.map(|m| m.metallic).unwrap_or(0.0);
    let mut roughness = material.map(|m| m.roughness).unwrap_or(0.5).clamp(0.04, 1.0);
    let n = normalize(normal);
    // ★ **细节层**(材质 DSL 的 `residual` 段)⇒ 与光栅化后端**吃同一套材质**。
    let mut base = base;
    if let Some(material) = material {
        if let Some(residual) = &material.residual {
            if let Some(texture) = detail_textures.get(&material.part_id) {
                let hit_point = [
                    camera.eye[0] + direction[0] * hit_t,
                    camera.eye[1] + direction[1] * hit_t,
                    camera.eye[2] + direction[2] * hit_t,
                ];
                let uv = obs::material_dsl_core::tex::box_uv(
                    hit_point,
                    n,
                    [residual.scale, residual.scale],
                );
                let detail = texture.sample(uv[0], uv[1]);
                let blended = [
                    base[0] * (1.0 - residual.strength) + base[0] * detail[0] * residual.strength,
                    base[1] * (1.0 - residual.strength) + base[1] * detail[1] * residual.strength,
                    base[2] * (1.0 - residual.strength) + base[2] * detail[2] * residual.strength,
                ];
                base = blended;
                if let Some(rough) = texture.sample_roughness(uv[0], uv[1]) {
                    roughness =
                        (roughness + (rough - 0.5) * residual.roughness_strength).clamp(0.04, 1.0);
                }
            }
        }
    }
    let l = light.direction;
    let v = [-direction[0], -direction[1], -direction[2]];
    let n_dot_l = dot(n, l).max(0.0);
    // 阴影:往光方向再打一条射线
    let shadowed = if n_dot_l > 0.0 {
        // ★ 阴影射线的起点必须是**真实命中点**(用件中心近似 ⇒ 阴影错乱,实测踩到过)。
        let hit_point = [
            camera.eye[0] + direction[0] * hit_t,
            camera.eye[1] + direction[1] * hit_t,
            camera.eye[2] + direction[2] * hit_t,
        ];
        match intersect(triangles, hit_point, l) {
            Some(_) => 0.0,
            None => 1.0,
        }
    } else {
        0.0
    };
    // 环境项:法线方向(env) + 反射方向(env)
    let mut out = [0.0_f64; 3];
    let (irradiance, specular_env) = match env_map {
        Some(map) => (
            map.irradiance(n),
            map.specular(
                [
                    2.0 * dot(n, v).max(0.0) * n[0] - v[0],
                    2.0 * dot(n, v).max(0.0) * n[1] - v[1],
                    2.0 * dot(n, v).max(0.0) * n[2] - v[2],
                ],
                roughness,
            ),
        ),
        None => ([0.35, 0.36, 0.38], [0.1, 0.1, 0.1]),
    };
    for channel in 0..3 {
        let diffuse_color = base[channel] * (1.0 - metallic);
        let diffuse = diffuse_color * n_dot_l * shadowed;
        let ambient = diffuse_color * irradiance[channel];
        // ★ 镜面环境项:与 C′ 用**同一个有界 Schlick** ⇒ 两个后端口径一致、且不会爆白。
        let f0 = 0.04 + (base[channel] - 0.04) * metallic;
        let fresnel = obs::cprime_shade::env_fresnel(f0, roughness, dot(n, v).max(0.0));
        let specular = fresnel * specular_env[channel] * shadowed;
        let direct = light.intensity[channel] * diffuse;
        out[channel] = (direct + ambient + specular).clamp(0.0, 1.0);
    }
    out
}

/// 射线与三角面相交(最近命中)。
fn intersect(
    triangles: &[([f64; 3], [f64; 3], [f64; 3], usize, [f64; 3])],
    origin: [f64; 3],
    direction: [f64; 3],
) -> Option<Hit> {
    let mut best: Option<Hit> = None;
    for (a, b, c, part_index, normal) in triangles {
        let edge1 = sub(*b, *a);
        let edge2 = sub(*c, *a);
        let pvec = cross(direction, edge2);
        let det = dot(edge1, pvec);
        if det.abs() < 1.0e-12 {
            continue;
        }
        let inv_det = 1.0 / det;
        let tvec = sub(origin, *a);
        let u = dot(tvec, pvec) * inv_det;
        if u < 0.0 || u > 1.0 {
            continue;
        }
        let qvec = cross(tvec, edge1);
        let v = dot(direction, qvec) * inv_det;
        if v < 0.0 || u + v > 1.0 {
            continue;
        }
        let t = dot(edge2, qvec) * inv_det;
        if t <= 1.0e-6 {
            continue;
        }
        if best.as_ref().map(|hit| t < hit.t).unwrap_or(true) {
            // ★ 用资产给的法线(已归一化);退化时才退回面法线。
            let face = normalize(cross(edge1, edge2));
            let chosen = if normal.iter().all(|v| v.is_finite()) {
                *normal
            } else {
                face
            };
            best = Some(Hit {
                t,
                part_index: *part_index,
                normal: chosen,
            });
        }
    }
    best
}

fn read_json(path: &Path, what: &str) -> Result<Json, String> {
    let text = std::fs::read_to_string(path)
        .map_err(|err| format!("读不到{what}文件 {}:{err}", path.display()))?;
    json::parse(&text).map_err(|err| format!("{what}文件 {} 不是合法 JSON:{err}", path.display()))
}

fn sub(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

fn cross(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}

fn normalize(v: [f64; 3]) -> [f64; 3] {
    let length = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt();
    if length <= 1.0e-12 {
        v
    } else {
        [v[0] / length, v[1] / length, v[2] / length]
    }
}
