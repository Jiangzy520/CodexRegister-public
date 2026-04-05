"""
ChatGPT 批量自动注册工具 v3.0 - 混合模块化版本
使用 Mail.tm 临时邮箱，并发自动注册 ChatGPT 账号
"""

import os
import sys
import time
import threading
import argparse
import warnings
import json
import subprocess
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait

# 禁用 SSL 警告
warnings.filterwarnings('ignore', message='Unverified HTTPS request')

# 导入自定义模块
from lib.config import load_config, as_bool
from lib.mail.factory import init_mail_client
from lib.token_manager import TokenManager
from lib.chatgpt_client import ChatGPTClient
from lib.oauth_client import OAuthClient
from lib.utils import generate_random_password, generate_random_name, generate_random_birthday


ROTATE_LOCK = threading.Lock()
ROTATE_STARTED = 0
ROTATE_NODE_INDEX = -1
ROTATE_NODE_CACHE = []


def _clash_call(sock_path: str, method: str, path: str, body=None):
    cmd = ["curl", "--silent", "--show-error", "--unix-socket", sock_path]
    if method != "GET":
        cmd += ["-X", method]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "-d", json.dumps(body, ensure_ascii=False)]
    cmd.append(f"http://localhost{path}")
    out = subprocess.check_output(cmd, text=True)
    return json.loads(out)


def _get_rotate_nodes(config):
    raw = str(config.get("rotate_ip_nodes", "") or "").strip()
    if raw:
        return [x.strip() for x in raw.split(",") if x.strip()]
    sock = str(config.get("clash_unix_sock", "") or "").strip()
    selector = str(config.get("clash_selector", "") or "").strip()
    if not sock or not selector:
        return []
    try:
        data = _clash_call(sock, "GET", f"/proxies/{selector}")
        return [str(x).strip() for x in (data.get("all") or []) if str(x).strip()]
    except Exception as e:
        print(f"[rotate-ip] 获取节点列表失败: {e}")
        return []


def _fetch_next_dynamic_proxy(config, dynamic_proxy_client=None):
    """按当前配置获取下一个动态代理"""
    if not dynamic_proxy_client:
        return None

    protocol = config.get("proxy_protocol", "socks5")
    country = config.get("proxy_country", "US")
    mode = str(config.get("_dynamic_proxy_mode", "") or "").strip()

    if mode == "http_api":
        from lib.proxy.http_api_client import get_next_proxy as get_http_api_proxy
        return get_http_api_proxy(dynamic_proxy_client, country=country, protocol=protocol)

    if mode == "ipcook":
        from lib.proxy.ipcook_client import get_next_proxy as get_ipcook_proxy
        return get_ipcook_proxy(dynamic_proxy_client, country=country, protocol=protocol)

    return None


def _maybe_rotate_ip(config, tag: str, dynamic_proxy_client=None):
    global ROTATE_STARTED, ROTATE_NODE_INDEX, ROTATE_NODE_CACHE
    if not config.get("rotate_ip_enabled") and not config.get("enable_ipcook_proxy") and not config.get("enable_http_proxy_api"):
        return
    every = int(config.get("rotate_ip_every") or 0)
    if every <= 0:
        return
    with ROTATE_LOCK:
        ROTATE_STARTED += 1
        should_rotate = (ROTATE_STARTED == 1) or ((ROTATE_STARTED - 1) % every == 0)
        if not should_rotate:
            return

        # 动态代理 API / IPCook 轮换
        if (config.get("enable_http_proxy_api") or config.get("enable_ipcook_proxy")) and dynamic_proxy_client:
            new_proxy = _fetch_next_dynamic_proxy(config, dynamic_proxy_client)
            if new_proxy:
                config["proxy"] = new_proxy
                mode_name = "HTTP代理API" if config.get("_dynamic_proxy_mode") == "http_api" else "IPCook代理轮换"
                print(f"{tag} [{mode_name}] 获取新代理: {new_proxy[:60]}...")
            else:
                print(f"{tag} [动态代理] 获取代理失败，继续使用当前代理")
            return

        # Clash节点轮换
        if not ROTATE_NODE_CACHE:
            ROTATE_NODE_CACHE = _get_rotate_nodes(config)
        if not ROTATE_NODE_CACHE:
            print(f"{tag} [rotate-ip] 无可用节点，跳过切换")
            return
        ROTATE_NODE_INDEX = (ROTATE_NODE_INDEX + 1) % len(ROTATE_NODE_CACHE)
        node = ROTATE_NODE_CACHE[ROTATE_NODE_INDEX]
        sock = str(config.get("clash_unix_sock", "") or "").strip()
        selector = str(config.get("clash_selector", "") or "").strip()
        try:
            _clash_call(sock, "PUT", f"/proxies/{selector}", {"name": node})
            time.sleep(1.2)
            print(f"{tag} [rotate-ip] 已切换节点 -> {node}")
        except Exception as e:
            print(f"{tag} [rotate-ip] 切换失败: {e}")


