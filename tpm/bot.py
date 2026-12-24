"""TPM Telegram Bot (Long Polling) with inline keyboards."""

import json
import urllib.request
import urllib.error
import time
import os
import sys

TPM_DIR = "/opt/tpm"
sys.path.insert(0, TPM_DIR)

from tpm.config import load_config, get_bot_token, get_admin_ids
from tpm.db import TPMDatabase
from tpm.telemt import TelemtClient, TelemtError


def is_admin(telegram_id):
    return telegram_id in get_admin_ids()


def progress_bar(used, total, width=10):
    """Generate usage percentage display."""
    if not total or total == 0:
        return "无限"
    pct = min(100.0, (used / total) * 100)
    return f"{pct:.1f}%"


def send_message(token, chat_id, text, reply_markup=None, parse_mode="HTML"):
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = {"chat_id": chat_id, "text": text, "parse_mode": parse_mode}
    if reply_markup:
        data["reply_markup"] = reply_markup
    body = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode())
    except Exception as e:
        print(f"机器人发送错误: {e}")
        return None


def edit_message(token, chat_id, message_id, text, reply_markup=None, parse_mode="HTML"):
    url = f"https://api.telegram.org/bot{token}/editMessageText"
    data = {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": parse_mode}
    if reply_markup:
        data["reply_markup"] = reply_markup
    body = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode())
    except Exception as e:
        print(f"编辑消息错误: {e}")
        return None


def answer_callback(token, callback_id, text=None):
    url = f"https://api.telegram.org/bot{token}/answerCallbackQuery"
    data = {"callback_query_id": callback_id}
    if text:
        data["text"] = text
    body = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    try:
        urllib.request.urlopen(req, timeout=10)
    except Exception:
        pass


def ikb(buttons):
    """Build inline keyboard markup. buttons: list of rows, each row list of [text, callback_data]."""
    keyboard = []
    for row in buttons:
        r = []
        for btn in row:
            r.append({"text": btn[0], "callback_data": btn[1]})
        keyboard.append(r)
    return {"inline_keyboard": keyboard}


def register_commands(token):
    url = f"https://api.telegram.org/bot{token}/setMyCommands"
    commands = [
        {"command": "start", "description": "注册或查看账户"},
        {"command": "traffic", "description": "查看流量使用"},
        {"command": "config", "description": "获取代理链接"},
        {"command": "help", "description": "显示帮助"},
        {"command": "status", "description": "服务状态"},
        {"command": "users", "description": "用户管理面板"},
    ]
    data = {"commands": commands}
    body = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    try:
        urllib.request.urlopen(req, timeout=10)
        print("命令注册成功")
    except Exception as e:
        print(f"注册命令失败: {e}")


# --- User-facing handlers ---

def handle_start(token, chat_id, user_id, username):
    db = TPMDatabase("/var/lib/tpm/tpm.db")
    client = TelemtClient()
    users = client.list_users()
    user_name = None
    for u in users:
        m = db.get_user_meta(u["username"])
        if m and m.get("telegram_id") == user_id:
            user_name = u["username"]
            break

    if user_name:
        user = client.get_user(user_name)
        link = client.get_user_link(user_name)
        quota = client.format_bytes(user.get("data_quota_bytes"))
        used = client.format_bytes(user.get("total_octets", 0))
        remaining = "N/A"
        pct = 0
        if user.get("data_quota_bytes"):
            rem = user["data_quota_bytes"] - (user.get("total_octets", 0) or 0)
            remaining = client.format_bytes(max(0, rem))
            pct = round((user.get("total_octets", 0) or 0) / user["data_quota_bytes"] * 100, 1)
        pct = progress_bar(user.get("total_octets", 0) or 0, user.get("data_quota_bytes"))
        text = (
            f"👤 <b>{user_name}</b>\n"
            f"状态: {'✅ 正常' if user.get('enabled') else '❌ 已禁用'}\n\n"
            f"📊 流量使用: {pct}\n"
            f"配额: {quota}\n"
            f"已用: {used}\n"
            f"剩余: {remaining}\n"
        )
        if link:
            text += f"\n🔗 代理链接:\n{link}"
        send_message(token, chat_id, text)
    else:
        new_name = f"tg_{user_id}"
        import tpm.config as cfg_mod
        c = cfg_mod.load_config()
        default_quota = c.get("default_quota_bytes", 1073741824)
        try:
            result = client.create_user(new_name, enabled=True, data_quota_bytes=default_quota)
            db.set_user_meta(new_name, telegram_id=user_id, notes=f"tg:{username}", created_by="bot")
            db.add_audit("user_create_bot", new_name, f"telegram_id={user_id}")
            link = client.get_user_link(new_name)
            text = (
                f"🎉 账户已创建！\n\n"
                f"用户: <b>{new_name}</b>\n"
                f"配额: {client.format_bytes(default_quota)}\n"
                f"📊 流量使用: 0.0%\n"
            )
            if link:
                text += f"\n🔗 代理链接:\n{link}\n\n点击链接在 Telegram 中连接。"
            send_message(token, chat_id, text)
        except TelemtError as e:
            send_message(token, chat_id, f"❌ 创建账户失败: {e}")
    db.close()


