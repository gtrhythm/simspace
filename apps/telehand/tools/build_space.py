#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TeleHand —— 空间定义与变体的**生成器**（参数真源 ⇒ 空间定义）。

> **一句话**：`catalog/params.json` 是唯一真源；本脚本把它**生成**成
> `space/telehand.json`（空间定义）+ `variants/*.json`（6 个变体）+ `variants/index.json`。
> 改一个数字 ⇒ 定义、变体、预算一起改（`run.sh all`）。

## 框架约定（照抄仓库既有做法，见 `apps/laser-engraver` / `apps/coffee-switch-actuator`）
> · **属性 = 装配与选型**（不变的），**变量 = 状态**（会变的）；一行覆盖 = 换一台机器。
> · **每个真实零件 = 一个成员**；跨成员的影响挂在**成员对**上。
> · **归属键**只有两种：成员级 `owner.member` / 成员对级 `owner.pair`。
>   ⇒ 本定义里**每条 mech 行为都落在真实的成员对上**，不乱挂。
> · **量纲**：`m / N / N*m / m/s / 1` 之外的量（角度、V、Ω、rad/s）按框架既有做法
>   声明为 `dim: null`（无量纲），单位写在 `MODEL.md` 的量表里。

## 行为库（`mech-v1`，契约见 `ARCHITECTURE.md` §4 / `conformance/fixtures.md` §11）
> 8 条行为 + 3 条判据。作用域一律 `pair`。
> ★ 本脚本**按契约原样引用 id@version**；`mech-*` 尚未在内核注册 ⇒
>   内核会返回 `EXTENSION_NOT_REGISTERED` ⇒ **这是实测记录，不是脚本的问题**。

用法：
    python3 tools/build_space.py            # 生成 space/ 与 variants/
    python3 tools/build_space.py --check    # 只检查是否与现有文件一致（不写）
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import budget  # 同一目录下 —— 算式只有一份（真源唯一）

SPACE_DIR = os.path.join(APP, "space")
VAR_DIR = os.path.join(APP, "variants")
PARAMS_PATH = os.path.join(APP, "catalog", "params.json")

SRC = {"id": "telehand.mech-v1", "version": "1.0"}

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

FINGERS = ["thumb", "index", "middle", "ring", "pinky"]
DEG = 180.0 / 3.141592653589793

# ★ 运动剖面的形状码(参数真源里的名字 ⇒ 内核模型里的数值)
#   内核契约 `mech.joint_command@1.0`:0 = 线性,1 = 平滑阶跃(3u²−2u³)。
SHAPE_CODES = {"linear": 0.0, "smoothstep": 1.0}
_SHAPE_CODE = SHAPE_CODES

# ---------------------------------------------------------------------------
# 行为契约（id@version 只在这里出现一次 ⇒ 改一处即同步全部）
# ---------------------------------------------------------------------------


def mech(name: str, version: str = "1.0") -> dict:
    return {"id": name, "version": version}


# ★ 判据输入（预算冻结值）清单 —— 判据必须读**成员变量**（状态），属性不进状态记录
#   ⇒ EMPTY_WINDOW（实测）；而成员变量必须有唯一写者 ⇒ NO_WRITER（实测）
#   ⇒ 用一条 `mech.freeze@1.0` 行为做"属性 → 变量"的冻结通道。
CRITERION_VARS = (
    "angle_err_deg",
    "assist_gain",
    "backlash_deg",
    "energy_J",
    "loss_frac",
    "tension_var",
    "tip_force_N",
)

MECH = {
    "revolute": mech("mech.revolute"),
    "gear_ratio": mech("mech.gear_ratio"),
    "tendon": mech("mech.tendon"),
    "spring": mech("mech.spring"),
    "clutch": mech("mech.overrunning_clutch"),
    "motor": mech("mech.motor"),
    "finger_pad": mech("mech.finger_pad"),
    "bend_loss": mech("mech.bend_loss"),
    "freeze": mech("mech.freeze"),
    "range_criterion": mech("mech.range_criterion"),
    "fidelity_criterion": mech("mech.fidelity_criterion"),
    "ratio_criterion": mech("mech.ratio_criterion"),
    # ★ 穿戴态运动链(2026-12-26 · ADR-0073):
    #   joint_command = 「手怎么动」(**外生输入**:神经肌肉系统不在框架内)
    #   finger_drive  = 「手动了输出轴怎么跟」(运动学桥)
    #   finger_load   = 「链上因此有了什么力」(主端载荷链)
    "joint_command": mech("mech.joint_command"),
    "finger_drive": mech("mech.finger_drive"),
    "finger_load": mech("mech.finger_load"),
}

# ★ **动态量清单**:这些量**必须是成员变量**(不是属性)——
#   属性在运行期只读(ADR-0041)⇒ 要随步演化的量只能由模型写。
#   声明在 `build_pairs()` 里从 params 挪到 vars(初值取参数真源)。
DYNAMIC_VARS = ("shaft_angle_in", "shaft_rate_in")


# ---------------------------------------------------------------------------
# 成员（每个真实零件 = 一个成员；成员名按 ARCHITECTURE §3）
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# ★ 2026-12-09 补仿真的 7 个「自制件」成员（5 块钣金板 + 2 块掌板）
#
#   铁律：**几何 / 材料 / 质量一律从 catalog 真源读**，仓库里**不留第二份尺寸**：
#     · 几何 = `catalog/parts-made.json` 的 `file` 指向的**几何文件本身**
#              （DXF ⇒ CUT 层外廓闭合环的包围盒；STL ⇒ 顶点包围盒）
#     · 材料 = 同一条目的 `material`；密度 = `materials[<material>].density_kg_m3`
#     · 体积 = DXF ⇒ **净切割面积 × 板厚**（逐环解析 ⇒ 孔与槽已扣）
#              STL ⇒ catalog 的 `volume_mm3`
#     · 板厚 = catalog **材料规格**里的 "N mm"（与 `tools/gen_mesh_parts.py` 同口径）
#   ⇒ 改 DXF / STL / catalog ⇒ 重跑本脚本即跟随；**没有"手填尺寸"的入口**。
#
#   本块只登记**归属（part_role / groups）与挂接位置**（挂接位置是装配决策，
#   与既有 TREE 表同一性质）；**尺寸与质量一个字都不写死**。
#   `geom_note` 里的 `rrect(...)` 与孔清单是**生成器出处的引用文本**
#   （apps/telehand/tools/gen_cad.py 的 dxf_* 函数），面积/体积/质量是**真源算出来的**。
# ---------------------------------------------------------------------------

PARTS_MADE_PATH = os.path.join(APP, "catalog", "parts-made.json")

# ★ catalog 的**内容版本**(不是构建戳)—— 见 `_parts_made_index()` 的说明:
#   · CATALOG_AS_OF:内容自哪一天起未变(2026-12-09 建空间时 catalog 的 `generated` 值)
#   · CATALOG_CONTENT_SHA256:内容哈希(不含 `generated`)⇒ 内容变了就报错,不许悄悄说谎
#   实测:重跑 `tools/gen_cad.py --check`(它会把 `generated` 改成当天)⇒ 哈希不变 ⇒ 不漂移。
CATALOG_AS_OF = "2026-12-03"
CATALOG_CONTENT_SHA256 = "b1c1eef81497194669d1e4b0ab61382b29ab69ba09b85a0bb5f57e686974b0e0"

# 自制件成员表：成员 ←→ 件(catalog 条目) + 归属 + 挂接位置 + 说明模板。
MADE_PART_MEMBERS = [
    {
        "member": "plate_assist",
        "part": "made-assist-plate",
        "part_role": "assist_mount_plate",
        "groups": ["assist"],
        "parent": "wearer_hand",
        "frame": "base",
        "offset": [0.0, 0.32, 0.0285],
        "file_text": "apps/telehand/media/dxf/assist-plate.dxf",
        "holes": ";孔:Ø11.2 + 腰形孔 16×6.2",
        "note": (
            "助力模块安装板(激光切割 6061 {T} mm):外廓 {W}×{H} mm({FILE};"
            "外廓 {OUTLINE}{SIZE}{HOLES});净切割面积 {NET} mm² ⇒ 体积 {VOL} mm³ "
            "⇒ 质量 {MASS} g(ρ={RHO} kg/m³,apps/telehand/tools/gen_cad.py DESIGN.alu_density);"
            "★ 仿真侧为**包络盒**(几何/材料/质量在,安装孔与安装姿态未建模);"
            "★ 位置:助力模块分区(assist_y=0.32),板平面取 DXF 自身平面(XY),厚 {T} mm 沿 Z;"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {SRC})"
        ),
    },
    {
        "member": "plate_master_back",
        "part": "made-master-backplate",
        "part_role": "palm_backplate",
        "groups": ["hand"],
        "parent": "wearer_hand",
        "frame": "base",
        "offset": [-0.1, 0.0, -0.0025],
        "file_text": "media/dxf/master-backplate.dxf",
        "holes": ";孔:5×Ø12.8 轴塔 + 10×Ø4.6 + 2 腰形孔",
        "note": (
            "穿戴端掌板铝背板(激光切割 6061 {T} mm):外廓 {W}×{H} mm({FILE};"
            "外廓 {OUTLINE}{SIZE}{HOLES});净切割面积 {NET} mm² ⇒ 体积 {VOL} mm³ "
            "⇒ 质量 {MASS} g(ρ={RHO});"
            "★ 与打印掌板 made-master-palm-plate **叠合**(gen_cad.py dxf_master_backplate:"
            "『与打印掌板叠合,提高刚度 + 落安装点』)⇒ 是**独立件**(不是掌板的一部分)"
            "⇒ 仿真侧独立成员;叠合侧在 Z 负向(掌板之下);"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {SRC})"
        ),
    },
    {
        "member": "plate_master_palm",
        "part": "made-master-palm-plate",
        "part_role": "palm_plate",
        "groups": ["hand"],
        "parent": "wearer_hand",
        "frame": "base",
        "offset": [-0.1, 0.0, 0.005],
        "file_text": "media/stl/master-palm-plate.stl",
        "note": (
            "穿戴端掌板(FDM PA-CF:平板 + 走线槽 + 腕带座 + 5 个输出轴塔):"
            "STL {FILE} 包围盒 {W}×{H}×{D} mm;"
            "catalog/parts-made.json#{PART}:volume_mm3={VOL} ⇒ 质量 {MASS} g"
            "(ρ=1.10 g/cm³ = {RHO} kg/m³);"
            "★ 仿真侧为**包络盒**(轴塔/走线槽/腕带座的细部几何未建模)"
        ),
    },
    {
        "member": "plate_motor",
        "part": "made-motor-plate",
        "part_role": "motor_mount_plate",
        "groups": ["remote"],
        "parent": "scenario_cond",
        "frame": "base",
        "offset": [-0.1, 0.6, 0.03],
        "file_text": "media/dxf/motor-plate.dxf",
        "outline": "rrect(-W/2,0,W/2,{H}),W=DESIGN.motor_box_w={W}",
        "holes": ";孔:5×Ø23 电机法兰 + 5×Ø6.4 + 5×Ø4.2",
        "note": (
            "远端电机安装板(激光切割 6061 {T} mm):外廓 {W}×{H} mm({FILE};"
            "外廓 {OUTLINE}{SIZE}{HOLES});净切割面积 {NET} mm² ⇒ 体积 {VOL} mm³ "
            "⇒ 质量 {MASS} g(ρ={RHO});"
            "★ 登记发现:DXF 内 5 个 Ø23 法兰孔的 X(-22/0/22/44/66)超出外廓 X(-46..46)"
            "⇒ 生成器与板外形不自洽(不改 catalog,登记为发现);"
            "★ 位置:远端电机排(remote_y=0.6,电机轴高 z=0.03);"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {SRC})"
        ),
    },
    {
        "member": "plate_remote_back",
        "part": "made-remote-backplate",
        "part_role": "palm_backplate",
        "groups": ["remote"],
        "parent": "scenario_cond",
        "frame": "base",
        "offset": [-0.1, 0.7, -0.0025],
        "file_text": "media/dxf/remote-backplate.dxf",
        "holes": ";孔:5×Ø5.6 指根孔",
        "note": (
            "远端掌板铝背板(激光切割 6061 {T} mm):外廓 {W}×{H} mm({FILE};"
            "外廓 {OUTLINE}{SIZE}{HOLES});净切割面积 {NET} mm² ⇒ 体积 {VOL} mm³ "
            "⇒ 质量 {MASS} g(ρ={RHO});"
            "★ 与打印掌板 made-remote-palm-plate 叠合 ⇒ 独立件 ⇒ 仿真侧独立成员;"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {SRC})"
        ),
    },
    {
        "member": "plate_remote_palm",
        "part": "made-remote-palm-plate",
        "part_role": "palm_plate",
        "groups": ["remote"],
        "parent": "scenario_cond",
        "frame": "base",
        "offset": [-0.1, 0.7, 0.005],
        "file_text": "media/stl/remote-palm-plate.stl",
        "note": (
            "远端掌板(FDM PA-CF:5 指根座 + 电机盒口 + 相机座):"
            "STL {FILE} 包围盒 {W}×{H}×{D} mm;"
            "catalog/parts-made.json#{PART}:volume_mm3={VOL} ⇒ 质量 {MASS} g"
            "(ρ={RHO} kg/m³);"
            "★ 仿真侧为**包络盒**;位置取远端掌分区(remote_y=0.7,与 camera_palm 同侧)"
        ),
    },
    {
        "member": "bracket_wrist",
        "part": "made-wrist-bracket",
        "part_role": "wrist_bracket",
        "groups": ["hand"],
        "parent": "wearer_hand",
        "frame": "base",
        "offset": [-0.1, 0.075, 0.0],
        "file_text": "media/dxf/wrist-bracket.dxf",
        "holes": ";孔:2 腰形孔 14×6.2 + Ø6.4",
        "note": (
            "腕带铝支架(激光切割 6061 {T} mm):外廓 {W}×{H} mm({FILE};"
            "外廓 {OUTLINE}{SIZE}{HOLES});净切割面积 {NET} mm² ⇒ 体积 {VOL} mm³ "
            "⇒ 质量 {MASS} g(ρ={RHO});"
            "★ 位置:穿戴端(master)腕带处 —— 掌板(y=0)与臂段第一段(arm_y=0.15)之间;"
            "★ 仿真侧为包络盒;"
            "· 出处:catalog/parts-made.json#{PART}(几何文件 {SRC})"
        ),
    },
]


