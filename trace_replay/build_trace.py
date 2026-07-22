
#!/usr/bin/env python3
"""build_trace.py — 解析已有 JSONL 请求记录，生成标准 trace JSONL。

将通用 JSONL 请求记录（含 request_id/session_id/messages 等字段）清洗为标准 trace，
计算 delay_ms，强制固定 temperature=0.0、top_p=1.0、stream=true，输出供 replay 使用。
"""

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone


def parse_timestamp_ms(value) -> int:
    """将各种时间格式解析为 epoch 毫秒。"""
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        # 如果已经是毫秒级整数，直接用；秒级浮点则乘 1000
        return int(value) if value > 1e12 else int(value * 1000)
    s = str(value).strip()
    # 尝试 ISO 格式
    for fmt in (
        "%Y-%m-%dT%H:%M:%S.%f%z",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            dt = datetime.strptime(s, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return int(dt.timestamp() * 1000)
        except ValueError:
            continue
    # 尝试 fromisoformat（Python 3.11+ 兼容 'Z' 后缀）
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except ValueError:
        pass
    # 纯数字字符串
    try:
        n = float(s)
        return int(n) if n > 1e12 else int(n * 1000)
    except ValueError:
        return 0


def get_first(record: dict, *keys, default=None):
    """从 record 中按多个候选键名取第一个存在的值。"""
    for k in keys:
        if k in record and record[k] is not None:
            return record[k]
    return default


def fix_tool_call_arguments(messages: list) -> int:
    """修复 messages 中 tool_calls[].function.arguments：空串或非法 JSON 统一改成 "{}"。

    原因：trace 采集时 agent 流式输出 tool_call，arguments 是增量填充的，
    部分没采到内容留了空 "" 或被截断，vLLM 的 _postprocess_messages 会
    json.loads(arguments) 失败 -> 400 -> 路由吞成 200 空流 -> replay FAIL。
    在 build_trace 阶段修复，下游回放无需再处理。
    """
    fixed = 0
    for m in messages:
        for tc in m.get("tool_calls", []) or []:
            fn = tc.get("function", {})
            args = fn.get("arguments", "")
            try:
                json.loads(args)
            except (json.JSONDecodeError, TypeError):
                fn["arguments"] = "{}"
                fixed += 1
    return fixed


def normalize_record(raw: dict, line_no: int) -> tuple[dict, int]:
    """将一条原始请求记录映射为标准 trace 记录（不含 turn_id/delay_ms，后续统一计算）。"""

    # --- session / task / request id ---
    request_id = get_first(raw, "request_id", "req_id", "id")
    session_id = get_first(raw, "session_id", "conversation_id", "task_id")
    task_id = get_first(raw, "task_id", "session_id", "conversation_id")

    if session_id is None:
        session_id = request_id if request_id else f"session_{line_no}"
    if task_id is None:
        task_id = session_id
    if request_id is None:
        request_id = None  # 稍后用 session_id + turn_id 生成

    # --- timestamp ---
    # 优先使用 send_time 和 receive_time（epoch 秒，浮点）
    send_time = raw.get("send_time")
    receive_time = raw.get("receive_time")

    if send_time is not None and receive_time is not None:
        # 新格式：send_time 和 receive_time 是 epoch 秒
        timestamp_ms = int(send_time * 1000)  # 用 send_time 作为时间戳
        receive_time_ms = int(receive_time * 1000)
    else:
        # 向后兼容：使用 timestamp 字段
        ts_raw = get_first(raw, "timestamp", "created_at", "time", "ts")
        timestamp_ms = parse_timestamp_ms(ts_raw)
        receive_time_ms = timestamp_ms  # 旧格式没有 receive_time，用 timestamp 代替

    # --- model ---
    model = get_first(raw, "model", "model_name")
    if not model:
        raise ValueError(f"record line {line_no}: missing 'model' field")

    # --- messages / prompt ---
    messages = raw.get("messages")
    if messages is None:
        prompt = get_first(raw, "prompt", "input", "text")
        if prompt is not None:
            messages = [{"role": "user", "content": prompt}]
        else:
            raise ValueError(f"record line {line_no}: missing 'messages'/'prompt' field")

    # 修复 tool_call.arguments（空串/截断 -> "{}"），避免 vLLM 400
    fixed_args = fix_tool_call_arguments(messages)

    # --- tools ---
    tools = raw.get("tools")
    tool_choice = raw.get("tool_choice")

    # --- sampling params (强制固定) ---
    # temperature 强制 0.0, top_p 强制 1.0, stream 强制 true
    body = {
        "model": model,
        "messages": messages,
        "temperature": 0.0,
        "top_p": 1.0,
        "stream": True,
    }
    if tools is not None:
        body["tools"] = tools
    if tool_choice is not None:
        body["tool_choice"] = tool_choice
    # 让流式响应包含 usage 统计
    body["stream_options"] = {"include_usage": True}
    # 带上 session_id 供后端（如 LBR）做会话级调度
    body["session_id"] = session_id

    # --- headers ---
    headers = {"Content-Type": "application/json"}
    raw_headers = raw.get("headers")
    if isinstance(raw_headers, dict):
        headers.update(raw_headers)

    # --- path ---
    path = raw.get("path", "/v1/chat/completions")

    # --- token / backend 元数据 ---
    input_tokens = get_first(raw, "prompt_tokens", "input_tokens")
    expected_output_tokens = get_first(raw, "completion_tokens", "output_tokens")
    backend_id = get_first(raw, "backend_id", "worker_id")
    cached_tokens = get_first(raw, "cached_tokens", "prefix_hit_tokens")

    record = {
        "task_id": task_id,
        "session_id": session_id,
        "request_id": request_id,
        "timestamp_ms": timestamp_ms,
        "receive_time_ms": receive_time_ms,
        "method": "POST",
        "path": path,
        "headers": headers,
        "body": body,
    }
    if input_tokens is not None:
        record["input_tokens"] = input_tokens
    if expected_output_tokens is not None:
        record["expected_output_tokens"] = expected_output_tokens
    metadata = {}
    if backend_id is not None:
        metadata["backend_id"] = backend_id
    if cached_tokens is not None:
        metadata["cached_tokens"] = cached_tokens
    if metadata:
        record["metadata"] = metadata
    return record, fixed_args


def compute_turns_and_delays(records: list[dict]) -> list[dict]:
    """按 session 分组、排序、计算 turn_id 和 delay_ms，生成 request_id。"""
    by_session: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        by_session[r["session_id"]].append(r)

    result = []
    for session_id, group in by_session.items():
        # 排序：有 timestamp 的按时间，全 0 的保持原顺序
        has_ts = any(r["timestamp_ms"] > 0 for r in group)
        if has_ts:
            group.sort(key=lambda r: r["timestamp_ms"])
            # 若有 timestamp_ms=0 的记录，排到最前，按原相对顺序
        # 重新分配 timestamp_ms=0 的记录：用递增占位
        max_ts = 0
        for r in group:
            if r["timestamp_ms"] > 0:
                max_ts = max(max_ts, r["timestamp_ms"])
        for r in group:
            if r["timestamp_ms"] == 0:
                max_ts += 1000
                r["timestamp_ms"] = max_ts

        prev_receive_ms = None
        for turn_id, r in enumerate(group, start=1):
            r["turn_id"] = turn_id
            if prev_receive_ms is None:
                r["delay_ms"] = 0
            else:
                # delay_ms = send_time[N] - receive_time[N-1] = agent 自身耗时
                r["delay_ms"] = max(0, r["timestamp_ms"] - prev_receive_ms)
            prev_receive_ms = r["receive_time_ms"]
            if r["request_id"] is None:
                r["request_id"] = f"{session_id}_turn_{turn_id:03d}"
            result.append(r)

    # 全局按 timestamp_ms 排序输出（跨 session 交错）
    result.sort(key=lambda r: r["timestamp_ms"])
    return result


def build_trace(input_path: str, output_path: str) -> int:
    records = []
    errors = 0
    total_fixed_args = 0
    with open(input_path, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as e:
                print(f"[WARN] line {line_no}: JSON parse error: {e}", file=sys.stderr)
                errors += 1
                continue
            try:
                record, fixed = normalize_record(raw, line_no)
                records.append(record)
                total_fixed_args += fixed
            except ValueError as e:
                print(f"[WARN] line {line_no}: {e}", file=sys.stderr)
                errors += 1
                continue

    if not records:
        print("[ERROR] no valid records parsed", file=sys.stderr)
        return 1

    trace = compute_turns_and_delays(records)

    # 输出字段顺序
    field_order = [
        "task_id", "session_id", "turn_id", "request_id", "timestamp_ms",
        "delay_ms", "method", "path", "headers", "body",
        "input_tokens", "expected_output_tokens", "metadata",
    ]
    with open(output_path, "w", encoding="utf-8") as f:
        for r in trace:
            ordered = {k: r[k] for k in field_order if k in r}
            f.write(json.dumps(ordered, ensure_ascii=False) + "\n")

    sessions = set(r["session_id"] for r in trace)
    print(f"[OK] trace written: {output_path}")
    print(f"      records: {len(trace)}, sessions: {len(sessions)}, parse_errors: {errors}")
    print(f"      fixed_tool_call_args: {total_fixed_args}")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="从已有 JSONL 请求记录生成固定 trace"
    )
    parser.add_argument("--input", required=True, help="输入 JSONL 请求记录文件")
    parser.add_argument("--output", required=True, help="输出 trace JSONL 文件")
    parser.add_argument(
        "--format", default="jsonl", choices=["jsonl"],
        help="输入格式（当前仅支持 jsonl）",
    )
    args = parser.parse_args()
    raise SystemExit(build_trace(args.input, args.output))


if __name__ == "__main__":
    main()