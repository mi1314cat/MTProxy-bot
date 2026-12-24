"""TPM CLI entry point."""

import sys
import os

TPM_DIR = "/opt/tpm"
sys.path.insert(0, TPM_DIR)

from tpm.config import load_config, save_config, get_public_host, set_public_host
from tpm.config import get_default_quota, set_default_quota, get_bot_token, set_bot_token
from tpm.config import add_admin_id, remove_admin_id, get_admin_ids, get_telemt_api_url
from tpm.db import TPMDatabase
from tpm.telemt import TelemtClient, TelemtError


def get_client():
    cfg = load_config()
    url = cfg.get("telemt_api_url", "http://127.0.0.1:19090")
    return TelemtClient(base_url=url)


def get_db():
    return TPMDatabase("/var/lib/tpm/tpm.db")


# --- User commands ---

def cmd_user_list(args):
    client = get_client()
    db = get_db()
    users = client.list_users()
    print(f"{'用户名':<12} {'启用':<6} {'配额':<12} {'已用':<12} {'剩余':<12} {'连接':<6}")
    print("-" * 68)
    for u in users:
        name = u["username"]
        enabled = "是" if u.get("enabled") else "否"
        quota = client.format_bytes(u.get("data_quota_bytes"))
        used = client.format_bytes(u.get("total_octets", 0))
        remaining = "N/A"
        if u.get("data_quota_bytes"):
            rem = u["data_quota_bytes"] - (u.get("total_octets", 0) or 0)
            remaining = client.format_bytes(max(0, rem))
        conns = u.get("current_connections", 0)
        print(f"{name:<12} {enabled:<6} {quota:<12} {used:<12} {remaining:<12} {conns:<6}")
        meta = db.get_user_meta(name)
        if meta and meta.get("notes"):
            print(f"  备注: {meta['notes']}")
        if meta and meta.get("telegram_id"):
            print(f"  Telegram ID: {meta['telegram_id']}")
    db.close()


def cmd_user_create(args):
    if not args:
        print("用法: tpm user create <用户名> [选项]")
        print("选项: --quota <字节数> --period <daily|weekly|monthly> --max-conns <数量> --max-ips <数量> --notes <备注> --default-quota")
        return
    username = args[0]
    client = get_client()
    db = get_db()

    quota = None
    period = None
    max_conns = None
    max_ips = None
    notes = None
    use_default = False
    i = 1
    while i < len(args):
        if args[i] == "--quota" and i + 1 < len(args):
            quota = int(args[i + 1])
            i += 2
        elif args[i] == "--period" and i + 1 < len(args):
            period = args[i + 1]
            i += 2
        elif args[i] == "--max-conns" and i + 1 < len(args):
            max_conns = int(args[i + 1])
            i += 2
        elif args[i] == "--max-ips" and i + 1 < len(args):
            max_ips = int(args[i + 1])
            i += 2
        elif args[i] == "--notes" and i + 1 < len(args):
            notes = args[i + 1]
            i += 2
        elif args[i] == "--default-quota":
            use_default = True
            i += 1
        else:
            i += 1

    cfg = load_config()
    default_quota = cfg.get("default_quota_bytes", 1073741824)
    if quota is None and not use_default:
        quota = default_quota

    try:
        result = client.create_user(
            username,
            enabled=True,
            data_quota_bytes=quota,
            quota_period=period,
            max_tcp_conns=max_conns,
            max_unique_ips=max_ips,
        )
        print(f"用户 '{username}' 创建成功。")
        print(f"  密钥: {result.get('secret', 'N/A')}")
        link = client.get_user_link(username)
        if link:
            print(f"  链接: {link}")
        db.set_user_meta(username, notes=notes, created_by="cli")
        db.add_audit("user_create", username, f"quota={quota}, period={period}")
        db.close()
    except TelemtError as e:
        print(f"错误: {e}")
        db.close()


