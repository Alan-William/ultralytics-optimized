#!/usr/bin/env python3
"""
单片机串口通信上位机 - 树莓派版本
匹配 RA FSP 单片机的 UART2 串口逻辑

硬件连接：
- 树莓派 GPIO14/TXD (Pin 8) → 单片机 RX (UART2_TX)
- 树莓派 GPIO15/RXD (Pin 10) → 单片机 TX (UART2_RX)
- 树莓派 GND (Pin 6/9/14/20/25/30/34/39) → 单片机 GND

功能：
1. 接收单片机发送的 "Ready" 消息
2. 发送 'a' 进入回显模式（单片机 GPIO P400 拉低）
3. 发送 'b' 退出回显模式（单片机 GPIO P400 拉高）
4. 在回显模式下，发送的字符串会被单片机回显
5. 自动检测模式状态，智能提示
"""

import serial
import time
import threading
import sys
import os
from datetime import datetime

# ==================== 配置 ====================

# 树莓派串口配置
SERIAL_PORT = '/dev/serial0'  # GPIO14(TXD)/GPIO15(RXD)
BAUDRATE = 115200  # 波特率，需与单片机配置一致
TIMEOUT = 1  # 读取超时时间（秒）

# ==================== 全局变量 ====================

class SerialCommunicator:
    """
    RA FSP 单片机串口通信类
    
    协议说明：
    - 初始状态：指令模式，单片机发送 "Ready"
    - 发送 'a'：进入回显模式，单片机回复 "Stop"，GPIO P400 拉低
    - 发送字符串：单片机原样回显（回显模式下）
    - 发送 'b'：退出回显模式，单片机回复 "Continue"，GPIO P400 拉高
    """
    def __init__(self):
        self.serial_port = None
        self.is_connected = False
        self.echo_mode = False  # 回显模式状态（单片机 side）
        self.received_data = []  # 接收到的数据
        self.lock = threading.Lock()
        self.read_thread = None
        self.running = False
        self.waiting_for_ready = False  # 等待 Ready 标志
        self.ready_received = False  # Ready 已接收
        
    def connect(self, wait_for_ready=True):
        """
        连接串口
        
        Args:
            wait_for_ready: 是否等待单片机发送 "Ready" 消息（默认 True）
        """
        try:
            print(f"[INFO] 正在连接串口：{SERIAL_PORT} @ {BAUDRATE}")
            self.serial_port = serial.Serial(
                port=SERIAL_PORT,
                baudrate=BAUDRATE,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                bytesize=serial.EIGHTBITS,
                timeout=TIMEOUT
            )
            time.sleep(2)  # 等待串口稳定
            self.is_connected = True
            self.running = True
            print(f"[INFO] 串口连接成功！")
            
            # 清空缓冲区，避免收到旧数据
            self.serial_port.reset_input_buffer()
            self.serial_port.reset_output_buffer()
            
            # 启动读取线程
            self.read_thread = threading.Thread(target=self._read_loop, daemon=True)
            self.read_thread.start()
            
            # 等待单片机发送 "Ready"
            if wait_for_ready:
                print("[INFO] 等待单片机就绪 (Ready)...")
                self.waiting_for_ready = True
                for i in range(50):  # 最多等待 5 秒
                    if self.ready_received:
                        print("[INFO] ✅ 单片机已就绪！")
                        break
                    time.sleep(0.1)
                else:
                    print("[WARNING] ⚠️ 未收到 Ready 消息，但继续连接")
                self.waiting_for_ready = False
            else:
                # 不等待 Ready，给单片机时间初始化
                time.sleep(1)
            
            # 同步状态：发送测试字符，确认单片机响应
            print("[INFO] 同步单片机状态...")
            self.serial_port.reset_input_buffer()  # 再次清空
            time.sleep(0.5)
            
            return True
        except serial.SerialException as e:
            print(f"[ERROR] 串口连接失败：{e}")
            print("[TIP] 请检查:")
            print("  1. 串口设备是否存在 (ls -l /dev/serial*)")
            print("  2. 是否有权限访问串口 (sudo usermod -a -G dialout $USER)")
            print("  3. 串口是否被其他程序占用")
            print("  4. 单片机是否已上电并运行")
            return False
    
    def disconnect(self):
        """断开串口连接"""
        self.running = False
        if self.read_thread:
            self.read_thread.join(timeout=2)
        if self.serial_port and self.serial_port.is_open:
            self.serial_port.close()
        self.is_connected = False
        print("[INFO] 串口已断开")
    
    def _read_loop(self):
        """串口读取线程 - 适配 RA FSP 协议"""
        print("[INFO] 读取线程已启动")
        while self.running and self.is_connected:
            try:
                if self.serial_port.in_waiting > 0:
                    # 读取一行数据（以\n 或\r 结尾）
                    line = self.serial_port.readline()
                    if line:
                        try:
                            # 尝试解码为字符串
                            decoded = line.decode('utf-8').strip()
                            timestamp = datetime.now().strftime("%H:%M:%S")
                            
                            with self.lock:
                                self.received_data.append({
                                    'timestamp': timestamp,
                                    'data': decoded,
                                    'raw': line,
                                    'direction': 'RX'
                                })
                                # 限制缓冲区大小
                                if len(self.received_data) > 100:
                                    self.received_data.pop(0)
                            
                            # 打印接收到的数据
                            print(f"[{timestamp}] RX: {decoded}")
                            
                            # 检测协议消息
                            if decoded == "Stop":
                                self.echo_mode = True
                                print("[INFO] 🟢 进入回显模式 (单片机 GPIO P400 = LOW)")
                            elif decoded == "Continue":
                                self.echo_mode = False
                                print("[INFO] 🔵 退出回显模式 (单片机 GPIO P400 = HIGH)")
                            elif decoded == "Ready":
                                print("[INFO] ✅ 单片机已就绪")
                                self.ready_received = True
                                if self.waiting_for_ready:
                                    self.waiting_for_ready = False
                            elif self.waiting_for_ready:
                                # 等待 Ready 期间收到其他数据，忽略
                                pass
                            else:
                                # 回显的数据
                                print(f"[ECHO] 收到回显：{decoded}")
                                
                        except UnicodeDecodeError:
                            # 非 UTF-8 数据，显示十六进制
                            timestamp = datetime.now().strftime("%H:%M:%S")
                            hex_data = ' '.join(f'{b:02x}' for b in line)
                            print(f"[{timestamp}] RX (HEX): {hex_data}")
                            with self.lock:
                                self.received_data.append({
                                    'timestamp': timestamp,
                                    'data': hex_data,
                                    'direction': 'RX(HEX)'
                                })
                            
            except serial.SerialException as e:
                print(f"[ERROR] 读取错误：{e}")
                time.sleep(1)
            except Exception as e:
                print(f"[ERROR] 未知错误：{e}")
                time.sleep(1)
        
        print("[INFO] 读取线程已停止")
    
    def send(self, data):
        """发送数据"""
        if not self.is_connected or not self.serial_port.is_open:
            print("[ERROR] 串口未连接")
            return False
        
        try:
            if isinstance(data, str):
                data = data.encode('utf-8')
            
            self.serial_port.write(data)
            self.serial_port.flush()
            
            timestamp = datetime.now().strftime("%H:%M:%S")
            print(f"[{timestamp}] TX: {data.decode('utf-8', errors='ignore')}")
            return True
        except Exception as e:
            print(f"[ERROR] 发送失败：{e}")
            return False
    
    def send_command(self, cmd):
        """
        发送命令（单个字符）
        
        Args:
            cmd: 'a' 进入回显模式，'b' 退出回显模式
        """
        return self.send(cmd)
    
    def send_string(self, s):
        """
        发送字符串（自动添加换行符）
        
        Args:
            s: 要发送的字符串
        """
        if not self.echo_mode:
            print("[WARNING] ⚠️ 当前不在回显模式，发送的字符串可能不会被回显")
            print("[TIP] 先发送 'a' 进入回显模式")
        return self.send(s + '\n')
    
    def enter_echo_mode(self):
        """
        进入回显模式（发送 'b'）
        注意：根据实际测试，单片机逻辑是：
        - 'a' = 退出回显模式 (回复 Continue)
        - 'b' = 进入回显模式 (回复 Stop)
        """
        print("[INFO] 发送 'b' - 进入回显模式")
        result = self.send_command('b')
        time.sleep(0.2)  # 等待单片机响应
        return result
    
    def exit_echo_mode(self):
        """
        退出回显模式（发送 'a'）
        注意：根据实际测试，单片机逻辑是：
        - 'a' = 退出回显模式 (回复 Continue)
        - 'b' = 进入回显模式 (回复 Stop)
        """
        print("[INFO] 发送 'a' - 退出回显模式")
        result = self.send_command('a')
        time.sleep(0.2)
        return result
    
    def get_status(self):
        """获取连接状态"""
        with self.lock:
            recent_data = list(self.received_data[-20:])  # 返回最近 20 条
        return {
            'connected': self.is_connected,
            'echo_mode': self.echo_mode,
            'port': SERIAL_PORT,
            'baudrate': BAUDRATE,
            'received_count': len(self.received_data),
            'recent_data': recent_data
        }
    
    def clear_buffer(self):
        """清空接收缓冲区"""
        with self.lock:
            self.received_data.clear()
        print("[INFO] 接收缓冲区已清空")


