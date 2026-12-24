#!/usr/bin/env bash
# Telegram Proxy Manager - 一键安装脚本
# 用法: bash <(curl -sL https://raw.githubusercontent.com/mi1314cat/MTProxy-bot/main/install.sh)

set -e

REPO="mi1314cat/MTProxy-bot"
BRANCH="main"
TPM_DIR="/opt/tpm"
TPM_DATA="/var/lib/tpm"
TPM_CONFIG="/etc/tpm"
TELEMT_DIR="/opt/telemt-poc"
TELEMT_PORT=20035
TELEMT_API_PORT=19090

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log() { echo -e "${GREEN}[TPM]${NC} $1"; }
warn() { echo -e "${YELLOW}[警告]${NC} $1"; }
error() { echo -e "${RED}[错误]${NC} $1"; exit 1; }

if [ "$EUID" -ne 0 ]; then
    error "此安装脚本必须以 root 身份运行。"
fi

if [ -f /etc/os-release ]; then
    . /etc/os-release
    OS=$ID
else
    error "无法检测操作系统。"
fi

if [ "$OS" != "debian" ] && [ "$OS" != "ubuntu" ]; then
    error "此安装脚本仅支持 Debian/Ubuntu。当前系统: $OS"
fi

ARCH=$(uname -m)
if [ "$ARCH" != "x86_64" ]; then
    error "此安装脚本仅支持 x86_64 架构。当前: $ARCH"
fi

# Check if already installed (skip unless --reinstall)
if [ -f /usr/local/bin/tpm ] && [ -f /opt/tpm/tpm/main.py ] && [ "$1" != "--reinstall" ]; then
    echo ""
    echo "=== Telegram 代理管理器 ==="
    echo "检测到已安装，跳过安装步骤。"
    echo ""
    # Launch panel
    if [ -t 0 ] && [ -t 1 ]; then
        tpm menu
    else
        echo "非交互终端，运行 'tpm menu' 打开管理面板。"
    fi
    exit 0
fi

