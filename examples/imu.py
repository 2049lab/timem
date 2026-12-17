"""A deterministic accelerometer adapter with a second, conditional history read."""

from datetime import timedelta
from math import isfinite, pi, sin, sqrt
from statistics import fmean

from timem import Context, Event, Finding, Memory, Point, Stream


def motion(event: Event, ctx: Context) -> Finding:
    # One batch, uniformly sampled x/y/z acceleration in g. Remove the DC component.
    rate = event.data["hz"]
    samples = event.data["xyz"]
    if not 10 <= rate <= 500 or len(samples) < 3 * rate:
        raise ValueError("expected at least three seconds at 10..500 Hz")
    magnitude = [sqrt(x * x + y * y + z * z) for x, y, z in samples]
    if not all(map(isfinite, magnitude)):
        raise ValueError("invalid acceleration")
    mean = fmean(magnitude)
    centered = [v - mean for v in magnitude]
    rms = sqrt(fmean(v * v for v in centered))
    peaks: list[int] = []
    for i in range(1, len(centered) - 1):
        if centered[i] > 0.1 and centered[i - 1] < centered[i] >= centered[i + 1]:
            if not peaks or (i - peaks[-1]) / rate >= 0.25:
                peaks.append(i)
    hz = len(peaks) * rate / len(samples)
    metrics = Point("measurement", f"rms={rms:.3f} g, peak rate={hz:.2f} Hz", "$.xyz")
    label = "quiet" if rms < 0.04 else "irregular motion"
    if 1.2 <= hz <= 2.5 and rms >= 0.04:
        label = "step-like motion"
        # Recent transport context weakens this interpretation. Never count steps by fiat.
        travel = ctx.history("travel", within=timedelta(minutes=5), limit=1)
        if travel and travel[0].text == "on train":
            label = "ambiguous motion during train ride"
    return Finding(label, locator="$.xyz", points=(metrics,))


def main():
    imu = Stream("imu", "sensor", processor=motion, read=("travel",), limit=1)
    hz = 25
    batch = {
        "hz": hz,
        "xyz": [[0, 0, 1 + 0.2 * sin(2 * pi * 2 * i / hz)] for i in range(4 * hz)],
    }
    with Memory(streams=[imu, Stream("travel", "activity")]) as m:
        m.add(
            stream="imu",
            source="window",
            data=batch,
            at="2024-05-01T11:00:00Z",
            end="2024-05-01T11:00:04Z",
            observed_at="2024-05-01T11:00:05Z",
        )
        m.add(
            "on train",
            stream="travel",
            source="future",
            at="2024-05-01T11:01:00Z",
            observed_at="2024-05-01T11:01:00Z",
        )
        initial = m.search(stream="imu")[0]
        assert initial.text == "step-like motion"
        late = m.add(
            "on train",
            stream="travel",
            source="boarding",
            at="2024-05-01T10:58:00Z",
            observed_at="2024-05-01T11:05:00Z",
        )
        revised = m.search(stream="imu")[0]
        assert m.trace(revised)[1].ref == late
        assert "ambiguous" in revised.text
        assert m.search(stream="imu", as_of="2024-05-01T11:02:00Z")[0] == initial
        print(revised.points[0].text, initial.text, "→", revised.text)
        m.delete(late)
        assert m.search(stream="imu")[0] == initial


if __name__ == "__main__":
    main()