# ==================== 交互式命令行 ====================

def print_help():
    """打印帮助信息"""
    print("\n" + "=" * 60)
    print("RA FSP 单片机串口通信控制台")
    print("=" * 60)
    print("命令:")
    print("  a          - 进入回显模式（单片机 GPIO P400 拉低，回复 Stop）")
    print("  b          - 退出回显模式（单片机 GPIO P400 拉高，回复 Continue）")
    print("  s <文本>    - 发送字符串（回显模式下有效）")
    print("  send <文本> - 发送字符串（同上）")
    print("  test       - 自动测试：进入回显→发送测试字符串→退出")
    print("  status     - 显示连接状态")
    print("  clear      - 清空接收缓冲区")
    print("  help       - 显示帮助信息")
    print("  quit/exit  - 退出程序")
    print("=" * 60)
    print("示例:")
    print("  > a           # 进入回显模式")
    print("  > s Hello     # 发送 'Hello' 字符串")
    print("  > b           # 退出回显模式")
    print("=" * 60 + "\n")


def interactive_mode():
    """交互式命令行模式"""
    comm = SerialCommunicator()
    
    print("\n" + "=" * 60)
    print("RA FSP 单片机串口通信上位机 - 树莓派版本")
    print("=" * 60)
    print(f"串口：{SERIAL_PORT}")
    print(f"波特率：{BAUDRATE}")
    print("=" * 60 + "\n")
    
    # 连接串口（等待 Ready）
    if not comm.connect(wait_for_ready=True):
        print("[ERROR] 无法连接串口，程序退出")
        return
    
    print_help()
    
    try:
        while True:
            # 显示提示符
            mode_str = "[ECHO]🟢" if comm.echo_mode else "[CMD]🔵"
            prompt = f"{mode_str} > "
            
            try:
                user_input = input(prompt).strip()
            except EOFError:
                break
            except KeyboardInterrupt:
                print("\n[INFO] 用户中断")
                break
            
            if not user_input:
                continue
            
            # 解析命令
            parts = user_input.split(None, 1)
            cmd = parts[0].lower()
            args = parts[1] if len(parts) > 1 else None
            
            if cmd in ['quit', 'exit', 'q']:
                print("[INFO] 正在退出...")
                break
            elif cmd == 'help':
                print_help()
            elif cmd == 'status':
                status = comm.get_status()
                print("\n" + "-" * 40)
                print("连接状态:")
                print(f"  串口：{status['port']}")
                print(f"  波特率：{status['baudrate']}")
                print(f"  连接：{'✅ 已连接' if status['connected'] else '❌ 未连接'}")
                print(f"  模式：{'🟢 回显模式' if status['echo_mode'] else '🔵 命令模式'}")
                print(f"  接收数据：{status['received_count']} 条")
                print("-" * 40 + "\n")
            elif cmd == 'clear':
                comm.clear_buffer()
            elif cmd == 'a':
                comm.enter_echo_mode()
            elif cmd == 'b':
                comm.exit_echo_mode()
            elif cmd in ['s', 'send']:
                if args:
                    print(f"[INFO] 发送字符串：{args}")
                    comm.send_string(args)
                else:
                    print("[ERROR] 请指定要发送的字符串，例如：s Hello World")
            elif cmd == 'test':
                # 测试模式：自动发送 a，发送字符串，发送 b
                print("\n" + "=" * 60)
                print("[TEST] 执行自动测试序列...")
                print("=" * 60)
                
                print("\n[TEST 1/4] 进入回显模式")
                comm.enter_echo_mode()
                time.sleep(0.5)
                
                print("\n[TEST 2/4] 发送测试字符串（英文）")
                comm.send_string("Hello from Raspberry Pi!")
                time.sleep(0.5)
                
                print("\n[TEST 3/4] 发送测试字符串（中文）")
                comm.send_string("测试中文消息")
                time.sleep(0.5)
                
                print("\n[TEST 4/4] 退出回显模式")
                comm.exit_echo_mode()
                time.sleep(0.5)
                
                print("\n[TEST] ✅ 测试完成")
                print("=" * 60 + "\n")
            else:
                print(f"[ERROR] 未知命令：{cmd}，输入 'help' 查看帮助")
    
    except KeyboardInterrupt:
        print("\n[INFO] 用户中断")
    finally:
        comm.disconnect()
    
    print("\n[INFO] 程序已退出")


