#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**视觉映射表 → 材质/色彩/细节** 的共享解析器(给动态 CAD 导出器用)。

★ **为什么单独一个模块**：`pose_glb.py`(GLB) 与 `pose_step.py`(STEP) 都要用
  「哪件什么颜色 / 什么材质 / 有哪些细节子几何」⇒ 抽一份 ⇒ 两边**同源同口径**
  ⇒ 不会出现「GLB 有颜色、STEP 没有」这种口径分裂。

★ **口径(与 `visual-map.json` 的 `materials_note` 一致)**：
  - 材质属**视觉层**(SP-55)⇒ **不进空间定义、不进内核**；物理函数读不到材质参数。
  - 纹理是**程序化**的(纯函数、无外部资源)⇒ 本模块只把纹理种类**映射成 PBR 参数**
    (metallic/roughness)，**不加载任何贴图文件**。
  - 颜色取 `parts[].color`(RGB 0–1)⇒ 确定性取值(取自 machine_model.rs 的既有配色)。

★ **PBR 映射表(为什么这么取)**：金属度看**表面是不是裸金属**，粗糙度看**表面形态**。
  - `brushed`(拉丝/阳极氧化铝)⇒ 高金属度、中粗糙
  - `stripe`(丝杠螺纹)⇒ 高金属度、较光
  - `perforated`(冲孔排屑板/喷漆钢板)⇒ 漆面 ⇒ 低金属度、中粗糙
  - `wood`(工件木板)⇒ 非金属、粗糙
  - `checker`(标定靶)⇒ 非金属、中粗糙
  工艺字段(process)里出现「铝/钢/木/喷漆」时**再校一次金属度**(工艺比纹理更权威)。
"""
import json

# ★ 纹理种类 → (metallic, roughness)；None = 没登记 ⇒ 用保守默认。
TEXTURE_PBR = {
    "brushed": (0.85, 0.35),
    "stripe": (0.90, 0.28),
    "perforated": (0.20, 0.55),
    "wood": (0.00, 0.80),
    "checker": (0.05, 0.62),
    "none": (0.00, 0.60),
}
DEFAULT_PBR = (0.00, 0.60)

# ★ **role 兜底材质**：不是每个 app 都手写了 `materials[]`
#   （laser 有 19 条，其余 app 目前是 0）⇒ ⇒ 若没有登记就用**按 role 推定**的档。
#   ⇒ 口径诚实：**这是推定，不是权威** ⇒ 推出的那一档必须能查、能改。
#   role 的语义来自视觉映射表自己（structure/motion/support/sensing/target/decorative）。
ROLE_PBR = {
    "structure": (0.85, 0.35),   # 机架/立柱/导轨 ⇒ 铝型材/钢
    "motion": (0.80, 0.30),      # 运动件(滑座/电机/丝杠) ⇒ 金属
    "support": (0.15, 0.55),     # 台面/支撑 ⇒ 喷漆钢板
    "sensing": (0.05, 0.45),     # 相机/投影头 ⇒ 光学件
    "target": (0.00, 0.75),      # 工件/标定靶 ⇒ 非金属
    "decorative": (0.00, 0.80),  # 装饰件 ⇒ 非金属
}

# ★ 工艺关键词 → (金属度下限, 说明)。只抬金属度，不抬粗糙度。
PROCESS_METAL = (
    ("铝", 0.85),
    ("阳极", 0.85),
    ("不锈钢", 0.80),
    ("钢", 0.55),
    ("黄铜", 0.85),
    ("木", 0.00),
    ("喷漆", 0.15),
    ("电镀", 0.80),
    ("亚克力", 0.00),
    ("尼龙", 0.00),
    ("PLA", 0.00),
    ("PEEK", 0.00),
)


def pbr_of(texture, process=""):
    """(texture, process) ⇒ (metallic, roughness)。纯函数 ⇒ 可复算。"""
    metal, rough = TEXTURE_PBR.get(texture, DEFAULT_PBR)
    for kw, m in PROCESS_METAL:
        if kw in (process or ""):
            metal = max(metal, m) if m >= metal else metal
            break
    return metal, rough


class VisualMap(object):
    """视觉映射表的只读视图：件(parts) / 材质(materials) / 细节(details)。"""

    def __init__(self, doc):
        self.doc = doc
        self.parts = {p["part_id"]: p for p in doc.get("parts", []) if p.get("part_id")}
        self.materials = {m["part_id"]: m for m in doc.get("materials", []) if m.get("part_id")}
        details = (doc.get("details") or {}).get("items") or []
        self.details = [d for d in details if d.get("host")]
        # ★ 细节的 host 是**件 id** ⇒ 要反查它属于哪个成员(细节挂在件下 ⇒ 件下挂成员)。
        self.part_to_member = {}
        for pid, p in self.parts.items():
            mid = p.get("member_id")
            if mid:
                self.part_to_member[pid] = mid

    # ---- 件 ----
    def color_of(self, part_id):
        """件的颜色(RGB 0–1)⇒ 没有登记就返回 None(让调用方决定兜底)。"""
        p = self.parts.get(part_id)
        if not p:
            return None
        c = p.get("color")
        if not c or len(c) < 3:
            return None
        return [float(c[0]), float(c[1]), float(c[2])]

    def pbr_of_part(self, part_id):
        """件 ⇒ (metallic, roughness)。

        ★ **三级来源**（后者兜底前者）：
          ① `materials[]` 里登记了 ⇒ 用登记的纹理+工艺（**有出处**）
          ② 件自带 `process` ⇒ 按工艺推定
          ③ 只有 `role` ⇒ 按 role 档推定（**推定档，须能查**）
        """
        m = self.materials.get(part_id) or {}
        part = self.parts.get(part_id) or {}
        proc = m.get("process") or part.get("process") or ""
        if m.get("texture"):
            return pbr_of(m["texture"], proc)
        if proc:
            return pbr_of("none", proc)
        return ROLE_PBR.get(part.get("role") or "", DEFAULT_PBR)

    def pbr_source(self, part_id):
        """⇒ "登记" / "工艺" / "role推定" —— 让"这档材质从哪来"**可查**（不装作有权威）。"""
        m = self.materials.get(part_id) or {}
        part = self.parts.get(part_id) or {}
        if m.get("texture"):
            return "登记"
        if (m.get("process") or part.get("process")):
            return "工艺推定"
        return "role推定" if part.get("role") else "默认"

    def members_with_parts(self):
        """有件的成员 id 集合(按映射表登记顺序)。"""
        out = []
        for p in self.parts.values():
            mid = p.get("member_id")
            if mid and mid not in out:
                out.append(mid)
        return out

    def parts_of_member(self, member_id):
        """某成员的件(按映射表顺序)。"""
        return [p for p in self.parts.values() if p.get("member_id") == member_id]

    def details_of_part(self, part_id):
        return [d for d in self.details if d.get("host") == part_id]


def load_visual_map(path):
    with open(path, "r", encoding="utf-8") as fh:
        return VisualMap(json.load(fh))
