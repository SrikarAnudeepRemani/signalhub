"""Generate SignalHub brand icons (no dependencies): Teams color/outline icons + app icons.

Usage: python3 teams/make_icons.py
"""

import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def png(path: Path, size: int, pixel) -> None:
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            row.extend(pixel(x + 0.5, y + 0.5, size))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
    data += chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    print("wrote", path.relative_to(ROOT), f"{size}x{size}")


def coverage(d: float, edge: float) -> float:
    """Anti-aliased coverage for distance d to an edge (1px soft edge)."""
    return max(0.0, min(1.0, edge - d + 0.5))


def logo_alpha(x: float, y: float, size: int, scale: float = 1.0) -> float:
    """◉ logo: ring + centre dot, centred, relative to size."""
    c = size / 2
    d = math.hypot(x - c, y - c)
    r_out, r_in, r_dot = 0.36 * size * scale, 0.26 * size * scale, 0.13 * size * scale
    ring = min(coverage(d, r_out), 1 - coverage(d, r_in))
    dot = coverage(d, r_dot)
    return max(ring, dot)


def blend(bg, fg, a):
    return tuple(int(bg[i] * (1 - a) + fg[i] * a) for i in range(3))


INDIGO = (99, 102, 241)
NAVY = (11, 16, 32)
WHITE = (255, 255, 255)


def color_icon(x, y, size):  # Teams color icon: full-bleed indigo, white logo
    return (*blend(INDIGO, WHITE, logo_alpha(x, y, size)), 255)


def outline_icon(x, y, size):  # Teams outline icon: white on transparent
    return (255, 255, 255, int(255 * logo_alpha(x, y, size)))


def app_icon(x, y, size):  # iOS/Android/web icon: navy background, indigo logo
    return (*blend(NAVY, INDIGO, logo_alpha(x, y, size, 0.9)), 255)


def adaptive_fg(x, y, size):  # Android adaptive foreground: logo inside the 66% safe zone
    a = logo_alpha(x, y, size, 0.62)
    return (*INDIGO, int(255 * a))


def solid(rgb):
    return lambda x, y, size: (*rgb, 255)


if __name__ == "__main__":
    png(ROOT / "teams" / "color.png", 192, color_icon)
    png(ROOT / "teams" / "outline.png", 32, outline_icon)
    png(ROOT / "mobile" / "assets" / "icon.png", 1024, app_icon)
    png(ROOT / "mobile" / "assets" / "favicon.png", 48, app_icon)
    png(ROOT / "mobile" / "assets" / "android-icon-foreground.png", 512, adaptive_fg)
    png(ROOT / "mobile" / "assets" / "android-icon-background.png", 512, solid(NAVY))
    png(ROOT / "mobile" / "assets" / "android-icon-monochrome.png", 512, lambda x, y, s: (255, 255, 255, int(255 * logo_alpha(x, y, s, 0.62))))
