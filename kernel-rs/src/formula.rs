//! **声明式公式**(ADR-0034 §2"材料…作为里面的**函数**来存在" · X2)。
//!
//! 场景 JSON 里直接写**公式 + 参数表 + 量纲** ⇒ **材质律不用折成通用函数的参数**。
//!
//! ## 表达式语言(小 · 可维护 · 只有这一份规格)
//!
//! ```text
//! expr    := term (('+' | '-') term)*
//! term    := unary (('*' | '/' | '%') unary)*
//! unary   := ('-' | '+')? power
//! power   := primary ('^' unary)?          -- 右结合
//! primary := number | ident | ident '(' expr (',' expr)* ')' | '(' expr ')'
//! ```
//!
//! * **函数**:`sqrt` `abs` `min` `max` `pow` `exp` `ln` `log10` `sin` `cos` `tan` `floor` `ceil`。
//! * **变量**:要么是**数值常量**(无量纲),要么是**输入量**(带量纲)。
//! * **没有**赋值、没有条件、没有循环 ⇒ **公式是纯函数**(可复核、可复算)。
//!
//! ## 量纲(与 ADR-0041 / 装载期 `DIMENSION_MISMATCH` 同一套机制)
//!
//! * 每个变量都**带一个量纲** ⇒ 表达式**沿途带着量纲**算;
//! * `+`/`-` 要求两项**相容**;`*`/`/` 量纲相乘/相除;`^` 要求指数**无量纲**;
//! * 带量纲的量的指数**必须是已知的整数** ⇒ `k·(v/v_ref)^1.7` 里的 `v/v_ref` **无量纲**
//!   (所以 1.7 次幂没问题)⇒ 量纲代数不会碰到分数指数。
//!
//! ## 数值域(ADR-0041)
//!
//! 结果**必须有限**;`0` 除数、负数开方等 ⇒ 报错,**不**静默给值。

use std::collections::BTreeMap;
use std::fmt;

use crate::units::Dimension;

// ---- 词法 -------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq)]
enum Token {
    Number(f64),
    Ident(String),
    Plus,
    Minus,
    Star,
    Slash,
    Percent,
    Caret,
    LParen,
    RParen,
    Comma,
}

impl fmt::Display for Token {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Token::Number(value) => write!(f, "数字 {}", value),
            Token::Ident(name) => write!(f, "名字 {}", name),
            Token::Plus => write!(f, "+"),
            Token::Minus => write!(f, "-"),
            Token::Star => write!(f, "*"),
            Token::Slash => write!(f, "/"),
            Token::Percent => write!(f, "%"),
            Token::Caret => write!(f, "^"),
            Token::LParen => write!(f, "("),
            Token::RParen => write!(f, ")"),
            Token::Comma => write!(f, ","),
        }
    }
}

fn tokenize(text: &str) -> Result<Vec<Token>, String> {
    let chars: Vec<char> = text.chars().collect();
    let mut tokens: Vec<Token> = Vec::new();
    let mut index = 0usize;
    while index < chars.len() {
        let current = chars[index];
        if current.is_whitespace() {
            index += 1;
            continue;
        }
        if current.is_ascii_digit() || current == '.' {
            let start = index;
            while index < chars.len() && (chars[index].is_ascii_digit() || chars[index] == '.') {
                index += 1;
            }
            // 允许科学计数法(1.7e-3)
            if index < chars.len() && (chars[index] == 'e' || chars[index] == 'E') {
                let mark = index;
                index += 1;
                if index < chars.len() && (chars[index] == '+' || chars[index] == '-') {
                    index += 1;
                }
                let digits_start = index;
                while index < chars.len() && chars[index].is_ascii_digit() {
                    index += 1;
                }
                if digits_start == index {
                    index = mark;
                }
            }
            let raw: String = chars[start..index].iter().collect();
            let value: f64 = raw
                .parse()
                .map_err(|_| format!("数字 {:?} 写错了", raw))?;
            if !value.is_finite() {
                return Err(format!("数字 {:?} 不是有限数", raw));
            }
            tokens.push(Token::Number(value));
            continue;
        }
        if current.is_ascii_alphabetic() || current == '_' {
            let start = index;
            while index < chars.len()
                && (chars[index].is_ascii_alphanumeric() || chars[index] == '_')
            {
                index += 1;
            }
            tokens.push(Token::Ident(chars[start..index].iter().collect()));
            continue;
        }
        let token = match current {
            '+' => Token::Plus,
            '-' => Token::Minus,
            '*' => Token::Star,
            '/' => Token::Slash,
            '%' => Token::Percent,
            '^' => Token::Caret,
            '(' => Token::LParen,
            ')' => Token::RParen,
            ',' => Token::Comma,
            other => return Err(format!("看不懂的字符 {:?}", other)),
        };
        tokens.push(token);
        index += 1;
    }
    Ok(tokens)
}

