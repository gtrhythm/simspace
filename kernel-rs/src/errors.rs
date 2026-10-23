//! 结构化错误分类与退出码(A-16)。
//!
//! 铁律:**语义错误不得伪装成资源失败** —— 分类是错误的一等属性,不是日志文本里的措辞。
//! 错误**必须带证据**(位置 + 原因 + 分类)。

use crate::json::Json;
use crate::jobj;

// ---- 运行状态 ---------------------------------------------------------------

pub const STATUS_NORMAL: &str = "normal";
pub const STATUS_BUDGET: &str = "budget";
pub const STATUS_INVALID: &str = "invalid";
pub const STATUS_CRASH: &str = "crash";

// ---- 错误分类 ---------------------------------------------------------------

pub const CATEGORY_DEFINITION: &str = "definition";
pub const CATEGORY_RESOURCE: &str = "resource";
pub const CATEGORY_CRASH: &str = "crash";

// ---- 退出码 -----------------------------------------------------------------

pub const EXIT_OK: i32 = 0;
pub const EXIT_NOT_HELD: i32 = 1;
pub const EXIT_INVALID: i32 = 2;
pub const EXIT_UNKNOWN: i32 = 3;
pub const EXIT_CRASH: i32 = 4;

pub fn category_exit(category: &str) -> i32 {
    match category {
        CATEGORY_DEFINITION => EXIT_INVALID,
        CATEGORY_RESOURCE => EXIT_UNKNOWN,
        CATEGORY_CRASH => EXIT_CRASH,
        _ => EXIT_INVALID,
    }
}

/// 带分类与证据的错误。
#[derive(Clone, Debug)]
pub struct StructuredError {
    pub category: &'static str,
    pub code: String,
    pub location: String,
    pub reason: String,
    pub witness: Option<Json>,
    pub suggestion: Option<String>,
    pub detail: Option<Json>,
}

impl StructuredError {
    pub fn new(
        category: &'static str,
        code: &str,
        location: &str,
        reason: impl Into<String>,
    ) -> StructuredError {
        StructuredError {
            category,
            code: code.to_string(),
            location: location.to_string(),
            reason: reason.into(),
            witness: None,
            suggestion: None,
            detail: None,
        }
    }

    pub fn with_suggestion(mut self, suggestion: impl Into<String>) -> StructuredError {
        self.suggestion = Some(suggestion.into());
        self
    }

    pub fn with_detail(mut self, detail: Json) -> StructuredError {
        self.detail = Some(detail);
        self
    }

    pub fn with_witness(mut self, witness: Json) -> StructuredError {
        self.witness = Some(witness);
        self
    }

    pub fn exit_code(&self) -> i32 {
        category_exit(self.category)
    }

    pub fn status(&self) -> &'static str {
        match self.category {
            CATEGORY_RESOURCE => STATUS_BUDGET,
            CATEGORY_CRASH => STATUS_CRASH,
            _ => STATUS_INVALID,
        }
    }

    pub fn to_json(&self) -> Json {
        jobj! {
            "category" => Json::from_str(self.category),
            "code" => Json::from_str(&self.code),
            "location" => Json::from_str(&self.location),
            "reason" => Json::from_str(&self.reason),
            "witness" => self.witness.clone().unwrap_or(Json::Null),
            "suggestion" => match &self.suggestion {
                Some(text) => Json::from_str(text),
                None => Json::Null,
            },
            "detail" => self.detail.clone().unwrap_or(Json::Null),
        }
    }
}

impl std::fmt::Display for StructuredError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "[{}/{}] {}: {}",
            self.category, self.code, self.location, self.reason
        )
    }
}

impl std::error::Error for StructuredError {}

pub fn definition_error(code: &str, location: &str, reason: impl Into<String>) -> StructuredError {
    StructuredError::new(CATEGORY_DEFINITION, code, location, reason)
}

pub fn resource_error(code: &str, location: &str, reason: impl Into<String>) -> StructuredError {
    StructuredError::new(CATEGORY_RESOURCE, code, location, reason)
}

pub fn crash_error(code: &str, location: &str, reason: impl Into<String>) -> StructuredError {
    StructuredError::new(CATEGORY_CRASH, code, location, reason)
}

pub type Result<T> = std::result::Result<T, StructuredError>;
