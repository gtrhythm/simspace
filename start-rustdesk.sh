#!/bin/bash
# RustDesk 客户端(仅保证"可被配置",不内置任何账号/服务器/密码策略)
#
# 可配置项(环境变量,启动容器时传入):
#   SIMSPACE_RUSTDESK_SERVER   自建 ID 服务器地址,例: hbbs.example.com:21116
#   SIMSPACE_RUSTDESK_RELAY    自建中继地址,       例: hbbs.example.com:21117
#   SIMSPACE_RUSTDESK_KEY      自建服务器的公钥
#   SIMSPACE_RUSTDESK_PASSWORD 无人值守密码(留空则不设置)
#   SIMSPACE_RUSTDESK_PROXY    出站代理,例: http://host.docker.internal:17890
#
# 身份密钥持久化在 /workspace/scratch/id_ed25519(宿主机目录),
# 控制平面可用 `rustdesk --get-id` 取到稳定 ID 并绑定到自己的编排里。
export DISPLAY=:0
export HOME=/root
export XDG_RUNTIME_DIR=/tmp/runtime-root
mkdir -p "$XDG_RUNTIME_DIR" /root/.config/rustdesk /workspace/scratch
chmod 700 "$XDG_RUNTIME_DIR"

[ -n "$SIMSPACE_RUSTDESK_PROXY" ] && {
    export http_proxy="$SIMSPACE_RUSTDESK_PROXY" https_proxy="$SIMSPACE_RUSTDESK_PROXY"
    export HTTP_PROXY="$SIMSPACE_RUSTDESK_PROXY" HTTPS_PROXY="$SIMSPACE_RUSTDESK_PROXY"
}

RD=/usr/bin/rustdesk
[ -x "$RD" ] || RD=/usr/share/rustdesk/rustdesk
if [ ! -x "$RD" ]; then
    echo "rustdesk not installed" >&2
    sleep infinity
fi

RDCFG=/root/.config/rustdesk
SCRATCH=/workspace/scratch
IDFILE=$SCRATCH/rustdesk_id.txt

# 1) 恢复持久化身份(容器重建后 ID 不变)
if [ -f "$SCRATCH/id_ed25519" ] && [ ! -f "$RDCFG/id_ed25519" ]; then
    cp -f "$SCRATCH/id_ed25519" "$SCRATCH/id_ed25519.pub" "$RDCFG/" 2>/dev/null || true
    echo "restored persisted rustdesk identity" >&2
fi

# 2) 无人值守密码:仅在显式提供时设置(手改 TOML 会导致 "Bad TOML data")
if [ -n "$SIMSPACE_RUSTDESK_PASSWORD" ]; then
    "$RD" --password "$SIMSPACE_RUSTDESK_PASSWORD" >/dev/null 2>&1 \
        && echo "unattended password set" >&2
fi

# 3) 启动客户端;自建控制平面参数透传
ARGS=()
[ -n "$SIMSPACE_RUSTDESK_SERVER" ] && ARGS+=(--server "$SIMSPACE_RUSTDESK_SERVER")
[ -n "$SIMSPACE_RUSTDESK_RELAY" ]  && ARGS+=(--relay "$SIMSPACE_RUSTDESK_RELAY")
[ -n "$SIMSPACE_RUSTDESK_KEY" ]    && ARGS+=(--key "$SIMSPACE_RUSTDESK_KEY")

"$RD" "${ARGS[@]}" >/dev/null 2>&1 &
RD_PID=$!

# 4) 等注册完成后记录 ID 与身份密钥(供控制平面绑定)
ID=""
for i in $(seq 1 30); do
    sleep 2
    ID=$("$RD" --get-id 2>/dev/null | tr -dc '0-9')
    [ -n "$ID" ] && break
done
echo "$ID" > "$IDFILE"
sleep 2
[ -f "$RDCFG/id_ed25519" ] && cp -f "$RDCFG/id_ed25519" "$RDCFG/id_ed25519.pub" "$SCRATCH/" 2>/dev/null || true
cat > "$SCRATCH/rustdesk_info.txt" <<EOF
RustDesk ID : $ID
Identity key: $SCRATCH/id_ed25519 (.pub)
Hint        : 控制平面用 'docker exec simspace rustdesk --get-id' 取 ID;
              自建服务端时给容器传 SIMSPACE_RUSTDESK_SERVER / _RELAY / _KEY 即可。
EOF
echo "rustdesk id=$ID" >&2

wait $RD_PID
