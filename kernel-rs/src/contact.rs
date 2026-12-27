//! 接触求值(A-6):两段式 —— 候选筛选(系统) → 精确求值(外部接触定义)。
//!
//! ★ **候选筛选 = 先按"已声明"收窄,再做几何判定**(`candidate_pairs_detailed`):
//! * **已声明的成员对**(装载期定死的关系)⇒ 候选**只能**是这些;
//! * 逐对做**几何判定**:两个都有包围信息 ⇒ 球相交才算;**任何一个没有 ⇒ 永远进候选**
//!   (语义,不是 bug —— 没有包围信息就不能假定它不接触任何人);
//! * 复杂度 **O(N log N + D)**(N = 成员数 · D = 已声明对数)—— **没有 O(N²)**。
//!
//! ★ **输出逐字不变**:候选集的**内容**与**顺序**(按成员 id 字典序)、
//! 以及 `skipped` 计数(几何候选总数 − 保留数)都与"先生成全部几何候选再过滤"的旧实现一致。
//!
//! 不变量:
//! * 接触求值**不写状态**(纯只读、幂等);
//! * **场不参与接触**(SP-34)—— 场只是普通成员;
//! * 返回**集合**(1:1 与 1:N 同一机制);
//! * 接触历史由**外部**维护成成员变量 —— 系统不记关系史。

use crate::definitions::{Mode, OwnerKey, QuantityKey, Space};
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
/// 候选集:**已声明的成员对** + 被跳过的对数(几何上像候选、但定义里没声明)。
///
/// ⚠ 只保留**已声明**的对:关系是**装载期**定死的(没声明 ⇒ 没有身份、没有成员对级量)
/// ⇒ 未声明的对**不进候选**(以前会静默别名到 pair 0 ⇒ 那是在撒谎)。
#[derive(Clone, Debug, Default)]
pub struct CandidateSet {
    pub pairs: Vec<(u32, u32)>,
    /// 几何上像候选、但定义里**没声明**的对(被明着跳过 ⇒ 计数可见)。
    pub skipped: usize,
}

/// 候选筛选的**统计**(给探针用;**不影响语义** —— 同一份代码路径,只多记几个数)。
///
/// ★ 这几个数是 W1a 的**度量口径**:
/// * `raw_pairs` = **去重前**生成的候选对数 ⇒ 直接量出 O(N²);
/// * `declared_pairs` = 真正进入接触求值的对数 ⇒ 量出**每步求值规模**;
/// * `bvh_nodes` = BVH 节点数 ⇒ 量出**空间索引的规模**。
#[derive(Clone, Debug, Default)]
pub struct CandidateStats {
    /// 成员总数
    pub members: usize,
    /// 有包围信息的成员数
    pub bounded: usize,
    /// 没有包围信息的成员数
    pub unbounded: usize,
    /// **去重后**几何上像候选的对数(= `declared_pairs + skipped_pairs`)
    pub geometric_pairs: usize,
    /// 旧实现里"去重**前**生成的对数"(含重复)——
    /// ★ **现在的实现里它等于 `geometric_pairs`**(新实现**不再生成**那 O(N²) 个原始对);
    /// 保留这个字段是为了让**修前/修后对照**有同一个数可读。
    pub raw_pairs: usize,
    /// 实际**判定**过几何候选的对数(旧实现 ≈ O(N²);新实现 = 已声明对数)
    pub examined_pairs: usize,
    /// BVH 节点数(0 = 没建 BVH)
    pub bvh_nodes: usize,
    /// 保留(已声明)的候选对数 = **每步接触求值的目标数**
    pub declared_pairs: usize,
    /// 被跳过(几何上像候选、但没声明)的对数
    pub skipped_pairs: usize,
    /// 候选生成的墙钟耗时(纳秒)
    pub build_ns: u128,
}

/// 候选筛选(系统侧):用成员**自报**的包围信息。
///
/// * 两个都有包围信息 ⇒ 球体相交才算候选;
/// * 任何一个没有 ⇒ **永远进候选**(正确但慢);
/// * **只保留已声明的成员对** —— 未声明的对被跳过(计数在 `skipped` 里)。
pub fn candidate_pairs(space: &Space) -> CandidateSet {
    candidate_pairs_detailed(space).0
}

