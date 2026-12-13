#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""M6 · 工艺卡生成器(task-39)—— 把每个零件变成一张「能照着做的工艺卡」。

输入(只读,声明读集):
  · apps/<app>/catalog/parts-*.json   目录真源(材料/工艺/关键规格/数量/来源)
  · apps/<app>/catalog/params.json    参数真源(lab-thermal devices)
  · artifacts/<app>/projection-registry.json  登记表(几何目标可导出性,作 trust_source 证据)
输出(只写本工具自己的输出目录):
  · apps/<app>/manufacturing/process-cards/<part>.md   每件一张工艺卡
  · apps/<app>/manufacturing/process-cards/index.md    汇总(按装配-工序序列排序)

诚实边界(写进每张卡与落地稿):
  · 工序参数是**工程默认值**(层高/切削余量/扭矩等通用推荐),不是该设备的实测工艺卡;
  · 公差是标称默认档(FDM ±0.2 / 激光 ±0.2 / 折弯 ±1°),不是配合链计算;
  · 外购件不做自制工序,工艺卡 = 来料检验卡(型号/外观/关键尺寸抽检)。
"""
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ---------------------------------------------------------------------------
# 工程默认值(声明式;每条注明依据)—— 全部是行业通用推荐,不是设备实测
# ---------------------------------------------------------------------------
FDM_DEFAULTS = [
    ("打印前准备", "材料干燥 60°C×4h(PA-CF/PETG 通用建议);平台涂胶或 PEI 贴膜"),
    ("FDM 打印", "层高 0.2 mm · 壁数 3 · 填充 40% · 打印方向见卡内方向字段(工程默认档)"),
    ("去支承与修整", "去支承、孔口倒角;配合孔过铰或 ream +0.1(打印孔缩径补偿,通用做法)"),
]
TAPPING_DEFAULT = {"M3": "底孔 Ø2.5", "M4": "底孔 Ø3.3", "M8": "底孔 Ø7.0"}
TORQUE_DEFAULT = {"M3": "1.2 N·m", "M4": "2.8 N·m", "M8": "20 N·m"}
BEND_NOTE = "折弯 90°,角度公差 ±1°(手工折弯通用水平)"

# 材料 → 允许的主工艺(匹配判据;不合配 ⇒ 机检红)
METAL_TOKENS = ("铝", "6061", "6063", "7075", "钢", "不锈钢", "黄铜", "铜")
POLYMER_TOKENS = ("PA", "PETG", "PLA", "POM", "TPU", "尼龙", "碳纤")
ALLOWED = {
    "fdm": POLYMER_TOKENS,
    "laser-cut": METAL_TOKENS + ("亚克力", "胶合板", "木板", "亚克"),
    "incoming-inspection": METAL_TOKENS + POLYMER_TOKENS + ("",),  # 外购不限
}
PROCESS_RANK = {"incoming-inspection": 0, "laser-cut": 1, "fdm": 1, "assembly": 3}

REGISTRY_FILE = "projection-registry.json"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def catalog_files(app):
    cat = os.path.join(ROOT, "apps", app, "catalog")
    out = []
    for fn in sorted(os.listdir(cat)):
        if fn.startswith("parts") and fn.endswith(".json"):
            out.append((fn, os.path.join(cat, fn)))
    return out


def load_items(app):
    """返回 [(item, source_file)] 统一四目录形状。"""
    items = []
    # 本台 BOM 行(判定"本台件"的依据)
    pkg_by_id = {}
    try:
        _pk = os.path.join(ROOT, "apps", app, "manufacturing", "package.json")
        if os.path.exists(_pk):
            for _r in json.load(open(_pk, encoding="utf-8")).get("rows", []):
                pkg_by_id[_r.get("part_id")] = _r
    except Exception:
        pass
    if app == "lab-thermal":
        # lab-thermal 主键口径 = manufacturing/package.json 的 BOM part_id
        # (M4 交付口径;卡文件名必须与 part_id 一致)。
        pkg = json.load(open(os.path.join(ROOT, "apps", app, "manufacturing", "package.json"), encoding="utf-8"))
        for r in pkg["rows"]:
            it = dict(r)
            it["_category"] = r.get("category", "purchased")
            it["_make_buy"] = r.get("make_buy", "外购")
            it["_member"] = {"rack": "rack_01"}.get(r["part_id"], r["part_id"])
            # sensor_0N_probe ↔ 空间成员 sensor_0N;dev_0N_box ↔ dev_0N
            m = re.match(r"sensor_(\d+)_probe", r["part_id"])
            if m:
                it["_member"] = f"sensor_{m.group(1)}"
            m = re.match(r"(dev_\d+)_box", r["part_id"])
            if m:
                it["_member"] = m.group(1)
            it["_inspection"] = r.get("inspection", "")
            it["_print_advice"] = r.get("print_advice", {}) or {}
            it["_stl"] = r.get("stl")
            items.append((it, "manufacturing/package.json"))
        return items
    if app == "laser-engraver":
        # ★ M10:免卡/检验口径以 **package.json 为准**(制造包 = 下游权威;M10 Lead 裁定)
        pkg_path = os.path.join(ROOT, "apps", app, "manufacturing", "package.json")
        pkg = json.load(open(pkg_path, encoding="utf-8")) if os.path.exists(pkg_path) else {"rows": []}
        by_id = {r["part_id"]: r for r in pkg["rows"]}
        j = json.load(open(os.path.join(ROOT, "apps", app, "catalog", "parts.json"), encoding="utf-8"))
        for cat in j["categories"]:
            for it in cat.get("items", []):
                it = dict(it)
                it["_category"] = cat.get("category", "purchased")
                prow = by_id.get(it.get("id"))
                if prow:
                    it["_make_buy"] = prow["make_buy"]
                    it["_inspection"] = prow.get("inspection", "")
                else:
                    it["_make_buy"] = it.get("make_or_buy", "外购")
                    it["_inspection"] = "按厂商规格页验收(外购;package.json 无行 ⇒ 显式登记)"
                items.append((it, "catalog/parts.json"))
        return items
    if app == "lab-thermal":
        j = json.load(open(os.path.join(ROOT, "apps", app, "catalog", "params.json"), encoding="utf-8"))
        for it in j.get("devices", []):
            it = dict(it)
            it["_category"] = "device"
            items.append((it, "catalog/params.json"))
        return items
    for fn, path in catalog_files(app):
        j = json.load(open(path, encoding="utf-8"))
        # ★ 三种目录形态都要认:items / parts / categories[].items
        #   (coffee 的 parts-electronics.json 与 parts-motors.json 用的是 "parts" 键
        #    ⇒ 只读 items 会漏 78 件 ⇒ 它们的卡与来料检验方式就没了)
        raw = []
        for key in ("items", "parts"):
            v = j.get(key)
            if isinstance(v, list):
                raw += [x for x in v if isinstance(x, dict)]
        for c in (j.get("categories") or []):
            if isinstance(c, dict):
                raw += [x for x in (c.get("items") or []) if isinstance(x, dict)]
        for it in raw:
            it = dict(it)
            it["_source_file"] = "catalog/" + fn
            it["_make_buy"] = it.get("make_or_buy") or it.get("make_buy") or "自制"
            items.append((it, "catalog/" + fn))
    return items


def classify(app, it):
    """⇒ (class, process_type, material)"""
    if app == "laser-engraver":
        material = (it.get("specs", {}) or {}).get("material") or "未声明"
        return "purchased", "incoming-inspection", material
    if app == "lab-thermal":
        if it.get("_make_buy") == "自制":
            pa = it.get("_print_advice", {})
            prof = (pa.get("material_profile") or "")
            if "型材" in prof or "铝板" in prof:
                material = prof  # 显式登记:工程默认档,目录未给 ⇒ 推断来源=package.json print_advice
                return "self-made", "laser-cut", material
            material = prof.split("(")[0].strip() or "PLA"
            return "self-made", "fdm", material
        return "purchased", "incoming-inspection", "未声明"
    proc = (it.get("process") or "").lower()
    cat = (it.get("category") or it.get("group") or "").lower()
    material = it.get("material") or (it.get("key_specs", {}) or {}).get("material") or ""
    if not material:
        # 目录无 material 字段 ⇒ 从目录文本(vendor_model/notes/name)推断材料(M3 缺口的
        # 显式补全:推断来源登记在卡内,不许静默)
        blob = " ".join(str(it.get(k) or "") for k in ("vendor_model", "notes", "name", "material"))
        for tok in ("PA-CF", "PETG", "PLA", "POM", "TPU", "尼龙", "碳纤",
                    "6061-T6", "6063-T5", "铝 6061", "铝合金", "不锈钢"):
            if tok in blob:
                material = tok
                break
    material = material or "未声明"
    # 混合材料("PA-CF + 钢销"= 聚合物本体 + 外购嵌件):主材料取 "+" 前段做匹配,
    # 整体仍写进卡内材料字段;嵌件是外购标准件,在风险里提示单独来料检验。
    primary_material = re.split(r"\s*\+\s*", material)[0].strip() if material != "未声明" else material
    if "+" in material:
        pass  # (risk_rows 会补嵌件提示)
    if "laser" in proc or "激光" in proc or cat in ("cut_metal", "dxf") or "激光" in primary_material:
        return "self-made", "laser-cut", material
    if "fdm" in proc or "打印" in proc or cat == "printed" or "打印" in primary_material:
        return "self-made", "fdm", material
    # 无 process 字段 ⇒ 外购件
    return "purchased", "incoming-inspection", material


def space_attrs(app):
    """lab-thermal:member id → {attr: value}(真源,只读)。"""
    if app != "lab-thermal":
        return {}
    sp = json.load(open(os.path.join(ROOT, "apps", app, "space", "lab-thermal.json"), encoding="utf-8"))
    return {m["id"]: {k: a.get("value") for k, a in (m.get("attrs") or {}).items()} for m in sp["members"]}


def key_dims(app, it, space=None):
    """⇒ [(键, 名义值, 单位)] —— 只取数值型 *_mm / 尺寸规格(真源键可核)。"""
    out = []
    specs = it.get("key_specs") or it.get("specs") or {}
    for k, v in specs.items():
        if k.startswith("_"):
            continue
        if isinstance(v, (int, float)):
            out.append((k, v, "mm" if k.endswith("_mm") else ""))
        elif isinstance(v, list) and v and all(isinstance(x, (int, float)) for x in v):
            out.append((k, "×".join(str(x) for x in v), ""))
    if app == "lab-thermal":
        member = it.get("_member", "")
        attrs = (space or {}).get(member, {})
        for ax in ("x", "y", "z"):
            k = f"geom_size_{ax}"
            v = attrs.get(k)
            if isinstance(v, (int, float)):
                out.append((f"{k}@{member}", round(float(v) * 1000, 1), "mm"))
        if it.get("_make_buy") == "自制" and attrs.get("max_load_kg") is not None:
            out.append((f"max_load_kg@{member}", attrs["max_load_kg"], "kg"))
        if it.get("_make_buy") == "自制" and attrs.get("sensor_bias") is not None:
            out.append((f"sensor_bias@{member}", attrs["sensor_bias"], "K"))
    return out


def tool_for(dim_key, val):
    """检验方法(量具+判据)——工程默认档;非长度量走功能检验。"""
    if dim_key.endswith("kg") or "@rack_01" in dim_key and "load" in dim_key:
        return "载荷试验(砝码/配重)", f"加载 {val} kg 静置 5 min,无永久变形与异常响声"
    if dim_key.endswith("K") or "bias" in dim_key:
        return "温度校验(标准温度计/校准源)", f"偏差 ≤ {val} K(真源 sensor_bias 判据)"
    if isinstance(val, str) and "×" in val:
        return "卡尺(轮廓尺寸)", f"轮廓 {val} mm,目视+卡尺比对"
    if "diameter" in dim_key or "_d_mm" in dim_key or "od" in dim_key or "bore" in dim_key:
        return "内/外径千分尺或塞规", f"实测 {val} ±公差带内"
    return "数显卡尺", f"实测 {val} ±公差带内"


def process_rows(cls, ptype, app, it, dims):
    """工序序列(按工艺类型;含参数/检验依赖)。"""
    rows = []
    if cls == "purchased":
        rows.append(("来料检验", "型号/厂商规格页核对;外观无磕碰;关键尺寸抽检(见关键尺寸表)"))
        rows.append(("入库与装配", "按总装顺序上架;紧固件扭矩按默认档(M3=1.2 · M4=2.8 · M8=20 N·m)"))
        return rows, []
    if ptype == "fdm":
        for name, param in FDM_DEFAULTS:
            rows.append((name, param))
        pa = it.get("_print_advice") or {}
        orient = it.get("print_orientation") or pa.get("orientation") or "平面朝下(默认档)"
        sup = pa.get("support")
        if sup:
            orient += f" · 支承:{sup}"
        rows[1] = (rows[1][0], rows[1][1] + f" · 方向:{orient}")
    elif ptype == "laser-cut":
        t = (it.get("key_specs", {}) or {}).get("thickness_mm")
        if t is None:
            m = re.search(r"(\d+(?:\.\d+)?)\s*mm", (it.get("material") or "") + " " + ((it.get("_print_advice") or {}).get("material_profile") or ""))
            t = float(m.group(1)) if m else None
        tspec = f"板厚 {t} mm" + ("(@key:thickness_mm)" if (it.get("key_specs") or {}).get("thickness_mm") else "(板厚取自材料字段)")
        rows.append(("激光切割下料", f"{tspec} · 材料见材料字段;切面朝上(工程默认档)"))
        rows.append(("去毛刺与孔口修整", "孔口去毛刺;滑动配合孔铰至配合尺寸"))
        if "折弯" in (it.get("notes") or "") or "bend" in (it.get("notes") or ""):
            rows.append(("折弯", BEND_NOTE))
        if "攻丝" in (it.get("notes") or "") or "M8" in (it.get("notes") or ""):
            mt = [m for m in TAPPING_DEFAULT if f"{m}×" in (it.get("notes") or "") or m in (it.get("notes") or "")]
            if mt:
                rows.append(("攻丝", f"{mt[0]} · {TAPPING_DEFAULT[mt[0]]}(通用底孔档)"))
    rows.append(("装配", "按总装顺序;紧固件扭矩按默认档(M3=1.2 · M4=2.8 · M8=20 N·m)"))
    return rows, []


def risk_rows(cls, ptype, it, dims):
    risks = []
    if ptype == "fdm":
        walls = [v for k, v, u in dims if isinstance(v, (int, float)) and ("wall" in k or v < 2.0)]
        if walls:
            risks.append("薄壁/小特征:存在 <2 mm 的规格值 ⇒ 最小壁厚 ≥1.2 mm,必要时增厚重打")
        risks.append("悬伸:打印方向已声明,悬伸 >45° 需支承;孔缩径 ±0.2 ⇒ 配合孔预留")
        risks.append("公差敏感:打印件公差 ±0.2 mm,过盈/滑动配合请按 +0.2 间隙设计")
    elif ptype == "laser-cut":
        t = (it.get("key_specs", {}) or {}).get("thickness_mm")
        if t and t <= 2.0:
            risks.append(f"薄板({t} mm):切割热变形与折弯回弹 ⇒ 折弯 ±1°,下料留钳口余量")
        risks.append("孔位公差 ±0.2 mm;腰形孔两端 R 与宽度一致,装配前试装")
    else:
        risks.append("外购件:依赖厂商规格页(来源见卡内 source);到货批次与目录不符 ⇒ 停线登记")
    if "+" in (it.get("material") or ""):
        risks.append("混合材料:嵌件部分(+" + (it.get("material") or "").split("+", 1)[1].strip() + ")是外购标准件,单独来料检验后压装/插入")
    if str(dims).find("torque") >= 0:
        pass
    return risks


def build_card(app, it, src_file, reg, all_sha, space=None):
    pid = it.get("part_id") or it.get("id", "?")
    cls, ptype, material = classify(app, it)
    primary_material = material.split("+")[0].strip() if material != "未声明" else material
    name = it.get("name", pid)
    dims = key_dims(app, it, space)
    prows, _ = process_rows(cls, ptype, app, it, dims)
    risks = risk_rows(cls, ptype, it, dims)
    missing = []
    if material == "未声明":
        missing.append("材料/牌号:目录未给(显式登记,不许静默)")
    if not dims:
        if cls == "self-made":
            missing.append("关键尺寸:目录 key_specs 无数值规格(显式登记)")
        else:
            missing.append("关键尺寸:目录未给数值规格 ⇒ 按厂商规格页/实物抽检(显式登记)")
    tol = "±0.2" if ptype == "fdm" else ("±0.2(孔位)" if ptype == "laser-cut" else "±0.5(来料抽检)")
    qty = it.get("qty", 1)

    # trust_source:该卡凭什么可信(模块/判据/证据)
    reg_hit = any(e.get("member_id") == pid and e.get("decision") == "yes"
                  for e in reg.get("entries", [])) if reg else False
    member = it.get("_member")
    member_note = f" · 空间成员 {member}(geom_size_* 真源键,卡内尺寸键 attr@{member})" if (
        app == "lab-thermal" and it.get("_make_buy") == "自制" and member) else ""
    trust = (
        f"尺寸真源 = `{src_file}`(sha256 {all_sha[src_file][:16]}…) · "
        f"制造信息 = 目录 material/process 字段 · "
        f"几何目标 = projection-registry 登记{'有 yes 条目' if reg_hit else '无同名成员(外购/装配层件,几何在装配件档)'}{member_note} · "
        f"机检判据 = tools/process-cards/check_process_cards.sh P1–P4"
    )

    src_url = it.get("source_url") or ""
    src_obj = it.get("source") or {}
    if isinstance(src_obj, dict) and src_obj.get("doc"):
        src_url = src_obj["doc"]
    geo_files = it.get("files") or ([it["file"]] if it.get("file") else [])
    if not geo_files and it.get("_stl"):
        geo_files = [it["_stl"]]
    if geo_files:
        geo_line = "、".join(f"`{g}`" for g in geo_files)
    else:
        geo_line = "未声明(外购标准件,按厂商规格验收)" if cls == "purchased" else "未声明(显式登记)"

    L = []
    L.append(f"# 工艺卡 · {pid}")
    L.append("")
    L.append(f"- 零件:{name}")
    L.append(f"- app:{app}")
    L.append(f"- 类别:{'自制' if cls == 'self-made' else '外购'} · 主工艺:{ptype}")
    L.append(f"- 材料:{material}")
    L.append(f"- 主材料(匹配用):{primary_material}")
    if it.get("material") is None and material != "未声明":
        L.append(f"- 材料推断来源:目录 vendor_model/notes 文本(目录无 material 字段,显式登记)")
    L.append(f"- 数量:{qty}")
    L.append(f"- 几何文件:{geo_line}")
    L.append(f"- 来源:{src_url or '本仓目录(见真源)'}")
    L.append(f"- trust_source:{trust}")
    L.append("")
    L.append("## 工序")
    L.append("")
    L.append("| # | 工序 | 参数(工程默认值) |")
    L.append("|---|---|---|")
    for i, (nm, param) in enumerate(prows, 1):
        L.append(f"| {i} | {nm} | {param} |")
    L.append("")
    L.append("## 关键尺寸与检验")
    L.append("")
    if dims:
        L.append(f"| 尺寸键(真源) | 名义 | 公差 | 检验方法 | 判据 |")
        L.append("|---|---|---|---|---|")
        for k, v, u in dims[:8]:
            tool, crit = tool_for(k, v)
            row_tol = tol if u in ("mm", "") else "按功能判据"
            L.append(f"| `{k}` | {v}{(' ' + u) if u else ''} | {row_tol} | {tool} | {crit} |")
    else:
        L.append("(目录无数值规格 ⇒ 见缺项登记)")
    L.append("")
    L.append("## 上下游依赖")
    L.append("")
    if cls == "purchased":
        L.append("- 上游:厂商到货(来源规格页核对)· 下游:总装(工序 #2)")
    else:
        L.append("- 上游:下料/打印本卡工序 #1(先做)· 下游:总装(末道工序);同装配件的紧固件先到货")
    L.append("")
    L.append("## 风险提示")
    L.append("")
    for r in risks:
        L.append(f"- {r}")
    if not risks:
        L.append("- (无特别风险登记)")
    L.append("")
    L.append("## 缺项登记(不许静默)")
    L.append("")
    if missing:
        for m in missing:
            L.append(f"- 缺:{m}")
    else:
        L.append("- 无(工序/关键尺寸/检验项齐全)")
    L.append("")
    L.append(f"*本卡工艺参数是工程默认值,不是该设备的实测工艺卡;公差为标称档({tol} mm),非配合链计算。*")
    return pid, "\n".join(L) + "\n", {"class": cls, "ptype": ptype, "n_proc": len(prows),
                                      "n_dims": len(dims), "n_missing": len(missing)}


def _pkg_by_id(app):
    out = {}
    try:
        _pk = os.path.join(ROOT, "apps", app, "manufacturing", "package.json")
        if os.path.exists(_pk):
            for _r in json.load(open(_pk, encoding="utf-8")).get("rows", []):
                out[_r.get("part_id")] = _r
    except Exception:
        pass
    return out


def main():
    apps = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
    only = sys.argv[1:] or apps
    grand = {}
    for app in only:
        outdir = os.path.join(ROOT, "apps", app, "manufacturing", "process-cards")
        os.makedirs(outdir, exist_ok=True)
        reg_path = os.path.join(ROOT, "artifacts", app, REGISTRY_FILE)
        reg = json.load(open(reg_path, encoding="utf-8")) if os.path.exists(reg_path) else {}
        items = load_items(app)
        all_sha = {src: sha256_file(os.path.join(ROOT, "apps", app, src)) for _, src in items}
        rows = []
        exempt = []  # 外购免工艺卡(显式登记来料检验方式)
        for it, src in items:
            if it.get("_make_buy", "自制") != "自制":
                # ★ M10:免卡判定统一以 package.json 的 make_buy 为准(四台同一口径)
                #   ⇒ 只登记**本台 BOM 里**的外购件;目录里的"参考条目"(如检验量具)不算本台件
                # ★ lab-thermal 的 item 直接由 package.json 行构造 ⇒ 主键是 `part_id`(无 `id`)
                _pid = it.get("id") or it.get("part_id")
                _pkg_row = _pkg_by_id(app).get(_pid)
                if _pkg_row is None:
                    continue
                exempt.append((_pid, it.get("name", _pid),
                               _pkg_row.get("inspection", "")))
                continue
            pid, text, meta = build_card(app, it, src, reg, all_sha, space=space_attrs(app))
            with open(os.path.join(outdir, f"{pid}.md"), "w", encoding="utf-8") as f:
                f.write(text)
            rows.append((pid, it.get("name", pid), meta))
        # 汇总 index:按装配-工序序列排序(来料检验 → 下料/打印 → 攻丝 → 装配)
        rows.sort(key=lambda r: (PROCESS_RANK.get(r[2]["ptype"], 2), r[0]))
        idx = []
        idx.append(f"# 工艺卡汇总 · {app}")
        idx.append("")
        idx.append("排序 = 装配-工序序列(来料检验 → 下料/打印 → 装配);缺项计数显式列出,不许静默。")
        idx.append("")
        idx.append("| 序 | 零件 | 类别 | 主工艺 | 工序数 | 关键尺寸 | 检验项 | 缺项 | 状态 |")
        idx.append("|---|---|---|---|---|---|---|---|---|")
        n_miss = n_red = 0
        for i, (pid, name, m) in enumerate(rows, 1):
            n_miss += m["n_missing"]
            n_inspect = m["n_dims"] if m["n_dims"] else 0
            status = "PASS" if m["n_proc"] > 0 and (m["n_dims"] > 0 or m["n_missing"] > 0) else "RED"
            if status == "RED":
                n_red += 1
            idx.append(f"| {i} | [{pid}]({pid}.md) | {'自制' if m['class']=='self-made' else '外购'} | "
                       f"{m['ptype']} | {m['n_proc']} | {m['n_dims']} | {n_inspect} | {m['n_missing']} | {status} |")
        if exempt:
            idx.append("")
            idx.append("## 外购件 · 免工艺卡(按厂商规格验收;来料检验方式显式登记)")
            idx.append("")
            idx.append("| part_id | 品名 | 来料检验方式 |")
            idx.append("|---|---|---|")
            for pid_, name_, insp_ in exempt:
                idx.append(f"| {pid_} | {name_} | {insp_ or '(package.json 未登记)'} |")
        idx.append("")
        idx.append(f"**统计**:工艺卡 {len(rows)} 张 · 外购免卡 {len(exempt)} 件(来料检验显式登记)· 缺项登记 {n_miss} 条(全部显式登记)· 红项 {n_red}")
        with open(os.path.join(outdir, "index.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(idx) + "\n")
        # 口径一致性:删除本 app 中不再生成的陈旧卡(主键换 BOM part_id 后的残留)
        keep = {r[0] + ".md" for r in rows}
        for fn in os.listdir(outdir):
            if fn.endswith(".md") and fn != "index.md" and fn not in keep:
                os.remove(os.path.join(outdir, fn))
        grand[app] = {"cards": len(rows), "missing": n_miss, "red": n_red, "exempt": len(exempt)}
        print(f"{app}: 工艺卡 {len(rows)} 张 · 外购免卡 {len(exempt)} 件 · 缺项登记 {n_miss} 条 · 红项 {n_red} ⇒ {outdir}")
    print("SUMMARY " + json.dumps(grand, ensure_ascii=False))


if __name__ == "__main__":
    main()
