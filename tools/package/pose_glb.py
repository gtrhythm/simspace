#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**动态 CAD 产物 · GLB 关键帧动画** —— 把「帧 + 位姿表」变成**打开就能播**的 3D 动画。

★ **为什么做这个**：多姿态 STEP 已经能出（每帧一份装配），
  但**在 CAD 里"一个文档动起来"需要配合(mate)+时间表**，而本仓的装配树只有
  `parent/frame/offset`（没有配合表达）⇒ **CAD 原生运动研究目前没有表达**（已登记为缺口）。
  ⇒ 通用 3D 侧的标准答案是 **glTF 关键帧动画(.glb)**：节点带 translation/rotation 通道，
    任何看图器/浏览器打开即播；**而且本仓已有 GLB 读写工具**（`tools/import_gltf.py`）⇒ 可往返核验。

★ **口径**：每个成员一个节点（扁平挂在场景根下），节点变换 = **该帧的世界中心 + 累计角**
  （与装配树 `placement.world_center_mm` / `accumulated_rot_deg` 同源）⇒
  **动画里的位姿 == 仿真帧里的位姿 == CAD 装配里的位姿**（三者同源，可交叉核对）。

★ **材质 / 色彩 / 细节（2026-12-13 补）**：
  `--map <visual-map.json>` ⇒ 接入**视觉层**的三个来源：
  - `parts[]`   ⇒ 逐件**颜色**（RGB 0–1，确定性取值）+ 几何（盒）
  - `materials[]`⇒ **PBR 参数**（metallic/roughness，由纹理种类 + 工艺映射，**不加载贴图**）
  - `details[]` ⇒ **细节子几何**（喷嘴/鳍片/镜环/T 槽/螺栓…）挂在宿主件下
  ⇒ ★ 不给 `--map` 时**行为逐字不变**（老产物仍可复现）⇒ 门禁不会因此漂移。
  ⇒ ★ 材质属**视觉层**(SP-55) ⇒ **不进空间定义、不被物理函数读到**。

用法: python3 tools/package/pose_glb.py --meshes <mesh-export 输出目录> --poses <位姿表目录>
                                      --out <输出.glb> [--map <visual-map.json>]
                                      [--limit N] [--scale 0.001]
