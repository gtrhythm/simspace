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
  ✅ M1 竖切的内核已落地(/opt/simspace/kernel):空间 · 时间步 · 求接触 ·
     四槽判定记录 · 出处 · 运行级摘要。用法:
       python3 -m kernel --steps 1            # 跑 M-1 拼接装配件(20 个接触面)
       python3 /opt/simspace/tests/run_tests.py   # 114 条证伪测试
  ⚠ 批量 / 并行 / 复核 / 跨机 尚未做;**故意没有 HTTP 服务**(8900 未启用)。
  需求与案例见 /opt/simspace/docs/{REQUIREMENTS.md,CASES.md}
  可视化界面 (noVNC) : http://<host>:6080/vnc.html
  仿真 API / Viewer  : http://<host>:8900/   (本轮不开)
  SSH                : ssh -p <port> root@<host>
  RustDesk           : 见 /workspace/scratch/rustdesk_id.txt

EOF

exec /usr/bin/supervisord -c /etc/supervisor/supervisord.conf
