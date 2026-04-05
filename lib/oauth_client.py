"""
OAuth 客户端模块 - 处理 Codex OAuth 登录流程
"""

import time
import secrets
import json
import base64
import gzip
import zlib
from urllib.parse import urlparse, parse_qs

try:
    from curl_cffi import requests as curl_requests
except ImportError:
    import requests as curl_requests

from .utils import generate_pkce, generate_datadog_trace
from .sentinel_token import build_sentinel_token

OAUTH_ISSUER = "https://auth.openai.com"
OAUTH_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
OAUTH_REDIRECT_URI = "http://localhost:1455/auth/callback"


class OAuthClient:
    """OAuth 客户端 - 用于获取 Access Token 和 Refresh Token"""
    
    def __init__(self, config, proxy=None, verbose=True):
        """
        初始化 OAuth 客户端
        
        Args:
            config: 配置字典
            proxy: 代理地址
            verbose: 是否输出详细日志
        """
        self.oauth_issuer = OAUTH_ISSUER
        self.oauth_client_id = OAUTH_CLIENT_ID
        self.oauth_redirect_uri = OAUTH_REDIRECT_URI
        self.proxy = proxy
        self.verbose = verbose
        
        # 创建 session
        self.session = curl_requests.Session()
        if self.proxy:
            self.session.proxies = {"http": self.proxy, "https": self.proxy}
    
    def _log(self, msg):
        """输出日志"""
        if self.verbose:
            print(f"  [OAuth] {msg}")

    def _normalize_oauth_url(self, url):
        """将相对 OAuth URL 归一化为绝对地址"""
        if not url:
            return ""
        if url.startswith("/"):
            return f"{self.oauth_issuer}{url}"
        return url

    def _visit_oauth_page(self, url, referer=None, user_agent=None, impersonate=None):
        """访问 OAuth 流程页以推进服务端状态机"""
        target_url = self._normalize_oauth_url(url)
        if not target_url:
            return ""

        headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Upgrade-Insecure-Requests": "1",
            "User-Agent": user_agent or "Mozilla/5.0",
        }
        if referer:
            headers["Referer"] = referer

        try:
            kwargs = {"headers": headers, "allow_redirects": True, "timeout": 30}
            if impersonate:
                kwargs["impersonate"] = impersonate

            r = self.session.get(target_url, **kwargs)
            final_url = str(r.url)
            self._log(f"预访问流程页 -> {r.status_code} {final_url[:100]}")
            return final_url
        except Exception as e:
            self._log(f"预访问流程页异常: {e}")
            return target_url
    
    def login_and_get_tokens(self, email, password, device_id, user_agent=None, sec_ch_ua=None, impersonate=None, mail_client=None):
        """
        完整的 OAuth 登录流程，获取 tokens
        
        Args:
            email: 邮箱
            password: 密码
            device_id: 设备 ID
            user_agent: User-Agent
            sec_ch_ua: sec-ch-ua header
            impersonate: curl_cffi impersonate 参数
            mail_client: 邮件客户端（用于提供 OTP，如果需要）
            
        Returns:
            dict: tokens 字典，包含 access_token, refresh_token, id_token
        """
        self._log("开始 OAuth 登录流程...")
        
        # 1. 生成 PKCE 参数
        code_verifier, code_challenge = generate_pkce()
        state = secrets.token_urlsafe(32)
        
        # 2. Bootstrap OAuth session - 确保获取 login_session cookie
        self._log("步骤1: Bootstrap OAuth session...")
        authorize_params = {
            "response_type": "code",
            "client_id": self.oauth_client_id,
            "redirect_uri": self.oauth_redirect_uri,
            "scope": "openid profile email offline_access",
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "state": state,
        }
        
        authorize_url = f"{self.oauth_issuer}/oauth/authorize"
        
        # 确保 oai-did cookie 在两个域上都设置
        self.session.cookies.set("oai-did", device_id, domain=".auth.openai.com")
        self.session.cookies.set("oai-did", device_id, domain="auth.openai.com")
        
        # 第一次尝试：GET /oauth/authorize
        has_login_session = False
        authorize_final_url = ""
        
        try:
            headers = {
                "User-Agent": user_agent or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
                "Upgrade-Insecure-Requests": "1",
                "Referer": "https://chatgpt.com/",
            }
            
            kwargs = {"params": authorize_params, "headers": headers, "allow_redirects": True, "timeout": 30}
            if impersonate:
                kwargs["impersonate"] = impersonate
            
            r = self.session.get(authorize_url, **kwargs)
            authorize_final_url = str(r.url)
            redirects = len(getattr(r, "history", []) or [])
            
            self._log(f"/oauth/authorize -> {r.status_code}, redirects={redirects}")
            
            # 检查是否获取到 login_session cookie
            has_login_session = any(
                (cookie.name if hasattr(cookie, 'name') else str(cookie)) == "login_session"
                for cookie in self.session.cookies
            )
            
            self._log(f"login_session: {'已获取' if has_login_session else '未获取'}")
            
        except Exception as e:
            self._log(f"/oauth/authorize 异常: {e}")

        # 优先尝试：如果注册阶段留下了已登录 session，直接从 authorize/bootstrap 里提取 code
        direct_code = None
        if authorize_final_url:
            direct_code = self._extract_code_from_url(authorize_final_url)
            if not direct_code:
                direct_code, _ = self._oauth_follow_for_code(
                    authorize_final_url,
                    referer="https://chatgpt.com/",
                    user_agent=user_agent,
                    impersonate=impersonate,
                    max_hops=10,
                )
            if direct_code:
                self._log(f"检测到已登录 session，直接获取到 authorization code: {direct_code[:20]}...")
                tokens = self._exchange_code_for_tokens(direct_code, code_verifier, user_agent, impersonate)
                if tokens:
                    self._log("✅ OAuth 登录成功（复用已注册 session）")
                    return tokens
                self._log("直接 code 换 token 失败，回退常规 OAuth 流程")
        
        # 如果没有获取到 login_session，尝试 oauth2/auth 入口
        if not has_login_session:
            self._log("未获取到 login_session，尝试 /api/oauth/oauth2/auth...")
            try:
                oauth2_url = f"{self.oauth_issuer}/api/oauth/oauth2/auth"
                kwargs = {"params": authorize_params, "headers": headers, "allow_redirects": True, "timeout": 30}
                if impersonate:
                    kwargs["impersonate"] = impersonate
                
                r2 = self.session.get(oauth2_url, **kwargs)
                authorize_final_url = str(r2.url)
                redirects2 = len(getattr(r2, "history", []) or [])
                
                self._log(f"/api/oauth/oauth2/auth -> {r2.status_code}, redirects={redirects2}")
                
                has_login_session = any(
                    (cookie.name if hasattr(cookie, 'name') else str(cookie)) == "login_session"
                    for cookie in self.session.cookies
                )
                
                self._log(f"login_session(重试): {'已获取' if has_login_session else '未获取'}")
                
            except Exception as e:
                self._log(f"/api/oauth/oauth2/auth 异常: {e}")
        
        if not authorize_final_url:
            self._log("Bootstrap 失败")
            return None

        # 如果已有 auth 会话 cookie，优先直接走 consent/workspace 路径，绕过 log-in/password
        try:
            auth_session_cookie = (
                self.session.cookies.get("oai-client-auth-session", domain=".auth.openai.com")
                or self.session.cookies.get("oai-client-auth-session", domain="auth.openai.com")
            )
        except Exception:
            auth_session_cookie = None

        if auth_session_cookie:
            self._log("检测到 oai-client-auth-session，优先直走 consent/workspace")
            direct_consent_url = f"{self.oauth_issuer}/sign-in-with-chatgpt/codex/consent"
            direct_code = self._oauth_submit_workspace_and_org(
                direct_consent_url, device_id, user_agent, impersonate
            )
            if not direct_code:
                direct_code, _ = self._oauth_follow_for_code(
                    direct_consent_url,
                    referer="https://chatgpt.com/",
                    user_agent=user_agent,
                    impersonate=impersonate,
                    max_hops=12,
                )
            if direct_code:
                self._log(f"consent/workspace 直取到 authorization code: {direct_code[:20]}...")
                tokens = self._exchange_code_for_tokens(direct_code, code_verifier, user_agent, impersonate)
                if tokens:
                    self._log("✅ OAuth 登录成功（直走 consent/workspace）")
                    return tokens
                self._log("consent/workspace 直换 token 失败，继续回退常规流程")
        
        # 确定 continue_referer
        continue_referer = authorize_final_url if authorize_final_url.startswith(self.oauth_issuer) else f"{self.oauth_issuer}/log-in"
        
        # 3. 提交邮箱
        self._log("步骤2: POST /api/accounts/authorize/continue")
        sentinel_token = build_sentinel_token(
            self.session, device_id, flow="authorize_continue",
            user_agent=user_agent, sec_ch_ua=sec_ch_ua, impersonate=impersonate
        )
        
        if not sentinel_token:
            self._log("无法获取 sentinel token (authorize_continue)")
            return None
        
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Referer": continue_referer,
            "Origin": self.oauth_issuer,
            "oai-device-id": device_id,
            "openai-sentinel-token": sentinel_token,
            "User-Agent": user_agent or "Mozilla/5.0",
        }
        headers.update(generate_datadog_trace())
        
        payload = {
            "username": {"kind": "email", "value": email},
        }
        
        try:
            kwargs = {"json": payload, "headers": headers, "timeout": 30, "allow_redirects": False}
            if impersonate:
                kwargs["impersonate"] = impersonate
            
            r = self.session.post(
                f"{self.oauth_issuer}/api/accounts/authorize/continue",
                **kwargs
            )
            
            self._log(f"/authorize/continue -> {r.status_code}")
            
            # 如果是 400 且包含 invalid_auth_step，重新 bootstrap
            if r.status_code == 400 and "invalid_auth_step" in (r.text or ""):
                self._log("invalid_auth_step，重新 bootstrap...")
                # 重新执行 bootstrap
                try:
                    kwargs_retry = {"params": authorize_params, "headers": {"User-Agent": user_agent, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Referer": "https://chatgpt.com/"}, "allow_redirects": True, "timeout": 30}
                    if impersonate:
                        kwargs_retry["impersonate"] = impersonate
                    r_retry = self.session.get(authorize_url, **kwargs_retry)
                    authorize_final_url = str(r_retry.url)
                    continue_referer = authorize_final_url if authorize_final_url.startswith(self.oauth_issuer) else f"{self.oauth_issuer}/log-in"
                    
                    # 重新提交
                    headers["Referer"] = continue_referer
                    headers.update(generate_datadog_trace())
                    kwargs = {"json": payload, "headers": headers, "timeout": 30, "allow_redirects": False}
                    if impersonate:
                        kwargs["impersonate"] = impersonate
                    r = self.session.post(f"{self.oauth_issuer}/api/accounts/authorize/continue", **kwargs)
                    self._log(f"/authorize/continue(重试) -> {r.status_code}")
                except Exception as e:
                    self._log(f"重试异常: {e}")
            
            if r.status_code != 200:
                self._log(f"提交邮箱失败: {r.text[:180]}")
                return None
            
            data = r.json()
            continue_url = data.get("continue_url", "")
            page_type = data.get("page", {}).get("type", "")
            self._log(f"continue page={page_type or '-'} next={continue_url[:80] if continue_url else '-'}...")

            # 某些新注册会话在提交邮箱后直接进入邮箱 OTP / consent / callback，
            # 此时如果继续强行 POST /password/verify，容易触发 401/409 invalid_state。
            direct_code = self._extract_code_from_url(continue_url)
            if direct_code:
                self._log("authorize/continue 已直接返回 callback code，跳过后续验证")
                tokens = self._exchange_code_for_tokens(direct_code, code_verifier, user_agent, impersonate)
                if tokens:
                    self._log("✅ OAuth 登录成功（authorize/continue 直达 callback）")
                    return tokens

            need_oauth_otp = (
                page_type == "email_otp_verification"
                or "email-verification" in (continue_url or "")
                or "email-otp" in (continue_url or "")
            )
            if need_oauth_otp and mail_client:
                self._log("authorize/continue 已进入邮箱 OTP 验证，跳过 password/verify")
                return self._handle_otp_verification(
                    email, device_id, user_agent, sec_ch_ua,
                    impersonate, mail_client, code_verifier, continue_url, page_type
                )

            if (
                ("consent" in (continue_url or ""))
                or ("sign-in-with-chatgpt" in (continue_url or ""))
                or ("workspace" in (continue_url or ""))
                or ("organization" in (continue_url or ""))
                or ("consent" in (page_type or ""))
                or ("organization" in (page_type or ""))
            ):
                self._log("authorize/continue 已进入 consent/workspace，跳过 password/verify")
                code = None
                consent_url = continue_url
                if consent_url and consent_url.startswith("/"):
                    consent_url = f"{self.oauth_issuer}{consent_url}"
                if not consent_url:
                    consent_url = f"{self.oauth_issuer}/sign-in-with-chatgpt/codex/consent"
                code = self._oauth_submit_workspace_and_org(consent_url, device_id, user_agent, impersonate)
                if not code:
                    code, _ = self._oauth_follow_for_code(
                        consent_url,
                        referer=continue_referer,
                        user_agent=user_agent,
                        impersonate=impersonate,
                        max_hops=12,
                    )
                if code:
                    self._log(f"consent/workspace 获取到 authorization code: {code[:20]}...")
                    tokens = self._exchange_code_for_tokens(code, code_verifier, user_agent, impersonate)
                    if tokens:
                        self._log("✅ OAuth 登录成功（authorize/continue 直达 consent）")
                        return tokens

            password_page_url = self._normalize_oauth_url(continue_url)
            if password_page_url:
                visited_password_url = self._visit_oauth_page(
                    password_page_url,
                    referer=continue_referer,
                    user_agent=user_agent,
                    impersonate=impersonate,
                )
                if visited_password_url:
                    password_page_url = visited_password_url
            else:
                password_page_url = f"{self.oauth_issuer}/log-in/password"
            
        except Exception as e:
            self._log(f"提交邮箱异常: {e}")
            return None
        
        # 4. 提交密码
        self._log("步骤3: POST /api/accounts/password/verify")
        sentinel_pwd = build_sentinel_token(
            self.session, device_id, flow="password_verify",
            user_agent=user_agent, sec_ch_ua=sec_ch_ua, impersonate=impersonate
        )
        
        if not sentinel_pwd:
            self._log("无法获取 sentinel token (password_verify)")
            return None
        
        headers_verify = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Referer": password_page_url,
            "Origin": self.oauth_issuer,
            "oai-device-id": device_id,
            "openai-sentinel-token": sentinel_pwd,
            "User-Agent": user_agent or "Mozilla/5.0",
        }
        headers_verify.update(generate_datadog_trace())
        
        # 真实接口当前只接受顶层 password 字段；
        # username / origin_page_type / intent 放进去会分别触发
        # unknown_parameter 或 missing_required_parameter。
        payload_pwd = {"password": password}
        
        try:
            kwargs = {"json": payload_pwd, "headers": headers_verify, "timeout": 30, "allow_redirects": False}
            if impersonate:
                kwargs["impersonate"] = impersonate
            
            r = self.session.post(
                f"{self.oauth_issuer}/api/accounts/password/verify",
                **kwargs
            )
            
            self._log(f"/password/verify -> {r.status_code}")

            if r.status_code == 409 and "invalid_state" in (r.text or ""):
                self._log("password/verify 命中 invalid_state，重新访问密码页后重试一次")
                refreshed_password_url = self._visit_oauth_page(
                    password_page_url,
                    referer=continue_referer,
                    user_agent=user_agent,
                    impersonate=impersonate,
                )
                if refreshed_password_url:
                    password_page_url = refreshed_password_url
                    headers_verify["Referer"] = password_page_url
                    headers_verify.update(generate_datadog_trace())

                kwargs = {"json": payload_pwd, "headers": headers_verify, "timeout": 30, "allow_redirects": False}
                if impersonate:
                    kwargs["impersonate"] = impersonate

                r = self.session.post(
                    f"{self.oauth_issuer}/api/accounts/password/verify",
                    **kwargs
                )

                self._log(f"/password/verify(重试) -> {r.status_code}")

            if r.status_code in (401, 409):
                if r.status_code == 401 and mail_client is not None:
                    self._log("password/verify -> 401，尝试 passwordless/send-otp")
                    headers_pwdless = {
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                        "Referer": password_page_url,
                        "Origin": self.oauth_issuer,
                        "oai-device-id": device_id,
                        "User-Agent": user_agent or "Mozilla/5.0",
                    }
                    headers_pwdless.update(generate_datadog_trace())
                    try:
                        kwargs_pwdless = {
                            "headers": headers_pwdless,
                            "timeout": 30,
                            "allow_redirects": False,
                            "json": {},
                        }
                        if impersonate:
                            kwargs_pwdless["impersonate"] = impersonate
                        r_pwdless = self.session.post(
                            f"{self.oauth_issuer}/api/accounts/passwordless/send-otp",
                            **kwargs_pwdless,
                        )
                        self._log(f"/passwordless/send-otp -> {r_pwdless.status_code}")
                        if r_pwdless.status_code == 200:
                            try:
                                pwdless_data = r_pwdless.json()
                            except Exception:
                                pwdless_data = {}
                            pwdless_continue_url = pwdless_data.get("continue_url", "")
                            pwdless_page_type = (pwdless_data.get("page") or {}).get("type", "")
                            self._log(
                                f"passwordless page={pwdless_page_type or '-'} next={pwdless_continue_url[:80] if pwdless_continue_url else '-'}..."
                            )
                            if pwdless_page_type in ("email_otp_verification", "contact_verification"):
                                tokens = self._handle_otp_verification(
                                    email, device_id, user_agent, sec_ch_ua, impersonate,
                                    mail_client, code_verifier, pwdless_continue_url, pwdless_page_type
                                )
                                if tokens:
                                    self._log("✅ OAuth 登录成功（passwordless OTP）")
                                    return tokens
                    except Exception as e:
                        self._log(f"passwordless/send-otp 异常: {e}")

                self._log("password/verify 失败，尝试从现有 session 恢复 consent/workspace 流程")
                recovery_consent = f"{self.oauth_issuer}/sign-in-with-chatgpt/codex/consent"
                recovery_code = self._oauth_submit_workspace_and_org(
                    recovery_consent, device_id, user_agent, impersonate
                )
                if not recovery_code:
                    recovery_code, _ = self._oauth_follow_for_code(
                        recovery_consent,
                        referer=password_page_url,
                        user_agent=user_agent,
                        impersonate=impersonate,
                        max_hops=12,
                    )
                if recovery_code:
                    self._log(f"session 恢复成功，拿到 authorization code: {recovery_code[:20]}...")
                    tokens = self._exchange_code_for_tokens(recovery_code, code_verifier, user_agent, impersonate)
                    if tokens:
                        self._log("✅ OAuth 登录成功（password/verify 失败后 session 恢复）")
                        return tokens
            
            if r.status_code != 200:
                self._log(f"密码验证失败: {r.text[:180]}")
                return None
            
            verify_data = r.json()
            continue_url = verify_data.get("continue_url", "") or continue_url
            page_type = verify_data.get("page", {}).get("type", "") or page_type
            self._log(f"verify page={page_type or '-'} next={continue_url[:80] if continue_url else '-'}...")
            
            # 检查是否需要 OTP
            need_oauth_otp = (
                page_type == "email_otp_verification"
                or "email-verification" in (continue_url or "")
                or "email-otp" in (continue_url or "")
            )
            
            if need_oauth_otp and mail_client:
                self._log("检测到需要邮箱 OTP 验证")
                return self._handle_otp_verification(
                    email, device_id, user_agent, sec_ch_ua,
                    impersonate, mail_client, code_verifier, continue_url, page_type
                )
            
        except Exception as e:
            self._log(f"密码验证异常: {e}")
            return None
        
        # 5. 处理 consent 流程
        self._log("步骤4: 处理 consent 流程...")
        code = None
        consent_url = continue_url
        
        if consent_url and consent_url.startswith("/"):
            consent_url = f"{self.oauth_issuer}{consent_url}"
        
        if not consent_url and "consent" in page_type:
            consent_url = f"{self.oauth_issuer}/sign-in-with-chatgpt/codex/consent"
        
        # 先检查 URL 中是否已经包含 code
        if consent_url:
            code = self._extract_code_from_url(consent_url)
        
        # 跟随 continue_url
        if not code and consent_url:
            self._log("步骤5: 跟随 continue_url 提取 code")
            code, _ = self._oauth_follow_for_code(consent_url, referer=f"{self.oauth_issuer}/log-in/password", user_agent=user_agent, impersonate=impersonate)
        
        # 检查是否需要 workspace/org 选择
        consent_hint = (
            ("consent" in (consent_url or ""))
            or ("sign-in-with-chatgpt" in (consent_url or ""))
            or ("workspace" in (consent_url or ""))
            or ("organization" in (consent_url or ""))
            or ("consent" in page_type)
            or ("organization" in page_type)
        )
        
        if not code and consent_hint:
            if not consent_url:
                consent_url = f"{self.oauth_issuer}/sign-in-with-chatgpt/codex/consent"
            self._log("步骤6: 执行 workspace/org 选择")
            code = self._oauth_submit_workspace_and_org(consent_url, device_id, user_agent, impersonate)
        
        # 最后回退（带重试机制）
        if not code:
            fallback_consent = f"{self.oauth_issuer}/sign-in-with-chatgpt/codex/consent"
            
            # 尝试最多 3 次
            for retry in range(3):
                if retry > 0:
                    self._log(f"步骤6: 回退 consent 路径重试 (尝试 {retry + 1}/3)")
                    time.sleep(0.5)  # 短暂延迟
                else:
                    self._log("步骤6: 回退 consent 路径重试")
                
                code = self._oauth_submit_workspace_and_org(fallback_consent, device_id, user_agent, impersonate)
                if code:
                    break
                
                code, _ = self._oauth_follow_for_code(fallback_consent, referer=f"{self.oauth_issuer}/log-in/password", user_agent=user_agent, impersonate=impersonate)
                if code:
                    break
        
        if not code:
            self._log("未获取到 authorization code")
            return None
        
        self._log(f"获取到 authorization code: {code[:20]}...")
        
        # 6. 用 code 换取 tokens
        self._log("步骤7: POST /oauth/token")
        tokens = self._exchange_code_for_tokens(code, code_verifier, user_agent, impersonate)
        
        if tokens:
            self._log("✅ OAuth 登录成功")
            return tokens
        else:
            self._log("换取 tokens 失败")
            return None
    
    def _extract_code_from_url(self, url):
        """从 URL 中提取 code"""
        if not url or "code=" not in url:
            return None
        try:
            return parse_qs(urlparse(url).query).get("code", [None])[0]
        except Exception:
            return None
    
    def _oauth_follow_for_code(self, start_url, referer, user_agent, impersonate, max_hops=16):
        """跟随 URL 获取 authorization code（手动跟随重定向）"""
        import re
        
        # 先检查 URL 中是否已经包含 code
        if "code=" in start_url:
            code = self._extract_code_from_url(start_url)
            if code:
                return code, start_url
        
        headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Upgrade-Insecure-Requests": "1",
            "User-Agent": user_agent or "Mozilla/5.0",
        }
        if referer:
            headers["Referer"] = referer
        
        current_url = start_url
        last_url = start_url
        
        for hop in range(max_hops):
            try:
                kwargs = {"headers": headers, "allow_redirects": False, "timeout": 30}
                if impersonate:
                    kwargs["impersonate"] = impersonate
                
                r = self.session.get(current_url, **kwargs)
                last_url = str(r.url)
                self._log(f"follow[{hop+1}] {r.status_code} {last_url[:80]}")
                
            except Exception as e:
                # 从异常中提取 localhost URL
                maybe_localhost = re.search(r'(https?://localhost[^\s\'\"]+)', str(e))
                if maybe_localhost:
                    code = self._extract_code_from_url(maybe_localhost.group(1))
                    if code:
                        self._log(f"从 localhost 异常提取到 code")
                        return code, maybe_localhost.group(1)
                self._log(f"follow[{hop+1}] 异常: {str(e)[:100]}")
                return None, last_url
            
            # 检查当前 URL
            code = self._extract_code_from_url(last_url)
            if code:
                return code, last_url
            
            # 检查重定向
            if r.status_code in (301, 302, 303, 307, 308):
                location = r.headers.get("Location", "")
                if not location:
                    return None, last_url
                
                if location.startswith("/"):
                    location = f"{self.oauth_issuer}{location}"
                
                code = self._extract_code_from_url(location)
                if code:
                    return code, location
                
                current_url = location
                headers["Referer"] = last_url
            else:
                # 不是重定向，立即返回（原始代码的逻辑）
                return None, last_url
        
        return None, last_url
    
    def _oauth_submit_workspace_and_org(self, consent_url, device_id, user_agent, impersonate, max_retries=3):
        """提交 workspace 和 organization 选择（带重试）"""
        session_data = None
        
        # 尝试多次解码 cookie
        for attempt in range(max_retries):
            session_data = self._decode_oauth_session_cookie()
            if session_data:
                break
            
            if attempt < max_retries - 1:
                self._log(f"无法解码 oai-client-auth-session (尝试 {attempt + 1}/{max_retries})")
                time.sleep(0.3)  # 短暂延迟后重试
                
                # 重新访问 consent URL 以确保 cookie 被设置
                try:
                    headers = {
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                        "User-Agent": user_agent or "Mozilla/5.0",
                    }
                    kwargs = {"headers": headers, "allow_redirects": False, "timeout": 30}
                    if impersonate:
                        kwargs["impersonate"] = impersonate
                    self.session.get(consent_url, **kwargs)
                except Exception:
                    pass
            else:
                self._log("无法解码 oai-client-auth-session")
                return None
        
        workspaces = session_data.get("workspaces", [])
        if not workspaces:
            self._log("session 中没有 workspace 信息")
            return None
        
        workspace_id = (workspaces[0] or {}).get("id")
        if not workspace_id:
            self._log("workspace_id 为空")
            return None
        
        self._log(f"选择 workspace: {workspace_id}")
        
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": self.oauth_issuer,
            "Referer": consent_url,
            "User-Agent": user_agent or "Mozilla/5.0",
            "oai-device-id": device_id,
        }
        headers.update(generate_datadog_trace())
        
        try:
            kwargs = {
                "json": {"workspace_id": workspace_id},
                "headers": headers,
                "allow_redirects": False,
                "timeout": 30
            }
            if impersonate:
                kwargs["impersonate"] = impersonate
            
            r = self.session.post(
                f"{self.oauth_issuer}/api/accounts/workspace/select",
                **kwargs
            )
            
            self._log(f"workspace/select -> {r.status_code}")
            
            # 检查重定向
            if r.status_code in (301, 302, 303, 307, 308):
                location = r.headers.get("Location", "")
                if location.startswith("/"):
                    location = f"{self.oauth_issuer}{location}"
                if "code=" in location:
                    code = self._extract_code_from_url(location)
                    if code:
                        self._log("从 workspace/select 重定向获取到 code")
                        return code
            
            # 如果返回 200，检查响应中的 orgs
            if r.status_code == 200:
                try:
                    data = r.json()
                    orgs = data.get("data", {}).get("orgs", [])
                    continue_url = data.get("continue_url", "")
                    
                    if orgs:
                        org_id = (orgs[0] or {}).get("id")
                        projects = (orgs[0] or {}).get("projects", [])
                        project_id = (projects[0] or {}).get("id") if projects else None
                        
                        if org_id:
                            self._log(f"选择 organization: {org_id}")
                            
                            org_body = {"org_id": org_id}
                            if project_id:
                                org_body["project_id"] = project_id
                            
                            headers["Referer"] = continue_url if continue_url and continue_url.startswith("http") else consent_url
                            
                            kwargs = {
                                "json": org_body,
                                "headers": headers,
                                "allow_redirects": False,
                                "timeout": 30
                            }
                            if impersonate:
                                kwargs["impersonate"] = impersonate
                            
                            r_org = self.session.post(
                                f"{self.oauth_issuer}/api/accounts/organization/select",
                                **kwargs
                            )
                            
                            self._log(f"organization/select -> {r_org.status_code}")
                            
                            # 检查重定向
                            if r_org.status_code in (301, 302, 303, 307, 308):
                                location = r_org.headers.get("Location", "")
                                if location.startswith("/"):
                                    location = f"{self.oauth_issuer}{location}"
                                if "code=" in location:
                                    code = self._extract_code_from_url(location)
                                    if code:
                                        self._log("从 organization/select 重定向获取到 code")
                                        return code
                            
                            # 检查 continue_url
                            if r_org.status_code == 200:
                                try:
                                    org_data = r_org.json()
                                    org_continue_url = org_data.get("continue_url", "")
                                    org_page = org_data.get("page", {}).get("type", "")
                                    self._log(f"organization/select page={org_page or '-'} continue_url={org_continue_url[:80] if org_continue_url else 'None'}...")
                                    
                                    if org_continue_url:
                                        if org_continue_url.startswith("/"):
                                            org_continue_url = f"{self.oauth_issuer}{org_continue_url}"
                                        # 跟随 continue_url
                                        code, _ = self._oauth_follow_for_code(org_continue_url, headers["Referer"], user_agent, impersonate)
                                        if code:
                                            return code
                                except Exception as e:
                                    self._log(f"解析 organization/select 响应异常: {e}")
                    
                    # 如果有 continue_url，跟随它
                    if continue_url:
                        if continue_url.startswith("/"):
                            continue_url = f"{self.oauth_issuer}{continue_url}"
                        code, _ = self._oauth_follow_for_code(continue_url, headers["Referer"], user_agent, impersonate)
                        if code:
                            return code
                        
                except Exception as e:
                    self._log(f"处理 workspace/select 响应异常: {e}")
        
        except Exception as e:
            self._log(f"workspace/select 异常: {e}")
        
        return None
    
    def _decode_oauth_session_cookie(self):
        """解码 oai-client-auth-session cookie"""
        from urllib.parse import unquote

        def _with_padding(raw):
            return raw + ("=" * ((4 - len(raw) % 4) % 4))

        def _try_parse_json(raw_text):
            try:
                data = json.loads(raw_text)
                return data if isinstance(data, dict) else None
            except Exception:
                return None

        def _normalize_session_dict(data):
            if not isinstance(data, dict):
                return None
            if isinstance(data.get("client_auth_session"), dict):
                return data.get("client_auth_session")
            return data

        def _decode_candidates(raw_value):
            text = (raw_value or "").strip()
            if not text:
                return None

            candidates = []

            # 原始值、去引号值、URL decode 后的值都尝试一遍
            candidates.append(text)
            candidates.append(text.strip("\"'"))
            if text.startswith("s:"):
                candidates.append(text[2:])

            unquoted = unquote(text)
            if unquoted != text:
                candidates.append(unquoted)
                candidates.append(unquoted.strip("\"'"))
                if unquoted.startswith("s:"):
                    candidates.append(unquoted[2:])

            # 如果像 JWT / JWE，尝试分段 base64 解码
            for seed in list(candidates):
                if seed and seed.count(".") >= 1:
                    for part in seed.split("."):
                        if part:
                            candidates.append(part)

            seen = set()
            for candidate in candidates:
                if not candidate or candidate in seen:
                    continue
                seen.add(candidate)

                # 1. 直接就是 JSON
                parsed = _normalize_session_dict(_try_parse_json(candidate))
                if parsed:
                    return parsed

                # 2/3. 标准/URL-safe base64 + 可选 zlib/gzip
                for decoder in (base64.b64decode, base64.urlsafe_b64decode):
                    try:
                        blob = decoder(_with_padding(candidate))
                    except Exception:
                        continue

                    for raw in (blob,):
                        try:
                            parsed = _normalize_session_dict(_try_parse_json(raw.decode("utf-8")))
                            if parsed:
                                return parsed
                        except Exception:
                            pass

                        for decomp in (zlib.decompress, gzip.decompress):
                            try:
                                inflated = decomp(raw).decode("utf-8")
                                parsed = _normalize_session_dict(_try_parse_json(inflated))
                                if parsed:
                                    return parsed
                            except Exception:
                                pass

            return None

        def _iter_cookie_triplets():
            cookie_store = getattr(self.session, "cookies", None)
            if cookie_store is None:
                return

            try:
                for name, value in cookie_store.items():
                    yield "", str(name or ""), str(value or "")
            except Exception:
                pass

            jar = getattr(cookie_store, "jar", None)
            if jar is not None:
                try:
                    for cookie in jar:
                        yield (
                            getattr(cookie, "domain", "") or "",
                            getattr(cookie, "name", "") or str(cookie),
                            getattr(cookie, "value", "") or "",
                        )
                except Exception:
                    pass
        
        try:
            found_cookie = False
            preview_logged = False
            for domain, name, value in _iter_cookie_triplets():
                try:
                    if name == "oai-client-auth-session":
                        found_cookie = True
                        if value:
                            if not preview_logged:
                                self._log(f"oai-client-auth-session@{domain or '-'} len={len(value)} preview={value[:120]}")
                                preview_logged = True
                            data = _decode_candidates(value)
                            if data:
                                return data
                except Exception:
                    continue
            if not found_cookie:
                self._log("cookie 中未找到 oai-client-auth-session")
            else:
                self._log("oai-client-auth-session 存在，但无法按已知格式解码")
        except Exception:
            pass

        # 回退：直接读 dump 接口，至少拿到 client_auth_session 本体
        try:
            headers = {
                "Accept": "application/json",
                "User-Agent": "Mozilla/5.0",
                "Referer": f"{self.oauth_issuer}/sign-in-with-chatgpt/codex/consent",
                "Origin": self.oauth_issuer,
            }
            r = self.session.get(
                f"{self.oauth_issuer}/api/accounts/client_auth_session_dump",
                headers=headers,
                timeout=30,
            )
            if r.status_code == 200:
                raw = r.json()
                parsed = _normalize_session_dict(raw)
                if parsed:
                    checksum = raw.get("checksum") if isinstance(raw, dict) else None
                    if checksum:
                        try:
                            self._log(f"client_auth_session_dump checksum={base64.b64decode(_with_padding(checksum)).decode('utf-8', errors='ignore')}")
                        except Exception:
                            pass
                    return parsed
        except Exception as e:
            self._log(f"client_auth_session_dump 回退异常: {e}")
        
        return None
    
    def _exchange_code_for_tokens(self, code, code_verifier, user_agent, impersonate):
        """用 authorization code 换取 tokens"""
        url = f"{self.oauth_issuer}/oauth/token"
        
        payload = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.oauth_redirect_uri,
            "client_id": self.oauth_client_id,
            "code_verifier": code_verifier,
        }
        
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": user_agent or "Mozilla/5.0",
        }
        
        try:
            kwargs = {"data": payload, "headers": headers, "timeout": 60}
            if impersonate:
                kwargs["impersonate"] = impersonate
            
            r = self.session.post(url, **kwargs)
            
            if r.status_code == 200:
                return r.json()
            else:
                self._log(f"换取 tokens 失败: {r.status_code} - {r.text[:200]}")
                
        except Exception as e:
            self._log(f"换取 tokens 异常: {e}")
        
        return None

    def probe_chatgpt_session_context(self, email, device_id, user_agent=None, impersonate=None):
        """提取当前成功注册号的 ChatGPT session 现场"""
        headers = {
            "Accept": "application/json",
            "User-Agent": user_agent or "Mozilla/5.0",
            "Referer": "https://chatgpt.com/",
            "Origin": "https://chatgpt.com",
        }

        result = {
            "email": email,
            "device_id": device_id,
            "captured_at": int(time.time()),
            "cookies": [],
            "chatgpt_auth_session": None,
            "accounts_check": None,
            "client_auth_session_dump": None,
            "codex_consent_follow": None,
            "errors": [],
        }

        try:
            cookies = []
            try:
                for name, value in self.session.cookies.items():
                    cookies.append({
                        "domain": "",
                        "name": str(name or ""),
                        "value": str(value or ""),
                    })
            except Exception:
                pass

            jar = getattr(self.session.cookies, "jar", None)
            if jar is not None:
                try:
                    for cookie in jar:
                        cookies.append({
                            "domain": getattr(cookie, "domain", "") or "",
                            "name": getattr(cookie, "name", "") or str(cookie),
                            "value": getattr(cookie, "value", "") or "",
                        })
                except Exception:
                    pass

            dedup = {}
            for item in cookies:
                key = (item.get("domain", ""), item.get("name", ""))
                if key not in dedup or item.get("value"):
                    dedup[key] = item
            result["cookies"] = list(dedup.values())
        except Exception as e:
            result["errors"].append(f"cookies: {e}")

        def _get_json(url, headers_override=None):
            try:
                kwargs = {
                    "headers": headers_override or headers,
                    "timeout": 30,
                    "allow_redirects": True,
                }
                if impersonate:
                    kwargs["impersonate"] = impersonate
                r = self.session.get(url, **kwargs)
                body_text = r.text[:4000] if hasattr(r, "text") else ""
                try:
                    body_json = r.json()
                except Exception:
                    body_json = None
                return {
                    "url": str(r.url),
                    "status_code": r.status_code,
                    "headers": dict(r.headers),
                    "json": body_json,
                    "text": body_text,
                }
            except Exception as e:
                result["errors"].append(f"{url}: {e}")
                return None

        result["chatgpt_auth_session"] = _get_json("https://chatgpt.com/api/auth/session")

        bearer = None
        try:
            bearer = (((result.get("chatgpt_auth_session") or {}).get("json") or {}).get("accessToken"))
        except Exception:
            bearer = None

        check_headers = dict(headers)
        if bearer:
            check_headers["Authorization"] = f"Bearer {bearer}"
            result["access_token_preview"] = f"{bearer[:24]}..." if len(bearer) > 24 else bearer

        result["accounts_check"] = _get_json(
            "https://chatgpt.com/backend-api/accounts/check/v4-2023-04-27",
            check_headers,
        )

        # 访问 Codex consent，看看是否能把 auth 会话升级出 workspaces
        try:
            consent_headers = {
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "User-Agent": user_agent or "Mozilla/5.0",
                "Referer": "https://chatgpt.com/",
            }
            kwargs = {
                "headers": consent_headers,
                "timeout": 30,
                "allow_redirects": True,
            }
            if impersonate:
                kwargs["impersonate"] = impersonate
            r = self.session.get(f"{self.oauth_issuer}/sign-in-with-chatgpt/codex/consent", **kwargs)
            result["codex_consent_follow"] = {
                "url": str(r.url),
                "status_code": r.status_code,
                "history": [str(x.url) for x in getattr(r, "history", []) or []],
                "text": (r.text[:2000] if hasattr(r, "text") else ""),
            }
        except Exception as e:
            result["errors"].append(f"codex_consent_follow: {e}")

        result["client_auth_session_dump"] = _get_json(
            f"{self.oauth_issuer}/api/accounts/client_auth_session_dump",
            {
                "Accept": "application/json",
                "User-Agent": user_agent or "Mozilla/5.0",
                "Referer": f"{self.oauth_issuer}/sign-in-with-chatgpt/codex/consent",
                "Origin": self.oauth_issuer,
            },
        )

        # 尝试从 dump 里直接提取 workspace/org 线索
        dump_json = ((result.get("client_auth_session_dump") or {}).get("json") or {})
        if isinstance(dump_json, dict):
            session_obj = dump_json.get("client_auth_session") if isinstance(dump_json.get("client_auth_session"), dict) else dump_json
            summary = {}
            for key in ("app_name_enum", "openai_client_id", "email_verification_mode", "workspaces", "organizations", "projects"):
                if key in session_obj:
                    summary[key] = session_obj.get(key)
            if "checksum" in dump_json:
                summary["checksum"] = dump_json.get("checksum")
            result["client_auth_session_summary"] = summary

        return result
    
    def _handle_otp_verification(self, email, device_id, user_agent, sec_ch_ua, impersonate, mail_client, code_verifier, continue_url, page_type):
        """处理 OTP 验证流程"""
        self._log("步骤4: 检测到邮箱 OTP 验证")
        
        # 获取已使用的验证码（从 mail_client 的历史记录中）
        exclude_codes = getattr(mail_client, '_used_codes', set())
        
        headers_otp = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Referer": f"{self.oauth_issuer}/email-verification",
            "Origin": self.oauth_issuer,
            "oai-device-id": device_id,
            "User-Agent": user_agent or "Mozilla/5.0",
        }
        headers_otp.update(generate_datadog_trace())
        
        tried_codes = set(exclude_codes)
        otp_success = False
        otp_deadline = time.time() + 30
        snapshot_ids = set()
        if hasattr(mail_client, "snapshot_openai_message_ids"):
            try:
                snapshot_ids = mail_client.snapshot_openai_message_ids(email)
            except Exception:
                snapshot_ids = set()
        
        while time.time() < otp_deadline and not otp_success:
            remaining = max(1, int(otp_deadline - time.time()))
            if hasattr(mail_client, "wait_for_new_verification_code"):
                otp_code = mail_client.wait_for_new_verification_code(
                    email,
                    timeout=remaining,
                    exclude_codes=tried_codes,
                    exclude_message_ids=snapshot_ids,
                )
            else:
                otp_code = mail_client.wait_for_verification_code(
                    email,
                    timeout=remaining,
                    exclude_codes=tried_codes,
                )

            if not otp_code:
                self._log("OTP 获取失败或已取消")
                break

            tried_codes.add(otp_code)
            self._log(f"尝试 OTP: {otp_code}")

            try:
                kwargs = {
                    "json": {"code": otp_code},
                    "headers": headers_otp,
                    "timeout": 30,
                    "allow_redirects": False
                }
                if impersonate:
                    kwargs["impersonate"] = impersonate

                resp_otp = self.session.post(
                    f"{self.oauth_issuer}/api/accounts/email-otp/validate",
                    **kwargs
                )
            except Exception as e:
                self._log(f"email-otp/validate 异常: {e}")
                continue

            self._log(f"/email-otp/validate -> {resp_otp.status_code}")

            if resp_otp.status_code != 200:
                self._log(f"OTP 无效，继续尝试下一条: {resp_otp.text[:160]}")
                continue

            try:
                otp_data = resp_otp.json()
            except Exception:
                self._log("email-otp/validate 响应解析失败")
                continue

            continue_url = otp_data.get("continue_url", "") or continue_url
            page_type = otp_data.get("page", {}).get("type", "") or page_type
            self._log(f"OTP 验证通过 page={page_type or '-'} next={continue_url[:80] if continue_url else '-'}...")
            otp_success = True

            if not hasattr(mail_client, '_used_codes'):
                mail_client._used_codes = set()
            mail_client._used_codes.add(otp_code)
        
        if not otp_success:
            self._log(f"OAuth 阶段 OTP 验证失败，已尝试 {len(tried_codes)} 个验证码")
            return None
        
        # OTP 验证成功后，继续 consent 流程
        code = None
        consent_url = continue_url
        
        if consent_url and consent_url.startswith("/"):
            consent_url = f"{self.oauth_issuer}{consent_url}"
        
        if not consent_url and "consent" in page_type:
            consent_url = f"{self.oauth_issuer}/sign-in-with-chatgpt/codex/consent"
        
        # 先检查 URL 中是否已经包含 code
        if consent_url:
            code = self._extract_code_from_url(consent_url)
        
        # 跟随 continue_url
        if not code and consent_url:
            self._log("步骤5: 跟随 continue_url 提取 code")
            code, _ = self._oauth_follow_for_code(consent_url, referer=f"{self.oauth_issuer}/email-verification", user_agent=user_agent, impersonate=impersonate)
        
        # 检查是否需要 workspace/org 选择
        consent_hint = (
            ("consent" in (consent_url or ""))
            or ("sign-in-with-chatgpt" in (consent_url or ""))
            or ("workspace" in (consent_url or ""))
            or ("organization" in (consent_url or ""))
            or ("consent" in page_type)
            or ("organization" in page_type)
        )
        
        if not code and consent_hint:
            if not consent_url:
                consent_url = f"{self.oauth_issuer}/sign-in-with-chatgpt/codex/consent"
            self._log("步骤6: 执行 workspace/org 选择")
            code = self._oauth_submit_workspace_and_org(consent_url, device_id, user_agent, impersonate)
        
        # 最后回退
        if not code:
            fallback_consent = f"{self.oauth_issuer}/sign-in-with-chatgpt/codex/consent"
            self._log("步骤6: 回退 consent 路径重试")
            code = self._oauth_submit_workspace_and_org(fallback_consent, device_id, user_agent, impersonate)
            if not code:
                code, _ = self._oauth_follow_for_code(fallback_consent, referer=f"{self.oauth_issuer}/email-verification", user_agent=user_agent, impersonate=impersonate)
        
        if not code:
            self._log("未获取到 authorization code")
            return None
        
        self._log(f"获取到 authorization code: {code[:20]}...")
        
        # 用 code 换取 tokens
        self._log("步骤7: POST /oauth/token")
        tokens = self._exchange_code_for_tokens(code, code_verifier, user_agent, impersonate)
        
        if tokens:
            self._log("✅ OAuth 登录成功")
            return tokens
        else:
            self._log("换取 tokens 失败")
            return None
