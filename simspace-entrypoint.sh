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
  ✅ 内核已落地(Rust,零第三方依赖):空间 · 时间步 · 求接触 ·
     四槽判定记录 · 出处 · 运行级摘要。用法:
       cargo build --release --manifest-path /opt/simspace/kernel-rs/Cargo.toml
       /opt/simspace/kernel-rs/target/release/simspace-kernel \
         --request <file.json> --envelope        # 跑一个请求(退出码 = 信封的 exit_code)
       /opt/simspace/kernel-rs/target/release/conformance   # 验收套件(100 个用例 + 快照比对)
       cargo test --manifest-path /opt/simspace/kernel-rs/Cargo.toml   # 单元测试
  ✅ 验收套件在 /opt/simspace/conformance(用例 + 快照);用例生成器:
       cargo run --release --manifest-path /opt/simspace/kernel-rs/Cargo.toml --bin gen_cases
  ⚠ 批量(M2 已做)/ 并行(M3)/ 复核(M4)/ 跨机(M5) 尚未做;**故意没有 HTTP 服务**(8900 未启用)。
  需求与案例见 /opt/simspace/docs/{REQUIREMENTS.md,CASES.md}
  可视化界面 (noVNC) : http://<host>:6080/vnc.html
  仿真 API / Viewer  : http://<host>:8900/   (本轮不开)
  SSH                : ssh -p <port> root@<host>
  RustDesk           : 见 /workspace/scratch/rustdesk_id.txt

EOF

exec /usr/bin/supervisord -c /etc/supervisor/supervisord.conf