def cmd_user_detail(args):
    if not args:
        print("用法: tpm user detail <用户名>")
        return
    username = args[0]
    client = get_client()
    db = get_db()
    try:
        user = client.get_user(username)
        print(f"=== 用户: {username} ===")
        print(f"  启用状态: {user.get('enabled')}")
        print(f"  运行中: {user.get('in_runtime')}")
        print(f"  总配额: {client.format_bytes(user.get('data_quota_bytes'))}")
        used = user.get("total_octets", 0) or 0
        print(f"  已用: {client.format_bytes(used)}")
        if user.get("data_quota_bytes"):
            rem = user["data_quota_bytes"] - used
            print(f"  剩余: {client.format_bytes(max(0, rem))}")
        print(f"  配额周期: {user.get('quota_period', '无')}")
        print(f"  最大TCP连接: {user.get('max_tcp_conns', '无限制')}")
        print(f"  最大唯一IP: {user.get('max_unique_ips', '无限制')}")
        print(f"  速率限制(上行): {user.get('rate_limit_up_bps', '无限制')} bps")
        print(f"  速率限制(下行): {user.get('rate_limit_down_bps', '无限制')} bps")
        print(f"  当前连接: {user.get('current_connections', 0)}")
        print(f"  活跃唯一IP: {user.get('active_unique_ips', 0)}")
        link = client.get_user_link(username)
        if link:
            print(f"  链接: {link}")
        meta = db.get_user_meta(username)
        if meta:
            if meta.get("telegram_id"):
                print(f"  Telegram ID: {meta['telegram_id']}")
            if meta.get("notes"):
                print(f"  备注: {meta['notes']}")
            print(f"  创建时间: {meta.get('created_at')}")
        db.close()
    except TelemtError as e:
        print(f"错误: {e}")
        db.close()


def cmd_user_delete(args):
    if not args:
        print("用法: tpm user delete <用户名>")
        return
    username = args[0]
    confirm = input(f"删除用户 '{username}'? (yes/no): ")
    if confirm != "yes":
        print("已取消。")
        return
    client = get_client()
    db = get_db()
    try:
        client.delete_user(username)
        db.delete_user_meta(username)
        db.add_audit("user_delete", username)
        print(f"用户 '{username}' 已删除。")
        db.close()
    except TelemtError as e:
        print(f"错误: {e}")
        db.close()


def cmd_user_enable(args):
    if not args:
        print("用法: tpm user enable <用户名>")
        return
    client = get_client()
    db = get_db()
    try:
        client.enable_user(args[0])
        db.add_audit("user_enable", args[0])
        print(f"用户 '{args[0]}' 已启用。")
        db.close()
    except TelemtError as e:
        print(f"错误: {e}")
        db.close()


def cmd_user_disable(args):
    if not args:
        print("用法: tpm user disable <用户名>")
        return
    client = get_client()
    db = get_db()
    try:
        client.disable_user(args[0])
        db.add_audit("user_disable", args[0])
        print(f"用户 '{args[0]}' 已禁用。")
        db.close()
    except TelemtError as e:
        print(f"错误: {e}")
        db.close()


def cmd_user_append_quota(args):
    if len(args) < 2:
        print("用法: tpm user append-quota <用户名> <字节数>")
        return
    username = args[0]
    amount = int(args[1])
    client = get_client()
    db = get_db()
    try:
        user = client.get_user(username)
        current = user.get("data_quota_bytes") or 0
        new_total = current + amount
        client.update_user(username, data_quota_bytes=new_total)
        db.add_audit("quota_append", username, f"+{amount} bytes, new total={new_total}")
        print(f"已追加 {client.format_bytes(amount)} 到 {username}。")
        print(f"  新总配额: {client.format_bytes(new_total)}")
        db.close()
    except TelemtError as e:
        print(f"错误: {e}")
        db.close()


def cmd_user_set_quota(args):
    if len(args) < 2:
        print("用法: tpm user set-quota <用户名> <字节数>")
        return
    username = args[0]
    total = int(args[1])
    client = get_client()
    db = get_db()
    try:
        client.update_user(username, data_quota_bytes=total)
        db.add_audit("quota_set", username, f"total={total}")
        print(f"已设置 {username} 配额: {client.format_bytes(total)}")
        db.close()
    except TelemtError as e:
        print(f"错误: {e}")
        db.close()


def cmd_user_reset_quota(args):
    if not args:
        print("用法: tpm user reset-quota <用户名>")
        return
    username = args[0]
    confirm = input(f"重置 '{username}' 的已用配额? (yes/no): ")
    if confirm != "yes":
        print("已取消。")
        return
    client = get_client()
    db = get_db()
    try:
        client.reset_quota(username)
        db.add_audit("quota_reset", username)
        print(f"{username} 配额已重置。")
        db.close()
    except TelemtError as e:
        print(f"错误: {e}")
        db.close()


