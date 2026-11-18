//! 性能定位(**一次性**工具,不放进套件)—— 找出 `advance`(整步)的热点。
//!
//! 用法:`cargo run --release --bin perf_probe -- <request.json>`
//!
//! ★ 对照两个口径:
//! * `advance` —— **整步**(子步 × 行为 + 快照 + 接触 + 事件 + 台账)—— **套件量的是这个**;
//! * `hot_loop` —— 只量子步 × 行为(固定开销剔掉)。
//!
//! ⇒ 两者的差 = **每步的固定开销**(与规模无关的那部分)。

use std::time::Instant;

use simspace_kernel::json::{self, Json};
use simspace_kernel::{fixtures, loader, runtime::Run};

fn main() {
    let path = std::env::args().nth(1).expect("用法:perf_probe <request.json>");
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

    let members = space.members.len() as f64;
    let repeats = 50usize;

    // ---- 冷:第一次整步(套件量到的就是这一段) ----
    let mut cold_run = Run::new(&space, &registry, Json::obj(), Json::obj());
    let cold_started = Instant::now();
    cold_run.advance(None).expect("advance 失败");
    let cold = cold_started.elapsed();
    println!("成员数             : {}", space.members.len());
    println!("重复次数           : {}", repeats);
    println!(
        "冷(第 1 次整步)    : {:?}  ⇒ {:.1} ns/成员/步",
        cold,
        cold.as_nanos() as f64 / members
    );

    // ---- 热:整步 ----
    let mut advance_ns: u128 = 0;
    for _ in 0..repeats {
        let mut run = Run::new(&space, &registry, Json::obj(), Json::obj());
        let started = Instant::now();
        run.advance(None).expect("advance 失败");
        advance_ns += started.elapsed().as_nanos();
    }
    let advance_hot = advance_ns as f64 / (members * repeats as f64);

    // ---- 热:只量子步 × 行为 ----
    let mut hot_ns: u128 = 0;
    let mut calls: i64 = 0;
    for _ in 0..repeats {
        let mut run = Run::new(&space, &registry, Json::obj(), Json::obj());
        let started = Instant::now();
        let result = run.hot_loop(None).expect("hot_loop 失败");
        hot_ns += started.elapsed().as_nanos();
        calls += result
            .get("executed_calls")
            .and_then(|v| v.as_i64())
            .unwrap_or(0);
    }
    let hot = hot_ns as f64 / (members * repeats as f64);

    println!("热(整步 advance)   : {:.1} ns/成员/步", advance_hot);
    println!("热(只量子步×行为)  : {:.1} ns/成员/步", hot);
    println!(
        "⇒ **每步固定开销**  : {:.1} ns/成员/步(占整步的 {:.0}%)",
        advance_hot - hot,
        (advance_hot - hot) / advance_hot * 100.0
    );
    println!("每次整步的扩展调用 : {}", calls / repeats as i64);
    println!(
        "ns/扩展调用         : {:.1}",
        hot_ns as f64 / (calls.max(1) as f64)
    );
    let budget = 200.0;
    println!(
        "预算(ADR-0040)     : {} ns/成员/步 ⇒ 整段差 {:.1}× · 只算子步×行为差 {:.1}×",
        budget,
        advance_hot / budget,
        hot / budget
    );
}
