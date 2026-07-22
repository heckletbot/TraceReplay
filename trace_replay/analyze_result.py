#!/usr/bin/env python3
"""analyze_results.py — 分析回放结果，计算指标，可选对比 baseline vs candidate。

指标：成功率、TTFT/Latency P50/P90/P95/P99、每 session Task Latency、
后端负载分布、Session Migration Count。
"""

import argparse
import json
import sys
from collections import defaultdict


def percentile(sorted_values: list, q: float) -> float:
    """对已排序的值列表取百分位（q ∈ [0,1]）。"""
    if not sorted_values:
        return 0.0
    idx = min(int(q * (len(sorted_values) - 1)), len(sorted_values) - 1)
    return sorted_values[idx]


def load_results(path: str) -> list[dict]:
    records = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            records.append(json.loads(line))
    return records


def compute_summary(results: list[dict]) -> dict:
    """计算单组结果的指标汇总。"""
    total = len(results)
    success = [r for r in results if r.get("success")]
    failed = [r for r in results if not r.get("success")]
    success_rate = (len(success) / total * 100) if total else 0.0

    # TTFT / Latency 百分位（仅成功的请求）
    ttft_sorted = sorted(r["ttft_ms"] for r in success if r.get("ttft_ms", 0) > 0)
    lat_sorted = sorted(r["latency_ms"] for r in success if r.get("latency_ms", 0) > 0)

    ttft_p = {p: round(percentile(ttft_sorted, q), 1) for p, q in
              [("p50", 0.5), ("p90", 0.9), ("p95", 0.95), ("p99", 0.99)]}
    lat_p = {p: round(percentile(lat_sorted, q), 1) for p, q in
             [("p50", 0.5), ("p90", 0.9), ("p95", 0.95), ("p99", 0.99)]}

    # 每 session Task Latency = max(end_time_ms) - min(start_time_ms)
    sessions: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        sessions[r["session_id"]].append(r)

    task_latencies = []
    session_req_counts = {}
    for sid, recs in sessions.items():
        recs_sorted = sorted(recs, key=lambda r: r.get("turn_id", 0))
        starts = [r.get("start_time_ms", 0) for r in recs_sorted]
        ends = [r.get("end_time_ms", 0) for r in recs_sorted]
        if starts and ends:
            task_latencies.append(max(ends) - min(starts))
        session_req_counts[sid] = len(recs_sorted)

    task_lat_sorted = sorted(task_latencies)
    task_lat_p = {p: round(percentile(task_lat_sorted, q), 1) for p, q in
                  [("p50", 0.5), ("p90", 0.9), ("p95", 0.95), ("p99", 0.99)]}

    avg_session_reqs = (sum(session_req_counts.values()) / len(session_req_counts)) if session_req_counts else 0

    return {
        "total_requests": total,
        "success_count": len(success),
        "failed_count": len(failed),
        "success_rate": round(success_rate, 2),
        "ttft": ttft_p,
        "latency": lat_p,
        "task_latency": task_lat_p,
        "session_count": len(sessions),
        "avg_requests_per_session": round(avg_session_reqs, 1),
    }


def print_summary(name: str, s: dict):
    print(f"\n{'='*60}")
    print(f"  {name}")
    print(f"{'='*60}")
    print(f"  总请求数:           {s['total_requests']}")
    print(f"  成功请求数:         {s['success_count']}")
    print(f"  失败请求数:         {s['failed_count']}")
    print(f"  成功率:             {s['success_rate']}%")
    print(f"  Session 数:         {s['session_count']}")
    print(f"  平均每 session 请求数: {s['avg_requests_per_session']}")
    print()
    print(f"  TTFT  (ms):  P50={s['ttft']['p50']:<10} P90={s['ttft']['p90']:<10} "
          f"P95={s['ttft']['p95']:<10} P99={s['ttft']['p99']:<10}")
    print(f"  Latency(ms): P50={s['latency']['p50']:<10} P90={s['latency']['p90']:<10} "
          f"P95={s['latency']['p95']:<10} P99={s['latency']['p99']:<10}")
    print(f"  Task Lat(ms):P50={s['task_latency']['p50']:<10} P90={s['task_latency']['p90']:<10} "
          f"P95={s['task_latency']['p95']:<10} P99={s['task_latency']['p99']:<10}")


def print_comparison(baseline: dict, candidate: dict):
    print(f"\n{'='*60}")
    print(f"  Baseline vs Candidate 对比")
    print(f"{'='*60}")
    print(f"{'指标':30s} {'Baseline':>15s} {'Candidate':>15s} {'Delta':>15s}")
    print(f"{'-'*75}")

    def row(label, b, c, fmt="{:.1f}", suffix=""):
        delta = c - b
        sign = "+" if delta >= 0 else ""
        print(f"{label:30s} {fmt.format(b):>15s}{suffix} {fmt.format(c):>15s}{suffix} {sign}{fmt.format(delta)}{suffix}")

    row("成功率(%)", baseline["success_rate"], candidate["success_rate"], "{:.2f}")
    row("TTFT P50(ms)", baseline["ttft"]["p50"], candidate["ttft"]["p50"])
    row("TTFT P90(ms)", baseline["ttft"]["p90"], candidate["ttft"]["p90"])
    row("TTFT P95(ms)", baseline["ttft"]["p95"], candidate["ttft"]["p95"])
    row("TTFT P99(ms)", baseline["ttft"]["p99"], candidate["ttft"]["p99"])
    row("Latency P50(ms)", baseline["latency"]["p50"], candidate["latency"]["p50"])
    row("Latency P90(ms)", baseline["latency"]["p90"], candidate["latency"]["p90"])
    row("Latency P95(ms)", baseline["latency"]["p95"], candidate["latency"]["p95"])
    row("Latency P99(ms)", baseline["latency"]["p99"], candidate["latency"]["p99"])
    row("TaskLat P50(ms)", baseline["task_latency"]["p50"], candidate["task_latency"]["p50"])
    row("TaskLat P90(ms)", baseline["task_latency"]["p90"], candidate["task_latency"]["p90"])
    row("TaskLat P95(ms)", baseline["task_latency"]["p95"], candidate["task_latency"]["p95"])
    row("TaskLat P99(ms)", baseline["task_latency"]["p99"], candidate["task_latency"]["p99"])


def main():
    parser = argparse.ArgumentParser(description="分析回放结果")
    parser.add_argument("--baseline", required=True, help="baseline 结果 JSONL")
    parser.add_argument("--candidate", default=None, help="candidate 结果 JSONL（可选，用于对比）")
    parser.add_argument("--output", default=None, help="输出 JSON 报告文件（可选）")
    args = parser.parse_args()

    baseline_results = load_results(args.baseline)
    baseline_summary = compute_summary(baseline_results)
    print_summary("Baseline", baseline_summary)

    report = {"baseline": baseline_summary}

    if args.candidate:
        candidate_results = load_results(args.candidate)
        candidate_summary = compute_summary(candidate_results)
        print_summary("Candidate", candidate_summary)
        print_comparison(baseline_summary, candidate_summary)
        report["candidate"] = candidate_summary

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"\n[INFO] report written to {args.output}")


if __name__ == "__main__":
    main()
