#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""contact_bench.py —— 接触候选的**四象限实测 + 规模扫描**(W1a)

用途:把"接触候选到底是**候选多**还是**求值多**"这件事**测出来**,不靠猜。

四象限(每个象限固定成员数 100 = 50 对):
  ① 有 bounds + 有接触   ② 有 bounds + 无接触
  ③ 无 bounds + 有接触   ④ 无 bounds + 无接触

规模扫描:成员数 100 / 200 / 400 / 800,各测"有 bounds"与"无 bounds"两路。

用法:
  python3 contact_bench.py                 # 四象限 + 规模扫描
  python3 contact_bench.py --quadrants     # 只跑四象限
  python3 contact_bench.py --scale         # 只跑规模扫描
  python3 contact_bench.py --repeat 50     # 每个场景的重复次数(取中位数)

只读:不写项目数据;临时请求落在 tempfile 里,跑完即弃。
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SIMSPACE = os.path.abspath(os.path.join(HERE, ".."))
PROBE = os.path.join(SIMSPACE, "kernel-rs", "target", "release", "contact_probe")

# ---------------------------------------------------------------- 场景构造 ----

def _member_pair(index):
    """一对"板 + 螺栓"(与套件的性能用例同形)。"""
    plate = "plate_%02d" % index
    bolt = "bolt_%02d" % index
    x = round(0.1 * index, 6)
    return plate, bolt, x


def _pair_owned_vars(plate, bolt, face):
    """成员对级量(声明在 plate 这一侧)。"""
    owner = {"pair": [plate, bolt], "id": face}
    return {
        "gap": {"dim": "m", "value": 0.0, "owner": owner},
        "preload_force": {"dim": "N", "value": 0.0, "owner": owner},
        "contact_state": {"dim": None, "value": 0, "owner": owner},
        "contact_area": {"dim": "m^2", "value": 0.0, "owner": owner},
        "normal_force": {"dim": "N", "value": 0.0, "owner": owner},
        "friction_coeff": {"dim": None, "value": 0.0, "owner": owner},
        "slip": {"dim": "m", "value": 0.0, "owner": owner},
    }


def build_request(pair_count, with_bounds=True, touching=True):
    """造一个"板-螺栓"装配的请求。

    * `pair_count` —— 板螺栓对数(成员数 = 2 × pair_count)
    * `with_bounds` —— 是否给成员声明包围球
    * `touching` —— 接触是否成立(nominal_gap=0 ⇒ 成立;=1 ⇒ 不成立)
    """
    members = []
    attributes = []
    for index in range(1, pair_count + 1):
        plate, bolt, x = _member_pair(index)
        face = "face_%02d" % index
        plate_member = {
            "id": plate,
            "pose": {"position": [x, 0.0, 0.0]},
            "env_accept": ["inertial"],
            "groups": ["flange", "plate"],
            "vars": dict({"seat_shift": {"dim": "m", "value": 0.0}},
                         **_pair_owned_vars(plate, bolt, face)),
            "attrs": {
                "stiffness": {"dim": "N/m", "value": 1000000.0,
                              "source": {"id": "asm.cad", "version": "1.0"}},
                "part_role": {"dim": None, "value": "plate",
                              "source": {"id": "asm.cad", "version": "1.0"}},
            },
        }
        bolt_member = {
            "id": bolt,
            "pose": {"position": [x, 0.0, 0.01]},
            "env_accept": ["inertial"],
            "groups": ["bolt"],
            "vars": {"seat_shift": {"dim": "m", "value": 0.0}},
            "attrs": {
                "stiffness": {"dim": "N/m", "value": 500000.0,
                              "source": {"id": "asm.cad", "version": "1.0"}},
                "part_role": {"dim": None, "value": "bolt",
                              "source": {"id": "asm.cad", "version": "1.0"}},
            },
        }
        if with_bounds:
            plate_member["bounds"] = {"center": [x, 0.0, 0.0], "radius": 0.02}
            bolt_member["bounds"] = {"center": [x, 0.0, 0.01], "radius": 0.01}
        members.append(plate_member)
        members.append(bolt_member)
        for name, dim, value in (
            ("nominal_gap", "m", 0.0 if touching else 1.0),
            ("tolerance", "m", 0.0005),
            ("target_friction", None, 0.3),
            ("contact_limit", "m", 0.001),
        ):
            attributes.append({
                "name": name,
                "owner": {"pair": [plate, bolt], "id": face},
                "dim": dim,
                "value": value,
                "source": {"id": "asm.cad", "version": "1.0"},
            })

    functions = [
        {"id": "seat_shift", "impl": {"id": "asm.seat_shift", "version": "1.0"},
         "scope": {"kind": "member", "predicate": {"op": "always"}},
         "reads": [{"name": "stiffness", "mode": "member"}],
         "writes": [{"name": "seat_shift", "mode": "member"}],
         "time_scope": "always", "failure_policy": "abort"},
        {"id": "preload", "impl": {"id": "asm.preload", "version": "1.0"},
         "scope": {"kind": "pair", "predicate": {"op": "always"}},
         "reads": [{"name": "nominal_gap", "mode": "pair"},
                   {"name": "stiffness", "mode": "member"},
                   {"name": "seat_shift", "mode": "member"},
                   {"name": "part_role", "mode": "member"}],
         "writes": [{"name": "gap", "mode": "pair"},
                    {"name": "preload_force", "mode": "pair"}],
         "time_scope": "always",
         "step_req": {"from": 0.0, "to": 1.0, "max_step": 0.01,
                      "reason": "预紧需要更细的子步"},
         "failure_policy": "abort"},
        {"id": "contact_eval", "impl": {"id": "asm.contact_eval", "version": "1.0"},
         "scope": {"kind": "pair", "predicate": {"op": "always"}},
         "reads": [{"name": "gap", "mode": "pair"},
                   {"name": "preload_force", "mode": "pair"},
                   {"name": "contact_limit", "mode": "pair"}],
         "writes": [{"name": "contact_state", "mode": "pair"},
                    {"name": "contact_area", "mode": "pair"},
                    {"name": "normal_force", "mode": "pair"}],
         "time_scope": "always", "failure_policy": "abort"},
        {"id": "friction", "impl": {"id": "asm.friction", "version": "1.0"},
         "scope": {"kind": "pair", "predicate": {"op": "always"}},
         "reads": [{"name": "contact_state", "mode": "pair"},
                   {"name": "target_friction", "mode": "pair"},
                   {"name": "slip", "mode": "pair"}],
         "writes": [{"name": "friction_coeff", "mode": "pair"},
                    {"name": "slip", "mode": "pair"}],
         "time_scope": "always", "failure_policy": "abort"},
    ]

    criteria = [{
        "id": "gap_within_tolerance",
        "impl": {"id": "asm.gap_criterion", "version": "1.0"},
        "reads": [{"name": "gap", "mode": "pair"}],
        "window": {"kind": "final"},
        "agg": "max",
        "params": {"threshold": {"value": 0.0005, "dim": "m"}},
    }]

    settings = {
        "frame": {"name": "assembly_frame",
                  "units": {"length": "m", "time": "s", "mass": "kg"}},
        "env_assumptions": [{"id": "inertial", "description": "牛顿惯性系"}],
        "step_requests": [{"from": 0.0, "to": 1.0, "max_step": 0.1,
                           "reason": "调用方:装配检查"}],
        "budget": {"max_steps": 10, "max_substeps": 100},
        "record_policy": {"mode": "full", "block_size": 16},
        "read_ledger": {"max_entries": 32},
        "seed": 20261022,
        "parallel": {"units": 1},
        "contact": {"impl": {"id": "asm.contact", "version": "1.0"},
                    "reads": [{"name": "gap", "mode": "pair"},
                              {"name": "contact_limit", "mode": "pair"}]},
    }

    return {
        "space_id": "m1-assembly",
        "definition": {
            "members": members,
            "attributes": attributes,
            "functions": functions,
            "criteria": criteria,
            "settings": settings,
        },
    }


