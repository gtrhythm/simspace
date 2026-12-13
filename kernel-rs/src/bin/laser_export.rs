//! 激光雕刻机空间 —— 导出工具。
//!
//! ★★ **空间定义是唯一真源**:`apps/laser-engraver/space/le-engraver.json`。
//!
//!   * **真源** = 空间定义文件(手写、可读、带出处、带几何属性与相机成员)。
//!   * **参考实现** = [`simspace_kernel::laser::laser_engraver_definition()`](../../src/laser.rs)
//!     —— 它是"同一份定义"的 Rust 现场构造,**供其它工具用**
//!     (`gen_cases` / `le_video` / `parts_audit` / `machine_dim` 这四个二进制还在用)。
//!     两者**应当逐字段一致**;一致性由 `definition_check` 这个二进制守着(它的判据 ⑥
//!     "定义一致性对照"):`cargo run --release --bin definition_check`
//!     —— 实测:**0 项值冲突**(真漂移),**56 项只在空间定义有**(预期内:geom_* 几何属性
//!     与 `camera` 成员),**0 项只在参考实现有**。
//!
//!   ⇒ 本文件**不再**引用 `laser.rs`:导出路径只认空间定义,这是"真源"落到代码上的保证。
//!
//! 三件事:
//! 1. `--space <路径>`:读**空间定义**当 definition 的来源
//!    (默认 `apps/laser-engraver/space/le-engraver.json`;`-` = 从标准输入读);
//!    读进来先**校验**(内核装载期 `load_space` + `apply_overrides`)⇒ 失败给出**结构化、可定位**的错误;
//! 2. `--variant <文件>`(可重复)+ CLI 快捷开关:都是**装载期属性覆盖**,
//!    键格式 `<量名>@<归属模式>:<作用对象标识>`(见 `loader::parse_override_key`);
//!    **后面的覆盖前面的**(变体之间、变体与 CLI 之间都是这个顺序 ⇒ CLI 压过变体);
//! 3. `--out <路径>`:写出一个**完整请求文件**(定义 + 覆盖 + 步数 + 判据),
//!    直接喂 `simspace-kernel --request <文件>`。
//!
//! `--definition <路径>`:把**最终定义**(空间定义 + CLI 覆盖)写成可读 JSON。
//!
//! 覆盖键长这样(与变体文件同一套机制;`_` 开头的键是**说明**,会被剥掉):
//!
//! ```jsonc
//! {
//!   "_note": "精细档:200×200×100 mm",
//!   "travel@member:axis_x": 0.2,
//!   "laser_power@member:head": 5.0
//! }
//! ```
//!
//! ★ **覆盖不许跑到内核才炸**:导出时先用内核自己的 `apply_overrides` 预检一遍
//!   (键不存在 ⇒ `OVERRIDE_UNKNOWN_QUANTITY`;作用对象不存在 ⇒ `OVERRIDE_UNKNOWN_TARGET`)
//!   ⇒ 导出阶段就报出来,退出码非 0。
//!
//! 依据:[`../../apps/laser-engraver/MODEL.md`](../../apps/laser-engraver/MODEL.md) §5
//! · [`../../conformance/envelope.md`](../../conformance/envelope.md) §2(请求格式)。

use std::path::PathBuf;

use simspace_kernel::definitions::Mode;
use simspace_kernel::errors::StructuredError;
use simspace_kernel::json::{self, Json};
use simspace_kernel::jobj;
use simspace_kernel::{fixtures, loader};

/// 空间定义的默认位置(相对仓库根)。
const DEFAULT_SPACE: &str = "apps/laser-engraver/space/le-engraver.json";

/// 空间 id(请求里的 `space_id`)。
const SPACE_ID: &str = "laser-engraver";

