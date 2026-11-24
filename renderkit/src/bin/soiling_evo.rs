//! `soiling_evo` —— **观测侧独立演化**(I1 的第一版):让"脏"从物理长出来。
//!
//! ## 做什么
//!
//! 跑内核 N 步(每步一份状态快照)⇒ 按**演化律**把驱动量(位置/速度/机械误差/光功率…)
//! 积分成**表面脏污通道**(`wear` / `oil` / …)⇒ 写出逐步的脏污场。
//!
//! ```text
//! <out>/
//!   manifest.json                 # 演化清单(通道 · 参数 · 统计 · 哈希)
//!   soiling/step_%05d.json       # 每步一份(simspace-soiling/1.0)
//! ```
//!
//! ## 定位(为什么它可以存在)
//!
//! * **观测侧**:它**只读**内核产物、**只写**自己的目录 ⇒ **物理内核不知道它存在**
//!   ⇒ 判定结论**必然**不受影响(这不是"靠声明保证",是**结构保证**)。
//! * **不新增系统概念**:六类 / 三动作 / 四槽**一条都没动**;它就是一个**外部程序**。
//! * **演化律是外部函数**:在系统之外(与框架的第一性一致)。
//!
//! ## 演化律(`simspace-soiling-law/1.0`)
//!
//! 每条通道声明:驱动量(用状态记录里的**归属键**定位)· 速率 · 增益 · 饱和 · 衰减,
//! 以及**观感后果**(颜色 / 粗糙度 / 混合比例)—— 观感后果只影响渲染,**不进任何判定记录**。
//!
//! ```jsonc
//! { "format": "simspace-soiling-law/1.0",
//!   "channels": [
//!     { "id": "wear", "part_id": "laser_head",
//!       "driver": { "owner": "axis_x+head", "owner_kind": "pair",
//!                   "target_id": "head_x", "name": "backlash_err" },
//!       "rate": 2.0, "gain": 1.0, "saturation": 1.0, "decay": 0.0,
//!       "look": { "color": [0.30, 0.29, 0.28], "roughness_delta": 0.05, "mix": 0.6 } },
//!     { "id": "oil", "part_id": "workpiece",
//!       "driver": { "owner": "head", "owner_kind": "member",
//!                   "target_id": "head", "name": "beam_power" },
//!       "rate": 0.05, "gain": 0.01, "saturation": 0.6, "decay": 0.001,
//!       "look": { "color": [0.18, 0.15, 0.12], "roughness_delta": -0.05, "mix": 0.5 } }
//!   ] }
//! ```
//!
//! ## 用法
//!
//! ```text
//! soiling_evo --space <空间定义.json> --map <视觉映射表.json> --law <演化律.json>
//!              --steps <N> --out <目录>
//! ```
//!
//! 退出码:`0` 成功 · `1` 输入/内核有问题(未产出) · `2` 用法错。

use std::path::{Path, PathBuf};

use simspace_kernel::canonical::canonical_hash;
use simspace_kernel::json::{self, Json};

// ★ 观测侧几何与状态的**唯一一份口径**(与光栅化器同源)。
// ★ 观测侧口径与渲染实现**住在库里** ⇒ 这里直接用,不再复制一份源码。
use renderkit::obs;

use simspace_kernel::jobj;

/// 演化律格式。
const LAW_FORMAT: &str = "simspace-soiling-law/1.0";
/// 脏污场格式。
const FIELD_FORMAT: &str = "simspace-soiling/1.0";

/// 一条通道(演化律里的一条)。
struct Channel {
    id: String,
    part_id: String,
    owner: String,
    owner_kind: String,
    target_id: String,
    name: String,
    rate: f64,
    gain: f64,
    saturation: f64,
    decay: f64,
    look_color: [f64; 3],
    look_roughness: f64,
    look_mix: f64,
    /// ★ **面级规则**:每条规则 = (面集合, 权重)。
    ///   规则名:`leading`(迎着运动方向的面)/ `top`(顶面)/ `bottom`(底面)/ `all`(整件)。
    ///   默认 `all` ⇒ 与第一版(整件一个值)一致。
    ///   ★ **权重**让"同一个驱动在不同面上强度不同"⇒ 物理高值区与脏污高值区**不再重合**
    ///   ⇒ 召回率(MP-1a)才**有鉴别力**(否则恒为 1)。
    face_rules: Vec<(Vec<usize>, f64)>,
    /// ★ 运动轴(`x`/`y`/`z`)—— `leading` 规则用它判断"哪个面迎着运动"。
    motion_axis: Option<String>,
    /// ★ **清洁事件**:哪些步上"被擦过"(值乘以 `clean_factor`)。
    ///   ⇒ 这是**非平稳性**的来源(§6 MP-1c):贴图永远是静态的,演化可以"某处后来变干净"。
    clean_steps: Vec<i64>,
    /// 清洁事件的力度(0…1;乘到值上)。
    clean_factor: f64,
}

