#!/usr/bin/env python3
"""FastAPI service for the WORF benchmark NGS pipeline.

Request format
--------------
Single-step requests use one of these shapes:

```json
{
  "bam": "/data/sample.bam",
  "output": "/data/reads_positions.parquet",
  "min_mapq": 0,
  "progress_every": 1000000,
  "compression": "snappy"
}
```

```json
{
  "reads_parquet": "/data/reads_positions.parquet",
  "target_csv": "/data/targets.csv",
  "output": "/data/target_counts.csv",
  "window": 500,
  "mapq_threshold": 30
}
```

```json
{
  "target_counts": "/data/target_counts.csv",
  "mapped_reads": "/data/reads_positions.parquet",
  "output": "/data/enrichment_summary.csv"
}
```

```json
{
  "input_summary": "/data/enrichment_summary.csv",
  "min_depth": 10.0,
  "output": "/data/enrichment_summary_filtered_depth_gt_10.0.csv"
}
```

Generic pipeline request, which can start from any step:

```json
{
  "start_step": 2,
  "end_step": 4,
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

Rules:
- If `start_step` is 1, step 1 output is automatically reused by step 2 and step 3 when those inputs are omitted.
- If `step2.output`, `step3.output`, or `step4.output` are omitted, the service assigns a sensible default.
"""

from __future__ import annotations

import subprocess
import sys
import re
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
import os
import json
import glob
import threading
import uuid
import time


ROOT_DIR = Path(__file__).resolve().parent
DEFAULT_TARGET_CSV = str(ROOT_DIR / "data" / "input_sites.csv")
PYTHON = sys.executable

app = FastAPI(
    title="WORF Benchmark NGS Pipeline API",
    version="1.0.0",
    description="Run the targeted sequencing pipeline from any step through HTTP.",
)


class CommandResult(BaseModel):
    step: int
    command: list[str]
    returncode: int
    stdout: str
    stderr: str


class Step1Request(BaseModel):
    bam: str
    output: str | None = None
    min_mapq: int = 0
    progress_every: int = 1_000_000
    compression: Literal["snappy", "gzip", "brotli", "none"] = "snappy"
    step2_mode: Literal["step2", "step2_1"] = "step2_1"


class Step2Request(BaseModel):
    reads_parquet: str | None = None
    target_csv: str = DEFAULT_TARGET_CSV
    output: str | None = None
    window: int = 500
    mapq_threshold: int = 30


class Step3Request(BaseModel):
    target_counts: str | None = None
    mapped_reads: str | None = None
    output: str | None = None


class Step4Request(BaseModel):
    input_summary: str | None = None
    min_depth: float = 0.0
    output: str | None = None


class PipelineRunRequest(BaseModel):
    start_step: int = Field(ge=1, le=4)
    end_step: int = Field(default=4, ge=1, le=4)
    step1: Step1Request | None = None
    step2: Step2Request | None = None
    step3: Step3Request | None = None
    step4: Step4Request | None = None


def _default_step1_output() -> str:
    return str(ROOT_DIR / "reads_positions.parquet")


def _default_step2_output(reads_parquet: str) -> str:
    p = Path(reads_parquet).resolve()
    stem = p.stem
    if stem.endswith("_reads"):
        out_name = f"{stem[:-len('_reads')]}_target_counts.csv"
    elif stem.endswith("_step1_reads"):
        out_name = f"{stem[:-len('_step1_reads')]}_target_counts.csv"
    elif stem == "reads_positions":
        out_name = "target_counts.csv"
    else:
        out_name = f"{stem}_target_counts.csv"
    return str(p.with_name(out_name))


def _default_step3_output(target_counts: str) -> str:
    p = Path(target_counts).resolve()
    stem = p.stem
    if stem.endswith("_target_counts"):
        out_name = f"{stem[:-len('_target_counts')]}_enrichment_summary{p.suffix}"
    elif stem == "target_counts":
        out_name = f"enrichment_summary{p.suffix}"
    else:
        out_name = f"{stem}_enrichment_summary{p.suffix}"
    return str(p.with_name(out_name))


def _default_step4_output(input_summary: str, min_depth: float) -> str:
    summary_path = Path(input_summary).resolve()
    return str(summary_path.with_name(f"{summary_path.stem}_filtered_depth_gt_{min_depth}{summary_path.suffix}"))


def _run_script(step: int, script_name: str, args: list[str]) -> CommandResult:
    command = [PYTHON, str(ROOT_DIR / script_name), *args]
    completed = subprocess.run(command, capture_output=True, text=True)
    result = CommandResult(
        step=step,
        command=command,
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )
    if completed.returncode != 0:
        raise HTTPException(
            status_code=500,
            detail={
                "step": step,
                "message": f"Step {step} failed",
                "result": result.model_dump(),
            },
        )
    return result


def _extract_step1_actual_output(result: CommandResult) -> str | None:
        """Parse step1 real parquet output path from stdout/stderr logs.

        step1 script prints lines like:
            [SUCCESS] Export completed into /abs/path/to/file.parquet
        """
        combined = f"{result.stdout}\n{result.stderr}"
        m = re.search(r"\[SUCCESS\]\s+Export completed into\s+(.+\.parquet)", combined)
        if not m:
                return None
        return m.group(1).strip()


def _resolve_step1(request: Step1Request) -> tuple[Step1Request, str]:
    output = request.output or _default_step1_output()
    request.output = output
    return request, output


def _resolve_step2(request: Step2Request, artifacts: dict[str, str]) -> tuple[Step2Request, str]:
    reads_parquet = request.reads_parquet or artifacts.get("reads_parquet")
    if not reads_parquet:
        raise HTTPException(status_code=400, detail="step2 needs reads_parquet unless step1 already produced it")
    request.reads_parquet = reads_parquet
    output = request.output or _default_step2_output(reads_parquet)
    request.output = output
    return request, output


def _resolve_step3(request: Step3Request, artifacts: dict[str, str]) -> tuple[Step3Request, str]:
    target_counts = request.target_counts or artifacts.get("target_counts")
    if not target_counts:
        raise HTTPException(status_code=400, detail="step3 needs target_counts")
    mapped_reads = request.mapped_reads or artifacts.get("reads_parquet")
    if not mapped_reads:
        raise HTTPException(status_code=400, detail="step3 needs mapped_reads unless step1 already produced it")
    request.target_counts = target_counts
    request.mapped_reads = mapped_reads
    output = request.output or _default_step3_output(target_counts)
    request.output = output
    return request, output


def _resolve_step4(request: Step4Request, artifacts: dict[str, str]) -> tuple[Step4Request, str]:
    input_summary = request.input_summary or artifacts.get("enrichment_summary")
    if not input_summary:
        raise HTTPException(status_code=400, detail="step4 needs input_summary")
    request.input_summary = input_summary
    output = request.output or _default_step4_output(input_summary, request.min_depth)
    request.output = output
    return request, output


def _run_step1(request: Step1Request) -> tuple[CommandResult, str]:
    request, output = _resolve_step1(request)
    result = _run_script(
        1,
        "step1_extract_reads.py",
        [
            "--bam",
            request.bam,
            "--output",
            output,
            "--min-mapq",
            str(request.min_mapq),
            "--progress-every",
            str(request.progress_every),
            "--compression",
            request.compression,
            "--step2-mode",
            request.step2_mode,
        ],
    )
    actual_output = _extract_step1_actual_output(result) or output
    return result, actual_output


def _run_step2(request: Step2Request, artifacts: dict[str, str]) -> tuple[CommandResult, str]:
    request, output = _resolve_step2(request, artifacts)
    result = _run_script(
        2,
        "step2_1_match_targets.py",
        [
            "--reads-parquet",
            request.reads_parquet or "",
            "--target-csv",
            request.target_csv,
            "--output",
            output,
            "--window",
            str(request.window),
            "--mapq-threshold",
            str(request.mapq_threshold),
        ],
    )
    return result, output