# ---------------------------------------------------------------- 跑探针 ----

def run_probe(request, repeat):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                     encoding="utf-8") as fh:
        json.dump(request, fh, ensure_ascii=False)
        path = fh.name
    try:
        proc = subprocess.run([PROBE, path, "--repeat", str(repeat), "--json"],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError("探针失败: %s" % proc.stderr[-500:])
        return json.loads(proc.stdout.strip().splitlines()[-1])
    finally:
        os.unlink(path)

# ---------------------------------------------------------------- 打印表 ----

def table(title, header, rows):
    print("=== %s ===" % title)
    print(" | ".join(header))
    print("-" * (len(" | ".join(header)) + 8))
    for row in rows:
        print(" | ".join(row))
    print()


def quadrants(repeat):
    names = {
        (True, True): "① 有 bounds + 有接触",
        (True, False): "② 有 bounds + 无接触",
        (False, True): "③ 无 bounds + 有接触",
        (False, False): "④ 无 bounds + 无接触",
    }
    rows = []
    for (with_bounds, touching), label in names.items():
        data = run_probe(build_request(50, with_bounds, touching), repeat)
        rows.append([
            label,
            str(data["members"]),
            str(data["raw_pairs"]),
            str(data["declared_pairs"]),
            str(data["skipped_pairs"]),
            str(data["bvh_nodes"]),
            "%d" % data["build_ns"],
            "%d" % data["eval_ns"],
            "%.1f" % data["advance_ns_per_member_step"],
            "%.0f%%" % (data["hit_rate"] * 100),
        ])
    table("W1a · 四象限(成员 100 = 50 对)",
          ["象限", "成员", "原始候选", "已声明", "跳过", "BVH 节点",
           "候选生成 ns", "接触求值 ns", "整步 ns/成员/步", "命中率"], rows)


def scale(repeat):
    rows = []
    for pair_count in (50, 100, 200, 400):
        for with_bounds in (True, False):
            data = run_probe(build_request(pair_count, with_bounds, True), repeat)
            rows.append([
                str(data["members"]),
                "有" if with_bounds else "无",
                str(data["raw_pairs"]),
                str(data["declared_pairs"]),
                "%d" % data["build_ns"],
                "%d" % data["eval_ns"],
                "%.1f" % data["advance_ns_per_member_step"],
                "%.1f" % data["fixed_ns_per_member_step"],
            ])
    table("W1a · 规模扫描(有接触)",
          ["成员", "bounds", "原始候选", "已声明", "候选生成 ns",
           "接触求值 ns", "整步 ns/成员/步", "固定开销 ns/成员/步"], rows)


def main():
    global PROBE
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=30)
    ap.add_argument("--quadrants", action="store_true")
    ap.add_argument("--scale", action="store_true")
    ap.add_argument("--probe", default=PROBE,
                    help="用哪个 contact_probe(做修前/修后对照时指向旧内核的那一份)")
    args = ap.parse_args()
    PROBE = os.path.abspath(args.probe)

    if not os.path.isfile(PROBE):
        print("探针不在: %s(先 cargo build --release)" % PROBE)
        return 2
    both = not (args.quadrants or args.scale)
    if both or args.quadrants:
        quadrants(args.repeat)
    if both or args.scale:
        scale(args.repeat)
    return 0


if __name__ == "__main__":
    sys.exit(main())
