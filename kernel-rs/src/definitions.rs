//! 六类东西的数据结构 + 空间。
//!
//! 与 Python 参考实现([`../../kernel/definitions.py`](../../kernel/definitions.py))**一一对应**。
//!
//! **实现期选择(布局)**:名字**内部化**(interned)⇒ 依赖图的节点是 `(u32, Mode)`,
//! 归属键是 `(Mode, u32, u32)`(成员下标)⇒ **归属键 → 索引 O(1)**,
//! 状态按 **(量名, 归属模式) 一片连续数组**(SoA)—— ADR-0040 的要求。

use std::collections::HashMap;
use std::sync::Arc;

use crate::json::Json;
use crate::units::{Dimension, Value};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum Mode {
    Member,
    Pair,
}

impl Mode {
    pub fn as_str(&self) -> &'static str {
        match self {
            Mode::Member => "member",
            Mode::Pair => "pair",
        }
    }

    pub fn parse(text: &str) -> Option<Mode> {
        match text {
            "member" => Some(Mode::Member),
            "pair" => Some(Mode::Pair),
            _ => None,
        }
    }
}

/// 量标识:(名字下标, 归属模式)
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct QuantityKey {
    pub name: u32,
    pub mode: Mode,
}

/// 归属键:一个成员 或 一对成员(**下标** —— 成员下标 / 成员对下标)
///
/// 实现期选择(布局):归属键是**稠密下标** ⇒ 归属键 → 状态槽下标是**数组查表**(O(1)),
/// 不是哈希查找 —— 这是 ADR-0040 的"每成员每步 10 ns 量级"的前提之一。
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct OwnerKey {
    pub mode: Mode,
    pub index: u32,
}

impl OwnerKey {
    pub fn member(index: u32) -> OwnerKey {
        OwnerKey {
            mode: Mode::Member,
            index,
        }
    }

    pub fn pair(index: u32) -> OwnerKey {
        OwnerKey {
            mode: Mode::Pair,
            index,
        }
    }
}

// ---- 名字表 -----------------------------------------------------------------

#[derive(Clone, Debug, Default)]
pub struct NameTable {
    pub names: Vec<String>,
    map: HashMap<String, u32>,
}

impl NameTable {
    pub fn intern(&mut self, text: &str) -> u32 {
        if let Some(id) = self.map.get(text) {
            return *id;
        }
        let id = self.names.len() as u32;
        self.names.push(text.to_string());
        self.map.insert(text.to_string(), id);
        id
    }

    pub fn get(&self, id: u32) -> &str {
        &self.names[id as usize]
    }

    pub fn lookup(&self, text: &str) -> Option<u32> {
        self.map.get(text).copied()
    }

    pub fn len(&self) -> usize {
        self.names.len()
    }

    pub fn is_empty(&self) -> bool {
        self.names.is_empty()
    }
}

// ---- 成员段 -----------------------------------------------------------------

#[derive(Clone, Debug)]
pub struct Pose {
    pub position: [f64; 3],
    pub orientation: Option<[f64; 4]>,
}

#[derive(Clone, Debug)]
pub struct Bounds {
    pub center: [f64; 3],
    pub radius: f64,
}

#[derive(Clone, Debug)]
pub struct Member {
    pub id: String,
    pub pose: Pose,
    pub env_accept: Vec<String>,
    pub bounds: Option<Bounds>,
    pub groups: Vec<String>,
}

// ---- 函数段 -----------------------------------------------------------------

#[derive(Clone, Debug)]
pub struct ImplRef {
    pub id: String,
    pub version: String,
    pub deployment: String,
}

impl ImplRef {
    pub fn key(&self) -> (String, String) {
        (self.id.clone(), self.version.clone())
    }
}

#[derive(Clone, Debug)]
pub struct Scope {
    pub kind: Mode,
    /// 编译后的谓词(装载期编译 ⇒ 运行期不再查名字表)
    pub predicate: crate::predicates::Pred,
}

#[derive(Clone, Debug)]
pub struct StepRequest {
    pub start: f64,
    pub end: f64,
    pub max_step: f64,
    pub reason: String,
}

impl StepRequest {
    pub fn covers(&self, t: f64) -> bool {
        self.start <= t && t < self.end
    }
}

