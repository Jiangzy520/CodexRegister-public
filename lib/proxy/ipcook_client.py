"""
IPCook 动态代理管理模块
支持获取和轮换美国住宅代理IP
"""

import hashlib
import requests
import time
import re


class IPCookProxy:
    """IPCook 动态代理客户端"""

    # API配置
    API_BASE = "https://www.ipcook.com"

    # 国家代码映射
    COUNTRY_CODES = {
        "us": "US",
        "美国": "US",
        "france": "FR",
        "法国": "FR",
        "indonesia": "ID",
        "印度尼西亚": "ID",
        "india": "IN",
        "印度": "IN",
        "uk": "GB",
        "英国": "GB",
        "germany": "DE",
        "德国": "DE",
        "japan": "JP",
        "日本": "JP",
        "korea": "KR",
        "韩国": "KR",
        "singapore": "SG",
        "新加坡": "SG",
    }

    def __init__(self, api_token: str, access_id: int, sub_uid: str = "", proxy: str = ""):
        """
        初始化IPCook代理客户端

        Args:
            api_token: API Token (从用户信息API获取)
            access_id: 用户ID
            sub_uid: 子账户ID (可选，用于区分不同代理池)
            proxy: 当前使用的代理
        """
        self.api_token = api_token
        self.access_id = access_id
        self.sub_uid = sub_uid
        self.current_proxy = proxy
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        })

    def _generate_sign(self) -> str:
        """获取签名 (直接使用原始token，不是MD5)"""
        return self.api_token

    def get_balance(self) -> dict:
        """获取账户信息和余额"""
        url = f"{self.API_BASE}/api/user/info"
        try:
            # IPCook API使用token参数
            params = {"token": self.api_token}
            r = self.session.get(url, params=params, timeout=15)
            if r.ok:
                data = r.json()
                if data.get("code") == 0:
                    return data.get("data", {})
                else:
                    print(f"  [IPCook] API错误: {data.get('msg', 'Unknown')}")
        except Exception as e:
            print(f"  [IPCook] 获取余额失败: {e}")
        return None

    def get_proxy(self, country: str = "US", protocol: str = "http", quantity: int = 1,
                  session_duration: str = "24h", sticky: bool = True,
                  gateway: str = "geo.ipcook.com", port: int = 32345) -> list:
        """
        获取动态代理IP

        Args:
            country: 国家代码 (US, FR, ID等)
            protocol: 协议 (http, socks5)
            quantity: 获取数量
            session_duration: 会话时长 (1h, 6h, 12h, 24h)
            sticky: 是否保持IP不变
            gateway: 网关域名
            port: 网关端口

        Returns:
            list: 代理列表，格式: ["host:port:username:password", ...]
        """
        import requests

        country_code = self.COUNTRY_CODES.get(country.lower(), country.upper())

        url = f"{self.API_BASE}/api/dynamic/genips"
        params = {
            "auth": "pwd",
            "g": country_code,
            "protocol": protocol,
            "n": quantity,
            "sign": self._generate_sign(),
            "accessid": self.access_id,
            "r": "sticky" if sticky else "randomize",
            "i": session_duration,
            "f": 1,
            "sub_uid": self.sub_uid,
            "h": gateway,
            "p": port,
        }

        try:
            # 直接使用requests，不用Session
            r = requests.get(url, params=params, timeout=30)
            if r.ok:
                text = r.text.strip()
                # 检查是否是有效的代理格式
                if "session" in text:
                    lines = text.split("\n")
                    proxies = [line.strip() for line in lines if line.strip() and "session" in line]
                    return proxies
                else:
                    # 返回错误信息
                    print(f"  [IPCook] API错误: {text[:100]}")
                    return []
        except Exception as e:
            print(f"  [IPCook] 获取代理失败: {e}")

        return []

    def format_proxy(self, proxy_str: str, protocol: str = "http") -> str:
        """
        格式化代理字符串为标准格式

        Args:
            proxy_str: 原始代理字符串 (host:port:username:password)
            protocol: 协议

        Returns:
            str: 格式化后的代理URL
        """
        try:
            parts = proxy_str.split(":")
            if len(parts) >= 4:
                host, port, username, password = parts[0], parts[1], parts[2], parts[3]
                if protocol == "socks5":
                    return f"socks5://{username}:{password}@{host}:{port}"
                else:
                    return f"http://{username}:{password}@{host}:{port}"
        except Exception:
            pass
        return proxy_str

    def get_gateway(self) -> dict:
        """获取代理网关信息"""
        url = f"{self.API_BASE}/api/dynamic/gateways"
        try:
            r = self.session.get(url, timeout=10)
            if r.ok:
                data = r.json()
                if data.get("code") == 0:
                    return data.get("data", [{}])[0]
        except Exception as e:
            print(f"  [IPCook] 获取网关失败: {e}")
        return None

    def get_country_stock(self) -> dict:
        """获取各国代理库存"""
        url = f"{self.API_BASE}/api/dynamic/stock"
        try:
            r = self.session.get(url, params={"c": 1}, timeout=15)
            if r.ok:
                data = r.json()
                if data.get("code") == 0:
                    return data.get("data", {})
        except Exception as e:
            print(f"  [IPCook] 获取库存失败: {e}")
        return None


def init_ipcook_proxy(config: dict) -> IPCookProxy:
    """初始化IPCook代理客户端"""
    api_token = config.get("ipcook_token", "").strip()
    access_id = config.get("ipcook_access_id", 0)
    sub_uid = config.get("ipcook_sub_uid", "")

    if not api_token:
        raise ValueError("未配置 IPCook API Token")

    if not access_id:
        raise ValueError("未配置 IPCook Access ID")

    proxy = config.get("proxy", "")
    print(f"🌐 正在初始化 IPCook 代理客户端...")

    client = IPCookProxy(
        api_token=api_token,
        access_id=access_id,
        sub_uid=sub_uid,
        proxy=proxy
    )

    info = client.get_balance()
    if info:
        balance = info.get("balance", 0)
        token = info.get("token", "")[:20] if info.get("token") else ""
        print(f"✅ IPCook 客户端就绪")
        print(f"   账户余额: ${balance/100:.2f}")
        print(f"   API Token: {token}...")
    else:
        print(f"⚠️ IPCook 客户端初始化失败，可能需要检查Token")

    return client


def get_next_proxy(ipcook_client: IPCookProxy, country: str = "US",
                   protocol: str = "http") -> str:
    """
    获取下一个代理IP并格式化

    Args:
        ipcook_client: IPCook客户端
        country: 国家
        protocol: 协议

    Returns:
        str: 格式化后的代理URL
    """
    proxies = ipcook_client.get_proxy(country=country, protocol=protocol, quantity=1)
    if proxies:
        proxy_str = proxies[0]
        return ipcook_client.format_proxy(proxy_str, protocol)
    return None
