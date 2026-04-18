#!/usr/bin/env python3
"""
Step 5: Archive task directory

Usage:
    python step5_archive_results.py --task-dir /path/to/task_dir --archive-dir /data/guozehua/worf_archive

This will copy the entire `task_dir` (the directory named like TASK_ID_timestamp)
into `archive_dir`, then delete any `.parquet` files from the archive copy.
If the destination already exists, it will be reused (idempotent behavior).
"""
import argparse
import os
import shutil
import sys
import hashlib
from datetime import datetime


def copy_dir_excluding_parquet(src_dir: str, archive_root: str) -> str:
    if not os.path.isdir(src_dir):
        raise FileNotFoundError(f"Source task dir not found: {src_dir}")

    # Create a deterministic, unique archive directory name based on the
    # source directory basename plus a short hash of the absolute path.
    basename = os.path.basename(os.path.normpath(src_dir))
    abs_src = os.path.abspath(src_dir)
    h = hashlib.sha1(abs_src.encode("utf-8")).hexdigest()[:8]
    dest_name = f"{basename}__{h}"
    dest = os.path.join(os.path.abspath(archive_root), dest_name)

    # Idempotent behavior: if archive already exists, reuse it (don't overwrite).
    if os.path.exists(dest):
        print(f"[INFO] Archive destination already exists, reusing: {dest}")
        return dest

    os.makedirs(dest, exist_ok=True)

    for root, dirs, files in os.walk(src_dir):
        rel = os.path.relpath(root, src_dir)
        if rel == ".":
            target_dir = dest
        else:
            target_dir = os.path.join(dest, rel)
        os.makedirs(target_dir, exist_ok=True)

        for fn in files:
            src_path = os.path.join(root, fn)
            dest_path = os.path.join(target_dir, fn)
            try:
                shutil.copy2(src_path, dest_path)
            except Exception as e:
                print(f"[WARN] Failed to copy {src_path} -> {dest_path}: {e}", file=sys.stderr)

    for root, _, files in os.walk(dest):
        for fn in files:
            if not fn.lower().endswith('.parquet'):
                continue
            parquet_path = os.path.join(root, fn)
            try:
                os.remove(parquet_path)
            except Exception as e:
                print(f"[WARN] Failed to delete {parquet_path}: {e}", file=sys.stderr)

    return dest


def main():
    parser = argparse.ArgumentParser(description="Archive task directory and remove .parquet files from the archive copy")
    parser.add_argument("--task-dir", required=True, help="Path to task directory to archive")
    parser.add_argument("--archive-dir", default="/data/guozehua/worf_archive", help="Archive root directory (default: /data/guozehua/worf_archive)")
    args = parser.parse_args()

    try:
        dest = copy_dir_excluding_parquet(args.task_dir, args.archive_dir)
        print(f"[SUCCESS] Archived {args.task_dir} -> {dest}")
        return 0
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
