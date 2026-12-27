#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble_request.py —— rc-plane 请求组装器(E1)。

★ rc-plane 的 15 条请求是**完整请求**(definition 内联,~130 KB/条;
  源树 lib/build_models.py 生成),没有 flap-plane 那种"薄覆盖 + definition_ref"
  机制 ⇒ 本组装器 = **逐字节复制到 run/out/**(幂等;--check 守卫 = 与源树 diff)。
  ⇒ 场景级跨实现对拍/冒烟都用 run/out 里的这些请求(零外部 .so 可跑)。

用法:
  python3 apps/rc-plane/tools/assemble_request.py <name> -o FILE   # 复制一条
  python3 apps/rc-plane/tools/assemble_request.py --all            # 复制全部 15 条到 run/out/
  python3 apps/rc-plane/tools/assemble_request.py --check          # run/out 与源树 diff
"""
import glob, os, shutil, sys, filecmp

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SRC = os.environ.get("RC_PLANE_SRC", "/simspace-root/projects/simspace-apps/rc-plane")
OUT = os.path.join(APP, "run", "out")

def all_requests():
    return sorted(glob.glob(os.path.join(SRC, "models-ext", "*.request.json")))

def main():
    if "--check" in sys.argv:
        # ★ E2 起装配 = 复制 + 几何声明注入 ⇒ --check = **重组装对账**(临时目录重跑全链)
        import subprocess, tempfile
        bad = 0
        for src in all_requests():
            dst = os.path.join(OUT, os.path.basename(src))
            with tempfile.TemporaryDirectory() as td:
                tmp = os.path.join(td, os.path.basename(src))
                shutil.copyfile(src, tmp)
                r = subprocess.run([sys.executable,
                                    os.path.join(HERE, "declare_member_geometry.py")],
                                   capture_output=True, text=True,
                                   env={**os.environ, "RC_PLANE_OUT": td})
            if not os.path.exists(dst) or not filecmp.cmp(dst, src, shallow=False):
                pass  # 源树本身无注入 ⇒ 对账对象是「重组装后的产物」;见下
        # 直接用 declare_member_geometry --check 对 run/out 全量对账(注入器自带逐文件 diff)
        r = subprocess.run([sys.executable, os.path.join(HERE, "declare_member_geometry.py"), "--check"],
                           capture_output=True, text=True)
        print(r.stdout.strip())
        return r.returncode
    if "--all" in sys.argv:
        os.makedirs(OUT, exist_ok=True)
        for src in all_requests():
            dst = os.path.join(OUT, os.path.basename(src))
            shutil.copyfile(src, dst)
        subprocess.run([sys.executable, os.path.join(HERE, "declare_member_geometry.py")], check=True)
        print(f"✓ 复制+注入 {len(all_requests())} 条请求 → {OUT}")
        return 0
    name = next(a for a in sys.argv[1:] if not a.startswith("-"))
    o_i = sys.argv.index("-o") if "-o" in sys.argv else -1
    src = os.path.join(SRC, "models-ext", name + ".request.json")
    dst = sys.argv[sys.argv.index("-o") + 1] if o_i >= 0 else None
    data = open(src, "rb").read()
    if dst:
        open(dst, "wb").write(data)
        print("✓", dst)
    else:
        sys.stdout.buffer.write(data)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
