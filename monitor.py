#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
注册进度监控 Web 界面
实时显示注册进度、Token状态和代理池
"""

import json
import os
import signal
import subprocess
import threading
import time
from pathlib import Path
from flask import Flask, render_template_string, jsonify, request, redirect, url_for
from datetime import datetime

from lib.config import load_config, as_bool

app = Flask(__name__)

# 配置
TOKENS_DIR = Path(__file__).parent / "tokens"
ACCOUNTS_FILE = Path(__file__).parent / "registered_accounts.txt"
PROXY_POOL_FILE = Path(__file__).parent / "proxy_pool.json"
CUSTOMER_SETUP_FILE = Path(__file__).parent / "customer_setup.json"
TASK_PID_FILE = Path(__file__).parent / ".register_task.pid"
TASK_META_FILE = Path(__file__).parent / ".register_task_meta.json"
TASK_LOG_FILE = Path(__file__).parent / "register_task.log"
REFRESH_INTERVAL = 5  # 秒
SUPPORTED_LANGS = ("zh", "en")


TRANSLATIONS = {
    "zh": {
        "page_title": "Codex 注册监控",
        "page_heading": "📊 Codex 注册监控",
        "lang_zh": "中文",
        "lang_en": "English",
        "usage_heading": "📝 使用说明",
        "usage_subtitle": "可直接写在页面上，便于上传 GitHub 后他人使用",
        "usage_html": """
<p>这个页面用于查看注册任务的实时状态、Token 产出和代理池情况。建议使用流程如下：</p>
<ul>
    <li>先在项目目录中配置自己的运行参数、代理来源和邮箱来源。</li>
    <li>启动注册任务后，再打开本页面观察 <code>OAuth 成功</code>、<code>Token 文件</code> 和代理活跃状态。</li>
    <li>如果你准备上传到 GitHub，请不要提交真实的 token、账号记录、代理账号密码和个人隐私资料。</li>
    <li>本页面主要用于监控运行状态，不要求客户填写额外个人资料。</li>
</ul>
""",
        "diagram_heading": "🧭 系统关系图",
        "diagram_subtitle": "帮助客户快速理解 5000 监控页、主脚本和 8317 管理端的关系",
        "diagram_intro": "这套系统可以理解为：<code>main.py</code> 负责执行注册和 OAuth，<code>monitor.py</code> 负责本地监控展示，如果启用了上传接口，则还会把认证文件同步到 <code>127.0.0.1:8317</code> 的管理后台中统一查看 quota / 认证文件。",
        "diagram_node_user_title": "① 客户 / 使用人",
        "diagram_node_user_desc": "先修改 <code>app_config.py</code>，填写邮箱来源、代理、输出目录以及是否上传到 8317 管理端。",
        "diagram_node_user_meta": "入口配置：邮箱、代理、5sim、Captcha、上传接口等",
        "diagram_arrow_start": "↓ 读取配置并开始执行",
        "diagram_node_main_title": "② <code>main.py</code> 注册主脚本",
        "diagram_node_main_desc": "负责注册流程、验证码处理、OAuth 获取 Token、失败重试，并把结果输出到本地或上传到管理端。",
        "diagram_node_main_meta": "核心职责：注册 / OAuth / Token 生成 / 代理轮换 / 上传认证文件",
        "diagram_arrow_local": "↓ 写入本地结果",
        "diagram_node_files_title": "③ 本地结果文件",
        "diagram_node_files_desc": "主脚本会写入 <code>registered_accounts.txt</code>、<code>tokens/*.json</code>、<code>proxy_pool.json</code> 等本地文件。",
        "diagram_node_files_meta": "这部分是 5000 监控页读取的数据来源",
        "diagram_arrow_monitor": "↓ 监控页读取并展示",
        "diagram_node_monitor_title": "④ <code>monitor.py</code> / 5000 监控页",
        "diagram_node_monitor_desc": "地址：<code>http://localhost:5000/</code><br>用于查看 OAuth 成功数、Token 文件数、代理池状态以及最近 Token。",
        "diagram_arrow_api": "→ 可选：上传 Token / 认证文件",
        "diagram_node_api_title": "⑤ CLIProxyAPI / 8317 管理端",
        "diagram_node_api_desc": "主脚本可将生成的认证文件上传到 <code>/v0/management/auth-files</code>，再通过管理后台统一查看认证文件和 quota。",
        "diagram_node_api_meta": "管理后台：<code>http://127.0.0.1:8317/management.html#/quota</code><br>管理接口：<code>http://127.0.0.1:8317/v0/management/auth-files</code>",
        "diagram_open_quota": "打开 8317 配额管理页",
        "diagram_note_1": "<strong>5000 页面是什么？</strong><br>它是本地监控看板，主要读取本地文件，并不等于真正的认证文件管理中心。",
        "diagram_note_2": "<strong>8317 页面是什么？</strong><br>它是 CLIProxyAPI 管理后台，适合统一管理上传后的认证文件、账号和 quota。",
        "diagram_note_3": "<strong>是否必须启用 8317？</strong><br>不是必须。如果客户只想本地运行脚本并保存 Token，可以不配置上传接口。",
        "ai_heading": "🤖 AI 快速启动说明",
        "ai_subtitle": "给客户或 AI 模型看这块，就能更快完成接入",
        "ai_intro": "很多客户会直接把项目交给 AI 助手处理，所以这里提供一份 <code>AI 可直接理解</code> 的接入说明。客户只要把这段说明连同自己的邮箱 / 代理 / 手机验证 / 上传接口资料一起发给模型，模型就能更快完成配置。",
        "ai_tag_customer_setup": "优先修改 {filename}",
        "ai_tag_app_config": "其次查看 app_config.py",
        "ai_tag_config_loader": "配置加载入口：lib/config.py",
        "ai_tag_main": "主执行脚本：main.py",
        "ai_tag_monitor": "监控页：monitor.py",
        "ai_card_1": "<strong>AI 先看什么？</strong><br>1. 先看 <code>{filename}</code><br>2. 再看 <code>app_config.py</code><br>3. 配置优先级看 <code>lib/config.py</code><br>4. 实际运行逻辑看 <code>main.py</code><br>5. 如果要接入新邮箱 / 新代理 API，优先使用网页里新增的通用 API 配置项",
        "ai_card_2": "<strong>客户至少要提供什么？</strong><br>- 一种邮箱来源<br>- 一套可用代理或代理 API<br>- 如需手机验证则提供 5sim<br>- 如需自动识别验证码则提供 Capsolver<br>- 如需同步到 8317，则提供上传接口 URL 和 Token",
        "ai_card_3": "<strong>最推荐的 AI 操作方式</strong><br>- 不要先改核心代码<br>- 优先只填写 <code>{filename}</code><br>- 保存后先用 <code>python3 main.py -n 1</code> 小规模测试<br>- 再观察 <code>http://127.0.0.1:5000/</code> 的结果",
        "ai_prompt_heading": "📌 给 AI 模型的建议提示词",
        "ai_prompt_text": """你正在协助配置 CodexRegister 项目。

请按下面顺序处理：
1. 优先读取 `{filename}`、`app_config.py`、`lib/config.py`
2. 不要先修改核心逻辑，优先只调整配置
3. 如果客户提供的是“邮箱 API”，则使用 `mail_provider=http_api`
4. 如果客户提供的是“代理 API”，则启用 `enable_http_proxy_api=true`
5. 把客户给出的 URL、请求头、请求体、字段路径映射到网页中的对应配置项
6. 保存后建议先执行：`python3 main.py -n 1`
7. 再打开：`http://127.0.0.1:5000/` 检查 OAuth、Token、代理状态

请优先输出：
- 需要客户补充的最少资料
- 应填写到哪些配置项
- 一份可直接写入 `{filename}` 的配置示例
- 一条最小测试命令""",
        "ai_mail_heading": "📧 邮箱 API 接入格式说明",
        "ai_mail_text": """推荐返回格式（创建邮箱接口）：
{
  "data": {
    "email": "demo@example.com",
    "token": "mail-token-123"
  }
}

推荐返回格式（验证码接口）：
{
  "data": {
    "code": "654321"
  }
}

网页对应字段：
- 邮箱来源类型：`http_api`
- 自定义邮箱 API：创建邮箱 URL
- 自定义邮箱 API：取验证码 URL
- 自定义邮箱 API 请求头(JSON)
- 创建邮箱请求体(JSON)
- 取验证码请求体(JSON)
- 邮箱字段路径，例如：`data.email`
- token 字段路径，例如：`data.token`
- 验证码字段路径，例如：`data.code`

支持占位符：
- `{email}`
- `{token}`
- `{mail_token}`""",
        "ai_proxy_heading": "🌐 代理 API 接入格式说明",
        "ai_proxy_text": """推荐返回格式 1（完整代理 URL）：
{
  "data": {
    "proxy": "socks5://user:pass@1.2.3.4:1080"
  }
}

推荐返回格式 2（分字段）：
{
  "data": {
    "host": "1.2.3.4",
    "port": 1080,
    "username": "user",
    "password": "pass"
  }
}

网页对应字段：
- 自定义代理 API URL
- 自定义代理 API 请求头(JSON)
- 自定义代理 API 请求体(JSON)
- 代理结果字段路径，例如：`data.proxy`
- 勾选：`启用自定义代理 API`

支持占位符：
- `{country}`
- `{protocol}`""",
        "ai_quick_heading": "🚀 最短启动步骤",
        "ai_quick_text": """1. 让客户提供：
   - 邮箱来源 or 邮箱 API 文档
   - 代理 or 代理 API 文档
   - 是否启用 5sim / Capsolver
   - 是否接入 8317

2. 在本页填写“客户接入配置”

3. 保存后执行：
   python3 main.py -n 1

4. 查看：
   http://127.0.0.1:5000/

