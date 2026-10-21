"""TC PoC 模型 ②:**程序生成的大模型**。

旧设计里,模型的规模上限是"人手写得完"—— 一份 JSON 里写 5 万个实体是不现实的,
所以旧设计只能靠 `library`+`uses` 手工造一套宏系统(A3),而且那套宏系统本身也是封闭的。

新设计里,模型是程序 ⇒ 规模只受**内存与预算**限制,不受"人手"限制。
本例生成 5 万个实体(手工写 5 万条 JSON 不可能),并把 10 万个质点交给观测程序。

预期:`verification_regime = certified`;`spec_stats.entities` 很大。
"""
import math


def build(ctx):
    ctx.space["gravity"] = [0.0, -9.80665, 0.0]
    n = 50000
    for i in range(n):
        ctx.entity(f"node_{i}", mass=1.0 + (i % 7) * 0.5, y0=float(i % 100), kind="body")
    ctx.predicate("scale_ok", "entity_count > 1000", desc="模型规模确实很大")
    ctx.predicate("drop_ok", "max_drop < 6.0", desc="下落判据仍然成立")
    ctx.log(f"big_model: 生成了 {n} 个实体")
    return ctx.spec()
