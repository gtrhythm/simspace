#!/usr/bin/env python3
"""M8b · 制造级装配包生成器:紧固件清单 + 装配顺序 + 爆炸图(task-42 系)。

输入(只读真源):
  · apps/<app>/space/<space>.json —— 挂接树(placement = {parent, frame, offset})
  · artifacts/<app>/csg-tree.json —— 挂接树求值表(world_center_mm / 累计旋转)
  · apps/<app>/catalog/parts-*.json —— 紧固件外购目录(型号/规格/来源页)
  · apps/<app>/manufacturing/process-cards/*.md —— 工艺卡(扭矩默认档 · 装配工序 · 紧固依据)

输出(写 apps/<app>/manufacturing/assembly/):
  fasteners.json  —— 逐父子连接:satus ∈ declared/undeclared。
      ★ 诚实纪律:declared 必须**可核**(真源文本里同时出现该连接的父子成员与紧固型号
        —— 空间属性 / 工艺卡 / 目录);查不到 ⇒ 显式 "undeclared"(不许编型号/数量/扭矩)。
      设备级默认档(目录紧固件条目 + 工艺卡扭矩默认档)单列 device_default,不冒充连接级声明。
  order.json      —— 装配顺序:挂接树**拓扑序**(先父后子);每步:装什么/工具/扭矩/
      前置步骤/校验点(挂接边对账 N8b 口径);附与工艺卡的对账段。
  exploded.step + exploded.svg + exploded.png + exploded.manifest.json
                  —— 爆炸图:每成员沿其装配轴(父→子方向,世界系)外推
      dist = 12mm × 树深;step 为层级装配(NAUO + 外推 Location)。

用法: python3 assembly_pack.py <app> <space.json> <csg-tree.json> <out_dir>
"""
import hashlib
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import step_assembly as sa  # noqa: E402
# 候选池判据**单一实现**:直接复用拍板表的 catalog_fasteners(避免两份口径漂移)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "package"))
import fastener_decision_table as fdt  # noqa: E402

from OCP.BRep import BRep_Builder  # noqa: E402
from OCP.TopoDS import TopoDS_Compound  # noqa: E402
from OCP.TopLoc import TopLoc_Location  # noqa: E402

SCHEMA = "simspace-assembly-pack/1.0"
PACKER = {"id": "tools.validate.assembly_pack", "version": "1.0"}
TORQUE_DEFAULT = {"M3": 1.2, "M4": 2.8, "M8": 20.0}  # 工艺卡默认档(来源:process-cards)
EXPLODE_MM_PER_DEPTH = 12.0

FASTENER_TOKEN = re.compile(
    r"(?:M\d+(?:\.\d+)?×\d+|M\d+\s*(?:螺钉|螺丝|螺母)|热熔(?:铜)?螺母|heatset|ISO\s*4762|SHCS)")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_catalog_fasteners(app):
    """目录紧固件候选池 —— 判据单一实现:直接复用拍板表 tools/package/
    fastener_decision_table.py 的 catalog_fasteners(紧固特征规格 / 排除耗材 / 套件特例)。"""
    return fdt.catalog_fasteners(os.path.basename(app))


def load_torque_default(cards_dir):
    """扭矩默认档出处(工艺卡装配工序行;工程默认值,不是连接级声明)。"""
    if not os.path.isdir(cards_dir):
        return None
    m = re.compile(r"扭矩按默认档\(([^)]*)\)")
    for fn in sorted(os.listdir(cards_dir)):
        if not fn.endswith(".md"):
            continue
        text = open(os.path.join(cards_dir, fn), encoding="utf-8").read()
        hit = m.search(text)
        if hit:
            return {"values": hit.group(1), "source": f"manufacturing/process-cards/{fn}",
                    "note": "工程默认档(整卡通用),不是连接级扭矩声明"}
    return None


def member_card_files(cards_dir, member_id, member_part_hint=""):
    """与成员相关的工艺卡(文件名含成员 id 段,或卡内 零件:/id: 行含成员 id 段)。"""
    if not os.path.isdir(cards_dir):
        return []
    token = member_id.replace("_", "-")
    hits = []
    for fn in sorted(os.listdir(cards_dir)):
        if not fn.endswith(".md") or fn in ("index.md",):
            continue
        text = open(os.path.join(cards_dir, fn), encoding="utf-8").read()
        stem = fn[:-3]
        if token in stem or (member_part_hint and member_part_hint in stem):
            hits.append(f"manufacturing/process-cards/{fn}")
        elif token in text:
            hits.append(f"manufacturing/process-cards/{fn}")
    return hits


