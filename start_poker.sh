#!/bin/bash
# 德州扑克游戏 - 公网访问启动脚本

echo "🎰 启动德州扑克游戏服务器..."
echo "================================"

# 启动 HTTP 服务器
cd /home/admin/.copaw
if ! pgrep -f "python3.*http.server" > /dev/null; then
    nohup python3 -m http.server 8080 > /tmp/poker_server.log 2>&1 &
    echo "✅ HTTP 服务器已启动 (端口 8080)"
else
    echo "✅ HTTP 服务器已运行"
fi

sleep 1

# 检查 ngrok
if command -v ngrok &> /dev/null; then
    echo ""
    echo "🌐 启动 ngrok 隧道..."
    echo ""
    ngrok http 8080
else
    echo "❌ ngrok 未安装"
    echo ""
    echo "请先安装 ngrok:"
    echo "  1. 访问 https://ngrok.com 注册账号"
    echo "  2. 下载 ngrok: curl -s https://ngrok.io/download.sh | bash"
    echo "  3. 设置 token: ngrok config add-authtoken YOUR_TOKEN"
    echo "  4. 重新运行此脚本"
    echo ""
    echo "或者尝试 localhost.run (需要 SSH 公钥):"
    echo "  ssh -R 80:localhost:8080 localhost.run"
fi