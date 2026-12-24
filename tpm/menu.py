"""TPM SSH terminal menu."""

import os
import sys
import subprocess
import json

TPM_DIR = "/opt/tpm"
sys.path.insert(0, TPM_DIR)

from tpm.config import load_config, get_public_host, get_default_quota
from tpm.db import TPMDatabase
from tpm.telemt import TelemtClient, TelemtError

# ANSI colors
CYAN = "\033[96m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"


def clear_screen():
    os.system("clear" if os.name == "posix" else "cls")


def ui_w():
    try:
        w = int(os.popen("tput cols 2>/dev/null").read().strip() or "80")
    except Exception:
        w = 80
    w = min(w, 66)
    w = max(w, 36)
    return w - 4


def ui_rule():
    n = ui_w()
    print(f"{CYAN}{'─' * n}{RESET}")


def ui_title(title):
    ui_rule()
    print(f"  {CYAN}{BOLD}{title}{RESET}")
    ui_rule()


def ui_kv(key, value, width=14):
    print(f"  {DIM}{key:<{width}}{RESET} {value}")


def ui_menu(num, text):
    print(f"  {CYAN}{num:>2}{RESET}. {text}")


def print_ok(msg):
    print(f"{GREEN}[OK]   {msg}{RESET}")


def print_warn(msg):
    print(f"{YELLOW}[WARN] {msg}{RESET}")


def print_err(msg):
    print(f"{RED}[ERR]  {msg}{RESET}")


def print_msg(msg):
    print(f"{CYAN}[INFO] {msg}{RESET}")


def get_status_summary():
    client = TelemtClient()
    db = TPMDatabase("/var/lib/tpm/tpm.db")
    cfg = load_config()
    try:
        users = client.list_users()
        user_count = len(users)
        total_quota = sum(u.get("data_quota_bytes") or 0 for u in users)
        total_used = sum(u.get("total_octets", 0) or 0 for u in users)
        disabled = sum(1 for u in users if not u.get("enabled"))
    except Exception:
        user_count = "?"
        total_quota = 0
        total_used = 0
        disabled = 0
    # Service status
    try:
        r = subprocess.run("systemctl is-active telemt-poc 2>/dev/null", shell=True, capture_output=True, text=True)
        telemt_status = r.stdout.strip() or "unknown"
    except Exception:
        telemt_status = "unknown"
    try:
        r = subprocess.run("systemctl is-active tpm 2>/dev/null", shell=True, capture_output=True, text=True)
        tpm_status = r.stdout.strip() or "unknown"
    except Exception:
        tpm_status = "unknown"
    # Bot status
    try:
        import urllib.request
        token = cfg.get("bot_token")
        if token:
            url = f"https://api.telegram.org/bot{token}/getMe"
            with urllib.request.urlopen(url, timeout=5) as resp:
                data = json.loads(resp.read().decode())
                bot_status = f"@{data['result']['username']}" if data.get("ok") else "invalid"
        else:
            bot_status = "not bound"
    except Exception:
        bot_status = "error"
    db.close()
    return {
        "user_count": user_count,
        "total_quota": total_quota,
        "total_used": total_used,
        "disabled": disabled,
        "bot_status": bot_status,
        "public_host": get_public_host(cfg),
        "default_quota": get_default_quota(cfg),
        "telemt_status": telemt_status,
        "tpm_status": tpm_status,
        "tls_domain": None,
    }


def _svc_color(status):
    if status == "active":
        return f"{GREEN}运行中{RESET}"
    elif status in ("inactive", "dead"):
        return f"{RED}未运行{RESET}"
    else:
        return f"{YELLOW}{status}{RESET}"