5. 如果测试成功，再扩大数量或并发""",
        "config_heading": "⚙️ 客户接入配置",
        "config_subtitle_note": "保存到 <code>{filename}</code>，主脚本下次启动时自动读取",
        "config_intro": "这里放的是客户真正需要填写的实用信息：<code>邮箱来源</code>、<code>IP / 代理</code>、<code>手机验证</code>、<code>认证 / 上传</code>。保存后会生成本地配置文件，便于客户交付和后续维护。",
        "config_saved": "客户接入配置已保存。重启 <code>main.py</code> 后将按新配置运行。",
        "config_save_error": "保存失败，请检查目录写入权限或 JSON 文件格式。",
        "tip_mail": "<strong>📧 邮箱</strong><br>客户至少要提供一种邮箱来源：本地邮箱文件、自定义邮箱、51mail，或者自定义邮箱 API。",
        "tip_proxy": "<strong>🌐 IP / 代理</strong><br>可填写固定代理地址，也可填写 IPCook 动态代理资料，或接入自定义代理 API。",
        "tip_phone": "<strong>📱 手机验证</strong><br>如果某些账号注册时需要手机号，可启用 5sim 并填写国家、运营商和 API Token。",
        "tip_upload": "<strong>🔐 认证 / 上传</strong><br>如果你要接入 8317 管理端，请填写上传接口和 Bearer Token；如果不用则可留空。",
        "cfg_mail_subtitle": "📧 邮箱配置",
        "cfg_proxy_subtitle": "🌐 IP / 代理配置",
        "cfg_phone_subtitle": "📱 手机验证 / 验证码",
        "cfg_upload_subtitle": "🔐 认证 / 上传配置",
        "cfg_summary_subtitle": "📌 当前生效配置摘要",
        "label_mail_provider": "邮箱来源类型",
        "label_email_file": "邮箱文件路径",
        "label_email_start_index": "起始邮箱索引",
        "label_imail_url": "51mail 面板地址",
        "label_imail_password": "51mail 面板密码",
        "label_imail_accounts_file": "51mail 账号文件",
        "label_email_api_create_url": "自定义邮箱 API：创建邮箱 URL",
        "label_email_api_code_url": "自定义邮箱 API：取验证码 URL",
        "label_email_api_headers_json": "自定义邮箱 API 请求头(JSON)",
        "label_email_api_create_body_json": "创建邮箱请求体(JSON)",
        "label_email_api_code_body_json": "取验证码请求体(JSON)",
        "label_email_api_email_field": "邮箱字段路径",
        "label_email_api_token_field": "邮箱 token 字段路径",
        "label_email_api_code_field": "验证码字段路径",
        "label_proxy": "固定代理 / IP",
        "label_proxy_protocol": "代理协议",
        "label_proxy_country": "代理国家",
        "label_ipcook_token": "IPCook Token",
        "label_ipcook_access_id": "IPCook Access ID",
        "label_ipcook_sub_uid": "IPCook Sub UID",
        "label_proxy_api_url": "自定义代理 API URL",
        "label_proxy_api_headers_json": "自定义代理 API 请求头(JSON)",
        "label_proxy_api_body_json": "自定义代理 API 请求体(JSON)",
        "label_proxy_api_result_field": "代理结果字段路径",
        "label_fivesim_api_token": "5sim API Token",
        "label_fivesim_country": "5sim 国家",
        "label_fivesim_operator": "5sim 运营商",
        "label_capsolver_api_key": "Capsolver API Key",
        "label_upload_api_url": "上传接口 URL",
        "label_upload_api_token": "上传 Bearer Token",
        "label_customer_notes": "详细说明 / 客户备注",
        "help_mail_provider": "当前主脚本支持的邮箱来源类型。",
        "help_email_file": "适用于 <code>local_api</code>，通常是邮箱列表或导出文件路径。",
        "help_email_start_index": "例如从第 101 个邮箱开始使用，就填 101。",
        "help_email_api_create_url": "选择 <code>http_api</code> 时使用。若填写了创建请求体 JSON，则以 POST JSON 请求；否则默认 GET。",
        "help_email_api_code_url": "支持占位符：<code>{email}</code>、<code>{token}</code>、<code>{mail_token}</code>。",
        "help_email_api_field": "可选，不填时会自动尝试常见字段名。",
        "help_proxy": "如果客户使用固定代理，直接填完整代理地址；如果使用 IPCook，可留空固定代理并填写下方 IPCook 信息。",
        "help_proxy_api_url": "支持占位符：<code>{country}</code>、<code>{protocol}</code>。若填写了请求体 JSON，则以 POST JSON 请求；否则默认 GET。",
        "help_proxy_api_result_field": "可选。不填时会自动识别 <code>proxy</code>、<code>proxy_url</code>、<code>host/port</code> 等常见字段。",
        "help_upload_api_url": "如果要把生成的 token / auth 文件同步到 8317 管理端，就填这里；不用可以留空。",
        "help_customer_notes": "建议把客户提供的邮箱格式、IP 来源、是否启用手机验证、谁负责维护等说明写在这里。",
        "ph_email_file": "/path/to/hot1000个.txt",
        "ph_imail_url": "https://ms.51mail.shop",
        "ph_imail_password": "51mail password",
        "ph_imail_accounts_file": "/path/to/imail_export.txt",
        "ph_email_api_create_url": "https://example.com/api/mail/create",
        "ph_email_api_code_url": "https://example.com/api/mail/code?email={email}&token={token}",
        "ph_email_api_headers_json": '{"Authorization":"Bearer xxx","X-App":"demo"}',
        "ph_email_api_create_body_json": '{"domain":"example.com","tag":"demo"}',
        "ph_email_api_code_body_json": '{"email":"{email}","token":"{token}"}',
        "ph_email_api_email_field": "data.email",
        "ph_email_api_token_field": "data.token",
        "ph_email_api_code_field": "data.code",
        "ph_proxy": "http://user:pass@host:port 或 socks5://user:pass@host:port",
        "ph_proxy_country": "US / FR / ID",
        "ph_ipcook_sub_uid": "可选",
        "ph_proxy_api_url": "https://example.com/api/proxy?country={country}&protocol={protocol}",
        "ph_proxy_api_headers_json": '{"Authorization":"Bearer xxx"}',
        "ph_proxy_api_body_json": '{"country":"{country}","protocol":"{protocol}"}',
        "ph_proxy_api_result_field": "data.proxy",
        "ph_fivesim_api_token": "5sim token",
        "ph_fivesim_country": "france / indonesia",
        "ph_fivesim_operator": "留空自动选择",
        "ph_capsolver_api_key": "可选",
        "ph_upload_api_url": "http://127.0.0.1:8317/v0/management/auth-files",
        "ph_upload_api_token": "管理接口 Token",
        "ph_customer_notes": "可写客户提供的邮箱说明、代理来源说明、手机验证要求、交付注意事项等",
        "checkbox_enable_ipcook_proxy": "启用 IPCook 动态代理轮换",
        "checkbox_enable_http_proxy_api": "启用自定义代理 API（启用后优先于 IPCook）",
        "checkbox_enable_fivesim": "启用 5sim 手机验证",
        "checkbox_enable_captcha_solver": "启用 Captcha 自动识别",
        "save_customer_setup": "保存客户接入配置",
        "summary_mail_provider": "邮箱来源",
        "summary_email_file": "邮箱文件 / 账号源",
        "summary_email_start_index": "起始邮箱索引",
        "summary_email_api_create_url": "自定义邮箱 API（创建）",
        "summary_email_api_code_url": "自定义邮箱 API（验证码）",
        "summary_proxy": "固定代理 / IP",
        "summary_ipcook_status": "IPCook 状态",
        "summary_http_proxy_api": "自定义代理 API",
        "summary_proxy_country_protocol": "代理国家 / 协议",
        "summary_fivesim": "5sim 手机验证",
        "summary_captcha": "Captcha 识别",
        "summary_upload": "上传接口",
        "enabled": "已启用",
        "disabled": "未启用",
        "not_configured": "未配置",
        "unknown": "未知",
        "stats_oauth_success": "OAuth 成功",
        "stats_token_files": "Token 文件",
        "stats_register_fail": "注册失败",
        "stats_success_rate": "成功率",
        "stats_proxy_total": "代理总数",
        "stats_proxy_active": "活跃代理",
        "stats_proxy_failed": "失效代理",
        "stats_total_attempts": "总尝试",
        "task_heading": "🚀 一键注册控制",
        "task_subtitle": "直接在这个页面里启动或暂停 main.py",
        "task_hint": "这里的按钮会按当前 <code>app_config.py</code> / <code>customer_setup.json</code> 配置运行注册任务。",
        "task_num_label": "本次注册数量",
        "task_workers_label": "并发线程",
        "task_start": "一键启动注册",
        "task_stop": "暂停注册",
        "task_status": "当前状态",
        "task_pid": "进程 PID",
        "task_exit_code": "退出码",
        "task_log_file": "日志文件",
        "task_message": "最近消息",
        "task_status_idle": "空闲",
        "task_status_running": "运行中",
        "task_status_stopping": "停止中",
        "task_status_finished": "已结束",
        "task_none": "暂无",
        "task_request_failed": "请求失败，请稍后重试",
        "proxy_heading": "🌐 代理池状态",
        "proxy_auto_refresh": "每 {refresh} 秒自动刷新",
        "proxy_status_active": "✅ 活跃",
        "proxy_status_failed": "❌ 失效",
        "proxy_empty": "暂无代理数据，请先运行注册脚本获取代理",
        "token_heading": "📁 最近 Token ({count} 个)",
        "table_index": "#",
        "table_email": "邮箱",
        "table_created": "创建时间",
        "table_size": "大小",
        "token_empty": "暂无 Token 文件",
        "footer_last_update": "🔄 最后更新: {time}",
        "server_visit_hint": "打开浏览器访问: http://localhost:5000",
    },
    "en": {
        "page_title": "Codex Registration Monitor",
        "page_heading": "📊 Codex Registration Monitor",
        "lang_zh": "中文",
        "lang_en": "English",
        "usage_heading": "📝 Usage Guide",
        "usage_subtitle": "You can place instructions here directly so others can use it after you publish to GitHub",
        "usage_html": """
<p>This page is used to monitor registration progress, token output, and proxy pool status in real time. Recommended workflow:</p>
<ul>
    <li>Configure runtime parameters, proxy source, and mail source in the project directory first.</li>
    <li>Start the registration task, then open this page to monitor <code>OAuth Success</code>, <code>Token Files</code>, and proxy status.</li>
    <li>If you plan to publish the project to GitHub, do not commit real tokens, account records, proxy credentials, or private data.</li>
    <li>This page is mainly for monitoring runtime status and does not require end users to fill in personal information.</li>
</ul>
""",
        "diagram_heading": "🧭 System Diagram",
        "diagram_subtitle": "Help customers quickly understand the relationship between the 5000 monitor page, the main script, and the 8317 management backend",
        "diagram_intro": "This system can be understood as follows: <code>main.py</code> handles registration and OAuth, <code>monitor.py</code> handles local monitoring, and if upload is enabled, auth files are also synced to the <code>127.0.0.1:8317</code> management backend for quota/auth-file management.",
        "diagram_node_user_title": "① Customer / Operator",
        "diagram_node_user_desc": "First modify <code>app_config.py</code> or the customer setup file to fill in mail source, proxy, output directory, and whether to upload to the 8317 management backend.",
        "diagram_node_user_meta": "Entry configuration: mail, proxy, 5sim, captcha, upload endpoint, etc.",
        "diagram_arrow_start": "↓ Load configuration and start",
        "diagram_node_main_title": "② <code>main.py</code> Main Registration Script",
        "diagram_node_main_desc": "Handles the registration flow, OTP processing, OAuth token retrieval, retries, and outputs results locally or uploads them to the management backend.",
        "diagram_node_main_meta": "Core responsibilities: registration / OAuth / token generation / proxy rotation / auth file upload",
        "diagram_arrow_local": "↓ Write local results",
        "diagram_node_files_title": "③ Local Result Files",
        "diagram_node_files_desc": "The main script writes to <code>registered_accounts.txt</code>, <code>tokens/*.json</code>, <code>proxy_pool.json</code>, and other local files.",
        "diagram_node_files_meta": "These files are the data source for the 5000 monitor page",
        "diagram_arrow_monitor": "↓ Read and display in the monitor page",
        "diagram_node_monitor_title": "④ <code>monitor.py</code> / 5000 Monitor Page",
        "diagram_node_monitor_desc": "URL: <code>http://localhost:5000/</code><br>Used to view OAuth success count, token file count, proxy pool status, and recent tokens.",
        "diagram_arrow_api": "→ Optional: upload tokens / auth files",
        "diagram_node_api_title": "⑤ CLIProxyAPI / 8317 Management Backend",
        "diagram_node_api_desc": "The main script can upload generated auth files to <code>/v0/management/auth-files</code>, then manage quota and auth files through the backend UI.",
        "diagram_node_api_meta": "Dashboard: <code>http://127.0.0.1:8317/management.html#/quota</code><br>Management API: <code>http://127.0.0.1:8317/v0/management/auth-files</code>",
        "diagram_open_quota": "Open 8317 quota dashboard",
        "diagram_note_1": "<strong>What is the 5000 page?</strong><br>It is a local monitoring dashboard that mainly reads local files. It is not the real auth-file management center.",
        "diagram_note_2": "<strong>What is the 8317 page?</strong><br>It is the CLIProxyAPI management backend, suitable for unified management of uploaded auth files, accounts, and quota.",
        "diagram_note_3": "<strong>Is 8317 mandatory?</strong><br>No. If a customer only wants local execution and local token storage, the upload endpoint can be left empty.",
        "ai_heading": "🤖 AI Quick Start Guide",
        "ai_subtitle": "Let customers or AI models read this section for faster onboarding",
        "ai_intro": "Many customers now rely on AI assistants to solve setup issues. This section provides an <code>AI-friendly</code> onboarding guide. If the customer sends this together with their mail/proxy/phone/upload details to an AI model, the model can configure the project much faster.",
        "ai_tag_customer_setup": "Edit {filename} first",
        "ai_tag_app_config": "Then check app_config.py",
        "ai_tag_config_loader": "Config loader: lib/config.py",
        "ai_tag_main": "Main runner: main.py",
        "ai_tag_monitor": "Monitor page: monitor.py",
        "ai_card_1": "<strong>What should the AI read first?</strong><br>1. Read <code>{filename}</code> first<br>2. Then <code>app_config.py</code><br>3. Check config priority in <code>lib/config.py</code><br>4. Check runtime logic in <code>main.py</code><br>5. If a new mail/proxy API needs to be integrated, prefer the generic API configuration fields added to the web UI",
        "ai_card_2": "<strong>What must the customer provide at minimum?</strong><br>- One mail source<br>- One working proxy or proxy API<br>- 5sim if phone verification is needed<br>- Capsolver if automatic captcha solving is needed<br>- Upload API URL and token if syncing to 8317 is required",
        "ai_card_3": "<strong>Recommended AI workflow</strong><br>- Do not modify core logic first<br>- Prefer updating only <code>{filename}</code><br>- After saving, run <code>python3 main.py -n 1</code> for a small test<br>- Then check <code>http://127.0.0.1:5000/</code> for results",
        "ai_prompt_heading": "📌 Suggested Prompt for AI Models",
        "ai_prompt_text": """You are assisting with the configuration of the CodexRegister project.

