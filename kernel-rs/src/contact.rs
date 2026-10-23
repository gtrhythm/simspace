//! 接触求值(A-6):两段式 —— 候选筛选(系统) → 精确求值(外部接触定义)。
//!
//! 与 Python 参考实现([`../../kernel/contact.py`](../../kernel/contact.py))**语义一致**;
//! **候选筛选的实现不同**:Python 是 O(N²) 穷举,Rust 用 **BVH**(包围球层次树)⇒ O(N log N)。
//! 候选的**内容与顺序**完全一致(按 (成员 id, 成员 id) 字典序)。
//!
//! 不变量:
//! * 接触求值**不写状态**(纯只读、幂等);
//! * **场不参与接触**(SP-34)—— 场只是普通成员;
//! * 返回**集合**(1:1 与 1:N 同一机制);
//! * 接触历史由**外部**维护成成员变量 —— 系统不记关系史。

use crate::definitions::{Mode, OwnerKey, Space};
use crate::errors::{definition_error, Result};
use crate::ext::{self, Registry};
use crate::json::Json;
use crate::jobj;
use crate::state::StateStore;

/// 候选筛选(系统侧):用成员**自报**的包围信息。
///
/// * 两个都有包围信息 ⇒ 球体相交才算候选;
/// * 任何一个没有 ⇒ **永远进候选**(正确但慢)。
///
/// 候选只取决于**空间**(成员与包围信息)⇒ 结果可以缓存(见 [`candidate_pairs_cached`]��。
pub fn candidate_pairs(space: &Space) -> Vec<(u32, u32)> {
    // 成员按 id 排序(与 Python 的 `sorted(space.members)` 一致)
    let mut members: Vec<u32> = (0..space.members.len() as u32).collect();
    members.sort_unstable_by(|a, b| space.member_name(*a).cmp(space.member_name(*b)));

    let mut bounded: Vec<u32> = Vec::new();
    let mut unbounded: Vec<u32> = Vec::new();
    for index in members.iter() {
        if space.members[*index as usize].bounds.is_some() {
            bounded.push(*index);
        } else {
            unbounded.push(*index);
        }
    }

    let mut pairs: Vec<(u32, u32)> = Vec::new();

    // 1) 没有包围信息的成员:与**所有**其他成员都是候选
    for u in &unbounded {
        for other in &members {
            if other != u {
                pairs.push(pair_of(space, *u, *other));
            }
        }
    }

    // 2) 有包围信息的成员:BVH 查询
    if !bounded.is_empty() {
        let tree = Bvh::build(space, &bounded);
        let mut hits: Vec<u32> = Vec::new();
        for i in &bounded {
            hits.clear();
            tree.query_intersections(space, *i, &mut hits);
            for j in hits.iter() {
                if j != i {
                    pairs.push(pair_of(space, *i, *j));
                }
            }
        }
    }

    // 顺序:按**成员 id 字典序**(与 Python 参考实现一致)—— **不分配**
    pairs.sort_by(|a, b| {
        let left = (
            space.member_name(a.0),
            space.member_name(a.1),
        );
        let right = (
            space.member_name(b.0),
            space.member_name(b.1),
        );
        left.cmp(&right)
    });
    pairs.dedup();
    pairs
}

/// 候选筛选(**带缓存**):候选只取决于空间 ⇒ 算一次就够。
pub fn candidate_pairs_cached<'a>(
    space: &Space,
    cache: &'a mut Option<Vec<(u32, u32)>>,
) -> &'a [(u32, u32)] {
    if cache.is_none() {
        *cache = Some(candidate_pairs(space));
    }
    match cache.as_ref() {
        Some(pairs) => pairs.as_slice(),
        None => &[],
    }
}

/// 成员对的规范形式(按 id 字典序)。
fn pair_of(space: &Space, a: u32, b: u32) -> (u32, u32) {
    if space.member_name(a) <= space.member_name(b) {
        (a, b)
    } else {
        (b, a)
    }
}

/// 包围球的层次树(BVH)—— 候选筛选从 O(N²) 降到 O(N log N)。
struct Bvh {
    nodes: Vec<Node>,
    items: Vec<u32>,
}

#[derive(Clone, Copy)]
struct Node {
    center: [f64; 3],
    radius: f64,
    left: i32,
    right: i32,
    start: usize,
    count: usize,
    leaf: bool,
}

impl Bvh {
    fn build(space: &Space, items: &[u32]) -> Bvh {
        let mut bvh = Bvh {
            nodes: Vec::new(),
            items: items.to_vec(),
        };
        bvh.build_node(space, 0, items.len());
        bvh
    }