def run_menu():
    while True:
        clear_screen()
        s = get_status_summary()
        # Read tls_domain from telemt config
        try:
            with open("/etc/telemt-poc/config.toml") as f:
                for line in f:
                    if "tls_domain" in line:
                        s["tls_domain"] = line.split("=")[1].strip().strip('"')
        except Exception:
            s["tls_domain"] = "?"
        ui_title("Telegram 代理管理器")
        print()
        ui_kv("连接地址", s["public_host"])
        ui_kv("TLS 域名", s["tls_domain"] or "未设置")
        ui_kv("默认配额", TelemtClient().format_bytes(s["default_quota"]))
        ui_rule()
        ui_kv("telemt 服务", _svc_color(s["telemt_status"]))
        ui_kv("TPM 机器人", _svc_color(s["tpm_status"]))
        ui_kv("机器人账号", s["bot_status"])
        ui_rule()
        ui_kv("用户总数", f"{s['user_count']} (禁用: {s['disabled']})")
        ui_kv("总配额", TelemtClient().format_bytes(s["total_quota"]))
        ui_kv("已用流量", TelemtClient().format_bytes(s["total_used"]))
        print()
        ui_menu("1", "代理服务管理")
        ui_menu("2", "用户管理")
        ui_menu("3", "流量与配额管理")
        ui_menu("4", "Telegram 机器人管理")
        ui_menu("5", "安全与访问控制")
        ui_menu("6", "系统状态与日志")
        ui_menu("7", "配置管理")
        ui_menu("8", "端口冲突检查")
        ui_menu("0", "退出")
        print()
        choice = input("请选择: ").strip()

        if choice == "0":
            print("再见。")
            break
        elif choice == "1":
            menu_service()
        elif choice == "2":
            menu_users()
        elif choice == "3":
            menu_traffic()
        elif choice == "4":
            menu_bot()
        elif choice == "5":
            menu_security()
        elif choice == "6":
            menu_status()
        elif choice == "7":
            menu_config()
        elif choice == "8":
            menu_port_check()
        else:
            print_err("无效选择。")
            input("按回车继续...")


def menu_service():
    while True:
        clear_screen()
        ui_title("代理服务管理")
        print()
        result = subprocess.run("systemctl is-active telemt-poc 2>/dev/null", shell=True, capture_output=True, text=True)
        status = result.stdout.strip() or "未知"
        ui_kv("telemt 状态", _svc_color(status))
        result2 = subprocess.run("systemctl is-active tpm 2>/dev/null", shell=True, capture_output=True, text=True)
        ui_kv("TPM 状态", _svc_color(result2.stdout.strip() or "未知"))
        print()
        ui_menu("1", "启动 telemt")
        ui_menu("2", "停止 telemt")
        ui_menu("3", "重启 telemt")
        ui_menu("4", "查看日志 (最近20行)")
        ui_menu("5", "健康检查")
        ui_menu("0", "返回")
        print()
        choice = input("请选择: ").strip()
        if choice == "0":
            break
        elif choice == "1":
            subprocess.run("systemctl start telemt-poc", shell=True)
            print_ok("已启动。")
            input("按回车继续...")
        elif choice == "2":
            subprocess.run("systemctl stop telemt-poc", shell=True)
            print_ok("已停止。")
            input("按回车继续...")
        elif choice == "3":
            subprocess.run("systemctl restart telemt-poc", shell=True)
            print_ok("已重启。")
            input("按回车继续...")
        elif choice == "4":
            subprocess.run("journalctl -u telemt-poc --no-pager -n 20", shell=True)
            input("按回车继续...")
        elif choice == "5":
            client = TelemtClient()
            try:
                info = client.system_info()
                print_ok(f"健康检查通过: {str(info)[:200]}")
            except Exception as e:
                print_err(f"健康检查失败: {e}")
            input("按回车继续...")


