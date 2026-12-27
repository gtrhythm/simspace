//! 状态库:按归属键分片 · SoA 扁平数组 · 快照 · 事件流 · 外部状态槽。
//!
//! 依据:`implementation-spec.md` §3.3 / §3.8 / §4 A-8 · ADR-0040 §2(SoA · O(1) 归属索引)。
//!
//! **布局(实现期选择,T0-3)**:
//! * 每个 **(量名, 归属模式)** 一片连续数组(`nums: Vec<f64>` / `texts: Vec<Arc<Box<CStr>>>`)—— **SoA**;
//! * 归属键 → 槽下标是**数组查表**(`member_slots` / `pair_slots`),**O(1)**、无哈希;
//! * **成员级分片**与**成员对级分片**分开(关系级历史只在对级,A1 的硬上限);
//! * 快照按**记录策略** + **分块**;事件流**只追加**;
//! * **外部状态槽**单独放(不属于空间,A9)。

use std::collections::HashMap;

use crate::definitions::{Mode, OwnerKey, QuantityKey, RecordPolicy, Space};
use crate::errors::{definition_error, Result, StructuredError};
use crate::json::Json;
use crate::text::{text_value, TextValue};
use crate::units::Value;

/// 槽下标:没有值。
pub const NONE: u32 = u32::MAX;

/// 一个量的分片。
#[derive(Clone, Debug)]
pub struct QuantitySlot {
    pub kind: SlotKind,
    /// 数值(SoA 连续数组)
    pub nums: Vec<f64>,
    /// 文本
    pub texts: Vec<TextValue>,
    /// 哪些槽**变过**(增量快照用)—— **稠密数组**,不用哈希
    pub changed: Vec<bool>,
    /// 成员下标 → 槽下标(u32::MAX = 没有)
    pub member_slots: Vec<u32>,
    /// 成员对下标 → 槽下标
    pub pair_slots: Vec<u32>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SlotKind {
    Num,
    Text,
}

impl QuantitySlot {
    pub fn new(kind: SlotKind, members: usize, pairs: usize) -> QuantitySlot {
        QuantitySlot {
            kind,
            nums: Vec::new(),
            texts: Vec::new(),
            changed: Vec::new(),
            member_slots: vec![NONE; members],
            pair_slots: vec![NONE; pairs],
        }
    }

    pub fn push(&mut self, owner: &OwnerKey, value: &Value) -> u32 {
        let index = match self.kind {
            SlotKind::Num => {
                self.nums.push(value.numeric().unwrap_or(0.0));
                self.nums.len() as u32 - 1
            }
            SlotKind::Text => {
                let text = match value {
                    Value::Text(text) => text.clone(),
                    other => format!("{:?}", other),
                };
                self.texts.push(text_value(&text));
                self.texts.len() as u32 - 1
            }
        };
        self.changed.push(false);
        match owner.mode {
            Mode::Member => self.member_slots[owner.index as usize] = index,
            Mode::Pair => self.pair_slots[owner.index as usize] = index,
        }
        index
    }


    pub fn slot_of(&self, owner: &OwnerKey) -> Option<u32> {
        let index = self.slot_index(owner);
        if index == NONE {
            None
        } else {
            Some(index)
        }
    }

    /// 归属键 → 槽下标(没有值 ⇒ `NONE`)。**热路径**:数组查表,O(1)。
    pub fn slot_index(&self, owner: &OwnerKey) -> u32 {
        match owner.mode {
            Mode::Member => self.member_slots[owner.index as usize],
            Mode::Pair => self.pair_slots[owner.index as usize],
        }
    }

    pub fn get(&self, owner: &OwnerKey) -> Option<Value> {
        let index = self.slot_of(owner)?;
        Some(match self.kind {
            SlotKind::Num => Value::Num(self.nums[index as usize]),
            SlotKind::Text => Value::Text(
                self.texts[index as usize]
                    .to_str()
                    .unwrap_or("")
                    .to_string(),
            ),
        })
    }