def cmd_user_rotate_secret(args):
    if not args:
        print("用法: tpm user rotate-secret <用户名>")
        return
    client = get_client()
    db = get_db()
    try:
        client.rotate_secret(args[0])
        link = client.get_user_link(args[0])
        db.add_audit("secret_rotate", args[0])
        print(f"{args[0]} 密钥已轮换。")
        if link:
            print(f"  新链接: {link}")
        db.close()
    except TelemtError as e:
        print(f"错误: {e}")
        db.close()


def cmd_user_link(args):
    if not args:
        print("用法: tpm user link <用户名>")
        return
    client = get_client()
    link = client.get_user_link(args[0])
    if link:
        print(link)
    else:
        print("无可用链接。")


# --- Config commands ---

def cmd_config_show(args):
    cfg = load_config()
    print("=== TPM 配置 ===")
    print(f"  连接地址: {get_public_host(cfg)}")
    print(f"  Telemt 端口: {cfg.get('telemt_port', 20035)}")
    print(f"  Telemt API: {cfg.get('telemt_api_url', 'http://127.0.0.1:19090')}")
    print(f"  默认配额: {TelemtClient().format_bytes(cfg.get('default_quota_bytes', 1073741824))}")
    print(f"  机器人 Token: {'已设置' if cfg.get('bot_token') else '未设置'}")
    print(f"  管理员 ID: {cfg.get('admin_telegram_ids', [])}")


def cmd_config_set_host(args):
    if not args:
        print("用法: tpm config set-host <IP或域名>")
        return
    set_public_host(args[0])
    print(f"连接地址已设置为: {args[0]}")


def cmd_config_set_default_quota(args):
    if not args:
        print("用法: tpm config set-default-quota <字节数>")
        return
    set_default_quota(int(args[0]))
    cfg = load_config()
    client = TelemtClient()
    print(f"默认配额已设置为: {client.format_bytes(int(args[0]))}")


def cmd_config_set_bot_token(args):
    if not args:
        print("用法: tpm config set-bot-token <token>")
        return
    set_bot_token(args[0])
    print("机器人 Token 已设置。")


def cmd_config_set_tls_domain(args):
    if not args:
        # Random domain
        from tpm.config import get_random_tls_domain, set_tls_domain
        domain = get_random_tls_domain()
        print(f"随机选择域名: {domain}")
        set_tls_domain(domain)
        print(f"TLS 域名已设置为: {domain}")
        print("telemt 服务已重启。")
        return
    domain = args[0]
    from tpm.config import set_tls_domain
    set_tls_domain(domain)
    print(f"TLS 域名已设置为: {domain}")
    print("telemt 服务已重启。")


# --- Bot commands ---

def cmd_bot_status(args):
    cfg = load_config()
    token = cfg.get("bot_token")
    if not token:
        print("机器人: 未配置")
        return
    import urllib.request
    import json
    try:
        url = f"https://api.telegram.org/bot{token}/getMe"
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            if data.get("ok"):
                bot = data["result"]
                print(f"机器人: @{bot.get('username')} (ID: {bot.get('id')})")
                print(f"  名称: {bot.get('first_name')}")
            else:
                print(f"机器人: Token 无效 ({data.get('description')})")
    except Exception as e:
        print(f"机器人: 连接错误 ({e})")


def cmd_bot_bind(args):
    import getpass
    token = getpass.getpass("输入 Bot Token: ")
    if not token:
        print("已取消。")
        return
    import urllib.request
    import json
    try:
        url = f"https://api.telegram.org/bot{token}/getMe"
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            if data.get("ok"):
                bot = data["result"]
                print(f"验证通过: @{bot.get('username')} (ID: {bot.get('id')})")
                confirm = input("绑定此机器人? (yes/no): ").strip()
                if confirm == "yes":
                    set_bot_token(token)
                    print("机器人 Token 已保存。")
                else:
                    print("已取消。")
            else:
                print(f"无效 Token: {data.get('description')}")
    except Exception as e:
        print(f"连接错误: {e}")


