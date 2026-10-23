# SimSpace 仿真运行时容器
# 基底沿用 browser-dev-image(XFCE + Xvfb + x11vnc + noVNC + Chrome + conda py3.11)
FROM browser-dev-image:latest

ENV DEBIAN_FRONTEND=noninteractive
ENV TZ=Asia/Shanghai
ENV LANG=zh_CN.UTF-8
ENV LC_ALL=C.UTF-8
ENV DISPLAY=:0

# ---------------------------------------------------------------- 运行时依赖
RUN find /etc/apt -name '*.list' -exec sed -i 's|http://archive.ubuntu.com/ubuntu|http://mirrors.aliyun.com/ubuntu|g; s|https://archive.ubuntu.com/ubuntu|http://mirrors.aliyun.com/ubuntu|g' {} \; || true

RUN apt-get update && apt-get install -y --no-install-recommends \
        x11vnc xvfb supervisor websockify socat \
        ffmpeg curl wget git vim htop \
        libnss3 libgbm1 libasound2 libxshmfence1 libxfixes3 libxdamage1 \
        libxrandr2 libxtst6 libxcomposite1 libxkbcommon0 libdrm2 \
        libgtk-3-0 libatspi2.0-0 libcups2 libxinerama1 libpulse0 \
        libxdo3 libxcb-randr0 libxcb-shape0 libxcb-xfixes0 \
        libva2 libva-drm2 libva-x11-2 libgstreamer-plugins-base1.0-0 \
        libsystemd0 fonts-noto-cjk libegl1 libgles2 libgl1-mesa-dri \
    && rm -rf /var/lib/apt/lists/*

# RustDesk 官方 deb(宿主机经代理预下载,避免构建期网络问题)
COPY dl/rustdesk.deb /tmp/rustdesk.deb
RUN apt-get update \
    && (apt-get install -y --no-install-recommends /tmp/rustdesk.deb \
        || apt-get install -y --no-install-recommends --force-depends /tmp/rustdesk.deb) \
    && rm -f /tmp/rustdesk.deb \
    && rm -rf /var/lib/apt/lists/* || true

# ---------------------------------------------------------------- Python 依赖
ENV PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
RUN pip install --no-cache-dir \
        'fastapi==0.115.6' \
        'uvicorn[standard]==0.34.0' \
        'python-multipart==0.0.20' \
        'numpy>=1.26' \
        'pillow==10.4.0' \
        'matplotlib==3.9.4'

# ---------------------------------------------------------------- Rust 工具链
# M1-R 的 T0 决定之一:**rustup + 版本钉死 + 单阶段构建**。
#   内核**零第三方依赖** ⇒ cargo 不需要拉 crates ⇒ 构建可重复(可离线)。
#   镜像里 Rust 与 Python **同住** ⇒ `python3 -m kernel` 与 Rust 内核都能跑,
#   且产出**同一个信封**(差分对拍在容器里也是 77/77)。
ENV RUSTUP_HOME=/root/.rustup
ENV CARGO_HOME=/root/.cargo
ENV PATH=/root/.cargo/bin:${PATH}
# 镜像源:国内直连 crates.io 慢 ⇒ 走镜像;内核无第三方依赖,这一步只为工具链自身。
ENV RUSTUP_DIST_SERVER=https://mirrors.tuna.tsinghua.edu.cn/rustup
ENV RUSTUP_UPDATE_ROOT=https://mirrors.tuna.tsinghua.edu.cn/rustup/rustup
ARG RUST_VERSION=1.99.1
RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs \
        | sh -s -- -y --no-modify-path --profile minimal --default-toolchain ${RUST_VERSION} \
    && rm -rf /root/.cargo/registry/cache /root/.cargo/registry/index
# 工具链版本**钉死**在仓库里(kernel-rs/rust-toolchain.toml),构建可重复。
COPY kernel-rs/rust-toolchain.toml /opt/simspace/rust-toolchain.toml
RUN cargo --version && rustc --version

# ---------------------------------------------------------------- SimSpace 运行时
# ⚠ 2026-10-22:**M1-R 已落地**:①**语言中立的验收套件**(conformance/:信封契约 +
#   夹具扩展库规格 + 77 个用例 + 跑测器 + 两个适配器);②**Rust 内核**(kernel-rs/:
#   零第三方依赖 + 稳定 C ABI + SoA + BVH);③Python 版 kernel/ 保留为**语义参考实现**
#   (差分对拍的一边,不退役)。
# ⚠ 2026-10-22:**M1 竖切的内核已落地**(kernel/ 14 个模块,纯标准库)。
#   运行时按新的需求与案例重做:批量(M2)/并行(M3)/复核(M4)/跨机(M5)尚未做;
#   **故意没有 HTTP 服务**(`simspace.api` 不存在)—— 界面与 API 不在本轮范围。
#   kernel/ 由 manage.sh 挂载进来(见 manage.sh 的 EXTRA_MOUNTS);
#   这里保留占位目录,保证 PYTHONPATH 与 SIMSPACE_EXAMPLES 两个环境变量成立。
#   viewer/ 仍是容器前端资产,继续 COPY。
COPY viewer/ /opt/simspace/viewer/
RUN mkdir -p /opt/simspace/kernel /opt/simspace/examples

ENV PYTHONPATH=/opt/simspace/kernel
ENV SIMSPACE_ARTIFACTS=/workspace/artifacts
ENV SIMSPACE_EXAMPLES=/opt/simspace/examples
ENV SIMSPACE_VIEWER=/opt/simspace/viewer

RUN mkdir -p /workspace/artifacts /workspace/scratch /root/.config/rustdesk \
    && printf '[options]\nkeyboard = en-us\n' > /root/.config/rustdesk/RustDesk2.toml \
    && chmod -R a+rX /opt/simspace

# ---------------------------------------------------------------- 服务编排
COPY supervisord-simspace.conf /etc/supervisor/conf.d/simspace.conf
COPY simspace-entrypoint.sh /usr/local/bin/simspace-entrypoint.sh
COPY start-rustdesk.sh /usr/local/bin/start-rustdesk.sh
COPY start-kiosk.sh /usr/local/bin/start-kiosk.sh
RUN chmod +x /usr/local/bin/simspace-entrypoint.sh /usr/local/bin/start-rustdesk.sh \
    /usr/local/bin/start-kiosk.sh

EXPOSE 22 5900 6080 8900 8888

WORKDIR /workspace

ENTRYPOINT ["/usr/local/bin/simspace-entrypoint.sh"]
CMD []