/// 解析演化律的 `faces` 段 ⇒ [(面集合, 权重)]。
///
/// ★ 支持两种写法:
///   · `"faces": "leading"`(旧写法,权重 1.0);
///   · `"faces": [{"rule": "leading", "weight": 1.0}, {"rule": "top", "weight": 0.2}]`。
pub fn parse_face_rules(
    faces: Option<&Json>,
    motion_axis: Option<&Json>,
) -> Vec<(Vec<usize>, f64)> {
    let axis = motion_axis
        .and_then(|value| value.as_str())
        .unwrap_or("")
        .to_string();
    let rule_faces = |rule: &str| -> Vec<usize> {
        match rule {
            // ★ 迎着运动方向的面:沿 +x 运动 ⇒ **-x 面**被磨。
            "leading" => match axis.as_str() {
                "x" => vec![1],
                "y" => vec![3],
                "z" => vec![5],
                _ => vec![0, 1, 2, 3, 4, 5],
            },
            "top" => vec![4],
            "bottom" => vec![5],
            _ => vec![0, 1, 2, 3, 4, 5],
        }
    };
    match faces {
        Some(Json::Str(text)) => vec![(rule_faces(text), 1.0)],
        Some(Json::Arr(items)) => items
            .iter()
            .map(|item| {
                let rule = item
                    .get("rule")
                    .and_then(|value| value.as_str())
                    .unwrap_or("all");
                let weight = item
                    .get("weight")
                    .and_then(|value| value.as_f64())
                    .unwrap_or(1.0)
                    .clamp(0.0, 10.0);
                (rule_faces(rule), weight)
            })
            .collect(),
        _ => vec![(vec![0, 1, 2, 3, 4, 5], 1.0)],
    }
}

fn main() -> std::process::ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut space_path: Option<PathBuf> = None;
    let mut map_path: Option<PathBuf> = None;
    let mut law_path: Option<PathBuf> = None;
    let mut out_dir: Option<PathBuf> = None;
    let mut steps: i64 = 0;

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
            "--law" => law_path = value().map(PathBuf::from),
            "--out" => out_dir = value().map(PathBuf::from),
            "--steps" => steps = value().and_then(|v| v.parse::<i64>().ok()).unwrap_or(0),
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
    let law_path = match law_path {
        Some(path) => path,
        None => return usage("--law 后面要有路径"),
    };
    let out_dir = match out_dir {
        Some(path) => path,
        None => return usage("--out 后面要有路径"),
    };
    if steps < 1 {
        return usage("--steps 至少要 1");
    }
    // ★ **MP-5 · 有界终止**:演化的工作量与步数线性相关 ⇒ 必须有上限,
    //   否则"给一个巨大的步数"就等于"让程序跑不完"⇒ 明确拒绝(结构化错误),不硬跑。
    const MAX_STEPS: i64 = 100_000;
    if steps > MAX_STEPS {
        eprintln!(
            "⛔ 步数 {steps} 超过上限 {MAX_STEPS} ⇒ 拒绝(演化必须**有界终止**)"
        );
        return std::process::ExitCode::from(1);
    }

    match evolve(&space_path, &map_path, &law_path, &out_dir, steps) {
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
         用法:soiling_evo --space <空间定义.json> --map <视觉映射表.json> \\\n\
         \x20             --law <演化律.json> --steps <N> --out <目录>"
    );
    std::process::ExitCode::from(2)
}

