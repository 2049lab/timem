"""Project a single, bounded snapshot into plain data for an offline viewer."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

from . import evolution, retrieval, storage
from .inputs import TYPES
from .model import Conflict, Time, label, stamp

if TYPE_CHECKING:
    from .memory import Memory

# Some pending inputs and custom processors put an address in their display text.
_ADDRESS = re.compile(
    r"(?i)(?:\b[a-z][a-z0-9+.\-]{0,31}://|\b(?:data|blob|file|mailto|javascript|urn):"
    r"|(?<!\w)(?:www\.|~/|/|[a-z]:\\|\\\\))[^\s<>]+"
)


def _display(text: str) -> str:
    return _ADDRESS.sub("[address]", text)


def build(
    memory: Memory, *, user_id: str | None = None, as_of: Time | None = None, limit: int = 500
) -> dict[str, Any]:
    """Return recent evidence with page-local citations, in evidence-time order."""
    from .memory import _check_limit, _now

    _check_limit(limit)
    if storage.PROCESSING.get():
        raise RuntimeError("cannot access Memory inside a callback")
    # _scope normally provisions unknown users. A viewer must not create or migrate one.
    if user_id is not None and not memory._bound and user_id != memory._user:
        if not retrieval.indexed(memory._db, label(user_id)):
            if memory._db.execute("SELECT 1 FROM policies WHERE user=?", (user_id,)).fetchone():
                raise Conflict("open this user's journal before viewing it")
            cutoff = stamp(_now() if as_of is None else as_of)
            return {"nodes": [], "truncated": False, "asOf": cutoff}

    memory = memory._scope(user_id)
    with memory._snapshot(as_of) as (db, cutoff), memory._view(db, cutoff) as index:
        rows = db.execute(
            """SELECT * FROM segments WHERE user=? AND finish<=?
               ORDER BY finish DESC,stream DESC,source DESC,part DESC LIMIT ?""",
            (memory._user, cutoff, limit + 1),
        ).fetchall()
        page = [storage.segment(row) for row in rows[:limit]]
        states = {}
        highlighted = {}
        for part in page:
            state = evolution.lookup(index, part, cutoff)
            states[part.link] = state
            # Descending journal order gives the visible head of each memory first.
            key = state["memory"]
            if key not in highlighted:
                highlighted[key] = {tuple(item[:4]) for item in json.loads(state["trail"])}

        page.sort(key=lambda p: (p.interval, p.ref.stream, p.ref.source, p.part))
        ids = {part.link: f"n{i}" for i, part in enumerate(page)}
        nodes = []
        observed = {}
        sources = {}
        for part in page:
            ref = part.ref
            state = states[part.link]
            if ref not in observed:
                # A replay may use a scratch index. Resolve the exact revision in the
                # original read transaction without loading any source payload.
                event = memory._db.execute(
                    """SELECT observed, CASE WHEN ? THEN json_extract(data,'$.source.item_id') END
                       FROM events WHERE user=? AND stream=? AND source=?
                       AND version=? AND observed<=? AND finish<=? AND NOT deleted""",
                    (
                        ref.stream in TYPES,
                        ref.user,
                        ref.stream,
                        ref.source,
                        ref.version,
                        cutoff,
                        cutoff,
                    ),
                ).fetchone()
                observed[ref] = event[0] if event else ""
                sources[ref] = event[1] if event and isinstance(event[1], str) else ref.source
            basis = [ids[link] for link in part.basis if link in ids]
            text = part.text
            if part.status == "pending" and (
                part.locator == "$" or re.fullmatch(r"\$\.\w+\[\d+\]", part.locator)
            ):
                # Bare unresolved attachments can use an opaque URI as their label.
                text = "Pending input"
            nodes.append(
                {
                    "id": ids[part.link],
                    "stream": _display(ref.stream),
                    "source": _display(sources[ref]),
                    "version": ref.version,
                    "part": part.part,
                    "at": stamp(part.interval[0]),
                    "end": stamp(part.interval[1]),
                    "observed": observed[ref],
                    "text": _display(text),
                    "status": part.status,
                    "locator": _display(part.locator),
                    "points": [
                        {
                            "stage": _display(p.stage),
                            "text": _display(p.text),
                            "locator": _display(p.locator),
                        }
                        for p in part.points
                    ],
                    "memory": state["memory"],
                    "episode": state["episode"],
                    "phase": state["phase"],
                    "basis": basis,
                    "missing": len(part.basis) - len(basis),
                    "highlight": (ref.stream, ref.source, ref.version, part.part)
                    in highlighted[state["memory"]],
                }
            )
        return {"nodes": nodes, "truncated": len(rows) > limit, "asOf": cutoff}


def render(data: dict[str, Any]) -> str:
    """Embed JSON as inert text and allow only the bundled script to run."""
    import base64
    import hashlib
    from importlib.resources import files

    package = files("timem")
    template = package.joinpath("viewer.html").read_text(encoding="utf-8")
    for asset in ("logo", "icon"):
        image = package.joinpath("brand").joinpath(f"{asset}.png").read_bytes()
        template = template.replace(f"__{asset.upper()}__", base64.b64encode(image).decode())
    js = template.split("<script>", 1)[1].split("</script>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    encoded = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("<", r"\u003c")
    return template.replace("__HASH__", digest).replace("__DATA__", encoded)
