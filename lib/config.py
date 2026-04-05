"""
配置加载模块
"""

import os
import json
import importlib.util


DEFAULT_CONFIG = {
    "mail_provider": "local_api",
    "email_file": "hot1000个.txt",
    "email_start_index": 101,
    "proxy": "",
    "output_file": "registered_accounts.txt",
    "token_json_dir": "tokens",
    "upload_api_url": "",
    "upload_api_token": "",
    "imail_url": "https://ms.51mail.shop",
    "imail_password": "",
    "imail_accounts_file": "",
    "5sim_api_token": "",
    "5sim_country": "france",
    "5sim_operator": "",
    "enable_5sim": False,
    "capsolver_api_key": "",
    "enable_captcha_solver": False,
    "ipcook_token": "",
    "ipcook_access_id": 0,
    "ipcook_sub_uid": "",
    "proxy_country": "US",
    "proxy_protocol": "socks5",
    "enable_ipcook_proxy": False,
    "email_api_create_url": "",
    "email_api_code_url": "",
    "email_api_headers_json": "",
    "email_api_create_body_json": "",
    "email_api_code_body_json": "",
    "email_api_email_field": "",
    "email_api_token_field": "",
    "email_api_code_field": "",
    "proxy_api_url": "",
    "proxy_api_headers_json": "",
    "proxy_api_body_json": "",
    "proxy_api_result_field": "",
    "enable_http_proxy_api": False,
}

PY_CONFIG_MAPPINGS = {
    "MAIL_PROVIDER": "mail_provider",
    "PROXY": "proxy",
    "OUTPUT_FILE": "output_file",
    "TOKEN_JSON_DIR": "token_json_dir",
    "UPLOAD_API_URL": "upload_api_url",
    "UPLOAD_API_TOKEN": "upload_api_token",
    "IMAIL_URL": "imail_url",
    "IMAIL_PASSWORD": "imail_password",
    "IMAIL_ACCOUNTS_FILE": "imail_accounts_file",
    "FIVESIM_API_TOKEN": "5sim_api_token",
    "FIVESIM_COUNTRY": "5sim_country",
    "FIVESIM_OPERATOR": "5sim_operator",
    "ENABLE_5SIM_VERIFICATION": "enable_5sim",
    "CAPSOLVER_API_KEY": "capsolver_api_key",
    "ENABLE_CAPTCHA_SOLVER": "enable_captcha_solver",
    "IPCOOK_TOKEN": "ipcook_token",
    "IPCOOK_ACCESS_ID": "ipcook_access_id",
    "IPCOOK_SUB_UID": "ipcook_sub_uid",
    "PROXY_COUNTRY": "proxy_country",
    "PROXY_PROTOCOL": "proxy_protocol",
    "ENABLE_IPCOOK_PROXY": "enable_ipcook_proxy",
    "EMAIL_FILE": "email_file",
    "EMAIL_START_INDEX": "email_start_index",
    "EMAIL_API_CREATE_URL": "email_api_create_url",
    "EMAIL_API_CODE_URL": "email_api_code_url",
    "EMAIL_API_HEADERS_JSON": "email_api_headers_json",
    "EMAIL_API_CREATE_BODY_JSON": "email_api_create_body_json",
    "EMAIL_API_CODE_BODY_JSON": "email_api_code_body_json",
    "EMAIL_API_EMAIL_FIELD": "email_api_email_field",
    "EMAIL_API_TOKEN_FIELD": "email_api_token_field",
    "EMAIL_API_CODE_FIELD": "email_api_code_field",
    "PROXY_API_URL": "proxy_api_url",
    "PROXY_API_HEADERS_JSON": "proxy_api_headers_json",
    "PROXY_API_BODY_JSON": "proxy_api_body_json",
    "PROXY_API_RESULT_FIELD": "proxy_api_result_field",
    "ENABLE_HTTP_PROXY_API": "enable_http_proxy_api",
}

