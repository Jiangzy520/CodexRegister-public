"""
项目配置文件（公开版示例）

这个文件已经脱敏：
- 已移除真实 token / key / password / 本地路径
- 请复制后按你自己的环境修改
"""

# 邮箱来源，可选: custom / duckmail / mailtm / guerrilla / 51mail / local_api / http_api
MAIL_PROVIDER = "local_api"

# ===== 本地API邮箱配置 =====
EMAIL_FILE = "/path/to/your_emails.txt"
EMAIL_START_INDEX = 1

# 代理地址，格式: http://username:password@gateway:port
PROXY = ""

# Clash Verge Unix Socket
CLASH_UNIX_SOCK = "/tmp/verge/verge-mihomo.sock"

# Clash Selector 名称
CLASH_SELECTOR = "LILISI"

# 是否启用自动轮换 IP
ROTATE_IP_ENABLED = False
ROTATE_IP_EVERY = 20
ROTATE_IP_NODES = ""

# 注册结果输出文件
OUTPUT_FILE = "registered_accounts.txt"

# token JSON 保存目录
TOKEN_JSON_DIR = "tokens"

# 可选：上传 token JSON 的接口地址 / Token
UPLOAD_API_URL = ""
UPLOAD_API_TOKEN = ""

# ===== 51mail 配置 =====
IMAIL_URL = "https://example.com"
IMAIL_PASSWORD = ""
IMAIL_ACCOUNTS_FILE = "/path/to/imail_export.txt"

# ===== 5sim.net 手机验证配置 =====
FIVESIM_API_TOKEN = ""
FIVESIM_COUNTRY = "france"
FIVESIM_OPERATOR = ""
ENABLE_5SIM_VERIFICATION = False

# ===== Capsolver 验证码解决配置 =====
CAPSOLVER_API_KEY = ""
ENABLE_CAPTCHA_SOLVER = False

# ===== IPCook 动态代理配置 =====
IPCOOK_TOKEN = ""
IPCOOK_ACCESS_ID = 0
IPCOOK_SUB_UID = ""
PROXY_PROTOCOL = "socks5"
PROXY_COUNTRY = "US"
ENABLE_IPCOOK_PROXY = False
