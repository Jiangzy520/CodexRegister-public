"""
通用 HTTP API 邮箱客户端

适用场景：
1. 客户已有自己的邮箱 API
2. 客户希望通过网页填写任意邮箱接口 URL

约定：
- 创建邮箱接口返回 JSON 或文本，需能解析出 email
- 取验证码接口返回 JSON / 文本，需能解析出 6 位验证码
- URL 与 JSON 请求体支持占位符：
  {email} {token} {mail_token}
"""

import json
import re
import sys
import time
from string import Formatter

import requests


class _SafeFormatDict(dict):
    """字符串模板安全替换"""

    def __missing__(self, key):
        return "{" + key + "}"


class HttpApiMailClient:
    """通用 HTTP API 邮箱客户端"""

    EMAIL_KEYS = {
        "email", "mail", "address", "mailbox", "mailbox_email", "account"
    }
    TOKEN_KEYS = {
        "token", "mail_token", "mailbox_token", "id", "mailbox_id", "session", "session_id"
    }
    CODE_KEYS = {
        "code", "otp", "captcha", "verify_code", "verification_code", "pin"
    }

    def __init__(self, config=None, proxy=None):
        self.config = config or {}
        self.proxy = proxy
        self.api_base = str(self.config.get("email_api_create_url", "") or "http-api-mail")
        self.create_url = str(self.config.get("email_api_create_url", "") or "").strip()
        self.code_url = str(self.config.get("email_api_code_url", "") or "").strip()
        self.headers_json = str(self.config.get("email_api_headers_json", "") or "").strip()
        self.create_body_json = str(self.config.get("email_api_create_body_json", "") or "").strip()
        self.code_body_json = str(self.config.get("email_api_code_body_json", "") or "").strip()
        self.email_field = str(self.config.get("email_api_email_field", "") or "").strip()
        self.token_field = str(self.config.get("email_api_token_field", "") or "").strip()
        self.code_field = str(self.config.get("email_api_code_field", "") or "").strip()
        self.timeout = int(self.config.get("email_api_timeout", 20) or 20)
        self.current_email = None
        self.current_token = None
        self._used_codes = set()
        self.session = requests.Session()
        if proxy:
            self.session.proxies = {"http": proxy, "https": proxy}

    def _log(self, msg):
        print(f"[HttpApiMail] {msg}")

    def _render_string(self, template: str, context: dict) -> str:
        if not template:
            return template
        return template.format_map(_SafeFormatDict(context))

    def _render_data(self, value, context: dict):
        if isinstance(value, str):
            return self._render_string(value, context)
        if isinstance(value, list):
            return [self._render_data(v, context) for v in value]
        if isinstance(value, dict):
            return {k: self._render_data(v, context) for k, v in value.items()}
        return value

    def _load_json_template(self, raw: str):
        raw = str(raw or "").strip()
        if not raw:
            return None
        return json.loads(raw)

    def _resolve_path(self, data, path: str):
        if not path:
            return None
        current = data
        for part in path.split("."):
            if isinstance(current, dict):
                if part not in current:
                    return None
                current = current.get(part)
            elif isinstance(current, list) and part.isdigit():
                idx = int(part)
                if idx >= len(current):
                    return None
                current = current[idx]
            else:
                return None
        return current

    def _walk_values(self, data):
        if isinstance(data, dict):
            for key, value in data.items():
                yield key, value
                yield from self._walk_values(value)
        elif isinstance(data, list):
            for item in data:
                yield from self._walk_values(item)

    def _find_by_keys(self, data, keys):
        if isinstance(data, dict):
            for key, value in data.items():
                if key.lower() in keys and isinstance(value, (str, int, float)):
                    return str(value)
            for _, value in data.items():
                found = self._find_by_keys(value, keys)
                if found:
                    return found
        elif isinstance(data, list):
            for item in data:
                found = self._find_by_keys(item, keys)
                if found:
                    return found
        return None

    def _find_email(self, data):
        if self.email_field:
            value = self._resolve_path(data, self.email_field)
            if value:
                return str(value)
        value = self._find_by_keys(data, self.EMAIL_KEYS)
        if value and "@" in value:
            return value
        if isinstance(data, str) and "@" in data:
            match = re.search(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", data)
            if match:
                return match.group(0)
        return None

    def _find_token(self, data):
        if self.token_field:
            value = self._resolve_path(data, self.token_field)
            if value is not None:
                return str(value)
        return self._find_by_keys(data, self.TOKEN_KEYS)

    def _find_code(self, data):
        if self.code_field:
            value = self._resolve_path(data, self.code_field)
            if value:
                code = re.search(r"\b(\d{4,8})\b", str(value))
                if code:
                    return code.group(1)

        direct = self._find_by_keys(data, self.CODE_KEYS)
        if direct:
            code = re.search(r"\b(\d{4,8})\b", str(direct))
            if code:
                return code.group(1)

        if isinstance(data, str):
            match = re.search(r"\b(\d{6})\b", data)
            return match.group(1) if match else None

        for _, value in self._walk_values(data):
            if isinstance(value, str):
                match = re.search(r"\b(\d{6})\b", value)
                if match:
                    return match.group(1)
        return None

    def _request(self, url: str, headers: dict = None, body=None):
        if not url:
            raise ValueError("未配置邮箱 API URL")

        headers = headers or {}
        if body is None:
            resp = self.session.get(url, headers=headers, timeout=self.timeout)
        else:
            resp = self.session.post(url, headers=headers, json=body, timeout=self.timeout)

        resp.raise_for_status()
        content_type = resp.headers.get("Content-Type", "")
        if "json" in content_type.lower():
            return resp.json()

        text = resp.text.strip()
        if not text:
            return {}
        try:
            return json.loads(text)
        except Exception:
            return text

    def create_temp_email(self):
        """创建邮箱"""
        if not self.create_url:
            raise ValueError("未配置 email_api_create_url")

        context = {
            "email": self.current_email or "",
            "token": self.current_token or "",
            "mail_token": self.current_token or "",
        }
        headers = self._render_data(self._load_json_template(self.headers_json) or {}, context)
        body = self._render_data(self._load_json_template(self.create_body_json), context)
        url = self._render_string(self.create_url, context)
        data = self._request(url, headers=headers, body=body)

        email = self._find_email(data)
        token = self._find_token(data)
        if not email:
            raise ValueError("邮箱创建接口返回中未找到 email 字段")

        self.current_email = email
        self.current_token = token
        self._log(f"获取邮箱成功: {email}")
        return email, token

    def fetch_emails(self, email=None):
        """兼容接口，占位返回"""
        return []

    def extract_verification_code(self, content):
        """兼容接口：从文本中提取验证码"""
        if not content:
            return None
        match = re.search(r"\b(\d{6})\b", str(content))
        return match.group(1) if match else None

    def wait_for_verification_code(self, email, timeout=60, exclude_codes=None):
        """轮询验证码接口"""
        if not self.code_url:
            raise ValueError("未配置 email_api_code_url")

        if exclude_codes is None:
            exclude_codes = set()

        all_exclude_codes = set(exclude_codes) | self._used_codes
        deadline = time.time() + timeout
        self._log(f"等待验证码: {email}")

        while time.time() < deadline:
            context = {
                "email": email or self.current_email or "",
                "token": self.current_token or "",
                "mail_token": self.current_token or "",
            }
            try:
                headers = self._render_data(self._load_json_template(self.headers_json) or {}, context)
                body = self._render_data(self._load_json_template(self.code_body_json), context)
                url = self._render_string(self.code_url, context)
                data = self._request(url, headers=headers, body=body)
                code = self._find_code(data)
                if code and code not in all_exclude_codes:
                    self._used_codes.add(code)
                    self._log(f"获取验证码成功: {code}")
                    return code
            except Exception as e:
                self._log(f"轮询验证码失败: {e}")

            time.sleep(5)

        self._log("等待验证码超时")
        return None


def init_http_api_mail_client(config):
    """初始化通用 HTTP API 邮箱客户端"""
    proxy = config.get("proxy", "")
    client = HttpApiMailClient(config=config, proxy=proxy)

    print("📧 正在初始化 HTTP API 邮箱客户端...")
    if not client.create_url:
        print("❌ 未配置 email_api_create_url")
        sys.exit(1)
    if not client.code_url:
        print("⚠️ 未配置 email_api_code_url，后续邮箱验证码步骤可能失败")
    print("✅ HTTP API 邮箱客户端准备就绪")
    return client
