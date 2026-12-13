#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**EXR 读回**(纯标准库)—— G8 的对拍工具用它读**线性 HDR 帧**。

★ 为什么需要它:我们的 HDR 帧体是**自研 EXR**(ZIP 包裹 · 未压缩 · half · B/G/R),
  参考渲染器那一侧给的是**别的 EXR**(裸容器 · PIZ 压缩 · float)⇒
  两边的字节不同 ⇒ 要在**数值**层面对比(能量直方图)而不是在字节层面对比。

★ 支持的子集(够用就停):
  - 容器:**裸 EXR** 或 **ZIP(存储型)包裹**(我们自己的那种);
  - 压缩:**仅无压缩**(NO_COMPRESSION = 0)—— PIZ/ZIP 等一律明确报错(不许猜);
  - 通道:**half(1) / float(2)**,通道名 B/G/R(★ **按名字归位,不按通道表位置**);
  - 布局:**扫描线**(scanline),行内按通道顺序整行排列。

★★ **通道按名字归位**(2026-11-26 · G8.5 修的 bug):我们自研的帧体与参考渲染器
  写的都是 **B/G/R** 的通道表 ⇒ 旧读法按位置取 ⇒ **R 与 B 对调** ⇒ 红色的墙
  被读成蓝的 ⇒ 能量比与相似度全失真。**OpenEXR 的通道表顺序是任意的 ⇒ 只能按名字取。**

