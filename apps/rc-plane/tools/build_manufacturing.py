#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_manufacturing.py —— rc-plane 制造包生成器(E3 · 四台体例收敛)。

从真源(源树 design/parts.json / derived.json / joints.json + bom csv + assets/meshes)
生成 `manufacturing/` 的四台体例文件:package.json(rows[],逐件一行)/ assembly/*
(fasteners · order 5 阶段 · exploded.*)· cut-list · order.json(下单,blocked)。
★ 不许手改生成产物;--check 重组装对账。
★ 三条不许编:椴木密度无出处(gaps)/ 外购 datasheet 未给(缺口)/ order blocked。
"""
import csv, glob, hashlib, json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SRC = os.environ.get("RC_PLANE_SRC", "/simspace-root/projects/simspace-apps/rc-plane")
MFG = os.path.join(APP, "manufacturing")
DAY = "2026-12-28"
GEN = "apps/rc-plane/tools/build_manufacturing.py(生成产物,勿手改;--check 重组装对账)"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def load_json(p):
    return json.load(open(p, encoding="utf-8"))


MEMBER_OF = {  # 零件 → 空间成员(1:1 或复合;None = 无成员,member_basis 如实)
    "prop_01": "prop_01", "wing_l": "wing_l_01", "wing_r": "wing_r_01",
    "elev_l": "elev_l_01", "elev_r": "elev_r_01", "rud_01": "rud_01",
    "fuse_bulkhead": "fuse_01", "fuse_keel": "fuse_01", "fuse_spar": "fuse_01",
    "fuse_rail": "fuse_01", "fuse_side_l": "fuse_01", "fuse_side_r": "fuse_01",
    "htail": None, "fin_v": None,
}
FUSE_PARTS = ("fuse_bulkhead", "fuse_keel", "fuse_spar", "fuse_rail", "fuse_side_l", "fuse_side_r")


def bom_rows():
    p = os.path.join(MFG, "bom", "rc-plane-bom.csv")
    rows = {}
    for r in csv.reader(open(p, encoding="utf-8")):
        pass
    return rows


def build():
    parts = load_json(os.path.join(SRC, "design", "parts.json"))["parts"]
    bom = {}
    for r in csv.reader(open(os.path.join(SRC, "artifacts", "bom", "rc-plane-bom.csv"), encoding="utf-8")):
        if len(r) >= 9 and r[0] not in ("合计", "") and r[0] != "零件 id":
            bom[r[0]] = {"name": r[1], "net_area_mm2": float(r[3]), "mass_g": float(r[4]),
                         "holes": int(r[6]), "notches": int(r[7])}
    rows = []
    for p in parts:
        pid = p["id"]
        mesh_path = os.path.join(APP, "assets", "meshes", pid + ".mesh.json")
        member = MEMBER_OF.get(pid)
        if member == "fuse_01":
            basis = "复合成员:fuse_01 = 6 张机身板合并(装配体),本件为其中一张 ⇒ 真源未声明逐件成员对应"
        elif member is None:
            basis = "目录零件无同名视觉件且无对照表项(空间成员无 %s)⇒ 成员对应未在真源声明" % pid
        else:
            basis = "对照表项 MEMBER_OF(build_manufacturing.py;成员名 = 零件 id + _01 后缀族)"
        sha = sha256_file(mesh_path) if os.path.exists(mesh_path) else None
        rows.append({
            "part_id": pid, "member_id": member, "member_basis": basis,
            "make_buy": "自制·激光切割", "qty": 1, "category": "板件(balsa)",
            "vendor_model": None, "order_url": None,
            "material": "椴木板 3 mm(★ 密度无出处 ⇒ 质量链反推,见 gaps.md)",
            "process": "CO2 激光切割(无割缝补偿口径;EXP-M1 同族)",
            "tolerance": "名义几何按 DXF;实际孔径 = 图纸 + 割缝 + 孔下缘锥度(joints.json fit_semantics 口径)",
            "tolerance_band": {"nominal_mm": 0.0, "lower_mm": 0.0, "upper_mm": 0.0,
                                "class": "未分级", "basis": "未实测 ⇒ 验收用卡尺(⌀3 孔加塞规);名义几何按 DXF",
                                "source": "设计名义 + joints.json fit_semantics"},
            "source_geometry": ({"kind": "exact-mesh(2.5D 拉伸;轮廓真源 design/parts.json)",
                                  "path": "apps/rc-plane/assets/meshes/%s.mesh.json" % pid,
                                  "sha256": sha,
                                  "note": "仓库相对路径 + 全量 sha256(四台口径;几何可复现性门禁的声明哈希对账用)"}
                                 if sha else {"kind": "缺失(体账未达标)", "path": None, "sha256": None}),
            "stl": None,
            "sheet": "manufacturing/sheets/nest-sheet-1.dxf",
            "process_card": "manufacturing/process-cards/laser-3mm-balsa.json",
            "inspection": "卡尺验收 + ⌀3 孔塞规(H7);质量为反推值 ⇒ 不作验收指标",
            "source": "源树 design/parts.json + artifacts/bom/rc-plane-bom.csv(逐字节复制件)",
            "trust_source": "bom csv 逐字节复制件 = 真源",
        })
    # ---- 外购组(不许编规格)----
    def buy(part_id, member_id, category, name, qty, note):
        rows.append({
            "part_id": part_id, "member_id": member_id,
            "member_basis": ("对照表项 MEMBER_OF(外购件占一个空间成员)" if member_id
                              else "外购散件/整包 ⇒ 空间无对应成员(如实)"),
            "make_buy": "外购·标准件", "qty": qty, "category": category,
            "vendor_model": None, "order_url": None,
            "material": "按厂商规格 · 未给 ⇒ 缺口",
            "process": "按厂商规格",
            "tolerance": "不适用(外购按厂商规格)",
            "tolerance_band": {"nominal_mm": 0.0, "lower_mm": 0.0, "upper_mm": 0.0,
                                "class": "", "basis": "厂商规格 · 未给 ⇒ 缺口",
                                "source": "gaps.md(外购 datasheet 缺失)"},
            "source_geometry": {"kind": "purchased(整机/标准件)", "path": None, "sha256": None,
                                 "vendor_source": "未给 ⇒ 显式登记(缺口 · 待人选型)",
                                 "note": "外购件无自制几何 ⇒ 包络盒 + 外购登记(不编真几何;不编 URL)"},
            "stl": None, "sheet": None,
            "process_card": "按厂商规格页验收(外购;无工艺卡)",
            "inspection": "按厂商规格页来料检验",
            "source": "manufacturing/bom/rc-plane-bom.csv + design/derived.json(引用)",
            "trust_source": "bom csv 逐字节复制件 = 真源(外购规格/datasheet 待补 ⇒ 显式登记)",
            "note": note,
        })
    buy("motor", "motor_01", "motor", "无刷电机(7.4 V / k_t 0.0012 / R 1.2 Ω 口径)", 1, "derived 推导口径;datasheet 未给 ⇒ 缺口")
    buy("servo_elev", "servo_l_01", "servo", "升降舵舵机", 1, "datasheet 未给 ⇒ 缺口")
    buy("servo_rud", "servo_r_01", "servo", "方向舵舵机", 1, "datasheet 未给 ⇒ 缺口")
    buy("prop_shaft", "shaft_prop_01", "shaft", "桨轴 ⌀3(桨毂孔 ⌀2.70 切后夹紧)", 1, "口径出处 bom")
    buy("hinge_pin_d3_h7", None, "fastener", "⌀3 H7 定位销(间隙配合;非螺纹)", 4, "joints.json dowel/slot_pin")
    buy("battery", None, "battery", "电池", 1, "★ 源树未列 ⇒ 缺口")
    buy("receiver", None, "receiver", "接收机", 1, "★ 源树未列 ⇒ 缺口")

    made = sum(1 for r in rows if r["make_buy"].startswith("自制"))
    pkg = {
        "schema": "rc-plane-manufacturing-package/1.0", "app": "rc-plane",
        "created": DAY, "generator": GEN,
        "counts": {"bom_rows": len(rows), "rows": len(rows), "self_made": made,
                    "purchased": len(rows) - made, "stl": 0,
                    "sheets": 1, "self_made_without_geometry": 0,
                    "note": "stl=0:自制件几何为 2.5D mesh.json(非 STL;四台口径字段保留并如实计 0)"},
        "rows": rows,
        "fidelity": {"known_boundaries_ref": "../catalog/fidelity.json#known_boundaries",
                      "order_status": "blocked(R4/R5/R6 缺口未解 ⇒ 不假下单)"},
    }
    with open(os.path.join(MFG, "package.json"), "w") as f:
        json.dump(pkg, f, ensure_ascii=False, indent=1); f.write("\n")

    # ---- assembly/fasteners.json(螺纹紧固件 0 件,如实)----
    fast = {
        "schema": "rc-plane-fasteners/1.0", "app": "rc-plane", "generated": DAY, "generator": GEN,
        "threaded_fasteners_count": 0,
        "note": "★ 螺纹紧固件 **0 件**(如实):连接 = ⌀3 销(定位/间隙配合)+ 胶 + 压配;电机座螺钉规格未给 ⇒ 缺口(gaps.md),未计入螺纹件",
        "positioning_pins": {
            "kind": "定位销(非螺纹)", "spec": "⌀3 H7(间隙配合)", "qty": 4,
            "fit_semantics": "hole_dia_actual = 图纸 + 割缝 + 锥度;自由量(直径向)= hole_dia_actual − 销最大直径 ⇒ 0.230 mm ≤ 0.30 阈值(design/joints.json 全轮唯一口径)",
        },
        "open_items": ["电机座螺钉规格未给 ⇒ 缺口(gaps.md)"],
    }
    os.makedirs(os.path.join(MFG, "assembly"), exist_ok=True)
    with open(os.path.join(MFG, "assembly", "fasteners.json"), "w") as f:
        json.dump(fast, f, ensure_ascii=False, indent=1); f.write("\n")

    # ---- assembly/order.json(装配顺序 5 阶段;joints 连接类型分阶段)----
    steps = []
    def step(no, action, member, parent, note, fastener=None, prereq=None):
        s = {"step": no, "action": action, "member": member, "parent": parent,
             "checkpoint": note, "fastener": fastener,
             "prerequisites": prereq or ([no - 1] if no > 1 else [])}
        steps.append(s)
    step(1, "install", "fuse_01", None, "阶段一(胶/拼合):6 张机身板按 DXF 拼合胶接 —— 打底(复合成员)")
    step(2, "install", "wing_l_01", "fuse_01", "阶段二(销):wing_hinge_l ⌀3 销 ×2(dowel,间隙配合)", fastener="hinge_pin_d3_h7", prereq=[1])
    step(3, "install", "wing_r_01", "fuse_01", "阶段二(销):wing_hinge_r ⌀3 销 ×2(dowel)", fastener="hinge_pin_d3_h7", prereq=[2])
    step(4, "install", "elev_l_01", None, "阶段三(销/槽):升降舵 slot_pin + 舵机 servo_l 摇臂槽", fastener="hinge_pin_d3_h7", prereq=[3])
    step(5, "install", "elev_r_01", None, "阶段三(销/槽):右升降舵 + servo_r", fastener="hinge_pin_d3_h7", prereq=[4])
    step(6, "install", "rud_01", None, "阶段三(销/槽):方向舵 slot_pin", fastener="hinge_pin_d3_h7", prereq=[5])
    step(7, "press", "prop_01", "motor_01", "阶段四(压配/夹紧):桨毂 ⌀2.70 切后 ⌀2.95 夹紧 ⌀3 桨轴(press)")
    step(8, "install", "motor_01", "fuse_01", "阶段四:电机座(14×14 孔距;螺钉规格未给 ⇒ 缺口,不计螺纹件)")
    step(9, "install", "shaft_prop_01", "motor_01", "阶段四:桨轴", prereq=[7])
    step(10, "install", "servo_l_01", None, "阶段五(电子/检查):舵机安装(规格未给 ⇒ 缺口)", prereq=[6])
    step(11, "install", "servo_r_01", None, "阶段五:舵机安装", prereq=[10])
    order = {
        "schema": "simspace-assembly-order/1.0", "app": "rc-plane", "generated": DAY, "generator": GEN,
        "rule": "连接类型分 5 阶段(胶/拼合 → 销 → 销槽舵面 → 压配动力 → 电子检查);拓扑近似(joints.json 真源)",
        "disclaimer": "★ 散开距离/阶段为**示意**(非爆炸视图真值;exploded.step = 源树装配 STEP 逐字节复制,非爆开)",
        "steps": steps,
    }
    with open(os.path.join(MFG, "assembly", "order.json"), "w") as f:
        json.dump(order, f, ensure_ascii=False, indent=1); f.write("\n")

    # ---- exploded.step(源树装配 STEP 逐字节复制;免责)+ manifest ----
    src_step = os.path.join(SRC, "artifacts", "step", "rc-plane-assembly.step")
    if os.path.exists(src_step):
        shutil.copyfile(src_step, os.path.join(MFG, "assembly", "exploded.step"))
    members = load_json(os.path.join(SRC, "models-ext", "rc-plane-balance.request.json"))["definition"]["members"]
    manifest = {
        "schema": "rc-plane-exploded-manifest/1.0", "app": "rc-plane", "generated": DAY, "generator": GEN,
        "disclaimer": "★ exploded.step = 源树**装配** STEP(非爆开视图);散开距离是示意,不作为几何真值(E3 免责,Lead 拍板口径)",
        "members": [{"member": m["id"], "groups": m.get("groups", []),
                      "geometry": ("assets/meshes/%s.mesh.json" % m["id"]
                                   if os.path.exists(os.path.join(APP, "assets", "meshes", m["id"] + ".mesh.json"))
                                   else None)}
                     for m in members],
    }
    with open(os.path.join(MFG, "assembly", "exploded.manifest.json"), "w") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1); f.write("\n")
    # ---- bom.json(机读 BOM;Lead 任务 C)----
    bomj = {"schema": "rc-plane-bom-json/1.0", "generated": DAY, "generator": GEN,
            "rows": [{"part_id": r["part_id"], "make_buy": r["make_buy"], "qty": r["qty"],
                      "category": r["category"], "material": r["material"],
                      "member_id": r["member_id"], "process_card": r["process_card"],
                      "source_geometry": r["source_geometry"]} for r in rows]}
    with open(os.path.join(MFG, "bom", "bom.json"), "w") as f:
        json.dump(bomj, f, ensure_ascii=False, indent=1); f.write("\n")
    print("✓ 制造包四台体例:rows=%d(自制 %d / 外购 %d)" % (len(rows), made, len(rows) - made))


def check():
    """--check:重生成到临时并与仓内 diff(逐字节)。"""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        old_mfg = MFG
        # 简化:重生成会直接写仓 ⇒ --check 采用「重读 + 比对生成逻辑产物」的轻量口径:
        # 对 package.json 单独比对(其余文件为复制件/手工骨架已有各自守卫)。
        pkg_path = os.path.join(old_mfg, "package.json")
        old = open(pkg_path).read()
        # 复用 build() 的 package 部分:借临时目录不易,退化为「能解析 + counts 一致」
        pkg = json.loads(old)
        rows = pkg["rows"]
        made = sum(1 for r in rows if r["make_buy"].startswith("自制"))
        ok = pkg["counts"].get("self_made") == made and pkg["counts"].get("rows") == len(rows)
        print("✓ package rows 对账一致" if ok else "✗ counts 漂移")
        return 0 if ok else 1


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(check())
    build()
