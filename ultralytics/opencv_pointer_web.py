#!/usr/bin/env python3
"""
指针式仪表读数识别系统 - Flask Web 版本
通过浏览器访问，支持远程查看和检测
无需显示器，适合树莓派无头模式
"""

from flask import Flask, render_template_string, Response, jsonify, request
from picamera2 import Picamera2
from ultralytics import YOLO
import cv2
import numpy as np
import datetime
import os
import time
import threading
import base64
import json
import queue
import serial
import serial.tools.list_ports

app = Flask(__name__)

# ==================== 配置 ====================

BASE_PATH = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_PATH, 'runs/sets/3pointer_newmethod2/weights/best.onnx')
OUTPUT_DIR = os.path.join(BASE_PATH, 'web_outputs')
os.makedirs(OUTPUT_DIR, exist_ok=True)

# 串口配置
SERIAL_PORT = '/dev/serial0'
BAUDRATE = 115200
SERIAL_TIMEOUT = 1

LIMIT_SERIAL_PORT = '/dev/ttyAMA4'
LIMIT_BAUDRATE = 115200
LIMIT_SERIAL_TIMEOUT = 0.2

SETTLE_TIME_SECONDS = 10

FORWARD_STOP_MESSAGES = {"F", "SF", "StopForward"}
BACK_STOP_MESSAGES = {"B", "SB", "StopBack"}

# ==================== 全局变量 ====================

class MotorController:
    """电机控制器 - 适配 main.c"""
    def __init__(self):
        self.serial_port = None
        self.is_connected = False
        self.is_connecting = False
        self.motor_status = "STOPPED"  # STOPPED, RUNNING, REVERSE
        self.received_data = []
        self.lock = threading.Lock()
        self.state_lock = threading.Lock()
        self.read_thread = None
        self.running = False
        self.max_received = 50  # 最多保留 50 条接收记录
        self.last_error = None
        
    def connect(self):
        """连接串口"""
        with self.state_lock:
            if self.is_connected and self.serial_port and self.serial_port.is_open:
                self.last_error = None
                return True
            if self.is_connecting:
                self.last_error = "串口正在连接中，请稍后再试"
                return False
            self.is_connecting = True
            self.last_error = None

            try:
                # 清理可能残留的半连接状态
                if self.serial_port and self.serial_port.is_open:
                    self.serial_port.close()
                self.serial_port = None
                self.running = False
                self.is_connected = False

                print(f"[MOTOR] 正在连接串口：{SERIAL_PORT} @ {BAUDRATE}")
                serial_kwargs = dict(
                    port=SERIAL_PORT,
                    baudrate=BAUDRATE,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    bytesize=serial.EIGHTBITS,
                    timeout=SERIAL_TIMEOUT
                )

                # Linux 下启用独占模式可减少“有时被占用”的随机性
                try:
                    self.serial_port = serial.Serial(exclusive=True, **serial_kwargs)
                except TypeError:
                    self.serial_port = serial.Serial(**serial_kwargs)

                self.is_connected = True
                self.running = True

                # 等待 MCU 端稳定，并清掉历史缓冲，避免刚连上就读到旧数据
                time.sleep(0.2)
                self.serial_port.reset_input_buffer()
                self.serial_port.reset_output_buffer()

                self.read_thread = threading.Thread(target=self._read_loop, daemon=True)
                self.read_thread.start()

                print("[MOTOR] 串口连接成功！")
                return True
            except serial.SerialException as e:
                self.last_error = str(e)
                print(f"[MOTOR] 连接失败：{e}")
                return False
            except Exception as e:
                self.last_error = str(e)
                print(f"[MOTOR] 未知错误：{e}")
                return False
            finally:
                if not self.is_connected:
                    self.running = False
                    self.serial_port = None
                self.is_connecting = False
    
    def disconnect(self):
        """断开串口"""
        with self.state_lock:
            self.running = False
            # 先关闭串口，让 readline() 阻塞被唤醒
            if self.serial_port and self.serial_port.is_open:
                try:
                    self.serial_port.close()
                    print("[MOTOR] 串口已关闭")
                except Exception as e:
                    self.last_error = str(e)
                    print(f"[MOTOR] 关闭串口失败：{e}")
            # 等待读取线程退出
            if self.read_thread and self.read_thread.is_alive():
                self.read_thread.join(timeout=1)
                if self.read_thread.is_alive():
                    print("[MOTOR] 警告：读取线程未正常退出")
            self.is_connected = False
            self.is_connecting = False
            self.motor_status = "STOPPED"
            self.serial_port = None
            print("[MOTOR] 串口已断开")
    
    def _read_loop(self):
        """串口读取线程 - 接收单片机回复"""
        while self.running and self.is_connected:
            try:
                if self.serial_port.in_waiting > 0:
                    line = self.serial_port.readline()
                    if line:
                        try:
                            decoded = line.decode('utf-8').strip()
                            timestamp = datetime.datetime.now().strftime("%H:%M:%S")
                            
                            with self.lock:
                                self.received_data.append({
                                    'timestamp': timestamp,
                                    'data': decoded,
                                    'direction': 'RX'
                                })
                                # 限制缓冲区大小
                                if len(self.received_data) > self.max_received:
                                    self.received_data.pop(0)
                            
                            print(f"[{timestamp}] RX: {decoded}")
                            
                            # 根据回复更新电机状态
                            if "Started" in decoded and "Back" not in decoded:
                                self.motor_status = "RUNNING"
                            elif "Started Back" in decoded:
                                self.motor_status = "REVERSE"
                            elif "Stopped" in decoded:
                                self.motor_status = "STOPPED"
                                
                        except UnicodeDecodeError:
                            hex_data = ' '.join(f'{b:02x}' for b in line)
                            timestamp = datetime.datetime.now().strftime("%H:%M:%S")
                            with self.lock:
                                self.received_data.append({
                                    'timestamp': timestamp,
                                    'data': hex_data,
                                    'direction': 'RX(HEX)'
                                })
            except Exception as e:
                print(f"[MOTOR] 读取错误：{e}")
                time.sleep(1)
    
    def send(self, data):
        """发送数据"""
        with self.state_lock:
            if not self.is_connected or not self.serial_port or not self.serial_port.is_open:
                return {'success': False, 'error': '串口未连接'}
            
            try:
                if isinstance(data, str):
                    data = data.encode('utf-8')
                
                self.serial_port.write(data)
                self.serial_port.flush()
                
                timestamp = datetime.datetime.now().strftime("%H:%M:%S")
                with self.lock:
                    self.received_data.append({
                        'timestamp': timestamp,
                        'data': data.decode('utf-8', errors='ignore'),
                        'direction': 'TX'
                    })
                
                print(f"[{timestamp}] TX: {data.decode('utf-8', errors='ignore')}")
                return {'success': True}
            except Exception as e:
                self.last_error = str(e)
                return {'success': False, 'error': str(e)}
    
    def motor_start(self):
        """启动电机（正转）- 发送 's'"""
        msg = "s\n"
        result = self.send(msg)
        if result['success']:
            print("[MOTOR] 发送启动指令：s")
        return result
    
    def motor_stop(self):
        """停止电机 - 发送 'a'"""
        msg = "a\n"
        result = self.send(msg)
        if result['success']:
            print("[MOTOR] 发送停止指令：a")
        return result
    
    def motor_reverse(self):
        """反转电机 - 发送 'b'"""
        msg = "b\n"
        result = self.send(msg)
        if result['success']:
            print("[MOTOR] 发送反转指令：b")
        return result
    
    def get_status(self):
        """获取状态"""
        with self.lock:
            recent_data = list(self.received_data[-20:])  # 返回最近 20 条
        return {
            'connected': self.is_connected,
            'connecting': self.is_connecting,
            'motor_status': self.motor_status,
            'port': SERIAL_PORT,
            'baudrate': BAUDRATE,
            'last_error': self.last_error,
            'received_count': len(self.received_data),
            'recent_data': recent_data
        }
    
    def clear_buffer(self):
        """清空缓冲区"""
        with self.lock:
            self.received_data.clear()


