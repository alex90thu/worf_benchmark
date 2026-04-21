#!/usr/bin/env python3
"""
WORF Benchmark NGS Pipeline CLI
靶向测序（Targeted Sequencing）四步流水线
"""
import argparse
import sys
from pathlib import Path


DEFAULT_TARGET_CSV = str(Path(__file__).resolve().parent / "data" / "input_sites.csv")

def step1(args):
    """Step 1: 从 BAM 提取 reads 区间 (Parquet)"""
    import subprocess
    cmd = [
        "python", "step1_extract_reads.py",
        "--bam", args.bam,
        "--output", args.output,
        "--min-mapq", str(args.min_mapq),
        "--progress-every", str(args.progress_every),
        "--compression", args.compression,
        "--step2-mode", args.step2_mode,
    ]
    print(f"[Step1] Executing: {' '.join(cmd)}")
    subprocess.run(cmd)

def step2(args):
    """Step 2: 将 reads 与目标基因匹配"""
    import subprocess
    cmd = [
        "python", "step2_1_match_targets.py",
        "--reads-parquet", args.reads_parquet,
        "--target-csv", args.target_csv,
        "--output", args.output,
        "--window", str(args.window),
        "--mapq-threshold", str(args.mapq_threshold)
    ]
    print(f"[Step2] Executing: {' '.join(cmd)}")
    subprocess.run(cmd)

def step3(args):
    """Step 3: 计算富集指标"""
    import subprocess
    cmd = [
        "python", "step3_calculate_metrics.py",
        args.target_counts,
        args.mapped_reads
    ]
    if args.output:
        cmd.extend(["--output", args.output])
    print(f"[Step3] Executing: {' '.join(cmd)}")
    subprocess.run(cmd)

def step4(args):
    """Step 4: 按深度阈值过滤结果"""
    import subprocess
    cmd = [
        "python", "step4_filter_results.py",
        args.input_csv,
        "--min-depth", str(args.min_depth)
    ]
    if args.output:
        cmd.extend(["--output", args.output])
    print(f"[Step4] Executing: {' '.join(cmd)}")
    subprocess.run(cmd)

def main():
    parser = argparse.ArgumentParser(
        description="WORF Benchmark NGS Pipeline - 靶向测序四步流水线",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例用法:
  # Step 1: 提取 reads (输出 Parquet)
  python ngs_pipeline.py step1 --bam sample.bam --output reads.parquet --min-mapq 30

  # Step 2: 匹配靶区 (输入 Parquet)
  python ngs_pipeline.py step2 --reads-parquet reads.parquet --target-csv targets.csv --output hits.csv

  # Step 3: 计算指标
  python ngs_pipeline.py step3 target_counts.csv mapped_reads.parquet --output summary.csv

  # Step 4: 过滤结果
  python ngs_pipeline.py step4 summary.csv --min-depth 10.0 --output filtered.csv
        """
    )
    subparsers = parser.add_subparsers(dest="step", help="流水线步骤")

    # ========== Step 1 ==========
    p1 = subparsers.add_parser("step1", help="从 BAM 提取 reads 区间 (输出 Parquet)")
    p1.add_argument("--bam", required=True, help="输入 BAM 文件路径（必需）")
    p1.add_argument("--output", default="reads_positions.parquet", help="输出 Parquet 文件路径（默认: reads_positions.parquet）")
    p1.add_argument("--min-mapq", type=int, default=0, help="最小 MAPQ 阈值（默认: 0）")
    p1.add_argument("--progress-every", type=int, default=1000000, help="每处理 N 条记录打印一次进度（默认: 1000000）")
    p1.add_argument("--compression", default="snappy", choices=["snappy", "gzip", "brotli", "none"], help="Parquet 压缩方式（默认: snappy）")
    p1.add_argument("--step2-mode", default="step2_1", choices=["step2", "step2_1"], help="记录默认step2路线（默认: step2_1）")
    p1.set_defaults(func=step1)

    # ========== Step 2 ==========
    p2 = subparsers.add_parser("step2", help="将 reads (Parquet) 与目标基因/位点匹配")
    p2.add_argument("--reads-parquet", required=True, help="Step1 输出的 reads Parquet 文件路径（必需）")
    p2.add_argument("--target-csv", default=DEFAULT_TARGET_CSV, help=f"目标基因/位点 CSV 文件路径（默认: {DEFAULT_TARGET_CSV}）")
    p2.add_argument("--output", required=True, help="输出命中计数 CSV 文件路径（必需）")
    p2.add_argument("--window", type=int, default=500, help="单点位点的扩窗大小，单位 bp（默认: 500）")
    p2.add_argument("--mapq-threshold", type=int, default=30, help="最小 MAPQ 阈值（默认: 30）")
    p2.set_defaults(func=step2)

    # ========== Step 3 ==========
    p3 = subparsers.add_parser("step3", help="计算富集指标（on-target rate、深度、富集倍数）")
    p3.add_argument("target_counts", help="Step2 输出的目标命中计数 CSV 文件（位置参数）")
    p3.add_argument("mapped_reads", help="Step1 输出的 mapped reads Parquet 文件（位置参数）")
    p3.add_argument("--output", help="输出 enrichment summary CSV 文件路径（默认: 与输入同目录的 enrichment_summary.csv）")
    p3.set_defaults(func=step3)

    # ========== Step 4 ==========
    p4 = subparsers.add_parser("step4", help="按平均靶区深度阈值过滤结果")
    p4.add_argument("input_csv", help="Step3 输出的 enrichment_summary.csv 文件（位置参数）")
    p4.add_argument("--min-depth", type=float, default=0.0, help="最小平均靶区深度阈值（默认: 0.0）")
    p4.add_argument("--output", help="输出过滤后 CSV 文件路径（默认: 自动命名）")
    p4.set_defaults(func=step4)

    args = parser.parse_args()

    if not hasattr(args, "func"):
        parser.print_help()
        return 1

    args.func(args)
    return 0

if __name__ == "__main__":
    sys.exit(main())