def handle_my_traffic(token, chat_id, user_id):
    db = TPMDatabase("/var/lib/tpm/tpm.db")
    client = TelemtClient()
    users = client.list_users()
    user_name = None
    for u in users:
        m = db.get_user_meta(u["username"])
        if m and m.get("telegram_id") == user_id:
            user_name = u["username"]
            break
    if not user_name:
        send_message(token, chat_id, "未找到账户。发送 /start 注册。")
        db.close()
        return
    user = client.get_user(user_name)
    quota = client.format_bytes(user.get("data_quota_bytes"))
    used = client.format_bytes(user.get("total_octets", 0))
    remaining = "N/A"
    pct = 0
    if user.get("data_quota_bytes"):
        rem = user["data_quota_bytes"] - (user.get("total_octets", 0) or 0)
        remaining = client.format_bytes(max(0, rem))
        pct = round((user.get("total_octets", 0) or 0) / user["data_quota_bytes"] * 100, 1)
    pct = progress_bar(user.get("total_octets", 0) or 0, user.get("data_quota_bytes"))
    text = (
        f"📊 <b>流量使用</b>\n\n"
        f"用户: {user_name}\n"
        f"使用率: {pct}\n"
        f"配额: {quota}\n"
        f"已用: {used}\n"
        f"剩余: {remaining}\n"
        f"状态: {'✅ 正常' if user.get('enabled') else '❌ 已禁用'}\n"
    )
    send_message(token, chat_id, text)
    db.close()


def handle_my_config(token, chat_id, user_id):
    db = TPMDatabase("/var/lib/tpm/tpm.db")
    client = TelemtClient()
    users = client.list_users()
    user_name = None
    for u in users:
        m = db.get_user_meta(u["username"])
        if m and m.get("telegram_id") == user_id:
            user_name = u["username"]
            break
    if not user_name:
        send_message(token, chat_id, "未找到账户。发送 /start 注册。")
        db.close()
        return
    link = client.get_user_link(user_name)
    if link:
        send_message(token, chat_id, f"🔗 您的代理链接:\n\n{link}\n\n点击链接在 Telegram 中连接。")
    else:
        send_message(token, chat_id, "无可用链接。")
    db.close()


def handle_help(token, chat_id, user_id):
    is_adm = is_admin(user_id)
    text = "🤖 <b>Telegram 代理管理器</b>\n\n<b>用户命令:</b>\n"
    text += "/start - 注册或查看账户\n"
    text += "/traffic - 查看流量使用\n"
    text += "/config - 获取代理链接\n"
    text += "/help - 显示帮助\n"
    if is_adm:
        text += "\n<b>管理员:</b>\n"
        text += "/status - 服务状态\n"
        text += "/users - 用户管理面板 (所有操作)\n"
        text += "/setdefaultquota <字节> - 设置默认配额\n"
    send_message(token, chat_id, text)


# --- Admin: Users panel with inline keyboard ---

def handle_admin_set_default_quota(token, chat_id, args):
    if not args:
        send_message(token, chat_id, "用法: /setdefaultquota <字节数>")
        return
    import tpm.config as cfg_mod
    quota = int(args[0])
    cfg_mod.set_default_quota(quota)
    client = TelemtClient()
    send_message(token, chat_id, f"✅ 默认配额已设置为: {client.format_bytes(quota)}")