/// 读演化律。
fn read_law(path: &Path) -> Result<Vec<Channel>, String> {
    let value = read_json(path, "演化律")?;
    let format = value
        .get("format")
        .and_then(|v| v.as_str())
        .ok_or_else(|| format!("{}:缺 format", path.display()))?;
    if format != LAW_FORMAT {
        return Err(format!(
            "{}:format = {format:?} ≠ {LAW_FORMAT}",
            path.display()
        ));
    }
    let items = value
        .get("channels")
        .and_then(|v| v.as_arr())
        .ok_or_else(|| format!("{}:缺 channels", path.display()))?;
    let mut out: Vec<Channel> = Vec::new();
    for (index, item) in items.iter().enumerate() {
        let where_ = format!("channels[{index}]");
        let text = |key: &str| -> Result<String, String> {
            item.get(key)
                .and_then(|v| v.as_str())
                .map(|t| t.to_string())
                .ok_or_else(|| format!("{where_}:缺 {key}"))
        };
        let driver = item
            .get("driver")
            .ok_or_else(|| format!("{where_}:缺 driver"))?;
        let driver_text = |key: &str| -> Result<String, String> {
            driver
                .get(key)
                .and_then(|v| v.as_str())
                .map(|t| t.to_string())
                .ok_or_else(|| format!("{where_}.driver:缺 {key}"))
        };
        let look = item.get("look").cloned().unwrap_or_else(Json::obj);
        let look_color = look
            .get("color")
            .and_then(|v| v.as_arr())
            .map(|values| {
                [
                    values.first().and_then(|v| v.as_f64()).unwrap_or(0.2),
                    values.get(1).and_then(|v| v.as_f64()).unwrap_or(0.2),
                    values.get(2).and_then(|v| v.as_f64()).unwrap_or(0.2),
                ]
            })
            .unwrap_or([0.2, 0.2, 0.2]);
        // ★ **面规则必须在词汇表里**(不许静默回落成 "all")——
        //   静默回落 = 脏污悄悄跑到别的面上 ⇒ 观测结果与声明不符。
        // ★ `faces` 可以是字符串(旧写法)或规则数组(带权重)。
        let face_names: Vec<String> = match item.get("faces") {
            Some(Json::Str(text)) => vec![text.clone()],
            Some(Json::Arr(items)) => items
                .iter()
                .map(|entry| {
                    entry
                        .get("rule")
                        .and_then(|value| value.as_str())
                        .unwrap_or("all")
                        .to_string()
                })
                .collect(),
            _ => vec!["all".to_string()],
        };
        for name in &face_names {
            if !matches!(name.as_str(), "all" | "leading" | "top" | "bottom") {
                return Err(format!(
                    "{where_}:faces 里有不认识的面规则 {name:?}(只认识 all / leading / top / bottom)"
                ));
            }
        }
        let motion_axis = item
            .get("motion_axis")
            .and_then(|v| v.as_str())
            .map(|text| text.to_string());
        if face_names.iter().any(|name| name == "leading") {
            match motion_axis.as_deref() {
                Some("x") | Some("y") | Some("z") => {}
                _ => {
                    return Err(format!(
                        "{where_}:faces = leading ⇒ 必须写 motion_axis(x / y / z)"
                    ))
                }
            }
        }
        out.push(Channel {
            id: text("id")?,
            part_id: text("part_id")?,
            owner: driver_text("owner")?,
            owner_kind: driver_text("owner_kind")?,
            target_id: driver_text("target_id")?,
            name: driver_text("name")?,
            rate: item.get("rate").and_then(|v| v.as_f64()).unwrap_or(0.0),
            gain: item.get("gain").and_then(|v| v.as_f64()).unwrap_or(1.0),
            saturation: item
                .get("saturation")
                .and_then(|v| v.as_f64())
                .unwrap_or(1.0)
                .max(0.0),
            decay: item.get("decay").and_then(|v| v.as_f64()).unwrap_or(0.0),
            look_color,
            look_roughness: look
                .get("roughness_delta")
                .and_then(|v| v.as_f64())
                .unwrap_or(0.0),
            look_mix: look.get("mix").and_then(|v| v.as_f64()).unwrap_or(0.5),
            face_rules: parse_face_rules(item.get("faces"), item.get("motion_axis")),
            motion_axis,
            // ★ 清洁事件:`{"at_steps": [..]}` 或 `{"every": N}`(每 N 步擦一次)。
            clean_steps: match item.get("clean") {
                Some(clean) => {
                    let mut steps: Vec<i64> = Vec::new();
                    if let Some(list) = clean.get("at_steps").and_then(|v| v.as_arr()) {
                        for value in list {
                            if let Some(step) = value.as_i64() {
                                steps.push(step);
                            }
                        }
                    }
                    if let Some(every) = clean.get("every").and_then(|v| v.as_i64()) {
                        if every > 0 {
                            let mut step = every;
                            while step <= 100_000 {
                                steps.push(step);
                                step += every;
                            }
                        }
                    }
                    steps.sort_unstable();
                    steps.dedup();
                    steps
                }
                None => Vec::new(),
            },
            clean_factor: item
                .get("clean")
                .and_then(|clean| clean.get("factor"))
                .and_then(|v| v.as_f64())
                .unwrap_or(1.0)
                .clamp(0.0, 1.0),
        });
    }
    if out.is_empty() {
        return Err("演化律里没有通道".to_string());
    }
    Ok(out)
}

