#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**丝杠传动进给误差 · 工具层参考实现**(tools-layer reference implementation)。

★ **这是什么**:把「激光雕刻机 `screw` 变体」的丝杠/导轨误差项按**公式**算出来的一份
  **参考实现**,供 `tools/validate/benchmark_screw.py` 与权威厂商表**逐项对拍**。

★ **这不是 Rust 内核**:本文件**不参与运行期**,**不定义语义**,只是把
  `kernel-rs/src/le_v1.rs` 里 §「第四步:各误差项 / 第五步:实际位置」的公式用 Python
  复写一遍,便于**逐项对拍**。内核仍然是唯一的语义来源,本文件只是它的**影子**。
  (仓库规则:`tools/` 放的是测量/回归脚本,不是第二个内核实现 ⇒ 豁免。)

★ **Rust 内核今天到底覆盖了 screw 变体的哪些东西**(实测自 `kernel-rs/src/le_v1.rs`):
  - 读:`lead` `steps_per_rev` `microsteps` `backlash` `pitch_err_ppm` `thermal_coeff`
    `axial_compliance` `cut_force` `holding_torque` `travel` `tilt_coupling` + 标定量
    (`cal_corr` `cal_dist` `cal_interval` `cal_temp` `cal_temp_delta`)+ 相机观测。
  - 写:`pos_act` `pos_prev` `backlash_err` `pitch_err` `thermal_err` `defl_err`
    `lost_err` `tilt_err` `err_total` `err_abs` + 标定状态。
  - 算的运动分辨率:`q = lead / (steps_per_rev · microsteps)`。
  - 各误差项(**逐字对齐内核**):
      `pitch_err   = pitch_err_ppm · 1e-6 · pos_drive`
      `thermal_err = thermal_coeff · (head_temp − ambient) · pos_drive`
      `defl_err    = axial_compliance · cut_force`
      `backlash_err` = 方向性失动量(换向时重新张开,随行程消耗)
      `lost_err`  = 所需力矩 > 保持力矩时的失步(每子步丢一个步距 `q`)
      `pos_act = pos_drive − backlash_err − pitch_err − thermal_err − defl_err + lost_err`
  - ★ **内核目前不覆盖的**:① **不判定 ISO 3408-3 精度等级**(不查 C3/C5/C7 表);
    ② **不判定螺母轴向间隙等级**(G0/GT/G1/G2/G3);③ **不做「导程误差随行程累积」的
    标定以外的自学习**(只有按 `cal_interval`/`cal_temp_delta` 触发的整体校正量);
    ④ **不判定丢步是否发生**(只按力矩与保持力矩比较);⑤ 丝杠**导程精度等级本身**
    (`pitch_err_ppm` 是**给定的模型参数**,不是内核从任何标准表里查出来的)。

★ **「我们算的」这一侧的数据来源**(全部取自仓库真源,**不编数**):
  - `apps/laser-engraver/space/le-engraver.json` —— 空间真源(`member.attrs`)
  - `apps/laser-engraver/variants/screw.json`  —— `screw` 变体覆盖项
  - `apps/laser-engraver/catalog/parts.json`   —— 目录零件(丝杠/螺母规格)

用法:
    python3 tools/screw_feed.py            # 打印机器的真实丝杠参数与各误差项
