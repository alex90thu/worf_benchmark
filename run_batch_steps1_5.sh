#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

OUTPUT_BASE="/data/lulab_commonspace/guozehua/worf_benchmark"
ARCHIVE_DIR_DEFAULT="/data/guozehua/worf_archive"

if [[ -f "$ROOT_DIR/.env" ]]; then
  # shellcheck disable=SC1091
  source "$ROOT_DIR/.env"
fi

ARCHIVE_DIR="${ARCHIVE_DIR:-$ARCHIVE_DIR_DEFAULT}"
START_INTERVAL_SECONDS="${START_INTERVAL_SECONDS:-5}"

mkdir -p "$ROOT_DIR/logs/batch_runs"

# default windows; can override with WINDOWS_CSV, e.g. "500 1000"
if [[ -n "${WINDOWS_CSV:-}" ]]; then
  read -r -a WINDOWS <<< "$WINDOWS_CSV"
else
  WINDOWS=(30)
fi

# default target csv list; can override with TARGET_CSVS_CSV or TARGET_CSV
if [[ -n "${TARGET_CSVS_CSV:-}" ]]; then
  read -r -a TARGET_CSVS <<< "$TARGET_CSVS_CSV"
elif [[ -n "${TARGET_CSV:-}" ]]; then
  TARGET_CSVS=("$TARGET_CSV")
else
  TARGET_CSVS=(
    "/data/on.csv"
    "/data/off.csv"
  )
fi
BAMS=(
  "/data/lulab_commonspace/yaozonglin/20260405WORF-T SA/00.mergeRawFq/UDI001/output_counts/03_bam/UDI001_aligned.sorted.bam"
  "/data/lulab_commonspace/yaozonglin/20260404WORF-SNAP/00.mergeRawFq/UDI001/output_counts/03_bam/UDI001_aligned.sorted.bam"
  "/data/lulab_commonspace/yaozonglin/20260127human_geneNGS/00.mergeRawFq/UDI001/output_counts/03_bam/UDI001_aligned.sorted.bam"
  "/data/lulab_commonspace/yaozonglin/20260407WORF-SNAP/00.mergeRawFq/UDI001/output_counts/03_bam/UDI001_merged_aligned.sorted.bam"
)

CONDA_ENV="${CONDA_ENV:-fenxi}"
STEP2_MODE="${STEP2_MODE:-step2_1}"
case "$STEP2_MODE" in
  step2)
    STEP2_SCRIPT="step2_match_targets.py"
    ;;
  step2_1|step2.1)
    STEP2_MODE="step2_1"
    STEP2_SCRIPT="step2_1_match_targets.py"
    ;;
  *)
    echo "ERROR: unsupported STEP2_MODE=$STEP2_MODE (allowed: step2, step2_1)" >&2
    exit 1
    ;;
esac
if ! command -v conda >/dev/null 2>&1; then
  echo "ERROR: conda command not found in PATH" >&2
  exit 1
fi
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
RUN_OUTPUT_DIR="$OUTPUT_BASE/run_${TIMESTAMP}"
mkdir -p "$RUN_OUTPUT_DIR"
PID_FILE="$ROOT_DIR/logs/batch_runs/pids_${TIMESTAMP}.txt"

echo "batch_started_at=$(date -Iseconds)" > "$PID_FILE"
echo "archive_dir=$ARCHIVE_DIR" >> "$PID_FILE"
echo "run_output_dir=$RUN_OUTPUT_DIR" >> "$PID_FILE"
echo "step2_mode=$STEP2_MODE" >> "$PID_FILE"

start_one() {
  local bam="$1"
  local window="$2"
  local target_csv="$3"

  local project_tag
  project_tag="$(echo "$bam" | awk -F'/00.mergeRawFq/' '{print $1}' | xargs basename | tr ' ' '_')"

  local bam_base
  bam_base="$(basename "$bam")"
  local sample_tag
  sample_tag="${bam_base%.bam}"
  sample_tag="${sample_tag// /_}"

  local run_tag
  local target_tag
  target_tag="$(basename "$target_csv")"
  target_tag="${target_tag%.*}"
  target_tag="${target_tag// /_}"

  run_tag="${project_tag}_${sample_tag}_${target_tag}_w${window}"
  local log_file
  log_file="$ROOT_DIR/logs/batch_runs/${run_tag}_${TIMESTAMP}.log"

  nohup bash -lc '
    set -euo pipefail
    ROOT_DIR="$1"
    CONDA_ENV="$2"
    BAM="$3"
    WINDOW="$4"
    OUTPUT_BASE="$5"
    TARGET_CSV="$6"
    ARCHIVE_DIR="$7"
    RUN_TAG="$8"
    LOG_FILE="$9"
    TIMESTAMP="${10}"
    TARGET_TAG="${11}"
    STEP2_MODE="${12}"
    STEP2_SCRIPT="${13}"

    cd "$ROOT_DIR"

    echo "[$(date -Iseconds)] START run_tag=$RUN_TAG bam=$BAM window=$WINDOW target_csv=$TARGET_CSV"

    STEP1_REQ_OUT="$OUTPUT_BASE/${RUN_TAG}_reads.parquet"
    STEP1_OUTPUT="$(conda run --no-capture-output -n "$CONDA_ENV" python step1_extract_reads.py \
      --bam "$BAM" \
      --output "$STEP1_REQ_OUT" \
      --min-mapq 30 \
      --progress-every 1000000 \
      --compression snappy \
      --target-csv "$TARGET_CSV" \
      --window "$WINDOW" \
      --step2-mode "$STEP2_MODE" \
      --task-suffix "${TARGET_TAG}_w${WINDOW}_${TIMESTAMP}" \
      --task-timestamp-source now 2>&1 | tee /dev/fd/2 | sed -n "s/^\[SUCCESS\] Export completed into //p" | tail -n1)"

    if [[ -z "$STEP1_OUTPUT" ]]; then
      echo "[$(date -Iseconds)] ERROR: failed to parse step1 output path"
      exit 1
    fi

    TASK_DIR="$(dirname "$STEP1_OUTPUT")"
    STEP2_OUTPUT="$TASK_DIR/${RUN_TAG}_target_counts.csv"
    STEP3_OUTPUT="$TASK_DIR/${RUN_TAG}_enrichment_summary.csv"
    STEP4_OUTPUT="$TASK_DIR/${RUN_TAG}_filtered.csv"

    conda run --no-capture-output -n "$CONDA_ENV" python "$STEP2_SCRIPT" \
      --reads-parquet "$STEP1_OUTPUT" \
      --target-csv "$TARGET_CSV" \
      --output "$STEP2_OUTPUT" \
      --window "$WINDOW" \
      --mapq-threshold 30

    conda run --no-capture-output -n "$CONDA_ENV" python step3_calculate_metrics.py \
      "$STEP2_OUTPUT" \
      "$STEP1_OUTPUT" \
      --output "$STEP3_OUTPUT"

    conda run --no-capture-output -n "$CONDA_ENV" python step4_filter_results.py \
      "$STEP3_OUTPUT" \
      --min-depth 0.0 \
      --output "$STEP4_OUTPUT"

    conda run --no-capture-output -n "$CONDA_ENV" python step5_archive_results.py \
      --task-dir "$TASK_DIR" \
      --archive-dir "$ARCHIVE_DIR"

    echo "[$(date -Iseconds)] DONE run_tag=$RUN_TAG task_dir=$TASK_DIR"
  ' _ "$ROOT_DIR" "$CONDA_ENV" "$bam" "$window" "$RUN_OUTPUT_DIR" "$target_csv" "$ARCHIVE_DIR" "$run_tag" "$log_file" "$TIMESTAMP" "$target_tag" "$STEP2_MODE" "$STEP2_SCRIPT" > "$log_file" 2>&1 &

  local pid=$!
  echo "pid=$pid run_tag=$run_tag window=$window target_csv=$target_csv bam=$bam log=$log_file" >> "$PID_FILE"
}

RUN_COUNT=0
for target_csv in "${TARGET_CSVS[@]}"; do
  if [[ ! -f "$target_csv" ]]; then
    echo "ERROR: target csv not found: $target_csv" >&2
    exit 1
  fi
done

for target_csv in "${TARGET_CSVS[@]}"; do
  for w in "${WINDOWS[@]}"; do
    for bam in "${BAMS[@]}"; do
      if [[ "$RUN_COUNT" -gt 0 && "$START_INTERVAL_SECONDS" -gt 0 ]]; then
        echo "stagger_wait_seconds=$START_INTERVAL_SECONDS before_next_start run_index=$((RUN_COUNT + 1))"
        sleep "$START_INTERVAL_SECONDS"
      fi

      start_one "$bam" "$w" "$target_csv"
      RUN_COUNT=$((RUN_COUNT + 1))
    done
  done
done

echo "started_runs=$RUN_COUNT" >> "$PID_FILE"
echo "pid_file=$PID_FILE"
echo "Launched $RUN_COUNT background runs. PID map: $PID_FILE"
