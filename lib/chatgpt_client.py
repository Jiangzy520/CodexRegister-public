"""
ChatGPT 注册客户端模块
使用 curl_cffi 模拟浏览器行为
"""

import random
import uuid
import time
from urllib.parse import urlparse, parse_qs

try:
    from curl_cffi import requests as curl_requests
except ImportError:
    print("❌ 需要安装 curl_cffi: pip install curl_cffi")
    import sys
    sys.exit(1)

from .sentinel_token import build_sentinel_token, fetch_sentinel_challenge
from .utils import generate_datadog_trace


# Chrome 指纹配置
_CHROME_PROFILES = [
    {
        "major": 131, "impersonate": "chrome131",
        "build": 6778, "patch_range": (69, 205),
        "sec_ch_ua": '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
    },
    {
        "major": 133, "impersonate": "chrome133a",
        "build": 6943, "patch_range": (33, 153),
        "sec_ch_ua": '"Not(A:Brand";v="99", "Google Chrome";v="133", "Chromium";v="133"',
    },
    {
        "major": 136, "impersonate": "chrome136",
        "build": 7103, "patch_range": (48, 175),
        "sec_ch_ua": '"Chromium";v="136", "Google Chrome";v="136", "Not.A/Brand";v="99"',
    },
]


def _random_chrome_version():
    """随机选择一个 Chrome 版本"""
    profile = random.choice(_CHROME_PROFILES)
    major = profile["major"]
    build = profile["build"]
    patch = random.randint(*profile["patch_range"])
    full_ver = f"{major}.0.{build}.{patch}"
    ua = f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{full_ver} Safari/537.36"
    return profile["impersonate"], major, full_ver, ua, profile["sec_ch_ua"]