    pub fn set(&mut self, owner: &OwnerKey, value: &Value) -> bool {
        let index = match self.slot_of(owner) {
            Some(index) => index,
            None => return false,
        };
        let changed = match self.kind {
            SlotKind::Num => {
                let next = value.numeric().unwrap_or(0.0);
                let changed = self.nums[index as usize] != next;
                self.nums[index as usize] = next;
                changed
            }
            SlotKind::Text => {
                let text = match value {
                    Value::Text(text) => text.clone(),
                    other => format!("{:?}", other),
                };
                let changed = self.texts[index as usize].to_str().unwrap_or("") != text;
                self.texts[index as usize] = text_value(&text);
                changed
            }
        };
        if changed {
            self.changed[index as usize] = true;
        }
        changed
    }

    /// 清掉"变过"的标记(快照之后)。
    pub fn clear_changed(&mut self) {
        for flag in self.changed.iter_mut() {
            *flag = false;
        }
    }
}

/// 一次运行的状态。**状态由系统拥有** ⇒ 能记录、能对账、能交换。
pub struct StateStore {
    slots: Vec<QuantitySlot>,
    events: Vec<Json>,
    snapshots: Vec<Json>,
    external: HashMap<String, Json>,
    /// (归属键全局号, 量下标) → 历史序列
    pub history: HashMap<(u64, u32), Vec<(f64, Value)>>,
    tracked: Vec<u32>,
    policy: RecordPolicy,
    /// 归属键全局号 → 归属键(历史回放要用)
    owners_by_uid: HashMap<u64, OwnerKey>,
}

impl StateStore {
    pub fn new(space: &Space, policy: RecordPolicy) -> StateStore {
        let members = space.members.len();
        let pairs = space.pair_members.len();
        let mut slots = Vec::with_capacity(space.quantities.len());
        for decl in &space.quantities {
            let kind = if decl.text_kind {
                SlotKind::Text
            } else {
                SlotKind::Num
            };
            slots.push(QuantitySlot::new(kind, members, pairs));
        }
        let mut owners_by_uid = HashMap::new();
        for (index, member) in space.members.iter().enumerate() {
            owners_by_uid.insert(index as u64, OwnerKey::member(index as u32));
            let _ = member;
        }
        for index in 0..space.pair_members.len() {
            owners_by_uid.insert(
                (members + index) as u64,
                OwnerKey::pair(index as u32),
            );
        }
        StateStore {
            slots,
            events: Vec::new(),
            snapshots: Vec::new(),
            external: HashMap::new(),
            history: HashMap::new(),
            tracked: Vec::new(),
            policy,
            owners_by_uid,
        }
    }

    /// 按定义铺开初始状态。`tracked` = 需要留历史的量(判据读集)。
    pub fn initialise(&mut self, space: &Space, tracked: &[QuantityKey]) {
        self.tracked = tracked
            .iter()
            .filter_map(|key| space.quantity_index.get(key).copied())
            .collect();
        for (qid, decl) in space.quantities.iter().enumerate() {
            for owner in &decl.owners {
                let value = match decl.is_attribute {
                    true => attribute_value(space, qid, owner),
                    false => decl
                        .initial_values
                        .get(&owner_key_index(space, owner))
                        .cloned()
                        .unwrap_or(Value::Num(0.0)),
                };
                self.slots[qid].push(owner, &value);
            }
        }
    }

    pub fn quantity_id(&self, space: &Space, key: &QuantityKey) -> Option<usize> {
        space.quantity_index.get(key).copied().map(|v| v as usize)
    }

    /// 按**量下标**读(热路径:不查名字表)。
    pub fn read_qid(&self, qid: usize, owner: &OwnerKey) -> Option<Value> {
        self.slots[qid].get(owner)
    }

    /// 按**量下标**读(热路径:不查名字表);量下标无效 ⇒ `None`。
    pub fn read_by_qid(&self, _space: &Space, qid: usize, owner: &OwnerKey) -> Option<Value> {
        if qid == usize::MAX || qid >= self.slots.len() {
            return None;
        }
        self.slots[qid].get(owner)
    }

    /// 归属键 → 状态槽下标(热路径:O(1) 查表;没有值 ⇒ `NONE`)。
    pub fn slot_index(&self, qid: usize, owner: &OwnerKey) -> u32 {
        self.slots[qid].slot_index(owner)
    }

