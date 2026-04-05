"""
Capsolver 验证码解决模块
解决 Cloudflare Turnstile 和其他验证码
"""

import time
import requests


class CapsolverClient:
    """Capsolver API 客户端"""

    def __init__(self, api_key: str, proxy: str = ""):
        self.api_key = api_key
        self.proxy = proxy
        self.base_url = "https://api.capsolver.com"
        self.session = requests.Session()
        self.session.headers.update({
            "Content-Type": "application/json",
        })

    def _post(self, endpoint: str, data: dict) -> dict:
        """发送POST请求"""
        url = f"{self.base_url}/{endpoint}"
        payload = {"clientKey": self.api_key, **data}

        proxies = None
        if self.proxy:
            proxies = {"http": self.proxy, "https": self.proxy}

        response = self.session.post(url, json=payload, proxies=proxies, timeout=60)
        return response.json()

    def _get(self, endpoint: str, data: dict) -> dict:
        """发送GET请求"""
        url = f"{self.base_url}/{endpoint}"
        params = {"clientKey": self.api_key, **data}

        proxies = None
        if self.proxy:
            proxies = {"http": self.proxy, "https": self.proxy}

        response = self.session.get(url, params=params, proxies=proxies, timeout=60)
        return response.json()

    def solve_turnstile(self, website_url: str, website_key: str = None, action: str = None, cdata: str = None) -> str:
        """
        解决 Cloudflare Turnstile 验证码

        Args:
            website_url: 网站URL
            website_key: Turnstile sitekey (可选)
            action: 动作标识
            cdata: 自定义数据

        Returns:
            str: 解决方案token
        """
        task_data = {
            "type": "AntiTurnstileTaskProxyLess",
            "websiteURL": website_url,
            "metadata": {}
        }

        if website_key:
            task_data["websiteKey"] = website_key
        if action:
            task_data["metadata"]["action"] = action
        if cdata:
            task_data["metadata"]["cdata"] = cdata

        print(f"  [Capsolver] 提交Turnstile任务...")

        # 创建任务
        result = self._post("createTask", task_data)

        if result.get("errorCode"):
            print(f"  [Capsolver] 创建任务失败: {result.get('errorDescription', result['errorCode'])}")
            return None

        task_id = result.get("taskId")
        print(f"  [Capsolver] 任务ID: {task_id}")

        # 等待结果
        for i in range(30):
            time.sleep(2)
            response = self._get("getTaskResult", {"taskId": task_id})

            status = response.get("status")
            if status == "ready":
                solution = response.get("solution", {})
                token = solution.get("token") or solution.get("gRecaptchaResponse")
                print(f"  [Capsolver] ✅ 获取到Token")
                return token
            elif status == "failed":
                print(f"  [Capsolver] ❌ 解决失败: {response.get('errorDescription', 'Unknown')}")
                return None

            print(f"  [Capsolver] 等待解决... ({i+1}/30)")

        print(f"  [Capsolver] ⏰ 等待超时")
        return None

    def solve_recaptcha_v2(self, website_url: str, website_key: str) -> str:
        """
        解决 Google reCAPTCHA v2
        """
        task_data = {
            "type": "ReCaptchaV2TaskProxyLess",
            "websiteURL": website_url,
            "websiteKey": website_key,
        }

        print(f"  [Capsolver] 提交reCAPTCHA v2任务...")

        result = self._post("createTask", task_data)
        if result.get("errorCode"):
            print(f"  [Capsolver] 创建任务失败: {result.get('errorDescription', result['errorCode'])}")
            return None

        task_id = result.get("taskId")

        for i in range(60):
            time.sleep(2)
            response = self._get("getTaskResult", {"taskId": task_id})

            status = response.get("status")
            if status == "ready":
                token = response.get("solution", {}).get("gRecaptchaResponse")
                print(f"  [Capsolver] ✅ 获取到reCAPTCHA Token")
                return token
            elif status == "failed":
                print(f"  [Capsolver] ❌ 解决失败")
                return None

        return None

    def get_balance(self) -> float:
        """获取账户余额"""
        result = self._post("getBalance", {})
        if result.get("errorCode"):
            return None
        return result.get("balance", 0)


def init_capsolver_client(config: dict) -> CapsolverClient:
    """初始化Capsolver客户端"""
    api_key = config.get("capsolver_api_key", "").strip()
    if not api_key:
        raise ValueError("未配置 Capsolver API Key")

    proxy = config.get("proxy", "")
    print(f"🔐 正在初始化 Capsolver 客户端...")

    client = CapsolverClient(api_key=api_key, proxy=proxy)
    balance = client.get_balance()

    if balance is not None:
        print(f"✅ Capsolver 客户端就绪，余额: ${balance:.4f}")
    else:
        print(f"⚠️ Capsolver 客户端初始化失败")

    return client
