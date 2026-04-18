import os
import re
import argparse
import pandas as pd
from datetime import datetime
import json
import glob
import sys

# import archiving function
try:
    from step5_archive_results import copy_dir_excluding_parquet
except Exception:
    copy_dir_excluding_parquet = None

def filter_enrichment_summary(input_summary_file: str, min_depth: float, output_file: str = None):
    """
    Filter the enrichment summary CSV file based on a minimum average_target_depth threshold.
    """
    if not os.path.exists(input_summary_file):
        raise FileNotFoundError(f"Cannot find input file: {input_summary_file}")
        
    # Auto-generate output filename if not provided
    if not output_file:
        dir_name = os.path.dirname(os.path.abspath(input_summary_file))
        base_name = os.path.basename(input_summary_file)
        name, ext = os.path.splitext(base_name)
        output_file = os.path.join(dir_name, f"{name}_filtered_depth_gt_{min_depth}{ext}")

    print(f"Loading summary file: {input_summary_file}...")
    df = pd.read_csv(input_summary_file)
    
    total_genes = len(df)
    
    # Apply filter
    df_filtered = df[df['average_target_depth'] > min_depth]
    kept_genes = len(df_filtered)
    removed_genes = total_genes - kept_genes
    
    # Save the filtered results
    df_filtered.to_csv(output_file, index=False)
    
    # Recalculate metrics for the filtered subset
    print("\n" + "="*50)
    print(" FILTERING REPORT")
    print("="*50)
    print(f"Original Target Genes:      {total_genes:,}")
    print(f"Genes Kept (Depth > {min_depth}):  {kept_genes:,}")
    print(f"Genes Removed:              {removed_genes:,} ({(removed_genes/total_genes)*100:.2f}%)")
    print("-" * 50)
    if kept_genes > 0:
        old_mean_depth = df['average_target_depth'].mean()
        new_mean_depth = df_filtered['average_target_depth'].mean()
        print(f"Old Mean Target Depth:      {old_mean_depth:.2f}x")
        print(f"NEW Mean Target Depth:      {new_mean_depth:.2f}x")
        
        # Calculate exactly how much valid reads and target length were preserved
        retained_reads = df_filtered['total_reads'].sum()
        total_old_reads = df['total_reads'].sum()
        print(f"Retained Target Reads:      {retained_reads:,} / {total_old_reads:,} ({(retained_reads/total_old_reads)*100:.2f}%)")
        
        retained_len = df_filtered['total_target_length'].sum()
        total_old_len = df['total_target_length'].sum()
        print(f"Retained Target Length:     {retained_len:,} bp / {total_old_len:,} bp ({(retained_len/total_old_len)*100:.2f}%)")
    print("="*50)
    print(f"Filtered summary saved to: {output_file}\n")

    # Update step1 metadata JSON with step4 runtime params
    try:
        summary_dir = os.path.dirname(os.path.abspath(output_file))
        candidates = sorted(glob.glob(os.path.join(summary_dir, '*_step1_reads_summary.json')))
        json_path = candidates[0] if candidates else None

        if json_path and os.path.exists(json_path):
            with open(json_path, 'r', encoding='utf-8') as jf:
                payload = json.load(jf)

            if payload:
                task_key = next(iter(payload.keys()))
                record = payload.get(task_key, {})
            else:
                task_key = os.path.basename(summary_dir)
                record = {}

            params = record.setdefault('params', {})
            params['step4'] = {
                'input_summary': input_summary_file,
                'min_depth': min_depth,
                'output': output_file,
                'argv': sys.argv,
            }

            artifacts = record.setdefault('artifacts', {})
            artifacts['step4_output'] = output_file
            record['updated_at'] = datetime.now().strftime('%Y-%m-%dT%H:%M:%S')
            payload[task_key] = record

            with open(json_path, 'w', encoding='utf-8') as jf:
                json.dump(payload, jf, ensure_ascii=False, indent=2)
    except Exception:
        pass

    # Attempt to archive the task directory silently after filtering if possible
    try:
        repo_root = os.path.dirname(os.path.abspath(__file__))
        global_archive_log = os.path.join(repo_root, 'step4_archive.log')

        def append_global_log(message: str):
            try:
                with open(global_archive_log, 'a') as gl:
                    gl.write(f"{datetime.now().isoformat()} - {message}\n")
            except Exception:
                pass

        # find probable task directory by walking up until a folder name ending with _YYYYMMDDhhmmss
        def find_task_dir(start_path: str):
            p = os.path.abspath(start_path)
            if os.path.isfile(p):
                p = os.path.dirname(p)
            while True:
                name = os.path.basename(p)
                if re.match(r'.+_\d{14}$', name):
                    return p
                # also accept directory that contains .parquet files
                try:
                    for fn in os.listdir(p):
                        if fn.lower().endswith('.parquet'):
                            return p
                except Exception:
                    pass
                parent = os.path.dirname(p)
                if parent == p:
                    return None
                p = parent

        task_dir = find_task_dir(output_file)
        # read archive dir from .env in repo root if available
        archive_dir = None
        env_path = os.path.join(repo_root, '.env')
        if os.path.exists(env_path):
            try:
                with open(env_path, 'r') as ef:
                    for line in ef:
                        line = line.strip()
                        if not line or line.startswith('#'):
                            continue
                        if '=' in line:
                            k, v = line.split('=', 1)
                            if k.strip() == 'ARCHIVE_DIR':
                                archive_dir = v.strip()
                                break
            except Exception:
                archive_dir = None

        if task_dir and archive_dir and copy_dir_excluding_parquet:
            # perform archive and log errors to archive_error.log in task_dir
            try:
                copy_dir_excluding_parquet(task_dir, archive_dir)
                append_global_log(f"Archive success: task_dir={task_dir}, archive_dir={archive_dir}")

                # On archive success, also update JSON metadata with archive params/status
                try:
                    candidates = sorted(glob.glob(os.path.join(task_dir, '*_step1_reads_summary.json')))
                    if candidates:
                        json_path = candidates[0]
                        with open(json_path, 'r', encoding='utf-8') as jf:
                            payload = json.load(jf)
                        if payload:
                            task_key = next(iter(payload.keys()))
                            record = payload.get(task_key, {})
                            archive_info = record.setdefault('archive', {})
                            archive_info['enabled'] = True
                            archive_info['archive_dir'] = archive_dir
                            archive_info['status'] = 'success'
                            archive_info['updated_at'] = datetime.now().strftime('%Y-%m-%dT%H:%M:%S')
                            payload[task_key] = record
                            with open(json_path, 'w', encoding='utf-8') as jf:
                                json.dump(payload, jf, ensure_ascii=False, indent=2)
                except Exception:
                    pass
            except Exception as e:
                try:
                    log_path = os.path.join(task_dir, 'archive_error.log')
                    with open(log_path, 'a') as lf:
                        lf.write(f"{datetime.now().isoformat()} - Archive failed: {e}\n")
                except Exception:
                    # if logging also fails, there's nothing else to do
                    pass
                append_global_log(f"Archive failed: task_dir={task_dir}, archive_dir={archive_dir}, error={e}")
        else:
            append_global_log(
                f"Archive skipped: task_dir={task_dir}, archive_dir={archive_dir}, step5_available={copy_dir_excluding_parquet is not None}"
            )
    except Exception:
        try:
            repo_root = os.path.dirname(os.path.abspath(__file__))
            global_archive_log = os.path.join(repo_root, 'step4_archive.log')
            with open(global_archive_log, 'a') as gl:
                gl.write(f"{datetime.now().isoformat()} - Archive block crashed unexpectedly\n")
        except Exception:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Filter enrichment summary by target depth.")
    parser.add_argument("input_summary", help="The enrichment_summary.csv file to filter")
    parser.add_argument("--min-depth", type=float, default=0.0, help="Minimum average_target_depth to keep a gene. Default is 0.0 (removes 0 depth genes).")
    parser.add_argument("--output", help="Output filtered CSV file path")
    
    args = parser.parse_args()
    
    filter_enrichment_summary(args.input_summary, args.min_depth, args.output)