    /// 一个量的**数值片**(SoA 连续数组;热路径直接取切片,零分配)。
    pub fn nums(&self, qid: usize) -> &[f64] {
        &self.slots[qid].nums
    }

    /// 一个量的**文本片**(`Arc<CStr>`;克隆只是引用计数)。
    pub fn texts(&self, qid: usize) -> &[TextValue] {
        &self.slots[qid].texts
    }

    pub fn read(&self, space: &Space, key: &QuantityKey, owner: &OwnerKey) -> Result<Value> {
        let qid = match space.quantity_index.get(key) {
            Some(qid) => *qid as usize,
            None => return Err(key_error(space, key, "未声明的量")),
        };
        match self.slots[qid].get(owner) {
            Some(value) => Ok(value),
            // ★ **"没声明"与"不拥有"是两件事**:
            //   未声明 ⇒ 定义错误(写错了);
            //   不拥有 ⇒ 这个作用对象**没有这个量**(例如成员对里没声明这个属性)
            //          ⇒ 它**不是这个函数的作用对象** ⇒ 跳过,不是错误。
            //   (与写路径的 `QUANTITY_NOT_OWNED` 同一个码。)
            None => Err(not_owned_error(space, key, owner)),
        }
    }

    pub fn write(
        &mut self,
        space: &Space,
        key: &QuantityKey,
        owner: &OwnerKey,
        value: &Value,
    ) -> Result<()> {
        let qid = match space.quantity_index.get(key) {
            Some(qid) => *qid as usize,
            None => return Err(key_error(space, key, "未声明的量")),
        };
        self.write_by_qid(space, qid, key, owner, value)
    }

    /// 按**量下标**写(热路径:不再查名字表)。
    pub fn write_by_qid(
        &mut self,
        space: &Space,
        qid: usize,
        key: &QuantityKey,
        owner: &OwnerKey,
        value: &Value,
    ) -> Result<()> {
        if space.quantities[qid].is_attribute {
            return Err(definition_error(
                "ATTRIBUTE_WRITE",
                &format!("state/{}", space.quantity_text(key)),
                format!("属性只读,扩展也不许写:{}", space.quantity_text(key)),
            )
            .with_suggestion("运行期要变的量必须是成员变量(有唯一写者)"));
        }
        if self.slots[qid].slot_of(owner).is_none() {
            return Err(definition_error(
                "QUANTITY_NOT_OWNED",
                &format!("state/{}", space.quantity_text(key)),
                format!("量 {} 不属于 {}", space.quantity_text(key), space.owner_text(owner)),
            )
            .with_detail(crate::jobj! {
                "owner" => Json::from_str(&space.owner_text(owner)),
            }));
        }
        self.slots[qid].set(owner, value);
        Ok(())
    }

    /// 写一个**数值**(热路径:不装箱成 `Value`;写侧最常见的路径)。
    pub fn write_num_by_qid(
        &mut self,
        space: &Space,
        qid: usize,
        key: &QuantityKey,
        owner: &OwnerKey,
        value: f64,
    ) -> Result<()> {
        let slot = &mut self.slots[qid];
        let index = match slot.slot_index(owner) {
            NONE => {
                return Err(definition_error(
                    "QUANTITY_NOT_OWNED",
                    &format!("state/{}", space.quantity_text(key)),
                    format!("量 {} 不属于 {}", space.quantity_text(key), space.owner_text(owner)),
                )
                .with_detail(crate::jobj! {
                    "owner" => Json::from_str(&space.owner_text(owner)),
                }));
            }
            index => index as usize,
        };
        if space.quantities[qid].is_attribute {
            return Err(definition_error(
                "ATTRIBUTE_WRITE",
                &format!("state/{}", space.quantity_text(key)),
                format!("属性只读,扩展也不许写:{}", space.quantity_text(key)),
            )
            .with_suggestion("运行期要变的量必须是成员变量(有唯一写者)"));
        }
        if slot.nums[index] != value {
            slot.nums[index] = value;
            slot.changed[index] = true;
        }
        Ok(())
    }

    pub fn has(&self, space: &Space, key: &QuantityKey, owner: &OwnerKey) -> bool {
        match space.quantity_index.get(key) {
            Some(qid) => self.slots[*qid as usize].slot_of(owner).is_some(),
            None => false,
        }
    }

