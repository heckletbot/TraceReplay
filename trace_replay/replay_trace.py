#!/usr/bin/env python3
"""replay_trace.py — 按固定 trace 回放请求（待实现）。

计划能力：
- 读取标准 trace JSONL
- 按 concurrency / delay_scale 向 router 发请求
- 记录 success / ttft_ms / latency_ms 等到结果 JSONL
"""

from __future__ import annotations

import argparse
import sys


def main() -> None:
    parser = argparse.ArgumentParser(description="回放固定 trace 到目标服务")
    parser.add_argument("--trace", required=True, help="标准 trace JSONL")
    parser.add_argument("--router-url", required=True, help="目标服务 URL")
    parser.add_argument("--concurrency", type=int, default=50, help="并发数")
    parser.add_argument(
        "--delay-scale",
        type=float,
        default=1.0,
        help="turn 间 delay_ms 缩放系数（0 表示不等待）",
    )
    parser.add_argument("--output", required=True, help="回放结果 JSONL")
    args = parser.parse_args()

    print(
        "[ERROR] replay_trace 尚未实现。"
        f" args={{trace={args.trace!r}, router_url={args.router_url!r},"
        f" concurrency={args.concurrency}, delay_scale={args.delay_scale},"
        f" output={args.output!r}}}",
        file=sys.stderr,
    )
    raise SystemExit(2)


if __name__ == "__main__":
    main()
