"""Incremental vector publication for one leased backend and one authorized source snapshot."""

from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from types import MappingProxyType
from typing import Any, Callable, Iterable, Mapping, Protocol

Row = dict[str, Any]
Revisions = Mapping[str, str]
_LOAD_SIZE = 64


class VectorBackend(Protocol):
    """Retain the specified items, replace supplied documents and withdraw everything else."""

    @property
    def items(self) -> set[str]: ...

    def sync(self, documents: Iterable[Row], *, retain: set[str]) -> dict[str, int]: ...

    def query(self, term: str, limit: int, *, allowed: set[str]) -> list[Row]: ...


def _validated(state: Any) -> dict[str, str]:
    if not isinstance(state, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in state.items()
    ):
        raise ValueError("Expected item IDs and revision fingerprints as strings")
    return state


def _read(path: Path) -> dict[str, str]:
    if path.is_symlink():
        raise PermissionError("Unexpected vector manifest link")
    if not path.exists():
        return {}
    if not path.is_file():
        raise ValueError("Expected a regular vector manifest")
    return _validated(json.loads(path.read_bytes()))


def _batches(
    pending: list[str],
    load: Callable[[list[str]], list[Row]],
    batch_size: int,
    max_chunks: int | None,
) -> Iterable[tuple[list[str], list[Row]]]:
    """Bound publication by both document count and total chunks. Never split a source."""
    if not pending:
        yield [], []
        return
    window = batch_size if max_chunks is None else min(batch_size, _LOAD_SIZE)
    keys: list[str] = []
    docs: list[Row] = []
    count = 0
    for start in range(0, len(pending), window):
        group = pending[start : start + window]
        rows = load(group)
        found = {row["item"] for row in rows}
        if len(found) != len(rows) or not found.issubset(group):
            raise ValueError("Unexpected or duplicate vector document")
        if max_chunks is None:
            yield group, rows
            continue
        by_key = {row["item"]: row for row in rows}
        for key in group:
            row = by_key.get(key)
            width = len(row["chunks"]) if row else 0
            if keys and count + width > max_chunks:
                yield keys, docs
                keys, docs, count = [], [], 0
            keys.append(key)
            if row:
                docs.append(row)
                count += width
            if len(keys) == batch_size or count >= max_chunks:
                yield keys, docs
                keys, docs, count = [], [], 0
    if keys:
        yield keys, docs


