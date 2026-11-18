//! 作用域谓词:只读、能声明自己读了哪些量、能求值成集合。
//!
//! 谓词表达式是**纯 JSON 树**;装载期**编译**成内部树(名字内部化 ⇒ 求值期不再查表)。
//!
//! 纪律:
//! * 谓词**不写状态**;
//! * 谓词读到的量**必须**在函数的读集里 ⇒ 装载期报错(A-1 第 4 步);
//! * 谓词求值**不产生新的依赖边** —— 依赖图建在读集上,谓词读集是读集的子集。

use crate::definitions::{Mode, NameTable, QuantityKey};
use crate::json::Json;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CmpOp {
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
}

#[derive(Clone, Debug)]
pub enum Pred {
    Always,
    And(Vec<Pred>),
    Or(Vec<Pred>),
    Not(Box<Pred>),
    Cmp {
        op: CmpOp,
        quantity: QuantityKey,
        value: Json,
    },
    InGroup(String),
}

impl Pred {
    /// 谓词读到的量(去重、保持出现顺序)。
    pub fn reads(&self, out: &mut Vec<QuantityKey>) {
        match self {
            Pred::Always => {}
            Pred::And(args) | Pred::Or(args) => {
                for arg in args {
                    arg.reads(out);
                }
            }
            Pred::Not(arg) => arg.reads(out),
            Pred::Cmp { quantity, .. } => {
                if !out.contains(quantity) {
                    out.push(*quantity);
                }
            }
            Pred::InGroup(_) => {}
        }
    }

    pub fn read_set(&self) -> Vec<QuantityKey> {
        let mut out = Vec::new();
        self.reads(&mut out);
        out
    }
}

/// 编译谓词 JSON 树(装载期一次)。
pub fn compile(expr: &Json, names: &mut NameTable) -> Result<Pred, String> {
    let items = match expr {
        Json::Obj(items) => items,
        other => return Err(format!("谓词节点必须是对象: {:?}", other)),
    };
    let op = items
        .iter()
        .find(|(k, _)| k == "op")
        .map(|(_, v)| v)
        .ok_or_else(|| "谓词节点缺少 op".to_string())?;
    let op = op
        .as_str()
        .ok_or_else(|| "谓词的 op 必须是字符串".to_string())?;
    match op {
        "always" => Ok(Pred::Always),
        "and" | "or" => {
            let args = items
                .iter()
                .find(|(k, _)| k == "args")
                .map(|(_, v)| v)
                .ok_or_else(|| format!("{} 需要 args", op))?;
            let list = args
                .as_arr()
                .ok_or_else(|| format!("{} 的 args 必须是列表", op))?;
            if list.is_empty() {
                return Err(format!("{} 需要非空的 args 列表", op));
            }
            let mut compiled = Vec::with_capacity(list.len());
            for arg in list {
                compiled.push(compile(arg, names)?);
            }
            if op == "and" {
                Ok(Pred::And(compiled))
            } else {
                Ok(Pred::Or(compiled))
            }
        }
        "not" => {
            let arg = items
                .iter()
                .find(|(k, _)| k == "arg")
                .map(|(_, v)| v)
                .ok_or_else(|| "not 需要 arg".to_string())?;
            Ok(Pred::Not(Box::new(compile(arg, names)?)))
        }
        "in_group" => {
            let group = items
                .iter()
                .find(|(k, _)| k == "group")
                .map(|(_, v)| v)
                .ok_or_else(|| "in_group 需要 group".to_string())?;
            let group = group
                .as_str()
                .ok_or_else(|| "in_group 的 group 必须是字符串".to_string())?;
            Ok(Pred::InGroup(group.to_string()))
        }
        "eq" | "ne" | "lt" | "le" | "gt" | "ge" => {
            let read = items
                .iter()
                .find(|(k, _)| k == "read")
                .map(|(_, v)| v)
                .ok_or_else(|| format!("{} 需要 read: {{name, mode}}", op))?;
            let read_items = read
                .as_obj()
                .ok_or_else(|| format!("{} 的 read 必须是对象", op))?;
            let name = read_items
                .iter()
                .find(|(k, _)| k == "name")
                .map(|(_, v)| v)
                .and_then(|v| v.as_str())
                .ok_or_else(|| format!("{} 的 read 需要 name", op))?;
            let mode_text = read_items
                .iter()
                .find(|(k, _)| k == "mode")
                .map(|(_, v)| v.as_str().unwrap_or("member"))
                .unwrap_or("member");
            let mode = Mode::parse(mode_text)
                .ok_or_else(|| format!("未知的归属模式: {}", mode_text))?;
            let value = items
                .iter()
                .find(|(k, _)| k == "value")
                .map(|(_, v)| v.clone())
                .ok_or_else(|| format!("{} 需要 value", op))?;
            let quantity = QuantityKey {
                name: names.intern(name),
                mode,
            };
            let cmp = match op {
                "eq" => CmpOp::Eq,
                "ne" => CmpOp::Ne,
                "lt" => CmpOp::Lt,
                "le" => CmpOp::Le,
                "gt" => CmpOp::Gt,
                _ => CmpOp::Ge,
            };
            Ok(Pred::Cmp {
                op: cmp,
                quantity,
                value,
            })
        }
        other => Err(format!("未知谓词算子: {:?}", other)),
    }
}

