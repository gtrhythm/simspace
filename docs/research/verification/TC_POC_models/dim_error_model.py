"""TC PoC 模型 ⑤:量纲错误(应当被**产物检查**抓住)。

本例故意把 `permeability` 写成 `m^2/s`(正确)与另一个模型里写成 `mol/s`(错误)。
这里写一个**错的**:面积写成了 `"0.25 kg"`。

预期:`verification_regime = failed`,诊断 `L2:DIM_MISMATCH`。
⇒ 注意:即便程序是"认证子集内"的,**产物**检查仍会拦住它 ——
   这正是"程序不检查、产物检查也要在"的分工。
"""


def build(ctx):
    ctx.space["gravity"] = [0.0, 0.0, 0.0]
    ctx.define_type(
        "mass_flow",
        ports={"species_flux": "mol/s"},
        params={"permeability": "m^2/s", "area": "m^2"},
        arity=(2,),
    )

    @ctx.behavior("mass_flow")
    def mass_flow(local):
        return {"species_flux": 0.0}

    ctx.entity("feed", mass=100.0, y0=0.0, kind="body")
    ctx.entity("permeate", mass=100.0, y0=0.0, kind="body")
    ctx.relation("permeation", type="mass_flow", between=["feed", "permeate"],
                 params={"permeability": "3.2e-3 m^2/s", "area": "0.25 kg"})  # ← 错:面积是质量

    ctx.predicate("recovery_ok", "permeation.species_flux > 1e-4",
                  depends_on=["permeation"])
    return ctx.spec()
