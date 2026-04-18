# WORF Benchmark NGS Pipeline API / WORF Benchmark NGS 流水线 API

## 1. 概览 / Overview

这套 API 是把现有的四步 NGS CLI 流水线包装成 HTTP 服务。你可以单独调用任意一步，也可以通过一个总入口按顺序执行多个步骤。服务默认监听在 `127.0.0.1:21888`，只对本机开放。

This API wraps the existing four-step NGS CLI pipeline behind HTTP. You can run any step independently, or execute multiple steps in order through a single orchestration endpoint. The service listens on `127.0.0.1:21888` by default and is local-only.

## 2. 启动方式 / How to Start

### 安装依赖 / Install dependencies

```bash
pip install -r requirements.txt
```

### 启动服务 / Start the service

```bash
python api_service.py
```

### 健康检查 / Health check

```bash
curl http://127.0.0.1:21888/health
```

Expected response:

```json
{
  "status": "ok"
}
```

## 3. 服务设计原则 / Design Principles

1. 保持 CLI 行为不变，只是在外层增加 HTTP 调度。 / Keep CLI behavior unchanged and add HTTP orchestration on top.
2. 每一步都能单独调用。 / Each step can be called independently.
3. 总入口支持从任意 step 开始。 / The orchestration endpoint can start from any step.
4. 输出文件默认自动命名。 / Output files are auto-named when omitted.
5. 所有执行结果都会返回 stdout、stderr 和返回码，方便排错。 / Every execution returns stdout, stderr, and exit code for debugging.

## 4. 端点总览 / Endpoint Summary

| Method | Path | 作用 / Purpose |
|---|---|---|
| GET | `/health` | 健康检查 / Health check |
| POST | `/step1` | 仅执行 Step 1 / Run Step 1 only |
| POST | `/step2` | 仅执行 Step 2 / Run Step 2 only |
| POST | `/step3` | 仅执行 Step 3 / Run Step 3 only |
| POST | `/step4` | 仅执行 Step 4 / Run Step 4 only |
| POST | `/run` | 按顺序执行多个步骤 / Orchestrate multiple steps in sequence |

## 5. 单步接口 / Single-step APIs

### 5.1 Step 1: 从 BAM 提取 reads 区间 / Export read intervals from BAM

请求体 / Request body:

```json
{
  "bam": "/data/sample.bam",
  "output": "/data/reads_positions.parquet",
  "min_mapq": 0,
  "progress_every": 1000000,
  "compression": "snappy"
}
```

字段说明 / Fields:

| 字段 / Field | 类型 / Type | 必填 / Required | 默认值 / Default | 说明 / Description |
|---|---|---:|---|---|
| `bam` | string | 是 / Yes | 无 / None | 输入 BAM 文件路径 / Input BAM path |
| `output` | string | 否 / No | `reads_positions.parquet` | 输出 Parquet 路径 / Output Parquet path |
| `min_mapq` | integer | 否 / No | `0` | 最小 MAPQ / Minimum MAPQ |
| `progress_every` | integer | 否 / No | `1000000` | 每处理多少条打印一次进度 / Print progress every N records |
| `compression` | string | 否 / No | `snappy` | `snappy`、`gzip`、`brotli`、`none` 之一 / One of these codecs |

响应 / Response:

```json
{
  "ok": true,
  "output": "/data/reads_positions.parquet",
  "result": {
    "step": 1,
    "command": ["..."],
    "returncode": 0,
    "stdout": "...",
    "stderr": "..."
  }
}
```

### 5.2 Step 2: reads 与目标区域匹配 / Match reads to target regions

请求体 / Request body:

```json
{
  "reads_parquet": "/data/reads_positions.parquet",
  "target_csv": "/data/targets.csv",
  "output": "/data/target_counts.csv",
  "window": 500,
  "mapq_threshold": 30
}
```

字段说明 / Fields:

