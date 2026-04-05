#!/usr/bin/env python3
"""重新注册失败的账号"""
import os

accounts_file = "registered_accounts.txt"
failed_lines = []
success_lines = []

# 读取所有账号
with open(accounts_file, 'r', encoding='utf-8') as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        if "oauth=ok" in line:
            success_lines.append(line)
        else:
            failed_lines.append(line)

print(f"当前统计:")
print(f"  成功: {len(success_lines)}")
print(f"  失败: {len(failed_lines)}")

# 备份原文件
backup_file = "registered_accounts_backup_before_rerun.txt"
with open(backup_file, 'w', encoding='utf-8') as f:
    for line in success_lines + failed_lines:
        f.write(line + '\n')
print(f"\n已备份到 {backup_file}")

# 只保留成功的
with open(accounts_file, 'w', encoding='utf-8') as f:
    for line in success_lines:
        f.write(line + '\n')
print(f"已清理 {len(failed_lines)} 条失败记录")
print(f"现在重新运行 python3 main.py -n {len(failed_lines)}")
