#!/usr/bin/env python3
"""run_replay.sh 冒烟测试：校验脚本存在且关键入口完整。"""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestRunReplayScript(unittest.TestCase):
    def test_script_contains_expected_entrypoint(self):
        path = ROOT / "scripts" / "run_replay.sh"
        self.assertTrue(path.exists())
        text = path.read_text(encoding="utf-8")
        self.assertIn("python3 -m trace_replay.replay_trace", text)
        self.assertIn("ROUTER_URL", text)
        self.assertIn("MODEL_NAME", text)
        self.assertIn("CONCURRENCY", text)
        self.assertIn("DELAY_SCALE", text)
        self.assertIn("--delay-scale", text)
        self.assertIn("=== Quick stats ===", text)
        self.assertIn("PROJECT_ROOT", text)


if __name__ == "__main__":
    unittest.main()
