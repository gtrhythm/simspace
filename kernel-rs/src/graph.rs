//! 依赖图与稳定拓扑序(A-2)。
//!
//! 规则(与 Python 参考实现一致):
//! 1. **节点** = (量名, 归属模式)—— 模式级,不是实例级 ⇒ 重连不产生新边(A19/A20);
//! 2. **边** = 写者 → 读者(F 写 X 且 G 读 X ⇒ F → G);
//! 3. **成环 ⇒ 结构化错误**(语义错误,**不得伪装成资源失败**);
//! 4. **同层按函数名排序** ⇒ 两次运行顺序一致(顺序可复核);
//! 5. **不变量**:层内任意两个行为读写集不相交 ⇒ 同层可并行(M3 切分的**上界**)。

use std::collections::{BTreeMap, BTreeSet};

use crate::definitions::{FunctionDecl, NameTable, QuantityKey};
use crate::errors::{definition_error, Result};
use crate::json::Json;

#[derive(Clone, Debug, Default)]
pub struct DependencyGraph {
    /// 量 → 写者(函数下标)
    pub writers: BTreeMap<QuantityKey, usize>,
    /// 函数下标 → 后继(写者 → 读者)
    pub edges: Vec<BTreeSet<usize>>,
    /// 拓扑层
    pub layers: Vec<Vec<usize>>,
    /// 稳定序(展平)
    pub order: Vec<usize>,
}

impl DependencyGraph {
    pub fn build(functions: &[FunctionDecl], names: &NameTable) -> Result<DependencyGraph> {
        let mut writers: BTreeMap<QuantityKey, usize> = BTreeMap::new();
        let mut readers: BTreeMap<QuantityKey, Vec<usize>> = BTreeMap::new();
        let mut edges: Vec<BTreeSet<usize>> = vec![BTreeSet::new(); functions.len()];

        // 按名字排序处理 ⇒ 错误信息与 Python 一致
        let mut ids: Vec<usize> = (0..functions.len()).collect();
        ids.sort_by(|a, b| functions[*a].id.cmp(&functions[*b].id));

        for &fid in &ids {
            let function = &functions[fid];
            for qkey in &function.writes {
                if let Some(other) = writers.get(qkey) {
                    let text = format!(
                        "{}@{}",
                        names.get(qkey.name),
                        qkey.mode.as_str()
                    );
                    let err = definition_error(
                        "DUPLICATE_WRITER",
                        &format!("functions/{}", function.id),
                        format!(
                            "量 {} 有两个写者:{} 与 {}",
                            text,
                            functions[*other].id,
                            function.id
                        ),
                    )
                    .with_suggestion("成员变量写者唯一;要合并贡献请加一个汇合函数")
                    .with_detail(crate::jobj! {
                        "quantity" => Json::from_str(&text),
                        "writers" => Json::Arr(vec![
                            Json::from_str(&functions[*other].id),
                            Json::from_str(&function.id),
                        ]),
                    });
                    return Err(err);
                }
                writers.insert(*qkey, fid);
            }
            for qkey in &function.reads {
                readers.entry(*qkey).or_default().push(fid);
            }
        }

        for (qkey, writer) in writers.iter() {
            if let Some(list) = readers.get(qkey) {
                for reader in list {
                    if reader == writer {
                        continue;
                    }
                    edges[*writer].insert(*reader);
                }
            }
        }

        let mut graph = DependencyGraph {
            writers,
            edges,
            layers: Vec::new(),
            order: Vec::new(),
        };
        graph.detect_cycles(functions)?;
        graph.layer(functions);
        Ok(graph)
    }

    fn detect_cycles(&self, functions: &[FunctionDecl]) -> Result<()> {
        const WHITE: u8 = 0;
        const GREY: u8 = 1;
        const BLACK: u8 = 2;
        let mut color = vec![WHITE; functions.len()];
        let mut stack: Vec<usize> = Vec::new();

        fn visit(
            node: usize,
            graph: &DependencyGraph,
            functions: &[FunctionDecl],
            color: &mut Vec<u8>,
            stack: &mut Vec<usize>,
        ) -> Result<()> {
            color[node] = GREY;
            stack.push(node);
            for nxt in graph.edges[node].iter().copied() {
                if color[nxt] == GREY {
                    let start = stack.iter().position(|x| *x == nxt).unwrap_or(0);
                    let mut cycle: Vec<String> = stack[start..]
                        .iter()
                        .map(|i| functions[*i].id.clone())
                        .collect();
                    cycle.push(functions[nxt].id.clone());
                    return Err(definition_error(
                        "DEPENDENCY_CYCLE",
                        &format!("functions/{}", functions[node].id),
                        format!("读写集成环:{}", cycle.join(" → ")),
                    )
                    .with_suggestion("环是语义错误:拆掉其中一个依赖,或把两个函数合成一个")
                    .with_detail(crate::jobj! {
                        "cycle" => crate::json::Json::Arr(
                            cycle.iter().map(|c| crate::json::Json::from_str(c)).collect()
                        ),
                    }));
                }
                if color[nxt] == WHITE {
                    visit(nxt, graph, functions, color, stack)?;
                }
            }
            stack.pop();
            color[node] = BLACK;
            Ok(())
        }

        let mut ids: Vec<usize> = (0..functions.len()).collect();
        ids.sort_by(|a, b| functions[*a].id.cmp(&functions[*b].id));
        for fid in ids {
            if color[fid] == WHITE {
                visit(fid, self, functions, &mut color, &mut stack)?;
            }
        }
        Ok(())
    }