    // -- 历史 ---------------------------------------------------------------

    pub fn record_history(&mut self, space: &Space, time: f64) {
        let tracked = self.tracked.clone();
        for qid in tracked {
            let decl = &space.quantities[qid as usize];
            let key = decl.key;
            for owner in &decl.owners {
                if let Some(value) = self.slots[qid as usize].get(owner) {
                    let uid = space.owner_uid(owner);
                    self.history
                        .entry((uid, qid))
                        .or_default()
                        .push((time, value));
                }
            }
        }
    }

    pub fn history(&self, space: &Space, key: &QuantityKey, owner: &OwnerKey) -> Vec<(f64, Value)> {
        match space.quantity_index.get(key) {
            Some(qid) => self
                .history
                .get(&(space.owner_uid(owner), *qid))
                .cloned()
                .unwrap_or_default(),
            None => Vec::new(),
        }
    }

    // -- 事件流(只追加) -----------------------------------------------------

    pub fn append_event(
        &mut self,
        kind: &str,
        time: f64,
        step: i64,
        payload: Json,
    ) {
        self.events.push(crate::jobj! {
            "kind" => Json::from_str(kind),
            "time" => Json::from_f64(time),
            "step" => Json::from_i64(step),
            "payload" => payload,
        });
    }

    pub fn events(&self) -> &[Json] {
        &self.events
    }

    pub fn events_of(&self, kind: &str) -> Vec<&Json> {
        self.events
            .iter()
            .filter(|event| event.get("kind").and_then(|v| v.as_str()) == Some(kind))
            .collect()
    }

    // -- 分片记录(按量可寻址) ----------------------------------------------

    /// 一个量的分片记录清单(成员级 / 成员对级;**按名字排序**)。
    ///
    /// 清单与作用对象无关(哪些量是成员变量是**定义期**决定的)⇒ 只算一次。
    fn record_catalogue(space: &Space, mode: Mode) -> Vec<(String, u32)> {
        let mut names: Vec<(String, u32)> = Vec::new();
        for (qid, decl) in space.quantities.iter().enumerate() {
            if decl.is_attribute || decl.key.mode != mode {
                continue;
            }
            names.push((space.names.get(decl.key.name).to_string(), qid as u32));
        }
        names.sort_by(|a, b| a.0.cmp(&b.0));
        names
    }

    pub fn records(&self, space: &Space, only_changed: bool) -> Vec<Json> {
        let mut out: Vec<Json> = Vec::new();
        let (member_names, pair_names) = crate::phase_time!(crate::profiling::PH_SNAPSHOT_CATALOGUE, {
            (Self::record_catalogue(space, Mode::Member), Self::record_catalogue(space, Mode::Pair))
        });

        let mut member_ids: Vec<&str> = space.members.iter().map(|m| m.id.as_str()).collect();
        member_ids.sort();
        for (member_idx, member_id) in member_ids.iter().enumerate() {
            let member_index = space.member_index[*member_id];
            let owner = OwnerKey::member(member_index);
            let mut owner_prefix = String::with_capacity(128);
            owner_prefix.push_str("{\"owner\":");
            crate::json::write_json_string(member_id, &mut owner_prefix);
            owner_prefix.push_str(",\"owner_kind\":\"member\",\"target_id\":");
            crate::json::write_json_string(member_id, &mut owner_prefix);
            owner_prefix.push(',');
            for (cat_idx, (name, qid)) in member_names.iter().enumerate() {
                let slot_index = self.slots[*qid as usize].slot_index(&owner);
                if slot_index == NONE {
                    continue;
                }
                if only_changed && !self.slots[*qid as usize].changed[slot_index as usize] {
                    continue;
                }
                let value = self.slots[*qid as usize].get(&owner).unwrap_or(Value::Num(0.0));
                out.push(self.record(space, &owner, name, *qid as usize, value));
            }
        }
        let pair_ids: Vec<(String, u32)> = crate::phase_time!(crate::profiling::PH_SNAPSHOT_CATALOGUE, {
            let mut pair_ids: Vec<(String, u32)> = space
                .pair_order
                .iter()
                .enumerate()
                .map(|(index, owner)| (space.owner_text(owner), index as u32))
                .collect();
            pair_ids.sort_by(|a, b| a.0.cmp(&b.0));
            pair_ids
        });
        for (_, pair_index) in pair_ids {
            let owner = OwnerKey::pair(pair_index);
            for (cat_idx, (name, qid)) in pair_names.iter().enumerate() {
                let slot_index = self.slots[*qid as usize].slot_index(&owner);
                if slot_index == NONE {
                    continue;
                }
                if only_changed && !self.slots[*qid as usize].changed[slot_index as usize] {
                    continue;
                }
                let value = self.slots[*qid as usize].get(&owner).unwrap_or(Value::Num(0.0));
                out.push(self.record(space, &owner, name, *qid as usize, value));
            }
        }
        out
    }