class VectorCollection:
    """Publish only complete batches. The host owns the directory lease and access policy.

    Supply the full set of authorized revision fingerprints to sync, and only the
    requesting reader's current subset to query. The backend validates source versions
    and chunk positions. The two manifests store only item IDs and fingerprints.
    """

    def __init__(self, directory: Path, backend: VectorBackend):
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if directory.is_symlink():
            raise PermissionError("Unexpected vector directory link")
        self._directory = directory
        self._backend = backend
        self._writer = Lock()
        state = _read(directory / "inputs.json")
        self.ready: Revisions = MappingProxyType(
            {key: state[key] for key in backend.items if key in state}
        )
        self._stale = len(self.ready) != len(state)
        self.skipped: Revisions = MappingProxyType(_read(directory / "empty.json"))

    def _commit(self, state: dict[str, str], name: str = "inputs.json") -> None:
        # Replace whole snapshots so readers never wait for a writer or see a partial batch.
        snapshot = state.copy()
        output = NamedTemporaryFile(dir=self._directory, delete=False)
        tmp = Path(output.name)
        try:
            with output:
                output.write(json.dumps(snapshot, separators=(",", ":")).encode())
                output.flush()
                os.fsync(output.fileno())
            tmp.replace(self._directory / name)
            if name == "inputs.json":
                self.ready = MappingProxyType(snapshot)
                self._stale = False
            else:
                self.skipped = MappingProxyType(snapshot)
        finally:
            tmp.unlink(missing_ok=True)

    def changes(self, revisions: Revisions) -> list[str]:
        ready, skipped = self.ready, self.skipped
        return [
            key
            for key, rev in revisions.items()
            if ready.get(key) != rev and skipped.get(key) != rev
        ]

    def needs_sync(self, revisions: Revisions) -> bool:
        """Include withdrawals and interrupted cleanup even when nothing needs encoding."""
        return (
            self._stale
            or self._recovering
            or len(self.ready) + len(self.skipped) != len(revisions)
            or self.ready.keys() != self._backend.items
            or bool(self.changes(revisions))
        )

    @property
    def _recovering(self) -> bool:
        return bool(getattr(self._backend, "needs_recovery", False))

    def _trim_skipped(self, revisions: Revisions, active: set[str]) -> dict[str, str]:
        # A physical document contradicts an empty marker. Recheck it on the next load.
        empty = {
            k: v for k, v in self.skipped.items() if k not in active and revisions.get(k) == v
        }
        if self.skipped != empty:
            self._commit(empty, "empty.json")
        return empty

    def _replace(self, batch: list[Row], retain: set[str], loaded: set[str]) -> dict[str, int]:
        result = self._backend.sync(batch, retain=retain)
        if self._backend.items != retain | loaded or self._recovering:
            raise RuntimeError("Incomplete vector update")
        return result

    def prune(self, revisions: Revisions, *, reconcile: Callable[[], None]) -> dict[str, int]:
        """Withdraw everything except confirmed current revisions, without an encoder."""
        with self._writer:
            revisions = _validated(dict(revisions))
            reconcile()
            return self._prune(revisions)

    def _prune(self, revisions: Revisions) -> dict[str, int]:
        active = self._backend.items
        keep = {k: v for k, v in self.ready.items() if k in active and revisions.get(k) == v}
        # Readers must lose access before the first physical deletion, even if it fails.
        if self._stale or self.ready != keep:
            self._commit(keep)
        self._trim_skipped(revisions, active)
        if active == keep.keys() and not self._recovering:
            return dict(updated=0, removed=0, unchanged=len(keep))
        return self._replace([], set(keep), set())

    def sync(
        self,
        revisions: Revisions,
        load: Callable[[list[str]], Iterable[Row]],
        *,
        reconcile: Callable[[], None],
        batch_size: int = 128,
        max_chunks: int | None = None,
        progress: Callable[[int, int], None] | None = None,
    ) -> dict[str, int]:
        """Load changed keys only. Omitted documents are empty until their revision changes.

        The host must raise from reconcile if the input snapshot is no longer valid.
        A failed write remains unpublished and is retried at the next sync.
        """
        if batch_size < 1 or (max_chunks is not None and max_chunks < 1):
            raise ValueError("Expected positive batch limits")
        with self._writer:
            revisions = _validated(dict(revisions))
            reconcile()
            active = self._backend.items
            if self._stale or not self.ready.keys() <= active:
                self._commit({k: v for k, v in self.ready.items() if k in active})
            empty = self._trim_skipped(revisions, active)
            pending = self.changes(revisions)
            same = sum(revisions.get(k) == v for k, v in self.ready.items())
            totals = dict(updated=0, removed=0, unchanged=same)
            if not pending and same == len(active) and not self._recovering:
                return totals

            published = {k: v for k, v in self.ready.items() if k in revisions}
            done = len(revisions) - len(pending)

            def read(keys: list[str]) -> list[Row]:
                try:
                    return list(load(keys))
                except Exception:
                    # Normally the first write also withdraws revoked documents. A failed
                    # loader must not prevent that cleanup under a confirmed snapshot.
                    reconcile()
                    self._prune(revisions)
                    raise

            for keys, batch in _batches(pending, read, batch_size, max_chunks):
                reconcile()
                loaded = {row["item"] for row in batch}

                # Invalidate only this batch before changing the backend. Other changed
                # batches retain their old fingerprints until their own refresh starts.
                for key in keys:
                    published.pop(key, None)
                if len(published) != len(self.ready) or (not loaded and not self.ready):
                    self._commit(published)
                result = self._replace(batch, set(published), loaded)
                totals["updated"] += result["updated"]
                totals["removed"] += result["removed"]
                if loaded:
                    published.update((k, revisions[k]) for k in loaded)
                    self._commit(published)
                if missing := set(keys) - loaded:
                    empty.update((k, revisions[k]) for k in missing)
                    self._commit(empty, "empty.json")
                done += len(keys)
                if progress:
                    progress(done, len(revisions))
                if done < len(revisions):
                    reconcile()
            return totals

    def query(self, term: str, *, allowed: Revisions, limit: int) -> list[Row]:
        """Restrict both candidate selection and delivery to the same live revisions."""
        if limit <= 0 or not term.strip():
            return []
        ready = self.ready
        visible = (
            ready
            if type(allowed) is dict and ready == allowed
            else {k: v for k, v in allowed.items() if k in ready and ready[k] == v}
        )
        if not visible:
            return []
        hits = self._backend.query(term, limit=limit, allowed=set(visible))
        current = self.ready
        return [
            hit
            for hit in hits
            if (key := hit["item"]) in visible
            and current.get(key) == visible[key] == allowed.get(key)
        ][:limit]
