# 单片机串口通信上位机使用说明

## 📋 功能概述

这个 Python 脚本是树莓派与 RA FSP 单片机之间的串口通信上位机，完全匹配你提供的单片机代码逻辑。

### 通信协议

| 单片机行为 | 上位机响应 |
|-----------|-----------|
| 上电发送 `"Ready\r\n"` | 显示"单片机已就绪" |
| 收到 `'a'` | 进入回显模式，GPIO 拉低，发送 `"Stop\r\n"` |
| 收到 `'b'` | 退出回显模式，GPIO 拉高，发送 `"Continue\r\n"` |
| 回显模式下收到字符串 | 原样回显字符串 |

## 🔌 硬件连接

### 树莓派 GPIO 引脚定义

```
树莓派 4B/5:
┌─────────────────────┐
│  树莓派    单片机   │
│  GPIO2 ───→ RX     │ (TXD - 发送)
│  GPIO3 ←─── TX     │ (RXD - 接收)
│  GND  ────→ GND    │ (共地)
└─────────────────────┘
```

**⚠️ 重要提示：**
- 树莓派 GPIO2 是 TXD（发送），连接到单片机的 RX
- 树莓派 GPIO3 是 RXD（接收），连接到单片机的 TX
- **必须共地**（GND 连接）
- 如果单片机电平不是 3.3V，需要使用电平转换器

## 🛠️ 安装与配置

### 1. 启用树莓派串口

```bash
# 启用串口（禁用蓝牙以使用 GPIO 串口）
sudo raspi-config
# 选择：Interface Options → Serial Port
# - 禁用登录 shell 通过串口？→ No
# - 启用串口硬件端口？→ Yes
```

或者编辑配置文件：

```bash
# 编辑 /boot/config.txt
sudo nano /boot/config.txt

# 添加或修改以下行：
enable_uart=1
dtoverlay=disable-bt

# 编辑 /boot/cmdline.txt
sudo nano /boot/cmdline.txt

# 删除所有包含 console=serial0 的内容
```

### 2. 安装 Python 串口库

```bash
pip3 install pyserial
```

### 3. 添加用户到 dialout 组（避免权限问题）

```bash
sudo usermod -a -G dialout $USER
# 需要重新登录或重启生效
```

### 4. 验证串口设备

```bash
# 查看串口设备
ls -l /dev/serial*
# 应该显示：/dev/serial0 → /dev/ttyAMA0

# 或者
ls -l /dev/ttyAMA0
```

## 🚀 使用方法

### 方式 1：交互式命令行（推荐）

```bash
cd /home/alanwilliam/.openclaw/workspace/ultralytics-optimized/ultralytics
python3 serial_comm.py
```

**控制台命令：**

| 命令 | 功能 |
|------|------|
| `a` | 进入回显模式（单片机 GPIO 拉低） |
| `b` | 退出回显模式（单片机 GPIO 拉高） |
| `s <文本>` | 发送字符串（仅在回显模式下有效） |
| `send <文本>` | 同上 |
| `status` | 显示连接状态 |
| `clear` | 清空接收缓冲区 |
| `test` | 执行自动测试序列 |
| `help` | 显示帮助信息 |
| `quit` / `exit` | 退出程序 |

**使用示例：**

```bash
[ECHO] > a
[INFO] 发送 'a' - 进入回显模式
[12:30:45] RX: Stop
[INFO] >>> 进入回显模式 <<<

[ECHO] > s Hello World
[INFO] 发送字符串：Hello World
[12:30:50] TX: Hello World

[ECHO] > b
[INFO] 发送 'b' - 退出回显模式
[12:31:00] RX: Continue
[INFO] >>> 退出回显模式 <<<
```

### 方式 2：自动测试模式

```bash
python3 serial_comm.py --test
```

这会自动执行以下序列：
1. 连接串口
2. 发送 'a' 进入回显模式
3. 发送测试字符串
4. 发送 'b' 退出回显模式

### 方式 3：自定义参数