    /// 分片记录的**预渲染块**(快照用;与 `records()` 内容一致)。
    ///
    /// 热路径:直接写进**一块缓冲**(不逐条建字符串);归属键与目标标识也**不分配**。
    fn snapshot_blocks(&self, space: &Space, only_changed: bool, block_size: usize) -> Vec<String> {
        crate::phase_time!(crate::profiling::PH_SNAPSHOT_ASSEMBLE, {
        let mut blocks: Vec<String> = Vec::new();
        let mut render_bytes = 0u64;
        let mut render_calls = 0usize;
        let mut block = String::with_capacity(block_size * 160);
        let mut count = 0usize;
        let (member_names, pair_names) = crate::phase_time!(crate::profiling::PH_SNAPSHOT_CATALOGUE, {
            (Self::record_catalogue(space, Mode::Member), Self::record_catalogue(space, Mode::Pair))
        });
        // ★ 第四轮优化(渲染更省,字节不变):目录项里**逐记录重复的常量串**
        //   (量名 / dim / writer / keep 的 JSON 转义形)每次快照只算一次;
        //   record_text_into 只剩「拼接缓存串 + 写数值」。
        let member_name_json: Vec<String> = member_names
            .iter()
            .map(|(name, _)| {
                let mut s = String::new();
                crate::json::write_json_string(name, &mut s);
                s
            })
            .collect();
        let pair_name_json: Vec<String> = pair_names
            .iter()
            .map(|(name, _)| {
                let mut s = String::new();
                crate::json::write_json_string(name, &mut s);
                s
            })
            .collect();
        let dim_writer_json: Vec<String> = member_names
            .iter()
            .chain(pair_names.iter())
            .map(|(_, qid)| {
                let decl = &space.quantities[*qid as usize];
                let mut s = String::new();
                s.push_str(",\"dim\":");
                match &decl.dim_text {
                    Some(text) => crate::json::write_json_string(text, &mut s),
                    None => s.push_str("null"),
                }
                s.push_str(",\"writer\":");
                match &decl.writer {
                    Some(text) => crate::json::write_json_string(text, &mut s),
                    None => s.push_str("null"),
                }
                s.push_str(",\"keep\":");
                match decl.keep {
                    Some(flag) => s.push_str(if flag { "true" } else { "false" }),
                    None => s.push_str("null"),
                }
                s
            })
            .collect();
        let dim_writer_member: Vec<String> =
            dim_writer_json[..member_names.len()].to_vec();
        let dim_writer_pair: Vec<String> = dim_writer_json[member_names.len()..].to_vec();
        let mut owner_text = String::with_capacity(64);
        let mut member_ids: Vec<&str> = space.members.iter().map(|m| m.id.as_str()).collect();
        member_ids.sort();
        for (member_idx, member_id) in member_ids.iter().enumerate() {
            let member_index = space.member_index[*member_id];
            let owner = OwnerKey::member(member_index);
            let mut owner_prefix = String::with_capacity(128);
            owner_prefix.push_str("{\"owner\":");
            crate::json::write_json_string(member_id, &mut owner_prefix);
            owner_prefix.push_str(",\"owner_kind\":\"member\",\"target_id\":");
            crate::json::write_json_string(member_id, &mut owner_prefix);
            owner_prefix.push(',');
            for (cat_idx, (name, qid)) in member_names.iter().enumerate() {
                let slot_index = self.slots[*qid as usize].slot_index(&owner);
                if slot_index == NONE {
                    continue;
                }
                if only_changed && !self.slots[*qid as usize].changed[slot_index as usize] {
                    continue;
                }
                if count > 0 {
                    block.push(',');
                }
                let before = block.len();
                crate::phase_time!(crate::profiling::PH_SNAPSHOT_RENDER, {
                    self.record_text_cached(
                        &owner_prefix,
                        &member_name_json[cat_idx],
                        "\"member\"",
                        &owner,
                        *qid as usize,
                        &dim_writer_member[cat_idx],
                        &mut block,
                    )
                });
                render_bytes += (block.len() - before) as u64;
                render_calls += 1;
                count += 1;
                if count >= block_size {
                    blocks.push(wrap_block(block));
                    block = String::with_capacity(block_size * 160);
                    count = 0;
                }
            }
        }
        let pair_ids: Vec<(String, u32)> = crate::phase_time!(crate::profiling::PH_SNAPSHOT_CATALOGUE, {
            let mut pair_ids: Vec<(String, u32)> = space
                .pair_order
                .iter()
                .enumerate()
                .map(|(index, owner)| (space.owner_text(owner), index as u32))
                .collect();
            pair_ids.sort_by(|a, b| a.0.cmp(&b.0));
            pair_ids
        });
        for (_, pair_index) in pair_ids {
            let owner = OwnerKey::pair(pair_index);
            let (a, b) = space.pair_members[pair_index as usize];
            owner_text.clear();
            owner_text.push_str(space.member_name(a));
            owner_text.push('+');
            owner_text.push_str(space.member_name(b));
            let target_id = space
                .pairs
                .get(&owner)
                .map(|id| id.as_str())
                .unwrap_or(owner_text.as_str());
            let mut owner_prefix = String::with_capacity(128);
            owner_prefix.push_str("{\"owner\":");
            crate::json::write_json_string(owner_text.as_str(), &mut owner_prefix);
            owner_prefix.push_str(",\"owner_kind\":\"pair\",\"target_id\":");
            crate::json::write_json_string(target_id, &mut owner_prefix);
            owner_prefix.push(',');
            for (cat_idx, (name, qid)) in pair_names.iter().enumerate() {
                let slot_index = self.slots[*qid as usize].slot_index(&owner);
                if slot_index == NONE {
                    continue;
                }
                if only_changed && !self.slots[*qid as usize].changed[slot_index as usize] {
                    continue;
                }
                if count > 0 {
                    block.push(',');
                }
                let before = block.len();
                crate::phase_time!(crate::profiling::PH_SNAPSHOT_RENDER, {
                    self.record_text_cached(
                        &owner_prefix,
                        &pair_name_json[cat_idx],
                        "\"pair\"",
                        &owner,
                        *qid as usize,
                        &dim_writer_pair[cat_idx],
                        &mut block,
                    )
                });
                render_bytes += (block.len() - before) as u64;
                render_calls += 1;
                count += 1;
                if count >= block_size {
                    blocks.push(wrap_block(block));
                    block = String::with_capacity(block_size * 160);
                    count = 0;
                }
            }
        }
        if count > 0 {
            blocks.push(wrap_block(block));
        }
        #[allow(clippy::unnecessary_cast)]
        crate::profiling::record_render_stats(render_bytes as u64, render_calls as u64);
        blocks
        })
    }

