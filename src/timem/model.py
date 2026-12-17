"""Public values. All timestamps on returned objects are UTC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Callable, Iterable, Union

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
    """One processor output. An omitted topic inherits the event's topic."""

    text: str
    topic: str | None = None
    locator: str = "$"
    points: tuple[Point, ...] = ()
    status: str = "ready"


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

    def __post_init__(self) -> None:
        label(self.name)
        label(self.kind)
        label(self.version)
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


@dataclass(frozen=True)
class Link:
    ref: Ref
    part: int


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

    @property
    def link(self) -> Link:
        return Link(self.ref, self.part)


@dataclass(frozen=True)
class Episode:
    topic: str | None
    at: datetime
    end: datetime
    segments: tuple[Segment, ...]

    @property
    def summary(self) -> str:
        return " / ".join(
            ("[pending] " if s.status == "pending" else "")
            + (s.text if len(s.text) <= 240 else s.text[:239] + "…")
            for s in self.segments
        )


@dataclass(frozen=True)
class Story:
    topic: str
    episodes: tuple[Episode, ...]
    truncated: bool

    @property
    def overview(self) -> str:
        return "\n".join(f"{ep.at.isoformat()}  {ep.summary}" for ep in self.episodes)

    @property
    def sources(self) -> tuple[Ref, ...]:
        return tuple(dict.fromkeys(s.ref for ep in self.episodes for s in ep.segments))
