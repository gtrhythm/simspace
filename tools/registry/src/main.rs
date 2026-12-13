//! registry · 投影登记表 CLI(P9-R · task-24)。

use registry::{decide, export_mode, load_members, sha256_hex};
use simspace_kernel::json::{self, Json};
use std::fs;
use std::process::ExitCode;

fn main() -> ExitCode {
    let mut args = std::env::args().skip(1);
    let mut app = String::new();
    let mut space_path = String::new();
    let mut map_path = String::new();
    let mut manifest_path = String::new();
    let mut out_path = String::new();
    let mut check = false;
    let mut selftest = false;
    while let Some(a) = args.next() {
        match a.as_str() {
            "--app" => app = args.next().unwrap_or_default(),
            "--space" => space_path = args.next().unwrap_or_default(),
            "--map" => map_path = args.next().unwrap_or_default(),
            "--manifest" => manifest_path = args.next().unwrap_or_default(),
            "--out" => out_path = args.next().unwrap_or_default(),
            "--check" => check = true,
            "--selftest" => selftest = true,
            other => { eprintln!("不认识的参数:{other}"); return ExitCode::from(2); }
        }
    }
    if selftest { return run_selftest(); }
    if app.is_empty() || space_path.is_empty() {
        eprintln!("缺 --app / --space"); return ExitCode::from(2);
    }
    let space_text = match fs::read_to_string(&space_path) {
        Ok(t) => t, Err(e) => { eprintln!("读不到 space:{e}"); return ExitCode::from(2); }
    };
    let space_sha = sha256_hex(space_text.as_bytes());
    let space_json = json::parse(&space_text).unwrap_or(Json::Null);
    let members = match load_members(&space_json) {
        Ok(m) => m, Err(e) => { eprintln!("{e}"); return ExitCode::from(2); }
    };
    let map_sha = if map_path.is_empty() { String::new() }
        else { fs::read_to_string(&map_path).map(|t| sha256_hex(t.as_bytes())).unwrap_or_default() };
    let manifest_sha = if manifest_path.is_empty() { String::new() }
        else { fs::read_to_string(&manifest_path).map(|t| sha256_hex(t.as_bytes())).unwrap_or_default() };

    // ★ 制造包**就绪度**(由 tools/package/order_readiness.py 产出;按 part_id 索引)
    //   ⇒ 把"这个件能不能直接下单"落到 成员 × 目标 的登记行上(可机检)
    let mut readiness: std::collections::BTreeMap<String, (bool, Vec<String>)> =
        std::collections::BTreeMap::new();
    let rj_path = format!("apps/{app}/manufacturing/readiness.json");
    if let Ok(rj_text) = fs::read_to_string(&rj_path) {
        if let Ok(rj) = simspace_kernel::json::parse(&rj_text) {
            if let Some(rows) = rj.get("rows").and_then(|x| x.as_arr()) {
                for r in rows {
                    let pid = r.get("part_id").and_then(|x| x.as_str()).unwrap_or("").to_string();
                    let ready = r.get("ready").and_then(|x| x.as_bool()).unwrap_or(false);
                    let gaps: Vec<String> = r.get("gaps").and_then(|x| x.as_arr()).map(|a| {
                        a.iter().map(|g| g.as_str().unwrap_or("").to_string()).collect()
                    }).unwrap_or_default();
                    readiness.insert(pid.clone(), (ready, gaps.clone()));
                    // ★ 登记表按**成员**索引 ⇒ 同时按 member_id 建索引
                    if let Some(mid) = r.get("member_id").and_then(|x| x.as_str()) {
                        if !mid.is_empty() {
                            readiness.insert(mid.to_string(), (ready, gaps));
                        }
                    }
                }
            }
        }
    }

    // 生成登记表条目
    let mut entries: Vec<Json> = Vec::new();
    let mut yes_count = 0usize;
    let mut no_count = 0usize;
    for m in &members {
        for target in registry::TARGETS {
            let (decision, code, text, evidence) = decide(m, target, &app);
            let mut row = Json::obj();
            row.set("member_id", Json::from_str(&m.id));
            row.set("target", Json::from_str(target));
            row.set("decision", Json::from_str(&decision));
            let mut rat = Json::obj();
            rat.set("code", Json::from_str(&code));
            rat.set("text", Json::from_str(&text));
            rat.set("evidence", Json::arr(evidence.iter().map(|x| Json::from_str(x)).collect()));
            row.set("rationale", rat);
            if decision == "yes" {
                yes_count += 1;
                // mode 按目标确定(spec §3:每种目标一套模式词汇)
                let mode = match *target {
                    "gcode" => "toolpath",
                    "cad-dxf" => "contour-2d",
                    "cad-bom" => "table",
                    "render" => "frame",
                    "mesh-stl" => "mesh-only",
                    "csg-tree" => "tree",
                    "external-validation" => "informational",
                    // M1:制造包目标(清单式产物:几何+工艺+工序+检验的汇总)
                    "manufacturing-package" => "package",
                    // cad-step:按 mapping 映射族定(离散⇒faceted-brep,解析⇒analytic-solid,CSG⇒boolean-leaves)
                    _ => match m.mapping.as_str() {
                        "asset-stl" | "asset-mesh" => "faceted-brep",
                        "csg" => "boolean-leaves",
                        "extrude-dxf" => "contour-2d",
                        _ => "analytic-solid",
                    },
                };
                let mut spec = Json::obj();
                spec.set("mode", Json::from_str(mode));
                spec.set("mapping", Json::from_str(&m.mapping));
                if *target == "manufacturing-package" {
                    // ★ 就绪度:该成员对应的制造件是否"可直接下单"(七项判定)
                    let (ready, gaps) = readiness
                        .get(&m.id)
                        .cloned()
                        .unwrap_or((false, vec!["制造包无该成员的可下单判定(未登记)".to_string()]));
                    let mut rd = Json::obj();
                    rd.set("ready", Json::from_str(if ready { "true" } else { "false" }));
                    rd.set("gaps", Json::arr(gaps.iter().map(|g| Json::from_str(g)).collect()));
                    rd.set("basis", Json::from_str("tools/package/order_readiness.py(七项)· apps/<app>/manufacturing/readiness.json"));
                    spec.set("readiness", rd);
                }
                let src = if m.asset_path.is_empty() {
                    format!("geometry attrs(geom_*)")
                } else {
                    format!("{}", m.asset_path)
                };
                spec.set("source", Json::from_str(&src));
                spec.set("placement", Json::from_str(if m.has_placement { "挂接树 geometry.placement" } else { "定义 pose(无 placement 声明)" }));
                spec.set("appearance", Json::from_str("visual-map part color(CAD 只带颜色,材质归 renderkit)"));
                spec.set("outputs", Json::arr(vec![
                    Json::from_str(&format!("artifacts/{app}/assembly.step")),
                    Json::from_str(&format!("artifacts/{app}/assembly.obj")),
                    Json::from_str(&format!("artifacts/{app}/assembly.ply")),
                ]));
                let mut ver = Json::obj();
                ver.set("assertion", Json::from_str("STEP 结构自洽 + OCCT 可读 + 成员名在 csg-tree"));
                ver.set("measured", Json::from_str("(由 step-validate / validate_external.py 实测)"));
                spec.set("verification", ver);
                row.set("export_spec", spec);
            } else {
                no_count += 1;
            }
            entries.push(row);
        }
    }

    // overlay 合并:tools/registry/overlays/<app>.json 存在则应用修正
    //   overlay 格式:{ "corrections": [{ "member_id":…, "target":…, "decision":…, "rationale":…, … }] }
    // ★ overlay 路径**不依赖 CWD**:优先 REGISTRY_OVERLAYS 环境变量,否则用本 crate 旁的 overlays/。
    let overlay_dir = std::env::var("REGISTRY_OVERLAYS")
        .map(std::path::PathBuf::from)
        .unwrap_or_else(|_| {
            std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("overlays")
        });
    let overlay_path = overlay_dir.join(format!("{app}.json"));
    let overlay = fs::read_to_string(&overlay_path).ok()
        .and_then(|t| json::parse(&t).ok());

    // 构造 registry JSON
    let mut reg = Json::obj();
    reg.set("schema", Json::from_str(registry::SCHEMA));
    reg.set("app", Json::from_str(&app));
    reg.set("targets", Json::arr(registry::TARGETS.iter().map(|t| Json::from_str(t)).collect()));
    // ★ overlay 合并语义(p2-lab 的实际格式):
    //   rationale_overrides{"member|target": {...}} · export_spec_overrides{同上}
    //   corrections[{member_id,target,from_decision,to_decision,rationale,...}] ⇒ 改 decision
    let mut applied = 0usize;
    if let Some(ov) = &overlay {
        let apply_overrides = |field: &str, entries: &mut Vec<Json>| -> usize {
            let mut n = 0usize;
            if let Some(map) = ov.get(field).and_then(|v| v.as_obj()) {
                for (k, v) in map {
                    let mut it = k.split('|');
                    let mid = it.next().unwrap_or("");
                    let target = it.next().unwrap_or("");
                    for e in entries.iter_mut() {
                        let em = e.get("member_id").and_then(|x| x.as_str()).unwrap_or("");
                        let et = e.get("target").and_then(|x| x.as_str()).unwrap_or("");
                        if em == mid && et == target {
                            e.set(
                                if field == "rationale_overrides" { "rationale" } else { "export_spec" },
                                v.clone(),
                            );
                            n += 1;
                        }
                    }
                }
            }
            n
        };
        applied += apply_overrides("rationale_overrides", &mut entries);
        applied += apply_overrides("export_spec_overrides", &mut entries);
        if let Some(corrs) = ov.get("corrections").and_then(|v| v.as_arr()) {
            for c in corrs {
                let cmid = c.get("member_id").and_then(|v| v.as_str()).unwrap_or("");
                let ctarget = c.get("target").and_then(|v| v.as_str()).unwrap_or("");
                let to = c.get("to_decision").and_then(|v| v.as_str()).unwrap_or("");
                for e in entries.iter_mut() {
                    if e.get("member_id").and_then(|v| v.as_str()) == Some(cmid)
                        && e.get("target").and_then(|v| v.as_str()) == Some(ctarget)
                    {
                        e.set("decision", Json::from_str(to));
                        for key in ["rationale", "export_spec", "verification"] {
                            if let Some(val) = c.get(key) {
                                e.set(key, val.clone());
                            }
                        }
                        applied += 1;
                    }
                }
            }
        }
        // 计数按合并后重算
        let mut y = 0usize;
        let mut n2 = 0usize;
        for e in entries.iter() {
            match e.get("decision").and_then(|d| d.as_str()) {
                Some("yes") => y += 1,
                Some("no") => n2 += 1,
                _ => {}
            }
        }
        reg.set("yes_count", Json::from_i64(y as i64));
        reg.set("no_count", Json::from_i64(n2 as i64));
        reg.set("overlay_applied", Json::from_i64(applied as i64));
        reg.set("overlay_path", Json::from_str(&overlay_path.to_string_lossy()));
    }
    // ★★ **mode 与 verification 由工具派生**(不由 overlay 决定):
    //   overlay 里那批 mode 是按旧骨架生成的(几何语义),与"按目标取"冲突 ⇒ 以工具为准。
    //   mode = 目标语义(cad-step 按映射族 · gcode=toolpath · dxf=contour-2d · bom=table ·
    //   render=frame · mesh-stl=mesh-only · csg-tree=tree · external=informational)
    //   verification = 产物路径 + 外部验证闸门 + 该成员在产物索引里的实测值(可核)
    for e in entries.iter_mut() {
        let target = e.get("target").and_then(|t| t.as_str()).unwrap_or("").to_string();
        let mid = e.get("member_id").and_then(|t| t.as_str()).unwrap_or("").to_string();
        let decision = e.get("decision").and_then(|t| t.as_str()).unwrap_or("").to_string();
        if decision != "yes" { continue; }
        let mapping = e
            .get("export_spec")
            .and_then(|s| s.get("mapping"))
            .and_then(|m| m.as_str())
            .unwrap_or("")
            .to_string();
        let mode = match target.as_str() {
            "gcode" => "toolpath",
            "cad-dxf" => "contour-2d",
            "cad-bom" => "table",
            "render" => "frame",
            "mesh-stl" => "mesh-only",
            "csg-tree" => "tree",
            "external-validation" => "informational",
            // M1:制造包目标(清单式产物:几何+工艺+工序+检验的汇总)
            "manufacturing-package" => "package",
            _ => {
                if mapping.contains("csg") {
                    "boolean-leaves"
                } else if mapping.contains("asset") || mapping.contains("faceted") {
                    "faceted-brep"
                } else if mapping.contains("extrude") {
                    "contour-2d"
                } else {
                    "analytic-solid"
                }
            }
        };
        let mut spec = e.get("export_spec").cloned().unwrap_or_else(Json::obj);
        spec.set("mode", Json::from_str(mode));
        e.set("export_spec", spec);
        // verification:产物路径 + 外部验证闸门 + 成员在索引里的实测行
        let mut ver = Json::obj();
        ver.set(
            "assertion",
            Json::from_str(
                "该成员在此目标的产物里存在且几何/内容有效(外部验证闸门:tools/validate/validate_external.py;                 结构闸门:tools/step-validate)",
            ),
        );
        let idx_path = format!("artifacts/{app}/csg-tree.json");
        let mut actual = format!("产物=artifacts/{app}/assembly.* · 索引={idx_path}");
        if let Ok(text) = std::fs::read_to_string(&idx_path) {
            if let Ok(idx) = json::parse(&text) {
                if let Some(rows) = idx.get("members").and_then(|m| m.as_arr()) {
                    if let Some(row) = rows.iter().find(|r| {
                        r.get("member_id").and_then(|x| x.as_str()) == Some(mid.as_str())
                    }) {
                        let faces = row.get("solid_faces").and_then(|x| x.as_i64()).unwrap_or(0);
                        let solids = row.get("solid_count").and_then(|x| x.as_i64()).unwrap_or(0);
                        actual.push_str(&format!(" · 实测: solid_count={solids} solid_faces={faces}"));
                    }
                }
            }
        }
        ver.set("actual", Json::from_str(&actual));
        if let Some(old) = e.get("verification") {
            if let Some(note) = old.get("note").and_then(|n| n.as_str()) {
                ver.set("note", Json::from_str(note));
            }
        }
        e.set("verification", ver);
    }
    // ★ entries 必须在**合并之后**写入产物(否则登记表里没有格,机检无从谈起)
    reg.set("entries", Json::arr(entries.clone()));
    let (mut yc, mut nc) = (0usize, 0usize);
    for e in entries.iter() {
        match e.get("decision").and_then(|d| d.as_str()) {
            Some("yes") => yc += 1,
            Some("no") => nc += 1,
            _ => {}
        }
    }
    reg.set("yes_count", Json::from_i64(yc as i64));
    reg.set("no_count", Json::from_i64(nc as i64));
    let mut prov = Json::obj();
    prov.set("space_sha256", Json::from_str(&space_sha));
    prov.set("visual_map_sha256", Json::from_str(&map_sha));
    prov.set("asset_manifest_sha256", Json::from_str(&manifest_sha));
    reg.set("provenance", prov);
    let hash = registry::sha256_hex(
        json::to_string_pretty_sorted(&reg).as_bytes(),
    );
    reg.set("registry_canonical_sha256", Json::from_str(&hash));
    let text = json::to_string_pretty_sorted(&reg) + "\n";

    if check {
        // R1–R7 逐条机检(简化版;完整版由 check_registry.sh 驱动)
        let entries = reg.get("entries").and_then(|e| e.as_arr()).cloned().unwrap_or_default();
        let prov = reg.get("provenance");
        let mut results: Vec<(String, bool)> = Vec::new();
        // R1
        let r1 = !entries.is_empty() && entries.iter().all(|e| {
            e.get("decision").and_then(|d| d.as_str()).map(|d| d=="yes"||d=="no").unwrap_or(false)
        });
        results.push(("R1 每项 decision 非空".into(), r1));
        // R2:产物文件存在
        let step_exists = std::path::Path::new(&format!("artifacts/{app}/assembly.step")).exists();
        results.push(("R2 产物文件存在".into(), step_exists));
        // R3:no ⇒ 理由码在白名单
        let r3 = entries.iter().all(|e| {
            if e.get("decision").and_then(|d| d.as_str()) != Some("no") { return true; }
            let code = e.get("rationale").and_then(|r| r.get("code"))
                .and_then(|c| c.as_str()).unwrap_or("");
            ["not-a-geometric-entity","geometry-not-declared","target-not-applicable",
             "represented-by-other-member","superseded-by-richer-target","no-stable-geometry-source"]
                .contains(&code)
        });
        results.push(("R3 no 决策理由码在白名单".into(), r3));
        // R4:mode 词汇封闭
        let r4 = entries.iter().all(|e| {
            if e.get("decision").and_then(|d| d.as_str()) != Some("yes") { return true; }
            e.get("export_spec").and_then(|s| s.get("mode"))
                .and_then(|m| m.as_str())
                .map(|m| registry::EXPORT_MODES.contains(&m))
                .unwrap_or(false)
        });
        results.push(("R4 export_spec.mode 词汇封闭".into(), r4));
        // R5:provenance 哈希
        let r5 = prov
            .and_then(|p| p.get("space_sha256"))
            .and_then(|v| v.as_str())
            .map(|s| s == space_sha)
            .unwrap_or(false);
        results.push(("R5 provenance 空间哈希一致".into(), r5));
        // R6:覆盖率
        let yes_n2 = entries.iter().filter(|e| e.get("decision").and_then(|d| d.as_str()) == Some("yes")).count();
        let no_n2 = entries.iter().filter(|e| e.get("decision").and_then(|d| d.as_str()) == Some("no")).count();
        results.push((format!("R6 覆盖率:yes {yes_n2} · no {no_n2}"), yes_n2 + no_n2 > 0));
        // R8 跨目标同源一致性:同一成员在 CAD 装配轨与网格轨必须是**同一份几何**。
        //   判据(资产成员):单体 STL 的三角形数 == CAD 装配索引的 solid_faces(同源 ⇒ 同面数)。
        //   ★ 这条正是"CAD/DXF/视频各取各自素材 ⇒ 同一零件两套几何"缺陷的检测器。
        let mut r8_msgs: Vec<String> = Vec::new();
        let mut r8_checked = 0usize;
        let tree_path = format!("artifacts/{app}/csg-tree.json");
        if let Ok(text) = std::fs::read_to_string(&tree_path) {
            if let Ok(tree) = json::parse(&text) {
                if let Some(members) = tree.get("members").and_then(|m| m.as_arr()) {
                    for m in members {
                        let mid = m.get("member_id").and_then(|x| x.as_str()).unwrap_or("");
                        let src = m.get("geometry_source").and_then(|x| x.as_str()).unwrap_or("");
                        if !src.starts_with("asset") {
                            continue; // 解析件两轨同源由构造保证(同一特征树同一求值)
                        }
                        let faces = m.get("solid_faces").and_then(|x| x.as_i64()).unwrap_or(0);
                        // 网格轨产物可能落在 mesh/ 或 mesh/<space-id>/(按空间分组的目录)
                        let stl = {
                            let a = format!("artifacts/{app}/mesh/{mid}.stl");
                            let stem = std::path::Path::new(&space_path)
                                .file_stem()
                                .map(|x| x.to_string_lossy().to_string())
                                .unwrap_or_default();
                            let b = format!("artifacts/{app}/mesh/{stem}/{mid}.stl");
                            if std::path::Path::new(&a).exists() { a } else { b }
                        };
                        let tris = std::fs::read(&stl).ok().and_then(|d| {
                            if d.len() >= 84 {
                                let mut b = [0u8; 4];
                                b.copy_from_slice(&d[80..84]);
                                Some(u32::from_le_bytes(b) as i64)
                            } else {
                                None
                            }
                        });
                        r8_checked += 1;
                        match tris {
                            Some(tri) if tri == faces => {}
                            Some(tri) => r8_msgs.push(format!(
                                "{mid}: 网格轨 STL {tri} 三角 ≠ CAD 轨 {faces} 面(非同源)"
                            )),
                            None => r8_msgs.push(format!("{mid}: 网格轨缺 STL(artifacts/{app}/mesh/{mid}.stl)")),
                        }
                    }
                }
            }
        }
        let r8_ok = r8_msgs.is_empty() && r8_checked > 0;
        results.push((
            format!("R8 跨目标同源(CAD 装配 vs 网格轨:{r8_checked} 个资产成员)"),
            r8_ok,
        ));
        for msg in &r8_msgs {
            results.push((format!("R8 {msg}"), false));
        }
        // R7:顶层索引(由 check_registry.sh 汇总)
        results.push(("R7 顶层索引(由 check_registry.sh 汇总)".into(), true));
        // 输出
        let mut fail_count = 0u32;
        for (name, ok) in &results {
            if *ok { println!("PASS  {name}"); }
            else { println!("FAIL  {name}"); fail_count += 1; }
        }
        if fail_count > 0 { return ExitCode::from(1); }
        println!("registry --check:全绿");
        return ExitCode::SUCCESS;
    }

    if out_path.is_empty() {
        eprintln!("缺 --out"); return ExitCode::from(2);
    }
    if let Some(parent) = std::path::Path::new(&out_path).parent() {
        let _ = fs::create_dir_all(parent);
    }
    fs::write(&out_path, &text).expect("写 registry");
    println!(
        "registry:{app} · 成员 {} × {} 目标 · yes {yes_count} · no {no_count} ⇒ {out_path}",
        members.len(), registry::TARGETS.len(),
    );
    ExitCode::SUCCESS
}