fn read_json(path: &Path, what: &str) -> Result<Json, String> {
    let text = std::fs::read_to_string(path)
        .map_err(|err| format!("读不到{what}文件 {}:{err}", path.display()))?;
    json::parse(&text).map_err(|err| format!("{what}文件 {} 不是合法 JSON:{err}", path.display()))
}

/// 演化主流程。
fn evolve(
    space_path: &Path,
    map_path: &Path,
    law_path: &Path,
    out_dir: &Path,
    steps: i64,
) -> Result<String, String> {
    let definition = read_json(space_path, "空间定义")?;
    let map = read_json(map_path, "视觉映射表")?;
    let channels = read_law(law_path)?;

    // 装配件清单(只为知道"这些件存在";演化律自己声明驱动哪个件)。
    let members = obs::collect_members(&definition)?;
    let entries = obs::collect_map_entries(&map)?;
    let decls = obs::collect_member_decls(&map);
    let (parts, _skipped) = obs::resolve_parts(&members, &entries, &decls)?;
    let known: Vec<String> = parts.iter().map(|part| part.part_id.clone()).collect();
    for channel in &channels {
        if !known.contains(&channel.part_id) {
            return Err(format!(
                "演化律的通道 {} 指向不存在的装配件 {}",
                channel.id, channel.part_id
            ));
        }
    }

    let (snapshots, _envelope) = obs::run_kernel_snapshots(&definition, steps, None, None)?;

    let out_dir = out_dir.join("soiling");
    std::fs::create_dir_all(&out_dir)
        .map_err(|err| format!("建不了目录 {}:{err}", out_dir.display()))?;

    // 演化状态:通道 id ⇒ 当前值(全部从 0 起 ⇒ "没有使用痕迹"是缺省)。
    // ★ 值按**面**存:每通道 6 个(轴 x/y/z × 正/负)。
    //   `all` 规则 ⇒ 六个面同值(与第一版的"整件一个值"等价);
    //   `leading`/`top` ⇒ 只有指定的面累加 ⇒ **面级**分布。
    const FACES: usize = 6;
    let mut values: Vec<f64> = vec![0.0; channels.len() * FACES];
    // ★ **每通道每面的驱动暴露量**(累加)⇒ MP-1a 的召回率要用。
    let mut driver_exposure: Vec<f64> = vec![0.0; channels.len() * FACES];
    let mut frames: Vec<Json> = Vec::new();
    let mut driver_history: Vec<Vec<f64>> = Vec::new();
    // ★ **每通道的逐步序列**(内存里的真值)⇒ 统计用它,而不是"写出去又读回来"的帧
    //   (帧里的浮点被四舍五入 ⇒ **微小的下降会被抹掉** ⇒ 回退事件就检测不到了)。
    let mut series_values: Vec<Vec<f64>> = vec![Vec::new(); channels.len()];

    for (index, snapshot) in snapshots.iter().enumerate() {
        let step = snapshot.get("step").and_then(|v| v.as_i64()).unwrap_or(index as i64);
        let time_s = snapshot.get("time").and_then(|v| v.as_f64()).unwrap_or(0.0);
        let dt = if index == 0 {
            0.0
        } else {
            let previous = snapshots[index - 1]
                .get("time")
                .and_then(|v| v.as_f64())
                .unwrap_or(0.0);
            (time_s - previous).max(0.0)
        };
        let records = obs::snapshot_records(snapshot);
        let mut drivers: Vec<f64> = Vec::with_capacity(channels.len());
        for (channel_index_value, channel) in channels.iter().enumerate() {
            let driver = records
                .iter()
                .find(|record| {
                    record.0 == channel.owner
                        && record.1 == channel.owner_kind
                        && record.2 == channel.target_id
                        && record.3 == channel.name
                })
                .map(|record| record.4)
                .unwrap_or(0.0);
            drivers.push(driver);
            // ★ **按位置索引**(不是按 id):同一个 id 可以出现在**不同件**上
            //   (例如两个件都叫 "wear")⇒ 按 id 索引会把值写到别的通道上(已修的坑)。
            // ★ 演化律:增量 = 速率 × 增益 × max(0, 驱动量) × dt;再饱和、再衰减。
            let increment = channel.rate * channel.gain * driver.max(0.0) * dt;
            // ★ **哪些面**吃到这个增量(每条规则带自己的权重)。
            let face_indices: Vec<usize> = channel
                .face_rules
                .iter()
                .flat_map(|(faces, _)| faces.iter().copied())
                .collect();
            // ★ 每面的权重(同一面被多条规则命中 ⇒ 取最大权重)。
            let face_weight = |face: usize| -> f64 {
                channel
                    .face_rules
                    .iter()
                    .filter(|(faces, _)| faces.contains(&face))
                    .map(|(_, weight)| *weight)
                    .fold(0.0_f64, f64::max)
            };
            // ★ **清洁事件**:这一步"被擦过" ⇒ 值乘以力度(⇒ 出现"变干净"的回退事件)。
            let cleaning = channel.clean_steps.contains(&step);
            for face in face_indices {
                if cleaning {
                    values[channel_index_value * FACES + face] *= channel.clean_factor;
                }
                let weight = face_weight(face);
                // ★ 驱动暴露量(按面权重累加)⇒ "脏污高值区"应当覆盖"物理高值区"(MP-1a)。
                driver_exposure[channel_index_value * FACES + face] += driver.max(0.0) * dt * weight;
                let value = &mut values[channel_index_value * FACES + face];
                *value = (*value + increment * weight).min(channel.saturation);
                *value -= channel.decay * *value * dt;
                if *value < 0.0 {
                    *value = 0.0;
                }
            }
        }
        driver_history.push(drivers.clone());
        for (channel_index_value, _) in channels.iter().enumerate() {
            let face_max = (0..FACES)
                .map(|face| values[channel_index_value * FACES + face])
                .fold(0.0_f64, f64::max);
            series_values[channel_index_value].push(face_max);
        }

        // 写出这一步的脏污场(**按件分组**,每件含它的各条通道)
        let mut by_part: Vec<(String, Json)> = Vec::new();
        let mut part_ids: Vec<String> = Vec::new();
        for channel in channels.iter() {
            if !part_ids.contains(&channel.part_id) {
                part_ids.push(channel.part_id.clone());
            }
        }
        for part_id in &part_ids {
            let mut entry = Json::obj();
            let mut channels_json = Json::obj();
            for (index, channel) in channels.iter().enumerate() {
                if &channel.part_id != part_id {
                    continue;
                }
                let faces: Vec<f64> = (0..FACES)
                    .map(|face| values[index * FACES + face])
                    .collect();
                let face_max = faces.iter().copied().fold(0.0_f64, f64::max);
                // ★ 每条通道带:**值 + 面级分布(6 个)+ 观感后果**
                //   ⇒ 场文件**自描述** ⇒ 渲染器不必再读演化律(少一处"两套真相")。
                channels_json.set(
                    &channel.id,
                    jobj! {
                        "value" => Json::from_f64(face_max),
                        "faces" => Json::arr(faces.iter().map(|value| Json::from_f64(*value)).collect()),
                        "look" => jobj! {
                            "color" => Json::arr(vec![
                                Json::from_f64(channel.look_color[0]),
                                Json::from_f64(channel.look_color[1]),
                                Json::from_f64(channel.look_color[2]),
                            ]),
                            "roughness_delta" => Json::from_f64(channel.look_roughness),
                            "mix" => Json::from_f64(channel.look_mix),
                        },
                    },
                );
            }
            entry.set("part_id", Json::from_str(part_id));
            entry.set("channels", channels_json);
            by_part.push((part_id.clone(), entry));
        }
        let mut field = Json::obj();
        field.set("format", Json::from_str(FIELD_FORMAT));
        field.set("step", Json::from_i64(step));
        field.set("time_s", Json::from_f64(time_s));
        field.set(
            "law_hash",
            Json::from_str(&format!("sha256:{}", canonical_hash(&read_json(law_path, "演化律")?))),
        );
        field.set("parts", Json::arr(by_part.into_iter().map(|(_, v)| v).collect()));
        let file_name = format!("step_{step:05}.json");
        std::fs::write(out_dir.join(&file_name), json::to_string_pretty(&field))
            .map_err(|err| format!("写不了 {}:{err}", file_name))?;

        let mut entry = Json::obj();
        entry.set("step", Json::from_i64(step));
        entry.set("time_s", Json::from_f64(time_s));
        entry.set("file", Json::from_str(&format!("soiling/{file_name}")));
        entry.set(
            "values",
            Json::arr(
                channels
                    .iter()
                    .enumerate()
                    .map(|(index, channel)| {
                        let face_max = (0..FACES)
                            .map(|face| values[index * FACES + face])
                            .fold(0.0_f64, f64::max);
                        jobj! {
                            "id" => Json::from_str(&channel.id),
                            "part_id" => Json::from_str(&channel.part_id),
                            "value" => Json::from_f64(face_max),
                            "faces" => Json::arr(
                                (0..FACES)
                                    .map(|face| Json::from_f64(values[index * FACES + face]))
                                    .collect(),
                            ),
                        }
                    })
                    .collect(),
            ),
        );
        frames.push(entry);
    }

    // ---- 统计(可机检的自证)----
    let mut stats: Vec<Json> = Vec::new();
    for (index, channel) in channels.iter().enumerate() {
        let series: Vec<f64> = series_values[index].clone();
        let driver_series: Vec<f64> = driver_history
            .iter()
            .map(|row| row.get(index).copied().unwrap_or(0.0))
            .collect();
        let final_value = series.last().copied().unwrap_or(0.0);
        let mean = if series.is_empty() {
            0.0
        } else {
            series.iter().sum::<f64>() / series.len() as f64
        };
        let variance = if series.is_empty() {
            0.0
        } else {
            series
                .iter()
                .map(|value| (value - mean) * (value - mean))
                .sum::<f64>()
                / series.len() as f64
        };
        // ★ **累计量与"瞬时驱动量"的秩相关没有意义**(累积必然单调)⇒
        //   正确的度量是**每步增量**与驱动量的秩相关。
        // ★ **饱和段要剔除**:饱和是**建模选择**(不是物理事实)⇒ 饱和之后的增量恒为 0,
        //   把它算进去会把相关性**测反**(这正是本轮实测踩到的坑)。
        let mut increments: Vec<f64> = Vec::with_capacity(series.len());
        let mut previous = 0.0_f64;
        for value in &series {
            increments.push(value - previous);
            previous = *value;
        }
        let saturation = channels[index].saturation;
        let unsaturated = series
            .iter()
            .position(|value| *value >= saturation - 1.0e-9)
            .unwrap_or(series.len());
        let usable = unsaturated.max(2).min(series.len());
        let rank_correlation = spearman(&increments[..usable], &driver_series[..usable]);
        let driver_constant = driver_series
            .iter()
            .all(|value| (value - driver_series[0]).abs() < 1.0e-12);
        // ★ **MP-1a · 召回率**:脏污高值区 ⊇ 物理高值区。
        //   两个"高值区"都按各自的最大值的一半划 ⇒ 口径一致、可比。
        let faces: Vec<(f64, f64)> = (0..FACES)
            .map(|face| {
                (
                    values[index * FACES + face],
                    driver_exposure[index * FACES + face],
                )
            })
            .collect();
        let soiling_max = faces.iter().map(|(value, _)| *value).fold(0.0_f64, f64::max);
        let driver_max = faces.iter().map(|(_, value)| *value).fold(0.0_f64, f64::max);
        let driver_high: Vec<usize> = faces
            .iter()
            .enumerate()
            .filter(|(_, (_, exposure))| driver_max > 0.0 && *exposure >= driver_max * 0.5)
            .map(|(face, _)| face)
            .collect();
        let covered = driver_high
            .iter()
            .filter(|face| soiling_max > 0.0 && values[index * FACES + **face] >= soiling_max * 0.5)
            .count();
        let recall = if driver_high.is_empty() {
            1.0
        } else {
            covered as f64 / driver_high.len() as f64
        };
        // ★ **MP-1c · 非平稳性**:存在"某处后来变干净"(值下降)⇒ 回退事件数 > 0。
        let mut backtrack_events = 0usize;
        for step in 1..series.len() {
            if series[step] < series[step - 1] - 1.0e-12 {
                backtrack_events += 1;
            }
        }
        stats.push(jobj! {
            "id" => Json::from_str(&channel.id),
            "part_id" => Json::from_str(&channel.part_id),
            "final" => Json::from_f64(final_value),
            "mean" => Json::from_f64(mean),
            "stddev" => Json::from_f64(variance.sqrt()),
            "coefficient_of_variation" => Json::from_f64(if mean.abs() > 1.0e-9 {
                variance.sqrt() / mean
            } else {
                0.0
            }),
            "rank_correlation_increment_with_driver" => Json::from_f64(rank_correlation),
            "driver_is_constant" => Json::Bool(driver_constant),
            "unsaturated_steps" => Json::from_i64(usable as i64),
            "saturated" => Json::Bool(unsaturated < series.len()),
            "correlation_note" => Json::from_str(
                "度量的是**每步增量**与驱动量的秩相关(累计量与瞬时驱动量的相关没有意义)",
            ),
            "driver" => Json::from_str(&channel.name),
            // ★ MP-1a:脏污高值区对物理高值区的**召回率**。
            "recall_dirty_over_driver" => Json::from_f64(recall),
            "driver_high_faces" => Json::from_i64(driver_high.len() as i64),
            "soiling_high_faces" => Json::from_i64(
                faces
                    .iter()
                    .filter(|(value, _)| soiling_max > 0.0 && *value >= soiling_max * 0.5)
                    .count() as i64,
            ),
            // ★ MP-1c:回退事件数(= "某处后来变干净"的次数)。
            "backtrack_events" => Json::from_i64(backtrack_events as i64),
            "clean_steps" => Json::arr(
                channel
                    .clean_steps
                    .iter()
                    .take(16)
                    .map(|step| Json::from_i64(*step))
                    .collect(),
            ),
            "clean_factor" => Json::from_f64(channel.clean_factor),
        });
    }

    let mut manifest = Json::obj();
    manifest.set("format", Json::from_str("simspace-soiling-manifest/1.0"));
    manifest.set("generated_by", Json::from_str("soiling_evo/1.0"));
    manifest.set("law_format", Json::from_str(LAW_FORMAT));
    manifest.set("field_format", Json::from_str(FIELD_FORMAT));
    manifest.set("frames", Json::arr(frames.clone()));
    manifest.set("stats", Json::arr(stats));
    manifest.set(
        "note",
        Json::from_str(
            "观测侧独立演化:只读内核产物、只写自己的目录 ⇒ 判定结论不受影响(结构保证)",
        ),
    );
    std::fs::write(out_dir.join("../manifest.json"), json::to_string_pretty(&manifest))
        .map_err(|err| format!("写不了 manifest.json:{err}"))?;

    Ok(format!(
        "脏污演化:{} 步 · {} 条通道 ⇒ {}",
        frames.len(),
        channels.len(),
        out_dir.display()
    ))
}

