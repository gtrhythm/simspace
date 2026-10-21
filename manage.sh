#!/bin/bash
# SimSpace 容器管理脚本(宿主机执行)
#
#   ./manage.sh build     重新构建镜像
#   ./manage.sh up        启动/重建容器(工作目录绑定到宿主机目录 + 软链接)
#                         容器内可见: /opt/simspace/{viewer,prompts,docs}
#                         (kernel/ 与 examples/ 已随旧实现删除,占位目录在镜像里)
#   ./manage.sh down      停止容器
#   ./manage.sh remap     容器重建后重新确认软链接
#   ./manage.sh status    查看状态
#   ./manage.sh logs      查看日志
#
# 目录约定(宿主机):
#   /data/wyc/for_docker/simspace/            源码(viewer/prompts/docs/Dockerfile;内核已删除待重做)
#   /data/wyc/for_docker/simspace_runtime/    simspace 容器的工作目录(容器内 /workspace)
#   /data/wyc/for_docker/simspace_workspace   软链接 -> simspace_runtime
set -e

ROOT=/data/wyc/for_docker
SRC=$ROOT/simspace
LIVE=$ROOT/simspace_runtime
LINK=$ROOT/simspace_workspace
NAME=simspace
PORTS="-p 22240:22 -p 5940:5900 -p 6090:6080 -p 8900:8900 -p 8888:8888"
# ⚠ 2026-10-21:旧实现(kernel/、examples/)已删除,不再挂载 ——
#   docker 会把不存在的宿主路径**自动创建成空目录**,导致"删掉的目录又回来"。
#   运行时重做后,把这两条加回来即可。
EXTRA_MOUNTS="-v $SRC/viewer:/opt/simspace/viewer \
              -v $SRC/prompts:/opt/simspace/prompts \
              -v $SRC/docs:/opt/simspace/docs"

sudo_() { echo wangyuchen | sudo -S "$@" >/dev/null 2>&1; }

ensure_dirs() {
    sudo_ mkdir -p "$LIVE/artifacts" "$LIVE/scratch"
    sudo_ chown -R wyc:wyc "$LIVE"
    sudo_ ln -sfn simspace_runtime "$LINK"
    sudo_ chown -h wyc:wyc "$LINK"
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
    echo "软链接: $(readlink -f "$LINK")"
    ls -la "$LINK"
    ;;
status)
    docker ps --filter "name=$NAME" --format "{{.Names}} {{.Status}} {{.Ports}}"
    echo "软链接: $LINK -> $(readlink "$LINK" 2>/dev/null || echo '(缺失)')"
    echo "容器工作目录内容:"; ls -la "$LINK" 2>/dev/null || true
    ;;
logs)
    docker exec "$NAME" supervisorctl status
    for s in simspace-api rustdesk simspace-kiosk; do
        echo "=== $s ==="; docker exec "$NAME" tail -20 "/var/log/supervisor/$s.err" 2>/dev/null || true
    done
    ;;
*)
    echo "用法: $0 {build|up|down|remap|status|logs}"; exit 1
    ;;
esac