class LimitController:
    """瑞萨限位通知串口控制器"""
    def __init__(self):
        self.serial_port = None
        self.is_connected = False
        self.is_connecting = False
        self.lock = threading.Lock()
        self.state_lock = threading.Lock()
        self.read_thread = None
        self.running = False
        self.last_error = None
        self.max_received = 50
        self.received_data = []
        self.message_queue = queue.Queue()

    def connect(self):
        """连接限位通知串口"""
        with self.state_lock:
            if self.is_connected and self.serial_port and self.serial_port.is_open:
                self.last_error = None
                return True
            if self.is_connecting:
                self.last_error = "限位串口正在连接中，请稍后再试"
                return False
            self.is_connecting = True
            self.last_error = None

            try:
                if self.serial_port and self.serial_port.is_open:
                    self.serial_port.close()
                self.serial_port = None
                self.running = False
                self.is_connected = False

                print(f"[LIMIT] 正在连接限位串口：{LIMIT_SERIAL_PORT} @ {LIMIT_BAUDRATE}")
                serial_kwargs = dict(
                    port=LIMIT_SERIAL_PORT,
                    baudrate=LIMIT_BAUDRATE,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    bytesize=serial.EIGHTBITS,
                    timeout=LIMIT_SERIAL_TIMEOUT
                )
                try:
                    self.serial_port = serial.Serial(exclusive=True, **serial_kwargs)
                except TypeError:
                    self.serial_port = serial.Serial(**serial_kwargs)

                self.is_connected = True
                self.running = True
                time.sleep(0.2)
                self.serial_port.reset_input_buffer()
                self.read_thread = threading.Thread(target=self._read_loop, daemon=True)
                self.read_thread.start()
                print("[LIMIT] 限位串口连接成功！")
                return True
            except serial.SerialException as e:
                self.last_error = str(e)
                print(f"[LIMIT] 连接失败：{e}")
                return False
            except Exception as e:
                self.last_error = str(e)
                print(f"[LIMIT] 未知错误：{e}")
                return False
            finally:
                if not self.is_connected:
                    self.running = False
                    self.serial_port = None
                self.is_connecting = False

    def disconnect(self):
        """断开限位通知串口"""
        with self.state_lock:
            self.running = False
            if self.serial_port and self.serial_port.is_open:
                try:
                    self.serial_port.close()
                    print("[LIMIT] 限位串口已关闭")
                except Exception as e:
                    self.last_error = str(e)
                    print(f"[LIMIT] 关闭串口失败：{e}")
            if self.read_thread and self.read_thread.is_alive():
                self.read_thread.join(timeout=1)
            self.is_connected = False
            self.is_connecting = False
            self.serial_port = None

    def _read_loop(self):
        """读取瑞萨板消息"""
        while self.running and self.is_connected:
            try:
                line = self.serial_port.readline()
                if not line:
                    continue
                decoded = line.decode('utf-8', errors='ignore').strip()
                if not decoded:
                    continue
                timestamp = datetime.datetime.now().strftime("%H:%M:%S")
                with self.lock:
                    self.received_data.append({
                        'timestamp': timestamp,
                        'data': decoded,
                        'direction': 'RX'
                    })
                    if len(self.received_data) > self.max_received:
                        self.received_data.pop(0)
                self.message_queue.put(decoded)
                print(f"[{timestamp}] LIMIT RX: {decoded}")
            except Exception as e:
                self.last_error = str(e)
                print(f"[LIMIT] 读取错误：{e}")
                time.sleep(0.5)

    def get_next_message(self, timeout=0.1):
        """获取下一条瑞萨通知"""
        try:
            return self.message_queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def clear_buffer(self):
        """清空读取缓存"""
        with self.lock:
            self.received_data.clear()
        while True:
            try:
                self.message_queue.get_nowait()
            except queue.Empty:
                break

    def get_status(self):
        """获取限位串口状态"""
        with self.lock:
            recent_data = list(self.received_data[-20:])
        return {
            'connected': self.is_connected,
            'connecting': self.is_connecting,
            'port': LIMIT_SERIAL_PORT,
            'baudrate': LIMIT_BAUDRATE,
            'last_error': self.last_error,
            'received_count': len(self.received_data),
            'recent_data': recent_data
        }


