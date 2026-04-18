#!/usr/bin/env python3
from __future__ import annotations

import io
import json
import os
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse


ROOT_DIR = Path(__file__).resolve().parent
HTML_FILE = ROOT_DIR / "archive_dashboard.html"
DEFAULT_ARCHIVE_ROOT = Path("/data/guozehua/worf_archive")


def _read_env_archive_root() -> Path:
    env_path = ROOT_DIR / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip() == "ARCHIVE_DIR":
                return Path(value.strip())
    return DEFAULT_ARCHIVE_ROOT


ARCHIVE_ROOT = _read_env_archive_root()

app = FastAPI(title="WORF Archive Dashboard", version="1.0.0")


@dataclass
class RunRecord:
    name: str
    path: str
    mtime: float
    size: int
    file_count: int
    parquet_count: int
    json_count: int
    has_enrichment_summary: bool
    has_target_counts: bool
    has_filtered: bool
    has_json: bool
    window: str

    @property
    def size_human(self) -> str:
        size = float(self.size)
        for unit in ["B", "KB", "MB", "GB", "TB"]:
            if size < 1024 or unit == "TB":
                if unit == "B":
                    return f"{int(size)} {unit}"
                return f"{size:.2f} {unit}"
            size /= 1024
        return f"{self.size} B"

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": self.path,
            "mtime": self.mtime,
            "size": self.size,
            "size_human": self.size_human,
            "file_count": self.file_count,
            "parquet_count": self.parquet_count,
            "json_count": self.json_count,
            "has_enrichment_summary": self.has_enrichment_summary,
            "has_target_counts": self.has_target_counts,
            "has_filtered": self.has_filtered,
            "has_json": self.has_json,
            "window": self.window,
            "artifacts": _artifact_summary(self.path),
        }


def _artifact_summary(run_path: str) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    try:
        for item in sorted(Path(run_path).iterdir()):
            if item.is_file():
                if item.name.endswith(".parquet"):
                    kind = "parquet"
                elif item.name.endswith(".csv"):
                    kind = "csv"
                elif item.name.endswith(".json"):
                    kind = "json"
                elif item.name.endswith(".txt"):
                    kind = "txt"
                else:
                    kind = "file"
                entries.append({"name": item.name, "type": kind})
    except Exception:
        pass
    return entries


def _walk_run_dir(run_dir: Path) -> RunRecord:
    file_count = 0
    size = 0
    parquet_count = 0
    json_count = 0
    has_enrichment_summary = False
    has_target_counts = False
    has_filtered = False
    has_json = False

    for p in run_dir.rglob("*"):
        if p.is_file():
            file_count += 1
            try:
                size += p.stat().st_size
            except OSError:
                pass
            lower = p.name.lower()
            if lower.endswith(".parquet"):
                parquet_count += 1
            if lower.endswith(".json"):
                json_count += 1
                has_json = True
            if lower.endswith("_enrichment_summary.csv"):
                has_enrichment_summary = True
            if lower.endswith("_target_counts.csv"):
                has_target_counts = True
            if lower.endswith("_filtered.csv"):
                has_filtered = True

    try:
        mtime = run_dir.stat().st_mtime
    except OSError:
        mtime = 0.0

    m = None
    if run_dir.name.endswith(tuple(str(x) for x in range(10))):
        m = run_dir.name.rsplit("_w", 1)
    window = run_dir.name.split("_w")[-1] if "_w" in run_dir.name else "-"

    return RunRecord(
        name=run_dir.name,
        path=str(run_dir),
        mtime=mtime,
        size=size,
        file_count=file_count,
        parquet_count=parquet_count,
        json_count=json_count,
        has_enrichment_summary=has_enrichment_summary,
        has_target_counts=has_target_counts,
        has_filtered=has_filtered,
        has_json=has_json,
        window=window,
    )


def _list_runs() -> list[RunRecord]:
    if not ARCHIVE_ROOT.exists():
        return []
    runs: list[RunRecord] = []
    for entry in sorted(ARCHIVE_ROOT.iterdir(), key=lambda p: p.name):
        if entry.is_dir():
            runs.append(_walk_run_dir(entry))
    return runs


def _zip_dir_to_buffer(src_dir: Path, arcname: str | None = None) -> io.BytesIO:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        root_name = arcname or src_dir.name
        for path in src_dir.rglob("*"):
            if path.is_file() and not path.name.lower().endswith(".zip"):
                zf.write(path, arcname=str(Path(root_name) / path.relative_to(src_dir)))
    buffer.seek(0)
    return buffer


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    if not HTML_FILE.exists():
        raise HTTPException(status_code=500, detail="dashboard HTML file missing")
    return HTMLResponse(HTML_FILE.read_text(encoding="utf-8"))


@app.get("/api/runs")
def api_runs() -> JSONResponse:
    runs = [r.as_dict() for r in _list_runs()]
    return JSONResponse({"archive_root": str(ARCHIVE_ROOT), "count": len(runs), "runs": runs})


@app.get("/api/download/{run_name}")
def api_download_run(run_name: str):
    run_dir = ARCHIVE_ROOT / run_name
    if not run_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Run not found: {run_name}")

    buffer = _zip_dir_to_buffer(run_dir)
    filename = f"{run_name}.zip"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    return StreamingResponse(buffer, media_type="application/zip", headers=headers)


@app.get("/api/download-batch")
def api_download_batch(runs: str = Query(..., description="Comma-separated run names")):
    names = [r.strip() for r in runs.split(",") if r.strip()]
    if not names:
        raise HTTPException(status_code=400, detail="No runs selected")

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for run_name in names:
            run_dir = ARCHIVE_ROOT / run_name
            if not run_dir.is_dir():
                continue
            for path in run_dir.rglob("*"):
                if path.is_file() and not path.name.lower().endswith(".zip"):
                    zf.write(path, arcname=str(Path(run_name) / path.relative_to(run_dir)))
    buffer.seek(0)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"worf_archive_batch_{ts}.zip"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    return StreamingResponse(buffer, media_type="application/zip", headers=headers)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("archive_dashboard_server:app", host="0.0.0.0", port=21887, reload=False)