const USAGE: &str = "用法:laser_export [--space <空间定义路径|->] [--definition <路径>] \
                     [--out <请求文件>] [--variant <变体文件>…] [--batch <批量文件>] \
                     [--steps N] [--criterion <判据 id>] \
                     [--targets all_pairs|all_members|<逗号分隔的标识>] \
                     [--travel-x M] [--travel-y M] [--travel-z M] [--power W] \
                     [--belt] [--no-projector] [--cal-interval M]

  --space <路径>   空间定义(唯一真源);默认 apps/laser-engraver/space/le-engraver.json;`-` = 标准输入
  --definition <路径> 把最终定义(空间定义 + CLI 覆盖)写成可读 JSON
  --variant <文件>  装载期属性覆盖(可重复;后面的覆盖前面的)
  --out <路径>      写出完整请求文件(定义 + 覆盖 + 步数 + 判据)
  --batch <文件>    批量变体清单(结果进 ledger 探针)
  --travel-x/y/z M  行程覆盖:travel@member:axis_x|axis_y|axis_z
  --power W         激光功率覆盖:laser_power@member:head
  --belt            传动方式覆盖:motion@member:axis_x|axis_y|axis_z = \"belt\"
                    (只改传动方式属性;完整的同步带参数档见 apps/laser-engraver/variants/belt.json)
  --no-projector    投影头装没装:proj_installed@member:projector = 0
  --cal-interval M  标定间隔覆盖:cal_interval@pair:head_x|head_y|head_z|head_a";

// ---- 失败 -------------------------------------------------------------------

/// 导出阶段的失败(带结构化错误 ⇒ 退出码非 0,绝不 panic)。
struct Fail {
    /// 人读的一行话
    message: String,
    /// 内核给的结构化错误(可选)⇒ 原样打出来,便于定位
    structured: Option<Json>,
    /// 退出码
    code: i32,
}

impl Fail {
    fn plain(message: impl Into<String>) -> Fail {
        Fail {
            message: message.into(),
            structured: None,
            code: 2,
        }
    }

    /// 内核的结构化错误 ⇒ 分类决定退出码(`errors::category_exit`)。
    fn structured(message: impl Into<String>, error: &StructuredError) -> Fail {
        Fail {
            message: message.into(),
            structured: Some(error.to_json()),
            code: error.exit_code(),
        }
    }
}

fn report(fail: &Fail) -> std::process::ExitCode {
    eprintln!("导出失败:{}", fail.message);
    if let Some(structured) = &fail.structured {
        eprintln!("{}", json::to_string_pretty(structured));
    }
    std::process::ExitCode::from(fail.code as u8)
}

// ---- 入口 -------------------------------------------------------------------

fn main() -> std::process::ExitCode {
    match run() {
        Ok(code) => code,
        Err(fail) => report(&fail),
    }
}

