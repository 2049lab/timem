"""Draw timem's artwork with Skia. See README.md for rendering commands."""

from __future__ import annotations

import hashlib
import math
import urllib.request
from functools import lru_cache
from pathlib import Path

import skia

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "docs/media"
BRAND = ROOT / "src/timem/brand"
CACHE = ROOT / "build/film"
CACHE.mkdir(exist_ok=True, parents=True)
ART.mkdir(exist_ok=True, parents=True)

BG = 0x080E1D
WHITE, SOFT, FAINT = 0xF7FAFF, 0xB4C5DF, 0x8195B7
BLUE, GREEN, ORANGE, VIOLET = 0x79AAFF, 0x62EDD6, 0xFFB17B, 0xB9A5FF
FONTS = {
    "Manrope": (
        "manrope/Manrope%5Bwght%5D.ttf",
        "3ae11c49db0455a3cc33e37d380f20fdb8c7f8b41dc07625c177e3d87a9d6ae6",
    ),
    "Mono": (
        "ibmplexmono/IBMPlexMono-Medium.ttf",
        "a9b4c49bb299e05b5f6c481e7fb5e78943d2793249a0c8874ab574a2d1ea6755",
    ),
}


@lru_cache(None)
def typeface(weight):
    name = "Manrope" if weight else "Mono"
    source, digest = FONTS[name]
    file = CACHE / f"{name}.ttf"
    if not file.exists():
        url = "https://raw.githubusercontent.com/google/fonts/main/ofl/" + source
        file.write_bytes(urllib.request.urlopen(url, timeout=30).read())
    if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Font changed upstream. Inspect {file} before rendering.")
    face = skia.Typeface.MakeFromFile(str(file))
    if weight:
        vp = skia.FontArguments.VariationPosition
        coords = vp.Coordinates([vp.Coordinate(int.from_bytes(b"wght", "big"), weight)])
        face = face.makeClone(skia.FontArguments().setVariationDesignPosition(vp(coords)))
    return face


@lru_cache(None)
def font(size, weight):
    f = skia.Font(typeface(weight), size)
    f.setSubpixel(True)
    f.setLinearMetrics(True)
    f.setHinting(skia.FontHinting.kNone)
    return f


def sat(t):
    return max(0.0, min(t, 1.0))


def ease(t):
    t = sat(t)
    return t * t * (3 - 2 * t)


def ink(color, opacity=1):
    return color | (round(sat(opacity) * 255) << 24)


def brush(color, opacity=1, width=0):
    p = skia.Paint(Color=ink(color, opacity), AntiAlias=True)
    if width:
        p.setStyle(skia.Paint.kStroke_Style)
        p.setStrokeWidth(width)
        p.setStrokeCap(skia.Paint.kRound_Cap)
    return p


def text(c, s, x, y, size, color=WHITE, weight=580, opacity=1, align=0, track=0):
    if opacity <= 0:
        return
    f = font(size, weight)
    p = brush(color, opacity)
    if not track:
        c.drawString(s, x - f.measureText(s) * align, y, f, p)
        return
    widths = [f.measureText(ch) + track for ch in s]
    x -= (sum(widths) - track) * align
    for ch, w in zip(s, widths):
        c.drawString(ch, x, y, f, p)
        x += w


def glow(c, x, y, size, color, opacity):
    p = skia.Paint()
    p.setShader(
        skia.GradientShader.MakeRadial(
            (x, y),
            size,
            [ink(color, opacity), ink(color, 0.35 * opacity), ink(color, 0)],
            [0, 0.4, 1],
        )
    )
    c.drawCircle(x, y, size, p)


def node(c, x, y, r, color, opacity=1):
    glow(c, x, y, 7 * r, color, 0.35 * opacity)
    c.drawCircle(x, y, 1.8 * r, brush(color, 0.43 * opacity, 1.1))
    c.drawCircle(x, y, r, brush(color, opacity))
    c.drawCircle(x, y, 0.52 * r, brush(WHITE, opacity))


def background(c, w, h):
    c.clear(ink(BG))
    c.save()
    c.scale(w / 1600, h / 500)
    glow(c, 1080, 240, 800, 0x1B3B7C, 0.44)
    glow(c, 1580, -80, 570, 0x3A2876, 0.34)
    glow(c, 320, 500, 650, 0x0C3154, 0.24)
    c.restore()


