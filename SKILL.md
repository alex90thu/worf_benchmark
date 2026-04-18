# WORF Benchmark Skill

用于分析靶向测序（Targeted Sequencing）数据的四步流水线工具。

## 何时使用

当用户提到以下内容时使用此 Skill：
- NGS 数据分析
- 靶向测序分析
- 富集测序（enrichment sequencing）
- BAM 文件分析
- on-target rate / 富集倍数计算
- reads 与目标基因匹配
- WORF benchmark 测试

## 流水线概述

```
BAM 文件 → Step 1 (提取 reads 区间) → Step 2 (匹配靶区) → Step 3 (计算指标) → Step 4 (过滤)
```

### 脚本位置

流水线脚本位于 `~/.openclaw/extensions/openclaw-lark/skills/worf_benchmark/` 目录：

| 文件 | 功能 |
|------|------|
| `step1_extract_reads.py` | 从 BAM 提取 reads 区间到 **Parquet**（使用 pysam） |
| `step2_match_targets.py` | 将 **Parquet** reads 与目标基因/位点匹配 |
| `step3_calculate_metrics.py` | 计算富集指标（on-target rate、深度、富集倍数）|
| `step4_filter_results.py` | 按深度阈值过滤结果 |
| `ngs_pipeline.py` | 统一 CLI 入口 |

原始脚本备份位于 `/mnt/NGS-step/`

---

## CLI 使用方法

推荐使用统一的 CLI 入口 `ngs_pipeline.py`：

```bash
cd ~/.openclaw/extensions/openclaw-lark/skills/worf_benchmark/
python ngs_pipeline.py <step> [options]
```

### Step 1: 提取 reads 区间

```bash
python ngs_pipeline.py step1 \
    --bam /path/to/input.bam \
    --output reads_positions.parquet \
    --min-mapq 30 \
    --compression snappy
```

**参数说明**：

| 参数 | 必需 | 默认值 | 说明 |
|------|------|--------|------|
| `--bam` | ✅ 是 | - | 输入 BAM 文件路径 |
| `--output` | 否 | `reads_positions.parquet` | 输出 **Parquet** 文件路径 |
| `--min-mapq` | 否 | `0` | 最小 MAPQ 阈值 |
| `--progress-every` | 否 | `1000000` | 每处理 N 条记录打印进度 |
| `--compression` | 否 | `snappy` | Parquet 压缩方式 (snappy/gzip/brotli/none) |

**输出**：
- `reads_positions.parquet` - reads 数据（Parquet 格式）
- `reads_positions_summary.txt` - 统计信息

**依赖**：pysam（无需 samtools）

---

### Step 2: 匹配靶区

```bash
python ngs_pipeline.py step2 \
    --reads-parquet reads_positions.parquet \
    --target-csv targets.csv \
    --output hits.csv \
    --window 500 \
    --mapq-threshold 30
```

**参数说明**：

| 参数 | 必需 | 默认值 | 说明 |
|------|------|--------|------|
| `--reads-parquet` | ✅ 是 | - | Step1 输出的 **Parquet** 文件 |
| `--target-csv` | ✅ 是 | - | 目标基因/位点 CSV 文件 |
| `--output` | ✅ 是 | - | 输出命中计数 CSV 文件 |
| `--window` | 否 | `500` | 单点位点的扩窗大小 (bp) |
| `--mapq-threshold` | 否 | `30` | 最小 MAPQ 阈值 |

**Target CSV 格式要求**：

必需列（任选其一组合）：
- `chromosome` + `start` + `end`（区间）
- `chromosome` + `position`（单点，自动 ±window 扩窗）

可选列：`gene_name` / `gene` / `name` / `symbol`

---

### Step 3: 计算富集指标

```bash
python ngs_pipeline.py step3 \
    target_counts.csv \
    reads_positions.parquet \
    --output summary.csv
```

**参数说明**：

| 参数 | 必需 | 默认值 | 说明 |
|------|------|--------|------|
| `target_counts` | ✅ 是 | - | Step2 输出的目标命中计数 CSV（位置参数） |
| `mapped_reads` | ✅ 是 | - | Step1 输出的 **Parquet** 文件（位置参数） |
| `--output` | 否 | 同目录 `enrichment_summary.csv` | 输出 enrichment summary 文件 |

**支持输入格式**：mapped_reads 支持 CSV 或 Parquet（自动检测）

**输出指标**：

| 指标 | 说明 |
|------|------|
| On-target Rate | 命中靶区的 reads 比例 |
| Average Target Depth | 靶区平均测序深度 |
| Average Background Depth | 背景区域平均深度 |
| Enrichment Fold (SNR) | 富集倍数（信噪比）|

---

### Step 4: 按深度过滤

```bash
python ngs_pipeline.py step4 \
    summary.csv \
    --min-depth 10.0 \
    --output filtered.csv
```

**参数说明**：

| 参数 | 必需 | 默认值 | 说明 |
|------|------|--------|------|
| `input_csv` | ✅ 是 | - | Step3 输出的 enrichment_summary.csv（位置参数） |
| `--min-depth` | 否 | `0.0` | 最小平均靶区深度阈值 |
| `--output` | 否 | 自动命名 | 输出过滤后 CSV 文件 |

---

## 环境配置

**Python 环境**（测试通过）：
```bash
/data/conda-envs/py311/bin/python
/data/conda-envs/py311/bin/pip install pandas pyarrow pysam
```

**依赖**：
- Python 3.8+
- pandas
- pyarrow
- pysam（直接读取 BAM，无需 samtools）

---

## 已有结果示例

`/mnt/NGS-step/summary/` 目录下已有分析结果：

- `SAbeads_enrichment_summary.csv`
- `SNAPbeads_enrichment_summary.csv`
- `control_enrichment_summary.csv`

---

## 测试结果

**BAM 测试** (`/mnt/yaozonglin/20260204/03_bam/UDI001_aligned.sorted.bam`, 3.2GB)：

| 步骤 | 输入 | 输出 | 耗时 |
|------|------|------|------|
| Step1 | BAM (23M reads) | Parquet (4.4M rows, 101MB) | ~36秒 |
| Step2 | Parquet + 5 targets | hits.csv | ~2分钟 |
| Step3 | hits.csv + Parquet | summary.csv | <5秒 |
| Step4 | summary.csv (depth>0.1) | filtered.csv | <1秒 |

**统计**：
- Total Mapped Reads: 11,577,645
- High MAPQ (>30): 4,640,162
- On-target Rate: ~0.00%（测试 target 随机选取）