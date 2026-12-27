#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**八案例物理现象清单** —— 覆盖度机检的底账(机器读)。

★ **为什么是机器读的**:「物理覆盖度」要像「零件覆盖」一样被机检盯着
  ⇒ 现象清单与「已覆盖 / 需新条目 / 需新机制」三者**逐条对账** ⇒
  **缺口不许悄悄变大**(数字变了 ⇒ 红),也不许**悄悄消失**。

★ **三态口径**(每个现象必须落在其中之一):
  - `covered`   : 库里有条目能表达(⇒ `covered_by` 必填**真实存在的条目 id**)
  - `model:<id>`: 需**新模型条目**(⇒ `<id>` 是规格文档里的条目名)
  - `mechanism:<id>`: 需**新机制**(⇒ 机制不是模型,是框架能力的扩展)

★ **粒度与档是两件事**(别混):
  - `grain`: L0 机构级 / L1 尺寸级 / L2 几何级 / L3 接触级 —— **几何要多细才看得见这个现象**
  - `tier` : T1 闭式 / T2 逐帧积分 / T3 外部求解器 —— **怎么算**

用法: python3 tools/package/make_physics_cases.py --write
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(ROOT, "models", "physics-cases.json")


def P(pid, name, state, inputs, outputs, grain, tier, covered_by, gap, note,
       layer=None):
    """一条现象。

    ★ **注意**:参数 `covered_by` / `gap` 只是**生成时的初值** ⇒
      **真源在 `models/physics-coverage.json`**(覆盖台账)⇒
      本脚本只产出**稳定的需求侧**(现象/状态/输入/输出/粒度/档),
      **不产出「现状」** ⇒ 否则每次重生成都会把已实现的覆盖状态抹掉
      (2026-12-17 实测踩过:改完 JSON 又跑生成脚本 ⇒ 覆盖数被抹回 14)。
    """
    return {"id": pid, "name": name, "state": state, "inputs": inputs,
            "outputs": outputs, "grain": grain, "tier": tier,
            "covered_by": covered_by, "gap": gap, "note": note, "layer": layer}


