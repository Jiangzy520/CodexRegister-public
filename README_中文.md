# CodexRegister 公开版说明

这个目录是给 GitHub 公开仓库用的安全版本。

## 已移除的内容
- tokens/
- registered_accounts*.txt
- proxy_pool.json
- customer_setup.json
- *.log
- 真实 token / key / password / 本地路径

## 启动方式
### 启动监控网页
```bash
bash 一键启动监控网站.sh
```
然后打开：
```
http://127.0.0.1:5000/
```

### 网页里的按钮
- 一键启动注册
- 暂停注册

## 首次使用要改
1. 打开 `app_config.py`
2. 填你自己的邮箱来源、代理、5sim、capsolver 等配置
3. 再运行

## 说明
这个公开版只保留代码和示例配置。
真实运行数据只建议保存在你本地或私有仓库。
