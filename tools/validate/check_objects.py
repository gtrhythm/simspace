#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**对象清单对账门禁** —— 「唯一对象」这一层**不许漂**。

★ **为什么需要(2026-12-23)**:ADR-0067 把「零件」提升为**一等对象**
  (`apps/<app>/catalog/objects.json`·**生成式**)⇒ ⇒ 生成式的东西最怕的是
  **「上游改了、下游没重生成」** ⇒ ⇒ 本门禁**逐项重算**并与清单对账 ⇒ ⇒ 漂了红。

★ **核六层**(全部**重算**,不信任清单里的数):
  1 **件集合**   : 清单的 object_id ⇄ visual-map 的 part_id(差集 ⇒ 红)
  2 **归属**     : 清单的 member_id ⇄ visual-map 的 member_id
  3 **位置**     : 清单的 world_position_m ⇄ **空间成员 pose + visual-map offset**
                   **(+ anchor=='base' 时的 size_z/2 抬升)** ⇒ 与渲染器同口径(2026-12-24)
  4 **尺寸**     : 清单的 size_m ⇄ **网格包围盒**(重算)
  5 **资产哈希** : 清单的 geometry_sha256 ⇄ 磁盘字节(几何被换 ⇒ 红)
  6 **网格格式** : 规范形状(`simspace-mesh/1.0`·嵌套顶点/逐顶点法线/嵌套索引/m)

★ **诚实边界**:
  · 本门禁只管**对象层**⇒ ⇒ 「成员包络中心无真源」「颜色不在 CAD 侧」等**不在本门禁范围**
    (⇒ 那两项在 ADR-0066 §1 层 3 / ADR-0067 §7.4 登记)
  · **归属**(`member_id`)的唯一手写来源仍是 visual-map ⇒ ⇒ 本门禁只能发现「清单与 visual-map 不一致」,
    **发现不了「visual-map 本身就错了」** ⇒ ⇒ 后者要靠人的判断与别的门禁

用法:
  python3 tools/validate/check_objects.py [--app <app>] [--json <报告>]