def menu_users():
    while True:
        clear_screen()
        ui_title("用户管理")
        print()
        client = TelemtClient()
        try:
            users = client.list_users()
            print(f"  {'用户名':<12} {'状态':<6} {'配额':<10} {'已用':<10} {'剩余':<10} {'连接':<4}")
            ui_rule()
            for u in users:
                name = u["username"]
                enabled = f"{GREEN}开{RESET}" if u.get("enabled") else f"{RED}关{RESET}"
                quota = client.format_bytes(u.get("data_quota_bytes"))
                used = client.format_bytes(u.get("total_octets", 0))
                remaining = "N/A"
                if u.get("data_quota_bytes"):
                    rem = u["data_quota_bytes"] - (u.get("total_octets", 0) or 0)
                    remaining = client.format_bytes(max(0, rem))
                conns = u.get("current_connections", 0)
                print(f"  {name:<12} {enabled:<6} {quota:<10} {used:<10} {remaining:<10} {conns:<4}")
        except Exception as e:
            print_err(f"错误: {e}")
        print()
        ui_menu("1", "创建用户")
        ui_menu("2", "查看用户详情")
        ui_menu("3", "启用用户")
        ui_menu("4", "禁用用户")
        ui_menu("5", "删除用户")
        ui_menu("6", "重置密钥")
        ui_menu("7", "设置/追加配额")
        ui_menu("8", "重置已用配额")
        ui_menu("0", "返回")
        print()
        choice = input("请选择: ").strip()

        if choice == "0":
            break
        elif choice == "1":
            _create_user_interactive(client)
        elif choice == "2":
            name = input("用户名: ").strip()
            if name:
                _show_user_detail(client, name)
        elif choice == "3":
            name = input("用户名: ").strip()
            if name:
                try:
                    client.enable_user(name)
                    print_ok(f"{name} 已启用。")
                except Exception as e:
                    print_err(f"错误: {e}")
                input("按回车继续...")
        elif choice == "4":
            name = input("用户名: ").strip()
            if name:
                try:
                    client.disable_user(name)
                    print_ok(f"{name} 已禁用。")
                except Exception as e:
                    print_err(f"错误: {e}")
                input("按回车继续...")
        elif choice == "5":
            name = input("用户名: ").strip()
            if name:
                confirm = input(f"删除 '{name}'? (yes/no): ").strip()
                if confirm == "yes":
                    try:
                        client.delete_user(name)
                        db = TPMDatabase("/var/lib/tpm/tpm.db")
                        db.delete_user_meta(name)
                        db.add_audit("user_delete", name)
                        db.close()
                        print_ok(f"{name} 已删除。")
                    except Exception as e:
                        print_err(f"错误: {e}")
                input("按回车继续...")
        elif choice == "6":
            name = input("用户名: ").strip()
            if name:
                try:
                    client.rotate_secret(name)
                    link = client.get_user_link(name)
                    print_ok(f"密钥已重置。新链接: {link}")
                except Exception as e:
                    print_err(f"错误: {e}")
                input("按回车继续...")
        elif choice == "7":
            _quota_menu(client)
        elif choice == "8":
            name = input("用户名: ").strip()
            if name:
                confirm = input(f"重置 '{name}' 的已用配额? (yes/no): ").strip()
                if confirm == "yes":
                    try:
                        client.reset_quota(name)
                        db = TPMDatabase("/var/lib/tpm/tpm.db")
                        db.add_audit("quota_reset", name)
                        db.close()
                        print_ok(f"{name} 配额已重置。")
                    except Exception as e:
                        print_err(f"错误: {e}")
                input("按回车继续...")


def _create_user_interactive(client):
    name = input("用户名: ").strip()
    if not name:
        return
    cfg = load_config()
    default_q = cfg.get("default_quota_bytes", 1073741824)
    quota_input = input(f"配额字节数 (默认 {default_q}): ").strip()
    quota = int(quota_input) if quota_input else default_q
    period = input("周期 (daily/weekly/monthly/none): ").strip().lower() or None
    if period == "none":
        period = None
    max_conns = input("最大TCP连接数 (默认无限制): ").strip()
    max_conns = int(max_conns) if max_conns else None
    max_ips = input("最大唯一IP数 (默认无限制): ").strip()
    max_ips = int(max_ips) if max_ips else None
    notes = input("备注 (可选): ").strip() or None

    try:
        result = client.create_user(
            name, enabled=True, data_quota_bytes=quota,
            quota_period=period, max_tcp_conns=max_conns,
            max_unique_ips=max_ips,
        )
        print_ok(f"已创建。密钥: {result.get('secret', 'N/A')}")
        link = client.get_user_link(name)
        if link:
            print_ok(f"链接: {link}")
        db = TPMDatabase("/var/lib/tpm/tpm.db")
        db.set_user_meta(name, notes=notes, created_by="menu")
        db.add_audit("user_create", name, f"quota={quota}")
        db.close()
    except Exception as e:
        print_err(f"错误: {e}")
    input("按回车继续...")


