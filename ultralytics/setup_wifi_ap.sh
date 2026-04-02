#!/bin/bash
# 树莓派 WiFi AP + 串口 Web 服务 一键配置脚本
# 使用方法：sudo bash setup_wifi_ap.sh

set -e

echo "=========================================="
echo "  树莓派 WiFi AP 一键配置"
echo "=========================================="
echo ""

# 检查是否以 root 运行
if [ "$EUID" -ne 0 ]; then 
    echo "❌ 请使用 sudo 运行：sudo bash setup_wifi_ap.sh"
    exit 1
fi

# 配置参数
AP_SSID="${AP_SSID:-RaspberryPi-Serial}"
AP_PASSWORD="${AP_PASSWORD:-12345678}"
AP_IP="${AP_IP:-192.168.50.1}"
WEB_PORT="${WEB_PORT:-5000}"

echo "配置参数:"
echo "  WiFi 名称：$AP_SSID"
echo "  WiFi 密码：$AP_PASSWORD"
echo "  AP IP 地址：$AP_IP"
echo "  Web 端口：$WEB_PORT"
echo ""

# ==================== 1. 安装必要的软件 ====================
echo "[1/8] 安装必要的软件..."
apt update -qq
apt install -y hostapd dnsmasq netfilter-persistent iptables -qq
echo "✅ 软件安装完成"
echo ""

# ==================== 2. 配置静态 IP ====================
echo "[2/8] 配置静态 IP..."

# 备份原有配置
cp /etc/dhcpcd.conf /etc/dhcpcd.conf.bak 2>/dev/null || true

# 检查是否已配置
if grep -q "static ip_address=$AP_IP" /etc/dhcpcd.conf; then
    echo "⚠️  静态 IP 已配置，跳过"
else
    cat >> /etc/dhcpcd.conf << EOF

# WiFi AP 静态 IP (added by setup_wifi_ap.sh)
interface wlan0
    static ip_address=$AP_IP/24
    nohook wpa_supplicant
EOF
    echo "✅ 静态 IP 已配置"
fi
echo ""

# ==================== 3. 配置 DNS 服务器 ====================
echo "[3/8] 配置 DNS 服务器..."

# 备份原有配置
cp /etc/dnsmasq.conf /etc/dnsmasq.conf.bak 2>/dev/null || true

# 创建新配置
cat > /etc/dnsmasq.conf << EOF
# WiFi AP DNS 配置 (setup_wifi_ap.sh)
interface=wlan0
dhcp-range=${AP_IP%.*}.2,${AP_IP%.*}.20,255.255.255.0,24h
dhcp-option=3,${AP_IP}
dhcp-option=6,${AP_IP},8.8.8.8
address=/#/127.0.0.1
EOF

echo "✅ DNS 服务器已配置"
echo ""

# ==================== 4. 配置 WiFi 热点 ====================
echo "[4/8] 配置 WiFi 热点..."

# 创建 hostapd 配置
cat > /etc/hostapd/hostapd.conf << EOF
# WiFi AP 配置 (setup_wifi_ap.sh)
interface=wlan0
driver=nl80211
ssid=$AP_SSID
hw_mode=g
channel=7
wmm_enabled=0
macaddr_acl=0
auth_algs=1
ignore_broadcast_ssid=0
wpa=2
wpa_passphrase=$AP_PASSWORD
wpa_key_mgmt=WPA-PSK
wpa_pairwise=TKIP
rsn_pairwise=CCMP
country_code=CN
EOF

# 配置 hostapd 服务
echo "DAEMON_CONF=\"/etc/hostapd/hostapd.conf\"" > /etc/default/hostapd

echo "✅ WiFi 热点已配置"
echo ""

# ==================== 5. 配置网络转发 ====================
echo "[5/8] 配置网络转发..."

# 启用 IP 转发
echo "net.ipv4.ip_forward=1" >> /etc/sysctl.conf
sysctl -p

# 配置 iptables 转发
iptables -t nat -A POSTROUTING -o eth0 -j MASQUERADE 2>/dev/null || true
iptables -A FORWARD -i eth0 -o wlan0 -m state --state RELATED,ESTABLISHED -j ACCEPT 2>/dev/null || true
iptables -A FORWARD -i wlan0 -o eth0 -j ACCEPT 2>/dev/null || true

# 保存 iptables 规则
mkdir -p /etc/iptables
iptables-save > /etc/iptables/rules.v4 2>/dev/null || echo "⚠️  iptables 规则保存失败（可能无 eth0）"

echo "✅ 网络转发已配置"
echo ""

# ==================== 6. 启用服务 ====================
echo "[6/8] 启用服务..."

systemctl unmask hostapd
systemctl enable hostapd
systemctl enable dnsmasq

echo "✅ 服务已启用"
echo ""

# ==================== 7. 配置串口权限 ====================
echo "[7/8] 配置串口权限..."

# 停止串口服务
systemctl stop serial-getty@ttyAMA0.service 2>/dev/null || true
systemctl disable serial-getty@ttyAMA0.service 2>/dev/null || true

# 添加到 /boot/config.txt
if ! grep -q "enable_uart=1" /boot/config.txt; then
    echo "enable_uart=1" >> /boot/config.txt
    echo "dtoverlay=disable-bt" >> /boot/config.txt
fi

# 修复权限
chmod 666 /dev/ttyAMA0 2>/dev/null || true

# 添加用户到 dialout 组
usermod -a -G dialout $(who | awk '{print $1; exit}' || echo "alanwilliam") 2>/dev/null || true

echo "✅ 串口已配置"
echo ""

# ==================== 8. 创建启动脚本 ====================
echo "[8/8] 创建启动脚本..."

cat > /usr/local/bin/start-serial-web << 'EOF'
#!/bin/bash
# 串口 Web 服务启动脚本

cd /home/alanwilliam/.openclaw/workspace/ultralytics-optimized/ultralytics

# 修复串口权限
sudo chmod 666 /dev/ttyAMA0 2>/dev/null

# 启动 Web 服务
echo "=========================================="
echo "  串口 Web 服务已启动"
echo "=========================================="
echo ""
echo "WiFi 名称：RaspberryPi-Serial"
echo "WiFi 密码：12345678"
echo ""
echo "访问地址:"
echo "  本地：http://localhost:5000"
echo "  WiFi: http://192.168.50.1:5000"
echo ""
echo "按 Ctrl+C 停止服务"
echo "=========================================="

python3 opencv_pointer_web.py
EOF

chmod +x /usr/local/bin/start-serial-web

echo "✅ 启动脚本已创建"
echo ""

# ==================== 完成 ====================
echo "=========================================="
echo "  ✅ WiFi AP 配置完成！"
echo "=========================================="
echo ""
echo "WiFi 信息:"
echo "  名称：$AP_SSID"
echo "  密码：$AP_PASSWORD"
echo "  IP: $AP_IP"
echo ""
echo "下一步:"
echo "  1. 重启树莓派：sudo reboot"
echo "  2. 重启后运行：start-serial-web"
echo "  3. 手机连接 WiFi: $AP_SSID"
echo "  4. 浏览器访问：http://192.168.50.1:$WEB_PORT"
echo ""
echo "快捷命令:"
echo "  start-serial-web  - 启动 Web 服务"
echo "  sudo systemctl status hostapd  - 查看 AP 状态"
echo "  sudo systemctl status dnsmasq  - 查看 DNS 状态"
echo ""
echo "=========================================="