CASES = [
    {
        "id": "sponge_absorption",
        "name": "海绵吸水(人形海绵垫)",
        "why": "用户点名 ⇒ 考察「多孔材料 + 时变材料」的抽象",
        "phenomena": [
            P("capillary_absorption", "毛细吸水(多孔渗流)",
              ["moisture_content"], ["permeability", "saturation_capacity", "humidity"],
              ["absorbed_mass"], "L2", "T2", [], "model:mat.sorption",
              "Darcy 渗流 + 毛细 ⇒ 吃含湿量状态;框架无多孔/相变条目"),
            P("saturation", "饱和(吸水量上限)",
              ["moisture_content"], ["saturation_capacity"], ["moisture_content"],
              "L2", "T2", [], "model:mat.sorption",
              "含湿量到上限 ⇒ 状态量饱和 ⇒ 与第 1 条同条目"),
            P("softening", "软化(含水⇒模量降)",
              ["moisture_content"], ["equivalent_modulus", "moisture_content"],
              ["effective_modulus"], "L2", "T2", [], "model:mat.sorption",
              "★ 材��是**状态相关**的 ⇒ 需要本构随状态变"),
            P("swelling", "湿胀(几何随含水量变)",
              ["moisture_content"], ["swelling_coef"], ["member_geometry"],
              "L2", "T2", [], "mechanism:geometry-evolution",
              "★ 几何随状态变 ⇒ 框架的几何目前**静态** ⇒ 机制缺口"),
            P("hysteresis", "滞回(加载/卸载路径依赖)",
              ["plastic_strain"], ["elastic_modulus", "plastic_modulus"],
              ["contact_force"], "L2", "T2", [], "model:mat.constitutive",
              "★ 路径依赖 ⇒ 需要**状态**(塑性应变)⇒ 线弹性弹簧表达不了"),
            P("abrasive_wear", "磨损(表面材料去除)",
              ["wear_depth"], ["normal_force", "slip_velocity", "hardness"],
              ["wear_volume"], "L2", "T2", [], "model:mat.removal",
              "Archard V̇=k·F·v/H ⇒ 与激光切削/橡皮/轮胎同族"),
            P("tearing", "撕裂(强度极限)",
              [], ["tensile_strength"], ["tear_flag"], "L2", "T1", [],
              "model:mat.constitutive",
              "应力 vs 强度 ⇒ 可用判据表达;但需本构给出应力"),
        ],
    },
    {
        "id": "ship_transit",
        "name": "轮船行驶",
        "why": "考察「流体-刚体耦合」这一整类抽象",
        "phenomena": [
            P("buoyancy", "浮力(阿基米德)",
              [], ["displaced_volume", "fluid_density"], ["buoyant_force"],
              "L1", "T1", [], "model:hyd.buoyancy",
              "★ 流体对刚体的**体力** ⇒ 框架无此类条目(只有气路 0-D)"),
            P("hydrodynamic_drag", "水动力阻力",
              [], ["fluid_density", "drag_coeff", "wetted_area", "speed"],
              ["drag_force"], "L1", "T1", [], "model:hyd.drag",
              "F=½ρCdAv² ⇒ 与气路阻力**不是同一口径**(Cd/密度/面积都不同)"),
            P("propulsion", "推进(推力/功率)",
              ["shaft_omega"], ["screw_pitch", "propeller_efficiency", "shaft_torque"],
              ["thrust"], "L1", "T1", ["mech.motor"], "model:hyd.propulsion",
              "★ 电机有(mech.motor)⇒ 但**推力**是流体-螺旋桨交互 ⇒ 缺"),
            P("steady_speed", "稳态航速(阻力=推力)",
              [], ["thrust", "drag_force"], ["speed"], "L1", "T1", [],
              "model:hyd.drag",
              "是上面两条的组合 ⇒ 不需要新条目 ⇒ 但要能量闭合"),
            P("hull_bending", "船体梁弯曲",
              [], ["hull_stiffness", "wave_load"], ["bending_moment"], "L2", "T2",
              ["mech.spring"], "model:struct.bending",
              "弹簧只能给**单点**挠度 ⇒ 分布梁需 T2"),
            P("roll_pitch", "横摇/纵摇(附加质量+阻尼)",
              ["roll_angle", "roll_rate"], ["added_mass", "damping", "wave_height"],
              ["roll_moment"], "L2", "T2", [], "model:hyd.hydrodynamics",
              "★ 附加质量/阻尼 ⇒ 自由面耦合 ⇒ T3 更诚实"),
            P("wave_motion", "波浪/自由面",
              [], ["wave_height", "wave_period", "water_depth"], ["wave_force"],
              "L2", "T3", [], "model:hyd.waves",
              "★ 自由面 ⇒ 需外部求解器 ⇒ 框架只应**显式拒绝**"),
        ],
    },
    {
        "id": "laser_wood_cutting",
        "name": "激光雕刻机切木板",
        "why": "框架里已有最完整的一台 ⇒ 考察「已建成」的抽象是否经得起复核",
        "phenomena": [
            P("beam_material", "光-材相互作用(刻深/线宽)",
              [], ["beam_power", "feed_rate", "absorbance", "thickness"],
              ["engrave_res", "kerf", "mark_depth"], "L1", "T1",
              ["le.laser_cut", "law.material_energy"], "covered",
              "★ 已覆盖:能量→刻深/线宽/分辨率 ⇒ 各台里最成熟的一条"),
            P("motion_accuracy", "定位精度(进给跟随)",
              ["pos_act"], ["backlash_err", "lost_err", "cal_corr"],
              ["err_abs"], "L1", "T2", ["le.axis_closed_loop"], "covered",
              "★ 已覆盖:六误差分量合成 ⇒ 闭式+逐帧"),
            P("thermal_zone", "热影响区(温升/降额)",
              ["head_temp"], ["laser_power", "duty", "thermal_res"],
              ["head_temp", "beam_power"], "L1", "T2", ["le.laser_heat"], "covered",
              "温升与降额已覆盖;但「热影响区尺寸」未建模"),
            P("material_removal", "材料去除(烧蚀/切屑)",
              ["cut_depth"], ["energy_density", "material_removal_rate"],
              ["cut_depth"], "L2", "T2", [], "model:mat.removal",
              "★ 与橡皮/铅笔/轮胎同族 ⇒ 通用缺口"),
            P("extraction", "排烟/气流带走碎屑",
              ["v"], ["path_flow", "core_heat"], ["temp_rise"], "L1", "T2",
              ["conf.air_flow", "conf.channel", "conf.fan_curve"], "covered",
              "★ 已覆盖:一维平流 + 温升"),
            P("cut_quality", "切割质量(切不断/焦边)",
              [], ["energy_density", "material_threshold"], ["cut_ok"],
              "L1", "T1", ["le.laser_cut"], "covered",
              "能量密度 vs 材料阈值 ⇒ 判据已有"),
        ],
    },
    {
        "id": "tire_rolling",
        "name": "轮胎滚动",
        "why": "考察「柔性体 + 滚动接触」⇒ 框架成员都是刚体的边界",
        "phenomena": [
            P("vertical_stiffness", "垂向刚度(载荷-挠度)",
              [], ["tire_stiffness", "load"], ["deflection"], "L1", "T1",
              ["mech.spring"], "covered",
              "★ 近似覆盖:弹簧给等效刚度 ⇒ 但轮胎是**分布**柔性"),
            P("contact_patch", "接地斑(面接触应力分布)",
              [], ["load", "tire_stiffness", "inflation_pressure"],
              ["contact_pressure"], "L2", "T1", [], "model:contact.area_elastic",
              "★ 框架的 Hertz 是**线接触**;轮胎是**面接触** ⇒ 需 Mindlin/弹簧-阻尼面"),
            P("rolling_resistance", "滚动阻力(形变损耗)",
              [], ["rolling_resistance_coef", "load"], ["rolling_moment"], "L2", "T1",
              [], "model:tire.rolling",
              "★ 滚动阻力不是摩擦,是**形变损耗** ⇒ 需柔性体"),
            P("pure_rolling_vs_slip", "纯滚动 vs 滑移",
              ["slip"], ["contact_state", "target_friction"], ["friction_coeff", "slip"],
              "L1", "T1", ["asm.friction"], "covered",
              "★ 滑移累积已覆盖"),
            P("self_aligning", "回正力矩(自定心)",
              [], ["slip_angle", "cornering_stiffness"], ["aligning_moment"],
              "L2", "T1", [], "model:tire.mechanics",
              "★ 轮胎侧偏力学(Pacejka 类)⇒ 缺"),
            P("lateral_force", "侧偏力(滑移角)",
              [], ["slip_angle", "cornering_stiffness"], ["lateral_force"], "L2", "T1",
              [], "model:tire.mechanics", "与回正力矩同一条目"),
            P("heat_buildup", "滚动温升",
              ["temp"], ["friction_coeff", "normal_force", "cmd_vel"],
              ["temp_rise"], "L1", "T2", ["heat.from_power"], "covered",
              "★ 摩擦生热已覆盖"),
            P("tread_wear", "胎面磨损",
              ["wear_depth"], ["normal_force", "slip_velocity"], ["wear_volume"],
              "L2", "T2", [], "model:mat.removal", "与材料去除同族"),
        ],
    },
    {
        "id": "eraser_rubbing",
        "name": "橡皮擦擦掉笔迹",
        "why": "考察「去除 + 转移」⇒ 摩擦磨损的另一半",
        "phenomena": [
            P("friction", "摩擦(橡皮-纸)",
              ["slip"], ["contact_state", "target_friction"], ["friction_coeff"],
              "L1", "T1", ["asm.friction"], "covered", "★ 已覆盖"),
            P("abrasive_removal", "磨削去除(铅迹被磨掉)",
              ["removed_volume"], ["normal_force", "slip_velocity", "abrasivity"],
              ["removed_volume"], "L2", "T2", [], "model:mat.removal",
              "★ 材料去除族"),
            P("material_transfer", "材料转移(铅粉粘到橡皮上)",
              ["transferred_mass"], ["removed_volume", "adhesion_coef"],
              ["transferred_mass", "friction_coeff"], "L2", "T2", [],
              "model:mat.removal",
              "★ **转移**是去除的另一半 ⇒ 同一族条目"),
            P("debris", "碎屑/粉尘(副产物)",
              [], ["removed_volume"], ["debris_mass"], "L2", "T1", [],
              "model:mat.removal", "副产物 ⇒ 同族条目可带出"),
            P("pressure_control", "压感与手感(人控力)",
              [], ["normal_force", "pad_stiffness"], ["pad_force"], "L1", "T2",
              ["mech.finger_pad"], "covered",
              "接触力有;★ 人手控制力(闭环)未建模"),
        ],
    },
    {
        "id": "pencil_writing",
        "name": "铅笔写字留痕并发声",
        "why": "考察「塑性」+「材料转移」+「声学」三族同时出现",
        "phenomena": [
            P("friction", "摩擦(铅芯-纸)",
              ["slip"], ["contact_state", "target_friction"], ["friction_coeff"],
              "L1", "T1", ["asm.friction"], "covered", "★ 已覆盖"),
            P("plastic_scratch", "塑性划痕(铅芯压出沟槽)",
              ["plastic_strain"], ["normal_force", "yield_stress", "hardening_modulus"],
              ["groove_depth"], "L2", "T2", [], "model:mat.constitutive",
              "★ 框架**只有线弹性** ⇒ 塑性完全缺"),
            P("material_removal", "材料去除(铅被磨下)",
              ["removed_volume"], ["normal_force", "slip_velocity"],
              ["removed_volume"], "L2", "T2", [], "model:mat.removal", "去除族"),
            P("transfer", "石墨转移到纸面",
              ["transferred_mass"], ["removed_volume", "adhesion_coef"],
              ["transferred_mass"], "L2", "T2", [], "model:mat.removal", "转移族"),
            P("sound", "书写声(摩擦激励的振动)",
              [], ["friction_coeff", "slip_velocity", "acoustic_stiffness"],
              ["sound_level"], "L2", "T3", [], "mechanism:acoustics",
              "★ 声学 ⇒ 需模态 ⇒ 框架有 modal 挂载点(T3)⇒ **应显式拒绝并登记**"),
            P("force_feedback", "书写力反馈(手感)",
              [], ["normal_force"], ["felt_force"], "L1", "T2", ["mech.finger_pad"],
              "covered", "接触力可给;人感量化缺"),
        ],
    },
    {
        "id": "aircraft_flight",
        "name": "飞行器(飞机)",
        "why": "★ 用户最早的需求之一(「仿一架真实飞机」——docs/design/agent-library-entry-and-declaration.md §2 的路由示例)"
              " ⇒ 考察升力/阻力/推力与姿态配平 ⇒ 气动与飞控",
        "phenomena": [
            P("aero_lift", "升力",
              [], ["airspeed", "wing_area", "air_density", "lift_coefficient"],
              ["lift_force"], "L2", "T2", [], "model:aero.lift",
              "★ 升力 = ½ρv²·S·C_L;C_L 随迎角/雷诺数变 ⇒ 需风洞/试验数据 ⇒ 只能自写 **L1 代理**并显式标注"),
            P("aero_drag", "气动阻力",
              [], ["airspeed", "drag_area", "air_density", "drag_coefficient"],
              ["drag_force"], "L1", "T1", [], "model:aero.drag",
              "★ 阻力 = ½ρv²·C_D·A ⇒ 闭式可算 ⇒ 但 C_D 只能是**声明的代理值**(目录无实测)"),
            P("aero_thrust", "推进(螺旋桨/喷气)",
              [], ["thrust_power", "airspeed"], ["thrust_force"], "L1", "T2", [], "model:aero.thrust",
              "★ 与水推进同族(`hyd.propulsion` 已登记)⇒ 但**飞行推进**未建模"),
            P("flight_stability", "姿态配平与稳定",
              [], ["attitude", "angular_rate", "moment_arm"], ["control_surrogate"],
              "L2", "T3", [], "mechanism:flight.stability",
              "★ 配平/稳定是**闭环飞控** ⇒ 项目政策不引入外部求解器 ⇒ 显式判不了"),
        ],
    },
    {
        "id": "basketball_bounce",
        "name": "篮球弹起",
        "why": "考察「冲击/互补接触」⇒ D-5 边界;考察柔性体",
        "phenomena": [
            P("ballistic", "抛体运动",
              [], ["launch_velocity", "gravity"], ["position", "velocity"], "L1", "T1",
              ["mech.ballistic"], "covered",
              "★ 已由 `mech.ballistic@1.0`(T1 闭式 · 无阻力)覆盖(2026-12-26 · ADR-0074)"),
            P("impact", "碰撞与恢复系数",
              [], ["impact_velocity", "restitution"], ["rebound_velocity"],
              "L2", "T3", [], "mechanism:impact-solver",
              "★ D-5:冲击/互补接触**明确不支持** ⇒ 框架须**显式判不了**(三态)"),
            P("ball_deformation", "球体扁陷(柔性体)",
              ["compression"], ["ball_stiffness", "inflation_pressure"],
              ["contact_force"], "L2", "T2", [], "model:flex.body",
              "★ 成员本身要有形变 ⇒ 框架成员是刚体(接触层除外)⇒ **最大抽象缺口**"),
            P("damping", "能量损失(黏滞+声+热)",
              ["compression"], ["damping_coef"], ["energy_loss"], "L2", "T2", [],
              "model:flex.body", "与柔性体同一条目"),
            P("bounce_sound", "落地声",
              [], ["impact_velocity"], ["sound_level"], "L2", "T3", [],
              "mechanism:acoustics", "声学族"),
            P("rolling_after", "落地后滚动",
              ["slip"], ["contact_state", "target_friction"], ["friction_coeff"],
              "L1", "T1", ["asm.friction", "mech.revolute"], "covered", "★ 已覆盖"),
        ],
    },
    {
        "id": "droplet_impact",
        "name": "水滴破碎",
        "why": "最难的一个 ⇒ 检验框架能不能**诚实地说自己不行**",
        "phenomena": [
            P("surface_tension", "表面张力成球",
              [], ["surface_tension", "density"], ["droplet_shape"], "L2", "T3", [],
              "model:multiphase.surface",
              "★ 两相流界面张力 ⇒ T3 ⇒ 框架只应显式拒绝"),
            P("wetting", "润湿(接触角)",
              [], ["surface_energy_a", "surface_energy_b"], ["contact_angle"],
              "L2", "T3", [], "model:multiphase.surface", "与上同族"),
            P("spreading", "铺展(毛细数 Ca)",
              [], ["viscosity", "density", "speed", "length"], ["spread_radius"],
              "L2", "T3", [], "model:multiphase.surface", "与上同族"),
            P("fragmentation", "破碎/飞溅(Weber 数)",
              [], ["inertial_force", "surface_tension_force"], ["fragment_count"],
              "L3", "T3", [], "model:multiphase.surface",
              "★ 破碎 ⇒ 需要自由面追踪 ⇒ 明确超出框架"),
            P("evaporation", "蒸发/冷凝",
              ["temp"], ["latent_heat", "humidity_gradient"], ["mass_loss"],
              "L1", "T2", [], "model:mass.sorption",
              "★ 与吸水同族(质量↔相变)⇒ 同一条目"),
        ],
    },
]


