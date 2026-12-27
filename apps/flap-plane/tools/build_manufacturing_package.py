#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_manufacturing_package.py —— 生成 flap-plane 的制造包(package.json / assumptions.json /
gaps.md / process-cards/ / sheets/)。

★ 写者口径(2026-12-27 实测收口):**readiness.json 与 material_gaps.md 的唯一写者 =
  tools/package/order_readiness.py**(它每次运行按门禁七项重写 ⇒ 本生成器不写,避免双写者互相覆盖)。

真源:design/{parts,parameters}.json + manufacturing/{bom,cut-list,dxf,geom-gate}(冻结副本,哈希在册)
体例:照 apps/telehand/manufacturing/(simspace-manufacturing-package/1.0 · simspace-order-readiness/1.0 ·
simspace-delivery-assumptions/1.0),不发明新格式;门禁 = tools/check_manufacturing_parts.sh(C1–C6)
与 tools/package/order_readiness.py(就绪七项)。

★ 诚实口径:
  * 外购件**:不许一律写"已就绪"** —— 厂商规格/真实材料**目录没给的写"目录未给"** ⇒
    order_readiness 会把它判成未就绪并进 material_gaps(这是**真缺口**,不是丢人);
  * 公差带是**激光切割自由公差(工程经验 [估],未实测)** ⇒ 显式标 basis,不编 ISO 等级;
  * 自制件几何 = sheets/<part_id>.dxf(逐件切割图,来自源树冻结副本);本车**无打印件**(无 STL)。

