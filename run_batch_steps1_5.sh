#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

OUTPUT_BASE="/data/lulab_commonspace/guozehua/worf_benchmark"
TARGET_CSV_DEFAULT="$ROOT_DIR/data/unmarked_sites_annotated_with_gtf_plus.csv"
ARCHIVE_DIR_DEFAULT="/data/guozehua/worf_archive"

if [[ -f "$ROOT_DIR/.env" ]]; then
  # shellcheck disable=SC1091
  source "$ROOT_DIR/.env"
fi

ARCHIVE_DIR="${ARCHIVE_DIR:-$ARCHIVE_DIR_DEFAULT}"
TARGET_CSV="${TARGET_CSV:-$TARGET_CSV_DEFAULT}"
START_INTERVAL_SECONDS="${START_INTERVAL_SECONDS:-5}"

mkdir -p "$ROOT_DIR/logs/batch_runs"

# default windows; can override with WINDOWS_CSV, e.g. "500 1000"
if [[ -n "${WINDOWS_CSV:-}" ]]; then
  read -r -a WINDOWS <<< "$WINDOWS_CSV"
else
  WINDOWS=(150 200 300 500 1000)
fi
BAMS=(
  "/data/lulab_commonspace/yaozonglin/20260405WORF-T SA/00.mergeRawFq/UDI001/output_counts/03_bam/UDI001_aligned.sorted.bam"
  "/data/lulab_commonspace/yaozonglin/20260404WORF-SNAP/00.mergeRawFq/UDI001/output_counts/03_bam/UDI001_aligned.sorted.bam"
  "/data/lulab_commonspace/yaozonglin/20260127human_geneNGS/00.mergeRawFq/UDI001/output_counts/03_bam/UDI001_aligned.sorted.bam"
  "/data/lulab_commonspace/yaozonglin/20260407WORF-SNAP/00.mergeRawFq/UDI001/output_counts/03_bam/UDI001_merged_aligned.sorted.bam"
)

PYTHON_BIN="${PYTHON_BIN:-python}"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
PID_FILE="$ROOT_DIR/logs/batch_runs/pids_${TIMESTAMP}.txt"

echo "batch_started_at=$(date -Iseconds)" > "$PID_FILE"
echo "archive_dir=$ARCHIVE_DIR" >> "$PID_FILE"

start_one() {
  local bam="$1"
  local window="$2"

  local project_tag
  project_tag="$(echo "$bam" | awk -F'/00.mergeRawFq/' '{print $1}' | xargs basename | tr ' ' '_')"

  local bam_base
  bam_base="$(basename "$bam")"
  local sample_tag
  sample_tag="${bam_base%.bam}"
  sample_tag="${sample_tag// /_}"

  local run_tag
  run_tag="${project_tag}_${sample_tag}_w${window}"
  local log_file
  log_file="$ROOT_DIR/logs/batch_runs/${run_tag}_${TIMESTAMP}.log"

  nohup bash -lc '
    set -euo pipefail
    ROOT_DIR="$1"
    PYTHON_BIN="$2"
    BAM="$3"
    WINDOW="$4"
    OUTPUT_BASE="$5"
    TARGET_CSV="$6"
    ARCHIVE_DIR="$7"
    RUN_TAG="$8"
    LOG_FILE="$9"
    TIMESTAMP="${10}"

    cd "$ROOT_DIR"

    echo "[$(date -Iseconds)] START run_tag=$RUN_TAG bam=$BAM window=$WINDOW"

    STEP1_REQ_OUT="$OUTPUT_BASE/${RUN_TAG}_reads.parquet"
    STEP1_OUTPUT="$($PYTHON_BIN step1_extract_reads.py \
      --bam "$BAM" \
      --output "$STEP1_REQ_OUT" \
      --min-mapq 30 \
      --progress-every 1000000 \
      --compression snappy \
      --task-suffix "w${WINDOW}_${TIMESTAMP}" \
      --task-timestamp-source now 2>&1 | tee /dev/fd/2 | sed -n "s/^\[SUCCESS\] Export completed into //p" | tail -n1)"

    if [[ -z "$STEP1_OUTPUT" ]]; then
      echo "[$(date -Iseconds)] ERROR: failed to parse step1 output path"
      exit 1
    fi

    TASK_DIR="$(dirname "$STEP1_OUTPUT")"
    STEP2_OUTPUT="$TASK_DIR/${RUN_TAG}_target_counts.csv"
    STEP3_OUTPUT="$TASK_DIR/${RUN_TAG}_enrichment_summary.csv"
    STEP4_OUTPUT="$TASK_DIR/${RUN_TAG}_filtered.csv"

    $PYTHON_BIN step2_match_targets.py \
      --reads-parquet "$STEP1_OUTPUT" \
      --target-csv "$TARGET_CSV" \
      --output "$STEP2_OUTPUT" \
      --window "$WINDOW" \
      --mapq-threshold 30

    $PYTHON_BIN step3_calculate_metrics.py \
      "$STEP2_OUTPUT" \
      "$STEP1_OUTPUT" \
      --output "$STEP3_OUTPUT"

    $PYTHON_BIN step4_filter_results.py \
      "$STEP3_OUTPUT" \
      --min-depth 0.0 \
      --output "$STEP4_OUTPUT"

    $PYTHON_BIN step5_archive_results.py \
      --task-dir "$TASK_DIR" \
      --archive-dir "$ARCHIVE_DIR"

    echo "[$(date -Iseconds)] DONE run_tag=$RUN_TAG task_dir=$TASK_DIR"
  ' _ "$ROOT_DIR" "$PYTHON_BIN" "$bam" "$window" "$OUTPUT_BASE" "$TARGET_CSV" "$ARCHIVE_DIR" "$run_tag" "$log_file" "$TIMESTAMP" > "$log_file" 2>&1 &

  local pid=$!
  echo "pid=$pid run_tag=$run_tag window=$window bam=$bam log=$log_file" >> "$PID_FILE"
}

RUN_COUNT=0
for w in "${WINDOWS[@]}"; do
  for bam in "${BAMS[@]}"; do
    if [[ "$RUN_COUNT" -gt 0 && "$START_INTERVAL_SECONDS" -gt 0 ]]; then
      echo "stagger_wait_seconds=$START_INTERVAL_SECONDS before_next_start run_index=$((RUN_COUNT + 1))"
      sleep "$START_INTERVAL_SECONDS"
    fi

    start_one "$bam" "$w"
    RUN_COUNT=$((RUN_COUNT + 1))
  done
done

echo "started_runs=$RUN_COUNT" >> "$PID_FILE"
echo "pid_file=$PID_FILE"
echo "Launched $RUN_COUNT background runs. PID map: $PID_FILE"
