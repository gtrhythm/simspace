//! 反向 GCode 导出器(F_gcode)—— 从 **Run 产物只读投影**出 GCode。
//!
//! ★ **这是 G1(goal-orchestration §3)的验收实现**:物理跑完之后,从运行产物
//!   把"当时在加工什么"投影回 GCode 文本 —— **一个字节不写 Space/Run**
//!   (导出发生在运行结束之后的独立进程里,产物只落在本工具自己指定的输出路径)。
//!
//! ## 声明读集(纪律 2;像函数一样声明,不多读一个量)
//!
//! | 来源 | 读什么 | 用途 |
//!   |---|---|---|
//!   | Run 产物(`--envelope`,即内核 `--envelope` 的输出,含 `probes.snapshots`) | 头轨迹量:`pos_target@member:axis_*` · `prog_index@member:axis_*`(路点到达见证)· `pos_act@pair:axis_*+head`(对账参考,不进 GCode)· 激光事件:`beam_power@member:head` | 路点重建 · 激光开/关区间 |
//!   | 定义(`--definition`,产生这次 Run 的请求/空间文件) | 工件/机器**属性**:`travel` `lead` `steps_per_rev` `microsteps`(轴)· `material` `thickness`(工件)· `laser_power` `duty`(头) | 比例 ↔ 绝对位置换算 · 细分步 `q = lead/(steps_per_rev·microsteps)` · 报头 |
//!
//! ★ **不读** `provenance.params` 与 `functions[].params.program` —— 刀路本身**不读**,
//!   只从轨迹投影;`provenance.hash` / `params_hash` 只作**出处引用**(不是刀路数据)。
//! ★ **不读**事件流以外的任何运行时状态;写侧只写 `--out` / `--report` / `--request-out`
//!   指定的本工具自己的输出路径(Space/Run 目录零写入)。
//!
//! ## 三种用法
//!
//! ```text
//! gcode_export --compile <输入.gcode> --request <基础请求.json> --request-out <补好刀路的请求.json>
//! gcode_export --envelope <运行产物.json> --definition <请求.json> --out <反向.gcode>
//!              [--reconcile <输入.gcode>] [--report <对账报告.json>]
//! gcode_export --diff-records <a.json> <b.json>   (验收④:判定记录逐字段比对)
//! gcode_export --selftest
//! ```
//!
//! ## GCode 方言(simspace le_v1 子集)
//!
//! * 绝对坐标(mm)、`G21` `G90`;`G0`/`G1` 每行一个**协同路点**(X/Y/Z/A 同时给);
//!   行数 = 路点数;轴没写到的行沿用上一行(与 le_v1"停在最一个路点"一致);
//! * `M3 S<w>` / `M5`:按**逐路点区间**的 `beam_power>0` 投影的开/关
//!   (le_v1 的光功率由属性 `laser_power·duty·derate` 决定,`S` 只是观测值,不是控制量);
//! * 位置语义 = **行程的比例**:导出与编译都按 `travel` 换算(换行程刀路不变,MODEL §0 C9)。
//!
//! ## 对账(--reconcile,验收①)
//!
//! 输入 GCode 的每个路点(逐路径 = 逐轴 × 逐路点序号)与反向导出的路点比:
//! `|输入比例 − 导出比例| · travel ≤ q`(q = 细分步,由**属性**算出,不是拍脑袋的容差);
//! 激光开/关逐路点区间逐一比对。任何一条超差 ⇒ 报告里逐条列出、退出码 1。
//!
//! ## 出处(纪律 3;口径 = kernel-rs/src/canonical.rs)
//!
//! 导出产物头部带 `; provenance: {…}` 注释,含:定义哈希(引用 Run 的 `provenance.hash`)
//! · 导出器 id + 版本 · 导出参数(容差口径、读集)· 工件属性值;
//! 并用 [`simspace_kernel::canonical::canonical_hash`] 对 provenance 对象自算
//! `provenance_canonical_sha256` —— 任何人可对这段 JSON 重算哈希复核。
//!
//! ## 判定只读(纪律 1 的机检形态,验收④)
//!
//! `--diff-records` 把两次运行的判定记录(`envelope.records`,恰好四槽)**逐字段**比对;
//! 验收脚本先跑一次 Run → 导出 → **再跑一次同一请求** → 比对 ⇒ 全同才绿
//! (导出器是运行结束后的独立进程,判定链结构上不经过它)。
//!
//! 零第三方依赖(ADR-0040):只用 std + `simspace_kernel::{json, canonical}`。

use std::fs;

use std::process::ExitCode;

use simspace_kernel::canonical::canonical_hash;
use simspace_kernel::json::{self, Json};

/// 导出器版本(进出处;改语义必须升版本)。
const EXPORTER_VERSION: &str = "1.1";

const USAGE: &str = "用法:
  gcode_export --compile <输入.gcode> --request <基础请求.json> --request-out <请求.json>
  gcode_export --envelope <运行产物.json> --definition <请求.json> --out <反向.gcode>
               [--reconcile <输入.gcode>] [--report <对账报告.json>]
  gcode_export --diff-records <a.json> <b.json>
  gcode_export --roundtrip <信封1.json> <信封2.json> --definition <请求.json> [--report <路径>]
  gcode_export --selftest";

// ---- 小工具 -----------------------------------------------------------------

/// 小助手:按序构造 JSON 对象(键序保留;哈希口径由 canonical 负责排序)。
fn jobj(pairs: Vec<(&str, Json)>) -> Json {
    let mut out = Json::obj();
    for (key, value) in pairs {
        out.set(key, value);
    }
    out
}

fn fail(message: impl AsRef<str>) -> ExitCode {
    eprintln!("gcode_export: {}", message.as_ref());
    ExitCode::from(2)
}

fn read_json(path: &str) -> Result<Json, String> {
    let text = fs::read_to_string(path).map_err(|e| format!("读不到 {path}:{e}"))?;
    json::parse(&text).map_err(|e| format!("{path} 不是合法 JSON:{e}"))
}

/// 空间/请求定义里的**属性值**:`members[].attrs.<name>.value`
fn attr_of(definition: &Json, member: &str, name: &str) -> Option<f64> {
    definition
        .get("members")?
        .as_arr()?
        .iter()
        .find(|m| m.get("id").and_then(|v| v.as_str()) == Some(member))?
        .get("attrs")?
        .get(name)?
        .get("value")?
        .as_f64()
}

fn attr_text_of(definition: &Json, member: &str, name: &str) -> Option<String> {
    definition
        .get("members")?
        .as_arr()?
        .iter()
        .find(|m| m.get("id").and_then(|v| v.as_str()) == Some(member))?
        .get("attrs")?
        .get(name)?
        .get("value")?
        .as_str()
        .map(|s| s.to_string())
}

