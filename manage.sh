#!/bin/bash
# SimSpace 容器管理脚本(宿主机执行)
#
#   ./manage.sh build     重新构建镜像
#   ./manage.sh up        启动/重建容器(工作目录绑定到宿主机目录 + 软链接)
#                         容器内可见: /opt/simspace/{viewer,prompts,docs,kernel-rs,conformance}
#   ./manage.sh down      停止容器
#   ./manage.sh remap     容器重建后重新确认软链接
#   ./manage.sh status    查看状态
#   ./manage.sh logs      查看日志
#   ./manage.sh verify    **完成判据第 8 条**:容器里跑一遍"内核 + 套件 + 快照 + 自检"
#
# 目录约定(宿主机, PROJECT_ROOT = simspace-root, 唯一真源 = $PROJECT_ROOT/env.sh):
#   $PROJECT_ROOT/projects/simspace/     源码(viewer/prompts/docs/kernel-rs/conformance/Dockerfile)
#   $PROJECT_ROOT/artifacts/simspace/    simspace 容器的工作目录(容器内 /workspace)
set -e

# ★ 路径来源: 向上查找 env.sh(唯一真源) —— 不硬编码宿主绝对路径
_self="$(readlink -f "${BASH_SOURCE[0]}")"
_d="$(dirname "$_self")"
while [ "$_d" != "/" ] && [ ! -f "$_d/env.sh" ]; do _d="$(dirname "$_d")"; done
if [ ! -f "$_d/env.sh" ]; then
  echo "ERROR: 向上找不到 simspace-root/env.sh (从 $_self 起)" >&2
  exit 1
fi
. "$_d/env.sh"

SRC="$PROJECTS_ROOT/simspace"
LIVE="$ARTIFACTS_ROOT/simspace"
NAME=simspace
PORTS="-p 22240:22 -p 5940:5900 -p 6090:6080 -p 8900:8900 -p 8888:8888"
# ⚠ 2026-10-23(M2-C 纯 Rust 化):Python 内核(kernel/)已删 ⇒ **不再挂**。
#   完成判据第 8 条现在要求"容器里**内核 + 验收套件 + 快照比对 + 单元测试**都在"
#   ⇒ kernel-rs/ 与 conformance/ 挂进去。
#   kernel-rs/ 挂的是**源码**;容器里现场 `cargo build --release` 就能跑
#   (镜像里已装好钉死版本的 Rust 工具链,内核零第三方依赖 ⇒ 可离线构建)。
EXTRA_MOUNTS="-v $SRC/viewer:/opt/simspace/viewer \
              -v $SRC/prompts:/opt/simspace/prompts \
              -v $SRC/docs:/opt/simspace/docs \
              -v $SRC/kernel-rs:/opt/simspace/kernel-rs \
              -v $SRC/conformance:/opt/simspace/conformance \
              -v $PROJECT_ROOT:/simspace-root"

sudo_() { echo wangyuchen | sudo -S "$@" >/dev/null 2>&1; }

ensure_dirs() {
    sudo_ mkdir -p "$LIVE/artifacts" "$LIVE/scratch"
    sudo_ chown -R wyc:wyc "$LIVE"
}

case "${1:-status}" in
build)
    cd "$SRC" && docker build -t simspace:latest .
    ;;
up)
    ensure_dirs
    docker rm -f "$NAME" >/dev/null 2>&1 || true
    docker run -d --name "$NAME" --restart unless-stopped \
        --add-host host.docker.internal:host-gateway \
        $PORTS \
        -v "$LIVE:/workspace" \
        $EXTRA_MOUNTS \
        -e SIMSPACE_RUSTDESK_PROXY="${SIMSPACE_RUSTDESK_PROXY:-}" \
        ${SIMSPACE_RUSTDESK_SERVER:+-e SIMSPACE_RUSTDESK_SERVER=$SIMSPACE_RUSTDESK_SERVER} \
        ${SIMSPACE_RUSTDESK_RELAY:+-e SIMSPACE_RUSTDESK_RELAY=$SIMSPACE_RUSTDESK_RELAY} \
        ${SIMSPACE_RUSTDESK_KEY:+-e SIMSPACE_RUSTDESK_KEY=$SIMSPACE_RUSTDESK_KEY} \
        ${SIMSPACE_RUSTDESK_PASSWORD:+-e SIMSPACE_RUSTDESK_PASSWORD=$SIMSPACE_RUSTDESK_PASSWORD} \
        simspace:latest
    sleep 20
    docker exec "$NAME" supervisorctl status || true
    ;;
down)
    docker rm -f "$NAME"
    ;;
remap)
    ensure_dirs
    echo "容器工作目录: $(readlink -f "$LIVE")"
    ls -la "$LIVE"
    ;;
status)
    docker ps --filter "name=$NAME" --format "{{.Names}} {{.Status}} {{.Ports}}"
    echo "容器工作目录: $LIVE"
    echo "容器工作目录内容:"; ls -la "$LIVE" 2>/dev/null || true
    ;;
verify)
    # 完成判据第 8 条:**容器里内核 + 验收套件 + 快照比对 + 单元测试都在且都能跑**
    #   (M2-C 纯 Rust 化之后:差分对拍已退役 ⇒ 由**快照层**接管那道网)。
    #   目标目录放容器本地(/tmp),不去污染宿主挂载出来的 kernel-rs/target。
    docker exec -e CARGO_TARGET_DIR=/tmp/simspace-target \
        -e SIMSPACE_KERNEL_BIN=/tmp/simspace-target/release/simspace-kernel \
        "$NAME" bash -lc '
            set -e
            echo "=== 0) 内核与套件在位 ==="
            ls -d /opt/simspace/kernel-rs /opt/simspace/conformance
            ls /opt/simspace/conformance/cases | wc -l
            ls /opt/simspace/conformance/snapshots | wc -l
            echo "=== 1) 造 Rust 内核(容器内现场编) ==="
            cd /opt/simspace/kernel-rs && cargo build --release
            echo "=== 2) 内核跑一个请求 ==="
            cd /opt/simspace
            python3 -c "
import json, subprocess, sys, tempfile, os
case = json.load(open(\"/opt/simspace/conformance/cases/m1-20-faces-20-records.json\"))
fh = tempfile.NamedTemporaryFile(\"w\", suffix=\".json\", delete=False, encoding=\"utf-8\")
json.dump(case[\"request\"], fh, ensure_ascii=False); fh.close()
out = subprocess.run([\"/tmp/simspace-target/release/simspace-kernel\", \"--request\", fh.name, \"--envelope\"],
                     capture_output=True, text=True, cwd=\"/opt/simspace\")
env = json.loads(out.stdout)
print(\"simspace-kernel  exit_code=\", env[\"exit_code\"], \" records=\", len(env[\"records\"]))
os.unlink(fh.name)
"
            echo "=== 3) 验收套件 + 快照比对(容器里也要 100/100) ==="
            /tmp/simspace-target/release/conformance | tail -5
            echo "=== 4) 单元测试与设计自检 ==="
            cd /opt/simspace/kernel-rs && cargo test 2>&1 | tail -5
            cd /opt/simspace && python3 docs/design/selfcheck.py 2>&1 | tail -2
        '
    ;;
logs)
    docker exec "$NAME" supervisorctl status
    for s in simspace-api rustdesk simspace-kiosk; do
        echo "=== $s ==="; docker exec "$NAME" tail -20 "/var/log/supervisor/$s.err" 2>/dev/null || true
    done
    ;;
    *)
    echo "用法: $0 {build|up|down|remap|status|logs|verify}"; exit 1
    ;;
esac
