#!/usr/bin/env python3
"""TPM installer / service manager."""

import os
import sys
import subprocess
import json
import shutil
import socket

TPM_DIR = "/opt/tpm"
TPM_BIN = "/usr/local/bin/tpm"
TPM_DATA = "/var/lib/tpm"
TPM_CONFIG = "/etc/tpm"
SYSTEMD_DIR = "/etc/systemd/system"
TELEMT_DIR = "/opt/telemt-poc"


def run(cmd, check=True, capture=False):
    """Run a shell command."""
    if capture:
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        if check and result.returncode != 0:
            print(f"错误: {cmd}")
            print(result.stderr)
            sys.exit(1)
        return result
    else:
        result = subprocess.run(cmd, shell=True)
        if check and result.returncode != 0:
            print(f"错误: {cmd}")
            sys.exit(1)
        return result


def check_root():
    if os.geteuid() != 0:
        print("错误: 此安装脚本必须以 root 身份运行。")
        sys.exit(1)


def check_port_conflict(port):
    """Check if a port is already in use."""
    result = run(f"ss -tlnp | grep ':{port} '", check=False, capture=True)
    if result.returncode == 0 and result.stdout.strip():
        return True, result.stdout.strip()
    return False, None


def detect_public_ip():
    """Detect VPS public IP."""
    try:
        import urllib.request
        with urllib.request.urlopen("https://api.ipify.org", timeout=5) as resp:
            return resp.read().decode().strip()
    except Exception:
        try:
            result = run("hostname -I", check=False, capture=True)
            ips = result.stdout.strip().split()
            if ips:
                return ips[0]
        except Exception:
            pass
    return None


def install():
    check_root()
    print("=== Telegram Proxy Manager Installer ===")
    print()

    # 1. Check system
    print("[1/8] Checking system...")
    if not os.path.exists("/usr/bin/python3"):
        print("错误: 需要 Python 3。")
        sys.exit(1)
    print("  Python 3: OK")

    # 2. Check telemt
    print("[2/8] Checking telemt...")
    if not os.path.exists(f"{TELEMT_DIR}/telemt"):
        print("  Warning: telemt not found. Please install telemt first.")
        print("  See: https://github.com/telemt/telemt")
    else:
        print("  telemt: OK")

    # 3. Create directories
    print("[3/8] Creating directories...")
    for d in [TPM_DIR, TPM_DATA, TPM_CONFIG]:
        os.makedirs(d, exist_ok=True)
    print(f"  {TPM_DIR}, {TPM_DATA}, {TPM_CONFIG}: OK")

    # 4. Copy TPM files
    print("[4/8] Installing TPM files...")
    # Copy the tpm package
    src_dir = os.path.dirname(os.path.abspath(__file__))
    tpm_src = os.path.join(src_dir, "tpm")
    tpm_dst = os.path.join(TPM_DIR, "tpm")
    if os.path.exists(tpm_dst):
        shutil.rmtree(tpm_dst)
    if os.path.exists(tpm_src):
        shutil.copytree(tpm_src, tpm_dst)
    print(f"  TPM package: {tpm_dst}")

    # 5. Create CLI wrapper
    print("[5/8] Creating CLI wrapper...")
    wrapper = f"""#!/usr/bin/env python3
import sys
sys.path.insert(0, "{TPM_DIR}")
from tpm.main import main
main()
"""
    with open(TPM_BIN, "w") as f:
        f.write(wrapper)
    os.chmod(TPM_BIN, 0o755)
    print(f"  CLI: {TPM_BIN}")

    # 6. Port conflict check
    print("[6/8] Checking port conflicts...")
    telemt_port = 20035
    conflict, info = check_port_conflict(telemt_port)
    if conflict:
        print(f"  Warning: Port {telemt_port} is in use:")
        print(f"  {info}")
    else:
        print(f"  Port {telemt_port}: available")

    # 7. Create systemd service for TPM backend (if bot enabled)
    print("[7/8] Setting up services...")
    # TPM backend service (optional, for bot)
    service_content = f"""[Unit]
Description=Telegram Proxy Manager Backend
After=network-online.target telemt-poc.service
Wants=network-online.target

[Service]
Type=simple
ExecStart={TPM_BIN} bot-run
Restart=on-failure
RestartSec=5
User=root
WorkingDirectory={TPM_DIR}

[Install]
WantedBy=multi-user.target
"""
    service_path = os.path.join(SYSTEMD_DIR, "tpm.service")
    with open(service_path, "w") as f:
        f.write(service_content)
    run("systemctl daemon-reload", check=False)
    print(f"  Service: {service_path}")

    # 8. Initialize database
    print("[8/8] Initializing database...")
    sys.path.insert(0, TPM_DIR)
    from tpm.db import TPMDatabase
    db = TPMDatabase(os.path.join(TPM_DATA, "tpm.db"))
    db.close()
    print(f"  Database: {TPM_DATA}/tpm.db")

    print()
    print("=== 安装完成 ===")
    print()
    print("后续步骤:")
    print("  1. 打开面板: tpm menu")
    print("  2. 创建用户: tpm user create <用户名>")
    print("  3. 绑定机器人: tpm bot bind")
    print("  4. 查看状态: tpm status")
    print()
    print("卸载: bash /opt/tpm/install.py uninstall")
    print()
    # Launch panel if interactive
    if sys.stdin.isatty() and sys.stdout.isatty():
        print("正在启动管理面板...")
        os.system("tpm menu")


def uninstall(keep_data=False):
    check_root()
    print("=== Telegram Proxy Manager Uninstaller ===")
    print()
    if not keep_data:
        print("警告: 这将删除所有 TPM 数据，包括用户元数据。")
        confirm = input("输入 'yes' 确认: ")
        if confirm != "yes":
            print("已取消。")
            sys.exit(0)

    # Stop services
    run("systemctl stop tpm 2>/dev/null", check=False)
    run("systemctl disable tpm 2>/dev/null", check=False)

    # Remove files
    for path in [TPM_BIN, os.path.join(SYSTEMD_DIR, "tpm.service")]:
        if os.path.exists(path):
            os.remove(path)
            print(f"  Removed: {path}")

    if not keep_data:
        for path in [TPM_DIR, TPM_DATA, TPM_CONFIG]:
            if os.path.exists(path):
                shutil.rmtree(path)
                print(f"  Removed: {path}")
    else:
        print("  Data preserved in /var/lib/tpm")

    run("systemctl daemon-reload", check=False)
    print()
    print("=== Uninstall complete ===")
    print("注意: telemt 和 MTProxy 服务未被移除 (独立服务)。")


def status():
    print("=== TPM Status ===")
    run("systemctl status telemt-poc --no-pager 2>&1 | head -5", check=False)
    print()
    run("systemctl status tpm --no-pager 2>&1 | head -5", check=False)


def main():
    if len(sys.argv) < 2:
        print("Usage: tpm <command>")
        print("Commands: install, uninstall, status, menu")
        sys.exit(1)

    cmd = sys.argv[1]
    if cmd == "install":
        install()
    elif cmd == "uninstall":
        keep = "--keep-data" in sys.argv
        uninstall(keep_data=keep)
    elif cmd == "status":
        status()
    else:
        # Delegate to main module
        sys.path.insert(0, TPM_DIR)
        from tpm.main import dispatch
        dispatch(sys.argv[1:])


if __name__ == "__main__":
    main()