"""
import json
import os
import sys

# ★ 空间真源文件**从清单读**(tools/apps.json 的 space_file 段)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app_registry import space_file_for

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")

APP = "apps/laser-engraver"

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["laser-engraver"]
# ★ 空间真源文件**从清单读** ⇒ 本工具里没有写死的文件名(新 app 换一台机器即可用)
SPACE_FILE = space_file_for(ROOT, "laser-engraver")[0] or os.path.join(APP, "space", "le-engraver.json")
VARIANTS_DIR = os.path.join(APP, "variants")
PARTS_FILE = os.path.join(APP, "catalog", "parts.json")


class LeadScrewAxis(object):
    """一条丝杠/直线轴的进给误差参数(单位全部按空间真源的 SI 量纲)。"""

    def __init__(self, name, lead, steps_per_rev, microsteps, travel,
                 backlash, pitch_err_ppm, thermal_coeff, axial_compliance,
                 cut_force, holding_torque, motion):
        self.name = name
        self.lead = lead                     # m/rev 导程
        self.steps_per_rev = steps_per_rev   # 电机整步数/rev
        self.microsteps = microsteps         # 细分数
        self.travel = travel                 # m 行程
        self.backlash = backlash             # m 反向间隙(失动量)
        self.pitch_err_ppm = pitch_err_ppm   # 导程误差 ppm(相对)
        self.thermal_coeff = thermal_coeff   # 1/K 热膨胀系数
        self.axial_compliance = axial_compliance   # m/N 轴向柔度
        self.cut_force = cut_force           # N 切削力
        self.holding_torque = holding_torque # N·m 保持力矩
        self.motion = motion

    # ---------- 运动分辨率(内核第四步之前) ----------
    @property
    def quantisation_step(self):
        """q = lead / (steps_per_rev · microsteps) —— 内核 `le_v1.rs` 同式。"""
        if self.steps_per_rev * self.microsteps == 0.0:
            return 0.0
        return self.lead / (self.steps_per_rev * self.microsteps)

    # ---------- 各误差项(与内核逐字对齐) ----------
    def lead_error(self, x):
        """导程(螺距)误差在位置 x 处的累积量 [m]。内核: pitch_ppm·1e-6·pos_drive。"""
        return self.pitch_err_ppm * 1e-6 * x

    def thermal_error(self, x, d_temp):
        """热伸长误差 [m]。内核: thermal_coeff·(head_temp−ambient)·pos_drive。"""
        return self.thermal_coeff * d_temp * x

    def deflection_error(self):
        """轴向挠曲误差 [m]。内核: compliance·cut_force。"""
        return self.axial_compliance * self.cut_force

    def reversal_lost_motion(self):
        """换向瞬间的反向失动量(= 内核 `backlash` 属性给的那一项) [m]。"""
        return self.backlash

    def reversal_lost_motion_steps(self):
        """反向失动量折合多少个轴步。"""
        q = self.quantisation_step
        return (self.backlash / q) if q else 0.0

    def needed_torque(self):
        """需要的驱动力矩 [N·m]。内核: |cut_force|·lead/(2π)。"""
        return abs(self.cut_force) * self.lead / (2.0 * 3.141592653589793)

    def steps_lost(self):
        """是否失步:所需力矩 > 保持力矩 ⇒ 每子步丢一个步距。"""
        return self.needed_torque() > self.holding_torque

    def positioning_error(self, x, d_temp=0.0, include_backlash=False):
        """合成定位误差(绝对值) [m]。
        内核: pos_act = pos_drive − backlash_err − pitch_err − thermal_err − defl_err
        ⇒ 误差幅值 = |backlash_err + pitch_err + thermal_err + defl_err|。"""
        total = (self.lead_error(x) + self.thermal_error(x, d_temp)
                 + self.deflection_error())
        if include_backlash:
            total += self.reversal_lost_motion()
        return total


def _read_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_space_members(root=ROOT):
    """空间真源里各 member 的属性字典(值已取 `value`)。"""
    data = _read_json(os.path.join(root, SPACE_FILE))
    out = {}
    for m in data.get("members", []):
        mid = m.get("id") or m.get("name")
        attrs = {}
        for key, val in (m.get("attrs") or {}).items():
            if isinstance(val, dict) and "value" in val:
                attrs[key] = val["value"]
        out[mid] = attrs
    return out


def load_variant(name="screw", root=ROOT):
    """变体覆盖项:`{"attr@member:axis_x": value, ...}`。"""
    path = os.path.join(root, VARIANTS_DIR, name + ".json")
    if not os.path.exists(path):
        return {}
    out = {}
    for key, val in _read_json(path).items():
        if key.startswith("_"):
            continue
        out[key] = val
    return out


def machine_axes(variant="screw", root=ROOT):
    """机器的真实丝杠轴参数(空间真源 + 变体覆盖)。"""
    members = load_space_members(root)
    over = load_variant(variant, root)
    axes = {}
    for mid, attrs in members.items():
        if attrs.get("part_role") != "axis":
            continue
        merged = dict(attrs)
        for key, val in over.items():
            if key.endswith("@member:" + mid):
                merged[key.split("@member:")[0]] = val
        axes[mid] = LeadScrewAxis(
            name=mid,
            lead=merged.get("lead", 0.0),
            steps_per_rev=merged.get("steps_per_rev", 0.0),
            microsteps=merged.get("microsteps", 0.0),
            travel=merged.get("travel", 0.0),
            backlash=merged.get("backlash", 0.0),
            pitch_err_ppm=merged.get("pitch_err_ppm", 0.0),
            thermal_coeff=merged.get("thermal_coeff", 0.0),
            axial_compliance=merged.get("axial_compliance", 0.0),
            cut_force=merged.get("cut_force", 0.0),
            holding_torque=merged.get("holding_torque", 0.0),
            motion=merged.get("motion", ""),
        )
    return axes


def catalog_parts(root=ROOT):
    """目录零件表(按 id 索引)。"""
    data = _read_json(os.path.join(root, PARTS_FILE))
    out = {}
    for cat in data.get("categories", []):
        for item in cat.get("items", []):
            out[item.get("id")] = item
    return out


def main():
    axes = machine_axes()
    parts = catalog_parts()
    print("== 激光雕刻机 `screw` 变体 · 丝杠传动真实参数(取自空间真源 + 变体)==")
    for mid in sorted(axes):
        ax = axes[mid]
        print("  %-8s motion=%-12s lead=%.4f mm/rev  travel=%.1f mm  backlash=%.1f µm"
              % (mid, ax.motion, ax.lead * 1e3, ax.travel * 1e3, ax.backlash * 1e6))
        print("           q=%.4f µm/step  pitch_err=%.1f ppm  thermal=%.2f ppm/K  "
              "defl=%.1f µm"
              % (ax.quantisation_step * 1e6, ax.pitch_err_ppm,
                 ax.thermal_coeff * 1e6, ax.deflection_error() * 1e6))
        print("           lead_error@travel=%.1f µm  reversal=%.1f µm (%.1f steps)"
              % (ax.lead_error(ax.travel) * 1e6, ax.reversal_lost_motion() * 1e6,
                 ax.reversal_lost_motion_steps()))
    for pid in ("leadscrew-t8-4start", "ballscrew-sfu1605", "nut-antibacklash-t8"):
        p = parts.get(pid)
        if p:
            print("  [目录] %-22s %s" % (pid, json.dumps(p.get("specs", {}),
                                                        ensure_ascii=False)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
