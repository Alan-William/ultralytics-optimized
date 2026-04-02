# Raspberry Pi Pointer Detection System

This document explains how to run the OpenCV pointer detection system on Raspberry Pi.

---

## 一、环境配置

### 1.1 系统要求

| 项目 | 最低配置 | 推荐配置 |
|------|----------|----------|
| 树莓派型号 | Raspberry Pi 3B+ | Raspberry Pi 4B |
| 系统位数 | 32-bit | 64-bit |
| 内存 | 1GB | 4GB+ |
| 存储空间 | 8GB | 32GB+ |

推荐使用 **Raspberry Pi OS (64-bit)** 系统。

### 1.2 安装依赖

```bash
# 激活conda环境（如已配置）
conda activate pointer_detection

# 安装Python依赖
pip install ultralytics onnxruntime numpy opencv-python
```

---

## 二、使用方法

### 2.1 运行程序

```bash
python opencv_pointer_realtime.py
```

### 2.2 操作流程

| 步骤 | 操作 | 说明 |
|------|------|------|
| 1 | 点击 Load Image 或按 L | 选择要检测的图片 |
| 2 | 点击 Detect 或按 D | 开始检测 |
| 3 | 查看右侧结果 | 显示读数、角度等信息 |

### 2.3 实时检测

```bash
# 选择摄像头（Camera 0/1/2）
# 点击 Start Video 或按 S 开始实时检测
# 点击 Stop Video 或按 X 停止检测
# 按 Q 退出程序
```

---

## 三、模型优化（重要）

由于树莓派性能有限，**可以**进行以下优化：

### 3.1 降低输入尺寸（如果不卡不需要）

打开 `opencv_pointer_realtime.py`，找到：

```python
# 原始代码（约第244行和356行）
results = self.yolo(source=frame, conf=0.7, verbose=False)
```

改为：

```python
# 树莓派3推荐
results = self.yolo(source=frame, conf=0.3, imgsz=320, verbose=False)

# 树莓派4推荐
results = self.yolo(source=frame, conf=0.3, imgsz=416, verbose=False)
```

### 3.2 降低置信度（不一定要改）

```python
# 降低置信度阈值，提高检测成功率
results = self.yolo(source=frame, conf=0.2, imgsz=320, verbose=False)
```

### 3.3 跳帧检测（可选）

如果还是太卡，可以修改为每2-3帧检测一次：

```python
# 在processFrame或updateFrame方法中添加
frame_count = 0

def processFrame(self, frame):
    global frame_count
    frame_count += 1

    # 每3帧检测一次
    if frame_count % 3 == 0:
        results = self.yolo(source=frame, conf=0.2, imgsz=320, verbose=False)
        # 处理结果...
    else:
        # 只显示上一帧结果，不进行检测
        return self.last_annotated_frame
```

---

## 四、性能数据参考

| 设备 | 输入尺寸 | 帧率 FPS | 备注 |
|------|----------|----------|------|
| Raspberry Pi 3B+ | 320 | 1-2 | 较慢 |
| Raspberry Pi 4B | 416 | 3-5 | 流畅 |
| Raspberry Pi 4B | 640 | 1-2 | 较快但卡顿 |

---

## 五、注意事项

⚠️ **重要提醒：**

1. **必须使用ONNX模型**
   - 确保使用 `.onnx` 格式模型（已提供）
   - 不要用 `.pt` 格式，ONNX推理更快

2. **内存问题**
   - 树莓派3内存较小，关闭其他程序
   - 可以添加swap：
   ```bash
   sudo fallocate -l 1G /swapfile
   sudo chmod 600 /swapfile
   sudo mkswap /swapfile
   sudo swapon /swapfile
   ```

3. **电源要求**
   - 使用 5V/3A 电源
   - 供电不足会导致重启

4. **摄像头**
   - 推荐使用USB摄像头
   - 检查设备：`ls -la /dev/video*`

---

## 六、传输文件到树莓派

```bash
# 从电脑传输（需要知道树莓派IP）
scp opencv_pointer_realtime.py pi@192.168.1.100:~/
scp -r runs/ pi@192.168.1.100:~/
```

---

## 七、常见问题

| 问题 | 解决方法 |
|------|----------|
| ImportError: No module named 'cv2' | `pip install opencv-python` |
| 内存不足 | 降低imgsz，关闭其他程序 |
| 摄像头无法打开 | 检查 /dev/video* 设备 |
| 程序太卡 | 降低imgsz或跳帧检测 |
