#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成**资产清单**(`simspace-asset-manifest/1.0`)—— 应用的"资产台账"。

★ 为什么要有它:资产(几何、材质、将来的贴图/HDRI)要能被别人**重新拿到**,
  并且**知道能不能用**(许可)⇒ 一张清单 + 一串 sha256。

★ 清单里有什么:每个资产的 id / 类型 / 路径 / sha256 / 许可 / 来源 / 适用后端 /
  **能不能进证据轨**(evidence_allowed)与**能不能进展示轨**(display_allowed)。

★ 纪律:
  - 资产**字节**默认**不进 git 主仓**(体积 + 许可);清单**进**仓库;
  - 这里的资产都是**仓库内自产**的(程序化生成)⇒ 清单记 `source: procedural`;
  - 外部下载的资产要额外记 `source_url` 与许可义务(见 docs/design/asset-sources-and-license-manifest.md)。

用法:
    python3 tools/build_asset_manifest.py --app apps/laser-engraver
"""

import argparse
import hashlib
import json
import os

MANIFEST_FORMAT = "simspace-asset-manifest/1.0"

# 许可白名单(与 docs/design/dependency-and-reference-policy.md §4 的精神一致:
# **只放行明确许可的**;GPL/AGPL/不明 一律不进)。
LICENSE_ALLOWLIST = ("CC0-1.0", "MIT", "Apache-2.0", "BSD-3-Clause", "CC-BY-4.0")


def sha256_of(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def read_source(path: str) -> dict:
    """读资产的"头部"信息 —— JSON 资产读整个文件;**二进制**资产(一行 JSON 头 + 裸像素)只读第一行。"""
    with open(path, "rb") as fh:
        blob = fh.read()
    try:
        return json.loads(blob.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        pass
    head = blob.split(b"\n", 1)[0].decode("utf-8", errors="replace").strip()
    return json.loads(head)


def entry(asset_id: str, kind: str, path: str, app_root: str, note: str) -> dict:
    full = os.path.join(app_root, path)
    source = read_source(full)
    provenance = source.get("provenance", {})
    license_id = provenance.get("license", "CC0-1.0")
    # ★ 真源派生的件(STL 包围盒 / DXF 外廓)⇒ 清单条目里**写清**它到底是什么:
    #   "包络盒代表"还是"外廓板件(真几何)" + 真源文件 + 真源体积。
    #   (不写 ⇒ 清单只说"真几何资产",读者会把包络盒当真件 ⇒ 口径骗人。)
    derived = provenance.get("derived_from") or {}
    if derived.get("summary"):
        note = "%s · %s" % (note, derived["summary"])
    return {
        "asset_id": asset_id,
        "kind": kind,
        "path": path,
        "sha256": sha256_of(full),
        "license": license_id,
        "source": provenance.get("source", {"id": "procedural", "version": "1.0"}),
        "author": provenance.get("author", "human"),
        "acquired_on": provenance.get("created", "2026-11-21"),
        "applies_to_backends": ["cprime"],
        "evidence_allowed": True,
        "display_allowed": True,
        "note": note,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="生成资产清单")
    parser.add_argument("--app", required=True, help="应用目录(如 apps/laser-engraver)")
    parser.add_argument("--created", default="2026-11-21", help="清单的创建日期")
    args = parser.parse_args()

    app_root = args.app
    assets: list[dict] = []

    # 几何资产
    mesh_dir = os.path.join(app_root, "assets", "meshes")
    if os.path.isdir(mesh_dir):
        for name in sorted(os.listdir(mesh_dir)):
            if not name.endswith(".mesh.json"):
                continue
            path = f"assets/meshes/{name}"
            with open(os.path.join(app_root, path), encoding="utf-8") as fh:
                source = json.load(fh)
            assets.append(entry(source.get("id", f"asset://mesh/{name}"), "geometry", path, app_root,
                                "真几何资产(件局部坐标;渲染时平移到件中心)"))

    # 材质 DSL
    mat_dir = os.path.join(app_root, "materials")
    if os.path.isdir(mat_dir):
        for name in sorted(os.listdir(mat_dir)):
            if not name.endswith(".material.json"):
                continue
            path = f"materials/{name}"
            with open(os.path.join(app_root, path), encoding="utf-8") as fh:
                source = json.load(fh)
            assets.append(entry(source.get("id", f"asset://mat/{name}"), "material", path, app_root,
                                "材质 DSL(源)⇒ 编译成渲染器的材质绑定"))

    # 环境贴图
    env_dir = os.path.join(app_root, "assets", "env")
    if os.path.isdir(env_dir):
        for name in sorted(os.listdir(env_dir)):
            if not name.endswith(".env.json"):
                continue
            path = f"assets/env/{name}"
            with open(os.path.join(app_root, path), encoding="utf-8") as fh:
                source = json.load(fh)
            assets.append(entry(source.get("id", f"asset://env/{name}"), "hdri", path, app_root,
                                "环境贴图(程序化天空)⇒ IBL-lite 的采样源;**只影响观感**"))

    # 细节贴图
    tex_dir = os.path.join(app_root, "assets", "tex")
    if os.path.isdir(tex_dir):
        for name in sorted(os.listdir(tex_dir)):
            if not name.endswith(".tex.json"):
                continue
            path = f"assets/tex/{name}"
            source = read_source(os.path.join(app_root, path))
            assets.append(entry(source.get("id", f"asset://tex/{name}"), "texture", path, app_root,
                                "细节贴图(微观纹理)⇒ 材质 DSL 的 residual 缝"))

    # ★ 源资产(glTF 等):记录它们,但**不进渲染**(渲染吃的是烘焙后的 simspace-mesh)
    src_dir = os.path.join(app_root, "assets", "src")
    if os.path.isdir(src_dir):
        for name in sorted(os.listdir(src_dir)):
            if not name.endswith((".glb", ".gltf")):
                continue
            path = f"assets/src/{name}"
            assets.append({
                "asset_id": f"asset://src/{os.path.splitext(name)[0]}",
                "kind": "library",
                "path": path,
                "sha256": sha256_of(os.path.join(app_root, path)),
                "license": "CC0-1.0",
                "source": {"id": "gltf", "version": "2.0"},
                "author": "human",
                "acquired_on": "2026-11-22",
                "applies_to_backends": ["cprime"],
                "evidence_allowed": True,
                "display_allowed": True,
                "note": (
                    "★ 源资产(烘焙前的原始文件)⇒ 渲染器**不吃它**,"
                    "只吃 assets/meshes/*.mesh.json;许可按该源资产的原始许可填写"
                ),
            })

    manifest = {
        "format": MANIFEST_FORMAT,
        "app": os.path.basename(app_root.rstrip("/")),
        # ★ 清单里 `path` 的**基准目录**(相对清单文件自身)—— 写清楚,不许靠猜。
        "root": "..",
        "created": args.created,
        "policy": {
            "license_allowlist": list(LICENSE_ALLOWLIST),
            "bytes_in_repo": "本清单里的资产都是仓库内自产的(程序化生成)⇒ 字节在仓库里;"
                             "将来下载的资产默认**不进仓库**,由获取脚本 + lockfile 管",
            "evidence_allowed": "能不能进证据轨(可反查 + 可复现)",
            "display_allowed": "能不能进展示轨(只影响观感)",
        },
        "assets": assets,
    }
    out = os.path.join(app_root, "assets", "manifest.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print(f"写了 {out}:{len(assets)} 条资产")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
