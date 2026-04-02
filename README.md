# Ultralytics Pointer Detection - Raspberry Pi Optimized Version

This is an optimized version of the ultralytics pointer detection system, specifically designed for Raspberry Pi deployment.

---

## 📦 Package Contents

### Core Files
- **opencv_pointer_realtime.py** (16.7KB) - OpenCV real-time detection main program
- **pyqt_pointer_newmethod2.py** (13.1KB) - PyQt GUI version (new method 2)
- **pyqt_pointer_realtime.py** (19.6KB) - PyQt real-time detection version
- **yolov8n.onnx** (12.8MB) - ONNX format model (optimized for Raspberry Pi)
- **yolov8n.pt** (6.5MB) - PyTorch original model
- **train.py** - Training script
- **convert_to_onnx.py** - ONNX conversion script
- **README_RASPBERRY.md** - Raspberry Pi deployment guide

### Directories
- **ultralytics/** - YOLO core library
- **runs/** - Training output results
- **tools/** - Utility scripts
- **tools_result/** - Test results
- **tools_testpic/** - Test images
- **docs/** - Documentation

---

## 🚀 Quick Start

### 1. Install Dependencies

```bash
# Activate conda environment (if configured)
conda activate pointer_detection

# Install Python dependencies
pip install ultralytics onnxruntime numpy opencv-python
```

### 2. Run Detection

```bash
# OpenCV version (recommended for Raspberry Pi)
python opencv_pointer_realtime.py

# PyQt version (with GUI)
python pyqt_pointer_realtime.py
```

### 3. Operations

| Step | Action | Shortcut |
|------|--------|----------|
| 1 | Load Image | Click "Load Image" or press `L` |
| 2 | Start Detection | Click "Detect" or press `D` |
| 3 | Real-time Video | Select camera, click "Start Video" or press `S` |
| 4 | Stop Video | Click "Stop Video" or press `X` |
| 5 | Exit | Press `Q` |

---

## ⚡ Raspberry Pi Optimizations

### 1. Use ONNX Model ✅
- ONNX inference is **3-5x faster** than PyTorch
- Use `yolov8n.onnx` (already provided)
- Do NOT use `.pt` format on Raspberry Pi

### 2. Reduce Input Size

Edit `opencv_pointer_realtime.py` (around line 244 & 356):

```python
# Original (may be slow on Raspberry Pi)
results = self.yolo(source=frame, conf=0.7, verbose=False)

# Raspberry Pi 3B+ (Recommended)
results = self.yolo(source=frame, conf=0.3, imgsz=320, verbose=False)

# Raspberry Pi 4B (Better performance)
results = self.yolo(source=frame, conf=0.3, imgsz=416, verbose=False)
```

### 3. Lower Confidence Threshold

```python
# Increase detection success rate
results = self.yolo(source=frame, conf=0.2, imgsz=320, verbose=False)
```

### 4. Frame Skipping (Optional)

If still too slow, detect every 2-3 frames:

```python
frame_count = 0

def processFrame(self, frame):
    global frame_count
    frame_count += 1
    
    # Detect every 3 frames
    if frame_count % 3 == 0:
        results = self.yolo(source=frame, conf=0.2, imgsz=320, verbose=False)
        # Process results...
    else:
        # Reuse last frame result
        return self.last_annotated_frame
```

---

## 📊 Performance Benchmarks

| Device | Input Size | FPS | Notes |
|--------|------------|-----|-------|
| Raspberry Pi 3B+ | 320 | 1-2 | Slow but usable |
| Raspberry Pi 4B | 416 | 3-5 | ✅ Smooth |
| Raspberry Pi 4B | 640 | 1-2 | High quality but laggy |
| Desktop (GTX 1060) | 640 | 30+ | Full speed |

---

## ⚠️ Important Notes

### 1. Memory Management
- Raspberry Pi 3 has limited RAM (1GB)
- Close other programs before running
- Add swap space if needed:

```bash
sudo fallocate -l 1G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
```

### 2. Power Supply
- Use **5V/3A** power adapter
- Insufficient power causes restarts

### 3. Camera Setup
- Recommended: USB camera
- Check device: `ls -la /dev/video*`
- For CSI camera: Enable camera in `raspi-config`

### 4. Model Format
- **MUST use ONNX model** for Raspberry Pi
- PyTorch (.pt) is too slow for real-time inference

---

## 📤 Deploy to Raspberry Pi

### Method 1: SCP (Recommended)

```bash
# From your computer to Raspberry Pi
scp -r ultralytics-optimized pi@192.168.1.100:~/

# SSH to Raspberry Pi
ssh pi@192.168.1.100

# Run detection
cd ~/ultralytics-optimized
python opencv_pointer_realtime.py
```

### Method 2: Git Clone

```bash
# On Raspberry Pi
git clone <your-repo-url>
cd ultralytics-optimized
pip install -r requirements.txt
python opencv_pointer_realtime.py
```

---

## 🔧 Troubleshooting

| Problem | Solution |
|---------|----------|
| `ImportError: No module named 'cv2'` | `pip install opencv-python` |
| Out of memory | Reduce `imgsz`, close other programs, add swap |
| Camera not found | Check `/dev/video*` devices, enable camera in raspi-config |
| Program too slow | Reduce `imgsz` to 320, enable frame skipping |
| Model not loading | Ensure using `.onnx` format, not `.pt` |

---

## 📝 Version Info

- **Base Version**: Ultralytics YOLOv8
- **Optimization**: Raspberry Pi deployment
- **Model**: YOLOv8n (Nano, smallest and fastest)
- **Format**: ONNX (optimized for edge devices)
- **Last Updated**: 2026-03-18

---

## 📄 License

This project is based on Ultralytics YOLOv8. Please refer to the original license for usage terms.

---

**Author**: Optimized version for Raspberry Pi deployment  
**Date**: March 2026  
**Contact**: For questions and support