    fn layer(&mut self, functions: &[FunctionDecl]) {
        let mut indeg: Vec<usize> = vec![0; functions.len()];
        for targets in self.edges.iter() {
            for dst in targets {
                indeg[*dst] += 1;
            }
        }
        let mut remaining = indeg.clone();
        let mut ready: Vec<usize> = (0..functions.len()).filter(|i| remaining[*i] == 0).collect();
        ready.sort_by(|a, b| functions[*a].id.cmp(&functions[*b].id));
        let mut done: BTreeSet<usize> = BTreeSet::new();
        while !ready.is_empty() {
            let mut layer: Vec<usize> = ready
                .iter()
                .copied()
                .filter(|i| !done.contains(i))
                .collect();
            layer.sort_by(|a, b| functions[*a].id.cmp(&functions[*b].id));
            if layer.is_empty() {
                break;
            }
            for fid in &layer {
                done.insert(*fid);
            }
            let mut next_ready: Vec<usize> = Vec::new();
            for fid in &layer {
                for dst in self.edges[*fid].iter().copied() {
                    remaining[dst] -= 1;
                    if remaining[dst] == 0 {
                        next_ready.push(dst);
                    }
                }
            }
            next_ready.sort_by(|a, b| functions[*a].id.cmp(&functions[*b].id));
            next_ready.dedup();
            self.layers.push(layer);
            ready = next_ready;
        }
        self.order = self.layers.iter().flatten().copied().collect();
    }

    pub fn level_of(&self, fid: usize) -> i32 {
        for (index, layer) in self.layers.iter().enumerate() {
            if layer.contains(&fid) {
                return index as i32;
            }
        }
        -1
    }

    pub fn touch_set(&self, functions: &[FunctionDecl], fid: usize) -> BTreeSet<QuantityKey> {
        let mut out = BTreeSet::new();
        for qkey in &functions[fid].reads {
            out.insert(*qkey);
        }
        for qkey in &functions[fid].writes {
            out.insert(*qkey);
        }
        out
    }

    /// 读写集**模式相交**的行为对(M3 切分的依据;本轮只算,不开切)。
    pub fn conflicting_pairs(
        &self,
        functions: &[FunctionDecl],
    ) -> Vec<(usize, usize, Vec<QuantityKey>)> {
        let mut out = Vec::new();
        let mut ids: Vec<usize> = (0..functions.len()).collect();
        ids.sort_by(|a, b| functions[*a].id.cmp(&functions[*b].id));
        for i in 0..ids.len() {
            let f1 = ids[i];
            let touch1 = self.touch_set(functions, f1);
            for j in (i + 1)..ids.len() {
                let f2 = ids[j];
                let touch2 = self.touch_set(functions, f2);
                let common: Vec<QuantityKey> = touch1.intersection(&touch2).copied().collect();
                if !common.is_empty() {
                    out.push((f1, f2, common));
                }
            }
        }
        out
    }

    /// 同层内读写集相交的行为对 —— 必须是空(A-2 的不变量)。
    pub fn layer_violations(
        &self,
        functions: &[FunctionDecl],
    ) -> Vec<(usize, usize, Vec<QuantityKey>)> {
        let mut out = Vec::new();
        for layer in &self.layers {
            let mut ids = layer.clone();
            ids.sort_by(|a, b| functions[*a].id.cmp(&functions[*b].id));
            for i in 0..ids.len() {
                let f1 = ids[i];
                let touch1 = self.touch_set(functions, f1);
                for j in (i + 1)..ids.len() {
                    let f2 = ids[j];
                    let touch2 = self.touch_set(functions, f2);
                    let common: Vec<QuantityKey> = touch1.intersection(&touch2).copied().collect();
                    if !common.is_empty() {
                        out.push((f1, f2, common));
                    }
                }
            }
        }
        out
    }
}

pub fn quantity_text(qkey: &QuantityKey) -> String {
    format!("{}@{}", qkey.name, qkey.mode.as_str())
}