"""
import json
import math
import os
import struct
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from visual_materials import load_visual_map, pbr_of  # noqa: E402

# ★ 没有 --map 时的兜底材质（中性灰）⇒ 老路径行为不变。
NEUTRAL_COLOR = [0.62, 0.63, 0.65]
NEUTRAL_PBR = (0.05, 0.55)


def load_stl(path):
    """读二进制 STL ⇒ (顶点, 法线, 三角形索引)。"""
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 84:
        raise ValueError("STL 太短:%s" % path)
    ntri = struct.unpack_from("<I", data, 80)[0]
    verts, norms, idx = [], [], []
    off = 84
    for _ in range(ntri):
        vals = struct.unpack_from("<12fH", data, off)
        off += 50
        for k in range(3):
            verts.append(vals[3 + 3 * k:6 + 3 * k])
            norms.append(vals[0:3])
        base = len(verts) - 3
        idx += [base, base + 1, base + 2]
    return verts, norms, idx


def box_mesh(size):
    """中心在原点的长方体 ⇒ (顶点, 法线, 索引)。size = (x, y, z) 米。"""
    hx, hy, hz = size[0] / 2.0, size[1] / 2.0, size[2] / 2.0
    corners = [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
               (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]
    faces = [((0, 3, 2), (0, 0, -1)), ((4, 5, 6), (0, 0, 1)), ((0, 1, 5), (0, -1, 0)),
             ((3, 7, 6), (0, 1, 0)), ((0, 4, 7), (-1, 0, 0)), ((1, 2, 6), (1, 0, 0))]
    verts, norms, idx = [], [], []
    for (a, b, c), n in faces:
        base = len(verts)
        for p in (corners[a], corners[b], corners[c]):
            verts.append(p)
            norms.append(n)
        idx += [base, base + 1, base + 2]
    return verts, norms, idx


def cylinder_mesh(radius, height, axis="z", segments=20):
    """沿 axis 的圆柱（中心在原点）⇒ (顶点, 法线, 索引)。"""
    h = height / 2.0
    verts, norms, idx = [], [], []
    for i in range(segments):
        a = 2.0 * math.pi * i / segments
        c, s = math.cos(a) * radius, math.sin(a) * radius
        if axis == "x":
            verts += [(-h, c, s), (h, c, s)]
            norms += [(0, c / radius, s / radius), (0, c / radius, s / radius)]
        elif axis == "y":
            verts += [(c, -h, s), (c, h, s)]
            norms += [(c / radius, 0, s / radius), (c / radius, 0, s / radius)]
        else:
            verts += [(c, s, -h), (c, s, h)]
            norms += [(c / radius, s / radius, 0), (c / radius, s / radius, 0)]
    for i in range(segments):
        a = 2 * i
        b = 2 * ((i + 1) % segments)
        idx += [a, b, a + 1, a + 1, b, b + 1]
    return verts, norms, idx


def quat_from_deg(axis, deg):
    """绕 axis(单字母)的四元数(xyzw)。"""
    a = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}.get(axis, (0, 0, 1))
    r = math.radians(deg) / 2.0
    s = math.sin(r)
    return [a[0] * s, a[1] * s, a[2] * s, math.cos(r)]


class GLTFBuilder(object):
    """把网格/材质/节点攒起来 ⇒ 写 GLB。"""

    def __init__(self):
        self.buffers = bytearray()
        self.views, self.accessors, self.meshes, self.nodes = [], [], [], []
        self.materials = []
        self._mat_index = {}

    def material(self, name, color, metallic, roughness):
        """同名材质复用 ⇒ 材质表不会因为逐件重复而膨胀。"""
        key = (name, tuple(round(c, 4) for c in color), round(metallic, 4), round(roughness, 4))
        if key in self._mat_index:
            return self._mat_index[key]
        idx = len(self.materials)
        self.materials.append({
            "name": name,
            "pbrMetallicRoughness": {
                "baseColorFactor": [color[0], color[1], color[2], 1.0],
                "metallicFactor": metallic,
                "roughnessFactor": roughness,
            },
            "doubleSided": True,
        })
        self._mat_index[key] = idx
        return idx

    def add_mesh(self, name, geo, material_index):
        """geo = (verts, norms, idx) ⇒ 追加一个 glTF mesh（带材质）。"""
        verts, norms, idx = geo
        vflat = []
        for v in verts:
            vflat += [v[0], v[1], v[2]]
        nflat = []
        for n in norms:
            nflat += [n[0], n[1], n[2]]
        vbytes = struct.pack("<%df" % len(vflat), *vflat)
        nbytes = struct.pack("<%df" % len(nflat), *nflat)
        ibytes = struct.pack("<%dI" % len(idx), *idx)
        voff = len(self.buffers); self.buffers += vbytes
        noff = len(self.buffers); self.buffers += nbytes
        ioff = len(self.buffers); self.buffers += ibytes
        while len(self.buffers) % 4:
            self.buffers += b"\x00"
        self.views.append({"buffer": 0, "byteOffset": voff, "byteLength": len(vbytes), "target": 34962})
        self.views.append({"buffer": 0, "byteOffset": noff, "byteLength": len(nbytes), "target": 34962})
        self.views.append({"buffer": 0, "byteOffset": ioff, "byteLength": len(ibytes), "target": 34963})
        mins = [min(vflat[j::3]) for j in range(3)]
        maxs = [max(vflat[j::3]) for j in range(3)]
        a_v = len(self.accessors)
        self.accessors.append({"bufferView": len(self.views) - 3, "componentType": 5126,
                                "count": len(verts), "type": "VEC3", "min": mins, "max": maxs})
        a_n = len(self.accessors)
        self.accessors.append({"bufferView": len(self.views) - 2, "componentType": 5126,
                                "count": len(norms), "type": "VEC3"})
        a_i = len(self.accessors)
        self.accessors.append({"bufferView": len(self.views) - 1, "componentType": 5125,
                                "count": len(idx), "type": "SCALAR"})
        self.meshes.append({"name": name, "primitives": [{
            "attributes": {"POSITION": a_v, "NORMAL": a_n},
            "indices": a_i, "mode": 4, "material": material_index}]})
        return len(self.meshes) - 1

    def add_node(self, node):
        self.nodes.append(node)
        return len(self.nodes) - 1


def main():
    args = sys.argv[1:]
    meshes_dir = args[args.index("--meshes") + 1]
    poses_dir = args[args.index("--poses") + 1]
    out_path = args[args.index("--out") + 1]
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else 0
    scale = float(args[args.index("--scale") + 1]) if "--scale" in args else 0.001  # mm ⇒ m
    map_path = args[args.index("--map") + 1] if "--map" in args else None
    vmap = load_visual_map(map_path) if map_path else None

    files = sorted(f for f in os.listdir(poses_dir) if f.startswith("pose_") and f.endswith(".json"))
    if limit:
        files = files[:limit]
    if not files:
        print("✗ 位姿表目录里没有 pose_*.json")
        return 1
    poses = [json.load(open(os.path.join(poses_dir, f), encoding="utf-8")) for f in files]

    # ---- 成员表：位姿表里出现过的成员 + 其 STL ----
    member_ids = []
    for p in poses:
        for r in p["rows"]:
            if r["member_id"] not in member_ids:
                member_ids.append(r["member_id"])
    meshes = {}
    for mid in member_ids:
        stl = os.path.join(meshes_dir, mid + ".stl")
        if os.path.exists(stl):
            meshes[mid] = load_stl(stl)
    used = [m for m in member_ids if m in meshes]
    if not used:
        print("✗ 找不到成员 STL(%s)" % meshes_dir)
        return 1

    b = GLTFBuilder()
    # ---- 成员节点（先建 ⇒ 索引 0..N-1 ⇒ 动画通道的 node 下标不变）----
    detail_nodes = []
    for mid in used:
        verts, norms, idx = meshes[mid]
        # ★ 材质：成员的"主件"颜色 + 该件登记的 PBR（视觉层 ⇒ 不影响物理）。
        color, metallic, roughness = NEUTRAL_COLOR, NEUTRAL_PBR[0], NEUTRAL_PBR[1]
        if vmap:
            parts = vmap.parts_of_member(mid)
            if parts:
                c = vmap.color_of(parts[0]["part_id"])
                if c:
                    color = c
                metallic, roughness = vmap.pbr_of_part(parts[0]["part_id"])
        mat = b.material(mid, color, metallic, roughness)
        mi = b.add_mesh(mid, (verts, norms, idx), mat)
        node = b.add_node({"name": mid, "mesh": mi})
        # ★ 细节子几何：挂在宿主件下（宿主件 → 成员）⇒ 位置 = 件偏移 + 细节偏移。
        if vmap:
            for part in vmap.parts_of_member(mid):
                poff = part.get("offset") or [0, 0, 0]
                for d in vmap.details_of_part(part["part_id"]):
                    kind = d.get("kind")
                    if kind == "cylinder":
                        geo = cylinder_mesh(d.get("radius", 0.005), d.get("height", 0.01),
                                            d.get("axis", "z"))
                    elif kind == "box":
                        geo = box_mesh(d.get("size") or [0.01, 0.01, 0.01])
                    else:
                        continue
                    dc = d.get("color") or color
                    dm, dr = pbr_of(d.get("texture") or "none", "")
                    dmat = b.material(d.get("id", "detail"), dc, dm, dr)
                    dmi = b.add_mesh(d.get("id", "detail"), geo, dmat)
                    doff = d.get("offset") or [0, 0, 0]
                    tr = [(poff[k] + doff[k]) for k in range(3)]
                    dn = b.add_node({"name": d.get("id", "detail"), "mesh": dmi,
                                     "translation": tr})
                    detail_nodes.append((node, dn))

    # ---- 时间轴 ----
    times = [p.get("time_s", 0.0) for p in poses]
    tb = struct.pack("<%df" % len(times), *times)
    toff = len(b.buffers); b.buffers += tb
    while len(b.buffers) % 4:
        b.buffers += b"\x00"
    b.views.append({"buffer": 0, "byteOffset": toff, "byteLength": len(tb)})
    a_t = len(b.accessors)
    b.accessors.append({"bufferView": len(b.views) - 1, "componentType": 5126, "count": len(times),
                        "type": "SCALAR", "min": [min(times)], "max": [max(times)]})
    channels, samplers = [], []
    for ni, mid in enumerate(used):
        rows_by_pose = [{r["member_id"]: r for r in p["rows"]} for p in poses]
        trans, rots = [], []
        for rb in rows_by_pose:
            r = rb.get(mid)
            if not r:
                trans += [0, 0, 0]
                rots += [0, 0, 0, 1]
                continue
            wc = r["world_center_mm"]
            trans += [wc[0] * scale, wc[1] * scale, wc[2] * scale]
            rots += quat_from_deg(r.get("joint_axis", "z"), r.get("accumulated_rot_deg", 0.0))
        tbytes = struct.pack("<%df" % len(trans), *trans)
        rbytes = struct.pack("<%df" % len(rots), *rots)
        t_off = len(b.buffers); b.buffers += tbytes
        while len(b.buffers) % 4:
            b.buffers += b"\x00"
        r_off = len(b.buffers); b.buffers += rbytes
        while len(b.buffers) % 4:
            b.buffers += b"\x00"
        b.views.append({"buffer": 0, "byteOffset": t_off, "byteLength": len(tbytes)})
        b.views.append({"buffer": 0, "byteOffset": r_off, "byteLength": len(rbytes)})
        at = len(b.accessors)
        b.accessors.append({"bufferView": len(b.views) - 2, "componentType": 5126,
                            "count": len(poses), "type": "VEC3"})
        ar = len(b.accessors)
        b.accessors.append({"bufferView": len(b.views) - 1, "componentType": 5126,
                            "count": len(poses), "type": "VEC4"})
        s1 = len(samplers)
        samplers.append({"input": a_t, "output": at, "interpolation": "LINEAR"})
        channels.append({"sampler": s1, "target": {"node": ni, "path": "translation"}})
        s2 = len(samplers)
        samplers.append({"input": a_t, "output": ar, "interpolation": "LINEAR"})
        channels.append({"sampler": s2, "target": {"node": ni, "path": "rotation"}})

    # ★ 细节节点挂到宿主成员节点下（children）⇒ 场景根只放成员节点。
    for parent, child in detail_nodes:
        b.nodes[parent].setdefault("children", []).append(child)

    gltf = {
        "asset": {"version": "2.0", "generator": "simspace pose_glb (帧 ⇒ 关键帧动画)"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(used)))}],
        "nodes": b.nodes,
        "meshes": b.meshes,
        "accessors": b.accessors,
        "bufferViews": b.views,
        "buffers": [{"byteLength": len(b.buffers)}],
        "animations": [{"name": "run", "channels": channels, "samplers": samplers}],
        "materials": b.materials,
        "extras": {"source": "simspace-pose-set/1.0", "poses": len(poses),
                   "members": used,
                   "materials": len(b.materials), "detail_nodes": len(detail_nodes),
                   "visual_map": os.path.basename(map_path) if map_path else None,
                   "note": "节点变换 = 该帧的世界中心 + 累计角(与装配树同源)"},
    }
    # ---- 写 GLB ----
    jbytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(jbytes) % 4:
        jbytes += b" "
    binbytes = bytes(b.buffers)
    total = 12 + 8 + len(jbytes) + 8 + len(binbytes)
    with open(out_path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(jbytes), 0x4E4F534A))
        f.write(jbytes)
        f.write(struct.pack("<II", len(binbytes), 0x004E4942))
        f.write(binbytes)
    print("== GLB 关键帧动画 ==")
    print("  成员 %d 个 · 关键帧 %d 帧 · 时间 %.3f..%.3f s · 文件 %.1f MB"
          % (len(used), len(poses), min(times), max(times), os.path.getsize(out_path) / 1048576))
    if vmap:
        print("  材质 %d 份 · 细节子几何 %d 个（视觉层：颜色/PBR/细节，不进物理）"
              % (len(b.materials), len(detail_nodes)))
    print("  写出:" + out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