def show_default_quota_panel(token, chat_id, message_id=None):
    """Show default quota setting panel with MB presets."""
    import tpm.config as cfg_mod
    c = cfg_mod.load_config()
    current = c.get("default_quota_bytes", 1073741824)
    client = TelemtClient()
    text = (
        f"📊 <b>设置默认配额</b>\n\n"
        f"当前默认配额: {client.format_bytes(current)}\n\n"
        f"选择新配额:"
    )
    buttons = [
        [{"text": "500 MB", "callback_data": "sdq:524288000"},
         {"text": "1 GB", "callback_data": "sdq:1073741824"}],
        [{"text": "2 GB", "callback_data": "sdq:2147483648"},
         {"text": "5 GB", "callback_data": "sdq:5368709120"}],
        [{"text": "10 GB", "callback_data": "sdq:10737418240"},
         {"text": "♾️ 无限", "callback_data": "sdq:0"}],
        [{"text": "⬅ 返回", "callback_data": "users_list"}],
    ]
    markup = {"inline_keyboard": buttons}
    if message_id:
        edit_message(token, chat_id, message_id, text, markup)
    else:
        send_message(token, chat_id, text, markup)


def handle_admin_status(token, chat_id):
    client = TelemtClient()
    try:
        users = client.list_users()
        total_quota = sum(u.get("data_quota_bytes") or 0 for u in users)
        total_used = sum(u.get("total_octets", 0) or 0 for u in users)
        pct = progress_bar(total_used, total_quota)
        text = (
            f"📊 <b>服务状态</b>\n\n"
            f"用户数: {len(users)}\n"
            f"使用率: {pct}\n"
            f"总配额: {client.format_bytes(total_quota)}\n"
            f"总已用: {client.format_bytes(total_used)}\n"
        )
        send_message(token, chat_id, text)
    except Exception as e:
        send_message(token, chat_id, f"❌ 错误: {e}")


def show_users_panel(token, chat_id, message_id=None):
    """Show user list with inline buttons."""
    client = TelemtClient()
    try:
        users = client.list_users()
        lines = ["👥 <b>用户管理</b>\n"]
        buttons = []
        for u in users:
            status = "✅" if u.get("enabled") else "❌"
            quota = client.format_bytes(u.get("data_quota_bytes"))
            used = client.format_bytes(u.get("total_octets", 0))
            lines.append(f"{status} <b>{u['username']}</b>  {used}/{quota}")
            buttons.append([[f"{status} {u['username']}", f"ud:{u['username']}"]])
        # Add "create user" and "default quota" buttons
        buttons.append([["➕ 创建用户", "create_user"],
                        ["📊 设置默认配额", "show_default_quota"]])
        text = "\n".join(lines)
        markup = ikb(buttons)
        if message_id:
            edit_message(token, chat_id, message_id, text, markup)
        else:
            send_message(token, chat_id, text, markup)
    except Exception as e:
        send_message(token, chat_id, f"❌ 错误: {e}")


