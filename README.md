# WORF Benchmark NGS Pipeline / WORF 基准 NGS 流水线

[![EN](https://img.shields.io/badge/lang-EN-blue?style=flat-square&logo=google)&nbsp;](#english) [![中文](https://img.shields.io/badge/lang-%E4%B8%AD%E6%96%87-red?style=flat-square&logo=google)&nbsp;](#中文)

---

## Overview / 概览

This repository contains a small, self-hosted HTTP API wrapper and CLI for a four-step targeted sequencing (WORF) benchmark pipeline. It includes:

- CLI wrapper: `ngs_pipeline.py` — convenience entry for running steps locally.
- Step scripts: `step1_extract_reads.py`, `step2_match_targets.py`, `step3_calculate_metrics.py`, `step4_filter_results.py`.
- HTTP API service: `api_service.py` (FastAPI) exposing single-step endpoints and an orchestration endpoint `/run`.
- Archive dashboard: `archive_dashboard_server.py` + `archive_dashboard.html` to browse archived runs.
- Startup script: `start_api.sh` to run API + dashboard as background services and manage PIDs/logs.

本仓库提供一个四步的靶向测序基准流水线（WORF），并在其上实现了：

- 命令行包装脚本：`ngs_pipeline.py`，便于本机运行各步。
- 四个步骤脚本：`step1_extract_reads.py`、`step2_match_targets.py`、`step3_calculate_metrics.py`、`step4_filter_results.py`。
- HTTP API：`api_service.py`（基于 FastAPI），提供单步和编排接口（`/run`）。
- 归档面板：`archive_dashboard_server.py` + `archive_dashboard.html`，用于查看归档的 runs。
- 启动脚本：`start_api.sh` 用于后台启动/停止服务并记录 PID 与日志。

---

## Badges / 语言切换

点击上方的徽章可跳转到对应语言段落：

- English: `#english` 章节
- 中文: `#中文` 章节

---

## Quick Start (English) <!--- anchor -->

1. Create & activate a Python environment and install requirements:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. Configuration (optional):

- Edit `.env` in the project root to set `ARCHIVE_DIR` if your archive is not `/data/guozehua/worf_archive`.

3. Start services (recommended via the provided script):

Start both API and dashboard (default):

```bash
chmod +x start_api.sh
./start_api.sh
```

Start API only (HTTP service) — useful for remote environments or when you run the dashboard elsewhere:

```bash
./start_api.sh start --http-only
```

Stop services:

```bash
./start_api.sh stop
# stop API only
./start_api.sh stop --http-only
```

4. Verify services:

```bash
curl http://127.0.0.1:21888/health      # API
curl http://127.0.0.1:21887/            # Dashboard (HTML)
curl http://127.0.0.1:21887/api/runs    # Dashboard API
```

5. Recommended remote access: `autossh` to keep port-forward persistent (example below).

---

## API Endpoints (summary)

- `GET /health` — health check.
- `POST /step1`, `/step2`, `/step3`, `/step4` — run individual pipeline steps (JSON body per API docs).
- `POST /run` — orchestrate a run across steps (start_step / end_step with per-step sections).
- `POST /jobs` — submit a run as a background job (returns `job_id`).
- `GET /jobs/{job_id}` — get job status/metadata.
- `GET /jobs/{job_id}/progress` — tail latest logs and simple progress summary.
- `GET /archive/count` — count archived runs under the configured archive dir (default `/data/guozehua/worf_archive`).
- `GET /task/{task_id}/metadata` and `/task/{task_id}/status` — read generated metadata and infer completed steps.

详细请求/响应格式请参见 `API_SERVICE.md`。

---

## Archive Dashboard

The archive dashboard server serves `archive_dashboard.html` and a small JSON API under `/api/*` to list runs and download ZIPs.

Start it with the start script (or directly):

```bash
# via start script
./start_api.sh

# or directly (development)
uvicorn archive_dashboard_server:app --host 0.0.0.0 --port 21887
```

The dashboard expects to find runs under `ARCHIVE_DIR` (set via `.env` or default). It will list run directories, their artifacts, and provide per-run ZIP downloads.

---

## Autossh example (recommended for remote stable access)

Use `autossh` on your local machine to forward remote ports and keep the tunnel alive:

```bash
# install: (Debian/Ubuntu)
sudo apt-get install -y autossh

# persistently forward remote dashboard (21887) and API (21888) to local ports
autossh -M 0 -N -L 21887:127.0.0.1:21887 -L 21888:127.0.0.1:21888 user@remote.host

# then access locally:
http://127.0.0.1:21887/   # archive dashboard
http://127.0.0.1:21888/health
```

---

## Logs and troubleshooting

- Logs are written to the `logs/` directory by `start_api.sh`:
  - `logs/api.log` — API service logs
  - `logs/dashboard.log` — dashboard logs
  - `logs/api.pid`, `logs/dashboard.pid` — PID files

- Common issues:
  - Port in use: check `ps` and `logs/*.pid`; kill previous PID or change port in `start_api.sh`.
  - Missing archive dir: set `ARCHIVE_DIR` in `.env` or create the directory with proper permissions.
  - Dashboard loads but shows "加载失败": ensure `archive_dashboard_server.py` is running and reachable on port 21887.

---

## Development notes

- Use the virtual environment and run tests or quick checks by calling step scripts directly (they are executable modules):

```bash
# Step 1
python step1_extract_reads.py --bam /path/to/sample.bam --output out.parquet

# Step 2
python step2_match_targets.py --reads-parquet out.parquet --target-csv data/input_sites.csv --output counts.csv

# Step 3
python step3_calculate_metrics.py counts.csv out.parquet --output enrichment_summary.csv

# Step 4
python step4_filter_results.py enrichment_summary.csv --min-depth 10.0 --output filtered.csv
```

---

## Contributing / 贡献

欢迎提交 issue 与 PR。请遵循仓库的风格：简洁、自动化优先、尽量不破坏旧行为。

---

## License / 许可

This project is provided as-is — add your license here.

---

## 中文使用说明（详细）

见上方英文部分。本段为中文重复并补充实用示例、常见问题与运维建议。

1. 环境准备：参照 `requirements.txt`，在虚拟环境中安装依赖。
2. 启动：使用 `start_api.sh` 启动服务，若需要仅控制 HTTP 服务，请使用 `--http-only` 参数（例如 `./start_api.sh start --http-only`）。
3. 远程访问推荐：使用 `autossh` 建立稳定隧道，示例见上文。
4. 日志与 PID：服务由 `start_api.sh` 生成 `logs/*.pid` 和 `logs/*.log`，出现问题时先查看日志文件。
5. 如果需要我可以：
   - 将 JOB 存储持久化到磁盘；
   - 将 dashboard 的 API 合并到主 API 服务（21888）；
   - 添加 systemd 单元文件以便服务开机自启。

---

If you want, I can also add a `CONTRIBUTING.md`, systemd unit files, or CI step to run lint/tests automatically.