    /// 把一条分片记录写进缓冲(**不分配**;第四轮:常量串来自缓存,字节不变)。
    #[allow(clippy::too_many_arguments)]
    fn record_text_cached(
        &self,
        owner_prefix: &str,
        name_json: &str,
        mode_json: &str,
        owner: &OwnerKey,
        qid: usize,
        dim_writer_json: &str,
        out: &mut String,
    ) {
        let value = self.slots[qid].get(owner).unwrap_or(Value::Num(0.0));
        out.push_str(owner_prefix);
        out.push_str("\"name\":");
        out.push_str(name_json);
        out.push_str(",\"mode\":");
        out.push_str(mode_json);
        out.push_str(",\"value\":");
        write_value_json(&value, out);
        out.push_str(dim_writer_json);
        out.push('}');
    }

    fn record(
        &self,
        space: &Space,
        owner: &OwnerKey,
        name: &str,
        qid: usize,
        value: Value,
    ) -> Json {
        let decl = &space.quantities[qid];
        crate::jobj! {
            "owner" => Json::from_str(&space.owner_text(owner)),
            "owner_kind" => Json::from_str(owner.mode.as_str()),
            "target_id" => Json::from_str(&space.target_id_of(owner)),
            "name" => Json::from_str(name),
            "mode" => Json::from_str(owner.mode.as_str()),
            "value" => value.to_json(),
            "dim" => match &decl.dim_text {
                Some(text) => Json::from_str(text),
                None => Json::Null,
            },
            "writer" => match &decl.writer {
                Some(text) => Json::from_str(text),
                None => Json::Null,
            },
            "keep" => match decl.keep {
                Some(flag) => Json::Bool(flag),
                None => Json::Null,
            },
        }
    }

