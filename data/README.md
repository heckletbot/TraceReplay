# data/

放置原始请求日志与 `build_trace` 生成的标准 trace。

推荐目录约定：

```text
data/
└── <dataset_name>/
    ├── raw_requests.jsonl
    └── trace_fixed.jsonl
```

该目录内容默认不纳入 git（见 `.gitignore`）。