/// **Spearman 秩相关**——"脏污与驱动量是否同向"的度量。
pub fn spearman(x: &[f64], y: &[f64]) -> f64 {
    let n = x.len().min(y.len());
    if n < 2 {
        return 0.0;
    }
    let rx = ranks(&x[..n]);
    let ry = ranks(&y[..n]);
    let mx = rx.iter().sum::<f64>() / n as f64;
    let my = ry.iter().sum::<f64>() / n as f64;
    let mut num = 0.0;
    let mut dx = 0.0;
    let mut dy = 0.0;
    for index in 0..n {
        let a = rx[index] - mx;
        let b = ry[index] - my;
        num += a * b;
        dx += a * a;
        dy += b * b;
    }
    if dx <= 1.0e-12 || dy <= 1.0e-12 {
        return 0.0;
    }
    num / (dx.sqrt() * dy.sqrt())
}

/// 秩(平均秩,处理并列)。
fn ranks(values: &[f64]) -> Vec<f64> {
    let mut order: Vec<usize> = (0..values.len()).collect();
    order.sort_by(|a, b| {
        values[*a]
            .partial_cmp(&values[*b])
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    let mut out = vec![0.0; values.len()];
    let mut index = 0usize;
    while index < order.len() {
        let mut end = index;
        while end + 1 < order.len()
            && (values[order[end + 1]] - values[order[index]]).abs() < 1.0e-12
        {
            end += 1;
        }
        let average = (index + end) as f64 / 2.0 + 1.0;
        for slot in index..=end {
            out[order[slot]] = average;
        }
        index = end + 1;
    }
    out
}
