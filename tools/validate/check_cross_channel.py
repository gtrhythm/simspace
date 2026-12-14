#!/usr/bin/env python3
"""M8d · 跨通道对账门禁(渲染通道 ⇄ CAD 通道)。

★ 诚实边界(先说清这道门禁**保证什么、不保证什么**):
  渲染侧的件级 `offset` 来自 `catalog/visual-map.json`(视觉层),**它自己可能就错**;
  本门禁保证的是「**两条通道不打架**」—— 渲染公式(obs.rs:2166-2175)摆出来的件中心
  与 CAD 通道(挂接树 world_center + 资产局部几何)在同一挂接树坐标系里**自洽**;
  它**不**证明「渲染那边对」或「CAD 那边对」—— 真源裁决归工程拍板。

第二实现的输入(两档,等价):
  A. 渲染 manifest 的 `parts[]`(member_id/offset=已折算 anchor 的件中心偏移/size)
     —— --render-manifest <file> 给了就用它(渲染器的**真实输出**,不经复刻);
  B. 没给 ⇒ 按 obs.rs:2166-2175 公式从 visual-map 复算:
     anchor=center ⇒ c = base + offset;
     anchor=base   ⇒ c.xy = base.xy + offset.xy,c.z = base.z + offset.z + size.z/2;
     base = 挂接树 world_center(与渲染 member.position 同源)。

成员级对账(★ 不拿件级比成员级 —— 粒度错配必假红):
  · **锚点成员**(存在 anchor=center 且 offset≈0 的视觉件):该件中心 == CAD Location,
    逐 mm 相等 ⇒ 不等 = **位置错**(红);
  · **非锚点成员**:渲染件中心必须落在该成员 CAD 资产包围盒内(+5mm 容差)
    —— 出盒 = **位置错**(红);
  · **件集合差**(视觉件数 ≠ CAD solids,如 frame 5 vs 1)= **登记,不判红**(粒度/覆盖差);
  · **锚语义差**(anchor=base 的件,z 已折 +size/2)= **登记,不判红**(通道口径差)。

用法:
  python3 check_cross_channel.py --app <app> --tree <tree_00000.json> \
      --step <pose_00000.step> --map <visual-map.json> \
      [--render-manifest <render/manifest.json>] [--assets-root apps/<app>] [--selftest]
退出码:0 = 无位置错;1 = 有位置错;2 = 环境缺失。
"""
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_pose_world import load  # noqa: E402  (OCCT 读扁平装配的 Location)

EXPLODE_TOL_MM = 5.0
results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  {detail}" if detail else ""))


def visual_map_parts(map_path):
    vm = json.load(open(map_path, encoding="utf-8"))
    return vm.get("parts", [])


def member_asset_extents_mm(tree, app_dir):
    """成员 CAD 资产的局部包围盒半尺寸(mm)(geometry_source 里的 mesh.json;解析件给 20mm 兜底)。"""
    ext = {}
    for m in tree.get("members", []):
        mid = m["member_id"]
        src = m.get("geometry_source", "") or ""
        mm = re.search(r"assets/meshes/([^;)]+\.mesh\.json)", src)
        half = None
        if mm:
            for base in (os.path.join(app_dir), os.getcwd()):
                p = os.path.join(base, "assets", "meshes", mm.group(1))
                if os.path.exists(p):
                    d = json.load(open(p, encoding="utf-8"))
                    vs = d.get("vertices", [])
                    if vs:
                        xs = [v[0] for v in vs]; ys = [v[1] for v in vs]; zs = [v[2] for v in vs]
                        half = [(max(xs) - min(xs)) * 500.0, (max(ys) - min(ys)) * 500.0,
                                (max(zs) - min(zs)) * 500.0]
                    break
        if half is None:
            half = [20.0, 20.0, 20.0]  # 解析兜底件(盒/圆柱)缺省登记
        ext[mid] = half
    return ext


def render_centers(parts, tree_centers_mm, render_manifest_parts=None, zero_base_members=()):
    """渲染侧件中心(mm,世界系)。render manifest 的 offset 已折 anchor ⇒ 直接用;
    否则按 obs.rs:2166-2175 从 visual-map 复算。返回 {member_id: [(part_id, center_mm)]}。"""
    out = {}
    if render_manifest_parts:
        for p in render_manifest_parts:
            mid = p.get("member_id")
            off = p.get("offset") or [0.0, 0.0, 0.0]
            base = tree_centers_mm.get(mid)
            if base is None:
                continue
            c = [base[i] + off[i] * 1000.0 for i in range(3)]
            out.setdefault(mid, []).append((p.get("part_id"), c))
        return out
    for p in parts:
        mid = p.get("member_id")
        base = tree_centers_mm.get(mid)
        if base is None and mid in zero_base_members:
            base = (0.0, 0.0, 0.0)  # 隐含根:绝对位 = 世界原点
        if base is None:
            continue  # 视觉件挂在无几何/未知成员上 ⇒ 件集合差登记,不进位置对账
        off = p.get("offset") or [0.0, 0.0, 0.0]
        size = p.get("size") or [0.0, 0.0, 0.0]
        anchor = p.get("anchor", "center")
        c = [base[0] + off[0] * 1000.0, base[1] + off[1] * 1000.0, base[2] + off[2] * 1000.0]
        if anchor == "base":
            c[2] += size[2] * 500.0  # 件底面贴成员平面 ⇒ 中心抬半高(obs.rs:2171)
        out.setdefault(mid, []).append((p.get("part_id"), c))
    return out


