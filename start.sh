#!/bin/bash
# Git Diff 测试要点生成器 - 开发启动脚本
# 用法: ./start.sh [dev|prod]

set -e

MODE="${1:-dev}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "========================================"
echo "  Git Diff 测试要点生成器"
echo "  启动模式: $MODE"
echo "========================================"

# ── 检查依赖 ──
check_py_deps() {
    python3 -c "import fastapi, langchain_openai, dotenv" 2>/dev/null || {
        echo ">> 安装 Python 依赖..."
        pip install -r requirements.txt
        pip install -r backend/requirements.txt
    }
}

check_js_deps() {
    [ -d "frontend/node_modules" ] || {
        echo ">> 安装前端依赖..."
        cd frontend && npm install && cd ..
    }
}

# ── 环境变量 ──
if [ ! -f ".env" ]; then
    echo ">> 未找到 .env，从 .env.example 复制..."
    cp .env.example .env
    echo ">> 请编辑 .env 填入 OPENAI_API_KEY 等配置后重新运行"
    exit 1
fi

# ── 生产模式 ──
if [ "$MODE" = "prod" ]; then
    check_py_deps
    check_js_deps

    echo ">> 构建前端..."
    cd frontend && npm run build && cd ..

    echo ""
    echo ">> 启动服务器 (0.0.0.0:8000)..."
    echo "   访问: http://localhost:8000"
    echo "========================================"
    python3 backend/main.py
    exit 0
fi

# ── 开发模式 ──
check_py_deps
check_js_deps

# 启动后端 (后台)
echo ">> 启动后端 (0.0.0.0:8000)..."
python3 backend/main.py &
BACKEND_PID=$!

# 等待后端就绪
echo ">> 等待后端就绪..."
for i in {1..15}; do
    if curl -s http://127.0.0.1:8000/api/health > /dev/null 2>&1; then
        echo ">> 后端就绪 ✓"
        break
    fi
    sleep 1
done

# 启动前端 dev server
echo ">> 启动前端 dev server (0.0.0.0:5173)..."
cd frontend && npm run dev &
FRONTEND_PID=$!

echo ""
echo "========================================"
echo "  开发环境已启动:"
echo "  前端: http://localhost:5173"
echo "  后端: http://localhost:8000"
echo "  按 Ctrl+C 停止所有服务"
echo "========================================"

# 捕获退出信号，清理后台进程
cleanup() {
    echo ""
    echo ">> 正在停止服务..."
    kill $BACKEND_PID 2>/dev/null
    kill $FRONTEND_PID 2>/dev/null
    wait $BACKEND_PID 2>/dev/null
    wait $FRONTEND_PID 2>/dev/null
    echo ">> 已停止"
}
trap cleanup EXIT INT TERM

wait
