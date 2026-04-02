#!/bin/bash
# 串口通信测试脚本 - 一键修复 + 测试
# 使用方法：bash test_serial.sh

echo "=========================================="
echo "  RA FSP 串口通信测试脚本"
echo "=========================================="
echo ""

# 1. 停止串口服务
echo "[1/5] 停止串口控制台服务..."
sudo systemctl stop serial-getty@ttyAMA0.service 2>/dev/null && echo "✅ 服务已停止" || echo "⚠️ 服务未运行"

# 2. 禁用串口服务
echo "[2/5] 禁用串口服务（开机不启动）..."
sudo systemctl disable serial-getty@ttyAMA0.service 2>/dev/null && echo "✅ 已禁用" || echo "⚠️ 无需禁用"

# 3. 修复设备权限
echo "[3/5] 修复串口设备权限..."
sudo chmod 666 /dev/ttyAMA0
ls -l /dev/ttyAMA0 | grep "crw-rw-rw-" && echo "✅ 权限已修复 (666)" || echo "❌ 权限修复失败"

# 4. 验证符号链接
echo "[4/5] 验证串口设备..."
ls -l /dev/serial0

# 5. 运行测试
echo "[5/5] 运行串口测试..."
echo ""
echo "------------------------------------------"
echo "提示：如果单片机未重启，请先按复位键重置单片机"
echo "------------------------------------------"
python3 serial_comm.py --test
TEST_RESULT=$?
echo "------------------------------------------"
echo ""

# 结果
if [ $TEST_RESULT -eq 0 ]; then
    echo "=========================================="
    echo "  ✅ 测试通过！"
    echo "=========================================="
else
    echo "=========================================="
    echo "  ⚠️ 测试失败或超时 (exit code: $TEST_RESULT)"
    echo "=========================================="
    echo ""
    echo "可能原因:"
    echo "  1. 单片机未上电"
    echo "  2. 接线错误（TX/RX 接反）"
    echo "  3. 波特率不匹配"
    echo "  4. 单片机程序未运行"
fi

echo ""
echo "脚本执行完成"