# --- Audit commands ---

def cmd_audit_log(args):
    db = get_db()
    limit = int(args[0]) if args else 20
    logs = db.get_audit_log(limit)
    for log in logs:
        print(f"[{log['timestamp']}] {log['action']} 目标={log['target']} 操作者={log['operator']}")
        if log.get("details"):
            print(f"  {log['details']}")
    db.close()


def cmd_port_check(args):
    import subprocess
    port = int(args[0]) if args else None
    if port is None:
        print("用法: tpm port-check <端口>")
        return
    result = subprocess.run(f"ss -tlnp | grep ':{port} '", shell=True, capture_output=True, text=True)
    if result.returncode == 0 and result.stdout.strip():
        print(f"端口 {port}: 已占用")
        print(result.stdout.strip())
    else:
        print(f"端口 {port}: 可用")


def cmd_status():
    import subprocess
    telemt_status = subprocess.run("systemctl is-active telemt-poc 2>/dev/null", shell=True, capture_output=True, text=True).stdout.strip()
    tpm_status = subprocess.run("systemctl is-active tpm 2>/dev/null", shell=True, capture_output=True, text=True).stdout.strip()
    print(f"telemt: {telemt_status or '未知'}")
    print(f"tpm: {tpm_status or '未知'}")
    print()
    cfg = load_config()
    print(f"连接地址: {get_public_host(cfg)}")
    print(f"默认配额: {TelemtClient().format_bytes(get_default_quota(cfg))}")
    print(f"机器人: {'已设置' if cfg.get('bot_token') else '未设置'}")


# --- Dispatch ---

def dispatch(args):
    if not args:
        print("用法: tpm <命令> [子命令] [参数]")
        print("命令: user, config, bot, audit, port-check, status, menu")
        sys.exit(1)

    cmd = args[0]
    rest = args[1:]

    if cmd == "user":
        if not rest:
            print("用法: tpm user <list|create|detail|delete|enable|disable|append-quota|set-quota|reset-quota|rotate-secret|link>")
            return
        sub = rest[0]
        sub_args = rest[1:]
        handlers = {
            "list": cmd_user_list,
            "create": cmd_user_create,
            "detail": cmd_user_detail,
            "delete": cmd_user_delete,
            "enable": cmd_user_enable,
            "disable": cmd_user_disable,
            "append-quota": cmd_user_append_quota,
            "set-quota": cmd_user_set_quota,
            "reset-quota": cmd_user_reset_quota,
            "rotate-secret": cmd_user_rotate_secret,
            "link": cmd_user_link,
        }
        handler = handlers.get(sub)
        if handler:
            handler(sub_args)
        else:
            print(f"未知用户子命令: {sub}")

    elif cmd == "config":
        if not rest:
            print("用法: tpm config <show|set-host|set-default-quota|set-bot-token|set-tls-domain>")
            return
        sub = rest[0]
        sub_args = rest[1:]
        handlers = {
            "show": cmd_config_show,
            "set-host": cmd_config_set_host,
            "set-default-quota": cmd_config_set_default_quota,
            "set-bot-token": cmd_config_set_bot_token,
            "set-tls-domain": cmd_config_set_tls_domain,
        }
        handler = handlers.get(sub)
        if handler:
            handler(sub_args)
        else:
            print(f"未知配置子命令: {sub}")

    elif cmd == "bot":
        if not rest:
            print("用法: tpm bot <status|bind>")
            return
        sub = rest[0]
        sub_args = rest[1:]
        handlers = {
            "status": cmd_bot_status,
            "bind": cmd_bot_bind,
        }
        handler = handlers.get(sub)
        if handler:
            handler(sub_args)
        else:
            print(f"未知机器人子命令: {sub}")

    elif cmd == "audit":
        cmd_audit_log(rest)

    elif cmd == "port-check":
        cmd_port_check(rest)

    elif cmd == "status":
        cmd_status()

    elif cmd == "menu":
        from tpm.menu import run_menu
        run_menu()

    elif cmd == "bot-run":
        from tpm.bot import run_bot
        run_bot()

    else:
        print(f"未知命令: {cmd}")


def main():
    dispatch(sys.argv[1:])


if __name__ == "__main__":
    main()