#[derive(Clone, Debug)]
pub struct FunctionDecl {
    pub id: String,
    pub r#impl: ImplRef,
    pub scope: Scope,
    pub reads: Vec<QuantityKey>,
    pub writes: Vec<QuantityKey>,
    /// 读/写集的**量下标**(装载期解析 ⇒ 运行期不再查名字表)
    pub read_qids: Vec<u32>,
    pub write_qids: Vec<u32>,
    pub time_scope: Vec<(f64, f64)>,
    pub res: Option<String>,
    pub step_req: Option<StepRequest>,
    pub failure_policy: String,
    /// 函数的**参数表**(原样交给扩展)—— X2:声明式公式的公式/参数/量纲都在这儿。
    pub params: Json,
}

impl FunctionDecl {
    pub fn active_at(&self, t: f64) -> bool {
        if self.time_scope.is_empty() {
            return true;
        }
        self.time_scope.iter().any(|(start, end)| *start <= t && t < *end)
    }
}

// ---- 判据段 -----------------------------------------------------------------

#[derive(Clone, Debug)]
pub struct Window {
    pub kind: String,
    pub start: Option<f64>,
    pub end: Option<f64>,
}

#[derive(Clone, Debug)]
pub struct CriterionDecl {
    pub id: String,
    pub r#impl: ImplRef,
    pub reads: Vec<QuantityKey>,
    pub window: Window,
    pub agg: String,
    pub params: Json,
    pub threshold: Option<Json>,
}

// ---- 环境假设 / 设置 --------------------------------------------------------

#[derive(Clone, Debug)]
pub struct EnvAssumption {
    pub id: String,
    pub description: String,
    pub members_accept: Vec<String>,
}

#[derive(Clone, Debug)]
pub struct RecordPolicy {
    pub mode: String,
    pub block_size: usize,
    pub sample_every: Option<usize>,
}

#[derive(Clone, Debug)]
pub struct ReadLedger {
    pub max_entries: usize,
}

#[derive(Clone, Debug, Default)]
pub struct Budget {
    pub max_steps: Option<i64>,
    pub max_wall_seconds: Option<f64>,
    pub max_extension_calls: Option<i64>,
    pub max_substeps: Option<i64>,
}

impl Budget {
    pub fn to_json(&self) -> Json {
        let mut items: Vec<(String, Json)> = Vec::new();
        if let Some(v) = self.max_steps {
            items.push(("max_steps".into(), Json::from_i64(v)));
        }
        if let Some(v) = self.max_wall_seconds {
            items.push(("max_wall_seconds".into(), Json::from_f64(v)));
        }
        if let Some(v) = self.max_extension_calls {
            items.push(("max_extension_calls".into(), Json::from_i64(v)));
        }
        if let Some(v) = self.max_substeps {
            items.push(("max_substeps".into(), Json::from_i64(v)));
        }
        Json::Obj(items)
    }

    pub fn is_empty(&self) -> bool {
        self.max_steps.is_none()
            && self.max_wall_seconds.is_none()
            && self.max_extension_calls.is_none()
            && self.max_substeps.is_none()
    }
}

#[derive(Clone, Debug)]
pub struct ContactSpec {
    pub r#impl: ImplRef,
    pub reads: Vec<QuantityKey>,
    /// ★ **接触结果的落点**(对级量)：扩展把结果写进这些量 ⇒ 它们就**成了状态量**
    ///   ⇒ **判据读得到**(这正是"接触结果进判据链"的那一跳)。
    ///   ⇒ 写槽机制与普通行为**完全一样**(`CallInput.writes` + 写槽)⇒ **C ABI 不变**。
    pub writes: Vec<QuantityKey>,
}

#[derive(Clone, Debug)]
pub struct Settings {
    pub frame: Json,
    pub env_assumptions: Vec<EnvAssumption>,
    pub step_requests: Vec<StepRequest>,
    pub budget: Budget,
    pub record_policy: RecordPolicy,
    pub read_ledger: ReadLedger,
    pub seed: Option<i64>,
    pub parallel: Json,
    pub contact: Option<ContactSpec>,
    pub params: Json,
}

// ---- 量 ---------------------------------------------------------------------

#[derive(Clone, Debug)]
pub struct QuantityDecl {
    pub key: QuantityKey,
    pub dim: Option<Dimension>,
    pub dim_text: Option<String>,
    pub writer: Option<String>,
    pub keep: Option<bool>,
    pub source: Option<(String, String)>,
    pub is_attribute: bool,
    /// 槽的种类(数值 / 文本)—— 由初值类型定
    pub text_kind: bool,
    /// 成员变量的初值(归属键全局号 → 值)
    pub initial_values: HashMap<u64, Value>,
    /// 属性的值(归属键全局号 → 值)
    pub attribute_values: HashMap<u64, Value>,
    /// 归属键集合(每个成员 / 每个成员对各一份)
    pub owners: Vec<OwnerKey>,
}

// ---- 空间 -------------------------------------------------------------------

