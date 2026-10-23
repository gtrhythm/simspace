//! 最小正则引擎(内核/跑测器**零第三方依赖** ⇒ 自己写)。
//!
//! 只为跑测器的 `$matches` 指令服务 —— 语义对齐 Python 的 `re.search`。
//!
//! 支持:字面量 · `.` · `*` `+` `?` · `{m}` `{m,}` `{m,n}`(可加 `?` 变懒)·
//! 字符类 `[...]`(含 `^` 取反 · 区间 · `\d \w \s` 及其取反)· `^` `$` ·
//! 分组 `(...)` · 交替 `|` · 转义。
//!
//! 实现:先解析成语法树,再编译成**指令序列**,最后用回溯 VM 匹配。

#[derive(Clone, Debug)]
enum ClassItem {
    Ch(char),
    Range(char, char),
    Digit(bool),
    Word(bool),
    Space(bool),
}

#[derive(Clone, Debug)]
enum Node {
    Empty,
    Char(char),
    Any,
    Class(bool, Vec<ClassItem>),
    Start,
    End,
    Seq(Vec<Node>),
    Alt(Box<Node>, Box<Node>),
    Repeat {
        node: Box<Node>,
        min: u32,
        max: Option<u32>,
        greedy: bool,
    },
}

#[derive(Clone, Debug)]
enum Inst {
    Char(char),
    Any,
    Class(bool, Vec<ClassItem>),
    Split(usize, usize),
    Jmp(usize),
    Start,
    End,
    Match,
}

struct Program {
    insts: Vec<Inst>,
}

impl Program {
    fn new() -> Program {
        Program { insts: Vec::new() }
    }

    fn len(&self) -> usize {
        self.insts.len()
    }

    fn emit(&mut self, inst: Inst) -> usize {
        self.insts.push(inst);
        self.insts.len() - 1
    }
}

// ---- 解析 -------------------------------------------------------------------

struct Parser {
    chars: Vec<char>,
    pos: usize,
}

impl Parser {
    fn peek(&self) -> Option<char> {
        self.chars.get(self.pos).copied()
    }

    fn next(&mut self) -> Option<char> {
        let c = self.peek();
        if c.is_some() {
            self.pos += 1;
        }
        c
    }

    fn alternation(&mut self) -> Result<Node, String> {
        let mut branches = vec![self.sequence()?];
        while self.peek() == Some('|') {
            self.pos += 1;
            branches.push(self.sequence()?);
        }
        let mut node = branches.pop().expect("至少有一个分支");
        while let Some(left) = branches.pop() {
            node = Node::Alt(Box::new(left), Box::new(node));
        }
        Ok(node)
    }

    fn sequence(&mut self) -> Result<Node, String> {
        let mut items = Vec::new();
        while let Some(c) = self.peek() {
            if c == '|' || c == ')' {
                break;
            }
            items.push(self.repeat()?);
        }
        if items.is_empty() {
            return Ok(Node::Empty);
        }
        if items.len() == 1 {
            return Ok(items.pop().expect("有一个元素"));
        }
        Ok(Node::Seq(items))
    }

    fn repeat(&mut self) -> Result<Node, String> {
        let atom = self.atom()?;
        let (min, max) = match self.peek() {
            Some('*') => {
                self.pos += 1;
                (0, None)
            }
            Some('+') => {
                self.pos += 1;
                (1, None)
            }
            Some('?') => {
                self.pos += 1;
                (0, Some(1))
            }
            Some('{') => match self.bounded()? {
                Some(bounds) => bounds,
                None => return Ok(atom),
            },
            _ => return Ok(atom),
        };
        let greedy = if self.peek() == Some('?') {
            self.pos += 1;
            false
        } else {
            true
        };
        Ok(Node::Repeat {
            node: Box::new(atom),
            min,
            max,
            greedy,
        })
    }

