"""Public values. All timestamps on returned objects are UTC."""

from __future__ import annotations

import json
from dataclasses import dataclass, fields
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Callable, Iterable, Mapping, Union

if TYPE_CHECKING:
    from .context import Context

Time = Union[datetime, str]


def instant(value: Time) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(
            value.removesuffix("Z") + ("+00:00" if value.endswith("Z") else "")
        )
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("expected a datetime or ISO timestamp with an explicit UTC offset")
    return value.astimezone(timezone.utc)


def stamp(value: Time) -> str:
    return instant(value).isoformat(timespec="microseconds")


def label(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or value == "*" or "\0" in value:
        raise ValueError("expected a nonempty identifier other than '*'")
    return value


class Conflict(ValueError):
    """A source already exists, or a write was based on an obsolete revision."""


@dataclass(frozen=True)
class Ref:
    user: str
    stream: str
    source: str
    version: int


@dataclass(frozen=True)
class Change:
    """A full source snapshot or tombstone from an ordered external feed."""

    stream: str
    source: str
    revision: int
    at: Time | None = None
    end: Time | None = None
    observed_at: Time | None = None
    text: str = ""
    topic: str | None = None
    uri: str | None = None
    data: dict[str, Any] | None = None
    deleted: bool = False
    content: bytes | None = None
    want: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        label(self.stream)
        label(self.source)
        if type(self.revision) is not int or not 0 <= self.revision < 2**63:
            raise ValueError("revision must be a nonnegative signed 64-bit integer")
        if type(self.deleted) is not bool:
            raise TypeError("deleted must be a boolean")
        if self.deleted:
            if (
                self.text != ""
                or self.content is not None
                or self.want
                or any(
                    v is not None for v in (self.at, self.end, self.topic, self.uri, self.data)
                )
            ):
                raise ValueError(
                    "deletions only accept stream, source, revision and observed_at"
                )
        elif self.at is None:
            raise ValueError("an imported event needs an explicit at timestamp")


@dataclass(frozen=True)
class Event:
    ref: Ref
    at: datetime
    end: datetime
    observed_at: datetime
    text: str
    topic: str | None
    uri: str | None
    data: dict[str, Any]
    deleted: bool = False


@dataclass(frozen=True)
class Point:
    """A claim and its location within the source, e.g. a turn or timecode."""

    stage: str
    text: str
    locator: str


@dataclass(frozen=True)
class Finding:
    """One output. Inherits the event topic and cites all reads by default."""

    text: str
    topic: str | None = None
    locator: str = "$"
    points: tuple[Point, ...] = ()
    status: str = "ready"
    citations: tuple[Link, ...] | None = None
    span: tuple[float, float] | None = None  # seconds from the start of this source


Processor = Callable[[Event, "Context"], Union[Finding, Iterable[Finding]]]


@dataclass(frozen=True)
class Stream:
    name: str
    kind: str = "text"
    processor: Processor | None = None
    guide: str = ""
    rules: tuple[tuple[str, str], ...] = ()
    read: tuple[str, ...] = ()
    lookback: timedelta = timedelta(days=1)
    limit: int = 8
    version: str = "1"
    want: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        label(self.name)
        label(self.kind)
        label(self.version)
        if isinstance(self.want, str):
            raise TypeError("want must be a tuple of result names")
        object.__setattr__(self, "want", tuple(label(k) for k in self.want))
        if isinstance(self.read, str):
            raise TypeError("use a tuple of readable streams, e.g. ('chat',)")
        object.__setattr__(self, "read", tuple(self.read))
        for name in self.read:
            if name != "*":
                label(name)
        object.__setattr__(self, "rules", tuple((label(k), label(v)) for k, v in self.rules))
        if not isinstance(self.guide, str) or (
            self.processor is not None and not callable(self.processor)
        ):
            raise TypeError("invalid guide or processor")
        if (
            not isinstance(self.limit, int)
            or not 0 <= self.limit <= 64
            or self.lookback < timedelta(0)
        ):
            raise ValueError("limit must be 0..64 and lookback must be nonnegative")

    @classmethod
    def from_config(cls, config: Mapping[str, Any]) -> Stream:
        """Load a named input and its ordered prefix rules, without executable hooks."""
        if (
            not isinstance(config, Mapping)
            or "name" not in config
            or set(config) - {"name", "kind", "rules", "version"}
        ):
            raise ValueError("Expected name and optional kind, rules and version")
        rules = config.get("rules", ())
        if not isinstance(rules, (list, tuple)) or any(
            not isinstance(pair, (list, tuple)) or len(pair) != 2 for pair in rules
        ):
            raise ValueError("rules must contain [prefix, stage] pairs")
        return cls(**config)

    def to_config(self) -> dict[str, Any]:
        """Export only settings supported by from_config."""
        if self != Stream(self.name, self.kind, rules=self.rules, version=self.version):
            raise ValueError("Only name, kind, rules and version can be exported")
        fields: dict[str, Any] = {"name": self.name, "kind": self.kind}
        if self.rules:
            fields["rules"] = [list(pair) for pair in self.rules]
        if self.version != "1":
            fields["version"] = self.version
        return fields


@dataclass(frozen=True)
class Link:
    ref: Ref
    part: int


@dataclass(frozen=True)
class Passage:
    """One rendered excerpt, its evidence time and the locations actually shown."""

    link: Link
    at: datetime
    text: str
    locators: tuple[str, ...]
    truncated: bool


@dataclass(frozen=True)
class Hint:
    """The bounded view of an earlier segment available to a processor."""

    link: Link
    at: datetime
    end: datetime
    topic: str | None
    text: str
    status: str


@dataclass(frozen=True)
class Segment:
    ref: Ref
    part: int
    at: datetime
    end: datetime
    topic: str | None
    text: str
    status: str
    locator: str
    points: tuple[Point, ...]
    basis: tuple[Link, ...]
    interval: tuple[datetime, datetime]  # evidence time within the source
    recording: str | None = None

    @property
    def link(self) -> Link:
        return Link(self.ref, self.part)


@dataclass(frozen=True)
class Interpretation:
    """A proposal from the model, kept separate from original observations."""

    model: str
    state: str
    evidence: Link
    previous: Link | None


@dataclass(frozen=True)
class Episode:
    topic: str | None
    at: datetime
    end: datetime
    segments: tuple[Segment, ...]
    id: str = ""
    phase: str = "started"
    interpretation: Interpretation | None = None

    @property
    def summary(self) -> str:
        return " / ".join(
            ("[reference] " if self.phase == "reference" else "")
            + (f"[{s.status}] " if s.status != "ready" else "")
            + (s.text if len(s.text) <= 240 else s.text[:239] + "…")
            for s in self.segments
        )


@dataclass(frozen=True)
class Story:
    topic: str
    episodes: tuple[Episode, ...]
    truncated: bool
    overview: str = ""
    id: str = ""
    highlights: tuple[Link, ...] = ()
    passages: tuple[Passage, ...] = ()

    def __post_init__(self) -> None:
        if self.episodes and not self.overview and not self.truncated:
            object.__setattr__(
                self,
                "overview",
                "\n".join(f"{ep.at.isoformat()}  {ep.summary}" for ep in self.episodes),
            )

    @property
    def current(self) -> Episode | None:
        """Last supported episode of a single memory. Unresolved inputs cannot replace it."""
        if not self.id:
            return None
        return max(
            (
                ep
                for ep in reversed(self.episodes)
                if ep.phase not in ("pending", "uncertain", "reference")
            ),
            key=lambda ep: ep.end,
            default=None,
        )

    @property
    def sources(self) -> tuple[Ref, ...]:
        return tuple(dict.fromkeys(s.ref for ep in self.episodes for s in ep.segments))


def _json_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return stamp(value)
    if isinstance(
        value,
        (
            Ref,
            Change,
            Event,
            Point,
            Link,
            Passage,
            Hint,
            Segment,
            Interpretation,
            Episode,
            Story,
        ),
    ):
        result = {f.name: getattr(value, f.name) for f in fields(value)}
        if isinstance(value, Story):
            result["sources"] = value.sources
            result["current_id"] = value.current.id if value.current else None
        if isinstance(value, Episode):
            result["summary"] = value.summary
        return result
    raise TypeError(f"cannot encode {type(value).__name__}")


def to_json(value: Any) -> str:
    """Encode SDK results, including nested evidence and UTC timestamps, for a host app."""
    return json.dumps(
        value, default=_json_value, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )
