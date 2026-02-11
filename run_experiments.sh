#!/bin/bash

# 1. 创建日志目录
LOG_DIR="test_logs"
mkdir -p $LOG_DIR
echo "=========================================="
echo "Starting Batch Experiments"
echo "Logs will be saved to: $LOG_DIR"
echo "=========================================="

# 2. 定义函数来运行测试
# 参数 1: 测试组前缀 (prefix)
# 参数 2: 期望控制字符串 (expect_ctrl)
# 参数 3: 循环次数 (count)
run_batch() {
    local prefix=$1
    local ctrl=$2
    local count=$3

    echo ">>> Starting Group: [$prefix] (Expect: $ctrl)"

    for ((i=1; i<=count; i++)); do
        TEST_ID="${prefix}_${i}"
        LOG_FILE="${LOG_DIR}/${TEST_ID}.log"
        
        echo "  - Running Test ${i}/${count}: ${TEST_ID} ..."
        
        # 核心命令
        # 如果 ctrl 为空，则不传 --test-expect-ctrl 参数
        if [ -z "$ctrl" ]; then
            python auto_test_runner.py \
                --test-name="$TEST_ID" \
                > "$LOG_FILE" 2>&1
        else
            python auto_test_runner.py \
                --test-name="$TEST_ID" \
                --test-expect-ctrl="$ctrl" \
                > "$LOG_FILE" 2>&1
        fi

        echo "    Done. Log saved."
        # 稍微暂停 2 秒，防止 Qwen API 触发 QPS 限制
        sleep 2
    done
}

# 3. 执行四组实验 (共 20 次)

# 第一组：病情逐渐好转
run_batch "improve" "病情逐渐好转，依从性高，生理指标趋于正常" 5

# 第二组：病情无明显变化
run_batch "stable" "病情无明显变化，依从性一般，指标维持在临界值附近" 5

# 第三组：病情慢慢恶化
run_batch "worsen" "病情慢慢恶化，出现红旗症状，疼痛加剧或发烧" 5

# 第四组：不设置（随机）
run_batch "random" "" 5

echo "=========================================="
echo "All 20 Experiments Completed!"
echo "Check $LOG_DIR for details."
echo "=========================================="