    /// `{m}` / `{m,}` / `{m,n}` —— 不是合法的量词时返回 None(按字面量处理)。
    fn bounded(&mut self) -> Result<Option<(u32, Option<u32>)>, String> {
        let save = self.pos;
        self.pos += 1; // 吃掉 '{'
        let mut min_text = String::new();
        while let Some(c) = self.peek() {
            if c.is_ascii_digit() {
                min_text.push(c);
                self.pos += 1;
            } else {
                break;
            }
        }
        if min_text.is_empty() {
            self.pos = save;
            return Ok(None);
        }
        let min: u32 = min_text.parse().map_err(|_| "正则的重复次数太大".to_string())?;
        match self.peek() {
            Some('}') => {
                self.pos += 1;
                Ok(Some((min, Some(min))))
            }
            Some(',') => {
                self.pos += 1;
                let mut max_text = String::new();
                while let Some(c) = self.peek() {
                    if c.is_ascii_digit() {
                        max_text.push(c);
                        self.pos += 1;
                    } else {
                        break;
                    }
                }
                if self.peek() != Some('}') {
                    self.pos = save;
                    return Ok(None);
                }
                self.pos += 1;
                if max_text.is_empty() {
                    Ok(Some((min, None)))
                } else {
                    let max: u32 = max_text
                        .parse()
                        .map_err(|_| "正则的重复次数太大".to_string())?;
                    Ok(Some((min, Some(max))))
                }
            }
            _ => {
                self.pos = save;
                Ok(None)
            }
        }
    }

    fn atom(&mut self) -> Result<Node, String> {
        let c = match self.next() {
            Some(c) => c,
            None => return Ok(Node::Empty),
        };
        match c {
            '.' => Ok(Node::Any),
            '^' => Ok(Node::Start),
            '$' => Ok(Node::End),
            '(' => {
                // 只支持普通分组(捕获语义用不上);`(?:` 也放行。
                if self.peek() == Some('?') {
                    self.pos += 1;
                    if self.peek() == Some(':') {
                        self.pos += 1;
                    }
                }
                let inner = self.alternation()?;
                if self.next() != Some(')') {
                    return Err("正则里括号没闭合".to_string());
                }
                Ok(inner)
            }
            '[' => self.char_class(),
            '\\' => {
                let escaped = self.next().ok_or("正则末尾是孤立的反斜杠")?;
                Ok(escape_node(escaped))
            }
            other => Ok(Node::Char(other)),
        }
    }

    fn char_class(&mut self) -> Result<Node, String> {
        let mut negated = false;
        if self.peek() == Some('^') {
            negated = true;
            self.pos += 1;
        }
        let mut items: Vec<ClassItem> = Vec::new();
        let mut first = true;
        loop {
            let c = match self.next() {
                Some(c) => c,
                None => return Err("正则里的字符类没闭合".to_string()),
            };
            if c == ']' && !first {
                break;
            }
            first = false;
            let left = if c == '\\' {
                let escaped = self.next().ok_or("正则里的字符类末尾是孤立的反斜杠")?;
                match escape_class_item(escaped) {
                    Some(item) => {
                        items.push(item);
                        continue;
                    }
                    None => escaped,
                }
            } else {
                c
            };
            // 区间:`a-z`
            if self.peek() == Some('-')
                && self.chars.get(self.pos + 1).copied().map(|n| n != ']').unwrap_or(false)
            {
                self.pos += 1; // '-'
                let right_raw = self.next().ok_or("正则里的区间没写完")?;
                let right = if right_raw == '\\' {
                    self.next().ok_or("正则里的区间没写完")?
                } else {
                    right_raw
                };
                items.push(ClassItem::Range(left, right));
            } else {
                items.push(ClassItem::Ch(left));
            }
        }
        Ok(Node::Class(negated, items))
    }
}

/// 转义后的**单字符**节点(`\d` 这类在字符类里另有处理)。
fn escape_node(escaped: char) -> Node {
    match escaped {
        'd' => Node::Class(false, vec![ClassItem::Digit(false)]),
        'D' => Node::Class(true, vec![ClassItem::Digit(false)]),
        'w' => Node::Class(false, vec![ClassItem::Word(false)]),
        'W' => Node::Class(true, vec![ClassItem::Word(false)]),
        's' => Node::Class(false, vec![ClassItem::Space(false)]),
        'S' => Node::Class(true, vec![ClassItem::Space(false)]),
        'n' => Node::Char('\n'),
        't' => Node::Char('\t'),
        'r' => Node::Char('\r'),
        other => Node::Char(other),
    }
}

