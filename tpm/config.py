"""TPM configuration management."""

import json
import os
import subprocess
import re

CONFIG_DIR = "/etc/tpm"
CONFIG_FILE = os.path.join(CONFIG_DIR, "tpm.json")
DATA_DIR = "/var/lib/tpm"
TELEMT_CONFIG = "/etc/telemt-poc/config.toml"
TELEMT_API = "http://127.0.0.1:19090"

TUNNEL_IFACE_RE = r'^(warp|wg[0-9]*|tun[0-9]*|tap[0-9]*|utun[0-9]*|tailscale|ts[0-9]*|ppp[0-9]*|zt|meta|he-ipv6-tun)'


def _default_config():
    return {
        "public_host": None,
        "telemt_port": 20035,
        "telemt_api_url": TELEMT_API,
        "default_quota_bytes": 1073741824,
        "bot_token": None,
        "admin_telegram_ids": [],
    }


def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r") as f:
            cfg = json.load(f)
        default = _default_config()
        for k, v in default.items():
            if k not in cfg:
                cfg[k] = v
        return cfg
    return _default_config()


def save_config(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(CONFIG_FILE, 0o600)


def get_real_ipv4():
    """Get real public IPv4, excluding tunnel interfaces and private IPs."""
    try:
        result = subprocess.run(
            ["ip", "-4", "-o", "addr", "show", "scope", "global"],
            capture_output=True, text=True, timeout=5
        )
        for line in result.stdout.strip().split("\n"):
            parts = line.split()
            if len(parts) >= 4:
                dev = parts[1]
                cidr = parts[3]
                ip = cidr.split("/")[0]
                if re.match(TUNNEL_IFACE_RE, dev):
                    continue
                if ip.startswith("127.") or ip.startswith("10.") or ip.startswith("192.168."):
                    continue
                if ip.startswith("172."):
                    second = int(ip.split(".")[1])
                    if 16 <= second <= 31:
                        continue
                return ip
    except Exception:
        pass
    try:
        import urllib.request
        with urllib.request.urlopen("https://api.ipify.org", timeout=5) as resp:
            return resp.read().decode().strip()
    except Exception:
        return None


def get_real_ipv6():
    """Get real public IPv6, excluding tunnel interfaces."""
    try:
        result = subprocess.run(
            ["ip", "-6", "-o", "addr", "show", "scope", "global"],
            capture_output=True, text=True, timeout=5
        )
        for line in result.stdout.strip().split("\n"):
            parts = line.split()
            if len(parts) >= 4:
                dev = parts[1]
                cidr = parts[3]
                ip = cidr.split("/")[0]
                if re.match(TUNNEL_IFACE_RE, dev):
                    continue
                if ":" in ip:
                    return ip
    except Exception:
        pass
    return None


def get_public_host(cfg=None):
    if cfg is None:
        cfg = load_config()
    host = cfg.get("public_host")
    if host:
        return host
    ip4 = get_real_ipv4()
    if ip4:
        return ip4
    ip6 = get_real_ipv6()
    if ip6:
        return ip6
    return "127.0.0.1"


def set_public_host(host):
    cfg = load_config()
    cfg["public_host"] = host
    save_config(cfg)
    sync_public_host_to_telemt(host)


def sync_public_host_to_telemt(host):
    """Update telemt config.toml public_host field."""
    if not os.path.exists(TELEMT_CONFIG):
        return False
    with open(TELEMT_CONFIG, "r") as f:
        content = f.read()
    new_content = re.sub(
        r'(public_host\s*=\s*)"[^"]*"',
        f'\\1"{host}"',
        content,
    )
    if new_content != content:
        with open(TELEMT_CONFIG, "w") as f:
            f.write(new_content)
        try:
            telemt_uid = os.popen("id -u telemt 2>/dev/null").read().strip()
            telemt_gid = os.popen("id -g telemt 2>/dev/null").read().strip()
            if telemt_uid and telemt_gid:
                os.chown(TELEMT_CONFIG, int(telemt_uid), int(telemt_gid))
        except (ValueError, PermissionError):
            pass
        return True
    return False


def get_default_quota(cfg=None):
    if cfg is None:
        cfg = load_config()
    return cfg.get("default_quota_bytes", 1073741824)


def set_default_quota(quota_bytes):
    cfg = load_config()
    cfg["default_quota_bytes"] = quota_bytes
    save_config(cfg)


def get_bot_token(cfg=None):
    if cfg is None:
        cfg = load_config()
    return cfg.get("bot_token")


def set_bot_token(token):
    cfg = load_config()
    cfg["bot_token"] = token
    save_config(cfg)


def get_admin_ids(cfg=None):
    if cfg is None:
        cfg = load_config()
    return cfg.get("admin_telegram_ids", [])


def add_admin_id(telegram_id):
    cfg = load_config()
    ids = cfg.get("admin_telegram_ids", [])
    if telegram_id not in ids:
        ids.append(telegram_id)
        cfg["admin_telegram_ids"] = ids
        save_config(cfg)


def remove_admin_id(telegram_id):
    cfg = load_config()
    ids = cfg.get("admin_telegram_ids", [])
    if telegram_id in ids:
        ids.remove(telegram_id)
        cfg["admin_telegram_ids"] = ids
        save_config(cfg)


def get_telemt_api_url(cfg=None):
    if cfg is None:
        cfg = load_config()
    return cfg.get("telemt_api_url", TELEMT_API)


def get_telemt_port(cfg=None):
    if cfg is None:
        cfg = load_config()
    return cfg.get("telemt_port", 20035)


def sync_public_port_to_telemt(port):
    """Update telemt config.toml public_port and server.port fields."""
    if not os.path.exists(TELEMT_CONFIG):
        return False
    with open(TELEMT_CONFIG, "r") as f:
        content = f.read()
    new_content = re.sub(r'(public_port\s*=\s*)\d+', lambda m: m.group(1) + str(port), content)
    # Update server.port (the line after [server] header)
    lines = new_content.split("\n")
    in_server = False
    for i, line in enumerate(lines):
        if line.strip() == "[server]":
            in_server = True
            continue
        if in_server and line.strip().startswith("port"):
            lines[i] = f"port = {port}"
            in_server = False
            break
        if in_server and line.strip().startswith("["):
            in_server = False
    new_content = "\n".join(lines)
    if new_content != content:
        with open(TELEMT_CONFIG, "w") as f:
            f.write(new_content)
        try:
            telemt_uid = os.popen("id -u telemt 2>/dev/null").read().strip()
            telemt_gid = os.popen("id -g telemt 2>/dev/null").read().strip()
            if telemt_uid and telemt_gid:
                os.chown(TELEMT_CONFIG, int(telemt_uid), int(telemt_gid))
        except (ValueError, PermissionError):
            pass
        return True
    return False


def set_public_port(port):
    cfg = load_config()
    cfg["telemt_port"] = port
    save_config(cfg)
    sync_public_port_to_telemt(port)


def get_random_tls_domain():
    """Fetch a random domain using the original reality_random_domain logic."""
    import subprocess, os
    script_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts", "random_domain.sh")
    # Try the bundled script first
    if os.path.exists(script_path):
        try:
            result = subprocess.run(
                ["bash", script_path],
                capture_output=True, text=True, timeout=120
            )
            domain = result.stdout.strip()
            if domain and "." in domain and " " not in domain:
                return domain
        except Exception:
            pass
    # Fallback: use bundled script
    import os
    script_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts", "random_domain.sh")
    if os.path.exists(script_path):
        try:
            result = subprocess.run(
                ["bash", script_path],
                capture_output=True, text=True, timeout=120
            )
            domain = result.stdout.strip()
            if domain and "." in domain and " " not in domain:
                return domain
        except Exception:
            pass
    # Ultimate fallback
    import random
    return random.choice(["www.microsoft.com", "www.apple.com", "www.oracle.com"])


def set_tls_domain(domain):
    """Set tls_domain in telemt config and restart service."""
    if not os.path.exists(TELEMT_CONFIG):
        return False
    with open(TELEMT_CONFIG, "r") as f:
        content = f.read()
    new_content = re.sub(
        r'(tls_domain\s*=\s*)"[^"]*"',
        f'\\1"{domain}"',
        content,
    )
    if new_content != content:
        with open(TELEMT_CONFIG, "w") as f:
            f.write(new_content)
        try:
            telemt_uid = os.popen("id -u telemt 2>/dev/null").read().strip()
            telemt_gid = os.popen("id -g telemt 2>/dev/null").read().strip()
            if telemt_uid and telemt_gid:
                os.chown(TELEMT_CONFIG, int(telemt_uid), int(telemt_gid))
        except (ValueError, PermissionError):
            pass
    import subprocess
    subprocess.run("systemctl restart telemt-poc", shell=True, check=False)
    return True
