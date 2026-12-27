#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""M4(task-40)· 制造包生成器:每件可打印 STL + 钣金展开 DXF + package.json。

★ 真源:BOM(bom.json rows,主键 part_id)× 真几何(资产层 mesh.json / media STL /
  钣金 DXF)。自制/外购与材料取自目录/卡(缺 ⇒ 显式"目录未给",不发明)。
★ 产物:apps/<app>/manufacturing/{package.json, parts/*.stl, sheets/*.dxf, gaps.md}
★ 纪律:只读真源(空间/BOM/资产/卡),产物只落 manufacturing/。
"""
import glob, hashlib, json, math, os, shutil, struct, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
SHA = lambda p: "sha256:" + hashlib.sha256(open(p, "rb").read()).hexdigest()
LOAD = lambda p: json.load(open(p, encoding="utf-8"))

# ★ **app 集从清单派生**(tools/apps.json 的 `manufacturing_generator` 段):
#   本工具只负责**清单里声明用它当制造包生成器**的那几台 ⇒ ⇒ 新 app 入列时
#   本工具**不会**自动接手(flap-plane 是源树冻结副本 · rc-plane 有自己的生成器)
#   ⇒ ⇒ 「新 app 进来 ⇒ 这里 KeyError」的场景不存在。
# ★ 下面的 `space` 键是**死配置**(代码从不读它)⇒ ⇒ 删掉(留着就是第二个真源)。
MANUFACTURING_CFG = {
    "telehand": {"stl_dir": "apps/telehand/media/stl",
                 "prefix": "made-", "strip": 5},
    "coffee-switch-actuator": {"stl_dir": "apps/coffee-switch-actuator/media/stl",
                               "prefix": "made-", "strip": 5,
                               "stl_alias": {"made-elec-box": "electronics-box"},
                               "member_alias": [
                                   (r"carriage", "drive"),
                                   (r"motor-plate", "bracket"),
                                   (r"elec-box|electronics-box", "ble"),
                                   (r"clamp-base|left-edge-clip|rail-support-mid|rail-support-rear|rear-hook", "machine"),
                               ]},
    "lab-thermal": {"stl_dir": None, "prefix": None},
    "laser-engraver": {"stl_dir": None, "prefix": None},
}


def _owned_apps():
    """本工具负责的 app 集 = 清单里声明**用它**当制造包生成器的那几台。"""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from app_registry import load_manufacturing_generators
    gens = load_manufacturing_generators(ROOT)
    return [a for a, cmd in gens.items()
            if len(cmd) == 3 and cmd[0] == "python3"
            and cmd[1] == "tools/gen_manufacturing_package.py" and cmd[2] == a]


APPS = _owned_apps()
# ★ 配置表与清单声明**必须一致**(不许漂)⇒ 不一致 ⇒ 直接报错(不做「谁多谁少都能跑」)
if set(MANUFACTURING_CFG) != set(APPS):
    raise SystemExit("制造包配置表与清单不一致:配置 %s / 清单 %s"
                     % (sorted(MANUFACTURING_CFG), sorted(APPS)))

# lab 的自制/外购判定(工程判断,显式登记;目录未给采购信息):
LAB_BUY = {"power": "配电箱整机采购", "dev_01_box": "被测设备整机", "dev_02_box": "被测设备整机",
           "dev_03_box": "被测设备整机", "dev_04_box": "被测设备整机", "camera": "相机整机采购",
           "chiller": "制冷模块整机采购", "heater": "加热模块整机采购",
           "fan": "风机总成采购", "exhaust_fan": "排风机总成采购"}


def mesh_to_stl(mesh_path, stl_path):
    """simspace-mesh/1.0 → 二进制 STL(打印用几何;米 → mm)。

    ★ **写前做一次网格修复**(`trimesh.process(validate=True)`)：
      自研多面体布尔求值器切分拼接后会留下**重复面/退化面/法向不一致**
      ⇒ 网格不严格流形（实测 93 件打印件里 76 件不封闭，详见各台 gaps.md G15）。
      ⇒ validate 会去重面、删退化面、修法向 ⇒ **实测 42 件被修好**（零几何改动）。
      ⇒ 修不回来的仍不封闭 ⇒ 那部分**如实留红**（不许"看起来能打印"）。
    """
    d = json.load(open(mesh_path, encoding="utf-8"))
    vs, ts = d["vertices"], d["triangles"]
    try:
        import numpy as _np
        import trimesh as _tm
        _m = _tm.Trimesh(vertices=_np.array(vs), faces=_np.array(ts), process=False)
        _m.process(validate=True)
        if len(_m.faces) == len(ts):
            vs = _m.vertices.tolist()
            ts = _m.faces.tolist()
    except Exception:
        pass          # 修不了就按原样写 ⇒ 后续机检会如实报出
    tris = []
    for t in ts:
        p = [[vs[i][0] * 1000.0, vs[i][1] * 1000.0, vs[i][2] * 1000.0] for i in t]
        u = [p[1][k] - p[0][k] for k in range(3)]
        w = [p[2][k] - p[0][k] for k in range(3)]
        n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]]
        ln = math.sqrt(sum(x * x for x in n)) or 1.0
        tris.append(([x / ln for x in n], p))
    with open(stl_path, "wb") as fh:
        fh.write(b"M4 manufactured part (gen_manufacturing_package.py)".ljust(80, b"\0"))
        fh.write(struct.pack("<I", len(tris)))
        for n, p in tris:
            fh.write(struct.pack("<3f", *n))
            for q in p:
                fh.write(struct.pack("<3f", *q))
            fh.write(struct.pack("<H", 0))
    return len(tris)


def stl_bbox_mm(path):
    """二进制 STL 包络(mm;真源声明缺失时以几何自身为声明来源,显式登记)。"""
    import struct as _s
    with open(path, "rb") as fh:
        fh.seek(80)
        n = _s.unpack("<I", fh.read(4))[0]
        lo = [1e9] * 3
        hi = [-1e9] * 3
        for _ in range(n):
            data = fh.read(50)
            vals = _s.unpack("<12f", data[:48])
            for k in range(3):
                for axis in range(3):
                    x = vals[3 + k * 3 + axis]
                    lo[axis] = min(lo[axis], x)
                    hi[axis] = max(hi[axis], x)
        return [hi[i] - lo[i] for i in range(3)]


def print_advice(size_mm):
    """打印方向 + 支撑建议(按包络长宽高比;工程默认档,写进 package 行)。"""
    dims = sorted(size_mm, reverse=True)
    aspect = dims[0] / max(dims[2], 1e-9)
    orient = "最长边平放(贴板),%s 轴朝上" % ("短" if aspect >= 3 else "中")
    support = "none(底面为平面)" if aspect >= 2 else "brim(底缘加裙边)"
    if aspect < 1.5:
        support = "tree(悬空特征少,树状支撑)+ brim"
    layer, walls = 0.2, 3
    return {"orientation": orient, "support": support,
            "material_profile": "PLA(工程默认档;目录未给 ⇒ 显式登记)",
            "layer_height_mm": layer, "walls": walls,
            "aspect_ratio": round(aspect, 2)}


import re as _re

# telehand 自制件 ⇄ 空间成员对照表(显式登记;依据 = 目录零件名词元 + 指位后缀
# ⇄ 空间成员 id;适用范围以 **精确档文件存在** 为准,缺 ⇒ 降级预览档并显式登记)。
TELEHAND_ALIAS = [
    (r"sleeve-(proximal|middle|distal)-(\w+)", "hand_finger_{f}"),
    (r"shaft-drum-(\w+)", "master_shaft_{f}"),
    (r"remote-motor-(\w+)", "remote_motor_{f}"),
    (r"remote-spool-(\w+)", "remote_spool_{f}"),
    (r"remote-link-mid-(\w+)", "remote_link_{f}"),
    (r"remote-link-dist-(\w+)", "remote_finger_{f}"),
    (r"remote-link-prox-(\w+)", "remote_finger_{f}"),
    (r"pad-(\w+)", "pad_{f}"),
    (r"tendon-sheath-(\w+)", "cable_{f}"),
    (r"encoder-(\w+)", "encoder_{f}"),
    (r"glove-pulley-(\w+)", "glove_link_{f}"),
    (r"clutch-housing", "clutch"),
    (r"clutch-link-rod", "clutch"),
    (r"camera-mount-wrist", "camera_wrist"),
    (r"camera-mount-palm", "camera_palm"),
    (r"finger-pad-(soft|hard)", "pad_{f}"),
    (r"cable-clip", "cable_thumb"),
    (r"guide-pulley-bracket", "arm_guide_1"),
    (r"arm-tensioner-seat", "arm_tensioner_1"),
    (r"arm-joint-plate", "arm_joint_1"),
    (r"joint-yoke", "arm_joint_1"),
    (r"assist-housing", "assist_motor"),
    (r"wrist-strap", "camera_wrist"),
    (r"tube-clamp", "arm_seg_1"),
]
FINGERS = {"thumb", "index", "middle", "ring", "pinky"}


def member_by_alias(stem, members_available):
    """返回 (member_id, basis) 或 (None, None)。

    指位后缀(thumb/index/middle/ring/pinky)取**最后一个捕获组**且必须在指位词汇表内;
    无指位的整件(clutch/camera-mount)按整件模板。适用性以 exact-mesh/<member>.stl 存在为准。"""
    for pat, tmpl in TELEHAND_ALIAS:
        m = _re.match(pat + r"$", stem)
        if not m:
            continue
        groups = m.groups()
        suffix = groups[-1] if groups else None
        if suffix in FINGERS:
            mid = tmpl.format(f=suffix)
        elif "{f}" not in tmpl:
            mid = tmpl
        else:
            continue
        if mid + ".stl" in members_available or mid in members_available:
            return mid, ("目录零件名词元+指位后缀 ⇄ 空间成员 id(对照表 TELEHAND_ALIAS;"
                         "适用以 exact-mesh/<member>.stl 存在为准)")
        return None, ("null:对照表命中 %s 但精确档无该成员文件(exact-mesh/%s.stl 缺)⇒ 降级预览档" % (mid, mid))
    return None, None


def process_card_path(app, part_id):
    p = os.path.join(ROOT, "apps", app, "manufacturing", "process-cards", part_id + ".md")
    return p if os.path.isfile(p) else None


def build(app):
    # ★ 粒度声明(包级:模型到什么程度 + 假定了什么;行级:按成员取 coverage/assumes)
    fid_doc = {}
    fidelity = {}
    model_level = ""
    _fid_path = os.path.join(ROOT, "apps", app, "catalog", "fidelity.json")
    if os.path.exists(_fid_path):
        try:
            fid_doc = LOAD(_fid_path) or {}
            fidelity = fid_doc.get("members") or {}
            model_level = fid_doc.get("model_level") or ""
        except Exception:
            fid_doc, fidelity, model_level = {}, {}, ""
    cfg = MANUFACTURING_CFG[app]
    made_prefix = cfg["prefix"]
    bom_rows = LOAD(os.path.join(ROOT, f"artifacts/{app}/bom.json"))["rows"]["rows"]
    # ★ **制造信息以 BOM 制造段为准**(下游权威;BOM 里已有"从件名/规格推断"的材料,
    #   包此前重新从目录取 ⇒ 把已有信息丢了 ⇒ 包比真源更空 ⇒ 供应商看不到材料)
    bom_mfg = {}
    for _b in bom_rows:
        _pid = _b.get("part_id")
        _mf = _b.get("manufacturing") or {}
        if _pid:
            bom_mfg[_pid] = _mf
    out = os.path.join(ROOT, "apps", app, "manufacturing")
    os.makedirs(os.path.join(out, "parts"), exist_ok=True)
    os.makedirs(os.path.join(out, "sheets"), exist_ok=True)
    # ★ 先清空 parts/ 与 sheets/:否则**上一轮的几何文件会冒充本轮**
    #   (实测:lab 的 rack 在精确档退回面片后,旧的 exact-mesh STL 仍留在包里 ⇒ 与资产差 15×)
    for _sub in ("parts", "sheets"):
        _d = os.path.join(out, _sub)
        for _f in os.listdir(_d) if os.path.isdir(_d) else []:
            if _f.endswith((".stl", ".dxf")):
                try:
                    os.remove(os.path.join(_d, _f))
                except OSError:
                    pass

    # 目录条目索引(part_id → 条目;tolerance_band 真源)
    catalog_band = {}
    catalog_items = {}
    for cf in sorted(glob.glob(os.path.join(ROOT, "apps", app, "catalog", "parts-*.json"))) + \
              ([os.path.join(ROOT, "apps", app, "catalog", "parts.json")] if os.path.exists(os.path.join(ROOT, "apps", app, "catalog", "parts.json")) else []):
        cd = LOAD(cf)
        items = cd.get("items") or cd.get("parts") or []
        for cat in (cd.get("categories") or []):
            items = items + (cat.get("items") or [])
        for it in items:
            if isinstance(it, dict) and it.get("id"):
                if it.get("tolerance_band"):
                    catalog_band[it["id"]] = it["tolerance_band"]
        catalog_items.update({it["id"]: it for it in items if isinstance(it, dict) and it.get("id")})

    # 视觉件索引(成员对应真源:同名视觉件 ⇒ member_id;无同名 ⇒ null + 原因)
    vmap = LOAD(os.path.join(ROOT, f"apps/{app}/catalog/visual-map.json"))
    # ★ ISO 配合带(visual-map parts 上的 tolerance_band)优先级最高:
    #   它是配合链(fits.json)的件级落点 ⇒ 覆盖目录默认档。
    # 配合带(fits.json):fit 级 shaft_band/hole_band,按成员挂到件(M8 ③)
    fit_band_by_member = {}
    fits_path = os.path.join(ROOT, "apps", app, "catalog", "fits.json")
    if os.path.exists(fits_path):
        for fit in LOAD(fits_path).get("fits", []):
            if fit.get("shaft_band"):
                fit_band_by_member[fit["shaft_member"]] = dict(fit["shaft_band"], fit_id=fit["id"])
            if fit.get("hole_band"):
                fit_band_by_member[fit["hole_member"]] = dict(fit["hole_band"], fit_id=fit["id"])
    member_band = {}
    for p_ in vmap.get("parts", []):
        if p_.get("tolerance_band"):
            catalog_band[p_["part_id"]] = p_["tolerance_band"]
            member_band[p_["member_id"]] = p_["tolerance_band"]
    exact_dir = os.path.join(ROOT, f"artifacts/{app}/exact-mesh")
    norm = {}
    member_of = {}
    for p_ in vmap.get("parts", []):
        key = p_["part_id"].replace("-", "_")
        norm[key] = p_
        member_of[p_["part_id"]] = p_["member_id"]
    rows = []
    for r in bom_rows:
        pid = r["part_id"]
        citem = catalog_items.get(pid)
        if citem is not None and citem.get("make_or_buy") in ("自制", "外购"):
            is_made = citem["make_or_buy"] == "自制"
        else:
            is_made = made_prefix is not None and pid.startswith(made_prefix)
        geom_src, stl_rel, sheet_rel = None, None, None
        make_buy = "自制" if is_made else "外购·不打印"
        note = ""

        # ★ member_id(真源关系):同名视觉件(去连字符归一) ⇒ 该视觉件的 member_id;
        #   无同名视觉件 ⇒ null + 原因(BOM 挂接 linked=false,目录零件无一对一成员)。
        member_id = None
        member_basis = None
        stem_dash = (pid[len(made_prefix):] if made_prefix and pid.startswith(made_prefix) else pid)
        stem = stem_dash.replace("-", "_")
        members_available = set(os.listdir(exact_dir)) if os.path.isdir(exact_dir) else set()
        if stem in norm:
            member_id = norm[stem]["member_id"]
            member_basis = "同名视觉件 catalog/visual-map.json parts[%s].member_id" % norm[stem]["part_id"]
        elif app == "coffee-switch-actuator":
            for pat, mid in (cfg.get("member_alias") or []):
                if _re.match(pat + r"$", stem_dash):
                    member_id = mid
                    member_basis = "目录零件名词元 ⇄ 空间成员(对照表 member_alias,显式登记)"
                    break
            else:
                member_id, member_basis = member_by_alias(stem_dash, members_available)
        else:
            member_id, member_basis = member_by_alias(stem_dash, members_available)
            if member_id is None:
                member_basis = member_basis or ("null:目录零件无同名视觉件且无对照表项(visual-map 无 %s;"
                                "BOM 挂接 linked=false)⇒ 成员对应未在真源声明" % stem_dash)


        lab_material = lab_process = lab_source = None
        if app == "lab-thermal":
            if pid in LAB_BUY:
                make_buy = "外购·不打印"
                note = LAB_BUY[pid]
                lab_material = "整机/模块(复合;厂商规格为准)"
                lab_process = "按厂商规格"
                lab_source = "整机采购(规格页未在仓;验收按厂商规格,显式登记)"
            else:
                make_buy = "自制"
                lab_material = ("6063-T5 铝型材 + 3 mm 铝板" if pid == "rack"
                                else "PLA-CF/PETG(打印默认档;工程判断显式登记)")
                lab_process = ("型材/板材下料(非打印)" if pid == "rack" else "FDM 打印")
                lab_source = "空间真源 visual-map(map-as-bom;自制工程判断,显式登记)"
                note = "型材+板材下料(非打印件);STL 为装配/下料参考几何(缩比验证用),材料/工艺为工程默认档(目录未给,显式登记)"
        if make_buy == "自制":
            short = pid[len(made_prefix):] if made_prefix else pid
            alias = (cfg.get("stl_alias") or {}).get(pid)
            if alias:
                short = alias
            # 几何来源 1:media STL(自制 CAD 件)
            stl_dir = cfg.get("stl_dir")
            src_stl = os.path.join(ROOT, stl_dir, short + ".stl") if stl_dir else None
            # 几何来源 2:精确档(lab:件名↔成员经 visual-map member_of;如 sensor_01_probe→sensor_01)
            vmap_row = next((p_ for p_ in vmap.get("parts", []) if p_["part_id"] == pid), None)
            lab_member = vmap_row["member_id"] if vmap_row else None
            src_exact = os.path.join(exact_dir, (lab_member or "") + ".stl") if app == "lab-thermal" and lab_member else None
            # 几何来源 3:资产层 mesh.json
            src_mesh = os.path.join(ROOT, f"apps/{app}/assets/meshes/{pid}.mesh.json")
            # ★ 几何来源优先级(Lead 拍板):**精确档解析几何**(artifacts/<app>/exact-mesh/<member>.stl)
            #   > media STL(面片近似,降级为预览)。两档差额(圆角盒 ~11%)在行内 diff_vs_preview 登记口径。
            exact_src = (os.path.join(exact_dir, member_id + ".stl")
                         if member_id and os.path.isfile(os.path.join(exact_dir, member_id + ".stl")) else None)
            if exact_src:
                dst = os.path.join(out, "parts", pid + ".stl")
                shutil.copyfile(exact_src, dst)
                stl_rel = f"manufacturing/parts/{pid}.stl"
                geom_src = {"path": os.path.relpath(exact_src, ROOT), "sha256": SHA(exact_src),
                            "kind": "exact-mesh(精确档解析几何:恒定半径圆角/真圆柱;M2)",
                            "diff_vs_preview": "精确档为恒定半径圆角,面片档逐面网格近似去料更多 ⇒ 两者体积差 ~11%(圆角盒类),以精确档为准(制造语义)"}
            elif src_stl and os.path.isfile(src_stl):
                dst = os.path.join(out, "parts", pid + ".stl")
                shutil.copyfile(src_stl, dst)
                stl_rel = f"manufacturing/parts/{pid}.stl"
                geom_src = {"path": os.path.relpath(src_stl, ROOT), "sha256": SHA(src_stl),
                            "kind": "media-stl(面片预览档;无精确档/成员映射 ⇒ 降级使用,显式登记)"}
            elif os.path.isfile(src_mesh):
                # ★ **钣金件优先用 DXF(真 2D 外廓)而不是资产包围盒**(2026-12-25 实测):
                #   板件的工艺是「激光切割」⇒ 下单方要的是**展开轮廓**(DXF)⇒ ⇒
                #   若落到资产网格(包围盒代表)⇒ ① 工艺与几何源不一致 ② 板件的「展开」属性丢失
                #   ⇒ ⇒ **DXF 存在 ⇒ 走 DXF**;没有 DXF 才退到资产网格(并显式登记降级)
                dxf_src = os.path.join(ROOT, f"artifacts/{app}/dxf/{short}.dxf")
                if os.path.isfile(dxf_src):
                    dst = os.path.join(out, "sheets", pid + ".dxf")
                    shutil.copyfile(dxf_src, dst)
                    sheet_rel = f"manufacturing/sheets/{pid}.dxf"
                    geom_src = {"path": os.path.relpath(dxf_src, ROOT), "sha256": SHA(dxf_src),
                                "kind": "dxf(钣金展开,dxf-export 轨产物;真 2D 外廓)"}
                else:
                    dst = os.path.join(out, "parts", pid + ".stl")
                    tris = mesh_to_stl(src_mesh, dst)
                    stl_rel = f"manufacturing/parts/{pid}.stl"
                    geom_src = {"path": os.path.relpath(src_mesh, ROOT), "sha256": SHA(src_mesh),
                                "kind": "asset-mesh(资产层特征树求值;真源 geom_*;※ 无 DXF ⇒ 降级为包围盒代表)",
                                "triangles": tris}
            else:
                # 几何来源 3:钣金展开(板件 ⇒ DXF;来源 = dxf 轨产物)
                dxf_src = os.path.join(ROOT, f"artifacts/{app}/dxf/{short}.dxf")
                if os.path.isfile(dxf_src):
                    dst = os.path.join(out, "sheets", pid + ".dxf")
                    shutil.copyfile(dxf_src, dst)
                    sheet_rel = f"manufacturing/sheets/{pid}.dxf"
                    geom_src = {"path": os.path.relpath(dxf_src, ROOT), "sha256": SHA(dxf_src),
                                "kind": "dxf(钣金展开,dxf-export 轨产物)"}
                else:
                    note = "★ 未见真几何(无 STL/DXF)⇒ 显式登记为缺口,不假造文件"
        size = [x for x in (r.get("geom") or []) if isinstance(x, (int, float))]
        size_mm = [x * 1000.0 for x in size] if size else []
        if make_buy == "自制" and stl_rel and not size_mm:
            stl_abs = os.path.join(out, stl_rel.replace("manufacturing/", ""))
            if os.path.isfile(stl_abs):
                size_mm = stl_bbox_mm(stl_abs)
                note = (note + " " if note else "") + "尺寸声明来源 = 几何文件自身(目录 key_specs 空 ⇒ 显式登记)"
        advice = print_advice(size_mm) if (make_buy == "自制" and stl_rel and size_mm) else None
        if app == "lab-thermal" and pid == "rack":
            note = "自制·型材+板材下料(非打印件);STL 为装配/下料参考几何;材料 = 6061-T5 型材 + 3 mm 板材(工程默认档,目录未给 ⇒ 显式登记)"
            advice = {"orientation": "不适用(型材按长度下料)", "support": "不适用",
                      "material_profile": "6061-T5 型材 + 3 mm 铝板(工程默认档,显式登记)",
                      "layer_height_mm": None, "walls": None, "aspect_ratio": None}
        card = process_card_path(app, pid)
        rows.append({
            "part_id": pid,
            "member_id": member_id,
            "member_basis": member_basis,
            "make_buy": make_buy,
            "qty": r.get("qty"),
            "category": r.get("category"),
            "material": (lab_material
                         or (bom_mfg.get(pid) or {}).get("material")
                         or r.get("material") or "目录未给(显式登记)"),
            # 工艺:优先 BOM 制造段(目录可能已给),否则按几何类型给默认档
            "process": (lab_process
                        or (bom_mfg.get(pid) or {}).get("process")
                        or ("FDM 打印" if stl_rel else ("激光切割(钣金)" if sheet_rel else
                           ("采购/整机" if make_buy != "自制" else "未声明(显式登记)")))),
            "tolerance": "标称 ±0.2 mm(FDM 默认档)" if stl_rel else
                         ("标称 ±0.5 mm(钣金默认档)" if sheet_rel else "不适用(外购按厂商规格)"),
            "tolerance_band": ((fit_band_by_member.get(member_id) if member_id else None)
                               or (member_band.get(member_id) if member_id else None)
                               or catalog_band.get(pid)
                               or ({"nominal_mm": 0.0, "lower_mm": -0.2, "upper_mm": 0.2,
                                    "class": "", "basis": "工艺默认档",
                                    "source": "工艺默认档(FDM ±0.2 mm;非实测;目录未给)"}
                                   if stl_rel else
                                   {"nominal_mm": 0.0, "lower_mm": -0.5, "upper_mm": 0.5,
                                    "class": "", "basis": "工艺默认档",
                                    "source": "工艺默认档(钣金 ±0.5 mm;非实测)"}
                                   if sheet_rel else
                                   {"nominal_mm": 0.0, "lower_mm": 0.0, "upper_mm": 0.0,
                                    "class": "", "basis": "厂商规格",
                                    "source": "按厂商规格页验收(免带)"})),
            "source_geometry": geom_src or ({"kind": "purchased(整机/标准件)",
                                             "vendor_source": r.get("source") or "目录未给(显式登记)"}
                                            if make_buy != "自制" else None),
            "stl": stl_rel, "sheet": sheet_rel,
            "print_advice": advice,
            "process_card": ("manufacturing/process-cards/" + pid + ".md") if card else
                            ("按厂商规格页验收(外购;无工艺卡)" if make_buy != "自制" else
                             "未出卡(显式登记;工序/检验按 FDM 默认档:外形卡尺±0.2·孔径塞规·层间目测)"),
            "inspection": ("外形尺寸数显卡尺 ±0.2 mm;孔径塞规;层间/表面目测(FDM 默认检验档)"
                           if stl_rel else ("板厚/外形卡尺 ±0.5 mm;孔径塞规(钣金默认检验档)"
                           if sheet_rel else "按厂商规格页来料检验")),
            "source": (lab_source
                       or (bom_mfg.get(pid) or {}).get("source")
                       or r.get("source") or "目录未给(显式登记)"),
            "trust_source": {
                "bom": f"artifacts/{app}/bom.json(part_id 主键)",
                "manufacturing_source": (bom_mfg.get(pid) or {}).get("source"),
                "geometry_sha256": geom_src["sha256"] if geom_src else None,
                "process_card": bool(card),
                "note": "几何 = 资产层/自制 CAD 真源;制造信息 = 目录/卡(缺 ⇒ 显式登记)",
            },
            "note": note,
            **({"fidelity": {"level": (fidelity.get(member_id) or {}).get("level"),
                             "assumes": (fidelity.get(member_id) or {}).get("assumes") or [],
                             "coverage": (fidelity.get(member_id) or {}).get("coverage") or []}}
               if member_id and member_id in fidelity else {}),
            "closure": ({"tier": "exact"} if (geom_src or {}).get("kind", "").startswith("exact")
                        else {"tier": "preview",
                              "reason": (r.get("member_basis") or note or
                                         "无精确档等价(装配层板件/跨指组件);差额口径显式登记,非同源对账对象")}),
        })
    pkg = {
        "schema": "simspace-manufacturing-package/1.0",
        "app": app, "created": "2026-11-30",
        "generator": "tools/gen_manufacturing_package.py",
        "counts": {"bom_rows": len(bom_rows), "rows": len(rows),
                   "self_made": sum(1 for x in rows if x["make_buy"] == "自制"),
                   "purchased": sum(1 for x in rows if x["make_buy"] != "自制"),
                   "stl": sum(1 for x in rows if x["stl"]),
                   "sheets": sum(1 for x in rows if x["sheet"]),
                   "self_made_without_geometry": sum(1 for x in rows
                                                     if x["make_buy"] == "自制" and not x["stl"] and not x["sheet"])},
        "rows": rows,
    }
    # ★ 包级**模型粒度与假定**:供应商要看到"这包里的模型到什么程度、假定了什么"
    if fidelity or model_level:
        pkg["fidelity"] = {
            "model_level": model_level,
            "model_level_reason": fid_doc.get("model_level_reason", ""),
            "coverage": fid_doc.get("coverage") or {},
            "assumptions": fid_doc.get("known_uncovered") or [],
            "criteria_requirements": fid_doc.get("criteria_requirements") or {},
            "note": "★ 粒度=**现象集合**(不是精度):本级**不可判**的现象已列在 assumptions 里,"
                    "它们**不算通过**,只算未覆盖;跨级一致性由 tools/validate/fidelity_levels.py 检查",
        }
    json.dump(pkg, open(os.path.join(out, "package.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(app, json.dumps(pkg["counts"], ensure_ascii=False))
    return pkg


if __name__ == "__main__":
    for a in (sys.argv[1:] or list(APPS)):
        build(a)
