#!/usr/bin/env python3
"""Draws the generic app icons (app/static/icon-180.png, icon-192.png, icon-512.png).

Same composition as app/static/icon.svg: dark blue background, glass globe, wooden base, snowflakes.
Standard library only (zlib + struct). The PNGs are opaque and full-bleed, as iOS wants them.
Usage: python3 scripts/make_icons.py
"""
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "app" / "static"
SIZES = (180, 192, 512)
SS = 3  # samples per axis per pixel

BG = (0x0b, 0x15, 0x30)
WOOD = (0x6b, 0x44, 0x23)
GLASS = (0xcf, 0xe6, 0xff)
FLAKES = [(200, 200, 7), (270, 170, 6), (310, 250, 8), (220, 290, 6), (280, 320, 7), (180, 260, 5)]


def mix(under, over, a):
    return tuple(u * (1 - a) + o * a for u, o in zip(under, over))


def in_round_rect(x, y, x0, y0, w, h, r):
    if not (x0 <= x <= x0 + w and y0 <= y <= y0 + h):
        return False
    cx = min(max(x, x0 + r), x0 + w - r)
    cy = min(max(y, y0 + r), y0 + h - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def shade(x, y):
    """Colour at a point of the 512x512 design space."""
    c = BG
    if in_round_rect(x, y, 146, 380, 220, 64, 12):
        c = WOOD
    d2 = (x - 256) ** 2 + (y - 250) ** 2
    if d2 <= 140 ** 2:
        c = mix(c, GLASS, 0.25)
    if 136 ** 2 <= d2 <= 144 ** 2:  # 8px stroke centred on r=140
        c = GLASS
    for fx, fy, fr in FLAKES:
        if (x - fx) ** 2 + (y - fy) ** 2 <= fr * fr:
            c = (255, 255, 255)
    return c


def render(size):
    scale = 512 / size
    rows = []
    for py in range(size):
        row = bytearray([0])  # filter type: none
        for px in range(size):
            acc = [0.0, 0.0, 0.0]
            for sy in range(SS):
                for sx in range(SS):
                    col = shade((px + (sx + .5) / SS) * scale, (py + (sy + .5) / SS) * scale)
                    for i in range(3):
                        acc[i] += col[i]
            row.extend(round(v / (SS * SS)) for v in acc)
        rows.append(bytes(row))
    return b"".join(rows)


def png(size, raw):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)  # 8-bit RGB, no alpha
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def main():
    for size in SIZES:
        path = OUT / ("icon-%d.png" % size)
        path.write_bytes(png(size, render(size)))
        print("wrote", path)


if __name__ == "__main__":
    main()