/// 同 [`candidate_pairs`] —— 但**额外报出统计**(探针用;语义逐字相同)。
///
/// ★ **顺序换过了**(W1c,实现层):旧实现是"**先生成全部几何候选 → 排序去重 → 再过滤成已声明**",
/// 而"没有包围信息 ⇒ 永远进候选"让"生成"这一步变成 **O(N²)**,绝大部分功白做。
/// 新实现是"**先取已声明的对 → 再逐对做几何判定**" ⇒ **O(N log N + D)**(D = 已声明对数)。
///
/// ★ **输出逐字不变**:
/// * 候选集的**内容** = 已声明 ∩ 几何候选 —— 判定用**同一套球相交判据**(逐位相同);
/// * 候选集的**顺序** = 按 (成员 id, 成员 id) 字典序 —— 同一把尺子;
/// * `skipped` = 几何候选**总数** − 保留数 —— 总数用**闭式 + BVH 计数**算,与旧实现逐位相同。
pub fn candidate_pairs_detailed(space: &Space) -> (CandidateSet, CandidateStats) {
    let build_started = std::time::Instant::now();
    let total = space.members.len();
    let mut stats = CandidateStats {
        members: total,
        ..CandidateStats::default()
    };

    // ---- 1) 有/无包围信息 --------------------------------------------------
    let mut bounded: Vec<u32> = Vec::with_capacity(total);
    let mut unbounded_count = 0usize;
    for index in 0..total {
        if space.members[index].bounds.is_some() {
            bounded.push(index as u32);
        } else {
            unbounded_count += 1;
        }
    }
    stats.bounded = bounded.len();
    stats.unbounded = unbounded_count;

    // ---- 2) 几何候选的**总数**(`skipped` 要用) ------------------------------
    // (a) 至少一方**没有包围信息**的对:闭式 —— C(N,2) − C(N−U,2)
    let all = total as u64;
    let bounded_count = bounded.len() as u64;
    let unbounded_pairs = (all * all.saturating_sub(1) / 2)
        .saturating_sub(bounded_count * bounded_count.saturating_sub(1) / 2);
    // (b) 两方**都有包围信息**且球相交的对:BVH 计数(每个对数两次 ⇒ 折半)
    let tree = if bounded.is_empty() {
        None
    } else {
        Some(Bvh::build(space, &bounded))
    };
    let mut bounded_pairs = 0u64;
    let mut kept: Vec<(u32, u32)> = Vec::with_capacity(space.pair_lookup.len());
    if let Some(tree) = tree.as_ref() {
        stats.bvh_nodes = tree.nodes.len();
        let mut hits: Vec<u32> = Vec::new();
        for index in bounded.iter() {
            hits.clear();
            tree.query_intersections(space, *index, &mut hits);
            for hit in hits.iter() {
                if *hit == *index {
                    continue;
                }
                bounded_pairs += 1;
                // 判定"已声明 ∧ 几何":BVH 是判据的权威(与旧实现逐字一致)
                let key = pair_of(space, *index, *hit);
                // 每个对只收一次(按 id 字典序的那一半)
                if space.member_name(*index) < space.member_name(*hit)
                    && space.pair_lookup.contains_key(&key)
                {
                    kept.push(key);
                }
            }
        }
        bounded_pairs /= 2;
    }
    let geometric = unbounded_pairs + bounded_pairs;
    stats.geometric_pairs = geometric as usize;
    stats.raw_pairs = geometric as usize;

    // ---- 3) 至少一方**没有包围信息**的已声明对 ⇒ **永远进候选** ------------
    // (语义:没有包围信息就不能假定它不接触任何人)
    for pair in space.pair_lookup.keys() {
        let (a, b) = *pair;
        if space.members[a as usize].bounds.is_none()
            || space.members[b as usize].bounds.is_none()
        {
            kept.push(*pair);
        }
    }
    stats.examined_pairs = space.pair_lookup.len();

    // ---- 4) 稳定序:按**成员 id 字典序**(与旧实现逐字一致) ------------------
    kept.sort_by(|x, y| {
        let left = (space.member_name(x.0), space.member_name(x.1));
        let right = (space.member_name(y.0), space.member_name(y.1));
        left.cmp(&right)
    });

    let skipped = geometric - kept.len() as u64;
    stats.declared_pairs = kept.len();
    stats.skipped_pairs = skipped as usize;
    stats.build_ns = build_started.elapsed().as_nanos();
    (
        CandidateSet {
            pairs: kept,
            skipped: skipped as usize,
        },
        stats,
    )
}