def _show_user_detail(client, name):
    try:
        user = client.get_user(name)
        print()
        ui_rule()
        print(f"  用户: {name}")
        ui_rule()
        print(f"  启用状态: {user.get('enabled')}")
        print(f"  总配额: {client.format_bytes(user.get('data_quota_bytes'))}")
        used = user.get("total_octets", 0) or 0
        print(f"  已用: {client.format_bytes(used)}")
        if user.get("data_quota_bytes"):
            rem = user["data_quota_bytes"] - used
            print(f"  剩余: {client.format_bytes(max(0, rem))}")
            pct = round(used / user["data_quota_bytes"] * 100, 1)
            print(f"  使用率: {pct}%")
        print(f"  配额周期: {user.get('quota_period', '无')}")
        print(f"  最大TCP连接: {user.get('max_tcp_conns', '无限制')}")
        print(f"  最大唯一IP: {user.get('max_unique_ips', '无限制')}")
        print(f"  当前连接: {user.get('current_connections', 0)}")
        link = client.get_user_link(name)
        if link:
            print(f"  链接: {link}")
        db = TPMDatabase("/var/lib/tpm/tpm.db")
        meta = db.get_user_meta(name)
        if meta:
            if meta.get("telegram_id"):
                print(f"  Telegram ID: {meta['telegram_id']}")
            if meta.get("notes"):
                print(f"  备注: {meta['notes']}")
        db.close()
    except Exception as e:
        print_err(f"错误: {e}")
    input("按回车继续...")


def _quota_menu(client):
    print()
    ui_menu("1", "设置总配额")
    ui_menu("2", "追加配额")
    choice = input("请选择: ").strip()
    name = input("用户名: ").strip()
    if not name:
        return
    try:
        if choice == "1":
            amount = int(input("新总配额 (字节): ").strip())
            client.update_user(name, data_quota_bytes=amount)
            db = TPMDatabase("/var/lib/tpm/tpm.db")
            db.add_audit("quota_set", name, f"total={amount}")
            db.close()
            print_ok(f"配额设置为 {client.format_bytes(amount)}")
        elif choice == "2":
            amount = int(input("追加字节数: ").strip())
            user = client.get_user(name)
            current = user.get("data_quota_bytes") or 0
            new_total = current + amount
            client.update_user(name, data_quota_bytes=new_total)
            db = TPMDatabase("/var/lib/tpm/tpm.db")
            db.add_audit("quota_append", name, f"+{amount}, new={new_total}")
            db.close()
            print_ok(f"已追加 {client.format_bytes(amount)}。新总额: {client.format_bytes(new_total)}")
    except Exception as e:
        print_err(f"错误: {e}")
    input("按回车继续...")


def menu_traffic():
    clear_screen()
    ui_title("流量与配额管理")
    client = TelemtClient()
    try:
        users = client.list_users()
        print(f"  {'用户名':<12} {'配额':<10} {'已用':<10} {'剩余':<10} {'周期':<8}")
        ui_rule()
        for u in users:
            name = u["username"]
            quota = client.format_bytes(u.get("data_quota_bytes"))
            used = client.format_bytes(u.get("total_octets", 0))
            rem = "N/A"
            if u.get("data_quota_bytes"):
                r = u["data_quota_bytes"] - (u.get("total_octets", 0) or 0)
                rem = client.format_bytes(max(0, r))
            period = u.get("quota_period") or "无"
            print(f"  {name:<12} {quota:<10} {used:<10} {rem:<10} {period:<8}")
    except Exception as e:
        print_err(f"错误: {e}")
    input("\n按回车继续...")


