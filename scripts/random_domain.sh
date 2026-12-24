#!/usr/bin/env bash
# 随机域名选择 (复用 reality_random_domain.sh 逻辑)
SB_DOMAINS_SH_URL="${SB_DOMAINS_SH_URL:-https://raw.githubusercontent.com/mi1314cat/One-click-script/main/domains.sh}"

tmp=$(curl -fsSL --max-time 15 "$SB_DOMAINS_SH_URL" 2>/dev/null) || true
if [[ -z "$tmp" ]]; then echo "www.oracle.com"; exit 0; fi
fn=$(printf '%s\n' "$tmp" | awk '/^random_website\(\) \{/{f=1} f{print; if (/^\}/) exit}')
result=$(bash -c "$fn; random_website" 2>/dev/null)
if [[ -n "$result" && "$result" == *"."* ]]; then
    echo "$result"
else
    echo "www.oracle.com"
fi