// ---- 语法树 -----------------------------------------------------------------

#[derive(Clone, Debug)]
pub enum Node {
    Number(f64),
    Variable(String),
    Neg(Box<Node>),
    Binary(BinaryOp, Box<Node>, Box<Node>),
    Call(String, Vec<Node>),
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum BinaryOp {
    Add,
    Subtract,
    Multiply,
    Divide,
    Remainder,
    Power,
}

// ---- 绑定 -------------------------------------------------------------------

/// 一个变量的绑定:**值 + 量纲 + 是不是已知值**。
///
/// `known == false` ⇒ 这是个**输入量**(装载期还不知道值)⇒ 量纲分析时
/// 它的数值取占位,但**不能**当指数用。
#[derive(Clone, Debug)]
pub struct Binding {
    pub value: f64,
    pub dim: Dimension,
    pub known: bool,
}

impl Binding {
    /// 一个**无量纲常量**。
    pub fn constant(value: f64) -> Binding {
        Binding {
            value,
            dim: Dimension::dimensionless(),
            known: true,
        }
    }
}

/// 一次求值的结果:**数值 + 量纲**。
#[derive(Clone, Debug)]
pub struct Value {
    pub number: f64,
    pub dim: Dimension,
}

// ---- 公式 -------------------------------------------------------------------

/// 一条**已解析**的公式。
#[derive(Clone, Debug)]
pub struct Formula {
    text: String,
    root: Node,
    /// 解析时用到的变量名(有序)。
    variables: Vec<String>,
}

impl Formula {
    /// 解析一条公式。
    pub fn parse(text: &str) -> Result<Formula, String> {
        if text.trim().is_empty() {
            return Err("公式是空的".to_string());
        }
        let tokens = tokenize(text)?;
        let mut parser = Parser {
            tokens,
            index: 0,
            variables: Vec::new(),
        };
        let root = parser.expression()?;
        if parser.index != parser.tokens.len() {
            return Err(format!(
                "公式 {:?} 里有看不懂的东西:{}",
                text, parser.tokens[parser.index]
            ));
        }
        let mut variables = parser.variables;
        variables.sort();
        variables.dedup();
        Ok(Formula {
            text: text.to_string(),
            root,
            variables,
        })
    }

    /// 公式原文。
    pub fn text(&self) -> &str {
        &self.text
    }

    /// 公式用到的变量名(有序)。
    pub fn variables(&self) -> &[String] {
        &self.variables
    }

    /// **量纲分析**:给出结果的量纲(不求值)。
    ///
    /// 输入量(`known == false`)的数值取占位 `1.0` ⇒ 分析结果与真实数值**无关**
    /// (只有"指数是不是已知整数"这一条依赖它)。
    pub fn analyze(&self, bindings: &BTreeMap<String, Binding>) -> Result<Dimension, String> {
        let mut placeholders: BTreeMap<String, Binding> = BTreeMap::new();
        for (name, binding) in bindings {
            let mut placeholder = binding.clone();
            if !placeholder.known {
                placeholder.value = 1.0;
            }
            placeholders.insert(name.clone(), placeholder);
        }
        let value = evaluate(&self.root, &placeholders)?;
        Ok(value.dim)
    }