| 字段 / Field | 类型 / Type | 必填 / Required | 默认值 / Default | 说明 / Description |
|---|---|---:|---|---|
| `reads_parquet` | string | 有条件必填 / Conditionally required | 上游产物 / Upstream artifact | Step 1 输出路径，或由总入口自动补齐 / Step 1 output or auto-filled by `/run` |
| `target_csv` | string | 是 / Yes | 无 / None | 目标位点 CSV / Target CSV |
| `output` | string | 否 / No | `target_counts.csv` | 输出计数 CSV / Output counts CSV |
| `window` | integer | 否 / No | `500` | 单点位点扩窗 / Window size for single-point targets |
| `mapq_threshold` | integer | 否 / No | `30` | MAPQ 阈值 / MAPQ threshold |

### 5.3 Step 3: 计算富集指标 / Calculate enrichment metrics

请求体 / Request body:

```json
{
  "target_counts": "/data/target_counts.csv",
  "mapped_reads": "/data/reads_positions.parquet",
  "output": "/data/enrichment_summary.csv"
}
```

字段说明 / Fields:

| 字段 / Field | 类型 / Type | 必填 / Required | 默认值 / Default | 说明 / Description |
|---|---|---:|---|---|
| `target_counts` | string | 有条件必填 / Conditionally required | 上游产物 / Upstream artifact | Step 2 输出路径，或由总入口自动补齐 / Step 2 output or auto-filled by `/run` |
| `mapped_reads` | string | 有条件必填 / Conditionally required | 上游产物 / Upstream artifact | Step 1 输出路径，或由总入口自动补齐 / Step 1 output or auto-filled by `/run` |
| `output` | string | 否 / No | `enrichment_summary.csv` | 输出汇总 CSV / Output summary CSV |

### 5.4 Step 4: 按深度过滤 / Filter by depth threshold

请求体 / Request body:

```json
{
  "input_summary": "/data/enrichment_summary.csv",
  "min_depth": 10.0,
  "output": "/data/enrichment_summary_filtered_depth_gt_10.0.csv"
}
```

字段说明 / Fields:

| 字段 / Field | 类型 / Type | 必填 / Required | 默认值 / Default | 说明 / Description |
|---|---|---:|---|---|
| `input_summary` | string | 有条件必填 / Conditionally required | 上游产物 / Upstream artifact | Step 3 输出路径，或由总入口自动补齐 / Step 3 output or auto-filled by `/run` |
| `min_depth` | number | 否 / No | `0.0` | 保留的最小平均深度 / Minimum average depth to keep |
| `output` | string | 否 / No | 自动命名 / Auto-named | 不填时自动生成 / Auto-generated when omitted |

## 6. 总入口 / Orchestration Endpoint

### 6.1 设计目标 / Goal

`/run` 的目标是支持“从任意 step 开始”，并允许你只传本 step 必需的参数。它会根据上游已经跑出来的输出，自动把后续步骤连接起来。

The `/run` endpoint is designed to let you start from any step while only providing parameters relevant to the current step. It automatically chains downstream steps using the artifacts produced upstream.

### 6.2 请求格式 / Request format

```json
{
  "start_step": 2,
  "end_step": 4,
  "step1": {
    "bam": "/data/sample.bam"
  },
  "step2": {
    "reads_parquet": "/data/reads_positions.parquet",
    "target_csv": "/data/targets.csv"
  },
  "step3": {
    "mapped_reads": "/data/reads_positions.parquet"
  },
  "step4": {
    "min_depth": 10.0
  }
}
```

### 6.3 字段说明 / Fields

| 字段 / Field | 类型 / Type | 必填 / Required | 默认值 / Default | 说明 / Description |
|---|---|---:|---|---|
| `start_step` | integer | 是 / Yes | 无 / None | 起始步骤，1 到 4 / Start step, between 1 and 4 |
| `end_step` | integer | 否 / No | `4` | 结束步骤，1 到 4 / End step, between 1 and 4 |
| `step1` | object | 条件必填 / Conditionally required | 无 / None | 当 `start_step <= 1` 时必须提供 / Required when starting at step 1 |
| `step2` | object | 条件必填 / Conditionally required | 无 / None | 当执行 Step 2 时需要 / Required when Step 2 runs |
| `step3` | object | 否 / No | 空对象 / Empty object | 不传时会尽量使用上游产物 / Omitted fields are auto-filled from upstream artifacts where possible |
| `step4` | object | 否 / No | 空对象 / Empty object | 不传时会尽量使用上游产物 / Omitted fields are auto-filled from upstream artifacts where possible |