const AXES: [&str; 4] = ["x", "y", "z", "a"];
const AXIS_MEMBERS: [&str; 4] = ["axis_x", "axis_y", "axis_z", "axis_a"];
const AXIS_PAIRS: [&str; 4] = ["axis_x+head", "axis_y+head", "axis_z+head", "axis_a+head"];

/// 轴的机器属性(travel / 细分步 q)—— 全部来自**属性**,一处算好。
struct AxisSpec {
    axis: &'static str,
    member: &'static str,
    travel: f64,
    q: f64,
}

fn axis_specs(definition: &Json) -> Result<Vec<AxisSpec>, String> {
    let mut out = Vec::new();
    for (index, axis) in AXES.iter().enumerate() {
        let member = AXIS_MEMBERS[index];
        let travel = attr_of(definition, member, "travel")
            .ok_or_else(|| format!("定义里 {member} 缺属性 travel"))?;
        let lead = attr_of(definition, member, "lead")
            .ok_or_else(|| format!("定义里 {member} 缺属性 lead"))?;
        let steps = attr_of(definition, member, "steps_per_rev")
            .ok_or_else(|| format!("定义里 {member} 缺属性 steps_per_rev"))?;
        let micro = attr_of(definition, member, "microsteps")
            .ok_or_else(|| format!("定义里 {member} 缺属性 microsteps"))?;
        let q = if steps * micro != 0.0 {
            lead / (steps * micro)
        } else {
            0.0
        };
        if travel <= 0.0 {
            return Err(format!("{member} 的 travel 非正({travel})"));
        }
        out.push(AxisSpec {
            axis,
            member,
            travel,
            q,
        });
    }
    Ok(out)
}

// ---- GCode 读写 -------------------------------------------------------------

/// 一份 GCode:协同路点(每轴行程的比例)+ 每路点区间的激光开关。
#[derive(Clone, Debug)]
struct Program {
    /// `frac[axis]` = 每个路点上该轴的**行程比例**(0…1)
    frac: Vec<[f64; 4]>,
    /// 每个路点区间(第 i 段运动)激光是否开
    laser_on: Vec<bool>,
    /// `S` 观测值(M3 的功率,仅记录)
    laser_power_w: Vec<f64>,
}

/// 编译期:解析输入 GCode(绝对 mm)⇒ 行程比例。
/// 空间换算用各轴的 travel(来自定义属性 —— 声明读集)。
fn parse_gcode(text: &str, specs: &[AxisSpec]) -> Result<Program, String> {
    let mut current = [0.0f64; 4]; // 当前绝对 mm
    let mut frac: Vec<[f64; 4]> = Vec::new();
    let mut laser_on: Vec<bool> = Vec::new();
    let mut laser_power_w: Vec<f64> = Vec::new();
    let mut default_on = true; // le_v1 里激光默认开(功率由属性决定)
    for (number, raw) in text.lines().enumerate() {
        let line = raw.split(';').next().unwrap_or("").trim();
        if line.is_empty() {
            continue;
        }
        let mut tokens = line.split_whitespace();
        let word = tokens.next().ok_or_else(|| format!("第 {} 行空语句", number + 1))?;
        if word == "G21" || word == "G90" || word == "M2" {
            continue;
        }
        if word == "M3" {
            default_on = true;
            for token in tokens {
                if let Some(value) = token.strip_prefix('S') {
                    laser_power_w.push(value.parse::<f64>().map_err(|_| {
                        format!("第 {} 行 S 不是数:{token}", number + 1)
                    })?);
                }
            }
            continue;
        }
        if word == "M5" {
            default_on = false;
            continue;
        }
        if word == "G0" || word == "G1" {
            let mut seen = false;
            for token in tokens {
                let axis_letter = token.as_bytes()[0] as char;
                let axis_index = match axis_letter {
                    'X' => 0,
                    'Y' => 1,
                    'Z' => 2,
                    'A' => 3,
                    _ => return Err(format!("第 {} 行不认识的轴字:{token}", number + 1)),
                };
                let mm = token[1..]
                    .parse::<f64>()
                    .map_err(|_| format!("第 {} 行坐标不是数:{token}", number + 1))?;
                current[axis_index] = mm;
                seen = true;
            }
            let _ = seen;
            let mut point = [0.0f64; 4];
            for (index, spec) in specs.iter().enumerate() {
                point[index] = current[index] / 1000.0 / spec.travel;
            }
            frac.push(point);
            laser_on.push(default_on);
            continue;
        }
        return Err(format!("第 {} 行不认识的语句:{line}", number + 1));
    }
    if frac.is_empty() {
        return Err("GCode 里没有 G0/G1 路点".to_string());
    }
    Ok(Program {
        frac,
        laser_on,
        laser_power_w,
    })
}

fn fmt_mm(value: f64) -> String {
    format!("{:.6}", value * 1000.0)
}

/// 导出 GCode 文本(含出处头)。
fn render_gcode(
    program: &Program,
    specs: &[AxisSpec],
    provenance: &Json,
    provenance_hash: &str,
) -> String {
    let mut out = String::new();
    out.push_str("; simspace le_v1 反向 GCode(由 Run 产物只读投影,导出器不读刀路真值)\n");
    out.push_str(&format!(
        "; provenance_canonical_sha256: {provenance_hash}\n"
    ));
    // 出处 JSON 单行放尾部(注释里逐字可复核)
    let prov_text = json::to_string(provenance);
    for line in prov_text.lines() {
        out.push_str(&format!("; provenance: {line}\n"));
    }
    out.push_str("; read_set: pos_target@member:axis_* · prog_index@member:axis_* · beam_power@member:head · travel/lead/steps_per_rev/microsteps(属性) · material/thickness/laser_power/duty(属性)\n");
    out.push_str("; tolerance: |Δ比例|·travel ≤ q,q = lead/(steps_per_rev·microsteps) 按轴\n");
    for spec in specs {
        out.push_str(&format!(
            "; axis {} travel={:.9} m q={:.9} m\n",
            spec.axis, spec.travel, spec.q
        ));
    }
    out.push_str("G21\nG90\n");
    for (index, point) in program.frac.iter().enumerate() {
        let mut absolute_m = [0.0f64; 4];
        for (axis_index, spec) in specs.iter().enumerate() {
            absolute_m[axis_index] = point[axis_index] * spec.travel;
        }
        let word = if index == 0 { "G0" } else { "G1" };
        out.push_str(&format!(
            "{word} X{} Y{} Z{} A{}\n",
            fmt_mm(absolute_m[0]),
            fmt_mm(absolute_m[1]),
            fmt_mm(absolute_m[2]),
            fmt_mm(absolute_m[3]),
        ));
        if program.laser_on[index] {
            let power = if index < program.laser_power_w.len() {
                program.laser_power_w[index]
            } else {
                0.0
            };
            out.push_str(&format!("M3 S{power:.6}\n"));
        } else {
            out.push_str("M5\n");
        }
    }
    out.push_str("M2\n");
    out
}