fn run() -> Result<std::process::ExitCode, Fail> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut space_arg: Option<String> = None;
    let mut definition_path: Option<PathBuf> = None;
    let mut out_path: Option<PathBuf> = None;
    let mut variants: Vec<PathBuf> = Vec::new();
    let mut batch_path: Option<PathBuf> = None;
    let mut steps: i64 = 30;
    let mut criterion: Option<String> = None;
    let mut targets: String = "all_pairs".to_string();
    // CLI 快捷开关 ⇒ 属性覆盖(与变体文件同一套机制)
    let mut cli_overrides: Vec<(String, Json)> = Vec::new();
    // ★ 探针(可配)：默认只要台账;要**帧**(逐时间步的成员量)就加 snapshots
    //   ⇒ 帧现在可以被单独落成 L1 形状的帧存储(tools/package/sim_frames.py),
    //     不必再把几十万帧塞在 JSON 信封里。
    let mut probes: Vec<String> = vec!["ledger".to_string()];

    let mut index = 0;
    while index < args.len() {
        let flag = args[index].as_str();
        let mut next = || -> Option<String> {
            index += 1;
            args.get(index).cloned()
        };
        match flag {
            "--space" => space_arg = next(),
            "--definition" => definition_path = next().map(PathBuf::from),
            "--out" => out_path = next().map(PathBuf::from),
            "--variant" => {
                if let Some(path) = next() {
                    variants.push(PathBuf::from(path));
                }
            }
            "--probes" => {
                let text = next().ok_or_else(|| Fail::plain("--probes 后面要有列表(逗号分隔)"))?;
                probes = text
                    .split(',')
                    .map(|x| x.trim().to_string())
                    .filter(|x| !x.is_empty())
                    .collect();
            }
            "--batch" => {
                if let Some(path) = next() {
                    batch_path = Some(PathBuf::from(path));
                }
            }
            "--steps" => {
                if let Some(text) = next() {
                    steps = text
                        .parse()
                        .map_err(|_| Fail::plain(format!("--steps 要一个整数:{}", text)))?;
                }
            }
            "--criterion" => criterion = next(),
            "--targets" => {
                if let Some(text) = next() {
                    targets = text;
                }
            }
            "--travel-x" => {
                let value = number(next(), "--travel-x")?;
                cli_overrides.push(("travel@member:axis_x".to_string(), value));
            }
            "--travel-y" => {
                let value = number(next(), "--travel-y")?;
                cli_overrides.push(("travel@member:axis_y".to_string(), value));
            }
            "--travel-z" => {
                let value = number(next(), "--travel-z")?;
                cli_overrides.push(("travel@member:axis_z".to_string(), value));
            }
            "--power" => {
                let value = number(next(), "--power")?;
                cli_overrides.push(("laser_power@member:head".to_string(), value));
            }
            // ★ 传动方式 = 轴的 `motion` 属性("lead_screw" / "belt");
            //   只改**传动方式**这一个属性 ⇒ 配套参数(导程/间隙/…)请用变体文件
            //   (`variants/belt.json` 里有整套同步带参数)。
            "--belt" => {
                for axis in ["axis_x", "axis_y", "axis_z"] {
                    cli_overrides.push((
                        format!("motion@member:{}", axis),
                        Json::from_str("belt"),
                    ));
                }
            }
            // 投影头装没装 = 投影头成员的 `proj_installed` 属性(1 = 装了,0 = 没装)
            "--no-projector" => {
                cli_overrides.push(("proj_installed@member:projector".to_string(), Json::from_f64(0.0)));
            }
            // 标定间隔 = **关系对**上的 `cal_interval` 属性(四条轴各一对)
            "--cal-interval" => {
                let value = number(next(), "--cal-interval")?;
                for pair in ["head_x", "head_y", "head_z", "head_a"] {
                    cli_overrides.push((format!("cal_interval@pair:{}", pair), value.clone()));
                }
            }
            "--help" | "-h" => {
                println!("{}", USAGE);
                return Ok(std::process::ExitCode::SUCCESS);
            }
            other => {
                eprintln!("不认识的参数:{}\n{}", other, USAGE);
                return Ok(std::process::ExitCode::from(2));
            }
        }
        index += 1;
    }

    // ---- ① 读空间定义(唯一真源) ---------------------------------------------
    let (definition, space_label) = load_space_definition(space_arg.as_deref())?;

    // ---- ② 步长请求要覆盖整条时间轴 -----------------------------------------
    // ★ **步长请求要覆盖整条时间轴**:设置段里的 `step_requests` 是"调用方要多大步子",
    //   它的 `to` 必须覆盖本次运行的总时长(步数 × 步长)⇒ 否则内核在跑完之前就说
    //   "时刻 X 没有覆盖它的步长请求"(NO_STEP_REQUEST)。
    let mut definition = definition;
    widen_step_requests(&mut definition, steps);

    // ---- ③ 收齐覆盖:变体(按顺序)⇒ CLI 快捷开关(压过变体) ------------------
    let mut params: Vec<(String, Json)> = Vec::new();
    for path in &variants {
        let text = match std::fs::read_to_string(path) {
            Ok(text) => text,
            Err(err) => {
                return Err(Fail::plain(format!(
                    "读不到变体文件 {}:{}",
                    path.display(),
                    err
                )));
            }
        };
        let value = match json::parse(&text) {
            Ok(value) => value,
            Err(err) => {
                return Err(Fail::plain(format!(
                    "变体文件不是合法 JSON {}:{}",
                    path.display(),
                    err
                )));
            }
        };
        let items = match value.as_obj() {
            Some(items) => items.clone(),
            None => {
                return Err(Fail::plain(format!(
                    "变体文件必须是一个对象:{}",
                    path.display()
                )));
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
    for (key, value) in &cli_overrides {
        match params.iter_mut().find(|(existing, _)| existing == key) {
            Some(slot) => slot.1 = value.clone(),
            None => params.push((key.clone(), value.clone())),
        }
    }
    let params = Json::Obj(params);

    // ---- ④ 预检:内核装一次 + 覆盖套一次 -------------------------------------
    // ★ 这是 `OVERRIDE_UNKNOWN_QUANTITY` 的**预检**:覆盖的键在空间定义里不存在
    //   ⇒ 在导出阶段就报出来(而不是等到内核跑请求时才炸)。
    let registry = fixtures::make_registry();
    let space = loader::load_space(&definition, &registry, SPACE_ID).map_err(|err| {
        Fail::structured(
            format!("空间定义装不进内核({})", space_label),
            &err,
        )
    })?;
    loader::apply_overrides(&space, &params, "params").map_err(|err| {
        Fail::structured(
            format!("属性覆盖套不上空间定义({})", space_label),
            &err,
        )
    })?;

    // ---- ⑤ 把 CLI 覆盖**烘进**定义(变体与 CLI 都留在请求的 `params` 里) ------
    //   ⇒ `--definition` 写出来的是"最终定义"(空间定义 + 覆盖后的值)。
    let mut definition = definition;
    for (key, value) in cli_overrides.iter() {
        bake_override(&mut definition, key, value).map_err(|why| {
            Fail::plain(format!("覆盖 {} 烘不进定义:{}", key, why))
        })?;
    }

    // ---- ⑥ 产出 -------------------------------------------------------------
    if let Some(path) = &definition_path {
        if let Err(err) = std::fs::write(path, json::to_string_pretty(&definition)) {
            return Err(Fail::plain(format!(
                "写不了定义文件 {}:{}",
                path.display(),
                err
            )));
        }
        println!("定义写好了:{}", path.display());
    }

    if let Some(path) = &out_path {
        let mut request: Vec<(String, Json)> = vec![
            ("space_id".to_string(), Json::from_str(SPACE_ID)),
            ("definition".to_string(), definition.clone()),
            ("steps".to_string(), Json::from_i64(steps)),
            ("params".to_string(), params.clone()),
        ];
        // ★ 空间声明了 `settings.contact` ⇒ **接触证据**必须进信封
        //   (两处都要:① 请求带 `contacts: true`(内核才会求接触) ② 探针列表带 `contacts`(信封才会带它))
        if definition
            .get("settings")
            .and_then(|settings| settings.get("contact"))
            .is_some()
            && !probes.iter().any(|p| p == "contacts")
        {
            probes.push("contacts".to_string());
        }
        // ★ 空间声明了 `settings.contact` ⇒ 请求里**要接触证据**
        //   (内核的 `contacts` 动作是**按需**的:请求不带 `contacts: true` ⇒ 信封里就没有 contacts 段)
        //   ⇒ 这里让"空间声明了接触"与"请求要接触证据"**始终一致**。
        if definition
            .get("settings")
            .and_then(|settings| settings.get("contact"))
            .is_some()
        {
            request.push(("contacts".to_string(), Json::Bool(true)));
        }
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
        // ★ 探针(默认 ledger;加 snapshots 才带帧)—— 非批量路径也要带
        request.push((
            "probes".to_string(),
            Json::Arr(probes.iter().map(|p| Json::from_str(p.as_str())).collect()),
        ));
        // ★ **批量**(变体清单)⇒ 走批量路径,结果进 `ledger` 探针。
        //   批量文件长这样: `[{"id": "p2", "params": {"laser_power@member:head": 2.0}}, …]`
        if let Some(path) = &batch_path {
            let text = match std::fs::read_to_string(path) {
                Ok(text) => text,
                Err(err) => {
                    return Err(Fail::plain(format!(
                        "读不到批量文件 {}:{}",
                        path.display(),
                        err
                    )));
                }
            };
            let value = match json::parse(&text) {
                Ok(value) => value,
                Err(err) => {
                    return Err(Fail::plain(format!(
                        "批量文件不是合法 JSON {}:{}",
                        path.display(),
                        err
                    )));
                }
            };
            let items = match value.as_arr() {
                Some(items) => items.clone(),
                None => {
                    return Err(Fail::plain(format!(
                        "批量文件必须是一个数组:{}",
                        path.display()
                    )));
                }
            };
            let mut list: Vec<Json> = Vec::new();
            for item in items {
                let id = match item.get("id").and_then(|v| v.as_str()) {
                    Some(id) if !id.is_empty() => id.to_string(),
                    _ => {
                        return Err(Fail::plain("批量文件里每个变体都要有显式的 id"));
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
                Json::Arr(probes.iter().map(|p| Json::from_str(p.as_str())).collect()),
            ));
        }
        let request = Json::Obj(request);
        if let Err(err) = std::fs::write(path, json::to_string_pretty(&request)) {
            return Err(Fail::plain(format!(
                "写不了请求文件 {}:{}",
                path.display(),
                err
            )));
        }
        println!("请求写好了:{}", path.display());
    }

    if definition_path.is_none() && out_path.is_none() {
        println!("{}", json::to_string_pretty(&definition));
    }
    Ok(std::process::ExitCode::SUCCESS)
}

// ---- 读空间定义 -------------------------------------------------------------

/// 找到空间定义文件。
///
/// ★ 默认路径是**相对仓库根**的(`apps/laser-engraver/space/le-engraver.json`),
///   但 `run.sh` 是**在 `apps/laser-engraver/` 里**跑的 ⇒ 相对路径会找不到。
///   ⇒ 依次试:① 当前目录下的默认路径 ② 可执行文件往上三层的仓库根
///   ③ 从当前目录**逐级往上**找 `apps/laser-engraver/space/le-engraver.json`。
fn resolve_space_path(explicit: Option<&str>) -> Result<PathBuf, Fail> {
    if let Some(path) = explicit {
        if path == "-" {
            return Ok(PathBuf::from("-"));
        }
        let path = PathBuf::from(path);
        if !path.exists() {
            return Err(Fail::plain(format!("空间定义文件不存在:{}", path.display())));
        }
        return Ok(path);
    }
    let mut tried: Vec<String> = Vec::new();

    // ① 当前目录
    let direct = PathBuf::from(DEFAULT_SPACE);
    if direct.exists() {
        return Ok(direct);
    }
    tried.push(direct.display().to_string());

    // ② 可执行文件往上三层(= 仓库根):kernel-rs/target/release/<bin> → 仓库根
    if let Ok(exe) = std::env::current_exe() {
        let mut dir = exe.parent().map(|p| p.to_path_buf());
        for _ in 0..3 {
            let candidate = match dir {
                Some(ref d) => d.join(DEFAULT_SPACE),
                None => break,
            };
            if candidate.exists() {
                return Ok(candidate);
            }
            tried.push(candidate.display().to_string());
            dir = match dir {
                Some(ref d) => d.parent().map(|p| p.to_path_buf()),
                None => None,
            };
        }
    }

    // ③ 从当前目录逐级往上找
    let mut dir = std::env::current_dir().ok();
    while let Some(ref d) = dir {
        let candidate = d.join(DEFAULT_SPACE);
        if candidate.exists() {
            return Ok(candidate);
        }
        tried.push(candidate.display().to_string());
        dir = d.parent().map(|p| p.to_path_buf());
    }

    Err(Fail::plain(format!(
        "找不到空间定义(默认 {})。试过:\n  {}",
        DEFAULT_SPACE,
        tried.join("\n  ")
    )))
}

/// 读空间定义(路径 `-` = 标准输入)⇒ (定义, 人读的来源标签)。
fn load_space_definition(space_arg: Option<&str>) -> Result<(Json, String), Fail> {
    let path = resolve_space_path(space_arg)?;
    let (text, label) = if path.as_os_str() == "-" {
        let mut text = String::new();
        use std::io::Read;
        std::io::stdin()
            .read_to_string(&mut text)
            .map_err(|err| Fail::plain(format!("读标准输入失败:{}", err)))?;
        (text, "<标准输入>".to_string())
    } else {
        let text = std::fs::read_to_string(&path).map_err(|err| {
            Fail::plain(format!("读不到空间定义 {}:{}", path.display(), err))
        })?;
        (text, path.display().to_string())
    };
    let definition = json::parse(&text).map_err(|err| {
        Fail::plain(format!("空间定义不是合法 JSON ({}):{}", label, err))
    })?;
    Ok((definition, label))
}

// ---- 步长请求 ---------------------------------------------------------------

/// 把 `settings.step_requests[].to` 拉到"覆盖整条时间轴"。
fn widen_step_requests(definition: &mut Json, steps: i64) {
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
            request.set("to", Json::from_f64(horizon));
        }
        if let Some(settings) = definition.get("settings").cloned() {
            let mut settings = settings;
            settings.set("step_requests", Json::Arr(updated));
            definition.set("settings", settings);
        }
    }
}

// ---- 覆盖烘进定义 -----------------------------------------------------------

/// 把一条覆盖的值**写进定义 JSON**(属性声明里的 `value`)。
///
/// * `member` 级:成员 `attrs` 里那个名字;
/// * `pair` 级:顶层 `attributes` 段里、或成员 `vars` 里带 `owner` 的那个声明。
///
/// 找不到 ⇒ 说明覆盖指向了一个不存在的量(预检已经拦过,这里是兜底)。
fn bake_override(definition: &mut Json, key: &str, value: &Json) -> Result<(), String> {
    let (name, mode, target) =
        loader::parse_override_key(key, "cli").map_err(|err| err.reason.clone())?;
    let hit = match mode {
        Mode::Member => bake_member_attr(definition, &target, &name, value),
        Mode::Pair => bake_pair_decl(definition, &target, &name, value),
    };
    if hit {
        Ok(())
    } else {
        Err(format!("定义里没有 {}@{}:{}", name, mode.as_str(), target))
    }
}

/// 成员级:改某个成员 `attrs` 里的一个值(改完把『成员』段写回定义)。
fn bake_member_attr(definition: &mut Json, member_id: &str, name: &str, value: &Json) -> bool {
    let mut members = match definition.get("members").and_then(|m| m.as_arr().cloned()) {
        Some(members) => members,
        None => return false,
    };
    let mut hit = false;
    for member in members.iter_mut() {
        if member.get("id").and_then(|v| v.as_str()) != Some(member_id) {
            continue;
        }
        let mut attrs = match member.get("attrs").and_then(|a| a.as_obj().cloned()) {
            Some(attrs) => attrs,
            None => continue,
        };
        let mut here = false;
        for slot in attrs.iter_mut() {
            if slot.0 == name {
                slot.1.set("value", value.clone());
                here = true;
            }
        }
        if here {
            member.set("attrs", Json::Obj(attrs));
            hit = true;
        }
    }
    if hit {
        definition.set("members", Json::Arr(members));
    }
    hit
}

/// 对级:改一个带 `owner.id == target` 的声明的值
/// (成员 `vars` 里的对级变量,或顶层『属性』段里的对级属性)。
fn bake_pair_decl(definition: &mut Json, target: &str, name: &str, value: &Json) -> bool {
    let mut hit = false;
    // ① 成员变量里的对级声明
    if let Some(mut members) = definition.get("members").and_then(|m| m.as_arr().cloned()) {
        for member in members.iter_mut() {
            let mut vars = match member.get("vars").and_then(|v| v.as_obj().cloned()) {
                Some(vars) => vars,
                None => continue,
            };
            let mut here = false;
            for slot in vars.iter_mut() {
                if slot.0 != name {
                    continue;
                }
                let owner_id = slot
                    .1
                    .get("owner")
                    .and_then(|owner| owner.get("id"))
                    .and_then(|v| v.as_str())
                    .unwrap_or("");
                if owner_id == target {
                    slot.1.set("value", value.clone());
                    here = true;
                }
            }
            if here {
                member.set("vars", Json::Obj(vars));
                hit = true;
            }
        }
        if hit {
            definition.set("members", Json::Arr(members));
        }
    }
    // ② 顶层『属性』段里的对级属性
    if let Some(mut attributes) = definition.get("attributes").and_then(|a| a.as_arr().cloned()) {
        let mut here = false;
        for item in attributes.iter_mut() {
            if item.get("name").and_then(|v| v.as_str()) != Some(name) {
                continue;
            }
            let owner_id = item
                .get("owner")
                .and_then(|owner| owner.get("id"))
                .and_then(|v| v.as_str())
                .unwrap_or("");
            if owner_id == target {
                item.set("value", value.clone());
                here = true;
            }
        }
        if here {
            definition.set("attributes", Json::Arr(attributes));
            hit = true;
        }
    }
    hit
}

// ---- 小工具 -----------------------------------------------------------------

/// 读一个数值参数(不许静默忽略解析失败 —— 静默忽略会让人以为改上了)。
fn number(text: Option<String>, flag: &str) -> Result<Json, Fail> {
    let text = text.ok_or_else(|| Fail::plain(format!("{} 后面要一个数", flag)))?;
    let value: f64 = text
        .parse()
        .map_err(|_| Fail::plain(format!("{} 要一个数:{}", flag, text)))?;
    Ok(Json::from_f64(value))
}
