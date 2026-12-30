"""Exercise publication and withdrawal without a model, network or persistent test data."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from timem.vectors import VectorCollection


def load(keys):
    for key in keys:
        if key != "blank":
            yield dict(item=key, version=1, chunks=["a fictional private passage"])


def current():
    pass


class Backend:
    def __init__(self):
        self.items = set()
        self.batches = []
        self.queries = []

    def sync(self, documents, *, retain):
        added = {r["item"] for r in documents}
        assert not added & retain and retain <= self.items
        self.batches.append((added, retain))
        previous, self.items = self.items, retain | added
        return dict(
            updated=len(added), removed=len(previous - self.items), unchanged=len(retain)
        )

    def query(self, term, limit, *, allowed):
        self.queries.append(allowed)
        # Deliberately return too many rows and ignore the caller's item restriction.
        return [
            dict(item=i, version=1, segment="s", chunk=0, score=0.8) for i in sorted(self.items)
        ]


def test_incremental_recovery_and_withdrawal(tmp_path):
    backend = Backend()
    backend.items = {"old", "a"}
    (tmp_path / "inputs.json").write_text('{"a":"1","lost":"1","old":"1"}')
    (tmp_path / "empty.json").write_text('{"blank":"1","removed":"1"}')
    vectors = VectorCollection(tmp_path, backend)
    revisions = dict(a="1", lost="1", blank="1", b="2")
    assert vectors.changes(revisions) == ["lost", "b"]
    progress = []
    result = vectors.sync(
        revisions,
        load,
        reconcile=current,
        batch_size=1,
        progress=lambda n, m: progress.append((n, m)),
    )
    assert result == dict(updated=2, removed=1, unchanged=1)
    assert backend.batches == [({"lost"}, {"a"}), ({"b"}, {"a", "lost"})]
    assert progress[-1] == (4, 4)
    assert json.loads((tmp_path / "inputs.json").read_text()) == {
        "a": "1",
        "lost": "1",
        "b": "2",
    }
    assert json.loads((tmp_path / "empty.json").read_text()) == {"blank": "1"}
    reopened = VectorCollection(tmp_path, backend)
    assert reopened.sync(revisions, load, reconcile=current)["unchanged"] == 3
    assert len(backend.batches) == 2
    assert reopened.sync({"blank": "2"}, load, reconcile=current)["removed"] == 3
    assert not reopened.ready and not backend.items and reopened.skipped == {"blank": "2"}
    reopened.sync({}, load, reconcile=current)
    assert not reopened.skipped


def test_scope_and_limit_are_checked_even_if_backend_ignores_them(tmp_path):
    backend = Backend()
    vectors = VectorCollection(tmp_path, backend)
    vectors.sync(dict(a="1", b="2", c="3", d="4"), load, reconcile=current)
    assert not vectors.query("note", allowed={"a": "2", "absent": "1"}, limit=1)
    assert not backend.queries
    hits = vectors.query("note", allowed={"a": "2", "c": "3", "d": "4"}, limit=1)
    assert backend.queries == [{"c", "d"}]
    assert [hit["item"] for hit in hits] == ["c"]


def test_chunk_limit_publishes_short_documents_together_without_splitting_long_ones(tmp_path):
    backend = Backend()
    vectors = VectorCollection(tmp_path, backend)
    scope = {str(i): "1" for i in range(202)}
    sizes = []
    progress = []

    def mixed(keys):
        sizes.append(len(keys))
        for key in keys:
            if key != "201":
                yield dict(item=key, version=1, chunks=["text"] * (120 if key == "100" else 1))

    with pytest.raises(ValueError):
        vectors.sync(scope, mixed, batch_size=160, max_chunks=0, reconcile=current)
    result = vectors.sync(
        scope,
        mixed,
        batch_size=160,
        max_chunks=100,
        reconcile=current,
        progress=lambda n, total: progress.append(n),
    )
    assert result["updated"] == 201 and vectors.skipped == {"201": "1"}
    assert max(sizes) <= 64 and sum(sizes) == len(scope)
    assert [len(batch) for batch, _ in backend.batches if batch] == [100, 1, 100]
    assert progress[-1] == 202
    assert not vectors.needs_sync(scope)
    vectors.sync({}, mixed, batch_size=160, max_chunks=100, reconcile=current)
    assert not vectors.ready and not vectors.skipped and not backend.items


def test_append_publishes_one_revision_manifest_per_batch(tmp_path, monkeypatch):
    from pathlib import Path

    replace = Path.replace
    sizes = []

    def observe(temp, path):
        if path.name == "inputs.json":
            sizes.append(len(json.loads(temp.read_bytes())))
        return replace(temp, path)

    monkeypatch.setattr(Path, "replace", observe)
    vectors = VectorCollection(tmp_path, Backend())
    vectors.sync(dict(a="1", b="1", c="1"), load, batch_size=2, reconcile=current)
    assert sizes == [2, 3]
    vectors.sync(dict(a="1", b="2", c="1"), load, reconcile=current)
    assert sizes[-2:] == [2, 3]


def test_full_window_rechecks_access_before_loading_more_documents(tmp_path):
    vectors = VectorCollection(tmp_path, Backend())
    loaded = []
    revoked = False

    def read(keys):
        loaded.extend(keys)
        return load(keys)

    def progress(done, total):
        nonlocal revoked
        revoked = True

    def check():
        if revoked:
            raise PermissionError("snapshot expired")

    scope = dict.fromkeys([str(i) for i in range(128)], "x")
    with pytest.raises(PermissionError):
        vectors.sync(
            scope, read, reconcile=check, batch_size=64, max_chunks=64, progress=progress
        )
    assert loaded == list(scope)[:64]
    assert set(vectors.ready) == set(loaded)


def test_query_overlapping_a_revision_change_cannot_release_an_old_hit(tmp_path):
    started, resume = Event(), Event()

    class Delayed(Backend):
        def query(self, *args, **kwargs):
            hits = super().query(*args, **kwargs)
            started.set()
            assert resume.wait(5)
            return hits

    vectors = VectorCollection(tmp_path, Delayed())
    original = dict(a="1", b="1", c="1")
    vectors.sync(original, load, reconcile=current)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(vectors.query, "note", allowed=original, limit=3)
        try:
            assert started.wait(5)
            vectors.sync(dict(a="2", c="1"), load, reconcile=current)
        finally:
            resume.set()
        assert [hit["item"] for hit in task.result()] == ["c"]


def test_interrupted_batch_is_hidden_and_retried_after_reopen(tmp_path):
    class Interrupted(Backend):
        def sync(self, documents, *, retain):
            result = super().sync(documents, retain=retain)
            if len(self.batches) == 2:
                raise OSError("interrupted after write")
            return result

    backend = Interrupted()
    vectors = VectorCollection(tmp_path, backend)
    initial = dict(a="1", b="1")
    changed = dict(a="2", b="2")
    vectors.sync(initial, load, reconcile=current)
    with pytest.raises(OSError, match="interrupted"):
        vectors.sync(changed, load, reconcile=current, batch_size=1)
    reopened = VectorCollection(tmp_path, backend)
    assert reopened.ready == {"b": "1"}
    assert not reopened.query("note", allowed=changed, limit=2)
    assert reopened.sync(changed, load, reconcile=current)["updated"] == 2
    assert reopened.ready == changed


def test_scope_change_during_load_cancels_before_publication(tmp_path):
    vectors = VectorCollection(tmp_path, Backend())
    vectors.sync({"a": "1"}, load, reconcile=current)
    checks = iter([True, False])

    def check():
        if not next(checks):
            raise RuntimeError("scope changed")

    with pytest.raises(RuntimeError, match="scope changed"):
        vectors.sync({"b": "2"}, load, reconcile=check)
    assert vectors.ready == {"a": "1"}
    with pytest.raises(ValueError):
        vectors.sync({"b": "2"}, lambda keys: load(["unknown"]), reconcile=current)
    assert vectors.ready == {"a": "1"}


@pytest.mark.parametrize("name", ["inputs.json", "empty.json"])
def test_reject_linked_manifests(tmp_path, name):
    (tmp_path / name).symlink_to(tmp_path / "elsewhere")
    with pytest.raises(PermissionError):
        VectorCollection(tmp_path, Backend())


def test_refresh_keeps_unchanged_hits_live_and_hides_replacements(tmp_path):
    started, resume = Event(), Event()

    class SlowWrite(Backend):
        def sync(self, documents, *, retain):
            if self.batches:
                started.set()
                assert resume.wait(5)
            return super().sync(documents, retain=retain)

    vectors = VectorCollection(tmp_path, SlowWrite())
    before, after = dict(a="1", b="1", c="1"), dict(a="2", b="1")
    vectors.sync(before, load, reconcile=current)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(vectors.sync, after, load, reconcile=current)
        try:
            assert started.wait(5)
            for scope in (before, after):
                hits = vectors.query("note", allowed=scope, limit=3)
                assert [hit["item"] for hit in hits] == ["b"]
        finally:
            resume.set()
        assert task.result() == dict(updated=1, removed=1, unchanged=1)
    assert vectors.ready == after


def test_missing_writes_do_not_become_ready(tmp_path):
    class Incomplete(Backend):
        def sync(self, documents, *, retain):
            result = super().sync(documents, retain=retain)
            self.items.discard("b")
            return result

    vectors = VectorCollection(tmp_path, Incomplete())
    with pytest.raises(RuntimeError, match="Incomplete"):
        vectors.sync(dict(a="1", b="1"), load, reconcile=current)
    assert not vectors.ready
    assert vectors.changes(dict(a="1", b="1")) == ["a", "b"]


def test_invalid_revisions_cannot_enter_the_manifest(tmp_path):
    backend = Backend()
    vectors = VectorCollection(tmp_path, backend)
    with pytest.raises(ValueError):
        vectors.sync({"a": None}, load, reconcile=current)
    assert not vectors.ready and not backend.items


def test_needs_sync_tracks_revisions_removals_and_backend_drift(tmp_path):
    backend = Backend()
    vectors = VectorCollection(tmp_path, backend)
    scope = dict(a="1", blank="1")
    assert vectors.needs_sync(scope)
    vectors.sync(scope, load, reconcile=current)
    assert not vectors.needs_sync(scope)
    assert vectors.needs_sync({"a": "1"})
    assert vectors.needs_sync({"blank": "1"})
    assert vectors.needs_sync(dict(a="1", blank="2"))
    assert vectors.needs_sync(dict(a="2", blank="1"))
    backend.items.add("extra")
    assert vectors.needs_sync(scope)
    vectors.sync(scope, load, reconcile=current)
    assert not vectors.needs_sync(scope)
    backend.items.clear()
    assert vectors.needs_sync(scope)
    vectors.sync(scope, load, reconcile=current)
    assert not vectors.needs_sync(scope)


@pytest.mark.parametrize("scope", [{}, {"a": "1"}])
def test_recover_pending_cleanup_without_reloading_unchanged_sources(tmp_path, scope):
    class Pending(Backend):
        needs_recovery = False

        def sync(self, documents, *, retain):
            result = super().sync(documents, retain=retain)
            self.needs_recovery = False
            return result

    backend = Pending()
    vectors = VectorCollection(tmp_path, backend)
    vectors.sync(scope, load, reconcile=current)
    backend.needs_recovery = True
    vectors = VectorCollection(tmp_path, backend)
    assert vectors.needs_sync(scope)
    assert not vectors.changes(scope)
    vectors.sync(scope, lambda keys: pytest.fail("unchanged"), reconcile=current)
    assert backend.batches[-1] == (set(), set(scope))
    assert not vectors.needs_sync(scope)
    assert vectors.ready == scope


def test_cleanup_removes_stale_manifest_even_if_the_backend_is_empty(tmp_path):
    path = tmp_path / "inputs.json"
    path.write_text('{"removed":"1"}')
    vectors = VectorCollection(tmp_path, Backend())
    assert not vectors.ready
    assert vectors.needs_sync({})
    vectors.sync({}, load, reconcile=current)
    assert not vectors.needs_sync({})
    assert json.loads(path.read_text()) == {}


def test_offline_prune_keeps_only_current_documents_and_known_empty_revisions(tmp_path):
    backend = Backend()
    backend.items = {"keep", "changed", "withdrawn", "orphan"}
    (tmp_path / "inputs.json").write_text(
        '{"keep":"a","changed":"b","withdrawn":"c","missing":"d"}'
    )
    (tmp_path / "empty.json").write_text(
        '{"empty":"e","expired":"f","revoked":"g","keep":"a","orphan":"h"}'
    )
    vectors = VectorCollection(tmp_path, backend)
    scope = dict(
        keep="a", changed="new", missing="d", empty="e", expired="new", new="x", orphan="h"
    )
    result = vectors.prune(scope, reconcile=current)
    assert result == dict(updated=0, removed=3, unchanged=1)
    assert backend.batches == [(set(), {"keep"})]
    assert backend.items == {"keep"}
    reopened = VectorCollection(tmp_path, backend)
    assert reopened.ready == {"keep": "a"} and reopened.skipped == {"empty": "e"}
    assert reopened.changes(scope) == ["changed", "missing", "expired", "new", "orphan"]
    assert reopened.needs_sync(scope)
    assert reopened.prune(scope, reconcile=current) == dict(updated=0, removed=0, unchanged=1)
    assert len(backend.batches) == 1


def test_offline_prune_does_not_create_manifests_for_new_documents(tmp_path):
    backend = Backend()
    vectors = VectorCollection(tmp_path, backend)
    assert vectors.prune({"new": "1"}, reconcile=current) == dict(
        updated=0, removed=0, unchanged=0
    )
    assert not list(tmp_path.iterdir()) and not backend.batches


def test_offline_prune_rechecks_scope_and_unpublishes_before_physical_withdrawal(tmp_path):
    started, resume = Event(), Event()

    class Slow(Backend):
        def sync(self, documents, *, retain):
            if self.items:
                started.set()
                assert resume.wait(5)
            return super().sync(documents, retain=retain)

    backend = Slow()
    vectors = VectorCollection(tmp_path, backend)
    before = {"a": "1", "b": "2"}
    vectors.sync(before, load, reconcile=current)

    def denied():
        raise PermissionError("snapshot changed")

    with pytest.raises(PermissionError):
        vectors.prune({}, reconcile=denied)
    assert vectors.ready == before and backend.items == before.keys()
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(vectors.prune, {"b": "2"}, reconcile=current)
        try:
            assert started.wait(5)
            assert backend.items == before.keys()
            assert vectors.ready == {"b": "2"}
            assert [h["item"] for h in vectors.query("note", allowed=before, limit=2)] == ["b"]
        finally:
            resume.set()
        assert task.result()["removed"] == 1
    assert backend.items == {"b"}


def test_offline_prune_retries_incomplete_deletion_and_cleans_pending_rows(tmp_path):
    class SlowCleanup(Backend):
        needs_recovery = False

        def sync(self, documents, *, retain):
            if self.needs_recovery:
                self.needs_recovery = False
                return super().sync(documents, retain=retain)
            self.needs_recovery = True
            return dict(updated=0, removed=0, unchanged=0)

    backend = SlowCleanup()
    backend.items.add("a")
    (tmp_path / "inputs.json").write_text('{"a":"1"}')
    vectors = VectorCollection(tmp_path, backend)
    with pytest.raises(RuntimeError, match="Incomplete"):
        vectors.prune({}, reconcile=current)
    assert not vectors.ready and not vectors.query("note", allowed={"a": "1"}, limit=1)
    assert vectors.needs_sync({})
    assert vectors.prune({}, reconcile=current)["removed"] == 1
    backend.needs_recovery = True
    vectors.prune({}, reconcile=current)
    assert not vectors.needs_sync({})


def test_loader_failure_does_not_block_withdrawal_under_confirmed_scope(tmp_path):
    backend = Backend()
    vectors = VectorCollection(tmp_path, backend)
    vectors.sync(dict(a="1", b="1", c="1"), load, reconcile=current)

    def broken(keys):
        yield from load(keys)
        raise OSError("source unavailable")

    after = dict(b="2", c="1", d="1")
    with pytest.raises(OSError, match="source unavailable"):
        vectors.sync(after, broken, reconcile=current)
    assert vectors.ready == {"c": "1"} and backend.items == {"c"}
    assert not vectors.skipped and vectors.changes(after) == ["b", "d"]
    vectors.sync(after, load, reconcile=current)
    assert backend.batches[-1] == ({"b", "d"}, {"c"})


def test_loader_failure_cannot_prune_a_superseded_snapshot(tmp_path):
    backend = Backend()
    vectors = VectorCollection(tmp_path, backend)
    vectors.sync({"kept": "1"}, load, reconcile=current)
    valid = True

    def check():
        if not valid:
            raise PermissionError("snapshot superseded")

    def broken(keys):
        nonlocal valid
        valid = False
        raise OSError("source unavailable")

    with pytest.raises(PermissionError, match="superseded"):
        vectors.sync({"new": "1"}, broken, reconcile=check)
    assert vectors.ready == {"kept": "1"} and backend.items == {"kept"}
