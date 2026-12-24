# Telegram Proxy Manager

## 一键安装

```bash
bash <(curl -sL https://raw.githubusercontent.com/mi1314cat/MTProxy-bot/main/install.sh)
```

轻量、可维护、安全的 Telegram 专用多用户代理管理工具。

基于 telemt 3.5.17 原生能力，提供 SSH 终端管理面板、多用户管理、流量配额、Telegram 机器人接入。

## 特性

- 复用 telemt 原生用户管理、配额、统计、热重载能力
- SSH 终端交互式管理面板
- Telegram 机器人发放专属代理链接
- 独立 Secret + tg://proxy 链接生成
- 端口冲突检查
- 安装/更新/卸载生命周期
- systemd 服务管理

## 技术栈

- Python 3.10+ (仅标准库，无外部依赖)
- telemt 3.5.17 (代理内核)
- SQLite (TPM 元数据)
- systemd (服务管理)

## 安装

```bash
# 在 VPS 上运行
sudo bash install.sh
```

## 使用

```bash
# SSH 终端面板
tpm menu

# 命令行
tpm user list
tpm user create alice
tpm user disable alice
tpm bot status
```

## 许可证

本项目基于 telemt 3.5.17 (TELEMT Public License 3.3) 构建。
详见 telemt 项目许可证。