退出码: 0 全绿 · 1 有红项 · 2 环境缺失
"""
import argparse
import hashlib
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
# ★ app 清单从硬编码改为**配置数据**(tools/apps.json;对账:缺 app 报红 · 磁盘上有但清单没列 ⇒ 点名)
import sys as _sys
_sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app_registry import load_app_list, red_line as _red_line, notice_line as _notice_line
APPS, _APP_AUDIT = load_app_list(ROOT)
_red = _red_line(_APP_AUDIT)
if _red:
    raise SystemExit(_red)
_notice = _notice_line(_APP_AUDIT)
if _notice:
    print(_notice, file=sys.stderr)
# ★ 逐 app 的空间真源文件名(app 目录下的 space/<名>)。
#   flap-plane 的空间真源 = apps/flap-plane/models/definition-c.json ⇒ 用**软链接**
#   apps/flap-plane/space/flap-plane.json 指向它(同一 inode ⇒ 不产生第二份真源)。
def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def mesh_shape_ok(d):
    """规范形状:`simspace-mesh/1.0`·嵌套顶点·逐顶点法线·嵌套索引·m·part-local"""
    errs = []
    if d.get("format") != "simspace-mesh/1.0":
        errs.append("format ≠ simspace-mesh/1.0")
    if d.get("unit") != "m":
        errs.append("unit ≠ m")
    if d.get("coordinate_space") != "part-local":
        errs.append("coordinate_space ≠ part-local")
    vs = d.get("vertices") or []
    ns = d.get("normals") or []
    ts = d.get("triangles") or []
    if not vs:
        errs.append("vertices 空")
    elif not isinstance(vs[0], (list, tuple)) or len(vs[0]) != 3:
        errs.append("vertices 非嵌套")
    if len(ns) != len(vs):
        errs.append("normals 非逐顶点(长度 %d ≠ 顶点 %d)" % (len(ns), len(vs)))
    if not ts:
        errs.append("triangles 空")
    elif not isinstance(ts[0], (list, tuple)) or len(ts[0]) != 3:
        errs.append("triangles 非嵌套索引")
    else:
        mx = max(max(t) for t in ts)
        if mx >= len(vs):
            errs.append("triangles 索引越界(%d ≥ %d)" % (mx, len(vs)))
    return errs


def space_file(app):
    """空间定义文件 = **按约定找**(2026-12-28 清单化)⇒ 工具里不写死 app 名。

    约定:`apps/<app>/space/<app>.json` 优先;没有就取 `space/` 目录里唯一的 `*.json`
    (四台与 flap-plane 都是「一个空间文件 + 若干变体」;flap-plane 的 space/flap-plane.json
    是指向 models/definition-c.json 的软链 ⇒ 单一 inode)。
    ⇒ ⇒ **找不到** ⇒ 返回 None(调用方按「该 app 还没有空间定义」显式跳过,不判红)。
    """
    d = os.path.join(ROOT, "apps", app, "space")
    if not os.path.isdir(d):
        return None
    cand = os.path.join(d, "%s.json" % app)
    if os.path.exists(cand):
        return cand
    js = sorted(f for f in os.listdir(d) if f.endswith(".json"))
    if len(js) == 1:
        return os.path.join(d, js[0])
    return None


def check_app(app):
    base = os.path.join(ROOT, "apps", app)
    objs_p = os.path.join(base, "catalog", "objects.json")
    vm_p = os.path.join(base, "catalog", "visual-map.json")
    sp_p = space_file(app)
    if sp_p is None:
        # ★ 没有空间定义 ⇒ 这台 app 还没到「对象层对账」这一步 ⇒ **显式跳过**(不判红)
        return {"app": app, "skip": "没有 space/<app>.json(该 app 尚未声明空间定义 ⇒ 跳过对象层对账)"}
    for p in (objs_p, vm_p, sp_p):
        if not os.path.exists(p):
            return {"app": app, "missing": p}
    objs = json.load(open(objs_p, encoding="utf-8")).get("objects") or []
    vm = json.load(open(vm_p, encoding="utf-8"))
    space = json.load(open(sp_p, encoding="utf-8"))
    pose = {m.get("id"): ((m.get("pose") or {}).get("position") or [0.0, 0.0, 0.0])
            for m in (space.get("members") or [])}
    vparts = {p.get("part_id"): p for p in (vm.get("parts") or [])}
    by_id = {o["object_id"]: o for o in objs}

    red = []          # (层, 对象, 说明)
    # 1 件集合
    only_vm = sorted(set(vparts) - set(by_id))
    only_ob = sorted(set(by_id) - set(vparts))
    for pid in only_vm:
        red.append(("件集合", pid, "visual-map 有此零件 · 对象清单没有 ⇒ 没重跑生成器"))
    for oid in only_ob:
        red.append(("件集合", oid, "对象清单有此零件 · visual-map 没有 ⇒ 清单过时"))
    # 2~6 逐件重算
    for oid, o in sorted(by_id.items()):
        src = vparts.get(oid)
        if src is None:
            continue
        mid = o.get("member_id")
        if mid != src.get("member_id"):
            red.append(("归属", oid, "清单 %r ⇄ visual-map %r" % (mid, src.get("member_id"))))
        mp = pose.get(mid) or [0.0, 0.0, 0.0]
        off = src.get("offset") or [0.0, 0.0, 0.0]
        want = [mp[i] + off[i] for i in range(3)]
        # ★★ **anchor 口径(2026-12-24)**:与渲染器 `obs.rs::resolve_parts` 一致 ——
        #   `anchor == "base"` ⇒ offset 是**底面** ⇒ 中心 = offset + size_z/2
        #   ⇒ 对象层与本门禁都按此重算 ⇒ **位置真源唯一**
        if src.get("anchor", "center") == "base":
            want[2] += (o.get("size_m") or [0.0, 0.0, 0.0])[2] / 2.0
        got = o.get("world_position_m") or [0.0, 0.0, 0.0]
        if any(abs(want[i] - got[i]) > 1e-9 for i in range(3)):
            red.append(("位置", oid, "清单 %s ⇄ 重算 %s" %
                        ([round(x, 4) for x in got], [round(x, 4) for x in want])))
        mesh_abs = os.path.join(base, o.get("geometry") or "")
        if not os.path.exists(mesh_abs):
            red.append(("资产", oid, "缺几何资产 %s" % o.get("geometry")))
            continue
        real_sha = sha256(mesh_abs)
        if o.get("geometry_sha256") and o["geometry_sha256"] != real_sha:
            red.append(("资产哈希", oid, "清单 %s ⇄ 磁盘 %s ⇒ 几何被换过"
                        % (o["geometry_sha256"][:20], real_sha[:20])))
        d = json.load(open(mesh_abs, encoding="utf-8"))
        errs = mesh_shape_ok(d)
        for e in errs:
            red.append(("网格格式", oid, e))
        vs = d.get("vertices") or []
        if vs:
            xs = [v[0] for v in vs]
            ys = [v[1] for v in vs]
            zs = [v[2] for v in vs]
            bb = [max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)]
            gs = o.get("size_m") or [0, 0, 0]
            if any(abs(bb[i] - gs[i]) > 1e-6 for i in range(3)):
                red.append(("尺寸", oid, "清单 %s ⇄ 网格包围盒 %s"
                            % ([round(x, 5) for x in gs], [round(x, 5) for x in bb])))
    return {"app": app, "objects": len(objs), "red": red}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default=None)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 对象清单对账门禁(六层重算:件集合/归属/位置/尺寸/资产哈希/网格格式)=")
    all_red = 0
    total = 0
    reports = []
    for app in apps:
        r = check_app(app)
        reports.append(r)
        if r.get("missing"):
            print("  [FAIL] %s 缺 %s" % (app, r["missing"]))
            all_red += 1
            continue
        if r.get("skip"):
            print("  %-24s — %s" % (app, r["skip"]))
            continue
        total += r["objects"]
        n = len(r["red"])
        all_red += n
        print("  %-24s 对象 %3d 个 · 红项 %d" % (app, r["objects"], n))
        for layer, oid, msg in r["red"][:8]:
            print("      ✗ [%s] %-18s %s" % (layer, oid, msg))
        if len(r["red"]) > 8:
            print("      …… 另有 %d 个红项" % (len(r["red"]) - 8))
    print("  合计对象 %d 个 · 红项 %d ⇒ %s" % (total, all_red, "全绿" if all_red == 0 else "**有红**"))
    if args.json:
        p = os.path.join(ROOT, args.json)
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"schema": "simspace-objects-check/1.0", "reports": reports},
                      fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        print("  报告:%s" % args.json)
    return 0 if all_red == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
