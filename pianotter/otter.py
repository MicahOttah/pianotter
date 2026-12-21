"""The backup album cover: an otter on its hind legs playing the saxophone.

Drawn from a few round shapes, so it needs no image file or decoder.
Coordinates are percentages of the image size.
"""

from __future__ import annotations

import math

RGB = tuple[int, int, int]

FUR = (158, 104, 64)
FUR_DARK = (116, 72, 44)
CREAM = (232, 205, 164)
INK = (30, 22, 24)
WHITE = (250, 248, 240)
GOLD = (240, 178, 48)
GOLD_LIGHT = (255, 224, 130)
GOLD_DARK = (164, 104, 22)

# ("oval", x, y, x radius, y radius, degrees, colour)
# ("line", x1, y1, radius1, x2, y2, radius2, colour)
OTTER: tuple[tuple, ...] = (
    ("oval", 42, 95.5, 36, 3, 0, INK),
    ("line", 34, 80, 8, 18, 90, 5, FUR_DARK),
    ("line", 18, 90, 5, 5, 79, 2.2, FUR_DARK),
    ("line", 48, 76, 8, 58, 89, 4.5, FUR_DARK),
    ("oval", 63, 92.5, 8.5, 3.2, 0, FUR_DARK),
    ("line", 37, 44, 11, 43, 66, 14, FUR),
    ("line", 43, 66, 14, 41, 76, 13, FUR),
    ("line", 42.5, 47, 5.5, 49, 68, 7.5, CREAM),
    ("oval", 40, 81, 11.5, 9.5, 0, FUR),
    ("line", 38, 84, 7, 42, 91, 4, FUR),
    ("oval", 47, 93, 9.5, 3.4, 0, FUR_DARK),
    ("line", 37, 40, 9, 38, 28, 10, FUR),
    ("oval", 40, 24, 13, 11, -15, FUR),
    ("oval", 48.5, 22.5, 8.6, 7, -15, FUR),
    ("oval", 49.5, 25.3, 7.6, 5, -15, CREAM),
    ("oval", 56, 18.6, 2.6, 2.2, -15, INK),
    ("oval", 55.6, 17.8, 0.9, 0.5, -15, WHITE),
    ("line", 42, 20.5, 0.8, 44.5, 18.6, 0.8, INK),
    ("line", 44.5, 18.6, 0.8, 47.5, 18.8, 0.8, INK),
    ("line", 41.5, 16, 0.9, 46, 14, 0.9, FUR_DARK),
    ("line", 50, 25, 0.3, 40, 29, 0.3, WHITE),
    ("line", 50.5, 26, 0.3, 42, 32, 0.3, WHITE),
    ("oval", 31.5, 19.5, 3.2, 3, 0, FUR_DARK),
)

