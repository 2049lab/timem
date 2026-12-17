"""Render a 40-second data-driven explanation, or a contact sheet for art direction."""

from __future__ import annotations

import math
import subprocess
import sys
import wave

import numpy as np
import skia
from demo import run
from render import (
    ART,
    BG,
    BLUE,
    CACHE,
    FAINT,
    GREEN,
    ORANGE,
    SOFT,
    VIOLET,
    WHITE,
    background,
    brush,
    ease,
    mesh,
    node,
    sat,
    save,
    text,
    wordmark,
)

RESULTS = run()
DURATION, FPS = 40, 30
W, H = 1440, 810
RED = 0xFF937E
CHAPTERS = [
    (
        3,
        "Three streams, one decision.",
        "Can the crew rehearse? A wind test has to pass first.",
    ),
    (
        8,
        "The noon review finds no report.",
        "It checks the last two hours. TiMem remembers that empty lookup.",
    ),
    (
        14,
        "The result arrives at 14:00.",
        "The test happened at 11:30. It belongs inside the review window.",
    ),
    (
        20,
        "Rewind to what was known at 13:00.",
        "The report had not arrived yet. The earlier decision still stands.",
    ),
    (
        25,
        "At 15:00, the lab corrects the result.",
        "TiMem replays the affected review using revision 2.",
    ),
    (
        31,
        "Follow the decision back to its sources.",
        "The review read one chat message and the corrected test report.",
    ),
]
LEFT, RIGHT = 255, 1305
CHAT, BENCH, REVIEW = 374, 481, 588


def window(t, a, b):
    return ease((t - a) / (b - a))


def axis(hr):
    return LEFT + (hr - 9) * (RIGHT - LEFT) / 6


def link(c, start, end, color, progress, opacity):
    x1, y1 = start
    x2, y2 = end
    path = skia.Path()
    path.moveTo(x1, y1)
    path.cubicTo(x1 - 110, y1, x2 + 104, y2, x2, y2)
    measure = skia.PathMeasure(path, False)
    section = skia.Path()
    distance = measure.getLength() * progress
    measure.getSegment(0, distance, section, True)
    c.drawPath(section, brush(color, 0.65 * opacity, 2.5))
    if progress < 1:
        node(c, *measure.getPosTan(distance)[0], 6, color, opacity)


