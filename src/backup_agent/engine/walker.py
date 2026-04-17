from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from backup_agent.engine.exclusion import Excluder


@dataclass(frozen=True)
class FSEntry:
    rel_path: bytes
    abs_path: bytes
    kind: Literal["file", "dir", "symlink", "other"]
    stat_result: os.stat_result | None


def walk(
    source: Path,
    excluder: Excluder,
    follow_symlinks: bool,
    one_file_system: bool,
    on_error: Callable[[bytes, BaseException], None],
) -> Iterator[FSEntry]:
    source_path = Path(source)
    root_stat = source_path.stat()
    seen_dirs: set[tuple[int, int]] = {(root_stat.st_dev, root_stat.st_ino)}

    def _walk_directory(directory: Path, rel_prefix: bytes) -> Iterator[FSEntry]:
        try:
            with os.scandir(directory) as iterator:
                entries = sorted(iterator, key=lambda entry: os.fsencode(entry.name))
        except OSError as exc:
            on_error(rel_prefix, exc)
            return

        for entry in entries:
            name_bytes = os.fsencode(entry.name)
            rel_path = name_bytes if not rel_prefix else rel_prefix + b"/" + name_bytes
            abs_path = Path(entry.path)
            abs_path_bytes = os.fsencode(os.fspath(abs_path))
            try:
                is_symlink = entry.is_symlink()
                stat_result = entry.stat(follow_symlinks=follow_symlinks)
            except OSError as exc:
                on_error(rel_path, exc)
                continue

            if is_symlink and not follow_symlinks:
                if excluder.match_file(rel_path):
                    continue
                link_stat = entry.stat(follow_symlinks=False)
                yield FSEntry(rel_path=rel_path, abs_path=abs_path_bytes, kind="symlink", stat_result=link_stat)
                continue

            try:
                is_dir = entry.is_dir(follow_symlinks=follow_symlinks)
                is_file = entry.is_file(follow_symlinks=follow_symlinks)
            except OSError as exc:
                on_error(rel_path, exc)
                continue

            if is_dir:
                if excluder.match_dir(rel_path):
                    continue
                effective_dev = stat_result.st_dev or root_stat.st_dev
                effective_ino = stat_result.st_ino or hash(abs_path.resolve())
                if one_file_system and effective_dev != root_stat.st_dev:
                    continue
                dir_key = (effective_dev, effective_ino)
                if follow_symlinks and dir_key in seen_dirs:
                    on_error(rel_path, RuntimeError("directory loop detected"))
                    continue
                seen_dirs.add(dir_key)
                yield FSEntry(rel_path=rel_path, abs_path=abs_path_bytes, kind="dir", stat_result=stat_result)
                yield from _walk_directory(abs_path, rel_path)
                continue

            if is_file:
                if excluder.match_file(rel_path):
                    continue
                yield FSEntry(rel_path=rel_path, abs_path=abs_path_bytes, kind="file", stat_result=stat_result)
                continue

            yield FSEntry(rel_path=rel_path, abs_path=abs_path_bytes, kind="other", stat_result=stat_result)

    yield from _walk_directory(source_path, b"")