```bash
# 指定串口端口
python3 serial_comm.py --port /dev/ttyUSB0

# 指定波特率
python3 serial_comm.py --baud 115200

# 组合使用
python3 serial_comm.py --port /dev/ttyUSB0 --baud 115200 --test
```

## 📊 代码集成示例

如果你想在其他 Python 脚本中使用这个串口通信功能：

```python
from serial_comm import SerialCommunicator
import time

# 创建通信对象
comm = SerialCommunicator()

# 连接串口
if comm.connect():
    # 等待单片机就绪
    time.sleep(2)
    
    # 进入回显模式
    comm.send_command('a')
    time.sleep(0.5)
    
    # 发送字符串
    comm.send_string("Hello from Python!")
    time.sleep(0.5)
    
    # 退出回显模式
    comm.send_command('b')
    
    # 断开连接
    comm.disconnect()
```

## 🔍 故障排查

### 问题 1：无法打开串口 `/dev/serial0`

**原因：** 串口未启用或权限不足

**解决方案：**
```bash
# 1. 检查串口是否启用
ls -l /dev/serial0

# 2. 添加用户到 dialout 组
sudo usermod -a -G dialout $USER
# 重新登录

# 3. 临时测试（不推荐长期使用）
sudo chmod 666 /dev/serial0
```

### 问题 2：接收乱码

**原因：** 波特率不匹配

**解决方案：**
- 检查单片机代码中的波特率配置
- 修改脚本中的 `BAUDRATE = 9600` 为相同值
- 常见波特率：9600, 19200, 38400, 115200

### 问题 3：收不到数据

**原因：** 接线错误或 TX/RX 接反

**解决方案：**
```bash
# 使用 minicom 测试
sudo apt install minicom
minicom -b 9600 -D /dev/serial0

# 或者使用 screen
screen /dev/serial0 9600
```

### 问题 4：串口被占用

**原因：** 其他程序正在使用串口

**解决方案：**
```bash
# 查看占用串口的进程
sudo lsof /dev/serial0

# 杀死占用进程
sudo kill -9 <PID>

# 禁用串口控制台
sudo systemctl disable serial-getty@serial0.service
```

## 📝 与你的项目集成

如果你想将这个串口功能集成到 `opencv_pointer_web.py` 中：

```python
# 在 opencv_pointer_web.py 中添加：
from serial_comm import SerialCommunicator

class DetectionSystem:
    def __init__(self):
        # ... 现有代码 ...
        self.serial_comm = SerialCommunicator()
        
    def init_serial(self):
        """初始化串口通信"""
        return self.serial_comm.connect()
    
    def send_to_mcu(self, command):
        """发送命令到单片机"""
        return self.serial_comm.send_command(command)
    
    def start_detection(self):
        """启动检测时同时启动串口"""
        self.init_serial()
        self.send_to_mcu('a')  # 进入回显模式
        # ... 现有代码 ...
    
    def stop_detection(self):
        """停止检测时关闭串口"""
        self.send_to_mcu('b')  # 退出回显模式
        self.serial_comm.disconnect()
        # ... 现有代码 ...
```

## 📋 检查清单

在运行脚本前，请确认：

- [ ] 已启用树莓派串口 (`raspi-config`)
- [ ] 已安装 pyserial (`pip3 install pyserial`)
- [ ] 已添加用户到 dialout 组
- [ ] 硬件连接正确（TX→RX, RX→TX, GND→GND）
- [ ] 波特率与单片机配置一致
- [ ] 没有其他程序占用串口

## 🎯 快速测试流程

```bash
# 1. 运行脚本
python3 serial_comm.py

# 2. 查看状态
status

# 3. 进入回显模式
a
# 应该看到 RX: Stop

# 4. 发送测试字符串
s Hello MCU

# 5. 退出回显模式
b
# 应该看到 RX: Continue

# 6. 退出
quit
```

---

**最后更新**: 2026-03-20  
**作者**: Lin (基于用户的单片机代码)
