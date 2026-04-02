#!/usr/bin/env python3
"""
帧率测试脚本 - 测试树莓派摄像头 + YOLO 检测的性能
"""

from picamera2 import Picamera2
from ultralytics import YOLO
import cv2
import numpy as np
import time
import datetime
import os

# 配置
MODEL_PATH = 'runs/sets/3pointer_newmethod2/weights/best.onnx'
OUTPUT_DIR = 'fps_test_outputs'
os.makedirs(OUTPUT_DIR, exist_ok=True)

def main():
    print("=" * 70)
    print("帧率性能测试 - 树莓派摄像头 + YOLO 检测")
    print("=" * 70)
    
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
    time.sleep(2)
    
    # 2. 加载模型
    print("\n[2/4] 加载 YOLO 模型...")
    yolo = YOLO(MODEL_PATH, task='detect')
    print("  ✓ 模型已加载")
    
    # 3. 性能测试
    print("\n[3/4] 开始性能测试（连续 30 帧）...")
    print("-" * 70)
    
    fps_list = []
    capture_times = []
    detect_times = []
    total_times = []
    
    for i in range(30):
        frame_start = time.time()
        
        # 捕获帧
        capture_start = time.time()
        frame = picam2.capture_array()
        if frame.shape[2] == 4:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        elif frame.shape[2] == 3:
            frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
        capture_end = time.time()
        capture_time = capture_end - capture_start
        
        # YOLO 检测
        detect_start = time.time()
        results = yolo(source=frame, conf=0.3, verbose=False)
        annotated_frame = results[0].plot()
        detect_end = time.time()
        detect_time = detect_end - detect_start
        
        frame_end = time.time()
        frame_time = frame_end - frame_start
        fps = 1.0 / frame_time if frame_time > 0 else 0
        
        fps_list.append(fps)
        capture_times.append(capture_time)
        detect_times.append(detect_time)
        total_times.append(frame_time)
        
        # 显示进度
        fps_color = "🟢" if fps >= 10 else "🟡" if fps >= 5 else "🔴"
        print(f"  帧 {i+1:2d}/30 | FPS: {fps:5.1f} {fps_color} | "
              f"捕获：{capture_time*1000:5.1f}ms | 检测：{detect_time*1000:5.1f}ms | "
              f"总计：{frame_time*1000:5.1f}ms")
        
        # 每 10 帧保存一次图片
        if (i + 1) % 10 == 0:
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = os.path.join(OUTPUT_DIR, f'fps_frame_{i+1}_{timestamp}.png')
            cv2.imwrite(output_path, annotated_frame)
    
    # 4. 统计结果
    print("\n[4/4] 性能统计")
    print("-" * 70)
    
    avg_fps = sum(fps_list) / len(fps_list)
    min_fps = min(fps_list)
    max_fps = max(fps_list)
    
    avg_capture = sum(capture_times) / len(capture_times) * 1000
    avg_detect = sum(detect_times) / len(detect_times) * 1000
    avg_total = sum(total_times) / len(total_times) * 1000
    
    print(f"""
📊 帧率统计:
  平均 FPS:  {avg_fps:.1f} {'🟢 流畅' if avg_fps >= 10 else '🟡 可接受' if avg_fps >= 5 else '🔴 卡顿'}
  最低 FPS:  {min_fps:.1f}
  最高 FPS:  {max_fps:.1f}
  帧数波动：{max_fps - min_fps:.1f}

⏱️  时间分解:
  平均捕获时间：{avg_capture:.1f}ms ({avg_capture/avg_total*100:.1f}%)
  平均检测时间：{avg_detect:.1f}ms ({avg_detect/avg_total*100:.1f}%)
  平均总时间：  {avg_total:.1f}ms

📈 性能分析:""")
    
    if avg_detect > avg_capture * 2:
        print("  ⚠️  YOLO 检测是性能瓶颈（占总时间 {:.1f}%）".format(avg_detect/avg_total*100))
        print("  💡 建议：降低检测频率或优化模型")
    elif avg_capture > avg_detect:
        print("  ⚠️  摄像头捕获较慢（占总时间 {:.1f}%）".format(avg_capture/avg_total*100))
        print("  💡 建议：降低分辨率或使用更小的帧尺寸")
    else:
        print("  ✅ 性能平衡良好")
    
    print(f"""
📁 输出文件:
  目录：{os.path.abspath(OUTPUT_DIR)}
  生成的图片：每 10 帧保存一次
""")
    
    # 保存统计结果
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    stats_path = os.path.join(OUTPUT_DIR, f'fps_stats_{timestamp}.txt')
    with open(stats_path, 'w', encoding='utf-8') as f:
        f.write(f"帧率性能测试报告\n")
        f.write(f"时间：{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"=" * 50 + "\n\n")
        f.write(f"帧率统计:\n")
        f.write(f"  平均 FPS: {avg_fps:.1f}\n")
        f.write(f"  最低 FPS: {min_fps:.1f}\n")
        f.write(f"  最高 FPS: {max_fps:.1f}\n\n")
        f.write(f"时间分解:\n")
        f.write(f"  平均捕获时间：{avg_capture:.1f}ms\n")
        f.write(f"  平均检测时间：{avg_detect:.1f}ms\n")
        f.write(f"  平均总时间：{avg_total:.1f}ms\n\n")
        f.write(f"详细数据:\n")
        for i, fps in enumerate(fps_list):
            f.write(f"  帧 {i+1}: {fps:.1f} FPS, {total_times[i]*1000:.1f}ms\n")
    
    print(f"📄 统计报告已保存：{stats_path}")
    
    # 清理
    picam2.stop()
    print("\n" + "=" * 70)
    print("测试完成！")
    print("=" * 70)

if __name__ == '__main__':
    main()