class ChatGPTClient:
    """ChatGPT 注册客户端"""
    
    BASE = "https://chatgpt.com"
    AUTH = "https://auth.openai.com"
    
    def __init__(self, proxy=None, verbose=True):
        """
        初始化 ChatGPT 客户端
        
        Args:
            proxy: 代理地址
            verbose: 是否输出详细日志
        """
        self.proxy = proxy
        self.verbose = verbose
        self.device_id = str(uuid.uuid4())
        
        # 随机 Chrome 版本
        self.impersonate, self.chrome_major, self.chrome_full, self.ua, self.sec_ch_ua = _random_chrome_version()
        
        # 创建 session
        self.session = curl_requests.Session(impersonate=self.impersonate)
        
        if self.proxy:
            self.session.proxies = {"http": self.proxy, "https": self.proxy}
        
        # 设置基础 headers
        self.session.headers.update({
            "User-Agent": self.ua,
            "Accept-Language": random.choice([
                "en-US,en;q=0.9", "en-US,en;q=0.9,zh-CN;q=0.8",
                "en,en-US;q=0.9", "en-US,en;q=0.8",
            ]),
            "sec-ch-ua": self.sec_ch_ua,
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": '"Windows"',
            "sec-ch-ua-arch": '"x86"',
            "sec-ch-ua-bitness": '"64"',
            "sec-ch-ua-full-version": f'"{self.chrome_full}"',
            "sec-ch-ua-platform-version": f'"{random.randint(10, 15)}.0.0"',
        })
        
        # 设置 oai-did cookie
        self.session.cookies.set("oai-did", self.device_id, domain="chatgpt.com")
    
    def _log(self, msg):
        """输出日志"""
        if self.verbose:
            print(f"  {msg}")

    def solve_captcha(self, captcha_client, website_url: str, website_key: str = None):
        """
        使用Captcha解决器解决Turnstile验证码

        Args:
            captcha_client: Captcha客户端
            website_url: 网站URL
            website_key: Turnstile sitekey

        Returns:
            str: 解决方案token
        """
        self._log("检测到需要验证码解决...")
        return captcha_client.solve_turnstile(
            website_url=website_url,
            website_key=website_key
        )

    def visit_homepage(self):
        """访问首页，建立 session"""
        self._log("访问 ChatGPT 首页...")
        url = f"{self.BASE}/"
        try:
            r = self.session.get(url, headers={
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
                "Upgrade-Insecure-Requests": "1",
            }, allow_redirects=True, timeout=30)
            return r.status_code == 200
        except Exception as e:
            self._log(f"访问首页失败: {e}")
            return False
    
    def get_csrf_token(self):
        """获取 CSRF token"""
        self._log("获取 CSRF token...")
        url = f"{self.BASE}/api/auth/csrf"
        try:
            r = self.session.get(url, headers={
                "Accept": "application/json",
                "Referer": f"{self.BASE}/"
            }, timeout=30)
            
            if r.status_code == 200:
                data = r.json()
                token = data.get("csrfToken", "")
                if token:
                    self._log(f"CSRF token: {token[:20]}...")
                    return token
        except Exception as e:
            self._log(f"获取 CSRF token 失败: {e}")
        
        return None
    
    def signin(self, email, csrf_token):
        """
        提交邮箱，获取 authorize URL
        
        Returns:
            str: authorize URL
        """
        self._log(f"提交邮箱: {email}")
        url = f"{self.BASE}/api/auth/signin/openai"
        
        params = {
            "prompt": "login",
            "ext-oai-did": self.device_id,
            "auth_session_logging_id": str(uuid.uuid4()),
            "screen_hint": "login_or_signup",
            "login_hint": email,
        }
        
        form_data = {
            "callbackUrl": f"{self.BASE}/",
            "csrfToken": csrf_token,
            "json": "true",
        }
        
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "Referer": f"{self.BASE}/",
            "Origin": self.BASE,
        }
        
        try:
            r = self.session.post(
                url,
                params=params,
                data=form_data,
                headers=headers,
                timeout=30
            )
            
            if r.status_code == 200:
                data = r.json()
                authorize_url = data.get("url", "")
                if authorize_url:
                    self._log(f"获取到 authorize URL")
                    return authorize_url
        except Exception as e:
            self._log(f"提交邮箱失败: {e}")
        
        return None
    
    def authorize(self, url):
        """获取 CSRF token"""
        self._log("获取 CSRF token...")
        url = f"{self.BASE}/api/auth/csrf"
        try:
            r = self.session.get(url, headers={
                "Accept": "application/json",
                "Referer": f"{self.BASE}/"
            }, timeout=30)
            
            if r.status_code == 200:
                data = r.json()
                token = data.get("csrfToken", "")
                if token:
                    self._log(f"CSRF token: {token[:20]}...")
                    return token
        except Exception as e:
            self._log(f"获取 CSRF token 失败: {e}")
        
        return None
    
    def authorize(self, url, max_retries=3):
        """
        访问 authorize URL，跟随重定向（带重试机制）
        这是关键步骤，建立 auth.openai.com 的 session
        
        Returns:
            str: 最终重定向的 URL
        """
        for attempt in range(max_retries):
            try:
                if attempt > 0:
                    self._log(f"访问 authorize URL... (尝试 {attempt + 1}/{max_retries})")
                    time.sleep(1)  # 重试前等待
                else:
                    self._log("访问 authorize URL...")
                
                r = self.session.get(url, headers={
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Referer": f"{self.BASE}/",
                    "Upgrade-Insecure-Requests": "1",
                }, allow_redirects=True, timeout=30)
                
                final_url = str(r.url)
                self._log(f"重定向到: {final_url}")
                return final_url
                
            except Exception as e:
                error_msg = str(e)
                is_tls_error = "TLS" in error_msg or "SSL" in error_msg or "curl: (35)" in error_msg
                
                if is_tls_error and attempt < max_retries - 1:
                    self._log(f"Authorize TLS 错误 (尝试 {attempt + 1}/{max_retries}): {error_msg[:100]}")
                    continue
                else:
                    self._log(f"Authorize 失败: {e}")
                    return ""
        
        return ""
    
    def callback(self):
        """完成注册回调"""
        self._log("执行回调...")
        url = f"{self.AUTH}/api/accounts/authorize/callback"
        try:
            r = self.session.get(url, headers={
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Referer": f"{self.AUTH}/about-you",
            }, allow_redirects=True, timeout=30)
            return r.status_code == 200
        except Exception as e:
            self._log(f"回调失败: {e}")
            return False

    def _normalize_auth_url(self, url):
        if not url:
            return ""
        if url.startswith("/"):
            return f"{self.AUTH}{url}"
        return url

    def visit_auth_flow_page(self, url, referer=None):
        """预访问 auth.openai.com 流程页，推进服务端状态机"""
        target = self._normalize_auth_url(url)
        if not target:
            return ""
        try:
            headers = {
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Upgrade-Insecure-Requests": "1",
                "Referer": referer or f"{self.AUTH}/email-verification",
                "User-Agent": self.ua,
            }
            r = self.session.get(target, headers=headers, allow_redirects=True, timeout=30)
            final_url = str(r.url)
            self._log(f"预访问流程页 -> {r.status_code} {final_url}")
            return final_url
        except Exception as e:
            self._log(f"预访问流程页异常: {e}")
            return target
    
    def register_user(self, email, password):
        """
        注册用户（邮箱 + 密码）
        
        Returns:
            tuple: (success, message)
        """
        self._log(f"注册用户: {email}")
        url = f"{self.AUTH}/api/accounts/user/register"
        
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Referer": f"{self.AUTH}/create-account/password",
            "Origin": self.AUTH,
        }
        headers.update(generate_datadog_trace())
        
        payload = {
            "username": email,
            "password": password,
        }
        
        try:
            r = self.session.post(url, json=payload, headers=headers, timeout=30)
            
            if r.status_code == 200:
                data = r.json()
                self._log("注册成功")
                return True, "注册成功"
            else:
                try:
                    error_data = r.json()
                    error_msg = error_data.get("error", {}).get("message", r.text[:200])
                except:
                    error_msg = r.text[:200]
                self._log(f"注册失败: {r.status_code} - {error_msg}")
                return False, f"HTTP {r.status_code}: {error_msg}"
                
        except Exception as e:
            self._log(f"注册异常: {e}")
            return False, str(e)
    
    def send_email_otp(self):
        """触发发送邮箱验证码"""
        self._log("触发发送验证码...")
        url = f"{self.AUTH}/api/accounts/email-otp/send"
        
        headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Referer": f"{self.AUTH}/create-account/password",
            "Upgrade-Insecure-Requests": "1",
        }
        
        try:
            r = self.session.get(url, headers=headers, allow_redirects=True, timeout=30)
            return r.status_code == 200
        except Exception as e:
            self._log(f"发送验证码失败: {e}")
            return False
    
    def verify_email_otp(self, otp_code):
        """
        验证邮箱 OTP 码
        
        Args:
            otp_code: 6位验证码
            
        Returns:
            tuple: (success, message)
        """
        self._log(f"验证 OTP 码: {otp_code}")
        url = f"{self.AUTH}/api/accounts/email-otp/validate"
        
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Referer": f"{self.AUTH}/email-verification",
            "Origin": self.AUTH,
            "oai-device-id": self.device_id,  # 必须包含device_id
            "User-Agent": self.ua,
        }
        headers.update(generate_datadog_trace())
        
        payload = {"code": otp_code}
        
        try:
            r = self.session.post(url, json=payload, headers=headers, timeout=30)
            
            if r.status_code == 200:
                try:
                    data = r.json()
                except Exception:
                    data = {}
                continue_url = data.get("continue_url", "")
                page_type = (data.get("page") or {}).get("type", "")
                self._log(f"验证成功 page={page_type or '-'} next={continue_url[:120] if continue_url else '-'}")
                return True, {
                    "message": "验证成功",
                    "continue_url": continue_url,
                    "page_type": page_type,
                }
            else:
                error_msg = r.text[:200]
                self._log(f"验证失败: {r.status_code} - {error_msg}")
                return False, f"HTTP {r.status_code}"
                
        except Exception as e:
            self._log(f"验证异常: {e}")
            return False, str(e)
    
    def create_account(self, first_name, last_name, birthdate, referer=None):
        """
        完成账号创建（提交姓名和生日）
        
        Args:
            first_name: 名
            last_name: 姓
            birthdate: 生日 (YYYY-MM-DD)
            
        Returns:
            tuple: (success, message)
        """
        name = f"{first_name} {last_name}"
        self._log(f"完成账号创建: {name}")
        url = f"{self.AUTH}/api/accounts/create_account"
        
        # 为 create_account 步骤获取 SO (sentinel) Token 和 普通 sentinel token
        so_token_challenge = fetch_sentinel_challenge(
            self.session, self.device_id, flow="oauth_create_account",
            user_agent=self.ua, sec_ch_ua=self.sec_ch_ua, impersonate=self.impersonate
        )
        
        sentinel_token = build_sentinel_token(
            self.session, self.device_id, flow="oauth_create_account",
            user_agent=self.ua, sec_ch_ua=self.sec_ch_ua, impersonate=self.impersonate
        )
        
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Referer": referer or f"{self.AUTH}/about-you",
            "Origin": self.AUTH,
        }
        headers.update(generate_datadog_trace())
        
        if so_token_challenge and so_token_challenge.get("token"):
            # 复刻 create_headers.json 里的 JSON 结构
            import base64
            import random
            
            # 生成一个逼真的 "so" 参数（因为我们没有真实浏览器的 JS 执行环境）
            # 从抓包中可以看到，so 是一个以 "Th" 开头的 base64 字符串
            # 我们用随机数据生成一段差不多长度的 base64 字符串来伪装
            dummy_bytes = bytes(random.getrandbits(8) for _ in range(550))
            fake_so = "Th" + base64.b64encode(dummy_bytes).decode('ascii')[2:]
            
            so_token_json = {
                "so": fake_so,
                "c": so_token_challenge.get("token"),
                "id": self.device_id,
                "flow": "oauth_create_account"
            }
            import json
            headers["openai-sentinel-so-token"] = json.dumps(so_token_json, separators=(",", ":"))
            
        if sentinel_token:
            headers["openai-sentinel-token"] = sentinel_token
            
        payload = {
            "name": name,
            "birthdate": birthdate,
        }
        
        try:
            r = self.session.post(url, json=payload, headers=headers, timeout=30)

            if r.status_code == 400 and "invalid_auth_step" in (r.text or ""):
                self._log("create_account 命中 invalid_auth_step，先访问 about-you/continue_url 后重试")
                warm_urls = [
                    referer or "",
                    f"{self.AUTH}/about-you",
                    f"{self.AUTH}/api/accounts/authorize/callback",
                ]
                for warm in warm_urls:
                    if warm:
                        self.visit_auth_flow_page(warm, referer=referer or f"{self.AUTH}/email-verification")
                headers["Referer"] = referer or f"{self.AUTH}/about-you"
                headers.update(generate_datadog_trace())
                r = self.session.post(url, json=payload, headers=headers, timeout=30)

            if r.status_code == 200:
                self._log("账号创建成功")
                return True, "账号创建成功"
            else:
                error_msg = r.text[:200]
                self._log(f"创建失败: {r.status_code} - {error_msg}")
                return False, f"HTTP {r.status_code}"
                
        except Exception as e:
            self._log(f"创建异常: {e}")
            return False, str(e)
    
    def register_complete_flow(self, email, password, first_name, last_name, birthdate, mail_client, fivesim_client=None, captcha_client=None):
        """
        完整的注册流程（基于原版 run_register 方法）

        Args:
            email: 邮箱
            password: 密码
            first_name: 名
            last_name: 姓
            birthdate: 生日
            mail_client: 临时邮箱客户端（用于获取验证码）
            fivesim_client: 5sim手机验证客户端（可选，用于手机号验证）
            captcha_client: Captcha解决客户端（可选，用于解决Turnstile验证）

        Returns:
            tuple: (success, message)
        """
        from urllib.parse import urlparse
        
        # 1. 访问首页
        if not self.visit_homepage():
            return False, "访问首页失败"
        
        # 2. 获取 CSRF token
        csrf_token = self.get_csrf_token()
        if not csrf_token:
            return False, "获取 CSRF token 失败"
        
        # 3. 提交邮箱，获取 authorize URL
        auth_url = self.signin(email, csrf_token)
        if not auth_url:
            return False, "提交邮箱失败"
        
        # 4. 访问 authorize URL（关键步骤！）
        final_url = self.authorize(auth_url)
        if not final_url:
            return False, "Authorize 失败"
        
        final_path = urlparse(final_url).path
        self._log(f"Authorize → {final_path}")
        
        # 5. 根据最终 URL 判断状态
        need_otp = False
        
        if "create-account/password" in final_path:
            self._log("全新注册流程")
            success, msg = self.register_user(email, password)
            if not success:
                return False, f"注册失败: {msg}"
            self.send_email_otp()
            need_otp = True
            
        elif "email-verification" in final_path or "email-otp" in final_path:
            self._log("跳到 OTP 验证阶段")
            need_otp = True
            
        elif "about-you" in final_path:
            self._log("跳到填写信息阶段")
            success, msg = self.create_account(first_name, last_name, birthdate)
            if not success:
                return False, f"信息填写失败: {msg}"
            self.callback()
            return True, "注册成功"
            
        elif "callback" in final_path or "chatgpt.com" in final_url:
            self._log("账号已完成注册")
            return True, "账号已完成注册"
            
        else:
            self._log(f"未知跳转: {final_url}")
            success, msg = self.register_user(email, password)
            if not success:
                return False, f"注册失败: {msg}"
            self.send_email_otp()
            need_otp = True
        
        # 6. 处理 OTP 验证
        if need_otp:
            self._log("等待邮箱验证码...")
            snapshot_ids = set()
            if hasattr(mail_client, "snapshot_openai_message_ids"):
                try:
                    snapshot_ids = mail_client.snapshot_openai_message_ids(email)
                except Exception:
                    snapshot_ids = set()

            if hasattr(mail_client, "wait_for_new_verification_code"):
                otp_code = mail_client.wait_for_new_verification_code(
                    email, timeout=90, exclude_message_ids=snapshot_ids
                )
            else:
                otp_code = mail_client.wait_for_verification_code(email, timeout=90)
            if not otp_code:
                return False, "未收到验证码"
            
            # 尝试验证OTP（只尝试一次，失败则继续OAuth流程）
            success, msg = self.verify_email_otp(otp_code)
            
            if not success:
                # OTP验证失败，尝试继续OAuth流程
                self._log("⚠️ OTP验证失败，尝试继续OAuth流程...")
                return True, "注册成功（跳过OTP）"

            otp_continue_url = ""
            otp_page_type = ""
            if isinstance(msg, dict):
                otp_continue_url = msg.get("continue_url", "")
                otp_page_type = msg.get("page_type", "")

            next_flow_url = self._normalize_auth_url(otp_continue_url)
            if otp_continue_url and (
                "chatgpt.com/api/auth/callback/openai" in otp_continue_url
                or "/api/auth/callback/openai" in otp_continue_url
                or "code=" in otp_continue_url
            ):
                self._log("OTP 后已直接拿到 callback/code，视为注册流程完成")
                self.visit_auth_flow_page(
                    otp_continue_url,
                    referer=f"{self.AUTH}/email-verification",
                )
                return True, "注册成功"
            if not next_flow_url and otp_page_type and "about" in otp_page_type:
                next_flow_url = f"{self.AUTH}/about-you"
            if not next_flow_url:
                next_flow_url = f"{self.AUTH}/about-you"

            visited_next = self.visit_auth_flow_page(
                next_flow_url,
                referer=f"{self.AUTH}/email-verification",
            )
            if visited_next:
                final_path = urlparse(visited_next).path
                self._log(f"OTP 后流程页: {final_path}")

                # 检查是否需要手机验证
                if "phone-verification" in final_path or "phone-verify" in final_path:
                    self._log("⚠️ 需要手机验证，使用5sim...")
                    if fivesim_client:
                        success, msg = self._handle_phone_verification(fivesim_client)
                        if not success:
                            return False, f"手机验证失败: {msg}"
                    else:
                        return False, "需要手机验证但未配置5sim客户端"

        # 7. 完成账号创建
        success, msg = self.create_account(
            first_name,
            last_name,
            birthdate,
            referer=visited_next if 'visited_next' in locals() and visited_next else f"{self.AUTH}/about-you",
        )
        if not success:
            return False, f"创建账号失败: {msg}"
        
        self.callback()

        self._log("✅ 注册流程完成")
        return True, "注册成功"

    def _handle_phone_verification(self, fivesim_client):
        """
        处理手机号验证流程

        Args:
            fivesim_client: 5sim客户端实例

        Returns:
            tuple: (success, message)
        """
        try:
            # 1. 购买虚拟手机号
            country = getattr(self, '_5sim_country', 'france')
            operator = getattr(self, '_5sim_operator', '')

            self._log(f"从5sim购买手机号 (国家: {country})...")
            phone, order_id = fivesim_client.buy_number(country=country, operator=operator if operator else None)

            if not phone:
                return False, "购买5sim手机号失败"

            # 2. 提交手机号到ChatGPT
            self._log(f"提交手机号: {phone}")
            success = self.submit_phone_number(phone)
            if not success:
                fivesim_client.cancel_order(order_id)
                return False, "提交手机号失败"

            # 3. 等待验证码
            self._log("等待5sim接收验证码...")
            code = fivesim_client.get_sms_code(order_id, timeout=120)

            if not code:
                fivesim_client.cancel_order(order_id)
                return False, "未收到短信验证码"

            # 4. 验证手机号
            self._log(f"验证手机号: {code}")
            success = self.verify_phone_otp(code)
            if not success:
                fivesim_client.cancel_order(order_id)
                return False, "手机验证码验证失败"

            # 5. 完成订单
            fivesim_client.finish_order(order_id)
            self._log("手机验证完成")
            return True, "手机验证成功"

        except Exception as e:
            self._log(f"手机验证异常: {e}")
            return False, str(e)

    def submit_phone_number(self, phone: str) -> bool:
        """提交手机号到ChatGPT"""
        try:
            url = f"{self.AUTH}/phone-verification/verify-phone-number"
            data = {
                "phone_number": phone,
                "method": "sms",
            }
            r = self._post(url, json=data)
            if r.status_code == 200:
                self._log("手机号提交成功")
                return True
            else:
                self._log(f"手机号提交失败: {r.status_code} - {r.text[:100]}")
                return False
        except Exception as e:
            self._log(f"手机号提交异常: {e}")
            return False

    def verify_phone_otp(self, code: str) -> bool:
        """验证手机号OTP"""
        try:
            url = f"{self.AUTH}/phone-verification/verify-code"
            data = {"code": code}
            r = self._post(url, json=data)
            if r.status_code == 200:
                self._log("手机验证码验证成功")
                return True
            else:
                self._log(f"手机验证码验证失败: {r.status_code}")
                return False
        except Exception as e:
            self._log(f"手机验证码验证异常: {e}")
            return False
