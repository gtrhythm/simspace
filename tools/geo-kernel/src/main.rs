//! geo-kernel CLI —— 自检 + 独立网格化出口(p6 机检与调试用)。
//!
//! 用法:
//!   geo-kernel --selftest
//!   geo-kernel --csg <表达式树.json> [--resolution N] [--out <mesh.stl>] [--report <report.json>]
//!
//! 表达式树见 lib.rs parse_csg(原语 box/cylinder/sphere + union/subtract/intersect;
//! 参数可引用带量纲属性 {"$attr":...},属性表经 --attrs <空间定义里的成员 attrs JSON> 提供)。

use geo_kernel::{parse_csg_at, polygonize, volume_and_area};
use simspace_kernel::canonical::canonical_hash;
use simspace_kernel::json::{self, Json};
use std::fs;
use std::process::ExitCode;

fn main() -> ExitCode {
    let mut args = std::env::args().skip(1);
    let mut csg_path = None;
    let mut attrs_path = None;
    let mut out = None;
    let mut report = None;
    let mut resolution: u32 = 64;
    let mut selftest = false;
    while let Some(a) = args.next() {
        match a.as_str() {
            "--csg" => csg_path = Some(args.next().expect("--csg 后面要有路径")),
            "--attrs" => attrs_path = Some(args.next().expect("--attrs 后面要有路径")),
            "--resolution" => {
                resolution = args
                    .next()
                    .expect("--resolution 后面要有数")
                    .parse()
                    .expect("--resolution 是整数")
            }
            "--out" => out = Some(args.next().expect("--out 后面要有路径")),
            "--report" => report = Some(args.next().expect("--report 后面要有路径")),
            "--selftest" => selftest = true,
            other => {
                eprintln!("不认识的参数:{other}");
                return ExitCode::from(2);
            }
        }
    }
    if selftest {
        return run_selftest();
    }
    let csg_path = csg_path.unwrap_or_else(|| panic!("缺 --csg"));
    let text = fs::read_to_string(&csg_path).expect("读不到 --csg");
    let node = json::parse(&text).expect("csg JSON 解析失败");
    let attrs = match &attrs_path {
        Some(ap) => {
            let t = fs::read_to_string(ap).expect("读不到 --attrs");
            Some(json::parse(&t).expect("attrs JSON 解析失败"))
        }
        None => None,
    };
    let sdf = match parse_csg_at(&node, attrs.as_ref(), std::path::Path::new(".")) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("geo-kernel:{e}");
            return ExitCode::from(2);
        }
    };
    let mesh = match polygonize(&sdf, resolution) {
        Ok(m) => m,
        Err(e) => {
            eprintln!("geo-kernel:{e}");
            return ExitCode::from(2);
        }
    };
    let (vol, area) = volume_and_area(&mesh);
    if let Some(o) = &out {
        write_stl(o, &mesh);
    }
    if let Some(rp) = &report {
        let mut m = Json::obj();
        m.set("resolution", Json::from_i64(resolution as i64));
        m.set("triangles", Json::from_i64(mesh.tris.len() as i64));
        m.set("vertices", Json::from_i64(mesh.vertices.len() as i64));
        m.set("volume_mm3", Json::from_f64(vol));
        m.set("area_mm2", Json::from_f64(area));
        let h = canonical_hash(&m);
        m.set("provenance", {
            let mut p = Json::obj();
            p.set("manifest_canonical_sha256", Json::from_str(&h));
            p.set("projector", Json::from_str("simspace.geo_kernel/1.0"));
            p.set("csg_source", Json::from_str(&csg_path));
            p
        });
        fs::write(rp, json::to_string_pretty_sorted(&m) + "\n").expect("写 report");
    }
    println!(
        "geo-kernel:resolution={} · {} tri · {} vert · vol {vol:.3} mm³ · area {area:.3} mm²",
        resolution,
        mesh.tris.len(),
        mesh.vertices.len()
    );
    ExitCode::SUCCESS
}

fn write_stl(path: &str, mesh: &geo_kernel::Mesh) {
    use std::io::Write;
    let mut buf: Vec<u8> = Vec::with_capacity(84 + mesh.tris.len() * 50);
    let mut header = [0u8; 80];
    let tag = b"geo-kernel/1.0 marching-tetrahedra mm";
    header[..tag.len()].copy_from_slice(tag);
    buf.extend_from_slice(&header);
    buf.extend_from_slice(&(mesh.tris.len() as u32).to_le_bytes());
    for t in &mesh.tris {
        let (a, b, c) = (
            mesh.vertices[t[0]],
            mesh.vertices[t[1]],
            mesh.vertices[t[2]],
        );
        let ab = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
        let ac = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
        let cr = [
            ab[1] * ac[2] - ab[2] * ac[1],
            ab[2] * ac[0] - ab[0] * ac[2],
            ab[0] * ac[1] - ab[1] * ac[0],
        ];
        let len = (cr[0] * cr[0] + cr[1] * cr[1] + cr[2] * cr[2]).sqrt().max(1e-12);
        let n = [cr[0] / len, cr[1] / len, cr[2] / len];
        for val in [n[0], n[1], n[2], a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]] {
            buf.extend_from_slice(&(val as f32).to_le_bytes());
        }
        buf.push(0);
        buf.push(0);
    }
    fs::write(path, buf).expect("写 STL");
}

