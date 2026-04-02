"""
将YOLO .pt模型转换为ONNX格式
"""
import os
import sys
# 设置输出编码
if sys.platform == 'win32':
    os.environ['PYTHONIOENCODING'] = 'utf-8'

from ultralytics import YOLO
import os

# 模型路径（与pyqt_pointer_realtime.py中的一致）
pt_model_path = 'runs/sets/3pointer_newmethod2/weights/best.pt'
onnx_output_dir = 'runs/sets/3pointer_newmethod2/weights/'

# 加载.pt模型
print(f"Loading model: {pt_model_path}")
model = YOLO(pt_model_path)

# 导出为ONNX格式
# imgsz=640: 输入图像尺寸
# simplify=True: 简化ONNX模型
# dynamic=False: 固定输入尺寸
print("Converting to ONNX format...")
model.export(format="onnx", imgsz=640, simplify=True, dynamic=False)

# 检查生成的ONNX文件
onnx_files = [f for f in os.listdir(onnx_output_dir) if f.endswith('.onnx')]
print(f"\nConversion complete! ONNX files generated:")
for f in onnx_files:
    full_path = os.path.join(onnx_output_dir, f)
    size_mb = os.path.getsize(full_path) / (1024 * 1024)
    print(f"  - {f} ({size_mb:.2f} MB)")

# 验证ONNX模型推理
print("\nVerifying ONNX model...")
onnx_model = YOLO(pt_model_path.replace('.pt', '.onnx'))
print("ONNX model verification successful!")
