"""
5sim.net 手机验证码客户端
支持法国和印度尼西亚虚拟手机号
"""

import re
import time
import requests


class FiveSimClient:
    # 国家代码映射
    COUNTRY_CODES = {
        "france": "france",
        "fr": "france",
        "法国": "france",
        "indonesia": "indonesia",
        "id": "indonesia",
        "印度尼西亚": "indonesia",
    }

    # 5sim 产品ID (OpenAI/ChatGPT)
    PRODUCT_IDS = {
        "openai": 2593,  # OpenAI (ChatGPT)
        "chatgpt": 2593,
    }

    def __init__(self, api_token: str, proxy: str = ""):
        self.api_token = api_token
        self.proxy = proxy
        self.base_url = "https://5sim.net/v1"
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {api_token}",
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
        })
        if proxy:
            self.session.proxies = {"http": proxy, "https": proxy}
        self.session.verify = False  # 禁用SSL验证
        # 禁用自动重定向和设置更长的超时
        self.session.max_redirects = 5

        self._current_order_id = None
        self._current_phone = None

    def get_balance(self):
        """获取账户余额"""
        resp = self.session.get(f"{self.base_url}/user/profile")
        if resp.ok:
            data = resp.json()
            return data.get("balance", 0)
        return None

    def get_price(self, country: str, operator: str = None):
        """获取价格信息"""
        country_code = self.COUNTRY_CODES.get(country.lower(), country)
        url = f"{self.base_url}/prices?country={country_code}&product=openai"
        resp = self.session.get(url)
        if resp.ok:
            return resp.json()
        return None

    def buy_number(self, country: str, operator: str = None) -> tuple:
        """
        购买虚拟手机号
        返回: (phone, order_id) 或 (None, None)
        """
        country_code = self.COUNTRY_CODES.get(country.lower(), country)

        # 尝试购买
        if operator:
            url = f"{self.base_url}/user/buy/product/{country_code}/{operator}/openai"
        else:
            url = f"{self.base_url}/user/buy/product/{country_code}/any/openai"

        resp = self.session.post(url)
        if not resp.ok:
            print(f"  ❌ 购买号码失败: {resp.text[:200]}")
            return None, None

        data = resp.json()
        phone = data.get("phone")
        order_id = data.get("id")

        if phone and order_id:
            self._current_phone = phone
            self._current_order_id = order_id
            print(f"  ✅ 购买号码成功: {phone} (订单ID: {order_id})")
            return phone, order_id

        return None, None

    def get_sms_code(self, order_id: int = None, timeout: int = 120) -> str:
        """
        等待并获取短信验证码
        返回: 验证码字符串 或 None
        """
        order_id = order_id or self._current_order_id
        if not order_id:
            print("  ❌ 没有订单ID")
            return None

        start_time = time.time()
        interval = 5

        while time.time() - start_time < timeout:
            resp = self.session.get(f"{self.base_url}/user/check/{order_id}")
            if not resp.ok:
                time.sleep(interval)
                continue

            data = resp.json()
            status = data.get("status")  # RECEIVED, PENDING, TIMEOUT, CANCELLED

            if status == "RECEIVED":
                sms = data.get("sms", [])
                for msg in sms:
                    code = self._extract_code(msg.get("text", ""))
                    if code:
                        print(f"  ✅ 收到验证码: {code}")
                        return code
            elif status == "TIMEOUT" or status == "CANCELLED":
                print(f"  ❌ 订单已失效: {status}")
                return None

            elapsed = int(time.time() - start_time)
            print(f"  ⏳ 等待验证码... ({elapsed}s/{timeout}s)")
            time.sleep(interval)

        print("  ⏰ 等待验证码超时")
        return None

    def cancel_order(self, order_id: int = None):
        """取消订单"""
        order_id = order_id or self._current_order_id
        if order_id:
            resp = self.session.post(f"{self.base_url}/user/cancel/{order_id}")
            return resp.ok
        return False

    def finish_order(self, order_id: int = None):
        """完成订单(释放号码)"""
        order_id = order_id or self._current_order_id
        if order_id:
            resp = self.session.post(f"{self.base_url}/user/finish/{order_id}")
            return resp.ok
        return False

    @staticmethod
    def _extract_code(text: str) -> str:
        """从短信内容中提取验证码"""
        if not text:
            return None

        # 尝试多种验证码格式
        patterns = [
            r"(?:code|验证码|код)[:\s]*(\d{4,6})",
            r"(\d{6})",
        ]

        for pattern in patterns:
            matches = re.findall(pattern, text, re.IGNORECASE)
            for match in matches:
                if len(match) >= 4:
                    return match
        return None


def init_fivesim_client(config: dict):
    """初始化5sim客户端"""
    api_token = config.get("5sim_api_token", "").strip()
    if not api_token:
        raise ValueError("未配置 5sim API Token")

    proxy = config.get("proxy", "")
    print(f"📱 正在初始化 5sim 客户端...")

    client = FiveSimClient(api_token=api_token, proxy=proxy)
    balance = client.get_balance()

    if balance is not None:
        print(f"✅ 5sim 客户端就绪，余额: ${balance:.2f}")
    else:
        print(f"❌ 5sim 客户端初始化失败")

    return client
