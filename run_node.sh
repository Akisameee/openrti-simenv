#!/bin/bash
set -euo pipefail

# 自动获取当前脚本所在目录的绝对路径
PROJECT_ROOT=/usr/local
PROJECT_ROOT=/home/liusi/liusiming201407-openrti/build

unset LD_PRELOAD
unset LD_LIBRARY_PATH
unset PYTHONPATH

export PATH=$PROJECT_ROOT/bin:$PATH
export PYTHONPATH=$PROJECT_ROOT/lib/python3.12/site-packages
export LD_LIBRARY_PATH=$PROJECT_ROOT/lib
export LD_PRELOAD=$PROJECT_ROOT/lib/libfedtime1516e.so

# --- 关键检查步骤 ---
echo "--- 运行环境检查 ---"
echo "正在检查 rtinode 位置..."
which rtinode  # 这行会直接打印出系统最终选定的可执行文件路径
echo "--------------------"

# 使用绝对路径执行，确保万无一失
$PROJECT_ROOT/bin/rtinode
