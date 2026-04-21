import pyarrow.parquet as pq
import pandas as pd
import time

def build_hash_set_from_csv(csv_path, target_column):
    """
    从 CSV 文件中极速构建哈希集合
    """
    print(f"正在从 {csv_path} 读取 sgRNA 文库...")
    # 只读取包含序列的那一列，极大节省内存和时间
    df = pd.read_csv(csv_path, usecols=[target_column])
    
    # 将序列列转换为 Python 原生 set
    # 这一步在底层会一次性分配好哈希表内存
    reference_set = set(df[target_column].dropna().astype(str).tolist())
    
    print(f"成功构建哈希集合，共包含 {len(reference_set)} 条序列。")
    return reference_set

def process_parquet_with_hash(parquet_path, reference_set, sequence_column='sequence', window_size=30, batch_size=100000):
    """
    流式分块处理 Parquet 文件，进行哈希比对
    """
    print(f"\n开始流式扫描 Parquet 文件: {parquet_path}")
    print("-" * 50)
    
    # 建立 Parquet 文件对象，不直接读入内存
    parquet_file = pq.ParquetFile(parquet_path)
    
    total_reads = 0
    total_matched = 0
    start_time = time.time()

    # iter_batches：按设定大小（如 10 万行）一块一块地从硬盘拉取数据
    # 这是防止内存 OOM 的核心工程手段
    for batch_index, record_batch in enumerate(parquet_file.iter_batches(batch_size=batch_size, columns=[sequence_column])):
        # 将当前的数据块转换为极速的 PyArrow 数组，再转为 Python 列表
        sequences = record_batch.column(sequence_column).to_pylist()
        current_batch_count = len(sequences)
        total_reads += current_batch_count
        
        batch_matched = 0
        
        # 遍历当前块中的每一条 150bp 序列
        for seq in sequences:
            # 容错处理：跳过空值或极短序列
            if not seq or len(seq) < window_size:
                continue
                
            seq_length = len(seq)
            # 核心滑动窗口 + 哈希匹配逻辑
            for i in range(seq_length - window_size + 1):
                current_window = seq[i : i + window_size]
                if current_window in reference_set:
                    batch_matched += 1
                    # 只要命中一次，视为该 read 验证成功，立即熔断
                    break
                    
        total_matched += batch_matched
        print(f"已处理块 {batch_index + 1} | 当前块数据量: {current_batch_count} | 累计扫描: {total_reads} reads...")

    end_time = time.time()
    
    print("-" * 50)
    print("扫描完成！")
    print(f"总计扫描 reads 数量: {total_reads}")
    print(f"包含目标 sgRNA 的 reads 数量: {total_matched}")
    print(f"总耗时: {end_time - start_time:.4f} 秒")
    print(f"平均处理速度: {total_reads / (end_time - start_time):.0f} reads/秒")

if __name__ == "__main__":
    # ================= 配置区 =================
    # 你的 CSV 文件路径
    CSV_FILE_PATH = "sgrna_library.csv"
    # CSV 中存放 30bp sgRNA 序列的列名
    SGRNA_COLUMN_NAME = "sgrna_sequence" 
    
    # 你的 Parquet 文件路径
    PARQUET_FILE_PATH = "sequencing_data.parquet"
    # Parquet 文件中存放 150bp 测序结果的列名
    PARQUET_SEQ_COLUMN = "sequence" 
    
    # ================= 模拟执行环境 =================
    # 注意：由于这是示例代码，为了防止直接运行报错，我使用了 try-except。
    # 实际在你的服务器上运行时，确保提供真实的文件路径。
    try:
        # 1. 内存建库（约消耗几 MB 内存）
        sgrna_set = build_hash_set_from_csv(CSV_FILE_PATH, SGRNA_COLUMN_NAME)
        
        # 2. 流式比对（内存消耗被锁死在单次 batch_size 的大小）
        process_parquet_with_hash(
            parquet_path=PARQUET_FILE_PATH,
            reference_set=sgrna_set,
            sequence_column=PARQUET_SEQ_COLUMN,
            window_size=30,
            batch_size=200000 # 如果你的 9950X3D 内存充裕，可以调大这个值，比如 20万，能进一步减少 I/O 开销
        )
    except FileNotFoundError as e:
        print(f"\n[提示] 文件未找到。请将 CSV_FILE_PATH 和 PARQUET_FILE_PATH 替换为你的真实路径。")
        print(f"具体错误信息: {e}")