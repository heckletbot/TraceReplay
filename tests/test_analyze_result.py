#!/usr/bin/env python3
"""analyze_result.py 自动化测试：校验指标计算、对比输出与报告文件。"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(ROOT))

from trace_replay import analyze_result  # noqa: E402


class TestPercentile(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(analyze_result.percentile([], 0.5), 0.0)

    def test_known_values(self):
        # 实现：idx = int(q * (n - 1))，不做四舍五入
        values = [10, 20, 30, 40, 50]
        self.assertEqual(analyze_result.percentile(values, 0.0), 10)
        self.assertEqual(analyze_result.percentile(values, 0.5), 30)
        self.assertEqual(analyze_result.percentile(values, 0.99), 40)  # int(0.99*4)=3
        self.assertEqual(analyze_result.percentile(values, 1.0), 50)


class TestComputeSummary(unittest.TestCase):
    def test_fixture_baseline_metrics(self):
        results = analyze_result.load_results(str(FIXTURES / "replay_baseline.jsonl"))
        summary = analyze_result.compute_summary(results)

        self.assertEqual(summary["total_requests"], 4)
        self.assertEqual(summary["success_count"], 3)
        self.assertEqual(summary["failed_count"], 1)
        self.assertEqual(summary["success_rate"], 75.0)
        self.assertEqual(summary["session_count"], 2)
        self.assertEqual(summary["avg_requests_per_session"], 2.0)

        # 成功请求 TTFT: [100, 150, 200]
        self.assertEqual(summary["ttft"]["p50"], 150.0)
        self.assertEqual(summary["latency"]["p50"], 550.0)

        # task latency: s1=1600, s2=1100 -> sorted [1100, 1600]
        self.assertEqual(summary["task_latency"]["p50"], 1100.0)

    def test_empty_results(self):
        summary = analyze_result.compute_summary([])
        self.assertEqual(summary["total_requests"], 0)
        self.assertEqual(summary["success_rate"], 0.0)
        self.assertEqual(summary["session_count"], 0)
        self.assertEqual(summary["ttft"]["p50"], 0.0)


class TestPrintAndCli(unittest.TestCase):
    def test_print_summary_contains_key_metrics(self):
        results = analyze_result.load_results(str(FIXTURES / "replay_baseline.jsonl"))
        summary = analyze_result.compute_summary(results)
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            analyze_result.print_summary("Baseline", summary)
        text = stdout.getvalue()
        self.assertIn("Baseline", text)
        self.assertIn("总请求数:", text)
        self.assertIn("75.0%", text)
        self.assertIn("TTFT  (ms):", text)
        self.assertIn("Latency(ms):", text)
        self.assertIn("Task Lat(ms):", text)

    def test_print_comparison_shows_delta(self):
        baseline = analyze_result.compute_summary(
            analyze_result.load_results(str(FIXTURES / "replay_baseline.jsonl"))
        )
        candidate = analyze_result.compute_summary(
            analyze_result.load_results(str(FIXTURES / "replay_candidate.jsonl"))
        )
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            analyze_result.print_comparison(baseline, candidate)
        text = stdout.getvalue()
        self.assertIn("Baseline vs Candidate 对比", text)
        self.assertIn("成功率(%)", text)
        self.assertIn("Delta", text)

    def test_cli_writes_report_and_prints_info(self):
        baseline = FIXTURES / "replay_baseline.jsonl"
        candidate = FIXTURES / "replay_candidate.jsonl"
        with tempfile.TemporaryDirectory() as tmp:
            report_path = Path(tmp) / "report.json"
            argv = [
                "analyze_result.py",
                "--baseline",
                str(baseline),
                "--candidate",
                str(candidate),
                "--output",
                str(report_path),
            ]
            stdout = io.StringIO()
            with unittest.mock.patch.object(sys, "argv", argv):
                with redirect_stdout(stdout):
                    analyze_result.main()

            text = stdout.getvalue()
            self.assertIn("Baseline", text)
            self.assertIn("Candidate", text)
            self.assertIn("Baseline vs Candidate 对比", text)
            self.assertIn(f"[INFO] report written to {report_path}", text)

            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertIn("baseline", report)
            self.assertIn("candidate", report)
            self.assertEqual(report["baseline"]["success_rate"], 75.0)
            self.assertEqual(report["candidate"]["success_rate"], 100.0)
            self.assertEqual(report["baseline"]["total_requests"], 4)
            self.assertEqual(report["candidate"]["success_count"], 4)

    def test_cli_baseline_only(self):
        baseline = FIXTURES / "replay_baseline.jsonl"
        argv = ["analyze_result.py", "--baseline", str(baseline)]
        stdout = io.StringIO()
        with unittest.mock.patch.object(sys, "argv", argv):
            with redirect_stdout(stdout):
                analyze_result.main()
        text = stdout.getvalue()
        self.assertIn("Baseline", text)
        self.assertNotIn("Candidate", text)
        self.assertNotIn("Baseline vs Candidate 对比", text)


if __name__ == "__main__":
    unittest.main()