    fn build_node(&mut self, space: &Space, start: usize, count: usize) -> i32 {
        let mut lo = [f64::INFINITY; 3];
        let mut hi = [f64::NEG_INFINITY; 3];
        for index in start..start + count {
            if let Some(bounds) = &space.members[self.items[index] as usize].bounds {
                for axis in 0..3 {
                    lo[axis] = lo[axis].min(bounds.center[axis] - bounds.radius);
                    hi[axis] = hi[axis].max(bounds.center[axis] + bounds.radius);
                }
            }
        }
        let mut center = [0.0f64; 3];
        let mut radius = 0.0f64;
        for axis in 0..3 {
            center[axis] = (lo[axis] + hi[axis]) / 2.0;
        }
        for index in start..start + count {
            if let Some(bounds) = &space.members[self.items[index] as usize].bounds {
                let mut distance = 0.0f64;
                for axis in 0..3 {
                    let d = bounds.center[axis] - center[axis];
                    distance += d * d;
                }
                let reach = distance.sqrt() + bounds.radius;
                radius = radius.max(reach);
            }
        }
        let node_index = self.nodes.len() as i32;
        self.nodes.push(Node {
            center,
            radius,
            left: -1,
            right: -1,
            start,
            count,
            leaf: true,
        });
        if count > 4 {
            // 最长的轴上按中位数切
            let mut axis = 0;
            let mut extent = hi[0] - lo[0];
            for candidate in 1..3 {
                let e = hi[candidate] - lo[candidate];
                if e > extent {
                    extent = e;
                    axis = candidate;
                }
            }
            // 中位数切分:**快速选择**(O(n) 而不是 O(n log n))
            let half = count / 2;
            let slice = &mut self.items[start..start + count];
            slice.select_nth_unstable_by(half, |a, b| {
                let ca = space.members[*a as usize]
                    .bounds
                    .as_ref()
                    .map(|b| b.center[axis])
                    .unwrap_or(0.0);
                let cb = space.members[*b as usize]
                    .bounds
                    .as_ref()
                    .map(|b| b.center[axis])
                    .unwrap_or(0.0);
                ca.partial_cmp(&cb).unwrap_or(std::cmp::Ordering::Equal)
            });
            let left = self.build_node(space, start, half);
            let right = self.build_node(space, start + half, count - half);
            self.nodes[node_index as usize].leaf = false;
            self.nodes[node_index as usize].left = left;
            self.nodes[node_index as usize].right = right;
        }
        node_index
    }

    /// 与 `index` 的包围球相交的成员(写进 `out`;**复用缓冲**)。
    fn query_intersections(&self, space: &Space, index: u32, out: &mut Vec<u32>) {
        let bounds = match &space.members[index as usize].bounds {
            Some(bounds) => bounds,
            None => return,
        };
        let mut stack: Vec<i32> = vec![0];
        while let Some(node_index) = stack.pop() {
            if node_index < 0 {
                continue;
            }
            let node = &self.nodes[node_index as usize];
            let mut distance = 0.0f64;
            for axis in 0..3 {
                let d = node.center[axis] - bounds.center[axis];
                distance += d * d;
            }
            if distance.sqrt() > node.radius + bounds.radius {
                continue;
            }
            if node.leaf {
                for item in self.items[node.start..node.start + node.count].iter() {
                    let other = match &space.members[*item as usize].bounds {
                        Some(bounds) => bounds,
                        None => continue,
                    };
                    let d = (
                        bounds.center[0] - other.center[0],
                        bounds.center[1] - other.center[1],
                        bounds.center[2] - other.center[2],
                    );
                    let distance = (d.0 * d.0 + d.1 * d.1 + d.2 * d.2).sqrt();
                    if distance <= bounds.radius + other.radius {
                        out.push(*item);
                    }
                }
            } else {
                stack.push(node.left);
                stack.push(node.right);
            }
        }
    }
}