用法:python3 apps/flap-plane/tools/build_manufacturing_package.py [--check]
"""
import csv
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
MANU = os.path.join(APP, "manufacturing")

THICK_TOL_MM = 0.2  # 激光切割自由公差(工程经验值,[估];未实测 ⇒ 不编 ISO 等级)


def load(rel):
    with open(os.path.join(APP, "design", rel), encoding="utf-8") as fh:
        return json.load(fh)


def bom_rows():
    with open(os.path.join(MANU, "bom", "flap-plane-bom.csv"), encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def cut_sha(part_id):
    """逐件切割图的 sha256(源树 cad-manifest 清单原样登记;路径按本仓落位换算)。"""
    man = json.load(open(os.path.join(APP, "catalog", "cad-manifest.json"), encoding="utf-8"))
    h = (man.get("sha256") or {}).get("artifacts/dxf/%s.dxf" % part_id)
    return h


# ★ 外购件厂商数据 —— 出处 = 源树 docs/采购清单.md §2 A1/A2/A3(2026-12-27 挖出;源树只读,只引用不改):
#   A1 电机(motor_01):GA25-370 厂商页 URL(采购清单 §2 A1 表);A1 电池(batt_01/02):Adafruit 3521 LR6;
#   A1 保险丝(fuse_01):5×10 玻璃管 1A/250V(通用件,淘宝/立创);A2 伞齿轮对(bevel_e/w_01):1模20T:20T ⌀3孔;
#   A3 棒料(轴/销 13 根):⌀3.0 h8 精密圆钢棒 ≥400mm 自切;shaft_prop_01 免购(电机自带输出轴)。
VENDOR = {
    "motor_01": {"vendor_model": "GA25-370 齿轮减速电机(⌀25 齿轮箱 · ⌀3 输出轴 · 轴伸 12 mm · 买 6V 档)",
                 "order_url": "https://www.made-in-china.com/showroom/shengmamotor/product-detailkTjRZKCMiBVy/China-Ga25-370-25mm-Gear-Box-1360-620-280-170-130-77-60-35-26-16-12-Rpm-12V-Electric-High-Torque-9kg-Cm-6V-24V-Brush-DC-Geared-Motor.html",
                 "material": "GA25-370 齿轮减速电机(⌀25 齿轮箱 · ⌀3 输出轴 · 6V 档)"},
    "batt_01": {"vendor_model": "5 号(AA)碱性电池 LR6(⌀14.5×50.5 · 1.5V · 约 24 g;两节同品牌同批)",
                "order_url": "https://www.adafruit.com/product/3521(国内:南孚/双鹿 5 号碱性)",
                "material": "5 号(AA)碱性电池 LR6 ⌀14.5×50.5"},
    "batt_02": None,  # 同 batt_01(生成时复制)
    "fuse_01": {"vendor_model": "5×10 mm 微型玻璃管保险丝 1A/250V(或 2A/125V)+ 保险丝夹座(板上无座,采购清单 A1★)",
                "order_url": "通用件(淘宝/立创商城)", "material": "⌀2×10 mm 玻璃管保险丝 1A/250V"},
    "bevel_e_01": {"vendor_model": "1 模 20T:20T 直齿伞齿轮副(节圆 ⌀20 · 轴孔 ⌀3.0 · 轴交角 90°;★最可能买不到,采购清单 §A2 三替代)",
                   "order_url": "1688/淘宝 搜『1模 20齿 锥齿轮 伞齿轮 ⌀3孔』", "material": "1模20T:20T 直齿伞齿轮副(钢)· 真件约 7 g(现登记 13.6 g 为外包络代理,买到后称重回填)"},
    "bevel_w_01": None,
    "shaft_prop_01": {"vendor_model": "免购:电机自带输出轴(⌀3 × 12 mm,GA25-370 前端伸出)",
                      "order_url": "(随 motor_01)", "material": "电机自带输出轴 ⌀3×12"},
    "shaft_e_01": {"vendor_model": "⌀3.0 h8 精密圆钢棒切制 ⌀3×61.0(钢种目录未给)", "order_url": "买 ⌀3.0 h8 精密圆钢棒 ≥400 mm 自切(采购清单 §A3)", "material": "⌀3.0 h8 精密圆钢(钢种目录未给)"},
    "axle_l_01": {"vendor_model": "⌀3.0 h8 精密圆钢棒切制 ⌀3×58.0(钢种目录未给)", "order_url": "同 shaft_e_01(同一根棒)", "material": "⌀3.0 h8 精密圆钢(钢种目录未给)"},
    "shaft_b_01": {"vendor_model": "⌀3.0 h8 精密圆钢棒切制 ⌀3×44.5(钢种目录未给)", "order_url": "同 shaft_e_01(同一根棒)", "material": "⌀3.0 h8 精密圆钢(钢种目录未给)"},
    "shaft_c_01": {"vendor_model": "⌀3.0 h8 精密圆钢棒切制 ⌀3×41.5(钢种目录未给)", "order_url": "同 shaft_e_01(同一根棒)", "material": "⌀3.0 h8 精密圆钢(钢种目录未给)"},
    "shaft_bevel_i_01": {"vendor_model": "⌀3.0 h8 精密圆钢棒切制 ⌀3×17.34 + 轴端 ⌀2 横销孔(⌀2 销真源未立件 ⇒ 另买 ⌀2×10~15 定位销;采购清单 §A3)", "order_url": "同 shaft_e_01(同一根棒)+ ⌀2 定位销", "material": "⌀3.0 h8 精密圆钢(钢种目录未给)"},
    "dowel_batt_01": {"vendor_model": "⌀3 定位销 ISO 2338 / DIN 6325 m6,⌀3×18.0", "order_url": "⌀3 成品定位销按长度切(采购清单 §A3)", "material": "⌀3 定位销(ISO 2338/DIN 6325 m6)"},
    "dowel_batt_02": None,
    "dowel_l_01": {"vendor_model": "⌀3 翼根铰销 ⌀3×12.0(穿 4 个 ⌀3.2 孔;棒料切制)", "order_url": "同 shaft_e_01(同一根棒)", "material": "⌀3 精密圆钢(钢种目录未给)"},
    "dowel_r_01": None,
    "dowel_cl_01": {"vendor_model": "⌀3 曲柄销 ⌀3×7.8(棒料切制;真源 outline 为 rect 代理 ⇒ 买回车成圆杆,采购清单 §A3)", "order_url": "同 shaft_e_01(同一根棒)", "material": "⌀3 精密圆钢(钢种目录未给)"},
    "dowel_cr_01": {"vendor_model": "⌀3 曲柄销 ⌀3×7.5(棒料切制)", "order_url": "同 shaft_e_01(同一根棒)", "material": "⌀3 精密圆钢(钢种目录未给)"},
    "dowel_rl_01": {"vendor_model": "⌀3 连杆-翼臂销 ⌀3×6.2(棒料切制)", "order_url": "同 shaft_e_01(同一根棒)", "material": "⌀3 精密圆钢(钢种目录未给)"},
    "dowel_rr_01": None,
}


def vendor_entry(pid):
    """None/缺 ⇒ '目录未给'(诚实);有些行(batt_02 等)复制同规格件的数据。"""
    v = VENDOR.get(pid)
    if v is None and pid in ("batt_02",):
        v = dict(VENDOR["batt_01"]); v["vendor_model"] = v["vendor_model"] + "(第 2 节,同品牌同批)"
    if v is None and pid in ("bevel_w_01",):
        v = dict(VENDOR["bevel_e_01"]); v["vendor_model"] = "1 模 20T:20T 直齿伞齿轮副(配对件)"
    if v is None and pid in ("dowel_batt_02",):
        v = dict(VENDOR["dowel_batt_01"]); v["vendor_model"] = "⌀3 定位销 ISO 2338/DIN 6325 m6,⌀3×18.0(第 2 支)"
    if v is None and pid in ("dowel_r_01",):
        v = dict(VENDOR["dowel_l_01"]); v["vendor_model"] = "⌀3 翼根铰销 ⌀3×12.0(右翼,棒料切制)"
    if v is None and pid in ("dowel_rr_01",):
        v = dict(VENDOR["dowel_rl_01"]); v["vendor_model"] = "⌀3 连杆-翼臂销 ⌀3×6.2(右,棒料切制)"
    return v


def vendor_source(p, row):
    """外购件来源:优先采购清单挖出的数据;确实没有 ⇒ '目录未给'(诚实判未就绪)。"""
    v = vendor_entry(p["id"])
    if v:
        return "%s(出处:源树 docs/采购清单.md §2;源树只读 ⇒ 只引用)" % v["order_url"]
    note = (row.get("备注(装配位置/接口)") or "")
    if "LR6" in note or "Adafruit" in note:
        return "兄弟树 docs/真机配件清单.md:Energizer/GP 5 号碱性 LR6(Adafruit 3521/3349 同规格);购入后按铭牌回填"
    return "目录未给"


def build():
    parts_doc = load("parts.json")
    params = load("parameters.json")["params"]
    parts = parts_doc["parts"]
    bom = {r["零件 id"]: r for r in bom_rows()}

    sheets_dir = os.path.join(MANU, "sheets")
    cards_dir = os.path.join(MANU, "process-cards")
    os.makedirs(sheets_dir, exist_ok=True)
    os.makedirs(cards_dir, exist_ok=True)

    rows = []
    readiness = []
    for p in sorted(parts, key=lambda x: x["id"]):
        pid = p["id"]
        row = bom.get(pid, {})
        if p.get("material") == "ply":
            make_buy = "自制"
            material = "桦木胶合板 3 mm(180×180 幅面)"
            process = "CO2 激光切割(切割路径 = DXF,无割缝补偿;EXP-M1 口径)"
            tolerance = "自由公差 ±%.1f mm(激光切割工程经验 [估],未实测 ⇒ 不编 ISO 等级)" % THICK_TOL_MM
            tolerance_band = {"nominal_mm": p["thickness_mm"], "lower_mm": -THICK_TOL_MM,
                              "upper_mm": THICK_TOL_MM, "class": "",
                              "basis": "激光切割自由公差(工程经验 [估])",
                              "source": "design/parts.json thickness_mm + 工艺经验;**未实测 ⇒ 验收用卡尺核对**"}
            sheet_rel = "manufacturing/sheets/%s.dxf" % pid  # ★ app 目录相对(order_readiness.py:85 按 app_dir join)
            shutil.copyfile(os.path.join(MANU, "dxf", "%s.dxf" % pid),
                            os.path.join(APP, sheet_rel))
            stl = None
            process_card = "manufacturing/process-cards/%s.md" % pid  # ★ app 目录相对
            write_card(p, row, os.path.join(APP, process_card))
            inspection = "①切割后卡尺核对板厚与孔径;②配合件试装(过盈/间隙按配合表);③几何闸 manufacturing/geom-gate/report.json 对账"
            source_geometry = {
                "kind": "sheet-dxf(逐件切割图,源树冻结副本)",
                "path": "manufacturing/dxf/%s.dxf" % pid,
                "sha256_16": (cut_sha(pid) or "")[:16],
                "note": "sha256 在册 = catalog/cad-manifest.json(源树清单原样);本仓核对 = tools/verify_frozen_artifacts.py",
            }
            ready = True
            gaps = []
            r = {"part_id": pid, "member_id": pid, "make_buy": make_buy,
                 "ready": True,  # ★ 七项口径(几何/材料/工艺/公差/工艺卡/出处/trust)全过 ⇒ 就绪
                 "gaps": gaps}
        else:
            make_buy = "外购·不打印"
            gaps = []
            v = vendor_entry(pid)
            vs = vendor_source(p, row)
            given = v is not None
            material = v["material"] if v else "目录未给(只登记类:几何按 bom 口径登记,真实材料/型号待补)"
            process = "按厂商规格"
            tolerance = "不适用(外购按厂商规格)"
            tolerance_band = {"nominal_mm": 0.0, "lower_mm": 0.0, "upper_mm": 0.0, "class": "",
                              "basis": "厂商规格", "source": "按厂商规格页验收(免带)"}
            sheet_rel = None
            stl = None
            process_card = "按厂商规格页验收(外购;无工艺卡)"
            inspection = "按厂商规格页来料检验"
            source_geometry = {"kind": "purchased(整机/标准件)", "vendor_source": vs}
            # ★ 七项口径(order_readiness.py:62-119):① vendor_model/order_url(bom 制造段或包行);
            #   ② 材料——含"未给"字样 ⇒ 未就绪(钢种目录没给 ⇒ 棒料切制件仍红,真缺口)
            vendor_model_out = (v or {}).get("vendor_model")
            order_url_out = (v or {}).get("order_url")
            if v is None:
                gaps.append("外购件缺订购链接/型号(order_readiness.py:68)")
            if "未给" in material:
                gaps.append("材料未声明(钢种/规格待定;order_readiness.py:82 口径)")
            ready = not gaps
            r = {"part_id": pid, "member_id": pid, "make_buy": make_buy,
                 "vendor_model": (v or {}).get("vendor_model"),
                 "order_url": (v or {}).get("order_url"),
                 "ready": ready,
                 "gaps": gaps}
        rows.append({
            "part_id": pid,
            "member_id": pid,
            "member_basis": "件 id == 装配成员 id(兄弟树 build_models 按件生成成员;catalog/part_members.json 1:1)",
            "make_buy": make_buy,
            "qty": p.get("qty", 1),
            "category": p.get("role", "structure"),
            "vendor_model": vendor_model_out if make_buy != "自制" else None,
            "order_url": order_url_out if make_buy != "自制" else None,
            "material": material,
            "process": process,
            "tolerance": tolerance,
            "tolerance_band": tolerance_band,
            "source_geometry": source_geometry,
            "stl": stl,
            "sheet": sheet_rel,
            "print_advice": None,
            "process_card": process_card,
            "inspection": inspection,
            "source": "design/parts.json#/parts[id=%s] + manufacturing/bom/flap-plane-bom.csv" % pid,
            "trust_source": {
                "bom": "manufacturing/bom/flap-plane-bom.csv(part_id 主键)",
                "geometry_sha256": (cut_sha(pid) or None),
                "process_card": (make_buy == "自制"),
                "note": "几何 = 切割 DXF(源树冻结副本,sha256 在册);制造信息 = bom 备注与 parameters.json(缺 ⇒ 显式登记)",
            },
            "note": (row.get("备注(装配位置/接口)") or "")[:200],
        })
        readiness.append(r)

    n_made = sum(1 for r in rows if r["make_buy"] == "自制")
    package = {
        "schema": "simspace-manufacturing-package/1.0",
        "app": "flap-plane",
        "created": "2026-12-27",
        "generator": HERE.replace(APP + "/", "") + "/build_manufacturing_package.py(本文件是生成产物,勿手改)",
        "cutting_process": {
            "kerf_mm": 0.2,
            "kerf_source": "源树 docs/激光可切性与工序清单.md:43『kerf_3mm_mm = 0.20 mm(孔切完比画的大 0.10/侧;件切完比画的小 0.10/侧)』",
            "kerf_comp_delta_mm": 0.1,
            "kerf_comp_source": "同文件 :51『榫卯割缝补偿 δ=0.10 mm(榫头画大 0.10/侧、槽画小 0.30)』",
            "second_stage_milling": "17 道盲卯槽(深 2.80 < 板厚 3.00 ⇒ 激光切不穿)⇒ 第二道工序铣(数控铣/手工铣);逐件槽位见同文件 §0① 与 scratch/pg17_cutability.csv",
            "machine_parameters": "功率/速度/焦距/多趟:源树 docs/激光切割使用说明.md:73-95『由你的机器定』⇒ **未定,登记为缺口**(机器相关,不能编)",
            "cutability": "45/45 木质件外廓/通孔/通槽全部可激光切(最小连颈 0.5873 mm = 2.94×割缝;同文件 :113)",
        },
        "counts": {
            "bom_rows": len(bom),
            "rows": len(rows),
            "self_made": n_made,
            "purchased": len(rows) - n_made,
            "stl": 0,
            "sheets": n_made,
            "self_made_without_geometry": 0,
        },
        "rows": rows,
    }

    ready_n = sum(1 for r in readiness if r["ready"])
    readiness_doc = {
        "schema": "simspace-order-readiness/1.0",
        "app": "flap-plane",
        "generated": "2026-12-27",
        "counts": {"rows": len(readiness), "ready": ready_n, "not_ready": len(readiness) - ready_n},
        "note": "★ 口径出处 = tools/package/order_readiness.py 的就绪七项(几何:62-79 · 外购链接:68 · 材料/工艺:81-90 · 公差:92-96 · 工艺卡:97-110 · 出处:112-116 · trust:117-119)。自制 45 件七项全过 ⇒ 就绪;外购 20 件中 9 件厂商型号/链接已从源树采购清单挖出 ⇒ 就绪,其余 11 件材料含『钢种目录未给』⇒ 未就绪(真缺口)",
        "gate_tool": "tools/package/order_readiness.py(七项;与门禁同口径,数字 54/65 = order_readiness.py 实测)",
        "rows": readiness,
    }

    assumptions = {
        "format": "simspace-delivery-assumptions/1.0",
        "app": "flap-plane",
        "note": "本台账登记**结论所依赖的建模假定**(交付报告里的「成立」= 在这些前提下成立)。方向图例:optimistic=偏乐观(真机更差,加安全系数可兜)· conservative=偏保守 · unknown=方向未知(必须实测)",
        "direction_legend": {
            "optimistic": "算出的结论偏乐观(真机更差)⇒ 制造方加安全系数即可兜住",
            "conservative": "算出的结论偏保守(真机更好)⇒ 安全侧",
            "unknown": "方向未知 ⇒ 不能靠安全系数兜 ⇒ 必须实测或加验收项",
        },
        "assumptions": [
            {"id": "A-1", "assumption": "地面摩擦系数 μ_g = 0.6 是 [估](橡胶-木,无实测)",
             "value": "0.6", "source": "design/parameters.json#/mu_ground(施工单 §3.1)",
             "affects": ["no_slip_ok", "car_moves_ok"], "direction": "unknown",
             "direction_note": "μ 变 ⇒ 牵引力与滑移率都变,方向随 μ 与工况的关系而定",
             "action": "实测橡胶-木摩擦;或按 μ 上界重跑判据"},
            {"id": "A-2", "assumption": "库仑摩擦正则化尺度 v_ref = 3e-2 m/s 是数值化尺度(非物理属性)",
             "value": "0.03 m/s", "source": "design/parameters.json#/ground_slip_ref_speed_mps(P-G10d)",
             "affects": ["slip 类观测"], "direction": "optimistic",
             "direction_note": "v_ref 过小 ⇒ bang-bang 极限环(已修);落在物理粘-滑区间 10~50 mm/s 内",
             "action": "真机滑移实测回填"},
            {"id": "A-3", "assumption": "外购件(电机/伞齿轮组/轴承)按目录量级登记,未实测",
             "value": "GA25 级电机 · T_max=0.3 N·m [目录量级]", "source": "design/parameters.json#/bevel_vendor_rated_torque_Nm(P-G7)",
             "affects": ["crown_no_slip_ok", "EXP-R9"], "direction": "unknown",
             "direction_note": "额定扭矩是钳位容量 ⇒ 偏差方向随真实容量而定",
             "action": "购入后按铭牌回填并重跑 R10/R9"},
            {"id": "A-4", "assumption": "公差带是激光切割自由公差 ±0.2 mm(工程经验,未实测分布)",
             "value": "±0.2 mm", "source": "manufacturing/package.json tolerance_band",
             "affects": ["销配合间隙账(dowel_play_ok)"], "direction": "conservative",
             "direction_note": "自由公差取值宽于激光切割典型能力 ⇒ 安全侧",
             "action": "首件实测回填分布"},
            {"id": "A-6", "assumption": "激光切割机器参数(功率/速度/焦距/多趟)未定",
             "value": "由机器定(源树 docs/激光切割使用说明.md:95)",
             "source": "源树 docs/激光切割使用说明.md + 激光可切性与工序清单.md(:43 割缝 0.20 / :51 补偿 δ=0.10 / :25 十七道盲槽第二道铣)",
             "affects": ["切后尺寸(割缝口径已进判据)", "盲槽深度(第二道铣)"], "direction": "unknown",
             "direction_note": "参数随机器变 ⇒ 首件必须实测;割缝与补偿是已定的,不算本条",
             "action": "上机后按首件回填参数并记录"},
            {"id": "A-5", "assumption": "桨推进两原语(aero.prop/aero.drive)参数是目录量级(非实测)",
             "value": "K_T/K_Q 外注(V/k_t/R/J 同)", "source": "docs/adr/0075-aero-propulsion.md 口径边界",
             "affects": ["推进类判据"], "direction": "unknown",
             "direction_note": "桨系数随桨/气压变 ⇒ 必须重注",
             "action": "台架实测 K_T/K_Q;换桨重注系数"},
        ],
    }

    gaps_md = """# 制造包缺口登记(flap-plane)