def _parts_made_index():
    """catalog/parts-made.json ⇒ (条目按 id, 清单版本串, 材料密度表)。

    ★ **版本串钉在"内容版本"上,不是"构建戳"上**:
      `catalog/parts-made.json` 的 `generated` 字段是 **CAD 生成器的构建戳**
      (`apps/telehand/tools/gen_cad.py`:`STAMP = datetime.date.today().isoformat()`)
      ⇒ 每跑一次 `gen_cad.py --check` 它就变成当天 ⇒ 拿它当版本号 ⇒
      **空间定义每天漂移**(而 `tools/p2-check.sh` 的 F1「build_space --check」会红)。
      ⇒ 版本串 = `schema` + **内容 as-of 日期**(CATALOG_AS_OF),并用**内容哈希自检**:
      内容真变了 ⇒ 直接报错(提示更新版本戳并重建空间),**不悄悄说谎**。
    """
    import hashlib

    with open(PARTS_MADE_PATH, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    items = {row["id"]: row for row in (doc.get("items") or []) if row.get("id")}
    payload = {
        "schema": doc.get("schema"),
        "materials": doc.get("materials"),
        "items": doc.get("items"),
    }
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    if digest != CATALOG_CONTENT_SHA256:
        raise ValueError(
            "catalog/parts-made.json 的**内容**变了(哈希 %s ≠ 钉住的 %s)⇒ "
            "请更新 build_space.py 的 CATALOG_AS_OF / CATALOG_CONTENT_SHA256 并重建空间"
            % (digest, CATALOG_CONTENT_SHA256))
    version = "%s (%s)" % (doc.get("schema"), CATALOG_AS_OF)
    return items, version, (doc.get("materials") or {})


def _material_density(material: str, materials: dict) -> float:
    """材料密度(kg/m³)：`materials[<material>].density_kg_m3`。

    ★ 目录里材料的**键**可能比条目的 `material` 短（"铝 6061-T6" vs "铝 6061-T6 3 mm"）
      ⇒ 先精确匹配、再取**最长前缀**；都读不到就报错（密度不许猜）。
    ★ 也可能反过来：条目的 `material` 比目录键**短**（外购铝管 "6061-T6" vs
      目录键 "铝 6061-T6"）⇒ 再取**最长包含**（material ⊂ key）；仍读不到就报错。
    """
    spec = materials.get(material)
    if spec is None:
        keys = [k for k in materials if material.startswith(k)]
        if keys:
            spec = materials[max(keys, key=len)]
    if spec is None:
        keys = [k for k in materials if material in k]
        if keys:
            spec = materials[max(keys, key=len)]
    if not isinstance(spec, dict) or spec.get("density_kg_m3") is None:
        raise ValueError("catalog 里读不到密度(材料=%r)" % material)
    return float(spec["density_kg_m3"])


# ---------------------------------------------------------------------------
# ★ F 切片(2026-12-27):**几何 → 质量/惯量** —— 臂管段与万向节
#
#   口径(每条都有出处;**不手填**):
#     · 零件 = 外购铝管 `alu-tube-6061-od25x2`
#              (apps/telehand/catalog/parts-mechanics.json · key_specs:
#               外径 25 mm · 壁厚 2 mm · 材料 6061-T6)
#     · 段长 = 臂节长 200 mm − 万向节让位 20 mm = **180 mm**
#              (= 导出网格的 bbox 长度 ⇒ 同一份长度,不许有第二份)
#     · 体积 = π·(R_o²−R_i²)·L,R_i = R_o − 壁 ⇒ **空心管**(物理件口径)
#     · 密度 = 2700 kg/m³(catalog/parts-made.json · materials[铝 6061-T6])
#     · 惯量 = 关节 i = Σ_{远端段 j}( m·d_ij² + I_cm,j )
#              · I_cm,j = m·[3(R_o²+R_i²)+L²]/12(空心圆柱绕自身横轴)
#              · d_ij  = (j−i−0.5)·节距(= 臂节长 200 mm)
#              ⇒ **直链全展开 = 上界**(弯曲构型下更小)
#
#   ★ 诚实边界:
#     · 导出网格是**实心代理**(Ø25×180 实心柱)⇒ 网格体积是物理件的 3.397 倍
#       ⇒ 网格真值**不可当质量用**;质量取物理件,口径差登记在册
#     · 远端手部/掌板/被抓物的质量**没有折合进惯量**
#     · 重量对动力学的影响仍**判不了**(内核没有重力/静置/自持原语)
# ---------------------------------------------------------------------------

TUBE_PART_ID = "alu-tube-6061-od25x2"
JOINT_CLEARANCE_M = 0.020   # 万向节让位(节长 200 mm → 管长 180 mm = 导出网格口径)


def _purchased_part(part_id: str, catalog: str = "parts-mechanics.json"):
    """外购件目录条目 + 该目录的出处标识(版本随目录走)。"""
    path = os.path.join(APP, "catalog", catalog)
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    for item in doc.get("items") or []:
        if item.get("id") == part_id:
            return item, {"id": "catalog/" + catalog,
                          "version": str(doc.get("catalog_version") or "")}
    raise ValueError("catalog/%s 里没有外购件:%s" % (catalog, part_id))


def _arm_tube_mass_inertia(arm: dict) -> dict:
    """臂管段质量 + 各万向节的**折合惯量** —— 由规范几何算(不手填)。

    ★ 尺寸以**参数真源**(params.arm.tube)为准,**交叉核对**外购目录的 key_specs
      (两处尺寸不许漂移;漂了报错,不静默取一个)。
    """
    item, cat_source = _purchased_part(TUBE_PART_ID)
    ks = item.get("key_specs") or {}
    od_mm = float(ks["outer_diameter_mm"])
    wall_mm = float(ks["wall_mm"])
    material = str(ks.get("material") or "")
    od = float(arm["tube"]["outer_diameter"]) * 1000.0
    wall = float(arm["tube"]["wall"]) * 1000.0
    if abs(od - od_mm) > 1e-9 or abs(wall - wall_mm) > 1e-9:
        raise ValueError(
            "臂管尺寸两处不一致:params=%g/%g mm vs 目录 %s=%g/%g mm"
            % (od, wall, TUBE_PART_ID, od_mm, wall_mm))

    _items, _ver, materials = _parts_made_index()
    density = _material_density(material, materials)

    length = float(arm["segment_length"]) - JOINT_CLEARANCE_M
    r_o = od_mm / 2000.0
    r_i = (od_mm - 2.0 * wall_mm) / 2000.0
    volume = math.pi * (r_o ** 2 - r_i ** 2) * length
    mass = volume * density
    i_cm = mass * (3.0 * (r_o ** 2 + r_i ** 2) + length ** 2) / 12.0

    n_seg = int(arm["segments"])
    pitch = float(arm["segment_length"])
    joint_inertia = {}
    for i in range(1, n_seg):
        d2 = 0.0
        cnt = 0
        for j in range(i + 1, n_seg + 1):
            d = (j - i - 0.5) * pitch
            d2 += d * d
            cnt += 1
        joint_inertia[i] = mass * d2 + cnt * i_cm

    solid_ratio = (r_o ** 2) / (r_o ** 2 - r_i ** 2)
    basis = (
        "臂管段质量 = 空心管 ∅%g×壁%g × 长%g mm ⇒ V=%.4e m³ × ρ%g kg/m³ = %.6f kg"
        "(外购目录 %s · 密度取 parts-made materials[铝 6061-T6]);"
        "关节折合惯量 = Σ_远端段(m·d²+I_cm),d=(j−i−0.5)×%g mm,I_cm=m[3(Ro²+Ri²)+L²]/12"
        "(直链全展开=上界);★ 导出网格是实心代理(体积是物理件的 %.3f 倍)⇒ 网格真值不可当质量用;"
        "★ 远端手部/负载质量未折合;★ 重量对动力学的影响判不了(内核无重力/静置/自持原语)"
        % (od_mm, wall_mm, length * 1000.0, volume, density, mass,
           TUBE_PART_ID, pitch * 1000.0, solid_ratio)
    )
    return {
        "mass_kg": round(mass, 6),
        "volume_m3": volume,
        "length_m": length,
        "density": density,
        "i_cm": i_cm,
        "joint_inertia": joint_inertia,
        "basis": basis,
        "source": cat_source,
    }


def _plate_thickness_mm(material: str, materials: dict) -> float:
    """板厚(mm)：从 catalog 的**材料规格**读（如 "铝 6061-T6 3 mm"）。

    ★ 读不到就报错 —— 板厚**不许猜**（第二份尺寸真源的入口就在这里）。
      口径与 `tools/gen_mesh_parts.py` 的 `catalog_plate_thickness_mm` 一致。
    """
    import re

    candidates = [material]
    spec = materials.get(material)
    if isinstance(spec, dict):
        candidates.append(str(spec.get("process") or ""))
        candidates.append(str(spec.get("note") or ""))
    for text in candidates:
        found = re.search(r"(\d+(?:\.\d+)?)\s*mm", text)
        if found:
            return float(found.group(1))
    raise ValueError("catalog 里读不到板厚(材料=%r)" % material)


def _stl_bbox_mm(path: str):
    """STL 顶点包围盒(mm) —— 件几何的真值（catalog `file` 指向它）。"""
    import re
    import struct

    data = open(path, "rb").read()
    if len(data) < 84:
        return None
    head = data[:80].lstrip()
    if head[:5].lower() == b"solid" and b"facet" in data[:512]:
        nums = re.findall(rb"vertex\s+([-0-9.eE+]+)\s+([-0-9.eE+]+)\s+([-0-9.eE+]+)", data)
        verts = [(float(a), float(b), float(c)) for a, b, c in nums]
    else:
        count = struct.unpack("<I", data[80:84])[0]
        off = 84
        verts = []
        for _ in range(count):
            if off + 50 > len(data):
                break
            vals = struct.unpack("<12fH", data[off:off + 50])
            off += 50
            for k in range(3):
                verts.append((vals[3 + k * 3], vals[4 + k * 3], vals[5 + k * 3]))
    if not verts:
        return None
    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    zs = [v[2] for v in verts]
    return (max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))