/// 空的候选集(缓存里没有时的兜底;**不分配**)。
static EMPTY_CANDIDATES: CandidateSet = CandidateSet {
    pairs: Vec::new(),
    skipped: 0,
};

/// 候选筛选(**带缓存**):候选只取决于空间 ⇒ 算一次就够。
pub fn candidate_pairs_cached<'a>(
    space: &Space,
    cache: &'a mut Option<CandidateSet>,
) -> &'a CandidateSet {
    if cache.is_none() {
        *cache = Some(candidate_pairs(space));
    }
    match cache.as_ref() {
        Some(candidates) => candidates,
        None => &EMPTY_CANDIDATES,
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
/// 一条"**接触结果的落点**"：扩展写进写槽的数 ⇒ 由调用方落成**状态量**
///   ⇒ 判据就**读得到**（这正是"接触结果进判据链"的那一跳）。
#[derive(Clone, Debug)]
pub struct ContactWrite {
    pub qkey: QuantityKey,
    pub qid: usize,
    pub owners: Vec<OwnerKey>,
    pub values: Vec<f64>,
}

/// **求接触（只读）** —— 扩展的写槽值**不落状态**（调用方拿不到就丢弃）。
pub fn evaluate_contacts_cached(
    space: &Space,
    registry: &Registry,
    state: &StateStore,
    cache: &mut Option<CandidateSet>,
) -> Result<Json> {
    let (result, _writes) = evaluate_contacts_core(space, registry, state, cache)?;
    Ok(result)
}

/// **求接触并落成状态量** —— 扩展写进写槽的数 ⇒ 写进空间声明的对级量
///   ⇒ **判据可以读接触结果**（如 `contact_p_max`）。
pub fn evaluate_contacts_and_commit(
    space: &Space,
    registry: &Registry,
    state: &mut StateStore,
    cache: &mut Option<CandidateSet>,
) -> Result<Json> {
    let (result, writes) = evaluate_contacts_core(space, registry, state, cache)?;
    // ④ 接触量落账(写 contact_* 四量;计时只读,写路径契约一字不动)
    let (result, writes) = crate::phase_time!(crate::profiling::PH_LEDGER, {
        (result, writes)
    });
    for write in writes.iter() {
        let mut wrote = 0usize;
        for (index, owner) in write.owners.iter().enumerate() {
            let value = match write.values.get(index) {
                Some(value) => *value,
                None => continue,
            };
            match state.write_num_by_qid(space, write.qid, &write.qkey, owner, value) {
                Ok(()) => wrote += 1,
                Err(error) => {
                    // ★ 这个对**不拥有**该量 ⇒ 跳过（接触结果落在"声明了这个量的那个对"上）
                    if error.code == "QUANTITY_NOT_OWNED" {
                        continue;
                    }
                    return Err(error);
                }
            }
        }
        if wrote == 0 {
            // ★ 声明了却**没有任何候选对**拥有它 ⇒ 挂载点写错了 ⇒ 结构化错误（不许静默）
            return Err(definition_error(
                "QUANTITY_NOT_OWNED",
                "contact/writes",
                format!(
                    "接触结果量 {} 没有任何候选对拥有 ⇒ settings.contact.writes 写错了",
                    space.names.get(write.qkey.name)
                ),
            ));
        }
    }
    Ok(result)
}

/// 接触求值内核（只读）：返回求值结果 + **待落状态的写值**。
fn evaluate_contacts_core(
    space: &Space,
    registry: &Registry,
    state: &StateStore,
    cache: &mut Option<CandidateSet>,
) -> Result<(Json, Vec<ContactWrite>)> {
    let contact_spec = match &space.settings.contact {
        Some(spec) => spec,
        None => {
            return Ok((
                jobj! {
                    "pairs" => Json::Arr(Vec::new()),
                    "witnesses" => Json::Arr(Vec::new()),
                    "unresolved" => Json::Arr(Vec::new()),
                    "candidates" => Json::from_i64(0),
                    "candidates_skipped" => Json::from_i64(0),
                },
                Vec::new(),
            ))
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

    let candidates = crate::phase_time!(crate::profiling::PH_CANDIDATES, {
        candidate_pairs_cached(space, cache)
    });
    if candidates.pairs.is_empty() {
        return Ok((
            jobj! {
                "pairs" => Json::Arr(Vec::new()),
                "witnesses" => Json::Arr(Vec::new()),
                "unresolved" => Json::Arr(Vec::new()),
                "candidates" => Json::from_i64(0),
                "candidates_skipped" => Json::from_i64(candidates.skipped as i64),
            },
            Vec::new(),
        ));
    }

    // ★ 相位计时:槽准备(读槽收集 + CString + CallInput 构建)—— feature 关闭时宏退化为只执行 body
    //   ★ 块必须把后面还要用的 `write_qids` / `owners` **一起带出来**(否则它们被关在块里 ⇒ 编译不过)
    let (input, write_qids, owners) = crate::phase_time!(crate::profiling::PH_CONTACT_PREPARE, {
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
    for (a, b) in candidates.pairs.iter() {
        // **不许静默别名**:候选对必须**已声明**(关系是装载期定死的)。
        let owner = match space.pair_lookup.get(&(*a, *b)) {
            Some(index) => OwnerKey::pair(*index),
            None => {
                return Err(definition_error(
                    "UNDECLARED_PAIR_CANDIDATE",
                    "contact/candidates",
                    format!(
                        "候选对没有声明:{}+{}",
                        space.member_name(*a),
                        space.member_name(*b)
                    ),
                )
                .with_suggestion(
                    "关系是装载期定死的:把这个成员对声明成成员对级量,或让它不进候选",
                ))
            }
        };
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

    // ---- 写槽：接触结果要能**成为状态量** ⇒ 扩展按普通行为的方式写槽 ----
    let mut write_qids: Vec<usize> = Vec::with_capacity(contact_spec.writes.len());
    for qkey in contact_spec.writes.iter() {
        write_qids.push(space.quantity_index.get(qkey).copied().unwrap_or(u32::MAX) as usize);
    }
    let write_slots: Vec<ext::SlotData> = write_qids
        .iter()
        .map(|_| ext::SlotData::Num(vec![0.0; owners.len()]))
        .collect();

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
        writes: contact_spec
            .writes
            .iter()
            .map(|qkey| {
                (
                    space.names.get(qkey.name).to_string(),
                    qkey.mode.as_str().to_string(),
                )
            })
            .collect(),
        read_slots: read_values
            .into_iter()
            .map(ext::SlotData::Num)
            .collect(),
        write_slots,
        params: None,
    };
    (input, write_qids, owners)
    });

    let mut call = ext::PreparedCall::from_input(input);
    // ★ 相位计时:挂载扩展 invoke(含模型读槽/写槽)
    let result = crate::phase_time!(crate::profiling::PH_CONTACT_INVOKE, {
        ext::invoke(&registration, &mut call)
    });
    if result.status != ext::SIMSPACE_OK {
        return Err(crate::loader::extension_status_error(
            result.status,
            "contact",
            result.message.as_deref(),
            result.error.as_ref(),
        ));
    }
    let raw = result.result.unwrap_or(Json::obj());
    // ★ 相位计时:结果 JSON 构建 + 写值收集
    //   ★ `result` 已被 `raw` 消费 ⇒ 块里不再带它;块返回 (最终 JSON, 写值)
    let (json, writes) = crate::phase_time!(crate::profiling::PH_CONTACT_RESULT, {
    // [t61] 收集扩展写进写槽的值（⇒ 由调用方落成状态量） ----
    let mut writes: Vec<ContactWrite> = Vec::new();
    for (index, qkey) in contact_spec.writes.iter().enumerate() {
        let qid = write_qids[index];
        if qid == usize::MAX {
            continue;
        }
        let values = call.write_values(index).to_vec();
        writes.push(ContactWrite {
            qkey: qkey.clone(),
            qid,
            owners: owners.clone(),
            values,
        });
    }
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
                Json::from_str(space.member_name(candidates.pairs[index].0)),
                Json::from_str(space.member_name(candidates.pairs[index].1)),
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

    (
        jobj! {
            "pairs" => Json::Arr(pairs.clone()),
            "witnesses" => Json::Arr(pairs),
            "unresolved" => Json::Arr(unresolved),
            "candidates" => Json::from_i64(candidates.pairs.len() as i64),
            "candidates_skipped" => Json::from_i64(candidates.skipped as i64),
        },
        writes,
    )
    });
    Ok((json, writes))
}