/// 求值:`read(量)` 只读地取当前作用对象的量;`groups` 是当前作用对象的分组标记。
/// **谓词求值的失败**——分两类,调用方必须分开处理。
///
/// * [`PredError::NotOwned`] —— 这个作用对象**不拥有**谓词要读的量
///   (例如成员对里没声明那个属性)⇒ **它不是作用对象** ⇒ **跳过**,不是错误;
/// * [`PredError::Other`] —— 别的失败(量没声明 ⇒ 定义错误)。
///
/// ★ 为什么不用裸字符串:字符串前缀判断会随文案改动而失效
/// (历史教训:护栏写成 `reason.starts_with("量 ")`,
/// 而错误文案改成了"量不属于该作用对象" ⇒ 护栏变死代码 ⇒ 正常的"跳过"被误报成定义错误)。
/// ⇒ **按"码"判,别按"文案"判**。
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum PredError {
    /// 这个作用对象不拥有这个量 ⇒ 不是作用对象(跳过)
    NotOwned(String),
    /// 其它失败(定义错误等)
    Other(String),
}

impl PredError {
    pub fn reason(&self) -> &str {
        match self {
            PredError::NotOwned(text) => text,
            PredError::Other(text) => text,
        }
    }
}

pub fn evaluate(
    pred: &Pred,
    read: &mut dyn FnMut(&QuantityKey) -> Result<Json, PredError>,
    groups: &[String],
) -> Result<bool, PredError> {
    match pred {
        Pred::Always => Ok(true),
        Pred::And(args) => {
            for arg in args {
                if !evaluate(arg, read, groups)? {
                    return Ok(false);
                }
            }
            Ok(true)
        }
        Pred::Or(args) => {
            for arg in args {
                if evaluate(arg, read, groups)? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        Pred::Not(arg) => Ok(!evaluate(arg, read, groups)?),
        Pred::InGroup(group) => Ok(groups.iter().any(|g| g == group)),
        Pred::Cmp { op, quantity, value } => {
            let actual = read(quantity)?;
            Ok(compare(*op, &actual, value))
        }
    }
}

fn compare(op: CmpOp, actual: &Json, expected: &Json) -> bool {
    match op {
        CmpOp::Eq => json_equal(actual, expected),
        CmpOp::Ne => !json_equal(actual, expected),
        _ => {
            let left = actual.as_f64();
            let right = expected.as_f64();
            match (left, right) {
                (Some(a), Some(b)) => match op {
                    CmpOp::Lt => a < b,
                    CmpOp::Le => a <= b,
                    CmpOp::Gt => a > b,
                    CmpOp::Ge => a >= b,
                    _ => false,
                },
                _ => false,
            }
        }
    }
}

fn json_equal(left: &Json, right: &Json) -> bool {
    match (left, right) {
        (Json::Bool(a), Json::Bool(b)) => a == b,
        (Json::Str(a), Json::Str(b)) => a == b,
        (Json::Int(a), Json::Int(b)) => a == b,
        (Json::Num(a), Json::Num(b)) => a == b,
        (Json::Int(a), Json::Num(b)) => (*a as f64) == *b,
        (Json::Num(a), Json::Int(b)) => *a == (*b as f64),
        (Json::Null, Json::Null) => true,
        _ => false,
    }
}

// ---- 单元测试(纯函数的边界用例) ----------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    fn names() -> NameTable {
        NameTable::default()
    }

    #[test]
    fn always_reads_nothing() {
        let mut table = names();
        let pred = compile(&crate::jobj! { "op" => Json::from_str("always") }, &mut table)
            .expect("always 能编译");
        assert!(pred.read_set().is_empty());
    }

    #[test]
    fn comparison_reads_exactly_one_quantity() {
        let mut table = names();
        let expr = crate::jobj! {
            "op" => Json::from_str("eq"),
            "read" => crate::jobj! {
                "name" => Json::from_str("slot"),
                "mode" => Json::from_str("member"),
            },
            "value" => Json::from_i64(1),
        };
        let pred = compile(&expr, &mut table).expect("eq 能编译");
        let reads = pred.read_set();
        assert_eq!(reads.len(), 1);
        assert_eq!(reads[0].mode, Mode::Member);
    }

    #[test]
    fn unknown_operator_is_refused() {
        let mut table = names();
        let expr = crate::jobj! { "op" => Json::from_str("wat") };
        assert!(compile(&expr, &mut table).is_err());
    }

    #[test]
    fn comparison_without_read_is_refused() {
        let mut table = names();
        let expr = crate::jobj! {
            "op" => Json::from_str("eq"),
            "value" => Json::from_i64(1),
        };
        assert!(compile(&expr, &mut table).is_err());
    }

    #[test]
    fn and_or_need_non_empty_args() {
        let mut table = names();
        let expr = crate::jobj! {
            "op" => Json::from_str("and"),
            "args" => Json::Arr(Vec::new()),
        };
        assert!(compile(&expr, &mut table).is_err());
    }

    #[test]
    fn booleans_are_not_numbers() {
        // `True == 1` 是 Python 的陷阱:布尔与数字**分开**。
        assert!(!json_equal(&Json::Bool(true), &Json::Int(1)));
        assert!(!json_equal(&Json::Int(1), &Json::Bool(true)));
        assert!(json_equal(&Json::Bool(true), &Json::Bool(true)));
        assert!(json_equal(&Json::Int(1), &Json::Num(1.0)));
    }

    #[test]
    fn in_group_matches_the_membership() {
        let pred = Pred::InGroup("bay".to_string());
        let groups = vec!["bay".to_string(), "plate".to_string()];
        assert!(evaluate(&pred, &mut |_| Ok(Json::Null), &groups).expect("求值成功"));
        let other = vec!["leg".to_string()];
        assert!(!evaluate(&pred, &mut |_| Ok(Json::Null), &other).expect("求值成功"));
    }
}