def find_declared_fastener(child, parent, cards_dir, space_attr_text):
    """连接级紧固声明:**只在真源文本可核时返回**。
    可核 = (子成员相关工艺卡 ∪ 子成员空间属性文本)里,同时出现紧固型号 token
    与父成员 id(或子成员 id)——绑定到这条连接,不是设备级泛指。"""
    texts = []
    for f in member_card_files(cards_dir, child):
        texts.append((f, open(os.path.join(cards_dir, os.path.basename(f)),
                              encoding="utf-8").read()))
    if space_attr_text:
        texts.append(("space:<child attrs>", space_attr_text))
    for src, text in texts:
        # ★ 词边界全命中:父 id 与子 id 都必须出现(防 "head"×"head_diameter" 假阳性)
        norm = text.replace("-", "_")
        tokens = {parent.replace("-", "_"), child.replace("-", "_")}
        if not all(re.search(rf"\b{re.escape(tok)}\b", norm) for tok in tokens):
            continue
        hit = FASTENER_TOKEN.search(text)
        if hit:
            model = hit.group(0)
            size = re.match(r"M(\d+(?:\.\d+)?)", model)
            torque = TORQUE_DEFAULT.get(f"M{size.group(1)}") if size else None
            return {
                "status": "declared",
                "fastener": {
                    "model": model,
                    "qty": "未声明(真源未给该连接的数量)",
                    "torque_nm": torque if torque is not None else "未声明(默认档未含该规格)",
                    "torque_source": "manufacturing/process-cards(默认档)" if torque else None,
                },
                "evidence": {"file": src, "excerpt": text[max(0, hit.start() - 20):hit.end() + 20]},
            }
    return None


def depth_of(mid, pl):
    n = 0
    while True:
        p = pl.get(mid)
        if not p:
            return n
        mid = p["parent"]
        n += 1