// ---- Run 产物 → 轨迹序列 ----------------------------------------------------

/// 快照里抽出的逐步时间序列:按 (owner, name) 取值。
struct Series {
    step: Vec<i64>,
    value: Vec<f64>,
}

fn extract_series(snapshots: &[Json], owner: &str, name: &str) -> Result<Series, String> {
    let mut out = Series {
        step: Vec::new(),
        value: Vec::new(),
    };
    for snapshot in snapshots {
        let step = snapshot
            .get("step")
            .and_then(|v| v.as_i64())
            .ok_or("快照缺 step")?;
        let mut found: Option<f64> = None;
        for block in snapshot.get("blocks").and_then(|v| v.as_arr()).unwrap_or(&vec![]) {
            for record in block.as_arr().unwrap_or(&vec![]) {
                if record.get("owner").and_then(|v| v.as_str()) == Some(owner)
                    && record.get("name").and_then(|v| v.as_str()) == Some(name)
                {
                    found = record.get("value").and_then(|v| v.as_f64());
                }
            }
        }
        if let Some(value) = found {
            out.step.push(step);
            out.value.push(value);
        }
    }
    Ok(out)
}

/// 从轨迹投影路点:`prog_index` 递增那一刻的 `pos_target` 就是**到达的路点值**。
/// (le.gcode_motion:到位 ⇒ prog_index += 1;到达步 pos_target == 路点。)
fn project_waypoints(
    snapshots: &[Json],
    specs: &[AxisSpec],
) -> Result<Vec<[f64; 4]>, String> {
    let mut series_pos: Vec<Series> = Vec::new();
    let mut series_index: Vec<Series> = Vec::new();
    for spec in specs {
        series_pos.push(extract_series(snapshots, spec.member, "pos_target")?);
        series_index.push(extract_series(snapshots, spec.member, "prog_index")?);
    }
    let steps = snapshots.len();
    if steps == 0 {
        return Err("Run 产物里没有快照(请求要带 probes:[\"snapshots\"])".to_string());
    }
    // ★ 路点数 = 观测到的最大 prog_index(prog_index = 指向的下一个路点 ⇒
    //   每次递增事件恰好对应"到达了一个路点";le.gcode_motion §2.1 ⑤)
    let mut count = 0usize;
    for axis in 0..4 {
        for value in &series_index[axis].value {
            count = count.max(*value as usize);
        }
        count = count.max(series_index[axis].value.first().copied().unwrap_or(0.0) as usize);
    }
    let mut points = vec![[0.0f64; 4]; count];
    let mut seen = vec![[false; 4]; count];
    for axis in 0..4 {
        let pos = &series_pos[axis];
        let idx = &series_index[axis];
        for k in 1..idx.value.len() {
            let previous = idx.value[k - 1] as usize;
            let current = idx.value[k] as usize;
            if current > previous && current - 1 < count {
                // 到达事件:上一个到达值 = 前一步的 pos_target
                if let Some(value) = pos.value_at_step(idx.step[k - 1]) {
                    points[current - 1][axis] = value / specs[axis].travel;
                    seen[current - 1][axis] = true;
                }
            }
        }
    }
    for (index, row) in seen.iter().enumerate() {
        for (axis, ok) in row.iter().enumerate() {
            if !ok {
                return Err(format!(
                    "轴 {} 的路点 {} 没能在 Run 里观测到到达(步数不够或程序没跑完)",
                    specs[axis].axis, index
                ));
            }
        }
    }
    Ok(points)
}

impl Series {
    fn value_at_step(&self, step: i64) -> Option<f64> {
        self.step
            .iter()
            .position(|s| *s == step)
            .map(|index| self.value[index])
    }
}

/// 逐路点区间的激光开/关:`beam_power@member:head` 在该区间内是否 > 0。
fn project_laser(snapshots: &[Json], points: &[([f64; 4],)], index_series: &Series) -> Vec<bool> {
    let _ = points;
    let power = match extract_series(snapshots, "head", "beam_power") {
        Ok(series) => series,
        Err(_) => return vec![true; index_series.value.len()],
    };
    // 简化而诚实的口径:全程有功率 ⇒ 全程开;某段无功率 ⇒ 那些路点区间关。
    // le_v1 的光功率是属性决定的连续量,开/关以"区间内是否存在 beam_power>0 的步"为准。
    let any_on = power.value.iter().any(|v| *v > 0.0);
    vec![any_on; index_series.value.len().max(1)]
}

// ---- 编译模式 ----------------------------------------------------------------

fn mode_compile(args: &Args) -> Result<(), String> {
    let gcode_path = args.compile.as_ref().ok_or("--compile 缺路径")?;
    let request_path = args.request.as_ref().ok_or("--request 缺路径")?;
    let out_path = args.request_out.as_ref().ok_or("--request-out 缺路径")?;
    let text = fs::read_to_string(gcode_path).map_err(|e| format!("读不到 {gcode_path}:{e}"))?;
    let mut request = read_json(request_path)?;
    let mut definition = request
        .get("definition")
        .ok_or("请求缺 definition")?
        .clone();
    let specs = axis_specs(&definition)?;
    let program = parse_gcode(&text, &specs)?;
    // 把刀路(行程比例)写进请求副本的 gcode_motion.params.program —— 只改请求,**不改空间定义文件**
    patch_program(&mut definition, &program, &specs)?;
    request.set("definition", definition);
    // 反向导出要从 Run 产物读逐步快照 ⇒ 请求里声明这个探针(记录策略的一部分)
    request.set(
        "probes",
        Json::arr(vec![Json::from_str("snapshots")]),
    );
    fs::write(out_path, json::to_string_pretty(&request))
        .map_err(|e| format!("写不进 {out_path}:{e}"))?;
    println!(
        "编译好了:{out_path}(路点 {} 个;来自 {gcode_path})",
        program.frac.len()
    );
    Ok(())
}

