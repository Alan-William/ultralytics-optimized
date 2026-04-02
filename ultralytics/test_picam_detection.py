#!/usr/bin/env python3
"""
树莓派摄像头仪表盘检测测试脚本
不使用 GUI，直接捕获画面并保存检测结果
"""

from picamera2 import Picamera2
from ultralytics import YOLO
import cv2
import numpy as np
import datetime
import os

# 配置
MODEL_PATH = 'runs/sets/3pointer_newmethod2/weights/best.onnx'
OUTPUT_DIR = 'test_outputs'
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
    print("=" * 50)
    print("树莓派摄像头仪表盘检测测试")
    print("=" * 50)
    
    # 1. 初始化摄像头
    print("\n[1/4] 初始化摄像头...")
    picam2 = Picamera2()
    config = picam2.create_video_configuration(
        main={"size": (640, 480)},
        display=None,
        encode=None
    )
    picam2.configure(config)
    picam2.start()
    print("  ✓ 摄像头已启动 (640x480)")
    
    # 等待预热
    import time
    print("  等待摄像头预热...")
    time.sleep(2)
    
    # 2. 加载模型
    print("\n[2/4] 加载 YOLO 模型...")
    yolo = YOLO(model=MODEL_PATH, task='detect')
    print("  ✓ 模型已加载")
    
    # 3. 捕获帧并检测
    print("\n[3/4] 捕获画面并检测...")
    frame = picam2.capture_array()
    
    # 保存原始帧
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    raw_path = os.path.join(OUTPUT_DIR, f'raw_{timestamp}.png')
    
    # 处理图像（去掉 alpha 通道）
    if frame.shape[2] == 4:
        frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
    elif frame.shape[2] == 3:
        frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
    
    cv2.imwrite(raw_path, frame)
    print(f"  ✓ 原始帧已保存：{raw_path}")
    
    # YOLO 检测
    print("  进行 YOLO 检测...")
    results = yolo(source=frame, conf=0.7, verbose=False)
    annotated_frame = results[0].plot()
    
    # 保存检测后的帧
    annotated_path = os.path.join(OUTPUT_DIR, f'detected_{timestamp}.png')
    cv2.imwrite(annotated_path, annotated_frame)
    print(f"  ✓ 检测结果已保存：{annotated_path}")
    
    # 4. 计算读数
    print("\n[4/4] 计算仪表读数...")
    try:
        data = results[0].boxes.data.cpu().numpy()
        print(f"  检测到 {len(data)} 个目标")
        
        if len(data) >= 4:
            # 排序
            sorted_indices = np.argsort(data[:, -1])
            data_sorted = data[sorted_indices]
            
            # 提取关键点
            x_0 = data_sorted[0][0]  # 0 刻度线
            y_0 = data_sorted[0][3]
            x_25 = data_sorted[1][2]  # 终止刻度线
            y_25 = data_sorted[1][3]
            x_p = data_sorted[2][0]   # 指针端点
            y_p = data_sorted[2][1]
            x_c = (data_sorted[3][0] + data_sorted[3][2]) / 2  # 圆心
            y_c = (data_sorted[3][1] + data_sorted[3][3]) / 2
            
            print(f"  关键点坐标:")
            print(f"    0 刻度线：({x_0:.1f}, {y_0:.1f})")
            print(f"    终止刻度：({x_25:.1f}, {y_25:.1f})")
            print(f"    指针端点：({x_p:.1f}, {y_p:.1f})")
            print(f"    圆心：({x_c:.1f}, {y_c:.1f})")
            
            # 计算角度
            v1 = [x_0 - x_c, y_0 - y_c]
            v2 = [x_p - x_c, y_p - y_c]
            theta = GetClockAngle(v1, v2)
            
            v3 = [x_0 - x_c, y_0 - y_c]
            v4 = [x_25 - x_c, y_25 - y_c]
            theta2 = GetClockAngle(v3, v4)
            
            # 计算读数
            division = 25 / theta2
            readValue = division * theta + 0.3
            r1 = round(readValue, 2)
            
            print(f"\n  📊 检测结果:")
            print(f"    0 刻度与指针夹角：{round(theta, 2)}°")
            print(f"    0 刻度与结束刻度夹角：{round(theta2, 2)}°")
            print(f"    分度值：{round(division, 4)}")
            print(f"    ⭐ 仪表读数：{r1}")
            
            # 保存结果到文件
            result_path = os.path.join(OUTPUT_DIR, f'result_{timestamp}.txt')
            with open(result_path, 'w') as f:
                f.write(f"时间：{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"0 刻度与指针夹角：{round(theta, 2)}°\n")
                f.write(f"0 刻度与结束刻度夹角：{round(theta2, 2)}°\n")
                f.write(f"仪表读数：{r1}\n")
            print(f"\n  ✓ 结果已保存：{result_path}")
        else:
            print("  ⚠️ 检测到的目标不足 4 个，无法计算读数")
            print("  请确保仪表盘在画面中清晰可见")
            
    except Exception as e:
        print(f"  ✗ 计算错误：{e}")
    
    # 清理
    picam2.stop()
    print("\n" + "=" * 50)
    print("测试完成！")
    print("=" * 50)

if __name__ == '__main__':
    main()
