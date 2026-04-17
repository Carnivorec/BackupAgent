from __future__ import annotations

import os
from pathlib import Path

import pytest

from backup_agent.config.schema import ExcludeRules
from backup_agent.engine.exclusion import Excluder


def collect_paths(entries):
    return [(entry.kind, entry.rel_path) for entry in entries]


def test_walk_prunes_directories_and_skips_excluded_files(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "logs").mkdir()
    (source / "logs" / "app.log").write_text("log", encoding="utf-8")
    (source / "node_modules").mkdir()
    (source / "node_modules" / "dep.js").write_text("dep", encoding="utf-8")
    (source / "keep.txt").write_text("keep", encoding="utf-8")
    (source / "nested").mkdir()
    (source / "nested" / "data.txt").write_text("data", encoding="utf-8")

    from backup_agent.engine.walker import walk

    errors: list[tuple[bytes, str]] = []
    entries = list(
        walk(
            source,
            Excluder(ExcludeRules(file_globs=["**/*.log"], dir_globs=["**/node_modules"], path_prefixes=["logs/"])),
            follow_symlinks=False,
            one_file_system=True,
            on_error=lambda path, exc: errors.append((path, type(exc).__name__)),
        )
    )

    rel_paths = collect_paths(entries)
    assert ("file", b"keep.txt") in rel_paths
    assert ("dir", b"nested") in rel_paths
    assert ("file", b"nested/data.txt") in rel_paths
    assert all(path != b"logs/app.log" for _, path in rel_paths)
    assert all(path != b"node_modules" for _, path in rel_paths)
    assert errors == []


def test_walk_reports_missing_entries_via_callback(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    target = source / "gone.txt"
    target.write_text("hello", encoding="utf-8")

    from backup_agent.engine.walker import walk

    errors: list[tuple[bytes, str]] = []

    original_scandir = os.scandir

    class MissingEntry:
        name = "gone.txt"
        path = str(target)

        def is_symlink(self) -> bool:
            return False

        def is_dir(self, *, follow_symlinks: bool = True) -> bool:
            return False

        def is_file(self, *, follow_symlinks: bool = True) -> bool:
            return True

        def stat(self, *, follow_symlinks: bool = True):
            raise FileNotFoundError("gone")

    class FakeScandir:
        def __enter__(self):
            return [MissingEntry()]

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_scandir(path):
        if Path(path) == source:
            return FakeScandir()
        return original_scandir(path)

    try:
        os.scandir = fake_scandir
        entries = list(
            walk(
                source,
                Excluder(ExcludeRules()),
                follow_symlinks=False,
                one_file_system=True,
                on_error=lambda path, exc: errors.append((path, type(exc).__name__)),
            )
        )
    finally:
        os.scandir = original_scandir

    assert entries == []
    assert errors == [(b"gone.txt", "FileNotFoundError")]


def test_walk_yields_symlink_without_following(tmp_path: Path) -> None:
    if not hasattr(os, "symlink"):
        pytest.skip("symlink unsupported")

    source = tmp_path / "source"
    source.mkdir()
    target = source / "target.txt"
    target.write_text("payload", encoding="utf-8")
    link = source / "shortcut.txt"
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlink unsupported in current environment")

    from backup_agent.engine.walker import walk

    entries = list(
        walk(
            source,
            Excluder(ExcludeRules()),
            follow_symlinks=False,
            one_file_system=True,
            on_error=lambda path, exc: None,
        )
    )

    rel_paths = collect_paths(entries)
    assert ("symlink", b"shortcut.txt") in rel_paths
    assert ("file", b"target.txt") in rel_paths