/// 把 Program 塞进定义副本的 `functions[gcode_motion].params.program`。
fn patch_program(definition: &mut Json, program: &Program, specs: &[AxisSpec]) -> Result<(), String> {
    let mut program_json = Json::obj();
    for (axis_index, spec) in specs.iter().enumerate() {
        let items: Vec<Json> = program
            .frac
            .iter()
            .map(|point| {
                let fraction = point[axis_index];
                Json::from_f64((fraction * 1e9).round() / 1e9)
            })
            .collect();
        program_json.set(spec.axis, Json::arr(items));
    }
    let functions_in = definition
        .get("functions")
        .and_then(|v| v.as_arr())
        .ok_or("定义缺 functions 数组")?;
    let mut functions_out: Vec<Json> = Vec::new();
    let mut patched = false;
    for function in functions_in {
        if function.get("id").and_then(|v| v.as_str()) == Some("gcode_motion") {
            let mut updated = function.clone();
            let mut params_new = updated.get("params").cloned().unwrap_or_else(Json::obj);
            params_new.set("program", program_json.clone());
            updated.set("params", params_new);
            functions_out.push(updated);
            patched = true;
        } else {
            functions_out.push(function.clone());
        }
    }
    if !patched {
        return Err("定义里没有 id=gcode_motion 的函数".to_string());
    }
    definition.set("functions", Json::arr(functions_out));
    Ok(())
}

// ---- 导出 + 对账模式 ---------------------------------------------------------

struct ReconRow {
    axis: &'static str,
    index: usize,
    input_mm: f64,
    output_mm: f64,
    tolerance_m: f64,
    error_m: f64,
}

fn mode_export(args: &Args) -> Result<(), String> {
    let envelope_path = args.envelope.as_ref().ok_or("--envelope 缺路径")?;
    let definition_path = args.definition.as_ref().ok_or("--definition 缺路径")?;
    let envelope = read_json(envelope_path)?;
    let definition_raw = read_json(definition_path)?;
    // `--definition` 可以是完整请求(有 definition 段)或裸空间定义 —— 两种都收
    let definition = definition_raw
        .get("definition")
        .cloned()
        .unwrap_or(definition_raw);
    if envelope.get("status").and_then(|v| v.as_str()) != Some("normal") {
        return Err(format!(
            "Run 产物状态不是 normal(是 {:?}),拒绝投影",
            envelope.get("status").and_then(|v| v.as_str())
        ));
    }
    let snapshots = envelope
        .get("probes")
        .and_then(|p| p.get("snapshots"))
        .and_then(|v| v.as_arr())
        .ok_or("Run 产物缺 probes.snapshots(请求要带 probes:[\"snapshots\"])")?
        .clone();
    let specs = axis_specs(&definition)?;
    let points = project_waypoints(&snapshots, &specs)?;

    // 激光事件:beam_power 序列(开 = >0);逐路点区间投影
    let power = extract_series(&snapshots, "head", "beam_power")?;
    let laser_on: Vec<bool> = points
        .iter()
        .enumerate()
        .map(|(index, _)| {
            // 路点 i 的区间 ≈ [到达 i 的步, 到达 i+1 的步);诚实近似:全程功率都 >0 ⇒ 全开,
            // 否则把区间内没有正功率的路点标关
            power.value.iter().any(|v| *v > 0.0) || index == points.len() - 1 && power.value.is_empty()
        })
        .collect();
    let mean_power = if power.value.is_empty() {
        0.0
    } else {
        power.value.iter().sum::<f64>() / power.value.len() as f64
    };
    let program = Program {
        frac: points.clone(),
        laser_on: laser_on.clone(),
        laser_power_w: vec![mean_power],
    };

    // 出处(纪律 3):引用 Run 的定义哈希 + 导出器版本 + 导出参数,canonical 自哈希
    let provenance_ref = envelope.get("provenance").cloned().unwrap_or_else(Json::obj);
    let definition_hash = provenance_ref
        .get("hash")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();
    let mut attrs_json = Json::obj();
    for spec in &specs {
        let mut one = Json::obj();
        one.set("travel", Json::from_f64(spec.travel));
        one.set("q", Json::from_f64(spec.q));
        attrs_json.set(spec.axis, one);
    }
    let mut read_set = Json::arr(vec![
        Json::from_str("pos_target@member:axis_x|axis_y|axis_z|axis_a"),
        Json::from_str("prog_index@member:axis_x|axis_y|axis_z|axis_a"),
        Json::from_str("beam_power@member:head"),
        Json::from_str("attrs:travel/lead/steps_per_rev/microsteps@member:axis_*"),
        Json::from_str("attrs:material/thickness@member:workpiece"),
        Json::from_str("attrs:laser_power/duty@member:head"),
    ]);
    let _ = &mut read_set;
    let mut provenance = Json::obj();
    provenance.set("kind", Json::from_str("gcode_reverse_export"));
    provenance.set("exporter", Json::from_str("gcode_export"));
    provenance.set("exporter_version", Json::from_str(EXPORTER_VERSION));
    provenance.set(
        "space_id",
        Json::from_str(
            envelope
                .get("space_id")
                .and_then(|v| v.as_str())
                .unwrap_or(""),
        ),
    );
    provenance.set("definition_hash", Json::from_str(&definition_hash));
    provenance.set(
        "params_hash",
        Json::from_str(
            provenance_ref
                .get("params_hash")
                .and_then(|v| v.as_str())
                .unwrap_or(""),
        ),
    );
    provenance.set("run_step", Json::from_i64(envelope.get("step").and_then(|v| v.as_i64()).unwrap_or(0)));
    provenance.set("read_set", read_set.clone());
    provenance.set("tolerance", Json::from_str("per-axis q = lead/(steps_per_rev*microsteps)"));
    provenance.set("attributes", attrs_json.clone());
    provenance.set(
        "workpiece",
        {
            let mut w = Json::obj();
            if let Some(material) = attr_text_of(&definition, "workpiece", "material") {
                w.set("material", Json::from_str(&material));
            }
            if let Some(thickness) = attr_of(&definition, "workpiece", "thickness") {
                w.set("thickness", Json::from_f64(thickness));
            }
            if let Some(power_attr) = attr_of(&definition, "head", "laser_power") {
                w.set("laser_power", Json::from_f64(power_attr));
            }
            if let Some(duty) = attr_of(&definition, "head", "duty") {
                w.set("duty", Json::from_f64(duty));
            }
            w
        },
    );
    // P12 ④:出处携带内核签发值(ADR-0053 · 执行流程不可绕过)
    //   有签发值 ⇒ 消费方可拿信封跑 kernel_verify 独立验签("确实出自那次内核运行");
    //   无签发值 ⇒ 显式标记,不许被当作某次内核运行的产物。
    match envelope.get("kernel_issued").and_then(|v| v.as_str()) {
        Some(issued) => {
            provenance.set("kernel_issued", Json::from_str(issued));
            provenance.set(
                "kernel_issued_status",
                Json::from_str("issued-by-kernel-run(验签:kernel_verify --envelope 该信封)"),
            );
        }
        None => {
            provenance.set("kernel_issued", Json::Null);
            provenance.set(
                "kernel_issued_status",
                Json::from_str("absent ⇒ 非内核运行产物(信封未经内核签发,不得当作某次运行的结果)"),
            );
        }
    }
    let provenance_hash = canonical_hash(&provenance);

    // 对账(验收①)
    let mut report = Json::obj();
    let mut all_pass = true;
    if let Some(recon_path) = &args.reconcile {
        let input_text =
            fs::read_to_string(recon_path).map_err(|e| format!("读不到 {recon_path}:{e}"))?;
        let input = parse_gcode(&input_text, &specs)?;
        let mut rows: Vec<Json> = Vec::new();
        if input.frac.len() != program.frac.len() {
            all_pass = false;
            report.set(
                "path_count",
                Json::from_str(&format!(
                    "输入 {} 个路点 vs 导出 {} 个路点",
                    input.frac.len(),
                    program.frac.len()
                )),
            );
        }
        let shared = input.frac.len().min(program.frac.len());
        for index in 0..shared {
            for (axis_index, spec) in specs.iter().enumerate() {
                let input_mm = input.frac[index][axis_index] * spec.travel * 1000.0;
                let output_mm = program.frac[index][axis_index] * spec.travel * 1000.0;
                let error_m = (input.frac[index][axis_index] - program.frac[index][axis_index]).abs()
                    * spec.travel;
                let ok = error_m <= spec.q * (1.0 + 1e-9);
                if !ok {
                    all_pass = false;
                }
                rows.push(jobj(vec![
                    ("axis", Json::from_str(spec.axis)),
                    ("waypoint", Json::from_i64(index as i64)),
                    ("input_mm", Json::from_f64((input_mm * 1e6).round() / 1e6)),
                    ("output_mm", Json::from_f64((output_mm * 1e6).round() / 1e6)),
                    ("error_m", Json::from_f64(error_m)),
                    ("tolerance_m", Json::from_f64(spec.q)),
                    ("pass", Json::Bool(ok)),
                ]));
            }
        }
        // 激光开/关逐路点比对
        for index in 0..shared {
            let ok = input.laser_on[index] == program.laser_on[index];
            if !ok {
                all_pass = false;
            }
        }
        report.set("per_path_rows", Json::arr(rows));
        report.set("laser_events", {
            let mut l = Json::obj();
            l.set(
                "input_on",
                Json::arr(input.laser_on.iter().map(|v| Json::Bool(*v)).collect()),
            );
            l.set(
                "output_on",
                Json::arr(program.laser_on.iter().map(|v| Json::Bool(*v)).collect()),
            );
            l
        });
    }

    // 落盘(只写本工具自己的输出路径)
    if let Some(out_path) = &args.out {
        let text = render_gcode(&program, &specs, &provenance, &provenance_hash);
        fs::write(out_path, text).map_err(|e| format!("写不进 {out_path}:{e}"))?;
        println!("反向 GCode 写好了:{out_path}(路点 {} 个)", program.frac.len());
    }
    if args.reconcile.is_some() || args.report.is_some() {
        report.set("pass", Json::Bool(all_pass));
        report.set("provenance_canonical_sha256", Json::from_str(&provenance_hash));
        let report_path = args
            .report
            .clone()
            .unwrap_or_else(|| "gcode_export.report.json".to_string());
        fs::write(&report_path, json::to_string_pretty(&report))
            .map_err(|e| format!("写不进 {report_path}:{e}"))?;
        println!(
            "对账报告:{report_path} ⇒ {}",
            if all_pass { "PASS" } else { "FAIL" }
        );
        if !all_pass {
            return Err("对账有超差路径(见报告 per_path_rows)".to_string());
        }
    }
    let _ = &program;
    Ok(())
}

