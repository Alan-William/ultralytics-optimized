#!/usr/bin/env python3
"""
YOLOv8n.pt 转 NCNN 模型转换脚本（简化版）
使用 Ultralytics 内置导出功能
"""

import os
import sys
from ultralytics import YOLO

# 配置
MODEL_PATH = '/home/alanwilliam/.openclaw/workspace/ultralytics-optimized/ultralytics/yolov8n.pt'
OUTPUT_DIR = '/home/alanwilliam/.openclaw/workspace/ultralytics-optimized/ultralytics/yolov8n_ncnn_model'

def main():
    print("=" * 70)
    print("YOLOv8n.pt → NCNN 模型转换（简化版）")
    print("=" * 70)
    
    # 1. 检查模型文件
    print(f"\n[1/3] 检查模型文件...")
    if not os.path.exists(MODEL_PATH):
        print(f"  ✗ 模型文件不存在：{MODEL_PATH}")
        return
    print(f"  ✓ 模型文件存在：{MODEL_PATH}")
    print(f"  文件大小：{os.path.getsize(MODEL_PATH) / 1024 / 1024:.2f} MB")
    
    # 2. 加载模型
    print(f"\n[2/3] 加载 YOLOv8n 模型...")
    model = YOLO(MODEL_PATH, task='detect')
    print(f"  ✓ 模型加载成功")
    
    # 3. 导出为 NCNN
    print(f"\n[3/3] 导出为 NCNN 格式...")
    print(f"  输出目录：{OUTPUT_DIR}")
    print(f"  注意：需要网络连接下载 PNNX 工具")
    print(f"  如果失败，请手动下载并放置到当前目录:")
    print(f"    https://github.com/pnnx/pnnx/releases")
    
    try:
        # 使用 ultralytics 的 export 功能
        results = model.export(
            format='ncnn',
            imgsz=640,  # 输入图像大小
            simplify=True,  # 简化模型
            opset=12,  # ONNX opset 版本
        )
        
        print(f"\n  ✓ NCNN 导出成功！")
        print(f"  输出文件：{results}")
        
        # 列出生成的文件
        if os.path.isdir(results):
            print(f"\n  生成的文件:")
            for f in os.listdir(results):
                file_path = os.path.join(results, f)
                size = os.path.getsize(file_path)
                size_str = f"{size / 1024:.1f} KB" if size < 1024*1024 else f"{size / 1024 / 1024:.2f} MB"
                print(f"    - {f} ({size_str})")
        
    except Exception as e:
        print(f"\n  ✗ NCNN 导出失败：{e}")
        print(f"\n  解决方案:")
        print(f"  1. 检查网络连接")
        print(f"  2. 手动下载 PNNX 工具:")
        print(f"     wget https://github.com/pnnx/pnnx/releases/download/20231127/pnnx-20231127-ubuntu.zip")
        print(f"     unzip pnnx-20231127-ubuntu.zip")
        print(f"     sudo cp pnnx-20231127-ubuntu/pnnx /usr/local/bin/")
        print(f"  3. 重新运行此脚本")
        return
    
    print(f"\n" + "=" * 70)
    print("转换完成！")
    print("=" * 70)
    
    # 使用示例
    print(f"\n📝 使用示例:")
    print(f"""
# Python + NCNN (使用 Ultralytics)
from ultralytics import YOLO

# 加载 NCNN 模型
model = YOLO('{OUTPUT_DIR}', task='detect')

# 进行预测
results = model('image.jpg')
    """)

if __name__ == '__main__':
    main()