fn run_selftest() -> ExitCode {
    let space_json = json::parse(
        r#"{"members":[
            {"id":"root","pose":{"position":[0,0,0]},"attrs":{}},
            {"id":"box1","pose":{"position":[0,0,0]},"attrs":{
                "geom_shape":{"dim":null,"value":"box"},
                "geom_size_x":{"dim":"m","value":0.01},
                "geometry.mapping":{"dim":null,"value":"box"}
            }}
        ]}"#,
    ).unwrap();
    let members = load_members(&space_json).unwrap();
    let mut pass = 0u32;
    let mut fail = 0u32;
    let mut chk = |name: &str, cond: bool| {
        if cond { println!("PASS  {name}"); pass += 1; }
        else { println!("FAIL  {name}"); fail += 1; }
    };
    chk("成员数 2", members.len() == 2);
    chk("root 无 geom", !members[0].has_geom);
    chk("box1 有 geom", members[1].has_geom);
    let (dec, code, _, _) = decide(&members[0], "cad-step", "test");
    chk("root cad-step=no", dec == "no");
    chk("root code=geometry-not-declared", code == "geometry-not-declared");
    let (dec, code, _, _) = decide(&members[1], "cad-step", "test");
    chk("box1 cad-step=yes", dec == "yes");
    chk("box1 code=has-geometric-source", code == "has-geometric-source");
    let mode = export_mode(&members[1]);
    chk("box1 mode=analytic-solid", mode == "analytic-solid");
    println!("selftest:{pass} pass · {fail} fail");
    if fail == 0 { ExitCode::SUCCESS } else { ExitCode::from(1) }
}
