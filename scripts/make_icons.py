"""Сгенерировать PNG-иконки PWA без сторонних библиотек.

Запуск из папки cases/02-planner:
    python scripts/make_icons.py
"""

import math
import os
import struct
import zlib

CENTER = 0.5
CORNER_RATIO = 112 / 512
RING_RATIO = 150 / 512
RING_WIDTH_RATIO = 30 / 512
INNER_RATIO = 78 / 512
INNER_WIDTH_RATIO = 26 / 512
DOT_RATIO = 22 / 512


def lerp(a, b, t):
    return a + (b - a) * t


def color_at(t):
    return (
        int(lerp(129, 34, t)),
        int(lerp(140, 211, t)),
        int(lerp(248, 238, t)),
    )


def inside_rounded_rect(x, y, radius):
    if radius <= x <= 1 - radius or radius <= y <= 1 - radius:
        return True
    cx = radius if x < radius else 1 - radius
    cy = radius if y < radius else 1 - radius
    return (x - cx) ** 2 + (y - cy) ** 2 <= radius ** 2


def ring_alpha(distance, radius, width):
    edge = abs(distance - radius) - width / 2
    if edge <= -0.004:
        return 1.0
    if edge >= 0.004:
        return 0.0
    return (0.004 - edge) / 0.008


def make_icon(path, size, maskable=False):
    scale = 0.78 if maskable else 1.0
    radius = RING_RATIO * scale
    ring = RING_WIDTH_RATIO * scale
    inner_radius = INNER_RATIO * scale
    inner_ring = INNER_WIDTH_RATIO * scale
    dot = DOT_RATIO * scale

    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            px = (x + 0.5) / size
            py = (y + 0.5) / size

            if not inside_rounded_rect(px, py, CORNER_RATIO):
                row.extend((0, 0, 0, 0))
                continue

            r, g, b = color_at((px + py) / 2)
            distance = math.hypot(px - CENTER, py - CENTER)
            white = max(
                ring_alpha(distance, radius, ring),
                ring_alpha(distance, inner_radius, inner_ring),
                ring_alpha(distance, 0, dot * 2),
            )
            if white > 0:
                r = int(lerp(r, 255, white))
                g = int(lerp(g, 255, white))
                b = int(lerp(b, 255, white))
            row.extend((r, g, b, 255))
        rows.append(bytes(row))

    raw = b"".join(rows)

    def chunk(tag, data):
        payload = tag + data
        return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9))
    png += chunk(b"IEND", b"")

    with open(path, "wb") as handle:
        handle.write(png)
    print("saved", os.path.basename(path), f"{size}x{size}", len(png), "bytes")


if __name__ == "__main__":
    target = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "app", "static", "img")
    )
    os.makedirs(target, exist_ok=True)
    make_icon(os.path.join(target, "icon-192.png"), 192)
    make_icon(os.path.join(target, "icon-512.png"), 512)
    make_icon(os.path.join(target, "icon-maskable-512.png"), 512, maskable=True)
