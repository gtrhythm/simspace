#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**3MF 导出**(整机级)—— 又一个交换格式,且**支持零件级颜色**。

★ **为什么做(2026-12-23)**:用户点名的「各种格式」清单里还缺交换格式;
  而 3MF(3D Manufacturing Format · XML + ZIP · 切片软件原生支持)有个别的格式没有的能力:
  ★ **零件级颜色**(每个 object 一个 material)⇒ ⇒ 正好补上 STEP「装配树只能到成员级」的粒度缺口。

★ **纪律**:输入**只有** `apps/<app>/catalog/objects.json`(位置/颜色)与它指向的
  **规范几何基准**(形状)⇒ ⇒ 摆件位置只取对象清单 ⇒ 不另立一套。

★ **产出**:`<app>-assembly.3mf`(一个含全部零件 + 逐件颜色的 3MF)+ `3mf-report.json`

用法:
  python3 tools/package/export_3mf.py --app coffee-switch-actuator
"""
import argparse
import json
import os
import sys
import zipfile

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")

CT = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>"""

RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>"""


def build_model(objs, base):
    """生成 3MF 的 model XML(每件一个 object + 逐件基色)。"""
    items = []
    mats = []
    colors = []
    cidx = {}
    total_tris = 0
    for i, o in enumerate(objs):
        mesh = json.load(open(os.path.join(base, o["geometry"]), encoding="utf-8"))
        vs, ts = mesh["vertices"], mesh["triangles"]
        total_tris += len(ts)
        col = o.get("color") or [0.8, 0.8, 0.8]
        key = tuple(round(float(c), 6) for c in col)
        if key not in cidx:
            cidx[key] = len(colors) + 1
            colors.append(key)
            mats.append('    <basematerial id="%d" name="m%d"><displaycolor color="#%02X%02X%02XFF"/></basematerial>'
                        % (cidx[key], cidx[key],
                           int(round(col[0] * 255)), int(round(col[1] * 255)), int(round(col[2] * 255))))
        # ★ 顶点**世界坐标**(3MF 是场景坐标)⇒ 位置只取对象清单
        verts = "".join('<vertex x="%f" y="%f" z="%f"/>'
                         % (v[0] + o["world_position_m"][0],
                            v[1] + o["world_position_m"][1],
                            v[2] + o["world_position_m"][2]) for v in vs)
        tris = "".join('<triangle v1="%d" v2="%d" v3="%d"/>' % (t[0], t[1], t[2]) for t in ts)
        items.append(
            '  <object id="%d" type="model" name="%s" pid="1" pindex="%d">'
            '<mesh><vertices>%s</vertices><triangles>%s</triangles></mesh></object>'
            % (i + 2, o["object_id"], cidx[key] - 1, verts, tris))
    builds = "".join('    <item objectid="%d"/>' % (i + 2) for i in range(len(objs)))
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<model unit="millimeter" xml:lang="en-US" '
           'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n'
           ' <metadata name="Application">simspace export_pipeline</metadata>\n'
           ' <resources>\n'
           '  <basematerials id="1">\n' + "\n".join(mats) + '\n  </basematerials>\n'
           + "\n".join(items) + '\n </resources>\n'
           ' <build>\n' + builds + '\n </build>\n</model>\n')
    return xml, len(colors), total_tris


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    base = os.path.join(ROOT, "apps", args.app)
    objs_path = os.path.join(base, "catalog", "objects.json")
    if not os.path.exists(objs_path):
        print("  [FAIL] 缺对象清单 ⇒ 先跑 tools/package/build_objects.py")
        return 1
    objs = json.load(open(objs_path, encoding="utf-8"))["objects"]
    xml, n_color, n_tris = build_model(objs, base)
    out = args.out or os.path.join(ROOT, "artifacts", "exports", args.app,
                                   "%s-assembly.3mf" % args.app)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CT)
        z.writestr("_rels/.rels", RELS)
        z.writestr("3D/3dmodel.model", xml)
    rep = {"schema": "simspace-3mf-export/1.0", "app": args.app,
           "objects": len(objs), "triangles": n_tris, "colors": n_color,
           "file": os.path.relpath(out, ROOT),
           "note": "★ 位置/颜色只取对象层(apps/<app>/catalog/objects.json)· 形状取规范几何基准"}
    with open(os.path.join(ROOT, "artifacts", "exports", args.app, "3mf-report.json"),
              "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    print("  ✓ 3MF:零件 %d 个 · 三角面 %d · 颜色 %d 种 ⇒ %s (%.1f KB)"
          % (len(objs), n_tris, n_color, os.path.relpath(out, ROOT),
             os.path.getsize(out) / 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main())
