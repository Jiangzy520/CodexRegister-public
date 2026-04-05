#!/usr/bin/env python3
"""
IPCook 代理自动获取脚本
自动获取美国住宅代理IP，支持轮换
"""

import requests
import hashlib
import time
import json
import sys
import os
from datetime import datetime

# IPCook 配置
IPCOOK_TOKEN = ""  # 在 app_config.py 或环境变量中填写
IPCOOK_ACCESS_ID = 0
IPCOOK_SUB_UID = ""
GATEWAY = "geo.ipcook.com"
PORT = 32345
COUNTRY = "US"
PROTOCOL = "http"

# 代理池文件
PROXY_POOL_FILE = "proxy_pool.json"


def login():
    """登录获取jwt_token"""
    url = "https://www.ipcook.com/api/account/login"
    data = {
        "account": os.getenv("IPCOOK_LOGIN_ACCOUNT", ""),
        "password": hashlib.md5(os.getenv("IPCOOK_LOGIN_PASSWORD", "").encode()).hexdigest(),
        "remember_me": 1
    }
    resp = requests.post(url, json=data, timeout=10)
    result = resp.json()
    if result.get("code") == 0:
        return result["data"]["jwt_token"]
    return None


def get_proxy(count: int = 5, duration: str = "24h") -> list:
    """
    获取代理IP列表

    Args:
        count: 获取数量
        duration: 会话时长 (1h, 6h, 12h, 24h)

    Returns:
        list: 代理列表
    """
    # sign直接使用原始token，不是MD5
    sign = IPCOOK_TOKEN

    url = "https://www.ipcook.com/api/dynamic/genips"
    params = {
        "auth": "pwd",
        "g": COUNTRY,
        "protocol": PROTOCOL,
        "n": count,
        "sign": sign,  # MD5(token)
        "accessid": IPCOOK_ACCESS_ID,
        "r": "sticky",
        "i": duration,
        "f": 1,  # f=1 似乎是正确参数
        "sub_uid": IPCOOK_SUB_UID,
        "h": GATEWAY,
        "p": PORT,
    }

    try:
        resp = requests.get(url, params=params, timeout=30)
        if resp.ok:
            text = resp.text.strip()
            if "session" in text:
                proxies = []
                for line in text.split("\n"):
                    line = line.strip()
                    if line and "session" in line:
                        proxies.append(line)
                return proxies
            else:
                print(f"API返回错误: {text[:200]}")
    except Exception as e:
        print(f"获取代理失败: {e}")
    return []


def format_proxy(proxy_str: str, protocol: str = "http") -> str:
    """格式化代理为标准URL"""
    try:
        # 格式: host:port:username:password
        parts = proxy_str.split(":")
        if len(parts) >= 4:
            host = parts[0]
            port = parts[1]
            username = parts[2]
            password = parts[3]
            if protocol == "socks5":
                return f"socks5://{username}:{password}@{host}:{port}"
            else:
                return f"http://{username}:{password}@{host}:{port}"
    except Exception:
        pass
    return proxy_str


def test_proxy(proxy_url: str) -> dict:
    """测试代理是否可用，返回代理信息"""
    try:
        resp = requests.get(
            "https://ipinfo.io/json",
            proxies={"http": proxy_url, "https": proxy_url},
            timeout=15
        )
        if resp.ok:
            data = resp.json()
            return {
                "success": True,
                "ip": data.get("ip", ""),
                "country": data.get("country", ""),
                "city": data.get("city", ""),
                "org": data.get("org", ""),
            }
    except Exception as e:
        return {"success": False, "error": str(e)}
    return {"success": False}


def load_proxy_pool() -> list:
    """加载代理池"""
    if os.path.exists(PROXY_POOL_FILE):
        try:
            with open(PROXY_POOL_FILE, "r") as f:
                return json.load(f)
        except:
            pass
    return []


def save_proxy_pool(pool: list):
    """保存代理池"""
    with open(PROXY_POOL_FILE, "w") as f:
        json.dump(pool, f, indent=2)