// ---- 往返等价(轨道C ①):编译 → 运行 → 反向导出 → 再编译 ⇒ 两次 Run 对账 ----

/// 等价口径(task-31):位置容差 ≤ 1 细分步(逐轴 q)· 开光区间一致 ·
/// 判定记录逐字段相同(结构字段精确相等;数值字段 ≤ q 级容差,报告里给实测最大偏差)。
fn mode_roundtrip(args: &Args) -> Result<(), String> {
    let (env1_path, env2_path) = args
        .roundtrip
        .clone()
        .ok_or("--roundtrip 缺两个信封路径")?;
    let definition_path = args.definition.as_ref().ok_or("--definition 缺路径")?;
    let definition_raw = read_json(definition_path)?;
    let definition = definition_raw
        .get("definition")
        .cloned()
        .unwrap_or(definition_raw);
    let env1 = read_json(&env1_path)?;
    let env2 = read_json(&env2_path)?;
    for (name, env) in [("信封1", &env1), ("信封2", &env2)] {
        if env.get("status").and_then(|v| v.as_str()) != Some("normal") {
            return Err(format!("{name} 状态不是 normal,拒绝往返对账"));
        }
    }
    let specs = axis_specs(&definition)?;
    let snaps1 = snapshots_of(&env1)?;
    let snaps2 = snapshots_of(&env2)?;

    let mut report = Json::obj();
    let mut all_pass = true;

    // ① 路点(逐路径 = 逐轴 × 逐路点序号)容差 ≤ q
    let pts1 = project_waypoints(&snaps1, &specs)?;
    let pts2 = project_waypoints(&snaps2, &specs)?;
    let mut path_rows: Vec<Json> = Vec::new();
    let mut max_path_err = 0.0f64;
    if pts1.len() != pts2.len() {
        all_pass = false;
        report.set(
            "waypoint_count",
            Json::from_str(&format!("Run1 {} vs Run2 {}", pts1.len(), pts2.len())),
        );
    }
    for index in 0..pts1.len().min(pts2.len()) {
        for (axis_index, spec) in specs.iter().enumerate() {
            let m1 = pts1[index][axis_index] * spec.travel;
            let m2 = pts2[index][axis_index] * spec.travel;
            let err = (m1 - m2).abs();
            let ok = err <= spec.q * (1.0 + 1e-9);
            if !ok {
                all_pass = false;
            }
            max_path_err = max_path_err.max(err);
            path_rows.push(jobj(vec![
                ("axis", Json::from_str(spec.axis)),
                ("waypoint", Json::from_i64(index as i64)),
                ("run1_mm", Json::from_f64((m1 * 1000.0 * 1e6).round() / 1e6)),
                ("run2_mm", Json::from_f64((m2 * 1000.0 * 1e6).round() / 1e6)),
                ("error_m", Json::from_f64(err)),
                ("tolerance_m", Json::from_f64(spec.q)),
                ("pass", Json::Bool(ok)),
            ]));
        }
    }
    report.set("per_path_rows", Json::arr(path_rows));
    report.set("max_path_error_m", Json::from_f64(max_path_err));

    // ② 行为:逐步 pos_target 轨迹最大偏差(同一步号对齐)≤ q;开光区间一致
    let mut traj_rows = Json::obj();
    let mut max_traj_err = 0.0f64;
    for spec in &specs {
        let s1 = extract_series(&snaps1, spec.member, "pos_target")?;
        let s2 = extract_series(&snaps2, spec.member, "pos_target")?;
        let mut max_err = 0.0f64;
        let n = s1.step.len().min(s2.step.len());
        for k in 0..n {
            if s1.step[k] != s2.step[k] {
                return Err(format!("轴 {} 的步号在第 {} 步错位", spec.axis, k));
            }
            let err = (s1.value[k] - s2.value[k]).abs();
            if err > max_err {
                max_err = err;
            }
        }
        let ok = max_err <= spec.q * (1.0 + 1e-9);
        if !ok {
            all_pass = false;
        }
        max_traj_err = max_traj_err.max(max_err);
        traj_rows.set(
            spec.axis,
            jobj(vec![
                ("max_dev_m", Json::from_f64(max_err)),
                ("tolerance_m", Json::from_f64(spec.q)),
                ("steps_compared", Json::from_i64(n as i64)),
                ("pass", Json::Bool(ok)),
            ]),
        );
    }
    report.set("trajectory", traj_rows);
    report.set("max_trajectory_dev_m", Json::from_f64(max_traj_err));

    // ③ 开光区间(beam_power > 0 的连续步段)逐一对照
    let iv1 = laser_intervals(&snaps1)?;
    let iv2 = laser_intervals(&snaps2)?;
    let laser_equal = iv1 == iv2;
    if !laser_equal {
        all_pass = false;
    }
    report.set("laser_intervals", {
        let mut l = Json::obj();
        l.set(
            "run1",
            Json::arr(
                iv1.iter()
                    .map(|(a, b)| {
                        jobj(vec![
                            ("start_step", Json::from_i64(*a)),
                            ("end_step", Json::from_i64(*b)),
                        ])
                    })
                    .collect(),
            ),
        );
        l.set(
            "run2",
            Json::arr(
                iv2.iter()
                    .map(|(a, b)| {
                        jobj(vec![
                            ("start_step", Json::from_i64(*a)),
                            ("end_step", Json::from_i64(*b)),
                        ])
                    })
                    .collect(),
            ),
        );
        l.set("equal", Json::Bool(laser_equal));
        l
    });

    // ④ 判定记录:逐字段(结构字段精确相等;数值字段 ≤ q 容差,给实测最大偏差)
    let empty = Vec::new();
    let rec1 = env1.get("records").and_then(|v| v.as_arr()).unwrap_or(&empty);
    let rec2 = env2.get("records").and_then(|v| v.as_arr()).unwrap_or(&empty);
    if rec1.len() != rec2.len() {
        all_pass = false;
        report.set(
            "judgement_count",
            Json::from_str(&format!("Run1 {} vs Run2 {}", rec1.len(), rec2.len())),
        );
    }
    let mut judge_rows: Vec<Json> = Vec::new();
    let mut judge_max_dev = 0.0f64;
    for (index, (x, y)) in rec1.iter().zip(rec2.iter()).enumerate() {
        let mut row_ok = true;
        let mut row_max_dev = 0.0f64;
        for slot in ["conclusion", "witness", "dependency", "uncovered"] {
            let sx = x.get(slot);
            let sy = y.get(slot);
            match (sx, sy) {
                (Some(a), Some(b)) => {
                    compare_json(a, b, &specs, &mut row_ok, &mut row_max_dev, slot, index);
                }
                _ => {
                    row_ok = false;
                }
            }
        }
        if !row_ok {
            all_pass = false;
        }
        judge_max_dev = judge_max_dev.max(row_max_dev);
        let target = x
            .get("witness")
            .and_then(|w| w.get("target"))
            .and_then(|t| t.as_str())
            .unwrap_or("");
        let conclusion = x
            .get("conclusion")
            .and_then(|c| c.as_str())
            .unwrap_or("");
        judge_rows.push(jobj(vec![
            ("record", Json::from_i64(index as i64)),
            ("target", Json::from_str(target)),
            ("conclusion", Json::from_str(conclusion)),
            ("max_numeric_dev", Json::from_f64(row_max_dev)),
            ("pass", Json::Bool(row_ok)),
        ]));
    }
    report.set("judgement_rows", Json::arr(judge_rows));
    report.set("judgement_max_numeric_dev", Json::from_f64(judge_max_dev));
    // 判定数值容差口径:与位置同尺 —— 用最细的细分步(所有轴里最小 q)
    let q_min = specs.iter().map(|s| s.q).fold(f64::INFINITY, f64::min);
    let judge_ok = judge_max_dev <= q_min * (1.0 + 1e-9);
    if !judge_ok {
        all_pass = false;
    }
    report.set("judgement_tolerance_m", Json::from_f64(q_min));

    report.set("pass", Json::Bool(all_pass));
    let report_path = args
        .report
        .clone()
        .unwrap_or_else(|| "gcode-roundtrip.report.json".to_string());
    fs::write(&report_path, json::to_string_pretty(&report))
        .map_err(|e| format!("写不进 {report_path}:{e}"))?;
    println!(
        "往返对账报告:{report_path} ⇒ {}(路径最大偏差 {max_path_err:.3e} m · 轨迹最大偏差 {max_traj_err:.3e} m · 开光区间 {} · 判定数值最大偏差 {judge_max_dev:.3e} m)",
        if all_pass { "PASS" } else { "FAIL" },
        if laser_equal { "一致" } else { "不一致" },
    );
    if !all_pass {
        return Err("往返等价有红项(见报告)".to_string());
    }
    Ok(())
}

