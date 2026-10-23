#!/bin/bash
# SimSpace 容器管理脚本(宿主机执行)
#
#   ./manage.sh build     重新构建镜像
#   ./manage.sh up        启动/重建容器(工作目录绑定到宿主机目录 + 软链接)
#                         容器内可见: /opt/simspace/{viewer,prompts,docs,kernel,kernel-rs,conformance}
#   ./manage.sh down      停止容器
#   ./manage.sh remap     容器重建后重新确认软链接
#   ./manage.sh status    查看状态
#   ./manage.sh logs      查看日志
#   ./manage.sh verify    **完成判据第 8 条**:容器里跑一遍"三者都在 + 差分对拍"
#
# 目录约定(宿主机):
#   /data/wyc/for_docker/simspace/            源码(viewer/prompts/docs/kernel/kernel-rs/conformance/Dockerfile)
#   /data/wyc/for_docker/simspace_runtime/    simspace 容器的工作目录(容器内 /workspace)
#   /data/wyc/for_docker/simspace_workspace   软链接 -> simspace_runtime
set -e

ROOT=/data/wyc/for_docker
SRC=$ROOT/simspace
LIVE=$ROOT/simspace_runtime
LINK=$ROOT/simspace_workspace
NAME=simspace
PORTS="-p 22240:22 -p 5940:5900 -p 6090:6080 -p 8900:8900 -p 8888:8888"
# ⚠ 2026-10-22:M1 竖切的内核已落地(kernel/)⇒ 把它挂回去。
#   旧实现删除时把这条注释掉了,免得"删掉的目录又回来";现在目录真的存在。
# ⚠ 2026-10-22:**完成判据第 8 条**要求"容器里三者都在"
#   (Rust 内核 + 验收套件 + Python 参考实现)⇒ kernel-rs/ 与 conformance/ 也挂进去。
#   kernel-rs/ 挂的是**源码**;容器里现场 `cargo build --release` 就能跑
#   (镜像里已装好钉死版本的 Rust 工具链,内核零第三方依赖 ⇒ 可离线构建)。
EXTRA_MOUNTS="-v $SRC/viewer:/opt/simspace/viewer \
              -v $SRC/prompts:/opt/simspace/prompts \
              -v $SRC/docs:/opt/simspace/docs \
              -v $SRC/kernel:/opt/simspace/kernel \
              -v $SRC/kernel-rs:/opt/simspace/kernel-rs \
              -v $SRC/conformance:/opt/simspace/conformance"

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
verify)
    # 完成判据第 8 条:**容器里三者都在且都能跑**
    #   (Rust 内核 + 验收套件 + Python 参考实现)⇒ 差分对拍在容器里也是 77/77。
    #   目标目录放容器本地(/tmp),不去污染宿主挂载出来的 kernel-rs/target。
    docker exec -e CARGO_TARGET_DIR=/tmp/simspace-target \
        -e SIMSPACE_KERNEL_BIN=/tmp/simspace-target/release/simspace-kernel \
        "$NAME" bash -lc '
            set -e
            echo "=== 0) 三者在位 ==="
            ls -d /opt/simspace/kernel /opt/simspace/kernel-rs /opt/simspace/conformance
            echo "=== 1) 造 Rust 内核(容器内现场编) ==="
            cd /opt/simspace/kernel-rs && cargo build --release
            echo "=== 2) Python 参考实现跑一个请求 ==="
            cd /opt/simspace
            python3 -c "
import json, subprocess, sys, tempfile, os
sys.path.insert(0, \"/opt/simspace\")
from kernel import scenario
req = {\"space_id\": \"m1-assembly\", \"definition\": scenario.make_definition(faces=2), \"steps\": 1}
fh = tempfile.NamedTemporaryFile(\"w\", suffix=\".json\", delete=False, encoding=\"utf-8\")
json.dump(req, fh, ensure_ascii=False); fh.close()
out = subprocess.run([\"python3\", \"-m\", \"kernel\", \"--request\", fh.name, \"--envelope\"],
                     capture_output=True, text=True, cwd=\"/opt/simspace\")
env = json.loads(out.stdout)
print(\"python_ref  exit_code=\", env[\"exit_code\"], \" records=\", len(env[\"records\"]))
os.unlink(fh.name)
"
            echo "=== 3) 差分对拍(容器里也要 77/77) ==="
            python3 conformance/run.py --diff python_ref rust_kernel
            echo "=== 4) 单元测试与设计自检 ==="
            python3 tests/run_tests.py 2>&1 | tail -3
            python3 docs/design/selfcheck.py 2>&1 | tail -2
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
