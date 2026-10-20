#!/bin/bash
# SimSpace 容器入口
set -e

# 固定时区
ln -snf /usr/share/zoneinfo/$TZ /etc/localtime 2>/dev/null || true
echo $TZ > /etc/timezone 2>/dev/null || true

# 产物目录
mkdir -p /workspace/artifacts /workspace/scratch

# 打印信息
cat <<'EOF'

  SimSpace — 面向 Agent 调度的多保真仿真运行时
  ------------------------------------------------
  可视化界面 (noVNC) : http://<host>:6080/vnc.html
  仿真 API / Viewer  : http://<host>:8900/
  API 文档           : http://<host>:8900/docs
  SSH                : ssh -p <port> root@<host>
  RustDesk           : 见 /workspace/scratch/rustdesk_id.txt

EOF

exec /usr/bin/supervisord -c /etc/supervisor/supervisord.conf