def main():
    data = {
        "schema": "simspace-physics-cases/1.0",
        "note": ("★ 八案例物理现象清单(机器读底账 · **需求侧**)⇒ 覆盖度机检 "
                 "tools/validate/check_physics_coverage.py 逐条对账「已覆盖 / 需新条目 / 需新机制」"
                 "⇒ 缺口不许悄悄变大。★ **现状侧在 models/physics-coverage.json**(覆盖台账)⇒ "
                 "两者分开 ⇒ 重生成需求侧不会抹掉已实现的覆盖状态。"
                 "★ grain = 几何粒度(L0–L3);tier = 计算档(T1–T3);layer = 分段抽象层(状态/本构/过程/判据)。"),
        "grain_legend": {"L0": "机构级(什么都不建)", "L1": "尺寸级(齿轮=圆柱)",
                          "L2": "几何级(真齿廓/真外形)", "L3": "接触级(接触力学结果)"},
        "tier_legend": {"T1": "闭式(一步算完)", "T2": "逐帧积分(状态随步推进)",
                         "T3": "需外部求解器(框架只登记 + 显式拒绝)"},
        "cases": CASES,
    }
    # 覆盖状态从**覆盖台账**并入(台账是现状侧的真源;没有台账就留初值)
    cov_path = os.path.join(ROOT, "models", "physics-coverage.json")
    cov = {}
    if os.path.exists(cov_path):
        with open(cov_path, encoding="utf-8") as fh:
            raw = json.load(fh)
        cov = raw.get("phenomena") or {}
    for case in CASES:
        for ph in case["phenomena"]:
            entry = cov.get(ph["id"])
            if entry:
                ph["gap"] = entry.get("gap", ph["gap"])
                ph["covered_by"] = entry.get("covered_by", ph["covered_by"])
                # ★ `partial` 标记与 note 也要带过来(部分覆盖 ⇒ 必须能看出「缺哪一环」)
                if entry.get("partial"):
                    ph["partial"] = True
                if entry.get("note"):
                    ph["note"] = entry["note"]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    n = sum(len(c["phenomena"]) for c in CASES)
    print("已写出 %s(%d 案例 · %d 现象)" % (os.path.relpath(OUT, ROOT), len(CASES), n))


if __name__ == "__main__":
    main()
