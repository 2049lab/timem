"""The processor interface. A context lives for exactly one event."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from itertools import islice
from typing import Optional

from . import processors
from .model import Event, Finding, Hint, Link, Stream, label

Rows = Iterable[tuple[Hint, set[str], datetime]]
Lookup = Callable[[tuple[str, ...], datetime, int, Optional[str]], Rows]
Recall = Callable[[str, tuple[str, ...], datetime, int, str], Rows]


class Context:
    def __init__(
        self, event: Event, stream: Stream, lookup: Lookup, *, recall: Recall | None = None
    ):
        self._event = event
        self._stream = stream
        self._lookup = lookup
        self._recall = recall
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
        if topic is not None:
            label(topic)
        return self._read(
            streams,
            within,
            limit,
            lambda names, since, count: self._lookup(names, since, count, topic),
        )

    def recall(
        self,
        query: str,
        *,
        streams: str | Iterable[str] | None = None,
        within: timedelta | None = None,
        limit: int | None = None,
        effort: str = "normal",
    ) -> tuple[Hint, ...]:
        """Rank eligible earlier segments using the same scope and budget as history."""
        if not isinstance(query, str) or not query.strip() or "\0" in query:
            raise ValueError("expected a nonempty query")
        if effort not in ("low", "normal", "high"):
            raise ValueError("effort must be low, normal or high")
        lookup = self._recall
        if lookup is None:
            raise RuntimeError("recall is unavailable in this context")
        return self._read(
            streams,
            within,
            limit,
            lambda names, since, count: lookup(query, names, since, count, effort),
        )

    def _citations(self, finding: Finding) -> tuple[Link, ...]:
        """Limit displayed evidence without narrowing permissions or invalidation."""
        if finding.citations is None:
            return tuple(self._links)
        links = tuple(finding.citations)
        if any(not isinstance(link, Link) or link not in self._links for link in links):
            raise ValueError("citations must be links read by this processor invocation")
        return tuple(dict.fromkeys(links))

    def _read(
        self,
        streams: str | Iterable[str] | None,
        within: timedelta | None,
        limit: int | None,
        lookup: Callable[[tuple[str, ...], datetime, int], Rows],
    ) -> tuple[Hint, ...]:
        if self._closed:
            raise RuntimeError("processor context has expired")
        self._calls += 1
        if self._calls > 8:
            raise RuntimeError("at most 8 combined history and recall calls per event")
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
        for hint, origins, earliest in islice(lookup(names, since, count), count):
            # A ranking adapter must obey the same boundary as a chronological lookup.
            if (
                hint.link.ref.user != self._event.ref.user
                or ("*" not in names and hint.link.ref.stream not in names)
                or ("*" not in allowed and not allowed.issuperset(origins))
                or not since <= earliest <= hint.at <= hint.end < self._event.at
            ):
                raise PermissionError("lookup returned a hint outside the read policy")
            self._links[hint.link] = None
            self._origins.update(origins)
            self._earliest = min(self._earliest, earliest)
            result.append(hint)
        self._remaining -= len(result)
        return tuple(result)
