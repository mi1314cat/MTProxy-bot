"""Telegram Proxy Manager - telemt API client."""

import json
import urllib.request
import urllib.error
import socket


class TelemtError(Exception):
    """telemt API error."""
    def __init__(self, code, message, request_id=None):
        self.code = code
        self.message = message
        self.request_id = request_id
        super().__init__(f"{code}: {message}")


class TelemtClient:
    """Client for telemt HTTP API (loopback)."""

    def __init__(self, base_url="http://127.0.0.1:19090", timeout=10):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request(self, method, path, data=None, headers=None):
        url = self.base_url + path
        body = None
        if data is not None:
            body = json.dumps(data).encode("utf-8")
        req = urllib.request.Request(url, data=body, method=method)
        req.add_header("Content-Type", "application/json")
        if headers:
            for k, v in headers.items():
                req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                if not result.get("ok", False):
                    err = result.get("error", {})
                    raise TelemtError(
                        err.get("code", "unknown"),
                        err.get("message", "unknown error"),
                        result.get("request_id"),
                    )
                return result
        except urllib.error.HTTPError as e:
            try:
                result = json.loads(e.read().decode("utf-8"))
                err = result.get("error", {})
                raise TelemtError(
                    err.get("code", "http_error"),
                    err.get("message", str(e)),
                    result.get("request_id"),
                )
            except (json.JSONDecodeError, KeyError):
                raise TelemtError("http_error", str(e))
        except urllib.error.URLError as e:
            raise TelemtError("connection_error", str(e.reason))

    # --- System ---

    def system_info(self):
        return self._request("GET", "/v1/system/info")

    def reload_config(self):
        return self._request("POST", "/v1/system/reload")

    # --- Users ---

    def list_users(self):
        result = self._request("GET", "/v1/users")
        return result.get("data", [])

    def get_user(self, username):
        result = self._request("GET", f"/v1/users/{username}")
        return result.get("data")

    def create_user(self, username, secret=None, enabled=True,
                    user_ad_tag=None, max_tcp_conns=None,
                    expiration_rfc3339=None, data_quota_bytes=None,
                    quota_period=None, rate_limit_up_bps=None,
                    rate_limit_down_bps=None, max_unique_ips=None,
                    source_deny=None):
        data = {"username": username, "enabled": enabled}
        if secret is not None:
            data["secret"] = secret
        if user_ad_tag is not None:
            data["user_ad_tag"] = user_ad_tag
        if max_tcp_conns is not None:
            data["max_tcp_conns"] = max_tcp_conns
        if expiration_rfc3339 is not None:
            data["expiration_rfc3339"] = expiration_rfc3339
        if data_quota_bytes is not None:
            data["data_quota_bytes"] = data_quota_bytes
        if quota_period is not None:
            data["quota_period"] = quota_period
        if rate_limit_up_bps is not None:
            data["rate_limit_up_bps"] = rate_limit_up_bps
        if rate_limit_down_bps is not None:
            data["rate_limit_down_bps"] = rate_limit_down_bps
        if max_unique_ips is not None:
            data["max_unique_ips"] = max_unique_ips
        if source_deny is not None:
            data["source_deny"] = source_deny
        result = self._request("POST", "/v1/users", data=data)
        return result.get("data")

    def update_user(self, username, **kwargs):
        # Handle None specially: data_quota_bytes=None means remove (unlimited)
        data = {}
        for k, v in kwargs.items():
            if k == "data_quota_bytes" and v is None:
                data[k] = None  # Send null -> telemt Patch::Remove -> unlimited
            elif v is not None:
                data[k] = v
        result = self._request("PATCH", f"/v1/users/{username}", data=data)
        return result.get("data")

    def delete_user(self, username):
        self._request("DELETE", f"/v1/users/{username}")
        return True

    def enable_user(self, username):
        self._request("POST", f"/v1/users/{username}/enable")
        return True

    def disable_user(self, username):
        self._request("POST", f"/v1/users/{username}/disable")
        return True

    def rotate_secret(self, username):
        result = self._request("POST", f"/v1/users/{username}/rotate-secret")
        return result.get("data")

    def reset_quota(self, username):
        result = self._request("POST", f"/v1/users/{username}/reset-quota")
        return result.get("data")

    # --- Stats ---

    def get_quota_list(self):
        result = self._request("GET", "/v1/stats/users/quota")
        return result.get("data", [])

    def get_active_ips(self):
        result = self._request("GET", "/v1/stats/users/active-ips")
        return result.get("data", [])

    # --- Helpers ---

    def user_exists(self, username):
        try:
            self.get_user(username)
            return True
        except TelemtError as e:
            if "not_found" in str(e.code) or "not found" in str(e.message).lower():
                return False
            raise

    def get_user_link(self, username, mode="tls"):
        user = self.get_user(username)
        links = user.get("links", {})
        tls_links = links.get("tls", [])
        secure_links = links.get("secure", [])
        classic_links = links.get("classic", [])
        if mode == "tls" and tls_links:
            return tls_links[0]
        if mode == "secure" and secure_links:
            return secure_links[0]
        if mode == "classic" and classic_links:
            return classic_links[0]
        # Fallback
        for lst in [tls_links, secure_links, classic_links]:
            if lst:
                return lst[0]
        return None

    def append_quota(self, username, additional_bytes):
        """Append traffic to existing quota."""
        user = self.get_user(username)
        current = user.get("data_quota_bytes") or 0
        new_total = current + additional_bytes
        return self.update_user(username, data_quota_bytes=new_total)

    def set_tls_domain(self, domain):
        """Update tls_domain in telemt config and restart."""
        import re
        config_path = "/etc/telemt-poc/config.toml"
        with open(config_path, "r") as f:
            content = f.read()
        new_content = re.sub(
            r'(tls_domain\s*=\s*)"[^"]*"',
            f'\\1"{domain}"',
            content,
        )
        if new_content != content:
            with open(config_path, "w") as f:
                f.write(new_content)
            import os
            try:
                import pwd
                telemt_uid = pwd.getpwnam("telemt").pw_uid
                telemt_gid = pwd.getpwnam("telemt").pw_gid
                os.chown(config_path, telemt_uid, telemt_gid)
            except (KeyError, PermissionError):
                pass
            return True
        return False

    def format_bytes(self, b):
        if b is None:
            return "无限"
        if b < 1024:
            return f"{b} B"
        if b < 1024 * 1024:
            return f"{b / 1024:.1f} KB"
        if b < 1024 * 1024 * 1024:
            return f"{b / (1024 * 1024):.1f} MB"
        return f"{b / (1024 * 1024 * 1024):.2f} GB"