def menu_bot():
    clear_screen()
    ui_title("Telegram 机器人管理")
    cfg = load_config()
    token = cfg.get("bot_token")
    if token:
        print(f"  机器人 Token: 已设置 ({token[:10]}...)")
    else:
        print("  机器人 Token: 未设置")
    print(f"  管理员 ID: {cfg.get('admin_telegram_ids', [])}")
    print()
    ui_menu("1", "绑定机器人 Token")
    ui_menu("2", "检查机器人状态")
    ui_menu("3", "添加管理员 ID")
    ui_menu("4", "移除管理员 ID")
    ui_menu("0", "返回")
    print()
    choice = input("请选择: ").strip()
    if choice == "1":
        import getpass
        token = getpass.getpass("输入 Bot Token: ")
        if token:
            import urllib.request
            try:
                url = f"https://api.telegram.org/bot{token}/getMe"
                with urllib.request.urlopen(url, timeout=10) as resp:
                    data = json.loads(resp.read().decode())
                    if data.get("ok"):
                        bot = data["result"]
                        print_ok(f"验证通过: @{bot.get('username')}")
                        confirm = input("绑定此机器人? (yes/no): ").strip()
                        if confirm == "yes":
                            from tpm.config import set_bot_token
                            set_bot_token(token)
                            print_ok("机器人 Token 已保存。")
                    else:
                        print_err(f"无效: {data.get('description')}")
            except Exception as e:
                print_err(f"错误: {e}")
        input("按回车继续...")
    elif choice == "2":
        if token:
            import urllib.request
            try:
                url = f"https://api.telegram.org/bot{token}/getMe"
                with urllib.request.urlopen(url, timeout=10) as resp:
                    data = json.loads(resp.read().decode())
                    if data.get("ok"):
                        bot = data["result"]
                        print_ok(f"@{bot.get('username')} (ID: {bot.get('id')})")
                    else:
                        print_err(f"无效: {data.get('description')}")
            except Exception as e:
                print_err(f"错误: {e}")
        else:
            print_warn("未设置 Token。")
        input("按回车继续...")
    elif choice == "3":
        tid = input("Telegram 用户 ID: ").strip()
        if tid.isdigit():
            from tpm.config import add_admin_id
            add_admin_id(int(tid))
            print_ok(f"已添加 {tid}")
        input("按回车继续...")
    elif choice == "4":
        tid = input("Telegram 用户 ID: ").strip()
        if tid.isdigit():
            from tpm.config import remove_admin_id
            remove_admin_id(int(tid))
            print_ok(f"已移除 {tid}")
        input("按回车继续...")


def menu_security():
    clear_screen()
    ui_title("安全与访问控制")
    print()
    ui_menu("1", "查看审计日志")
    ui_menu("2", "检查文件权限")
    ui_menu("0", "返回")
    print()
    choice = input("请选择: ").strip()
    if choice == "1":
        db = TPMDatabase("/var/lib/tpm/tpm.db")
        logs = db.get_audit_log(20)
        for log in logs:
            print(f"  [{log['timestamp']}] {log['action']} {log['target'] or ''}")
        db.close()
        input("按回车继续...")
    elif choice == "2":
        import subprocess
        subprocess.run("ls -la /etc/tpm/ /var/lib/tpm/ 2>/dev/null", shell=True)
        input("按回车继续...")


def menu_status():
    clear_screen()
    ui_title("系统状态与日志")
    print()
    subprocess.run("systemctl status telemt-poc --no-pager 2>&1 | head -8", shell=True)
    print()
    subprocess.run("systemctl status tpm --no-pager 2>&1 | head -8", shell=True)
    print()
    ui_menu("1", "查看 telemt 日志")
    ui_menu("2", "查看 TPM 日志")
    ui_menu("0", "返回")
    print()
    choice = input("请选择: ").strip()
    if choice == "1":
        subprocess.run("journalctl -u telemt-poc --no-pager -n 30", shell=True)
        input("按回车继续...")
    elif choice == "2":
        subprocess.run("journalctl -u tpm --no-pager -n 30", shell=True)
        input("按回车继续...")