### 6.4 自动补齐规则 / Auto-fill Rules

1. 如果执行了 Step 1，`reads_parquet` 会进入内部 artifacts。 / If Step 1 runs, its output is stored as an internal `reads_parquet` artifact.
2. Step 2 如果没有显式写 `reads_parquet`，会尝试使用 Step 1 的输出。 / Step 2 uses Step 1 output when `reads_parquet` is omitted.
3. Step 3 如果没有显式写 `target_counts`，会尝试使用 Step 2 输出。 / Step 3 uses Step 2 output when `target_counts` is omitted.
4. Step 3 如果没有显式写 `mapped_reads`，会尝试使用 Step 1 输出。 / Step 3 uses Step 1 output when `mapped_reads` is omitted.
5. Step 4 如果没有显式写 `input_summary`，会尝试使用 Step 3 输出。 / Step 4 uses Step 3 output when `input_summary` is omitted.

## 7. 返回结构 / Response Structure

所有执行类接口都会返回下面这类结构。 / Every execution endpoint returns a structure like this.

```json
{
  "ok": true,
  "executed_steps": [1, 2, 3, 4],
  "artifacts": {
    "reads_parquet": "/data/reads_positions.parquet",
    "target_counts": "/data/target_counts.csv",
    "enrichment_summary": "/data/enrichment_summary.csv",
    "filtered_summary": "/data/enrichment_summary_filtered_depth_gt_10.0.csv"
  },
  "results": [
    {
      "step": 1,
      "command": ["..."],
      "returncode": 0,
      "stdout": "...",
      "stderr": "..."
    }
  ]
}
```

说明 / Notes:

1. `command` 是实际执行的命令行数组。 / `command` is the exact command array that was executed.
2. `stdout` 和 `stderr` 会原样返回。 / `stdout` and `stderr` are returned verbatim.
3. `returncode` 为 0 表示成功。 / `returncode` of 0 means success.

## 8. 常见调用示例 / Common Examples

### 8.1 只跑 Step 1 / Run Step 1 only

```bash
curl -X POST http://127.0.0.1:21888/step1 \
  -H "Content-Type: application/json" \
  -d '{
    "bam": "/data/sample.bam",
    "output": "/data/reads_positions.parquet",
    "min_mapq": 0,
    "progress_every": 1000000,
    "compression": "snappy"
  }'
```

### 8.2 从 Step 2 开始跑到 Step 4 / Start from Step 2 and run through Step 4

```bash
curl -X POST http://127.0.0.1:21888/run \
  -H "Content-Type: application/json" \
  -d '{
    "start_step": 2,
    "end_step": 4,
    "step2": {
      "reads_parquet": "/data/reads_positions.parquet",
      "target_csv": "/data/targets.csv",
      "output": "/data/target_counts.csv"
    },
    "step3": {
      "mapped_reads": "/data/reads_positions.parquet",
      "output": "/data/enrichment_summary.csv"
    },
    "step4": {
      "min_depth": 10.0,
      "output": "/data/enrichment_summary_filtered_depth_gt_10.0.csv"
    }
  }'
```

### 8.3 从 Step 1 跑到 Step 4 / Start at Step 1 and run through Step 4

```bash
curl -X POST http://127.0.0.1:21888/run \
  -H "Content-Type: application/json" \
  -d '{
    "start_step": 1,
    "end_step": 4,
    "step1": {
      "bam": "/data/sample.bam"
    },
    "step2": {
      "target_csv": "/data/targets.csv"
    },
    "step3": {},
    "step4": {
      "min_depth": 10.0
    }
  }'
```

这个例子里，`step2.reads_parquet`、`step3.target_counts`、`step3.mapped_reads`、`step4.input_summary` 都会尽量由上游自动补齐。 / In this example, `step2.reads_parquet`, `step3.target_counts`, `step3.mapped_reads`, and `step4.input_summary` are all auto-filled from upstream artifacts where possible.

## 9. 输出文件命名规则 / Output Naming Rules