Please follow this order:
1. Read `{filename}`, `app_config.py`, and `lib/config.py` first
2. Do not modify core logic first; prefer configuration-only changes
3. If the customer provides a mail API, use `mail_provider=http_api`
4. If the customer provides a proxy API, enable `enable_http_proxy_api=true`
5. Map customer-provided URLs, headers, JSON bodies, and field paths to the corresponding web configuration fields
6. After saving, first run: `python3 main.py -n 1`
7. Then open: `http://127.0.0.1:5000/` to verify OAuth, tokens, and proxy status

Please output first:
- the minimum missing information the customer still needs to provide
- which configuration fields should be filled
- a config example that can be written directly into `{filename}`
- one minimal test command""",
        "ai_mail_heading": "📧 Mail API Integration Format",
        "ai_mail_text": """Recommended response format (create mailbox API):
{
  "data": {
    "email": "demo@example.com",
    "token": "mail-token-123"
  }
}

Recommended response format (OTP API):
{
  "data": {
    "code": "654321"
  }
}

Corresponding web fields:
- Mail provider type: `http_api`
- Custom Mail API: Create Mailbox URL
- Custom Mail API: OTP URL
- Custom Mail API Headers (JSON)
- Create Mailbox Body (JSON)
- OTP Body (JSON)
- Email field path, e.g. `data.email`
- Token field path, e.g. `data.token`
- OTP field path, e.g. `data.code`

Supported placeholders:
- `{email}`
- `{token}`
- `{mail_token}`""",
        "ai_proxy_heading": "🌐 Proxy API Integration Format",
        "ai_proxy_text": """Recommended response format 1 (full proxy URL):
{
  "data": {
    "proxy": "socks5://user:pass@1.2.3.4:1080"
  }
}

Recommended response format 2 (split fields):
{
  "data": {
    "host": "1.2.3.4",
    "port": 1080,
    "username": "user",
    "password": "pass"
  }
}

Corresponding web fields:
- Custom Proxy API URL
- Custom Proxy API Headers (JSON)
- Custom Proxy API Body (JSON)
- Proxy result field path, e.g. `data.proxy`
- Check: `Enable Custom Proxy API`

Supported placeholders:
- `{country}`
- `{protocol}`""",
        "ai_quick_heading": "🚀 Shortest Startup Steps",
        "ai_quick_text": """1. Ask the customer to provide:
   - mail source or mail API document
   - proxy or proxy API document
   - whether 5sim / Capsolver should be enabled
   - whether 8317 integration is required

2. Fill in the “Customer Integration Configuration” section on this page

3. Save and run:
   python3 main.py -n 1

4. Check:
   http://127.0.0.1:5000/