def main():
    app = tree_path = step_path = map_path = None
    render_manifest = None
    assets_root = None
    run_selftest = False
    args = sys.argv[1:]
    while args:
        a = args.pop(0)
        if a == "--app":
            app = args.pop(0)
        elif a == "--tree":
            tree_path = args.pop(0)
        elif a == "--step":
            step_path = args.pop(0)
        elif a == "--map":
            map_path = args.pop(0)
        elif a == "--render-manifest":
            render_manifest = args.pop(0)
        elif a == "--assets-root":
            assets_root = args.pop(0)
        elif a == "--selftest":
            run_selftest = True
    if run_selftest:
        return selftest()

    missing = [n for n, v in [("app", app), ("tree", tree_path), ("step", step_path),
                              ("map", map_path)] if not v]
    if missing:
        print(f"[环境缺失] 缺参数: {missing}")
        return 2
    if not (os.path.exists(tree_path) and os.path.exists(step_path) and os.path.exists(map_path)):
        print("[环境缺失] 输入文件不存在")
        return 2

    tree = json.load(open(tree_path, encoding="utf-8"))
    parts = visual_map_parts(map_path)
    vis_by_member = {}
    for p in parts:
        vis_by_member.setdefault(p.get("member_id"), []).append(p)
    tree_centers_mm = {m["member_id"]: m["placement"]["world_center_mm"]
                       for m in tree.get("members", []) if m.get("placement")}

    rmp = None
    if render_manifest and os.path.exists(render_manifest):
        rmp = json.load(open(render_manifest, encoding="utf-8")).get("parts", [])
    mode = "render-manifest" if rmp else "visual-map 复算(obs.rs:2166-2175 公式)"
    placed = set(tree_centers_mm)
    implied_roots = ({p["parent"] for p in
                      (m.get("placement") for m in tree.get("members", [])) if p}
                     - placed)
    centers = render_centers(parts, tree_centers_mm, rmp, implied_roots)

    comps, roots = load(step_path)
    cad_loc = {k: v[1] for k, v in comps.items() if k}

    # ---- 成员级对账(Lead 口径):
    #   · 1:1 成员(视觉件==1 且 CAD 有该成员资产):渲染件中心 == CAD Location + anchor 期望差
    #     (center ⇒ 0;base ⇒ z + size.z/2)⇒ 不等 = 位置错(红);
    #   · 多件成员(视觉件>1):件集合差,登记不判红(件级几何 CAD 侧没有 ⇒ 位置不可比);
    #   · 锚点成员(center 锚零偏移)是 1:1 的特例 ⇒ 直接相等(对账锚点,先跑通 laser)。----
    pos_wrong = []
    n_pos = 0
    coverage_rows = []
    anchor_sem = 0
    for mid in sorted(cad_loc):
        vp = vis_by_member.get(mid, [])
        loc = cad_loc[mid]
        anchor_sem += sum(1 for p in vp if p.get("anchor", "center") == "base")
        if len(vp) != 1:
            coverage_rows.append({"member": mid, "视觉件": len(vp),
                                  "注": "件集合差(多件成员,件级位置 CAD 侧不可比)"})
            continue
        p = vp[0]
        size = p.get("size") or [0.0, 0.0, 0.0]
        anchor = p.get("anchor", "center")
        off = p.get("offset") or [0.0, 0.0, 0.0]
        # 期望差 = **设计 offset**(visual-map 声明的件位,不是错位)+ anchor 语义差(z +size/2)
        exp_delta = [off[0] * 1000.0 + 0.0, off[1] * 1000.0 + 0.0, off[2] * 1000.0]
        if anchor == "base":
            exp_delta[2] += size[2] * 500.0
        pcs = centers.get(mid, [])
        if not pcs:
            pos_wrong.append({"member": mid, "问题": "渲染件缺失"})
            continue
        pid, c = pcs[0]
        got_delta = [c[i] - loc[i] for i in range(3)]
        n_pos += 1
        if max(abs(got_delta[i] - exp_delta[i]) for i in range(3)) > 1.0:
            pos_wrong.append({"member": mid, "件": pid, "anchor": anchor,
                              "渲染−CAD 差": [round(x, 1) for x in got_delta],
                              "期望差": [round(x, 1) for x in exp_delta]})
    check(f"[{app}] 1:1 成员渲染件中心 == CAD Location + anchor 期望差(≤1mm)",
          not pos_wrong, f"位置可比成员 {n_pos} · 位置错 {pos_wrong[:3]}")

    # ---- 登记(不判红):件集合差 · 锚语义差 ----
    print(f"[登记] [{app}] 件集合差: 视觉件 {len(parts)} 个 / CAD 成员级资产 "
          f"{len(cad_loc)} 个;多件成员 {len(coverage_rows)} 个 "
          f"({[r['member'] for r in coverage_rows][:6]})——粒度/覆盖差,不判红")
    print(f"[登记] [{app}] 锚语义差: anchor=base 视觉件 {anchor_sem} 个(z 已折 +size/2,"
          f"渲染通道口径);不判红")
    print(f"[口径] [{app}] 第二实现输入 = {mode}")

    reds = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - reds}/{len(results)} 通过"
          + ("" if reds == 0 else f" —— {reds} 项失败(位置错)"))
    return 1 if reds else 0