★ 只读;不装包;不联网。
"""

import struct
import zipfile

# ★ EXR 通道类型。
PIXEL_TYPE_HALF = 1
PIXEL_TYPE_FLOAT = 2
PIXEL_TYPE_UINT = 0


class ExrError(Exception):
    """读不了 EXR(消息要说清是哪一条不满足)。"""


def _read_cstr(blob, cursor):
    end = blob.index(b"\x00", cursor)
    return blob[cursor:end].decode("utf-8", "replace"), end + 1


def _extract_payload(blob):
    """⇒ (载荷字节, 载荷在文件里的起始偏移)。裸容器 / ZIP 包裹都支持。"""
    if blob[:4] == b"PK\x03\x04":
        # ★ ZIP(存储型)⇒ 手工取载荷(不引 zipfile 的解压路径 ⇒ 只支持"存储")。
        compression = struct.unpack_from("<H", blob, 8)[0]
        if compression != 0:
            raise ExrError("EXR:ZIP 容器里的条目不是存储型(压缩方式 %d)⇒ 不支持" % compression)
        compressed_size = struct.unpack_from("<I", blob, 18)[0]
        name_length = struct.unpack_from("<H", blob, 26)[0]
        extra_length = struct.unpack_from("<H", blob, 28)[0]
        data_start = 30 + name_length + extra_length
        payload = blob[data_start:data_start + compressed_size]
        return payload, data_start
    if blob[:4] == b"PK\x05\x06":
        raise ExrError("EXR:ZIP 容器是空的")
    # ★ 裸 EXR。
    return blob, 0


def read_exr_rgb(path):
    """读一个 EXR ⇒ `(width, height, pixels)`。

    `pixels` = 行优先 · 每像素 3 个 float(RGB 顺序)· 线性值。
    """
    with open(path, "rb") as fh:
        blob = fh.read()
    payload, payload_offset = _extract_payload(blob)
    if len(payload) < 8 or payload[:4] != bytes([0x76, 0x2F, 0x31, 0x01]):
        raise ExrError("EXR:魔数不对(%s)" % path)
    version = struct.unpack_from("<I", payload, 4)[0]
    if version & 0xFF != 2:
        raise ExrError("EXR:只支持扫描线图像(版本 %d)" % version)
    if version & 0x0200:
        raise ExrError("EXR:不支持分块(tile)图像")

    cursor = 8
    channels = []
    compression = None
    data_window = None
    while cursor < len(payload) and payload[cursor] != 0:
        name, cursor = _read_cstr(payload, cursor)
        kind, cursor = _read_cstr(payload, cursor)
        size = struct.unpack_from("<I", payload, cursor)[0]
        cursor += 4
        value = payload[cursor:cursor + size]
        cursor += size
        if name == "channels" and kind == "chlist":
            inner = 0
            while inner < len(value) and value[inner] != 0:
                channel_name, inner = _read_cstr(value, inner)
                pixel_type = struct.unpack_from("<i", value, inner)[0]
                inner += 16
                channels.append((channel_name, pixel_type))
        elif name == "compression" and kind == "compression":
            compression = value[0] if value else None
        elif name == "dataWindow" and kind == "box2i":
            data_window = struct.unpack_from("<4i", value, 0)
    # ★ 属性表以**一个空字节**结束 ⇒ 吃掉它(不吃 ⇒ 扫描线偏移表位置差 1 字节 ⇒ 偏移全错)。
    cursor += 1
    if compression != 0:
        raise ExrError(
            "EXR:只支持无压缩(NO_COMPRESSION)—— 得到 %r"
            "(参考渲染器默认写 PIZ ⇒ 这一条是 G5 边界④ 的**未收口**部分)" % (compression,)
        )
    if data_window is None:
        raise ExrError("EXR:没有 dataWindow")
    x_min, y_min, x_max, y_max = data_window
    if x_min != 0 or y_min != 0:
        raise ExrError("EXR:只支持从 (0,0) 开始的窗口")
    width = x_max - x_min + 1
    height = y_max - y_min + 1
    if len(channels) != 3:
        raise ExrError("EXR:只支持三个通道(得到 %d)" % len(channels))

    # ★ 通道表顺序 ⇒ 每行按这个顺序整行排列。
    #   ★★ **通道必须按"名字"取,不能按"位置"取**(G8.5 修的 bug):
    #   OpenEXR 的通道表顺序是**任意的**(我们自研的帧体写的是 B/G/R;
    #   参考渲染器那一侧写的也是 B/G/R)⇒ 按位置取会把 **R 与 B 对调**
    #   ⇒ 红色的墙会读成蓝的 ⇒ 对拍数字全错(2026-11-26 实测:整个 Cornell 盒的
    #   红墙被读成蓝墙,能量比与相似度全失真)。**通道名是唯一的口径。**
    order = []
    for channel_name, pixel_type in channels:
        if pixel_type not in (PIXEL_TYPE_HALF, PIXEL_TYPE_FLOAT):
            raise ExrError("EXR:只支持 half / float 通道(%s 的类型是 %d)" % (channel_name, pixel_type))
        order.append((channel_name, pixel_type))
    index_of = {}
    for position, (channel_name, _pixel_type) in enumerate(order):
        index_of[channel_name] = position
    for wanted in ("R", "G", "B"):
        if wanted not in index_of:
            raise ExrError("EXR:没有 %s 通道" % wanted)

    pixels = [0.0] * (width * height * 3)
    table = cursor
    bytes_per_channel = 2 if order[0][1] == PIXEL_TYPE_HALF else 4
    expected_row_bytes = width * len(order) * bytes_per_channel
    for row in range(height):
        absolute = struct.unpack_from("<Q", payload, table + row * 8)[0]
        offset = absolute - payload_offset
        if offset < 0 or offset + 8 > len(payload):
            raise ExrError("EXR:第 %d 行的扫描线偏移越界" % row)
        _y = struct.unpack_from("<i", payload, offset)[0]
        # ★ **两种扫描线块布局**:
        #   · **标准 OpenEXR**:`y(i32)` + `像素数据长度(i32)` + 数据;
        #   · **我们自研的那种**:`y(i32)` + 数据(**没有长度字段**)。
        #   判据:长度字段 == 这一行应有的字节数 ⇒ 标准;否则按自研布局读。
        declared = struct.unpack_from("<i", payload, offset + 4)[0]
        if declared == expected_row_bytes:
            data_start = offset + 8
        else:
            data_start = offset + 4
        cursor_pixel = data_start
        # ★ **按通道名归位**:R ⇒ 0 · G ⇒ 1 · B ⇒ 2(与通道表里的位置无关)。
        row_pixels = {"R": None, "G": None, "B": None}
        for position, (channel_name, pixel_type) in enumerate(order):
            if pixel_type == PIXEL_TYPE_HALF:
                values = struct.unpack_from("<%de" % width, payload, cursor_pixel)
                cursor_pixel += 2 * width
            else:
                values = struct.unpack_from("<%df" % width, payload, cursor_pixel)
                cursor_pixel += 4 * width
            row_pixels[channel_name] = values
        for x in range(width):
            base = (row * width + x) * 3
            pixels[base] = float(row_pixels["R"][x])
            pixels[base + 1] = float(row_pixels["G"][x])
            pixels[base + 2] = float(row_pixels["B"][x])
    return width, height, pixels


def read_pfm_rgb(path):
    """读一个 **PFM**(Portable Float Map)⇒ `(width, height, pixels)`(线性 · RGB · 行优先)。

    ★ PFM 的行序是**自下而上**(色彩科学的老约定)⇒ 这里翻回来(第一行 = 图像最上面一行)。
    """
    with open(path, "rb") as fh:
        header = fh.readline().strip()
        if header != b"PF":
            raise ExrError("PFM:魔数不对(要 PF)")
        dims = fh.readline().split()
        width = int(dims[0])
        height = int(dims[1])
        scale = float(fh.readline().strip())
        if scale == 0:
            raise ExrError("PFM:scale 是 0")
        # ★ **负 scale = 小端**(PFM 的老约定);正 scale = 大端 ⇒ 只支持小端。
        if scale > 0:
            raise ExrError("PFM:只支持小端(负 scale)")
        data = fh.read()
    need = width * height * 3 * 4
    if len(data) < need:
        raise ExrError("PFM:数据不够(%d < %d)" % (len(data), need))
    values = struct.unpack_from("<%df" % (width * height * 3), data, 0)
    pixels = [0.0] * (width * height * 3)
    for row in range(height):
        source = (height - 1 - row) * width * 3
        target = row * width * 3
        pixels[target:target + width * 3] = values[source:source + width * 3]
    return width, height, pixels