5. If the test succeeds, increase the amount or concurrency""",
        "config_heading": "⚙️ Customer Integration Configuration",
        "config_subtitle_note": "Saved to <code>{filename}</code>; the main script will load it on the next start",
        "config_intro": "This section contains the practical information a customer really needs to fill in: <code>mail source</code>, <code>IP / proxy</code>, <code>phone verification</code>, and <code>auth / upload</code>. Saving this generates a local config file for delivery and maintenance.",
        "config_saved": "Customer integration configuration has been saved. Restart <code>main.py</code> to apply the new settings.",
        "config_save_error": "Save failed. Please check write permissions or the JSON format.",
        "tip_mail": "<strong>📧 Mail</strong><br>The customer should provide at least one mail source: local mail file, custom mailbox, 51mail, or a custom mail API.",
        "tip_proxy": "<strong>🌐 IP / Proxy</strong><br>You can fill in a fixed proxy, IPCook dynamic proxy details, or a custom proxy API.",
        "tip_phone": "<strong>📱 Phone Verification</strong><br>If some accounts require a phone number during registration, enable 5sim and provide country/operator/token.",
        "tip_upload": "<strong>🔐 Auth / Upload</strong><br>If you need 8317 integration, fill in the upload endpoint and bearer token; otherwise leave them empty.",
        "cfg_mail_subtitle": "📧 Mail Configuration",
        "cfg_proxy_subtitle": "🌐 IP / Proxy Configuration",
        "cfg_phone_subtitle": "📱 Phone Verification / Captcha",
        "cfg_upload_subtitle": "🔐 Auth / Upload Configuration",
        "cfg_summary_subtitle": "📌 Effective Configuration Summary",
        "label_mail_provider": "Mail Provider Type",
        "label_email_file": "Mail File Path",
        "label_email_start_index": "Starting Mail Index",
        "label_imail_url": "51mail Panel URL",
        "label_imail_password": "51mail Panel Password",
        "label_imail_accounts_file": "51mail Account File",
        "label_email_api_create_url": "Custom Mail API: Create Mailbox URL",
        "label_email_api_code_url": "Custom Mail API: OTP URL",
        "label_email_api_headers_json": "Custom Mail API Headers (JSON)",
        "label_email_api_create_body_json": "Create Mailbox Body (JSON)",
        "label_email_api_code_body_json": "OTP Body (JSON)",
        "label_email_api_email_field": "Email Field Path",
        "label_email_api_token_field": "Mailbox Token Field Path",
        "label_email_api_code_field": "OTP Field Path",
        "label_proxy": "Fixed Proxy / IP",
        "label_proxy_protocol": "Proxy Protocol",
        "label_proxy_country": "Proxy Country",
        "label_ipcook_token": "IPCook Token",
        "label_ipcook_access_id": "IPCook Access ID",
        "label_ipcook_sub_uid": "IPCook Sub UID",
        "label_proxy_api_url": "Custom Proxy API URL",
        "label_proxy_api_headers_json": "Custom Proxy API Headers (JSON)",
        "label_proxy_api_body_json": "Custom Proxy API Body (JSON)",
        "label_proxy_api_result_field": "Proxy Result Field Path",
        "label_fivesim_api_token": "5sim API Token",
        "label_fivesim_country": "5sim Country",
        "label_fivesim_operator": "5sim Operator",
        "label_capsolver_api_key": "Capsolver API Key",
        "label_upload_api_url": "Upload API URL",
        "label_upload_api_token": "Upload Bearer Token",
        "label_customer_notes": "Detailed Notes / Customer Notes",
        "help_mail_provider": "Mail providers currently supported by the main script.",
        "help_email_file": "Used with <code>local_api</code>; usually a mail list or exported account file.",
        "help_email_start_index": "For example, if you want to start from the 101st mailbox, enter 101.",
        "help_email_api_create_url": "Used when <code>http_api</code> is selected. If a JSON request body is provided, a POST JSON request is sent; otherwise GET is used.",
        "help_email_api_code_url": "Supported placeholders: <code>{email}</code>, <code>{token}</code>, <code>{mail_token}</code>.",
        "help_email_api_field": "Optional. If empty, common field names will be detected automatically.",
        "help_proxy": "If the customer uses a fixed proxy, fill the full proxy URL. If IPCook is used, leave the fixed proxy blank and fill the IPCook fields below.",
        "help_proxy_api_url": "Supported placeholders: <code>{country}</code>, <code>{protocol}</code>. If a JSON request body is provided, POST JSON is used; otherwise GET is used.",
        "help_proxy_api_result_field": "Optional. If empty, common fields like <code>proxy</code>, <code>proxy_url</code>, and <code>host/port</code> will be detected automatically.",
        "help_upload_api_url": "Fill this if you want generated token/auth files to be uploaded to the 8317 backend; otherwise leave it empty.",
        "help_customer_notes": "Recommended place to record the customer’s mail format, proxy source, whether phone verification is enabled, and who is responsible for maintenance.",
        "checkbox_enable_ipcook_proxy": "Enable IPCook dynamic proxy rotation",
        "checkbox_enable_http_proxy_api": "Enable custom proxy API (takes priority over IPCook)",
        "checkbox_enable_fivesim": "Enable 5sim phone verification",
        "checkbox_enable_captcha_solver": "Enable captcha auto solving",
        "save_customer_setup": "Save Customer Integration Configuration",
        "summary_mail_provider": "Mail Provider",
        "summary_email_file": "Mail File / Account Source",
        "summary_email_start_index": "Starting Mail Index",
        "summary_email_api_create_url": "Custom Mail API (Create)",
        "summary_email_api_code_url": "Custom Mail API (OTP)",
        "summary_proxy": "Fixed Proxy / IP",
        "summary_ipcook_status": "IPCook Status",
        "summary_http_proxy_api": "Custom Proxy API",
        "summary_proxy_country_protocol": "Proxy Country / Protocol",
        "summary_fivesim": "5sim Phone Verification",
        "summary_captcha": "Captcha Solving",
        "summary_upload": "Upload Endpoint",
        "enabled": "Enabled",
        "disabled": "Disabled",
        "not_configured": "Not configured",
        "unknown": "Unknown",
        "stats_oauth_success": "OAuth Success",
        "stats_token_files": "Token Files",
        "stats_register_fail": "Registration Failures",
        "stats_success_rate": "Success Rate",
        "stats_proxy_total": "Total Proxies",
        "stats_proxy_active": "Active Proxies",
        "stats_proxy_failed": "Failed Proxies",
        "stats_total_attempts": "Total Attempts",
        "task_heading": "🚀 One-click Registration Control",
        "task_subtitle": "Start or stop main.py directly from this page",
        "task_hint": "These buttons run the registration task using the current <code>app_config.py</code> / <code>customer_setup.json</code> settings.",
        "task_num_label": "Registration Count",
        "task_workers_label": "Worker Threads",
        "task_start": "Start Registration",
        "task_stop": "Stop Registration",
        "task_status": "Status",
        "task_pid": "PID",
        "task_exit_code": "Exit Code",
        "task_log_file": "Log File",
        "task_message": "Latest Message",
        "task_status_idle": "Idle",
        "task_status_running": "Running",
        "task_status_stopping": "Stopping",
        "task_status_finished": "Finished",
        "task_none": "N/A",
        "task_request_failed": "Request failed, please try again later",
        "proxy_heading": "🌐 Proxy Pool Status",
        "proxy_auto_refresh": "Auto refresh every {refresh} seconds",
        "proxy_status_active": "✅ Active",
        "proxy_status_failed": "❌ Failed",
        "proxy_empty": "No proxy data yet. Run the registration script first to collect proxy information.",
        "token_heading": "📁 Recent Tokens ({count})",
        "table_index": "#",
        "table_email": "Email",
        "table_created": "Created",
        "table_size": "Size",
        "token_empty": "No token files yet",
        "footer_last_update": "🔄 Last update: {time}",
        "server_visit_hint": "Open in browser: http://localhost:5000",
    },
}


def get_lang():
    """获取当前语言"""
    lang = (request.args.get("lang") or "").strip().lower()
    if lang in SUPPORTED_LANGS:
        return lang
    best = request.accept_languages.best_match(SUPPORTED_LANGS)
    return best or "zh"


def build_translator(lang: str):
    """构造翻译函数"""
    lang_map = TRANSLATIONS.get(lang, TRANSLATIONS["zh"])
    fallback_map = TRANSLATIONS["zh"]

    def t(key: str, **kwargs):
        value = lang_map.get(key, fallback_map.get(key, key))
        if kwargs:
            try:
                return value.format(**kwargs)
            except Exception:
                return value
        return value

    return t


def _load_task_meta():
    data = {
        "status": "idle",
        "num": 20,
        "workers": 1,
        "pid": None,
        "last_exit_code": None,
        "message": "",
        "log_file": TASK_LOG_FILE.name,
    }
    if TASK_META_FILE.exists():
        try:
            loaded = json.loads(TASK_META_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data.update(loaded)
        except Exception:
            pass
    return data


def _save_task_meta(meta: dict):
    TASK_META_FILE.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _read_task_pid():
    if not TASK_PID_FILE.exists():
        return None
    try:
        return int(TASK_PID_FILE.read_text(encoding="utf-8").strip())
    except Exception:
        return None


def _is_registration_pid(pid):
    if not pid:
        return False
    proc_dir = Path(f"/proc/{pid}")
    if not proc_dir.exists():
        return False
    try:
        cwd = (proc_dir / "cwd").resolve()
        cmdline = (proc_dir / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="ignore")
    except Exception:
        return False
    return cwd == Path(__file__).parent and "main.py" in cmdline


def get_task_state():
    meta = _load_task_meta()
    pid = _read_task_pid()
    running = _is_registration_pid(pid)

    if running:
        meta["status"] = "running" if meta.get("status") != "stopping" else "stopping"
        meta["pid"] = pid
    else:
        if pid and TASK_PID_FILE.exists():
            try:
                TASK_PID_FILE.unlink()
            except Exception:
                pass
        if meta.get("status") in ("running", "stopping"):
            meta["status"] = "finished"
            meta["pid"] = None
            if not meta.get("message"):
                meta["message"] = "注册任务已结束"
            _save_task_meta(meta)

    meta["running"] = running
    meta["pid"] = pid if running else None
    meta["last_exit_code_display"] = (
        meta.get("last_exit_code")
        if meta.get("last_exit_code") not in (None, "")
        else "-"
    )
    return meta


def _watch_registration_process(proc):
    exit_code = proc.wait()
    meta = _load_task_meta()
    meta["status"] = "finished"
    meta["pid"] = None
    meta["last_exit_code"] = exit_code
    meta["message"] = f"注册任务已结束，退出码 {exit_code}"
    _save_task_meta(meta)
    if TASK_PID_FILE.exists():
        try:
            current_pid = int(TASK_PID_FILE.read_text(encoding="utf-8").strip())
        except Exception:
            current_pid = None
        if current_pid == proc.pid:
            try:
                TASK_PID_FILE.unlink()
            except Exception:
                pass


def start_registration_task(num, workers):
    snapshot = get_task_state()
    if snapshot.get("running"):
        return False, f"已有注册任务在运行中，PID={snapshot.get('pid')}"

    num = max(1, _safe_int(num, 20))
    workers = max(1, _safe_int(workers, 1))

    with open(TASK_LOG_FILE, "a", encoding="utf-8") as log_file:
        log_file.write(
            f"\n==== {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} 启动注册任务 num={num} workers={workers} ====\n"
        )

    log_handle = open(TASK_LOG_FILE, "a", encoding="utf-8")
    proc = subprocess.Popen(
        ["python3", "-u", "main.py", "-n", str(num), "-w", str(workers)],
        cwd=str(Path(__file__).parent),
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
        env={**os.environ, "PYTHONUNBUFFERED": "1"},
    )

    TASK_PID_FILE.write_text(str(proc.pid), encoding="utf-8")
    meta = _load_task_meta()
    meta.update(
        {
            "status": "running",
            "num": num,
            "workers": workers,
            "pid": proc.pid,
            "last_exit_code": None,
            "message": f"已启动注册任务：数量 {num}，并发 {workers}",
            "log_file": TASK_LOG_FILE.name,
        }
    )
    _save_task_meta(meta)

    watcher = threading.Thread(
        target=_watch_registration_process,
        args=(proc,),
        daemon=True,
    )
    watcher.start()
    return True, meta["message"]


def stop_registration_task():
    snapshot = get_task_state()
    pid = snapshot.get("pid")
    if not snapshot.get("running") or not pid:
        return False, "当前没有运行中的注册任务"

    meta = _load_task_meta()
    meta["status"] = "stopping"
    meta["message"] = f"正在停止注册任务，PID={pid}"
    _save_task_meta(meta)

    try:
        os.killpg(pid, signal.SIGTERM)
    except Exception:
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception as exc:
            return False, f"停止失败：{exc}"

    for _ in range(10):
        if not _is_registration_pid(pid):
            meta = _load_task_meta()
            meta["status"] = "finished"
            meta["pid"] = None
            if meta.get("last_exit_code") in (None, ""):
                meta["last_exit_code"] = -15
            meta["message"] = "注册任务已停止"
            _save_task_meta(meta)
            if TASK_PID_FILE.exists():
                try:
                    TASK_PID_FILE.unlink()
                except Exception:
                    pass
            return True, "注册任务已停止"
        time.sleep(0.5)

    try:
        os.killpg(pid, signal.SIGKILL)
    except Exception:
        try:
            os.kill(pid, signal.SIGKILL)
        except Exception:
            pass

    meta = _load_task_meta()
    meta["status"] = "finished"
    meta["pid"] = None
    meta["last_exit_code"] = -9
    meta["message"] = "注册任务已强制停止"
    _save_task_meta(meta)
    if TASK_PID_FILE.exists():
        try:
            TASK_PID_FILE.unlink()
        except Exception:
            pass
    return True, "注册任务已强制停止"


def get_stats():
    """获取统计数据"""
    stats = {
        "total_tokens": 0,
        "oauth_success": 0,
        "oauth_fail": 0,
        "register_fail": 0,
        "exception": 0,
        "last_update": datetime.now().strftime("%H:%M:%S"),
    }

    # 统计Token文件
    if TOKENS_DIR.exists():
        tokens = list(TOKENS_DIR.glob("*.json"))
        stats["total_tokens"] = len(tokens)

    # 统计账号记录
    if ACCOUNTS_FILE.exists():
        with open(ACCOUNTS_FILE, 'r', encoding='utf-8') as f:
            for line in f:
                if "oauth=ok" in line:
                    stats["oauth_success"] += 1
                elif "oauth=fail" in line or "OAuth失败" in line:
                    stats["oauth_fail"] += 1
                elif "register=fail" in line:
                    stats["register_fail"] += 1
                elif "exception" in line:
                    stats["exception"] += 1

    stats["total_attempts"] = (
        stats["oauth_success"] +
        stats["oauth_fail"] +
        stats["register_fail"] +
        stats["exception"]
    )

    if stats["total_attempts"] > 0:
        stats["success_rate"] = f"{stats['oauth_success'] / stats['total_attempts'] * 100:.1f}%"
    else:
        stats["success_rate"] = "0%"

    return stats


def get_recent_tokens(limit=20):
    """获取最近的Token"""
    tokens = []

    if TOKENS_DIR.exists():
        token_files = sorted(
            TOKENS_DIR.glob("*.json"),
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )[:limit]

        for tf in token_files:
            try:
                with open(tf, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                email = data.get('email', tf.stem)
                created = datetime.fromtimestamp(tf.stat().st_mtime)

                tokens.append({
                    "email": email,
                    "created": created.strftime("%m-%d %H:%M"),
                    "size": tf.stat().st_size,
                })
            except:
                tokens.append({
                    "email": tf.stem,
                    "created": "",
                    "size": 0,
                })

    return tokens


def get_proxy_pool():
    """获取代理池状态"""
    proxies = []

    if PROXY_POOL_FILE.exists():
        try:
            with open(PROXY_POOL_FILE, 'r', encoding='utf-8') as f:
                proxies = json.load(f)
        except:
            pass

    # 只返回活跃代理
    active = [p for p in proxies if p.get("status") == "active"]
    failed = [p for p in proxies if p.get("status") == "failed"]

    return {
        "total": len(proxies),
        "active": len(active),
        "failed": len(failed),
        "proxies": proxies[:10],  # 只显示前10个
    }


def _safe_int(value, default=0):
    """安全转换整数"""
    try:
        return int(str(value).strip())
    except Exception:
        return default


def mask_secret(value):
    """隐藏敏感字段"""
    value = str(value or "").strip()
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:3]}***{value[-3:]}"


def mask_proxy(value):
    """隐藏代理中的账号密码"""
    value = str(value or "").strip()
    if not value:
        return ""
    if "@" in value and "://" in value:
        scheme, rest = value.split("://", 1)
        creds, host = rest.split("@", 1)
        if ":" in creds:
            user = creds.split(":", 1)[0]
            return f"{scheme}://{user}:***@{host}"
    return value


def load_customer_setup():
    """读取客户接入配置，默认取当前运行配置"""
    runtime = load_config()
    data = {
        "mail_provider": str(runtime.get("mail_provider", "local_api") or "local_api"),
        "email_file": str(runtime.get("email_file", "") or ""),
        "email_start_index": _safe_int(runtime.get("email_start_index", 101), 101),
        "imail_url": str(runtime.get("imail_url", "") or ""),
        "imail_password": str(runtime.get("imail_password", "") or ""),
        "imail_accounts_file": str(runtime.get("imail_accounts_file", "") or ""),
        "email_api_create_url": str(runtime.get("email_api_create_url", "") or ""),
        "email_api_code_url": str(runtime.get("email_api_code_url", "") or ""),
        "email_api_headers_json": str(runtime.get("email_api_headers_json", "") or ""),
        "email_api_create_body_json": str(runtime.get("email_api_create_body_json", "") or ""),
        "email_api_code_body_json": str(runtime.get("email_api_code_body_json", "") or ""),
        "email_api_email_field": str(runtime.get("email_api_email_field", "") or ""),
        "email_api_token_field": str(runtime.get("email_api_token_field", "") or ""),
        "email_api_code_field": str(runtime.get("email_api_code_field", "") or ""),
        "proxy": str(runtime.get("proxy", "") or ""),
        "proxy_protocol": str(runtime.get("proxy_protocol", "socks5") or "socks5"),
        "proxy_country": str(runtime.get("proxy_country", "US") or "US"),
        "ipcook_token": str(runtime.get("ipcook_token", "") or ""),
        "ipcook_access_id": _safe_int(runtime.get("ipcook_access_id", 0), 0),
        "ipcook_sub_uid": str(runtime.get("ipcook_sub_uid", "") or ""),
        "enable_ipcook_proxy": as_bool(runtime.get("enable_ipcook_proxy")),
        "proxy_api_url": str(runtime.get("proxy_api_url", "") or ""),
        "proxy_api_headers_json": str(runtime.get("proxy_api_headers_json", "") or ""),
        "proxy_api_body_json": str(runtime.get("proxy_api_body_json", "") or ""),
        "proxy_api_result_field": str(runtime.get("proxy_api_result_field", "") or ""),
        "enable_http_proxy_api": as_bool(runtime.get("enable_http_proxy_api")),
        "fivesim_api_token": str(runtime.get("5sim_api_token", "") or ""),
        "fivesim_country": str(runtime.get("5sim_country", "france") or "france"),
        "fivesim_operator": str(runtime.get("5sim_operator", "") or ""),
        "enable_fivesim": as_bool(runtime.get("enable_5sim")),
        "capsolver_api_key": str(runtime.get("capsolver_api_key", "") or ""),
        "enable_captcha_solver": as_bool(runtime.get("enable_captcha_solver")),
        "upload_api_url": str(runtime.get("upload_api_url", "") or ""),
        "upload_api_token": str(runtime.get("upload_api_token", "") or ""),
        "customer_notes": "",
    }

    if CUSTOMER_SETUP_FILE.exists():
        try:
            with open(CUSTOMER_SETUP_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                alias_keys = {
                    "fivesim_api_token": "5sim_api_token",
                    "fivesim_country": "5sim_country",
                    "fivesim_operator": "5sim_operator",
                    "enable_fivesim": "enable_5sim",
                }
                for key in data:
                    source_key = key if key in saved else alias_keys.get(key)
                    if not source_key or source_key not in saved:
                        continue
                    if isinstance(data[key], bool):
                        data[key] = bool(saved.get(source_key))
                    elif isinstance(data[key], int):
                        data[key] = _safe_int(saved.get(source_key), data[key])
                    else:
                        data[key] = str(saved.get(source_key) or "")
        except Exception:
            pass

    return data


def save_customer_setup(form):
    """保存客户接入配置"""
    data = {
        "mail_provider": form.get("mail_provider", "local_api").strip() or "local_api",
        "email_file": form.get("email_file", "").strip(),
        "email_start_index": _safe_int(form.get("email_start_index", "101"), 101),
        "imail_url": form.get("imail_url", "").strip(),
        "imail_password": form.get("imail_password", "").strip(),
        "imail_accounts_file": form.get("imail_accounts_file", "").strip(),
        "email_api_create_url": form.get("email_api_create_url", "").strip(),
        "email_api_code_url": form.get("email_api_code_url", "").strip(),
        "email_api_headers_json": form.get("email_api_headers_json", "").strip(),
        "email_api_create_body_json": form.get("email_api_create_body_json", "").strip(),
        "email_api_code_body_json": form.get("email_api_code_body_json", "").strip(),
        "email_api_email_field": form.get("email_api_email_field", "").strip(),
        "email_api_token_field": form.get("email_api_token_field", "").strip(),
        "email_api_code_field": form.get("email_api_code_field", "").strip(),
        "proxy": form.get("proxy", "").strip(),
        "proxy_protocol": form.get("proxy_protocol", "socks5").strip() or "socks5",
        "proxy_country": form.get("proxy_country", "US").strip() or "US",
        "ipcook_token": form.get("ipcook_token", "").strip(),
        "ipcook_access_id": _safe_int(form.get("ipcook_access_id", "0"), 0),
        "ipcook_sub_uid": form.get("ipcook_sub_uid", "").strip(),
        "enable_ipcook_proxy": form.get("enable_ipcook_proxy") == "on",
        "proxy_api_url": form.get("proxy_api_url", "").strip(),
        "proxy_api_headers_json": form.get("proxy_api_headers_json", "").strip(),
        "proxy_api_body_json": form.get("proxy_api_body_json", "").strip(),
        "proxy_api_result_field": form.get("proxy_api_result_field", "").strip(),
        "enable_http_proxy_api": form.get("enable_http_proxy_api") == "on",
        "5sim_api_token": form.get("fivesim_api_token", "").strip(),
        "5sim_country": form.get("fivesim_country", "france").strip() or "france",
        "5sim_operator": form.get("fivesim_operator", "").strip(),
        "enable_5sim": form.get("enable_fivesim") == "on",
        "capsolver_api_key": form.get("capsolver_api_key", "").strip(),
        "enable_captcha_solver": form.get("enable_captcha_solver") == "on",
        "upload_api_url": form.get("upload_api_url", "").strip(),
        "upload_api_token": form.get("upload_api_token", "").strip(),
        "customer_notes": form.get("customer_notes", "").strip(),
    }

    with open(CUSTOMER_SETUP_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    return data


def get_effective_config_summary():
    """获取当前真正生效的配置摘要"""
    config = load_config()
    return {
        "mail_provider": str(config.get("mail_provider", "local_api") or "local_api"),
        "email_file": str(config.get("email_file", "") or ""),
        "email_start_index": _safe_int(config.get("email_start_index", 101), 101),
        "email_api_create_url": str(config.get("email_api_create_url", "") or ""),
        "email_api_code_url": str(config.get("email_api_code_url", "") or ""),
        "proxy": mask_proxy(config.get("proxy", "")),
        "enable_ipcook_proxy": as_bool(config.get("enable_ipcook_proxy")),
        "enable_http_proxy_api": as_bool(config.get("enable_http_proxy_api")),
        "proxy_api_url": str(config.get("proxy_api_url", "") or ""),
        "proxy_country": str(config.get("proxy_country", "US") or "US"),
        "proxy_protocol": str(config.get("proxy_protocol", "socks5") or "socks5"),
        "enable_fivesim": as_bool(config.get("enable_5sim")),
        "fivesim_api_token": mask_secret(config.get("5sim_api_token", "")),
        "enable_captcha_solver": as_bool(config.get("enable_captcha_solver")),
        "capsolver_api_key": mask_secret(config.get("capsolver_api_key", "")),
        "upload_api_url": str(config.get("upload_api_url", "") or ""),
        "upload_api_token": mask_secret(config.get("upload_api_token", "")),
    }


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="{{ 'zh-CN' if lang == 'zh' else 'en' }}">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{ t('page_title') }}</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
            min-height: 100vh;
            color: #fff;
            padding: 20px;
        }

        .container {
            max-width: 1200px;
            margin: 0 auto;
        }

        .topbar {
            display: flex;
            justify-content: flex-end;
            margin-bottom: 16px;
        }

        .lang-switch {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            padding: 6px 8px;
            border-radius: 999px;
            background: rgba(255, 255, 255, 0.06);
            border: 1px solid rgba(255, 255, 255, 0.08);
        }

        .lang-link {
            color: #cbd5e1;
            text-decoration: none;
            padding: 6px 12px;
            border-radius: 999px;
            font-size: 13px;
            transition: background 0.2s ease, color 0.2s ease;
        }

        .lang-link:hover {
            background: rgba(255, 255, 255, 0.08);
            color: #fff;
        }

        .lang-link.active {
            background: linear-gradient(90deg, #06b6d4, #3b82f6);
            color: #fff;
        }

        h1 {
            text-align: center;
            margin-bottom: 30px;
            color: #00d4ff;
            text-shadow: 0 0 20px rgba(0, 212, 255, 0.5);
        }

        h2 {
            margin-bottom: 15px;
            color: #00d4ff;
            font-size: 18px;
        }

        .stats-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }

        .stat-card {
            background: rgba(255, 255, 255, 0.1);
            border-radius: 15px;
            padding: 25px;
            text-align: center;
            backdrop-filter: blur(10px);
            border: 1px solid rgba(255, 255, 255, 0.1);
            transition: transform 0.3s;
        }

        .stat-card:hover {
            transform: translateY(-5px);
        }

        .stat-value {
            font-size: 3em;
            font-weight: bold;
            margin-bottom: 10px;
        }

        .stat-label {
            color: #aaa;
            font-size: 14px;
            text-transform: uppercase;
            letter-spacing: 1px;
        }

        .stat-card.success .stat-value { color: #00ff88; }
        .stat-card.oauth .stat-value { color: #00d4ff; }
        .stat-card.fail .stat-value { color: #ff6b6b; }
        .stat-card.rate .stat-value { color: #ffd93d; }
        .stat-card.proxy .stat-value { color: #a855f7; }
        .stat-card.proxy-active .stat-value { color: #22c55e; }
        .stat-card.proxy-fail .stat-value { color: #ef4444; }

        .card-section {
            background: rgba(255, 255, 255, 0.05);
            border-radius: 15px;
            padding: 20px;
            margin-bottom: 20px;
            backdrop-filter: blur(10px);
        }

        .guide-box {
            line-height: 1.8;
            color: #d1d5db;
        }

        .guide-box ul {
            margin: 10px 0 0 20px;
        }

        .guide-box code {
            background: rgba(255, 255, 255, 0.08);
            padding: 2px 6px;
            border-radius: 6px;
            color: #7dd3fc;
        }

        .diagram-intro {
            color: #cbd5e1;
            line-height: 1.8;
            margin-bottom: 18px;
        }

        .diagram-flow {
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 12px;
        }

        .diagram-node {
            width: min(100%, 860px);
            padding: 16px 18px;
            border-radius: 14px;
            border: 1px solid rgba(255, 255, 255, 0.14);
            background: rgba(15, 23, 42, 0.55);
            box-shadow: 0 10px 30px rgba(0, 0, 0, 0.18);
        }

        .diagram-node.user {
            background: linear-gradient(135deg, rgba(14, 165, 233, 0.22), rgba(59, 130, 246, 0.12));
        }

        .diagram-node.main {
            background: linear-gradient(135deg, rgba(34, 197, 94, 0.20), rgba(6, 182, 212, 0.10));
        }

        .diagram-node.files {
            background: linear-gradient(135deg, rgba(168, 85, 247, 0.18), rgba(99, 102, 241, 0.10));
        }

        .diagram-node.monitor {
            background: linear-gradient(135deg, rgba(245, 158, 11, 0.18), rgba(249, 115, 22, 0.10));
        }

        .diagram-node.api {
            background: linear-gradient(135deg, rgba(239, 68, 68, 0.18), rgba(236, 72, 153, 0.10));
        }

        .diagram-title {
            font-size: 17px;
            font-weight: 700;
            color: #f8fafc;
            margin-bottom: 6px;
        }

        .diagram-meta {
            font-size: 13px;
            color: #93c5fd;
            margin-top: 6px;
            line-height: 1.7;
            word-break: break-word;
        }

        .diagram-desc {
            color: #dbeafe;
            line-height: 1.75;
            font-size: 14px;
        }

        .diagram-arrow {
            color: #7dd3fc;
            font-size: 14px;
            font-weight: 600;
            letter-spacing: 0.5px;
        }

        .diagram-branches {
            width: 100%;
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 18px;
            align-items: stretch;
        }

        .diagram-branch {
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 12px;
        }

        .diagram-link {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            margin-top: 10px;
            padding: 10px 14px;
            border-radius: 10px;
            color: #fff;
            text-decoration: none;
            background: linear-gradient(90deg, #0ea5e9, #3b82f6);
            font-size: 13px;
            font-weight: 600;
        }

        .diagram-link:hover {
            filter: brightness(1.08);
        }

        .diagram-notes {
            margin-top: 18px;
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
            gap: 12px;
        }

        .diagram-note {
            border-radius: 12px;
            padding: 14px;
            background: rgba(255, 255, 255, 0.04);
            color: #cbd5e1;
            line-height: 1.7;
            font-size: 14px;
        }

        .diagram-note strong {
            color: #f8fafc;
        }

        .notice {
            padding: 12px 14px;
            border-radius: 10px;
            margin: 12px 0 16px;
            font-size: 14px;
        }

        .notice.success {
            background: rgba(34, 197, 94, 0.15);
            border: 1px solid rgba(34, 197, 94, 0.35);
            color: #86efac;
        }

        .notice.error {
            background: rgba(239, 68, 68, 0.15);
            border: 1px solid rgba(239, 68, 68, 0.35);
            color: #fca5a5;
        }

        .config-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
            gap: 12px;
            margin-top: 16px;
        }

        .config-tip {
            border-radius: 12px;
            padding: 14px;
            background: rgba(255, 255, 255, 0.04);
            color: #cbd5e1;
            line-height: 1.75;
            font-size: 14px;
        }

        .config-tip strong {
            color: #f8fafc;
        }

        .config-subtitle {
            margin-top: 20px;
            margin-bottom: 12px;
            color: #7dd3fc;
            font-size: 15px;
            font-weight: 700;
        }

        .form-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 15px;
        }

        .form-group {
            display: flex;
            flex-direction: column;
            gap: 8px;
        }

        .form-group label {
            color: #cbd5e1;
            font-size: 14px;
        }

        .form-group input,
        .form-group textarea,
        .form-group select {
            width: 100%;
            padding: 12px 14px;
            border-radius: 10px;
            border: 1px solid rgba(255, 255, 255, 0.12);
            background: rgba(15, 23, 42, 0.65);
            color: #fff;
            outline: none;
            font-size: 14px;
        }

        .form-group input:focus,
        .form-group textarea:focus,
        .form-group select:focus {
            border-color: #38bdf8;
            box-shadow: 0 0 0 3px rgba(56, 189, 248, 0.12);
        }

        .form-group textarea {
            min-height: 130px;
            resize: vertical;
        }

        .helper-text {
            color: #94a3b8;
            font-size: 12px;
            line-height: 1.6;
        }

        .checkbox-row {
            display: flex;
            align-items: center;
            gap: 10px;
            margin-top: 10px;
            color: #e2e8f0;
            font-size: 14px;
        }

        .checkbox-row input {
            width: 16px;
            height: 16px;
            accent-color: #38bdf8;
        }

        .full-width {
            grid-column: 1 / -1;
        }

        .button-row {
            margin-top: 18px;
            display: flex;
            justify-content: flex-end;
        }

        .save-btn {
            border: none;
            border-radius: 10px;
            padding: 12px 22px;
            font-size: 14px;
            font-weight: 600;
            cursor: pointer;
            background: linear-gradient(90deg, #06b6d4, #3b82f6);
            color: #fff;
        }

        .save-btn:hover {
            filter: brightness(1.08);
        }

        .task-control-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
            gap: 15px;
            margin-top: 16px;
        }

        .task-btn-row {
            margin-top: 18px;
            display: flex;
            gap: 12px;
            flex-wrap: wrap;
        }

        .task-btn {
            border: none;
            border-radius: 10px;
            padding: 12px 22px;
            font-size: 14px;
            font-weight: 700;
            cursor: pointer;
            color: #fff;
        }

        .task-btn.start {
            background: linear-gradient(90deg, #16a34a, #22c55e);
        }

        .task-btn.stop {
            background: linear-gradient(90deg, #dc2626, #ef4444);
        }

        .task-btn:hover {
            filter: brightness(1.08);
        }

        .summary-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
            gap: 15px;
            margin-top: 20px;
        }

        .summary-item {
            background: rgba(255, 255, 255, 0.04);
            border-radius: 12px;
            padding: 14px;
        }

        .summary-label {
            color: #94a3b8;
            font-size: 12px;
            text-transform: uppercase;
            margin-bottom: 6px;
        }

        .summary-value {
            color: #f8fafc;
            line-height: 1.7;
            word-break: break-word;
            font-size: 14px;
        }

        .ai-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
            gap: 15px;
            margin-top: 16px;
        }

        .ai-card {
            border-radius: 12px;
            padding: 15px;
            background: rgba(255, 255, 255, 0.04);
            line-height: 1.75;
            color: #cbd5e1;
            font-size: 14px;
        }

        .ai-card strong {
            color: #f8fafc;
        }

        .ai-block {
            margin-top: 14px;
            padding: 14px;
            border-radius: 12px;
            background: rgba(15, 23, 42, 0.72);
            border: 1px solid rgba(255, 255, 255, 0.08);
            color: #dbeafe;
            font-size: 13px;
            line-height: 1.75;
            white-space: pre-wrap;
            word-break: break-word;
            overflow-x: auto;
        }

        .mini-tag {
            display: inline-block;
            margin-right: 8px;
            margin-bottom: 8px;
            padding: 6px 10px;
            border-radius: 999px;
            background: rgba(14, 165, 233, 0.16);
            color: #7dd3fc;
            font-size: 12px;
        }

        .token-list table {
            width: 100%;
            border-collapse: collapse;
        }

        th, td {
            padding: 12px;
            text-align: left;
            border-bottom: 1px solid rgba(255, 255, 255, 0.1);
        }

        th {
            color: #888;
            font-weight: 500;
            text-transform: uppercase;
            font-size: 12px;
        }

        tr:hover {
            background: rgba(255, 255, 255, 0.05);
        }

        .email {
            font-family: monospace;
            color: #00d4ff;
        }

        .time {
            color: #888;
        }

        .proxy-grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
            gap: 15px;
        }

        .proxy-card {
            background: rgba(255, 255, 255, 0.05);
            border-radius: 10px;
            padding: 15px;
            border-left: 4px solid;
        }

        .proxy-card.active {
            border-left-color: #22c55e;
        }

        .proxy-card.failed {
            border-left-color: #ef4444;
        }

        .proxy-ip {
            font-family: monospace;
            font-size: 16px;
            margin-bottom: 5px;
        }

        .proxy-info {
            font-size: 12px;
            color: #888;
        }

        .proxy-status {
            display: inline-block;
            padding: 2px 8px;
            border-radius: 4px;
            font-size: 11px;
            margin-top: 5px;
        }

        .status-active {
            background: rgba(34, 197, 94, 0.2);
            color: #22c55e;
        }

        .status-failed {
            background: rgba(239, 68, 68, 0.2);
            color: #ef4444;
        }

        .footer {
            text-align: center;
            margin-top: 30px;
            color: #666;
            font-size: 12px;
        }

        .progress-bar {
            height: 8px;
            background: rgba(255, 255, 255, 0.1);
            border-radius: 4px;
            margin-top: 15px;
            overflow: hidden;
        }

        .progress-fill {
            height: 100%;
            background: linear-gradient(90deg, #00ff88, #00d4ff);
            border-radius: 4px;
            transition: width 0.5s;
        }

        @keyframes pulse {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.5; }
        }

        .updating {
            animation: pulse 1s infinite;
        }

        .section-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 15px;
            border-bottom: 1px solid rgba(255, 255, 255, 0.1);
            padding-bottom: 10px;
        }

        @media (max-width: 900px) {
            .topbar {
                justify-content: center;
            }

            .diagram-branches {
                grid-template-columns: 1fr;
            }
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="topbar">
            <div class="lang-switch">
                <a class="lang-link {{ 'active' if lang == 'zh' else '' }}" href="{{ url_for('index', lang='zh') }}">{{ t('lang_zh') }}</a>
                <a class="lang-link {{ 'active' if lang == 'en' else '' }}" href="{{ url_for('index', lang='en') }}">{{ t('lang_en') }}</a>
            </div>
        </div>

        <h1>{{ t('page_heading') }}</h1>

        <div class="card-section">
            <div class="section-header">
                <h2>{{ t('usage_heading') }}</h2>
                <span style="color: #888; font-size: 12px;">{{ t('usage_subtitle') }}</span>
            </div>

            <div class="guide-box">{{ t('usage_html')|safe }}</div>
        </div>
        </div>
        <div class="card-section">
            <div class="section-header">
                <h2>{{ t('diagram_heading') }}</h2>
                <span style="color: #888; font-size: 12px;">{{ t('diagram_subtitle') }}</span>
            </div>

            <div class="diagram-intro">{{ t('diagram_intro')|safe }}</div>

            <div class="diagram-flow">
                <div class="diagram-node user">
                    <div class="diagram-title">{{ t('diagram_node_user_title')|safe }}</div>
                    <div class="diagram-desc">{{ t('diagram_node_user_desc')|safe }}</div>
                    <div class="diagram-meta">{{ t('diagram_node_user_meta')|safe }}</div>
                </div>

                <div class="diagram-arrow">{{ t('diagram_arrow_start') }}</div>

                <div class="diagram-node main">
                    <div class="diagram-title">{{ t('diagram_node_main_title')|safe }}</div>
                    <div class="diagram-desc">{{ t('diagram_node_main_desc')|safe }}</div>
                    <div class="diagram-meta">{{ t('diagram_node_main_meta')|safe }}</div>
                </div>

                <div class="diagram-branches">
                    <div class="diagram-branch">
                        <div class="diagram-arrow">{{ t('diagram_arrow_local') }}</div>
                        <div class="diagram-node files">
                            <div class="diagram-title">{{ t('diagram_node_files_title')|safe }}</div>
                            <div class="diagram-desc">{{ t('diagram_node_files_desc')|safe }}</div>
                            <div class="diagram-meta">{{ t('diagram_node_files_meta')|safe }}</div>
                        </div>

                        <div class="diagram-arrow">{{ t('diagram_arrow_monitor') }}</div>
                        <div class="diagram-node monitor">
                            <div class="diagram-title">{{ t('diagram_node_monitor_title')|safe }}</div>
                            <div class="diagram-desc">{{ t('diagram_node_monitor_desc')|safe }}</div>
                        </div>
                    </div>

                    <div class="diagram-branch">
                        <div class="diagram-arrow">{{ t('diagram_arrow_api') }}</div>
                        <div class="diagram-node api">
                            <div class="diagram-title">{{ t('diagram_node_api_title')|safe }}</div>
                            <div class="diagram-desc">{{ t('diagram_node_api_desc')|safe }}</div>
                            <div class="diagram-meta">{{ t('diagram_node_api_meta')|safe }}</div>
                            <a class="diagram-link" href="http://127.0.0.1:8317/management.html#/quota" target="_blank" rel="noopener noreferrer">
                                {{ t('diagram_open_quota') }}
                            </a>
                        </div>
                    </div>
                </div>
            </div>

            <div class="diagram-notes">
                <div class="diagram-note">{{ t('diagram_note_1')|safe }}</div>
                <div class="diagram-note">{{ t('diagram_note_2')|safe }}</div>
                <div class="diagram-note">{{ t('diagram_note_3')|safe }}</div>
            </div>
        </div>
        </div>
        <div class="card-section">
            <div class="section-header">
                <h2>{{ t('ai_heading') }}</h2>
                <span style="color: #888; font-size: 12px;">{{ t('ai_subtitle') }}</span>
            </div>

            <div class="guide-box">
                <p>{{ t('ai_intro')|safe }}</p>
            </div>

            <div style="margin-top: 14px;">
                <span class="mini-tag">{{ t('ai_tag_customer_setup', filename=customer_setup_filename) }}</span>
                <span class="mini-tag">{{ t('ai_tag_app_config') }}</span>
                <span class="mini-tag">{{ t('ai_tag_config_loader') }}</span>
                <span class="mini-tag">{{ t('ai_tag_main') }}</span>
                <span class="mini-tag">{{ t('ai_tag_monitor') }}</span>
            </div>

            <div class="ai-grid">
                <div class="ai-card">{{ t('ai_card_1', filename=customer_setup_filename)|safe }}</div>
                <div class="ai-card">{{ t('ai_card_2')|safe }}</div>
                <div class="ai-card">{{ t('ai_card_3', filename=customer_setup_filename)|safe }}</div>
            </div>

            <div class="config-subtitle">{{ t('ai_prompt_heading') }}</div>
            <pre class="ai-block">{{ t('ai_prompt_text', filename=customer_setup_filename) }}</pre>

            <div class="config-subtitle">{{ t('ai_mail_heading') }}</div>
            <pre class="ai-block">{{ t('ai_mail_text') }}</pre>

            <div class="config-subtitle">{{ t('ai_proxy_heading') }}</div>
            <pre class="ai-block">{{ t('ai_proxy_text') }}</pre>

            <div class="config-subtitle">{{ t('ai_quick_heading') }}</div>
            <pre class="ai-block">{{ t('ai_quick_text') }}</pre>
        </div>

        <div class="card-section">
            <div class="section-header">
                <h2>{{ t('config_heading') }}</h2>
                <span style="color: #888; font-size: 12px;">{{ t('config_subtitle_note', filename=customer_setup_filename)|safe }}</span>
            </div>

            <div class="guide-box">
                <p>{{ t('config_intro')|safe }}</p>
            </div>

            {% if save_status == 'success' %}
            <div class="notice success">{{ t('config_saved')|safe }}</div>
            {% elif save_status == 'error' %}
            <div class="notice error">{{ t('config_save_error') }}</div>
            {% endif %}

            <div class="config-grid">
                <div class="config-tip">{{ t('tip_mail')|safe }}</div>
                <div class="config-tip">{{ t('tip_proxy')|safe }}</div>
                <div class="config-tip">{{ t('tip_phone')|safe }}</div>
                <div class="config-tip">{{ t('tip_upload')|safe }}</div>
            </div>

            <form method="post" action="{{ url_for('save_customer_setup_route') }}">
                <input type="hidden" name="lang" value="{{ lang }}">

                <div class="config-subtitle">{{ t('cfg_mail_subtitle') }}</div>
                <div class="form-grid">
                    <div class="form-group">
                        <label for="mail_provider">{{ t('label_mail_provider') }}</label>
                        <select id="mail_provider" name="mail_provider">
                            <option value="local_api" {% if customer_setup.mail_provider == 'local_api' %}selected{% endif %}>local_api</option>
                            <option value="custom" {% if customer_setup.mail_provider == 'custom' %}selected{% endif %}>custom</option>
                            <option value="51mail" {% if customer_setup.mail_provider == '51mail' %}selected{% endif %}>51mail</option>
                            <option value="duckmail" {% if customer_setup.mail_provider == 'duckmail' %}selected{% endif %}>duckmail</option>
                            <option value="mailtm" {% if customer_setup.mail_provider in ['mailtm', 'mail_tm'] %}selected{% endif %}>mailtm</option>
                            <option value="guerrilla" {% if customer_setup.mail_provider == 'guerrilla' %}selected{% endif %}>guerrilla</option>
                            <option value="http_api" {% if customer_setup.mail_provider == 'http_api' %}selected{% endif %}>http_api</option>
                        </select>
                        <div class="helper-text">{{ t('help_mail_provider') }}</div>
                    </div>

                    <div class="form-group">
                        <label for="email_file">{{ t('label_email_file') }}</label>
                        <input id="email_file" name="email_file" type="text" placeholder="{{ t('ph_email_file') }}" value="{{ customer_setup.email_file }}">
                        <div class="helper-text">{{ t('help_email_file')|safe }}</div>
                    </div>

                    <div class="form-group">
                        <label for="email_start_index">{{ t('label_email_start_index') }}</label>
                        <input id="email_start_index" name="email_start_index" type="number" min="1" value="{{ customer_setup.email_start_index }}">
                        <div class="helper-text">{{ t('help_email_start_index') }}</div>
                    </div>

                    <div class="form-group">
                        <label for="imail_url">{{ t('label_imail_url') }}</label>
                        <input id="imail_url" name="imail_url" type="text" placeholder="{{ t('ph_imail_url') }}" value="{{ customer_setup.imail_url }}">
                    </div>

                    <div class="form-group">
                        <label for="imail_password">{{ t('label_imail_password') }}</label>
                        <input id="imail_password" name="imail_password" type="password" placeholder="{{ t('ph_imail_password') }}" value="{{ customer_setup.imail_password }}">
                    </div>

                    <div class="form-group">
                        <label for="imail_accounts_file">{{ t('label_imail_accounts_file') }}</label>
                        <input id="imail_accounts_file" name="imail_accounts_file" type="text" placeholder="{{ t('ph_imail_accounts_file') }}" value="{{ customer_setup.imail_accounts_file }}">
                    </div>

                    <div class="form-group full-width">
                        <label for="email_api_create_url">{{ t('label_email_api_create_url') }}</label>
                        <input id="email_api_create_url" name="email_api_create_url" type="text" placeholder="{{ t('ph_email_api_create_url') }}" value="{{ customer_setup.email_api_create_url }}">
                        <div class="helper-text">{{ t('help_email_api_create_url')|safe }}</div>
                    </div>

                    <div class="form-group full-width">
                        <label for="email_api_code_url">{{ t('label_email_api_code_url') }}</label>
                        <input id="email_api_code_url" name="email_api_code_url" type="text" placeholder="{{ t('ph_email_api_code_url') }}" value="{{ customer_setup.email_api_code_url }}">
                        <div class="helper-text">{{ t('help_email_api_code_url')|safe }}</div>
                    </div>

                    <div class="form-group full-width">
                        <label for="email_api_headers_json">{{ t('label_email_api_headers_json') }}</label>
                        <textarea id="email_api_headers_json" name="email_api_headers_json" placeholder='{{ t('ph_email_api_headers_json') }}'>{{ customer_setup.email_api_headers_json }}</textarea>
                    </div>

                    <div class="form-group full-width">
                        <label for="email_api_create_body_json">{{ t('label_email_api_create_body_json') }}</label>
                        <textarea id="email_api_create_body_json" name="email_api_create_body_json" placeholder='{{ t('ph_email_api_create_body_json') }}'>{{ customer_setup.email_api_create_body_json }}</textarea>
                    </div>

                    <div class="form-group full-width">
                        <label for="email_api_code_body_json">{{ t('label_email_api_code_body_json') }}</label>
                        <textarea id="email_api_code_body_json" name="email_api_code_body_json" placeholder='{{ t('ph_email_api_code_body_json') }}'>{{ customer_setup.email_api_code_body_json }}</textarea>
                    </div>

                    <div class="form-group">
                        <label for="email_api_email_field">{{ t('label_email_api_email_field') }}</label>
                        <input id="email_api_email_field" name="email_api_email_field" type="text" placeholder="{{ t('ph_email_api_email_field') }}" value="{{ customer_setup.email_api_email_field }}">
                        <div class="helper-text">{{ t('help_email_api_field') }}</div>
                    </div>

                    <div class="form-group">
                        <label for="email_api_token_field">{{ t('label_email_api_token_field') }}</label>
                        <input id="email_api_token_field" name="email_api_token_field" type="text" placeholder="{{ t('ph_email_api_token_field') }}" value="{{ customer_setup.email_api_token_field }}">
                    </div>

                    <div class="form-group">
                        <label for="email_api_code_field">{{ t('label_email_api_code_field') }}</label>
                        <input id="email_api_code_field" name="email_api_code_field" type="text" placeholder="{{ t('ph_email_api_code_field') }}" value="{{ customer_setup.email_api_code_field }}">
                    </div>
                </div>

                <div class="config-subtitle">{{ t('cfg_proxy_subtitle') }}</div>
                <div class="form-grid">
                    <div class="form-group full-width">
                        <label for="proxy">{{ t('label_proxy') }}</label>
                        <input id="proxy" name="proxy" type="text" placeholder="{{ t('ph_proxy') }}" value="{{ customer_setup.proxy }}">
                        <div class="helper-text">{{ t('help_proxy')|safe }}</div>
                    </div>

                    <div class="form-group">
                        <label for="proxy_protocol">{{ t('label_proxy_protocol') }}</label>
                        <select id="proxy_protocol" name="proxy_protocol">
                            <option value="socks5" {% if customer_setup.proxy_protocol == 'socks5' %}selected{% endif %}>socks5</option>
                            <option value="http" {% if customer_setup.proxy_protocol == 'http' %}selected{% endif %}>http</option>
                        </select>
                    </div>

                    <div class="form-group">
                        <label for="proxy_country">{{ t('label_proxy_country') }}</label>
                        <input id="proxy_country" name="proxy_country" type="text" placeholder="{{ t('ph_proxy_country') }}" value="{{ customer_setup.proxy_country }}">
                    </div>

                    <div class="form-group">
                        <label for="ipcook_token">{{ t('label_ipcook_token') }}</label>
                        <input id="ipcook_token" name="ipcook_token" type="password" placeholder="IPCook API Token" value="{{ customer_setup.ipcook_token }}">
                    </div>

                    <div class="form-group">
                        <label for="ipcook_access_id">{{ t('label_ipcook_access_id') }}</label>
                        <input id="ipcook_access_id" name="ipcook_access_id" type="number" min="0" value="{{ customer_setup.ipcook_access_id }}">
                    </div>

                    <div class="form-group">
                        <label for="ipcook_sub_uid">{{ t('label_ipcook_sub_uid') }}</label>
                        <input id="ipcook_sub_uid" name="ipcook_sub_uid" type="text" placeholder="{{ t('ph_ipcook_sub_uid') }}" value="{{ customer_setup.ipcook_sub_uid }}">
                    </div>

                    <div class="form-group full-width">
                        <label for="proxy_api_url">{{ t('label_proxy_api_url') }}</label>
                        <input id="proxy_api_url" name="proxy_api_url" type="text" placeholder="{{ t('ph_proxy_api_url') }}" value="{{ customer_setup.proxy_api_url }}">
                        <div class="helper-text">{{ t('help_proxy_api_url')|safe }}</div>
                    </div>

                    <div class="form-group full-width">
                        <label for="proxy_api_headers_json">{{ t('label_proxy_api_headers_json') }}</label>
                        <textarea id="proxy_api_headers_json" name="proxy_api_headers_json" placeholder='{{ t('ph_proxy_api_headers_json') }}'>{{ customer_setup.proxy_api_headers_json }}</textarea>
                    </div>

                    <div class="form-group full-width">
                        <label for="proxy_api_body_json">{{ t('label_proxy_api_body_json') }}</label>
                        <textarea id="proxy_api_body_json" name="proxy_api_body_json" placeholder='{{ t('ph_proxy_api_body_json') }}'>{{ customer_setup.proxy_api_body_json }}</textarea>
                    </div>

                    <div class="form-group">
                        <label for="proxy_api_result_field">{{ t('label_proxy_api_result_field') }}</label>
                        <input id="proxy_api_result_field" name="proxy_api_result_field" type="text" placeholder="{{ t('ph_proxy_api_result_field') }}" value="{{ customer_setup.proxy_api_result_field }}">
                        <div class="helper-text">{{ t('help_proxy_api_result_field')|safe }}</div>
                    </div>
                </div>
                <label class="checkbox-row">
                    <input name="enable_ipcook_proxy" type="checkbox" {% if customer_setup.enable_ipcook_proxy %}checked{% endif %}>
                    {{ t('checkbox_enable_ipcook_proxy') }}
                </label>
                <label class="checkbox-row">
                    <input name="enable_http_proxy_api" type="checkbox" {% if customer_setup.enable_http_proxy_api %}checked{% endif %}>
                    {{ t('checkbox_enable_http_proxy_api') }}
                </label>

                <div class="config-subtitle">{{ t('cfg_phone_subtitle') }}</div>
                <div class="form-grid">
                    <div class="form-group">
                        <label for="fivesim_api_token">{{ t('label_fivesim_api_token') }}</label>
                        <input id="fivesim_api_token" name="fivesim_api_token" type="password" placeholder="{{ t('ph_fivesim_api_token') }}" value="{{ customer_setup.fivesim_api_token }}">
                    </div>

                    <div class="form-group">
                        <label for="fivesim_country">{{ t('label_fivesim_country') }}</label>
                        <input id="fivesim_country" name="fivesim_country" type="text" placeholder="{{ t('ph_fivesim_country') }}" value="{{ customer_setup.fivesim_country }}">
                    </div>

                    <div class="form-group">
                        <label for="fivesim_operator">{{ t('label_fivesim_operator') }}</label>
                        <input id="fivesim_operator" name="fivesim_operator" type="text" placeholder="{{ t('ph_fivesim_operator') }}" value="{{ customer_setup.fivesim_operator }}">
                    </div>

                    <div class="form-group">
                        <label for="capsolver_api_key">{{ t('label_capsolver_api_key') }}</label>
                        <input id="capsolver_api_key" name="capsolver_api_key" type="password" placeholder="{{ t('ph_capsolver_api_key') }}" value="{{ customer_setup.capsolver_api_key }}">
                    </div>
                </div>
                <label class="checkbox-row">
                    <input name="enable_fivesim" type="checkbox" {% if customer_setup.enable_fivesim %}checked{% endif %}>
                    {{ t('checkbox_enable_fivesim') }}
                </label>
                <label class="checkbox-row">
                    <input name="enable_captcha_solver" type="checkbox" {% if customer_setup.enable_captcha_solver %}checked{% endif %}>
                    {{ t('checkbox_enable_captcha_solver') }}
                </label>

                <div class="config-subtitle">{{ t('cfg_upload_subtitle') }}</div>
                <div class="form-grid">
                    <div class="form-group full-width">
                        <label for="upload_api_url">{{ t('label_upload_api_url') }}</label>
                        <input id="upload_api_url" name="upload_api_url" type="text" placeholder="{{ t('ph_upload_api_url') }}" value="{{ customer_setup.upload_api_url }}">
                        <div class="helper-text">{{ t('help_upload_api_url')|safe }}</div>
                    </div>

                    <div class="form-group">
                        <label for="upload_api_token">{{ t('label_upload_api_token') }}</label>
                        <input id="upload_api_token" name="upload_api_token" type="password" placeholder="{{ t('ph_upload_api_token') }}" value="{{ customer_setup.upload_api_token }}">
                    </div>

                    <div class="form-group full-width">
                        <label for="customer_notes">{{ t('label_customer_notes') }}</label>
                        <textarea id="customer_notes" name="customer_notes" placeholder="{{ t('ph_customer_notes') }}">{{ customer_setup.customer_notes }}</textarea>
                        <div class="helper-text">{{ t('help_customer_notes') }}</div>
                    </div>
                </div>

                <div class="button-row">
                    <button class="save-btn" type="submit">{{ t('save_customer_setup') }}</button>
                </div>
            </form>

            <div class="config-subtitle">{{ t('cfg_summary_subtitle') }}</div>
            <div class="summary-grid">
                <div class="summary-item">
                    <div class="summary-label">{{ t('summary_mail_provider') }}</div>
                    <div class="summary-value">{{ config_summary.mail_provider }}</div>
                </div>
                <div class="summary-item">
                    <div class="summary-label">{{ t('summary_email_file') }}</div>
                    <div class="summary-value">{{ config_summary.email_file or t('not_configured') }}</div>
                </div>
                <div class="summary-item">
                    <div class="summary-label">{{ t('summary_email_start_index') }}</div>
                    <div class="summary-value">{{ config_summary.email_start_index }}</div>
                </div>
                <div class="summary-item">
                    <div class="summary-label">{{ t('summary_email_api_create_url') }}</div>
                    <div class="summary-value">{{ config_summary.email_api_create_url or t('not_configured') }}</div>
                </div>
                <div class="summary-item">
                    <div class="summary-label">{{ t('summary_email_api_code_url') }}</div>
                    <div class="summary-value">{{ config_summary.email_api_code_url or t('not_configured') }}</div>
                </div>
                <div class="summary-item">
                    <div class="summary-label">{{ t('summary_proxy') }}</div>
                    <div class="summary-value">{{ config_summary.proxy or t('not_configured') }}</div>
                </div>
                <div class="summary-item">
                    <div class="summary-label">{{ t('summary_ipcook_status') }}</div>
                    <div class="summary-value">{{ t('enabled') if config_summary.enable_ipcook_proxy else t('disabled') }}</div>
                </div>
                <div class="summary-item">
                    <div class="summary-label">{{ t('summary_http_proxy_api') }}</div>
                    <div class="summary-value">{{ t('enabled') if config_summary.enable_http_proxy_api else t('disabled') }}<br>{{ config_summary.proxy_api_url or t('not_configured') }}</div>
                </div>
                <div class="summary-item">
                    <div class="summary-label">{{ t('summary_proxy_country_protocol') }}</div>
                    <div class="summary-value">{{ config_summary.proxy_country }} / {{ config_summary.proxy_protocol }}</div>
                </div>
                <div class="summary-item">
                    <div class="summary-label">{{ t('summary_fivesim') }}</div>
                    <div class="summary-value">{{ t('enabled') if config_summary.enable_fivesim else t('disabled') }} (Token: {{ config_summary.fivesim_api_token or t('not_configured') }})</div>
                </div>
                <div class="summary-item">
                    <div class="summary-label">{{ t('summary_captcha') }}</div>
                    <div class="summary-value">{{ t('enabled') if config_summary.enable_captcha_solver else t('disabled') }} (Key: {{ config_summary.capsolver_api_key or t('not_configured') }})</div>
                </div>
                <div class="summary-item full-width">
                    <div class="summary-label">{{ t('summary_upload') }}</div>
                    <div class="summary-value">{{ config_summary.upload_api_url or t('not_configured') }}<br>Token: {{ config_summary.upload_api_token or t('not_configured') }}</div>
                </div>
            </div>
        </div>

        <div class="card-section">
            <div class="section-header">
                <h2>{{ t('task_heading') }}</h2>
                <span style="color: #888; font-size: 12px;">{{ t('task_subtitle') }}</span>
            </div>

            <div class="guide-box">
                <p>{{ t('task_hint')|safe }}</p>
            </div>

            <div id="task-notice" class="notice success" style="display:none;"></div>

            <div class="form-grid" style="margin-top: 16px;">
                <div class="form-group">
                    <label for="task_num">{{ t('task_num_label') }}</label>
                    <input id="task_num" type="number" min="1" value="{{ task_state.num }}">
                </div>
                <div class="form-group">
                    <label for="task_workers">{{ t('task_workers_label') }}</label>
                    <input id="task_workers" type="number" min="1" value="{{ task_state.workers }}">
                </div>
            </div>

            <div class="task-control-grid">
                <div class="summary-item">
                    <div class="summary-label">{{ t('task_status') }}</div>
                    <div class="summary-value">
                        {% if task_state.status in ['idle', 'running', 'stopping', 'finished'] %}
                            {{ t('task_status_' ~ task_state.status) }}
                        {% else %}
                            {{ task_state.status }}
                        {% endif %}
                    </div>
                </div>
                <div class="summary-item">
                    <div class="summary-label">{{ t('task_pid') }}</div>
                    <div class="summary-value">{{ task_state.pid or t('task_none') }}</div>
                </div>
                <div class="summary-item">
                    <div class="summary-label">{{ t('task_exit_code') }}</div>
                    <div class="summary-value">{{ task_state.last_exit_code_display }}</div>
                </div>
                <div class="summary-item">
                    <div class="summary-label">{{ t('task_log_file') }}</div>
                    <div class="summary-value">{{ task_state.log_file }}</div>
                </div>
                <div class="summary-item full-width">
                    <div class="summary-label">{{ t('task_message') }}</div>
                    <div class="summary-value">{{ task_state.message or t('task_none') }}</div>
                </div>
            </div>

            <div class="task-btn-row">
                <button class="task-btn start" type="button" onclick="startRegistrationTask()">{{ t('task_start') }}</button>
                <button class="task-btn stop" type="button" onclick="stopRegistrationTask()">{{ t('task_stop') }}</button>
            </div>
        </div>

        <div class="stats-grid">
            <div class="stat-card oauth">
                <div class="stat-value">{{ stats.oauth_success }}</div>
                <div class="stat-label">{{ t('stats_oauth_success') }}</div>
            </div>

            <div class="stat-card success">
                <div class="stat-value">{{ stats.total_tokens }}</div>
                <div class="stat-label">{{ t('stats_token_files') }}</div>
            </div>

            <div class="stat-card fail">
                <div class="stat-value">{{ stats.register_fail }}</div>
                <div class="stat-label">{{ t('stats_register_fail') }}</div>
            </div>

            <div class="stat-card rate">
                <div class="stat-value">{{ stats.success_rate }}</div>
                <div class="stat-label">{{ t('stats_success_rate') }}</div>
                <div class="progress-bar">
                    <div class="progress-fill" style="width: {{ stats.success_rate.rstrip('%') }}%"></div>
                </div>
            </div>
        </div>

        <div class="stats-grid">
            <div class="stat-card proxy">
                <div class="stat-value">{{ proxy_pool.total }}</div>
                <div class="stat-label">{{ t('stats_proxy_total') }}</div>
            </div>

            <div class="stat-card proxy-active">
                <div class="stat-value">{{ proxy_pool.active }}</div>
                <div class="stat-label">{{ t('stats_proxy_active') }}</div>
            </div>

            <div class="stat-card proxy-fail">
                <div class="stat-value">{{ proxy_pool.failed }}</div>
                <div class="stat-label">{{ t('stats_proxy_failed') }}</div>
            </div>

            <div class="stat-card">
                <div class="stat-value">{{ stats.total_attempts }}</div>
                <div class="stat-label">{{ t('stats_total_attempts') }}</div>
            </div>
        </div>

        <div class="card-section">
            <div class="section-header">
                <h2>{{ t('proxy_heading') }}</h2>
                <span style="color: #888; font-size: 12px;">{{ t('proxy_auto_refresh', refresh=refresh) }}</span>
            </div>

            {% if proxy_pool.proxies %}
            <div class="proxy-grid">
                {% for proxy in proxy_pool.proxies %}
                <div class="proxy-card {{ 'active' if proxy.status == 'active' else 'failed' }}">
                    <div class="proxy-ip">
                        {{ proxy.ip if proxy.ip != 'unknown' else '---' }}
                        {% if proxy.country and proxy.country != 'unknown' %}
                        <span style="color: #888;">{{ proxy.country }}</span>
                        {% endif %}
                    </div>
                    <div class="proxy-info">
                        {{ proxy.city if proxy.city and proxy.city != 'unknown' else '' }}
                    </div>
                    <span class="proxy-status {{ 'status-active' if proxy.status == 'active' else 'status-failed' }}">
                        {{ t('proxy_status_active') if proxy.status == 'active' else t('proxy_status_failed') }}
                    </span>
                </div>
                {% endfor %}
            </div>
            {% else %}
            <p style="color: #888; text-align: center; padding: 20px;">
                {{ t('proxy_empty') }}
            </p>
            {% endif %}
        </div>

        <div class="card-section">
            <div class="section-header">
                <h2>{{ t('token_heading', count=stats.total_tokens) }}</h2>
            </div>

            {% if tokens %}
            <table>
                <thead>
                    <tr>
                        <th>{{ t('table_index') }}</th>
                        <th>{{ t('table_email') }}</th>
                        <th>{{ t('table_created') }}</th>
                        <th>{{ t('table_size') }}</th>
                    </tr>
                </thead>
                <tbody>
                    {% for token in tokens %}
                    <tr>
                        <td>{{ loop.index }}</td>
                        <td class="email">{{ token.email }}</td>
                        <td class="time">{{ token.created or t('unknown') }}</td>
                        <td>{{ token.size }} B</td>
                    </tr>
                    {% endfor %}
                </tbody>
            </table>
            {% else %}
            <p style="color: #888; text-align: center; padding: 20px;">
                {{ t('token_empty') }}
            </p>
            {% endif %}
        </div>

        <div class="footer">
            <p class="updating">{{ t('footer_last_update', time=stats.last_update) }}</p>
        </div>
    </div>

    <script>
        function showTaskNotice(type, message) {
            const box = document.getElementById('task-notice');
            if (!box) return;
            box.style.display = 'block';
            box.classList.remove('success', 'error');
            box.classList.add(type === 'success' ? 'success' : 'error');
            box.textContent = message || '';
        }

        async function startRegistrationTask() {
            const num = parseInt(document.getElementById('task_num').value || '20', 10);
            const workers = parseInt(document.getElementById('task_workers').value || '1', 10);
            try {
                const resp = await fetch('/api/task-start', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({num, workers}),
                });
                const data = await resp.json();
                showTaskNotice(data.ok ? 'success' : 'error', data.message || '{{ t('task_request_failed') }}');
                setTimeout(() => location.reload(), data.ok ? 800 : 1500);
            } catch (err) {
                showTaskNotice('error', '{{ t('task_request_failed') }}');
            }
        }

        async function stopRegistrationTask() {
            try {
                const resp = await fetch('/api/task-stop', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                });
                const data = await resp.json();
                showTaskNotice(data.ok ? 'success' : 'error', data.message || '{{ t('task_request_failed') }}');
                setTimeout(() => location.reload(), data.ok ? 800 : 1500);
            } catch (err) {
                showTaskNotice('error', '{{ t('task_request_failed') }}');
            }
        }

        setInterval(() => {
            const active = document.activeElement;
            const isEditing = active && ['INPUT', 'TEXTAREA', 'SELECT'].includes(active.tagName);
            if (!isEditing) {
                location.reload();
            }
        }, {{ refresh * 1000 }});
    </script>
</body>
</html>
"""


