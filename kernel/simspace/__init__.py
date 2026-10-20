"""SimSpace —— 面向 Agent 调度的多保真仿真运行时。

模块分层(像编译器):
    ir        模型文档(稳定契约)
    units     量纲与单位系统
    registry  关系类型/实现注册表
    verify    L1 结构 / L2 接口与量纲 / L3 静态物理可行性
    select    目标导向的实现选择(保真度阶梯)
    lower     降级到引擎可执行程序
    engine    内置求解器
    probes    可观测量提取
    certificate 断言引擎 + 证据化证书
    run       编排(plan / run)
    api       HTTP 接口
"""
from .ir import Model, load_model, load_model_file
from .units import Quantity, parse_quantity, parse_unit, dim_str
from .verify import verify, Diagnostic
from .select import build_plan
from .lower import lower
from .run import plan_document, run_document
from .certificate import Certificate, parse_assertion, evaluate_assertion

__version__ = "0.1.0"

__all__ = [
    "Model", "load_model", "load_model_file",
    "Quantity", "parse_quantity", "parse_unit", "dim_str",
    "verify", "Diagnostic", "build_plan", "lower",
    "plan_document", "run_document",
    "Certificate", "parse_assertion", "evaluate_assertion",
    "__version__",
]