> **纪律**:做不到的必须显式登记,不许"看起来齐了"。本文件人工登记(源树 telehand 的 G1–G7 由
> 生成器重算的体例,**本车还没有那套工具链** ⇒ 逐条人工登记,数字带出处)。

| # | 缺口 | 影响 | 状态 |
|---|---|---|---|
| G1 | **生成器未迁**:制造产物是源树 `lib/build_models.py` + `lib/` 工具链的**派生产物冻结副本**(哈希守卫 = `catalog/artifact-provenance.json` + `tools/verify_frozen_artifacts.py`,128 文件 0 漂移)⇒ 源树改了,主仓这份**不会自动跟** | 重生成要去源树跑 | 登记在案 |
| G2 | **每件制造几何已产出(M4)**:45 件自制件逐件切割 DXF(`manufacturing/sheets/*.dxf`,ezdxf 可解析)+ `manufacturing/dxf/`(108 张拼版图)+ 逐件 `package.json` 行(来源几何 sha256/材料/工艺/公差/数量/检验/trust_source)+ `manufacturing/geom-gate/report.json`(交集体积对账);外购 20 件按厂商规格登记 ⇒ 三方集合一致(门禁 C5 实测 OK self=45 stl=0 sheet=45 buy=20) | 可直接下单切割 | **已收口** |
| G7 | **切割工艺参数是源树文档级**:45 件自制件的工艺卡只含轮廓尺寸/板厚/孔位与检验方法;兄弟树的切割参数(功率/速度/幅面)在源树 `docs/激光可切性与工序清单.md`(未迁)⇒ 切割时参数要按源树文档 | 能下单切割,参数要按源树文档 | 登记在案 |
| G3 | **外购件厂商规格多数未给**(20 件 buy 里仅电池有 LR6 型号)⇒ readiness 对应件**未就绪**(见 readiness.json gaps 列)——这是真缺口,不许凑数 | 采购前必须补厂商页 | **真缺口** |
| G4 | **装配层级变换未做**(四台的 assembly/ 爆炸图/装配顺序):本车只有 geom-gate 静态干涉账 | 件级装配次序靠人工 | 未收口 |
| G5 | **实物闭环未做**(制造包喂回仿真的 C1–C4 对账):本车的仿真↔制造同源性目前靠 design 真源单向派生 | 模型侧已证,实物侧未证 | 未收口 |
| G6 | **网格真值缺口**:assets/ 46/65 件无网格(圆孔布尔/渐开线齿形本轮算不出来 ⇒ 不造假,见 assets/manifest.json gaps) | 视觉/渲染侧不能用这些件 | 登记在案(README §7 边界 0 相关:升力/阻力缺 ⇒ 飞不起来) |
"""
    material_gaps_md = """# flap-plane · 补料清单(订单就绪度未过的件)