def chart(c, t):
    idx = max(i for i, (start, *_) in enumerate(CHAPTERS) if start <= max(3, t))
    start, title, caption = CHAPTERS[idx]
    next_start = CHAPTERS[idx + 1][0] if idx + 1 < len(CHAPTERS) else 37
    fade = window(t, start, start + 0.44) * window(t, next_start, next_start - 0.32)
    wordmark(c, 76, 85, 42)
    text(c, "LANTERN WALK     /     03 APR", 1362, 77, 21, SOFT, 0, align=1)
    text(c, title, 74, 178 + 12 * (1 - fade), 54, WHITE, 720, fade, track=-1.75)
    text(c, caption, 76, 235, 30, SOFT, 540, fade, track=-0.35)
    first = window(t, 4.0, 4.6)
    waiting = window(t, 6.6, 7.2)
    # Event positions never move with the knowledge clock.
    hr = 9 + 3 * window(t, 4.6, 6.7) + window(t, 9.8, 12) + window(t, 14, 15.2)
    hr -= window(t, 20, 21.52)
    hr += 2 * window(t, 25, 26.36)
    show = window(t, 15, 15.45) * window(t, 21.05, 20.3) + window(t, 25.48, 25.98)
    mark = axis(hr)
    for minute in range(0, 361, 15):
        hour = 9 + minute / 60
        x = axis(hour)
        if minute % 60 == 0 or hour == 11.5:
            special = hour == 11.5
            color = GREEN if special else SOFT
            alpha = show * window(t, 15.7, 16.5) if special else 0.84
            text(
                c,
                f"{int(hour):02d}:{30 if special else 0:02d}",
                x,
                303,
                19,
                color,
                0,
                alpha,
                0.5,
            )
            c.drawLine(x, 321, x, 628, brush(color, 0.1 * alpha, 1))
        c.drawLine(x, 319, x, 326 if minute % 60 == 0 else 322, brush(SOFT, 0.45, 1))
    for row, name, color in [
        (CHAT, "Chat", VIOLET),
        (BENCH, "Test", GREEN),
        (REVIEW, "Review", BLUE),
    ]:
        text(c, name, 76, row + 8, 28, color, 690)
        c.drawLine(216, row, 1364, row, brush(SOFT, 0.24, 1.2))
    # The column shows when evidence was available.
    c.drawLine(mark, 321, mark, 626, brush(WHITE, 0.55, 1.5))
    for y in (321, 626):
        c.drawCircle(mark, y, 3.3, brush(WHITE))
    look = window(t, 8.6, 9.65) * window(t, 20, 18.8)
    if look:
        left = axis(12) - look * (axis(12) - axis(10))
        area = skia.Rect.MakeLTRB(left, BENCH - 36, axis(12), BENCH + 36)
        c.drawRoundRect(area, 8, 8, brush(BLUE, 0.105 * look))
        c.drawRoundRect(area, 8, 8, brush(BLUE, 0.72 * look, 1.5))
        text(c, "2 HOUR WINDOW", axis(10), BENCH - 51, 18, BLUE, 0, look, track=1.3)
        text(
            c,
            "No report",
            axis(11),
            BENCH + 9,
            26,
            SOFT,
            580,
            look * window(t, 15.8, 15.4),
            0.5,
        )
    crew = RESULTS[0][1].points[0]
    node(c, LEFT, CHAT, 9, VIOLET, first)
    text(c, crew.text, LEFT + 26, CHAT + 9, 27, WHITE, 590, first)
    place = window(t, 15.55, 16.95)
    correction = window(t, 26.35, 26.85)
    if show:
        x = axis(14) - place * (axis(14) - axis(11.5))
        y = BENCH - 34 * math.sin(math.pi * place)
        for n, alpha, color in [(1, 1 - correction, GREEN), (2, correction, RED)]:
            seg = RESULTS[n][2]
            node(c, x, y, 10, color, show * alpha)
            text(
                c,
                f"{seg.text}   v{seg.ref.version}",
                x - 26,
                y + 10,
                28,
                color,
                680,
                show * alpha,
                1,
            )
        if t < 20:
            c.drawLine(x + 18, BENCH, axis(14), BENCH, brush(GREEN, show * place * 0.53, 1.5))
            text(c, "Observed", axis(14), BENCH - 22, 20, GREEN, 0, show * place, 0.5)
            c.drawCircle(axis(14), BENCH, 5, brush(GREEN, show * place))
    success = window(t, 17.1, 17.8) * window(t, 21.35, 20.65) + window(
        t, 25.79, 26.07
    ) * window(t, 27.3, 26.65)
    failure = window(t, 26.65, 27.3)
    for state, alpha, col in [
        (0, 1 - success - failure, ORANGE),
        (1, success, GREEN),
        (2, failure, RED),
    ]:
        node(c, axis(12), REVIEW, 10, col, waiting * alpha)
        text(
            c, RESULTS[state][0].text, axis(12) + 27, REVIEW + 10, 31, col, 720, waiting * alpha
        )
    trace = window(t, 31.55, 32.6)
    if trace:
        link(c, (axis(12), REVIEW), (axis(11.5), BENCH), RED, trace, 1)
        # Route the long link below the test label so the evidence stays readable.
        p = skia.Path()
        p.moveTo(axis(12), REVIEW)
        p.cubicTo(540, 590, 265, 604, LEFT, CHAT)
        m = skia.PathMeasure(p, False)
        animated = skia.Path()
        distance = m.getLength() * window(t, 32.6, 34.1)
        if distance > 0:
            m.getSegment(0, distance, animated, True)
            c.drawPath(animated, brush(VIOLET, 0.86, 2.4))
            if t < 34.1:
                node(c, *m.getPosTan(distance)[0], 6, VIOLET)
        text(c, crew.locator, LEFT + 26, CHAT - 27, 19, VIOLET, 0, window(t, 34, 34.5))
    # One live code fragment per chapter.
    code = [
        'ctx.history("crew", topic="walk", limit=1)',
        'ctx.history("bench", within=timedelta(hours=2), limit=1)',
        'at=stamp("11:30"), observed_at=stamp("14:00")',
        'm.search(stream="review", as_of="2024-04-03T13:00:00Z")',
        'm.update(report, text="Failed", observed_at=stamp("15:00"))',
        "m.trace(result)",
    ][idx]
    c.drawLine(76, 665, 1364, 665, brush(SOFT, 0.22, 1))
    text(c, code, 76, 728, 24, WHITE, 0, fade)
    if idx == 5:
        text(c, "3 segments", 1364, 728, 24, VIOLET, 0, fade, 1)
    else:
        color = GREEN if success > 0.5 else RED if failure > 0.5 else ORANGE
        text(
            c,
            "AS OF  " + f"{round(hr * 60) // 60:02d}:{round(hr * 60) % 60:02d}",
            1364,
            728,
            23,
            color,
            0,
            fade,
            1,
        )
    for i in range(6):
        x = 76 + i * 216
        c.drawLine(x, 769, x + 206, 769, brush(FAINT, 0.32, 3))
        a = CHAPTERS[i][0]
        b = CHAPTERS[i + 1][0] if i < 5 else 37
        if t > a:
            c.drawLine(x, 769, x + 206 * sat((t - a) / (b - a)), 769, brush(BLUE, 1, 3))


