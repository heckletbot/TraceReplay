# Trace Replay

将真实 LLM 请求日志清洗为标准 trace，回放到目标推理/路由服务，并对比 baseline / candidate 性能指标。

> 状态：`build_trace` 与 `analyze_result` 可用；`replay_trace` CLI 骨架已就绪，回放逻辑待实现。

## 项目结构

```text
trace-replay/
├── trace_replay/          # Python 包
│   ├── build_trace.py     # 原始 JSONL -> 标准 trace
│   ├── replay_trace.py    # 回放执行器（待实现）
│   └── analyze_result.py  # 结果分析 / 对比
├── scripts/
│   └── run_replay.sh      # 一键回放入口
├── data/                  # 放置 trace 输入（默认 gitignore）
├── results/               # 回放输出（默认 gitignore）
├── tests/                 # 单元测试与 fixtures
├── pyproject.toml
└── README.md
```

## 安装

```bash
cd trace-replay
python -m pip install -e ".[dev]"
```

仅标准库即可运行核心功能；`dev` 额外安装 pytest（可选）。

## 快速开始

### 1. 构建标准 trace

```bash
python -m trace_replay.build_trace \
  --input raw_requests.jsonl \
  --output data/trace_fixed.jsonl
```

或安装后使用入口：

```bash
trace-build --input raw_requests.jsonl --output data/trace_fixed.jsonl
```

### 2. 回放

```bash
ROUTER_URL=http://127.0.0.1:8000 \
MODEL_NAME=glm-5 \
CONCURRENCY=50 \
DELAY_SCALE=1 \
./scripts/run_replay.sh data/trace_fixed.jsonl
```

### 3. 分析结果

```bash
python -m trace_replay.analyze_result \
  --baseline results/replay_baseline.jsonl \
  --candidate results/replay_candidate.jsonl \
  --output results/report.json
```

## 测试

```bash
python -m unittest discover -s tests -v
# 或
pytest -q
```

## Trace 字段约定（摘要）

每行 JSON 至少包含：

| 字段 | 说明 |
|------|------|
| `session_id` / `turn_id` | 会话与轮次 |
| `delay_ms` | 相对上一轮 `receive_time` 的发送间隔 |
| `body` | chat completions 请求体（强制 `temperature=0`, `top_p=1`, `stream=true`） |
| `method` / `path` / `headers` | HTTP 元数据 |

## 上传到 GitHub

本仓库已按独立项目布局初始化。首次推送示例：

```bash
git init
git add .
git commit -m "Initial commit: trace-replay project scaffold"
gh repo create trace-replay --public --source=. --remote=origin --push
```

若未安装 GitHub CLI，可先在网页创建空仓库，再执行：

```bash
git remote add origin https://github.com/<USER>/trace-replay.git
git branch -M main
git push -u origin main
```