def _run_step3(request: Step3Request, artifacts: dict[str, str]) -> tuple[CommandResult, str]:
    request, output = _resolve_step3(request, artifacts)
    result = _run_script(
        3,
        "step3_calculate_metrics.py",
        [
            request.target_counts or "",
            request.mapped_reads or "",
            "--output",
            output,
        ],
    )
    return result, output


def _run_step4(request: Step4Request, artifacts: dict[str, str]) -> tuple[CommandResult, str]:
    request, output = _resolve_step4(request, artifacts)
    args = [request.input_summary or "", "--min-depth", str(request.min_depth)]
    if request.output:
        args.extend(["--output", output])
    result = _run_script(4, "step4_filter_results.py", args)
    return result, output


def run_pipeline(request: PipelineRunRequest) -> dict[str, object]:
    if request.start_step > request.end_step:
        raise HTTPException(status_code=400, detail="start_step must be less than or equal to end_step")

    artifacts: dict[str, str] = {}
    results: list[CommandResult] = []

    for step in range(request.start_step, request.end_step + 1):
        if step == 1:
            if request.step1 is None:
                raise HTTPException(status_code=400, detail="step1 configuration is required when start_step <= 1")
            result, output = _run_step1(request.step1)
            artifacts["reads_parquet"] = output
        elif step == 2:
            step_request = request.step2
            if step_request is None:
                raise HTTPException(status_code=400, detail="step2 configuration is required")
            result, output = _run_step2(step_request, artifacts)
            artifacts["target_counts"] = output
        elif step == 3:
            step_request = request.step3 or Step3Request()
            result, output = _run_step3(step_request, artifacts)
            artifacts["enrichment_summary"] = output
        else:
            step_request = request.step4 or Step4Request()
            result, output = _run_step4(step_request, artifacts)
            artifacts["filtered_summary"] = output

        results.append(result)

    return {
        "ok": True,
        "executed_steps": [item.step for item in results],
        "artifacts": artifacts,
        "results": [item.model_dump() for item in results],
    }


def _find_task_metadata(task_id: str) -> tuple[str | None, dict | None]:
    # Search for *_step1_reads_summary.json under the project root and the archive dir
    search_roots = [ROOT_DIR, Path("/data/guozehua/worf_archive")]
    for root in search_roots:
        try:
            if not root:
                continue
            pattern = str(root / "**" / f"{task_id}*_step1_reads_summary.json")
            matches = glob.glob(pattern, recursive=True)
            if matches:
                # return first match
                path = matches[0]
                try:
                    with open(path, "r", encoding="utf-8") as jf:
                        payload = json.load(jf)
                    return path, payload
                except Exception:
                    continue
        except Exception:
            continue
    return None, None


@app.get("/archive/count")
def api_archive_count(path: str = "/data/guozehua/worf_archive") -> dict[str, object]:
    """Return number of archived run directories under `path`.

    Default path is `/data/guozehua/worf_archive` as requested.
    """
    if not os.path.exists(path):
        return {"ok": True, "archive_dir": path, "count": 0}
    try:
        count = sum(1 for entry in os.scandir(path) if entry.is_dir())
    except Exception:
        raise HTTPException(status_code=500, detail=f"Failed to read archive dir: {path}")
    return {"ok": True, "archive_dir": path, "count": int(count)}


@app.get("/task/{task_id}/metadata")
def api_task_metadata(task_id: str) -> dict[str, object]:
    """Return the step1 metadata JSON for a given task_id if available."""
    meta_path, payload = _find_task_metadata(task_id)
    if not payload:
        raise HTTPException(status_code=404, detail=f"Metadata for task '{task_id}' not found")
    return {"ok": True, "task_id": task_id, "metadata_path": meta_path, "metadata": payload}