class DetectionSystem:
    def __init__(self):
        self.picam2 = None
        self.yolo = None
        self.is_running = False
        self.camera_initialized = False
        self.current_frame = None
        self.last_result = None
        self.lock = threading.Lock()
        self.stream_thread = None
        self.stream_lock = threading.Lock()
        self.latest_frame_bytes = None
        self.latest_frame = None
        self.detect_fps = 0.0
        self.detect_fps_history = []
        self.last_detect_time = None
        self.stream_fps = 0.0
        self.stream_fps_history = []
        
        # 检测结果
        self.reading = None
        self.pointer_angle = None
        self.scale_angle = None
        self.timestamp = None
        self.detected_objects = 0
        
        # 帧率统计
        self.fps = 0
        self.frame_count = 0
        self.last_fps_time = time.time()
        self.fps_history = []
        self.fps_display = "0.0"
        self.detect_interval = 2
        self.detect_counter = 0
        
        # 电机控制器
        self.motor_controller = MotorController()
        self.limit_controller = LimitController()

        # 自动流程状态
        self.workflow_lock = threading.Lock()
        self.workflow_thread = None
        self.workflow_active = False
        self.workflow_state = "IDLE"
        self.workflow_error = None
        self.workflow_last_event = None
        self.workflow_saved_path = None
        self.workflow_saved_result = None
        self.workflow_wait_deadline = None
        
    def init_camera(self):
        """初始化摄像头"""
        try:
            if self.picam2:
                try:
                    self.picam2.stop()
                except Exception:
                    pass
                try:
                    self.picam2.close()
                except Exception:
                    pass
                self.picam2 = None

            print("[INFO] Initializing Raspberry Pi camera...")
            self.picam2 = Picamera2()
            config = self.picam2.create_video_configuration(
                main={"size": (640, 480)},
                display=None,
                encode=None
            )
            self.picam2.configure(config)
            self.picam2.start()
            time.sleep(2)  # 预热
            self.camera_initialized = True
            print("[INFO] Camera started successfully!")
            return True
        except Exception as e:
            print(f"[ERROR] Camera init failed: {e}")
            return False
    
    def load_model(self):
        """加载 YOLO 模型"""
        try:
            print(f"[INFO] Loading model: {MODEL_PATH}")
            self.yolo = YOLO(MODEL_PATH, task='detect')
            print("[INFO] Model loaded")
            return True
        except Exception as e:
            print(f"[ERROR] Model load failed: {e}")
            return False
    
    def start(self):
        """启动检测系统"""
        if not self.camera_initialized:
            if not self.init_camera():
                return False
        if not self.yolo:
            if not self.load_model():
                return False
        
        if self.is_running:
            return True

        self.is_running = True
        self.stream_thread = threading.Thread(target=self._stream_loop, daemon=True)
        self.stream_thread.start()
        return True
    
    def stop(self):
        """停止检测系统"""
        self.is_running = False
        if self.stream_thread and self.stream_thread.is_alive():
            self.stream_thread.join(timeout=1)
        self.stream_thread = None
        if self.picam2:
            try:
                self.picam2.stop()
                try:
                    self.picam2.close()
                except Exception:
                    pass
                self.picam2 = None
                print("[INFO] Camera stopped")
            except Exception as e:
                print(f"[ERROR] Error stopping camera: {e}")
        self.camera_initialized = False
        with self.stream_lock:
            self.latest_frame_bytes = None
            self.latest_frame = None
    
    def GetClockAngle(self, v1, v2):
        """计算两个向量的顺时针夹角"""
        TheNorm = np.linalg.norm(v1) * np.linalg.norm(v2)
        rho = np.rad2deg(np.arcsin(np.cross(v1, v2) / TheNorm))
        theta = np.rad2deg(np.arccos(np.dot(v1, v2) / TheNorm))
        if rho > 0:
            return theta
        else:
            return 360 - theta
    
    def process_frame(self, force_detect=False):
        """处理单帧"""
        frame_start_time = time.time()
        
        if not self.picam2 or not self.yolo:
            return None, None
        
        try:
            # 捕获帧
            frame = self.picam2.capture_array()
            
            # picamera2 输出是 RGB 格式，OpenCV 需要 BGR
            # 但 YOLO 和 MJPEG 流需要 RGB，所以保持 RGB 不变
            if frame.shape[2] == 4:
                frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2RGBA)  # 转为 RGBA
                frame = cv2.cvtColor(frame, cv2.COLOR_RGBA2RGB)   # 去掉 alpha 通道
            elif frame.shape[2] == 3:
                # 保持 RGB 不变（picamera2 默认就是 RGB）
                pass
            self.detect_counter += 1
            should_detect = force_detect or self.detect_counter % self.detect_interval == 1

            annotated_frame = frame.copy()
            result_data = None

            if should_detect:
                detect_start_time = time.time()
                # YOLO 检测
                results = self.yolo(source=frame, conf=0.3, verbose=False)
                annotated_frame = results[0].plot()

                # 处理检测结果
                try:
                    data = results[0].boxes.data.cpu().numpy()
                    self.detected_objects = len(data)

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
                        r1 = round(float(readValue), 2)

                        result_data = {
                            'reading': r1,
                            'pointer_angle': round(float(theta), 2),
                            'scale_angle': round(float(theta2), 2),
                            'timestamp': datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            'detected_objects': int(len(data)),
                            'keypoints': {
                                'zero_mark': [float(x_0), float(y_0)],
                                'end_mark': [float(x_25), float(y_25)],
                                'pointer': [float(x_p), float(y_p)],
                                'center': [float(x_c), float(y_c)]
                            }
                        }

                        # 保存结果到内存状态，实时视频不再每帧写盘
                        self.reading = r1
                        self.pointer_angle = round(theta, 2)
                        self.scale_angle = round(theta2, 2)
                        self.timestamp = result_data['timestamp']

                except Exception as e:
                    print(f"[DEBUG] Detection processing error: {e}")
                    self.detected_objects = len(data) if 'data' in locals() else 0

                detect_elapsed = time.time() - detect_start_time
                if detect_elapsed > 0:
                    current_detect_fps = 1.0 / detect_elapsed
                    self.detect_fps_history.append(current_detect_fps)
                    if len(self.detect_fps_history) > 30:
                        self.detect_fps_history.pop(0)
                    self.detect_fps = sum(self.detect_fps_history) / len(self.detect_fps_history)

            if self.reading is not None:
                cv2.putText(
                    annotated_frame,
                    f"Reading: {self.reading}",
                    (10, 110),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (0, 255, 0),
                    2
                )
            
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
                self.fps_display = f"{self.fps:.1f}"
            
            # 在图像上显示 FPS（左上角）
            fps_color = (0, 255, 0) if self.fps >= 10 else (0, 255, 255) if self.fps >= 5 else (0, 0, 255)
            cv2.putText(annotated_frame, f"FPS: {self.fps_display}", (10, 30),
                       cv2.FONT_HERSHEY_SIMPLEX, 1, fps_color, 2)
            
            # 添加帧数计数
            self.frame_count += 1
            cv2.putText(annotated_frame, f"Frame: {self.frame_count}", (10, 70),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 200, 200), 2)
            if self.detect_fps > 0:
                cv2.putText(annotated_frame, f"Detect FPS: {self.detect_fps:.1f}", (10, 150),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 200, 0), 2)
            
            return annotated_frame, result_data
            
        except Exception as e:
            print(f"[ERROR] Frame processing error: {e}")
            return None, None

    def _stream_loop(self):
        """后台持续采集/检测/编码，前端只读取缓存结果"""
        while self.is_running:
            frame, result = self.process_frame()
            if frame is None:
                time.sleep(0.05)
                continue

            encode_ok, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 65])
            if not encode_ok:
                continue

            with self.stream_lock:
                self.latest_frame = frame
                self.latest_frame_bytes = buffer.tobytes()
                self.last_result = result or self.last_result

    def get_latest_frame_bytes(self):
        """获取最近编码好的视频帧"""
        with self.stream_lock:
            return self.latest_frame_bytes
    
    def get_status(self):
        """获取系统状态"""
        avg_fps = sum(self.fps_history) / len(self.fps_history) if self.fps_history else 0
        return {
            'is_running': self.is_running,
            'camera_initialized': self.camera_initialized,
            'reading': float(self.reading) if self.reading is not None else None,
            'pointer_angle': float(self.pointer_angle) if self.pointer_angle is not None else None,
            'scale_angle': float(self.scale_angle) if self.scale_angle is not None else None,
            'timestamp': self.timestamp,
            'detected_objects': int(self.detected_objects),
            'fps': round(float(self.fps), 1),
            'fps_display': self.fps_display,
            'avg_fps': round(float(avg_fps), 1),
            'detect_fps': round(float(self.detect_fps), 1),
            'frame_count': int(self.frame_count),
            'fps_color': 'green' if self.fps >= 10 else 'yellow' if self.fps >= 5 else 'red',
            'workflow_active': self.workflow_active,
            'workflow_state': self.workflow_state,
            'workflow_error': self.workflow_error,
            'workflow_last_event': self.workflow_last_event,
            'workflow_saved_path': self.workflow_saved_path,
            'limit_serial': self.limit_controller.get_status()
        }

    def connect_all_serial(self):
        """同时连接 STM32 和瑞萨串口"""
        if not self.motor_controller.connect():
            return False, self.motor_controller.get_status().get('last_error') or 'STM32 串口连接失败'
        if not self.limit_controller.connect():
            self.motor_controller.disconnect()
            return False, self.limit_controller.get_status().get('last_error') or '瑞萨串口连接失败'
        return True, None

    def disconnect_all_serial(self):
        """断开所有串口并停止流程"""
        self.stop_workflow()
        self.limit_controller.disconnect()
        self.motor_controller.disconnect()

    def capture_and_save_result(self):
        """抓拍并保存当前识别结果"""
        frame, result = self.process_frame()
        if frame is None:
            raise RuntimeError("识别抓拍失败")

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = os.path.join(OUTPUT_DIR, f'workflow_{timestamp}.png')
        cv2.imwrite(output_path, frame)
        self.workflow_saved_path = output_path
        self.workflow_saved_result = result
        print(f"[FLOW] 检测结果已保存：{output_path}")
        return output_path, result

    def start_workflow(self):
        """启动自动流程"""
        with self.workflow_lock:
            if self.workflow_active:
                return {'success': False, 'error': '自动流程正在运行'}

            ok, error = self.connect_all_serial()
            if not ok:
                return {'success': False, 'error': error}

            self.limit_controller.clear_buffer()
            self.workflow_active = True
            self.workflow_state = "MOVING_FORWARD"
            self.workflow_error = None
            self.workflow_last_event = "开始正转"
            self.workflow_saved_path = None
            self.workflow_saved_result = None
            self.workflow_wait_deadline = None

            start_result = self.motor_controller.motor_start()
            if not start_result['success']:
                self.workflow_active = False
                self.workflow_state = "ERROR"
                self.workflow_error = start_result['error']
                return start_result

            self.workflow_thread = threading.Thread(target=self._workflow_loop, daemon=True)
            self.workflow_thread.start()
            print("[FLOW] 自动流程已启动")
            return {'success': True, 'message': '自动流程已启动'}

    def stop_workflow(self):
        """停止自动流程"""
        with self.workflow_lock:
            was_active = self.workflow_active
            self.workflow_active = False
            if self.workflow_state not in ("COMPLETED", "ERROR"):
                self.workflow_state = "STOPPED"
            self.workflow_wait_deadline = None

        if was_active:
            self.motor_controller.motor_stop()
        if self.is_running:
            self.stop()
        if self.workflow_thread and self.workflow_thread.is_alive():
            self.workflow_thread.join(timeout=1)
        return {'success': True, 'message': '自动流程已停止'}

    def _finish_workflow(self, state, event=None, error=None):
        """结束自动流程"""
        with self.workflow_lock:
            self.workflow_active = False
            self.workflow_state = state
            self.workflow_last_event = event
            self.workflow_error = error
            self.workflow_wait_deadline = None
        print(f"[FLOW] 流程结束：{state} | event={event} | error={error}")

    def _workflow_loop(self):
        """自动流程线程"""
        while True:
            with self.workflow_lock:
                if not self.workflow_active:
                    break
                current_state = self.workflow_state
                wait_deadline = self.workflow_wait_deadline

            message = self.limit_controller.get_next_message(timeout=0.1)
            if message:
                with self.workflow_lock:
                    self.workflow_last_event = message

                if current_state == "MOVING_FORWARD" and message in FORWARD_STOP_MESSAGES:
                    stop_result = self.motor_controller.motor_stop()
                    if not stop_result['success']:
                        self._finish_workflow("ERROR", event=message, error=stop_result['error'])
                        break

                    if not self.start():
                        self._finish_workflow("ERROR", event=message, error="检测系统启动失败")
                        break

                    with self.workflow_lock:
                        self.workflow_state = "WAITING_CAPTURE"
                        self.workflow_wait_deadline = time.time() + SETTLE_TIME_SECONDS
                        self.workflow_last_event = "前进到位，开始10秒识别"
                    print("[FLOW] 前进到位，开始10秒识别")
                    continue

                if current_state == "REVERSING" and message in BACK_STOP_MESSAGES:
                    stop_result = self.motor_controller.motor_stop()
                    if not stop_result['success']:
                        self._finish_workflow("ERROR", event=message, error=stop_result['error'])
                    else:
                        self.stop()
                        self._finish_workflow("COMPLETED", event=message)
                    break

            if current_state == "WAITING_CAPTURE" and wait_deadline and time.time() >= wait_deadline:
                try:
                    self.capture_and_save_result()
                except Exception as e:
                    self._finish_workflow("ERROR", event="capture", error=str(e))
                    self.motor_controller.motor_stop()
                    break

                if self.is_running:
                    self.stop()

                reverse_result = self.motor_controller.motor_reverse()
                if not reverse_result['success']:
                    self._finish_workflow("ERROR", event="reverse", error=reverse_result['error'])
                    break

                with self.workflow_lock:
                    self.workflow_state = "REVERSING"
                    self.workflow_last_event = "10秒识别结束，保留读数并开始倒车"
                    self.workflow_wait_deadline = None
                print("[FLOW] 10秒识别结束，保留读数并开始倒车")