def append_result_line(output_file, line):
    """追加写入结果文件"""
    with threading.Lock():
        with open(output_file, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def register_one_account(idx, total, mail_client, token_manager, oauth_client, config, fivesim_client=None, captcha_client=None, dynamic_proxy_client=None, max_retries=3):
    """
    注册单个账号的完整流程（带重试机制）

    Args:
        idx: 账号序号
        total: 总账号数
        mail_client: 临时邮箱客户端
        token_manager: Token 管理器
        oauth_client: OAuth 客户端
        config: 配置字典
        fivesim_client: 5sim手机验证客户端
        captcha_client: Captcha解决客户端
        dynamic_proxy_client: 动态代理客户端（IPCook 或 HTTP API）
        max_retries: 最大重试次数

    Returns:
        tuple: (success, email, password, message)
    """
    tag = f"[{idx}]" if total is None else f"[{idx}/{total}]"
    output_file = config.get("output_file", "registered_accounts.txt")
    output_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), output_file) if not os.path.isabs(output_file) else output_file

    for attempt in range(max_retries):
        if attempt > 0:
            print(f"\n{tag} 重试注册 (尝试 {attempt + 1}/{max_retries})...")
            time.sleep(1)  # 重试前等待
        else:
            print(f"\n{tag} 开始注册...")

        try:
            if attempt == 0:
                _maybe_rotate_ip(config, tag, dynamic_proxy_client)

            # 使用当前配置的代理
            proxy = config.get("proxy", "")
            if dynamic_proxy_client and (config.get("enable_ipcook_proxy") or config.get("enable_http_proxy_api")) and proxy:
                print(f"{tag} 使用代理: {proxy[:60]}...")

            # 1. 创建临时邮箱（获取新邮箱，直到找到未注册的）
            print(f"{tag} 创建临时邮箱...")
            while True:
                email, mail_token = mail_client.create_temp_email()
                print(f"{tag} 邮箱: {email}")
                
                # 检查邮箱是否已注册成功
                if os.path.exists(output_file_path):
                    already_registered = False
                    with open(output_file_path, 'r', encoding='utf-8') as f:
                        for line in f:
                            if email.lower() in line.lower() and "oauth=ok" in line:
                                print(f"{tag} ⚠️ 邮箱已注册成功，换一个")
                                already_registered = True
                                break
                    if not already_registered:
                        break
                else:
                    break
            
            # 2. 生成随机密码和个人信息
            password = generate_random_password()
            first_name, last_name = generate_random_name()
            birthdate = generate_random_birthday()

            print(f"{tag} 密码: {password}")
            print(f"{tag} 姓名: {first_name} {last_name}")

            # 3. 创建 ChatGPT 客户端
            chatgpt_client = ChatGPTClient(proxy=proxy, verbose=True)
            
            # 4. 执行注册流程
            print(f"{tag} 开始注册流程...")
            success, msg = chatgpt_client.register_complete_flow(
                email, password, first_name, last_name, birthdate, mail_client, fivesim_client, captcha_client
            )
            
            if not success:
                # 检查是否是代理相关错误，如果是则获取新代理并重试
                is_proxy_error = any(x in msg for x in [
                    "TLS", "SSL", "curl: (35)", "curl: (56)", "connection refused",
                    "proxy", "timeout", "timed out", "ConnectionReset",
                    "Bad status", "500", "502", "503", "504"
                ])
                if is_proxy_error and attempt < max_retries - 1:
                    print(f"{tag} ⚠️ 代理错误，准备获取新代理并重试: {msg[:80]}")
                    if dynamic_proxy_client and (config.get("enable_ipcook_proxy") or config.get("enable_http_proxy_api")):
                        new_proxy = _fetch_next_dynamic_proxy(config, dynamic_proxy_client)
                        if new_proxy:
                            config["proxy"] = new_proxy
                            print(f"{tag} 已切换新代理: {new_proxy[:60]}...")
                    time.sleep(2)
                    continue
                else:
                    print(f"{tag} ❌ 注册失败: {msg}")
                    if email:
                        append_result_line(output_file, f"{email}----{password}----register=fail----{msg}")
                    return False, email, password, msg
            
            print(f"{tag} ✅ 注册成功")
            
            # 5. OAuth 登录获取 Token（固定启用且必需成功）
            print(f"{tag} 开始 OAuth 登录...")
            
            # 直接使用 ChatGPT 客户端的 session 进行 OAuth（关键！）
            # 不创建新的 OAuthClient，而是复用注册时的 session
            oauth_client_reuse = OAuthClient(config, proxy=config.get("proxy", ""), verbose=True)
            # 在初始化后立即替换 session，保留注册时的所有 cookies
            oauth_client_reuse.session = chatgpt_client.session
            
            tokens = oauth_client_reuse.login_and_get_tokens(
                email, password,
                chatgpt_client.device_id,
                chatgpt_client.ua,
                chatgpt_client.sec_ch_ua,
                chatgpt_client.impersonate,
                mail_client
            )
            
            if tokens and tokens.get("access_token"):
                print(f"{tag} ✅ OAuth 成功")
                token_manager.save_tokens(email, tokens)
                
                # 保存账号信息
                append_result_line(output_file, f"{email}----{password}----oauth=ok")
                
                return True, email, password, "注册成功 + OAuth 成功"

            print(f"{tag} ⚠️ OAuth 失败")
            append_result_line(output_file, f"{email}----{password}----register=ok----oauth=fail")
            try:
                session_artifact = oauth_client_reuse.probe_chatgpt_session_context(
                    email,
                    chatgpt_client.device_id,
                    chatgpt_client.ua,
                    chatgpt_client.impersonate,
                )
                token_manager.save_chat_session_artifact(email, session_artifact)
            except Exception as e:
                print(f"{tag} ⚠️ 保存 ChatGPT session 现场失败: {e}")
            if attempt < max_retries - 1:
                print(f"{tag} OAuth 失败，准备重试整个流程...")
                continue
            return False, email, password, "OAuth 失败（必需）"
            
        except Exception as e:
            error_msg = str(e)
            is_tls_error = "TLS" in error_msg or "SSL" in error_msg or "curl: (35)" in error_msg
            
            if is_tls_error and attempt < max_retries - 1:
                print(f"{tag} ⚠️ 异常 (TLS 错误)，准备重试: {error_msg[:100]}")
                continue
            else:
                print(f"{tag} ❌ 注册失败: {e}")
                import traceback
                traceback.print_exc()
                if email:
                    append_result_line(output_file, f"{email}----{password}----exception----{str(e)}")
                return False, "", "", str(e)
    
    # 所有重试都失败
    return False, "", "", "重试次数已用尽"


