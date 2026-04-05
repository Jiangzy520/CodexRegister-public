#!/usr/bin/env python3
"""
把 ~/.codex/auth.json 转成 CLIProxyAPI / CodexRegister 可用的 codex json。

参考：
- OpenAI Codex CLI 仓库说明（auth.json 位于 ~/.codex/）
- GitHub gist 中从 ~/.codex/auth.json 读取 .tokens.access_token / refresh_token / account_id
"""

from __future__ import annotations

import argparse
import base64
import json
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any


TZ_8 = timezone(timedelta(hours=8))


def _b64url_decode(data: str) -> bytes:
    data = (data or "").strip()
    data += "=" * ((4 - len(data) % 4) % 4)
    return base64.urlsafe_b64decode(data.encode())


def decode_jwt_payload(token: str) -> dict[str, Any]:
    if not token or "." not in token:
        return {}
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return {}
        return json.loads(_b64url_decode(parts[1]).decode("utf-8"))
    except Exception:
        return {}


def first_nonempty(*values):
    for value in values:
        if value not in (None, "", [], {}):
            return value
    return None


def get_path(obj: Any, *path: str):
    cur = obj
    for key in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    return cur


def extract_tokens(auth_obj: dict[str, Any]) -> dict[str, str]:
    access_token = first_nonempty(
        get_path(auth_obj, "tokens", "access_token"),
        get_path(auth_obj, "access_token"),
        get_path(auth_obj, "auth", "access_token"),
        get_path(auth_obj, "credentials", "access_token"),
    ) or ""
    refresh_token = first_nonempty(
        get_path(auth_obj, "tokens", "refresh_token"),
        get_path(auth_obj, "refresh_token"),
        get_path(auth_obj, "auth", "refresh_token"),
        get_path(auth_obj, "credentials", "refresh_token"),
    ) or ""
    id_token = first_nonempty(
        get_path(auth_obj, "tokens", "id_token"),
        get_path(auth_obj, "id_token"),
        get_path(auth_obj, "auth", "id_token"),
        get_path(auth_obj, "credentials", "id_token"),
    ) or ""
    account_id = first_nonempty(
        get_path(auth_obj, "tokens", "account_id"),
        get_path(auth_obj, "account_id"),
        get_path(auth_obj, "auth", "account_id"),
        get_path(auth_obj, "credentials", "account_id"),
    ) or ""
    email = first_nonempty(
        get_path(auth_obj, "user", "email"),
        get_path(auth_obj, "email"),
        get_path(auth_obj, "profile", "email"),
    ) or ""

    return {
        "access_token": str(access_token),
        "refresh_token": str(refresh_token),
        "id_token": str(id_token),
        "account_id": str(account_id),
        "email": str(email),
    }


def build_output(tokens: dict[str, str], email_override: str = "") -> dict[str, Any]:
    access_token = tokens["access_token"]
    refresh_token = tokens["refresh_token"]
    id_token = tokens["id_token"]

    if not access_token:
        raise ValueError("未找到 access_token，请检查输入文件格式。")
    if not refresh_token:
        raise ValueError("未找到 refresh_token，请检查输入文件格式。")

    payload = decode_jwt_payload(access_token)
    auth_info = payload.get("https://api.openai.com/auth", {}) if isinstance(payload, dict) else {}

    account_id = first_nonempty(
        tokens.get("account_id"),
        auth_info.get("chatgpt_account_id"),
        auth_info.get("account_id"),
    ) or ""

    email = first_nonempty(
        email_override,
        tokens.get("email"),
        payload.get("email") if isinstance(payload, dict) else "",
    ) or ""

    exp_timestamp = payload.get("exp") if isinstance(payload, dict) else None
    expired = ""
    if isinstance(exp_timestamp, int) and exp_timestamp > 0:
        expired = datetime.fromtimestamp(exp_timestamp, tz=TZ_8).strftime("%Y-%m-%dT%H:%M:%S+08:00")

    now = datetime.now(tz=TZ_8).strftime("%Y-%m-%dT%H:%M:%S+08:00")
    return {
        "type": "codex",
        "email": email,
        "disabled": False,
        "expired": expired,
        "id_token": id_token,
        "account_id": account_id,
        "access_token": access_token,
        "last_refresh": now,
        "refresh_token": refresh_token,
    }


def main():
    parser = argparse.ArgumentParser(description="将 ~/.codex/auth.json 转换为 CLIProxyAPI 可用的 codex json")
    parser.add_argument(
        "-i", "--input",
        default=str(Path.home() / ".codex" / "auth.json"),
        help="输入 auth.json 路径，默认 ~/.codex/auth.json",
    )
    parser.add_argument(
        "-o", "--output",
        default="",
        help="输出 json 路径；留空则按邮箱输出到 ./converted-<email>.json",
    )
    parser.add_argument(
        "--email",
        default="",
        help="手工指定邮箱（当输入文件里没有 email 时使用）",
    )
    args = parser.parse_args()

    input_path = Path(os.path.expanduser(args.input)).resolve()
    if not input_path.exists():
        raise SystemExit(f"输入文件不存在: {input_path}")

    auth_obj = json.loads(input_path.read_text(encoding="utf-8"))
    tokens = extract_tokens(auth_obj)
    out_obj = build_output(tokens, email_override=args.email.strip())

    email = out_obj.get("email") or "unknown"
    default_name = f"converted-{email}.json"
    output_path = Path(args.output).expanduser().resolve() if args.output else Path.cwd() / default_name
    output_path.write_text(json.dumps(out_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"[+] 输入文件: {input_path}")
    print(f"[+] 输出文件: {output_path}")
    print(f"[+] email: {out_obj.get('email') or '-'}")
    print(f"[+] account_id: {out_obj.get('account_id') or '-'}")
    print(f"[+] expired: {out_obj.get('expired') or '-'}")


if __name__ == "__main__":
    main()
