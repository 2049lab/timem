# Render the TiMem film

## TiMem logo

The TiMem wordmark combines the titanium tile (`Ti`, atomic number `22`) with `Mem`. Use the complete wordmark on [light](../../src/timem/brand/logo.png) or [dark](../../src/timem/brand/logo-dark.png) backgrounds. The [tile alone](../../src/timem/brand/icon.png) is the icon for square spaces such as browser tabs.

Edit `tile()` and `wordmark()` in [render.py](render.py). Run the renderer to regenerate the README header and the PNGs in [the shared artwork directory](../../src/timem/brand/). The documentation site serves these files directly. The offline viewer embeds the light version and the icon from the Python package.

## Rendering

The timeline in the film is driven by [an executable review](demo.py). The script asks the SDK for three historical traces and verifies each decision and its references. [The renderer](render.py) draws the titanium tile, lettering and three flowing bundles of curves. [The film](film.py) animates the diagram and synthesizes a quiet original score.

From the repository root, use Python with FFmpeg on your PATH. FFmpeg needs the libx264 and AAC encoders. The drawing tools are optional and never imported by the SDK.

```sh
python -m venv .venv/film
. .venv/film/bin/activate
python -m pip install . skia-python==144.1 numpy==2.0.2
python tools/film/demo.py
python tools/film/render.py
python tools/film/film.py --proof
python tools/film/film.py
```

The first render downloads [Manrope](https://github.com/google/fonts/tree/main/ofl/manrope) and [IBM Plex Mono](https://github.com/google/fonts/tree/main/ofl/ibmplexmono) from Google Fonts, verifies their SHA-256 hashes and caches them under `build/film`. The fonts use the SIL Open Font License. The repo contains the rendered artwork and no font binaries.

Inspect the proof frames in `build/film`. The full run writes the header, a 40-second 1080p film and a 13-second Markdown preview to `docs/media`. A local checkout can reproduce the animation without credentials or an inference service.
