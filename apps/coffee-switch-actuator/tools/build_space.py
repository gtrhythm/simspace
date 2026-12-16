#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成「咖啡机开关执行器」的空间定义与方案变体(v2 · 按需求方新几何重写)。

> **一句话**:这一份脚本是**参数真源的生成器** —— 空间定义(`space/cs-actuator.json`)
> 与全部方案变体(`variants/*.json`)都由它生成 ⇒ 改一个数字,定义与变体一起改。
>
> 框架约定(照抄 `apps/laser-engraver` 的做法):
> · **属性 = 装配与选型**(不变的),**变量 = 状态**(会变的);一行覆盖 = 换一台机器。
> · **每个真实零件 = 一个成员**;跨成员的影响挂在**成员对**上。
> · 量纲词表只有 `m kg s K N J W Pa` + 复合表达式 ⇒ **安培 / 伏 / 欧姆 / 弧度 / 牛顿米**
>   一律按**无量纲**(`dim: null`),单位在 `MODEL.md` 与本脚本的注释里注明。
>
> 用法:
>     python3 tools/build_space.py            # 生成 space/ 与 variants/
>     python3 tools/build_space.py --check    # 只检查是否与现有文件一致(不写)
"""

from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SPACE_DIR = os.path.join(APP, "space")
VAR_DIR = os.path.join(APP, "variants")

SRC = {"id": "coffee-switch-actuator.cs-v1", "version": "2.0"}

def _member_asset_map():
    """member_id → assets/meshes/<part_id>.mesh.json(经 catalog/visual-map.json 的 part→member 映射)。
    ★ 资产文件名用 part_id,成员名用 member_id ⇒ 必须经视觉绑定表换算(不猜、不发明映射)。"""
    import os as _os
    app_dir = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    vm_path = _os.path.join(app_dir, "catalog", "visual-map.json")
    out = {}
    try:
        with open(vm_path, encoding="utf-8") as fh:
            vm = json.load(fh)
    except Exception:
        return out
    for part in vm.get("parts", []):
        mid = part.get("member_id")
        pid = part.get("part_id")
        if not mid or not pid or mid in out:
            continue
        rel = f"assets/meshes/{pid}.mesh.json"
        if _os.path.isfile(_os.path.join(app_dir, rel)):
            out[mid] = rel
    return out


_ASSET_MESH = _member_asset_map()


# ---------------------------------------------------------------------------
# 成员(每个真实零件 = 一个成员)
#
#   drive   驱动总成:电机 + 减速 + 传动(同步带/丝杠/齿条/曲柄)+ 滑块(横杆)+ 弹性压指
#   machine 咖啡机 + 它的拨杆开关(波形面)—— 被作用对象
#   bracket 支架(夹在机身上,靠胶垫隔漆)
#   ble     蓝牙模块
#   power   供电(适配器 + 降压)
#
# 对(跨成员的影响):
#   drive_machine   执行器 × 机器 —— 波形面跟随、越峰翻档、堵转保护
#   bracket_machine 支架 × 机器 —— 胶垫变形、漆面压强、夹持是否够
#   ble_power       蓝牙 × 供电 —— 指令延迟、能耗、续航
# ---------------------------------------------------------------------------

MEMBERS = [
    {
        "id": "drive",
        "groups": ["drive"],
        "attrs": {
            "part_role": ("drive", None),
            # —— ★ 挂接树绑定(f-assembly-spec §8 · P5):offset = 父包络中心 → 子包络中心(米)——
            "geometry.placement": ({"parent": "bracket", "frame": "mount", "offset": [-0.005, -0.0035, 0.02]}, None),  # 滑架导轨关系:挂在 bracket 包络区间(非面贴合)
            # —— ★ 几何(只读属性 · SP-41 · visual-binding-spec §2.1)——
            #    尺寸 = 本成员装配体的外包围盒(米);真源 docs/layout-and-fixture.md(尺寸权威)
            #    + tools/gen_cad.py PARTS 表;逐数值来历写进 geom_note;source 全体成员统一
            #    (框架硬约束 SOURCE_MISMATCH:同名量来源必须全局一致)。
            "geom_shape": ("box", None),
            "geom_size_x": (0.030, "m"),        # X15..45 滑架宽度档(§5.3.2)
            "geom_size_y": (0.313, "m"),        # 导轨 Y-20..215(D15/D16)+ 电机 Y225..293(§4.2)
            "geom_size_z": (0.050, "m"),        # 电机板 Z40..90 高度档(§4.2);高度栈 §3.3
            "geom_note": ("滑架/导轨/电机总成外包围盒:导轨 MGN12H 有效长 235 + 越前缘 20(D15/D16);"
                          "滑架 40 mm 长、Z51..76.5(D12/§3.3);横杆下表面高出波形面 45(D11);"
                          "压指本体 30/35/40 三档(§5.3.2);电机 Pololu 37D Ø37×68(§4.2)。"
                          "逐件拆解见 catalog/visual-map.json(parts 段,来源 catalog/parts-*)。", None),
            # —— 传动 ——
            "mech": ("belt", None),             # belt | rack | screw | crank | sector | tongue
            "gear_ratio": (30.0, None),         # 减速比 i
            "eta_gear": (0.80, None),           # 减速箱效率
            "eta_mech": (0.70, None),           # 传动效率
            "rpm_free": (200.0, None),          # 空载输出转速(rpm)
            "tau_stall_out": (0.55, None),      # 减速后堵转力矩(N·m)
            "pulley_r": (0.0051, "m"),          # 同步带轮节圆半径(GT2 16T ⇒ 32 mm/rev)
            "pitch_r": (0.008, "m"),            # 齿条齿轮的小齿轮节圆半径(50 mm/rev)
            "lead": (0.008, "m/rev"),           # 丝杠导程(T8)
            "crank_r": (0.008, "m"),            # 曲柄半径
            "tongue_r": (0.010, "m"),           # 弹性指拨转臂半径
            "stroke": (0.030, "m"),             # 滑块(横杆)的**总**行程(谷底向两侧各一半)
            # —— 弹性压指:柔顺 + 机械限力 ——
            "spring_k": (4000.0, "N/m"),        # 压指/指垫的刚度
            "preload": (1.5, "N"),              # 预压(维持接触的最小力)
            "spring_travel_max": (0.002, "m"),  # 限动簧压缩上限 ⇒ 机械封顶 9.5 N
            "park_lift": (0.001, "m"),          # ★ 复位时压指被抬起的量(>0 ⇒ 残余力 0)
            "clearance": (0.0005, "m"),         # 谷底两侧的净空
            # —— 电机与电气 ——
            # ★ G-10(2026-12-12):`k_t`(0.0125 N·m/A,电机侧常数)已删除 —— 它与输出侧
            #   (tau_stall_out=0.55 / i_stall=1.2 ⇒ 输出侧 k_t=0.458)不自洽,历史遗留;
            #   实现一直用的是输出侧自洽值 k_t_out = tau_stall_out / i_stall(与 budget.py 同口径)。
            "v_nom": (9.0, None),               # V
            "r_arm": (7.5, None),               # 电枢电阻 Ω
            "i_stall": (1.2, None),             # 堵转电流 A
            "i_free": (0.12, None),             # 空载电流 A
            "i_limit": (0.60, None),            # 软件限流 = 力旋钮(第一层)
            "inertia": (2.0e-4, None),         # 折算到输出轴的转动惯量 kg·m²
            "motor_kind": ("dc", None),         # dc | stepper | servo
            "self_lock": (0.0, None),           # 1 = 断电自锁
            # —— 指令(装载期覆盖 ⇒ 一个变体 = 一次动作)——
            "cmd_target": (1.0, None),          # 1 = 开(往机器外/前) · -1 = 关(往机器内/后) · 0 = 复位
            # —— ★ 三层"可调"(需求方:"波形几何应该做成可调")——
            "adj_travel": (0.012, "m"),         # 导轨端挡可调范围(⇒ 三个位置硬件可调)
            "force_tier": (1.0, None),          # 机械限位块档位(1=轻 2=中 3=重)
        },
        "vars": {
            # —— 对级量(drive_machine)——
            "carriage_pos": ("m", 0.0),         # 滑块位置(0 = 谷底 = 复位位)
            "contact_force": ("N", 0.0),        # 压指与波形面之间的横向力
            "switch_state": (None, 0.0),       # 0 = 开位 · 1 = 关位
            "flip_margin": (None, 0.0),        # 判据:1 = 成功越峰
            "peak_force": ("N", 0.0),
            "residual_force": ("N", 0.0),
            "stall_flag": (None, 0.0),
            "action_time": ("s", 0.0),
            "damage_risk": (None, 0.0),         # 峰值力 / 断裂力
            "phase": (None, 0.0),              # 0 待命 · 1 动作中 · 2 完成 · 3 堵转保护
            "motor_i": (None, 0.0),
            "motor_omega": (None, 0.0),
            # —— 派生量(行为算完写出来,判据直接读)——
            "stroke_needed": ("m", 0.0),
            "stroke_available": ("m", 0.0),
            # ★ task-55(2026-12-12)口径统一:判据 stroke_ok 的基准量。
            #   budget.py 的 stroke_ok = "需要的行程 ≤ 有的行程"(两侧量比较);
            #   框架判据只能"单量 vs 常数" ⇒ 用派生量 slack = available − needed 判 ≥ 0,同义。
            "stroke_slack": ("m", 0.0),
            "f_cap": ("N", 0.0),
            "force_margin": (None, 0.0),
            # ★ task-55(2026-12-12)口径拆分:最坏脱扣阻力下的出力余量(**比值**,无量纲)
            #   = (f_cap − detent_force_max)/detent_force_max(与 budget.py:430 同量同单位同口径)
            "force_margin_worst": (None, 0.0),
            "i_limit_set": (None, 0.0),
            # ★ task-55(2026-12-12)口径统一:判据 i_limit_ok 的基准量(无量纲比值)。
            #   budget.py 的 C10 = "反解限流电流 ≥ 1.1×空载电流";框架判据只能"单量 vs 常数",
            #   而 1.1×i_free 随电机种类变 ⇒ 用比值 ratio = i_limit_set/(1.1×i_free) 判 ≥ 1,同义。
            "i_limit_ratio": (None, 0.0),
        },
        "owner_pair": ("drive", "machine", "drive_machine"),
    },
    {
        "id": "machine",
        "groups": ["machine"],
        "attrs": {
            "part_role": ("machine", None),
            # —— ★ 几何(只读 · 同 drive 口径;机身高度是占位,待实测)——
            "geom_shape": ("box", None),
            "geom_size_x": (0.300, "m"),        # D2 宽度占位 300(待实测,只影响画图)
            "geom_size_y": (0.300, "m"),        # D1 纵深 300
            "geom_size_z": (0.300, "m"),        # 机身高度占位 300(布局稿坐标系只定顶面 z=0)
            "geom_note": ("咖啡机机身 + 顶面波动开关:开关孔离前缘 25/离左缘 30(D3/D4),孔 21×13(D5),"
                          "波形面高出顶面 6(D6)、峰距 8~10(D8)、峰谷差 2(D9);纵深 300(D1),"
                          "宽度 300 为占位待实测(D2)。", None),
            # —— 波形面(拨杆开关的活动面)——
            "span": (0.018, "m"),               # 两个翻档峰之间的间距(标称;需求方给 15–20 mm)
            "span_max": (0.020, "m"),           # ★ 行程预算按**最坏**跨度算(可调设计 ⇒ 必须吃下上限)
            "detent_force": (3.5, "N"),         # 越峰所需的横向力(标称;需求方给 3–8 N)
            "detent_force_max": (8.0, "N"),     # ★ 最坏脱扣阻力 ⇒ 力窗口的下限按它取
            "peak_width": (0.002, "m"),         # 峰的宽度(力在这里爬升)
            "slope_force": (0.5, "N"),          # 斜面/谷底的阻力(≈ 弹簧预压)
            "overrun": (0.001, "m"),            # 越峰余量
            "force_break": (20.0, "N"),         # 开关机构能承受的最大力【假设:待实测】
            # —— 布局(需求方给的真实尺寸)——
            "offset_front": (0.025, "m"),       # 开关离顶面前缘
            "offset_left": (0.030, "m"),        # 开关离顶面左缘
            "bar_height": (0.045, "m"),         # 横杆(滑块)离开关面的高度
            "machine_depth": (0.300, "m"),      # 咖啡机纵深
            "keepout_front": (0.100, "m"),      # 前侧留空区(不放太多东西)
            # —— 制造/安装误差 ——
            "misfit_dx": (0.0015, "m"),
            "misfit_dz": (0.0020, "m"),
            "misfit_tilt": (0.05, None),
            "surface_paint": (1.0, None),
            # ★ G-8(2026-12-12)—— 故障注入**输入位**(ADR-0059 `kind:"input"`):外部给定、
            #   只读、不进依赖图 ⇒ 运行期可触发"开关卡死"(⑧堵转保护 / ⑨超时两道闸)。
            #   0 = 正常 · ≥0.5 = 卡死(实现口径与 budget.py --jam 同式:脱扣阻力 → 1e6 N)。
            "switch_jammed": (0.0, None, "input"),
        },
        "vars": {},
    },
    {
        "id": "bracket",
        "groups": ["support"],
        "attrs": {
            "part_role": ("bracket", None),
            # —— ★ 挂接树绑定(f-assembly-spec §8 · P5):offset = 父包络中心 → 子包络中心(米)——
            "geometry.placement": ({"parent": "machine", "frame": "flush+z:0", "offset": [-0.115, -0.01, 0.195]}, None),  # 底面贴 machine 顶面:|195|−45−150=0(贴合间隙 0)
            # —— ★ 几何(只读 · 同 drive 口径)——
            "geom_shape": ("box", None),
            "geom_size_x": (0.070, "m"),        # 底座 X0..45 + 电机板 X0..70(§4.2)
            "geom_size_y": (0.320, "m"),        # ★ P4b 修正:悬臂 Y-20..215(§3.3)∪ 脊/电路仓 Y..300 ⇒ [-20,300]
            "geom_size_z": (0.090, "m"),        # ★ P4b 修正:电机板顶 90(§4.2)是最高点(立柱顶 67.5/悬臂 87.5 之上)
            "geom_note": ("夹持脊(铝 6061 3 mm,X0..45 / Y100..300,§5.3.2)+ 立柱/悬臂(铝方管 20×20×2,"
                          "Z0..67.5 / 悬臂 Y-20..215 到 Z87.5,§3.3)+ 电机板(Z40..90,§4.2)+ 电路仓(X5..45,"
                          "Y250..295,Z5..45);落点全在后侧,前 100 mm 留空(D17)。"
                          "★ 包围盒 = 全部装配件的并集(P4b 对齐修正:y 含悬臂前伸、z 含电机板顶)。", None),
            "pad_count": (2.0, None),
            "pad_k": (60.0, "N/m"),             # 单个胶垫的刚度(软硅胶)
            "pad_area": (1.5e-4, "m^2"),        # 单个胶垫的承压面积
            "clamp_force": (12.0, "N"),         # 夹持力(制造方案默认 12 N ⇒ 胶垫压强 0.04 MPa;硬上限 15 N)
            "geom_stop": (1.0, None),          # ★ 有没有**几何限位**(后缘挂钩 + 左缘挂扣)=1 有
            "grip_need_residual": (2.5, "N"),  # 有几何限位时,摩擦只需兜住残余反力
            "paint_press_limit": (2.0e5, "Pa"), # 漆面允许的压强
            "mu": (0.8, None),                  # 胶垫与漆面之间的摩擦系数
            "grip_need": (11.4, "N"),           # 夹持必须能抗住的最大反力(= 机械上限 9.5 N × 1.2)
            "adj_x": (0.006, "m"),              # 横向可调范围
            "adj_z": (0.008, "m"),              # 高度可调范围
            "self_weight": (0.49, "kg"),       # 结构自重(夹持靠摩擦 ⇒ 自重是助力)
        },
        "vars": {
            "pad_deflect": ("m", 0.0),
            "pad_force": ("N", 0.0),
            "pad_press": ("Pa", 0.0),
            "grip_margin": (None, 1.0),
        },
        "owner_pair": ("bracket", "machine", "bracket_machine"),
    },
    {
        "id": "camera",
        "groups": ["sensing"],
        "attrs": {
            "part_role": ("camera", None),
            # —— ★ 挂接树绑定(f-assembly-spec §8 · P5):offset = 父包络中心 → 子包络中心(米)——
            "geometry.placement": ({"parent": "bracket", "frame": "mount", "offset": [-0.005, -0.175, 0.0525]}, None),  # 装在悬臂前端(盒距 0,非面贴合)
            # —— ★ 渲染向参数(SP-43 · visual-binding-spec §2.2:相机是成员,参数只带渲染向)——
            #    本空间没有物理函数读相机量(cs-v1 无视觉闭环)⇒ 全部安全。
            "resolution_x_px": (1600.0, None),  # 分辨率(像素)
            "resolution_y_px": (1200.0, None),
            "pixel_size_um": (2.2, None),       # 像素尺寸(µm)
            "lens_focal_len": (0.012, "m"),     # 镜头焦距
            "work_distance": (0.11, "m"),       # ★ P4b:装在悬臂前端上方 ⇒ 到开关工作区 ≈ 110 mm
            # —— ★ 几何(只读;与其它成员同一口径)——
            "geom_shape": ("box", None),
            "geom_size_x": (0.04, "m"),
            "geom_size_y": (0.03, "m"),
            "geom_size_z": (0.02, "m"),
            "geom_note": ("相机本体 40×30×20 mm(工程估算,目录只给传感器与镜头参数);"
                          "★ P4b 归位:装在悬臂前端顶面(arm 顶 87.5,前端 Y-20),俯拍开关工作区。", None),
        },
        "vars": {},
    },
    {
        "id": "ble",
        "groups": ["comms"],
        "attrs": {
            "part_role": ("ble", None),
            # —— ★ 挂接树绑定(f-assembly-spec §8 · P5):offset = 父包络中心 → 子包络中心(米)——
            "geometry.placement": ({"parent": "machine", "frame": "flush+z:45", "offset": [-0.125, 0.1225, 0.1965]}, None),  # 载板内嵌于 bracket 电路仓 ⇒ 挂 machine 的边如实声明间隙:|196.5|−1.5−150=45 mm(非贴合边)
            # —— ★ 几何(只读;PCB 外形为典型占位,以实际模组载板为准)——
            "geom_shape": ("box", None),
            "geom_size_x": (0.018, "m"),
            "geom_size_y": (0.036, "m"),
            "geom_size_z": (0.003, "m"),
            "geom_note": ("ESP32-C3-MINI 载板外形占位 18×36×3 mm(载板本体,含模组 + 背面驱动/采样电路;"
                          "装在 bracket 的电路仓内,见 parts-electronics.json esp32-c3-mini-1)。", None),
            "protocol": ("ble", None),          # ble(低功耗蓝牙) | bredr(经典蓝牙)
            "conn_interval_ms": (30.0, None),
            # ★ `kind: "input"`(ADR-0059)—— **输入源**:外部给定、不是任何行为算出来的量
            #   ⇒ 只读 · 不需要写者 · 能进读集 · 不参与依赖图。
            #   这里给的是**手机 App 侧的延迟假设**(不是蓝牙模块的规格)⇒ 是使用假设。
            "app_latency_ms": (120.0, None, "input"),
            "i_active": (0.015, None),
            "i_sleep": (2.0e-5, None),
            "v_logical": (3.3, None),
        },
        "vars": {
            "latency": ("s", 0.0),
        },
        "owner_pair": ("ble", "power", "ble_power"),
    },
    {
        "id": "power",
        "groups": ["power"],
        "attrs": {
            "part_role": ("power", None),
            # —— ★ 挂接树绑定(f-assembly-spec §8 · P5):offset = 父包络中心 → 子包络中心(米)——
            "geometry.placement": ({"parent": "machine", "frame": "flush+z:0", "offset": [0.0, 0.1, 0.165]}, None),  # 底面坐 machine 顶面:|165|−15−150=0(贴合间隙 0)
            # —— ★ 几何(只读;适配器外壳为典型占位)——
            "geom_shape": ("box", None),
            "geom_size_x": (0.055, "m"),
            "geom_size_y": (0.045, "m"),
            "geom_size_z": (0.030, "m"),
            "geom_note": ("9 V/2 A 适配器外壳典型占位 55×45×30 mm(外接件,不在机身上;"
                          "Buck 3.3 V 在电路仓,见 parts-electronics.json power 组)。", None),
            "v_in": (9.0, None),
            "v_motor": (9.0, None),
            "v_logic": (3.3, None),
            "capacity_ah": (2.0, None),
            "converter_eff": (0.85, None),
            "i_run": (0.45, None),
            "t_action": (0.6, "s"),
            # ★ `kind: "input"`(ADR-0059)—— **使用强度假设**(每天拨几次)⇒ 外部给定。
            "actions_per_day": (12.0, None, "input"),
        },
        # ★ 这三个量是**对级量**(owner = ble_power)⇒ 它们同时用到 `ble` 的 i_sleep 与
        #   `power` 的 i_run/t_action/capacity_ah ⇒ 跨成员 ⇒ 必须挂在**对**上(不是 `power` 的成员级量)。
        #   MODEL.md §1.2 / §8.1。
        "vars": {
            "energy_action": ("J", 0.0),
            "avg_current": (None, 0.0),
            "battery_days": (None, 0.0),
        },
        "owner_pair": ("ble", "power", "ble_power"),
    },
]

# ---------------------------------------------------------------------------
# ★ 2026-12-09 补仿真的 10 个「自制件」成员（压指 3 档 + 座/凸轮/限位块/电机座）
#
#   铁律：**几何 / 材料 / 质量一律从 catalog 真源读**，仓库里不留第二份尺寸：
#     · 几何 = `catalog/parts-made.json` 的 `files[0]` 指向的**几何文件**
#              （包围盒与体积取 `media/cad-report.json` 的**实测记录**）
#     · 材料 = 同一条目的 `material`；密度 = `catalog/parts-mechanics.json`
#              的 `material-pa-cf-filament.key_specs.density_kg_per_m3`
#     · 体积 = cad-report.json 的 `volume_mm3`（网格实测，不是估算）
#   ⇒ 改 STL / catalog ⇒ 重跑本脚本即跟随；**没有"手填尺寸"的入口**。
#
#   本块只登记**归属（part_role / groups）与挂接位置**（挂接位置是装配决策，
#   与既有成员的 `geometry.placement` 同一性质）；**尺寸与质量一个字都不写死**。
# ---------------------------------------------------------------------------

PARTS_MADE_PATH = os.path.join(APP, "catalog", "parts-made.json")
CAD_REPORT_PATH = os.path.join(APP, "media", "cad-report.json")
PARTS_MECHANICS_PATH = os.path.join(APP, "catalog", "parts-mechanics.json")

# ★ catalog 的**内容版本**(不是构建戳)—— 见 `_parts_made_index()` 的说明:
#   · CATALOG_AS_OF:内容自哪一天起未变(建空间时 catalog 的内容 as-of 日期);
#   · CATALOG_CONTENT_SHA256:内容哈希(**不含构建戳**)⇒ 内容变了就报错,不许悄悄说谎。
#   ★ 为什么必须这样:`catalog/parts-made.json` 的 `updated` 与每条目的 `source_checked`
#     都是 **CAD 生成器的构建戳**(`apps/coffee-switch-actuator/tools/gen_cad.py`:
#     `STAMP = datetime.date.today().isoformat()`)⇒ 每跑一次 `gen_cad.py` 就变成当天
#     ⇒ 拿它当版本号 ⇒ **空间定义每天漂移**。
#   ⇒ 版本串钉在**内容版本**上,内容用**哈希**自检:重跑 `gen_cad.py`(只改构建戳)⇒ 哈希不变
#     ⇒ 不漂移;真改了内容 ⇒ 直接报错(要求更新版本戳并重建空间)。
#   (做法照抄 `apps/telehand/tools/build_space.py` 的 `CATALOG_AS_OF` + `CATALOG_CONTENT_SHA256`。)
CATALOG_AS_OF = "2026-11-24"
CATALOG_CONTENT_SHA256 = "5f752d8d2e7b5904c8d30581f18268afaf9ee3a06ba03a72167d629e6651adfb"

# ★ 同理:`media/cad-report.json` 的 `summary.frozen_at` 也是构建戳 ⇒ 几何/体积的**内容**钉哈希。
CAD_REPORT_AS_OF = "2026-12-10"
CAD_REPORT_CONTENT_SHA256 = "224e628e3088ef64d431e71d1c7846d47dc9436d01ec65fdfd5f0095e9f02b98"

# 自制件成员表：成员 ←→ 件(catalog 条目) + 归属 + 挂接位置 + 说明模板。
MADE_PART_MEMBERS = [
    {
        "member": "finger_30",
        "part": "made-finger-30",
        "part_role": "press_finger",
        "groups": ["drive"],
        "parent": "drive",
        "frame": "mount",
        "offset": [0.0, -0.1115, -0.0395],
        "note": (
            "压指本体 L=30 mm(FDM PA-CF;12×12 截面 + 4 条纵向加强筋,布局稿 §7.2 要求 I_x=1748 mm⁴):"
            "STL {FILE} 包围盒 {W}×{H}×{D} mm(cad-report.json 体积 {VOL} mm³ ⇒ ρ={RHO} kg/m³ ⇒ {MASS} g);"
            "★ 装在压指座下方、随滑架运动(基准位=谷底 Y=25;指垫底 z=10.5 = 拨杆顶 10 + clearance 0.5);"
            "★ 三档(30/35/40)是**互斥换档件**:同座同位、长度不同 ⇒ 适配不同开关高度;"
            "仿真侧为包络盒(柱塞/弹簧腔未建模);"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {FILE})"
        ),
    },
    {
        "member": "finger_35",
        "part": "made-finger-35",
        "part_role": "press_finger",
        "groups": ["drive"],
        "parent": "drive",
        "frame": "mount",
        "offset": [0.0, -0.1115, -0.037],
        "note": (
            "压指本体 L=35 mm(FDM PA-CF):STL {FILE} 包围盒 {W}×{H}×{D} mm"
            "(cad-report.json 体积 {VOL} mm³ ⇒ ρ={RHO} kg/m³ ⇒ {MASS} g);"
            "★ 与 finger_30 同座同位(基准位谷底 Y=25,指垫底 z=10.5),仅本体长度不同 "
            "⇒ 换档件(总长 45 = 座 10 + 本体 35);★ 仿真侧为包络盒;"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {FILE})"
        ),
    },
    {
        "member": "finger_40",
        "part": "made-finger-40",
        "part_role": "press_finger",
        "groups": ["drive"],
        "parent": "drive",
        "frame": "mount",
        "offset": [0.0, -0.1115, -0.0345],
        "note": (
            "压指本体 L=40 mm(FDM PA-CF):STL {FILE} 包围盒 {W}×{H}×{D} mm"
            "(cad-report.json 体积 {VOL} mm³ ⇒ ρ={RHO} kg/m³ ⇒ {MASS} g);"
            "★ 与 finger_30 同座同位(基准位谷底 Y=25,指垫底 z=10.5),仅本体长度不同 "
            "⇒ 换档件(总长 50 = 座 10 + 本体 40);★ 仿真侧为包络盒;"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {FILE})"
        ),
    },
    {
        "member": "finger_seat",
        "part": "made-finger-seat",
        "part_role": "finger_seat",
        "groups": ["drive"],
        "parent": "drive",
        "frame": "mount",
        "offset": [0.0, -0.1115, -0.0195],
        "note": (
            "压指座(带 M8×1 预压螺纹座 + 2×M4 压紧孔/6×14 腰形孔对中 ±3 mm):"
            "STL {FILE} 包围盒 {W}×{H}×{D} mm(cad-report.json 体积 {VOL} mm³ ⇒ ρ={RHO} kg/m³ ⇒ {MASS} g);"
            "★ 装在滑架下表面、横杆之下(机器系 z∈[40.5,50.5],X=30 居中,Y=25);"
            "★ 仿真侧为包络盒(螺纹座/腰形孔未建模);"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {FILE})"
        ),
    },
    {
        "member": "lateral_seat",
        "part": "made-lateral-seat",
        "part_role": "lateral_seat",
        "groups": ["drive"],
        "parent": "finger_seat",
        "frame": "mount",
        "offset": [0.0, 0.0, -0.012],
        "note": (
            "侧向弹性座(2 mm 机械限位滑柱;套在压指 Ø8 轴上,2 mm 让位腔 + 硬限位台阶 "
            "⇒ 横向力封顶 1.5+4×2=9.5 N,布局稿 D23):"
            "STL {FILE} 包围盒 {W}×{H}×{D} mm(cad-report.json 体积 {VOL} mm³ ⇒ ρ={RHO} kg/m³ ⇒ {MASS} g);"
            "★ 装在压指座下方(机器系 z∈[26.5,40.5],X=30,Y=25)⇒ 挂接在 finger_seat 之下;"
            "★ 仿真侧为包络盒;"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {FILE})"
        ),
    },
    {
        "member": "lift_cam",
        "part": "made-lift-cam",
        "part_role": "lift_cam",
        "groups": ["drive"],
        "parent": "bracket",
        "frame": "mount",
        "offset": [-0.005, -0.125, -0.03375],
        "note": (
            "抬起凸轮(复位零受力:抬起 1.5 mm ⇒ 离波形面 ≥0.5 mm ⇒ 残余力 0 N,布局稿 §8.3 方案②):"
            "STL {FILE} 包围盒 {W}×{H}×{D} mm(cad-report.json 体积 {VOL} mm³ ⇒ ρ={RHO} kg/m³ ⇒ {MASS} g);"
            "★ 固定在悬臂下、停放位 Y=15(布局稿 §8.3 修正:原 Y≈-10 ⇒ 改正为 Y=15);"
            "★ 仿真侧为包络盒(斜坡 3 mm/抬起 1.5 mm 的轮廓未建模);"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {FILE})"
        ),
    },
    {
        "member": "limit_block_1",
        "part": "made-limit-block-1",
        "part_role": "travel_limit_block",
        "groups": ["drive"],
        "parent": "drive",
        "frame": "mount",
        "offset": [0.0, -0.1265, -0.0015],
        "note": (
            "机械限位块 档1(可调 ±5 mm;20×12×10,槽 16×6,M3 压紧):"
            "STL {FILE} 包围盒 {W}×{H}×{D} mm(cad-report.json 体积 {VOL} mm³ ⇒ ρ={RHO} kg/m³ ⇒ {MASS} g);"
            "★ 夹在导轨 MGN12H(轴线 X=30/Z=63.5)上,设定滑架 Y 向行程止点;"
            "1/2/3 个定位缺口区分档位 ⇒ 换档件;仿真侧为包络盒;"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {FILE})"
        ),
    },
    {
        "member": "limit_block_2",
        "part": "made-limit-block-2",
        "part_role": "travel_limit_block",
        "groups": ["drive"],
        "parent": "drive",
        "frame": "mount",
        "offset": [0.0, -0.1315, -0.0015],
        "note": (
            "机械限位块 档2(可调 ±5 mm):STL {FILE} 包围盒 {W}×{H}×{D} mm"
            "(cad-report.json 体积 {VOL} mm³ ⇒ ρ={RHO} kg/m³ ⇒ {MASS} g);"
            "★ 与档1 同件不同缺口数(2 个)⇒ 换档件;夹在导轨上,相对档1 沿 Y 退 5 mm;"
            "仿真侧为包络盒;"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {FILE})"
        ),
    },
    {
        "member": "limit_block_3",
        "part": "made-limit-block-3",
        "part_role": "travel_limit_block",
        "groups": ["drive"],
        "parent": "drive",
        "frame": "mount",
        "offset": [0.0, -0.1365, -0.0015],
        "note": (
            "机械限位块 档3(可调 ±5 mm):STL {FILE} 包围盒 {W}×{H}×{D} mm"
            "(cad-report.json 体积 {VOL} mm³ ⇒ ρ={RHO} kg/m³ ⇒ {MASS} g);"
            "★ 与档1 同件不同缺口数(3 个)⇒ 换档件;夹在导轨上,相对档1 沿 Y 退 10 mm;"
            "仿真侧为包络盒;"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {FILE})"
        ),
    },
    {
        "member": "motor_mount",
        "part": "made-motor-mount",
        "part_role": "motor_mount",
        "groups": ["drive"],
        "parent": "bracket",
        "frame": "mount",
        "offset": [-0.005, 0.119, 0.0185],
        "note": (
            "电机座(抱箍夹 37D 减速箱;内径 Ø37+0.3/-0.1,2×M4 长孔):"
            "STL {FILE} 包围盒 {W}×{H}×{D} mm(cad-report.json 体积 {VOL} mm³ ⇒ ρ={RHO} kg/m³ ⇒ {MASS} g);"
            "★ 装在电机板背面、抱住减速箱筒身(电机轴线机器系 X=30/Y=259/Z=63.5,Pololu 37D Ø37×68);"
            "★ 抱箍轴线在装配里沿机器 Y 轴,而本空间的位置声明无旋转自由度 "
            "⇒ 仿真侧按轴对齐放置(朝向未建模,登记为诚实边界);仿真侧为包络盒;"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {FILE})"
        ),
    },
]


def _fmt_mm(value: float) -> str:
    """毫米数的统一写法（整数不带小数点；小数保留原样）。"""
    return "%g" % value


def _material_density() -> float:
    """PA-CF 密度(kg/m³)：`catalog/parts-mechanics.json` 的 material-pa-cf-filament。"""
    with open(PARTS_MECHANICS_PATH, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    for row in (doc.get("items") or []):
        if row.get("id") == "material-pa-cf-filament":
            value = (row.get("key_specs") or {}).get("density_kg_per_m3")
            if value:
                return float(value)
    raise ValueError("catalog/parts-mechanics.json 里读不到 PA-CF 密度")


def _content_digest(payload) -> str:
    """内容哈希(排序键 + 不含构建戳)⇒ 版本戳钉在**内容**上,不是构建戳上。"""
    import hashlib

    text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _parts_made_index():
    """`catalog/parts-made.json` ⇒ (条目按 id, 清单版本串)。

    ★ **版本串钉在"内容版本"上,不是"构建戳"上**(照抄 `apps/telehand/tools/build_space.py`):
      `catalog/parts-made.json` 的 `updated` 与每条目的 `source_checked` 都是
      **CAD 生成器的构建戳**(`tools/gen_cad.py`:`STAMP = datetime.date.today().isoformat()`)
      ⇒ 每跑一次 `gen_cad.py` 就变成当天 ⇒ 拿它当版本号 ⇒ **空间定义每天漂移**。
      ⇒ 版本串 = `catalog_id catalog_version (内容 as-of 日期)`,并用**内容哈希自检**:
      内容真变了 ⇒ 直接报错(提示更新版本戳并重建空间),**不悄悄说谎**。
    """
    with open(PARTS_MADE_PATH, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    # 内容载荷 = 去掉构建戳(`updated` 与逐条目的 `source_checked`)后的全部内容。
    payload = {k: v for k, v in doc.items() if k != "updated"}
    payload["items"] = [
        {k: v for k, v in row.items() if k != "source_checked"}
        for row in (doc.get("items") or [])
    ]
    digest = _content_digest(payload)
    if digest != CATALOG_CONTENT_SHA256:
        raise ValueError(
            "catalog/parts-made.json 的**内容**变了(哈希 %s ≠ 钉住的 %s)⇒ "
            "请更新 build_space.py 的 CATALOG_AS_OF / CATALOG_CONTENT_SHA256 并重建空间"
            % (digest, CATALOG_CONTENT_SHA256))
    items = {row["id"]: row for row in (doc.get("items") or []) if row.get("id")}
    version = "%s %s (%s)" % (doc.get("catalog_id"), doc.get("catalog_version"), CATALOG_AS_OF)
    return items, version


def _cad_report_rows():
    """`media/cad-report.json` 的 STL 实测记录 ⇒ 文件名 → (bbox mm, volume mm³)。

    ★ 同 `catalog/parts-made.json`:`summary.frozen_at` 是构建戳 ⇒ 内容哈希里去掉它,
      几何/体积的**内容**钉哈希(见 `CAD_REPORT_CONTENT_SHA256`)。
    """
    with open(CAD_REPORT_PATH, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    payload = {k: v for k, v in doc.items() if k != "summary"}
    payload["summary"] = {k: v for k, v in (doc.get("summary") or {}).items() if k != "frozen_at"}
    digest = _content_digest(payload)
    if digest != CAD_REPORT_CONTENT_SHA256:
        raise ValueError(
            "media/cad-report.json 的**内容**变了(哈希 %s ≠ 钉住的 %s)⇒ "
            "请更新 build_space.py 的 CAD_REPORT_AS_OF / CAD_REPORT_CONTENT_SHA256 并重建空间"
            % (digest, CAD_REPORT_CONTENT_SHA256))
    out = {}
    for row in (doc.get("stl") or []):
        name = os.path.basename(str(row.get("file") or ""))
        if name:
            out[name] = (row.get("bbox"), row.get("volume_mm3"))
    return out


def build_made_part_members() -> list:
    """10 个自制件成员 —— 几何/材料/质量全部从 catalog 真源读。

    ★ 与既有成员**分开构造**：这 10 件的属性集合是**件级口径**
      （part_source / mass_kg 逐件出处），不走"几何包络 + 资产绑定"的通用分支。
    """
    items, version = _parts_made_index()
    catalog_source = {"id": "catalog/parts-made.json", "version": version}
    density = _material_density()
    report = _cad_report_rows()
    out = []
    for spec in MADE_PART_MEMBERS:
        item = items.get(spec["part"])
        if item is None:
            raise ValueError("catalog/parts-made.json 里没有件:%s" % spec["part"])
        files = item.get("files") or []
        if not files:
            raise ValueError("catalog 条目没有真源文件:%s" % spec["part"])
        relative = files[0]
        stem = os.path.basename(relative)
        if stem not in report:
            raise ValueError("media/cad-report.json 里没有 %s 的实测记录" % stem)
        bbox, volume = report[stem]
        w, h, d = (float(x) for x in bbox)
        volume = float(volume)
        # 材料：catalog 条目的写法是 "PA-CF(碳纤增强尼龙)" ⇒ 取牌号本身
        material = str(item.get("material") or "").split("(")[0].strip()
        mass = round(volume * density * 1e-9, 8)
        note = spec["note"].format(
            W=_fmt_mm(w), H=_fmt_mm(h), D=_fmt_mm(d),
            FILE=relative,
            VOL=("%g" % volume), MASS="%.2f" % (volume * density * 1e-6),
            RHO=_fmt_mm(density), PART=spec["part"],
        )
        attrs = {
            "part_role": {"dim": None, "value": spec["part_role"], "source": SRC},
            "geom_shape": {"dim": None, "value": "box", "source": SRC},
            "geom_size_x": {"dim": "m", "value": w / 1000.0, "source": SRC},
            "geom_size_y": {"dim": "m", "value": h / 1000.0, "source": SRC},
            "geom_size_z": {"dim": "m", "value": d / 1000.0, "source": SRC},
            "material": {"dim": None, "value": material, "source": SRC},
            "mass": {"dim": "kg", "value": mass, "source": SRC},
            "mass_kg": {"dim": "kg", "value": mass, "source": catalog_source},
            "geom_note": {"dim": None, "value": note, "source": SRC},
            "geometry.placement": {
                "dim": None,
                "value": {
                    "parent": spec["parent"],
                    "frame": spec["frame"],
                    "offset": list(spec["offset"]),
                },
                "source": SRC,
            },
            "part_source": {
                "dim": None,
                "value": ("件 %s · 真源 apps/coffee-switch-actuator/catalog/parts-made.json · "
                          "几何文件 %s · 几何/质量推导见 geom_note"
                          % (spec["part"], relative)),
                "source": catalog_source,
            },
        }
        out.append({
            "id": spec["member"],
            "pose": {"position": [0.0, 0.0, 0.0]},
            "env_accept": ["inertial"],
            "groups": list(spec["groups"]),
            "vars": {},
            "attrs": attrs,
        })
    return out


# 对级属性(写在第一个成员的 vars 里即可,但属性走顶层 `attributes` 数组)
#
# ★ **每个 scope 一个专属角色量**(roadmap M4):改前三个行为**共用**一个 `pair_role@pair`
#   ⇒ 三个行为同层时读写集相交 ⇒ 装载期报 `LAYER_CONFLICT`。
#   ⇒ 与其余三个空间同口径(`le-engraver` 的 axis_role/work_role/…、`telehand` 的 master_drive_role/…)。
#   ⇒ 角色量已接管"我是谁"⇒ 成员级 `part_role` 可以从这三个**对级**行为的读集里去掉。
PAIR_ATTRS = [
    {"name": "actuation_role", "pair": ("drive", "machine"), "id": "drive_machine", "value": "actuation"},
    {"name": "mounting_role", "pair": ("bracket", "machine"), "id": "bracket_machine", "value": "mounting"},
    {"name": "supply_role", "pair": ("ble", "power"), "id": "ble_power", "value": "supply"},
]

# ---------------------------------------------------------------------------
# 行为(外部程序):3 个
# ---------------------------------------------------------------------------

MECH_ATTRS = [
    # ★ 2026-12-12(ADR-0061 读侧对账):gear_ratio / self_lock 从读集剔除 ——
    #   实现从未读它们(输出侧力学走 tau_stall_out 自洽口径;自锁未建模)⇒
    #   "声明读 X 必须真读 X";属性本体保留在成员上(装配/文档用)。
    "mech", "eta_gear", "eta_mech", "rpm_free", "tau_stall_out",
    "pulley_r", "pitch_r", "lead", "crank_r", "tongue_r", "stroke", "spring_k", "preload",
    "spring_travel_max", "park_lift", "clearance", "v_nom", "r_arm", "i_stall",
    "i_free", "i_limit", "inertia", "motor_kind", "cmd_target",
]
# ★ `part_role` **不在**这三个对级行为的读集里:角色量(`actuation_role`/`mounting_role`/`supply_role`)
#   已接管"我是谁"⇒ `part_role` 留给**成员级**行为用(与其余三个空间同口径)。
# ★ `surface_paint` 也不在 `actuate` 的读集里:漆面是**装夹**的关切 ⇒ 属于 `mount`。
MACHINE_ATTRS = [
    # ★ 2026-12-12(Lead 接线):补两个**最坏值**量 ⇒ 行程/力窗口按最坏算(此前这两个量
    #   在成员属性里存在却**不在读集** ⇒ 只能按标称算 ⇒ 读集缺口 D2)
    # ★ 2026-12-12(ADR-0061 读侧对账):offset_front/offset_left/bar_height/machine_depth/
    #   keepout_front/misfit_dz/misfit_tilt 从**力学**读集剔除 —— cs.actuate 从未读它们
    #   (它们是布局/装配关切,属 visual-map 与 F_cad 的读集)⇒ 声明读 X 必须真读 X。
    "span", "span_max", "detent_force", "detent_force_max", "peak_width", "slope_force", "overrun",
    "force_break", "misfit_dx",
    # ★ G-8(2026-12-12):故障注入输入位 ⇒ cs.actuate 运行期可触发堵转/超时闸
    "switch_jammed",
]

ACTUATE_VARS = [
    "carriage_pos", "contact_force", "switch_state", "flip_margin", "peak_force",
    "residual_force", "stall_flag", "action_time", "damage_risk", "phase",
    "motor_i", "motor_omega",
    "stroke_needed", "stroke_available", "stroke_slack", "f_cap", "force_margin",
    "force_margin_worst", "i_limit_set", "i_limit_ratio",
]


def _m(mode, name):
    return {"name": name, "mode": mode}


def _dedup(items):
    """读集去重但保序。

    ★ 内核硬约束：`definition/DUPLICATE_ENTRY` —— 同一个量在读集里出现**两次**就拒装
      （实测：`kernel-rs/target/release/definition_check` 对本脚本旧版报
       "functions[0]/reads[46]: 读集/写集里有重复项:part_role@member"）
      ⇒ `MECH_ATTRS` 与 `MACHINE_ATTRS` 都含 `part_role` 时必须去重。
    """
    seen = set()
    out = []
    for item in items:
        key = (item["mode"], item["name"])
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


FUNCTIONS = [
    {
        "id": "actuate",
        "impl": {"id": "cs.actuate", "version": "2.0"},
        "scope": {"kind": "pair", "predicate": {"op": "eq", "read": _m("pair", "actuation_role"), "value": "actuation"}},
        # ★ 2026-12-12(ADR-0061):ACTUATE_VARS 不再重复进读集 —— 它们是本函数的
        #   **写**集(写者唯一);历史定义把它们同时塞进读集却从未读 ⇒ 读侧对账报红。
        "reads": _dedup([_m("pair", "actuation_role")]
                        + [_m("member", a) for a in MECH_ATTRS] + [_m("member", a) for a in MACHINE_ATTRS]),
        "writes": [_m("pair", v) for v in ACTUATE_VARS],
        "time_scope": "always",
        "params": {
            "stall_omega_frac": 0.15,
            "stall_hold_ms": 60.0,
            "timeout_s": 1.5,
            "ramp_s": 0.05,
        },
        "failure_policy": "abort",
    },
    {
        "id": "mount",
        "impl": {"id": "cs.mount", "version": "2.0"},
        "scope": {"kind": "pair", "predicate": {"op": "eq", "read": _m("pair", "mounting_role"), "value": "mounting"}},
        "reads": _dedup([_m("pair", "mounting_role"),
                         # ★ 2026-12-12(Lead 接线):补支架侧两个量(此前在成员属性里存在却**不在读集**
                         #   ⇒ 夹持余量只能按保守档算 ⇒ 读集缺口 D3)
                         _m("member", "geom_stop"), _m("member", "grip_need_residual")])
                 # ★ 2026-12-12(ADR-0061):adj_x/adj_z/self_weight/surface_paint 剔除
                 #   (实现从未读;安装可调量与自重是设计/文档关切)
                 + [_m("member", a) for a in ["pad_count", "pad_k", "pad_area", "clamp_force",
                                             "paint_press_limit", "mu", "grip_need"]],
        "writes": [_m("pair", "pad_deflect"), _m("pair", "pad_force"), _m("pair", "pad_press"),
                   _m("pair", "grip_margin")],
        "time_scope": "always",
        "params": {},
        "failure_policy": "abort",
    },
    {
        "id": "supply",
        "impl": {"id": "cs.supply", "version": "2.0"},
        "scope": {"kind": "pair", "predicate": {"op": "eq", "read": _m("pair", "supply_role"), "value": "supply"}},
        # ★ 读/写集与**已装船的空间定义**逐项一致(apps/coffee-switch-actuator/space/cs-actuator.json)
        #   ⇒ 重建空间是**逐字段等价**的(不多写一个读/写项)。
        #   ★ `energy_action` **在**写集里:MODEL.md §3.3 说 `cs.supply` 产出它 ⇒ 它得有写者
        #     (改前它挂在 `power` 的成员级量上且**没有任何行为写它** ⇒ 是缺口)。
        # ★ 2026-12-12(ADR-0061):pair 输出量(latency/avg_current/battery_days)与
        #   protocol/v_logical/v_motor/v_logic 从读集剔除(前者是本函数**写**集,后者实现从未读)
        "reads": [_m("pair", "supply_role")]
                 + [_m("member", a) for a in ["conn_interval_ms", "app_latency_ms",
                                             "i_active", "i_sleep", "v_in", "capacity_ah",
                                             "converter_eff", "i_run",
                                             "t_action", "actions_per_day"]],
        "writes": [_m("pair", "latency"), _m("pair", "avg_current"),
                   _m("pair", "battery_days"), _m("pair", "energy_action")],
        "time_scope": "always",
        "params": {},
        "failure_policy": "abort",
    },
]

# ---------------------------------------------------------------------------
# 判据(每个判据读一个量;`conf.criterion` 判 ≤,`conf.min_criterion` 判 ≥)
# ---------------------------------------------------------------------------

CRITERIA = [
    # ★ 2026-12-12(Lead 拍板):MODEL.md §4 要的是 **≥**(余量/限流设定"够大才成立")
    #   ⇒ 用 `conf.min_criterion`(判 ≥);此前用 `conf.criterion`(判 ≤)⇒ 越峰成功反判"不成立"
    {"id": "flip_ok", "impl": {"id": "conf.min_criterion", "version": "1.0"},
     "reads": [_m("pair", "flip_margin")], "window": {"kind": "final"}, "agg": "last",
     "params": {"threshold": {"value": 0.5, "dim": None}}},
    # ★ task-55(2026-12-12)口径统一:改读 stroke_slack ≥ 0(与 budget.py 的
    #   "需要的行程 ≤ 有的行程"同义 —— 旧口径"stroke_needed ≤ 0.025 m"是与脚本
    #   同名不同义的常数阈值,已让位)。
    {"id": "stroke_ok", "impl": {"id": "conf.min_criterion", "version": "1.0"},
     "reads": [_m("pair", "stroke_slack")], "window": {"kind": "final"}, "agg": "last",
     "params": {"threshold": {"value": 0.0, "dim": "m"}}},
    {"id": "cap_safe", "impl": {"id": "conf.criterion", "version": "1.0"},
     "reads": [_m("pair", "f_cap")], "window": {"kind": "full"}, "agg": "max",
     "params": {"threshold": {"value": 12.0, "dim": "N"}}},
    # ★ task-55(2026-12-12)口径统一:改读 **force_margin_worst**(绝对余量 N)、阈值 0.0 ——
    #   与 budget.py 的同名判据同口径("出力上限 ≥ 最坏脱扣阻力(8 N)时的余量 ≥ 0")。
    #   旧口径:读标称比值 force_margin、阈值 1.0("出力上限 ≥ 2× 脱扣阻力")——
    #   **无权威出处**的工程要求 ⇒ 让位;最坏脱扣阻力下出力余量只有 1.5 N(相对最坏值
    #   18.75%)⇒ 作为**设计余量提示**登记在 coffee-behaviors.md(不是物理变更,是口径归一)。
    {"id": "force_margin_ok", "impl": {"id": "conf.min_criterion", "version": "1.0"},
     "reads": [_m("pair", "force_margin_worst")], "window": {"kind": "final"}, "agg": "last",
     "params": {"threshold": {"value": 0.0, "dim": None}}},
    {"id": "action_time_ok", "impl": {"id": "conf.criterion", "version": "1.0"},
     "reads": [_m("pair", "action_time")], "window": {"kind": "final"}, "agg": "last",
     "params": {"threshold": {"value": 1.5, "dim": "s"}}},
    {"id": "reset_clean", "impl": {"id": "conf.criterion", "version": "1.0"},
     "reads": [_m("pair", "residual_force")], "window": {"kind": "final"}, "agg": "last",
     "params": {"threshold": {"value": 0.05, "dim": "N"}}},
    {"id": "paint_ok", "impl": {"id": "conf.criterion", "version": "1.0"},
     "reads": [_m("pair", "pad_press")], "window": {"kind": "full"}, "agg": "max",
     "params": {"threshold": {"value": 2.0e5, "dim": "Pa"}}},
    {"id": "grip_ok", "impl": {"id": "conf.min_criterion", "version": "1.0"},
     "reads": [_m("pair", "grip_margin")], "window": {"kind": "final"}, "agg": "last",
     "params": {"threshold": {"value": 1.0, "dim": None}}},
    {"id": "no_stall", "impl": {"id": "conf.criterion", "version": "1.0"},
     "reads": [_m("pair", "stall_flag")], "window": {"kind": "full"}, "agg": "max",
     "params": {"threshold": {"value": 0.5, "dim": None}}},
    # ★ task-55(2026-12-12):改读比值 i_limit_ratio ≥ 1(= i_limit_set ≥ 1.1×i_free,
    #   与 budget.py 同义;常数阈值 0.132 只对基线直流成立,随 i_free 变的电机不成立)。
    {"id": "i_limit_ok", "impl": {"id": "conf.min_criterion", "version": "1.0"},
     "reads": [_m("pair", "i_limit_ratio")], "window": {"kind": "final"}, "agg": "last",
     "params": {"threshold": {"value": 1.0, "dim": None}}},
]

SETTINGS = {
    "frame": {"name": "coffee_switch_actuator", "units": {"length": "m"}},
    "env_assumptions": [{"id": "inertial"}],
    "step_requests": [
        {"from": 0.0, "to": 2.0, "max_step": 0.0005, "reason": "力学闭环要细步长(电机时间常数 ~ ms 级)"}
    ],
    "budget": {"max_steps": 200000, "max_substeps": 10000000},
    "record_policy": {"mode": "full", "block_size": 16},
    "read_ledger": {"max_entries": 32},
    "seed": 20261122,
    "parallel": {"units": 1},
}


# ---------------------------------------------------------------------------
# 方案变体(装载期参数覆盖 ⇒ 一个变体 = 一台机器)
# ---------------------------------------------------------------------------

VARIANTS = {
    # —— A 同步带 + N20 直流减速(推荐基线)——
    "A-belt-n20-slide": {
        "_note": "A(推荐基线):N20 蜗杆减速 30:1 + GT2 同步带 16T(32 mm/rev)+ 滑块横杆 + 弹性压指(带抬起复位)",
        "mech@member:drive": "belt",
        "motor_kind@member:drive": "dc",
        "gear_ratio@member:drive": 30.0,
        "pulley_r@member:drive": 0.0051,
        "tau_stall_out@member:drive": 0.55,
        "rpm_free@member:drive": 200.0,
        "stroke@member:drive": 0.030,
        "spring_k@member:drive": 4000.0,
        "preload@member:drive": 1.5,
        "spring_travel_max@member:drive": 0.002,
        "park_lift@member:drive": 0.001,
        "i_stall@member:drive": 1.2,
        "i_free@member:drive": 0.12,
        "cmd_target@member:drive": 1.0,
    },
    # —— B 齿条齿轮 + N20 ——
    "B-rack-n20-slide": {
        "_note": "B:同一只 N20 + 齿条齿轮(小齿轮 r8 ⇒ 50 mm/rev)—— 无滑动、刚度好,但要防齿隙",
        "mech@member:drive": "rack",
        "motor_kind@member:drive": "dc",
        "gear_ratio@member:drive": 30.0,
        "pitch_r@member:drive": 0.008,
        "tau_stall_out@member:drive": 0.55,
        "rpm_free@member:drive": 200.0,
        "stroke@member:drive": 0.030,
        "spring_k@member:drive": 4000.0,
        "preload@member:drive": 1.5,
        "spring_travel_max@member:drive": 0.002,
        "park_lift@member:drive": 0.001,
        "i_stall@member:drive": 1.2,
        "i_free@member:drive": 0.12,
        "cmd_target@member:drive": 1.0,
    },
    # —— C 丝杠 + 步进 ——
    "C-screw-stepper-slide": {
        "_note": "C:T8 丝杠(导程 8 mm)+ 42 步进 + 行星 —— 自锁、可数步,但慢",
        "mech@member:drive": "screw",
        "motor_kind@member:drive": "stepper",
        "gear_ratio@member:drive": 10.0,
        "lead@member:drive": 0.008,
        "tau_stall_out@member:drive": 1.20,
        "rpm_free@member:drive": 200.0,
        "eta_gear@member:drive": 0.70,
        "stroke@member:drive": 0.030,
        "spring_k@member:drive": 4000.0,
        "preload@member:drive": 1.5,
        "spring_travel_max@member:drive": 0.002,
        "park_lift@member:drive": 0.001,
        "i_stall@member:drive": 1.2,
        "i_free@member:drive": 0.05,
        "cmd_target@member:drive": 1.0,
    },
    # —— D 丝杠 + 同一只直流电机(看"限流给不给得出来")——
    "D-screw-n20-slide": {
        "_note": "D:同一只 N20 直流电机 + T8 丝杠 —— 检验限流电流能不能低到把力压进窗口",
        "mech@member:drive": "screw",
        "motor_kind@member:drive": "dc",
        "gear_ratio@member:drive": 30.0,
        "lead@member:drive": 0.008,
        "tau_stall_out@member:drive": 0.55,
        "rpm_free@member:drive": 200.0,
        "stroke@member:drive": 0.030,
        "spring_k@member:drive": 4000.0,
        "preload@member:drive": 1.5,
        "spring_travel_max@member:drive": 0.002,
        "park_lift@member:drive": 0.001,
        "i_stall@member:drive": 1.2,
        "i_free@member:drive": 0.12,
        "cmd_target@member:drive": 1.0,
    },
    # —— E 曲柄 + N20(旧的旋转式方案)——
    "E-crank-n20-slide": {
        "_note": "E:曲柄 r8(旋转 → 小位移)—— 检验 20+ mm 行程要求下它是否出局",
        "mech@member:drive": "crank",
        "motor_kind@member:drive": "dc",
        "gear_ratio@member:drive": 30.0,
        "crank_r@member:drive": 0.008,
        "tau_stall_out@member:drive": 0.55,
        "rpm_free@member:drive": 200.0,
        "stroke@member:drive": 0.013,
        "spring_k@member:drive": 4000.0,
        "preload@member:drive": 1.5,
        "spring_travel_max@member:drive": 0.002,
        "park_lift@member:drive": 0.001,
        "i_stall@member:drive": 1.2,
        "i_free@member:drive": 0.12,
        "cmd_target@member:drive": 1.0,
    },
    # —— F 舵机 + 齿条(最省事)——
    "F-servo-rack-slide": {
        "_note": "F:微型舵机 + 齿条 —— 最省事,但舵机的力上限不由软件说了算",
        "mech@member:drive": "rack",
        "motor_kind@member:drive": "servo",
        "gear_ratio@member:drive": 1.0,
        "pitch_r@member:drive": 0.010,
        "tau_stall_out@member:drive": 0.40,
        "rpm_free@member:drive": 60.0,
        "eta_gear@member:drive": 0.85,
        "stroke@member:drive": 0.030,
        "spring_k@member:drive": 4000.0,
        "preload@member:drive": 1.5,
        "spring_travel_max@member:drive": 0.002,
        "park_lift@member:drive": 0.001,
        "i_stall@member:drive": 0.8,
        "i_free@member:drive": 0.05,
        "cmd_target@member:drive": 1.0,
    },
    # —— G 同步带,但复位不抬起(看残余力)——
    "G-belt-n20-nolift": {
        "_note": "G:同 A,但复位位**不抬起压指** —— 检验'停在谷底是否还压着开关'",
        "mech@member:drive": "belt",
        "motor_kind@member:drive": "dc",
        "gear_ratio@member:drive": 30.0,
        "pulley_r@member:drive": 0.0051,
        "tau_stall_out@member:drive": 0.55,
        "rpm_free@member:drive": 200.0,
        "stroke@member:drive": 0.030,
        "spring_k@member:drive": 4000.0,
        "preload@member:drive": 1.5,
        "spring_travel_max@member:drive": 0.002,
        "park_lift@member:drive": 0.0,
        "i_stall@member:drive": 1.2,
        "i_free@member:drive": 0.12,
        "cmd_target@member:drive": 1.0,
    },
    # —— H 容差压力测试:最大安装误差 ——
    "H-belt-n20-misfit-max": {
        "_note": "H:容差压力测试:A + 最大安装误差(横向 1.5 mm / 高 2 mm / 倾 0.05 rad)",
        "mech@member:drive": "belt",
        "motor_kind@member:drive": "dc",
        "gear_ratio@member:drive": 30.0,
        "pulley_r@member:drive": 0.0051,
        "tau_stall_out@member:drive": 0.55,
        "rpm_free@member:drive": 200.0,
        "stroke@member:drive": 0.030,
        "spring_k@member:drive": 4000.0,
        "preload@member:drive": 1.5,
        "spring_travel_max@member:drive": 0.002,
        "park_lift@member:drive": 0.001,
        "i_stall@member:drive": 1.2,
        "i_free@member:drive": 0.12,
        "cmd_target@member:drive": 1.0,
        "misfit_dx@member:machine": 0.0015,
        "misfit_dz@member:machine": 0.0020,
        "misfit_tilt@member:machine": 0.05,
    },
    # —— J 同步带 GT2-40T + NEMA17 步进(步进的力旋钮最干净)——
    "J-belt-stepper40t-slide": {
        "_note": "J:Pololu #2267 NEMA17 步进 + GT2-40T 钢芯同步带(80 mm/rev)+ MGN12H —— 力的分辨率最好(步进电流直接决定力矩)",
        "mech@member:drive": "belt",
        "motor_kind@member:drive": "stepper",
        "gear_ratio@member:drive": 1.0,
        "pulley_r@member:drive": 0.01273,
        "tau_stall_out@member:drive": 0.363,
        "rpm_free@member:drive": 100.0,
        "eta_gear@member:drive": 0.95,
        "eta_mech@member:drive": 0.75,
        "stroke@member:drive": 0.030,
        "spring_k@member:drive": 4000.0,
        "preload@member:drive": 1.5,
        "spring_travel_max@member:drive": 0.002,
        "park_lift@member:drive": 0.001,
        "i_stall@member:drive": 1.7,
        "i_free@member:drive": 0.05,
        "cmd_target@member:drive": 1.0,
        "clamp_force@member:bracket": 20.0,
    },
    # —— K 同步带 2:1(40T→20T)+ T8 丝杠 + NEMA17 步进(布局稿的默认传动)——
    "K-belt2to1-screw-stepper": {
        "_note": "K:布局稿的默认传动 —— 步进 + HTD-5M 2:1 同步带 + T8×2 丝杠(合成导程 4 mm/电机转)",
        "mech@member:drive": "screw",
        "motor_kind@member:drive": "stepper",
        "gear_ratio@member:drive": 2.0,
        "lead@member:drive": 0.004,
        "tau_stall_out@member:drive": 0.62,
        "rpm_free@member:drive": 200.0,
        "eta_gear@member:drive": 0.85,
        "eta_mech@member:drive": 0.40,
        "stroke@member:drive": 0.030,
        "spring_k@member:drive": 4000.0,
        "preload@member:drive": 1.5,
        "spring_travel_max@member:drive": 0.002,
        "park_lift@member:drive": 0.001,
        "i_stall@member:drive": 1.7,
        "i_free@member:drive": 0.05,
        "cmd_target@member:drive": 1.0,
    },
    # —— I 反向(关)——
    "I-belt-n20-off": {
        "_note": "I:同 A,指令=关(往机器内/后)—— 两个方向都要成立",
        "mech@member:drive": "belt",
        "motor_kind@member:drive": "dc",
        "gear_ratio@member:drive": 30.0,
        "pulley_r@member:drive": 0.0051,
        "tau_stall_out@member:drive": 0.55,
        "rpm_free@member:drive": 200.0,
        "stroke@member:drive": 0.030,
        "spring_k@member:drive": 4000.0,
        "preload@member:drive": 1.5,
        "spring_travel_max@member:drive": 0.002,
        "park_lift@member:drive": 0.001,
        "i_stall@member:drive": 1.2,
        "i_free@member:drive": 0.12,
        "cmd_target@member:drive": -1.0,
    },
}


def build_space() -> dict:
    members = []
    for spec in MEMBERS:
        vars_out = {}
        for name, (dim, value) in spec.get("vars", {}).items():
            entry = {"dim": dim, "value": value}
            owner_pair = spec.get("owner_pair")
            if owner_pair:
                a, b, pid = owner_pair
                entry["owner"] = {"pair": [a, b], "id": pid}
            vars_out[name] = entry
        attrs_out = {}
        for name, attr_spec in spec.get("attrs", {}).items():
            value, dim = attr_spec[0], attr_spec[1]
            entry = {"dim": dim, "value": value, "source": SRC}
            # ★ 可选的第三项 = **输入源标注** `kind: "input"`(ADR-0059)
            #   ⇒ 外部给定、不是任何行为算出来的量:只读 · 不需要写者 · 能进读集 · 不参与依赖图。
            #   ⇒ **纯增**:不写 `kind` 的属性行为逐字不变。
            if len(attr_spec) > 2 and attr_spec[2]:
                entry["kind"] = attr_spec[2]
            attrs_out[name] = entry
        # 逐实体绑定(spec f-assembly-spec §6):mapping = geom_shape 的封闭族(box 兜底)
        if "geom_shape" in attrs_out:
            attrs_out["geometry.mapping"] = {
                "dim": None, "value": attrs_out["geom_shape"]["value"], "source": SRC,
            }
        # ★ P8-A:资产层绑定 —— **几何的唯一真源在资产层**(渲染读 assets/meshes/*.mesh.json,
        #   CAD 投影读同一份 ⇒ 同源可对账)。有同名资产才绑;没有 ⇒ 保留原 mapping(包络/CSG)兜底。
        _rel = _ASSET_MESH.get(spec["id"])
        if _rel:
            attrs_out["geometry.mapping"] = {
                "dim": None, "value": "asset-mesh", "source": SRC,
            }
            attrs_out["geometry.asset_mesh"] = {"dim": None, "value": _rel, "source": SRC}
        # P6-L1 示例绑定:bracket 改 csg(box − 2 安装孔 ∅8;参数引用带量纲属性 geom_size_*)
        if spec["id"] == "bracket":
            attrs_out["geometry.mapping"] = {
                "dim": None, "value": "csg", "source": SRC,
            }
            attrs_out["geometry.csg"] = {
                "dim": None,
                "value": {
                    "op": "subtract",
                    "a": {"prim": "box",
                          "size": [{"$attr": "geom_size_x"}, {"$attr": "geom_size_y"}, {"$attr": "geom_size_z"}]},
                    "b": {"op": "union",
                          "a": {"prim": "cylinder", "center": [0.01, 0.03, 0.0], "diameter": 0.008,
                                "height": {"$attr": "geom_size_z"}},
                          "b": {"prim": "cylinder", "center": [0.05, 0.17, 0.0], "diameter": 0.008,
                                "height": {"$attr": "geom_size_z"}}},
                },
                "source": SRC,
            }
        members.append({
            "id": spec["id"],
            "pose": {"position": [0.0, 0.0, 0.0]},
            "env_accept": ["inertial"],
            "groups": spec["groups"],
            "vars": vars_out,
            "attrs": attrs_out,
        })
    # ★ 10 个自制件成员（2026-12-09 补仿真）—— 件级口径，**不走上面的通用分支**
    #   （通用分支会补 geometry.mapping/资产绑定；这 10 件的属性集合由
    #     `build_made_part_members()` 按 catalog 真源逐件给出）。
    members.extend(build_made_part_members())

    attributes = []
    for a in PAIR_ATTRS:
        attributes.append({
            "name": a["name"],
            "owner": {"pair": list(a["pair"]), "id": a["id"]},
            "dim": None,
            "value": a["value"],
            "source": SRC,
        })

    return {
        "members": members,
        "functions": FUNCTIONS,
        "attributes": attributes,
        "criteria": CRITERIA,
        "settings": SETTINGS,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只检查一致,不写文件")
    args = ap.parse_args()

    space = build_space()
    os.makedirs(SPACE_DIR, exist_ok=True)
    os.makedirs(VAR_DIR, exist_ok=True)

    space_path = os.path.join(SPACE_DIR, "cs-actuator.json")
    # ★ 空间文件按 **sort_keys** 落盘 —— 与落库的 `space/cs-actuator.json` **逐字节一致**
    #   ⇒ 重建空间 = 文件不变（可逐字节对账）。
    #   ★ 尾换行:与另外两个空间(`telehand` / `lab-thermal`)同口径(都带尾换行)。
    # ★ 几何派生的**包围球**(局部系)注入 —— 由**网格真源**算 ⇒ 每次 build 都重算 ⇒ 不漂移;
    #   手写进 JSON 的 bounds 会被下一次 build 抹掉 ⇒ 而 `run.sh check` 要求逐字节一致 ⇒ 必须由生成链路产出。
    sys.path.insert(0, os.path.join(APP, "..", "..", "tools", "package"))
    import mesh_props_export as _mpe
    _mpe.inject_bounds(APP, space)
    space_text = json.dumps(space, ensure_ascii=False, indent=1, sort_keys=True) + "\n"

    targets = {space_path: space_text}
    index = {}
    for vid, overlay in VARIANTS.items():
        path = os.path.join(VAR_DIR, vid + ".json")
        targets[path] = json.dumps(overlay, ensure_ascii=False, indent=1) + "\n"
        index[vid] = overlay.get("_note", "")
    index_path = os.path.join(VAR_DIR, "index.json")
    targets[index_path] = json.dumps(index, ensure_ascii=False, indent=1) + "\n"

    diffs = []
    for path, text in targets.items():
        if args.check:
            old = ""
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as fh:
                    old = fh.read()
            if old != text:
                diffs.append(os.path.relpath(path, APP))
        else:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)

    if args.check:
        if diffs:
            print("不一致:" + ", ".join(diffs))
            return 1
        print("一致 ✓")
        return 0
    print("生成 %d 个文件(空间定义 + %d 个变体 + 索引)" % (len(targets), len(VARIANTS)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