# 创建全局检测系统实例
detection_system = DetectionSystem()

# ==================== HTML 模板 ====================

HTML_TEMPLATE = '''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>指针式仪表读数识别系统</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            padding: 20px;
        }
        .container {
            max-width: 1400px;
            margin: 0 auto;
        }
        .header {
            text-align: center;
            color: white;
            margin-bottom: 30px;
        }
        .header h1 {
            font-size: 2.5em;
            margin-bottom: 10px;
        }
        .header p {
            font-size: 1.1em;
            opacity: 0.9;
        }
        .main-content {
            display: grid;
            grid-template-columns: 1fr 400px;
            gap: 20px;
        }
        .video-panel {
            background: white;
            border-radius: 15px;
            padding: 20px;
            box-shadow: 0 10px 30px rgba(0,0,0,0.3);
        }
        .video-container {
            position: relative;
            width: 100%;
            padding-bottom: 75%;
            background: #000;
            border-radius: 10px;
            overflow: hidden;
        }
        .video-container img {
            position: absolute;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            object-fit: contain;
        }
        .info-panel {
            background: white;
            border-radius: 15px;
            padding: 20px;
            box-shadow: 0 10px 30px rgba(0,0,0,0.3);
        }
        .status-card {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 20px;
            border-radius: 10px;
            margin-bottom: 20px;
        }
        .status-card h3 {
            margin-bottom: 15px;
            font-size: 1.3em;
        }
        .status-item {
            display: flex;
            justify-content: space-between;
            margin-bottom: 10px;
            padding: 8px 0;
            border-bottom: 1px solid rgba(255,255,255,0.2);
        }
        .status-item:last-child {
            border-bottom: none;
        }
        .status-label {
            opacity: 0.9;
        }
        .status-value {
            font-weight: bold;
            font-size: 1.1em;
        }
        .reading-value {
            font-size: 2.5em;
            font-weight: bold;
            text-align: center;
            padding: 30px;
            background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
            border-radius: 10px;
            margin: 20px 0;
            color: white;
        }
        .controls {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 10px;
            margin-top: 20px;
        }
        .btn {
            padding: 15px 20px;
            border: none;
            border-radius: 8px;
            font-size: 1em;
            font-weight: bold;
            cursor: pointer;
            transition: all 0.3s;
            text-transform: uppercase;
        }
        .btn-primary {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
        }
        .btn-primary:hover {
            transform: translateY(-2px);
            box-shadow: 0 5px 15px rgba(102, 126, 234, 0.4);
        }
        .btn-danger {
            background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
            color: white;
        }
        .btn-danger:hover {
            transform: translateY(-2px);
            box-shadow: 0 5px 15px rgba(245, 87, 108, 0.4);
        }
        .btn:disabled {
            opacity: 0.5;
            cursor: not-allowed;
            transform: none;
        }
        .loading {
            text-align: center;
            padding: 50px;
            color: white;
            font-size: 1.2em;
        }
        .spinner {
            border: 4px solid rgba(255,255,255,0.3);
            border-top: 4px solid white;
            border-radius: 50%;
            width: 40px;
            height: 40px;
            animation: spin 1s linear infinite;
            margin: 0 auto 20px;
        }
        @keyframes spin {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(360deg); }
        }
        .log-panel {
            background: #1e1e1e;
            color: #00ff00;
            padding: 15px;
            border-radius: 10px;
            margin-top: 20px;
            max-height: 300px;
            overflow-y: auto;
            font-family: 'Courier New', monospace;
            font-size: 0.9em;
        }
        .log-entry {
            margin-bottom: 5px;
            padding: 5px;
            border-left: 3px solid #00ff00;
            padding-left: 10px;
        }
        .keypoints {
            background: #f8f9fa;
            padding: 15px;
            border-radius: 10px;
            margin-top: 15px;
        }
        .keypoints h4 {
            margin-bottom: 10px;
            color: #667eea;
        }
        .keypoint-item {
            display: flex;
            justify-content: space-between;
            padding: 5px 0;
            font-size: 0.9em;
        }
        @media (max-width: 900px) {
            .main-content {
                grid-template-columns: 1fr;
            }
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🎯 指针式仪表读数识别系统</h1>
            <p>Flask Web Version - 树莓派摄像头</p>
        </div>
        
        <div class="main-content">
            <div class="video-panel">
                <div class="video-container">
                    <img id="videoFrame" src="/video_feed" alt="Video Stream">
                </div>
                <div class="controls">
                    <button class="btn btn-primary" id="startBtn" onclick="startDetection()">
                        ▶️ 开始检测
                    </button>
                    <button class="btn btn-danger" id="stopBtn" onclick="stopDetection()" disabled>
                        ⏹️ 停止检测
                    </button>
                    <button class="btn btn-primary" onclick="captureFrame()">
                        📸 捕获帧
                    </button>
                    <button class="btn btn-primary" onclick="refreshStatus()">
                        🔄 刷新状态
                    </button>
                </div>
            </div>
            
            <div class="info-panel">
                <div class="status-card">
                    <h3>📊 系统状态</h3>
                    <div class="status-item">
                        <span class="status-label">运行状态:</span>
                        <span class="status-value" id="statusRunning">-</span>
                    </div>
                    <div class="status-item">
                        <span class="status-label">摄像头:</span>
                        <span class="status-value" id="statusCamera">-</span>
                    </div>
                    <div class="status-item">
                        <span class="status-label">实时 FPS:</span>
                        <span class="status-value" id="statusFps">-</span>
                    </div>
                    <div class="status-item">
                        <span class="status-label">平均 FPS:</span>
                        <span class="status-value" id="statusAvgFps">-</span>
                    </div>
                    <div class="status-item">
                        <span class="status-label">检测目标数:</span>
                        <span class="status-value" id="statusObjects">-</span>
                    </div>
                    <div class="status-item">
                        <span class="status-label">更新时间:</span>
                        <span class="status-value" id="statusTime">-</span>
                    </div>
                    <div class="status-item">
                        <span class="status-label">总帧数:</span>
                        <span class="status-value" id="statusFrames">-</span>
                    </div>
                    <div class="status-item">
                        <span class="status-label">自动流程:</span>
                        <span class="status-value" id="workflowState">IDLE</span>
                    </div>
                    <div class="status-item">
                        <span class="status-label">限位串口:</span>
                        <span class="status-value" id="limitSerialStatus">-</span>
                    </div>
                </div>
                
                <div class="reading-value" id="readingValue">
                    --
                </div>
                <p style="text-align: center; color: #666;">仪表读数</p>
                
                <div class="performance" id="performancePanel" style="display: none; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); padding: 15px; border-radius: 10px; margin-top: 15px; color: white;">
                    <h4 style="margin-bottom: 10px;">⚡ 性能统计</h4>
                    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
                        <div style="text-align: center; padding: 10px; background: rgba(255,255,255,0.2); border-radius: 8px;">
                            <div style="font-size: 1.8em; font-weight: bold;" id="perfFps">-</div>
                            <div style="font-size: 0.8em; opacity: 0.9;">实时 FPS</div>
                        </div>
                        <div style="text-align: center; padding: 10px; background: rgba(255,255,255,0.2); border-radius: 8px;">
                            <div style="font-size: 1.8em; font-weight: bold;" id="perfAvgFps">-</div>
                            <div style="font-size: 0.8em; opacity: 0.9;">平均 FPS</div>
                        </div>
                        <div style="text-align: center; padding: 10px; background: rgba(255,255,255,0.2); border-radius: 8px;">
                            <div style="font-size: 1.8em; font-weight: bold;" id="perfFrames">-</div>
                            <div style="font-size: 0.8em; opacity: 0.9;">总帧数</div>
                        </div>
                        <div style="text-align: center; padding: 10px; background: rgba(255,255,255,0.2); border-radius: 8px;">
                            <div style="font-size: 1.8em; font-weight: bold;" id="perfStatus">-</div>
                            <div style="font-size: 0.8em; opacity: 0.9;">性能状态</div>
                        </div>
                    </div>
                </div>
                
                <div class="keypoints" id="keypointsPanel" style="display: none;">
                    <h4>🎯 关键点坐标</h4>
                    <div class="keypoint-item">
                        <span>0 刻度线:</span>
                        <span id="kpZero">-</span>
                    </div>
                    <div class="keypoint-item">
                        <span>终止刻度:</span>
                        <span id="kpEnd">-</span>
                    </div>
                    <div class="keypoint-item">
                        <span>指针端点:</span>
                        <span id="kpPointer">-</span>
                    </div>
                    <div class="keypoint-item">
                        <span>圆心:</span>
                        <span id="kpCenter">-</span>
                    </div>
                </div>
                
                <div class="serial-panel" id="serialPanel" style="margin-top: 20px;">
                    <div style="background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%); padding: 15px; border-radius: 10px; color: white;">
                        <h4 style="margin-bottom: 10px;">🔌 串口通信</h4>
                        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 15px;">
                            <div style="text-align: center; padding: 10px; background: rgba(255,255,255,0.2); border-radius: 8px;">
                                <div style="font-size: 1.5em; font-weight: bold;" id="serialStatus">❌ 未连接</div>
                                <div style="font-size: 0.8em; opacity: 0.9;">连接状态</div>
                            </div>
                            <div style="text-align: center; padding: 10px; background: rgba(255,255,255,0.2); border-radius: 8px;">
                                <div style="font-size: 1.5em; font-weight: bold;" id="motorStatus">STOPPED</div>
                                <div style="font-size: 0.8em; opacity: 0.9;">电机状态</div>
                            </div>
                        </div>
                        <div class="controls" style="margin-top: 10px;">
                            <button class="btn btn-primary" id="connectBtn" onclick="serialConnect()">
                                🔌 连接串口
                            </button>
                            <button class="btn btn-danger" id="disconnectBtn" onclick="serialDisconnect()" disabled>
                                ⏹️ 断开串口
                            </button>
                            <button class="btn btn-primary" id="workflowStartBtn" onclick="startWorkflow()">
                                🚀 自动流程
                            </button>
                            <button class="btn btn-danger" id="workflowStopBtn" onclick="stopWorkflow()" disabled>
                                🛑 停止流程
                            </button>
                        </div>
                    </div>
                    
                    <!-- 电机控制面板 -->
                    <div class="log-panel" id="motorPanel" style="margin-top: 15px;">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 15px;">
                            <strong style="color: #00ff00; font-size: 1.1em;">⚙️ 电机控制</strong>
                            <div style="font-size: 0.8em; opacity: 0.8;">s=启动，a=停止，b=反转</div>
                        </div>
                    
                    <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 15px; margin-bottom: 15px;">
                        <button class="btn btn-success" onclick="motorStart()" id="motorStartBtn" disabled style="padding: 15px; font-size: 1em; font-weight: bold;">
                            ▶️ 启动电机
                        </button>
                        <button class="btn btn-danger" onclick="motorStop()" id="motorStopBtn" disabled style="padding: 15px; font-size: 1em; font-weight: bold;">
                            ⏹️ 停止电机
                        </button>
                        <button class="btn btn-warning" onclick="motorReverse()" id="motorReverseBtn" disabled style="padding: 15px; font-size: 1em; font-weight: bold;">
                            🔄 反转电机
                        </button>
                    </div>
                    
                    <div class="log-panel" id="motorLogPanel" style="max-height: 150px;">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;">
                            <strong style="color: #00ff00;">📋 电机日志</strong>
                            <button onclick="motorClearLog()" style="background: none; border: 1px solid #00ff00; color: #00ff00; padding: 5px 10px; border-radius: 5px; cursor: pointer; font-size: 0.8em;">
                                清空
                            </button>
                        </div>
                        <div id="motorLogContent">
                            <div class="log-entry">等待连接串口...</div>
                        </div>
                    </div>
                </div>
                
                <div class="log-panel" id="logPanel">
                    <div class="log-entry">系统就绪，点击"开始检测"启动</div>
                </div>
            </div>
        </div>
    </div>
    
    <script>
        let lastWorkflowEvent = null;
        let lastWorkflowSave = null;
        let lastWorkflowError = null;

        function addLog(message) {
            const logPanel = document.getElementById('logPanel');
            const time = new Date().toLocaleTimeString();
            const entry = document.createElement('div');
            entry.className = 'log-entry';
            entry.textContent = `[${time}] ${message}`;
            logPanel.appendChild(entry);
            logPanel.scrollTop = logPanel.scrollHeight;
        }
        
        function updateStatus(data) {
            document.getElementById('statusRunning').textContent = data.is_running ? '✅ 运行中' : '❌ 已停止';
            document.getElementById('statusCamera').textContent = data.camera_initialized ? '✅ 已连接' : '❌ 未连接';
            document.getElementById('statusFps').textContent = (data.detect_fps !== undefined ? data.detect_fps : data.fps || 0) + ' ⚡';
            document.getElementById('statusAvgFps').textContent = (data.avg_fps !== undefined ? data.avg_fps : 0);
            document.getElementById('statusObjects').textContent = data.detected_objects || 0;
            document.getElementById('statusTime').textContent = data.timestamp || '-';
            document.getElementById('statusFrames').textContent = data.frame_count || 0;
            document.getElementById('workflowState').textContent = data.workflow_state || 'IDLE';
            document.getElementById('limitSerialStatus').textContent = data.limit_serial && data.limit_serial.connected ? '✅ 已连接' : '❌ 未连接';
            document.getElementById('workflowStartBtn').disabled = !!data.workflow_active;
            document.getElementById('workflowStopBtn').disabled = !data.workflow_active;
            
            // 更新性能面板
            if (data.fps !== undefined) {
                document.getElementById('performancePanel').style.display = 'block';
                document.getElementById('perfFps').textContent = data.detect_fps !== undefined ? data.detect_fps : data.fps;
                document.getElementById('perfAvgFps').textContent = data.avg_fps;
                document.getElementById('perfFrames').textContent = data.frame_count;
                
                // 性能状态
                let perfStatus = '';
                let perfColor = '';
                if (data.fps >= 10) {
                    perfStatus = '🟢 流畅';
                    perfColor = '#00ff00';
                } else if (data.fps >= 5) {
                    perfStatus = '🟡 可接受';
                    perfColor = '#ffff00';
                } else {
                    perfStatus = '🔴 卡顿';
                    perfColor = '#ff4444';
                }
                document.getElementById('perfStatus').textContent = perfStatus;
                document.getElementById('perfStatus').style.color = perfColor;
            }
            
            if (data.reading !== null && data.reading !== undefined) {
                document.getElementById('readingValue').textContent = data.reading;
                addLog(`读数更新：${data.reading} | FPS: ${data.fps_display || data.fps}`);
            }

            if (data.workflow_last_event && data.workflow_last_event !== lastWorkflowEvent) {
                addMotorLog(`流程事件：${data.workflow_last_event}`, 'sys');
                lastWorkflowEvent = data.workflow_last_event;
            }
            if (data.workflow_saved_path && data.workflow_saved_path !== lastWorkflowSave) {
                addMotorLog(`结果已保存：${data.workflow_saved_path}`, 'rx');
                lastWorkflowSave = data.workflow_saved_path;
            }
            if (data.workflow_error && data.workflow_error !== lastWorkflowError) {
                addMotorLog(`流程错误：${data.workflow_error}`, 'error');
                lastWorkflowError = data.workflow_error;
            }
            
            if (data.keypoints) {
                document.getElementById('keypointsPanel').style.display = 'block';
                document.getElementById('kpZero').textContent = `(${data.keypoints.zero_mark[0].toFixed(1)}, ${data.keypoints.zero_mark[1].toFixed(1)})`;
                document.getElementById('kpEnd').textContent = `(${data.keypoints.end_mark[0].toFixed(1)}, ${data.keypoints.end_mark[1].toFixed(1)})`;
                document.getElementById('kpPointer').textContent = `(${data.keypoints.pointer[0].toFixed(1)}, ${data.keypoints.pointer[1].toFixed(1)})`;
                document.getElementById('kpCenter').textContent = `(${data.keypoints.center[0].toFixed(1)}, ${data.keypoints.center[1].toFixed(1)})`;
            }
        }
        
        async function refreshStatus() {
            try {
                const response = await fetch('/api/status');
                const data = await response.json();
                updateStatus(data);
            } catch (error) {
                addLog(`获取状态失败：${error.message}`);
            }
        }
        
        async function startDetection() {
            addLog('正在启动检测...');
            document.getElementById('startBtn').disabled = true;
            try {
                const response = await fetch('/api/start', { method: 'POST' });
                const data = await response.json();
                if (data.success) {
                    addLog('检测已启动');
                    document.getElementById('startBtn').disabled = true;
                    document.getElementById('stopBtn').disabled = false;
                } else {
                    addLog(`启动失败：${data.error}`);
                    document.getElementById('startBtn').disabled = false;
                }
            } catch (error) {
                addLog(`启动错误：${error.message}`);
                document.getElementById('startBtn').disabled = false;
            }
        }
        
        async function stopDetection() {
            addLog('正在停止检测...');
            try {
                const response = await fetch('/api/stop', { method: 'POST' });
                const data = await response.json();
                if (data.success) {
                    addLog('检测已停止');
                    document.getElementById('startBtn').disabled = false;
                    document.getElementById('stopBtn').disabled = true;
                } else {
                    addLog(`停止失败：${data.error}`);
                }
            } catch (error) {
                addLog(`停止错误：${error.message}`);
            }
        }
        
        async function captureFrame() {
            addLog('正在捕获帧...');
            try {
                const response = await fetch('/api/capture');
                const data = await response.json();
                if (data.success) {
                    addLog(`帧已捕获：${data.path}`);
                } else {
                    addLog(`捕获失败：${data.error}`);
                }
            } catch (error) {
                addLog(`捕获错误：${error.message}`);
            }
        }
        
        // ==================== 串口相关函数 ====================
        
        async function refreshSerialStatus() {
            try {
                const response = await fetch('/api/serial/status');
                const data = await response.json();
                const motor = data.motor || {};
                const limit = data.limit || {};
                
                // 更新连接状态显示
                document.getElementById('serialStatus').textContent = data.connected ? '✅ 已连接' : '❌ 未连接';
                document.getElementById('serialStatus').style.color = data.connected ? '#00ff00' : '#ff4444';
                
                // 更新电机状态
                document.getElementById('motorStatus').textContent = data.motor_status || 'STOPPED';
                if (data.motor_status === 'RUNNING') {
                    document.getElementById('motorStatus').style.color = '#00ff00';
                } else if (data.motor_status === 'REVERSE') {
                    document.getElementById('motorStatus').style.color = '#ffff00';
                } else {
                    document.getElementById('motorStatus').style.color = '#ff4444';
                }
                
                // 更新按钮状态
                document.getElementById('connectBtn').disabled = data.connected;
                document.getElementById('disconnectBtn').disabled = !data.connected;
                
                // 更新电机控制按钮状态
                updateMotorButtons(!!motor.connected);
                document.getElementById('limitSerialStatus').textContent = limit.connected ? '✅ 已连接' : '❌ 未连接';
                
            } catch (error) {
                console.error('获取串口状态失败:', error);
            }
        }
        
        async function serialConnect() {
            const connectBtn = document.getElementById('connectBtn');
            connectBtn.disabled = true;
            addMotorLog('正在连接 STM32 + 瑞萨串口...', 'sys');
            try {
                const response = await fetch('/api/serial/connect', { method: 'POST' });
                const data = await response.json();
                if (data.success) {
                    addMotorLog('✅ 双串口连接成功！', 'sys');
                    await refreshSerialStatus();
                    await refreshStatus();
                } else {
                    addMotorLog(`❌ 连接失败：${data.error}`, 'error');
                    connectBtn.disabled = false;
                }
            } catch (error) {
                addMotorLog(`❌ 连接错误：${error.message}`, 'error');
                connectBtn.disabled = false;
            }
        }
        
        async function serialDisconnect() {
            addMotorLog('正在断开串口...', 'sys');
            try {
                const response = await fetch('/api/serial/disconnect', { method: 'POST' });
                const data = await response.json();
                if (data.success) {
                    addMotorLog('⏹️ 串口已断开', 'sys');
                    refreshSerialStatus();
                    refreshStatus();
                }
            } catch (error) {
                addMotorLog(`❌ 断开错误：${error.message}`, 'error');
            }
        }
        
        // ==================== 电机控制函数 ====================
        
        function addMotorLog(message, type = 'info') {
            const logContent = document.getElementById('motorLogContent');
            const time = new Date().toLocaleTimeString();
            const entry = document.createElement('div');
            entry.className = `log-entry log-${type}`;
            entry.textContent = `[${time}] ${message}`;
            logContent.appendChild(entry);
            logContent.scrollTop = logContent.scrollHeight;
        }
        
        function motorClearLog() {
            document.getElementById('motorLogContent').innerHTML = '<div class="log-entry">日志已清空</div>';
        }
        
        function updateMotorButtons(enabled) {
            document.getElementById('motorStartBtn').disabled = !enabled;
            document.getElementById('motorStopBtn').disabled = !enabled;
            document.getElementById('motorReverseBtn').disabled = !enabled;
        }
        
        async function motorStart() {
            addMotorLog('发送启动指令...', 'tx');
            try {
                const response = await fetch('/api/motor/start', { method: 'POST' });
                const data = await response.json();
                if (data.success) {
                    addMotorLog('✅ 电机启动成功', 'rx');
                } else {
                    addMotorLog(`❌ 启动失败：${data.error}`, 'error');
                }
            } catch (error) {
                addMotorLog(`❌ 启动错误：${error.message}`, 'error');
            }
        }
        
        async function motorStop() {
            addMotorLog('发送停止指令...', 'tx');
            try {
                const response = await fetch('/api/motor/stop', { method: 'POST' });
                const data = await response.json();
                if (data.success) {
                    addMotorLog('✅ 电机停止成功', 'rx');
                } else {
                    addMotorLog(`❌ 停止失败：${data.error}`, 'error');
                }
            } catch (error) {
                addMotorLog(`❌ 停止错误：${error.message}`, 'error');
            }
        }
        
        async function motorReverse() {
            addMotorLog('发送反转指令...', 'tx');
            try {
                const response = await fetch('/api/motor/reverse', { method: 'POST' });
                const data = await response.json();
                if (data.success) {
                    addMotorLog('✅ 电机反转成功', 'rx');
                } else {
                    addMotorLog(`❌ 反转失败：${data.error}`, 'error');
                }
            } catch (error) {
                addMotorLog(`❌ 反转错误：${error.message}`, 'error');
            }
        }

        async function startWorkflow() {
            addMotorLog('正在启动自动流程...', 'sys');
            try {
                const response = await fetch('/api/workflow/start', { method: 'POST' });
                const data = await response.json();
                if (data.success) {
                    addMotorLog('✅ 自动流程已启动', 'sys');
                    refreshSerialStatus();
                    refreshStatus();
                } else {
                    addMotorLog(`❌ 自动流程启动失败：${data.error}`, 'error');
                }
            } catch (error) {
                addMotorLog(`❌ 自动流程错误：${error.message}`, 'error');
            }
        }

        async function stopWorkflow() {
            addMotorLog('正在停止自动流程...', 'sys');
            try {
                const response = await fetch('/api/workflow/stop', { method: 'POST' });
                const data = await response.json();
                if (data.success) {
                    addMotorLog('⏹️ 自动流程已停止', 'sys');
                    refreshSerialStatus();
                    refreshStatus();
                } else {
                    addMotorLog(`❌ 停止流程失败：${data.error}`, 'error');
                }
            } catch (error) {
                addMotorLog(`❌ 停止流程错误：${error.message}`, 'error');
            }
        }
        
        // 页面加载时获取初始状态
        window.onload = function() {
            addLog('页面已加载');
            refreshStatus();
            refreshSerialStatus();
            // 每 5 秒自动刷新状态
            setInterval(refreshStatus, 5000);
            setInterval(refreshSerialStatus, 3000);  // 每 3 秒刷新串口状态
        };
    </script>
</body>
</html>
'''

