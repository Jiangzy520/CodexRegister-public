"""
51mail 令牌取件系统客户端

使用导出的 imail txt 账号列表，通过 51mail 面板接口收取 Outlook 邮件。
"""

import re
import sys
import time
import threading
from pathlib import Path
from email.utils import parsedate_to_datetime

import requests


class IMail51MailClient:
    def __init__(self, config=None, proxy=None):
        self.config = config or {}
        self.proxy = proxy
        self.api_base = str(self.config.get("imail_url", "https://ms.51mail.shop")).rstrip("/")
        self.panel_password = str(self.config.get("imail_password", "")).strip()
        self.accounts_file = str(self.config.get("imail_accounts_file", "")).strip()
        self.api_base_display = self.api_base
        self.api_base = self.api_base
        self._used_codes = set()
        self._used_message_ids = set()
        self._accounts = []
        self._idx = 0
        self._lock = threading.Lock()
        self.current_account = None

        proxies = {"http": proxy, "https": proxy} if proxy else None
        self.session = requests.Session()
        self.session.verify = False
        self.session.proxies.update(proxies or {})
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json",
            "Content-Type": "application/json",
        })

        self._load_accounts()
        self._login()
        self.api_base = self.api_base_display

    def _load_accounts(self):
        if not self.accounts_file:
            raise ValueError("未配置 imail_accounts_file")

        path = Path(self.accounts_file).expanduser()
        if not path.exists():
            raise FileNotFoundError(f"账号文件不存在: {path}")

        accounts = []
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line or "----" not in line:
                continue
            parts = line.split("----", 3)
            if len(parts) != 4:
                continue
            email, password, client_id, refresh_token = parts
            accounts.append({
                "email": email.strip(),
                "mail_password": password.strip(),
                "clientId": client_id.strip(),
                "refreshToken": refresh_token.strip(),
            })

        if not accounts:
            raise ValueError("账号文件中没有有效记录")

        self._accounts = accounts

    def _login(self):
        if not self.panel_password:
            raise ValueError("未配置 imail_password")

        r = self.session.post(
            f"{self.api_base}/api/auth/login",
            json={"password": self.panel_password},
            timeout=20,
        )
        data = r.json()
        if not r.ok or not data.get("success"):
            raise RuntimeError(f"51mail 登录失败: {data}")

    def _pick_account(self):
        with self._lock:
            account = self._accounts[self._idx % len(self._accounts)].copy()
            self._idx += 1
            self.current_account = account
            return account

    def create_temp_email(self):
        account = self._pick_account()
        print(f"  ✅ 使用 51mail 账号: {account['email']}")
        return account["email"], account["refreshToken"]

    def fetch_emails(self, email=None):
        account = self.current_account
        if not account:
            return []

        r = self.session.post(
            f"{self.api_base_display}/api/emails",
            json={
                "clientId": account["clientId"],
                "refreshToken": account["refreshToken"],
                "email": account["email"],
                "folder": "INBOX",
                "graphFolder": "inbox",
                "top": 20,
            },
            timeout=45,
        )
        data = r.json()
        if not r.ok or data.get("error"):
            print(f"  [!] 51mail 拉取邮件失败: {data.get('error') or r.text[:200]}")
            return []

        messages = data.get("messages") or []
        new_refresh = data.get("newRefreshToken")
        if new_refresh and new_refresh != account["refreshToken"]:
            account["refreshToken"] = new_refresh
            self.current_account = account

        result = []
        for msg in messages:
            msg_date = msg.get("date", "")
            result.append({
                "emailId": msg.get("id"),
                "subject": msg.get("subject", ""),
                "from": msg.get("from", {}) or {},
                "intro": msg.get("bodyPreview", ""),
                "content": msg.get("body", "") or msg.get("bodyPreview", ""),
                "text": msg.get("bodyPreview", ""),
                "date": msg_date,
            })
        result.sort(key=self._message_sort_key, reverse=True)
        return result

    def _message_sort_key(self, msg):
        raw = (msg or {}).get("date", "")
        if not raw:
            return 0.0
        try:
            return parsedate_to_datetime(raw).timestamp()
        except Exception:
            try:
                from datetime import datetime
                return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
            except Exception:
                return 0.0

    def _is_openai_message(self, msg):
        subject = str((msg or {}).get("subject", "")).lower()
        sender_data = (msg or {}).get("from") or {}
        sender = f"{sender_data.get('address', '')} {sender_data.get('name', '')}".lower()
        return (
            any(k in sender for k in ("openai", "chatgpt", "tm.openai.com"))
            or any(k in subject for k in ("openai", "chatgpt", "verification", "verify", "code"))
        )

    def snapshot_openai_message_ids(self, email=None):
        ids = {
            msg.get("emailId")
            for msg in self.fetch_emails(email)
            if msg.get("emailId") and self._is_openai_message(msg)
        }
        return ids

    def wait_for_new_verification_code(self, email, timeout=60, exclude_codes=None, exclude_message_ids=None):
        if exclude_codes is None:
            exclude_codes = set()
        if exclude_message_ids is None:
            exclude_message_ids = set()

        all_exclude_codes = set(exclude_codes) | self._used_codes
        all_exclude_ids = set(exclude_message_ids) | self._used_message_ids
        print(f"  ⏳ 通过 51mail 等待最新验证码 (最大 {timeout}s)...")
        start = time.time()

        while time.time() - start < timeout:
            messages = self.fetch_emails(email)
            for msg in messages:
                msg_id = msg.get("emailId")
                if not msg_id or msg_id in all_exclude_ids:
                    continue
                if not self._is_openai_message(msg):
                    continue

                subject = msg.get("subject", "")
                content = msg.get("content", "")
                code = self.extract_verification_code(content) or self.extract_verification_code(subject)
                if code:
                    if code in all_exclude_codes:
                        print(f"  ℹ️ 命中新邮件验证码（与历史重复）: {code} id={msg_id}")
                    else:
                        print(f"  ✅ 最新验证码: {code}")
                    self._used_codes.add(code)
                    self._used_message_ids.add(msg_id)
                    return code

                all_exclude_ids.add(msg_id)

            elapsed = time.time() - start
            time.sleep(3 if elapsed < 15 else 5)

        print("  ⏰ 等待最新验证码超时")
        return None

    def extract_verification_code(self, content):
        if not content:
            return None

        patterns = [
            r"Verification code:?\s*(\d{6})",
            r"code is\s*(\d{6})",
            r"代码为[:：]?\s*(\d{6})",
            r"验证码[:：]?\s*(\d{6})",
            r">\s*(\d{6})\s*<",
            r"(?<![#&])\b(\d{6})\b",
        ]

        for pattern in patterns:
            matches = re.findall(pattern, str(content), re.IGNORECASE)
            for code in matches:
                if code != "177010":
                    return code
        return None

    def wait_for_verification_code(self, email, timeout=60, exclude_codes=None):
        return self.wait_for_new_verification_code(
            email=email,
            timeout=timeout,
            exclude_codes=exclude_codes,
            exclude_message_ids=set(),
        )


def init_imail_51mail_client(config):
    proxy = config.get("proxy", "")
    print("📧 正在初始化 51mail 客户端...")
    try:
        client = IMail51MailClient(config=config, proxy=proxy)
        print(f"✅ 51mail 客户端准备就绪，共加载 {len(client._accounts)} 个邮箱")
        return client
    except Exception as e:
        print(f"❌ 51mail 客户端初始化失败: {e}")
        sys.exit(1)