def show_user_detail_panel(token, chat_id, username, message_id=None):
    """Show user detail with action buttons."""
    client = TelemtClient()
    try:
        user = client.get_user(username)
        quota = client.format_bytes(user.get("data_quota_bytes"))
        used = client.format_bytes(user.get("total_octets", 0))
        remaining = "N/A"
        pct = 0
        if user.get("data_quota_bytes"):
            rem = user["data_quota_bytes"] - (user.get("total_octets", 0) or 0)
            remaining = client.format_bytes(max(0, rem))
            pct = round((user.get("total_octets", 0) or 0) / user["data_quota_bytes"] * 100, 1)
        pct_str = progress_bar(user.get("total_octets", 0) or 0, user.get("data_quota_bytes"))
        text = (
            f"👤 <b>{username}</b>\n\n"
            f"状态: {'✅ 正常' if user.get('enabled') else '❌ 已禁用'}\n"
            f"配额: {quota}\n"
            f"已用: {used} ({pct}%)\n"
            f"剩余: {remaining}\n"
            f"使用率: {pct_str}\n"
            f"周期: {user.get('quota_period') or '无'}\n"
            f"最大连接: {user.get('max_tcp_conns', '无限制')}\n"
            f"最大IP: {user.get('max_unique_ips', '无限制')}\n"
        )
        link = client.get_user_link(username)
        if link:
            text += f"\n🔗 {link}"
        buttons = [
            [{"text": "➕ 追加 100MB", "callback_data": f"aq:{username}:104857600"},
             {"text": "➕ 追加 1GB", "callback_data": f"aq:{username}:1073741824"}],
            [{"text": "📊 设为100MB", "callback_data": f"sq:{username}:104857600"},
             {"text": "📊 设为1GB", "callback_data": f"sq:{username}:1073741824"}],
            [{"text": "📊 设为5GB", "callback_data": f"sq:{username}:5368709120"},
             {"text": "📊 设为10GB", "callback_data": f"sq:{username}:10737418240"}],
            [{"text": "♾️ 无限配额", "callback_data": f"sq:{username}:0"},
             {"text": "🔄 重置已用", "callback_data": f"rq:{username}"}],
            [{"text": "🔑 轮换密钥", "callback_data": f"rs:{username}"},
             {"text": "🔗 获取链接", "callback_data": f"lk:{username}"}],
            [{"text": "✅ 启用" if not user.get("enabled") else "❌ 禁用", "callback_data": f"tg:{username}"}],
            [{"text": "🗑 删除用户", "callback_data": f"du:{username}"},
             {"text": "⬅ 返回列表", "callback_data": "users_list"}],
        ]
        markup = {"inline_keyboard": buttons}
        if message_id:
            edit_message(token, chat_id, message_id, text, markup)
        else:
            send_message(token, chat_id, text, markup)
    except TelemtError as e:
        send_message(token, chat_id, f"❌ 错误: {e}")


def handle_admin_user_detail(token, chat_id, username):
    show_user_detail_panel(token, chat_id, username)


def handle_admin_create_user(token, chat_id, args):
    if not args:
        send_message(token, chat_id, "用法: /createuser <用户名> [配额字节]")
        return
    username = args[0]
    quota = int(args[1]) if len(args) > 1 else None
    client = TelemtClient()
    db = TPMDatabase("/var/lib/tpm/tpm.db")
    import tpm.config as cfg_mod
    c = cfg_mod.load_config()
    default_quota = c.get("default_quota_bytes", 1073741824)
    if quota is None:
        quota = default_quota
    try:
        result = client.create_user(username, enabled=True, data_quota_bytes=quota)
        db.set_user_meta(username, created_by="bot_admin")
        db.add_audit("user_create_bot_admin", username, f"quota={quota}")
        link = client.get_user_link(username)
        text = f"✅ 用户 '{username}' 已创建。配额: {client.format_bytes(quota)}\n"
        if link:
            text += f"🔗 {link}"
        send_message(token, chat_id, text)
    except TelemtError as e:
        send_message(token, chat_id, f"❌ 错误: {e}")
    db.close()


def handle_admin_delete_user(token, chat_id, username):
    client = TelemtClient()
    db = TPMDatabase("/var/lib/tpm/tpm.db")
    try:
        client.delete_user(username)
        db.delete_user_meta(username)
        db.add_audit("user_delete_bot_admin", username)
        send_message(token, chat_id, f"✅ 用户 '{username}' 已删除。")
    except TelemtError as e:
        send_message(token, chat_id, f"❌ 错误: {e}")
    db.close()


def handle_admin_enable_user(token, chat_id, username):
    client = TelemtClient()
    db = TPMDatabase("/var/lib/tpm/tpm.db")
    try:
        client.enable_user(username)
        db.add_audit("user_enable_bot_admin", username)
        send_message(token, chat_id, f"✅ 用户 '{username}' 已启用。")
    except TelemtError as e:
        send_message(token, chat_id, f"❌ 错误: {e}")
    db.close()


def handle_admin_disable_user(token, chat_id, username):
    client = TelemtClient()
    db = TPMDatabase("/var/lib/tpm/tpm.db")
    try:
        client.disable_user(username)
        db.add_audit("user_disable_bot_admin", username)
        send_message(token, chat_id, f"❌ 用户 '{username}' 已禁用。")
    except TelemtError as e:
        send_message(token, chat_id, f"❌ 错误: {e}")
    db.close()