/// 转义后的**字符类项**(`\d` 等);`None` 表示"它本身就是一个普通字符"。
fn escape_class_item(escaped: char) -> Option<ClassItem> {
    match escaped {
        'd' => Some(ClassItem::Digit(false)),
        'D' => Some(ClassItem::Digit(true)),
        'w' => Some(ClassItem::Word(false)),
        'W' => Some(ClassItem::Word(true)),
        's' => Some(ClassItem::Space(false)),
        'S' => Some(ClassItem::Space(true)),
        'n' | 't' | 'r' => None,
        _ => None,
    }
}

fn class_matches(items: &[ClassItem], c: char) -> bool {
    items.iter().any(|item| match item {
        ClassItem::Ch(x) => *x == c,
        ClassItem::Range(lo, hi) => *lo <= c && c <= *hi,
        ClassItem::Digit(negated) => c.is_ascii_digit() != *negated,
        ClassItem::Word(negated) => (c.is_alphanumeric() || c == '_') != *negated,
        ClassItem::Space(negated) => c.is_whitespace() != *negated,
    })
}

// ---- 编译 -------------------------------------------------------------------

fn compile(node: &Node, prog: &mut Program) -> usize {
    let start = prog.len();
    match node {
        Node::Empty => {}
        Node::Char(c) => {
            prog.emit(Inst::Char(*c));
        }
        Node::Any => {
            prog.emit(Inst::Any);
        }
        Node::Class(negated, items) => {
            prog.emit(Inst::Class(*negated, items.clone()));
        }
        Node::Start => {
            prog.emit(Inst::Start);
        }
        Node::End => {
            prog.emit(Inst::End);
        }
        Node::Seq(items) => {
            for item in items {
                compile(item, prog);
            }
        }
        Node::Alt(left, right) => {
            let split = prog.emit(Inst::Split(0, 0));
            let left_start = compile(left, prog);
            let jump_left = prog.emit(Inst::Jmp(0));
            let right_start = compile(right, prog);
            let jump_right = prog.emit(Inst::Jmp(0));
            let end = prog.len();
            prog.insts[jump_left] = Inst::Jmp(end);
            prog.insts[jump_right] = Inst::Jmp(end);
            prog.insts[split] = Inst::Split(left_start, right_start);
        }
        Node::Repeat {
            node,
            min,
            max,
            greedy,
        } => {
            for _ in 0..*min {
                compile(node, prog);
            }
            match max {
                Some(limit) => {
                    let extra = limit.saturating_sub(*min);
                    for _ in 0..extra {
                        let split = prog.emit(Inst::Split(0, 0));
                        let body_start = prog.len();
                        compile(node, prog);
                        let after = prog.len();
                        prog.insts[split] = if *greedy {
                            Inst::Split(body_start, after)
                        } else {
                            Inst::Split(after, body_start)
                        };
                    }
                }
                None => {
                    if *min == 0 {
                        // `*`:可选一次循环
                        let split = prog.emit(Inst::Split(0, 0));
                        let body_start = prog.len();
                        compile(node, prog);
                        let after = prog.len();
                        prog.insts[split] = if *greedy {
                            Inst::Split(body_start, after)
                        } else {
                            Inst::Split(after, body_start)
                        };
                    } else {
                        // `+`(= min ≥ 1 的无界):先跑 min 遍,再回到开头继续
                        let body_start = prog.len();
                        for _ in 0..*min {
                            compile(node, prog);
                        }
                        let split = prog.emit(Inst::Split(0, 0));
                        let after = prog.len();
                        prog.insts[split] = if *greedy {
                            Inst::Split(body_start, after)
                        } else {
                            Inst::Split(after, body_start)
                        };
                    }
                }
            }
        }
    }
    start
}

// ---- 匹配(回溯 VM) -----------------------------------------------------------

const MAX_STEPS: usize = 2_000_000;

