#!/usr/bin/env python3
"""
指针式仪表读数识别系统 - Xvfb 虚拟显示器版本
使用 Xvfb 模拟 X11 环境，可在无头模式下运行 OpenCV GUI
"""

import cv2
import numpy as np
import os
import sys
from ultralytics import YOLO
import datetime
from math import sqrt
from picamera2 import Picamera2
import time
import subprocess
import signal

# 解决中文字体显示问题
def putChineseText(img, text, position, textColor=(0, 255, 0), textSize=30):
    """在图像上显示中文"""
    cv2.putText(img, text, position, cv2.FONT_HERSHEY_SIMPLEX, 0.8, textColor, 2)
    return img

class OpenCVDemo:
    def __init__(self):
        # 相对路径设置
        self.base_path = os.path.dirname(os.path.abspath(__file__))
        self.model_path = os.path.join(self.base_path, 'runs/sets/3pointer_newmethod2/weights/best.onnx')
        self.txt_path = os.path.join(self.base_path, 'Result_pointer_newmethod2.txt')
        self.output_path = os.path.join(self.base_path, 'outputs_xvfb/')

        # 确保输出目录存在
        if not os.path.exists(self.output_path):
            os.makedirs(self.output_path)

        # 图像相关
        self.current_image = None
        self.display_image = None
        self.image_path = None
        self.image_name = None
        self.result_string = None

        # 视频相关（树莓派摄像头）
        self.picam2 = None
        self.is_realtime = False
        self.camera_initialized = False

        # 状态信息
        self.status = "Standby"
        self.time_str = ""
        self.angle1 = ""
        self.angle2 = ""
        
        # 帧率统计
        self.fps = 0
        self.frame_count = 0
        self.last_fps_time = time.time()
        self.fps_history = []

        # 加载模型
        print(f"Loading model: {self.model_path}")
        self.yolo = YOLO(self.model_path, task='detect')

        # 按钮区域定义 (x1, y1, x2, y2, text)
        self.buttons = [
            (50, 500, 200, 550, "Load Image"),
            (250, 500, 400, 550, "Detect"),
            (450, 500, 600, 550, "Start Video"),
            (650, 500, 800, 550, "Stop Video"),
            (850, 500, 1000, 550, "Confirm"),
            (50, 570, 200, 620, "Modify"),
            (250, 570, 400, 620, "Clear"),
            (450, 570, 800, 620, "Raspberry Pi Camera"),
        ]

        # 鼠标事件相关
        self.mouse_x = 0
        self.mouse_y = 0
        self.is_dragging = False

    def GetClockAngle(self, v1, v2):
        """计算两个向量之间的夹角"""
        TheNorm = np.linalg.norm(v1) * np.linalg.norm(v2)
        rho = np.rad2deg(np.arcsin(np.cross(v1, v2) / TheNorm))
        theta = np.rad2deg(np.arccos(np.dot(v1, v2) / TheNorm))
        if rho > 0:
            return theta
        else:
            return 360 - theta

    def drawUI(self, frame):
        """绘制 UI 界面"""
        # 创建顶部信息栏
        w = 1150  # 总宽度
        display_width = 800
        display_height = 500

        info_height = 80
        info_panel = np.zeros((info_height, w, 3), dtype=np.uint8)
        info_panel[:] = (40, 40, 40)

        # 标题
        cv2.putText(info_panel, "Pointer Meter Detection (Xvfb)",
                    (w//2 - 280, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)

        # 状态栏
        status_height = 50
        status_panel = np.zeros((status_height, w, 3), dtype=np.uint8)
        status_panel[:] = (30, 30, 30)

        # 状态文本
        cv2.putText(status_panel, f"Status: {self.status}",
                    (50, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        
        # FPS 显示（右侧）
        fps_color = (0, 255, 0) if self.fps >= 10 else (0, 255, 255) if self.fps >= 5 else (0, 0, 255)
        cv2.putText(status_panel, f"FPS: {self.fps:.1f}",
                    (w - 200, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.7, fps_color, 2)

        # 右侧信息面板 (高度与显示区域一致)
        info_panel_right = np.zeros((display_height, 350, 3), dtype=np.uint8)
        info_panel_right[:] = (30, 30, 30)

        # 结果显示
        cv2.putText(info_panel_right, "Detection Results",
                    (80, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 0), 2)

        cv2.putText(info_panel_right, f"Time: {self.time_str}",
                    (30, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)

        cv2.putText(info_panel_right, f"Reading: {self.result_string if self.result_string else 'N/A'}",
                    (30, 130), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 1)

        cv2.putText(info_panel_right, f"Pointer Angle: {self.angle1}",
                    (30, 170), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)

        cv2.putText(info_panel_right, f"Scale Angle: {self.angle2}",
                    (30, 210), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)
        
        # 帧率统计信息
        cv2.putText(info_panel_right, "Performance",
                    (80, 260), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 0), 2)
        cv2.putText(info_panel_right, f"Current FPS: {self.fps:.1f}",
                    (30, 300), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 1)
        cv2.putText(info_panel_right, f"Avg FPS: {sum(self.fps_history)/len(self.fps_history) if self.fps_history else 0:.1f}",
                    (30, 330), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)
        cv2.putText(info_panel_right, f"Frame Count: {self.frame_count}",
                    (30, 360), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)

        # 按钮区域
        button_panel = np.zeros((150, w, 3), dtype=np.uint8)
        button_panel[:] = (50, 50, 50)

        for x1, y1, x2, y2, text in self.buttons:
            # 检查是否是摄像头按钮
            if "Camera" in text:
                if "Raspberry" in text or "Pi" in text:
                    # 树莓派摄像头按钮固定显示
                    if self.camera_initialized:
                        cv2.rectangle(button_panel, (x1, y1), (x2, y2), (0, 255, 0), -1)
                    else:
                        cv2.rectangle(button_panel, (x1, y1), (x2, y2), (100, 100, 100), -1)
                    cv2.putText(button_panel, text, (x1 + 10, y2 - 15),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
                else:
                    # 旧的 Camera 0/1/2 按钮隐藏（显示为灰色）
                    cv2.rectangle(button_panel, (x1, y1), (x2, y2), (50, 50, 50), -1)
                    cv2.putText(button_panel, text, (x1 + 10, y2 - 15),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (100, 100, 100), 1)
            elif text == "Start Video" and self.is_realtime:
                cv2.rectangle(button_panel, (x1, y1), (x2, y2), (0, 200, 0), -1)
                cv2.putText(button_panel, text, (x1 + 10, y2 - 15),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
            elif text == "Stop Video" and not self.is_realtime:
                cv2.rectangle(button_panel, (x1, y1), (x2, y2), (100, 100, 100), -1)
                cv2.putText(button_panel, text, (x1 + 10, y2 - 15),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)
            else:
                cv2.rectangle(button_panel, (x1, y1), (x2, y2), (80, 80, 80), -1)
                cv2.putText(button_panel, text, (x1 + 10, y2 - 15),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

        # 组合所有面板
        if self.current_image is not None:
            display_img = self.current_image.copy()
            # 调整大小
            display_img = cv2.resize(display_img, (display_width, display_height))
        else:
            display_img = np.zeros((display_height, display_width, 3), dtype=np.uint8)
            cv2.putText(display_img, "No Image Loaded",
                        (display_width//2 - 100, display_height//2),
                        cv2.FONT_HERSHEY_SIMPLEX, 1, (100, 100, 100), 2)

        # 拼接最终界面
        top = np.hstack([info_panel, np.zeros((info_height, 0, 3), dtype=np.uint8)])
        middle = np.hstack([display_img, info_panel_right])
        bottom = button_panel

        final_frame = np.vstack([top, middle, bottom])

        return final_frame

    def mouseCallback(self, event, x, y, flags, param):
        """鼠标回调函数"""
        self.mouse_x = x
        self.mouse_y = y

        if event == cv2.EVENT_LBUTTONDOWN:
            # 检查点击的按钮
            for x1, y1, x2, y2, text in self.buttons:
                if x1 <= x <= x2 and y1 + 630 <= y <= y2 + 630:  # 调整坐标偏移
                    self.onButtonClick(text)
                    break

    def onButtonClick(self, button_name):
        """处理按钮点击"""
        if button_name == "Load Image":
            self.loadImage()
        elif button_name == "Detect":
            self.detectImage()
        elif button_name == "Start Video":
            self.startRealtime()
        elif button_name == "Stop Video":
            self.stopRealtime()
        elif button_name == "Confirm":
            self.confirm()
        elif button_name == "Modify":
            self.modify()
        elif button_name == "Clear":
            self.clear()
        elif "Camera" in button_name:
            self.status = "Using Raspberry Pi Camera (fixed)"

    def loadImage(self):
        """加载图像"""
        print("Click 'Load Image' button to select an image")
        # 使用文件对话框
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        file_path = filedialog.askopenfilename(
            title="Select Image",
            filetypes=[("Image files", "*.jpg *.jpeg *.png *.bmp"), ("All files", "*.*")]
        )
        root.destroy()

        if file_path:
            self.image_path = file_path
            self.current_image = cv2.imread(file_path)
            self.image_name = os.path.basename(file_path).split('.')[0]
            self.status = f"Loaded: {os.path.basename(file_path)}"
            print(f"Loaded image: {file_path}")

    def detectImage(self):
        """检测图像"""
        if self.current_image is None:
            self.status = "No image to detect"
            return

        self.status = "Detecting..."

        # 保存临时图像用于检测
        temp_path = os.path.join(self.output_path, "temp_detect.jpg")
        cv2.imwrite(temp_path, self.current_image)

        # 进行检测
        results = self.yolo(source=temp_path, conf=0.3, verbose=False)

        # 获取检测后的图像
        self.current_image = results[0].plot()

        # 处理检测结果
        try:
            data = results[0].boxes.data.cpu().numpy()
            if len(data) >= 4:
                sorted_indices = np.argsort(data[:, -1])
                data_sorted = data[sorted_indices]

                # 0 刻度线坐标
                x_0 = data_sorted[0][0]
                y_0 = data_sorted[0][3]
                # 终止刻度线坐标
                x_25 = data_sorted[1][2]
                y_25 = data_sorted[1][3]
                # 指针端点坐标
                x_p = data_sorted[2][0]
                y_p = data_sorted[2][1]
                # 圆心坐标
                x_c = (data_sorted[3][0] + data_sorted[3][2]) / 2
                y_c = (data_sorted[3][1] + data_sorted[3][3]) / 2

                v1 = [x_0 - x_c, y_0 - y_c]
                v2 = [x_p - x_c, y_p - y_c]
                theta = self.GetClockAngle(v1, v2)

                v3 = [x_0 - x_c, y_0 - y_c]
                v4 = [x_25 - x_c, y_25 - y_c]
                theta2 = self.GetClockAngle(v3, v4)

                division = 25 / theta2
                readValue = division * theta + 0.3
                r1 = round(readValue, 2)

                self.result_string = str(r1)
                self.time_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self.angle1 = str(round(theta, 2))
                self.angle2 = str(round(theta2, 2))

                # 保存结果到文件
                with open(self.txt_path, 'a') as f:
                    f.write(f"{self.time_str}\n")
                    f.write(f"0-{self.angle1}, End-{self.angle2}\n")
                    f.write(f"Reading: {self.result_string}\n")

                self.status = f"Detection complete: {self.result_string}"
            else:
                self.status = "Detection failed: insufficient objects"
        except Exception as e:
            self.status = f"Detection error: {str(e)}"

    def startRealtime(self):
        """开始实时检测（树莓派摄像头）"""
        if self.is_realtime:
            return

        self.status = "Initializing camera..."
        print("[INFO] Initializing Raspberry Pi camera...")

        try:
            # 初始化树莓派摄像头
            self.picam2 = Picamera2()
            
            # 配置视频流（640x480 适合实时检测）
            config = self.picam2.create_video_configuration(
                main={"size": (640, 480)},
                display=None,
                encode=None
            )
            self.picam2.configure(config)
            
            # 启动摄像头
            self.picam2.start()
            
            # 等待摄像头预热
            print("[INFO] Warming up camera...")
            time.sleep(2)
            
            self.is_realtime = True
            self.camera_initialized = True
            self.status = "Realtime detection (Pi Camera)"
            print("[INFO] Camera started successfully!")
            
        except Exception as e:
            self.status = f"Camera error: {str(e)}"
            self.is_realtime = False
            self.camera_initialized = False
            print(f"[ERROR] Failed to start camera: {e}")

    def stopRealtime(self):
        """停止实时检测（树莓派摄像头）"""
        self.is_realtime = False
        
        if self.picam2:
            try:
                self.picam2.stop()
                self.picam2 = None
                print("[INFO] Camera stopped")
            except Exception as e:
                print(f"[ERROR] Error stopping camera: {e}")
        
        self.camera_initialized = False
        self.status = "Realtime stopped"

    def confirm(self):
        """确认结果"""
        if self.result_string:
            with open(self.txt_path, 'a') as f:
                f.write("Reading is correct.\n")
            self.status = "Result confirmed"

    def modify(self):
        """修改结果"""
        if not self.result_string:
            self.status = "No result to modify"
            return

        import tkinter as tk
        from tkinter import simpledialog

        root = tk.Tk()
        root.withdraw()
        new_value = simpledialog.askstring("Modify", "Enter corrected value:",
                                           initialvalue=self.result_string)
        root.destroy()

        if new_value:
            with open(self.txt_path, 'a') as f:
                f.write(f"Corrected reading: {new_value}\n")
            self.result_string = new_value
            self.status = f"Value modified to: {new_value}"

    def clear(self):
        """清除记录"""
        with open(self.txt_path, 'w') as f:
            f.write("")
        self.status = "Records cleared"

    def processFrame(self, frame=None):
        """处理视频帧（树莓派摄像头）"""
        frame_start_time = time.time()
        
        # 从树莓派摄像头捕获帧
        if self.picam2:
            try:
                frame = self.picam2.capture_array()
                # 处理图像格式（去掉 alpha 通道）
                if frame.shape[2] == 4:
                    frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
                elif frame.shape[2] == 3:
                    frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
            except Exception as e:
                print(f"[ERROR] Capture error: {e}")
                return None
        elif frame is None:
            return None

        # 进行 YOLO 检测
        results = self.yolo(source=frame, conf=0.3, verbose=False)

        # 获取检测后的图像
        annotated_frame = results[0].plot()

        # 处理检测结果
        try:
            data = results[0].boxes.data.cpu().numpy()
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
                theta = self.GetClockAngle(v1, v2)

                v3 = [x_0 - x_c, y_0 - y_c]
                v4 = [x_25 - x_c, y_25 - y_c]
                theta2 = self.GetClockAngle(v3, v4)

                division = 25 / theta2
                readValue = division * theta + 0.3
                r1 = round(readValue, 2)

                self.result_string = str(r1)
                self.time_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self.angle1 = str(round(theta, 2))
                self.angle2 = str(round(theta2, 2))
        except:
            pass

        # 计算帧率
        frame_end_time = time.time()
        frame_time = frame_end_time - frame_start_time
        if frame_time > 0:
            current_fps = 1.0 / frame_time
            self.fps_history.append(current_fps)
            # 保留最近 30 帧的 FPS
            if len(self.fps_history) > 30:
                self.fps_history.pop(0)
            self.fps = sum(self.fps_history) / len(self.fps_history)
        
        # 在图像上显示 FPS
        cv2.putText(annotated_frame, f"FPS: {self.fps:.1f}", (10, 30),
                   cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        
        return annotated_frame

    def run(self):
        """主循环"""
        # 创建窗口
        cv2.namedWindow("Pointer Detection System (Xvfb)", cv2.WINDOW_NORMAL)
        cv2.setMouseCallback("Pointer Detection System (Xvfb)", self.mouseCallback)

        print("=" * 60)
        print("Pointer Meter Reading Detection System (OpenCV + Xvfb)")
        print("=" * 60)
        print("Instructions:")
        print("  - Click 'Load Image' to select an image")
        print("  - Click 'Detect' to perform detection")
        print("  - Click 'Start Video' to start realtime detection")
        print("  - Click 'Stop Video' to stop realtime detection")
        print("  - Click 'Confirm' to confirm result")
        print("  - Click 'Modify' to modify result")
        print("  - Click 'Clear' to clear records")
        print("  - Press 'q' to quit")
        print("=" * 60)
        print("[INFO] Using Xvfb virtual display")
        print("[INFO] Using Raspberry Pi Camera (picamera2)")
        print("[INFO] FPS visualization enabled")
        print("=" * 60)
        print("FPS 颜色说明:")
        print("  🟢 绿色：FPS >= 10 (流畅)")
        print("  🟡 黄色：FPS >= 5 (可接受)")
        print("  🔴 红色：FPS < 5 (卡顿)")
        print("=" * 60)

        while True:
            if self.is_realtime and self.camera_initialized:
                # 树莓派摄像头在 processFrame 中捕获
                self.current_image = self.processFrame(None)
                if self.current_image is not None:
                    self.frame_count += 1
                else:
                    self.status = "Cannot read frame"
            elif self.is_realtime and not self.camera_initialized:
                self.is_realtime = False
                self.status = "Camera not initialized"

            # 绘制 UI 并显示
            ui_frame = self.drawUI(self.current_image if self.current_image is not None else np.zeros((500, 800, 3), dtype=np.uint8))
            cv2.imshow("Pointer Detection System (Xvfb)", ui_frame)

            # 按键处理
            key = cv2.waitKey(30) & 0xFF
            if key == ord('q'):
                break
            elif key == ord('l'):
                self.loadImage()
            elif key == ord('d'):
                self.detectImage()
            elif key == ord('s'):
                self.startRealtime()
            elif key == ord('x'):
                self.stopRealtime()

        # 清理
        self.stopRealtime()
        cv2.destroyAllWindows()

def start_xvfb():
    """启动 Xvfb 虚拟显示器"""
    print("[INFO] Starting Xvfb virtual display...")
    
    # 检查 Xvfb 是否已安装
    try:
        subprocess.run(['which', 'Xvfb'], check=True, capture_output=True)
    except subprocess.CalledProcessError:
        print("[ERROR] Xvfb not found! Please install it:")
        print("  sudo apt-get install -y xvfb")
        return None
    
    # 启动 Xvfb
    xvfb = subprocess.Popen(['Xvfb', ':99', '-screen', '0', '1920x1080x24'])
    time.sleep(1)
    
    # 设置 DISPLAY 环境变量
    os.environ['DISPLAY'] = ':99'
    print("[INFO] Xvfb started on display :99")
    
    return xvfb

def main():
    # 启动 Xvfb
    xvfb = start_xvfb()
    
    if xvfb is None:
        print("[ERROR] Failed to start Xvfb")
        return
    
    try:
        # 运行程序
        demo = OpenCVDemo()
        demo.run()
    finally:
        # 清理 Xvfb
        if xvfb:
            print("[INFO] Stopping Xvfb...")
            xvfb.terminate()
            xvfb.wait()
            print("[INFO] Xvfb stopped")

if __name__ == "__main__":
    main()
