"""TC PoC 模型 ①:认证子集内的普通模型(自由落体 + 判据)。

预期:`verification_regime = certified`(程序在认证子集内,产物 Spec 通过全部检查)。
"""


def build(ctx):
    ctx.space["gravity"] = [0.0, -9.80665, 0.0]
    ctx.entity("block_a", mass=2.0, y0=10.0, kind="body")
    ctx.entity("block_b", mass=5.0, y0=10.0, kind="body")
    ctx.entity("block_c", mass=1.0, y0=4.0, kind="body")

    ctx.predicate("drop_ok", "max_drop < 6.0", desc="1 秒内最大下落不超过 6 m")
    ctx.predicate("light_ok", "max_drop < 4.0", desc="阈值很紧 ⇒ 应当 FAIL")

    ctx.log("simple_model: 3 个实体,2 条谓词")
    return ctx.spec()