1. Step 1 默认输出 `reads_positions.parquet`。 / Step 1 defaults to `reads_positions.parquet`.
2. Step 2 默认输出 `target_counts.csv`。 / Step 2 defaults to `target_counts.csv`.
3. Step 3 默认输出 `enrichment_summary.csv`。 / Step 3 defaults to `enrichment_summary.csv`.
4. Step 4 默认输出会在输入文件名后追加 `_filtered_depth_gt_<min_depth>`。 / Step 4 appends `_filtered_depth_gt_<min_depth>` to the input filename.

## 10. 错误处理 / Error Handling

如果底层 CLI 失败，API 会返回 HTTP 500，并在 `detail.result` 里带上：

- `returncode`
- `stdout`
- `stderr`
- 实际执行的 `command`

If the underlying CLI fails, the API returns HTTP 500 and includes the following in `detail.result`:

- `returncode`
- `stdout`
- `stderr`
- the exact `command` that was executed

## 11. 实际建议 / Practical Notes

1. 如果你的输入文件非常大，推荐直接调用对应单步接口，避免把不必要的步骤一起跑掉。 / For very large inputs, call the single-step endpoints directly to avoid unnecessary work.
2. 如果你要做批处理，建议把 `target_csv`、`bam` 等路径固定在统一目录下。 / For batch processing, keep `bam`, `target_csv`, and related paths in a consistent directory layout.
3. 如果后续你想把它放到 Docker 或远程机器上，监听地址和端口可以继续改成环境变量形式。 / If you later want Docker or remote deployment, the host and port can be moved to environment variables.
4. 远程访问与长连接隧道：推荐使用 `autossh` 而不是一次性的 `ssh -L`，以便在网络波动时自动重连并保持隧道稳定。

示例：在本机把远端服务的 21888 端口转发到本地 21888（使用 `autossh`）：

```bash
# 安装 autossh（Debian/Ubuntu）
sudo apt-get install -y autossh

# 建立持久隧道（在本机执行）：
autossh -M 0 -N -L 21888:127.0.0.1:21888 user@remote.host

# 然后在本地访问 API：
curl http://127.0.0.1:21888/health
```

`autossh` 会在连接断开时自动重建隧道，适合长期监控或需要随时查询任务进度的场景。

## 12. 当前实现的限制 / Current Limitations

1. 目前服务是同步执行，适合单机或轻量并发，不适合长时间占用的高并发场景。 / The service currently runs synchronously and is best for local or light-concurrency usage.
2. 现在的 `/run` 是按进程内顺序执行 CLI，没有任务队列和后台 Job 管理。 / `/run` executes CLI steps sequentially in-process and does not yet include a job queue or background job manager.
3. 如果你需要异步任务、进度查询、任务取消，我可以再继续加。 / If you need async jobs, progress polling, or cancellation, I can add those next.

附加：本次实现新增了几个轻量查询端点（在 `api_service.py` 中）：

- `GET /archive/count`：统计归档目录（默认 `/data/guozehua/worf_archive`）下的子目录数量，用来估算已归档 runs 数目。
- `GET /task/{task_id}/metadata`：查找并返回与 `task_id` 匹配的 `_step1_reads_summary.json` 元数据（项目内或归档目录）。
- `GET /task/{task_id}/status`：基于 metadata 推断已完成的步骤（1/2/3/4），适用于离线/已完成 runs 的状态查看。
- `POST /jobs`：将一次 `run` 请求提交为后台作业，返回 `job_id`。
- `GET /jobs/{job_id}` 与 `GET /jobs/{job_id}/progress`：查询后台作业详情与最新日志/进度（`/jobs/{job_id}/progress` 返回最近日志行及简单的 progress_detail）。

简单使用示例：

```bash
# 统计归档 runs 数目（默认目录）：
curl http://127.0.0.1:21888/archive/count

# 提交一个后台作业（示例 JSON 存在 file.json）：
curl -X POST http://127.0.0.1:21888/jobs -H "Content-Type: application/json" -d @file.json

# 查询作业状态/进度：
curl http://127.0.0.1:21888/jobs/<job_id>/progress
```