    // -- 快照 ---------------------------------------------------------------

    pub fn snapshot(&mut self, space: &Space, time: f64, step: i64) -> Option<Json> {
        let mode = self.policy.mode.as_str();
        if mode == "sampled" {
            let every = self.policy.sample_every.unwrap_or(1) as i64;
            if every > 0 && step % every != 0 {
                return None;
            }
        }
        if mode == "key_events" && self.events.is_empty() {
            return None;
        }
        let only_changed = mode == "delta";
        // 快照走**预渲染**路径(热路径:不为每条记录建 JSON 树)
        let block_size = self.policy.block_size.max(1);
        // ⑥ 快照渲染/落账(计时只读;渲染的就是这些块)
        let blocks: Vec<Json> = crate::phase_time!(crate::profiling::PH_SNAPSHOT, {
            self.snapshot_blocks(space, only_changed, block_size)
                .into_iter()
                .map(Json::raw)
                .collect()
        });
        let snapshot = crate::jobj! {
            "time" => Json::from_f64(time),
            "step" => Json::from_i64(step),
            "mode" => Json::from_str(mode),
            "blocks" => Json::Arr(blocks),
        };
        self.snapshots.push(snapshot.clone());
        for slot in self.slots.iter_mut() {
            slot.clear_changed();
        }
        Some(snapshot)
    }

    pub fn snapshots(&self) -> &[Json] {
        &self.snapshots
    }

    // -- 外部状态槽 ---------------------------------------------------------

    pub fn put_external(&mut self, name: &str, value: Json) {
        self.external.insert(name.to_string(), value);
    }

    pub fn external_slots(&self) -> Json {
        let mut keys: Vec<&String> = self.external.keys().collect();
        keys.sort();
        let mut items: Vec<(String, Json)> = Vec::new();
        for key in keys {
            items.push((key.clone(), self.external[key].clone()));
        }
        Json::Obj(items)
    }

    // -- 续算上下文 ---------------------------------------------------------

    pub fn continuation_context(&self, space: &Space, time: f64, step: i64) -> Json {
        crate::jobj! {
            "time" => Json::from_f64(time),
            "step" => Json::from_i64(step),
            "state" => Json::Arr(self.records(space, false)),
            "external_slots" => self.external_slots(),
        }
    }

    // -- 批量写入(写侧对账之后) --------------------------------------------