# instrument, arms and notes
STRAIGHT_SAX: tuple[tuple, ...] = (
    ("line", 47, 43, 4.6, 59, 40, 4, FUR_DARK),
    ("line", 59, 40, 4, 69.5, 26.5, 3.2, FUR_DARK),
    ("line", 55, 27.5, 1.2, 58.8, 26.5, 1.3, INK),
    ("line", 58.5, 26.5, 1.6, 78.2, 21.1, 3, GOLD),
    ("line", 78.2, 21.1, 3, 84, 19.5, 6.2, GOLD),
    ("oval", 85.3, 19.1, 3, 7.4, -15.4, GOLD_LIGHT),
    ("oval", 85.6, 19, 2, 5.8, -15.4, GOLD_DARK),
    ("line", 59.5, 25.5, 0.5, 79.3, 19.4, 0.7, GOLD_LIGHT),
    ("oval", 65.6, 22.9, 1.3, 1.3, 0, GOLD_DARK),
    ("oval", 72, 21.2, 1.3, 1.3, 0, GOLD_DARK),
    ("oval", 74.9, 20.4, 1.3, 1.3, 0, GOLD_DARK),
    ("oval", 77.8, 19.6, 1.3, 1.3, 0, GOLD_DARK),
    ("line", 43, 45, 5.2, 53, 46, 4.6, FUR),
    ("line", 53, 46, 4.6, 62.5, 29.4, 3.5, FUR),
    ("oval", 63.1, 26.3, 3.8, 3.1, -15, FUR),
    ("oval", 70.3, 24.3, 3.6, 2.9, -15, FUR_DARK),
    ("oval", 76, 46, 3, 2.2, -20, WHITE),
    ("line", 78.5, 45.2, 0.6, 78.5, 34, 0.6, WHITE),
    ("line", 78.5, 34, 1, 83.5, 38.5, 0.6, WHITE),
    ("oval", 88, 58, 3.3, 2.4, -20, WHITE),
    ("line", 90.8, 57.1, 0.66, 90.8, 44.8, 0.66, WHITE),
    ("line", 90.8, 44.8, 1.1, 96.2, 49.8, 0.66, WHITE),
    ("oval", 78, 74, 2.7, 1.98, -20, WHITE),
    ("line", 80.2, 73.3, 0.54, 80.2, 63.2, 0.54, WHITE),
    ("line", 80.2, 63.2, 0.9, 84.8, 67.2, 0.54, WHITE),
    ("oval", 16, 34, 3.3, 2.4, -20, WHITE),
    ("line", 18.8, 33.1, 0.66, 18.8, 20.8, 0.66, WHITE),
    ("line", 18.8, 20.8, 1.1, 24.2, 25.8, 0.66, WHITE),
    ("oval", 8, 54, 2.4, 1.76, -20, WHITE),
    ("line", 10, 53.4, 0.48, 10, 44.4, 0.48, WHITE),
    ("line", 10, 44.4, 0.8, 14, 48, 0.48, WHITE),
    ("line", 91, 12.5, 0.6, 95.5, 9, 0.4, WHITE),
    ("line", 92.5, 18.5, 0.6, 98, 17.8, 0.4, WHITE),
    ("line", 89.5, 7.5, 0.6, 92, 3.5, 0.4, WHITE),
)
CURVED_SAX: tuple[tuple, ...] = (
    ("line", 47, 45, 4.6, 57, 47, 4, FUR_DARK),
    ("line", 57, 47, 4, 63, 41, 3.3, FUR_DARK),
    ("line", 55, 27.5, 1.3, 58, 27, 1.3, INK),
    ("line", 58, 27, 1.6, 62, 27.5, 1.8, GOLD),
    ("line", 62, 27.5, 1.8, 63.5, 32, 2.2, GOLD),
    ("line", 63.5, 32, 2.3, 69, 60, 4, GOLD),
    ("line", 69, 60, 4, 75, 66, 4.6, GOLD),
    ("line", 75, 66, 4.6, 80.5, 60, 5, GOLD),
    ("line", 80.5, 60, 5, 81.5, 43, 7.6, GOLD),
    ("oval", 81.8, 39.5, 9.4, 4, 4, GOLD_LIGHT),
    ("oval", 81.8, 39.5, 7.6, 2.8, 4, GOLD_DARK),
    ("line", 64, 35, 0.6, 68, 59, 0.9, GOLD_LIGHT),
    ("line", 78.5, 59, 0.8, 78, 47, 1, GOLD_LIGHT),
    ("oval", 65.3, 35.5, 1.5, 1.5, 0, GOLD_DARK),
    ("oval", 68.3, 45.5, 1.5, 1.5, 0, GOLD_DARK),
    ("oval", 69.8, 56, 1.5, 1.5, 0, GOLD_DARK),
    ("line", 42, 47, 5.2, 53, 56, 4.6, FUR),
    ("line", 53, 56, 4.6, 64, 52, 3.5, FUR),
    ("oval", 66.5, 51, 3.8, 3.1, -10, FUR),
    ("oval", 65, 40.5, 3.6, 2.9, 0, FUR_DARK),
    ("oval", 74, 20, 3, 2.2, -20, WHITE),
    ("line", 76.5, 19.2, 0.6, 76.5, 8, 0.6, WHITE),
    ("line", 76.5, 8, 1, 81.5, 12.5, 0.6, WHITE),
    ("oval", 87, 26, 2.7, 1.98, -20, WHITE),
    ("line", 89.2, 25.3, 0.54, 89.2, 15.2, 0.54, WHITE),
    ("line", 89.2, 15.2, 0.9, 93.8, 19.2, 0.54, WHITE),
    ("oval", 88, 84, 2.7, 1.98, -20, WHITE),
    ("line", 90.2, 83.3, 0.54, 90.2, 73.2, 0.54, WHITE),
    ("line", 90.2, 73.2, 0.9, 94.8, 77.2, 0.54, WHITE),
    ("oval", 16, 34, 3.3, 2.4, -20, WHITE),
    ("line", 18.8, 33.1, 0.66, 18.8, 20.8, 0.66, WHITE),
    ("line", 18.8, 20.8, 1.1, 24.2, 25.8, 0.66, WHITE),
    ("oval", 8, 54, 2.4, 1.76, -20, WHITE),
    ("line", 10, 53.4, 0.48, 10, 44.4, 0.48, WHITE),
    ("line", 10, 44.4, 0.8, 14, 48, 0.48, WHITE),
)


def draw_otter(buf: bytearray, size: int, curved: bool) -> None:
    """Draw the otter with a curved or straight saxophone over a square RGB image."""
    scale = size / 100.0
    for shape in OTTER + (CURVED_SAX if curved else STRAIGHT_SAX):
        color: RGB = shape[-1]
        if shape[0] == "oval":
            x, y, rx, ry = (value * scale for value in shape[1:5])
            turn = math.radians(shape[5])
            cos_t, sin_t = math.cos(turn), math.sin(turn)
            reach = max(rx, ry)
            box = (x - reach, y - reach, x + reach, y + reach)

            def distance(px: float, py: float) -> float:
                dx, dy = px - x, py - y
                u = (dx * cos_t + dy * sin_t) / rx
                v = (dy * cos_t - dx * sin_t) / ry
                length = math.hypot(u, v)
                if length < 1e-6:
                    return -min(rx, ry)
                # first order approximation, exact enough for the edge
                return length * (length - 1.0) / math.hypot(u / rx, v / ry)

        else:
            x1, y1, r1, x2, y2, r2 = (value * scale for value in shape[1:7])
            ex, ey = x2 - x1, y2 - y1
            square = ex * ex + ey * ey
            box = (
                min(x1 - r1, x2 - r2),
                min(y1 - r1, y2 - r2),
                max(x1 + r1, x2 + r2),
                max(y1 + r1, y2 + r2),
            )

            def distance(px: float, py: float) -> float:
                t = ((px - x1) * ex + (py - y1) * ey) / square
                t = min(1.0, max(0.0, t))
                return math.hypot(px - x1 - t * ex, py - y1 - t * ey) - (
                    r1 + (r2 - r1) * t
                )

        left, top = max(0, int(box[0]) - 1), max(0, int(box[1]) - 1)
        right, bottom = min(size, int(box[2]) + 2), min(size, int(box[3]) + 2)
        for row in range(top, bottom):
            for column in range(left, right):
                cover = 0.5 - distance(column + 0.5, row + 0.5)
                if cover <= 0.0:
                    continue
                cover = min(1.0, cover)
                pos = (row * size + column) * 3
                for channel in range(3):
                    old = buf[pos + channel]
                    buf[pos + channel] = int(old + (color[channel] - old) * cover)