def menu_config():
    clear_screen()
    ui_title("配置管理")
    from tpm.config import get_public_host as _gph
    cfg = load_config()
    print(f"  连接地址: {_gph(cfg)}")
    print(f"  默认配额: {TelemtClient().format_bytes(get_default_quota(cfg))}")
    print(f"  Telemt API: {cfg.get('telemt_api_url')}")
    tls_domain = "未设置"
    try:
        with open("/etc/telemt-poc/config.toml") as f:
            for line in f:
                if "tls_domain" in line:
                    tls_domain = line.split("=")[1].strip().strip('"')
    except Exception:
        pass
    print(f"  TLS 域名: {tls_domain}")
    print(f"  连接端口: {cfg.get('telemt_port', 20035)}")
    print()
    ui_menu("1", "设置连接地址 (IPv4/IPv6/域名)")
    ui_menu("2", "设置连接端口")
    ui_menu("3", "设置默认配额")
    ui_menu("4", "设置 TLS 伪装域名 (随机/手动)")
    ui_menu("5", "显示配置")
    ui_menu("0", "返回")
    print()
    choice = input("请选择: ").strip()
    if choice == "1":
        print()
        print("  1. 自动检测 (优先 IPv4)")
        print("  2. 使用 IPv4")
        print("  3. 使用 IPv6")
        print("  4. 手动输入 (IP或域名)")
        sub = input("请选择: ").strip()
        if sub == "1":
            from tpm.config import get_public_host, set_public_host
            host = get_public_host()
            set_public_host(host)
            print_ok(f"已设置为 {host}")
        elif sub == "2":
            from tpm.config import get_real_ipv4, set_public_host
            ip = get_real_ipv4()
            if ip:
                set_public_host(ip)
                print_ok(f"IPv4 已设置为 {ip}")
            else:
                print_err("未检测到 IPv4 地址")
        elif sub == "3":
            from tpm.config import get_real_ipv6, set_public_host
            ip = get_real_ipv6()
            if ip:
                set_public_host(ip)
                print_ok(f"IPv6 已设置为 {ip}")
            else:
                print_err("未检测到 IPv6 地址")
        elif sub == "4":
            host = input("地址 (IP或域名): ").strip()
            if host:
                from tpm.config import set_public_host
                set_public_host(host)
                print_ok(f"已设置为 {host}")
        input("按回车继续...")
    elif choice == "2":
        port = input("端口 (默认 20035): ").strip()
        if port.isdigit():
            from tpm.config import set_public_port
            set_public_port(int(port))
            print_ok(f"端口已设置为 {port}，服务已重启。")
        input("按回车继续...")
    elif choice == "3":
        val = input("默认配额 (字节): ").strip()
        if val.isdigit():
            from tpm.config import set_default_quota
            set_default_quota(int(val))
            print_ok(f"已设置为 {TelemtClient().format_bytes(int(val))}")
        input("按回车继续...")
    elif choice == "4":
        print()
        ui_menu("1", "随机选择域名")
        ui_menu("2", "手动输入域名")
        sub = input("请选择: ").strip()
        if sub == "1":
            from tpm.config import get_random_tls_domain, set_tls_domain
            domain = get_random_tls_domain()
            print(f"  随机域名: {domain}")
            confirm = input("使用此域名? (yes/no): ").strip()
            if confirm == "yes":
                set_tls_domain(domain)
                print_ok(f"已设置为 {domain}，服务已重启。")
        elif sub == "2":
            domain = input("域名: ").strip()
            if domain:
                from tpm.config import set_tls_domain
                set_tls_domain(domain)
                print_ok(f"已设置为 {domain}，服务已重启。")
        input("按回车继续...")
    elif choice == "5":
        print()
        for k, v in cfg.items():
            if k == "bot_token" and v:
                v = v[:10] + "..."
            print(f"  {k}: {v}")
        input("按回车继续...")


def menu_port_check():
    clear_screen()
    ui_title("端口冲突检查")
    port = input("检查端口: ").strip()
    if port.isdigit():
        import subprocess
        result = subprocess.run(f"ss -tlnp | grep ':{port} '", shell=True, capture_output=True, text=True)
        if result.returncode == 0 and result.stdout.strip():
            print_warn(f"端口 {port}: 已占用")
            print(result.stdout.strip())
        else:
            print_ok(f"端口 {port}: 可用")
    input("按回车继续...")