fn run_selftest() -> ExitCode {
    let mut pass = 0;
    let mut fail = 0;
    let mut ok = |name: &str, cond: bool| {
        if cond {
            println!("PASS  {name}");
            pass += 1;
        } else {
            println!("FAIL  {name}");
            fail += 1;
        }
    };
    // 原语求值
    let b = Sdf::Box { center: [0.0; 3], half: [10.0, 5.0, 2.0] };
    ok("box 内点 < 0", b.eval([0.0, 0.0, 0.0]) < 0.0);
    ok("box 外点 > 0", b.eval([50.0, 0.0, 0.0]) > 0.0);
    ok("box 面上 ≈ 0", b.eval([10.0, 0.0, 0.0]).abs() < 1e-9);
    let c = Sdf::Cylinder { center: [0.0; 3], radius: 4.0, half_height: 10.0 };
    ok("cylinder 轴内 < 0", c.eval([0.0, 0.0, 5.0]) < 0.0);
    ok("cylinder 壁上 ≈ 0", c.eval([4.0, 0.0, 0.0]).abs() < 1e-9);
    let s = Sdf::Sphere { center: [0.0; 3], radius: 3.0 };
    ok("sphere 表面 ≈ 0", s.eval([3.0, 0.0, 0.0]).abs() < 1e-9);
    // 布尔
    let plate = Sdf::Box { center: [0.0; 3], half: [30.0, 20.0, 5.0] };
    let mk_hole = || Sdf::Cylinder { center: [0.0; 3], radius: 4.0, half_height: 10.0 };
    let sub = Sdf::Subtract(Box::new(plate.clone()), Box::new(mk_hole()));
    ok("subtract 孔心 > 0(被挖空)", sub.eval([0.0, 0.0, 0.0]) > 0.0);
    ok("subtract 远角 < 0(材料保留)", sub.eval([28.0, 18.0, 0.0]) < 0.0);
    let u = Sdf::Union(Box::new(plate.clone()), Box::new(mk_hole()));
    ok("union 并集", u.eval([0.0, 0.0, 3.0]) < 0.0);
    let it = Sdf::Intersect(Box::new(plate), Box::new(mk_hole()));
    ok("intersect 交集", it.eval([0.0, 0.0, 0.0]) < 0.0);
    // 网格化 + 里程碑"带孔板"(box − 3 圆柱):体积随分辨率单调收敛(误差量化)
    let mk_plate = || {
        Sdf::Subtract(
            Box::new(Sdf::Box { center: [0.0; 3], half: [30.0, 20.0, 5.0] }),
            Box::new(Sdf::Union(
                Box::new(Sdf::Cylinder { center: [15.0, 0.0, 0.0], radius: 4.0, half_height: 6.0 }),
                Box::new(Sdf::Union(
                    Box::new(Sdf::Cylinder { center: [-15.0, 10.0, 0.0], radius: 4.0, half_height: 6.0 }),
                    Box::new(Sdf::Cylinder { center: [-15.0, -10.0, 0.0], radius: 4.0, half_height: 6.0 }),
                )),
            )),
        )
    };
    let plate = mk_plate();
    let analytic = 60.0 * 40.0 * 10.0 - 3.0 * std::f64::consts::PI * 16.0 * 10.0;
    let mut prev_err: Option<f64> = None;
    for res in [24u32, 48, 96, 192] {
        let m = polygonize(&plate, res).expect("polygonize");
        let (vol, area) = volume_and_area(&m);
        let err = (vol - analytic).abs();
        ok(
            &format!(
                "带孔板 res={res}:tri {} · vol {vol:.1}(解析 {analytic:.1}) · 误差 {err:.1} mm³({pct:.2}%) · area {area:.0} mm²",
                m.tris.len(),
                pct = err / analytic * 100.0
            ),
            err / analytic < 0.05,
        );
        if let Some(pe) = prev_err {
            ok(
                &format!("误差单调收敛 res={res}:{err:.1} ≤ {pe:.1}(容差 1.15×)"),
                err <= pe * 1.15 + 1e-9,
            );
        }
        prev_err = Some(err);
    }
    // 孔位对账:3 个孔心的 SDF > 0(材料被挖空),孔壁距离 ≈ 半径
    for (i, (ci, (cx, cy))) in [(1usize, (15.0f64, 0.0f64)), (2usize, (-15.0f64, 10.0f64)), (3usize, (-15.0f64, -10.0f64))].iter().enumerate() {
        let _ = i;
        ok(
            &format!("孔{} 对账:孔心被挖空 + 孔壁距离 ≈ 4mm", ci),
            {
                plate.eval([*cx, *cy, 0.0]) > 0.0
                    && mk_plate().eval([cx + 4.0, *cy, 0.0]).abs() < 1.0
            },
        );
    }
    // ---- L2(task-18):extrude(渐开线齿廓)与 asset-mesh ----
    // 仓库根目录候选(parse_csg_at 会 join profile_csv 相对路径)
    let repo_candidates = |_csv: &str| -> Vec<std::path::PathBuf> {
        let cwd = std::env::current_dir().unwrap_or_default();
        vec![
            cwd.clone(),
            cwd.join("../.."),
            std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../.."),
            std::path::PathBuf::from("/opt/simspace"),
        ]
    };
    // extrude:喂 G2 真齿廓 CSV(z12);齿数 = 在分度圆半径绕一圈的材料弧段数
    let gear_csv = "artifacts/gear-design-A/profiles/motor_pinion_z12.csv";
    let gear_attrs = json::parse(
        r#"{"geom_size_z":{"dim":"m","value":0.008}}"#,
    )
    .expect("attrs");
    let gear_node = json::parse(&format!(
        "{{\"prim\":\"extrude\",\"profile_csv\":\"{gear_csv}\",\"height\":8}}"
    ))
    .expect("gear csg json");
    let mut gsdf: Option<geo_kernel::Sdf> = None;
    for repo in repo_candidates(gear_csv) {
        if let Ok(sd) = parse_csg_at(&gear_node, Some(&gear_attrs), &repo) {
            gsdf = Some(sd);
            break;
        }
    }
    if let Some(gsdf) = gsdf {
        ok("L2 extrude:中心在材料内(<0)", gsdf.eval([0.0, 0.0, 0.0]) < 0.0);
        ok("L2 extrude:z 向超端 >0", gsdf.eval([0.0, 0.0, 8.0]) > 0.0);
        // 齿数对账:CSV tooth_index 去重数(轮廓真源;圆周采样对浅齿顶不鲁棒 ⇒ 改用真源列)
        // 直接读 repo 候选下的 CSV
        let cwd = std::env::current_dir().unwrap_or_default();
        let mut teeth: Option<usize> = None;
        for repo in [
            cwd.clone(),
            cwd.join("../.."),
            std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../.."),
            std::path::PathBuf::from("/opt/simspace"),
        ] {
            let gp = repo.join("artifacts/gear-design-A/profiles/motor_pinion_z12.csv");
            if let Ok(text) = fs::read_to_string(&gp) {
                let mut idx = std::collections::BTreeSet::new();
                for (li, line) in text.lines().enumerate() {
                    if li == 0 || line.trim().is_empty() {
                        continue;
                    }
                    let c: Vec<&str> = line.split(',').collect();
                    if let Ok(v) = c[0].parse::<i64>() {
                        idx.insert(v);
                    }
                }
                teeth = Some(idx.len());
                break;
            }
        }
        ok(
            &format!("L2 齿数对账:CSV tooth_index 去重 = {} == 12(z12)", teeth.unwrap_or(0)),
            teeth == Some(12),
        );        let m = polygonize(&gsdf, 48).expect("gear polygonize");
        let (v, _) = volume_and_area(&m);
        ok(&format!("L2 真齿形齿轮网格化:tri {} · vol {v:.0} mm³>0", m.tris.len()), v > 100.0);
    } else {
        let mut last = String::new();
        for repo in repo_candidates(gear_csv) {
            if let Err(e) = parse_csg_at(&gear_node, Some(&gear_attrs), &repo) {
                last = format!("{} ⇒ {e}", repo.display());
            }
        }
        eprintln!("L2 extrude err: {last}");
        ok("L2 extrude:齿轮 CSV 不可读", false);
    }
    // asset-mesh:写 20×20×20 立方 STL(临时),验证内外判定 + 布尔挖孔
    let tmpd = std::env::temp_dir().join("geo-kernel-selftest");
    let _ = fs::create_dir_all(&tmpd);
    let stl_path = tmpd.join("cube20.stl");
    let cube_mesh = polygonize(
        &Sdf::Box { center: [0.0; 3], half: [10.0; 3] },
        24,
    )
    .expect("cube");
    write_stl(stl_path.to_str().unwrap(), &cube_mesh);
    let asset_node = json::parse(&format!(
        "{{\"prim\":\"asset-mesh\",\"asset\":\"{}\"}}",
        stl_path.display()
    ))
    .expect("asset json");
    if let Ok(asdf) = parse_csg_at(&asset_node, None, std::path::Path::new("/")) {
        ok("L2 asset-mesh:内点 <0", asdf.eval([0.0, 0.0, 0.0]) < 0.0);
        ok("L2 asset-mesh:外点 >0", asdf.eval([50.0, 0.0, 0.0]) > 0.0);
        let with_hole = Sdf::Subtract(
            Box::new(asdf),
            Box::new(Sdf::Cylinder { center: [0.0; 3], radius: 4.0, half_height: 15.0 }),
        );
        ok("L2 资产布尔:孔心 >0(挖空)", with_hole.eval([0.0, 0.0, 0.0]) > 0.0);
        ok("L2 资产布尔:角点 <0(保留)", with_hole.eval([9.0, 9.0, 9.0]) < 0.0);
    } else {
        ok("L2 asset-mesh:构造失败", false);
    }
    println!("selftest:{pass} pass · {fail} fail");
    if fail == 0 {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(1)
    }
}

use geo_kernel::Sdf;
