#!/bin/bash
# 桌面 kiosk:自动打开 SimSpace 可视化界面,让 VNC/RustDesk 接入后直接看到仿真
export DISPLAY=:0
export HOME=/root

CHROME=""
for c in /usr/local/bin/chrome /usr/local/bin/google-chrome /usr/local/bin/chromium /usr/bin/chromium-browser; do
    [ -x "$c" ] && CHROME="$c" && break
done
[ -z "$CHROME" ] && { echo "no chrome found; skip kiosk"; sleep infinity; }

# 等 API 起来
for i in $(seq 1 60); do
    if curl -sf http://127.0.0.1:8900/api/v1/health >/dev/null 2>&1; then break; fi
    sleep 1
done

rm -rf /root/.config/chrome-kiosk
exec "$CHROME" \
    --no-sandbox --disable-dev-shm-usage --disable-gpu \
    --user-data-dir=/root/.config/chrome-kiosk \
    --kiosk --start-fullscreen \
    --window-position=0,0 \
    "http://127.0.0.1:8900/"
