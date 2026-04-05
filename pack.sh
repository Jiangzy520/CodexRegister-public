#!/bin/bash
# 打包 Codex 注册工具

DATE=$(date +%Y%m%d_%H%M%S)
PACKAGE_NAME="CodexRegister_Package_${DATE}"
OUTPUT_ZIP="${PACKAGE_NAME}.zip"

# 创建临时目录
mkdir -p /tmp/${PACKAGE_NAME}

# 复制必要文件
echo "复制文件..."
cp -r "/home/jzy/桌面/gpt账户管理/CodexRegister/main.py" /tmp/${PACKAGE_NAME}/
cp -r "/home/jzy/桌面/gpt账户管理/CodexRegister/app_config.py" /tmp/${PACKAGE_NAME}/
cp -r "/home/jzy/桌面/gpt账户管理/CodexRegister/lib" /tmp/${PACKAGE_NAME}/
cp "/home/jzy/桌面/gpt账户管理/CodexRegister/README.md" /tmp/${PACKAGE_NAME}/

# 复制依赖文件
cat > /tmp/${PACKAGE_NAME}/requirements.txt << 'EOF'
requests>=2.28.0
curl_cffi>=0.5.0
tqdm>=4.65.0
EOF

# 复制使用说明
cat > /tmp/${PACKAGE_NAME}/快速开始.txt << 'EOF'
= Codex 注册工具 - 快速开始 =

第一步：安装依赖
  pip install -r requirements.txt

第二步：配置
  1. 复制邮箱文件 hot1000个.txt 到本目录
  2. 编辑 app_config.py 配置邮箱路径
  3. 配置5sim/captcha密钥（如需要）

第三步：运行
  python main.py -n 10

详细说明请阅读 README.md

= 必需文件 =
- hot1000个.txt (邮箱文件，需单独获取)
- app_config.py (配置文件)
EOF

# 打包
echo "打包中..."
cd /tmp
zip -r "${OUTPUT_ZIP}" ${PACKAGE_NAME}

# 移动到桌面
mv "/tmp/${OUTPUT_ZIP}" "/home/jzy/桌面/${OUTPUT_ZIP}"

# 清理
rm -rf /tmp/${PACKAGE_NAME}

echo "打包完成: /home/jzy/桌面/${OUTPUT_ZIP}"
