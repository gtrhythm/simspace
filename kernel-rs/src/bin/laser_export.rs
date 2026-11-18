//! 激光雕刻机空间 —— 导出工具。
//!
//! 三件事:
//! 1. `--definition <路径>`:把**空间定义**写成一份可读、可改的 JSON;
//! 2. `--variant <文件>`(可重复):把**变体覆盖**套上去(装载期参数覆盖);
//! 3. `--out <路径>`:写出一个**完整请求文件**(定义 + 覆盖 + 步数 + 判据),
//!    直接喂 `simspace-kernel --request <文件>`。
//!
//! 变体文件长这样(键 = `<量名>@<归属模式>:<作用对象标识>`;`_` 开头的键是**说明**,会被剥掉):
//!
//! ```jsonc
//! {
//!   "_note": "精细档:200×200×100 mm",
//!   "travel@member:axis_x": 0.2,
//!   "laser_power@member:head": 5.0
//! }
//! ```
//!
//! 依据:[`../../apps/laser-engraver/MODEL.md`](../../apps/laser-engraver/MODEL.md) §5
//! · [`../../conformance/envelope.md`](../../conformance/envelope.md) §2(请求格式)。

use std::path::PathBuf;

use simspace_kernel::json::{self, Json};
use simspace_kernel::jobj;
use simspace_kernel::laser::{laser_engraver_definition, LaserOptions};

const USAGE: &str = "用法:laser_export [--definition <路径>] [--out <请求文件>] \
                     [--variant <变体文件>…] [--batch <批量文件>] [--steps N] [--criterion <判据 id>] \
                     [--targets all_pairs|all_members|<逗号分隔的标识>] \
                     [--travel-x M] [--travel-y M] [--travel-z M] [--power W] \
                     [--belt] [--no-projector] [--cal-interval M]";

