"""结构化错误分类与退出码。

设计依据:``docs/design/implementation-spec.md`` §4 A-16(错误分类与退出码)、
``docs/design/implementation-plan.md`` §5 第 5 条(三态 + 运行状态分类)。

铁律(实现期):
* **语义错误不得伪装成资源失败** —— 分类是错误的一等属性,不是日志文本里的措辞。
* 错误**必须带证据**(位置 + 原因 + 分类),不允许"看起来正常"的静默失败。
* **不新增系统概念**:这里的三个分类就是 A-16 表里的三个非正常运行状态
  (非法定义 / 预算耗尽 / 崩溃),不再多出第四种。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

# ---- 运行状态(与 A-16 的表一一对应) ----------------------------------------

STATUS_NORMAL = "normal"          # 正常结束
STATUS_BUDGET = "budget"          # 预算耗尽(资源失败)
STATUS_INVALID = "invalid"        # 非法定义(语义错误)
STATUS_CRASH = "crash"            # 崩溃(扩展/内部错误)

# ---- 错误分类 ---------------------------------------------------------------

CATEGORY_DEFINITION = "definition"  # 语义错误 / 非法定义
CATEGORY_RESOURCE = "resource"      # 资源失败(预算耗尽)
CATEGORY_CRASH = "crash"            # 崩溃

# ---- 退出码(C2-B8:四态可区分) ----------------------------------------------

EXIT_OK = 0           # 正常结束,结论全部成立
EXIT_NOT_HELD = 1     # 正常结束,但不是全部成立
EXIT_INVALID = 2      # 非法定义(语义错误)
EXIT_UNKNOWN = 3      # 预算耗尽 ⇒ 判不了
EXIT_CRASH = 4        # 崩溃

_CATEGORY_EXIT = {
    CATEGORY_DEFINITION: EXIT_INVALID,
    CATEGORY_RESOURCE: EXIT_UNKNOWN,
    CATEGORY_CRASH: EXIT_CRASH,
}


class StructuredError(Exception):
    """带分类与证据的错误。

    字段:
    * ``category`` —— 三类之一(语义 / 资源 / 崩溃);
    * ``location`` —— 出错的位置(装载期路径或运行期对象标识);
    * ``reason`` —— 原因(一句人话,不含结论);
    * ``witness`` —— 见证点(可选):量值 / 阈值 / 时刻等;
    * ``suggestion`` —— 建议(可选):调用方下一步可以做什么;
    * ``detail`` —— 附加结构化数据(可选)。
    """

    __slots__ = ("category", "code", "location", "reason", "witness", "suggestion", "detail")

    def __init__(
        self,
        category: str,
        code: str,
        location: str,
        reason: str,
        witness: Optional[Dict[str, Any]] = None,
        suggestion: Optional[str] = None,
        detail: Optional[Dict[str, Any]] = None,
    ) -> None:
        if category not in _CATEGORY_EXIT:
            raise ValueError(f"未知错误分类: {category!r}")
        super().__init__(f"[{category}/{code}] {location}: {reason}")
        self.category = category
        self.code = code
        self.location = location
        self.reason = reason
        self.witness = witness
        self.suggestion = suggestion
        self.detail = detail

    @property
    def exit_code(self) -> int:
        return _CATEGORY_EXIT[self.category]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "category": self.category,
            "code": self.code,
            "location": self.location,
            "reason": self.reason,
            "witness": self.witness,
            "suggestion": self.suggestion,
            "detail": self.detail,
        }

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"StructuredError({self.category}/{self.code} @ {self.location}: {self.reason})"


def definition_error(code: str, location: str, reason: str, **kw: Any) -> StructuredError:
    """语义错误 / 非法定义。"""
    return StructuredError(CATEGORY_DEFINITION, code, location, reason, **kw)


def resource_error(code: str, location: str, reason: str, **kw: Any) -> StructuredError:
    """资源失败(预算耗尽)。"""
    return StructuredError(CATEGORY_RESOURCE, code, location, reason, **kw)


def crash_error(code: str, location: str, reason: str, **kw: Any) -> StructuredError:
    """崩溃(扩展实现或系统内部错误)。"""
    return StructuredError(CATEGORY_CRASH, code, location, reason, **kw)


class ContractError(StructuredError):
    """扩展违反契约(能力式供给 / 写侧对账 / 未声明的读写)。

    归类为**语义错误**:它说明定义与实现对不上,不是资源问题。
    """

    def __init__(self, code: str, location: str, reason: str, **kw: Any) -> None:
        super().__init__(CATEGORY_DEFINITION, code, location, reason, **kw)


class CapabilityError(ContractError):
    """能力式供给被突破:扩展拿到了它没声明的量。"""
