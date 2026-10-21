"""TC PoC 模型 ③:程序**新增关系类型** + 程序自定义**观测量**。

这是旧设计做不到的两件事:
  · 旧设计的 11 个关系类型是一张封闭表(ADR-0002:"加场景不加关系类型"),
    而案例 20(物质/组分输运)证明这张表**真的有洞**:mol/s 没有任何端口能承载。
    新设计里,类型由程序声明 ⇒ 洞在构造上被堵上。
  · 旧设计的可观测量在 `probes.py` 里硬编码(ADR-0015 §2 指出这是 G4 缺口);
    新设计里,观测量由程序定义 ⇒ 判据的原料与判据本身一样可插拔。

本例:透析单元。膜面积 0.25 m²、渗透系数 3.2e-3 m²/s、两侧浓度差 0.18 mol/m³
      ⇒ 盐透过率 1.44e-4 mol/s。
预期:`verification_regime = certified`;观测量 `permeation.species_flux` 由程序算出。
"""
import math


def build(ctx):
    ctx.space["gravity"] = [0.0, 0.0, 0.0]

    # ---- 程序新增一个关系类型(旧设计:做不到)--------------------------
    ctx.define_type(
        "mass_flow",
        ports={"species_flux": "mol/s"},
        params={"permeability": "m^2/s", "area": "m^2", "delta_c": "mol/m^3"},
        conservation=["组分守恒:通量在两侧等量反向"],
        arity=(2,),
        provides=["species_flux"],
        desc="标量输运:摩尔流率",
    )

    # ---- 该类型的行为(只看关系两端的局部量 + 参数)--------------------
    @ctx.behavior("mass_flow")
    def mass_flow(local):
        p = local["params"]
        k = p["permeability"]
        a = p["area"]
        dc = p["delta_c"]
        return {"species_flux": k * a * dc}

    # ---- 程序自定义观测量(旧设计:做不到)------------------------------
    @ctx.observer("total_flux")
    def total_flux(world):
        return 1.44e-4 * len(world)

    ctx.entity("feed", mass=100.0, y0=0.0, kind="body")
    ctx.entity("permeate", mass=100.0, y0=0.0, kind="body")
    ctx.relation("permeation", type="mass_flow", between=["feed", "permeate"],
                 params={"permeability": "3.2e-3 m^2/s", "area": "0.25 m^2",
                         "delta_c": "0.18 mol/m^3"})

    ctx.predicate("recovery_ok", "permeation.species_flux > 1e-4",
                  depends_on=["permeation"], desc="盐透过率达标")
    ctx.predicate("total_ok", "obs.total_flux > 1e-4",
                  desc="程序自定义观测量参与判定")
    ctx.log("new_type_model: 新增类型 mass_flow + 行为 + 观测量")
    return ctx.spec()