def handle_admin_add_quota(token, chat_id, args):
    if len(args) < 2:
        send_message(token, chat_id, "用法: /addquota <用户名> <字节数>")
        return
    username = args[0]
    amount = int(args[1])
    client = TelemtClient()
    db = TPMDatabase("/var/lib/tpm/tpm.db")
    try:
        user = client.get_user(username)
        current = user.get("data_quota_bytes") or 0
        new_total = current + amount
        client.update_user(username, data_quota_bytes=new_total)
        db.add_audit("quota_append_bot_admin", username, f"+{amount}, new={new_total}")
        send_message(token, chat_id, f"✅ 已追加 {client.format_bytes(amount)} 到 {username}。\n新总额: {client.format_bytes(new_total)}")
    except TelemtError as e:
        send_message(token, chat_id, f"❌ 错误: {e}")
    db.close()


def handle_admin_set_quota(token, chat_id, args):
    if len(args) < 2:
        send_message(token, chat_id, "用法: /setquota <用户名> <字节数>")
        return
    username = args[0]
    total = int(args[1])
    client = TelemtClient()
    db = TPMDatabase("/var/lib/tpm/tpm.db")
    try:
        client.update_user(username, data_quota_bytes=total)
        db.add_audit("quota_set_bot_admin", username, f"total={total}")
        send_message(token, chat_id, f"✅ 已设置 {username} 配额: {client.format_bytes(total)}")
    except TelemtError as e:
        send_message(token, chat_id, f"❌ 错误: {e}")
    db.close()


def handle_admin_reset_quota(token, chat_id, username):
    client = TelemtClient()
    db = TPMDatabase("/var/lib/tpm/tpm.db")
    try:
        client.reset_quota(username)
        db.add_audit("quota_reset_bot_admin", username)
        send_message(token, chat_id, f"✅ {username} 配额已重置。")
    except TelemtError as e:
        send_message(token, chat_id, f"❌ 错误: {e}")
    db.close()


def handle_admin_rotate_secret(token, chat_id, username):
    client = TelemtClient()
    db = TPMDatabase("/var/lib/tpm/tpm.db")
    try:
        client.rotate_secret(username)
        link = client.get_user_link(username)
        db.add_audit("secret_rotate_bot_admin", username)
        text = f"✅ {username} 密钥已轮换。"
        if link:
            text += f"\n🔗 新链接: {link}"
        send_message(token, chat_id, text)
    except TelemtError as e:
        send_message(token, chat_id, f"❌ 错误: {e}")
    db.close()


# --- Callback query handler ---

