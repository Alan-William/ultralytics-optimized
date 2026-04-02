#!/usr/bin/env python3
"""
YOLOv8n.pt 转 NCNN 模型转换脚本
"""

import os
import sys
from ultralytics import YOLO

# 配置
MODEL_PATH = '/home/alanwilliam/.openclaw/workspace/ultralytics-optimized/ultralytics/yolov8n.pt'
OUTPUT_DIR = '/home/alanwilliam/.openclaw/workspace/ultralytics-optimized/ultralytics/yolov8n_ncnn_model'

def main():
    print("=" * 70)
    print("YOLOv8n.pt → NCNN 模型转换")
    print("=" * 70)
    
    # 1. 检查模型文件
    print(f"\n[1/4] 检查模型文件...")
    if not os.path.exists(MODEL_PATH):
        print(f"  ✗ 模型文件不存在：{MODEL_PATH}")
        return
    print(f"  ✓ 模型文件存在：{MODEL_PATH}")
    print(f"  文件大小：{os.path.getsize(MODEL_PATH) / 1024 / 1024:.2f} MB")
    
    # 2. 加载模型
    print(f"\n[2/4] 加载 YOLOv8n 模型...")
    try:
        model = YOLO(MODEL_PATH, task='detect')
        print(f"  ✓ 模型加载成功")
    except Exception as e:
        print(f"  ✗ 模型加载失败：{e}")
        return
    
    # 3. 导出为 NCNN
    print(f"\n[3/4] 导出为 NCNN 格式...")
    print(f"  输出目录：{OUTPUT_DIR}")
    
    try:
        # 使用 ultralytics 的 export 功能
        # format='ncnn' 会导出为 NCNN 格式
        results = model.export(
            format='ncnn',
            imgsz=640,  # 输入图像大小
            simplify=True,  # 简化模型
            opset=12,  # ONNX opset 版本
        )
        print(f"  ✓ NCNN 导出成功")
        print(f"  输出文件：{results}")
        
    except Exception as e:
        print(f"  ✗ NCNN 导出失败：{e}")
        print(f"\n  尝试手动转换...")
        
        # 如果直接导出失败，先导出为 ONNX
        print(f"\n  [步骤 1] 导出为 ONNX...")
        try:
            onnx_path = model.export(
                format='onnx',
                imgsz=640,
                simplify=True,
                opset=12,
            )
            print(f"  ✓ ONNX 导出成功：{onnx_path}")
            
            # 然后使用 onnx2ncnn 工具转换
            print(f"\n  [步骤 2] 使用 onnx2ncnn 转换...")
            import subprocess
            
            # 创建输出目录
            os.makedirs(OUTPUT_DIR, exist_ok=True)
            
            # 运行 onnx2ncnn
            param_path = os.path.join(OUTPUT_DIR, 'yolov8n.ncnn.param')
            bin_path = os.path.join(OUTPUT_DIR, 'yolov8n.ncnn.bin')
            
            cmd = f'onnx2ncnn {onnx_path} {param_path} {bin_path}'
            print(f"  执行命令：{cmd}")
            
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
            
            if result.returncode == 0:
                print(f"  ✓ NCNN 转换成功")
                print(f"  参数文件：{param_path}")
                print(f"  权重文件：{bin_path}")
                results = OUTPUT_DIR
            else:
                print(f"  ✗ onnx2ncnn 转换失败：{result.stderr}")
                print(f"\n  请安装 onnx2ncnn 工具:")
                print(f"    sudo apt-get install -y ncnn-tools")
                return
                
        except Exception as e2:
            print(f"  ✗ 手动转换失败：{e2}")
            return
    
    # 4. 验证输出
    print(f"\n[4/4] 验证输出文件...")
    
    if os.path.isdir(results):
        # NCNN 目录
        files = os.listdir(results)
        print(f"  输出目录：{results}")
        print(f"  文件列表:")
        for f in files:
            file_path = os.path.join(results, f)
            size = os.path.getsize(file_path)
            size_str = f"{size / 1024:.1f} KB" if size < 1024*1024 else f"{size / 1024 / 1024:.2f} MB"
            print(f"    - {f} ({size_str})")
    else:
        # 单个文件
        print(f"  输出文件：{results}")
        print(f"  文件大小：{os.path.getsize(results) / 1024 / 1024:.2f} MB")
    
    print(f"\n" + "=" * 70)
    print("转换完成！")
    print("=" * 70)
    
    # 使用示例
    print(f"\n📝 使用示例:")
    print(f"""
# Python + NCNN
from ncnn import Net

net = Net()
net.load_param('{OUTPUT_DIR}/yolov8n.ncnn.param')
net.load_model('{OUTPUT_DIR}/yolov8n.ncnn.bin')

# 或者使用 ultralytics
from ultralytics import YOLO
model = YOLO('{OUTPUT_DIR}', task='detect')
    """)

if __name__ == '__main__':
    main()