@app.get("/task/{task_id}/status")
def api_task_status(task_id: str) -> dict[str, object]:
    """Infer completed steps for a given task_id from metadata JSON.

    This is a lightweight status view that inspects the metadata JSON files
    the step scripts write/augment. It does not track live running progress
    but indicates which steps have produced artifacts in metadata.
    """
    meta_path, payload = _find_task_metadata(task_id)
    if not payload:
        raise HTTPException(status_code=404, detail=f"Metadata for task '{task_id}' not found")
    task_key = next(iter(payload.keys()))
    record = payload.get(task_key, {})
    artifacts = record.get("artifacts", {})
    params = record.get("params", {})

    completed_steps: list[int] = []
    # Step 1: presence of step1 params or step1-produced fields
    if params.get("step1") or record.get("created_at") or record.get("stats"):
        completed_steps.append(1)
    # Step 2: artifact or params
    if artifacts.get("step2_output") or params.get("step2"):
        completed_steps.append(2)
    # Step 3
    if artifacts.get("step3_output") or params.get("step3"):
        completed_steps.append(3)
    # Step 4
    if artifacts.get("step4_output") or params.get("step4"):
        completed_steps.append(4)

    return {"ok": True, "task_id": task_id, "completed_steps": completed_steps, "metadata_path": meta_path}


# ------------------ Background job support ------------------
JOB_STORE: dict[str, dict] = {}
JOB_LOCK = threading.Lock()


def _run_script_for_job(step: int, script_name: str, args: list[str], job: dict) -> CommandResult:
    command = [PYTHON, str(ROOT_DIR / script_name), *args]
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    combined_lines: list[str] = []
    try:
        if proc.stdout:
            for line in proc.stdout:
                line = line.rstrip("\n")
                combined_lines.append(line)
                # append to job log (keep bounded size)
                with JOB_LOCK:
                    job.setdefault("log_lines", []).append(line)
                    if len(job["log_lines"]) > 1000:
                        job["log_lines"] = job["log_lines"][-1000:]
                    job["last_update"] = time.time()
                    # simple progress heuristic: capture processed counts from step1
                    if step == 1:
                        m = re.search(r"Processed ([0-9,]+) records", line)
                        if m:
                            try:
                                n = int(m.group(1).replace(",", ""))
                                job.setdefault("progress_detail", {})["processed_records"] = n
                            except Exception:
                                pass
                # continue streaming
        ret = proc.wait()
    except Exception:
        proc.kill()
        ret = proc.wait()

    combined = "\n".join(combined_lines)
    result = CommandResult(
        step=step,
        command=command,
        returncode=ret,
        stdout=combined,
        stderr="",
    )
    # store final stdout into job
    with JOB_LOCK:
        job.setdefault("results", []).append(result.model_dump())
    if ret != 0:
        with JOB_LOCK:
            job["status"] = "failed"
            job["end_time"] = time.time()
        raise HTTPException(
            status_code=500,
            detail={
                "step": step,
                "message": f"Step {step} failed",
                "result": result.model_dump(),
            },
        )
    return result