def handle_callback(token, callback):
    cb_id = callback["id"]
    chat_id = callback["message"]["chat"]["id"]
    msg_id = callback["message"]["message_id"]
    data = callback.get("data", "")
    user_id = callback["from"]["id"]

    if not is_admin(user_id):
        answer_callback(token, cb_id, "无权限")
        return

    answer_callback(token, cb_id)

    if data == "users_list":
        show_users_panel(token, chat_id, msg_id)
    elif data == "show_default_quota":
        show_default_quota_panel(token, chat_id, msg_id)
    elif data.startswith("ud:"):
        username = data[3:]
        show_user_detail_panel(token, chat_id, username, msg_id)
    elif data.startswith("aq:"):
        parts = data[3:].split(":")
        username = parts[0]
        amount = int(parts[1])
        client = TelemtClient()
        db = TPMDatabase("/var/lib/tpm/tpm.db")
        try:
            user = client.get_user(username)
            current = user.get("data_quota_bytes") or 0
            new_total = current + amount
            client.update_user(username, data_quota_bytes=new_total)
            db.add_audit("quota_append_bot_admin", username, f"+{amount}, new={new_total}")
            show_user_detail_panel(token, chat_id, username, msg_id)
        except TelemtError as e:
            send_message(token, chat_id, f"❌ 错误: {e}")
        db.close()
    elif data.startswith("sq:"):
        parts = data[3:].split(":")
        username = parts[0]
        if len(parts) >= 2:
            amount = int(parts[1])
            client = TelemtClient()
            db = TPMDatabase("/var/lib/tpm/tpm.db")
            try:
                if amount == 0:
                    client.update_user(username, data_quota_bytes=None)
                    db.add_audit("quota_set_bot_admin", username, "unlimited")
                    send_message(token, chat_id, f"✅ {username} 配额已设为无限。")
                else:
                    client.update_user(username, data_quota_bytes=amount)
                    db.add_audit("quota_set_bot_admin", username, f"total={amount}")
                    send_message(token, chat_id, f"✅ {username} 配额已设为 {client.format_bytes(amount)}。")
                show_user_detail_panel(token, chat_id, username, msg_id)
            except TelemtError as e:
                send_message(token, chat_id, f"❌ 错误: {e}")
            db.close()
        else:
            send_message(token, chat_id, f"使用 /setquota {username} <字节数> 设置配额")
    elif data.startswith("rq:"):
        username = data[3:]
        client = TelemtClient()
        db = TPMDatabase("/var/lib/tpm/tpm.db")
        try:
            client.reset_quota(username)
            db.add_audit("quota_reset_bot_admin", username)
            # Refresh display
            show_user_detail_panel(token, chat_id, username, msg_id)
            send_message(token, chat_id, f"✅ {username} 已用配额已重置为 0。")
        except TelemtError as e:
            send_message(token, chat_id, f"❌ 重置失败: {e}")
        db.close()
    elif data.startswith("rs:"):
        username = data[3:]
        client = TelemtClient()
        db = TPMDatabase("/var/lib/tpm/tpm.db")
        try:
            client.rotate_secret(username)
            db.add_audit("secret_rotate_bot_admin", username)
            show_user_detail_panel(token, chat_id, username, msg_id)
        except TelemtError as e:
            send_message(token, chat_id, f"❌ 错误: {e}")
        db.close()
    elif data.startswith("lk:"):
        username = data[3:]
        client = TelemtClient()
        link = client.get_user_link(username)
        if link:
            send_message(token, chat_id, f"🔗 {username} 的代理链接:\n{link}")
        else:
            send_message(token, chat_id, "无可用链接。")
    elif data.startswith("du:"):
        username = data[3:]
        # Show confirmation
        markup = {"inline_keyboard": [[{"text": "✅ 确认删除", "callback_data": f"du_ok:{username}"}, {"text": "❌ 取消", "callback_data": f"ud:{username}"}]]}
        edit_message(token, chat_id, msg_id, f"⚠️ 确认删除用户 '{username}'？", markup)
    elif data.startswith("du_ok:"):
        username = data[6:]
        client = TelemtClient()
        db = TPMDatabase("/var/lib/tpm/tpm.db")
        try:
            client.delete_user(username)
            db.delete_user_meta(username)
            db.add_audit("user_delete_bot_admin", username)
            show_users_panel(token, chat_id, msg_id)
        except TelemtError as e:
            send_message(token, chat_id, f"❌ 错误: {e}")
        db.close()
    elif data.startswith("tg:"):
        username = data[3:]
        client = TelemtClient()
        db = TPMDatabase("/var/lib/tpm/tpm.db")
        try:
            user = client.get_user(username)
            if user.get("enabled"):
                client.disable_user(username)
                db.add_audit("user_disable_bot_admin", username)
            else:
                client.enable_user(username)
                db.add_audit("user_enable_bot_admin", username)
            show_user_detail_panel(token, chat_id, username, msg_id)
        except TelemtError as e:
            send_message(token, chat_id, f"❌ 错误: {e}")
        db.close()
    elif data == "create_user":
        send_message(token, chat_id, "请使用命令: /createuser <用户名> [配额字节]\n例如: /createuser alice 1073741824")
    elif data.startswith("sdq:"):
        amount = int(data[4:])
        import tpm.config as cfg_mod
        client = TelemtClient()
        if amount == 0:
            cfg_mod.set_default_quota(0)
            send_message(token, chat_id, "✅ 默认配额已设为无限。")
        else:
            cfg_mod.set_default_quota(amount)
            send_message(token, chat_id, f"✅ 默认配额已设为: {client.format_bytes(amount)}")
    else:
        # Unhandled callback - silently ignore
        pass


# --- Main bot loop ---