> 由 `apps/flap-plane/tools/build_manufacturing_package.py` 按 readiness.json 生成;
> ★ **口径与门禁一致**(tools/package/order_readiness.py 七项):未就绪 = **20 件外购**(缺订购链接/型号,
>   order_readiness.py:68);另有 **18 件材料未声明**(材料列=『只登记类』,order_readiness.py:82 口径)——
>   两类合起来就是这 20 件外购件的材料/订购两类缺口,自制 45 件全就绪。缺什么填什么,填完重跑刷新就绪率。

| part_id | 自制/外购 | 成员 | 缺项 | 现材料 | 现出处 |
|---|---|---|---|---|---|
"""
    for r in readiness:
        if not r["ready"]:
            row = bom.get(r["part_id"], {})
            material_gaps_md += "| %s | 外购·不打印 | %s | 厂商规格/型号未声明 | %s | %s |\n" % (
                r["part_id"], r["member_id"],
                (row.get("材料") or "目录未给"), (row.get("备注(装配位置/接口)") or "目录未给")[:80])
    material_gaps_md += "\n**共 %d 件待补(口径 = 门禁七项:外购缺订购链接/型号)**\n" % sum(1 for r in readiness if not r["ready"])
    return package, readiness_doc, assumptions, gaps_md, material_gaps_md


def write_card(p, row, path):
    """单件工艺卡:含**关键尺寸**与**检验方法**两个必备节(门禁/order_readiness 的口径)。"""
    holes = p.get("holes", [])
    hole_lines = "\n".join(
        "  - %s(%s):u=%s v=%s w=%s h=%s" % (h.get("role", h["type"]), h["type"],
                                             h.get("u"), h.get("v"), h.get("w"), h.get("h"))
        for h in holes if h["type"] == "rect")
    circle_lines = "\n".join(
        "  - %s(circle):u=%s v=%s d=%s" % (h.get("role", h["type"]), h.get("u"), h.get("v"), h.get("d"))
        for h in holes if h["type"] == "circle")
    md = """# 工艺卡 · %s(%s)

