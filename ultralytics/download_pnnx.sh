#!/bin/bash
# 下载并安装 PNNX 工具（用于 NCNN 转换）

echo "=============================================================="
echo "下载 PNNX 工具"
echo "=============================================================="

cd /home/alanwilliam/.openclaw/workspace/ultralytics-optimized/ultralytics

# 检查是否已存在
if [ -f "pnnx" ]; then
    echo "✓ PNNX 已存在"
    ./pnnx --version
    exit 0
fi

# 尝试下载
echo "正在下载 PNNX..."

# 方法 1: 使用 GitHub Releases
echo "尝试从 GitHub 下载..."
for i in 1 2 3; do
    echo "重试 $i/3..."
    if curl -L -o pnnx.zip "https://github.com/pnnx/pnnx/releases/download/20231127/pnnx-20231127-ubuntu.zip"; then
        echo "✓ 下载成功"
        break
    fi
    sleep 2
done

# 检查下载结果
if [ ! -f "pnnx.zip" ]; then
    echo "✗ 下载失败，请手动下载:"
    echo "  https://github.com/pnnx/pnnx/releases/download/20231127/pnnx-20231127-ubuntu.zip"
    exit 1
fi

# 解压
echo "正在解压..."
unzip -o pnnx.zip

# 复制到工作目录
if [ -d "pnnx-20231127-ubuntu" ]; then
    cp pnnx-20231127-ubuntu/pnnx ./
    chmod +x pnnx
    echo "✓ PNNX 安装完成"
    ./pnnx --version
else
    echo "✗ 解压失败"
    exit 1
fi

echo "=============================================================="
echo "PNNX 工具已就绪"
echo "=============================================================="
