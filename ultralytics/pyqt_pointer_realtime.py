import sys
from PyQt5.QtWidgets import QApplication, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, \
    QFileDialog, QTextEdit, QInputDialog, QComboBox
from PyQt5.QtGui import QPixmap, QFont, QImage
from PyQt5.QtCore import Qt, QTimer
from ultralytics import YOLO
import numpy as np
import datetime
from math import sqrt
import cv2
import random
import os
from picamera2 import Picamera2


class ImageDetection(QWidget):
    def __init__(self):
        super().__init__()
        self.initUI()
        self.before_imagepath = None
        self.later_imagepath = None
        self.result_string = None
        # 使用相对路径
        self.flie_path = os.path.dirname(os.path.abspath(__file__)) + '/'  # 当前脚本所在目录
        self.model_path = 'runs/sets/3pointer_newmethod2/weights/best.onnx'    # 权重文件路径
        self.txt_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'Result_pointer_newmethod2.txt')  # 读数保存路径
        self.imagepath = self.before_imagepath
        self.image = None
        self.outputPath = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'outputs2/')
        self.imageName = None
        self.circleimg = None
        self.panMask = None  # 霍夫圆检测切割的表盘图片
        self.poniterMask = None  # 指针图片
        self.numLineMask = None  # 刻度线图片
        self.centerPoint = None  # 中心点[x,y]
        self.farPoint = None  # 指针端点[x,y]
        self.zeroPoint = None  # 起始点[x,y]
        self.r = None  # 半径
        self.divisionValue = None  # 分度值
        self.lineSet = None
        self.makeFiledir()

        # 实时视频相关
        self.cap = None
        self.timer_video = None
        self.is_realtime = False
        self.current_frame = None

    def initUI(self):
        # 设置窗口的标题和大小
        self.setWindowTitle('Pointer Detection - Real-time')
        self.setGeometry(0, 0, 1900, 1050)
        # 获取屏幕的尺寸
        screen = app.primaryScreen()
        screen_rect = screen.availableGeometry()
        # 计算窗口在屏幕中央的位置
        x = (screen_rect.width() - self.width()) // 2
        y = (screen_rect.height() - self.height()) // 2
        self.move(x, y)  # 设置窗口的位置为屏幕中央

        # 创建水平布局和垂直布局
        mainLayout = QVBoxLayout()
        topLayout = QHBoxLayout()


        # 在最上方添加一行文字
        topLayout.addStretch(1)  # 在标签前添加弹性空间
        self.topLabel = QLabel('指针式仪表读数识别检测系统')
        font4 = QFont('times', 26)
        self.topLabel.setFont(font4)
        topLayout.addWidget(self.topLabel)  # 将标签添加到布局中
        # topLayout.addStretch(1)  # 在标签前添加弹性空间
        mainLayout.addLayout(topLayout)
        mainLayout.setAlignment(topLayout, Qt.AlignCenter)

        leftLayout = QVBoxLayout()
        middleLayout = QVBoxLayout()
        rightLayout = QVBoxLayout()
        contentLayout = QHBoxLayout()

        contentLayout.addLayout(leftLayout, 1)
        contentLayout.addLayout(middleLayout, 2)
        contentLayout.addLayout(rightLayout, 3)

        # 创建并设置标签来显示图片
        self.imageLabel1 = QLabel('未检测图片')
        self.imageLabel1.setAlignment(Qt.AlignCenter)
        self.imageLabel2 = QLabel('检测后图片')
        self.imageLabel2.setAlignment(Qt.AlignCenter)

        # 按钮导入图片
        self.loadImageButton = QPushButton('导入图片')
        self.loadImageButton.clicked.connect(self.loadImage)

        # 实时检测相关按钮
        self.startRealtimeButton = QPushButton('开始实时检测')
        self.startRealtimeButton.clicked.connect(self.startRealtime)

        self.stopRealtimeButton = QPushButton('停止实时检测')
        self.stopRealtimeButton.clicked.connect(self.stopRealtime)
        self.stopRealtimeButton.setEnabled(False)

        # 摄像头选择
        self.cameraComboBox = QComboBox()
        self.cameraComboBox.addItem('摄像头 0', 0)
        self.cameraComboBox.addItem('摄像头 1', 1)
        self.cameraComboBox.addItem('摄像头 2', 2)

        # 按钮开始检测
        self.detectButton = QPushButton('开始检测')
        self.detectButton.clicked.connect(self.Readvalue)
        # 按钮提交取消
        self.defineButton = QPushButton('确认')
        self.defineButton.clicked.connect(self.define)
        self.modifyButton = QPushButton('修改')
        self.modifyButton.clicked.connect(self.modify)
        # 按钮清除txt内容
        self.clearButton = QPushButton('清除')
        self.clearButton.clicked.connect(self.clear)
        # 创建文本编辑器来显示文本文件内容
        self.textEdit = QTextEdit()
        # 设置定时器，定期读取文件内容
        self.timer = QTimer(self)
        self.timer.setInterval(1000)  # 设置时间间隔为1000毫秒
        self.timer.timeout.connect(self.readFile)
        self.timer.start()

        # 创建一个QLabel来显示计算后的字符串
        self.txt_label1 = QLabel(f'', self)
        self.txt_label2 = QLabel(f'', self)
        self.txt_label3 = QLabel(f'检测结果', self)
        self.txt_label4 = QLabel(f'', self)
        self.txt_label5 = QLabel(f'', self)
        self.txt_label6 = QLabel(f'状态: 待机', self)
        # 设置QLabel的字体和大小
        font = QFont('times', 16)
        font2 = QFont('times', 18)
        font3 = QFont('times', 12)
        self.txt_label1.setFont(font)  # 时间
        self.txt_label2.setFont(font)  # 结果1
        self.txt_label4.setFont(font)  # 结果2
        self.txt_label5.setFont(font)  # 结果3
        self.txt_label6.setFont(font)  # 状态
        self.imageLabel1.setFont(font)
        self.imageLabel2.setFont(font)
        self.txt_label3.setFont(font2)  # 检测结果
        self.textEdit.setFont(font3)
        self.textEdit.setStyleSheet("background-color: white; color: black;")

        self.imageLabel1.setMinimumWidth(600)
        self.imageLabel1.setMaximumWidth(600)
        self.imageLabel2.setMinimumWidth(600)
        self.imageLabel2.setMaximumWidth(600)
        self.loadImageButton.setMinimumWidth(600)
        self.loadImageButton.setMaximumWidth(600)
        self.startRealtimeButton.setMinimumWidth(600)
        self.startRealtimeButton.setMaximumWidth(600)
        self.stopRealtimeButton.setMinimumWidth(600)
        self.stopRealtimeButton.setMaximumWidth(600)
        self.detectButton.setMinimumWidth(600)
        self.detectButton.setMaximumWidth(600)
        self.defineButton.setMinimumWidth(600)
        self.defineButton.setMaximumWidth(600)
        self.modifyButton.setMinimumWidth(600)
        self.modifyButton.setMaximumWidth(600)
        self.textEdit.setMinimumWidth(700)
        self.textEdit.setMaximumWidth(700)
        self.cameraComboBox.setMinimumWidth(600)
        self.cameraComboBox.setMaximumWidth(600)

        # 将组件添加到布局中
        topLayout.addWidget(self.topLabel)

        leftLayout.addWidget(self.imageLabel1)
        leftLayout.addWidget(self.loadImageButton)
        leftLayout.addWidget(self.cameraComboBox)
        leftLayout.addWidget(self.startRealtimeButton)
        leftLayout.addWidget(self.stopRealtimeButton)
        leftLayout.addWidget(self.detectButton)

        middleLayout.addWidget(self.imageLabel2)
        middleLayout.addWidget(self.defineButton)
        middleLayout.addWidget(self.modifyButton)

        rightLayout.addWidget(self.txt_label3)
        rightLayout.addWidget(self.txt_label6)
        rightLayout.addWidget(self.txt_label1)
        rightLayout.addWidget(self.txt_label4)
        rightLayout.addWidget(self.txt_label5)
        rightLayout.addWidget(self.txt_label2)
        rightLayout.addWidget(self.textEdit)
        rightLayout.addWidget(self.clearButton)

        # 将水平布局添加到主布局中
        mainLayout.addLayout(contentLayout)
        # 设置主布局
        self.setLayout(mainLayout)

    def startRealtime(self):
        """开始实时视频检测（树莓派摄像头）"""
        self.is_realtime = True
        self.startRealtimeButton.setEnabled(False)
        self.stopRealtimeButton.setEnabled(True)
        self.loadImageButton.setEnabled(False)
        self.detectButton.setEnabled(False)
        self.txt_label6.setText('状态：正在初始化摄像头...')
        QApplication.processEvents()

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
            import time
            time.sleep(2)
            
            self.txt_label6.setText('状态：实时检测中...')
            
        except Exception as e:
            self.txt_label6.setText(f'状态：摄像头错误 - {str(e)}')
            self.is_realtime = False
            self.startRealtimeButton.setEnabled(True)
            self.stopRealtimeButton.setEnabled(False)
            return

        # 加载 YOLO 模型
        self.yolo = YOLO(model=self.model_path, task='detect')

        # 创建定时器，每 50ms 更新一次（约 20FPS，树莓派性能考虑）
        self.timer_video = QTimer(self)
        self.timer_video.setInterval(50)
        self.timer_video.timeout.connect(self.updateFrame)
        self.timer_video.start()

    def stopRealtime(self):
        """停止实时视频检测"""
        self.is_realtime = False

        if self.timer_video:
            self.timer_video.stop()
            self.timer_video = None

        # 停止树莓派摄像头
        if hasattr(self, 'picam2') and self.picam2:
            self.picam2.stop()
            self.picam2 = None

        self.startRealtimeButton.setEnabled(True)
        self.stopRealtimeButton.setEnabled(False)
        self.loadImageButton.setEnabled(True)
        self.detectButton.setEnabled(True)
        self.txt_label6.setText('状态：已停止')

    def updateFrame(self):
        """定时更新视频帧并进行检测（树莓派摄像头）"""
        if not hasattr(self, 'picam2') or not self.picam2 or not self.is_realtime:
            return

        try:
            # 从树莓派摄像头捕获帧
            frame = self.picam2.capture_array()
            
            # BGR 转 RGB（如果需要）
            if len(frame.shape) == 3:
                frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            
            self.current_frame = frame

            # 进行 YOLO 检测
            results = self.yolo(source=frame, conf=0.7, verbose=False)

            # 获取检测后的图像
            annotated_frame = results[0].plot()

            # 显示原始帧（带检测框的图像）
            self.displayImage(annotated_frame, self.imageLabel1)

            # 处理检测结果
            try:
                data = results[0].boxes.data.cpu().numpy()
                if len(data) >= 4:
                    # 使用 argsort() 方法对第一列进行排序，并获取排序后的索引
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

                    # 由于表盘 0 刻度少一格做补偿
                    division = 25 / theta2
                    readValue = division * theta + 0.3
                    r1 = round(readValue, 2)

                    self.result_string = str(r1)
                    current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                    # 更新 UI 显示
                    self.txt_label1.setText(current_time)
                    self.txt_label2.setText('The reading of the instrument is: ' + self.result_string)
                    self.txt_label4.setText('0 刻度和检测指针所成角度为：' + str(round(theta, 2)))
                    self.txt_label5.setText('0 刻度和结束刻度所成角度为：' + str(round(theta2, 2)))
            except Exception as e:
                # 检测失败时显示提示
                self.txt_label2.setText('检测中...')
                self.txt_label4.setText('')
                self.txt_label5.setText('')
        except Exception as e:
            self.txt_label6.setText(f'状态：帧捕获错误 - {str(e)}')

    def closeEvent(self, event):
        """关闭窗口时释放资源"""
        self.stopRealtime()
        event.accept()