/// 求接触:返回接触对集合 + 见证点(**不写状态**;候选**带缓存**)。
///
/// 候选只取决于**空间**(成员与包围信息)⇒ `cache` 跨步复用。
pub fn evaluate_contacts_cached(
    space: &Space,
    registry: &Registry,
    state: &StateStore,
    cache: &mut Option<Vec<(u32, u32)>>,
) -> Result<Json> {
    let contact_spec = match &space.settings.contact {
        Some(spec) => spec,
        None => {
            return Ok(jobj! {
                "pairs" => Json::Arr(Vec::new()),
                "witnesses" => Json::Arr(Vec::new()),
                "unresolved" => Json::Arr(Vec::new()),
                "candidates" => Json::from_i64(0),
            })
        }
    };
    if contact_spec.reads.is_empty() {
        return Err(definition_error(
            "CONTACT_READS_EMPTY",
            "settings/contact",
            "接触定义必须声明它读哪些量",
        )
        .with_suggestion("接触定义是外部函数:它读什么必须写出来"));
    }
    let registration = match registry.get(&contact_spec.r#impl.id, &contact_spec.r#impl.version) {
        Some(registration) => registration.clone(),
        None => {
            return Err(definition_error(
                "EXTENSION_NOT_REGISTERED",
                &format!("extension/{}", contact_spec.r#impl.id),
                format!(
                    "扩展 {}@{} 没有注册",
                    contact_spec.r#impl.id, contact_spec.r#impl.version
                ),
            ))
        }
    };

    let candidates = candidate_pairs_cached(space, cache);
    if candidates.is_empty() {
        return Ok(jobj! {
            "pairs" => Json::Arr(Vec::new()),
            "witnesses" => Json::Arr(Vec::new()),
            "unresolved" => Json::Arr(Vec::new()),
            "candidates" => Json::from_i64(0),
        });
    }

    // 收集每个候选对的读槽
    let mut read_values: Vec<Vec<f64>> = vec![Vec::new(); contact_spec.reads.len()];
    let mut target_ids: Vec<std::ffi::CString> = Vec::new();
    let mut member_a: Vec<std::ffi::CString> = Vec::new();
    let mut member_b: Vec<std::ffi::CString> = Vec::new();
    let mut owners: Vec<OwnerKey> = Vec::new();
    // 读槽的量下标(装载期解析过 ⇒ 运行期不再查名字表)
    let mut read_qids: Vec<usize> = Vec::with_capacity(contact_spec.reads.len());
    for qkey in contact_spec.reads.iter() {
        match space.quantity_index.get(qkey) {
            Some(qid) => read_qids.push(*qid as usize),
            None => read_qids.push(usize::MAX),
        }
    }
    for (a, b) in candidates.iter() {
        let owner = OwnerKey::pair(*space.pair_lookup.get(&(*a, *b)).unwrap_or(&0));
        owners.push(owner);
        target_ids.push(crate::runtime::cstring(&space.target_id_of(&owner)));
        member_a.push(crate::runtime::cstring(space.member_name(*a)));
        member_b.push(crate::runtime::cstring(space.member_name(*b)));
        for (index, qid) in read_qids.iter().enumerate() {
            let value = if *qid == usize::MAX {
                0.0
            } else {
                state
                    .read_by_qid(space, *qid, &owner)
                    .and_then(|v| v.numeric())
                    .unwrap_or(0.0)
            };
            read_values[index].push(value);
        }
    }

    let input = ext::CallInput {
        kind: ext::SIMSPACE_CALL_CONTACT,
        time: 0.0,
        step: 0.0,
        macro_step: 0.0,
        target_ids,
        member_a,
        member_b,
        target_kinds: vec![Mode::Pair; owners.len()],
        reads: contact_spec
            .reads
            .iter()
            .map(|qkey| {
                (
                    space.names.get(qkey.name).to_string(),
                    qkey.mode.as_str().to_string(),
                )
            })
            .collect(),
        writes: Vec::new(),
        read_slots: read_values
            .into_iter()
            .map(ext::SlotData::Num)
            .collect(),
        write_slots: Vec::new(),
        params: None,
    };
    let mut call = ext::PreparedCall::from_input(input);
    let result = ext::invoke(&registration, &mut call);
    if result.status != ext::SIMSPACE_OK {
        return Err(crate::loader::extension_status_error(
            result.status,
            "contact",
            result.message.as_deref(),
            result.error.as_ref(),
        ));
    }
    let raw = result.result.unwrap_or(Json::obj());
    let points: &[Json] = match raw.get("contacts") {
        Some(Json::Arr(items)) => items.as_slice(),
        _ => {
            return Err(definition_error(
                "BAD_EXTENSION_RESULT",
                "contact",
                "接触定义的 contacts 必须是列表",
            ))
        }
    };

    let mut pairs: Vec<Json> = Vec::new();
    let mut unresolved: Vec<Json> = Vec::new();
    for point in points.iter() {
        // 批处理 ABI:接触点带**目标下标**(没有接触的目标就不出现在列表里)
        let index = match point.get("target").and_then(|v| v.as_i64()) {
            Some(index) => index as usize,
            None => continue,
        };
        if index >= owners.len() {
            continue;
        }
        let owner = owners[index];
        let is_unresolved = point
            .get("unresolved")
            .and_then(|v| v.as_bool())
            .unwrap_or(false);
        let entry = jobj! {
            "pair" => Json::Arr(vec![
                Json::from_str(space.member_name(candidates[index].0)),
                Json::from_str(space.member_name(candidates[index].1)),
            ]),
            "target_id" => Json::from_str(&space.target_id_of(&owner)),
            "point" => point.get("point").cloned().unwrap_or(Json::obj()),
            "unresolved" => Json::Bool(is_unresolved),
        };
        pairs.push(entry.clone());
        if is_unresolved {
            unresolved.push(entry);
        }
    }

    Ok(jobj! {
        "pairs" => Json::Arr(pairs.clone()),
        "witnesses" => Json::Arr(pairs),
        "unresolved" => Json::Arr(unresolved),
        "candidates" => Json::from_i64(candidates.len() as i64),
    })
}
