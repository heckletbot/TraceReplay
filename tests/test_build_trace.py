#!/usr/bin/env python3
"""build_trace.py 自动化测试：校验输入输出与打印结果。"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(ROOT))

from trace_replay import build_trace  # noqa: E402


class TestParseTimestampMs(unittest.TestCase):
    def test_epoch_ms_int(self):
        self.assertEqual(build_trace.parse_timestamp_ms(1_700_000_000_000), 1_700_000_000_000)

    def test_epoch_seconds_float(self):
        self.assertEqual(build_trace.parse_timestamp_ms(1_700_000_000.0), 1_700_000_000_000)

    def test_iso_z(self):
        self.assertEqual(
            build_trace.parse_timestamp_ms("2024-01-01T00:00:00Z"),
            1_704_067_200_000,
        )

    def test_none_and_invalid(self):
        self.assertEqual(build_trace.parse_timestamp_ms(None), 0)
        self.assertEqual(build_trace.parse_timestamp_ms("not-a-time"), 0)


class TestFixToolCallArguments(unittest.TestCase):
    def test_empty_and_invalid_become_object(self):
        messages = [
            {
                "role": "assistant",
                "tool_calls": [
                    {"function": {"name": "a", "arguments": ""}},
                    {"function": {"name": "b", "arguments": "{bad"}},
                    {"function": {"name": "c", "arguments": '{"ok": 1}'}},
                ],
            }
        ]
        fixed = build_trace.fix_tool_call_arguments(messages)
        self.assertEqual(fixed, 2)
        args = [tc["function"]["arguments"] for tc in messages[0]["tool_calls"]]
        self.assertEqual(args, ["{}", "{}", '{"ok": 1}'])


class TestNormalizeRecord(unittest.TestCase):
    def test_forced_sampling_params(self):
        raw = {
            "session_id": "s1",
            "model": "glm-5",
            "temperature": 0.9,
            "top_p": 0.5,
            "stream": False,
            "messages": [{"role": "user", "content": "hi"}],
            "send_time": 100.0,
            "receive_time": 101.0,
        }
        record, fixed = build_trace.normalize_record(raw, 1)
        self.assertEqual(fixed, 0)
        self.assertEqual(record["body"]["temperature"], 0.0)
        self.assertEqual(record["body"]["top_p"], 1.0)
        self.assertTrue(record["body"]["stream"])
        self.assertEqual(record["body"]["stream_options"], {"include_usage": True})
        self.assertEqual(record["timestamp_ms"], 100_000)
        self.assertEqual(record["receive_time_ms"], 101_000)

    def test_prompt_fallback_and_alias_fields(self):
        raw = {
            "conversation_id": "c1",
            "model_name": "m1",
            "prompt": "hello",
            "timestamp": "2024-01-01T00:00:00Z",
        }
        record, _ = build_trace.normalize_record(raw, 2)
        self.assertEqual(record["session_id"], "c1")
        self.assertEqual(record["body"]["model"], "m1")
        self.assertEqual(record["body"]["messages"], [{"role": "user", "content": "hello"}])

    def test_missing_model_raises(self):
        with self.assertRaises(ValueError) as ctx:
            build_trace.normalize_record({"messages": [{"role": "user", "content": "x"}]}, 3)
        self.assertIn("missing 'model'", str(ctx.exception))

    def test_missing_messages_raises(self):
        with self.assertRaises(ValueError) as ctx:
            build_trace.normalize_record({"model": "glm-5"}, 4)
        self.assertIn("missing 'messages'/'prompt'", str(ctx.exception))


class TestComputeTurnsAndDelays(unittest.TestCase):
    def test_delay_uses_prev_receive_time(self):
        records = [
            {
                "session_id": "s",
                "request_id": None,
                "timestamp_ms": 1000,
                "receive_time_ms": 1500,
            },
            {
                "session_id": "s",
                "request_id": None,
                "timestamp_ms": 2000,
                "receive_time_ms": 2500,
            },
        ]
        out = build_trace.compute_turns_and_delays(records)
        self.assertEqual(out[0]["turn_id"], 1)
        self.assertEqual(out[0]["delay_ms"], 0)
        self.assertEqual(out[0]["request_id"], "s_turn_001")
        self.assertEqual(out[1]["turn_id"], 2)
        self.assertEqual(out[1]["delay_ms"], 500)
        self.assertEqual(out[1]["request_id"], "s_turn_002")


class TestBuildTraceEndToEnd(unittest.TestCase):
    """用 fixtures 校验完整输入输出，并检查打印内容。"""

    def test_output_matches_golden_and_prints_summary(self):
        input_path = FIXTURES / "raw_requests.jsonl"
        golden_path = FIXTURES / "expected_trace.jsonl"
        self.assertTrue(input_path.exists(), "缺少 mock 输入 fixture")
        self.assertTrue(golden_path.exists(), "缺少期望输出 fixture")

        with tempfile.TemporaryDirectory() as tmp:
            output_path = Path(tmp) / "trace_out.jsonl"
            stdout = io.StringIO()
            stderr = io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = build_trace.build_trace(str(input_path), str(output_path))

            self.assertEqual(code, 0)

            actual_lines = [
                line for line in output_path.read_text(encoding="utf-8").splitlines() if line.strip()
            ]
            expected_lines = [
                line for line in golden_path.read_text(encoding="utf-8").splitlines() if line.strip()
            ]
            self.assertEqual(len(actual_lines), len(expected_lines))
            for i, (actual, expected) in enumerate(zip(actual_lines, expected_lines), start=1):
                self.assertEqual(
                    json.loads(actual),
                    json.loads(expected),
                    f"第 {i} 条 trace 记录与 golden 不一致",
                )

            out = stdout.getvalue()
            err = stderr.getvalue()
            self.assertIn("[OK] trace written:", out)
            self.assertIn("records: 4, sessions: 2, parse_errors: 3", out)
            self.assertIn("fixed_tool_call_args: 2", out)
            self.assertIn("missing 'model' field", err)
            self.assertIn("missing 'messages'/'prompt' field", err)
            self.assertIn("JSON parse error", err)

    def test_empty_input_prints_error_and_returns_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty.jsonl"
            empty.write_text("\n\n", encoding="utf-8")
            output_path = Path(tmp) / "out.jsonl"
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                code = build_trace.build_trace(str(empty), str(output_path))
            self.assertEqual(code, 1)
            self.assertIn("[ERROR] no valid records parsed", stderr.getvalue())

    def test_cli_main_exit_code(self):
        input_path = FIXTURES / "raw_requests.jsonl"
        with tempfile.TemporaryDirectory() as tmp:
            output_path = Path(tmp) / "cli_out.jsonl"
            argv = [
                "build_trace.py",
                "--input",
                str(input_path),
                "--output",
                str(output_path),
            ]
            stdout = io.StringIO()
            stderr = io.StringIO()
            with unittest.mock.patch.object(sys, "argv", argv):
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as ctx:
                        build_trace.main()
            self.assertEqual(ctx.exception.code, 0)
            self.assertTrue(output_path.exists())
            self.assertIn("[OK] trace written:", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
