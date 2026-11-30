#!/usr/bin/env bash
# 一键启动后端（Docker Compose）→ 等待健康 → 打印 Mac 地址 / 加入页 / 二维码。
# 现场用法：iPhone 开热点、Mac 连热点后，跑本脚本。
set -euo pipefail
cd "$(dirname "$0")/.."

IFACE=$(route -n get default 2>/dev/null | awk '/interface:/{print $2}')
IP=$(ipconfig getifaddr "${IFACE:-en0}" 2>/dev/null || true)
[ -n "$IP" ] || { echo "未取到 Mac IP；确认已连 iPhone 热点"; exit 1; }

echo ">> 启动后端（db/redis/api，首次会构建镜像）..."
docker compose up -d --build

echo ">> 等待后端健康..."
ok=""
for _ in $(seq 1 60); do
  if curl -fsS "http://${IP}:8000/health" >/dev/null 2>&1; then ok=1; break; fi
  sleep 1
done
if [ "$ok" != 1 ]; then
  echo "!! 后端未就绪，查看日志：docker compose logs api"; exit 1
fi

cat <<EOF

================ 后端就绪 ================
  Mac 地址     : http://${IP}:8000
  加入网页     : http://${IP}:8000/join
  加入二维码   : http://${IP}:8000/join/qr.png
  健康检查     : http://${IP}:8000/health
------------------------------------------
  若 App 连不上：多为 Mac 地址变化，执行
     scripts/set-backend-ip.sh
  再 scripts/ios-install.sh 重装。
  防睡眠：另开终端执行  caffeinate -dimsu
==========================================
EOF