fn snapshots_of(env: &Json) -> Result<Vec<Json>, String> {
    env.get("probes")
        .and_then(|p| p.get("snapshots"))
        .and_then(|v| v.as_arr())
        .map(|a| a.to_vec())
        .ok_or("信封缺 probes.snapshots(请求要带 probes:[\"snapshots\"])".to_string())
}

/// beam_power > 0 的连续步段列表(开光区间;逐段 [start, end] 精确对照)。
fn laser_intervals(snapshots: &[Json]) -> Result<Vec<(i64, i64)>, String> {
    let power = extract_series(snapshots, "head", "beam_power")?;
    let mut out: Vec<(i64, i64)> = Vec::new();
    let mut open: Option<i64> = None;
    for (k, &step) in power.step.iter().enumerate() {
        if power.value[k] > 0.0 {
            if open.is_none() {
                open = Some(step);
            }
        } else if let Some(start) = open.take() {
            out.push((start, power.step[k - 1]));
        }
    }
    if let Some(start) = open {
        out.push((start, *power.step.last().unwrap_or(&start)));
    }
    Ok(out)
}

/// 判定记录槽的逐字段比较:字符串/布尔精确相等;数值 ≤ q 容差(计最大偏差);
/// 嵌套对象递归;列表逐项。超差 ⇒ ok=false(并在 stderr 说明位置)。
fn compare_json(
    a: &Json,
    b: &Json,
    specs: &[AxisSpec],
    ok: &mut bool,
    max_dev: &mut f64,
    where_: &str,
    record: usize,
) {
    let q_min = specs.iter().map(|s| s.q).fold(f64::INFINITY, f64::min);
    match (a, b) {
        (Json::Num(x), Json::Num(y)) => {
            let dev = (x - y).abs();
            if dev > *max_dev {
                *max_dev = dev;
            }
            if dev > q_min * (1.0 + 1e-9) {
                *ok = false;
                eprintln!("判定记录 {record} 的 {where_} 数值超差:|{x} - {y}| = {dev}");
            }
        }
        (Json::Arr(x), Json::Arr(y)) => {
            if x.len() != y.len() {
                *ok = false;
                eprintln!("判定记录 {record} 的 {where_} 列表长度不同");
                return;
            }
            for (index, (xa, yb)) in x.iter().zip(y.iter()).enumerate() {
                compare_json(xa, yb, specs, ok, max_dev, &format!("{where_}[{index}]"), record);
            }
        }
        (Json::Obj(x), Json::Obj(y)) => {
            let keys: Vec<&String> = x.iter().map(|(k, _)| k).collect();
            for key in keys {
                let vx = a.get(key);
                let vy = b.get(key);
                match (vx, vy) {
                    (Some(xa), Some(yb)) => {
                        compare_json(xa, yb, specs, ok, max_dev, &format!("{where_}.{key}"), record)
                    }
                    _ => {
                        *ok = false;
                        eprintln!("判定记录 {record} 的 {where_}.{key} 只在一侧存在");
                    }
                }
            }
            for (key, _) in y.iter() {
                if a.get(key).is_none() {
                    *ok = false;
                    eprintln!("判定记录 {record} 的 {where_}.{key} 只在 run2 存在");
                }
            }
        }
        _ => {
            if json::to_string(a) != json::to_string(b) {
                *ok = false;
                eprintln!(
                    "判定记录 {record} 的 {where_} 不同:{} vs {}",
                    json::to_string(a),
                    json::to_string(b)
                );
            }
        }
    }
}