def _dxf_cut_loops(path: str):
    """DXF 的 **CUT 层**实体 ⇒ 闭合环（点列，mm）。

    ★ 口径：只取**切割轮廓**实体（LINE/ARC/CIRCLE）；`ENGRAVE` 图层是刻字 ⇒ 不算。
      弧按 24 段折线化、圆按 48 段折线化；按端点相接把实体串成闭环。
    ★ 与 2026-12-09 建空间时用的算法**逐行同源**（同一份推导链 ⇒ 同样的数）。
    """
    import math

    import ezdxf

    def points_of(entity):
        kind = entity.dxftype()
        if kind == "LINE":
            start = entity.dxf.start
            end = entity.dxf.end
            return [(start.x, start.y), (end.x, end.y)]
        if kind == "ARC":
            center = entity.dxf.center
            radius = entity.dxf.radius
            a0 = math.radians(entity.dxf.start_angle)
            a1 = math.radians(entity.dxf.end_angle)
            if a1 <= a0:
                a1 += 2.0 * math.pi
            out = []
            for i in range(25):
                angle = a0 + (a1 - a0) * i / 24.0
                out.append((center.x + radius * math.cos(angle),
                            center.y + radius * math.sin(angle)))
            return out
        if kind == "CIRCLE":
            center = entity.dxf.center
            radius = entity.dxf.radius
            return [(center.x + radius * math.cos(2.0 * math.pi * i / 48.0),
                     center.y + radius * math.sin(2.0 * math.pi * i / 48.0))
                    for i in range(48)]
        return []

    document = ezdxf.readfile(path)
    entities = [e for e in document.modelspace() if e.dxf.layer == "CUT"]
    segments = []
    for entity in entities:
        pts = points_of(entity)
        if len(pts) >= 2:
            segments.append(pts)
    segments.sort(key=lambda s: -len(s))
    remaining = list(segments)
    loops = []
    while remaining:
        loop = list(remaining.pop(0))
        changed = True
        while changed:
            changed = False
            for i, seg in enumerate(remaining):
                if abs(loop[-1][0] - seg[0][0]) < 1e-6 and abs(loop[-1][1] - seg[0][1]) < 1e-6:
                    loop += seg[1:]
                    remaining.pop(i)
                    changed = True
                    break
                if abs(loop[-1][0] - seg[-1][0]) < 1e-6 and abs(loop[-1][1] - seg[-1][1]) < 1e-6:
                    loop += seg[-2::-1]
                    remaining.pop(i)
                    changed = True
                    break
                if abs(loop[0][0] - seg[-1][0]) < 1e-6 and abs(loop[0][1] - seg[-1][1]) < 1e-6:
                    loop = seg[:-1] + loop
                    remaining.pop(i)
                    changed = True
                    break
                if abs(loop[0][0] - seg[0][0]) < 1e-6 and abs(loop[0][1] - seg[0][1]) < 1e-6:
                    loop = seg[-2::-1] + loop
                    remaining.pop(i)
                    changed = True
                    break
        loops.append(loop)
    return loops


def _loop_area_mm2(loop) -> float:
    """闭合环面积（mm²，鞋带公式）。"""
    total = 0.0
    for i in range(len(loop)):
        x1, y1 = loop[i]
        x2, y2 = loop[(i + 1) % len(loop)]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


def _dxf_cut_geometry(path: str):
    """DXF ⇒ (净切割面积 mm², 外廓包围盒 (x0, y0, x1, y1) mm)。

    ★ **净切割面积** = 外廓环面积 − Σ(孔/槽环面积)（孔与槽都扣）。
      外廓 = 面积最大的那个环（= 外形；内部孔/槽的环更小）。
    """
    loops = _dxf_cut_loops(path)
    if not loops:
        raise ValueError("DXF 里没有 CUT 层轮廓:%s" % path)
    outer = max(loops, key=_loop_area_mm2)
    net = _loop_area_mm2(outer) - sum(
        _loop_area_mm2(l) for l in loops if l is not outer)
    xs = [p[0] for p in outer]
    ys = [p[1] for p in outer]
    return net, (min(xs), min(ys), max(xs), max(ys))


def _fmt_mm(value: float) -> str:
    """毫米数的统一写法（整数不带小数点；小数保留原样）。"""
    return "%g" % value