def frame(c, t):
    background(c, W, H)
    if t < 3.25 or t > 36.65:
        finale = t > 36
        u = t - 37 if finale else t
        c.save()
        c.translate(0, 148)
        c.scale(0.9, 1)
        mesh(c, u * 0.55)
        c.restore()
        wordmark(c, 76, 385, 128)
        if finale:
            text(c, "Temporal memory for Python", 78, 489, 35, WHITE, 590, track=-1)
            text(c, "github.com/2049lab/timem", 80, 561, 25, BLUE, 0)
        else:
            text(c, "What did we know at noon?", 78, 490, 35, WHITE, 620, track=-1.05)
    else:
        chart(c, t)
    fade = max(
        window(t, 0.42, 0),
        window(t, 39.45, 40),
        window(abs(t - 3.25), 0.40, 0),
        window(abs(t - 36.65), 0.4, 0),
    )
    if fade:
        c.drawPaint(brush(BG, fade))


def score():
    """A quiet original mallet motif. Each new observation sounds a note."""
    hz = 44100
    total = hz * DURATION
    sound = np.zeros(total)
    for i, chord in enumerate(
        [
            (50, 57, 64),
            (45, 52, 59),
            (47, 54, 62),
            (43, 50, 59),
            (50, 57, 64),
            (47, 54, 62),
            (43, 50, 59),
            (50, 57, 64),
        ]
    ):
        for j, pitch in enumerate(chord):
            start = int((i * 5 + 0.12 * j) * hz)
            t = np.arange(min(total - start, 7 * hz)) / hz
            freq = 440 * 2 ** ((pitch - 69) / 12)
            wavelet = np.sin(2 * np.pi * t * freq) + 0.35 * np.sin(2 * np.pi * t * freq * 2.002)
            sound[start : start + len(t)] += 0.06 * wavelet * np.sin(t * np.pi / 7) ** 2
    for at, n in [
        (0.48, 74),
        (0.83, 81),
        (1.25, 78),
        (4.3, 76),
        (6.75, 69),
        (9.15, 71),
        (12, 76),
        (15.16, 74),
        (16.95, 78),
        (17.65, 81),
        (20.78, 76),
        (21.52, 69),
        (25.8, 74),
        (26.52, 71),
        (27.25, 66),
        (31.8, 67),
        (32.9, 74),
        (34.12, 79),
        (37.12, 74),
        (37.47, 81),
        (37.95, 86),
    ]:
        start = int(at * hz)
        t = np.arange(min(total - start, 3 * hz)) / hz
        freq = 440 * 2 ** ((n - 69) / 12)
        note = np.sin(2 * np.pi * freq * t) + 0.21 * np.sin(
            2 * np.pi * freq * 2.01 * t
        ) * np.exp(-6 * t)
        sound[start : start + len(t)] += (
            0.12 * note * (1 - np.exp(-t * 110)) * np.exp(-2.45 * t)
        )
    sound[-hz * 2 :] *= np.linspace(1, 0, hz * 2)
    with wave.open(str(CACHE / "score.wav"), "wb") as audio:
        audio.setparams((1, 2, hz, total, "NONE", ""))
        audio.writeframes((sound * 32767).astype("<i2").tobytes())


def film():
    score()
    surface = skia.Surface(1920, 1080)
    c = surface.getCanvas()
    c.scale(1920 / W, 1080 / H)
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgba",
        "-s",
        "1920x1080",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-i",
        str(CACHE / "score.wav"),
        "-c:v",
        "libx264",
        "-crf",
        "17",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        str(ART / "timem.mp4"),
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as process:
        for i in range(FPS * DURATION):
            frame(c, i / FPS)
            process.stdin.write(surface.toarray(colorType=skia.ColorType.kRGBA_8888_ColorType))
        process.stdin.close()
        if process.wait():
            raise RuntimeError("video encoding failed")
    # An inline preview for Markdown viewers without a video player.
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-ss",
            "9.8",
            "-t",
            "13",
            "-i",
            str(ART / "timem.mp4"),
            "-filter_complex",
            "fps=10,scale=860:-2:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
            "-loop",
            "0",
            str(ART / "replay.gif"),
        ],
        check=True,
    )


if __name__ == "__main__":
    if "--proof" in sys.argv:
        for t in [1, 6, 11, 16, 19, 23, 29, 35, 38]:
            save(lambda c, at=t: frame(c, at), CACHE / f"shot-{t}.png", W, H, 0.7)
    else:
        film()