#[derive(Clone)]
pub struct Space {
    pub id: String,
    pub names: NameTable,
    pub members: Vec<Member>,
    pub member_index: HashMap<String, u32>,
    pub quantities: Vec<QuantityDecl>,
    pub quantity_index: HashMap<QuantityKey, u32>,
    pub functions: Vec<FunctionDecl>,
    pub function_index: HashMap<String, u32>,
    pub criteria: Vec<CriterionDecl>,
    pub criterion_index: HashMap<String, u32>,
    pub env_assumptions: Vec<EnvAssumption>,
    /// 成员对 → 外部给定标识(A20)
    pub pairs: HashMap<OwnerKey, String>,
    /// 成员对(按目标标识排序)—— 作用域枚举与"全部面"要用
    pub pair_order: Vec<OwnerKey>,
    /// 成员对(**按归属键文本排序**)—— 作用域枚举的顺序(装载期算好)
    pub pair_scope_order: Vec<OwnerKey>,
    /// 成员对的两半(成员下标;按 id 字典序排好)
    pub pair_members: Vec<(u32, u32)>,
    /// 成员对的成员对下标(按 (成员下标, 成员下标) 查)
    pub pair_lookup: HashMap<(u32, u32), u32>,
    pub settings: Settings,
    /// 依赖图(装载期建好;**跨变体共享** —— 覆盖不改变读写集 ⇒ 图可复用)
    pub graph: Arc<crate::graph::DependencyGraph>,
    pub registry: crate::ext::Registry,
}

impl Space {
    pub fn member_name(&self, index: u32) -> &str {
        &self.members[index as usize].id
    }

    /// 归属键的文本形式(与 Python 的 `owner_text` 一致:成员对按 id 字典序拼接)。
    pub fn owner_text(&self, owner: &OwnerKey) -> String {
        match owner.mode {
            Mode::Member => self.member_name(owner.index).to_string(),
            Mode::Pair => {
                let (a, b) = self.pair_members[owner.index as usize];
                format!("{}+{}", self.member_name(a), self.member_name(b))
            }
        }
    }

    /// 归属键的全局唯一号(成员在前,成员对在后)—— 历史/记账的键。
    pub fn owner_uid(&self, owner: &OwnerKey) -> u64 {
        match owner.mode {
            Mode::Member => owner.index as u64,
            Mode::Pair => (self.members.len() as u64) + owner.index as u64,
        }
    }

    /// 归属键对应的外部标识(A20)。
    pub fn target_id_of(&self, owner: &OwnerKey) -> String {
        match owner.mode {
            Mode::Member => self.member_name(owner.index).to_string(),
            Mode::Pair => self
                .pairs
                .get(owner)
                .cloned()
                .unwrap_or_else(|| self.owner_text(owner)),
        }
    }

    /// 归属键全局号 → 外部标识(A20)。
    pub fn target_id_by_uid(&self, uid: u64) -> String {
        if uid < self.members.len() as u64 {
            return self.member_name(uid as u32).to_string();
        }
        let index = (uid - self.members.len() as u64) as u32;
        self.target_id_of(&OwnerKey::pair(index))
    }

    /// 外部标识 → 归属键。
    pub fn target_by_id(&self, target_id: &str) -> Option<OwnerKey> {
        for owner in &self.pair_order {
            if self.pairs.get(owner).map(|s| s.as_str()) == Some(target_id) {
                return Some(*owner);
            }
        }
        self.member_index.get(target_id).map(|i| OwnerKey::member(*i))
    }

    pub fn quantity(&self, key: &QuantityKey) -> Option<&QuantityDecl> {
        self.quantity_index.get(key).map(|i| &self.quantities[*i as usize])
    }

    pub fn quantity_text(&self, key: &QuantityKey) -> String {
        format!("{}@{}", self.names.get(key.name), key.mode.as_str())
    }

    pub fn dimension_of(&self, key: &QuantityKey) -> Option<&Dimension> {
        self.quantity(key).and_then(|decl| decl.dim.as_ref())
    }

    pub fn function(&self, id: &str) -> Option<&FunctionDecl> {
        self.function_index.get(id).map(|i| &self.functions[*i as usize])
    }

    /// 成员对作用域的枚举顺序(**按归属键文本**;装载期算好 ⇒ 运行期不排序)。
    pub fn pair_scope_order(&self) -> Vec<OwnerKey> {
        self.pair_scope_order.clone()
    }

    pub fn criterion(&self, id: &str) -> Option<&CriterionDecl> {
        self.criterion_index.get(id).map(|i| &self.criteria[*i as usize])
    }
}
