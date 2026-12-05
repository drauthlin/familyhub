"""Small color helpers (hex strings in, hex strings or numbers out). No dependency."""

from __future__ import annotations


def to_rgb(color: str) -> tuple[int, int, int]:
    value = color.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def to_hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{round(channel):02x}" for channel in rgb)


def mix(a: str, b: str, amount: float) -> str:
    """`amount` of the way from color a to color b (0 gives a, 1 gives b)."""
    first, second = to_rgb(a), to_rgb(b)
    return to_hex(tuple(x + (y - x) * amount for x, y in zip(first, second, strict=True)))


def luminance(color: str) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = to_rgb(color)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio, 1 to 21."""
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)
