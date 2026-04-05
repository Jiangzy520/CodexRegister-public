"""
本地API邮箱客户端 - 用于读取 hot1000个.txt 中的邮箱验证码
"""

import time
import requests
import re
import hashlib
from typing import Tuple, Optional


class LocalApiMailClient:
    """
    使用本地刷新令牌读取邮箱验证码
    """
    
    def __init__(self, email_file: str = "hot1000个.txt", start_index: int = 101, 
                 token_cache_file: str = "token_cache.json"):
        """
        初始化客户端
        
        Args:
            email_file: 邮箱文件路径
            start_index: 从第几个邮箱开始 (1-based)
            token_cache_file: 令牌缓存文件
        """
        self.email_file = email_file
        self.start_index = start_index  # 1-based, 跳过前100个
        self.token_cache_file = token_cache_file
        self.current_email_index = start_index - 1  # 0-based index
        self.current_email = None
        self.current_tokens = None
        self.access_token = None
        
        self._load_emails()
    
    def _load_emails(self):
        """加载邮箱列表"""
        from pathlib import Path
        
        script_dir = Path(self.email_file).parent
        email_path = Path(self.email_file)
        if not email_path.is_absolute():
            email_path = script_dir / self.email_file
        
        self.emails = []
        with open(email_path, 'r', encoding='utf-8') as f:
            for i, line in enumerate(f):
                if i < self.start_index - 1:  # 跳过前100个 (0-based)
                    continue
                line = line.strip()
                if not line:
                    continue
                parts = line.split('----')
                if len(parts) >= 4:
                    self.emails.append({
                        'email': parts[0].strip(),
                        'password': parts[1].strip(),
                        'client_id': parts[2].strip(),
                        'refresh_token': parts[3].strip(),
                        'index': i + 1,
                    })
        
        print(f"[LocalApiMail] 加载了 {len(self.emails)} 个邮箱 (从第{self.start_index}个开始)")
    
    def _refresh_access_token(self, client_id: str, refresh_token: str) -> Optional[str]:
        """刷新访问令牌"""
        try:
            token_url = "https://login.microsoftonline.com/consumers/oauth2/v2.0/token"
            
            data = {
                'client_id': client_id,
                'grant_type': 'refresh_token',
                'refresh_token': refresh_token,
                'scope': 'https://graph.microsoft.com/.default'
            }
            
            response = requests.post(token_url, data=data, timeout=30)
            
            if response.status_code == 200:
                tokens = response.json()
                return tokens.get('access_token')
        except Exception as e:
            print(f"[LocalApiMail] 刷新令牌失败: {e}")
        
        return None
    
    def _get_next_email(self) -> bool:
        """获取下一个可用邮箱"""
        if self.current_email_index >= len(self.emails):
            print(f"[LocalApiMail] 邮箱已用完，共 {len(self.emails)} 个")
            return False
        
        email_info = self.emails[self.current_email_index]
        self.current_email = email_info['email']
        print(f"[LocalApiMail] 使用邮箱 {self.current_email_index + 1}/{len(self.emails)}: {email_info['email']}")
        
        # 刷新访问令牌
        self.access_token = self._refresh_access_token(
            email_info['client_id'],
            email_info['refresh_token']
        )
        
        if not self.access_token:
            print(f"[LocalApiMail] 邮箱 {self.current_email} 令牌刷新失败，跳过")
            self.current_email_index += 1
            return self._get_next_email()
        
        self.current_tokens = email_info
        self.current_email_index += 1  # 移动到下一个
        return True
    
    def create_temp_email(self) -> Tuple[str, str]:
        """
        创建临时邮箱 (实现接口兼容)
        
        Returns:
            Tuple[email, mail_token]
        """
        # 每次调用都获取新邮箱
        if not self._get_next_email():
            raise Exception("没有更多可用邮箱")
        
        # 返回邮箱地址和访问令牌
        return self.current_email, self.access_token
    
    def get_verification_code(self, timeout: int = 120, check_interval: int = 5) -> Optional[str]:
        """
        获取验证码
        
        Args:
            timeout: 超时时间(秒)
            check_interval: 检查间隔(秒)
        
        Returns:
            验证码字符串或None
        """
        if not self.access_token:
            print("[LocalApiMail] 未登录")
            return None
        
        start_time = time.time()
        last_count = 0
        
        headers = {
            'Authorization': f'Bearer {self.access_token}',
            'Content-Type': 'application/json'
        }
        
        print(f"[LocalApiMail] 等待验证码 (来自: {self.current_email[:20]}...)")
        
        while time.time() - start_time < timeout:
            try:
                # 获取邮件列表
                params = {
                    '$top': 10,
                    '$select': 'id,subject,from,receivedDateTime',
                    '$orderby': 'receivedDateTime desc',
                    '$filter': "subject eq 'Verify your email'"
                }
                
                response = requests.get(
                    'https://graph.microsoft.com/v1.0/me/messages',
                    headers=headers,
                    params=params,
                    timeout=10
                )
                
                if response.status_code == 200:
                    messages = response.json().get('value', [])
                    
                    if len(messages) > last_count:
                        last_count = len(messages)
                        print(f"[LocalApiMail] 检测到新邮件 ({last_count}封)")
                    
                    # 查找验证码邮件
                    for msg in messages:
                        if 'verify' in msg.get('subject', '').lower():
                            msg_id = msg['id']
                            
                            # 获取邮件内容
                            detail = requests.get(
                                f'https://graph.microsoft.com/v1.0/me/messages/{msg_id}',
                                headers=headers,
                                params={'$select': 'body,subject'},
                                timeout=10
                            )
                            
                            if detail.status_code == 200:
                                body = detail.json().get('body', {}).get('content', '')
                                
                                # 提取验证码 (6位数字)
                                code_match = re.search(r'\b(\d{6})\b', body)
                                if code_match:
                                    code = code_match.group(1)
                                    print(f"[LocalApiMail] ✅ 获取验证码: {code}")
                                    return code
                
                time.sleep(check_interval)
                
            except Exception as e:
                print(f"[LocalApiMail] 检查邮件异常: {e}")
                time.sleep(check_interval)
        
        print("[LocalApiMail] ⏰ 验证码获取超时")
        return None
    
    def get_verification_code_v2(self, timeout: int = 120, check_interval: int = 5,
                                  expected_sender: str = None) -> Optional[str]:
        """
        获取验证码V2 - 支持更多邮件类型
        
        Args:
            timeout: 超时时间
            check_interval: 检查间隔
            expected_sender: 期望的发件人域名
        
        Returns:
            验证码或None
        """
        if not self.access_token:
            return None
        
        start_time = time.time()
        
        headers = {
            'Authorization': f'Bearer {self.access_token}',
            'Content-Type': 'application/json'
        }
        
        print(f"[LocalApiMail] 等待验证码...")
        
        while time.time() - start_time < timeout:
            try:
                # 获取最近邮件 - 获取更多邮件
                params = {
                    '$top': 30,
                    '$select': 'id,subject,from,receivedDateTime',
                    '$orderby': 'receivedDateTime desc'
                }
                
                response = requests.get(
                    'https://graph.microsoft.com/v1.0/me/messages',
                    headers=headers,
                    params=params,
                    timeout=10
                )
                
                if response.status_code == 200:
                    messages = response.json().get('value', [])
                    
                    for msg in messages:
                        subject = msg.get('subject', '')
                        sender = msg.get('from', {}).get('emailAddress', {}).get('address', '')
                        
                        # 检查是否是ChatGPT验证邮件
                        is_chatgpt = 'openai.com' in sender.lower() or 'chatgpt' in subject.lower()
                        is_code = any(k in subject.lower() for k in ['code', 'verify', 'confirmation', '激活', '验证'])
                        
                        if is_chatgpt and is_code:
                            msg_id = msg['id']
                            
                            print(f"[LocalApiMail] 找到ChatGPT邮件: {subject}")
                            
                            # 获取邮件内容
                            detail = requests.get(
                                f'https://graph.microsoft.com/v1.0/me/messages/{msg_id}',
                                headers=headers,
                                params={'$select': 'body'},
                                timeout=10
                            )
                            
                            if detail.status_code == 200:
                                body = detail.json().get('body', {}).get('content', '')
                                
                                # 移除HTML标签
                                import re
                                text = re.sub(r'<[^>]+>', '', body)
                                text = text.replace('&nbsp;', ' ').replace('&lt;', '<').replace('&gt;', '>')
                                
                                # 提取6位验证码
                                code_match = re.search(r'\b(\d{6})\b', text)
                                if code_match:
                                    code = code_match.group(1)
                                    print(f"[LocalApiMail] ✅ 获取验证码: {code}")
                                    return code
                
                time.sleep(check_interval)
                
            except Exception as e:
                print(f"[LocalApiMail] 异常: {e}")
                time.sleep(check_interval)
        
        return None
    
    def move_to_next_email(self) -> bool:
        """移动到下一个邮箱"""
        self.current_email_index += 1
        if self.current_email_index >= len(self.emails):
            return False
        return self._get_next_email()
    
    def wait_for_verification_code(self, email: str, timeout: int = 120, check_interval: int = 5,
                                    exclude_codes: set = None) -> Optional[str]:
        """
        等待验证码邮件 (实现接口兼容)
        
        Args:
            email: 邮箱地址
            timeout: 超时时间(秒)
            check_interval: 检查间隔(秒)
            exclude_codes: 要排除的验证码集合
        
        Returns:
            验证码字符串或None
        """
        if exclude_codes is None:
            exclude_codes = set()
        
        if not self.access_token:
            print("[LocalApiMail] 未登录")
            return None
        
        start_time = time.time()
        
        headers = {
            'Authorization': f'Bearer {self.access_token}',
            'Content-Type': 'application/json'
        }
        
        print(f"[LocalApiMail] 等待验证码...")
        
        while time.time() - start_time < timeout:
            try:
                # 获取最近邮件 - 获取更多邮件
                params = {
                    '$top': 30,
                    '$select': 'id,subject,from,receivedDateTime',
                    '$orderby': 'receivedDateTime desc'
                }
                
                response = requests.get(
                    'https://graph.microsoft.com/v1.0/me/messages',
                    headers=headers,
                    params=params,
                    timeout=10
                )
                
                if response.status_code == 200:
                    messages = response.json().get('value', [])
                    
                    for msg in messages:
                        subject = msg.get('subject', '')
                        sender = msg.get('from', {}).get('emailAddress', {}).get('address', '')
                        
                        # 检查是否是ChatGPT验证邮件
                        is_chatgpt = 'openai.com' in sender.lower() or 'chatgpt' in subject.lower()
                        is_code = any(k in subject.lower() for k in ['code', 'verify', 'confirmation', '激活', '验证'])
                        
                        if is_chatgpt and is_code:
                            msg_id = msg['id']
                            
                            print(f"[LocalApiMail] 找到ChatGPT邮件: {subject}")
                            
                            # 获取邮件内容
                            detail = requests.get(
                                f'https://graph.microsoft.com/v1.0/me/messages/{msg_id}',
                                headers=headers,
                                params={'$select': 'body'},
                                timeout=10
                            )
                            
                            if detail.status_code == 200:
                                body = detail.json().get('body', {}).get('content', '')
                                
                                # 移除HTML标签
                                import re
                                text = re.sub(r'<[^>]+>', '', body)
                                text = text.replace('&nbsp;', ' ').replace('&lt;', '<').replace('&gt;', '>')
                                
                                # 提取6位验证码
                                code_match = re.search(r'\b(\d{6})\b', text)
                                if code_match:
                                    code = code_match.group(1)
                                    # 排除已尝试的验证码
                                    if code not in exclude_codes:
                                        print(f"[LocalApiMail] ✅ 获取验证码: {code}")
                                        return code
                                    else:
                                        print(f"[LocalApiMail] 跳过已尝试的验证码: {code}")
                
                time.sleep(check_interval)
                
            except Exception as e:
                print(f"[LocalApiMail] 异常: {e}")
                time.sleep(check_interval)
        
        print("[LocalApiMail] ⏰ 验证码获取超时")
        return None
    
    def get_remaining_count(self) -> int:
        """获取剩余可用邮箱数量"""
        return len(self.emails) - self.current_email_index
    
    @property
    def api_base(self) -> str:
        return "local_api"


def init_local_api_mail_client(config: dict) -> LocalApiMailClient:
    """初始化本地API邮箱客户端"""
    email_file = config.get('email_file', 'hot1000个.txt')
    start_index = config.get('email_start_index', 101)
    
    # 检查是否是完整路径
    from pathlib import Path
    email_path = Path(email_file)
    if not email_path.is_absolute():
        # 相对于工作目录
        email_path = Path.cwd() / email_file
    
    if not email_path.exists():
        raise FileNotFoundError(f"邮箱文件不存在: {email_path}")
    
    return LocalApiMailClient(
        email_file=str(email_path),
        start_index=start_index
    )
