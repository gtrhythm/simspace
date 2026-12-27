#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把交付物**一键同步**到外部目录，并生成**可核验的清单**。

> 交付目录：`/simspace-root/export/simspace-deliverables-20261127/`
> 之前是每轮手敲一串 `cp` ⇒ 容易漏、也没法核验。⇒ 本工具：
> ① 按固定映射表同步（工具源码 / 文档 / 四台的下单包 / 采购清单 / 制造信息）
> ② 生成 `MANIFEST.sha256`（逐文件哈希）⇒ 收件方可核验
> ③ 生成根 `README.md`（这个目录是什么、每块是什么、怎么核验、还差什么）
> ④ **逐文件比对**同步前后是否一致 ⇒ 不一致就报红（不许"看起来同步了"）

用法:
  python3 tools/package/sync_export.py [--export <目录>] [--check-only]
"""
import argparse
import hashlib
import os
import shutil
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
# ★ **软链接目标用「真仓」**(2026-12-19):农场 `/opt/simspace` 是**符号链接农场**,
#   宿主机(如 vscode 挂 `/data/wyc/for_docker/`)上**看不到** `/opt` ⇒ 绝对路径链接在那里必悬空。
#   ⇒ ⇒ 链接**相对**且指向真仓 ⇒ 只要「整棵 simspace-root 树在同一根下可见」就成立
#   (容器内 /simspace-root/… ⇒ 宿主上 /data/wyc/for_docker/simspace-root/… ⇒ 同构 ⇒ 相对路径照旧解析)。
TRUE_ROOT = os.environ.get("SIMSPACE_TRUE_ROOT", "/simspace-root/projects/simspace")
DEFAULT_EXPORT = "/simspace-root/export/simspace-deliverables-20261127"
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
# ★ 设备名从 tools/apps.json 读(配置数据)⇒ 新 app 入列只改那一处
sys.path.insert(0, os.path.join(ROOT, "tools"))
from app_registry import load_app_names
NAME = load_app_names(ROOT)


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def copy_tree(src, dst):
    """增量拷贝:只拷**内容不同**的文件(逐文件比哈希)⇒ 大目录(artifacts 446MB)不白搬。"""
    os.makedirs(dst, exist_ok=True)
    for dirpath, _dn, fn in os.walk(src):
        rel = os.path.relpath(dirpath, src)
        d = os.path.join(dst, rel) if rel != "." else dst
        os.makedirs(d, exist_ok=True)
        for f in fn:
            a = os.path.join(dirpath, f)
            b = os.path.join(d, f)
            try:
                if os.path.exists(b) and os.path.getsize(a) == os.path.getsize(b) and sha(a) == sha(b):
                    continue
            except OSError:
                pass
            shutil.copy2(a, b)


# ---- 软链接映射区(2026-12-19):把「能看的东西」用**软链接**指向真源 -------------
#
# ★ **为什么要软链接而不是拷贝**:产物是真源算出来的(会随总闸重跑变化)
#   ⇒ 拷一份就会**漂**(交付目录里的东西与真源不一致,而清单又不报错)
#   ⇒ ⇒ 软链接 ⇒ 交付目录里的东西**永远等于真源**⇒ 而且不占空间(artifacts 有 500 MB+)。
# ★ **清单口径**:软链接**不进** `MANIFEST.sha256`(那里面是逐文件内容哈希;
#   软链接的"内容"是链接文本,混进去会让 `sha256sum -c` 失真)
#   ⇒ ⇒ 单列 **`MANIFEST.links.txt`**(链接 → 目标 + 目标的**内容哈希**)⇒ 仍可核验。
# ★ **跨机器**:软链接指向本机绝对路径 ⇒ 整个目录拷到别的机器会**悬空**
#   ⇒ ⇒ 用 `--copy` 模式导出(实体拷贝,保持旧行为)。

VIEW_APPS = list(APPS)  # 与主清单同源(同一份数据)


def build_link_plan():
    """⇒ [(绝对源路径, 相对目标路径)] —— 只收**存在的**目标。"""
    plan = []

    def add(src_rel_true, dst_rel):
        """src_rel_true = 相对**真仓**的路径 ⇒ 解析成绝对路径(真仓根可 env 覆盖)。"""
        src_abs = os.path.join(TRUE_ROOT, src_rel_true)
        if os.path.exists(src_abs):
            plan.append((src_abs, dst_rel))

    # ① CAD:五档里的三个 STEP + 精确网格目录(逐文件)
    for app in VIEW_APPS:
        art = os.path.join(ROOT, "artifacts", app)
        for f in ("assembly.step", "assembly-tree.step", "assembly-exact.step",
                  "assembly-exact-v2.step"):
            add(os.path.join("artifacts", app, f), os.path.join("view", "cad", app, f))
        em = os.path.join(art, "exact-mesh")
        if os.path.isdir(em):
            for f in sorted(os.listdir(em)):
                add(os.path.join("artifacts", app, "exact-mesh", f),
                    os.path.join("view", "cad", app, "exact-mesh", f))
        md = os.path.join(art, "mesh")
        if os.path.isdir(md):
            for f in sorted(os.listdir(md)):
                add(os.path.join("artifacts", app, "mesh", f),
                    os.path.join("view", "meshes", app, f))
    # ② 渲染图
    for app in VIEW_APPS:
        for sub in ("render", "asset-render"):
            d = os.path.join(ROOT, "artifacts", app, sub)
            if os.path.isdir(d):
                for f in sorted(os.listdir(d)):
                    if f.endswith(".png"):
                        add(os.path.join("artifacts", app, sub, f),
                            os.path.join("view", "renders", app, sub, f))
        add(os.path.join("artifacts", app, "assembly.png"),
            os.path.join("view", "renders", app, "assembly.png"))
        add(os.path.join("artifacts", app, "assembly.preview.png"),
            os.path.join("view", "renders", app, "assembly.preview.png"))
    for extra in ("artifacts/show/hero_cinematic.png",):
        add(extra, os.path.join("view", "renders", "show", os.path.basename(extra)))
    g2 = os.path.join(ROOT, "artifacts", "g2")
    if os.path.isdir(g2):
        for f in sorted(os.listdir(g2)):
            if f.endswith(".png"):
                add(os.path.join("artifacts", "g2", f), os.path.join("view", "renders", "g2", f))
    # ③ 动态 CAD 动画(四台)
    for app in VIEW_APPS:
        add(os.path.join("apps", app, "run", "out", "dynamic-cad", "animation.glb"),
            os.path.join("view", "animations", app, "animation.glb"))
    # ④ 本轮的图
    fig = os.path.join(ROOT, "docs", "design", "figures")
    if os.path.isdir(fig):
        for f in sorted(os.listdir(fig)):
            add(os.path.join("docs", "design", "figures", f), os.path.join("view", "figures", f))
    # ④' 出图 + 变换视角视频(2026-12-19:用户要「导出一些图片 + 动态变换视角的视频」)
    #   ⇒ 走仓库已有的完整链路(机位表 ⇒ export_pose ⇒ cprime_raster)⇒ 自研光栅化器出的图
    # ④ 导出流水线的产物(唯一对象 → 全部格式)· 2026-12-23
    for app in VIEW_APPS:
        ex = os.path.join(ROOT, "artifacts", "exports", app)
        if not os.path.isdir(ex):
            continue
        for dirpath, _dn, files in os.walk(ex):
            for f in sorted(files):
                rel = os.path.relpath(os.path.join(dirpath, f), ex)
                if rel.startswith("."):
                    continue
                add(os.path.join("artifacts", "exports", app, rel),
                    os.path.join("view", "exports", app, rel))
    # ④-00 ★ **信息量账**:每台的四层信息量账 + 阈值 + 已登记缺口 ⇒ 随交付一起给
    _ib_src = os.path.join(ROOT, "artifacts", "audit", "information-budget", "budget.json")
    if os.path.exists(_ib_src):
        add(os.path.join("artifacts", "audit", "information-budget", "budget.json"),
            os.path.join("view", "xcheck", "information-budget.json"))
    for _app in VIEW_APPS:
        _ib = os.path.join(ROOT, "apps", _app, "catalog", "information-budget.json")
        if os.path.exists(_ib):
            add(os.path.join("apps", _app, "catalog", "information-budget.json"),
                os.path.join("view", "xcheck", _app, "information-budget.json"))
    # ④-0 ★ **renders/ 说明**:这里放的是 **2D 总装图(SVG→PNG)预览** ⇒ **信息量最低**
    #   ⇒ 2026-12-24 用户反馈「我咋看这里的图还是一个大方块」⇒ ⇒ 这里写清楚,并指向 3D 主视图
    try:
        _rm = ["# `view/renders/` 里是什么", "",
               "**这里是 2D 总装图的位图预览**(由 `media/assembly.svg` 经 cairosvg 渲染)⇒ ⇒",
               "**它不是 3D 渲染图** ⇒ ⇒ 所以看起来像「一个大方块」⇒ ⇒ **那是因为 2D 总装图投影",
               "把零件叠在一起**,而且机身(300 mm 外壳)占了大半 ⇒ ⇒ **不是渲染坏了**。", "",
               "## ★ 想看 3D(能看清机构)⇒ 去这两个地方", "",
               "| 你想看 | 路径 |", "|---|---|"]
        for _app in VIEW_APPS:
            _rm.append("| %s 的 3D 主视图 | [`../orbit/%s/shot_iso.png`](../orbit/%s/shot_iso.png) |" % (_app, _app, _app))
            _rm.append("| %s 的 CAD 对比图 | [`../xcheck/%s/exact_v2/compare_AB.png`](../xcheck/%s/exact_v2/compare_AB.png) |" % (_app, _app, _app))
        _rm += ["", "## 三个指标怎么读(ADR-0070 的门禁口径)", "",
                "- **可辨识色簇数**:画面里能区分出几个零件的颜色 ⇒ 越多越好",
                "- **画面占用率**:非背景像素占比 ⇒ 太低说明机器太小/没取好景",
                "- **单一颜色遮蔽率**:最大单色占比 ⇒ 太高说明「一个大方块」吃掉了画面", "",
                "实测:2D 总装图的主色遮蔽率 **74.6% / 79.1% / 77.5%**(coffee/lab/laser)⇒ ⇒",
                "而 3D 主视图是 **22.4% / 10.3% / 28.7%** ⇒ ⇒ **⇒ 这就是差别**。", ""]
        with open(os.path.join(ROOT, "artifacts", "audit", "renders-readme.md"), "w", encoding="utf-8") as _fh:
            _fh.write("\n".join(_rm) + "\n")
        add(os.path.join("artifacts", "audit", "renders-readme.md"),
            os.path.join("view", "renders", "README.md"))
    except Exception as _e:
        print("  ⇒ renders 说明生成失败(不判红):%s" % _e)
    # ④ 交叉核对产物(装配档 vs 渲染通道 · 多模态对比图)
    #    ★ 先写一份**自解释 README** ⇒ 打开这个目录就知道每张图是什么
    _xc_readme = os.path.join(ROOT, "artifacts", "audit", "assembly-vs-render", "README.md")
    _xc_md = """# 交叉核对产物(多模态逐产物核对)