    /// 写一批分片记录(通信点交换的对端)。返回逐量记账明细。
    pub fn apply_records(
        &mut self,
        space: &Space,
        records: &[Json],
    ) -> Result<Vec<Json>> {
        let mut ledger: Vec<Json> = Vec::new();
        for record in records {
            let name = record.get("name").and_then(|v| v.as_str()).unwrap_or("");
            let mode_text = record.get("mode").and_then(|v| v.as_str()).unwrap_or("member");
            let mode = Mode::parse(mode_text).unwrap_or(Mode::Member);
            let owner_text = record.get("owner").and_then(|v| v.as_str()).unwrap_or("");
            let owner = match mode {
                Mode::Member => space
                    .member_index
                    .get(owner_text)
                    .map(|i| OwnerKey::member(*i))
                    .ok_or_else(|| {
                        definition_error(
                            "UNKNOWN_MEMBER",
                            "state/apply_records",
                            format!("归属键指向不存在的成员:{}", owner_text),
                        )
                    })?,
                Mode::Pair => {
                    let mut parts = owner_text.splitn(2, '+');
                    let a = parts.next().unwrap_or("");
                    let b = parts.next().unwrap_or("");
                    let ia = space.member_index.get(a).copied().ok_or_else(|| {
                        definition_error(
                            "UNKNOWN_MEMBER",
                            "state/apply_records",
                            format!("归属键指向不存在的成员:{}", a),
                        )
                    })?;
                    let ib = space.member_index.get(b).copied().ok_or_else(|| {
                        definition_error(
                            "UNKNOWN_MEMBER",
                            "state/apply_records",
                            format!("归属键指向不存在的成员:{}", b),
                        )
                    })?;
                    let (x, y) = if space.member_name(ia) <= space.member_name(ib) {
                        (ia, ib)
                    } else {
                        (ib, ia)
                    };
                    OwnerKey::pair(*space.pair_lookup.get(&(x, y)).unwrap_or(&0))
                }
            };
            let qname = space.names.lookup(name).ok_or_else(|| {
                definition_error(
                    "UNDECLARED_QUANTITY",
                    "state/apply_records",
                    format!("未声明的量: {}", name),
                )
            })?;
            let key = QuantityKey {
                name: qname,
                mode,
            };
            let value = record
                .get("value")
                .and_then(Value::from_json)
                .unwrap_or(Value::Num(0.0));
            self.write(space, &key, &owner, &value)?;
            ledger.push(crate::jobj! {
                "name" => Json::from_str(name),
                "mode" => Json::from_str(mode_text),
                "owner" => Json::from_str(owner_text),
                "target_id" => record.get("target_id").cloned().unwrap_or(Json::Null),
                "value" => value.to_json(),
            });
        }
        Ok(ledger)
    }
}

fn key_error(space: &Space, key: &QuantityKey, reason: &str) -> StructuredError {
    definition_error(
        "UNKNOWN_QUANTITY",
        &format!("state/{}", space.quantity_text(key)),
        format!("{}: {}", reason, space.quantity_text(key)),
    )
}

/// **量不归这个作用对象**(量声明了,但这个对象没有它)⇒ 读路径专用错误。
///
/// 与写路径的 `QUANTITY_NOT_OWNED` **同一个码** ⇒ 调用方可以用码区分
/// "没声明"(定义错误)与"不拥有"(不是我的作用对象 ⇒ 跳过)。
fn not_owned_error(space: &Space, key: &QuantityKey, owner: &OwnerKey) -> StructuredError {
    definition_error(
        "QUANTITY_NOT_OWNED",
        &format!("state/{}", space.quantity_text(key)),
        format!("量 {} 不属于 {}", space.quantity_text(key), space.owner_text(owner)),
    )
    .with_detail(crate::jobj! {
        "owner" => Json::from_str(&space.owner_text(owner)),
    })
}

/// 把一条记录**包成 JSON 数组块**。
fn wrap_block(records: String) -> String {
    let mut out = String::with_capacity(records.len() + 2);
    out.push('[');
    out.push_str(&records);
    out.push(']');
    out
}

/// 值的 JSON 文本(**不建 JSON 树**;与 `json::to_string(value.to_json())` 逐字一致)。
fn write_value_json(value: &Value, out: &mut String) {
    match value {
        Value::Num(v) => crate::json::write_number(*v, out),
        Value::Int(v) => {
            let _ = std::fmt::Write::write_fmt(out, format_args!("{}", v));
        }
        Value::Text(text) => crate::json::write_json_string(text, out),
        Value::List(items) => {
            out.push('[');
            for (index, item) in items.iter().enumerate() {
                if index > 0 {
                    out.push(',');
                }
                crate::json::write_number(*item, out);
            }
            out.push(']');
        }
    }
}

/// 归属键在空间里的序号(用于查初值表)。
fn owner_key_index(space: &Space, owner: &OwnerKey) -> u64 {
    space.owner_uid(owner)
}

/// 属性的值(只读,住在空间里)。
fn attribute_value(space: &Space, qid: usize, owner: &OwnerKey) -> Value {
    space.quantities[qid]
        .attribute_values
        .get(&owner_key_index(space, owner))
        .cloned()
        .unwrap_or(Value::Num(0.0))
}