# ==================== 自动测试模式 ====================

def auto_test():
    """自动测试模式（无需交互）"""
    comm = SerialCommunicator()
    
    print("\n[INFO] 自动测试模式")
    print("=" * 60)
    
    if not comm.connect(wait_for_ready=True):
        print("[ERROR] 连接失败，退出")
        return
    
    print("\n[TEST] 等待单片机就绪...")
    time.sleep(2)
    
    print("\n[TEST 1/4] 进入回显模式")
    comm.enter_echo_mode()
    time.sleep(1)
    
    print("\n[TEST 2/4] 发送测试字符串（英文）")
    comm.send_string("Hello from Raspberry Pi!")
    time.sleep(1)
    
    print("\n[TEST 3/4] 发送测试字符串（中文）")
    comm.send_string("测试中文消息")
    time.sleep(1)
    
    print("\n[TEST 4/4] 退出回显模式")
    comm.exit_echo_mode()
    time.sleep(1)
    
    print("\n[TEST] ✅ 测试完成")
    comm.disconnect()


# ==================== 主程序 ====================

if __name__ == '__main__':
    import argparse
    
    parser = argparse.ArgumentParser(description='RA FSP 单片机串口通信上位机')
    parser.add_argument('-p', '--port', type=str, default=None, 
                       help=f'串口端口 (默认：{SERIAL_PORT})')
    parser.add_argument('-b', '--baud', type=int, default=None,
                       help=f'波特率 (默认：{BAUDRATE})')
    parser.add_argument('-t', '--test', action='store_true',
                       help='运行自动测试')
    parser.add_argument('-n', '--no-wait-ready', action='store_true',
                       help='不等待 Ready 消息')
    
    args = parser.parse_args()
    
    # 覆盖配置
    if args.port:
        SERIAL_PORT = args.port
    if args.baud:
        BAUDRATE = args.baud
    
    if args.test:
        auto_test()
    else:
        # 交互式模式
        interactive_mode()