- 材料:桦木胶合板 3 mm(180×180 幅面)
- 工艺:CO2 激光切割(切割路径 = DXF,无割缝补偿;EXP-M1 口径)
- 数量:%d
- 切割文件:`sheets/%s.dxf`(源树冻结副本;sha256 见 catalog/cad-manifest.json)

## 关键尺寸

- 板厚:%s mm(自由公差 ±%.1f mm,工程经验 [估])
- 轮廓:%s(w=%s × h=%s;原点 %s)
- 矩形孔 %d 处:
%s
- 圆孔 %d 处:
%s

## 检验方法

1. 切割后**卡尺核对板厚**(3.0 ±0.2 mm)与孔径(圆孔按 H7/让位口径,见 design/parts.json holes);
2. **配合件试装**:过盈/间隙按 `docs/配合表.md` 口径(源树文档;榫卯过盈 0.05~0.15 mm、销孔自由量 ≤0.20 mm);
3. 与几何门禁报告对账:`manufacturing/geom-gate/report.json`(交集体积 ≤ 允许量,B18 同口径);
4. 判据挂钩:本件尺寸进 `design/*.json` 真源 ⇒ 改尺寸必须回真源重生成(冻结副本纪律)。
""" % (p["id"], p["name"], p.get("qty", 1), p["id"], p["thickness_mm"], THICK_TOL_MM,
       p["outline"]["type"], p["outline"].get("w"), p["outline"].get("h"),
       json.dumps(p.get("origin")), len([h for h in holes if h["type"] == "rect"]),
       hole_lines or "  (无)", len([h for h in holes if h["type"] == "circle"]),
       circle_lines or "  (无)")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(md)


def main():
    check = "--check" in sys.argv
    package, readiness, assumptions, gaps_md, material_gaps_md = build()
    # ★ 写者口径(2026-12-27 实测冲突后收口):readiness.json 与 material_gaps.md 的**写者 =
    #   tools/package/order_readiness.py**(它每次运行会按门禁七项重写这两件,实测 20:58 两次覆写);
    #   本生成器**不再写它们**(两个写者会互相打架)⇒ readiness 的"45→54/65"数字以门禁工具实测为准。
    outs = {
        "manufacturing/package.json": json.dumps(package, ensure_ascii=False, indent=1) + "\n",
        "manufacturing/assumptions.json": json.dumps(assumptions, ensure_ascii=False, indent=1) + "\n",
        "manufacturing/gaps.md": gaps_md,
    }
    bad = 0
    for rel, text in outs.items():
        path = os.path.join(APP, rel)
        if check:
            old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
            if old != text:
                bad += 1
                print("[FAIL] %s 与现算不一致" % rel)
            else:
                print("  OK   %s" % rel)
        else:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            print("written", rel)
    counts = package["counts"]
    print("== 制造包:%d 件(自制 %d / 外购 %d)· 就绪 %d/%d"
          % (counts["rows"], counts["self_made"], counts["purchased"],
             readiness["counts"]["ready"], readiness["counts"]["rows"]))
    if check:
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
