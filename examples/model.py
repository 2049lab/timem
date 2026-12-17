"""An optional local vision-language model. No files or credentials required by default."""

from __future__ import annotations

import argparse

from timem import Memory, Model


def study() -> bytes:
    """A blue circle on a white canvas, as a binary PPM."""
    pixels = bytearray(b"P6\n256 256\n255\n")
    for y in range(256):
        for x in range(256):
            inside = (x - 128) ** 2 + (y - 128) ** 2 <= 80**2
            pixels.extend((0, 64, 255) if inside else (255, 255, 255))
    return bytes(pixels)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mlx", metavar="PATH", help="local MLX vision-language weights")
    args = parser.parse_args()
    model = Model.mlx(args.mlx) if args.mlx else None
    first = "2025-04-01T12:00:00Z"
    second = "2025-04-03T10:00:00Z"
    third = "2025-04-04T11:00:00Z"
    with Memory(model=model) as m:
        image = m.add(stream="image", content=study(), at=first, observed_at=first)
        print("Image", m.search()[0].text)
        note = m.add(
            "The blue circle on white became the book cover.", at=second, observed_at=second
        )
        for story in m.memories():
            print(story.overview)
            for episode in story.episodes:
                decision = episode.interpretation
                if decision:
                    print(
                        "Model proposal",
                        decision.state,
                        "linked to image",
                        bool(decision.previous and decision.previous.ref == image),
                    )
        before = m.memories(as_of=second)
        corrected = m.update(
            note, text="The blue circle on white became a postcard.", observed_at=third
        )
        assert m.memories(as_of=second) == before
        assert m.content(image, as_of=first) == study()
        assert m.search("postcard")[0].ref == corrected
        print("As originally recorded", m.get(note).text)
        print("After correction", m.get(corrected).text)


if __name__ == "__main__":
    main()