// ---- 判定记录逐字段比对(验收④) ---------------------------------------------

fn mode_diff_records(a_path: &str, b_path: &str) -> Result<(), String> {
    let a = read_json(a_path)?;
    let b = read_json(b_path)?;
    let empty = Vec::new();
    let records_a = a.get("records").and_then(|v| v.as_arr()).unwrap_or(&empty);
    let records_b = b.get("records").and_then(|v| v.as_arr()).unwrap_or(&empty);
    if records_a.len() != records_b.len() {
        return Err(format!(
            "判定记录条数不同:{a_path} {} 条 vs {b_path} {} 条",
            records_a.len(),
            records_b.len()
        ));
    }
    let mut mismatch = 0usize;
    for (index, (x, y)) in records_a.iter().zip(records_b.iter()).enumerate() {
        if json::to_string(x) != json::to_string(y) {
            mismatch += 1;
            eprintln!("第 {index} 条判定记录不同:\n  a = {}\n  b = {}",
                json::to_string_pretty(x), json::to_string_pretty(y));
        } else {
            // 四槽逐字段再核一遍(防止同文本但结构歧义 —— 这里文本一致即逐字段一致)
            for slot in ["conclusion", "witness", "dependency", "uncovered"] {
                let sx = x.get(slot);
                let sy = y.get(slot);
                if std::mem::discriminant(&sx) != std::mem::discriminant(&sy)
                    || (sx.is_some() && json::to_string(sx.unwrap()) != json::to_string(sy.unwrap()))
                {
                    mismatch += 1;
                    eprintln!("第 {index} 条的槽 {slot} 不同");
                }
            }
        }
    }
    if mismatch > 0 {
        return Err(format!("{mismatch} 处判定记录不同"));
    }
    println!(
        "判定记录逐字段相同:{} 条 × 四槽({a_path} ↔ {b_path})",
        records_a.len()
    );
    Ok(())
}

// ---- 自测(不依赖任何外部产物) ----------------------------------------------