ENV_MAPPINGS = {
    "MAIL_PROVIDER": "mail_provider",
    "PROXY": "proxy",
    "TOKEN_JSON_DIR": "token_json_dir",
    "UPLOAD_API_URL": "upload_api_url",
    "UPLOAD_API_TOKEN": "upload_api_token",
    "IMAIL_URL": "imail_url",
    "IMAIL_PASSWORD": "imail_password",
    "IMAIL_ACCOUNTS_FILE": "imail_accounts_file",
    "FIVESIM_API_TOKEN": "5sim_api_token",
    "FIVESIM_COUNTRY": "5sim_country",
    "FIVESIM_OPERATOR": "5sim_operator",
    "ENABLE_5SIM_VERIFICATION": "enable_5sim",
    "CAPSOLVER_API_KEY": "capsolver_api_key",
    "ENABLE_CAPTCHA_SOLVER": "enable_captcha_solver",
    "IPCOOK_TOKEN": "ipcook_token",
    "IPCOOK_ACCESS_ID": "ipcook_access_id",
    "IPCOOK_SUB_UID": "ipcook_sub_uid",
    "PROXY_COUNTRY": "proxy_country",
    "ENABLE_IPCOOK_PROXY": "enable_ipcook_proxy",
    "EMAIL_FILE": "email_file",
    "EMAIL_START_INDEX": "email_start_index",
    "EMAIL_API_CREATE_URL": "email_api_create_url",
    "EMAIL_API_CODE_URL": "email_api_code_url",
    "EMAIL_API_HEADERS_JSON": "email_api_headers_json",
    "EMAIL_API_CREATE_BODY_JSON": "email_api_create_body_json",
    "EMAIL_API_CODE_BODY_JSON": "email_api_code_body_json",
    "EMAIL_API_EMAIL_FIELD": "email_api_email_field",
    "EMAIL_API_TOKEN_FIELD": "email_api_token_field",
    "EMAIL_API_CODE_FIELD": "email_api_code_field",
    "PROXY_API_URL": "proxy_api_url",
    "PROXY_API_HEADERS_JSON": "proxy_api_headers_json",
    "PROXY_API_BODY_JSON": "proxy_api_body_json",
    "PROXY_API_RESULT_FIELD": "proxy_api_result_field",
    "ENABLE_HTTP_PROXY_API": "enable_http_proxy_api",
}


def _load_py_config(config_path):
    """从 Python 配置文件中读取配置"""
    spec = importlib.util.spec_from_file_location("codex_register_app_config", config_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("无法加载 Python 配置文件")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    config = {}

    config_dict = getattr(module, "CONFIG", None)
    if isinstance(config_dict, dict):
        for key, value in config_dict.items():
            if key in DEFAULT_CONFIG:
                config[key] = value

    for py_key, config_key in PY_CONFIG_MAPPINGS.items():
        if hasattr(module, py_key):
            config[config_key] = getattr(module, py_key)

    return config


def load_config():
    """加载配置，优先级：默认值 < config.json < app_config.py < customer_setup.json < 环境变量"""
    config = DEFAULT_CONFIG.copy()

    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    json_config_path = os.path.join(project_root, "config.json")
    if os.path.exists(json_config_path):
        try:
            with open(json_config_path, "r", encoding="utf-8") as f:
                file_config = json.load(f)
                config.update(file_config)
        except Exception as e:
            print(f"⚠️ 加载 config.json 失败: {e}")

    py_config_path = os.path.join(project_root, "app_config.py")
    if os.path.exists(py_config_path):
        try:
            file_config = _load_py_config(py_config_path)
            config.update(file_config)
        except Exception as e:
            print(f"⚠️ 加载 app_config.py 失败: {e}")

    customer_setup_path = os.path.join(project_root, "customer_setup.json")
    if os.path.exists(customer_setup_path):
        try:
            with open(customer_setup_path, "r", encoding="utf-8") as f:
                file_config = json.load(f)
                config.update(file_config)
        except Exception as e:
            print(f"⚠️ 加载 customer_setup.json 失败: {e}")

    for env_key, config_key in ENV_MAPPINGS.items():
        env_value = os.environ.get(env_key)
        if env_value is not None:
            config[config_key] = env_value

    return config


def as_bool(value):
    """将值转换为布尔值"""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}