def run_bot():
    import tpm.config as cfg_mod
    c = cfg_mod.load_config()
    token = c.get("bot_token")
    if not token:
        print("机器人 Token 未配置。请先运行 'tpm bot bind'。")
        return
    print("机器人启动中...")
    register_commands(token)
    offset = 0
    db = TPMDatabase("/var/lib/tpm/tpm.db")
    while True:
        try:
            url = f"https://api.telegram.org/bot{token}/getUpdates?offset={offset}&timeout=30"
            with urllib.request.urlopen(url, timeout=35) as resp:
                data = json.loads(resp.read().decode())
            if not data.get("ok"):
                print(f"getUpdates 错误: {data}")
                time.sleep(5)
                continue
            for update in data.get("result", []):
                offset = update["update_id"] + 1
                msg = update.get("message")
                if msg:
                    chat_id = msg["chat"]["id"]
                    user_id = msg["from"]["id"]
                    username = msg["from"].get("username", "")
                    text = msg.get("text", "")
                    if text.startswith("/start"):
                        handle_start(token, chat_id, user_id, username)
                    elif text.startswith("/traffic"):
                        handle_my_traffic(token, chat_id, user_id)
                    elif text.startswith("/config"):
                        handle_my_config(token, chat_id, user_id)
                    elif text.startswith("/help"):
                        handle_help(token, chat_id, user_id)
                    elif text.startswith("/status") and is_admin(user_id):
                        handle_admin_status(token, chat_id)
                    elif text.startswith("/users") and is_admin(user_id):
                        show_users_panel(token, chat_id)
                    elif text.startswith("/userdetail") and is_admin(user_id):
                        parts = text.split()
                        if len(parts) >= 2:
                            handle_admin_user_detail(token, chat_id, parts[1])
                        else:
                            send_message(token, chat_id, "用法: /userdetail <用户名>")
                    elif text.startswith("/createuser") and is_admin(user_id):
                        parts = text.split()
                        handle_admin_create_user(token, chat_id, parts[1:])
                    elif text.startswith("/deleteuser") and is_admin(user_id):
                        parts = text.split()
                        if len(parts) >= 2:
                            handle_admin_delete_user(token, chat_id, parts[1])
                        else:
                            send_message(token, chat_id, "用法: /deleteuser <用户名>")
                    elif text.startswith("/enableuser") and is_admin(user_id):
                        parts = text.split()
                        if len(parts) >= 2:
                            handle_admin_enable_user(token, chat_id, parts[1])
                        else:
                            send_message(token, chat_id, "用法: /enableuser <用户名>")
                    elif text.startswith("/disableuser") and is_admin(user_id):
                        parts = text.split()
                        if len(parts) >= 2:
                            handle_admin_disable_user(token, chat_id, parts[1])
                        else:
                            send_message(token, chat_id, "用法: /disableuser <用户名>")
                    elif text.startswith("/addquota") and is_admin(user_id):
                        parts = text.split()
                        handle_admin_add_quota(token, chat_id, parts[1:])
                    elif text.startswith("/setquota") and is_admin(user_id):
                        parts = text.split()
                        handle_admin_set_quota(token, chat_id, parts[1:])
                    elif text.startswith("/resetquota") and is_admin(user_id):
                        parts = text.split()
                        if len(parts) >= 2:
                            handle_admin_reset_quota(token, chat_id, parts[1])
                        else:
                            send_message(token, chat_id, "用法: /resetquota <用户名>")
                    elif text.startswith("/rotatesecret") and is_admin(user_id):
                        parts = text.split()
                        if len(parts) >= 2:
                            handle_admin_rotate_secret(token, chat_id, parts[1])
                        else:
                            send_message(token, chat_id, "用法: /rotatesecret <用户名>")
                    elif text.startswith("/setdefaultquota") and is_admin(user_id):
                        parts = text.split()
                        handle_admin_set_default_quota(token, chat_id, parts[1:])
                    else:
                        if text.startswith("/"):
                            send_message(token, chat_id, "未知命令。使用 /help。")
                cb = update.get("callback_query")
                if cb:
                    handle_callback(token, cb)
        except urllib.error.URLError as e:
            print(f"网络错误: {e}")
            time.sleep(5)
        except Exception as e:
            print(f"错误: {e}")
            time.sleep(5)


if __name__ == "__main__":
    run_bot()
