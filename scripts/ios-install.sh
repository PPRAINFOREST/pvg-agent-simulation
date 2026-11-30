#!/usr/bin/env bash
# 命令行构建真机包并安装到已连接（数据线或同网）的 iPhone；免费 Personal Team 自动签名。
# 用法：scripts/ios-install.sh [设备UDID]
set -euo pipefail
cd "$(dirname "$0")/.."
UDID="${1:-00008130-000208E80121001C}"

echo ">> 构建真机 Debug 包（自动签名）：$UDID"
xcodebuild -project ios/App/App.xcodeproj -scheme App -configuration Debug \
  -destination "id=$UDID" -allowProvisioningUpdates build

APP=$(find "$HOME/Library/Developer/Xcode/DerivedData" \
  -path "*Debug-iphoneos/App.app" -type d 2>/dev/null | sort | tail -1)
[ -n "$APP" ] || { echo "未找到构建产物 App.app"; exit 1; }
echo ">> 产物：$APP"

DID=$(xcrun devicectl list devices 2>/dev/null | awk 'NR>2 && /connected/{print $3; exit}')
if [ -n "$DID" ]; then
  echo ">> 安装到设备：$DID"
  xcrun devicectl device install app --device "$DID" "$APP"
  echo ">> 已安装。可在手机点开，或："
  echo "   xcrun devicectl device process launch --device $DID com.shiqile.pvgsocial"
else
  echo ">> 未发现 connected 真机：插好数据线并解锁手机后重试，或在 Xcode 选设备点 Run。"
fi
