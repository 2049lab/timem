"""Fetch the pinned EgoLife subtitle and question files into a new directory."""

from __future__ import annotations

import argparse
import hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from urllib.error import URLError
from urllib.request import urlopen

REVISION = "143fb319be7aa5ae210c936bf4f0f3a86092afb0"
ROOT = f"https://huggingface.co/datasets/lmms-lab/EgoLife/resolve/{REVISION}/"
# SHA-256 over the concatenated binary SHA-256 digests in manifest order.
DIGEST = "af0d8ad04d568cee8f44c95f902ae28ca5d96749a35997d539f27215a74642d5"
HOURS = (
    (11, 12, 13, 14, 17, 18, 19, 20, 21, 22),
    (10, 11, 12, 13, 15, 16, 17, 18, 20, 21, 22),
    (11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22),
    (10, 11, 12, 13, 15, 16, 17, 18, 20, 21, 22),
    (11, 12, 13, 15, 16, 17, 18, 19, 20, 21, 22, 23),
    (9, 10, 11, 12, 13, 15, 16, 17, 19, 20, 21, 22),
    (11, 12, 13, 14, 15, 17, 18, 19, 20),
)


def manifest():
    for remote, local in (("DenseCaption", "captions"), ("Transcript", "speech")):
        for day, hours in enumerate(HOURS, start=1):
            for hour in hours:
                if local == "speech" and day == 5 and hour >= 22:
                    continue
                name = f"A1_JAKE_DAY{day}_{hour:02d}000000.srt"
                yield f"EgoLifeCap/{remote}/A1_JAKE/DAY{day}/{name}", f"{local}/{name}"
    yield "EgoLifeQA/EgoLifeQA_A1_JAKE.json", "EgoLifeQA_A1_JAKE.json"


def fetch(directory):
    if directory.exists():
        raise FileExistsError(f"Choose a new directory: {directory}")
    directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory.parent) as temp:
        staging = Path(temp) / "data"

        def save(pair):
            remote, local = pair
            for attempt in range(3):
                try:
                    with urlopen(ROOT + remote, timeout=45) as response:
                        body = response.read(5_000_001)
                    break
                except (URLError, TimeoutError, ConnectionError):
                    if attempt == 2:
                        raise
                    sleep(2**attempt)
            if not body or len(body) > 5_000_000:
                raise ValueError(f"Unexpected file size for {local}")
            path = staging / local
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
            return hashlib.sha256(body).digest()

        with ThreadPoolExecutor(max_workers=4) as pool:
            digest = hashlib.sha256(b"".join(pool.map(save, manifest()))).hexdigest()
        if digest != DIGEST:
            raise ValueError("EgoLife file checksum mismatch")
        staging.rename(directory)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    fetch(parser.parse_args().directory)