fn main() -> std::process::ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut definition_path: Option<PathBuf> = None;
    let mut out_path: Option<PathBuf> = None;
    let mut variants: Vec<PathBuf> = Vec::new();
    let mut batch_path: Option<PathBuf> = None;
    let mut steps: i64 = 30;
    let mut criterion: Option<String> = None;
    let mut targets: String = "all_pairs".to_string();
    let mut options = LaserOptions::default();

    let mut index = 0;
    while index < args.len() {
        let flag = args[index].as_str();
        let mut next = || -> Option<String> {
            index += 1;
            args.get(index).cloned()
        };
        match flag {
            "--definition" => definition_path = next().map(PathBuf::from),
            "--out" => out_path = next().map(PathBuf::from),
            "--variant" => {
                if let Some(path) = next() {
                    variants.push(PathBuf::from(path));
                }
            }
            "--batch" => {
                if let Some(path) = next() {
                    batch_path = Some(PathBuf::from(path));
                }
            }
            "--steps" => {
                if let Some(text) = next() {
                    steps = text.parse().unwrap_or(steps);
                }
            }
            "--criterion" => criterion = next(),
            "--targets" => {
                if let Some(text) = next() {
                    targets = text;
                }
            }
            "--travel-x" => {
                if let Some(text) = next() {
                    options.travel_x = text.parse().unwrap_or(options.travel_x);
                }
            }
            "--travel-y" => {
                if let Some(text) = next() {
                    options.travel_y = text.parse().unwrap_or(options.travel_y);
                }
            }
            "--travel-z" => {
                if let Some(text) = next() {
                    options.travel_z = text.parse().unwrap_or(options.travel_z);
                }
            }
            "--power" => {
                if let Some(text) = next() {
                    options.laser_power = text.parse().unwrap_or(options.laser_power);
                }
            }
            "--belt" => options.screw = false,
            "--no-projector" => options.projector = false,
            "--cal-interval" => {
                if let Some(text) = next() {
                    options.cal_interval = text.parse().unwrap_or(options.cal_interval);
                }
            }
            "--help" | "-h" => {
                println!("{}", USAGE);
                return std::process::ExitCode::SUCCESS;
            }
            other => {
                eprintln!("不认识的参数:{}\n{}", other, USAGE);
                return std::process::ExitCode::from(2);
            }
        }
        index += 1;
    }

    let mut definition = laser_engraver_definition(&options);

    // ★ **步长请求要覆盖整条时间轴**:设置段里的 `step_requests` 是"调用方要多大步子",
    //   它的 `to` 必须覆盖本次运行的总时长(步数 × 步长)⇒ 否则内核在跑完之前就说
    //   "时刻 X 没有覆盖它的步长请求"(NO_STEP_REQUEST)。
    {
        let mut max_step = 0.001_f64;
        if let Some(requests) = definition
            .get("settings")
            .and_then(|settings| settings.get("step_requests"))
            .and_then(|requests| requests.as_arr().cloned())
        {
            if let Some(first) = requests.first() {
                if let Some(value) = first.get("max_step").and_then(|v| v.as_f64()) {
                    max_step = value;
                }
            }
        }
        let horizon = steps as f64 * max_step * 1.2 + 1.0;
        if let Some(requests) = definition
            .get("settings")
            .and_then(|settings| settings.get("step_requests"))
            .and_then(|requests| requests.as_arr().cloned())
        {
            let mut updated = requests;
            for request in updated.iter_mut() {
                if let Some(to) = request.get("to").cloned() {
                    let _ = to;
                }
                request.set("to", Json::from_f64(horizon));
            }
            if let Some(settings) = definition.get("settings").cloned() {
                let mut settings = settings;
                settings.set("step_requests", Json::Arr(updated));
                definition.set("settings", settings);
            }
        }
    }

    // 变体覆盖:后面的变体覆盖前面的(同名以最后一个为准)
    let mut params: Vec<(String, Json)> = Vec::new();
    for path in &variants {
        let text = match std::fs::read_to_string(path) {
            Ok(text) => text,
            Err(err) => {
                eprintln!("读不到变体文件 {}:{}", path.display(), err);
                return std::process::ExitCode::from(2);
            }
        };
        let value = match json::parse(&text) {
            Ok(value) => value,
            Err(err) => {
                eprintln!("变体文件不是合法 JSON {}:{}", path.display(), err);
                return std::process::ExitCode::from(2);
            }
        };
        let items = match value.as_obj() {
            Some(items) => items.clone(),
            None => {
                eprintln!("变体文件必须是一个对象:{}", path.display());
                return std::process::ExitCode::from(2);
            }
        };
        for (key, item) in items {
            if key.starts_with('_') {
                continue; // 说明文字
            }
            match params.iter_mut().find(|(existing, _)| *existing == key) {
                Some(slot) => slot.1 = item,
                None => params.push((key, item)),
            }
        }
    }

    if let Some(path) = &definition_path {
        if let Err(err) = std::fs::write(path, json::to_string_pretty(&definition)) {
            eprintln!("写不了定义文件 {}:{}", path.display(), err);
            return std::process::ExitCode::from(2);
        }
        println!("定义写好了:{}", path.display());
    }

    if let Some(path) = &out_path {
        let mut request: Vec<(String, Json)> = vec![
            ("space_id".to_string(), Json::from_str("laser-engraver")),
            ("definition".to_string(), definition.clone()),
            ("steps".to_string(), Json::from_i64(steps)),
            ("params".to_string(), Json::Obj(params)),
        ];
        if let Some(id) = &criterion {
            // ★ `targets` 三种写法:`all_pairs` / `all_members` / **显式标识数组**。
            //   其它字符串不接受 ⇒ 逗号分隔的写法在这里**转成数组**。
            let target_value = match targets.as_str() {
                "all_pairs" | "all_members" => Json::from_str(&targets),
                other => Json::Arr(
                    other
                        .split(',')
                        .map(|item| item.trim())
                        .filter(|item| !item.is_empty())
                        .map(Json::from_str)
                        .collect(),
                ),
            };
            request.push((
                "judge".to_string(),
                jobj! {
                    "criterion" => Json::from_str(id),
                    "targets" => target_value,
                },
            ));
        }
        // ★ **批量**(变体清单)⇒ 走批量路径,结果进 `ledger` 探针。
        //   批量文件长这样: `[{"id": "p2", "params": {"laser_power@member:head": 2.0}}, …]`
        if let Some(path) = &batch_path {
            let text = match std::fs::read_to_string(path) {
                Ok(text) => text,
                Err(err) => {
                    eprintln!("读不到批量文件 {}:{}", path.display(), err);
                    return std::process::ExitCode::from(2);
                }
            };
            let value = match json::parse(&text) {
                Ok(value) => value,
                Err(err) => {
                    eprintln!("批量文件不是合法 JSON {}:{}", path.display(), err);
                    return std::process::ExitCode::from(2);
                }
            };
            let items = match value.as_arr() {
                Some(items) => items.clone(),
                None => {
                    eprintln!("批量文件必须是一个数组:{}", path.display());
                    return std::process::ExitCode::from(2);
                }
            };
            let mut list: Vec<Json> = Vec::new();
            for item in items {
                let id = match item.get("id").and_then(|v| v.as_str()) {
                    Some(id) if !id.is_empty() => id.to_string(),
                    _ => {
                        eprintln!("批量文件里每个变体都要有显式的 id");
                        return std::process::ExitCode::from(2);
                    }
                };
                let params = item.get("params").cloned().unwrap_or(Json::obj());
                list.push(jobj! {
                    "id" => Json::from_str(&id),
                    "params" => params,
                });
            }
            request.push(("variants".to_string(), Json::Arr(list)));
            request.push((
                "probes".to_string(),
                Json::Arr(vec![Json::from_str("ledger")]),
            ));
        }
        let request = Json::Obj(request);
        if let Err(err) = std::fs::write(path, json::to_string_pretty(&request)) {
            eprintln!("写不了请求文件 {}:{}", path.display(), err);
            return std::process::ExitCode::from(2);
        }
        println!("请求写好了:{}", path.display());
    }

    if definition_path.is_none() && out_path.is_none() {
        println!("{}", json::to_string_pretty(&definition));
    }
    std::process::ExitCode::SUCCESS
}