**这是什么**:同一个对象导出的两套几何,用**同一渲染器 · 同一机位 · 同一光照**渲染后逐像素比对。
A 侧 = 渲染通道(规范几何基准 `assets/meshes/*.mesh.json` 原样渲染);
B 侧 = **从 CAD(STEP)读回并三角化**后再渲染 ⇒ ⇒ 「CAD 里的形状」与「渲染出来的形状」是否一致。

**怎么看**:`compare_AB.png` 从左到右三联:
| 格 | 内容 |
|---|---|
| A | 渲染通道(基准) |
| B | 从 CAD 读回后渲染 |
| \|A−B\| | 逐像素差(越黑越一致) |

**怎么读结论**:
· 零件轮廓**完全重合** ⇒ 位置/粒度/覆盖正确(这才是要判红的事)
· 大平面有差异 ⇒ 是**表面离散化差异**(网格基准的体素痕迹 vs 解析面),**不是几何错位**
· B 侧出现**纯黑/空洞** ⇒ 该件在 CAD 里缺了,或语义不同(如薄壳 vs 实心)⇒ ⇒ 看 `xcheck.json` 的 `matched`/`skipped`

**子目录**:
· `exact_v2/` = **精确档 v2**(丙路线 · 逐件从特征树重建解析 B-rep · 与对象层同源 · 位置差 0.00 mm)
· `exact_profile/` = 旧**精确档**(第二模型 · 成员包络 · 位置差 197 mm ⇒ 保留作对照)
· 顶层 = **对象层装配档**(从对象清单生成)
"""
    try:
        with open(_xc_readme, "w", encoding="utf-8") as _fh:
            _fh.write(_xc_md)
    except Exception:
        pass
    for app in VIEW_APPS:
        ax = os.path.join(ROOT, "artifacts", "audit", "assembly-vs-render", app)
        if not os.path.isdir(ax):
            continue
        for dirpath, _dn, files in os.walk(ax):
            for f in sorted(files):
                rel = os.path.relpath(os.path.join(dirpath, f), ax)
                add(os.path.join("artifacts", "audit", "assembly-vs-render", app, rel),
                    os.path.join("view", "xcheck", app, rel))
    # ★★ **图册索引**:把 view/ 下**每张图**列出来 + 一句话说清「看什么」
    #   ⇒ 用户不该靠猜目录(2026-12-24 用户反馈:「CAD 的对比图我没看见」)
    try:
        _lines = ["# 交付目录 · 图册索引", "",
                  "**这是给你看的入口。** 下面按目录列全部图,每张都写「看什么」。", ""]
        _want = {
            "xcheck": ("交叉核对三联图(A 渲染通道 | B 从 CAD 读回 | |A−B|)",
                       "★ **这是你要找的 CAD 对比图**。左=基准(网格),中=**CAD(STEP)读回后渲染**,右=逐像素差"),
            "renders": ("各台机器的渲染图", "直接从网格基准渲染 ⇒ **能看到体素三角面片痕迹**(这是基准本身的样子,不是 bug)"),
            "orbit": ("轨道动画序列帧", "同一台机器绕轴转的连续帧"),
            "orbit-fast": ("轨道动画(快速版)", "同上,帧率更高"),
            "figures": ("文档用图", "物理覆盖度 / 发射档剖面"),
            "cad": ("CAD 各档 STEP", "★ assembly-exact-v2.step = 与对象层同源;assembly-exact.step = ⚠ 第二模型"),
            "meshes": ("规范几何基准网格", "simspace-mesh/1.0 · 三角网格 · 单位 m · part-local"),
            "views": ("其它视图", ""),
            "animations": ("动画产物(gif/mp4)", ""),
            "exports": ("各台导出包", ""),
            "examples": ("示例", ""),
            "docs": ("随交付的文档", "先看 overview.md"),
        }
        _vdir = os.path.join(ROOT, "artifacts", "exports", "_delivery_view_index")
        for _d in sorted(os.listdir(_vdir)) if os.path.isdir(_vdir) else []:
            _pass
        # 扫已映射的 view 目录 ⇒ 列 png/gif
        _seen = {}
        for _dp, _dn, _fs in os.walk(os.path.join(ROOT, "artifacts", "audit")):
            for _f in sorted(_fs):
                if _f.lower().endswith((".png", ".gif", ".mp4")):
                    _rel = os.path.relpath(os.path.join(_dp, _f), os.path.join(ROOT, "artifacts", "audit"))
                    _seen.setdefault(_rel.split(os.sep)[0], []).append(_rel)
        _root = os.path.join(ROOT, "artifacts", "audit", "assembly-vs-render")
        for _app in sorted(os.listdir(_root)) if os.path.isdir(_root) else []:
            _ap = os.path.join(_root, _app)
            if not os.path.isdir(_ap):
                continue
            _rows = []
            for _dp, _dn, _fs in os.walk(_ap):
                for _f in sorted(_fs):
                    if _f.lower().endswith((".png", ".gif")):
                        _rows.append(os.path.relpath(os.path.join(_dp, _f), _ap))
            if not _rows:
                continue
            _lines += ["## 交叉核对 · %s" % _app, ""]
            for _r in sorted(_rows):
                _tag = ""
                if "exact_v2" in _r:
                    _tag = "**★ 精确档 v2(与对象层同源 · 位置差 0.00 mm)**"
                elif "exact_profile" in _r:
                    _tag = "旧精确档(⚠ 第二模型 · 成员包络 · 位置差 197 mm)"
                elif _r == "compare_AB.png":
                    _tag = "**对象层装配档**"
                _lines.append("- `xcheck/%s/%s` — %s" % (_app, _r, _tag))
            _lines.append("")
        _lines += ["## 各目录一览", "", "| 目录 | 内容 | 说明 |", "|---|---|---|"]
        for _k in ("xcheck", "renders", "orbit", "orbit-fast", "figures", "cad",
                   "meshes", "views", "animations", "exports", "docs"):
            _t, _n = _want.get(_k, ("", ""))
            _lines.append("| `view/%s/` | %s | %s |" % (_k, _t, _n))
        _lines += ["",
                   "## ★ 为什么会看到「一堆三角」",
                   "",
                   "- 渲染通道用的是**规范几何基准**(体素网格)⇒ 曲面天生由许多小平面拼成 ⇒ **看起来有三角面片**。",
                   "- **这不是缺陷,是基准本身的样子**;而 **CAD 读回那一张(B 侧)是解析面 ⇒ 平滑**。",
                   "- 对比图里**左=A(有三角)· 中=B(平滑)· 右=差异** ⇒ ⇒ **差异集中在平面着色,零件轮廓完全重合 ⇒ 不是几何错位**。",
                   ""]
        with open(os.path.join(ROOT, "artifacts", "audit", "delivery-view-index.md"),
                  "w", encoding="utf-8") as _fh:
            _fh.write("\n".join(_lines) + "\n")
    except Exception as _e:
        print("  ⇒ 图册索引生成失败(不判红):%s" % _e)
    # README 也映射进去(放在 view/xcheck/ 顶层)
    if os.path.exists(_xc_readme):
        add(os.path.join("artifacts", "audit", "assembly-vs-render", "README.md"),
            os.path.join("view", "xcheck", "README.md"))
    _vi = os.path.join(ROOT, "artifacts", "audit", "delivery-view-index.md")
    if os.path.exists(_vi):
        add(os.path.join("artifacts", "audit", "delivery-view-index.md"),
            os.path.join("view", "README.md"))
    for tier in ("orbit", "orbit-fast"):
        for app in VIEW_APPS:
            od = os.path.join(ROOT, "artifacts", "render", tier, app)
            if not os.path.isdir(od):
                continue
            for dirpath, _dn, files in os.walk(od):
                for f in sorted(files):
                    rel = os.path.relpath(os.path.join(dirpath, f), od)
                    if rel.startswith(".work"):
                        continue
                    add(os.path.join("artifacts", "render", tier, app, rel),
                        os.path.join("view", tier, app, rel))
    # ⑤ 可打开的界面
    add(os.path.join("viewer", "index.html"), os.path.join("view", "views", "simspace-runtime.html"))
    for f in ("style.css",):
        add(os.path.join("viewer", f), os.path.join("view", "views", f))
    fv = os.path.join(os.path.dirname(TRUE_ROOT), "framework-view", "index.html")
    if os.path.exists(fv):
        plan.append((fv, os.path.join("view", "views", "framework-view.html")))
    # ⑥ 关键文档
    for f in ("emission-profiles.md", "goal-ledger-3.md", "overview.md",
              "total-report-2026-12-24.md"):
        add(os.path.join("docs", "design", f), os.path.join("view", "docs", f))
    ml = os.path.join(ROOT, "docs", "design", "model-library")
    if os.path.isdir(ml):
        for f in sorted(os.listdir(ml)):
            if f.endswith(".md"):
                add(os.path.join("docs", "design", "model-library", f),
                    os.path.join("view", "docs", "model-library", f))
    # ⑦ 三个建模实例(空间定义 + 逐判据请求)
    cm = os.path.join(ROOT, "apps", "benchmark", "experiments", "contact-models")
    if os.path.isdir(cm):
        for f in sorted(os.listdir(cm)):
            if f.endswith(".json") or f.endswith(".md"):
                add(os.path.join("apps", "benchmark", "experiments", "contact-models", f),
                    os.path.join("view", "examples", "contact-models", f))
    # ⑦' ★ **飞行推进最小演示**(2026-12-27 · ADR-0075):aero.prop/aero.drive 入库后的
    #     **全库支撑**最小空间(链式组合:电机-桨积分出 ω ⇒ 桨推力)+ 两条可跑请求
    #     ⇒ ⇒ 收件人拿到的是「**能自己跑一遍**的新能力」,不只是文档。
    pr = os.path.join(ROOT, "apps", "benchmark", "experiments", "propulsion")
    if os.path.isdir(pr):
        for f in sorted(os.listdir(pr)):
            if f.endswith(".json") or f.endswith(".md"):
                add(os.path.join("apps", "benchmark", "experiments", "propulsion", f),
                    os.path.join("view", "examples", "propulsion", f))
    return plan


def make_link(src_abs, dst_abs):
    """建**相对**软链接(相对链接所在目录)⇒ 整棵树同构即可跨根解析(容器/宿主都行)。

    ★ 为什么用相对而不是绝对:宿主机(如 vscode 挂 `/data/wyc/for_docker/`)上**没有** `/opt`
      ⇒ 绝对路径链接在那里必悬空 ⇒ ⇒ 相对链接只依赖**目录层级**⇒ 容器内与宿主上都成立。
    """
    os.makedirs(os.path.dirname(dst_abs), exist_ok=True)
    rel = os.path.relpath(src_abs, os.path.dirname(dst_abs))
    if os.path.islink(dst_abs):
        try:
            if os.readlink(dst_abs) == rel and os.path.exists(dst_abs):
                return True
        except OSError:
            pass
        os.unlink(dst_abs)
    elif os.path.exists(dst_abs):
        return False          # 已有实体文件 ⇒ 不覆盖(不毁掉已拷的内容)
    try:
        os.symlink(rel, dst_abs)
        return True
    except OSError:
        return False


def build_plan():
    """⇒ [(源, 目标相对路径)]"""
    plan = []
    for f in sorted(os.listdir(os.path.join(ROOT, "tools", "package"))):
        if f.endswith(".py"):
            plan.append((os.path.join("tools", "package", f), os.path.join("tools-src", "package", f)))
    for f in ("check_selected_variant.py", "check_geometry_determinism.py",
              "check_physical_closure.py", "validate_external.py"):
        p = os.path.join(ROOT, "tools", "validate", f)
        if os.path.exists(p):
            plan.append((os.path.join("tools", "validate", f), os.path.join("tools-src", "validate", f)))
    for f in ("apply_fix.py", "loss_sensitivity.py", "fix_options.py", "budget.py"):
        p = os.path.join(ROOT, "apps", "telehand", "tools", f)
        if os.path.exists(p):
            plan.append((os.path.join("apps", "telehand", "tools", f), os.path.join("tools-src", f)))
    for f in ("build_process_cards.py", "check_process_cards.sh"):
        p = os.path.join(ROOT, "tools", "process-cards", f)
        if os.path.exists(p):
            plan.append((os.path.join("tools", "process-cards", f), os.path.join("tools-src", f)))
    for f in ("check_all.sh",):
        plan.append((os.path.join("tools", f), os.path.join("tools-src", f)))
    # ★ **动态 CAD 交付包**(2026-12-13):带材质/色彩/细节的动画 GLB + 多姿态 STEP + 渲染预览
    #   ⇒ 外部拿到的不只是"静态图纸",还有"**会动、带材质**"的可打开产物。
    #   ⇒ ★ **四台设备各一套**(2026-12-13):交付口径是"每台一套" ⇒ 只导 laser 不够
    #   ⇒ 按 app 分目录导出(dynamic-cad/<app>/…)⇒ 外部拿到的是四套,可逐台打开。
    for app in ("telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"):
        dcad = os.path.join(ROOT, "apps", app, "run", "out", "dynamic-cad")
        if not os.path.isdir(dcad):
            continue
        for root, _dirs, files in os.walk(dcad):
            for fn in sorted(files):
                src_abs = os.path.join(root, fn)
                src_rel = os.path.relpath(src_abs, ROOT)
                sub = os.path.relpath(src_abs, dcad)
                plan.append((src_rel, os.path.join("dynamic-cad", app, sub)))
    for f in ("m7-acceptance-report.md", "manufacturing-package-spec.md",
              "coffee-transmission-options.md", "README.md",
              # ★ 本轮的框架侧成果(标杆对拍/台账/公差累积/事件存储)也要进交付目录
              #   ⇒ 外部拿到的不只是"机器"，还有"我们凭什么这么算"。
              "benchmark-cases.md", "event-store.md", "tolerance-stackup.md",
              "goal-ledger-2.md", "goal-ledger-3.md", "framework-improvement-roadmap.md"):
        p = os.path.join(ROOT, "docs", "design", f)
        if os.path.exists(p):
            plan.append((os.path.join("docs", "design", f), os.path.join("docs-design", f)))
    bench_dir = os.path.join(ROOT, "docs", "design", "benchmarks")
    if os.path.isdir(bench_dir):
        for f in sorted(os.listdir(bench_dir)):
            if f.endswith(".md"):
                plan.append((os.path.join("docs", "design", "benchmarks", f),
                             os.path.join("docs-design", "benchmarks", f)))
    for f in sorted(os.listdir(os.path.join(ROOT, "docs", "design", "delivery"))):
        if f.endswith(".md"):
            plan.append((os.path.join("docs", "design", "delivery", f),
                         os.path.join("docs-design", "delivery", f)))
    for app in APPS:
        plan.append((os.path.join("apps", app, "manufacturing", "gaps.md"),
                     os.path.join("apps-manufacturing", app, "manufacturing", "gaps.md")))
        plan.append((os.path.join("apps", app, "manufacturing", "package.json"),
                     os.path.join("apps-manufacturing", app, "manufacturing", "package.json")))
        for f in ("selected_variant.json", "variant_usage.json", "part_members.json",
                  "parts-made.json", "parts-mechanics.json", "parts-standard.json", "parts-gauge.json"):
            p = os.path.join(ROOT, "apps", app, "catalog", f)
            if os.path.exists(p):
                plan.append((os.path.join("apps", app, "catalog", f),
                             os.path.join("apps-manufacturing", app, "catalog", f)))
        plan.append((os.path.join("artifacts", "order-packages", app),
                     os.path.join("order-packages", app)))
        plan.append((os.path.join("artifacts", "purchase-orders", app),
                     os.path.join("purchase-orders", app)))
    # 仿真产物/资产/渲染/登记表(交付里最"重"的一块 ⇒ 增量拷)
    for sub, dst in (("artifacts", "artifacts"), ("assets", "assets"),
                     ("renders", "renders"), ("registry", "registry")):
        p = os.path.join(ROOT, sub)
        if os.path.isdir(p):
            plan.append((sub, dst))
    # ★ **flap-plane**(第五台 app):扑翼轮式小车
    #   —— ★ **制造包已补齐**(65 行 package.json · 45 张工艺卡 · 45 张钣金 DXF · 逐件 make/buy 判定)
    #   ⇒ ⇒ **`apps-manufacturing/flap-plane/` 也自动带上**(上面的 app 循环按 manifest 走)
    #   —— ★★ **下单包已出**(2026-12-27):`artifacts/order-packages/flap-plane/` = 97 文件
    #      (45 张钣金 DXF + 45 张工艺卡 + BOM + 采购清单 + **真几何总装 STEP** + gaps.md
    #      + fidelity + CHECKSUMS + verify)⇒ 逐件哈希 45/45 一致 · 声明源 45/45 一致
    #      ⇒ O1–O7 全绿 ⇒ **第五台进入交付目录的 order-packages/**
    #      ⇒ ★ 仍缺的三件在包内如实登记:装配顺序 / 紧固件清单 / 爆炸图
    #   ⇒ ⇒ 单独一个区:设计真源 · 运行定义 · 运动期望(统一格式)· 期望表原文与口径对账 · 复跑脚本
    fp = os.path.join(ROOT, "apps", "flap-plane")
    if os.path.isdir(fp):
        for sub in ("assets", "catalog", "design", "docs", "manufacturing", "models",
                    "models-ext", "space", "tools"):
            p = os.path.join(fp, sub)
            if os.path.isdir(p):
                plan.append((os.path.join("apps", "flap-plane", sub),
                             os.path.join("apps-flap-plane", sub)))
        # ★ 证据(判据摘要 + 请求)—— **只带摘要与请求,不带 286 MB/条的全量信封**
        #   (全量信封在 .gitignore 里 ⇒ 不入库 ⇒ 交付目录也不带;重跑命令在 README)
        run_out = os.path.join(fp, "run", "out")
        if os.path.isdir(run_out):
            for f in sorted(os.listdir(run_out)):
                # ★ 装配请求 · 判据摘要 · **精简信封**(证据本体)· 全量信封哈希清单
                #   ⇒ 精简信封几 KB 到几百 KB ⇒ 值得进交付目录(收件人不用重跑就能看见证值)
                if (f.endswith(".request.json") or f == "results.json"
                        or f.endswith(".envelope.json") or f.endswith("-sha256s.txt")):
                    plan.append((os.path.join("apps", "flap-plane", "run", "out", f),
                                 os.path.join("apps-flap-plane", "run", "out", f)))
        if os.path.exists(os.path.join(fp, "README.md")):
            plan.append((os.path.join("apps", "flap-plane", "README.md"),
                         os.path.join("apps-flap-plane", "README.md")))
    return plan


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--export", default=DEFAULT_EXPORT)
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--copy", action="store_true",
                    help="实体拷贝模式(跨机器用);默认建**软链接**指向真源")
    args = ap.parse_args()
    EXP = args.export
    if not args.check_only:
        for d in ("tools-src/package", "tools-src/validate", "docs-design/delivery",
                  "apps-manufacturing", "order-packages", "purchase-orders",
                  "dynamic-cad", "dynamic-cad/telehand", "dynamic-cad/coffee-switch-actuator",
                  "dynamic-cad/lab-thermal", "dynamic-cad/laser-engraver"):
            os.makedirs(os.path.join(EXP, d), exist_ok=True)
    plan = build_plan()
    n_ok = n_bad = 0
    for src_rel, dst_rel in plan:
        src = os.path.join(ROOT, src_rel)
        dst = os.path.join(EXP, dst_rel)
        if not os.path.exists(src):
            continue
        if not args.check_only:
            if os.path.isdir(src):
                copy_tree(src, dst)
            else:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
        # 核验
        if os.path.isdir(src):
            same = os.path.isdir(dst)
            if same:
                for dirpath, _dn, fn in os.walk(src):
                    for f in fn:
                        a = os.path.join(dirpath, f)
                        b = a.replace(src, dst, 1)
                        if not os.path.exists(b) or sha(a) != sha(b):
                            same = False
                            break
        else:
            same = os.path.exists(dst) and sha(src) == sha(dst)
        if same:
            n_ok += 1
        else:
            n_bad += 1
            print("  ✗ %s ⇒ %s" % (src_rel, dst_rel))
    # ---- 软链接映射区 ----
    n_link = n_dangling = 0
    if not args.check_only and not args.copy:
        for src_abs, dst_rel in build_link_plan():
            if make_link(src_abs, os.path.join(EXP, dst_rel)):
                n_link += 1
    # ★ `--copy` 模式:把 view/ 下的**软链接实体化**(跨机器/异构结构时用)
    if args.copy and not args.check_only:
        vdir = os.path.join(EXP, "view")
        n_flat = 0
        for dirpath, _dn, fn in os.walk(vdir):
            for f in sorted(fn):
                p = os.path.join(dirpath, f)
                if not os.path.islink(p):
                    continue
                tgt = os.path.realpath(p)
                if not os.path.exists(tgt):
                    continue
                os.unlink(p)
                shutil.copy2(tgt, p)
                n_flat += 1
        print("实体化(拷贝模式)：%d 条链接已转为实体文件" % n_flat)
    # 悬空自检:链接在、目标不在 ⇒ 报红(不许"看起来同步了")
    for dirpath, _dn, fn in os.walk(os.path.join(EXP, "view")):
        for f in fn:
            p = os.path.join(dirpath, f)
            if not os.path.islink(p):
                continue
            if not os.path.exists(p):
                n_dangling += 1
                print("  ✗ 悬空软链接:%s ⇒ %s" % (os.path.relpath(p, EXP), os.readlink(p)))
            elif os.path.isabs(os.readlink(p)):
                n_dangling += 1
                print("  ✗ 绝对链接(宿主上必悬空):%s ⇒ %s" % (os.path.relpath(p, EXP), os.readlink(p)))
    # 清单 + 根 README
    if not args.check_only:
        rows = []
        for dirpath, _dn, fn in os.walk(EXP):
            for f in fn:
                p = os.path.join(dirpath, f)
                rel = os.path.relpath(p, EXP)
                if rel in ("MANIFEST.sha256",):
                    continue
                rows.append((rel, sha(p)))
        rows.sort()
        with open(os.path.join(EXP, "MANIFEST.sha256"), "w", encoding="utf-8") as fh:
            for rel, h in rows:
                fh.write("%s  %s\n" % (h, rel))
        # ★ 软链接**单列**一份清单(链接 → 目标 + 目标的内容哈希)⇒ 不与实体文件清单混
        lrows = []
        vdir = os.path.join(EXP, "view")
        if os.path.isdir(vdir):
            for dirpath, _dn, fn in os.walk(vdir):
                for f in sorted(fn):
                    p = os.path.join(dirpath, f)
                    if not os.path.islink(p):
                        continue
                    tgt = os.readlink(p)
                    h = sha(p) if os.path.exists(p) else "DANGLING"
                    lrows.append((os.path.relpath(p, EXP), tgt, h))
        lrows.sort()
        with open(os.path.join(EXP, "MANIFEST.links.txt"), "w", encoding="utf-8") as fh:
            fh.write("# 软链接清单(逐条:链接 → 目标 → 目标内容哈希)\n")
            fh.write("# ★ 软链接**不在** MANIFEST.sha256 里(那是实体文件的内容哈希)\n")
            for rel, tgt, h in lrows:
                fh.write("%s  ->  %s  [%s]\n" % (rel, tgt, h))
        L = ["# 交付目录 · simspace-deliverables", "",
             "%d 台设备（%s）的**可下单制造包**与配套源码。"
             % (len(APPS), " / ".join(NAME.get(a, a) for a in APPS)),
             "", "## 目录地图", "",
             "| 路径 | 是什么 |", "|---|---|",
             "| `order-packages/<app>/` | **下单包**：逐件 STL/DXF + BOM + 采购清单 + 工艺卡 + 装配速查 + `verify.json` 逐件哈希核验 |",
             "| `purchase-orders/<app>/` | 采购清单（逐件状态：可下单 / 缺什么） |",
             "| `apps-manufacturing/<app>/` | 制造信息（package.json / gaps.md / 目录快照） |",
             "| `apps-manufacturing/flap-plane/` | ★ **第五台 app：扑翼轮式小车**的制造信息（65 行 package.json · 45 张工艺卡 · 45 张钣金 DXF · 逐件 make/buy 判定）—— ★ **下单包已出**：`order-packages/flap-plane/`（45/45 逐件哈希一致 · O1–O7 全绿）；仍缺：装配顺序 / 紧固件清单 / 爆炸图（包内如实登记） |",
             "| `apps-manufacturing/<app>/catalog/part_members.json` | **件→装配成员归属表**（逐件一行 · `confirmed:true` 才生效） |",
             "| `apps-flap-plane/` | ★ **第五台 app：扑翼轮式小车**（能站地面的扑翼轮式模型）—— 设计真源 `design/` · 运行定义 `models/`（带内容哈希守卫）· **运动期望** `catalog/motion-expectations.json`（统一格式）· 期望表原文与口径对账 `docs/` · 视觉资产 `assets/`（19/65 件精确网格 + 46 件显式缺口，**不造假几何**）· 复跑脚本 `tools/` |",
             "| `docs-design/m7-acceptance-report.md` | **验收报告**（从产物生成，数字权威） |",
             "| `docs-design/delivery/current-state.md` | **续跑入口**：当前状态 · 待办 · 工具地图 · 纪律 |",
             "| `docs-design/manufacturing-package-spec.md` | 制造包规范与 M 链 |",
             "| `docs-design/benchmark-cases.md` + `docs-design/benchmarks/` | **标杆对拍对照表**：用业界权威值（KHK/JIS · THK/ISO 3408-3 · Springer · MDPI）给框架打靶 ⇒ 我们算什么、算得准不准、哪里不行 |",
             "| `docs-design/event-store.md` | **事件存储（列式）**：信封瘦身与事件流列式化的形状与实测 |",
             "| `docs-design/tolerance-stackup.md` | **公差累积（stack-up）**：机器级蒙特卡洛与数据缺口 |",
             "| `artifacts/delivery/<app>/` | **交付形态**：信封只留**判据与出处**（311 KB），事件流/执行顺序/帧外置成列式存储 + 指针可解析（P-D）|",
             "| `tools-src/` | 生成与校验这套东西的全部工具（可复跑） |",
             "| `dynamic-cad/<app>/` | **动态 CAD**：每台 `animation.glb`（能转视角·能播）+ `motion/pose_*.step`（CAD 互操作·逐姿态）+ `preview/frame_*.png`（看效果）|",
             "", "## 动态 CAD 怎么打开（三个文件各管一件事，别混着比）", "",
             "| 文件 | 是什么 | 用什么打开 | 能不能转视角 / 播动画 |",
             "|---|---|---|---|",
             "| `dynamic-cad/<app>/animation.glb` | glTF 关键帧动画：逐件 PBR 材质 + 颜色 + 细节子几何 | Blender / Windows 3D Viewer / 网页看图器 | ✅ 能自由轨道旋转；**只有 laser-engraver 是真在动**（5 关键帧 / 60 s） |",
             "| `dynamic-cad/<app>/motion/pose_*.step` | 逐姿态装配 STEP（AP214 · 带 `COLOUR_RGB` 颜色 + 装配层级） | SolidWorks / Fusion 360 / FreeCAD / Rhino | ❌ CAD 软件不播动画（一个位姿一个文件）|",
             "| `dynamic-cad/<app>/preview/frame_*.png` | 渲染器出的真实帧（程序化木纹/拉丝/冲孔/螺纹上屏） | 看图器 | — |",
             "",
             "★ **三条常见误解（2026-12-14 实测）**：",
             "",
             "1. **预览 PNG 不是从 CAD 文件渲染出来的** ⇒ 它是渲染器 `cprime_raster` **另跑一次内核**画的"
             "（同空间 / 同视觉映射表 / 同确定性种子 ⇒ 可对齐，但**不是同一份信封**）⇒ **不能拿它判断 CAD 对不对**。",
             "2. **`animation.glb` 也不是从 STEP 转出来的** ⇒ 它由 `pose_glb.py` 从**同一套网格 + 位姿表**独立生成"
             "⇒ 几何与位姿同源，但**渲染路径不同**（GLB 带 PBR 与细节；STEP 只有几何 + 颜色）。",
             "3. **四台里只有 laser-engraver 的几何在动** ⇒ lab-thermal 的「动」是**状态量**（热/流/力，逐帧在 `manifest.json` 的 state 表里）；"
             "telehand 基线工况 20 步内 418 个量全不变；coffee 是**外部闭式算式**（无逐帧演化）"
             "⇒ 每个包的 `manifest.json` 里 `motion.expected` + `motion.why` 都逐字写明了原因。",
             "", "## 怎么核验", "",
             "```bash",
             "cd " + EXP,
             "sha256sum -c MANIFEST.sha256      # 逐文件核验",
             "python3 tools-src/package/sync_export.py --check-only   # 与真源比对",
             "```",
             "", "## 还差什么（诚实边界）", "",
             "见 `docs-design/delivery/current-state.md` 与各台 `apps-manufacturing/<app>/manufacturing/gaps.md`。",
             "**未完成的是人的动作**（选型 / 签字 / 采购数据 / 实物实测），不是机器缺口。", ""]
        # ★ `view/` 软链接区说明(按**行内容**定位插入 ⇒ 不依赖缩进)
        view_rows = [
            "| **`view/`** | ★ **软链接映射区(2026-12-19)**:把「**能看的东西**」用软链接指向真源 ⇒ 产物更新自动可见 ⇒ 不占空间 ⇒ 逐条核验见 `MANIFEST.links.txt` |",
        ]
        view_section = [
            "", "## ★ `view/` 怎么看(软链接区,2026-12-19)", "",
            "| 子目录 | 里面是什么 | 打开方式 |",
            "|---|---|---|",
            "| `view/cad/<app>/` | **五档 CAD**:`assembly.step`(带名带色总装图)· `assembly-tree.step`(装配层级)· `assembly-exact.step`(**真圆柱面/圆角面**的解析几何)· `exact-mesh/`(精确网格孪生) | SolidWorks / Fusion 360 / FreeCAD / Rhino |",
            "| `view/meshes/<app>/` | 面片档逐件 STL | CAD / 网格工具 |",
            "| `view/renders/<app>/` | 渲染图(总装图 + 帧) | 看图器 |",
            "| `view/animations/<app>/animation.glb` | **动态 CAD 动画**(能转视角·能播) | Blender / Windows 3D Viewer |",
            "| `view/figures/` | 本轮成果图(发射档产物对比 · 物理覆盖度) | 看图器 |",
            "| `view/xcheck/<app>/` | ★ **交叉核对产物**:装配档 ⇄ 渲染通道 **同一渲染器·同一机位·同一光照**只换几何 ⇒ `compare_AB.png`(A | B | 差异图)· `xcheck.json`(件集合/位置/三角面/像素四层数字) | 看图器 |",
            "| `view/exports/<app>/` | ★ **「唯一对象 → 全部产物」的导出流水线**:每个零件的 `cad/*.step`+`*.stl` · `render/*.png` · `2d/*.svg`(三视图)· `drawing/*.svg`(带标注)· `manual/*.md`(说明书骨架) | CAD / 看图器 / 文本编辑器 |",
            "| `view/orbit/<app>/` | ★ **出图 + 变换视角视频**(成品档 960×720 · 72 帧 · 6 s):`shot_*.png`(机位成品图 + 远景版)· `frames/`(环绕逐帧)· **`orbit.gif`**(VSCode 里直接看这个)· `orbit.mp4`(给外部播放器) | 看图器 / 视频播放器 |",
            "| `view/orbit-fast/<app>/` | 同一环绕的**快速档**(640×480 · 24 帧 · 3 s)⇒ 生成更快、文件更小 | 同上 |",
            "| `view/views/` | 可直接打开的界面(仿真运行时 / 框架协调机制交互图) | 浏览器 |",
            "| `view/docs/` | 关键文档(发射档现状 · 分段抽象准则 · 框架不足清单 · 台账) | 文本编辑器 |",
            "| `view/examples/contact-models/` | 三个建模实例(螺丝螺母 · 人形海绵 · 磨损副)的空间定义与逐判据请求 | 文本编辑器 / 内核跑 |",
            "| `view/examples/propulsion/` | ★ **飞行推进最小演示**(2026-12-27 · ADR-0075):`aero.prop`/`aero.drive` 入库后的**全库支撑**最小空间(电机-桨积分出 ω ⇒ 桨推力)+ 两条可跑请求 ⇒ 收件人可自己跑一遍 | 文本编辑器 / 内核跑 |",
            "",
            "> ★ **软链接是「相对」的**(例 `../../../../projects/simspace/docs/design/overview.md`)⇒",
            "> ⇒ 它只依赖**目录层级**⇒ **整棵 `simspace-root` 树在同一根下可见**就成立:",
            "> 容器内 `/simspace-root/export/…` ⇒ 宿主(如 vscode 挂 `/data/wyc/for_docker/`)上",
            "> `/data/wyc/for_docker/simspace-root/export/…` ⇒ **同一个相对路径照旧解析** ⇒ 不会悬空。",
            "> ⇒ 若目录结构**不同构**(或要拷到不相关的机器)⇒ 用 `python3 tools-src/package/sync_export.py --copy`",
            "> (把 view/ 也**实体化**)⇒ 唯一代价:产物更新后要重跑一次。",
            "> ⇒ 逐条核验:`cat MANIFEST.links.txt`(链接 → 目标 → 目标内容哈希)。",
        ]
        for i, line in enumerate(L):
            if line.startswith("| `tools-src/`"):
                L[i:i] = view_rows
                L[i + len(view_rows):i + len(view_rows)] = []
                break
        for i, line in enumerate(L):
            if line.startswith("## 怎么核验"):
                L[i:i] = view_section
                break
        with open(os.path.join(EXP, "README.md"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(L))
    print("导出目录 %s：一致 %d · 不一致 %d" % (EXP, n_ok, n_bad))
    if not args.check_only:
        print("软链接映射：%d 条%s" % (n_link, "" if n_dangling == 0 else " · 悬空 %d 条" % n_dangling))
    return 0 if n_bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
