"""The backup album cover: an otter on its hind legs playing an instrument.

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
SILVER = (196, 202, 210)
SILVER_LIGHT = (236, 240, 246)
SILVER_DARK = (112, 120, 130)
WOOD = (150, 104, 64)
WOOD_LIGHT = (214, 176, 120)
WOOD_DARK = (86, 54, 38)
RED = (214, 72, 64)
RED_DARK = (152, 44, 44)
VIOLIN = (206, 108, 54)
VIOLIN_DARK = (124, 56, 32)
GUITAR = (214, 150, 76)
GUITAR_DARK = (130, 78, 38)

def _ring(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    radius: float,
    color: RGB,
    start: float = 0.0,
    end: float = 360.0,
    steps: int = 24,
    rotation: float = 0.0,
) -> tuple[tuple, ...]:
    """A thin tube following an ellipse, built from short round lines."""
    turn = math.radians(rotation)
    cos_t, sin_t = math.cos(turn), math.sin(turn)
    points: list[tuple[float, float]] = []
    for index in range(steps + 1):
        angle = math.radians(start + (end - start) * index / steps)
        x, y = rx * math.cos(angle), ry * math.sin(angle)
        points.append(
            (cx + x * cos_t - y * sin_t, cy + x * sin_t + y * cos_t)
        )
    return tuple(
        ("line", x1, y1, radius, x2, y2, radius, color)
        for (x1, y1), (x2, y2) in zip(points, points[1:])
    )


def _tube_ring(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    radius: float,
    color: RGB,
    start: float = 0.0,
    end: float = 360.0,
    rotation: float = 0.0,
) -> tuple[tuple, ...]:
    return _ring(
        cx, cy, rx, ry, radius + 0.9, GOLD_DARK, start, end, rotation=rotation
    ) + _ring(cx, cy, rx, ry, radius, color, start, end, rotation=rotation)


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
FLUTE: tuple[tuple, ...] = (
    ("line", 47, 44, 4.6, 58, 37, 4, FUR_DARK),
    ("line", 58, 37, 4, 68, 27, 3.2, FUR_DARK),
    ("line", 54.5, 27.4, 1.4, 58, 26.8, 1.8, INK),
    ("line", 58, 26.8, 2.2, 90, 21.8, 2.4, SILVER),
    ("line", 58, 25.7, 0.5, 90, 20.7, 0.5, SILVER_LIGHT),
    ("oval", 60.5, 25.9, 1.8, 1.1, -8, INK),
    ("oval", 66, 25, 1.5, 1.4, 0, SILVER_DARK),
    ("oval", 72, 24, 1.5, 1.4, 0, SILVER_DARK),
    ("oval", 78, 23, 1.5, 1.4, 0, SILVER_DARK),
    ("oval", 84, 22, 1.5, 1.4, 0, SILVER_DARK),
    ("oval", 90.4, 21.6, 1.5, 2.7, -8.5, SILVER_LIGHT),
    ("line", 43, 45, 5.2, 53, 47, 4.6, FUR),
    ("line", 53, 47, 4.6, 61.5, 28.4, 3.5, FUR),
    ("oval", 62.2, 25.8, 3.6, 2.9, -10, FUR),
    ("line", 42, 48, 4.8, 52, 55, 4.2, FUR),
    ("line", 52, 55, 4.2, 70, 31, 3.4, FUR),
    ("oval", 72, 25, 3.4, 2.8, -15, FUR_DARK),
    ("oval", 78, 48, 3, 2.2, -20, WHITE),
    ("line", 80.2, 47.3, 0.6, 80.2, 36, 0.6, WHITE),
    ("line", 80.2, 36, 1, 85, 40.5, 0.6, WHITE),
    ("oval", 88, 58, 3.3, 2.4, -20, WHITE),
    ("line", 90.8, 57.1, 0.66, 90.8, 44.8, 0.66, WHITE),
    ("line", 90.8, 44.8, 1.1, 96.2, 49.8, 0.66, WHITE),
    ("oval", 16, 34, 3.3, 2.4, -20, WHITE),
    ("line", 18.8, 33.1, 0.66, 18.8, 20.8, 0.66, WHITE),
    ("line", 18.8, 20.8, 1.1, 24.2, 25.8, 0.66, WHITE),
)
CLARINET: tuple[tuple, ...] = (
    ("line", 47, 45, 4.6, 57, 46, 4, FUR_DARK),
    ("line", 57, 46, 4, 62, 36, 3.2, FUR_DARK),
    ("line", 54.6, 27.4, 1.4, 58, 26.8, 1.8, INK),
    ("line", 58, 26.8, 2, 72, 72, 3.2, WOOD),
    ("line", 72, 72, 3.4, 73.5, 79, 5.5, WOOD_DARK),
    ("oval", 74, 80.4, 5.2, 2.6, -12, WOOD_DARK),
    ("oval", 74, 80.6, 3.8, 1.6, -12, INK),
    ("line", 58.8, 29, 0.5, 70.5, 71, 0.6, WOOD_LIGHT),
    ("oval", 60.8, 35, 1.6, 1.5, 0, SILVER),
    ("oval", 63.1, 45, 1.6, 1.5, 0, SILVER),
    ("oval", 65.4, 55, 1.6, 1.5, 0, SILVER),
    ("oval", 67.6, 64.5, 1.6, 1.5, 0, SILVER),
    ("oval", 69.7, 73, 1.6, 1.5, 0, SILVER),
    ("line", 43, 45, 5.2, 53, 49, 4.6, FUR),
    ("line", 53, 49, 4.6, 60, 37, 3.5, FUR),
    ("oval", 60.5, 34.5, 3.6, 2.9, -20, FUR),
    ("line", 42, 48, 4.8, 52, 58, 4.2, FUR),
    ("line", 52, 58, 4.2, 65, 58, 3.4, FUR),
    ("oval", 67, 57.5, 3.4, 2.8, -10, FUR_DARK),
    ("oval", 78, 30, 3, 2.2, -20, WHITE),
    ("line", 80.2, 29.3, 0.6, 80.2, 18, 0.6, WHITE),
    ("line", 80.2, 18, 1, 85, 22.5, 0.6, WHITE),
    ("oval", 88, 62, 3.3, 2.4, -20, WHITE),
    ("line", 90.8, 61.1, 0.66, 90.8, 48.8, 0.66, WHITE),
    ("line", 90.8, 48.8, 1.1, 96.2, 53.8, 0.66, WHITE),
    ("oval", 16, 34, 3.3, 2.4, -20, WHITE),
    ("line", 18.8, 33.1, 0.66, 18.8, 20.8, 0.66, WHITE),
    ("line", 18.8, 20.8, 1.1, 24.2, 25.8, 0.66, WHITE),
)
TRUMPET: tuple[tuple, ...] = (
    ("line", 47, 43, 4.6, 59, 40, 4, FUR_DARK),
    ("line", 59, 40, 4, 69.5, 26.5, 3.2, FUR_DARK),
    ("line", 55, 27.5, 1.2, 58.8, 26.5, 1.3, INK),
    ("line", 58.5, 26.5, 1.8, 78, 21.3, 3.2, GOLD),
    ("oval", 67.5, 25.4, 1.3, 2.6, 0, GOLD_DARK),
    ("oval", 71.5, 24.4, 1.3, 2.6, 0, GOLD_DARK),
    ("oval", 75.5, 23.4, 1.3, 2.6, 0, GOLD_DARK),
    ("oval", 67.5, 22.6, 1.2, 1, 0, GOLD_LIGHT),
    ("oval", 71.5, 21.6, 1.2, 1, 0, GOLD_LIGHT),
    ("oval", 75.5, 20.6, 1.2, 1, 0, GOLD_LIGHT),
    ("line", 78, 21.3, 3, 84.5, 19.4, 6.2, GOLD),
    ("oval", 85.8, 19, 3, 7.4, -15.4, GOLD_LIGHT),
    ("oval", 86.1, 18.9, 2, 5.8, -15.4, GOLD_DARK),
    ("line", 59.5, 25.4, 0.5, 79.3, 19.4, 0.7, GOLD_LIGHT),
    ("line", 43, 45, 5.2, 53, 46, 4.6, FUR),
    ("line", 53, 46, 4.6, 62.5, 29.4, 3.5, FUR),
    ("oval", 63.1, 26.3, 3.8, 3.1, -15, FUR),
    ("oval", 70.3, 24.3, 3.6, 2.9, -15, FUR_DARK),
    ("oval", 76, 48, 3, 2.2, -20, WHITE),
    ("line", 78.5, 47.2, 0.6, 78.5, 36, 0.6, WHITE),
    ("line", 78.5, 36, 1, 83.5, 40.5, 0.6, WHITE),
    ("oval", 88, 60, 3.3, 2.4, -20, WHITE),
    ("line", 90.8, 59.1, 0.66, 90.8, 46.8, 0.66, WHITE),
    ("line", 90.8, 46.8, 1.1, 96.2, 51.8, 0.66, WHITE),
    ("oval", 16, 34, 3.3, 2.4, -20, WHITE),
    ("line", 18.8, 33.1, 0.66, 18.8, 20.8, 0.66, WHITE),
    ("line", 18.8, 20.8, 1.1, 24.2, 25.8, 0.66, WHITE),
)
DRUMS: tuple[tuple, ...] = (
    ("line", 83, 46, 1.1, 83, 88, 1.4, SILVER_DARK),
    ("line", 83, 88, 1.4, 76, 92, 1, SILVER_DARK),
    ("line", 83, 88, 1.4, 90, 92, 1, SILVER_DARK),
    ("oval", 83, 43, 10.5, 3.2, -8, GOLD),
    ("oval", 83, 42.4, 8, 2.2, -8, GOLD_LIGHT),
    ("oval", 83, 42.2, 2, 1.2, 0, GOLD_DARK),
    ("line", 66, 66, 12.5, 66, 76, 12.5, RED),
    ("oval", 66, 76.5, 12.6, 4.2, 0, RED_DARK),
    ("oval", 66, 64, 13, 4.5, 0, GOLD_DARK),
    ("oval", 66, 64, 11.8, 3.6, 0, WHITE),
    ("line", 54.5, 72, 1.2, 54.5, 78, 1.2, SILVER_DARK),
    ("oval", 54.5, 78.5, 1.5, 1.2, 0, SILVER),
    ("line", 77.5, 72, 1.2, 77.5, 78, 1.2, SILVER_DARK),
    ("oval", 77.5, 78.5, 1.5, 1.2, 0, SILVER),
    ("line", 43, 45, 5.2, 53, 47, 4.6, FUR),
    ("line", 53, 47, 4.6, 61, 49, 3.5, FUR),
    ("oval", 62.5, 48, 3.6, 2.9, -10, FUR),
    ("line", 42, 48, 4.8, 51, 57, 4.2, FUR),
    ("line", 51, 57, 4.2, 57, 58.5, 3.4, FUR),
    ("oval", 58.8, 58.5, 3.4, 2.8, -10, FUR_DARK),
    ("line", 63, 46, 1.5, 73, 61, 1.1, WOOD_LIGHT),
    ("line", 59, 57, 1.5, 70, 63.5, 1.1, WOOD_LIGHT),
    ("oval", 78, 20, 3, 2.2, -20, WHITE),
    ("line", 80.2, 19.3, 0.6, 80.2, 8, 0.6, WHITE),
    ("line", 80.2, 8, 1, 85, 12.5, 0.6, WHITE),
    ("oval", 16, 34, 3.3, 2.4, -20, WHITE),
    ("line", 18.8, 33.1, 0.66, 18.8, 20.8, 0.66, WHITE),
    ("line", 18.8, 20.8, 1.1, 24.2, 25.8, 0.66, WHITE),
)
MARACAS: tuple[tuple, ...] = (
    ("line", 43, 45, 5.2, 54, 49, 4.6, FUR),
    ("line", 54, 49, 4.6, 64, 45, 3.5, FUR),
    ("oval", 65.5, 44.5, 3.6, 2.9, -20, FUR),
    ("line", 65, 43, 1.8, 69, 36, 2, WOOD_LIGHT),
    ("oval", 70.5, 33.5, 5.6, 7.4, -20, RED),
    ("line", 66.8, 38.2, 0.7, 74.5, 35.4, 0.7, GOLD_LIGHT),
    ("line", 65.8, 34.6, 0.7, 73.5, 31.8, 0.7, GOLD_LIGHT),
    ("oval", 68.5, 29.5, 1.2, 1.2, 0, GOLD_LIGHT),
    ("line", 39, 47, 5, 30, 51, 4.4, FUR),
    ("line", 30, 51, 4.4, 21, 45, 3.4, FUR),
    ("oval", 19.5, 43.5, 3.4, 2.8, 20, FUR_DARK),
    ("line", 20, 42, 1.8, 17, 34, 2, WOOD_LIGHT),
    ("oval", 16.5, 30, 5.4, 7.2, 18, RED),
    ("line", 11.5, 28, 0.7, 19, 24.5, 0.7, GOLD_LIGHT),
    ("line", 12.5, 32.5, 0.7, 20, 29, 0.7, GOLD_LIGHT),
    ("oval", 16, 24.5, 1.2, 1.2, 0, GOLD_LIGHT),
    ("line", 79, 27, 0.6, 82, 22, 0.4, WHITE),
    ("line", 77, 25, 0.6, 78.5, 19, 0.4, WHITE),
    ("line", 6, 22, 0.6, 9, 17, 0.4, WHITE),
    ("oval", 88, 54, 3.3, 2.4, -20, WHITE),
    ("line", 90.8, 53.1, 0.66, 90.8, 40.8, 0.66, WHITE),
    ("line", 90.8, 40.8, 1.1, 96.2, 45.8, 0.66, WHITE),
    ("oval", 82, 72, 2.7, 1.98, -20, WHITE),
    ("line", 84.2, 71.3, 0.54, 84.2, 61.2, 0.54, WHITE),
    ("line", 84.2, 61.2, 0.9, 88.8, 65.2, 0.54, WHITE),
    ("oval", 8, 58, 2.4, 1.76, -20, WHITE),
    ("line", 10, 57.4, 0.48, 10, 48.4, 0.48, WHITE),
    ("line", 10, 48.4, 0.8, 14, 52, 0.48, WHITE),
)

OBOE: tuple[tuple, ...] = (
    ("line", 47, 45, 4.6, 57, 46, 4, FUR_DARK),
    ("line", 57, 46, 4, 61, 37, 3.2, FUR_DARK),
    ("line", 54.2, 27.4, 1.1, 56.8, 26.8, 1.2, WOOD_LIGHT),
    ("line", 57, 26.8, 1.7, 63.5, 60, 2.5, WOOD_DARK),
    ("line", 63.5, 60, 2.6, 64.5, 66, 4.6, WOOD_DARK),
    ("oval", 64.9, 67.8, 4.2, 2.1, -8, WOOD_DARK),
    ("oval", 64.9, 68, 3, 1.2, -8, INK),
    ("line", 57.5, 29, 0.45, 63, 59, 0.55, WOOD_LIGHT),
    ("oval", 59.2, 35, 1.4, 1.3, 0, SILVER),
    ("oval", 60.5, 43, 1.4, 1.3, 0, SILVER),
    ("oval", 61.8, 51, 1.4, 1.3, 0, SILVER),
    ("oval", 63, 59.5, 1.4, 1.3, 0, SILVER),
    ("line", 43, 45, 5.2, 53, 48, 4.6, FUR),
    ("line", 53, 48, 4.6, 59, 36, 3.5, FUR),
    ("oval", 59.5, 34, 3.6, 2.9, -20, FUR),
    ("line", 42, 48, 4.8, 51, 57, 4.2, FUR),
    ("line", 51, 57, 4.2, 62, 53, 3.4, FUR),
    ("oval", 63.5, 52, 3.4, 2.8, -10, FUR_DARK),
    ("oval", 78, 30, 3, 2.2, -20, WHITE),
    ("line", 80.2, 29.3, 0.6, 80.2, 18, 0.6, WHITE),
    ("line", 80.2, 18, 1, 85, 22.5, 0.6, WHITE),
    ("oval", 88, 58, 3.3, 2.4, -20, WHITE),
    ("line", 90.8, 57.1, 0.66, 90.8, 44.8, 0.66, WHITE),
    ("line", 90.8, 44.8, 1.1, 96.2, 49.8, 0.66, WHITE),
    ("oval", 16, 34, 3.3, 2.4, -20, WHITE),
    ("line", 18.8, 33.1, 0.66, 18.8, 20.8, 0.66, WHITE),
    ("line", 18.8, 20.8, 1.1, 24.2, 25.8, 0.66, WHITE),
)
BASSOON: tuple[tuple, ...] = (
    ("line", 47, 45, 4.6, 57, 46, 4, FUR_DARK),
    ("line", 57, 46, 4, 65, 38, 3.2, FUR_DARK),
    ("line", 54.8, 27.4, 1.0, 55.8, 26.4, 1.0, WOOD_LIGHT),
    ("line", 55.8, 26.4, 1.2, 61, 23, 1.2, SILVER),
    ("line", 61, 23, 1.2, 64, 27, 1.5, SILVER),
    ("line", 64, 27, 2.1, 77, 78, 3.2, WOOD_DARK),
    ("line", 77, 78, 3.4, 78.5, 84, 5.2, WOOD_DARK),
    ("oval", 79, 85, 4.8, 2.3, -12, WOOD_DARK),
    ("oval", 79, 85.2, 3.4, 1.4, -12, INK),
    ("line", 64.8, 30, 0.5, 75, 74, 0.6, WOOD_LIGHT),
    ("oval", 66, 36, 1.4, 1.3, 0, SILVER),
    ("oval", 68, 45, 1.4, 1.3, 0, SILVER),
    ("oval", 70, 54, 1.4, 1.3, 0, SILVER),
    ("oval", 72, 63, 1.4, 1.3, 0, SILVER),
    ("oval", 74, 72, 1.4, 1.3, 0, SILVER),
    ("oval", 76, 79, 1.4, 1.3, 0, SILVER),
    ("line", 43, 45, 5.2, 54, 49, 4.6, FUR),
    ("line", 54, 49, 4.6, 64, 40, 3.5, FUR),
    ("oval", 65, 38.5, 3.6, 2.9, -20, FUR),
    ("line", 42, 48, 4.8, 53, 58, 4.2, FUR),
    ("line", 53, 58, 4.2, 68, 59, 3.4, FUR),
    ("oval", 70, 58.5, 3.4, 2.8, -10, FUR_DARK),
    ("oval", 88, 30, 3, 2.2, -20, WHITE),
    ("line", 90.2, 29.3, 0.6, 90.2, 18, 0.6, WHITE),
    ("line", 90.2, 18, 1, 95, 22.5, 0.6, WHITE),
    ("oval", 88, 64, 3.3, 2.4, -20, WHITE),
    ("line", 90.8, 63.1, 0.66, 90.8, 50.8, 0.66, WHITE),
    ("line", 90.8, 50.8, 1.1, 96.2, 55.8, 0.66, WHITE),
    ("oval", 16, 34, 3.3, 2.4, -20, WHITE),
    ("line", 18.8, 33.1, 0.66, 18.8, 20.8, 0.66, WHITE),
    ("line", 18.8, 20.8, 1.1, 24.2, 25.8, 0.66, WHITE),
)
TUBA: tuple[tuple, ...] = (
    _tube_ring(64, 67, 11.5, 10.5, 2.4, GOLD)
    + _tube_ring(58, 64, 5.6, 5.0, 1.7, GOLD, start=120, end=390, rotation=-15)
    + (
        ("line", 71, 57, 4.2, 80, 35, 10.4, GOLD),
        ("oval", 82.5, 25.5, 4.6, 13.5, -69, GOLD_LIGHT),
        ("oval", 82.9, 26.2, 3.3, 11.4, -69, GOLD_DARK),
        ("line", 55, 27.5, 1.3, 59, 30, 1.4, INK),
        ("line", 59, 30, 1.4, 62, 40, 2.2, GOLD),
        ("line", 62, 40, 2.2, 64, 56, 2.5, GOLD),
        ("oval", 53, 49, 1.7, 3.0, 0, GOLD_DARK),
        ("oval", 57, 50, 1.7, 3.0, 0, GOLD_DARK),
        ("oval", 61, 51, 1.7, 3.0, 0, GOLD_DARK),
        ("oval", 53, 46.4, 1.5, 1.2, 0, GOLD_LIGHT),
        ("oval", 57, 47.4, 1.5, 1.2, 0, GOLD_LIGHT),
        ("oval", 61, 48.4, 1.5, 1.2, 0, GOLD_LIGHT),
        ("line", 43, 45, 5.2, 51, 47, 4.6, FUR),
        ("line", 51, 47, 4.6, 55, 49, 3.4, FUR),
        ("oval", 56.5, 49.5, 3.4, 2.8, -10, FUR),
        ("line", 42, 48, 4.8, 51, 58, 4.2, FUR),
        ("line", 51, 58, 4.2, 55, 65, 3.4, FUR),
        ("oval", 56.5, 66.5, 3.4, 2.8, -10, FUR_DARK),
        ("oval", 16, 32, 3.3, 2.4, -20, WHITE),
        ("line", 18.8, 31.1, 0.66, 18.8, 18.8, 0.66, WHITE),
        ("line", 18.8, 18.8, 1.1, 24.2, 23.8, 0.66, WHITE),
        ("oval", 8, 54, 2.4, 1.76, -20, WHITE),
        ("line", 10, 53.4, 0.48, 10, 44.4, 0.48, WHITE),
        ("line", 10, 44.4, 0.8, 14, 48, 0.48, WHITE),
        ("oval", 90, 72, 2.7, 1.98, -20, WHITE),
        ("line", 92.2, 71.3, 0.54, 92.2, 61.2, 0.54, WHITE),
        ("line", 92.2, 61.2, 0.9, 96.8, 65.2, 0.54, WHITE),
    )
)
FRENCH_HORN: tuple[tuple, ...] = (
    _tube_ring(65, 57, 10.5, 9.5, 1.9, GOLD)
    + _tube_ring(60, 55, 5.4, 5.0, 1.5, GOLD, start=180, end=420, rotation=-20)
    + (
        ("line", 55, 27.5, 1.2, 58.5, 29.5, 1.3, INK),
        ("line", 58.5, 29.5, 1.3, 60, 34, 1.7, SILVER),
        ("line", 60, 34, 1.7, 63, 47, 2.0, GOLD),
        ("line", 75, 55, 3.6, 85, 52, 8.4, GOLD),
        ("oval", 87.8, 51.1, 4.2, 10.2, -17, GOLD_LIGHT),
        ("oval", 88.2, 51.0, 2.9, 8.2, -17, GOLD_DARK),
        ("oval", 55, 47, 1.6, 2.6, 0, GOLD_DARK),
        ("oval", 59, 48, 1.6, 2.6, 0, GOLD_DARK),
        ("oval", 63, 49, 1.6, 2.6, 0, GOLD_DARK),
        ("oval", 55, 44.8, 1.4, 1.1, 0, GOLD_LIGHT),
        ("oval", 59, 45.8, 1.4, 1.1, 0, GOLD_LIGHT),
        ("oval", 63, 46.8, 1.4, 1.1, 0, GOLD_LIGHT),
        ("line", 43, 45, 5.2, 51, 47, 4.6, FUR),
        ("line", 51, 47, 4.6, 55, 49, 3.4, FUR),
        ("oval", 56.5, 49.5, 3.4, 2.8, -10, FUR),
        ("line", 42, 48, 4.8, 50, 57, 4.2, FUR),
        ("line", 50, 57, 4.2, 53, 62, 3.4, FUR),
        ("oval", 54.5, 63.5, 3.4, 2.8, -10, FUR_DARK),
        ("oval", 22, 34, 3.3, 2.4, -20, WHITE),
        ("line", 24.8, 33.1, 0.66, 24.8, 20.8, 0.66, WHITE),
        ("line", 24.8, 20.8, 1.08, 30.2, 25.8, 0.66, WHITE),
        ("oval", 8, 54, 2.4, 1.76, -20, WHITE),
        ("line", 10, 53.4, 0.48, 10, 44.4, 0.48, WHITE),
        ("line", 10, 44.4, 0.8, 14, 48, 0.48, WHITE),
        ("oval", 90, 72, 2.7, 1.98, -20, WHITE),
        ("line", 92.2, 71.3, 0.54, 92.2, 61.2, 0.54, WHITE),
        ("line", 92.2, 61.2, 0.9, 96.8, 65.2, 0.54, WHITE),
    )
)
GUITAR: tuple[tuple, ...] = (
    ("line", 67, 59, 2.5, 85, 32, 2.1, GUITAR_DARK),
    ("oval", 87.5, 27.5, 3.8, 5.0, 35, GUITAR_DARK),
    ("oval", 85.7, 27.5, 1.1, 1.1, 0, GOLD_LIGHT),
    ("oval", 89.1, 27, 1.1, 1.1, 0, GOLD_LIGHT),
    ("oval", 86.7, 25.2, 1.1, 1.1, 0, GOLD_LIGHT),
    ("oval", 90, 24.6, 1.1, 1.1, 0, GOLD_LIGHT),
    ("oval", 58, 73, 11.0, 13.2, 36, GUITAR_DARK),
    ("oval", 69, 57.5, 7.7, 9.2, 36, GUITAR_DARK),
    ("line", 61, 70, 4.7, 66, 61, 4.7, GUITAR_DARK),
    ("oval", 58, 73, 10.0, 12.2, 36, GUITAR),
    ("oval", 69, 57.5, 6.7, 8.2, 36, GUITAR),
    ("line", 61, 70, 3.8, 66, 61, 3.8, GUITAR),
    ("oval", 63.5, 65.5, 4.6, 4.8, 36, WOOD_DARK),
    ("oval", 63.5, 65.5, 3.6, 3.8, 36, INK),
    ("line", 54, 77.5, 1.2, 59, 74.5, 1.2, GUITAR_DARK),
    ("line", 68.8, 53.4, 0.45, 72.2, 55.6, 0.45, GOLD_LIGHT),
    ("line", 72.3, 48.4, 0.45, 75.7, 50.6, 0.45, GOLD_LIGHT),
    ("line", 75.8, 43.4, 0.45, 79.2, 45.6, 0.45, GOLD_LIGHT),
    ("line", 79.3, 38.4, 0.45, 82.7, 40.6, 0.45, GOLD_LIGHT),
    ("line", 54.5, 76.5, 0.28, 86.5, 30, 0.28, SILVER_LIGHT),
    ("line", 56, 75, 0.28, 87.3, 28.5, 0.28, SILVER_LIGHT),
    ("line", 57.5, 73.5, 0.28, 88, 27, 0.28, SILVER_LIGHT),
    ("line", 43, 45, 5.2, 55, 45, 4.6, FUR),
    ("line", 55, 45, 4.6, 74, 42, 3.3, FUR),
    ("oval", 77, 41.5, 3.4, 2.6, -20, FUR),
    ("line", 42, 48, 4.8, 52, 58, 4.2, FUR),
    ("line", 52, 58, 4.2, 57, 61, 3.4, FUR),
    ("oval", 58.5, 62.5, 3.4, 2.8, -15, FUR_DARK),
    ("oval", 88, 56, 3.3, 2.4, -20, WHITE),
    ("line", 90.8, 55.1, 0.66, 90.8, 42.8, 0.66, WHITE),
    ("line", 90.8, 42.8, 1.1, 96.2, 47.8, 0.66, WHITE),
    ("oval", 82, 76, 2.7, 1.98, -20, WHITE),
    ("line", 84.2, 75.3, 0.54, 84.2, 65.2, 0.54, WHITE),
    ("line", 84.2, 65.2, 0.9, 88.8, 69.2, 0.54, WHITE),
    ("oval", 20, 28, 3.3, 2.4, -20, WHITE),
    ("line", 22.8, 27.1, 0.66, 22.8, 14.8, 0.66, WHITE),
    ("line", 22.8, 14.8, 1.1, 28.2, 19.8, 0.66, WHITE),
)
VIOLIN: tuple[tuple, ...] = (
    ("line", 43, 45, 5.2, 55, 45, 4.6, FUR),
    ("line", 55, 45, 4.6, 75, 37, 3.2, FUR),
    ("line", 42, 48, 4.8, 50, 55, 4.2, FUR),
    ("line", 50, 55, 4.2, 55, 51, 3.2, FUR),
    ("oval", 54.5, 46.5, 10.2, 9.0, -12, VIOLIN_DARK),
    ("oval", 66.5, 40, 7.8, 6.8, -12, VIOLIN_DARK),
    ("line", 57, 45, 4.9, 64, 41.8, 4.9, VIOLIN_DARK),
    ("oval", 54.5, 46.5, 9.2, 8.0, -12, VIOLIN),
    ("oval", 66.5, 40, 6.8, 5.8, -12, VIOLIN),
    ("line", 57, 45, 4.0, 64, 41.8, 4.0, VIOLIN),
    ("line", 73, 38.5, 1.9, 87, 33.5, 1.5, WOOD_DARK),
    ("line", 73, 38.5, 2.1, 55.5, 47.5, 1.5, WOOD_DARK),
    ("oval", 89.5, 32.8, 3.2, 2.3, -15, WOOD_DARK),
    ("oval", 88.5, 31, 1, 1, 0, GOLD_LIGHT),
    ("oval", 91, 32.3, 1, 1, 0, GOLD_LIGHT),
    ("line", 53, 48, 0.8, 55, 47, 0.8, WOOD_DARK),
    ("line", 60, 44, 0.8, 62, 43, 0.8, WOOD_DARK),
    ("line", 49, 46.5, 1.2, 53, 48, 1.1, WOOD_DARK),
    ("line", 51.5, 44.8, 0.8, 55.5, 46, 0.8, WOOD_LIGHT),
    ("line", 50, 46.5, 0.25, 88.2, 33.2, 0.25, SILVER_LIGHT),
    ("line", 51, 45.3, 0.25, 88.5, 32.2, 0.25, SILVER_LIGHT),
    ("line", 52, 44.1, 0.25, 88.7, 31.2, 0.25, SILVER_LIGHT),
    ("line", 44, 61, 0.8, 80, 28, 0.6, WOOD_LIGHT),
    ("line", 45.5, 62.5, 0.5, 81.5, 29.5, 0.4, SILVER_LIGHT),
    ("oval", 77, 36.5, 3.2, 2.7, -15, FUR),
    ("oval", 57, 50, 3.2, 2.6, -15, FUR_DARK),
    ("oval", 88, 52, 3.3, 2.4, -20, WHITE),
    ("line", 90.8, 51.1, 0.66, 90.8, 38.8, 0.66, WHITE),
    ("line", 90.8, 38.8, 1.1, 96.2, 43.8, 0.66, WHITE),
    ("oval", 80, 72, 2.7, 1.98, -20, WHITE),
    ("line", 82.2, 71.3, 0.54, 82.2, 61.2, 0.54, WHITE),
    ("line", 82.2, 61.2, 0.9, 86.8, 65.2, 0.54, WHITE),
    ("oval", 18, 26, 3.3, 2.4, -20, WHITE),
    ("line", 20.8, 25.1, 0.66, 20.8, 12.8, 0.66, WHITE),
    ("line", 20.8, 12.8, 1.1, 26.2, 17.8, 0.66, WHITE),
)
DOUBLE_BASS: tuple[tuple, ...] = (
    ("line", 66, 48, 3.4, 77, 22, 2.8, WOOD_DARK),
    ("oval", 78.5, 18.5, 3.2, 4.4, 12, WOOD_DARK),
    ("oval", 76.5, 17.5, 1, 1, 0, GOLD_LIGHT),
    ("oval", 80.5, 17, 1, 1, 0, GOLD_LIGHT),
    ("oval", 78, 15.2, 1, 1, 0, GOLD_LIGHT),
    ("oval", 68, 72, 15, 16, -8, VIOLIN_DARK),
    ("oval", 68, 72, 13.8, 14.8, -8, WOOD),
    ("oval", 66, 57, 10.5, 10.5, -8, VIOLIN_DARK),
    ("oval", 66, 57, 9.4, 9.4, -8, WOOD),
    ("line", 59, 64, 0.8, 61, 70, 0.8, WOOD_DARK),
    ("line", 72, 63, 0.8, 74, 69, 0.8, WOOD_DARK),
    ("line", 65, 62, 1.2, 70, 61, 1.2, WOOD_LIGHT),
    ("line", 67, 78, 1.7, 68, 86, 1.4, WOOD_DARK),
    ("line", 66, 62, 0.25, 76.6, 20, 0.25, SILVER_LIGHT),
    ("line", 67.5, 62, 0.25, 78, 20, 0.25, SILVER_LIGHT),
    ("line", 69, 62, 0.25, 79.4, 20, 0.25, SILVER_LIGHT),
    ("line", 43, 45, 5.2, 55, 45, 4.6, FUR),
    ("line", 55, 45, 4.6, 72, 32, 3.3, FUR),
    ("oval", 74, 31, 3.4, 2.7, -20, FUR),
    ("line", 42, 48, 4.8, 53, 54, 4.2, FUR),
    ("line", 53, 54, 4.2, 64, 57, 3.4, FUR),
    ("oval", 65.5, 57.5, 3.4, 2.8, -10, FUR_DARK),
    ("oval", 90, 44, 3, 2.2, -20, WHITE),
    ("line", 92.2, 43.3, 0.6, 92.2, 32, 0.6, WHITE),
    ("line", 92.2, 32, 1, 97, 36.5, 0.6, WHITE),
    ("oval", 88, 78, 2.7, 1.98, -20, WHITE),
    ("line", 90.2, 77.3, 0.54, 90.2, 67.2, 0.54, WHITE),
    ("line", 90.2, 67.2, 0.9, 94.8, 71.2, 0.54, WHITE),
    ("oval", 16, 26, 3.3, 2.4, -20, WHITE),
    ("line", 18.8, 25.1, 0.66, 18.8, 12.8, 0.66, WHITE),
    ("line", 18.8, 12.8, 1.1, 24.2, 17.8, 0.66, WHITE),
)

INSTRUMENTS: tuple[str, ...] = (
    "curved_sax",
    "straight_sax",
    "flute",
    "oboe",
    "clarinet",
    "bassoon",
    "trumpet",
    "french_horn",
    "tuba",
    "drums",
    "maracas",
    "guitar",
    "violin",
    "double_bass",
)
_SHAPES: dict[str, tuple[tuple, ...]] = {
    "curved_sax": CURVED_SAX,
    "straight_sax": STRAIGHT_SAX,
    "flute": FLUTE,
    "oboe": OBOE,
    "clarinet": CLARINET,
    "bassoon": BASSOON,
    "trumpet": TRUMPET,
    "french_horn": FRENCH_HORN,
    "tuba": TUBA,
    "drums": DRUMS,
    "maracas": MARACAS,
    "guitar": GUITAR,
    "violin": VIOLIN,
    "double_bass": DOUBLE_BASS,
}


def draw_otter(buf: bytearray, size: int, instrument: str = "curved_sax") -> None:
    """Draw the otter playing one of the instruments over a square RGB image."""
    shapes = _SHAPES.get(instrument)
    if shapes is None:
        raise ValueError(f"unknown instrument: {instrument}")
    scale = size / 100.0
    for shape in OTTER + shapes:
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