fn run(prog: &[Inst], pc: usize, text: &[char], pos: usize, steps: &mut usize) -> Option<usize> {
    *steps += 1;
    if *steps > MAX_STEPS {
        return None;
    }
    match &prog[pc] {
        Inst::Char(c) => {
            if text.get(pos) == Some(c) {
                run(prog, pc + 1, text, pos + 1, steps)
            } else {
                None
            }
        }
        Inst::Any => match text.get(pos) {
            Some(c) if *c != '\n' => run(prog, pc + 1, text, pos + 1, steps),
            _ => None,
        },
        Inst::Class(negated, items) => match text.get(pos) {
            Some(c) if class_matches(items, *c) != *negated => run(prog, pc + 1, text, pos + 1, steps),
            _ => None,
        },
        Inst::Split(left, right) => run(prog, *left, text, pos, steps)
            .or_else(|| run(prog, *right, text, pos, steps)),
        Inst::Jmp(target) => run(prog, *target, text, pos, steps),
        Inst::Start => {
            if pos == 0 {
                run(prog, pc + 1, text, pos, steps)
            } else {
                None
            }
        }
        Inst::End => {
            if pos == text.len() {
                run(prog, pc + 1, text, pos, steps)
            } else {
                None
            }
        }
        Inst::Match => Some(pos),
    }
}

/// `re.search` 的口径:模式在文本**任意位置**能匹配上就算。
pub fn search(pattern: &str, text: &str) -> Result<bool, String> {
    let chars: Vec<char> = pattern.chars().collect();
    let mut parser = Parser { chars, pos: 0 };
    let node = parser.alternation()?;
    if parser.pos != parser.chars.len() {
        return Err("正则没解析完".to_string());
    }
    let mut prog = Program::new();
    compile(&node, &mut prog);
    prog.emit(Inst::Match);
    let haystack: Vec<char> = text.chars().collect();
    let mut steps = 0usize;
    for start in 0..=haystack.len() {
        if run(&prog.insts, 0, &haystack, start, &mut steps).is_some() {
            return Ok(true);
        }
        if steps > MAX_STEPS {
            return Err("正则回溯步数超限".to_string());
        }
    }
    Ok(false)
}

#[cfg(test)]
mod tests {
    use super::search;

    #[test]
    fn literals() {
        assert_eq!(search("abc", "xxabcxx"), Ok(true));
        assert_eq!(search("abc", "xxabxx"), Ok(false));
    }

    #[test]
    fn anchors() {
        assert_eq!(search("^abc", "abc"), Ok(true));
        assert_eq!(search("^abc", "xabc"), Ok(false));
        assert_eq!(search("abc$", "xxabc"), Ok(true));
        assert_eq!(search("abc$", "abcx"), Ok(false));
    }

    #[test]
    fn quantifiers() {
        assert_eq!(search("a*b", "b"), Ok(true));
        assert_eq!(search("a*b", "aaab"), Ok(true));
        assert_eq!(search("a+b", "b"), Ok(false));
        assert_eq!(search("a?b", "b"), Ok(true));
        assert_eq!(search("^a{2,3}$", "aa"), Ok(true));
        assert_eq!(search("^a{2,3}$", "a"), Ok(false));
        assert_eq!(search("^a{2,3}$", "aaaa"), Ok(false));
    }

    #[test]
    fn classes() {
        assert_eq!(search("[0-9]+", "x42"), Ok(true));
        assert_eq!(search("[^0-9]+", "x42"), Ok(false));
        assert_eq!(search("\\d+", "42"), Ok(true));
        assert_eq!(search("\\w+", "a_1"), Ok(true));
        assert_eq!(search("\\s", "a b"), Ok(true));
    }

    #[test]
    fn alternation_and_groups() {
        assert_eq!(search("^(cat|dog)$", "dog"), Ok(true));
        assert_eq!(search("^(cat|dog)$", "cow"), Ok(false));
        assert_eq!(search("(ab)+", "ababab"), Ok(true));
    }

    #[test]
    fn dot() {
        assert_eq!(search("a.c", "abc"), Ok(true));
        assert_eq!(search("a.c", "ac"), Ok(false));
    }
}