    /// **求值**:给出数值 + 量纲。
    pub fn evaluate(&self, bindings: &BTreeMap<String, Binding>) -> Result<Value, String> {
        evaluate(&self.root, bindings)
    }
}

// ---- 语法分析 ----------------------------------------------------------------

struct Parser {
    tokens: Vec<Token>,
    index: usize,
    variables: Vec<String>,
}

impl Parser {
    fn peek(&self) -> Option<&Token> {
        self.tokens.get(self.index)
    }

    fn expression(&mut self) -> Result<Node, String> {
        let mut left = self.term()?;
        while let Some(token) = self.peek() {
            let op = match token {
                Token::Plus => BinaryOp::Add,
                Token::Minus => BinaryOp::Subtract,
                _ => break,
            };
            self.index += 1;
            let right = self.term()?;
            left = Node::Binary(op, Box::new(left), Box::new(right));
        }
        Ok(left)
    }

    fn term(&mut self) -> Result<Node, String> {
        let mut left = self.unary()?;
        while let Some(token) = self.peek() {
            let op = match token {
                Token::Star => BinaryOp::Multiply,
                Token::Slash => BinaryOp::Divide,
                Token::Percent => BinaryOp::Remainder,
                _ => break,
            };
            self.index += 1;
            let right = self.unary()?;
            left = Node::Binary(op, Box::new(left), Box::new(right));
        }
        Ok(left)
    }

    fn unary(&mut self) -> Result<Node, String> {
        match self.peek() {
            Some(Token::Minus) => {
                self.index += 1;
                Ok(Node::Neg(Box::new(self.unary()?)))
            }
            Some(Token::Plus) => {
                self.index += 1;
                self.unary()
            }
            _ => self.power(),
        }
    }

    fn power(&mut self) -> Result<Node, String> {
        let base = self.primary()?;
        if let Some(Token::Caret) = self.peek() {
            self.index += 1;
            // 右结合:2^3^2 = 2^(3^2)
            let exponent = self.unary()?;
            return Ok(Node::Binary(
                BinaryOp::Power,
                Box::new(base),
                Box::new(exponent),
            ));
        }
        Ok(base)
    }

