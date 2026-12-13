//! world-render —— 世界函数渲染器 CLI(task P6-render · 用户拍板"观测即函数求值")。
//!
//! 输入:mesh-export 装配产物 assembly.obj/.mtl(世界坐标 mm · 逐实体色)
//!      + 相机参数(--eye/--target/--fov 或 --fit 自动取景)
//! 输出:<out>.ppm(证据轨真彩) + <out>.entities.json(实体索引图,掩码反查)
//!
//! 确定性:固定相机/步进上限,同输入逐字节同输出。
use geo_kernel::world::{render, write_ppm, Camera, WorldFn};
use std::collections::BTreeMap;

fn main() {
    let mut obj = None;
    let mut out = String::from("world.ppm");
    let (mut width, mut height) = (960u32, 720u32);
    let mut fov = 40.0f64;
    let mut eye: Option<[f64; 3]> = None;
    let mut target: Option<[f64; 3]> = None;
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        match a.as_str() {
            "--obj" => obj = Some(args.next().expect("--obj 后面要有路径")),
            "--out" => out = args.next().expect("--out 后面要有路径"),
            "--width" => width = args.next().expect("--width 后面要有数字").parse().expect("数字"),
            "--height" => height = args.next().expect("--height 后面要有数字").parse().expect("数字"),
            "--fov" => fov = args.next().expect("--fov 后面要有数字").parse().expect("数字"),
            "--eye" => {
                let v = args.next().expect("--eye x,y,z");
                let p: Vec<f64> = v.split(',').map(|s| s.parse().expect("数字")).collect();
                eye = Some([p[0], p[1], p[2]]);
            }
            "--target" => {
                let v = args.next().expect("--target x,y,z");
                let p: Vec<f64> = v.split(',').map(|s| s.parse().expect("数字")).collect();
                target = Some([p[0], p[1], p[2]]);
            }
            other => {
                eprintln!(
                    "不认识的参数:{other}(封闭参数表:--obj --out --width --height --fov --eye --target)"
                );
                std::process::exit(2);
            }
        }
    }
    let obj_path = obj.expect("必须给 --obj <assembly.obj>");

    // ---- 读 OBJ/MTL:每 'o' 组一个实体(世界坐标 mm,usemtl 决定颜色) ----
    let mtl_path = obj_path.replace(".obj", ".mtl");
    let mut mtl_colors: BTreeMap<String, [u8; 3]> = BTreeMap::new();
    let mut cur_mtl = String::new();
    for line in std::fs::read_to_string(&mtl_path).expect("读 mtl").lines() {
        let t: Vec<&str> = line.split_whitespace().collect();
        match t.first().copied() {
            Some("newmtl") => cur_mtl = t.get(1).unwrap_or(&"").to_string(),
            Some("Kd") => {
                let c: Vec<f64> = t[1..4].iter().map(|s| s.parse().unwrap()).collect();
                let to8 = |v: f64| (v.clamp(0.0, 1.0) * 255.0).round() as u8;
                mtl_colors.insert(cur_mtl.clone(), [to8(c[0]), to8(c[1]), to8(c[2])]);
            }
            _ => {}
        }
    }
    let mut order: Vec<String> = Vec::new();
    let mut tris: BTreeMap<String, Vec<[[f64; 3]; 3]>> = BTreeMap::new();
    let mut cur_entity = String::new();
    let mut cur_color = [200u8, 200, 200];
    let mut verts: Vec<[f64; 3]> = Vec::new();
    for line in std::fs::read_to_string(&obj_path).expect("读 obj").lines() {
        let t: Vec<&str> = line.split_whitespace().collect();
        match t.first().copied() {
            Some("o") => {
                cur_entity = t.get(1).unwrap_or(&"unnamed").to_string();
                cur_color = *mtl_colors.get(&cur_entity).unwrap_or(&[200, 200, 200]);
                order.push(cur_entity.clone());
                tris.entry(cur_entity.clone()).or_default();
            }
            Some("v") => verts.push([
                t[1].parse().unwrap(),
                t[2].parse().unwrap(),
                t[3].parse().unwrap(),
            ]),
            Some("usemtl") => {
                cur_color = mtl_colors
                    .get(t.get(1).copied().unwrap_or(""))
                    .copied()
                    .unwrap_or([200, 200, 200]);
            }
            Some("f") => {
                let idx: Vec<usize> = t[1..]
                    .iter()
                    .map(|p| p.split('/').next().unwrap().parse::<usize>().unwrap() - 1)
                    .collect();
                for k in 1..idx.len() - 1 {
                    tris.entry(cur_entity.clone()).or_default().push([
                        verts[idx[0]],
                        verts[idx[k]],
                        verts[idx[k + 1]],
                    ]);
                }
                // usemtl 在 o 内切换时:同一实体保持其首色(evidence 轨逐实体单色口径)
                let _ = cur_color;
            }
            _ => {}
        }
    }
    let _ = cur_color;
    let mut entities: Vec<(String, Vec<[[f64; 3]; 3]>, [u8; 3])> = Vec::new();
    for name in &order {
        let tris = tris.remove(name).unwrap_or_default();
        if tris.is_empty() {
            continue;
        }
        let color = cur_color_of(&mtl_colors, name);
        entities.push((name.clone(), tris, color));
    }
    if entities.is_empty() {
        eprintln!("世界函数装载失败:没有可渲染实体");
        std::process::exit(2);
    }
    let world = WorldFn::build(&entities);

    // ---- 相机:未给 eye/target 则 --fit 自动取景 ----
    let mut lo = [f64::INFINITY; 3];
    let mut hi = [f64::NEG_INFINITY; 3];
    for (_name, tris, _c) in &entities {
        for t in tris {
            for v in t {
                for i in 0..3 {
                    lo[i] = lo[i].min(v[i]);
                    hi[i] = hi[i].max(v[i]);
                }
            }
        }
    }
    let ctr = [(lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, (lo[2] + hi[2]) / 2.0];
    let span = (hi[0] - lo[0]).max((hi[1] - lo[1]).max(hi[2] - lo[2]));
    let eye = eye.unwrap_or([
        ctr[0] + span * 1.2,
        ctr[1] - span * 1.7,
        ctr[2] + span * 0.9,
    ]);
    let target = target.unwrap_or(ctr);
    if std::env::var("WORLD_DEBUG").is_ok() {
        let (idx, d) = world.eval(target);
        eprintln!("[debug] target={:?} idx={} d={}", target, idx, d);
        let (idx2, d2) = world.eval([target[0]+1.0, target[1], target[2]]);
        eprintln!("[debug] +1mm idx={} d={}", idx2, d2);
    }

    let cam = Camera { eye, target, up: [0.0, 0.0, 1.0], fov_y_deg: fov };
    let frame = render(&world, &cam, width, height);
    write_ppm(&out, &frame).expect("写 ppm");

    // ---- 实体索引图(掩码反查链) ----
    let mut ent_json = String::from("{\"width\":");
    ent_json.push_str(&width.to_string());
    ent_json.push_str(",\"height\":");
    ent_json.push_str(&height.to_string());
    ent_json.push_str(",\"names\":[");
    for (i, e) in world.names.iter().enumerate() {
        if i > 0 {
            ent_json.push(',');
        }
        ent_json.push_str(&format!("\"{}\"", e));
    }
    ent_json.push_str("],\"colors\":[");
    for (i, c) in world.colors.iter().enumerate() {
        if i > 0 {
            ent_json.push(',');
        }
        ent_json.push_str(&format!("[{},{},{}]", c[0], c[1], c[2]));
    }
    ent_json.push_str("],\"pixels\":[");
    for (i, idx) in frame.entity.iter().enumerate() {
        if i > 0 {
            ent_json.push(',');
        }
        ent_json.push_str(&idx.to_string());
    }
    ent_json.push_str("],\"depth_mm\":[");
    for (i, d) in frame.depth.iter().enumerate() {
        if i > 0 {
            ent_json.push(',');
        }
        if d.is_finite() {
            ent_json.push_str(&format!("{:.6}", d));
        } else {
            ent_json.push_str("null");
        }
    }
    ent_json.push_str("]}");
    std::fs::write(format!("{}.entities.json", out.trim_end_matches(".ppm")), ent_json).expect("写 entities");
    println!(
        "世界函数渲染完成:{} ({}×{}) 实体 {} · 命中像素 {}",
        out,
        width,
        height,
        world.names.len(),
        frame.entity.iter().filter(|x| **x >= 0).count()
    );
}

fn cur_color_of(mtl_colors: &BTreeMap<String, [u8; 3]>, entity: &str) -> [u8; 3] {
    mtl_colors
        .get(&format!("mtl_{entity}"))
        .copied()
        .unwrap_or([200, 200, 200])
}
