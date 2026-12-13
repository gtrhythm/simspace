#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**L3 接触交叉核对 E3'** —— 内核算出来的接触结果，必须与**按权威公式手算**的结果一致。

★ **为什么要有**：L3 接触链是三段：
  ① **权威**（MDPI 开放论文 + AmesWeb ⇒ `kernel-rs/src/hertz.rs` 的 7 条单元测试把公式钉在权威上）；
  ② **内核**（`le.hertz_contact@1.0` 扩展 ⇒ 运行期算出来的 `probes.contacts`）；
  ③ **本检查**：用**空间真源里声明的接触输入**在 Python 侧重算一遍 ⇒ 与内核结果**逐位比对**。
  ⇒ 三段串起来 ⇒ 「信封里那个 450 MPa」既不是"看起来对"，也不是"某篇文献说的"，而是**算出来对**。

★ **口径**：本检查只判**一致性与可复算**；不判"支架会不会压溃"
  （模型把脚×台面当作**圆角线接触** ⇒ 真实平底脚掌是面接触 ⇒ 该值是**上界性质的模型值**，已登记为限制）。

用法: python3 tools/validate/check_l3_contact.py [--space <空间定义>] [--envelope <run 信封>]
退出码: 0 一致 · 1 不一致/缺证据
"""
import json
import math
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
DEFAULT_SPACE = os.path.join(ROOT, "apps/laser-engraver/space/le-engraver.json")
DEFAULT_ENV = os.path.join(ROOT, "apps/laser-engraver/run/out/contact.envelope.json")
G = 9.806_65


def attr(member, name):
    a = (member.get("attrs") or {}).get(name)
    if not a:
        return None
    return a.get("value")


def hertz(force, length, curv_a, curv_b, e_a, nu_a, e_b, nu_b):
    """Hertz 线接触（口径与 kernel-rs/src/hertz.rs **逐字一致**：外切 1/R'=κ_a+κ_b；A=2b·L）。"""
    curv = curv_a + curv_b
    r_prime = 1.0 / curv
    e_prime = 1.0 / ((1.0 - nu_a ** 2) / e_a + (1.0 - nu_b ** 2) / e_b)
    b = math.sqrt(4.0 * force * abs(r_prime) / (math.pi * length * e_prime))
    p_max = 2.0 * force / (math.pi * b * length)
    return {"relative_radius": r_prime, "reduced_modulus": e_prime,
            "contact_half_width": b, "contact_width": 2.0 * b,
            "contact_area": 2.0 * b * length, "p_max": p_max}


def main():
    args = sys.argv[1:]
    space_path = args[args.index("--space") + 1] if "--space" in args else DEFAULT_SPACE
    env_path = args[args.index("--envelope") + 1] if "--envelope" in args else DEFAULT_ENV

    print("== L3 接触 · 内核结果 vs 按权威公式手算 ==")
    space = json.load(open(space_path, encoding="utf-8"))
    members = {m["id"]: m for m in space.get("members", [])}
    frame, bench = members.get("frame"), members.get("bench")
    if frame is None or bench is None:
        print("      ✗ 空间里没有 frame/bench ⇒ 这台机没有支撑接触")
        return 1

    # ---- 从真源取接触输入（与内核的读集同名字段）----
    mass = attr(frame, "mass")
    foot_length = attr(frame, "foot_length")
    foot_radius = attr(frame, "foot_edge_radius")
    frame_modulus = attr(frame, "frame_modulus")
    frame_poisson = attr(frame, "frame_poisson")
    top_modulus = attr(bench, "top_modulus")
    top_poisson = attr(bench, "top_poisson")
    need = {
        "mass": mass, "foot_length": foot_length, "foot_edge_radius": foot_radius,
        "frame_modulus": frame_modulus, "frame_poisson": frame_poisson,
        "top_modulus": top_modulus, "top_poisson": top_poisson,
    }
    missing = [k for k, v in need.items() if v is None]
    if missing:
        print("      ✗ 真源里缺接触输入:%s ⇒ 空间没把 L3 接触声明全" % ", ".join(missing))
        return 1

    want = hertz(mass * G, foot_length, 1.0 / foot_radius, 0.0,
                 frame_modulus, frame_poisson, top_modulus, top_poisson)

    # ---- 内核算出来的（信封里的）----
    env = json.load(open(env_path, encoding="utf-8"))
    contacts = ((env.get("probes") or {}).get("contacts") or {}).get("pairs") or []
    hit = None
    for entry in contacts:
        pair = entry.get("pair") or []
        if len(pair) == 2 and set(pair) == {"bench", "frame"}:
            hit = entry
            break
    if hit is None:
        print("      ✗ 信封里没有 (bench,frame) 的接触证据 ⇒ L3 接触没跑(或没进 probes)")
        return 1
    if hit.get("unresolved"):
        print("      ✗ (bench,frame) 的接触是 **unresolved** ⇒ 算不出来(不能当结论)")
        return 1
    got = hit.get("point") or {}

    bad = 0
    for key in ("relative_radius", "reduced_modulus", "contact_half_width",
                "contact_width", "contact_area", "p_max"):
        if key not in got:
            print("      ✗ 内核结果里缺 %s" % key)
            bad += 1
            continue
        a, b = float(want[key]), float(got[key])
        rel = abs(a - b) / max(1e-30, abs(a))
        if rel > 1e-9:
            print("      ✗ %s: 手算 %.9g vs 内核 %.9g (相对差 %.3g > 1e-9)" % (key, a, b, rel))
            bad += 1
        else:
            print("      ✓ %s: 手算 %.9g == 内核 %.9g" % (key, a, b))
    print("      · 法向力 %.3f N(= 机架自重 %.3f kg × g) · 接触长度 %.4g m · 脚棱 R %.4g m"
          % (mass * G, mass, foot_length, foot_radius))

    # ---- 第四段：**判据见证**读到的必须是同一个数（状态量 ⇒ 判据读得到） ----
    records = env.get("records") or []
    witness = None
    for record in records:
        text = json.dumps(record, ensure_ascii=False)
        if "contact_p_max" in text:
            witness = record
            break
    if witness is None:
        print("      · (本信封没有判据接触压力 ⇒ 跳过『判据见证』这一段；"
              "跑 `run.sh contact` 可看到)")
    else:
        # 见证是嵌套对象:{quantity, value, threshold, margin, …}
        w = witness.get("witness") if isinstance(witness.get("witness"), dict) else witness
        found = w.get("value") if isinstance(w, dict) else None
        found = float(found) if isinstance(found, (int, float)) else None
        if found is None:
            print("      ✗ 判据见证里读不到 contact_p_max 的值")
            bad += 1
        else:
            want_p = want["p_max"]
            rel = abs(found - want_p) / max(1e-30, abs(want_p))
            if rel > 1e-9:
                print("      ✗ 判据见证 %g != 手算 %g (相对差 %.3g > 1e-9)" % (found, want_p, rel))
                bad += 1
            else:
                print("      ✓ 判据见证读到 contact_p_max=%g（与手算逐位一致 ⇒ 状态量真的到了判据手里）" % found)
    print("\n结果:%s" % ("全绿(内核结果 == 按权威公式手算)" if bad == 0 else "%d 项红" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
