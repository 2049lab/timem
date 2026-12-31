"""Exercise public snippets as written, including the Chinese quick start."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GUIDES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]


@pytest.mark.parametrize("guide", GUIDES, ids=lambda p: p.name)
def test_documentation(guide):
    text = guide.read_text()
    for link in re.findall(r"\]\(([^)]+)\)", text):
        if "://" not in link:
            # The site build checks the fragment against the rendered heading IDs.
            assert (guide.parent / link.partition("#")[0]).exists(), link
    for snippet in re.findall(r"```python\n(.*?)\n```", text, re.S):
        exec(compile(snippet, guide.name, "exec"), {})