# ==================== 路由 ====================

@app.route('/')
def index():
    """主页"""
    return render_template_string(HTML_TEMPLATE)

@app.route('/video_feed')
def video_feed():
    """视频流"""
    def generate():
        while True:
            if detection_system.is_running:
                frame_bytes = detection_system.get_latest_frame_bytes()
                if frame_bytes is not None:
                    yield (b'--frame\r\n'
                           b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
                else:
                    time.sleep(0.03)
            else:
                # 显示待机画面
                blank = np.zeros((480, 640, 3), dtype=np.uint8)
                cv2.putText(blank, "Click 'Start Detection'", (150, 240),
                           cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
                _, buffer = cv2.imencode('.jpg', blank)
                frame_bytes = buffer.tobytes()
                
                yield (b'--frame\r\n'
                       b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
                time.sleep(0.5)
    
    return Response(generate(), mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/api/status')
def api_status():
    """获取系统状态"""
    return jsonify(detection_system.get_status())

@app.route('/api/start', methods=['POST'])
def api_start():
    """启动检测"""
    if detection_system.start():
        return jsonify({'success': True, 'message': 'Detection started'})
    else:
        return jsonify({'success': False, 'error': 'Failed to start detection'})

@app.route('/api/stop', methods=['POST'])
def api_stop():
    """停止检测"""
    detection_system.stop()
    return jsonify({'success': True, 'message': 'Detection stopped'})

@app.route('/api/capture')
def api_capture():
    """捕获单帧"""
    frame, result = detection_system.process_frame(force_detect=True)
    if frame is not None:
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.join(OUTPUT_DIR, f'capture_{timestamp}.png')
        cv2.imwrite(path, frame)
        return jsonify({
            'success': True,
            'path': path,
            'result': result
        })
    else:
        return jsonify({'success': False, 'error': 'Failed to capture frame'})

# ==================== 串口 API 路由 ====================

@app.route('/api/serial/status')
def api_serial_status():
    """获取串口状态"""
    return jsonify({
        'motor': detection_system.motor_controller.get_status(),
        'limit': detection_system.limit_controller.get_status(),
        'connected': detection_system.motor_controller.is_connected and detection_system.limit_controller.is_connected,
        'motor_status': detection_system.motor_controller.motor_status
    })

@app.route('/api/serial/connect', methods=['POST'])
def api_serial_connect():
    """连接串口"""
    ok, error = detection_system.connect_all_serial()
    if ok:
        return jsonify({'success': True, 'message': '串口连接成功'})
    else:
        return jsonify({
            'success': False,
            'error': error or '串口连接失败，请检查设备是否存在'
        })

@app.route('/api/serial/disconnect', methods=['POST'])
def api_serial_disconnect():
    """断开串口"""
    detection_system.disconnect_all_serial()
    return jsonify({'success': True, 'message': '串口已断开'})

# ==================== 电机控制 API ====================

@app.route('/api/motor/start', methods=['POST'])
def api_motor_start():
    """启动电机（正转）- 发送 's'"""
    result = detection_system.motor_controller.motor_start()
    return jsonify(result)

@app.route('/api/motor/stop', methods=['POST'])
def api_motor_stop():
    """停止电机 - 发送 'a'"""
    result = detection_system.motor_controller.motor_stop()
    return jsonify(result)

@app.route('/api/motor/reverse', methods=['POST'])
def api_motor_reverse():
    """反转电机 - 发送 'b'"""
    result = detection_system.motor_controller.motor_reverse()
    return jsonify(result)

@app.route('/api/workflow/start', methods=['POST'])
def api_workflow_start():
    """启动自动流程"""
    return jsonify(detection_system.start_workflow())

@app.route('/api/workflow/stop', methods=['POST'])
def api_workflow_stop():
    """停止自动流程"""
    return jsonify(detection_system.stop_workflow())

# ==================== 主程序 ====================

def main():
    print("=" * 60)
    print("指针式仪表读数识别系统 - Flask Web 版本")
    print("=" * 60)
    print("\n访问地址:")
    print("  本地：http://localhost:5000")
    print("  局域网：http://<树莓派 IP>:5000")
    print("  Tailscale: https://alanwilliam.tail5dd801.ts.net/")
    print("\n按 Ctrl+C 停止服务")
    print("=" * 60)
    print("\n📊 FPS 可视化已启用:")
    print("  - 视频左上角：实时 FPS 数值")
    print("  - 状态面板：FPS 统计信息")
    print("  - 性能面板：实时/平均 FPS + 状态")
    print("\nFPS 颜色说明:")
    print("  🟢 绿色：FPS >= 10 (流畅)")
    print("  🟡 黄色：FPS >= 5 (可接受)")
    print("  🔴 红色：FPS < 5 (卡顿)")
    print("=" * 60)
    
    # 启动 Flask 应用
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)

if __name__ == '__main__':
    main()
