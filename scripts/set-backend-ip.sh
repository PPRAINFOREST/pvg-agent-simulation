#!/usr/bin/env bash
# 自动取 Mac 当前热点/WiFi IPv4 → 写入 App 后端地址 → 重建 dist → cap sync。
# 解决 iPhone 热点给 Mac 分配的地址每次可能变化（本次 172.20.10.9）。
set -euo pipefail
cd "$(dirname "$0")/.."

IFACE=$(route -n get default 2>/dev/null | awk '/interface:/{print $2}')
IP=$(ipconfig getifaddr "${IFACE:-en0}" 2>/dev/null || true)
if [ -z "$IP" ]; then echo "未取到 Mac IP，确认已连热点/WiFi"; exit 1; fi
URL="http://${IP}:8000"
echo ">> Mac 当前后端地址：${URL}（接口 ${IFACE:-en0}）"

python3 - "$URL" <<'PY'
import pathlib, re, sys
p = pathlib.Path("src/config/api-config.ts")
s = p.read_text(encoding="utf-8")
s2, n = re.subn(
    r"const NATIVE_BASE_URL = 'http://[^']+';",
    "const NATIVE_BASE_URL = %r;" % sys.argv[1], s, count=1)
assert n == 1, "未找到 NATIVE_BASE_URL 行"
p.write_text(s2, encoding="utf-8")
print(">> 已写入 src/config/api-config.ts")
PY

echo ">> 构建前端..."
npm run build
echo ">> 同步 iOS 工程..."
npx cap sync
echo ">> 完成：App 后端地址已指向 ${URL}；接着可跑 scripts/ios-install.sh"
