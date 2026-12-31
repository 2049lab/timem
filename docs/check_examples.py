"""Run reviewed, standalone documentation examples against the installed release."""

import re
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

DOCS = Path(__file__).resolve().parent
# One expected stdout per Python fence. Silent examples check their own assertions.
EXAMPLES = {
    "start/install.md": ("0.9.0 ready\n",),
    "start/quickstart.md": (
        "2026-05-07 09:00  Login tests failed\n2026-05-08 09:00  Login tests passed\nLogin tests passed\n",
    ),
    "guides/cross-stream.md": (
        "Before: ['run.wav']\n"
        "After: ['run.wav', 'ci.png', 'ci.log']\n"
        "Episodes: ['started', 'changed']\n"
        "Evidence: $.chunks[1] @ 10s–20s Checkout smoke test failed.\n",
    ),
    "guides/production.md": ("[1, 2]\n",),
    "concepts/streams.md": (
        "2026-05-07 App release on hold ['tests', 'chat']\n2026-05-08 App release ready ['tests']\n",
    ),
    "concepts/memory.md": ("",),
    "concepts/time.md": ("",),
    "concepts/retrieval.md": ("",),
    "reference/index.md": ("",),
    "reference/journal.md": ("", ""),
    "reference/reading.md": ("2025-04-10 08:00  Gateway timeout 45 s\n[1, 2]\n",),
    "reference/types.md": (
        "{'stream': 'chat', 'source': 'review-4', 'version': 1, 'locator': '$.messages'}\n"
        "('$.messages[0].content', '$.messages[1].content')\n",
    ),
}


def run(label: str, code: str, expected: str) -> None:
    with TemporaryDirectory() as work:
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-c", code],
            cwd=work,
            env={"HOME": work, "TMPDIR": work, "USERPROFILE": work},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
        )
    if result.returncode:
        raise SystemExit(f"{label} failed\n{result.stderr}")
    if result.stdout != expected:
        raise SystemExit(f"{label} expected {expected!r}, got {result.stdout!r}")
    print(f"OK {label}")


def check(page: Path, outputs: tuple[str, ...]) -> None:
    text = page.read_text(encoding="utf-8")
    blocks = re.findall(r"^```python\n(.*?)^```$", text, re.MULTILINE | re.DOTALL)
    if len(blocks) != len(outputs):
        raise SystemExit(f"{page} expected {len(outputs)} Python examples, got {len(blocks)}")
    for index, code in enumerate(blocks):
        expected = outputs[index]
        label = f"{page.relative_to(DOCS)} #{index + 1}"
        if expected:
            sample = f"```text\n{expected}```"
            if page.name == "production.md":
                sample = f"`{expected.strip()}`"
            if sample not in text:
                raise SystemExit(f"{label} missing documented output {expected!r}")
        if "assert " not in code:
            raise SystemExit(f"{label} must check its result")
        run(label, code, expected)


if __name__ == "__main__":
    if version("timem-core") != "0.9.0":
        raise SystemExit("Install timem-core==0.9.0 in a fresh virtual environment.")
    for root in (DOCS, DOCS / "zh"):
        for name, outputs in EXAMPLES.items():
            check(root / name, outputs)