    fn primary(&mut self) -> Result<Node, String> {
        let token = match self.peek() {
            Some(token) => token.clone(),
            None => return Err("公式提前结束了".to_string()),
        };
        match token {
            Token::Number(value) => {
                self.index += 1;
                Ok(Node::Number(value))
            }
            Token::LParen => {
                self.index += 1;
                let inner = self.expression()?;
                match self.peek() {
                    Some(Token::RParen) => {
                        self.index += 1;
                        Ok(inner)
                    }
                    _ => Err("括号没关上".to_string()),
                }
            }
            Token::Ident(name) => {
                self.index += 1;
                if let Some(Token::LParen) = self.peek() {
                    self.index += 1;
                    let mut arguments: Vec<Node> = Vec::new();
                    if !matches!(self.peek(), Some(Token::RParen)) {
                        loop {
                            arguments.push(self.expression()?);
                            match self.peek() {
                                Some(Token::Comma) => {
                                    self.index += 1;
                                }
                                _ => break,
                            }
                        }
                    }
                    match self.peek() {
                        Some(Token::RParen) => {
                            self.index += 1;
                        }
                        _ => return Err(format!("函数 {} 的括号没关上", name)),
                    }
                    return Ok(Node::Call(name, arguments));
                }
                self.variables.push(name.clone());
                Ok(Node::Variable(name))
            }
            other => Err(format!("公式里不该出现 {}", other)),
        }
    }
}

// ---- 求值(含量纲) --------------------------------------------------------------

fn evaluate(node: &Node, bindings: &BTreeMap<String, Binding>) -> Result<Value, String> {
    match node {
        Node::Number(value) => Ok(Value {
            number: *value,
            dim: Dimension::dimensionless(),
        }),
        Node::Variable(name) => match bindings.get(name) {
            Some(binding) => Ok(Value {
                number: binding.value,
                dim: binding.dim.clone(),
            }),
            None => Err(format!("公式引用了没绑定的变量 {}", name)),
        },
        Node::Neg(inner) => {
            let value = evaluate(inner, bindings)?;
            Ok(Value {
                number: -value.number,
                dim: value.dim,
            })
        }
        Node::Binary(op, left, right) => {
            let left = evaluate(left, bindings)?;
            let right = evaluate(right, bindings)?;
            binary(*op, left, right)
        }
        Node::Call(name, arguments) => {
            let values: Result<Vec<Value>, String> =
                arguments.iter().map(|node| evaluate(node, bindings)).collect();
            call(name, values?)
        }
    }
}

fn binary(op: BinaryOp, left: Value, right: Value) -> Result<Value, String> {
    match op {
        BinaryOp::Add | BinaryOp::Subtract => {
            if !left.dim.compatible_with(&right.dim) {
                return Err(format!(
                    "量纲不相容,不能相加减:{} 与 {}",
                    left.dim.text(),
                    right.dim.text()
                ));
            }
            let number = if op == BinaryOp::Add {
                left.number + right.number
            } else {
                left.number - right.number
            };
            Ok(Value {
                number,
                dim: left.dim,
            })
        }
        BinaryOp::Multiply => Ok(Value {
            number: left.number * right.number,
            dim: left.dim.multiply(&right.dim),
        }),
        BinaryOp::Divide => {
            if right.number == 0.0 {
                return Err("除数为 0".to_string());
            }
            Ok(Value {
                number: left.number / right.number,
                dim: left.dim.divide(&right.dim),
            })
        }
        BinaryOp::Remainder => {
            if right.number == 0.0 {
                return Err("取余的除数为 0".to_string());
            }
            Ok(Value {
                number: left.number % right.number,
                dim: left.dim.clone(),
            })
        }
        BinaryOp::Power => {
            if !right.dim.is_dimensionless() {
                return Err(format!(
                    "指数必须无量纲,给的是 {}",
                    right.dim.text()
                ));
            }
            if left.dim.is_dimensionless() {
                // 无量纲的底 ⇒ 任意指数都行(1.7 次幂很常见)
                let number = left.number.powf(right.number);
                if !number.is_finite() {
                    return Err("幂的结果不是有限数".to_string());
                }
                return Ok(Value {
                    number,
                    dim: Dimension::dimensionless(),
                });
            }
            // 带量纲的底 ⇒ 指数必须是**已知的整数**
            let exponent = right.number;
            if exponent.fract() != 0.0 {
                return Err(format!(
                    "带量纲的量的指数必须是整数,给的是 {}",
                    exponent
                ));
            }
            let number = left.number.powi(exponent as i32);
            if !number.is_finite() {
                return Err("幂的结果不是有限数".to_string());
            }
            Ok(Value {
                number,
                dim: left.dim.power(exponent as i32),
            })
        }
    }
}

fn call(name: &str, arguments: Vec<Value>) -> Result<Value, String> {
    let arity = |want: usize| -> Result<(), String> {
        if arguments.len() == want {
            Ok(())
        } else {
            Err(format!(
                "函数 {} 要 {} 个参数,给的是 {} 个",
                name,
                want,
                arguments.len()
            ))
        }
    };
    let same_dim = |index: usize| -> Result<(), String> {
        if arguments[0].dim.compatible_with(&arguments[index].dim) {
            Ok(())
        } else {
            Err(format!(
                "函数 {} 的参数量纲不相容:{} 与 {}",
                name,
                arguments[0].dim.text(),
                arguments[index].dim.text()
            ))
        }
    };
    let dimensionless = |index: usize| -> Result<(), String> {
        if arguments[index].dim.is_dimensionless() {
            Ok(())
        } else {
            Err(format!(
                "函数 {} 的第 {} 个参数必须无量纲,给的是 {}",
                name,
                index + 1,
                arguments[index].dim.text()
            ))
        }
    };
    let finite = |number: f64| -> Result<f64, String> {
        if number.is_finite() {
            Ok(number)
        } else {
            Err(format!("函数 {} 的结果不是有限数", name))
        }
    };
    match name {
        "sqrt" => {
            arity(1)?;
            if arguments[0].number < 0.0 {
                return Err("开方一个负数".to_string());
            }
            // 带量纲的底开方 ⇒ 指数必须是偶数
            let dim = if arguments[0].dim.is_dimensionless() {
                Dimension::dimensionless()
            } else {
                arguments[0].dim.root()?
            };
            Ok(Value {
                number: finite(arguments[0].number.sqrt())?,
                dim,
            })
        }
        "abs" => {
            arity(1)?;
            Ok(Value {
                number: finite(arguments[0].number.abs())?,
                dim: arguments[0].dim.clone(),
            })
        }
        "min" | "max" => {
            arity(2)?;
            same_dim(1)?;
            let number = if name == "min" {
                arguments[0].number.min(arguments[1].number)
            } else {
                arguments[0].number.max(arguments[1].number)
            };
            Ok(Value {
                number: finite(number)?,
                dim: arguments[0].dim.clone(),
            })
        }
        "pow" => {
            arity(2)?;
            dimensionless(1)?;
            let number = arguments[0].number.powf(arguments[1].number);
            if !number.is_finite() {
                return Err("幂的结果不是有限数".to_string());
            }
            if arguments[0].dim.is_dimensionless() {
                return Ok(Value {
                    number,
                    dim: Dimension::dimensionless(),
                });
            }
            if arguments[1].number.fract() != 0.0 {
                return Err("带量纲的量的指数必须是整数".to_string());
            }
            Ok(Value {
                number,
                dim: arguments[0].dim.power(arguments[1].number as i32),
            })
        }
        "exp" => {
            arity(1)?;
            dimensionless(0)?;
            Ok(Value {
                number: finite(arguments[0].number.exp())?,
                dim: Dimension::dimensionless(),
            })
        }
        "ln" => {
            arity(1)?;
            dimensionless(0)?;
            if arguments[0].number <= 0.0 {
                return Err("取对数一个非正数".to_string());
            }
            Ok(Value {
                number: finite(arguments[0].number.ln())?,
                dim: Dimension::dimensionless(),
            })
        }
        "log10" => {
            arity(1)?;
            dimensionless(0)?;
            if arguments[0].number <= 0.0 {
                return Err("取对数一个非正数".to_string());
            }
            Ok(Value {
                number: finite(arguments[0].number.log10())?,
                dim: Dimension::dimensionless(),
            })
        }
        "sin" | "cos" | "tan" => {
            arity(1)?;
            dimensionless(0)?;
            let number = match name {
                "sin" => arguments[0].number.sin(),
                "cos" => arguments[0].number.cos(),
                _ => arguments[0].number.tan(),
            };
            Ok(Value {
                number: finite(number)?,
                dim: Dimension::dimensionless(),
            })
        }
        "floor" | "ceil" => {
            arity(1)?;
            let number = if name == "floor" {
                arguments[0].number.floor()
            } else {
                arguments[0].number.ceil()
            };
            Ok(Value {
                number: finite(number)?,
                dim: arguments[0].dim.clone(),
            })
        }
        other => Err(format!("没有这个函数:{}", other)),
    }
}
