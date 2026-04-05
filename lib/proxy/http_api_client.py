"""
通用 HTTP API 代理客户端

适用场景：
1. 客户已有自己的代理接口
2. 客户希望通过网页填写任意代理 API URL

约定：
- 接口返回可以是：
  1) 完整代理 URL，例如 socks5://user:pass@host:port
  2) 纯文本 host:port:user:pass
  3) JSON 中的 proxy / proxy_url / host+port+username+password
- URL 与 JSON 请求体支持占位符：
  {country} {protocol}
"""

import json
import re

import requests


class _SafeFormatDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"


class HttpApiProxyClient:
    """通用 HTTP API 代理客户端"""

    PROXY_KEYS = {"proxy", "proxy_url", "url", "proxyUrl"}

    def __init__(self, config=None, proxy=""):
        self.config = config or {}
        self.proxy = proxy
        self.api_url = str(self.config.get("proxy_api_url", "") or "").strip()
        self.headers_json = str(self.config.get("proxy_api_headers_json", "") or "").strip()
        self.body_json = str(self.config.get("proxy_api_body_json", "") or "").strip()
        self.result_field = str(self.config.get("proxy_api_result_field", "") or "").strip()
        self.timeout = int(self.config.get("proxy_api_timeout", 20) or 20)
        self.session = requests.Session()
        if proxy:
            self.session.proxies = {"http": proxy, "https": proxy}

    def _log(self, msg):
        print(f"[HttpApiProxy] {msg}")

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

    def _request(self, url: str, headers: dict = None, body=None):
        if not url:
            raise ValueError("未配置 proxy_api_url")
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

    def _find_proxy_value(self, data):
        if self.result_field:
            value = self._resolve_path(data, self.result_field)
            if value:
                return str(value)

        if isinstance(data, str):
            return data.strip()

        if isinstance(data, dict):
            for key, value in data.items():
                if key in self.PROXY_KEYS and value:
                    return str(value)

            host = data.get("host") or data.get("ip")
            port = data.get("port")
            username = data.get("username") or data.get("user")
            password = data.get("password") or data.get("pass")
            if host and port:
                if username or password:
                    return f"{host}:{port}:{username or ''}:{password or ''}"
                return f"{host}:{port}"

            for value in data.values():
                found = self._find_proxy_value(value)
                if found:
                    return found

        if isinstance(data, list):
            for item in data:
                found = self._find_proxy_value(item)
                if found:
                    return found

        return None

    def _normalize_proxy(self, raw_proxy: str, protocol: str = "http") -> str:
        raw_proxy = str(raw_proxy or "").strip()
        if not raw_proxy:
            return ""
        if raw_proxy.startswith(("http://", "https://", "socks5://", "socks4://")):
            return raw_proxy

        if re.match(r"^[^:@/]+:\d+:[^:@/]+:[^:@/]+$", raw_proxy):
            host, port, username, password = raw_proxy.split(":", 3)
            return f"{protocol}://{username}:{password}@{host}:{port}"

        if re.match(r"^[^:@/]+:\d+$", raw_proxy):
            return f"{protocol}://{raw_proxy}"

        return raw_proxy

    def get_next_proxy(self, country="US", protocol="http"):
        """获取下一个代理"""
        context = {
            "country": country,
            "protocol": protocol,
        }
        headers = self._render_data(self._load_json_template(self.headers_json) or {}, context)
        body = self._render_data(self._load_json_template(self.body_json), context)
        url = self._render_string(self.api_url, context)
        data = self._request(url, headers=headers, body=body)
        raw_proxy = self._find_proxy_value(data)
        if not raw_proxy:
            raise ValueError("代理 API 返回中未找到可用代理")
        proxy = self._normalize_proxy(raw_proxy, protocol=protocol)
        self._log(f"获取代理成功: {proxy[:80]}")
        return proxy


def init_http_api_proxy(config):
    """初始化通用 HTTP API 代理客户端"""
    proxy = config.get("proxy", "")
    client = HttpApiProxyClient(config=config, proxy=proxy)
    print("🌐 正在初始化 HTTP API 代理客户端...")
    if not client.api_url:
        raise ValueError("未配置 proxy_api_url")
    print("✅ HTTP API 代理客户端准备就绪")
    return client


def get_next_proxy(http_proxy_client: HttpApiProxyClient, country="US", protocol="http"):
    """兼容风格导出"""
    return http_proxy_client.get_next_proxy(country=country, protocol=protocol)