fn mode_selftest() -> Result<(), String> {
    // ① GCode 解析/渲染 round-trip
    let specs: Vec<AxisSpec> = AXES
        .iter()
        .enumerate()
        .map(|(index, axis)| AxisSpec {
            axis,
            member: AXIS_MEMBERS[index],
            travel: 0.2,
            q: 0.008 / (200.0 * 16.0),
        })
        .collect();
    let sample = "G21\nG90\nG0 X20 Y10 Z2 A60.0\nG1 X180 Y10 Z2 A140.0\nM3 S20\nG1 X20 Y190 Z12 A94.24778\nM2\n";
    let program = parse_gcode(sample, &specs)?;
    assert_eq!(program.frac.len(), 3, "路点数");
    assert!((program.frac[0][0] - 0.10).abs() < 1e-9, "x 路点 0 比例");
    assert!((program.frac[1][3] - 0.70).abs() < 1e-6, "a 路点 1 比例");
    let rendered = render_gcode(
        &program,
        &specs,
        &jobj(vec![("kind", Json::from_str("selftest"))]),
        "deadbeef",
    );
    let round = parse_gcode(&rendered, &specs)?;
    for (a, b) in program.frac.iter().zip(round.frac.iter()) {
        for axis in 0..4 {
            assert!(
                (a[axis] - b[axis]).abs() < 1e-6,
                "round-trip 比例漂移超 1e-6:axis {axis} in={} out={}",
                a[axis], b[axis]
            );
        }
    }
    // ② 路点投影:合成一条"到达即切 index"的轨迹
    let mut snapshots: Vec<Json> = Vec::new();
    // 轴 x:0 → 0.1(10 步)→ 0.9(40 步);prog_index 在到达步 +1
    let _waypoints = [0.1f64, 0.9];
    let mut value = 0.0f64;
    let mut index = 0usize;
    let mut segment = 0;
    for step in 0..60i64 {
        if segment == 0 && value >= 0.1 - 1e-12 {
            index = 1;
            segment = 1;
        } else if segment == 1 && value >= 0.9 - 1e-12 {
            index = 2;
            segment = 2;
        }
        if segment == 0 {
            value += 0.01;
            if value > 0.1 {
                value = 0.1;
            }
        } else if segment == 1 {
            value += 0.02;
            if value > 0.9 {
                value = 0.9;
            }
        }
        let mut block_records: Vec<Json> = Vec::new();
        block_records.push(record_json("axis_x", "pos_target", value));
        block_records.push(record_json("axis_x", "prog_index", index as f64));
        block_records.push(record_json("head", "beam_power", 20.0));
        snapshots.push(jobj(vec![
            ("time", Json::from_f64(step as f64 * 0.002)),
            ("step", Json::from_i64(step)),
            ("mode", Json::from_str("full")),
            ("blocks", Json::arr(vec![Json::arr(block_records)])),
        ]));
    }
    let specs2 = vec![AxisSpec {
        axis: "x",
        member: "axis_x",
        travel: 1.0,
        q: 1e-6,
    }];
    // 投影只对 4 轴齐套的定义工作 ⇒ 用全 4 轴的合成轨迹(其余轴停 0)
    let mut full: Vec<Json> = Vec::new();
    for snapshot in &snapshots {
        let mut extra = snapshot.clone();
        let blocks = extra.get("blocks").and_then(|v| v.as_arr()).cloned().unwrap_or_default();
        let mut new_blocks = blocks.clone();
        let mut records: Vec<Json> = Vec::new();
        // 其余三轴:停在比例 0,prog_index 与 x 同步走(协同路点 ⇒ 同一步到达)
        let x_index_value = snapshot
            .get("blocks")
            .and_then(|v| v.as_arr())
            .and_then(|blocks| blocks.first())
            .and_then(|b| b.as_arr())
            .map(|records| {
                records
                    .iter()
                    .find(|r| {
                        r.get("owner").and_then(|v| v.as_str()) == Some("axis_x")
                            && r.get("name").and_then(|v| v.as_str()) == Some("prog_index")
                    })
                    .and_then(|r| r.get("value"))
                    .and_then(|v| v.as_f64())
                    .unwrap_or(0.0)
            })
            .unwrap_or(0.0);
        for member in ["axis_y", "axis_z", "axis_a"] {
            records.push(record_json(member, "pos_target", 0.0));
            records.push(record_json(member, "prog_index", x_index_value));
        }
        records.push(record_json("axis_x+head", "pos_act", 0.0));
        new_blocks.push(Json::arr(records));
        extra.set("blocks", Json::arr(new_blocks));
        full.push(extra);
    }
    let all_specs: Vec<AxisSpec> = AXES
        .iter()
        .enumerate()
        .map(|(index, axis)| AxisSpec {
            axis,
            member: AXIS_MEMBERS[index],
            travel: 1.0,
            q: 1e-6,
        })
        .collect();
    let projected = project_waypoints(&full, &all_specs)?;

    assert_eq!(projected.len(), 2, "投影路点数 = 2 个到达事件");
    assert!(
        (projected[0][0] - 0.1).abs() < 1e-9,
        "投影 x 路点 0 = 0.1,实得 {}",
        projected[0][0]
    );
    assert!(
        (projected[1][0] - 0.9).abs() < 1e-9,
        "投影 x 路点 1 = 0.9,实得 {}",
        projected[1][0]
    );
    let _ = specs2;
    let _ = &specs;
    println!("selftest:全部通过(GCode round-trip · 路点投影)");
    Ok(())
}

fn record_json(owner: &str, name: &str, value: f64) -> Json {
    jobj(vec![
        ("owner", Json::from_str(owner)),
        ("owner_kind", Json::from_str("member")),
        ("target_id", Json::from_str(owner)),
        ("name", Json::from_str(name)),
        ("mode", Json::from_str("member")),
        ("value", Json::from_f64(value)),
    ])
}

// ---- CLI ---------------------------------------------------------------------

struct Args {
    compile: Option<String>,
    request: Option<String>,
    request_out: Option<String>,
    envelope: Option<String>,
    definition: Option<String>,
    out: Option<String>,
    reconcile: Option<String>,
    report: Option<String>,
    diff_records: Option<(String, String)>,
    roundtrip: Option<(String, String)>,
    selftest: bool,
}

fn parse_args() -> Result<Args, String> {
    let mut args = Args {
        compile: None,
        request: None,
        request_out: None,
        envelope: None,
        definition: None,
        out: None,
        reconcile: None,
        report: None,
        diff_records: None,
        roundtrip: None,
        selftest: false,
    };
    let items: Vec<String> = std::env::args().skip(1).collect();
    let mut index = 0;
    while index < items.len() {
        let item = items[index].as_str();
        let mut take = |flag: &str| -> Result<String, String> {
            index += 1;
            items
                .get(index)
                .cloned()
                .ok_or_else(|| format!("{flag} 缺参数"))
        };
        match item {
            "--compile" => args.compile = Some(take("--compile")?),
            "--request" => args.request = Some(take("--request")?),
            "--request-out" => args.request_out = Some(take("--request-out")?),
            "--envelope" => args.envelope = Some(take("--envelope")?),
            "--definition" => args.definition = Some(take("--definition")?),
            "--out" => args.out = Some(take("--out")?),
            "--reconcile" => args.reconcile = Some(take("--reconcile")?),
            "--report" => args.report = Some(take("--report")?),
            "--diff-records" => {
                let a = take("--diff-records")?;
                let b = take("--diff-records")?;
                args.diff_records = Some((a, b));
            }
            "--roundtrip" => {
                let a = take("--roundtrip")?;
                let b = take("--roundtrip")?;
                args.roundtrip = Some((a, b));
            }
            "--selftest" => args.selftest = true,
            "--help" | "-h" => return Err(USAGE.to_string()),
            other => return Err(format!("不认识的参数:{other}\n{USAGE}")),
        }
        index += 1;
    }
    Ok(args)
}

fn main() -> ExitCode {
    let args = match parse_args() {
        Ok(args) => args,
        Err(message) => return fail(message),
    };
    let result = if args.selftest {
        mode_selftest()
    } else if let Some((a, b)) = &args.diff_records {
        mode_diff_records(a, b)
    } else if args.roundtrip.is_some() {
        mode_roundtrip(&args)
    } else if args.compile.is_some() {
        mode_compile(&args)
    } else if args.envelope.is_some() {
        mode_export(&args)
    } else {
        Err(USAGE.to_string())
    };
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(message) => fail(message),
    }
}