def build_made_part_members() -> list:
    """7 个自制件成员（板件 5 + 掌板 2）—— 几何/材料/质量全部从 catalog 真源读。

    ★ 与 `build_members` 的既有成员**分开构造**：这 7 件的属性集合是**件级口径**
      （part_source / mass_kg 逐件出处），不走"几何包络 + 资产绑定"的通用分支。
    """
    items, parts_made_version, materials = _parts_made_index()
    catalog_source = {"id": "catalog/parts-made.json", "version": parts_made_version}
    out = []
    for spec in MADE_PART_MEMBERS:
        item = items.get(spec["part"])
        if item is None:
            raise ValueError("catalog/parts-made.json 里没有件:%s" % spec["part"])
        relative = item.get("file") or ""
        if not relative:
            raise ValueError("catalog 条目没有真源文件:%s" % spec["part"])
        source_path = os.path.join(APP, relative)
        material = str(item.get("material") or "")
        density = _material_density(material, materials)
        if relative.lower().endswith(".dxf"):
            net, (x0, y0, x1, y1) = _dxf_cut_geometry(source_path)
            thickness = _plate_thickness_mm(material, materials)
            net = round(net, 1)
            volume = net * thickness
            w = x1 - x0
            h = y1 - y0
            d = thickness
            outline = spec.get("outline") or "rrect({X0},{Y0},{X1},{Y1})"
            outline = outline.format(X0=_fmt_mm(x0), Y0=_fmt_mm(y0),
                                     X1=_fmt_mm(x1), Y1=_fmt_mm(y1),
                                     W=_fmt_mm(w), H=_fmt_mm(h))
            size_text = "" if spec.get("outline") else " ⇒ %s×%s" % (_fmt_mm(w), _fmt_mm(h))
        else:
            box = _stl_bbox_mm(source_path)
            if box is None:
                raise ValueError("读不出 STL 包围盒:%s" % relative)
            w, h, d = box
            volume = float(item.get("volume_mm3") or 0.0)
            outline = ""
            size_text = ""
        mass = round(volume * density * 1e-9, 5)
        note = spec["note"].format(
            W=_fmt_mm(w), H=_fmt_mm(h), D=_fmt_mm(d),
            T=_fmt_mm(d) if relative.lower().endswith(".dxf") else "",
            FILE=spec.get("file_text") or relative,
            OUTLINE=outline, SIZE=size_text, HOLES=spec.get("holes") or "",
            NET="%.1f" % net if relative.lower().endswith(".dxf") else "",
            VOL="%.1f" % volume, MASS="%.2f" % (volume * density * 1e-6),
            RHO=_fmt_mm(density), PART=spec["part"], SRC=relative,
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
                "value": ("件 %s · 真源 apps/telehand/catalog/parts-made.json · "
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


def build_members(p: dict) -> list:
    hand = p["hand"]
    arm = p["arm"]
    remote = p["remote"]
    assist = p["assist"]
    members = []

    def member(mid, groups, attrs):
        out_attrs = {}
        for name, (value, dim) in attrs.items():
            out_attrs[name] = {"dim": dim, "value": value, "source": SRC}
        members.append(
            {
                "id": mid,
                "pose": {"position": [0.0, 0.0, 0.0]},
                "env_accept": ["inertial"],
                "groups": groups,
                "vars": {},
                "attrs": out_attrs,
            }
        )
        return members[-1]

    phal = hand["phalange_len"]
    finger_len = phal["proximal"] + phal["middle"] + phal["distal"]
    shaft = hand["shaft"]

    # ★ 情景条件成员：变体覆盖必须写成 `<量名>@<归属模式>:<作用对象标识>`
    #   ⇒ "scenario.remote_mode" 这种键不合法（实测报错）⇒ 情景条件落成**成员属性**，
    #   变体按 `remote_mode@member:scenario_cond` 覆盖。
    sc = p["scenario"]
    member(
        "scenario_cond",
        ["control"],
        {
            "remote_mode": (sc["remote_mode"], None),
            "assist_location": (sc["assist_location"], None),
            "assist_enabled": (1.0 if sc["assist_enabled"] else 0.0, None),
            "arm_power_path": (sc["arm_power_path"], None),
            "bend_deg_per_joint": (sc["bend_deg_per_joint"], None),
        },
    )

    for f in FINGERS:
        k = hand["link_ratio"][f]
        member(
            "hand_finger_%s" % f,
            ["hand"],
            {
                "finger": (f, None),
                "phalanx_proximal": (phal["proximal"], "m"),
                "phalanx_middle": (phal["middle"], "m"),
                "phalanx_distal": (phal["distal"], "m"),
                "finger_len": (finger_len, "m"),
                "link_ratio": (k, None),
                "effective_radius": (shaft["finger_effective_radius"][f], "m"),
                "tip_force_max": (hand["human_fingertip_force_max"], "N"),
                "glove_size": ("M", None),
            },
        )
        member(
            "glove_link_%s" % f,
            ["hand", "transmission"],
            {
                "finger": (f, None),
                "part_role": ("glove_rope_drive", None),
                "link_ratio": (k, None),
                "rope_drum_radius": (shaft["shaft_drum_radius_by_finger"][f], "m"),
                "finger_radius": (shaft["finger_effective_radius"][f], "m"),
                "rope_travel": (shaft["rope_travel"][f], "m"),
                "tensioner_force": (shaft["tensioner"]["force"], "N"),
                "transmission_efficiency": (0.85, None),
                "backlash_deg": (shaft["backlash_deg"], None),
                "rope_diameter": (arm["cable"]["inner_diameter"], "m"),
            },
        )
        member(
            "master_shaft_%s" % f,
            ["hand", "transmission"],
            {
                "finger": (f, None),
                "part_role": ("master_drive", None),
                "shaft_diameter": (shaft["diameter"], "m"),
                "command_drum_radius": (shaft["command_drum_radius"], "m"),
                "rope_drum_radius": (shaft["shaft_drum_radius_by_finger"][f], "m"),
                "travel_deg": (shaft["travel_by_finger_deg"][f], None),
                "encoder_bits": (shaft["encoder"]["bits"], None),
                "encoder_resolution_deg": (shaft["encoder"]["resolution_deg"], None),
                "link_ratio": (k, None),
                "transmission_efficiency": (0.85, None),
                "backlash_deg": (shaft["backlash_deg"], None),
            },
        )
        member(
            "encoder_%s" % f,
            ["hand", "sensor"],
            {
                "finger": (f, None),
                "part_role": ("angle_sensor", None),
                "bits": (shaft["encoder"]["bits"], None),
                "resolution_deg": (shaft["encoder"]["resolution_deg"], None),
                "shaft_diameter": (shaft["diameter"], "m"),
                "link_ratio": (k, None),
                "transmission_efficiency": (0.85, None),
                "backlash_deg": (shaft["backlash_deg"], None),
            },
        )
        member(
            "cable_%s" % f,
            ["arm"],
            {
                "finger": (f, None),
                "part_role": ("bowden_inner", None),
                "inner_diameter": (arm["cable"]["inner_diameter"], "m"),
                "outer_diameter": (arm["cable"]["outer_diameter"], "m"),
                "material": (arm["cable"]["material"], None),
                "friction_coef": (arm["cable"]["friction_coef_design"], None),
                "friction_coef_nominal": (arm["cable"]["friction_coef"], None),
                "stretch_k": (arm["cable"]["stretch_k"], "N"),
                "total_length": (arm["cable"]["total_length"], "m"),
                "pre_tension": (arm["cable"]["pre_tension"], "N"),
                "breaking_load": (arm["cable"]["breaking_load"], "N"),
            },
        )
        member(
            "remote_motor_%s" % f,
            ["remote"],
            {
                "finger": (f, None),
                "part_role": ("remote_drive", None),
                "voltage": (remote["motor"]["voltage"], None),
                "gear_ratio": (remote["motor"]["gear_ratio"], None),
                "force_stage_ratio": (remote["force_stage_ratio"]["force"], None),
                "stall_torque": (remote["motor"]["stall_torque"], "N*m"),
                "limit_current": (remote["motor"]["limit_current"], None),
                "motor_kv": (30.0, None),
                "motor_r": (12.0, None),
            },
        )
        member(
            "remote_spool_%s" % f,
            ["remote"],
            {
                "finger": (f, None),
                "part_role": ("tendon_spool", None),
                "spool_diameter": (remote["spool_diameter"], "m"),
                "spool_radius": (remote["spool_radius"], "m"),
                "encoder_bits": (remote["encoder"]["bits"], None),
                "encoder_resolution_deg": (remote["encoder"]["resolution_deg"], None),
                "encoder_mounted_on": (remote["encoder"]["mounted_on"], None),
            },
        )
        member(
            "remote_link_%s" % f,
            ["remote"],
            {
                "finger": (f, None),
                "part_role": ("tendon_link", None),
                "finger_len": (remote["finger_len"][f], "m"),
                "tendon_moment_arm": (remote["tendon_moment_arm"], "m"),
                "finger_ratio": (remote["finger_len"][f] / remote["tendon_moment_arm"], None),
                "tendon_diameter": (remote["tendon"]["diameter"], "m"),
            },
        )
        member(
            "remote_finger_%s" % f,
            ["remote"],
            {
                "finger": (f, None),
                "part_role": ("remote_finger", None),
                "finger_len": (remote["finger_len"][f], "m"),
                "tip_force_target": (remote["tip_force_target"]["force"], "N"),
                "resolution": (remote["resolution"]["micro"], "m"),
            },
        )
        member(
            "pad_%s" % f,
            ["remote"],
            {
                "finger": (f, None),
                "part_role": ("finger_pad", None),
                "pad_stiffness": (2.0e5, "N/m"),
                "pad_area": (8.0e-5, "m^2"),
                "friction_coef": (0.7, None),
            },
        )

    # ★ F 切片(2026-12-27):质量/惯量**由规范几何算**(不手填)——
    #   外购铝管规格 × 密度 × 段长 ⇒ 段质量;远端链折合 ⇒ 关节等效惯量。
    tube_phys = _arm_tube_mass_inertia(arm)

    for i in range(1, arm["segments"] + 1):
        m = member(
            "arm_seg_%d" % i,
            ["arm"],
            {
                "seg_index": (float(i), None),
                "part_role": ("arm_segment", None),
                "seg_len": (arm["segment_length"], "m"),
                "tube_outer_diameter": (arm["tube"]["outer_diameter"], "m"),
                "tube_wall": (arm["tube"]["wall"], "m"),
                "material": (arm["tube"]["material"], None),
                "mass": (tube_phys["mass_kg"], "kg"),
                "mass_basis": (tube_phys["basis"], None),
            },
        )
        m["attrs"]["mass_basis"]["source"] = tube_phys["source"]
    for i in range(1, arm["segments"]):
        m = member(
            "arm_joint_%d" % i,
            ["arm"],
            {
                "seg_index": (float(i), None),
                "part_role": ("hooke_joint", None),
                "joint_type": (arm["joint"]["type"], None),
                "max_bend_deg": (arm["joint"]["max_bend_deg"], None),
                "inertia": (round(tube_phys["joint_inertia"][i], 9), None),
                "inertia_basis": (tube_phys["basis"], None),
                "damping": (0.02, None),
                "limit_low": (-arm["joint"]["max_bend_deg"], None),
                "limit_high": (arm["joint"]["max_bend_deg"], None),
                "max_torque": (arm["joint"]["max_torque"], "N*m"),
            },
        )
        m["attrs"]["inertia_basis"]["source"] = tube_phys["source"]
    for i in range(1, arm["segments"] + 1):
        member(
            "arm_guide_%d" % i,
            ["arm"],
            {
                "seg_index": (float(i), None),
                "part_role": ("guide_pulley", None),
                "pulley_diameter": (arm["guide_pulley"]["diameter"], "m"),
                "pulley_r": (arm["guide_pulley"]["diameter"] / 2.0, "m"),
                "wrap_angle": (arm["guide_pulley"]["wrap_deg_per_seg"], None),
                "friction_coef": (arm["cable"]["friction_coef_design"], None),
                "bend_radius": (arm["cable"]["bend_radius"], "m"),
            },
        )
        member(
            "arm_tensioner_%d" % i,
            ["arm"],
            {
                "seg_index": (float(i), None),
                "part_role": ("constant_force_tensioner", None),
                "spring_k": (arm["tensioner"]["spring_k"], "N/m"),
                "preload": (arm["tensioner"]["preload"], "N"),
                "take_up": (0.002, "m"),
            },
        )

    member(
        "clutch",
        ["assist"],
        {
            "part_role": ("overrunning_clutch", None),
            "clutch_type": (assist["clutch_type"], None),
            "clutch_side": (assist["clutch_side"], None),
            "count": (float(assist["clutches"]), None),
            "capacity": (assist["clutch_capacity"], "N*m"),
            "drum_radius": (assist["clutch_drum_radius"], "m"),
            "band_wrap_deg": (assist["band_wrap_deg_per_drum"], None),
            "band_friction_coef": (assist["band_friction_coef"], None),
            "distribution": (assist["distribution"], None),
            "efficiency": (assist["clutch_efficiency"], None),
        },
    )
    member(
        "assist_spring",
        ["assist"],
        {
            "part_role": ("assist_spring", None),
            "spring_k": (assist["spring_k"], "N/m"),
            "preload": (assist["spring_preload"], "N"),
            "stroke": (assist["spring_stroke"], "m"),
            "max_force": (assist["spring_max_force"], "N"),
            "free_len": (0.060, "m"),
        },
    )
    member(
        "assist_motor",
        ["assist"],
        {
            "part_role": ("assist_winch", None),
            "voltage": (assist["motor"]["voltage"], None),
            "gear_ratio": (assist["motor"]["gear_ratio"], None),
            "no_load_rpm": (assist["motor"]["no_load_rpm"], None),
            "drum_diameter": (assist["motor"]["drum_diameter"], "m"),
            "stall_torque": (assist["motor"]["stall_torque"], "N*m"),
            "limit_current": (assist["motor"]["limit_current"], None),
            "motor_kv": (25.0, None),
            "motor_r": (10.0, None),
            "efficiency": (assist["motor"]["eff"], None),
        },
    )
    member(
        "object",
        ["remote"],
        {
            "part_role": ("target_object", None),
            "mass": (remote["object_mass"], "kg"),
            "object_stiffness": (1.0e5, "N/m"),
            "friction_coef": (0.6, None),
        },
    )
    member(
        "camera_wrist",
        ["sensor"],
        {
            "part_role": ("camera", None),
            "type": (remote["camera"]["wrist"]["type"], None),
            "fps": (float(remote["camera"]["wrist"]["fps"]), None),
            "width": (float(remote["camera"]["wrist"]["resolution"][0]), None),
            "height": (float(remote["camera"]["wrist"]["resolution"][1]), None),
        },
    )
    member(
        "camera_palm",
        ["sensor"],
        {
            "part_role": ("camera", None),
            "type": (remote["camera"]["palm"]["type"], None),
            "fps": (float(remote["camera"]["palm"]["fps"]), None),
            "width": (float(remote["camera"]["palm"]["resolution"][0]), None),
            "height": (float(remote["camera"]["palm"]["resolution"][1]), None),
        },
    )
    # ★ 渲染向相机成员(SP-43「传感器=成员」;visual-binding-spec §2.2):renderkit
    #   的 read_camera 按 id=camera 读内参(渲染向参数:分辨率/像元/焦距)。
    #   camera_wrist / camera_palm 是真实零件成员;本成员是**观测口径**的挂点,
    #   全部属性都是渲染向 —— 没有任何物理函数读它 ⇒ 判定结论不变(Q4/§2.2 硬规则)。
    member(
        "camera",
        ["camera", "sensor"],
        {
            "part_role": ("camera", None),
            "type": (remote["camera"]["wrist"]["type"], None),
            "resolution_x_px": (float(remote["camera"]["wrist"]["resolution"][0]), None),
            "resolution_y_px": (float(remote["camera"]["wrist"]["resolution"][1]), None),
            # 像元 2.2 μm / 焦距 3.0 mm:OpenMV H7 族(OV5640)工程估算,与行程无关
            "pixel_size_um": (2.2, None),
            "lens_focal_len": (0.003, "m"),
        },
    )

    # ★ **人手参照体成员**(2026-12-25 · task-56 / ADR-0072):17 件参照体的归属成员。
    #   · `own_part=false` ⇒ 不画本体件(避免与产品件几何重叠)
    #   · `role=reference` ⇒ **参照体不是产品件** ⇒ 导出/下单包/BOM 默认按 role 过滤掉这 17 件
    #   · 几何由 tools/package/build_telehand_hand.py 按 catalog/params.json#/hand 生成
    #     (规范几何基准 assets/meshes/wearer_*.mesh.json)⇒ 本成员只声明**归属与角色**,不声明尺寸
    member(
        "wearer_hand",
        ["reference"],
        {
            "role": ("reference", None),
            "note": ("人手参照体(腕+掌+5指×3节;解剖参数出处 params#/hand;资产由 "
                     "tools/package/build_telehand_hand.py 生成)", None),
        },
    )

    # ★ 成员几何属性(visual-binding-spec §2.1:几何是带量纲的**属性**,住在成员上;
    #   视觉映射表 catalog/visual-map.json 的 parts[].size 留 null ⇒ 继承这里 ⇒
    #   几何单一真源在本生成器)。全部渲染向,没有物理函数读 geom_* ⇒ 判定不变。
    flen = remote["finger_len"]
    # ★ 2026-12-25 穿戴态常量:指宽(lead 校核值 · 与 tools/package/build_telehand_hand.py 同源)
    #   · 指套壁厚 1.6mm(layout-and-fixture.md §C1)
    #   · 指令索套管长 1016mm(主端绳鼓 Y=+48 → 远端卷筒 Y=-968)
    FINGER_W = {"thumb": 0.024, "index": 0.018, "middle": 0.019,
                 "ring": 0.018, "pinky": 0.016}
    WALL = 0.0016
    CABLE_LEN = 1.016
    spool_d = remote["spool_diameter"]
    seg = arm["segment_length"]
    tube = arm["tube"]["outer_diameter"]
    geom = {}
    for f in FINGERS:
        x_len = hand["phalange_len"]
        shell_len = x_len["proximal"] + x_len["middle"] + x_len["distal"]
        # ★ 2026-12-25 穿戴态:指套**长轴改 Y**(手指朝向)· 横截面按「指宽 + 2×壁厚 1.6」
        #   (否则 32mm 方壳与 22mm 指距互相穿模 ⇒ 实测渲染里 5 个指套糊成一块)
        _sw = FINGER_W[f] + 2 * WALL
        geom[f"hand_finger_{f}"] = (_sw, shell_len, _sw,
            f"指套外廓盒:长轴=Y(手指朝向)· 长=三指节链长 {shell_len*1000:.0f}mm"
            f" · 横截面=指宽 {FINGER_W[f]*1000:.0f} + 2×壁厚 {WALL*1000:.1f} = {_sw*1000:.1f}mm")
        geom[f"glove_link_{f}"] = (0.020, 0.020, 0.008, "导向滑轮 ∅20×8(686ZZ 宽度量级)· 轴心=绳平面 Z=16 · 装在指套基部内")
        geom[f"master_shaft_{f}"] = (0.034, 0.034, 0.016, "绳鼓:shaft_drum_radius_by_finger 最大 16.67mm ⇒ ∅33,厚 16mm(media/stl shaft-drum-* 实测长 15.6)")
        geom[f"encoder_{f}"] = (0.022, 0.018, 0.010, "AS5600 磁编码器模块 18×22mm 量级(parts-motors encoder-as5600)")
        geom[f"cable_{f}"] = (0.005, CABLE_LEN, 0.005, "指令索套管 ∅5 · 长轴=Y · 长=主端绳鼓 Y=+48 → 臂上导向轮 ×5 → 远端卷筒 Y=-968 ⇒ 1016mm(与 catalog/worn-layout.json 同源)")
        geom[f"remote_motor_{f}"] = (0.0204, 0.0204, 0.0389, "N20 减速电机输出 ∅20.4×38.9(parts-motors gearmotor-n20-12v-30)")
        geom[f"remote_spool_{f}"] = (spool_d, spool_d, 0.012, "远端卷筒 ∅8(parts-motors spool-remote-8;remote.spool_diameter)")
        geom[f"remote_link_{f}"] = (0.050, 0.039, 0.006, "杠杆连杆板:media/stl remote-link-prox-* 实测最大 49.7×38.63×6 ⇒ 包络盒")
        geom[f"remote_finger_{f}"] = (0.018, flen[f], 0.018, f"远端指身:remote.finger_len/{f} · 长轴=Y(与远端掌板的指尖向一致)")
        geom[f"pad_{f}"] = (0.016, 0.016, 0.006, "指垫(parts-made finger-pad-soft/hard)")
    for i in range(1, 6):
        geom[f"arm_seg_{i}"] = (tube, seg - 0.02, tube, "铝管 ∅25 × 180mm(节长 200 留 20mm 万向节让位)· 长轴=Y(臂沿 -Y 延伸)")
        geom[f"arm_guide_{i}"] = (0.036, 0.036, 0.044, "导向轮座:media/stl guide-pulley-bracket 实测 15×33×42.5 ⇒ 包络盒 36×36×44")
        geom[f"arm_tensioner_{i}"] = (0.036, 0.022, 0.022, "张紧座(arm.tensioner k=50 preload=2N)")
        if i < 5:
            geom[f"arm_joint_{i}"] = (0.034, 0.043, 0.034, "万向节:media/stl joint-yoke 实测 43×10×18 ⇒ 包络盒 34×43×34 · 长轴=Y(与臂同向)")
    geom["clutch"] = (0.050, 0.040, 0.040, "单向棘轮离合座(parts-made clutch-housing;鼓 ∅8)")
    geom["assist_spring"] = (0.030, 0.030, 0.040, "助力弹簧:stroke 40mm(assist.spring_stroke)")
    geom["assist_motor"] = (0.092, 0.046, 0.034, "助力电机+减速箱:media/stl motor-box 实测 92×46×34 ⇒ 包络盒(parts-motors gearmotor-12v-100-assist)")
    geom["object"] = (0.080, 0.080, 0.080, "抓取物 0.5kg,80mm 立方示意(remote.object_mass)")
    geom["camera_wrist"] = (0.046, 0.031, 0.031, "腕部相机+抱箍座:media/stl camera-mount-wrist 实测 28×30.15×30 ⇒ 包络盒 46×31×31(本体 OpenMV H7 Plus)")
    geom["camera_palm"] = (0.036, 0.036, 0.011, "掌部相机 OpenMV H4 Plus 36×36mm 量级(parts-electronics camera-openmv-h4)")
    geom["camera"] = (0.045, 0.020, 0.020, "主观测相机本体(观测口径成员;内参为渲染向属性,§2.2)")
    for m in members:
        g = geom.get(m["id"])
        if g is not None:
            sx, sy, sz, note = g
            m["attrs"]["geom_shape"] = {"dim": None, "value": "box", "source": SRC}
            m["attrs"]["geom_size_x"] = {"dim": "m", "value": sx, "source": SRC}
            m["attrs"]["geom_size_y"] = {"dim": "m", "value": sy, "source": SRC}
            m["attrs"]["geom_size_z"] = {"dim": "m", "value": sz, "source": SRC}
            m["attrs"]["geom_note"] = {"dim": None, "value": note, "source": SRC}

    # ★ 逐实体绑定(spec f-assembly-spec §6/§8/L4):asset-stl(真几何资产)+ 挂接树
    ASSET_BINDINGS = {
        "master_shaft_thumb": "media/stl/shaft-drum-thumb.stl",
        "master_shaft_index": "media/stl/shaft-drum-index.stl",
        "master_shaft_middle": "media/stl/shaft-drum-middle.stl",
        "master_shaft_ring": "media/stl/shaft-drum-ring.stl",
        "master_shaft_pinky": "media/stl/shaft-drum-pinky.stl",
        "clutch": "media/stl/clutch-housing.stl",
        "arm_guide_1": "media/stl/guide-pulley-bracket.stl",
        "arm_guide_2": "media/stl/guide-pulley-bracket.stl",
        "arm_guide_3": "media/stl/guide-pulley-bracket.stl",
        "arm_guide_4": "media/stl/guide-pulley-bracket.stl",
        "arm_guide_5": "media/stl/guide-pulley-bracket.stl",
        "arm_tensioner_1": "media/stl/arm-tensioner-seat.stl",
        "arm_tensioner_2": "media/stl/arm-tensioner-seat.stl",
        "arm_tensioner_3": "media/stl/arm-tensioner-seat.stl",
        "arm_tensioner_4": "media/stl/arm-tensioner-seat.stl",
        "arm_tensioner_5": "media/stl/arm-tensioner-seat.stl",
        "camera_wrist": "media/stl/camera-mount-wrist.stl",
        "camera_palm": "media/stl/camera-mount-palm.stl",
        "assist_motor": "media/stl/motor-box.stl",
    }
    for f in FINGERS:
        ASSET_BINDINGS[f"pad_{f}"] = "media/stl/finger-pad-soft.stl"
        ASSET_BINDINGS[f"hand_finger_{f}"] = f"media/stl/sleeve-proximal-{f}.stl"
        # 理线卡(真几何资产,挂在索路成员上)
        ASSET_BINDINGS[f"cable_{f}"] = "media/stl/cable-clip.stl"
        ASSET_BINDINGS[f"remote_link_{f}"] = f"media/stl/remote-link-mid-{f}.stl"
    # 运动绑定:placement 读 Run 快照量(远端指 = 主端指令角镜像;臂节 = 弯折角)
    PLACEMENT_BINDINGS = {}
    for f in FINGERS:
        PLACEMENT_BINDINGS[f"remote_finger_{f}"] = (
            f"shaft_angle_out@pair:glove_link_{f}+master_shaft_{f}", "rotate-x",
        )
    # ★ **手腕转动** ⇒ 人手参照体(= 腕坐标系)绕 z 转 ⇒ 戴在它下面的件(指套/掌板/臂)
    #   一起转 ⇒ ⇒ 「设备跟着手运动」在**位姿轨**上也成立(不只是功能轨)。
    PLACEMENT_BINDINGS["wearer_hand"] = (
        "joint_angle_cmd@pair:scenario_cond+wearer_hand", "rotate-z",
    )
    for i in range(1, 6):
        PLACEMENT_BINDINGS[f"arm_seg_{i}"] = (
            f"bend_angle@pair:arm_guide_{i}+arm_seg_{i}", "rotate-y",
        )

    # ★ 挂接树(spec f-assembly-spec §8):placement = 挂接树上保距映射的复合
    #   geometry.placement = {parent, frame, offset(米,父本地质系)}
    #   根唯一 = scenario_cond(绝对位=定义 pose 0,0,0);其余全部挂树 ⇒ 父动子随。
    #   frame 声明配合基准:flush+z:<gap> = 沿 z 贴合;shaft-x:3 = 轴孔 ∅3/φ3。
    xg = lambda i: -0.24 + i * 0.07
    TREE = {}
    # ★ **「戴在手上」= 挂在人手参照体(wearer_hand)下**(2026-12-26 · ADR-0073)
    #   ⇒ wearer_hand 是**腕坐标系**(原点 = 腕)⇒ 手腕转动 ⇒ 下面这些件一起转。
    #   ⇒ **偏移一律不变**( wearer_hand 也在原点 ⇒ 绝对位逐件不变 ⇒ 跨通道对账不受影响)。
    WORN = "wearer_hand"
    for i, f in enumerate(FINGERS):
        x = xg(i)
        fl = flen[f]
        TREE[f"hand_finger_{f}"] = (WORN, "base", [x, 0.0, 0.0425])
        TREE[f"glove_link_{f}"] = (f"hand_finger_{f}", "mount", [0.045, 0.0, -0.0325])
        TREE[f"master_shaft_{f}"] = (f"glove_link_{f}", "mount", [-0.045, -0.060, 0.010])
        TREE[f"encoder_{f}"] = (f"master_shaft_{f}", "mount", [0.0, -0.045, -0.015])
        TREE[f"cable_{f}"] = (f"hand_finger_{f}", "mount", [0.055, 0.055, 0.1325])
        TREE[f"remote_motor_{f}"] = ("scenario_cond", "base", [x, 0.60, 0.030])
        TREE[f"remote_spool_{f}"] = (f"remote_motor_{f}", "shaft-x:3", [0.0, -0.035, 0.0])
        TREE[f"remote_link_{f}"] = (f"remote_motor_{f}", "mount", [0.0, 0.035, 0.0])
        TREE[f"remote_finger_{f}"] = ("scenario_cond", "base", [x, 0.70, fl / 2.0])
        TREE[f"pad_{f}"] = (f"remote_finger_{f}", "flush+z:0", [0.0, 0.0, fl / 2.0 + 0.003])
    # ★ 人手参照体本身 = **腕坐标系**(原点 = 腕)⇒ 它的转动带动下面所有件
    TREE["wearer_hand"] = ("scenario_cond", "base", [0.0, 0.0, 0.0])
    TREE["arm_seg_1"] = (WORN, "base", [0.10, 0.15, 0.10])
    for i in range(1, 5):
        TREE[f"arm_joint_{i}"] = (f"arm_seg_{i}", "mount", [0.100, 0.0, 0.0])
        TREE[f"arm_seg_{i + 1}"] = (f"arm_joint_{i}", "mount", [0.100, 0.0, 0.0])
    for i in range(1, 6):
        TREE[f"arm_guide_{i}"] = (f"arm_seg_{i}", "mount", [0.0, 0.0, 0.025])
        TREE[f"arm_tensioner_{i}"] = (f"arm_seg_{i}", "mount", [0.0, 0.035, 0.0])
    TREE["clutch"] = (WORN, "base", [-0.10, 0.32, 0.05])
    TREE["assist_spring"] = (WORN, "base", [-0.04, 0.32, 0.05])
    TREE["assist_motor"] = (WORN, "base", [0.02, 0.32, 0.05])
    TREE["object"] = ("scenario_cond", "base", [0.0, 0.80, 0.04])
    TREE["camera_wrist"] = ("scenario_cond", "base", [0.25, 0.66, 0.10])
    TREE["camera_palm"] = ("scenario_cond", "base", [0.10, 0.70, 0.006])
    TREE["camera"] = ("scenario_cond", "base", [0.32, 0.66, 0.10])
    for i, f in enumerate(FINGERS):
        TREE[f"cable_{f}"] = ("scenario_cond", "base", [xg(i), 0.055, 0.175])

    for m in members:
        mid = m["id"]
        a = m["attrs"]
        # ① 几何包络属性
        g = geom.get(mid)
        if g is not None:
            sx, sy, sz, note = g
            a["geom_shape"] = {"dim": None, "value": "box", "source": SRC}
            a["geom_size_x"] = {"dim": "m", "value": sx, "source": SRC}
            a["geom_size_y"] = {"dim": "m", "value": sy, "source": SRC}
            a["geom_size_z"] = {"dim": "m", "value": sz, "source": SRC}
            a["geom_note"] = {"dim": None, "value": note, "source": SRC}
        # ② 逐实体绑定(asset-stl / csg / 挂接树 / 运动绑定)
        # ★ P8-A:资产层优先 —— 几何唯一真源在 assets/meshes/(渲染读同一份)
        _rel = _ASSET_MESH.get(mid)
        if _rel:
            a["geometry.mapping"] = {"dim": None, "value": "asset-mesh", "source": SRC}
            a["geometry.asset_mesh"] = {"dim": None, "value": _rel, "source": SRC}
        elif mid in ASSET_BINDINGS:
            a["geometry.mapping"] = {"dim": None, "value": "asset-stl", "source": SRC}
            a["geometry.asset"] = {"dim": None, "value": ASSET_BINDINGS[mid], "source": SRC}
        elif "geom_shape" in a:
            a["geometry.mapping"] = {"dim": None, "value": a["geom_shape"]["value"], "source": SRC}
        if mid in PLACEMENT_BINDINGS:
            rd, op = PLACEMENT_BINDINGS[mid]
            a["geometry.placement.read"] = {"dim": None, "value": rd, "source": SRC}
            a["geometry.placement.op"] = {"dim": None, "value": op, "source": SRC}
        if mid == "scenario_cond":
            continue  # 根:绝对位(唯一允许绝对位置的实体)
        if mid in TREE:
            parent, frame, offset = TREE[mid]
            a["geometry.placement"] = {
                "dim": None,
                "value": {"parent": parent, "frame": frame, "offset": offset},
                "source": SRC,
            }
        # P6-L3 示例绑定:object = box − ∅20 定位销孔(csg;$attr 引用带量纲属性)
        if mid == "object":
            a["geometry.mapping"] = {"dim": None, "value": "csg", "source": SRC}
            a["geometry.csg"] = {
                "dim": None,
                "value": {
                    "op": "subtract",
                    "a": {"prim": "box",
                          "size": [{"$attr": "geom_size_x"}, {"$attr": "geom_size_y"}, {"$attr": "geom_size_z"}]},
                    "b": {"prim": "cylinder", "center": [0, 0, 0],
                          "diameter": 0.02,
                          "height": {"$attr": "geom_size_z"}},
                },
                "source": SRC,
            }
    # ★ 7 个自制件成员（2026-12-09 补仿真）—— 件级口径，**不走上面的通用分支**
    #   （通用分支会补 geometry.mapping/资产绑定；这 7 件的属性集合由
    #     `build_made_part_members()` 按 catalog 真源逐件给出）。
    members.extend(build_made_part_members())
    return members


# ---------------------------------------------------------------------------
# 成员对（每条 mech 行为的作用对象）+ 对级参数 / 对级变量
# ---------------------------------------------------------------------------


def build_pairs(p: dict, frozen: dict) -> list:
    """返回成员对规格。`params` = 对级参数（⇒ 对级属性），`vars` = 对级变量。"""
    hand = p["hand"]
    arm = p["arm"]
    remote = p["remote"]
    assist = p["assist"]
    mot = p["motion"]
    # ★ F 切片(2026-12-27):关节等效惯量 = 远端链折合(直链全展开=上界)· 由几何算
    tube_phys = _arm_tube_mass_inertia(arm)
    # ★ 手指全长(近+中+远)—— 人手代理模型里「指尖力 → 关节力矩」的力臂
    phal = hand["phalange_len"]
    finger_len = phal["proximal"] + phal["middle"] + phal["distal"]
    pairs = []

    def pair(pid, a, b, role, params, variables, extra_roles=()):
        # ★ 每个 scope 用**专属**的角色量（`<role>_role`）—— 框架规矩：
        #   同层里两个行为的读写集不能相交；而 scope 谓词要读的那个量**算进读集**
        #   ⇒ 若都用同一个 `pair_role`，八个行为互相冲突（LAYER_CONFLICT，已实测）。
        #   先例：apps/laser-engraver 用 proj_pair_role / work_role / axis_role 各自分开。
        # ★ `extra_roles`：一个对可以**同时**落进多个 scope ⇒
        #   「手的运动指令」与「主端传动」必须**同一个对**（数据流只在对内流动），
        #   所以这两个 scope 用两个角色量挂在同一个对上（不是同层冲突：读写集不相交）。
        params = dict(params)
        params["%s_role" % role] = (role, None)
        for extra in extra_roles:
            params["%s_role" % extra] = (extra, None)
        variables = dict(variables)
        for name in list(params.keys()):
            if name in CRITERION_VARS:
                value, dim = params.pop(name)
                variables[name] = (dim, value)
        # ★ 动态量:它们**必须是变量**(属性运行期只读 ⇒ 随步演化的量必须能写)。
        #   初值 0.0(由模型每步写)⇒ 不在 params 里声明(声明成属性会与变量撞名)。
        for name in DYNAMIC_VARS:
            if name not in variables:
                variables[name] = (None, 0.0)
        # ★ 统一的"预算冻结通道"：
        #   判据必须读**成员变量**（状态），而成员变量必须有唯一写者（NO_WRITER 规则）
        #   ⇒ 用一条 `mech.freeze@1.0` 行为：读每对上的 `<名>_in` 属性 → 写 `<名>` 变量。
        #   每个参与的配上 `freeze_role` 属性 ⇒ 一条行为覆盖全部对（避免多函数读写集相交）。
        for name in sorted(CRITERION_VARS):
            if name not in variables:
                variables[name] = (None, 0.0)
            value = variables[name][1]
            dim = variables[name][0]
            params["%s_in" % name] = (value, dim)
        params["freeze_role"] = ("freeze", None)
        # ★ 归属键的两侧必须**按框架的规范顺序**（字典序）⇒ 否则内核报 QUANTITY_NOT_OWNED
        #   （实测：clutch+master_shaft_index 与我们写的 master_shaft+clutch 不匹配）。
        a, b = sorted([a, b])
        pairs.append(
            {
                "id": pid,
                "a": a,
                "b": b,
                "role": role,
                "params": params,
                "vars": variables,
            }
        )

    # ★ **手腕关节对**(2026-12-26 · ADR-0073):「抬手」那一下。
    #   · 成员对 = (scenario_cond, wearer_hand):手腕相对**世界系**的转动
    #     (scenario_cond 是挂接树的根 = 世界锚;wearer_hand 是人手参照体)。
    #   · 同一条 `mech.joint_command` 行为(同一个 scope `hand_joint`)⇒
    #     「关节角」这个量在整个空间**只有一个写者**(框架硬规矩)。
    pair(
        "wrist_joint",
        "scenario_cond",
        "wearer_hand",
        "hand_joint",
        {
            "cmd_angle_start": (mot["wrist"]["angle_start_deg"], None),
            "cmd_angle_end": (mot["wrist"]["angle_end_deg"], None),
            "cmd_t_start": (mot["wrist"]["t_start_s"], "s"),
            "cmd_t_end": (mot["wrist"]["t_end_s"], "s"),
            "cmd_shape": (_SHAPE_CODE[mot["shape"]], None),
            "cmd_full_deg": (mot["wrist"]["full_deg"], None),
        },
        {
            "joint_angle_cmd": (None, 0.0),
            "joint_rate_cmd": (None, 0.0),
            "motion_ratio": (None, 0.0),
        },
    )

    for f in FINGERS:
        k = hand["link_ratio"][f]
        fr = frozen.get("master_drive_%s" % f, {})
        # ★ 穿戴态运动链(2026-12-26 · ADR-0073):**同一个对上**挂三条行为 ——
        #   ① `hand_joint` scope:mech.joint_command ——「手怎么动」(外生指令剖面)
        #   ② `master_drive` scope:mech.gear_ratio —— 输出轴角(既有)
        #   ③ `master_drive` scope:mech.finger_drive / mech.finger_load —— 指令桥 + 载荷链
        #   ⇒ 为什么必须同一个对:**框架的数据流只在「成员对」内流动**
        #     (跨对读不到别人的量)⇒ 手指角 → 输出轴角 → 索张力 → 指尖力必须同对。
        pair(
            "master_drive_%s" % f,
            "glove_link_%s" % f,
            "master_shaft_%s" % f,
            "master_drive",
            {
                "ratio": (k, None),
                "efficiency": (hand["shaft"]["link_efficiency"], None),
                "backlash": (hand["shaft"]["backlash_deg"], None),
                # ★ `shaft_angle_in` / `shaft_rate_in` 是**动态量** ⇒ 由
                #   `mech.finger_drive` 写(见 DYNAMIC_VARS)⇒ 这里**不再声明为属性**。
                "shaft_torque_in": (fr.get("shaft_torque", 0.0), "N*m"),
                # ★ 判据输入（预算冻结值）：fidelity_ok / backlash_ok 读这两个
                "angle_err_deg": (fr.get("angle_err_deg", 0.0), None),
                "backlash_deg": (fr.get("backlash_deg", 0.0), None),
                # ---- 运动指令剖面（外生输入；角度=度,时间=秒）----
                "cmd_angle_start": (mot["finger"]["angle_start_deg"], None),
                "cmd_angle_end": (mot["finger"]["angle_end_deg"], None),
                "cmd_t_start": (mot["finger"]["t_start_s"], "s"),
                "cmd_t_end": (mot["finger"]["t_end_s"], "s"),
                "cmd_shape": (_SHAPE_CODE[mot["shape"]], None),
                "cmd_full_deg": (mot["finger"]["full_deg"], None),
                # ---- 主端载荷链的参数（全部来自 catalog/params.json）----
                "shaft_full_deg": (hand["shaft"]["travel_by_finger_deg"][f], None),
                "human_force_max": (hand["human_fingertip_force_max"], "N"),
                "finger_len": (finger_len, "m"),
                "finger_radius": (hand["shaft"]["finger_effective_radius"][f], "m"),
                "drum_radius": (hand["shaft"]["shaft_drum_radius_by_finger"][f], "m"),
                "link_efficiency": (hand["shaft"]["link_efficiency"], None),
                "cmd_drum_radius": (hand["shaft"]["command_drum_radius"], "m"),
                "cable_mu": (arm["cable"]["friction_coef"], None),
                "cable_wrap_deg": (arm["segments"] * arm["guide_pulley"]["wrap_deg_per_seg"], None),
                "remote_mu": (remote["tendon"]["friction_coef"], None),
                "remote_wrap_deg": (arm["guide_pulley"]["wrap_deg_per_seg"], None),
                "spool_radius": (remote["spool_radius"], "m"),
                "tendon_arm": (remote["tendon_moment_arm"], "m"),
                "remote_finger_len": (remote["finger_len"][f], "m"),
                # ★ 档位相关量(force_stage / tip_force_target)由**变体**覆盖
                #   (见 build_variants)⇒ 默认取 micro 档。
                "force_stage": (remote["force_stage_ratio"]["micro"], None),
                "tip_force_target": (remote["tip_force_target"]["micro"], "N"),
            },
            {
                "shaft_angle_out": (None, 0.0),
                "shaft_rate_out": (None, 0.0),
                "shaft_torque_out": ("N*m", 0.0),
                "trans_loss": (None, 0.0),
                # 换向记忆（mech.gear_ratio 自读自写）
                "last_dir": (None, 0.0),
                # ---- 穿戴态运动链的状态量（每个量**只有一个写者**）----
                "joint_angle_cmd": (None, 0.0),     # mech.joint_command
                "joint_rate_cmd": (None, 0.0),      # mech.joint_command
                "motion_ratio": (None, 0.0),        # mech.joint_command
                "joint_torque_cmd": ("N*m", 0.0),   # mech.finger_load
                "rope_tension": ("N", 0.0),         # mech.finger_load
                "shaft_torque_dyn": ("N*m", 0.0),   # mech.finger_load
                "cmd_tension": ("N", 0.0),          # mech.finger_load
                "tendon_tension": ("N", 0.0),       # mech.finger_load
                "tip_force_dyn": ("N", 0.0),        # mech.finger_load
                "tip_force_ratio": (None, 0.0),     # mech.finger_load
            },
            extra_roles=("hand_joint",),
        )

        fr = frozen.get("master_clutch_%s" % f, {})
        pair(
            "master_clutch_%s" % f,
            "master_shaft_%s" % f,
            "clutch",
            "master_clutch",
            {
                "clutch_capacity": (assist["clutch_capacity"], "N*m"),
                "shaft_torque": (fr.get("shaft_torque", 0.0), "N*m"),
                "assist_torque": (fr.get("assist_torque", 0.0), "N*m"),
                # ★ 判据输入：assist_gain_ok 读它
                "assist_gain": (fr.get("assist_gain", 0.0), None),
            },
            {
                "clutch_torque": ("N*m", 0.0),
                "clutch_state": (None, 0.0),
            },
        )

        fr = frozen.get("bowden_%s" % f, {})
        pair(
            "bowden_%s" % f,
            "cable_%s" % f,
            "arm_guide_%d" % (FINGERS.index(f) + 1),
            "tendon",
            {
                "tendon_len": (arm["tensioner"]["preload"] / arm["tensioner"]["spring_k"], "m"),
                "tendon_stretch_k": (arm["tensioner"]["spring_k"], "N/m"),
                "pulley_r": (arm["guide_pulley"]["diameter"] / 2.0, "m"),
                "wrap_angle": (arm["guide_pulley"]["wrap_deg_per_seg"], None),
                "friction_coef": (arm["cable"]["friction_coef"], None),  # ★ 与同成员声明的 loss_frac 同源(名义 μ)
                "loss_frac": (fr.get("loss_frac", 0.0), None),
                "tension_in": (fr.get("tension_in", 0.0), "N"),
                "tension_out": (fr.get("tension_out", 0.0), "N"),
            },
            {
                "tendon_force": ("N", 0.0),
                "tendon_torque": ("N*m", 0.0),
                "guide_loss": (None, 0.0),
            },
        )

        fr = frozen.get("remote_tendon_%s" % f, {})
        pair(
            "remote_tendon_%s" % f,
            "remote_spool_%s" % f,
            "remote_finger_%s" % f,
            "tendon",
            {
                "tendon_len": (arm["tensioner"]["preload"] / arm["tensioner"]["spring_k"], "m"),
                "tendon_stretch_k": (arm["tensioner"]["spring_k"], "N/m"),
                "pulley_r": (remote["spool_radius"], "m"),
                "wrap_angle": (arm["guide_pulley"]["wrap_deg_per_seg"], None),
                "friction_coef": (remote["tendon"]["friction_coef"], None),
                "loss_frac": (fr.get("loss_frac", 0.0), None),
                "tension_in": (fr.get("tension_in", 0.0), "N"),
                "tension_out": (fr.get("tension_out", 0.0), "N"),
            },
            {
                "tendon_force": ("N", 0.0),
                "tendon_torque": ("N*m", 0.0),
                "guide_loss": (None, 0.0),
            },
        )

        fr = frozen.get("remote_drive_%s" % f, {})
        pair(
            "remote_drive_%s" % f,
            "remote_motor_%s" % f,
            "remote_spool_%s" % f,
            "motor",
            {
                "motor_omega": (0.0, None),
                "motor_voltage": (remote["motor"]["voltage"], None),
                "motor_kv": (30.0, None),
                "motor_r": (12.0, None),
                "gear_ratio": (remote["motor"]["gear_ratio"], None),
                "limit_current": (remote["motor"]["limit_current"], None),
                "stall_torque": (remote["motor"]["stall_torque"], "N*m"),
                "energy_J": (fr.get("energy_J", 0.0), "J"),
                "tip_force_N": (fr.get("tip_force_N", 0.0), "N"),
            },
            {
                "motor_torque": ("N*m", 0.0),
                "motor_current": (None, 0.0),
                "motor_omega_actual": (None, 0.0),
                "motor_stalled": (None, 0.0),
            },
        )

        fr = frozen.get("pad_contact_%s" % f, {})
        pair(
            "pad_contact_%s" % f,
            "pad_%s" % f,
            "object",
            "pad_contact",
            {
                "pad_gap": (0.0, "m"),
                "pad_stiffness": (2.0e5, "N/m"),
                "object_stiffness": (1.0e5, "N/m"),
                # ★ 指垫摩擦（橡胶-物体）与索摩擦（PTFE-钢）是**两个不同的物理量**
                #   ⇒ 不能共用同一个量名：框架规定同层两个行为读写集不能相交
                #   （LAYER_CONFLICT，已实测）⇒ 行为 mech.finger_pad 的读名改为 pad_friction_coef。
                "pad_friction_coef": (0.7, None),
                "tip_force_N": (fr.get("tip_force_N", 0.0), "N"),
                "human_force_N": (fr.get("human_force_N", 0.0), "N"),
            },
            {
                "pad_force": ("N", 0.0),
                "pad_contact": (None, 0.0),
                "pad_slip": (None, 0.0),
                "pad_shear": ("N", 0.0),
            },
        )

    # 臂
    for i in range(1, arm["segments"]):
        fr = frozen.get("arm_bend_%d" % i, {})
        pair(
            "arm_bend_%d" % i,
            "arm_seg_%d" % i,
            "arm_guide_%d" % i,
            "arm_bend",
            {
                "seg_len": (arm["segment_length"], "m"),
                "wrap_angle": (fr.get("bend_angle_deg", 0.0), None),
                "friction_coef": (arm["cable"]["friction_coef"], None),
                "tension_var": (fr.get("tension_var", 0.0), None),
            },
            {
                # ★ `tendon_force` 在别处是**成员变量**（mech.tendon 写）⇒ 框架规定
                #   同一 (量名, 归属模式) 不能既是变量又是属性 ⇒ 这里也用**变量**承载
                #   （mech.bend_loss 读它；无人写它 ⇒ 保持初值 = 该弯折处的索张力）。
                "tendon_force": (None, fr.get("tension_out", 0.0)),
                "bend_loss": (None, 0.0),
                "bend_angle": (None, 0.0),
            },
        )
        pair(
            "arm_joint_%d" % i,
            "arm_joint_%d" % i,
            "arm_seg_%d" % (i + 1),
            "arm_joint",
            {
                # ★ F 切片:关节等效惯量 = 远端链折合(直链全展开=上界)· 由几何算
                "inertia": (round(tube_phys["joint_inertia"][i], 9), None),
                "damping": (0.02, None),
                "limit_low": (-arm["joint"]["max_bend_deg"], None),
                "limit_high": (arm["joint"]["max_bend_deg"], None),
                "applied_torque": (0.0, "N*m"),
            },
            {
                "joint_angle": (None, 0.0),
                "joint_rate": (None, 0.0),
                "joint_torque": ("N*m", 0.0),
                "at_limit": (None, 0.0),
            },
        )

    # 助力
    pair(
        "assist_spring_motor",
        "assist_spring",
        "assist_motor",
        "assist_spring",
        {
            "spring_k": (assist["spring_k"], "N/m"),
            "free_len": (0.060, "m"),
            "spring_len": (0.060 + assist["spring_stroke"], "m"),
        },
        {"spring_force": ("N", 0.0)},
    )
    pair(
        "assist_drive",
        "assist_motor",
        "master_shaft_thumb",
        "motor",
        {
            "motor_omega": (0.0, None),
            "motor_voltage": (assist["motor"]["voltage"], None),
            "motor_kv": (25.0, None),
            "motor_r": (10.0, None),
            "gear_ratio": (assist["motor"]["gear_ratio"], None),
            "limit_current": (assist["motor"]["limit_current"], None),
            "stall_torque": (assist["motor"]["stall_torque"], "N*m"),
            "energy_J": (0.0, "J"),
            "tip_force_N": (0.0, "N"),
        },
        {
            "motor_torque": ("N*m", 0.0),
            "motor_current": (None, 0.0),
            "motor_omega_actual": (None, 0.0),
            "motor_stalled": (None, 0.0),
        },
    )
    return pairs


# ---------------------------------------------------------------------------
# 函数（8 条 mech 行为）与判据（3 条 mech 判据）
# ---------------------------------------------------------------------------


def q(name, mode):
    return {"name": name, "mode": mode}


def build_functions(pairs: list, member_level_names: set = None) -> list:
    member_level_names = member_level_names or set()
    """一条行为 = 一个函数；作用域 = 一个 `pair_role` ⇒ 一个量只有一个写者。"""
    by_role = {}
    for sp in pairs:
        by_role.setdefault(sp["role"], []).append(sp)

    def param_names(role):
        names = []
        for sp in by_role[role]:
            for name in sp["params"]:
                if name not in names:
                    names.append(name)
        return names

    def var_names(role):
        names = []
        for sp in by_role[role]:
            for name in sp["vars"]:
                if name not in names:
                    names.append(name)
        return names

    def function(fid, impl, role, read_names, write_names, params=None):
        reads = [q("%s_role" % role, "pair")]
        for name in read_names:
            reads.append(q(name, "pair"))
            # 成员级副本（取哪一侧都对，见 MODEL.md）—— ★ **只在该量确实有成员级声明时才加**，
            # 否则内核报 UNDECLARED_READ（框架：量必须在读集里声明过）。
            if name in member_level_names:
                reads.append(q(name, "member"))
        writes = [q(name, "pair") for name in write_names]
        return {
            "id": fid,
            "impl": impl,
            "scope": {
                "kind": "pair",
                "predicate": {
                    "op": "eq",
                    "read": {"name": "%s_role" % role, "mode": "pair"},
                    "value": role,
                },
            },
            "reads": reads,
            "writes": writes,
            "time_scope": "always",
            "params": params or {},
            "failure_policy": "abort",
        }

    functions = [
        function(
            "master_transmission",
            MECH["gear_ratio"],
            "master_drive",
            ["ratio", "efficiency", "backlash", "shaft_angle_in", "shaft_rate_in", "shaft_torque_in", "last_dir"],
            ["shaft_angle_out", "shaft_rate_out", "shaft_torque_out", "trans_loss", "last_dir"],
        ),
        function(
            "master_clutch",
            MECH["clutch"],
            "master_clutch",
            ["shaft_torque", "assist_torque", "clutch_capacity"],
            ["clutch_torque", "clutch_state"],
        ),
        function(
            "assist_spring_run",   # ★ 不能与成员 assist_spring 重名（命名空间内唯一）
            MECH["spring"],
            "assist_spring",
            ["spring_k", "free_len", "spring_len"],
            ["spring_force"],
        ),
        function(
            "motor_run",
            MECH["motor"],
            "motor",
            [
                "motor_omega",
                "motor_voltage",
                "motor_kv",
                "motor_r",
                "gear_ratio",
                "limit_current",
                "stall_torque",
            ],
            ["motor_torque", "motor_current", "motor_omega_actual", "motor_stalled"],
        ),
        function(
            "tendon_run",
            MECH["tendon"],
            "tendon",
            ["tendon_len", "tendon_stretch_k", "pulley_r", "wrap_angle", "friction_coef"],
            ["tendon_force", "tendon_torque", "guide_loss"],
            # ★ free_len=0 ⇒ 行为里的"弹性输入"= 张紧器放出的余量（tendon_len），
            #   刚度取**张紧弹簧** k=50 N/m ⇒ f_in = 50 N/m × 0.040 m = 2.0 N = 预张力。
            #   （索本体的 EA/L=1.7e6 N/m 在这个行为里不适用：那样 2.5 mm 就产生 4 kN。）
            {"free_len": 0.0},
        ),
        function(
            "arm_bend_loss_run",
            MECH["bend_loss"],
            "arm_bend",
            ["seg_len", "wrap_angle", "friction_coef", "tendon_force"],
            ["bend_loss", "bend_angle"],
        ),
        function(
            "arm_joint_run",
            MECH["revolute"],
            "arm_joint",
            ["joint_angle", "joint_rate", "applied_torque", "inertia", "damping", "limit_low", "limit_high"],
            ["joint_angle", "joint_rate", "joint_torque", "at_limit"],
        ),
        function(
            # ★ 预算冻结通道：把每对上的 `<名>_in` 属性写进 `<名>` 变量 ⇒ 判据读得到。
            "freeze_budget",
            MECH["freeze"],
            "freeze",
            ["%s_in" % name for name in sorted(CRITERION_VARS)],
            sorted(CRITERION_VARS),
        ),
        function(
            "pad_contact_run",
            MECH["finger_pad"],
            "pad_contact",
            ["pad_gap", "pad_stiffness", "object_stiffness", "pad_friction_coef", "pad_slip"],
            ["pad_force", "pad_contact", "pad_slip", "pad_shear"],
            # 指垫的切向载荷与滑移速率：**常数参数**（框架当前没有"随时间变化的外部输入"的表达位 ⇒ 见台账 M1）
            {"tangential_load": 0.0, "slip_rate": 0.0},
        ),
        # ★ 穿戴态运动链(2026-12-26 · ADR-0073)—— 三个新行为:
        #   ① `hand_motion`  :「手怎么动」(**外生输入**:神经肌肉系统不在框架内)
        #   ② `finger_drive` :「手动了输出轴怎么跟」(运动学桥)
        #   ③ `finger_load`  :「链上因此有了什么力」(主端载荷链)
        #   ★ 分层由**读写依赖**自动决定(内核的依赖图):
        #      hand_motion → finger_drive → master_transmission → finger_load
        #   ⇒ 同层读写集不相交(框架硬规矩)⇒ 层间才允许"读上游写的量"。
        function(
            "hand_motion",
            MECH["joint_command"],
            "hand_joint",
            [
                "cmd_angle_start",
                "cmd_angle_end",
                "cmd_t_start",
                "cmd_t_end",
                "cmd_shape",
                "cmd_full_deg",
            ],
            ["joint_angle_cmd", "joint_rate_cmd", "motion_ratio"],
        ),
        function(
            "finger_drive_run",
            MECH["finger_drive"],
            "master_drive",
            # ★ 读集里**没有 ratio**:传动比由下游 `mech.gear_ratio` 施加一次
            #   (桥里再乘一次 ⇒ 比值被乘两遍;2026-12-26 跨实现对拍实测抓到)
            ["joint_angle_cmd", "joint_rate_cmd"],
            ["shaft_angle_in", "shaft_rate_in"],
        ),
        function(
            "finger_load_run",
            MECH["finger_load"],
            "master_drive",
            [
                "shaft_angle_out",
                "shaft_full_deg",
                "tip_force_target",
                "human_force_max",
                "finger_len",
                "finger_radius",
                "drum_radius",
                "link_efficiency",
                "cmd_drum_radius",
                "cable_mu",
                "cable_wrap_deg",
                "remote_mu",
                "remote_wrap_deg",
                "spool_radius",
                "tendon_arm",
                "remote_finger_len",
                "force_stage",
            ],
            [
                "joint_torque_cmd",
                "rope_tension",
                "shaft_torque_dyn",
                "cmd_tension",
                "tendon_tension",
                "tip_force_dyn",
                "tip_force_ratio",
            ],
        ),
    ]
    return functions


def build_criteria(p: dict) -> list:
    tg = p["targets"]

    def criterion(cid, impl, reads, window, agg, params):
        return {
            "id": cid,
            "impl": impl,
            "reads": [{"name": name, "mode": mode} for name, mode in reads],
            "window": window,
            "agg": agg,
            "params": params,
        }

    return [
        criterion(
            "fidelity_ok",
            MECH["fidelity_criterion"],
            [("angle_err_deg", "pair")],
            {"kind": "full"},
            "max",
            {"threshold": {"value": tg["fidelity_max_deg"], "dim": None}},
        ),
        criterion(
            "backlash_ok",
            MECH["range_criterion"],
            [("backlash_deg", "pair")],
            {"kind": "full"},
            "max",
            {
                "min": {"value": 0.0, "dim": None},
                "max": {"value": tg["backlash_max_deg"], "dim": None},
            },
        ),
        criterion(
            "cable_loss_ok",
            MECH["range_criterion"],
            [("loss_frac", "pair")],
            {"kind": "full"},
            "max",
            {
                "min": {"value": 0.0, "dim": None},
                "max": {"value": tg["cable_loss_max_frac"], "dim": None},
            },
        ),
        criterion(
            "tension_variation_ok",
            MECH["range_criterion"],
            [("tension_var", "pair")],
            {"kind": "full"},
            "max",
            {
                "min": {"value": -tg["tension_variation_max_frac"], "dim": None},
                "max": {"value": tg["tension_variation_max_frac"], "dim": None},
            },
        ),
        criterion(
            "assist_gain_ok",
            MECH["ratio_criterion"],
            [("assist_gain", "pair")],
            {"kind": "full"},
            "max",
            {"threshold": {"value": tg["assist_gain_min"], "dim": None}},
        ),
        criterion(
            "tip_force_ok",
            MECH["range_criterion"],
            [("tip_force_N", "pair")],
            {"kind": "full"},
            "max",
            {
                "min": {"value": 0.0, "dim": None},
                "max": {"value": 1000.0, "dim": None},
            },
        ),
        criterion(
            "energy_ok",
            MECH["range_criterion"],
            [("energy_J", "pair")],
            {"kind": "full"},
            "max",
            {
                "min": {"value": 0.0, "dim": None},
                "max": {"value": tg["energy_max_J"], "dim": None},
            },
        ),
        # ★ 穿戴态**动态**判据(2026-12-26 · ADR-0073):
        #   读的是**随步演化的量**(不是冻结值)⇒ 判据口径从「稳态」变成「窗口 + 聚合」。
        #   · `motion_ok`:手真的动了 —— 指令角占满行程的比例(窗口内最大)∈ [0.99, 1.0]
        #     ⇒ 这条判的是**仿真本身**(运动有没有被执行),不是设计 ⇒ 归因时属「仿真侧」。
        #   · `tip_force_ratio_ok`:功能随动 —— 握合过程中指尖力 / 该档目标 ≥ 0.9
        #     ⇒ 这条判的是**设计**(力到不到位)⇒ 归因时属「设计侧」。
        criterion(
            "motion_ok",
            MECH["range_criterion"],
            [("motion_ratio", "pair")],
            {"kind": "full"},
            "max",
            {
                "min": {"value": 0.99, "dim": None},
                "max": {"value": 1.0, "dim": None},
            },
        ),
        criterion(
            "tip_force_ratio_ok",
            MECH["range_criterion"],
            [("tip_force_ratio", "pair")],
            {"kind": "full"},
            "max",
            {
                "min": {"value": 0.9, "dim": None},
                "max": {"value": 100.0, "dim": None},
            },
        ),
    ]


def build_settings(p: dict) -> dict:
    return {
        "frame": {"name": "telehand", "units": {"length": "m"}},
        "env_assumptions": [{"id": "inertial"}],
        "step_requests": [
            {
                "from": 0.0,
                "to": 1.0,
                "max_step": 0.001,
                "reason": "准静态预算空间：一步走完一整条力学链；步长由判据的窗口口径反推",
            }
        ],
        "budget": {"max_steps": 20000, "max_substeps": 200000},
        "record_policy": {"mode": "full", "block_size": 16},
        "read_ledger": {"max_entries": 32},
        "seed": 20261123,
        "parallel": {"units": 1},
    }


# ---------------------------------------------------------------------------
# 组装
# ---------------------------------------------------------------------------


def build_space(p: dict, frozen: dict) -> dict:
    members = build_members(p)
    # 哪些量在**成员级**有声明（属性或成员变量）⇒ 只有它们才能作为"成员级副本"进读集
    member_level_names = set()
    for m in members:
        for a in m.get("attributes", []) or []:
            member_level_names.add(a["name"])
        for vname, vdecl in (m.get("vars") or {}).items():
            owner = vdecl.get("owner") or {}
            if not owner.get("pair"):
                member_level_names.add(vname)
    pairs = build_pairs(p, frozen)
    by_id = {m["id"]: m for m in members}

    # 对级属性（顶层 `attributes`）+ 成员级副本（取哪一侧都对）
    attributes = []
    # —— 对 ↔ 成员 的一一匹配（每个对选一个"只属于它"的成员来承载对级变量）——
    #   规则:同名对级变量必须落在**不同成员**上（一个成员的 vars 按量名索引 ⇒ 同名会互相覆盖）。
    claim = {}
    for sp in pairs:
        for m in (sp["a"], sp["b"]):
            claim[m] = claim.get(m, 0) + 1
    holder_of = {}
    used = set()
    for sp in sorted(pairs, key=lambda x: (min(claim[x["a"]], claim[x["b"]]), x["id"])):
        for cand in sorted([sp["a"], sp["b"]], key=lambda m: (claim[m], m)):
            if cand not in used:
                used.add(cand)
                holder_of[sp["id"]] = cand
                break
        else:
            holder_of[sp["id"]] = sp["b"]

    for sp in pairs:
        a, b = sorted([sp["a"], sp["b"]])
        for name, (value, dim) in sp["params"].items():
            attributes.append(
                {
                    "name": name,
                    "owner": {"pair": [a, b], "id": sp["id"]},
                    "dim": dim,
                    "value": value,
                    "source": SRC,
                }
            )
            # ★ 动态量**不落到成员属性上**:它已经是该对上的**变量** ⇒
            #   再复制一份成员级属性会变成"陈旧的第二份值"(位置真源纪律)。
            if name in DYNAMIC_VARS:
                continue
            for mid in (a, b):
                entry = by_id[mid]["attrs"].get(name)
                if entry is None:
                    by_id[mid]["attrs"][name] = {
                        "dim": dim,
                        "value": value,
                        "source": SRC,
                    }
                else:
                    entry["value"] = value
        # `pair_role` 只作为对级属性（作用域谓词读它）
        attributes.append(
            {
                "name": "pair_role",
                "owner": {"pair": [a, b], "id": sp["id"]},
                "dim": None,
                "value": sp["role"],
                "source": SRC,
            }
        )
        # ★ 对级变量挂到**每对独有**的成员上（归属键 = 成员对）。
        #   踩过的坑：挂到"第一个成员"时，5 个离合对都挂到 `clutch` 成员上，
        #   而一个成员的 vars 是"按量名索引"的 ⇒ 同名变量互相覆盖 ⇒
        #   内核报 QUANTITY_NOT_OWNED（实测）。
        #   规则：**同名对级变量必须落在不同成员上**（否则后写的覆盖先写的）。
        primary = by_id[holder_of[sp["id"]]]
        for name, (dim, initial) in sp["vars"].items():
            primary["vars"][name] = {
                "dim": dim,
                "value": initial,
                "owner": {"pair": [a, b], "id": sp["id"]},
            }

    pair_attrs = {sp["id"]: set(sp["params"].keys()) for sp in pairs}
    return {
        "members": members,
        "functions": build_functions(pairs, member_level_names),
        "attributes": attributes,
        "criteria": build_criteria(p),
        "settings": build_settings(p),
        "_pair_attrs": pair_attrs,
    }


# 冻结值 → 可覆盖属性的**改名表**（装载期覆盖只能改属性，见 ADR/实测报错）
FROZEN_TO_ATTR = {
    "bend_angle_deg": "wrap_angle",     # 弯折角由 arm_bend 对的 wrap_angle 承载
    "shaft_torque": "shaft_torque_in",  # master_drive 对上是输入侧扭矩
}

# ★ 运动剖面覆盖：`motion.<关节>.<字段>` ⇒ 对级属性 `<cmd_*>@pair:<对>`
MOTION_FIELD_TO_ATTR = {
    "angle_start_deg": "cmd_angle_start",
    "angle_end_deg": "cmd_angle_end",
    "t_start_s": "cmd_t_start",
    "t_end_s": "cmd_t_end",
    "full_deg": "cmd_full_deg",
}


def _apply_motion_overlay(overlay: dict, key: str, value) -> None:
    """`motion.<关节>.<字段>` ⇒ 对级属性覆盖。

    ★ 关节 → 对:手腕 ⇒ `wrist_joint`;手指 ⇒ `master_drive_<指>` ×5。
    ★ 形状(`motion.shape`)是**字符串**(参数真源口径)⇒ 这里换成内核的数值码。
    """
    parts = key.split(".")
    if len(parts) == 2 and parts[1] == "shape":
        code = SHAPE_CODES[value]
        overlay["cmd_shape@pair:wrist_joint"] = code
        for f in FINGERS:
            overlay["cmd_shape@pair:master_drive_%s" % f] = code
        return
    if len(parts) != 3:
        raise ValueError("motion 覆盖的键形如 motion.<关节>.<字段>:%s" % key)
    joint, field = parts[1], parts[2]
    attr = MOTION_FIELD_TO_ATTR.get(field)
    if attr is None:
        raise ValueError("motion 覆盖里的字段不认识:%s" % field)
    if joint == "wrist":
        overlay["%s@pair:wrist_joint" % attr] = value
    elif joint == "finger":
        for f in FINGERS:
            overlay["%s@pair:master_drive_%s" % (attr, f)] = value
    else:
        raise ValueError("motion 覆盖里的关节不认识:%s" % joint)


def build_variants(p: dict, pair_attrs: dict = None) -> dict:
    """变体文件 = 情景覆盖（参数真源路径）+ **冻结值**（算出来的预算结论）。

    ★ 冻结值只能落在**属性**上（实测:"覆盖只能改属性值:… 是成员变量"）：
      判据输入是成员变量 ⇒ 覆盖写到 `<名>_in` 属性，由 `mech.freeze@1.0` 在运行期搬进变量。
    ★ 只写该对**确实声明了**的属性 ⇒ 否则内核报"没有这个量"。
    """
    out = {}
    index = {}
    for vid, spec in budget.VARIANTS.items():
        overlay = {}
        note = ""
        for key, value in spec.items():
            # ★ `_` 前缀 = **元数据**(说明 / 预期判据)⇒ 不进覆盖表
            #   (覆盖表只放 `<量>@<归属>` 形态的键 ⇒ 别的键内核不认)
            if key.startswith("_"):
                if key == "_note":
                    note = value
                continue
            if key.startswith("scenario."):
                # 情景条件 ⇒ 成员属性覆盖（合法键格式）
                name = key.split(".", 1)[1]
                if isinstance(value, bool):
                    value = 1.0 if value else 0.0  # 属性是数值型（实测：布尔覆盖类型不相容）
                overlay["%s@member:scenario_cond" % name] = value
                continue
            if key.startswith("motion."):
                # 运动剖面 ⇒ 对级属性覆盖（手腕对 / 五指主端对）
                _apply_motion_overlay(overlay, key, value)
                continue
            overlay[key] = value
        # ★ 档位相关量（力档的增力级与指尖力目标）⇒ **按变体的 remote_mode** 覆盖
        #   （空间默认值是 micro 档 ⇒ 不覆盖就是 micro 档 ⇒ 与真源一致）
        mode = spec.get("scenario.remote_mode", p["scenario"]["remote_mode"])
        for f in FINGERS:
            overlay["force_stage@pair:master_drive_%s" % f] = p["remote"]["force_stage_ratio"][mode]
            overlay["tip_force_target@pair:master_drive_%s" % f] = p["remote"]["tip_force_target"][mode]
        frozen = budget.frozen_values(p, vid)
        for pid, quantities in frozen.items():
            declared = (pair_attrs or {}).get(pid)
            for name, value in quantities.items():
                target = "%s_in" % name if name in CRITERION_VARS else FROZEN_TO_ATTR.get(name, name)
                if declared is not None and target not in declared:
                    continue  # 该对没有这个属性 ⇒ 跳过（不写非法覆盖）
                overlay["%s@pair:%s" % (target, pid)] = value
        overlay = dict(sorted(overlay.items()))
        overlay["_note"] = note
        out[vid] = overlay
        index[vid] = note
    return out, index


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只检查一致,不写文件")
    args = ap.parse_args()

    with open(PARAMS_PATH, "r", encoding="utf-8") as fh:
        p = json.load(fh)

    # 基线冻结值 = 变体 A
    frozen_a = budget.frozen_values(p, "A-baseline")
    space = build_space(p, frozen_a)
    pair_attrs = space.pop("_pair_attrs")
    variants, index = build_variants(p, pair_attrs)

    os.makedirs(SPACE_DIR, exist_ok=True)
    os.makedirs(VAR_DIR, exist_ok=True)

    space_path = os.path.join(SPACE_DIR, "telehand.json")
    # ★ 几何派生的**包围球**(局部系)注入 —— 由**网格真源**算 ⇒ 每次 build 都重算 ⇒ 不漂移;
    #   手写进 JSON 的 bounds 会被下一次 build 抹掉 ⇒ 而 `run.sh check` 要求逐字节一致 ⇒ 必须由生成链路产出。
    sys.path.insert(0, os.path.join(APP, "..", "..", "tools", "package"))
    import mesh_props_export as _mpe
    _mpe.inject_bounds(APP, space)
    space_text = json.dumps(space, ensure_ascii=False, indent=1) + "\n"

    targets = {space_path: space_text}
    for vid, overlay in variants.items():
        path = os.path.join(VAR_DIR, vid + ".json")
        targets[path] = json.dumps(overlay, ensure_ascii=False, indent=1) + "\n"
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
    print(
        "生成 %d 个文件(空间定义 + %d 个变体 + 索引);成员 %d · 函数 %d · 判据 %d · 对级属性 %d"
        % (
            len(targets),
            len(variants),
            len(space["members"]),
            len(space["functions"]),
            len(space["criteria"]),
            len(space["attributes"]),
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