def mesh(c, t):
    """Three bundles of cubic curves crossing a single observation plane."""
    colors = [GREEN, VIOLET, BLUE]
    for i in range(19):
        x = 662 + i * 54
        c.drawLine(x, 45, x, 455, brush(FAINT, 0.09))
        for y in (46, 454):
            c.drawLine(x, y - 3, x, y + 3, brush(SOFT, 0.34, 1))
    # Each strip folds around a different axis as it passes the observed time.
    for k, color in enumerate(colors):
        for j in range(43):
            v = (j - 21) / 21
            phase = math.sin(t * 0.94 + v * 1.6 + k * 1.9)
            a, b, d = [(157, 359, 90), (410, 120, 437), (292, 251, 163)][k]
            h = b + 36 * v + 8 * phase
            path = skia.Path()
            path.moveTo(548, a + 80 * v)
            path.cubicTo(
                783,
                a - 98 * v + 67 * phase,
                806,
                500 - b + 85 * v + 29 * phase,
                930,
                500 - b + 55 * v,
            )
            path.cubicTo(1040, 500 - b + 39 * v, 1083, h - v * 25, 1175, h)
            path.cubicTo(
                1383,
                h + 83 * v,
                1360,
                d - 100 * v + 45 * phase,
                1670,
                d + 190 * v + 100 * phase,
            )
            alpha = 0.36 + 0.39 * (1 - abs(v))
            p = brush(color, 1, 1.0 if j % 7 else 1.9)
            p.setShader(
                skia.GradientShader.MakeLinear(
                    [(557, 0), (1650, 0)],
                    [
                        ink(color, 0),
                        ink(color, 0.17),
                        ink(color, 0.57 * alpha),
                        ink(WHITE, alpha),
                        ink(color, alpha * 0.93),
                        ink(color, 0.2),
                    ],
                    [0, 0.18, 0.42, 0.567, 0.68, 1],
                )
            )
            c.drawPath(path, p)
    x = 1175
    glow(c, x, 250, 245, 0x2F88FF, 0.20)
    c.drawLine(x, 35, x, 465, brush(WHITE, 0.76, 1.5))
    for y in (35, 465):
        c.drawCircle(x, y, 3, brush(WHITE))
    for k, (b, color) in enumerate(zip([359, 120, 251], colors)):
        y = b + 8 * math.sin(t * 0.94 + k * 1.9)
        node(c, x, y, 8, color)
    for i, (x, y) in enumerate([(930, 141), (930, 380), (930, 249)]):
        node(c, x, y, 4.2, colors[i], 0.8)


@lru_cache(None)
def titanium():
    """Anisotropic grain, cut across a softly reflected strip of light."""
    import numpy as np

    n = 700
    y, x = np.mgrid[0:n, 0:n] / n
    rng = np.random.default_rng(22)
    base = np.interp(
        0.64 * x + 0.36 * y, [0, 0.18, 0.36, 0.58, 0.82, 1], [140, 210, 245, 180, 128, 210]
    )
    grain = rng.normal(0, 4, size=x.shape) + rng.normal(0, 4, size=(n, 1))
    for k in [4, 27, 150]:
        noise = rng.normal(0, 3, (n, k))
        grain += np.array([np.interp(x[0], np.linspace(0, 1, k), r) for r in noise])
    light = base + grain + 13 * np.cos(y * 5)
    pixels = np.stack([light - 2, light + 2, light + 10, 255 + 0 * x], axis=2)
    return skia.Image.fromarray(
        pixels.clip(0, 255).astype("uint8"), colorType=skia.ColorType.kRGBA_8888_ColorType
    )


def tile(c, x, y, size):
    c.save()
    c.translate(x, y)
    c.scale(size / 200, size / 200)
    rect = skia.Rect.MakeWH(200, 200)
    c.drawRoundRect(rect, 32, 32, brush(WHITE, 0.8))
    c.clipRRect(skia.RRect.MakeRectXY(rect, 32, 32), True)
    c.drawImageRect(titanium(), rect, skia.SamplingOptions(skia.FilterMode.kLinear))
    for i, color in enumerate([0xFFFFFF, 0x586374, 0x202939, 0xFFFFFF]):
        b = skia.Rect.MakeLTRB(i + 0.5, i + 0.5, 199.5 - i, 199.5 - i)
        c.drawRoundRect(b, 32 - i, 32 - i, brush(color, 0.62, 1))
    for offset, color in [(1.5, 0xF8FFFF), (0, 0x111724)]:
        text(c, "Ti", 28, 166 + offset, 149, color, 800, track=-7)
        text(c, "22", 166, 46 + offset, 24, color, 0, align=1)
    c.restore()


def wordmark(c, x, y, size, color=WHITE):
    tile(c, x, y - size * 0.875, size * 1.06)
    text(c, "Mem", x + size * 1.115, y, size, color, weight=760, track=-size * 0.065)


def hero(c, t=0):
    background(c, 1600, 500)
    mesh(c, t)
    wordmark(c, 93, 259, 143)
    text(c, "Temporal memory for Python", 95, 356, 37, SOFT, 540, track=-0.85)


def save(draw, path, w=1600, h=500, scale=1.5):
    surface = skia.Surface(round(w * scale), round(h * scale))
    c = surface.getCanvas()
    c.scale(scale, scale)
    draw(c)
    surface.makeImageSnapshot().save(str(path), skia.kPNG)


def save_brand():
    """Export the same Ti tile and lettering for the site and the offline viewer."""
    BRAND.mkdir(exist_ok=True)
    save(lambda c: tile(c, 0, 0, 96), BRAND / "icon.png", 96, 96, scale=1)
    for name, color in [("logo", 0x111724), ("logo-dark", WHITE)]:
        # Position the tile flush with the canvas, leaving room for the final m.
        save(
            lambda c, color=color: wordmark(c, 0, 87.5, 100, color),
            BRAND / f"{name}.png",
            332,
            106,
            scale=1,
        )


if __name__ == "__main__":
    save_brand()
    save(hero, ART / "header.png")
    save(hero, CACHE / "preview.png", scale=0.77)