def update_proxy_pool(proxies: list):
    """更新代理池，添加新代理"""
    pool = load_proxy_pool()

    for proxy_str in proxies:
        # 检查是否已存在
        exists = any(p["raw"] == proxy_str for p in pool)
        if not exists:
            formatted = format_proxy(proxy_str)
            test_result = test_proxy(formatted)

            pool.append({
                "raw": proxy_str,
                "formatted": formatted,
                "ip": test_result.get("ip", "unknown"),
                "country": test_result.get("country", "unknown"),
                "city": test_result.get("city", "unknown"),
                "tested_at": datetime.now().isoformat(),
                "status": "active" if test_result["success"] else "failed",
            })

    save_proxy_pool(pool)
    return pool


def get_active_proxy() -> str:
    """获取一个可用的代理"""
    pool = load_proxy_pool()

    # 清理过期或失败的代理
    active_proxies = [p for p in pool if p.get("status") == "active"]

    if active_proxies:
        # 返回第一个活跃代理
        proxy = active_proxies[0]
        # 重新测试
        result = test_proxy(proxy["formatted"])
        if result["success"]:
            return proxy["formatted"]
        else:
            # 更新状态
            proxy["status"] = "failed"
            save_proxy_pool(pool)
            return None

    # 池为空，获取新代理
    print("代理池为空，正在获取新代理...")
    proxies = get_proxy(count=10)
    if proxies:
        pool = update_proxy_pool(proxies)
        active = [p for p in pool if p.get("status") == "active"]
        if active:
            return active[0]["formatted"]

    return None


def rotate_proxy() -> str:
    """轮换代理，返回新的可用代理"""
    pool = load_proxy_pool()
    active_proxies = [p for p in pool if p.get("status") == "active"]

    if len(active_proxies) > 1:
        # 取下一个代理
        current = active_proxies[0]["formatted"]
        for i, p in enumerate(active_proxies):
            if p["formatted"] == current:
                next_idx = (i + 1) % len(active_proxies)
                return active_proxies[next_idx]["formatted"]

    # 只有1个或没有，尝试获取新的
    print("获取新代理...")
    proxies = get_proxy(count=5)
    if proxies:
        update_proxy_pool(proxies)
        pool = load_proxy_pool()
        active = [p for p in pool if p.get("status") == "active"]
        if active:
            return active[0]["formatted"]

    return None


def main():
    """主函数"""
    import argparse
    parser = argparse.ArgumentParser(description="IPCook 代理管理工具")
    parser.add_argument("action", choices=["get", "test", "pool", "rotate"],
                        help="操作: get(获取), test(测试), pool(查看池), rotate(轮换)")
    parser.add_argument("-n", "--count", type=int, default=5, help="获取数量")
    args = parser.parse_args()

    if args.action == "get":
        print(f"正在获取 {args.count} 个美国代理...")
        proxies = get_proxy(count=args.count)
        if proxies:
            print(f"\n成功获取 {len(proxies)} 个代理:")
            for i, p in enumerate(proxies, 1):
                print(f"\n{i}. {p}")
                formatted = format_proxy(p)
                result = test_proxy(formatted)
                if result["success"]:
                    print(f"   ✅ IP: {result['ip']} | {result['country']} | {result['city']}")
                else:
                    print(f"   ❌ 测试失败: {result.get('error', 'Unknown')}")

            # 保存到池
            update_proxy_pool(proxies)
            print(f"\n已保存到 {PROXY_POOL_FILE}")
        else:
            print("获取代理失败")

    elif args.action == "test":
        proxy = get_active_proxy()
        if proxy:
            print(f"当前代理: {proxy}")
            result = test_proxy(proxy)
            if result["success"]:
                print(f"✅ 测试成功!")
                print(f"   IP: {result['ip']}")
                print(f"   国家: {result['country']}")
                print(f"   城市: {result['city']}")
                print(f"   ISP: {result['org']}")
            else:
                print(f"❌ 测试失败: {result.get('error')}")
        else:
            print("无可用代理")

    elif args.action == "pool":
        pool = load_proxy_pool()
        if pool:
            print(f"代理池共有 {len(pool)} 个代理:")
            for i, p in enumerate(pool, 1):
                status = "✅" if p.get("status") == "active" else "❌"
                print(f"{i}. {status} {p.get('ip', 'N/A')} | {p.get('country', 'N/A')} | {p.get('city', 'N/A')}")
                print(f"   {p['formatted']}")
        else:
            print("代理池为空")

    elif args.action == "rotate":
        new_proxy = rotate_proxy()
        if new_proxy:
            print(f"轮换成功! 新代理: {new_proxy}")
        else:
            print("轮换失败")


if __name__ == "__main__":
    main()
