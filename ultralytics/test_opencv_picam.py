#!/usr/bin/env python3
"""
OpenCV 版本树莓派摄像头测试脚本（无 GUI）
"""

from picamera2 import Picamera2
from ultralytics import YOLO
import cv2
import numpy as np
import datetime
import os
import time

# 配置
MODEL_PATH = 'runs/sets/3pointer_newmethod2/weights/best.onnx'
OUTPUT_DIR = 'opencv_test_outputs'
os.makedirs(OUTPUT_DIR, exist_ok=True)

def GetClockAngle(v1, v2):
    """计算两个向量的顺时针夹角"""
    TheNorm = np.linalg.norm(v1) * np.linalg.norm(v2)
    rho = np.rad2deg(np.arcsin(np.cross(v1, v2) / TheNorm))
    theta = np.rad2deg(np.arccos(np.dot(v1, v2) / TheNorm))
    if rho > 0:
        return theta
    else:
        return 360 - theta

def main():
    print("=" * 60)
    print("OpenCV 版本 - 树莓派摄像头仪表盘检测测试")
    print("=" * 60)
    
    # 1. 初始化摄像头
    print("\n[1/5] 初始化树莓派摄像头...")
    try:
        picam2 = Picamera2()
        config = picam2.create_video_configuration(
            main={"size": (640, 480)},
            display=None,
            encode=None
        )
        picam2.configure(config)
        picam2.start()
        print("  ✓ 摄像头已启动 (640x480)")
        time.sleep(2)  # 预热
    except Exception as e:
        print(f"  ✗ 摄像头初始化失败：{e}")
        return
    
    # 2. 加载模型
    print("\n[2/5] 加载 YOLO 模型...")
    yolo = YOLO(model=MODEL_PATH, task='detect')
    print("  ✓ 模型已加载")
    
    # 3. 连续捕获 5 帧并检测
    print("\n[3/5] 连续捕获并检测 5 帧...")
    
    for i in range(5):
        print(f"\n  --- 帧 {i+1}/5 ---")
        
        # 捕获帧
        frame = picam2.capture_array()
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # 处理图像格式
        if frame.shape[2] == 4:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        elif frame.shape[2] == 3:
            frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
        
        # 保存原始帧
        raw_path = os.path.join(OUTPUT_DIR, f'raw_{timestamp}.png')
        cv2.imwrite(raw_path, frame)
        
        # YOLO 检测
        results = yolo(source=frame, conf=0.3, verbose=False)
        annotated_frame = results[0].plot()
        
        # 保存检测结果
        detected_path = os.path.join(OUTPUT_DIR, f'detected_{timestamp}.png')
        cv2.imwrite(detected_path, annotated_frame)
        
        # 计算读数
        try:
            data = results[0].boxes.data.cpu().numpy()
            print(f"  检测到 {len(data)} 个目标")
            
            if len(data) >= 4:
                sorted_indices = np.argsort(data[:, -1])
                data_sorted = data[sorted_indices]
                
                x_0 = data_sorted[0][0]
                y_0 = data_sorted[0][3]
                x_25 = data_sorted[1][2]
                y_25 = data_sorted[1][3]
                x_p = data_sorted[2][0]
                y_p = data_sorted[2][1]
                x_c = (data_sorted[3][0] + data_sorted[3][2]) / 2
                y_c = (data_sorted[3][1] + data_sorted[3][3]) / 2
                
                v1 = [x_0 - x_c, y_0 - y_c]
                v2 = [x_p - x_c, y_p - y_c]
                theta = GetClockAngle(v1, v2)
                
                v3 = [x_0 - x_c, y_0 - y_c]
                v4 = [x_25 - x_c, y_25 - y_c]
                theta2 = GetClockAngle(v3, v4)
                
                division = 25 / theta2
                readValue = division * theta + 0.3
                r1 = round(readValue, 2)
                
                print(f"  📊 读数：{r1} (角度：{round(theta, 1)}° / {round(theta2, 1)}°)")
            else:
                print(f"  ⚠️ 目标不足，无法计算读数")
        except Exception as e:
            print(f"  ✗ 计算错误：{e}")
        
        # 保存结果文件
        result_path = os.path.join(OUTPUT_DIR, f'result_{timestamp}.txt')
        with open(result_path, 'w') as f:
            f.write(f"Frame {i+1}/5\n")
            f.write(f"Time: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            if len(data) >= 4:
                f.write(f"Reading: {r1}\n")
                f.write(f"Pointer Angle: {round(theta, 2)}°\n")
                f.write(f"Scale Angle: {round(theta2, 2)}°\n")
            else:
                f.write("No valid detection\n")
        
        time.sleep(0.5)  # 帧间隔
    
    # 4. 清理
    picam2.stop()
    print("\n[4/5] 摄像头已停止")
    
    # 5. 总结
    print("\n[5/5] 测试完成！")
    print("=" * 60)
    print(f"输出目录：{os.path.abspath(OUTPUT_DIR)}")
    print("生成的文件:")
    for f in sorted(os.listdir(OUTPUT_DIR))[-10:]:  # 显示最后 10 个文件
        print(f"  - {f}")
    print("=" * 60)

if __name__ == '__main__':
    main()
