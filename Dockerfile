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

# ---------------------------------------------------------------- SimSpace 运行时
# ⚠ 2026-10-21:旧实现(kernel/ 与 examples/)已删除 —— 运行时正在按新的需求与案例重做。
#   这里只保留**占位目录**(保住 PYTHONPATH 与 SIMSPACE_EXAMPLES 两个环境变量),
#   避免将来 `docker build` 因 COPY 源不存在而失败。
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
