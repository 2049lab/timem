"""The processor interface. A context lives for exactly one event."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from typing import Optional

from . import processors
from .model import Event, Finding, Hint, Link, Stream, label

Lookup = Callable[
    [tuple[str, ...], datetime, int, Optional[str]], Iterable[tuple[Hint, set[str], datetime]]
]


class Context:
    def __init__(self, event: Event, stream: Stream, lookup: Lookup):
        self._event = event
        self._stream = stream
        self._lookup = lookup
        self._remaining = stream.limit
        self._calls = 0
        self._closed = False
        self._links: dict[Link, None] = {}
        self._origins = {stream.name}
        self._earliest = event.at

    @property
    def guide(self) -> str:
        return self._stream.guide

    def default(self) -> list[Finding]:
        """Run the built-in interpreter for this input without calling the plugin again."""
        return processors.process(self._event, self._stream)

    def history(
        self,
        streams: str | Iterable[str] | None = None,
        *,
        topic: str | None = None,
        within: timedelta | None = None,
        limit: int | None = None,
    ) -> tuple[Hint, ...]:
        """Read newest first. None selects this stream, '*' selects all allowed streams."""
        if self._closed:
            raise RuntimeError("processor context has expired")
        self._calls += 1
        if self._calls > 8:
            raise RuntimeError("at most 8 history calls per event")
        policy = self._stream
        allowed = {policy.name, *policy.read}
        names: tuple[str, ...]
        if streams is None:
            names = (policy.name,)
        elif streams == "*":
            names = ("*",) if "*" in allowed else tuple(sorted(allowed))
        else:
            names = (streams,) if isinstance(streams, str) else tuple(streams)
            for name in names:
                label(name)
            if "*" not in allowed and not allowed.issuperset(names):
                raise PermissionError("stream outside the read policy")
        if topic is not None:
            label(topic)
        if within is None:
            within = policy.lookback
        if within < timedelta(0) or within > policy.lookback:
            raise ValueError("history window exceeds stream policy")
        if limit is not None and (not isinstance(limit, int) or limit < 0):
            raise ValueError("invalid limit")
        count = self._remaining if limit is None else min(limit, self._remaining)
        if count == 0 or not names or not within:
            return ()
        try:
            since = self._event.at - within
        except OverflowError:
            since = datetime.min.replace(tzinfo=timezone.utc)
        # Even finding no matches conveys information about a queried stream.
        self._origins.update(names)
        result = []
        for hint, origins, earliest in self._lookup(names, since, count, topic):
            self._links[hint.link] = None
            self._origins.update(origins)
            self._earliest = min(self._earliest, earliest)
            result.append(hint)
        self._remaining -= len(result)
        return tuple(result)
