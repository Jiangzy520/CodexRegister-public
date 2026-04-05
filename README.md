# Codex 注册工具（公开版）

> 这是公开发布版本。
> 已移除真实账号、Token、代理池、日志、运行结果和本地敏感配置。
> 使用前请先修改 `app_config.py`。

## 公开版额外说明

- 监控页面：`python3 monitor.py` 后访问 `http://127.0.0.1:5000/`
- 监控页面已带：**一键启动注册 / 暂停注册**
- 本地脚本：`一键启动监控网站.sh` / `一键暂停监控网站.sh`
- 不要把 `tokens/`、`registered_accounts.txt`、`customer_setup.json`、`proxy_pool.json` 提交到 GitHub

---

# Codex 注册工具 - 使用说明

## 📋 功能简介

本工具用于批量注册 ChatGPT 账号并完成 Codex OAuth 授权，自动获取并保存认证文件。

---

## 🔧 准备工作

### 1. 依赖环境

```bash
# Python 3.8+
python3 --version

# 安装依赖
pip install requests curl_cffi tqdm
```

### 2. 配置文件 (app_config.py)

```python
# ===== 邮箱配置 =====
# 邮箱来源: local_api / duckmail / 51mail / mail_tm
MAIL_PROVIDER = "local_api"

# ===== 本地API邮箱配置 (hot1000个.txt) =====
# 邮箱文件路径 (完整路径)
EMAIL_FILE = "/path/to/hot1000个.txt"
# 从第几个邮箱开始使用 (1-based, 跳过前100个)
EMAIL_START_INDEX = 101

# ===== 代理配置 =====
PROXY = ""  # 如: http://127.0.0.1:7890

# ===== 5sim 手机验证 =====
FIVESIM_API_TOKEN = "你的5sim令牌"
FIVESIM_COUNTRY = "france"
ENABLE_5SIM_VERIFICATION = True  # 是否启用手机验证

# ===== Captcha 解决 =====
CAPSOLVER_API_KEY = "你的capsolver密钥"
ENABLE_CAPTCHA_SOLVER = True

# ===== IPCook 代理轮换 =====
IPCOOK_TOKEN = "你的ipcook令牌"
PROXY_COUNTRY = "US"
ENABLE_IPCOOK_PROXY = False
```

---

## 📧 邮箱配置方式

### 方式一: 本地API邮箱 (推荐)

使用 hot1000个.txt 文件中的邮箱，需要每个邮箱都有有效的微软刷新令牌。

**文件格式** (每行一个邮箱):
```
邮箱----密码----ClientID----刷新令牌----过期时间
```

### 方式二: 51mail

```python
MAIL_PROVIDER = "51mail"
IMAIL_URL = "https://ms.51mail.shop"
IMAIL_PASSWORD = "你的密码"
IMAIL_ACCOUNTS_FILE = "/path/to/accounts.txt"
```

### 方式三: DuckMail

```python
MAIL_PROVIDER = "duckmail"
DUCKMAIL_TOKEN = "你的token"
```

---

## 🚀 使用方法

### 基本命令

```bash
# 注册1个账号
python main.py -n 1

# 注册10个账号
python main.py -n 10

# 并发注册 (2个同时)
python main.py -n 10 -w 2
```

### 参数说明

| 参数 | 说明 | 示例 |
|------|------|------|
| `-n` | 注册数量 | `-n 100` |
| `-w` | 并发数 (默认1) | `-w 3` |
| `-s` | 开始索引 | `-s 201` |
| `-o` | 输出文件 | `-o accounts.txt` |

### 完整示例

```bash
# 注册50个，使用3个并发
python main.py -n 50 -w 3

# 指定输出文件
python main.py -n 20 -o my_accounts.txt
```

---

## 📁 输出文件

### 1. Token 文件

保存在 `tokens/` 目录，每个账号一个JSON文件:
- 包含: access_token, refresh_token, email, cookies 等

### 2. 账号记录

保存在 `registered_accounts.txt`:
```
邮箱----密码----状态----备注
```

状态:
- `oauth=ok` = 完全成功
- `register=fail` = 注册失败
- `exception` = 异常

---

## ⚙️ 配置详解

### 5sim 手机验证

用于邮箱验证不够时获取手机验证码。

1. 注册 https://5sim.net
2. 获取 API Token
3. 配置到 `FIVESIM_API_TOKEN`

### Captcha 解决

用于自动解决 Cloudflare 人机验证。

1. 注册 https://www.capsolver.com
2. 获取 API Key
3. 配置到 `CAPSOLVER_API_KEY`

### IPCook 代理轮换

用于自动切换IP避免限流。

1. 注册 https://www.ipcook.com
2. 获取 Token
3. 配置到 `IPCOOK_TOKEN`
4. 设置 `ENABLE_IPCOOK_PROXY = True`

---

## ❓ 常见问题

### Q: 注册失败 "Rate limit exceeded"
A: 启用代理轮换或降低并发数

### Q: 验证码获取失败
A: 检查邮箱是否有效，确保刷新令牌未过期

### Q: OAuth 失败
A: 部分邮箱可能需要手机验证，确保启用5sim

### Q: 如何增加成功率？
A:
1. 使用代理
2. 降低并发数
3. 确保邮箱令牌有效
4. 启用手机验证

---

## 📂 目录结构

```
CodexRegister/
├── main.py              # 主程序
├── app_config.py        # 配置文件
├── lib/                 # 核心库
│   ├── config.py
│   ├── chatgpt_client.py
│   ├── oauth_client.py
│   └── mail/            # 邮箱客户端
├── tokens/              # 保存的Token
├── registered_accounts.txt  # 账号记录
└── README.md
```

---

## ⚠️ 注意事项

1. **遵守平台规则**: 不要过于频繁注册
2. **使用代理**: 生产环境建议使用代理
3. **备份Token**: 定期备份 tokens/ 目录
4. **邮箱质量**: 确保使用的邮箱令牌有效

---

## 📞 技术支持

如有问题，请检查:
1. 配置文件是否正确
2. 网络是否稳定
3. 依赖是否安装完整
4. Token是否有效

---

**版本**: v3.0
**更新日期**: 2026-04-03
