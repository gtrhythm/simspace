"""端到端:命令行入口能跑,且退出码是四态。

"能证伪"的写法:若 CLI 跑不起来、或退出码分不出四态,测试失败。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def run_cli(*args):
    proc = subprocess.run(
        [sys.executable, "-m", "kernel", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    return proc


class CommandLineTest(unittest.TestCase):
    def test_m1_scenario_runs_and_exits_zero(self):
        """若 M-1 竖切跑不起来,测试失败。"""
        proc = run_cli("--steps", "1", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(len(payload["records"]), 20)
        self.assertEqual(payload["summary"]["conclusion_counts"]["成立"], 20)
        self.assertTrue(payload["events"])
        self.assertIn("hash", payload["provenance"])

    def test_bad_face_exits_one(self):
        proc = run_cli("--steps", "1", "--bad-face", "7", "--json")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["summary"]["conclusion_counts"]["不成立"], 1)

    def test_invalid_definition_exits_two(self):
        """若非法定义的退出码不是 2,测试失败(四态可区分)。"""
        bad = os.path.join(HERE, "_tmp_bad_definition.json")
        with open(bad, "w", encoding="utf-8") as fh:
            json.dump({"members": [], "physics": {}}, fh)
        try:
            proc = run_cli("--definition", bad)
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        finally:
            os.remove(bad)

    def test_budget_exhaustion_exits_three(self):
        """若预算耗尽的退出码不是 3(UNKNOWN),测试失败。"""
        proc = run_cli("--steps", "3", "--max-steps", "1", "--json")
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["summary"]["status"], "budget")
        self.assertEqual(payload["records"][0]["conclusion"], "判不了")
        self.assertTrue(any(e["kind"] == "truncation" for e in payload["events"]))


if __name__ == "__main__":
    unittest.main()