@app.route('/')
def index():
    """主页"""
    lang = get_lang()
    t = build_translator(lang)
    stats = get_stats()
    tokens = get_recent_tokens(50)
    proxy_pool = get_proxy_pool()
    task_state = get_task_state()
    customer_setup = load_customer_setup()
    config_summary = get_effective_config_summary()
    save_status = request.args.get("saved")
    return render_template_string(
        HTML_TEMPLATE,
        stats=stats,
        tokens=tokens,
        proxy_pool=proxy_pool,
        task_state=task_state,
        customer_setup=customer_setup,
        customer_setup_filename=CUSTOMER_SETUP_FILE.name,
        config_summary=config_summary,
        save_status=save_status,
        refresh=REFRESH_INTERVAL,
        lang=lang,
        t=t,
    )


@app.route('/save-customer-setup', methods=['POST'])
def save_customer_setup_route():
    """保存客户接入配置"""
    lang = (request.form.get("lang") or "zh").strip().lower()
    if lang not in SUPPORTED_LANGS:
        lang = "zh"
    try:
        save_customer_setup(request.form)
        return redirect(url_for('index', saved='success', lang=lang))
    except Exception:
        return redirect(url_for('index', saved='error', lang=lang))


@app.route('/api/task-start', methods=['POST'])
def api_task_start():
    """启动注册任务"""
    data = request.get_json(silent=True) or {}
    ok, message = start_registration_task(data.get("num", 20), data.get("workers", 1))
    return jsonify({"ok": ok, "message": message, "task": get_task_state()})


@app.route('/api/task-stop', methods=['POST'])
def api_task_stop():
    """停止注册任务"""
    ok, message = stop_registration_task()
    return jsonify({"ok": ok, "message": message, "task": get_task_state()})


@app.route('/api/task-status')
def api_task_status():
    """注册任务状态API"""
    return jsonify(get_task_state())


@app.route('/api/stats')
def api_stats():
    """统计API"""
    stats = get_stats()
    stats["proxy_pool"] = get_proxy_pool()
    return jsonify(stats)


@app.route('/api/tokens')
def api_tokens():
    """Token列表API"""
    return jsonify(get_recent_tokens(100))


@app.route('/api/proxies')
def api_proxies():
    """代理池API"""
    return jsonify(get_proxy_pool())


@app.route('/api/customer-setup')
def api_customer_setup():
    """客户接入配置API"""
    return jsonify(load_customer_setup())


if __name__ == '__main__':
    print("=" * 50)
    print("  Codex 注册监控")
    print("=" * 50)
    print(f"  打开浏览器访问: http://localhost:5000")
    print("=" * 50)
    app.run(host='0.0.0.0', port=5000, debug=False)
