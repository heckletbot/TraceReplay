#!/usr/bin/env python3
"""replay_trace.py 测试：当前为 CLI 骨架，回放逻辑待实现。"""

from __future__ import annotations

import io
import sys
import unittest
import unittest.mock
from contextlib import redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from trace_replay import replay_trace  # noqa: E402


class TestReplayTraceCli(unittest.TestCase):
    def test_module_is_importable_and_exits_not_implemented(self):
        argv = [
            "replay_trace.py",
            "--trace",
            "trace.jsonl",
            "--router-url",
            "http://127.0.0.1:8000",
            "--output",
            "out.jsonl",
        ]
        stderr = io.StringIO()
        with unittest.mock.patch.object(sys, "argv", argv):
            with redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as ctx:
                    replay_trace.main()
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("尚未实现", stderr.getvalue())

    def test_package_file_exists(self):
        path = ROOT / "trace_replay" / "replay_trace.py"
        self.assertTrue(path.exists())
        self.assertGreater(path.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