def main():
    app_dir, space_path, tree_path, out_dir = sys.argv[1:5]
    app = os.path.basename(app_dir)
    space = json.load(open(space_path, encoding="utf-8"))
    tree = json.load(open(tree_path, encoding="utf-8"))
    members = {m["member_id"]: m for m in tree.get("members", [])}
    pl = {mid: m.get("placement") for mid, m in members.items()}
    parents_referenced = {p["parent"] for p in pl.values() if p}
    no_placement = {mid for mid, p in pl.items() if not p}
    roots = sorted(parents_referenced & no_placement)
    root_member = roots[0] if len(roots) == 1 else None
    children = {}
    for mid, p in pl.items():
        if p:
            children.setdefault(p["parent"], []).append(mid)

    cards_dir = os.path.join(app_dir, "manufacturing", "process-cards")
    os.makedirs(out_dir, exist_ok=True)

    # ================= ① 紧固件清单 =================
    edges = []
    declared = 0
    for child in sorted(pl):
        p = pl[child]
        if not p:
            continue  # 根成员(无 placement ⇒ 无入边)
        parent = p["parent"]
        d = find_declared_fastener(child, parent, cards_dir, "")
        if d:
            declared += 1
            edges.append({
                "parent": parent, "child": child,
                "frame": p.get("frame"), "offset_m": p.get("offset_m"),
                **d,
            })
        else:
            edges.append({
                "parent": parent, "child": child,
                "frame": p.get("frame"), "offset_m": p.get("offset_m"),
                "status": "undeclared",
                "fastener": None,
                "note": "未声明紧固件(真源无该连接的紧固依据 —— 不许编;见落地稿待办)",
            })
    catalog_fasteners = load_catalog_fasteners(app_dir)
    torque_default = load_torque_default(cards_dir)

    def input_entry(path):
        return {"path": os.path.relpath(path, app_dir), "sha256": sha256_file(path)}

    fasteners = {
        "schema": "simspace-fasteners/1.0",
        "app": app,
        "packing_rule": ("declared 必须可核:真源文本同时出现该连接的父子成员与紧固型号;"
                          "查不到 ⇒ 显式 undeclared(不许编型号/数量/扭矩)。设备级默认档单列,不冒充连接级声明。"),
        "edges": edges,
        "device_default": {
            "catalog_fasteners": catalog_fasteners,
            "torque_default": torque_default,
            "note": "目录级外购标准件与整卡扭矩默认档;未按连接声明 ⇒ 不能当连接级紧固件用",
        },
        "summary": {"edges_total": len(edges), "declared": declared,
                    "undeclared": len(edges) - declared},
        "provenance": {
            "packer": PACKER,
            "inputs": [input_entry(space_path), input_entry(tree_path)],
        },
    }
    fas_path = os.path.join(out_dir, "fasteners.json")
    json.dump(fasteners, open(fas_path, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2, sort_keys=True)
    open(fas_path, "a", encoding="utf-8").write("\n")

    # ================= ② 装配顺序(挂接树拓扑序)=================
    step_of = {}
    steps = []
    def emit(mid):
        if mid in step_of:
            return step_of[mid]
        p = pl.get(mid)
        pres = []
        if p is not None:
            pres = [emit(p["parent"])]
        no = len(steps) + 1
        declared_edge = next((e for e in edges if e["child"] == mid and e.get("status") == "declared"), None)
        steps.append({
            "step": no,
            "action": "install",
            "member": mid,
            "parent": p["parent"] if p else None,
            "frame": p.get("frame") if p else None,
            "tool": "未声明(该连接紧固件未声明 ⇒ 工具未定)" if not declared_edge
                    else "内六角扳手(按紧固件规格)",
            "torque_nm": (declared_edge["fastener"]["torque_nm"] if declared_edge else None),
            "prerequisites": pres,
            "checkpoint": "挂接边对账:贴合间隙 == 声明值(f-assembly-spec N8b 口径);复合后 bbox 对账(mesh-export N8 系列)",
            "fastener": declared_edge["fastener"] if declared_edge else None,
        })
        step_of[mid] = no
        return no

    # 先根(无 placement 的根成员),再按 (深度,id) 拓扑展开
    def emit_all(mid):
        emit(mid)
        for child in sorted(children.get(mid, [])):
            emit_all(child)
    if root_member:
        emit_all(root_member)
    for mid in sorted(pl):  # 兜底:非单根时也全覆盖
        emit(mid)

    # 与工艺卡对账:成员有卡 ⇒ 卡内含装配工序;order 前置 == 挂接树父
    cards = []
    if os.path.isdir(cards_dir):
        cards = [f for f in sorted(os.listdir(cards_dir))
                 if f.endswith(".md") and f != "index.md"]
    aligned, mismatched = 0, []
    for s in steps:
        hits = member_card_files(cards_dir, s["member"])
        if not hits:
            continue  # 无卡成员(外购/装配层)不算不对齐,单独计数
        ok = any(("装配" in open(os.path.join(cards_dir, os.path.basename(h)),
                                 encoding="utf-8").read()) for h in hits)
        if ok:
            aligned += 1
        else:
            mismatched.append({"member": s["member"], "cards": hits,
                               "reason": "工艺卡无装配工序"})
    order = {
        "schema": "simspace-assembly-order/1.0",
        "app": app,
        "rule": "挂接树拓扑序(先装父后装子);连接紧固件已声明者带工具/扭矩,未声明者显式标未声明",
        "steps": steps,
        "process_card_alignment": {
            "rule": "成员有工艺卡 ⇒ 卡内必须含装配工序(与 order 的装配步骤同一件一序)",
            "members_with_cards": aligned + len(mismatched),
            "aligned": aligned,
            "mismatched": mismatched,
        },
        "provenance": {
            "packer": PACKER,
            "inputs": [input_entry(space_path), input_entry(tree_path)],
            "fasteners_file": {"path": "assembly/fasteners.json",
                               "sha256": sha256_file(fas_path)},
        },
    }
    ord_path = os.path.join(out_dir, "order.json")
    json.dump(order, open(ord_path, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2, sort_keys=True)
    open(ord_path, "a", encoding="utf-8").write("\n")

    # ================= ③ 爆炸图 =================
    # 世界外推向量:父→子方向(世界系)× 12mm × 树深;step 层级装配外推;SVG/PNG 预览
    explode_map, manifest_rows = {}, []
    for mid, p in pl.items():
        if not p:
            continue
        parent = p["parent"]
        wc = p["world_center_mm"]
        wcp = (pl.get(parent) or {}).get("world_center_mm", [0.0, 0.0, 0.0])
        d = [wc[i] - wcp[i] for i in range(3)]
        n = math.sqrt(sum(x * x for x in d)) or 1.0
        unit = [x / n for x in d]
        dist = EXPLODE_MM_PER_DEPTH * depth_of(mid, pl)
        explode_map[mid] = (unit, dist)
        manifest_rows.append({
            "member": mid, "parent": parent, "axis_unit_world": [round(x, 6) for x in unit],
            "explode_mm": dist, "world_center_mm": wc,
            "world_center_exploded_mm": [round(wc[i] + unit[i] * dist, 6) for i in range(3)],
        })
    exploded_step = os.path.join(out_dir, "exploded.step")
    flat_step = os.path.join(os.path.dirname(tree_path), "assembly.step")
    sa.run(step_in=flat_step, tree_path=tree_path, step_out=exploded_step,
           explode_map=explode_map)

    # 预览(SVG 矢量 + PNG 位图;包围盒示意,不是渲染 —— 诚实登记)
    try:
        import matplotlib
        # ★ SVG 的 clip-path id 由它派生 ⇒ 固定它 ⇒ 同一输入的 SVG 逐字节相同
        try:
            matplotlib.rcParams["svg.hashsalt"] = "simspace-exploded"
        except Exception:
            pass
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from mpl_toolkits.mplot3d import Axes3D  # noqa: F401
        from mpl_toolkits.mplot3d.art3d import Poly3DCollection
        fig = plt.figure(figsize=(14, 10))
        ax = fig.add_subplot(111, projection="3d")
        # 成员尺寸:space geom_size_*(mm;缺省 20mm 立方)
        size_of = {}
        for m in space.get("members", []):
            a = m.get("attrs", {})
            def sz(name, default):
                e = a.get(name)
                v = e.get("value") if isinstance(e, dict) else None
                return (v * 1000.0) if isinstance(v, (int, float)) else default
            size_of[m["id"]] = [sz("geom_size_x", 20.0), sz("geom_size_y", 20.0), sz("geom_size_z", 20.0)]
        after = {r["member"]: r["world_center_exploded_mm"] for r in manifest_rows}
        if root_member:
            after.setdefault(root_member, [0.0, 0.0, 0.0])
        for mid, c in after.items():
            sx, sy, sz = size_of.get(mid, [20.0, 20.0, 20.0])
            cx, cy, cz = c
            r = [[cx - sx / 2, cy - sy / 2, cz - sz / 2], [cx + sx / 2, cy - sy / 2, cz - sz / 2],
                 [cx + sx / 2, cy + sy / 2, cz - sz / 2], [cx - sx / 2, cy + sy / 2, cz - sz / 2],
                 [cx - sx / 2, cy - sy / 2, cz + sz / 2], [cx + sx / 2, cy - sy / 2, cz + sz / 2],
                 [cx + sx / 2, cy + sy / 2, cz + sz / 2], [cx - sx / 2, cy + sy / 2, cz + sz / 2]]
            faces = [[r[0], r[1], r[2], r[3]], [r[4], r[5], r[6], r[7]],
                     [r[0], r[1], r[5], r[4]], [r[2], r[3], r[7], r[6]],
                     [r[1], r[2], r[6], r[5]], [r[0], r[3], r[7], r[4]]]
            pc = Poly3DCollection(faces, facecolors=(0,0,0,0), edgecolors="#4477aa", linewidths=0.5)
            ax.add_collection3d(pc)
            ax.text(cx, cy, cz, mid, fontsize=4)
        allc = list(after.values())
        xs, ys, zs = [c[0] for c in allc], [c[1] for c in allc], [c[2] for c in allc]
        ax.set_xlim(min(xs) - 40, max(xs) + 40); ax.set_ylim(min(ys) - 40, max(ys) + 40)
        ax.set_zlim(min(zs) - 40, max(zs) + 40)
        ax.set_title(f"{app} exploded view (schematic bbox preview; mm)")
        for path in (os.path.join(out_dir, "exploded.png"), os.path.join(out_dir, "exploded.svg")):
            if path.endswith(".svg"):
                # ★ **SVG 必须逐字节可复现**(2026-12-28 实测撞到):matplotlib 默认会写
                #   ① `<dc:date>`(生成时间戳)② **随机 clip-path id**(`url(#p…)` 每次进程都不同)
                #   ⇒ ⇒ 同输入重出**字节不同** ⇒ ⇒ 工作树每跑一次闸门就脏一次
                #   ⇒ ⇒ 修法两条:`metadata={"Date": None}`(不写时间)+ `svg.hashsalt` 固定(⇒ id 稳定)
                fig.savefig(path, format="svg", metadata={"Date": None})
            else:
                fig.savefig(path, dpi=150)
        plt.close(fig)
        preview = True
    except Exception as exc:  # 预览失败不拦产物,显式登记
        preview = False
        manifest_rows.append({"preview_error": str(exc)})

    exploded_manifest = {
        "schema": "simspace-exploded/1.0",
        "app": app,
        "rule": f"每成员沿装配轴(父→子方向,世界系)外推 {EXPLODE_MM_PER_DEPTH:.0f}mm × 树深;step 层级装配(NAUO + 外推 Location)",
        "members": manifest_rows,
        "preview": {"png": "exploded.png" if preview else None,
                    "svg": "exploded.svg" if preview else None,
                    "note": "包围盒示意图(可看件名与层次),不是渲染"},
        "provenance": {
            "packer": PACKER,
            "inputs": [input_entry(space_path), input_entry(tree_path),
                       input_entry(os.path.join(os.path.dirname(tree_path), "assembly.step"))],
        },
    }
    json.dump(exploded_manifest, open(os.path.join(out_dir, "exploded.manifest.json"), "w",
             encoding="utf-8"), ensure_ascii=False, indent=2, sort_keys=True)
    open(os.path.join(out_dir, "exploded.manifest.json"), "a", encoding="utf-8").write("\n")

    print(json.dumps({
        "app": app, "edges": len(edges), "declared": declared,
        "undeclared": len(edges) - declared, "order_steps": len(steps),
        "preview": preview,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
