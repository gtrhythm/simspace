//! **接触候选量化探针**(W1a)—— 报**候选数 · BVH 节点数 · 每步求值次数 · 候选命中率**。
//!
//! 用法:`cargo run --release --bin contact_probe -- <request.json> [--repeat N] [--json]`
//!
//! ★ **只读**:不改空间、不改状态、不写文件 —— 纯测量。
//!
//! 输出分四段:
//! ① **规模**:成员数 / 有无包围 / 原始候选对数 / 去重后 / 已声明 / 跳过 / BVH 节点;
//! ② **代价**:候选生成(ns)· 单次接触求值(ns)· 整步 advance(ns)· 只量子步(ns);
//! ③ **每步接触求值次数**:一次步 = 一次批处理调用,目标数 = 已声明候选数;
//! ④ **候选命中率**:报出的接触点数 ÷ 已声明候选数(候选里真接触的占比)。

use std::time::Instant;

use simspace_kernel::contact;
use simspace_kernel::json::{self, Json};
use simspace_kernel::{fixtures, loader, runtime::Run};
use simspace_kernel::jobj;

fn median(mut values: Vec<u128>) -> u128 {
    if values.is_empty() {
        return 0;
    }
    values.sort_unstable();
    values[values.len() / 2]
}

fn main() {
    let mut path = String::new();
    let mut repeat: usize = 50;
    let mut as_json = false;
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--repeat" => {
                repeat = args
                    .next()
                    .expect("--repeat 后面要一个数")
                    .parse()
                    .expect("--repeat 后面要一个数");
            }
            "--json" => as_json = true,
            other => {
                if path.is_empty() {
                    path = other.to_string();
                }
            }
        }
    }
    assert!(
        !path.is_empty(),
        "用法:contact_probe <request.json> [--repeat N] [--json]"
    );

    let text = std::fs::read_to_string(&path).expect("读不到请求文件");
    let request = json::parse(&text).expect("请求文件不是合法 JSON");
    let definition = request.get("definition").expect("请求里没有 definition");
    let space_id = request
        .get("space_id")
        .and_then(|v| v.as_str())
        .unwrap_or("space")
        .to_string();
    let registry = fixtures::make_registry();
    let space = loader::load_space(definition, &registry, &space_id).expect("装载失败");

    // ---- ① 规模 ------------------------------------------------------------
    let (candidates, stats) = contact::candidate_pairs_detailed(&space);

    // ---- ② 代价 ------------------------------------------------------------
    let mut build_samples: Vec<u128> = Vec::with_capacity(repeat);
    for _ in 0..repeat {
        let started = Instant::now();
        let _ = contact::candidate_pairs_detailed(&space);
        build_samples.push(started.elapsed().as_nanos());
    }
    let build_ns = median(build_samples);

    let mut run = Run::new(&space, &registry, Json::obj(), Json::obj());
    let mut cache: Option<contact::CandidateSet> = Some(candidates.clone());
    let mut eval_samples: Vec<u128> = Vec::with_capacity(repeat);
    let mut reported: usize = 0;
    for _ in 0..repeat {
        let started = Instant::now();
        let result = contact::evaluate_contacts_cached(&space, &registry, &run.state, &mut cache)
            .expect("接触求值失败");
        eval_samples.push(started.elapsed().as_nanos());
        reported = result
            .get("pairs")
            .and_then(|v| v.as_arr())
            .map(|items| items.len())
            .unwrap_or(0);
    }
    let eval_ns = median(eval_samples);

    let mut advance_samples: Vec<u128> = Vec::with_capacity(repeat);
    for _ in 0..repeat {
        let mut run = Run::new(&space, &registry, Json::obj(), Json::obj());
        let started = Instant::now();
        run.advance(None).expect("advance 失败");
        advance_samples.push(started.elapsed().as_nanos());
    }
    let advance_ns = median(advance_samples);

    let mut hot_samples: Vec<u128> = Vec::with_capacity(repeat);
    for _ in 0..repeat {
        let mut run = Run::new(&space, &registry, Json::obj(), Json::obj());
        let started = Instant::now();
        run.hot_loop(None).expect("hot_loop 失败");
        hot_samples.push(started.elapsed().as_nanos());
    }
    let hot_ns = median(hot_samples);

    let members = stats.members.max(1) as f64;
    let fixed_ns = advance_ns.saturating_sub(hot_ns);

    // ---- ③ 每步接触求值次数 ----------------------------------------------
    // 每步一次批处理调用(步末 `record_contacts`)⇒ 调用次数 = 1,目标数 = 已声明候选数。

    // ---- ④ 候选命中率 ------------------------------------------------------
    let hit_rate = reported as f64 / stats.declared_pairs.max(1) as f64;

    if as_json {
        let out = jobj! {
            "members" => Json::from_i64(stats.members as i64),
            "bounded" => Json::from_i64(stats.bounded as i64),
            "unbounded" => Json::from_i64(stats.unbounded as i64),
            "raw_pairs" => Json::from_i64(stats.raw_pairs as i64),
            "geometric_pairs" => Json::from_i64(stats.geometric_pairs as i64),
            "examined_pairs" => Json::from_i64(stats.examined_pairs as i64),
            "declared_pairs" => Json::from_i64(stats.declared_pairs as i64),
            "skipped_pairs" => Json::from_i64(stats.skipped_pairs as i64),
            "bvh_nodes" => Json::from_i64(stats.bvh_nodes as i64),
            "build_ns" => Json::from_i64(build_ns as i64),
            "eval_ns" => Json::from_i64(eval_ns as i64),
            "advance_ns" => Json::from_i64(advance_ns as i64),
            "hot_ns" => Json::from_i64(hot_ns as i64),
            "fixed_ns" => Json::from_i64(fixed_ns as i64),
            "advance_ns_per_member_step" => Json::from_f64(advance_ns as f64 / members),
            "fixed_ns_per_member_step" => Json::from_f64(fixed_ns as f64 / members),
            "contact_calls_per_step" => Json::from_i64(1),
            "contact_targets_per_step" => Json::from_i64(stats.declared_pairs as i64),
            "reported_contacts" => Json::from_i64(reported as i64),
            "hit_rate" => Json::from_f64(hit_rate),
        };
        println!("{}", json::to_string(&out));
        return;
    }

    println!("=== ① 规模 ===");
    println!("成员数                : {}", stats.members);
    println!("  有包围信息          : {}", stats.bounded);
    println!("  无包围信息          : {}", stats.unbounded);
    println!("原始候选对数(去重前) : {}", stats.raw_pairs);
    println!(
        "去重后(几何上像候选) : {}",
        stats.declared_pairs + stats.skipped_pairs
    );
    println!("已声明(进接触求值)   : {}", stats.declared_pairs);
    println!("跳过(没声明)         : {}", stats.skipped_pairs);
    println!("BVH 节点数           : {}", stats.bvh_nodes);
    println!(
        "原始/成员            : {:.1}   (无 bounds ⇒ ~N ⇒ 二次增长)",
        stats.raw_pairs as f64 / members
    );

    println!();
    println!("=== ② 代价 ===");
    println!("候选生成(每次 Run 一次) : {} ns", build_ns);
    println!("单次接触求值(缓存热)    : {} ns", eval_ns);
    println!("整步 advance(中位数)     : {} ns", advance_ns);
    println!("只量子步×行为(中位数)    : {} ns", hot_ns);
    println!(
        "⇒ 每步固定开销           : {} ns  (整步 {:.0}%)",
        fixed_ns,
        (fixed_ns as f64 / advance_ns.max(1) as f64) * 100.0
    );
    println!(
        "  候选生成占固定开销     : {:.0}%",
        (build_ns as f64 / fixed_ns.max(1) as f64) * 100.0
    );
    println!(
        "  接触求值占固定开销     : {:.0}%",
        (eval_ns as f64 / fixed_ns.max(1) as f64) * 100.0
    );
    println!("整步 ns/成员/步          : {:.1}", advance_ns as f64 / members);
    println!("固定开销 ns/成员/步      : {:.1}", fixed_ns as f64 / members);

    println!();
    println!("=== ③ 每步接触求值次数 ===");
    println!("每步批处理调用次数      : 1   (步末一次 `record_contacts`)");
    println!("每次调用的目标数        : {}", stats.declared_pairs);
    println!(
        "⇒ 每步的**候选求值**总数 : {} (目标数 × 调用次数)",
        stats.declared_pairs
    );

    println!();
    println!("=== ④ 候选命中率 ===");
    println!("已声明候选数            : {}", stats.declared_pairs);
    println!("报出的接触点数          : {}", reported);
    println!("命中率                  : {:.1}%", hit_rate * 100.0);
}
