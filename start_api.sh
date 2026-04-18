#!/bin/bash

# WORF Benchmark API 启动脚本
# 后台启动 API + dashboard 服务，记录 PID 和日志

# 配置
PROJECT_DIR="/home/guozehua/Projects/Lab/worf_benchmark"
LOG_DIR="/home/guozehua/Projects/Lab/worf_benchmark/logs"
API_PID_FILE="$LOG_DIR/api.pid"
API_LOG_FILE="$LOG_DIR/api.log"
DASH_PID_FILE="$LOG_DIR/dashboard.pid"
DASH_LOG_FILE="$LOG_DIR/dashboard.log"
API_PORT=21888
DASHBOARD_PORT=21887
PYTHON_BIN="/home/guozehua/miniconda3/envs/fenxi/bin/python"

# Fallback to system python if specified binary isn't present
if [ ! -x "$PYTHON_BIN" ]; then
    echo "指定的 Python 解释器不存在或不可执行: $PYTHON_BIN"
    PYTHON_BIN="$(command -v python3 || command -v python || true)"
    if [ -z "$PYTHON_BIN" ]; then
        echo "未找到可用的 Python 解释器，请安装 Python 或修改 start_api.sh 中的 PYTHON_BIN" >&2
        exit 1
    fi
    echo "使用 Python: $PYTHON_BIN"
fi

# 创建日志目录
mkdir -p "$LOG_DIR"

# ----- 参数解析 -----
# 用法: ./start_api.sh [start|stop|restart] [--http-only]
MODE="start"
HTTP_ONLY=0
if [ "$#" -ge 1 ]; then
    case "$1" in
        start|stop|restart)
            MODE="$1"
            shift
            ;;
        --http-only)
            HTTP_ONLY=1
            ;;
        *)
            echo "Unknown argument: $1"
            echo "Usage: $0 [start|stop|restart] [--http-only]"
            exit 2
            ;;
    esac
fi
while [ "$#" -gt 0 ]; do
    case "$1" in
        --http-only)
            HTTP_ONLY=1
            ;;
        *)
            echo "Unknown argument: $1"
            echo "Usage: $0 [start|stop|restart] [--http-only]"
            exit 2
            ;;
    esac
    shift
done

echo "运行模式: $MODE  ${HTTP_ONLY:+(http-only)}"

check_pid_file() {
    local pid_file="$1"
    local label="$2"
    if [ -f "$pid_file" ]; then
        OLD_PID=$(cat "$pid_file")
        if ps -p "$OLD_PID" > /dev/null 2>&1; then
            echo "$label 已在运行，PID: $OLD_PID"
            echo "如需重启，请先运行: kill \$(cat $pid_file)"
            exit 1
        else
            echo "清理旧的 $label PID 文件..."
            rm -f "$pid_file"
        fi
    fi
}

check_pid_file "$API_PID_FILE" "API服务"
if [ "$HTTP_ONLY" -eq 0 ]; then
    check_pid_file "$DASH_PID_FILE" "Dashboard服务"
fi

# 启动/停止/重启 逻辑
cd "$PROJECT_DIR"
stop_service() {
    local pidfile="$1"
    if [ -f "$pidfile" ]; then
        pid=$(cat "$pidfile")
        if ps -p "$pid" > /dev/null 2>&1; then
            echo "Stopping pid $pid from $pidfile..."
            kill "$pid" || kill -9 "$pid" || true
            sleep 1
        fi
        rm -f "$pidfile"
    else
        echo "PID file $pidfile not found; nothing to stop."
    fi
}

start_api() {
    echo "Starting API service on 127.0.0.1:$API_PORT..."
    nohup "$PYTHON_BIN" -m uvicorn api_service:app --host 127.0.0.1 --port $API_PORT --log-level info > "$API_LOG_FILE" 2>&1 &
    API_PID=$!
    echo $API_PID > "$API_PID_FILE"
    echo "API PID: $API_PID"
}

start_dashboard() {
    echo "Starting Dashboard service on 0.0.0.0:$DASHBOARD_PORT..."
    nohup "$PYTHON_BIN" -m uvicorn archive_dashboard_server:app --host 0.0.0.0 --port $DASHBOARD_PORT --log-level info >> "$DASH_LOG_FILE" 2>&1 &
    DASH_PID=$!
    echo $DASH_PID > "$DASH_PID_FILE"
    echo "Dashboard PID: $DASH_PID"
}

case "$MODE" in
    stop)
        stop_service "$API_PID_FILE"
        if [ "$HTTP_ONLY" -eq 0 ]; then
            stop_service "$DASH_PID_FILE"
        fi
        echo "停止完成"
        exit 0
        ;;
    restart)
        stop_service "$API_PID_FILE"
        if [ "$HTTP_ONLY" -eq 0 ]; then
            stop_service "$DASH_PID_FILE"
        fi
        # fallthrough to start
        ;;
    start)
        # continue
        ;;
esac

# Start API unless it's already running (check_pid_file handled earlier for start)
start_api
if [ "$HTTP_ONLY" -eq 0 ]; then
    # Read ARCHIVE_DIR from .env if present
    if [ -f "$PROJECT_DIR/.env" ]; then
        # shellcheck disable=SC1090
        . "$PROJECT_DIR/.env"
    fi
    if [ -n "$ARCHIVE_DIR" ] && [ ! -d "$ARCHIVE_DIR" ]; then
        echo "归档目录 $ARCHIVE_DIR 不存在，尝试创建..."
        mkdir -p "$ARCHIVE_DIR" || echo "警告：无法创建 $ARCHIVE_DIR，请检查权限"
    fi
    start_dashboard
fi

# 启动 Dashboard 服务
# Read ARCHIVE_DIR from .env if present
if [ -f "$PROJECT_DIR/.env" ]; then
    # shellcheck disable=SC1090
    . "$PROJECT_DIR/.env"
fi
if [ -n "$ARCHIVE_DIR" ] && [ ! -d "$ARCHIVE_DIR" ]; then
    echo "归档目录 $ARCHIVE_DIR 不存在，尝试创建..."
    mkdir -p "$ARCHIVE_DIR" || echo "警告：无法创建 $ARCHIVE_DIR，请检查权限"
fi

# 启动 Dashboard 服务（绑定到 0.0.0.0:21887）
nohup "$PYTHON_BIN" -m uvicorn archive_dashboard_server:app --host 0.0.0.0 --port $DASHBOARD_PORT --log-level info >> "$DASH_LOG_FILE" 2>&1 &
DASH_PID=$!
echo $DASH_PID > "$DASH_PID_FILE"

echo "API服务已启动"
echo "PID: $API_PID"
echo "日志: $API_LOG_FILE"
echo "端口: $API_PORT"
echo "Dashboard已启动"
echo "PID: $DASH_PID"
echo "日志: $DASH_LOG_FILE"
echo "端口: $DASHBOARD_PORT"

# 等待几秒后检查服务是否正常启动
sleep 2
if ps -p "$API_PID" > /dev/null 2>&1; then
    echo "服务运行正常"
else
    echo "API服务启动失败，请查看日志: $API_LOG_FILE"
    exit 1
fi

if ps -p "$DASH_PID" > /dev/null 2>&1; then
    echo "Dashboard运行正常"
else
    echo "Dashboard启动失败，请查看日志: $DASH_LOG_FILE"
    exit 1
fi