def main():
    """主函数"""
    # 解析命令行参数
    parser = argparse.ArgumentParser(description='ChatGPT 批量自动注册工具 v2.0')
    parser.add_argument('-n', '--num', type=int, default=None, help='注册账号数量（默认: 不限）')
    parser.add_argument('-w', '--workers', type=int, default=1, help='并发线程数（默认: 1）')
    args = parser.parse_args()
    
    print("=" * 60)
    print("  ChatGPT 批量自动注册工具 v3.0 (混合模块化版本)")
    print("  使用 Mail.tm 临时邮箱")
    print("=" * 60)
    
    # 加载配置
    config = load_config()
    
    # 命令行参数覆盖配置文件
    total_accounts = args.num
    max_workers = args.workers
    # 初始化临时邮箱客户端
    mail_client = init_mail_client(config)
    
    # 初始化 Token 管理器
    token_manager = TokenManager(config)
    
    # 初始化 OAuth 客户端
    oauth_client = OAuthClient(config, proxy=config.get("proxy", ""), verbose=True)

    # 初始化 5sim 手机验证客户端
    fivesim_client = None
    if config.get("enable_5sim") and config.get("5sim_api_token"):
        try:
            from lib.mail.fivesim_client import init_fivesim_client
            fivesim_client = init_fivesim_client(config)
        except Exception as e:
            print(f"⚠️ 5sim客户端初始化失败: {e}")

    # 初始化 Captcha 解决客户端
    captcha_client = None
    if config.get("enable_captcha_solver") and config.get("capsolver_api_key"):
        try:
            from lib.captcha.capsolver_client import init_capsolver_client
            captcha_client = init_capsolver_client(config)
        except Exception as e:
            print(f"⚠️ Captcha客户端初始化失败: {e}")

    # 初始化动态代理客户端
    dynamic_proxy_client = None
    if config.get("enable_http_proxy_api") and config.get("proxy_api_url"):
        try:
            from lib.proxy.http_api_client import init_http_api_proxy
            dynamic_proxy_client = init_http_api_proxy(config)
            config["_dynamic_proxy_mode"] = "http_api"
        except Exception as e:
            print(f"⚠️ HTTP代理API初始化失败: {e}")
    elif config.get("enable_ipcook_proxy") and config.get("ipcook_token"):
        try:
            from lib.proxy.ipcook_client import init_ipcook_proxy
            dynamic_proxy_client = init_ipcook_proxy(config)
            config["_dynamic_proxy_mode"] = "ipcook"
        except Exception as e:
            print(f"⚠️ IPCook代理初始化失败: {e}")

    # 获取配置参数
    output_file = config.get("output_file", "registered_accounts.txt")
    print(f"\n配置信息:")
    print(f"  注册数量: {total_accounts if total_accounts is not None else '无限'}")
    print(f"  并发数: {max_workers}")
    print(f"  输出文件: {output_file}")
    print(f"  邮箱来源: {mail_client.api_base}")
    print(f"  Token 目录: {token_manager.token_dir}")
    print(f"  启用 OAuth: True")
    if fivesim_client:
        print(f"  启用 5sim 手机验证: True")
    if captcha_client:
        print(f"  启用 Captcha 解决: True")
    if dynamic_proxy_client and config.get("_dynamic_proxy_mode") == "ipcook":
        print(f"  启用 IPCook 代理轮换: True")
        print(f"  代理国家: {config.get('proxy_country', 'US')}")
    if dynamic_proxy_client and config.get("_dynamic_proxy_mode") == "http_api":
        print(f"  启用 HTTP 代理 API: True")
        print(f"  代理接口: {config.get('proxy_api_url', '')}")
        print(f"  代理国家: {config.get('proxy_country', 'US')}")
    print()
    
    # 批量注册
    success_count = 0
    failed_count = 0
    start_time = time.time()
    
    if max_workers == 1 and total_accounts is not None:
        # 串行执行
        for i in range(1, total_accounts + 1):
            success, email, password, msg = register_one_account(
                i, total_accounts, mail_client, token_manager, oauth_client, config, fivesim_client, captcha_client, dynamic_proxy_client
            )
            if success:
                success_count += 1
            else:
                failed_count += 1
    elif max_workers == 1:
        # 无限串行执行
        i = 1
        while True:
            success, email, password, msg = register_one_account(
                i, None, mail_client, token_manager, oauth_client, config, fivesim_client, captcha_client, dynamic_proxy_client
            )
            if success:
                success_count += 1
            else:
                failed_count += 1
            i += 1
    elif total_accounts is not None:
        # 并发执行
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = []
            for i in range(1, total_accounts + 1):
                future = executor.submit(
                    register_one_account,
                    i, total_accounts, mail_client, token_manager, oauth_client, config, fivesim_client, captcha_client, dynamic_proxy_client
                )
                futures.append(future)

            for future in as_completed(futures):
                try:
                    success, email, password, msg = future.result()
                    if success:
                        success_count += 1
                    else:
                        failed_count += 1
                except Exception as e:
                    print(f"❌ 任务异常: {e}")
                    failed_count += 1
    else:
        # 无限并发执行
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            next_idx = 1
            futures = {
                executor.submit(
                    register_one_account,
                    next_idx, None, mail_client, token_manager, oauth_client, config, fivesim_client, captcha_client, dynamic_proxy_client
                )
                for next_idx in range(1, max_workers + 1)
            }
            next_idx = max_workers + 1

            while True:
                done, pending = wait(futures, return_when=FIRST_COMPLETED)
                futures = set(pending)

                for future in done:
                    try:
                        success, email, password, msg = future.result()
                        if success:
                            success_count += 1
                        else:
                            failed_count += 1
                    except Exception as e:
                        print(f"❌ 任务异常: {e}")
                        failed_count += 1

                    futures.add(
                        executor.submit(
                            register_one_account,
                            next_idx, None, mail_client, token_manager, oauth_client, config, fivesim_client, captcha_client, dynamic_proxy_client
                        )
                    )
                    next_idx += 1
    
    end_time = time.time()
    total_time = end_time - start_time
    processed_count = success_count + failed_count
    
    # 输出统计
    print("\n" + "=" * 60)
    print(f"注册完成！")
    print(f"  成功: {success_count}")
    print(f"  失败: {failed_count}")
    print(f"  总计: {total_accounts if total_accounts is not None else processed_count}")
    print(f"  总耗时: {total_time:.1f}s")
    if processed_count > 0:
        print(f"  平均耗时: {total_time/processed_count:.1f}s/账号")
    print("=" * 60)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n用户中断")
        sys.exit(0)
    except Exception as e:
        print(f"\n\n程序异常: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