echo ""
echo "=== Telegram 代理管理器 安装程序 ==="
echo ""
read -p "请输入代理连接地址 (公网IP或域名，留空自动检测): " PUBLIC_HOST
if [ -z "$PUBLIC_HOST" ]; then
    PUBLIC_HOST=$(curl -s https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')
    log "自动检测到: $PUBLIC_HOST"
fi

read -p "新用户默认初始流量 (GB, 默认 1): " DEFAULT_GB
DEFAULT_GB=${DEFAULT_GB:-1}
DEFAULT_QUOTA=$((DEFAULT_GB * 1073741824))

# Step 1
log "步骤 1/8: 安装依赖..."
apt-get update -qq
apt-get install -y -qq python3 curl wget git nftables 2>/dev/null || true

# Step 2
log "步骤 2/8: 创建 telemt 用户..."
if ! id telemt &>/dev/null; then
    groupadd -r telemt
    useradd -r -g telemt -d "$TELEMT_DIR" -s /usr/sbin/nologin telemt
fi

# Step 3
log "步骤 3/8: 下载 telemt 3.5.17..."
mkdir -p "$TELEMT_DIR" "$TELEMT_DIR/data" "$TELEMT_DIR/data/tlsfront"
if [ ! -f "$TELEMT_DIR/telemt" ]; then
    cd /tmp
    wget -q "https://github.com/telemt/telemt/releases/download/3.5.17/telemt-x86_64-linux-gnu.tar.gz" -O telemt.tar.gz
    wget -q "https://github.com/telemt/telemt/releases/download/3.5.17/telemt-x86_64-linux-gnu.tar.gz.sha256" -O telemt.tar.gz.sha256
    if sha256sum -c telemt.tar.gz.sha256 2>/dev/null; then
        log "校验和验证通过。"
    else
        warn "校验和验证失败，继续安装..."
    fi
    tar xzf telemt.tar.gz
    cp telemt "$TELEMT_DIR/telemt"
    chmod 755 "$TELEMT_DIR/telemt"
    chown -R telemt:telemt "$TELEMT_DIR"
    rm -f telemt.tar.gz telemt.tar.gz.sha256 telemt
fi

# Step 4
log "步骤 4/8: 创建 telemt 配置..."
mkdir -p /etc/telemt-poc
if [ ! -f /etc/telemt-poc/config.toml ]; then
    cat > /etc/telemt-poc/config.toml << TOMLEOF
### Telemt 配置
[network]
ipv4 = true
ipv6 = true

[general]
use_middle_proxy = true
log_level = "normal"
quota_state_path = "$TELEMT_DIR/data/telemt.limit.json"

[general.modes]
classic = false
secure = false
tls = true

[general.links]
show = "*"
public_host = "$PUBLIC_HOST"
public_port = $TELEMT_PORT

[server]
port = $TELEMT_PORT

[server.api]
enabled = true
listen = "127.0.0.1:$TELEMT_API_PORT"
whitelist = ["127.0.0.1/32", "::1/128"]
minimal_runtime_enabled = false
minimal_runtime_cache_ttl_ms = 1000

[[server.listeners]]
ip = "0.0.0.0"

[[server.listeners]]
ip = "::"

[censorship]
tls_domain = "example.com"
mask = true
tls_emulation = true
tls_front_dir = "$TELEMT_DIR/data/tlsfront"

[access.users]
default = "00000000000000000000000000000000"
TOMLEOF
    chown telemt:telemt /etc/telemt-poc
    chown telemt:telemt /etc/telemt-poc/config.toml
    chmod 750 /etc/telemt-poc
    chmod 640 /etc/telemt-poc/config.toml
fi

# Step 5
log "步骤 5/8: 下载 TPM..."
mkdir -p "$TPM_DIR" "$TPM_DATA" "$TPM_CONFIG"
cd /tmp
rm -rf MTProxy-bot
git clone -q "https://github.com/$REPO.git" MTProxy-bot 2>/dev/null || {
    wget -q "https://github.com/$REPO/archive/refs/heads/$BRANCH.tar.gz" -O tpm.tar.gz
    tar xzf tpm.tar.gz
    mv MTProxy-bot-$BRANCH MTProxy-bot
}
cp -r /tmp/MTProxy-bot/tpm "$TPM_DIR/"
cp /tmp/MTProxy-bot/install.py "$TPM_DIR/"
rm -rf /tmp/MTProxy-bot /tmp/tpm.tar.gz

cat > /usr/local/bin/tpm << 'EOF'
#!/usr/bin/env python3
import sys
sys.path.insert(0, "/opt/tpm")
from tpm.main import main
main()
EOF
chmod 755 /usr/local/bin/tpm

# Step 6
log "步骤 6/8: 设置系统服务..."
cat > /etc/systemd/system/telemt-poc.service << SVCEOF
[Unit]
Description=Telemt Proxy Server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=telemt
Group=telemt
ExecStart=$TELEMT_DIR/telemt run -f /etc/telemt-poc/config.toml --data-path $TELEMT_DIR/data --log-file $TELEMT_DIR/data/telemt.log
Restart=on-failure
RestartSec=3
WorkingDirectory=$TELEMT_DIR/data
LimitNOFILE=65536

[Install]
WantedBy=multi-user.target
SVCEOF

cat > /etc/systemd/system/tpm.service << SVCEOF
[Unit]
Description=Telegram Proxy Manager Backend
After=network-online.target telemt-poc.service
Wants=network-online.target

[Service]
Type=simple
ExecStart=/usr/local/bin/tpm bot-run
Restart=on-failure
RestartSec=5
User=root
WorkingDirectory=$TPM_DIR

[Install]
WantedBy=multi-user.target
SVCEOF

systemctl daemon-reload

# Step 7
log "步骤 7/8: 初始化数据库..."
python3 -c "
import sys; sys.path.insert(0, '$TPM_DIR')
from tpm.db import TPMDatabase
db = TPMDatabase('$TPM_DATA/tpm.db')
db.close()
"
python3 -c "
import sys; sys.path.insert(0, '$TPM_DIR')
from tpm.config import load_config, save_config, set_public_host, set_default_quota
cfg = load_config()
set_public_host('$PUBLIC_HOST')
set_default_quota($DEFAULT_QUOTA)
print('配置初始化完成')
"

# Step 8
log "步骤 8/8: 启动服务..."
systemctl enable telemt-poc
systemctl restart telemt-poc
sleep 3

# Wait for telemt to start
for i in 1 2 3 4 5; do
    if systemctl is-active --quiet telemt-poc; then
        break
    fi
    sleep 1
done
if systemctl is-active --quiet telemt-poc; then
    log "telemt 已在端口 $TELEMT_PORT 运行"
else
    warn "telemt 可能未启动。检查: systemctl status telemt-poc"
fi

if command -v nft &>/dev/null; then
    nft add rule ip filter INPUT tcp dport $TELEMT_PORT accept 2>/dev/null || true
    nft add rule ip6 filter INPUT tcp dport $TELEMT_PORT accept 2>/dev/null || true
fi

echo ""
echo "=== 安装完成 ==="
echo ""
echo "代理地址: $PUBLIC_HOST"
echo "代理端口: $TELEMT_PORT"
echo "API 端口: $TELEMT_API_PORT (仅本地)"
echo "默认配额: ${DEFAULT_GB} GB"
echo ""
echo "卸载: bash /opt/tpm/install.py uninstall"
echo ""

# Launch panel if interactive terminal
if [ -t 0 ] && [ -t 1 ]; then
    echo "正在启动管理面板..."
    sleep 1
    tpm menu
else
    echo "非交互终端，跳过面板。运行 'tpm menu' 打开管理面板。"
fi