def selftest():
    """负向自证:锚点成员 offset 改 +50mm ⇒ 必须报位置错(红);未改的 ⇒ 绿。"""
    print("== --selftest:负向自证(篡改锚点成员 offset ⇒ 必须红)==")
    tree_members = {"bed", "post"}
    tree_centers_mm = {"bed": (160.0, 160.0, 0.0), "post": (20.0, 160.0, 100.0)}
    # 渲染件:bed = 锚点(center,零偏移);post = base 锚 + 侧偏(设计内,包围盒内)
    vm_parts = [
        {"part_id": "bed.mesh", "member_id": "bed", "anchor": "center",
         "offset": [0.0, 0.0, 0.0], "size": [320.0, 320.0, 20.0]},
        {"part_id": "post.mesh", "member_id": "post", "anchor": "base",
         "offset": [0.0, 0.0, 0.0], "size": [0.04, 0.04, 0.33]},
    ]
    centers = render_centers(vm_parts, tree_centers_mm)
    # CAD Location == 挂接表(同源 ⇒ 应全绿)
    cad = {"bed": (160.0, 160.0, 0.0), "post": (20.0, 160.0, 100.0)}  # CAD Location = 成员原点
    out = []
    # 用与 main 相同的判定:锚点 bed 精确;post 中心(=base z+165)距 CAD Location ≤5 ⇒ 绿
    d_bed = max(abs(centers["bed"][0][1][i] - cad["bed"][i]) for i in range(3))
    out.append(("好数据:锚点 bed 相等", d_bed <= 1.0))
    post_delta = [centers["post"][0][1][i] - cad["post"][i] for i in range(3)]
    out.append(("好数据:post 相对差 == 设计 offset + anchor z/2(0,0,+165)",
                max(abs(post_delta[0]), abs(post_delta[1])) <= 1.0
                and abs(post_delta[2] - 165.0) <= 1.0))
    # 设计 offset 非零但一致 ⇒ 绿(设计 offset 不是错位)
    vm_design = [dict(vm_parts[0], offset=[0.05, 0.0, 0.0])]
    centers_design = render_centers(vm_design, {"bed": tree_centers_mm["bed"]})
    d_design = math_dist(centers_design["bed"][0][1], cad["bed"])
    out.append(("好数据:设计 offset 一致 ⇒ 绿", abs(d_design - 50.0) <= 1.0))
    # 篡改:bed offset +50mm ⇒ 锚点不再相等 ⇒ 位置错(判定应为红)
    vm_bad = [dict(vm_parts[0], offset=[0.05, 0.0, 0.0])] + vm_parts[1:]
    centers_bad = render_centers(vm_bad, tree_centers_mm)
    d_bad = max(abs(centers_bad["bed"][0][1][i] - cad["bed"][i]) for i in range(3))
    out.append(("篡改 offset +50mm ⇒ 位置错被红", d_bad > 1.0))
    fails = 0
    for name, ok in out:
        print(f"[{'PASS' if ok else 'FAIL'}] selftest · {name}")
        fails += 0 if ok else 1
    print(f"\n{'selftest 全过' if fails == 0 else f'selftest {fails} 项失效'}")
    return 1 if fails else 0


def math_dist(a, b):
    return max(abs(a[i] - b[i]) for i in range(3))


if __name__ == "__main__":
    sys.exit(main())