def _run_pipeline_background(job_id: str, request: PipelineRunRequest):
    job = JOB_STORE[job_id]
    with JOB_LOCK:
        job["status"] = "running"
        job["start_time"] = time.time()
    artifacts: dict[str, str] = {}
    results: list[CommandResult] = []
    try:
        for step in range(request.start_step, request.end_step + 1):
            with JOB_LOCK:
                job["current_step"] = step
                job["step_status"] = "running"
            if step == 1:
                if request.step1 is None:
                    raise HTTPException(status_code=400, detail="step1 configuration is required when start_step <= 1")
                # resolve and run
                req, output = _resolve_step1(request.step1)
                result = _run_script_for_job(1, "step1_extract_reads.py", ["--bam", req.bam, "--output", output, "--min-mapq", str(req.min_mapq), "--progress-every", str(req.progress_every), "--compression", req.compression, "--step2-mode", req.step2_mode], job)
                actual_output = _extract_step1_actual_output(result) or output
                artifacts["reads_parquet"] = actual_output
            elif step == 2:
                step_request = request.step2
                if step_request is None:
                    raise HTTPException(status_code=400, detail="step2 configuration is required")
                # resolve using artifacts
                req, output = _resolve_step2(step_request, artifacts)
                result = _run_script_for_job(2, "step2_1_match_targets.py", ["--reads-parquet", req.reads_parquet or "", "--target-csv", req.target_csv, "--output", output, "--window", str(req.window), "--mapq-threshold", str(req.mapq_threshold)], job)
                artifacts["target_counts"] = output
            elif step == 3:
                step_request = request.step3 or Step3Request()
                req, output = _resolve_step3(step_request, artifacts)
                result = _run_script_for_job(3, "step3_calculate_metrics.py", [req.target_counts or "", req.mapped_reads or "", "--output", output], job)
                artifacts["enrichment_summary"] = output
            else:
                step_request = request.step4 or Step4Request()
                req, output = _resolve_step4(step_request, artifacts)
                args = [req.input_summary or "", "--min-depth", str(req.min_depth)]
                if req.output:
                    args.extend(["--output", output])
                result = _run_script_for_job(4, "step4_filter_results.py", args, job)
                artifacts["filtered_summary"] = output

            results.append(result)
            with JOB_LOCK:
                job.setdefault("executed_steps", []).append(result.step)
                job.setdefault("artifacts", {}).update(artifacts)
                job.setdefault("results", []).append(result.model_dump())
                job["step_status"] = "completed"
                job["last_update"] = time.time()

        with JOB_LOCK:
            job["status"] = "completed"
            job["end_time"] = time.time()
    except HTTPException as he:
        with JOB_LOCK:
            job["status"] = "failed"
            job["error"] = he.detail
            job["end_time"] = time.time()
    except Exception as e:
        with JOB_LOCK:
            job["status"] = "failed"
            job["error"] = str(e)
            job["end_time"] = time.time()


@app.post("/jobs")
def api_create_job(request: PipelineRunRequest) -> dict[str, object]:
    """Submit a pipeline run as a background job. Returns a job_id for polling."""
    job_id = uuid.uuid4().hex
    job = {
        "id": job_id,
        "status": "pending",
        "created_at": time.time(),
        "request": request.model_dump(),
    }
    with JOB_LOCK:
        JOB_STORE[job_id] = job
    thread = threading.Thread(target=_run_pipeline_background, args=(job_id, request), daemon=True)
    thread.start()
    return {"ok": True, "job_id": job_id}


@app.get("/jobs/{job_id}")
def api_get_job(job_id: str) -> dict[str, object]:
    with JOB_LOCK:
        job = JOB_STORE.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        # return a shallow copy
        out = job.copy()
        # convert times
        if "created_at" in out:
            out["created_at"] = out["created_at"]
        return {"ok": True, "job": out}


@app.get("/jobs/{job_id}/progress")
def api_get_job_progress(job_id: str, tail: int = 200) -> dict[str, object]:
    with JOB_LOCK:
        job = JOB_STORE.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        log_lines = job.get("log_lines", [])
        return {
            "ok": True,
            "job_id": job_id,
            "status": job.get("status"),
            "current_step": job.get("current_step"),
            "step_status": job.get("step_status"),
            "progress_detail": job.get("progress_detail", {}),
            "last_lines": log_lines[-tail:],
        }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/step1")
def api_step1(request: Step1Request) -> dict[str, object]:
    result, output = _run_step1(request)
    return {"ok": True, "output": output, "result": result.model_dump()}


@app.post("/step2")
def api_step2(request: Step2Request) -> dict[str, object]:
    result, output = _run_step2(request, {})
    return {"ok": True, "output": output, "result": result.model_dump()}


@app.post("/step3")
def api_step3(request: Step3Request) -> dict[str, object]:
    result, output = _run_step3(request, {})
    return {"ok": True, "output": output, "result": result.model_dump()}


@app.post("/step4")
def api_step4(request: Step4Request) -> dict[str, object]:
    result, output = _run_step4(request, {})
    return {"ok": True, "output": output, "result": result.model_dump()}


@app.post("/run")
def api_run(request: PipelineRunRequest) -> dict[str, object]:
    return run_pipeline(request)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api_service:app", host="127.0.0.1", port=21888, reload=False)